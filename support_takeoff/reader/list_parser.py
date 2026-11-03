"""Parses the text printed by AutoCAD's LIST command into entities.

Each entity starts with a header line such as `LWPOLYLINE  Layer: "0"`, followed by indented
property lines. Coordinates are always printed as `X= … Y= … Z= …`.
"""
import math
import re
from collections import Counter
from dataclasses import dataclass, field

HEADER = re.compile(r'^\s+([A-Z][A-Z0-9 ]*?)\s+Layer: "([^"]*)"\s*$', re.M)
XYZ = re.compile(r"X=\s*(-?[\d.]+(?:E[-+]?\d+)?)\s+Y=\s*(-?[\d.]+(?:E[-+]?\d+)?)\s+Z=\s*(-?[\d.]+(?:E[-+]?\d+)?)", re.I)
NUMBER = r"(-?[\d.]+(?:E[-+]?\d+)?)"
NOTE_VALUE = re.compile(r"\b([A-Z])\s*=\s*(-?[\d.]+)")

Point = tuple[float, float]


@dataclass
class Entity:
    kind: str
    layer: str
    handle: str = ""
    color: str = ""
    points: list[Point] = field(default_factory=list)
    bulges: list[float] = field(default_factory=list)
    closed: bool = False
    text: str = ""
    # DIMENSION: label, ext1, ext2, dimline, text_pos, dim_type. CIRCLE/ARC: center, radius, start, end.
    props: dict = field(default_factory=dict)

    @property
    def bbox(self) -> tuple[float, float, float, float] | None:
        pts = list(self.points)
        if "center" in self.props and "radius" in self.props:
            (cx, cy), r = self.props["center"], self.props["radius"]
            pts += [(cx - r, cy - r), (cx + r, cy + r)]
        for key in ("ext1", "ext2", "dimline"):
            if key in self.props:
                pts.append(self.props[key])
        if not pts:
            return None
        xs, ys = zip(*pts)
        return min(xs), min(ys), max(xs), max(ys)


@dataclass
class Drawing:
    entities: list[Entity]
    found: int      # number of objects LIST reported, to detect parse losses
    precision: int  # decimals LIST printed coordinates with (the drawing's LUPREC); bounds the measuring error

    def of_kind(self, *kinds: str) -> list[Entity]:
        return [e for e in self.entities if e.kind in kinds]

    def _note_pairs(self) -> list[tuple[str, str]]:
        for e in self.of_kind("MTEXT", "TEXT"):
            if e.text.upper().startswith("DIMENSIONS"):
                return NOTE_VALUE.findall(e.text.replace("\\P", " "))
        return []

    @property
    def note_values(self) -> dict[str, float]:
        """Values from the MTEXT note `DIMENSIONS\\PA = 27.0\\PB = …` written by the model extractor."""
        return {k: float(v) for k, v in self._note_pairs()}

    @property
    def note_step(self) -> float:
        """Value of the note's last printed digit (0.1 for `27.0`), in drawing units."""
        decimals = [len(v.split(".")[1]) if "." in v else 0 for _, v in self._note_pairs()]
        return 10.0 ** -max(decimals) if decimals else 0.0


def _xy(line: str) -> Point | None:
    m = XYZ.search(line)
    return (float(m.group(1)), float(m.group(2))) if m else None


def _number_after(label: str, body: str) -> float | None:
    m = re.search(rf"^\s*{label}\s+{NUMBER}", body, re.M | re.I)
    return float(m.group(1)) if m else None


def _parse_body(e: Entity, body: str) -> None:
    lines = body.split("\n")
    for line in lines:
        s = line.strip()
        if s.startswith("Handle ="):
            e.handle = s.split("=", 1)[1].strip()
        elif s.startswith("Color:"):
            e.color = s.split(":", 1)[1].split("Linetype")[0].strip()

    if e.kind in ("LWPOLYLINE", "POLYLINE", "2D POLYLINE"):
        e.closed = bool(re.search(r"^\s*Closed\s*$", body, re.M))
        for line in lines:
            s = line.strip()
            if s.startswith("at point"):
                e.points.append(_xy(s))
                e.bulges.append(0.0)
            elif s.startswith("bulge") and e.bulges:
                e.bulges[-1] = float(s.split()[-1])
    elif e.kind == "LINE":
        for line in lines:
            s = line.strip()
            if s.startswith(("from point", "to point")):
                e.points.append(_xy(s))
    elif e.kind in ("CIRCLE", "ARC"):
        for line in lines:
            s = line.strip()
            if s.startswith("center point"):
                e.props["center"] = _xy(s)
        e.props["radius"] = _number_after("radius", body)
        for key, label in (("start", "start angle"), ("end", "end angle")):
            value = _number_after(label, body)
            if value is not None:
                e.props[key] = value
    elif e.kind == "TEXT":
        m = re.search(r"^\s*text (.*)$", body, re.M)
        e.text = m.group(1).strip() if m else ""
        for line in lines:
            if line.strip().startswith(("start point", "insertion point")):
                e.points.append(_xy(line))
                break
    elif e.kind == "MTEXT":
        m = re.search(r"^\s*Contents:\s*(.*)$", body, re.M)
        e.text = m.group(1).strip() if m else ""
        for line in lines:
            if line.strip().startswith("Location:"):
                e.points.append(_xy(line))
                break
    elif e.kind == "DIMENSION":
        keys = {"1st extension": "ext1", "2nd extension": "ext2",
                "dimension line defining point": "dimline", "default text position": "text_pos"}
        for line in lines:
            s = line.strip()
            for prefix, key in keys.items():
                if s.startswith(prefix):
                    e.props[key] = _xy(s)
            if s.startswith("dimension text modifier:"):
                e.props["label"] = s.split(":", 1)[1].strip()
            elif s.startswith("type:"):
                e.props["dim_type"] = s.split(":", 1)[1].strip()
            elif s.startswith("measurement:"):
                e.props["measurement"] = float(s.split(":", 1)[1].split()[0])
    elif e.kind in ("BLOCK REFERENCE", "INSERT"):
        m = re.search(r'Block Name:\s*"([^"]*)"', body)
        e.text = m.group(1) if m else ""
        for line in lines:
            if line.strip().startswith("at point"):
                e.points.append(_xy(line))
                break


def dimension_value(e: Entity) -> float | None:
    """Measured length of a linear/aligned DIMENSION in drawing units."""
    if "measurement" in e.props:
        return e.props["measurement"]
    p1, p2 = e.props.get("ext1"), e.props.get("ext2")
    if not (p1 and p2):
        return None
    dim_type = e.props.get("dim_type", "")
    if dim_type == "horizontal":
        return abs(p2[0] - p1[0])
    if dim_type == "vertical":
        return abs(p2[1] - p1[1])
    return math.dist(p1, p2)


def _coordinate_decimals(text: str) -> int:
    counts = Counter()
    for m in XYZ.finditer(text):
        for number in m.groups():
            if "E" not in number.upper():
                counts[len(number.split(".")[1]) if "." in number else 0] += 1
    return counts.most_common(1)[0][0] if counts else 0


def parse_list_output(text: str) -> Drawing:
    found = re.search(r"^\s*(\d+) found\s*$", text, re.M)
    headers = list(HEADER.finditer(text))
    entities = []
    for i, m in enumerate(headers):
        end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        e = Entity(kind=m.group(1).strip(), layer=m.group(2))
        _parse_body(e, text[m.end():end])
        entities.append(e)
    return Drawing(entities=entities, found=int(found.group(1)) if found else len(entities),
                   precision=_coordinate_decimals(text))
