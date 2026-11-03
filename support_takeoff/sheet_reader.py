"""Reads, from a type-sheet PDF, how each type is built and how each letter is measured.

For every TYPE n cell on the sheet:
  * the views (FRONT / SIDE / TOP VIEW labels) and, in each, the slotted channels (pairs of long
    parallel lines one channel-width apart) and base plates (thin closed rectangles);
  * every red dimension: a red line with an arrowhead at each end. The two arrow tips are the
    points being measured. Each tip is tied to the edge it lands on: an end or face of a channel,
    or a face of a plate, picking the element nearest the foot of the tip's extension line.

A letter then becomes "distance along x (or y) between edge 1 and edge 2", which the analyzer
measures on the same edges of the matching DWG view.

Coordinates are converted to the page as displayed (rotated sheets are turned upright) with y
pointing up, the same way round as the DWG views.
"""
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass, field

import pymupdf

from . import config

PT_MM = 25.4 / 72
CHANNEL_MM = 41.3
PLATE_MAX_MM = 16.0
VIEW_NAMES = {"FRONT": "front", "SIDE": "side", "TOP": "top"}
# A member size counts on a sheet when at least this share of the sheet's long members have it
# (the internal sheet is all 41.3 mm strut; the external one 50 and 100 mm channel).
SIZE_SHARE = 0.15
LONG_MEMBER = 4.0             # member bands at least this many widths long decide which sizes a sheet uses
VIEW_GAP = 0.5                # lines closer than this many member widths belong to the same view's drawing
TIP_STEP = 0.15               # pt: edges this close to an arrow tip count as equally close


@dataclass
class Element:
    kind: str                 # "channel" or "plate"
    dir: str                  # "h" or "v": direction of its long side in the view
    bbox: list[float]         # x0, y0, x1, y1 (y up)
    size: float = 0.0         # channels: nominal width in mm (0 in libraries read before sizes were told apart)


@dataclass
class Edge:
    kind: str                 # element kind
    dir: str                  # element direction
    index: int                # rank of the element among same kind+dir in its view (left→right, bottom→top)
    side: str                 # "min" or "max" along the dimension axis
    inferred: bool = False    # the tip lands on nothing in its own view; edge taken from another view


@dataclass
class Dimension:
    letter: str
    view: str
    axis: str                 # "x" or "y"
    tips: list[float]         # the two measured points along the axis (sheet coordinates)
    edges: list[dict | None]  # Edge for each tip, None when the tip lands on nothing recognisable
    note: str = ""            # how an inferred edge was found
    mark: dict | None = None  # where it is drawn, for highlighting: {line: [x1, y1, x2, y2], label: [x0, y0, x1, y1]}
                              # in unrotated page coordinates; not used for measuring


@dataclass
class Template:
    views: dict[str, list[dict]] = field(default_factory=dict)    # view -> elements
    dims: list[dict] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    sizes: list[float] = field(default_factory=list)               # member sizes this sheet uses, mm
    labels: dict[str, list[float]] = field(default_factory=dict)   # letter -> label box (unrotated page), for
                                                                   # letters with no dimension line to highlight
    fittings: dict[str, list[list[float]]] = field(default_factory=dict)   # view -> boxes at a member's end


def member_size(e) -> float:
    """Nominal width of a sheet or DWG channel; libraries read before sizes were told apart are 41.3 mm strut."""
    size = e.get("size", 0.0) if isinstance(e, dict) else e.size
    return size or CHANNEL_MM


def _is_red(color) -> bool:
    return bool(color) and abs(color[0] - 1) < 0.05 and color[1] < 0.05 and color[2] < 0.05


def sheet_scale(words) -> float | None:
    """The drawing scale printed in the title block, e.g. 1:15 -> 15."""
    for w in words:
        m = re.fullmatch(r"1:(\d+(?:\.\d+)?)", w[4])
        if m:
            return float(m.group(1))
    return None


