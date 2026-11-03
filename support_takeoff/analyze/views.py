"""Splits a drawing into its TOP / FRONT / SIDE views.

The model extractor draws each view inside a frame rectangle on its own layer
(`PLAN VIEW`, `ELEVATION`, `SIDE VIEW`) with geometry on layer 0, at 1 unit = 10 mm (config.DWG_UNIT_MM).
"""
from dataclasses import dataclass, field

from ..reader.list_parser import Drawing, Entity

VIEW_LAYERS = {"PLAN VIEW": "top", "ELEVATION": "front", "SIDE VIEW": "side"}


@dataclass
class View:
    name: str
    frame: tuple[float, float, float, float] | None
    entities: list[Entity] = field(default_factory=list)

    def of_kind(self, *kinds: str) -> list[Entity]:
        return [e for e in self.entities if e.kind in kinds]


def _inside(box, x: float, y: float) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def split_views(drawing: Drawing) -> dict[str, View]:
    frames = {}
    for e in drawing.of_kind("LWPOLYLINE", "POLYLINE"):
        name = VIEW_LAYERS.get(e.layer.upper())
        if name and e.bbox:
            frames[name] = e
    if not frames:  # no frames: treat everything as one top view
        return {"top": View("top", None, [e for e in drawing.entities if e.kind not in ("MTEXT", "TEXT")])}

    views = {name: View(name, frame.bbox) for name, frame in frames.items()}
    framed = {id(f) for f in frames.values()}
    left = []
    for e in drawing.entities:
        if id(e) in framed or not e.bbox:
            continue
        x0, y0, x1, y1 = e.bbox
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        for view in views.values():
            if _inside(view.frame, cx, cy):
                view.entities.append(e)
                break
        else:
            left.append(e)
    # Some drawings lack one view's frame (the external batch often has no PLAN VIEW rectangle). Every
    # drawing has the same three views, so with exactly one frame missing, the geometry outside the other
    # frames is that view. Texts stay out: the view titles and the drawing note sit outside every view.
    missing = [n for n in VIEW_LAYERS.values() if n not in views]
    shapes = [e for e in left if e.kind not in ("MTEXT", "TEXT")]
    if len(missing) == 1 and shapes:
        box = (min(e.bbox[0] for e in shapes), min(e.bbox[1] for e in shapes),
               max(e.bbox[2] for e in shapes), max(e.bbox[3] for e in shapes))
        views[missing[0]] = View(missing[0], box, shapes)
    return views


