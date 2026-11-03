"""The quick-mark review: a drawing as points an engineer can click, two clicked points as the edges the tool
measures between, and where each letter sits on the type sheet's picture."""
import re

import pymupdf

from .analyze.drawing import Analysis
from .analyze.views import split_views
from .check import TagResult
from .preview import VIEW_ORDER, VIEW_TITLES
from .reader.list_parser import Drawing

EXACT = 1e-9   # corners on one spot share their coordinates exactly: they come from the same LIST output


def corner_points(elements_by_view: dict, shapes_by_view: dict | None = None) -> list[dict]:
    """Every corner on the drawing, once per spot per view, so wherever the sheet's arrows point there is a point.

    Corners of channels and plates first: {id, view, x, y, i, sx, sy}, `i` being the element's place in its view's
    list and `sx`/`sy` which of its sides the corner is on (a channel's kept over a plate's on the same spot, as the
    sheet's arrows prefer a channel's edge). Then every other vertex of every shape in `shapes_by_view` (view -> list
    of point lists: brackets, cleats, profiles, loose lines), with `i`, `sx` and `sy` None."""
    points = []
    for view in VIEW_ORDER:
        seen = {}
        elements = elements_by_view.get(view, [])
        order = sorted(range(len(elements)), key=lambda i: elements[i].kind != "channel")   # channels first, stable
        for i in order:
            x0, y0, x1, y1 = elements[i].bbox
            for sx, x in (("min", x0), ("max", x1)):
                for sy, y in (("min", y0), ("max", y1)):
                    key = (round(x, 6), round(y, 6))
                    if key not in seen:
                        seen[key] = {"view": view, "x": x, "y": y, "i": i, "sx": sx, "sy": sy}
        points += sorted(seen.values(), key=lambda p: (p["i"], p["sx"], p["sy"]))
        loose = {}
        for shape in (shapes_by_view or {}).get(view, []):
            for x, y in shape:
                key = (round(x, 6), round(y, 6))
                if key not in seen and key not in loose:
                    loose[key] = {"view": view, "x": x, "y": y, "i": None, "sx": None, "sy": None}
        points += [loose[k] for k in sorted(loose)]
    for n, p in enumerate(points):
        p["id"] = n
    return points


def picks_from_marks(points: list[dict], marks: dict[str, dict]) -> tuple[dict[str, list[dict]], str]:
    """Two marked points per letter as the two edges the tool measures between ({view, i, side, axis}, the pick
    teach.values_from_picks and teach.rules_from_picks take), or ({}, why not). A length lies in one view and runs
    across ("x") or up and down ("y"): never between views, never diagonal."""
    by_id = {p["id"]: p for p in points}
    out = {}
    for letter, m in marks.items():
        ids, axis = m.get("points") or [], m.get("axis")
        if len(ids) != 2:
            return {}, f"{letter}: mark two points"
        if axis not in ("x", "y"):
            return {}, f"{letter}: a length runs across or up and down"
        if any(i not in by_id for i in ids):
            return {}, f"{letter}: unknown point"
        a, b = by_id[ids[0]], by_id[ids[1]]
        if a["view"] != b["view"]:
            return {}, f"{letter}: both points must be in the same view"
        if abs(a[axis] - b[axis]) <= EXACT:
            return {}, f"{letter}: the two points give no length that way"
        side = "sx" if axis == "x" else "sy"
        # a corner of a channel or plate is one of its edges (a rule can be taught from it); any other corner is
        # just its coordinate
        out[letter] = [{"view": p["view"], "i": p["i"], "side": p[side], "axis": axis} if p["i"] is not None
                       else {"view": p["view"], "i": None, "coord": p[axis], "axis": axis} for p in (a, b)]
    return out, ""