class _Page:
    """Drawing content of one page, in upright coordinates with y up."""

    def __init__(self, page):
        self.m = page.rotation_matrix
        self.drawings = page.get_drawings()
        self.words = page.get_text("words", sort=False)
        self._channel_w = None
        self._gaps = None

    def _long_gaps(self, scale: float) -> Counter:
        """Gaps (pt, 0.1) between long parallel black lines that run side by side, as member bands do."""
        if self._gaps is None:
            shortest = min(config.CHANNEL_WIDTHS_MM) / scale / PT_MM
            black, _, _ = self.content(pymupdf.Rect(-1e6, -1e6, 1e6, 1e6))
            h, v = _axis_lines(black)
            self._gaps = Counter()
            for lines in (h, v):
                lines = [l for l in lines if l[2] - l[1] > 3 * shortest]
                for i, (c1, a1, b1) in enumerate(lines):
                    for c2, a2, b2 in lines[i + 1:]:
                        gap = abs(c2 - c1)
                        if 0.5 * shortest <= gap and min(b1, b2) - max(a1, a2) > max(3 * shortest, LONG_MEMBER * gap):
                            self._gaps[round(gap, 1)] += 1
        return self._gaps

    def size_counts(self, scale: float) -> Counter:
        """Long member bands on this page per configured member size, by the width the drawing scale predicts."""
        counts = Counter()
        for gap, n in self._long_gaps(scale).items():
            mm = gap * PT_MM * scale
            nearest = min(config.CHANNEL_WIDTHS_MM, key=lambda s: abs(s - mm))
            if abs(nearest - mm) <= 0.12 * nearest:
                counts[nearest] += n
        return counts

    def member_widths(self, scale: float, sizes: list[float]) -> dict[float, float]:
        """Each size's width as drawn on this page (pt). The sheets are schematic, so it is measured: the most
        common gap between long parallel lines near the width the drawing scale predicts."""
        gaps = self._long_gaps(scale)
        widths = {}
        for size in sizes:
            expected = size / scale / PT_MM
            near = {g: n for g, n in gaps.items() if abs(g - expected) <= 0.12 * expected}
            widths[size] = max(near, key=near.get) if near else expected
        return widths

    def channel_width(self, scale: float) -> float:
        """The 41.3 mm strut's width as drawn on this page (pt)."""
        if self._channel_w is None:
            self._channel_w = self.member_widths(scale, [CHANNEL_MM])[CHANNEL_MM]
        return self._channel_w

    def pt(self, p) -> tuple[float, float]:
        q = pymupdf.Point(p) * self.m
        return (q.x, -q.y)

    def unpt(self, p) -> tuple[float, float]:
        """`pt` undone: an upright point (y up) back in unrotated page coordinates."""
        q = pymupdf.Point(p[0], -p[1]) * ~self.m
        return (q.x, q.y)

    def rect(self, r) -> list[float]:
        q = pymupdf.Rect(r) * self.m
        return [q.x0, -q.y1, q.x1, -q.y0]

    def content(self, cell: pymupdf.Rect, quads: list | None = None):
        """Black segments, red segments and red arrowheads inside an (unrotated) cell. Black quads (some sheets
        draw plates as quads) go to `quads` as boxes when it is given, as whole shapes, not loose lines."""
        black, red, arrows = [], [], []
        for d in self.drawings:
            if not cell.contains(d["rect"]):
                continue
            is_red = _is_red(d.get("color")) or _is_red(d.get("fill"))
            lines = []
            for item in d["items"]:
                if item[0] == "l":
                    lines.append((self.pt(item[1]), self.pt(item[2])))
                elif item[0] == "re":
                    x0, y0, x1, y1 = self.rect(item[1])
                    lines += [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]
                elif item[0] == "qu" and quads is not None and not is_red:
                    xs, ys = zip(*(self.pt(p) for p in (item[1].ul, item[1].ur, item[1].lr, item[1].ll)))
                    quads.append([min(xs), min(ys), max(xs), max(ys)])
            if is_red and d.get("fill") is not None and _is_red(d.get("fill")):
                head = _arrowhead(lines)
                if head:
                    arrows.append(head)
                continue
            (red if is_red else black).extend(lines)
        return black, red, arrows


def _arrowhead(lines):
    """(tip, direction, length) of a filled triangle: the tip is the corner opposite the shortest side."""
    pts = []
    for a, b in lines:
        for p in (a, b):
            if not any(math.dist(p, q) < 0.05 for q in pts):
                pts.append(p)
    if len(pts) != 3:
        return None
    sides = [(math.dist(pts[i], pts[(i + 1) % 3]), i) for i in range(3)]
    _, i = min(sides)
    tip = pts[(i + 2) % 3]
    base = ((pts[i][0] + pts[(i + 1) % 3][0]) / 2, (pts[i][1] + pts[(i + 1) % 3][1]) / 2)
    length = math.dist(tip, base)
    if length == 0:
        return None
    return tip, ((tip[0] - base[0]) / length, (tip[1] - base[1]) / length), length


def _axis_lines(lines, tol=0.05):
    """Split segments into horizontal (y, x0, x1) and vertical (x, y0, y1) lists; others dropped."""
    h, v = [], []
    for (x0, y0), (x1, y1) in lines:
        if abs(y0 - y1) <= tol and abs(x1 - x0) > tol:
            h.append((y0, min(x0, x1), max(x0, x1)))
        elif abs(x0 - x1) <= tol and abs(y1 - y0) > tol:
            v.append((x0, min(y0, y1), max(y0, y1)))
    return _merge(h), _merge(v)


