"""Matches a DWG to the types on the sheet and measures each letter exactly as the sheet shows it.

A type's template (read from the PDF by sheet_reader) lists, per view, its channels and plates, and
for each letter the two edges its arrows point at, e.g. "top view, along x: plate #1 right face to
horizontal channel #1 right end". The DWG view has the same elements; ranked the same way, the
same edges are found and the distance between them is the letter's value.
"""
from collections import Counter
from dataclasses import dataclass, field

from ..sheet_reader import SHARED_AXES, member_size, rank
from .arrange import (Arrangement, arranged, arrangements, best_arrangement, contact_agreement, layout_agreement,
                      turns)
from .drawing import Analysis, ViewAnalysis

MAIN_VIEWS = ("front", "side", "top")


@dataclass
class Measured:
    letter: str
    view: str
    axis: str
    c1: float = 0.0                 # edge coordinates in the DWG view (drawing units)
    c2: float = 0.0
    value_mm: float | None = None
    inferred: bool = False          # one edge is not drawn where the sheet's arrow points (see note)
    note: str = ""
    problem: str = ""               # why it could not be measured
    loose: bool = False             # a plate edge found by where it sits, not by count (see _same_spot)
    checks: list = field(default_factory=list)   # [[what, agrees], ...]
    turned: str = ""                # how the views were renamed or turned to put the plates where the sheet has them


def _counts(elements, kind: str) -> Counter:
    """(kind, direction) counts for DWG elements (objects) or sheet elements (dicts); channels by size too."""
    def key(e):
        k, d = (e["kind"], e["dir"]) if isinstance(e, dict) else (e.kind, e.dir)
        return (k, d, round(member_size(e), 1)) if k == "channel" else (k, d)
    return Counter(k for k in map(key, elements) if k[0] == kind)


def sizes_of(template: dict) -> list[float]:
    """The member sizes the template's sheet uses (41.3 mm strut for libraries read before sizes)."""
    return template.get("sizes") or [member_size({})]


def can_match(template: dict) -> bool:
    """Every support has channels: a sheet picture without any in its main views cannot be matched."""
    views = template.get("views", {})
    return any(e["kind"] == "channel" for v in views if v in MAIN_VIEWS for e in views[v])


def shape_key(template: dict) -> tuple:
    """What matching compares: per main view, the channels and plates by direction.
    Two types with the same key can't be told apart from a drawing."""
    views = template.get("views", {})
    return tuple(sorted((v, tuple(sorted(_counts(views[v], "channel").items())), tuple(sorted(_counts(views[v], "plate").items())))
                        for v in views if v in MAIN_VIEWS))


def match(template: dict, analysis: Analysis) -> Arrangement | None:
    """How the drawing's views line up with the sheet's (see arrange.py), or None when they can't: some view's
    channels differ from the sheet's in every arrangement."""
    if not can_match(template) or not any(view.members for view in analysis.views.values()):
        return None
    return best_arrangement(template, analysis, sizes_of(template))


def match_score(template: dict, analysis: Analysis) -> int | None:
    """None when the drawing's channels differ from the sheet's; otherwise 2 when the plates match too and
    1 when only the channels do (plates are drawn loosely on the sheets)."""
    found = match(template, analysis)
    return found.score if found else None


LOOSE = "loose"     # an edge found by position, not by count: the value then needs the drawing's own proof
SPOT_TOL = 0.2      # how far (as a share of the channels' extent) a plate may sit from the sheet's spot


def _frame(elements) -> list[float]:
    """The channels' extent in a view (all elements' when the view has no channels)."""
    pool = [e for e in elements if e.kind == "channel"] or list(elements)
    return [min(e.bbox[0] for e in pool), min(e.bbox[1] for e in pool),
            max(e.bbox[2] for e in pool), max(e.bbox[3] for e in pool)]


