"""Lines a drawing's views up with a type sheet's views.

The sheet's view names are a drafter's choice, and on some sheets they differ from the drawing's: on the
external sheet, Type 1's "SIDE VIEW" is what the drawing calls its top view, and its other two views are
the drawing's turned by 90 degrees. So a drawing's views may be matched to the sheet's in any order and
any of the eight ways a view can lie (turned or mirrored). The sheet's own names and orientation are
used whenever they fit; another arrangement only when they don't, and with the fewest changes.
"""
from collections import Counter
from dataclasses import dataclass, replace
from itertools import permutations, product
from types import SimpleNamespace

from ..sheet_reader import Element, rank
from .drawing import Analysis, ViewAnalysis

MAIN_VIEWS = ("front", "side", "top")
FLIP = {"h": "v", "v": "h"}


@dataclass(frozen=True)
class Turn:
    """New x and y from a view's own: swapped or not, then each multiplied by +1 or -1."""
    swap: bool = False
    sx: int = 1
    sy: int = 1

    def point(self, p):
        x, y = (p[1], p[0]) if self.swap else (p[0], p[1])
        return (self.sx * x, self.sy * y)

    def box(self, b):
        (x0, y0), (x1, y1) = self.point((b[0], b[1])), self.point((b[2], b[3]))
        return [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)]

    def back(self, axis: str, value: float) -> tuple[str, float]:
        """A coordinate along a turned axis, as the view's own axis and coordinate."""
        sign = self.sx if axis == "x" else self.sy
        return ({"x": "y", "y": "x"}[axis] if self.swap else axis), value * sign

    @property
    def plain(self) -> bool:
        return not self.swap and self.sx == 1 and self.sy == 1


PLAIN = Turn()


def turns(swap: bool) -> list[Turn]:
    """The four ways a view can lie that keep (or trade) its axes; the unmirrored one first."""
    return [Turn(swap, sx, sy) for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1))]


class TurnedView:
    """A drawing view seen through a Turn, under the sheet's name for it."""

    def __init__(self, view: ViewAnalysis, turn: Turn, name: str):
        self.name, self.source, self.turn = name, view, turn
        self.members = view.members
        self.dimensions = [SimpleNamespace(props={**e.props, **{k: turn.point(e.props[k]) for k in ("ext1", "ext2")
                                                               if e.props.get(k)}}) for e in view.dimensions]
        xs, ys = view.coords.get("x", []), view.coords.get("y", [])
        new_x, new_y = (ys, xs) if turn.swap else (xs, ys)
        self.coords = {"x": [turn.sx * c for c in new_x], "y": [turn.sy * c for c in new_y]}

    def elements(self, sizes=None) -> list[Element]:
        return [Element(e.kind, FLIP[e.dir] if self.turn.swap else e.dir, self.turn.box(e.bbox), e.size)
                for e in self.source.elements(sizes)]


@dataclass
class Arrangement:
    score: int                                  # 2: channels and plates match; 1: channels only
    views: dict[str, tuple[str, bool]]          # sheet view -> (drawing view, axes swapped)
    changes: int                                # views renamed or turned; 0 = as the sheet names them

    def describe(self) -> str:
        parts = []
        for sheet_view, (dwg_view, swap) in sorted(self.views.items()):
            if sheet_view != dwg_view or swap:
                parts.append(f"the sheet's {sheet_view} view is the drawing's {dwg_view} view"
                             + (" turned 90°" if swap else ""))
        return "; ".join(parts)


def _counts(elements, kind: str, swap: bool) -> Counter:
    from .measure import _counts as counts   # one definition of what is compared
    if not swap:
        return counts(elements, kind)
    return counts([Element(e.kind, FLIP[e.dir], e.bbox, e.size) for e in elements], kind)


def best_arrangement(template: dict, analysis: Analysis, sizes: list[float]) -> Arrangement | None:
    found = arrangements(template, analysis, sizes)
    return found[0] if found else None