def _merge(lines, tol=0.05, gap=0.3):
    """Join collinear pieces that touch or overlap."""
    out = []
    for c, lo, hi in sorted(lines, key=lambda t: (round(t[0] / tol), t[1])):
        # pieces a hair apart across can fall either side of a rounding step, so either may start first
        if out and abs(out[-1][0] - c) <= tol and lo <= out[-1][2] + gap and hi >= out[-1][1] - gap:
            out[-1] = (out[-1][0], min(out[-1][1], lo), max(out[-1][2], hi))
        else:
            out.append((c, lo, hi))
    return out


def _pairs(lines, lo_gap, hi_gap, min_len_factor):
    """Bands between two parallel lines lo_gap..hi_gap apart with a common span."""
    bands = []
    for i, (c1, a1, b1) in enumerate(lines):
        for c2, a2, b2 in lines[i + 1:]:
            gap = abs(c2 - c1)
            if not lo_gap <= gap <= hi_gap:
                continue
            lo, hi = max(a1, a2), min(b1, b2)
            if hi - lo >= min_len_factor * gap:
                bands.append((min(c1, c2), max(c1, c2), lo, hi))
    return bands


def _closed(band, cross_lines, tol):
    """True when perpendicular lines close both ends of the band (a closed thin rectangle)."""
    c1, c2, lo, hi = band
    def capped(at):
        return any(abs(x - at) <= tol and y0 <= c1 + tol and y1 >= c2 - tol for x, y0, y1 in cross_lines)
    return capped(lo) and capped(hi)


def _same_place(a: Element, b: Element, tol: float) -> bool:
    """Two outlines of one element: same direction, same cross position, overlapping along the length."""
    if a.kind != b.kind or a.dir != b.dir or a.size != b.size:
        return False
    i0, i1, c0, c1 = (0, 2, 1, 3) if a.dir == "h" else (1, 3, 0, 2)
    across = abs(a.bbox[c0] - b.bbox[c0]) <= tol and abs(a.bbox[c1] - b.bbox[c1]) <= tol
    return across and a.bbox[i0] <= b.bbox[i1] + tol and b.bbox[i0] <= a.bbox[i1] + tol


def _add(elements: list, new: Element, tol: float) -> None:
    for e in elements:
        if _same_place(e, new, tol):
            e.bbox = [min(e.bbox[0], new.bbox[0]), min(e.bbox[1], new.bbox[1]),
                      max(e.bbox[2], new.bbox[2]), max(e.bbox[3], new.bbox[3])]
            return
    elements.append(new)


def _inside(box, outer, tol) -> bool:
    return box[0] >= outer[0] - tol and box[2] <= outer[2] + tol and box[1] >= outer[1] - tol and box[3] <= outer[3] + tol


def _over(a: Element, b: Element, width: float) -> bool:
    """`a` is a bracket drawn over member `b`: same direction and size, running along it for at least half
    its own length, shifted sideways by less than a third of the width (a cleat's leg thickness, not a
    second member, which could not overlap the first)."""
    if a.dir != b.dir or a.size != b.size:
        return False
    i0, i1, c0 = (0, 2, 1) if a.dir == "h" else (1, 3, 0)
    shift = abs(a.bbox[c0] - b.bbox[c0])
    overlap = min(a.bbox[i1], b.bbox[i1]) - max(a.bbox[i0], b.bbox[i0])
    return 0 < shift < width / 3 and overlap >= 0.5 * (a.bbox[i1] - a.bbox[i0])


def _join_pieces(elements: list[Element], widths: dict[float, float]) -> list[Element]:
    """One member drawn in pieces: its outline stops where another member crosses in front of it or a bracket
    covers it. Pieces in line (same direction, size and place across, shifted less than a third of the width)
    with a gap no wider than a member are one member."""
    channels = sorted((e for e in elements if e.kind == "channel"),
                      key=lambda e: (e.dir, e.size, e.bbox[1] if e.dir == "v" else e.bbox[0]))
    others = [e for e in elements if e.kind != "channel"]
    out: list[Element] = []
    for e in channels:
        w = widths.get(e.size) or min(widths.values())
        i0, i1, c0 = (0, 2, 1) if e.dir == "h" else (1, 3, 0)
        for prev in out:
            if prev.dir != e.dir or prev.size != e.size or abs(prev.bbox[c0] - e.bbox[c0]) >= w / 3:
                continue
            gap = e.bbox[i0] - prev.bbox[i1]
            if -w <= gap <= 1.2 * w:
                prev.bbox = [min(prev.bbox[0], e.bbox[0]), min(prev.bbox[1], e.bbox[1]),
                             max(prev.bbox[2], e.bbox[2]), max(prev.bbox[3], e.bbox[3])]
                break
        else:
            out.append(e)
    return out + others