def _same_spot(template_view: list[dict], edge: dict, dwg_elements) -> object | None:
    """The drawing's plate at the same place, relative to the view's channels, as the sheet's plate the edge
    is on. Plates are drawn loosely on the sheets, so their count often differs from the drawing's; where a
    plate sits (at which end, on which side) does not."""
    from ..sheet_reader import Element
    sheet = [Element(e["kind"], e["dir"], e["bbox"], e.get("size", 0.0)) for e in template_view]
    target = rank(sheet).get((edge["kind"], edge["dir"]), [])
    if edge["index"] >= len(target):
        return None
    candidates = [e for e in dwg_elements if (e.kind, e.dir) == (edge["kind"], edge["dir"])]
    if not candidates or not any(e.kind == "channel" for e in dwg_elements):
        return None

    def spot(e, frame):
        w, h = max(frame[2] - frame[0], 1e-9), max(frame[3] - frame[1], 1e-9)
        return ((e.bbox[0] + e.bbox[2]) / 2 - frame[0]) / w, ((e.bbox[1] + e.bbox[3]) / 2 - frame[1]) / h

    want = spot(target[edge["index"]], _frame(sheet))
    frame = _frame(dwg_elements)
    dist, best = min(((abs(spot(e, frame)[0] - want[0]) + abs(spot(e, frame)[1] - want[1]), i)
                      for i, e in enumerate(candidates)), default=(None, None))
    if dist is None or dist > SPOT_TOL:
        return None
    # a second plate about as near makes the choice a guess
    if sum(1 for e in candidates if abs(spot(e, frame)[0] - want[0]) + abs(spot(e, frame)[1] - want[1]) <= dist + 0.05) > 1:
        return None
    return candidates[best]


def _edge_coord(view: ViewAnalysis, template_view: list[dict], edge: dict, axis: str,
                sizes: list[float]) -> tuple[float | None, str]:
    elements = view.elements(sizes)
    groups = rank(elements)
    key = (edge["kind"], edge["dir"])
    sheet_count = sum(1 for e in template_view if (e["kind"], e["dir"]) == key)
    have = groups.get(key, [])
    what = f"{'horizontal' if edge['dir'] == 'h' else 'vertical'} {edge['kind']}"
    if len(have) != sheet_count:
        element = _same_spot(template_view, edge, elements) if edge["kind"] == "plate" else None
        if element is None:
            return None, f"the sheet shows {sheet_count} {what}(s) in the {view.name} view, the drawing {len(have)}"
        lo, hi = (element.bbox[0], element.bbox[2]) if axis == "x" else (element.bbox[1], element.bbox[3])
        return (lo if edge["side"] == "min" else hi), LOOSE
    element = have[edge["index"]]
    lo, hi = (element.bbox[0], element.bbox[2]) if axis == "x" else (element.bbox[1], element.bbox[3])
    return (lo if edge["side"] == "min" else hi), ""


def _whole_member(view: ViewAnalysis, template_view: list[dict], dim: dict, coords: list[float],
                  sizes: list[float]) -> list[float]:
    """An arrow that starts on the support's outline and runs along a member to that member's far end
    measures the member in full: where the member sticks out a little past the outline on the drawing (by
    less than its width), the arrow starts at the member's own end."""
    axis, edges = dim["axis"], dim["edges"]
    along = "h" if axis == "x" else "v"
    groups = rank(view.elements(sizes))
    out = list(coords)
    for i in (0, 1):
        edge, other = edges[i], edges[1 - i]
        if not (edge["kind"] == other["kind"] == "channel" and other["dir"] == along
                and _on_outline(template_view, edge, axis)):
            continue
        members = groups.get(("channel", along), [])
        sheet_count = sum(1 for e in template_view if (e["kind"], e["dir"]) == ("channel", along))
        if len(members) != sheet_count or other["index"] >= len(members):
            continue
        m = members[other["index"]]
        lo, hi = (m.bbox[0], m.bbox[2]) if axis == "x" else (m.bbox[1], m.bbox[3])
        width = min(m.bbox[2] - m.bbox[0], m.bbox[3] - m.bbox[1])
        end = lo if edge["side"] == "min" else hi
        if 0 < (coords[i] - end if edge["side"] == "min" else end - coords[i]) <= width:
            out[i] = end
    return out


def _on_outline(template_view: list[dict], edge: dict, axis: str) -> bool:
    """The sheet's edge is on the outline of the view's channels (nothing lies beyond it on that side)."""
    from ..sheet_reader import Element
    sheet = [Element(e["kind"], e["dir"], e["bbox"], e.get("size", 0.0)) for e in template_view]
    group = rank(sheet).get((edge["kind"], edge["dir"]), [])
    if edge["index"] >= len(group):
        return False
    i = (0 if axis == "x" else 1) + (0 if edge["side"] == "min" else 2)
    channels = [e for e in sheet if e.kind == "channel"]
    width = min(min(e.bbox[2] - e.bbox[0], e.bbox[3] - e.bbox[1]) for e in channels)
    return abs(group[edge["index"]].bbox[i] - _frame(sheet)[i]) <= 0.05 * width