def arrangements(template: dict, analysis: Analysis, sizes: list[float]) -> list[Arrangement]:
    """Every way the drawing's views fit the sheet's, the best first: channels and plates before channels
    only, then the fewest views renamed or turned."""
    sheet_views = [v for v in template.get("views", {}) if v in MAIN_VIEWS]
    dwg_views = [v for v in MAIN_VIEWS if v in analysis.views]
    if not sheet_views or len(dwg_views) < len(sheet_views):
        return []
    own = {v: analysis.views[v].elements(sizes) for v in dwg_views}
    counts = {(v, swap, kind): _counts(own[v], kind, swap) for v in dwg_views for swap in (False, True)
              for kind in ("channel", "plate")}
    sheet = {v: (_counts(template["views"][v], "channel", False), _counts(template["views"][v], "plate", False))
             for v in sheet_views}
    found = []
    for chosen in permutations(dwg_views, len(sheet_views)):
        for swaps in product((False, True), repeat=len(sheet_views)):
            pairs = list(zip(sheet_views, chosen, swaps))
            if any(counts[(d, s, "channel")] != sheet[v][0] for v, d, s in pairs):
                continue
            score = 2 if all(counts[(d, s, "plate")] == sheet[v][1] for v, d, s in pairs) else 1
            changes = sum((v != d) + s for v, d, s in pairs)
            found.append(Arrangement(score, {v: (d, s) for v, d, s in pairs}, changes))
    return sorted(found, key=lambda a: (-a.score, a.changes))


def sheet_joints(elements: list[dict]) -> tuple[int, int]:
    """(T, L) joints between a sheet view's channels, as analyze.topology finds them on a drawing: a branch whose
    end meets another channel's face away from its ends is a T, at an end a corner (L). The sheets break a
    channel's outline where a corner bracket covers it, so a branch up to two widths past the end still meets it."""
    channels = [e for e in elements if e["kind"] == "channel"]
    t, corners = 0, set()
    for i, main in enumerate(channels):
        for j, branch in enumerate(channels):
            if main["dir"] == branch["dir"]:
                continue
            m, b = main["bbox"], branch["bbox"]
            i0, i1, c0, c1 = (0, 2, 1, 3) if main["dir"] == "h" else (1, 3, 0, 2)
            w = m[c1] - m[c0]
            tol = 0.25 * w
            meets = abs(b[c0] - m[c1]) <= tol or abs(b[c1] - m[c0]) <= tol
            centre = (b[i0] + b[i1]) / 2
            if not meets or not m[i0] - 2 * w <= centre <= m[i1] + 2 * w:
                continue
            # within a width of an end, as on the drawings (analyze.topology)
            if centre <= m[i0] + 1.05 * w or centre >= m[i1] - 1.05 * w:
                corners.add(frozenset((i, j)))
            else:
                t += 1
    return t, len(corners)


def joints_agreement(template: dict, analysis: Analysis, arrangement: Arrangement) -> int:
    """How many of the sheet's views have the same T and L joints as the drawing's view lined up with them."""
    agree = 0
    for sheet_view, (dwg_view, _) in arrangement.views.items():
        sig = analysis.views[dwg_view].signature
        agree += sheet_joints(template["views"].get(sheet_view, [])) == (sig.get("T", 0), sig.get("L", 0))
    return agree