def _drop_stubs(elements: list[Element], widths: dict[float, float]) -> list[Element]:
    """A bracket that sticks out past a member's side reads as a short band against that side. A piece no longer
    than two widths, lying along a longer member's face and within its span, is that bracket, not a member."""
    channels = [e for e in elements if e.kind == "channel"]

    def stub(e):
        w = widths.get(e.size) or min(widths.values())
        i0, i1, c0, c1 = (0, 2, 1, 3) if e.dir == "h" else (1, 3, 0, 2)
        if e.bbox[i1] - e.bbox[i0] > 2 * w:
            return False
        tol = 0.12 * w
        return any(m is not e and m.dir == e.dir and m.bbox[i1] - m.bbox[i0] > e.bbox[i1] - e.bbox[i0]
                   and m.bbox[i0] - tol <= e.bbox[i0] and e.bbox[i1] <= m.bbox[i1] + tol
                   and (abs(e.bbox[c0] - m.bbox[c1]) <= tol or abs(e.bbox[c1] - m.bbox[c0]) <= tol)
                   for m in channels)
    return [e for e in elements if not (e.kind == "channel" and stub(e))]


def _elements(black, widths: dict[float, float], plate_max, quads=()):
    """`widths`: member size (mm) -> its width as drawn (pt). Bigger members first: the lips and inner lines
    of a wide channel are never taken for a narrower one. `quads`: boxes drawn as one closed shape; a thin one
    is a plate."""
    h, v = _axis_lines(black)
    elements = []
    for size, channel_w in sorted(widths.items(), reverse=True):
        tol = 0.12 * channel_w if len(widths) == 1 else 0.08 * channel_w
        bigger = [e for e in elements if e.kind == "channel"]
        for lines, direction in ((h, "h"), (v, "v")):
            for c1, c2, lo, hi in _pairs(lines, channel_w - tol, channel_w + tol, 1.5):
                box = [lo, c1, hi, c2] if direction == "h" else [c1, lo, c2, hi]
                if any(_inside(box, e.bbox, tol) for e in bigger):
                    continue
                new = Element("channel", direction, box, size)
                if any(_over(new, e, channel_w) for e in elements if e.kind == "channel"):
                    continue
                # a bracket read before the member it sits on gives way to the member
                elements = [e for e in elements if not (e.kind == "channel" and _over(e, new, channel_w))]
                _add(elements, new, tol)
    elements = _drop_stubs(_join_pieces(elements, widths), widths)
    channels = [e for e in elements]
    tol = 0.12 * min(widths.values())
    for lines, cross, direction in ((h, v, "h"), (v, h, "v")):
        for band in _pairs(lines, 0.2, plate_max, 3.0):
            if not _closed(band, cross, 0.15):
                continue
            c1, c2, lo, hi = band
            box = [lo, c1, hi, c2] if direction == "h" else [c1, lo, c2, hi]
            if not any(_inside(box, e.bbox, tol) for e in channels):
                _add(elements, Element("plate", direction, box), 0.5)
    for box in quads:
        w, h = box[2] - box[0], box[3] - box[1]
        if 0.2 <= min(w, h) <= plate_max and max(w, h) >= 3 * min(w, h) and \
                not any(_inside(box, e.bbox, tol) for e in channels):
            _add(elements, Element("plate", "h" if w >= h else "v", list(box)), 0.5)
    return elements


def _fittings(black, elements, channel_w: float) -> list[list[float]]:
    """Boxes too thick to be plates (end clamps, cleats, base boxes) that sit on the end of exactly one
    channel. They tell which member carries the support's fixing, as plates do; they are not counted when
    types are matched, as the sheets draw them in many ways."""
    h, v = _axis_lines(black)
    channels = [e for e in elements if e.kind == "channel"]
    tol = 0.12 * channel_w
    out = []
    def cover(at, y0, y1):
        """How much of the box's height a line at x = at closes (a clamp's open end is closed only partly)."""
        return max((min(b, y1) - max(a, y0) for x, a, b in v if abs(x - at) <= 0.15), default=0) / (y1 - y0)

    for band in _pairs(h, PLATE_MAX_MM / CHANNEL_MM * channel_w, 6 * channel_w, 0.3):
        y0, y1, x0, x1 = band
        ends = sorted((cover(x0, y0, y1), cover(x1, y0, y1)))
        if ends[0] < 0.6 or ends[1] < 0.95:
            continue
        box = [x0, y0, x1, y1]
        if x1 - x0 > 6 * channel_w or any(_inside(box, e.bbox, tol) for e in elements):
            continue
        on = []
        for e in channels:
            if not (box[0] <= e.bbox[2] + tol and e.bbox[0] <= box[2] + tol and
                    box[1] <= e.bbox[3] + tol and e.bbox[1] <= box[3] + tol):
                continue
            i0, i1 = (0, 2) if e.dir == "h" else (1, 3)
            # over or beyond one end of the channel, not along its middle
            near_end = min(abs(box[i1] - e.bbox[i0]), abs(box[i0] - e.bbox[i1]), abs(box[i0] - e.bbox[i0]),
                           abs(box[i1] - e.bbox[i1]))
            on.append(near_end <= 2 * channel_w)
        if len(on) == 1 and on[0] and not any(_inside(f, box, tol) or _inside(box, f, tol) for f in out):
            out.append(box)
    return out


