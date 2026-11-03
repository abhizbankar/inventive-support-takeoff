"""SVG preview of a DWG's views: the channels the tool found, and every letter it measured drawn as a
dimension between the two edges it used, so an engineer can see at a glance what was measured.

Uses CSS classes only (no colours), so the page that embeds it decides how it looks in light and dark.
"""
from html import escape

from .analyze.drawing import analyze_drawing
from .analyze.views import split_views
from .reader.list_parser import Drawing

VIEW_ORDER = ("top", "front", "side")
VIEW_TITLES = {"top": "TOP VIEW", "front": "FRONT VIEW", "side": "SIDE VIEW"}
GAP = 0.12        # gap between views, as a share of the tallest view


MIN_OFFER_MM = 20   # shorter distances (plate thicknesses, lips) are never a support's side


def offered(analysis, sizes: list[float] | None) -> list[dict]:
    """Every length the drawing offers, per view and direction: between any two distinct edges of its members
    and plates, at least one a member's. Each as {id, view, axis, c1, c2, value (mm), picks: two edges}, an edge
    being {view, i (the element's place in the view's elements), side, axis}. Where a plate's edge lies on a
    member's, the member's is kept."""
    out = []
    for name in VIEW_ORDER:
        view = analysis.views.get(name)
        if view is None:
            continue
        elements = view.elements(sizes)
        for axis in ("x", "y"):
            i0, i1 = (0, 2) if axis == "x" else (1, 3)
            edges = {}
            for i, e in enumerate(elements):
                for side, c in (("min", e.bbox[i0]), ("max", e.bbox[i1])):
                    key = round(c, 3)
                    if key not in edges or (edges[key][1] != "channel" and e.kind == "channel"):
                        edges[key] = ({"view": name, "i": i, "side": side, "axis": axis}, e.kind, c)
            coords = sorted(edges)
            for a, ka in enumerate(coords):
                for kb in coords[a + 1:]:
                    (p1, k1, c1), (p2, k2, c2) = edges[ka], edges[kb]
                    value = (c2 - c1) * analysis.scale
                    if "channel" in (k1, k2) and value >= MIN_OFFER_MM:
                        out.append({"view": name, "axis": axis, "c1": c1, "c2": c2, "value": round(value, 3),
                                    "picks": [p1, p2]})
    for n, o in enumerate(out):
        o["id"] = n
    return out