def layout_agreement(sheet_elements: list[dict], dwg_elements: list[Element]) -> int:
    """How well a view's parts sit the same way round as on the sheet: for every two parts of different kinds
    or directions, +1 when one lies left of / below the other on both, -1 when the other way round; and for
    every two channels, +1 when the longer one is the same on both, -1 when not."""
    def centres(elements):
        out = {}
        for key, items in rank(elements).items():
            for i, e in enumerate(items):
                out[(key, i)] = ((e.bbox[0] + e.bbox[2]) / 2, (e.bbox[1] + e.bbox[3]) / 2,
                                 max(e.bbox[2] - e.bbox[0], e.bbox[3] - e.bbox[1]))
        return out, elements

    sheet, sheet_els = centres([Element(e["kind"], e["dir"], e["bbox"], e.get("size", 0.0)) for e in sheet_elements])
    dwg, dwg_els = centres(dwg_elements)
    common = [k for k in sheet if k in dwg]

    def span(els, i):
        return max((max(e.bbox[i + 2] for e in els) - min(e.bbox[i] for e in els)), 1e-9) if els else 1.0

    score = 0
    for n, a in enumerate(common):
        for b in common[n + 1:]:
            if a[0][0] == "channel" and b[0][0] == "channel":
                ls, ld = sheet[a][2] - sheet[b][2], dwg[a][2] - dwg[b][2]
                if abs(ls) > 0.15 * max(sheet[a][2], sheet[b][2]) and abs(ld) > 0.15 * max(dwg[a][2], dwg[b][2]):
                    score += 1 if (ls > 0) == (ld > 0) else -1
            if a[0] == b[0]:
                continue          # parts of one kind and direction are paired by their order already
            for i in (0, 1):
                ds = sheet[a][i] - sheet[b][i]
                dd = dwg[a][i] - dwg[b][i]
                if abs(ds) > 0.05 * span(sheet_els, i) and abs(dd) > 0.05 * span(dwg_els, i):
                    score += 1 if (ds > 0) == (dd > 0) else -1
    return score


TOUCH = 0.1    # how near (as a share of the thinnest channel's width) a plate must be to touch a channel


def _touched(elements, extra_boxes=()) -> set:
    """The channels (kind+direction and rank) that carry a plate or fitting of their own: one touching that
    channel and no other (a cleat in a corner touches both and tells nothing)."""
    groups = rank(elements)
    channels = [((key, i), e) for key, items in groups.items() if key[0] == "channel" for i, e in enumerate(items)]
    boxes = [e.bbox for key, items in groups.items() if key[0] == "plate" for e in items] + list(extra_boxes)
    if not channels or not boxes:
        return set()
    tol = TOUCH * min(min(e.bbox[2] - e.bbox[0], e.bbox[3] - e.bbox[1]) for _, e in channels)

    def touch(a, b):
        return a[0] <= b[2] + tol and b[0] <= a[2] + tol and a[1] <= b[3] + tol and b[1] <= a[3] + tol

    out = set()
    for box in boxes:
        on = [key for key, c in channels if touch(c.bbox, box)]
        if len(on) == 1:
            out.add(on[0])
    return out


def contact_agreement(sheet_elements: list[dict], dwg_elements: list[Element], sheet_fittings=()) -> int:
    """Whether the plates sit on the same channels as on the sheet: +1 for each channel carrying a plate on
    both, -1 for each carrying one on one only. Which member carries the end plate or bracket does not change
    when a view is turned or mirrored, so it tells apart turns that the channels alone can't (an L of two
    channels looks the same turned 90 degrees). `sheet_fittings`: the sheet's end clamps and boxes, which
    count as plates here. 0 when either has no plate on a channel."""
    sheet = _touched([Element(e["kind"], e["dir"], e["bbox"], e.get("size", 0.0)) for e in sheet_elements],
                     sheet_fittings)
    dwg = _touched(dwg_elements)
    if not sheet or not dwg:
        return 0
    return len(sheet & dwg) - len(sheet ^ dwg)


def arranged(analysis: Analysis, arrangement: Arrangement, chosen: dict[str, Turn] | None = None) -> Analysis:
    """The drawing with its views renamed and turned to the sheet's. `chosen`: the turn for each sheet view
    (default: the unmirrored one with the arrangement's swap)."""
    views = {}
    for sheet_view, (dwg_view, swap) in arrangement.views.items():
        turn = (chosen or {}).get(sheet_view) or turns(swap)[0]
        view = analysis.views[dwg_view]
        views[sheet_view] = view if turn.plain and sheet_view == dwg_view else TurnedView(view, turn, sheet_view)
    return replace(analysis, views=views)