def rank(elements: list) -> dict[tuple[str, str], list]:
    """Elements of each kind+direction in reading order: left→right, then bottom→top
    (for horizontal ones: bottom→top, then left→right). The same order is used for DWG views."""
    groups: dict[tuple[str, str], list] = {}
    for e in elements:
        groups.setdefault((e.kind, e.dir), []).append(e)
    for (kind, direction), items in groups.items():
        def key(e):
            cx, cy = (e.bbox[0] + e.bbox[2]) / 2, (e.bbox[1] + e.bbox[3]) / 2
            return (round(cy, 1), round(cx, 1)) if direction == "h" else (round(cx, 1), round(cy, 1))
        items.sort(key=key)
    return groups


def _bounds(elements) -> list[float]:
    if not elements:
        return [math.inf, math.inf, math.inf, math.inf]
    return [min(e.bbox[0] for e in elements), min(e.bbox[1] for e in elements),
            max(e.bbox[2] for e in elements), max(e.bbox[3] for e in elements)]


def _box_dist(box, p) -> float:
    dx = max(box[0] - p[0], 0, p[0] - box[2])
    dy = max(box[1] - p[1], 0, p[1] - box[3])
    return math.hypot(dx, dy)


def _dimensions(red, arrows):
    """(axis, tip1, tip2, perp) for every red line with an arrowhead pointing along it at each end."""
    h, v = _axis_lines(red)
    dims = []
    for lines, axis in ((h, "x"), (v, "y")):
        for c, lo, hi in lines:
            tips = []
            for tip, (dx, dy), length in arrows:
                along, perp = (tip[0], tip[1]) if axis == "x" else (tip[1], tip[0])
                parallel = abs(dy if axis == "x" else dx) < 0.2
                reach = length + 1.0     # the tip may sit one arrow-length beyond the end of the line
                if parallel and abs(perp - c) <= 0.6 and lo - reach <= along <= hi + reach:
                    if not any(abs(along - t) < 0.3 for t in tips):
                        tips.append(along)
            if len(tips) == 2:
                tips.sort()
                if not any(d[0] == axis and abs(d[1] - tips[0]) < 0.3 and abs(d[2] - tips[1]) < 0.3
                           and abs(d[3] - c) < 0.6 for d in dims):
                    dims.append((axis, tips[0], tips[1], c))
    dims += _outside_arrows(arrows, dims)
    return dims, h, v


def _outside_arrows(arrows, dims) -> list:
    """A dimension too short for its arrows to fit between the extension lines is drawn with them outside,
    pointing in at each other, often with no line between. Two such arrows on one line, facing each other with
    no other arrow between them and not already part of a dimension, are one dimension (tips at the two edges)."""
    def along_perp(axis, p):
        return (p[0], p[1]) if axis == "x" else (p[1], p[0])

    def used(axis, a, c):
        return any(d[0] == axis and abs(d[3] - c) < 0.6 and (abs(d[1] - a) < 0.3 or abs(d[2] - a) < 0.3) for d in dims)

    found = []
    for axis in ("x", "y"):
        lying = []
        for tip, (dx, dy), length in arrows:
            if abs(dy if axis == "x" else dx) >= 0.2:
                continue
            a, c = along_perp(axis, tip)
            if not used(axis, a, c):
                lying.append((a, c, dx if axis == "x" else dy, length))
        for i, (a1, c1, s1, l1) in enumerate(lying):
            for a2, c2, s2, l2 in lying[i + 1:]:
                lo, hi = sorted((a1, a2))
                first, second = ((a1, s1), (a2, s2)) if a1 < a2 else ((a2, s2), (a1, s1))
                facing = first[1] > 0 and second[1] < 0          # the lower one points up/right, the upper one down/left
                between = any(lo + 0.3 < a < hi - 0.3 and abs(c - c1) <= 0.6 for a, c, _, _ in lying)
                if abs(c1 - c2) <= 0.6 and facing and not between and hi - lo <= 12 * max(l1, l2):
                    found.append((axis, lo, hi, (c1 + c2) / 2))
    return found


