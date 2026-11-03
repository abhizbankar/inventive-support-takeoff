"""A DWG broken into its views: channels, plates, its own dimensions, and exact-value helpers."""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal

from .. import config
from ..reader.list_parser import Drawing, Entity, dimension_value
from ..sheet_reader import Element
from .members import Member, Part, find_members
from .topology import Joint, find_joints, signature
from .views import split_views


@dataclass
class ViewAnalysis:
    name: str
    members: list[Member]
    parts: list[Part]
    joints: list[Joint]
    signature: dict[str, int]
    dimensions: list[Entity] = field(default_factory=list)       # the DWG's own red dimensions in this view
    coords: dict[str, list[float]] = field(default_factory=dict)  # every vertex coordinate, by axis

    def elements(self, sizes=None) -> list[Element]:
        """Channels and plates in the same form the type-sheet reader uses. `sizes`: the member sizes (mm) the
        type sheet uses; members of other sizes are left out, as the sheet would not show them as members."""
        out = []
        for m in self.members:
            if m.direction in ("x", "y") and (sizes is None or any(abs(m.size - s) < 0.05 for s in sizes)):
                out.append(Element("channel", "h" if m.direction == "x" else "v", list(m.entity.bbox), m.size))
        for p in self.parts:
            if p.kind == "plate":
                x0, y0, x1, y1 = p.bbox
                out.append(Element("plate", "h" if (x1 - x0) >= (y1 - y0) else "v", [x0, y0, x1, y1]))
        return out


@dataclass
class Analysis:
    scale: float
    precision: int                  # decimals of the coordinates LIST printed
    views: dict[str, ViewAnalysis]
    dwg_dims: dict[str, float]      # the DWG's own red dimensions, mm, by label
    blocks: int                     # block references (LIST cannot look inside them)

    @property
    def resolution_mm(self) -> Decimal:
        """Smallest step the printed coordinates can show, in mm. Each coordinate is within half a step of
        the true value, so a length or offset (the difference of two coordinates) is within one step."""
        return Decimal(str(self.scale)) * Decimal(10) ** -self.precision

    @property
    def tol_units(self) -> float:
        return 10.0 ** -self.precision


def analyze_drawing(drawing: Drawing) -> Analysis:
    scale = config.DWG_UNIT_MM
    views = {}
    for name, view in split_views(drawing).items():
        members, parts = find_members(view, scale, drawing.precision)
        joints = find_joints(members)
        coords = {"x": [], "y": []}
        for e in view.entities:
            for x, y in e.points:
                coords["x"].append(x)
                coords["y"].append(y)
        views[name] = ViewAnalysis(name, members, parts, joints, signature(members, joints),
                                   view.of_kind("DIMENSION"), coords)
    dwg_dims = {}
    for e in drawing.of_kind("DIMENSION"):
        value = dimension_value(e)
        if e.props.get("label") and value is not None:
            dwg_dims[e.props["label"]] = value * scale
    return Analysis(scale, drawing.precision, views, dwg_dims, len(drawing.of_kind("BLOCK REFERENCE", "INSERT")))


def to_exact(value_mm: float, resolution: Decimal) -> Decimal:
    """Snap a computed value to the drawing's resolution, removing float noise (351.4999999 -> 351.500)."""
    steps = (Decimal(repr(value_mm)) / resolution).quantize(Decimal(1), rounding=ROUND_HALF_EVEN)
    return (steps * resolution).normalize()


def round_mm(value) -> int:
    """Whole millimetres, halves rounded up (351.5 -> 352)."""
    return int(Decimal(str(value)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