FLIPS = {(-1, 1): "mirrored left to right", (1, -1): "upside down", (-1, -1): "turned round 180°"}


def measure(template: dict, analysis: Analysis) -> list[Measured]:
    """Every letter of the template measured on the drawing. When the drawing's views line up with the sheet's
    only renamed or turned, each turned view is tried every way it can lie (mirrored or not), keeping the one
    whose values the drawing's own dimensions confirm; values are then given in the drawing's own views."""
    first = match(template, analysis)
    lined = lined_up(template, analysis, first)
    if lined is None:
        return _measure(template, analysis)
    arrangement, chosen = lined
    results = _measure(template, arranged(analysis, arrangement, chosen))
    if arrangement.changes and not first.changes:
        for m in results:
            m.turned = arrangement.describe()
    elif not arrangement.changes:
        flipped = "; ".join(f"the drawing's {v} view is drawn {FLIPS[(t.sx, t.sy)]}"
                            for v, t in sorted(chosen.items()) if not t.plain)
        for m in results:
            m.turned = flipped
    for m in results:
        if m.view not in arrangement.views:
            continue
        dwg_view = arrangement.views[m.view][0]
        if m.value_mm is not None:
            turn = chosen[m.view]
            axis, c1 = turn.back(m.axis, m.c1)
            _, c2 = turn.back(m.axis, m.c2)
            m.axis, (m.c1, m.c2) = axis, sorted((c1, c2))
        m.view = dwg_view
    return results


# ---------- the views lined up by hand (the review's fix screen) ----------
# A line-up: sheet view -> (drawing view, Turn). It says which of the drawing's views is which of the sheet's,
# and how it lies: turned 90° (swap), mirrored left-right (sx = -1), upside down (sy = -1).

def _as_arrangement(views: dict) -> tuple[Arrangement, dict]:
    arrangement = Arrangement(0, {s: (d, t.swap) for s, (d, t) in views.items()},
                              sum((s != d) + t.swap for s, (d, t) in views.items()))
    return arrangement, {s: t for s, (_, t) in views.items()}


def measure_with(template: dict, analysis: Analysis, views: dict) -> list[Measured]:
    """Every letter measured with the views lined up as given; values in the drawing's own views."""
    arrangement, chosen = _as_arrangement(views)
    results = _measure(template, arranged(analysis, arrangement, chosen))
    for m in results:
        if m.view not in views:
            continue
        dwg_view, turn = views[m.view]
        if m.value_mm is not None:
            axis, c1 = turn.back(m.axis, m.c1)
            _, c2 = turn.back(m.axis, m.c2)
            m.axis, (m.c1, m.c2) = axis, sorted((c1, c2))
        m.view = dwg_view
    return results


def current_line_up(template: dict, analysis: Analysis) -> dict:
    """How the tool lines the drawing's views up with the sheet's when it measures (see measure)."""
    first = match(template, analysis)
    lined = lined_up(template, analysis, first)
    if lined:
        arrangement, chosen = lined
        return {s: (d, chosen[s]) for s, (d, _) in arrangement.views.items()}
    views = [v for v in template.get("views", {}) if v in MAIN_VIEWS]
    if first:
        return {s: (d, turns(swap)[0]) for s, (d, swap) in first.views.items()}
    return {v: (v, turns(False)[0]) for v in views if v in analysis.views}


def line_up_fits(template: dict, analysis: Analysis, views: dict) -> list[str]:
    """Why the views lined up this way don't show the sheet's channels ([] when they do)."""
    sizes = sizes_of(template)
    why = []
    for sheet_view, (dwg_view, turn) in views.items():
        if dwg_view not in analysis.views:
            why.append(f"the drawing has no {dwg_view} view")
            continue
        own = analysis.views[dwg_view].elements(sizes)
        if turn.swap:
            own = [type(e)(e.kind, {"h": "v", "v": "h"}[e.dir], e.bbox, e.size) for e in own]
        want = _counts(template["views"].get(sheet_view, []), "channel")
        have = _counts(own, "channel")
        if want != have:
            why.append(f"the sheet's {sheet_view} view has {sum(want.values())} channel(s) "
                       f"({_describe(want)}), the drawing's {dwg_view} view as lined up has "
                       f"{sum(have.values())} ({_describe(have)})")
    return why