def _extension_foot(axis, tip, perp, red_h, red_v):
    """Foot of the extension line through a tip: its end farthest from the dimension line."""
    best = None
    lines = red_v if axis == "x" else red_h
    for c, lo, hi in lines:
        if abs(c - tip) <= 0.6 and lo - 0.6 <= perp <= hi + 0.6:
            foot = lo if abs(lo - perp) > abs(hi - perp) else hi
            if best is None or abs(foot - perp) > abs(best - perp):
                best = foot
    foot = best if best is not None else perp
    return (tip, foot) if axis == "x" else (foot, tip)


def _edge_for_tip(axis, tip, foot, elements, groups, tol):
    found = []
    i0, i1 = (0, 2) if axis == "x" else (1, 3)
    for e in elements:
        for side, coord in (("min", e.bbox[i0]), ("max", e.bbox[i1])):
            if abs(coord - tip) <= tol:
                found.append((round(abs(coord - tip) / TIP_STEP), e, side))
    if not found:
        return None
    across = "h" if axis == "y" else "v"
    # a channel along the arrow whose end butts against a channel across it, at the tip
    butting = {side for step, e, side in found if e.kind == "channel" and e.dir != across}
    candidates = [(step, 0 if e.kind == "channel" else 1,
                   0 if e.kind == "channel" and e.dir == across and ({"min": "max", "max": "min"}[side] in butting) else 1,
                   round(_box_dist(e.bbox, foot), 1), e, side) for step, e, side in found]
    # the edge the tip touches; where a channel's and a plate's edge lie together, the channel (the sheets
    # draw plates loosely, and the drawings' own dimensions run to the channel); where one channel's end butts
    # against another's face, that face (on a drawing the end may run on past it, the face is where the arrow
    # stops); then the element the extension line comes from
    *_, e, side = min(candidates, key=lambda c: c[:4])
    index = groups[(e.kind, e.dir)].index(e)
    return asdict(Edge(e.kind, e.dir, index, side))


# Views that show the same direction of the support: (view, axis) -> [(other view, its axis)].
SHARED_AXES = {
    ("front", "x"): [("top", "x")], ("top", "x"): [("front", "x")],
    ("front", "y"): [("side", "y")], ("side", "y"): [("front", "y")],
    ("side", "x"): [("top", "y")], ("top", "y"): [("side", "x")],
}
INFER_WINDOW = 0.15   # how far (as a share of the anchor's length) the matching edge may sit


def _extent(e, axis):
    return (e.bbox[0], e.bbox[2]) if axis == "x" else (e.bbox[1], e.bbox[3])


def _infer(dim: Dimension, view_elements: dict) -> Dimension | None:
    """A tip that lands on nothing in its own view (the element it measures to is not drawn there) is
    looked up in a view that shows the same direction: at the same relative position along the anchor
    element (the one the other tip lands on). The whole dimension is then measured in that view."""
    known_i = 0 if dim.edges[0] else 1
    known, lost_tip = dim.edges[known_i], dim.tips[1 - known_i]
    anchor = rank(view_elements.get(dim.view, [])).get((known["kind"], known["dir"]), [])[known["index"]]
    lo, hi = _extent(anchor, dim.axis)
    if hi - lo <= 0:
        return None
    r = (lost_tip - lo) / (hi - lo)
    for view2, axis2 in SHARED_AXES.get((dim.view, dim.axis), []):
        elements2 = view_elements.get(view2, [])
        groups2 = rank(elements2)
        dir2 = known["dir"] if axis2 == dim.axis else {"h": "v", "v": "h"}[known["dir"]]
        same = groups2.get((known["kind"], dir2), [])
        if known["index"] >= len(same):
            continue
        anchor2 = same[known["index"]]
        lo2, hi2 = _extent(anchor2, axis2)
        if hi2 - lo2 <= 0:
            continue
        best = None
        i0, i1 = (0, 2) if axis2 == "x" else (1, 3)
        for e in elements2:
            if e is anchor2:
                continue
            for side, coord in (("min", e.bbox[i0]), ("max", e.bbox[i1])):
                # a channel's face before a plate's: the sheets draw plates loosely
                key = (e.kind != "channel", abs((coord - lo2) / (hi2 - lo2) - r))
                if key[1] <= INFER_WINDOW and (best is None or key < best[0]):
                    best = (key, e, side)
        if best:
            _, e, side = best
            found = asdict(Edge(e.kind, e.dir, groups2[(e.kind, e.dir)].index(e), side, inferred=True))
            moved = dict(known, dir=dir2)
            edges = [moved, found] if known_i == 0 else [found, moved]
            what = "branch" if e.kind == "channel" else e.kind
            note = (f"the sheet does not show where {dim.letter} starts in the {dim.view} view; taken as the "
                    f"{'nearer' if side == ('max' if r > 0.5 else 'min') else 'farther'} face of the {what} "
                    f"seen in the {view2} view")
            return Dimension(dim.letter, view2, axis2, dim.tips, edges, note)
    return None