def element_picks(picks: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """The letters whose both points are on a channel or plate: only these can teach the type a rule."""
    return {letter: pair for letter, pair in picks.items() if all(e["i"] is not None for e in pair)}


def values_from_picks(analysis: Analysis, picks: dict[str, list[dict]], sizes: list[float] | None) -> tuple[dict, str]:
    """teach.values_from_picks, also taking corners of other shapes (measured from their exact coordinate)."""
    from . import teach
    from .analyze.drawing import to_exact
    out = {}
    for letter, pair in picks.items():
        if all(e["i"] is not None for e in pair):
            got, why = teach.values_from_picks(analysis, {letter: pair}, sizes)
            if not got:
                return {}, why
            out.update(got)
            continue
        coords = []
        for e in pair:
            if e["i"] is None:
                coords.append(e["coord"])
                continue
            elements = analysis.views[e["view"]].elements(sizes)
            lo, hi = (elements[e["i"]].bbox[0], elements[e["i"]].bbox[2]) if e["axis"] == "x" else \
                (elements[e["i"]].bbox[1], elements[e["i"]].bbox[3])
            coords.append(lo if e["side"] == "min" else hi)
        c1, c2 = sorted(coords)
        out[letter] = (to_exact((c2 - c1) * analysis.scale, analysis.resolution_mm),
                       {"view": pair[0]["view"], "axis": pair[0]["axis"], "c1": c1, "c2": c2})
    return out, ""


def _shapes(drawing: Drawing) -> dict[str, list]:
    """Every drawn shape's vertices per view: polylines and lines (arcs and circles have no corners)."""
    return {name: [e.points for e in v.entities if e.kind in ("LWPOLYLINE", "POLYLINE", "LINE") and e.points]
            for name, v in split_views(drawing).items()}


def points_of(drawing: Drawing, analysis: Analysis, sizes: list[float] | None) -> list[dict]:
    """The drawing's points, numbered the same way every time it is read."""
    return corner_points({name: v.elements(sizes) for name, v in analysis.views.items()}, _shapes(drawing))


def letter_states(result: TagResult, letters: list[str]) -> list[dict]:
    """Per letter: its value (mm, exact), where the tool measured it, and how far it can be trusted: "marked" by the
    engineer, "agrees" with the drawing's own evidence, "check" (not proved), or "missing" (no value)."""
    # the check's notes name each letter it couldn't prove: "C = 515 mm is not confirmed…", "B could not be measured…"
    doubted = {m.group(1) for note in result.notes if (m := re.match(r"([A-Z])(?: =| could not|:)", note))}
    out = []
    for letter in letters:
        checks = result.checks.get(letter) or []
        if letter in result.marked:
            status = "marked"
        elif letter not in result.exact:
            status = "missing"
        elif letter not in doubted and checks and all(ok for _, ok in checks):
            status = "agrees"
        else:
            status = "check"
        out.append({"letter": letter, "value": result.exact.get(letter), "status": status,
                    "line": result.drawn.get(letter)})
    return out


def drawing_payload(drawing: Drawing, analysis: Analysis, sizes: list[float] | None) -> dict:
    """The drawing as the review draws it: each view's frame, title and lines (members marked), and its points."""
    raw = split_views(drawing)
    views = {}
    for name in VIEW_ORDER:
        if name not in raw or not raw[name].frame:
            continue
        va = analysis.views.get(name)
        member_ids = {id(m.entity) for m in (va.members if va else [])}
        paths = [{"pts": [list(p) for p in e.points], "closed": bool(e.closed), "member": id(e) in member_ids}
                 for e in raw[name].entities if e.kind in ("LWPOLYLINE", "POLYLINE", "LINE") and e.points]
        views[name] = {"frame": list(raw[name].frame), "title": VIEW_TITLES[name], "paths": paths}
    return {"scale": analysis.scale, "views": views, "points": points_of(drawing, analysis, sizes)}


def to_image(p: tuple[float, float], rotation_matrix, clip: list[float], dpi: float) -> tuple[float, float]:
    """A point in unrotated page coordinates, as a pixel on the picture `page.get_pixmap(clip=clip, dpi=dpi)` makes
    (`clip` is in the page's shown, rotated coordinates, as get_pixmap takes it)."""
    q = pymupdf.Point(p) * rotation_matrix
    k = dpi / 72
    return ((q.x - clip[0]) * k, (q.y - clip[1]) * k)