def _describe(counts: Counter) -> str:
    words = {"h": "across", "v": "up"}
    return ", ".join(f"{n} {words[k[1]]}" for k, n in sorted(counts.items())) or "none"


def solve_line_up(template: dict, analysis: Analysis, wanted: dict) -> dict | None:
    """The line-up under which the sheet's arrows measure each wanted letter between exactly the given edges
    (`wanted`: letter -> (drawing view, axis, c1, c2)); among those, the one that measures the most letters,
    then the one closest to the sheet's own names. None when no line-up does."""
    tol = 2 * analysis.tol_units
    best = None
    for arrangement in arrangements(template, analysis, sizes_of(template)):
        views = {}
        for sheet_view, (dwg_view, swap) in arrangement.views.items():
            mine = {l: w for l, w in wanted.items() if w[0] == dwg_view}
            pick = None
            for turn in turns(swap):
                trial = {**{s: (d, turns(sw)[0]) for s, (d, sw) in arrangement.views.items()}, sheet_view: (dwg_view, turn)}
                got = {m.letter: m for m in measure_with(template, analysis, trial) if m.view == dwg_view}
                ok = all(l in got and got[l].value_mm is not None and got[l].axis == w[1]
                         and abs(got[l].c1 - w[2]) <= tol and abs(got[l].c2 - w[3]) <= tol for l, w in mine.items())
                # of the ways that put the wanted letters there, the one that measures most of the view's letters
                score = sum(m.value_mm is not None for m in got.values())
                if ok and (pick is None or score > pick[0]):
                    pick = (score, turn)
            if pick is None:
                break
            views[sheet_view] = (dwg_view, pick[1])
        else:
            if any(w[0] not in {d for d, _ in views.values()} for w in wanted.values()):
                continue
            measured = sum(m.value_mm is not None for m in measure_with(template, analysis, views))
            key = (measured, -arrangement.changes)
            if best is None or key > best[0]:
                best = (key, views)
    return best[1] if best else None


def lined_up(template: dict, analysis: Analysis, first: Arrangement | None = None) -> tuple[Arrangement, dict] | None:
    """How the drawing's views are lined up with the sheet's to measure it: the arrangement and each sheet
    view's turn. None when its views are measured as named (or it fits no arrangement)."""
    first = first or match(template, analysis)
    if first is None:
        return None
    if first.changes == 0 and not _plates_elsewhere(template, analysis, first):
        # views as named, but one may still be drawn the other way up or mirrored
        chosen, _ = _turned(template, analysis, first, every_way=True)
        return None if all(t.plain for t in chosen.values()) else (first, chosen)
    # which channels the plates sit on, then the layout, decide between arrangements before the plates' count
    # does: plates are drawn loosely on the sheets
    best = None
    for arrangement in arrangements(template, analysis, sizes_of(template)):
        chosen, key = _turned(template, analysis, arrangement)
        key = (*key[:4], arrangement.score, key[4])
        if best is None or key > best[0]:
            best = (key, arrangement, chosen)
    return best[1], best[2]


def _plates_elsewhere(template: dict, analysis: Analysis, arrangement: Arrangement) -> bool:
    """The drawing's views fit the sheet's as named, but its plates sit on other members than the sheet's:
    the support may be drawn turned (an L of two channels fits either way round)."""
    sizes, views = sizes_of(template), arranged(analysis, arrangement).views
    return sum(contact_agreement(template["views"].get(v, []), views[v].elements(sizes),
                                 template.get("fittings", {}).get(v, [])) for v in arrangement.views) < 0


def _turned(template: dict, analysis: Analysis, arrangement: Arrangement, every_way: bool = False) -> tuple[dict, tuple]:
    """How each renamed or turned view lies best, and how good the whole arrangement then is: the plates on the
    same channels as on the sheet, then the parts and their lengths laid out as on the sheet decide; the
    drawing's own dimensions break ties. A view kept as named is tried only as it lies, unless `every_way`;
    on a tie the way it lies wins."""
    sizes = sizes_of(template)
    chosen = {v: turns(swap)[0] for v, (_, swap) in arrangement.views.items()}
    total = [0, 0, 0, 0]
    for view in sorted(chosen):
        as_named = arrangement.views[view] == (view, False)
        options = [chosen[view]] if as_named and not every_way else turns(arrangement.views[view][1])
        best = None
        for turn in options:
            trial_view = arranged(analysis, arrangement, {**chosen, view: turn})
            here = [m for m in _measure(template, trial_view) if m.view == view and m.value_mm is not None]
            sheet_view, dwg_elements = template["views"].get(view, []), trial_view.views[view].elements(sizes)
            fittings = template.get("fittings", {}).get(view, [])
            key = (contact_agreement(sheet_view, dwg_elements, fittings), layout_agreement(sheet_view, dwg_elements),
                   sum(any(ok for _, ok in m.checks) for m in here), len(here))
            if best is None or key > best[0]:
                best = (key, turn)
        chosen[view] = best[1]
        total = [t + k for t, k in zip(total, best[0])]
    return chosen, (*total, -arrangement.changes)