def _groups(segments, gap) -> list[list[int]]:
    """Indexes of the segments in each group whose bounding boxes come within `gap` of each other."""
    boxes = [[min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])] for a, b in segments]
    parent = list(range(len(boxes)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    order = sorted(range(len(boxes)), key=lambda i: boxes[i][0])
    for n, i in enumerate(order):
        for j in order[n + 1:]:
            if boxes[j][0] > boxes[i][2] + gap:
                break
            if boxes[j][1] <= boxes[i][3] + gap and boxes[i][1] <= boxes[j][3] + gap:
                parent[find(i)] = find(j)
    groups: dict[int, list[int]] = {}
    for i in range(len(boxes)):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def _seg_bounds(segments) -> list[float]:
    xs = [p[0] for s in segments for p in s]
    ys = [p[1] for s in segments for p in s]
    return [min(xs), min(ys), max(xs), max(ys)]


def _clusters(segments, gap):
    """Bounding boxes of the groups of segments that come within `gap` of each other."""
    return [_seg_bounds([segments[i] for i in g]) for g in _groups(segments, gap)]


def _labels_from_layout(black, channel_w):
    """Unlabelled views, named by this sheet's fixed layout: FRONT top-left, SIDE top-right, TOP below FRONT.
    Returns pseudo-labels placed just under each view, like real ones."""
    views = [g for g in _clusters(black, 1.5 * channel_w) if max(g[2] - g[0], g[3] - g[1]) > 2 * channel_w]
    views = sorted(views, key=lambda g: -(g[2] - g[0]) * (g[3] - g[1]))[:3]
    if len(views) < 2:
        return []
    bottom = min(views, key=lambda g: (g[1] + g[3]) / 2)
    upper = [g for g in views if g is not bottom and g[1] > bottom[3] - channel_w]
    named = []
    if len(views) == 3 and len(upper) == 2:
        upper.sort(key=lambda g: g[0])
        named = [("front", upper[0]), ("side", upper[1]), ("top", bottom)]
    elif len(views) == 2:
        left, right = sorted(views, key=lambda g: g[0])
        named = [("front", left), ("side", right)] if abs(left[1] - right[1]) < channel_w * 4 else \
            [("front", max(views, key=lambda g: g[1])), ("top", bottom)]
    return [(name, [g[0], g[1] - 2, g[2], g[1] - 1]) for name, g in named]


def sheet_sizes(pages: list[tuple[_Page, float]]) -> list[float]:
    """The member sizes a whole sheet uses: each configured size that a fair share of its long members have.
    `pages`: (page reader, drawing scale) for every page."""
    counts = Counter()
    for reader, scale in pages:
        counts.update(reader.size_counts(scale))
    if not counts:
        return [CHANNEL_MM]
    top = max(counts.values())
    return sorted(s for s, n in counts.items() if n >= SIZE_SHARE * top)


def read_template(page_reader: _Page, cell: pymupdf.Rect, letters: list[str], scale: float,
                  sizes: list[float] | None = None) -> Template:
    sizes = sizes or [CHANNEL_MM]
    widths = page_reader.member_widths(scale, sizes)
    # the smallest member sets every other tolerance, as the 41.3 mm strut did before sizes were told apart
    smallest = min(sizes)
    channel_w = widths[smallest]
    plate_max = PLATE_MAX_MM / smallest * channel_w
    quads = []
    black, red, arrows = page_reader.content(cell, quads)
    template = Template(sizes=list(sizes))

    # view labels in this cell
    labels = []
    words = [w for w in page_reader.words if cell.contains(pymupdf.Rect(w[:4]).tl)]
    for i, w in enumerate(words):
        name = VIEW_NAMES.get(w[4].upper())
        if name and i + 1 < len(words) and words[i + 1][4].upper() == "VIEW" and words[i + 1][5:7] == w[5:7]:
            suffix = words[i + 2][4] if i + 2 < len(words) and words[i + 2][5:7] == w[5:7] and len(words[i + 2][4]) == 1 else ""
            box = page_reader.rect(pymupdf.Rect(w[:4]) | pymupdf.Rect(words[i + 1][:4]))
            labels.append((name + (f"-{suffix.lower()}" if suffix else ""), box))
    if not labels:
        labels = _labels_from_layout(black, channel_w)
        if not labels:
            template.problems.append("no FRONT / SIDE / TOP VIEW labels found")
            return template

    def nearest_view(p):
        def score(item):
            _, (x0, y0, x1, y1) = item
            dx = max(x0 - p[0], 0, p[0] - x1)
            above = p[1] - y1           # > 0 when the label is below the point (labels sit under views)
            dy = above if above >= 0 else 3 * -above + 50
            return math.hypot(dx, dy)
        return min(labels, key=score)[0]

    # A view's lines touch one another, so each connected drawing goes to one view as a whole, by its bottom
    # middle (view titles sit under their views). Line by line, the top of a tall upright can sit nearer the
    # next view's title than its own.
    per_view: dict[str, list] = {}
    for group in _groups(black, VIEW_GAP * channel_w):
        segs = [black[i] for i in group]
        x0, y0, x1, _ = _seg_bounds(segs)
        per_view.setdefault(nearest_view(((x0 + x1) / 2, y0)), []).extend(segs)
    # each quad goes to the view whose lines it sits among
    bounds = {name: _seg_bounds(segs) for name, segs in per_view.items()}
    view_quads: dict[str, list] = {}
    for q in quads:
        centre = ((q[0] + q[2]) / 2, (q[1] + q[3]) / 2)
        near = min(bounds, key=lambda n: _box_dist(bounds[n], centre), default=None)
        if near is not None and _box_dist(bounds[near], centre) <= VIEW_GAP * channel_w:
            view_quads.setdefault(near, []).append(q)
    view_elements = {}
    for name, segs in per_view.items():
        elements = _elements(segs, widths, plate_max, view_quads.get(name, ()))
        view_elements[name] = elements
        template.views[name] = [asdict(e) for e in elements]
        fittings = _fittings(segs, elements, channel_w)
        if fittings:
            template.fittings[name] = fittings

    dims, red_h, red_v = _dimensions(red, arrows)
    # letters on the sheet, nearest dimension line wins (each line takes one letter)
    letter_words = [w for w in words if w[4].rstrip("*") in letters and len(w[4].rstrip("*")) == 1]
    pairs = []
    for w in letter_words:
        cx, cy = page_reader.pt(((w[0] + w[2]) / 2, (w[1] + w[3]) / 2))
        for k, (axis, t1, t2, c) in enumerate(dims):
            seg_lo, seg_hi = (t1, t2)
            along, perp = (cx, cy) if axis == "x" else (cy, cx)
            d_along = max(seg_lo - along, 0, along - seg_hi)
            pairs.append((math.hypot(d_along, perp - c), w[4].rstrip("*"), k, w))
    used_letters, used_dims = set(), set()
    for dist, letter, k, w in sorted(pairs, key=lambda p: p[:3]):
        if letter in used_letters or k in used_dims or dist > 4 * channel_w:
            continue
        used_letters.add(letter)
        used_dims.add(k)
        axis, t1, t2, c = dims[k]
        mid = ((t1 + t2) / 2, c) if axis == "x" else (c, (t1 + t2) / 2)
        labelled = nearest_view(mid)

        def edges_in(view):
            elements = view_elements.get(view, [])
            groups = rank(elements)
            return [_edge_for_tip(axis, t, _extension_foot(axis, t, c, red_h, red_v), elements, groups, 0.6)
                    for t in (t1, t2)]

        # the dimension belongs to the view whose parts its arrow tips land on; the view titles decide a tie
        # (a dimension drawn high above its view can sit nearer another view's title)
        found = {v: edges_in(v) for v in view_elements}
        view = max(found, key=lambda v: (sum(e is not None for e in found[v]), v == labelled,
                                         -_box_dist(_bounds(view_elements[v]), mid)), default=labelled)
        edges = found.get(view) or edges_in(view)
        ends = [(t1, c), (t2, c)] if axis == "x" else [(c, t1), (c, t2)]
        line = [v for p in ends for v in page_reader.unpt(p)]
        dim = Dimension(letter, view, axis, [t1, t2], edges, mark={"line": line, "label": list(w[:4])})
        if edges.count(None) == 1:
            dim = _infer(dim, view_elements) or dim
            dim.mark = dim.mark or {"line": line, "label": list(w[:4])}
        template.dims.append(asdict(dim))
    for letter in letters:
        if letter not in used_letters:
            template.problems.append(f"{letter}: no dimension line found for it")
            word = next((w for w in letter_words if w[4].rstrip("*") == letter), None)
            if word:
                template.labels[letter] = list(word[:4])
    for d in template.dims:
        if None in d["edges"]:
            template.problems.append(f"{d['letter']}: an arrow tip does not land on a channel or plate edge")
    template.dims.sort(key=lambda d: d["letter"])
    return template