def render_svg(drawing: Drawing, drawn: dict[str, dict] | None = None, values: dict[str, float] | None = None,
               offer_sizes: list[float] | None = None, offer_tracks: int = 2) -> str:
    """`drawn`: letter -> {view, axis, c1, c2} from the check; `values`: letter -> exact mm. `offer_sizes`: also
    draw every length the drawing offers (see `offered`) as a dimension, hidden until the page shows it
    (class "offer", data-id), for an engineer to pick which one a letter is. Each is drawn on the first track
    out from the view; `offer_tracks` tracks are left free there so the page can stack picked lengths (moving
    them out by data-step) without one covering another."""
    drawn, values = drawn or {}, values or {}
    analysis = analyze_drawing(drawing)
    offers = offered(analysis, offer_sizes) if offer_sizes is not None else []
    raw_views = split_views(drawing)
    boxes = {name: list(raw_views[name].frame) for name in VIEW_ORDER if name in raw_views and raw_views[name].frame}
    if not boxes:
        return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"></svg>'

    # make room outside each view for the measured dimensions, stacked one step apart: at least a label's height,
    # so labels on neighbouring tracks never touch (text is sized by the whole picture, see `unit`)
    base = max(b[3] - b[1] for b in boxes.values())
    unit_guess = max(sum(b[2] - b[0] for b in boxes.values()) * (1 + GAP), base) / 100
    step = max(0.11 * base, 4.2 * unit_guess)
    placed = {}
    for name, box in boxes.items():
        x_dims = [k for k, d in drawn.items() if d["view"] == name and d["axis"] == "x"]
        y_dims = [k for k, d in drawn.items() if d["view"] == name and d["axis"] == "y"]
        for i, letter in enumerate(sorted(x_dims)):
            placed[letter] = box[3] + step * (i + 1)
        for i, letter in enumerate(sorted(y_dims)):
            placed[letter] = box[2] + step * (i + 1)
        x_tracks, y_tracks = len(x_dims), len(y_dims)
        if offers:   # tracks each way for the picked lengths, stacked, and outside them the one pointed at
            placed[("offer", name, "x")] = box[3] + step * (x_tracks + 1)
            placed[("offer", name, "y")] = box[2] + step * (y_tracks + 1)
            x_tracks, y_tracks = x_tracks + offer_tracks, y_tracks + offer_tracks
        box[3] += step * (x_tracks + 0.5) if x_tracks else 0
        box[2] += step * (y_tracks + 0.5) if y_tracks else 0

    tallest = max(b[3] - b[1] for b in boxes.values())
    gap = GAP * tallest
    offsets, x = {}, 0.0
    for name, (x0, y0, x1, y1) in boxes.items():
        offsets[name] = x - x0
        x += (x1 - x0) + gap
    width = x - gap
    unit = max(width, tallest) / 100   # stroke and text sizes follow the size the preview is shown at
    title_h = 4.5 * unit
    height = tallest + title_h

    def pt(name, p):
        x0, y0, x1, y1 = boxes[name]
        return p[0] + offsets[name], (y1 - p[1]) + (tallest - (y1 - y0))  # flip Y, align bottoms

    pad = gap / 4 + 8 * unit   # room for a short dimension's label, which is wider than the dimension
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-pad:.3f} {-pad:.3f} '
           f'{width + 2 * pad:.3f} {height + 2 * pad:.3f}" class="dwg" role="img" data-scale="{analysis.scale}" '
           f'data-step="{step:.3f}" '
           f'aria-label="Top, front and side views of the drawing with the measured sides">']
    for name in boxes:
        view = raw_views[name]
        va = analysis.views.get(name)
        member_ids = {id(m.entity) for m in (va.members if va else [])}
        fx0, fy0, fx1, fy1 = view.frame
        left, top = pt(name, (fx0, fy1))
        out.append(f'<g class="view view-{name}">')
        out.append(f'<rect class="frame" x="{left:.3f}" y="{top:.3f}" width="{fx1 - fx0:.3f}" height="{fy1 - fy0:.3f}" '
                   f'stroke-width="{0.15 * unit:.3f}"/>')
        tx, ty = pt(name, ((boxes[name][0] + boxes[name][2]) / 2, boxes[name][1]))
        out.append(f'<text class="view-title" x="{tx:.3f}" y="{ty + title_h * 0.75:.3f}" '
                   f'font-size="{title_h * 0.55:.3f}" text-anchor="middle">{VIEW_TITLES[name]}</text>')
        for e in view.entities:
            if e.kind in ("LWPOLYLINE", "POLYLINE", "LINE") and e.points:
                member = id(e) in member_ids
                d = " ".join(f"{'M' if i == 0 else 'L'}{px:.3f},{py:.3f}"
                             for i, (px, py) in enumerate(pt(name, p) for p in e.points))
                if e.closed:
                    d += " Z"
                out.append(f'<path class="{"member" if member else "part"}" d="{d}" '
                           f'stroke-width="{(0.3 if member else 0.16) * unit:.3f}"/>')
            elif e.kind == "DIMENSION" and "ext1" in e.props and "ext2" in e.props:
                a, b = pt(name, e.props["ext1"]), pt(name, e.props["ext2"])
                out.append(f'<path class="own-dim" d="M{a[0]:.3f},{a[1]:.3f} L{b[0]:.3f},{b[1]:.3f}" '
                           f'stroke-width="{0.12 * unit:.3f}"/>')

        geometry = list(view.frame)
        parts = va.elements() if va else []
        if parts:   # extension lines start at the support itself, not at the view's frame
            geometry[2], geometry[3] = max(e.bbox[2] for e in parts), max(e.bbox[3] for e in parts)

        def foot(axis, c):
            """Where an extension line starts: at the part whose edge is measured (the side of it nearest the
            dimension, which is drawn above / to the right), so the line shows exactly which edge it is."""
            i0, i1, far = (0, 2, 3) if axis == "x" else (1, 3, 2)
            tol = 1e-5 * max(geometry[2] - geometry[0], geometry[3] - geometry[1])   # edges come from these parts
            at_edge = [e.bbox[far] for e in parts if abs(e.bbox[i0] - c) <= tol or abs(e.bbox[i1] - c) <= tol]
            return max(at_edge) if at_edge else geometry[far]

        items = [(letter, d, placed[letter], "measure") for letter, d in sorted(drawn.items()) if d["view"] == name]
        items += [(o["id"], o, placed[("offer", name, o["axis"])], "measure offer") for o in offers if o["view"] == name]
        for letter, d, at, cls in items:
            if d["axis"] == "x":
                p1, p2 = pt(name, (d["c1"], at)), pt(name, (d["c2"], at))
                e1, e2 = pt(name, (d["c1"], foot("x", d["c1"]))), pt(name, (d["c2"], foot("x", d["c2"])))
            else:
                p1, p2 = pt(name, (at, d["c1"])), pt(name, (at, d["c2"]))
                e1, e2 = pt(name, (foot("y", d["c1"]), d["c1"])), pt(name, (foot("y", d["c2"]), d["c2"]))
            sw = 0.18 * unit
            offer = cls != "measure"
            out.append(f'<g class="{cls}"' + (f' data-id="{letter}" data-view="{name}" data-axis="{d["axis"]}"'
                                               if offer else f' data-letter="{escape(str(letter))}"') + ">"
                       f'<path class="measure-ext" d="M{e1[0]:.3f},{e1[1]:.3f} L{p1[0]:.3f},{p1[1]:.3f} '
                       f'M{e2[0]:.3f},{e2[1]:.3f} L{p2[0]:.3f},{p2[1]:.3f}" stroke-width="{sw * 0.7:.3f}"/>')
            out.append(f'<path class="measure-line" d="M{p1[0]:.3f},{p1[1]:.3f} L{p2[0]:.3f},{p2[1]:.3f}" '
                       f'stroke-width="{sw:.3f}" marker-start="url(#tick)" marker-end="url(#tick)"/>')
            # a dot on each measured edge, where its extension line leaves the part
            out.append("".join(f'<circle class="measure-foot" cx="{e[0]:.3f}" cy="{e[1]:.3f}" r="{0.55 * unit:.3f}"/>'
                               for e in (e1, e2)))
            cx, cy = (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2
            value = d["value"] if offer else values.get(letter)
            # one decimal on the picture, as on the page; the exact value when pointed at
            label = f"{round(value, 1):g}" if offer else f"{letter} {round(value, 1):g}" if value is not None else letter
            exact = f"<title>{escape(str(letter))} = {value:g} mm</title>" if value is not None and not offer else ""
            rot = f' transform="rotate(-90 {cx:.3f} {cy:.3f})"' if d["axis"] == "y" else ""
            out.append(f'<text class="measure-label" x="{cx:.3f}" y="{cy - 1.0 * unit:.3f}" font-size="{2.6 * unit:.3f}" '
                       f'text-anchor="middle"{rot}>{exact}{escape(label)}</text></g>')
        out.append("</g>")
    out.append(f'<defs><marker id="tick" viewBox="-5 -5 10 10" markerWidth="{1.6 * unit:.3f}" markerHeight="{1.6 * unit:.3f}" '
               f'markerUnits="userSpaceOnUse" orient="auto"><path class="measure-tick" d="M-3,3 L3,-3" stroke-width="1.6"/></marker></defs>')
    out.append("</svg>")
    return "".join(out)