def _measure(template: dict, analysis: Analysis) -> list[Measured]:
    results = []
    for dim in template.get("dims", []):
        m = Measured(dim["letter"], dim["view"], dim["axis"], note=dim.get("note", ""))
        view = analysis.views.get(dim["view"])
        if view is None or None in dim["edges"]:
            m.problem = ("the sheet does not show which edges it is measured between" if view else
                         f"the drawing has no {dim['view']} view")
            results.append(m)
            continue
        coords = []
        for edge in dim["edges"]:
            c, why = _edge_coord(view, template["views"].get(dim["view"], []), edge, dim["axis"], sizes_of(template))
            if c is None:
                m.problem = why
                break
            m.loose |= why == LOOSE
            coords.append(c)
        inferred = any(e.get("inferred") for e in dim["edges"])
        if not m.problem and not inferred:
            coords = _whole_member(view, template["views"].get(dim["view"], []), dim, coords, sizes_of(template))
        # the sheet's first arrow tip is the lower one; its edge must be the lower one on the drawing too, or the
        # drawing's parts are not laid out as on the sheet (an edge taken from another view may run either way)
        if not m.problem and not inferred and coords[0] > coords[1] + 2 * analysis.tol_units:
            m.problem = "its two edges lie the other way round on the drawing than on the sheet"
        if not m.problem:
            m.c1, m.c2 = sorted(coords)
            m.value_mm = (m.c2 - m.c1) * analysis.scale
            m.inferred = inferred
            m.checks = _confirmations(m, analysis, sizes_of(template))
        results.append(m)
    return results


def _confirmations(m: Measured, analysis: Analysis, sizes: list[float]) -> list:
    """Independent evidence for a value: the drawing's own dimension between the same two edges,
    and the same two edges found again in another view that shows this direction."""
    tol = analysis.tol_units
    view = analysis.views[m.view]
    checks = []
    for e in view.dimensions:
        p1, p2 = e.props.get("ext1"), e.props.get("ext2")
        if not (p1 and p2):
            continue
        i = 0 if m.axis == "x" else 1
        ends = sorted((p1[i], p2[i]))
        if abs(ends[0] - m.c1) <= tol and abs(ends[1] - m.c2) <= tol:
            label = e.props.get("label") or "?"
            checks.append([f"the drawing's own dimension {label}", True])
            break

    for view2, axis2 in SHARED_AXES.get((m.view, m.axis), []):
        other = analysis.views.get(view2)
        if other is None:
            continue
        # the drawing may dimension this length in the other view that shows the same direction
        j = 0 if axis2 == "x" else 1
        for e in other.dimensions:
            p1, p2 = e.props.get("ext1"), e.props.get("ext2")
            if p1 and p2 and abs(abs(p2[j] - p1[j]) - (m.c2 - m.c1)) <= tol and abs(p2[1 - j] - p1[1 - j]) <= tol:
                checks.append([f"the drawing's own dimension {e.props.get('label') or '?'} in the {view2} view", True])
                break
        here, there = view.elements(sizes), other.elements(sizes)
        if not here or not there:
            continue
        i0, i1 = (0, 2) if m.axis == "x" else (1, 3)
        j0, j1 = (0, 2) if axis2 == "x" else (1, 3)
        lo, hi = min(e.bbox[i0] for e in here), max(e.bbox[i1] for e in here)
        lo2, hi2 = min(e.bbox[j0] for e in there), max(e.bbox[j1] for e in there)
        if abs((hi - lo) - (hi2 - lo2)) > tol:
            continue            # the views do not show the same extent, so they cannot be lined up
        offset = lo2 - lo
        found = other.coords.get(axis2, [])
        if all(any(abs(c - (target + offset)) <= tol for c in found) for target in (m.c1, m.c2)):
            checks.append([f"the same two edges in the {view2} view", True])
    return checks
