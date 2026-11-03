"""What the engineer teaches the tool, so drawings it was unsure of need one look per group, not one per tag.

Two things are learnt, kept per type sheet in the data folder and used by every later check:

* How a letter is measured, from the two edges the engineer clicks on one drawing. Through the arrangement the
  tool measures that drawing with (its views renamed and turned to the sheet's), each edge is written the way the
  type sheet's own arrows are: sheet view, element kind, direction and rank, side. The rule then measures every
  other drawing of the type alike, however each one happens to be drawn turned.
* Which look-alike type the engineer has confirmed drawings of a type to be: Type 30 drawings that also fit
  Type 10 exactly, say. Such drawings are then taken as the client list's type instead of being held back; their
  values still need the same proof as any other.

A drawing that fits none of its type's arrangements can't teach a rule: its clicks measure that drawing only.
"""
import json
import re
from copy import deepcopy

from . import check, config
from .analyze.arrange import PLAIN, TurnedView
from .analyze.drawing import Analysis, round_mm, to_exact
from .analyze.measure import lined_up, match, sizes_of
from .check import TagResult
from .sheet_reader import rank

TAUGHT_DIR = config.DATA_DIR / "taught"
FLIP_SIDE = {"min": "max", "max": "min"}
TAUGHT_NOTE = "as taught"


def _path(cls: str):
    return TAUGHT_DIR / f"{cls}.json"


def load(cls: str) -> dict:
    try:
        data = json.loads(_path(cls).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return {"rules": data.get("rules", {}), "accept": data.get("accept", {})}


def _save(cls: str, data: dict) -> None:
    TAUGHT_DIR.mkdir(parents=True, exist_ok=True)
    _path(cls).write_text(json.dumps(data, indent=1), encoding="utf-8")


def save_rules(cls: str, type_no: int, dims: dict[str, dict]) -> None:
    data = load(cls)
    data["rules"].setdefault(str(type_no), {}).update(dims)
    _save(cls, data)


def accept_lookalike(cls: str, type_no: int, other: int) -> None:
    data = load(cls)
    have = data["accept"].setdefault(str(type_no), [])
    if other not in have:
        have.append(other)
        _save(cls, data)


def forget_type(cls: str, type_no: int) -> bool:
    """Undo everything taught for one type (its letter rules and accepted look-alikes)."""
    data = load(cls)
    had = data["rules"].pop(str(type_no), None) is not None
    had |= data["accept"].pop(str(type_no), None) is not None
    if had:
        _save(cls, data)
    return had


def unique_tags() -> set[str]:
    """Tags an engineer marked as unique supports: not counted in any later check either."""
    try:
        return set(json.loads((TAUGHT_DIR / "unique.json").read_text(encoding="utf-8")).get("tags", []))
    except (OSError, ValueError):
        return set()


def set_unique(tags: list[str], unique: bool = True) -> None:
    have = unique_tags()
    have = have | set(tags) if unique else have - set(tags)
    TAUGHT_DIR.mkdir(parents=True, exist_ok=True)
    (TAUGHT_DIR / "unique.json").write_text(json.dumps({"tags": sorted(have)}, indent=1), encoding="utf-8")


def mark_unique(result: TagResult) -> None:
    """The engineer says this drawing is a unique support: it isn't measured or counted."""
    result.status, result.confidence = check.UNIQUE_SKIPPED, ""
    result.dims, result.exact, result.drawn, result.checks = {}, {}, {}, {}
    result.notes.append(MARKED_UNIQUE)


MARKED_UNIQUE = "Marked as a unique support in the review: not counted"


def with_taught(types: dict[int, dict], cls: str) -> dict[int, dict]:
    """The type library's entries with what was taught: a taught letter replaces the sheet's arrow for it."""
    data = load(cls)
    out = {}
    for t, entry in types.items():
        rules, accept = data["rules"].get(str(t), {}), data["accept"].get(str(t), [])
        if not rules and not accept:
            out[t] = entry
            continue
        entry = deepcopy(entry)
        dims = [d for d in entry["template"].get("dims", []) if d["letter"] not in rules]
        entry["template"]["dims"] = dims + [dict(rules[letter], letter=letter) for letter in sorted(rules)]
        entry["taught"] = sorted(rules)
        entry["accept_lookalike"] = accept
        out[t] = entry
    return out


def _on_sheet(template: dict, analysis: Analysis, lined, pick: dict, sizes: list[float]):
    """A clicked edge as the sheet's arrows name edges: (sheet view, axis, edge, coordinate there), or None."""
    if lined is None:
        sheet_view, turn = pick["view"], PLAIN
    else:
        arrangement, chosen = lined
        sheet_view = next((s for s, (d, _) in arrangement.views.items() if d == pick["view"]), None)
        turn = chosen.get(sheet_view) if sheet_view else None
    view = analysis.views.get(pick["view"])
    if sheet_view is None or turn is None or view is None or sheet_view not in template.get("views", {}):
        return None
    elements = TurnedView(view, turn, sheet_view).elements(sizes)
    i = int(pick["i"])
    if not 0 <= i < len(elements):
        return None
    e = elements[i]
    axis = {"x": "y", "y": "x"}[pick["axis"]] if turn.swap else pick["axis"]
    sign = turn.sx if axis == "x" else turn.sy
    side = pick["side"] if sign > 0 else FLIP_SIDE[pick["side"]]
    index = next(k for k, g in enumerate(rank(elements)[(e.kind, e.dir)]) if g is e)
    lo, hi = (e.bbox[0], e.bbox[2]) if axis == "x" else (e.bbox[1], e.bbox[3])
    return sheet_view, axis, {"kind": e.kind, "dir": e.dir, "index": index, "side": side, "inferred": False}, \
        (lo if side == "min" else hi)


def rules_from_picks(template: dict, analysis: Analysis, picks: dict[str, list[dict]]) -> tuple[dict, str]:
    """The letters as the sheet's arrows would give them, from two clicked edges each; ({}, why) when the clicks
    can't be made a rule for the type."""
    first = match(template, analysis)
    if first is None:
        return {}, "this drawing doesn't fit the type's members in any arrangement"
    lined = lined_up(template, analysis, first)
    sizes = sizes_of(template)
    dims = {}
    for letter, pair in picks.items():
        if len(pair) != 2:
            return {}, f"{letter}: click two edges"
        edges = [_on_sheet(template, analysis, lined, p, sizes) for p in pair]
        if None in edges:
            return {}, f"{letter}: an edge is in a view the type sheet doesn't show"
        (v1, a1, e1, c1), (v2, a2, e2, c2) = edges
        if (v1, a1) != (v2, a2):
            return {}, f"{letter}: click both edges in the same view, across the same direction"
        dims[letter] = {"view": v1, "axis": a1, "tips": [], "edges": [e1, e2] if c1 <= c2 else [e2, e1],
                        "note": TAUGHT_NOTE}
    return dims, ""


def values_from_picks(analysis: Analysis, picks: dict[str, list[dict]], sizes: list[float] | None) -> tuple[dict, str]:
    """For a drawing no rule can come from: each letter measured straight between its two clicked edges.
    letter -> (exact mm, drawn {view, axis, c1, c2})."""
    out = {}
    for letter, pair in picks.items():
        if len(pair) != 2 or (pair[0]["view"], pair[0]["axis"]) != (pair[1]["view"], pair[1]["axis"]):
            return {}, f"{letter}: click two edges in the same view, across the same direction"
        coords = []
        for p in pair:
            view = analysis.views.get(p["view"])
            elements = view.elements(sizes) if view else []
            i = int(p["i"])
            if not 0 <= i < len(elements):
                return {}, f"{letter}: an edge wasn't found"
            e = elements[i]
            lo, hi = (e.bbox[0], e.bbox[2]) if p["axis"] == "x" else (e.bbox[1], e.bbox[3])
            coords.append(lo if p["side"] == "min" else hi)
        c1, c2 = sorted(coords)
        exact = to_exact((c2 - c1) * analysis.scale, analysis.resolution_mm)
        out[letter] = (exact, {"view": pair[0]["view"], "axis": pair[0]["axis"], "c1": c1, "c2": c2})
    return out, ""


def set_values(result: TagResult, values: dict, type_no: int, note: str = "Measured by the edges clicked in the review") -> None:
    """A tag measured in the review: its values replace whatever the tool had, waiting for the confirm."""
    result.exact = {letter: float(v) for letter, (v, _) in values.items()}
    result.dims = {letter: round_mm(v) for letter, (v, _) in values.items()}
    result.drawn = {letter: d for letter, (_, d) in values.items()}
    result.checks = {}
    result.dwg_type = result.dwg_type or type_no
    result.notes.append(note)


def confirm(result: TagResult, auto: bool = False) -> None:
    """The engineer looked at the tag's values against the sheet and says they're right: it goes in the report.
    `auto`: confirmed with the rest of its group, unseen; a later look at it on its own clears that."""
    result.status = check.OK
    result.confidence = "confirmed"
    if result.dwg_type is None and isinstance(result.client_type, int):
        result.dwg_type = result.client_type
    if "Checked and confirmed in the review" not in result.notes:
        result.notes.append("Checked and confirmed in the review")
    if auto and check.AUTO_CONFIRMED not in result.notes:
        result.notes.append(check.AUTO_CONFIRMED)
    elif not auto and check.AUTO_CONFIRMED in result.notes:
        result.notes.remove(check.AUTO_CONFIRMED)


# ---------- grouping what needs a look ----------

def needs_look(result: TagResult) -> bool:
    from .report import in_report
    return bool(result.sha256) and not in_report(result) and result.status in (
        check.CHECK, check.NOT_RECOGNISED, check.MISMATCH)


def reason(result: TagResult) -> tuple[str, str]:
    """(kind, detail): why the tool held the tag back, in groups an engineer can answer once."""
    notes = " | ".join(result.notes)
    m = re.search(r"Type (\d+) on the sheet matches it exactly", notes)
    if m:
        return "lookalike", m.group(1)
    if "equally well" in notes or "only with the" in notes:
        return "several", ""
    if "No type on the sheet has the same channels" in notes or "Matches no type on" in notes:
        return "notype", ""
    m = re.findall(r"\b([A-Z])(?: could not be measured|: the tool could not read)", notes)
    if m:
        return "letter", ", ".join(sorted(set(m)))
    if "not confirmed by a dimension" in notes:
        return "unconfirmed", ""
    if result.status == check.MISMATCH:
        return "mismatch", str(result.dwg_type)
    return "other", ""


REASON_TEXT = {
    "lookalike": "Also fits Type {o} on the sheet exactly",
    "several": "Fits more than one type on the sheet",
    "notype": "Matches no type on the sheet: a unique support, or measure by clicking",
    "letter": "The sheet doesn't show where {o} is measured: show it once",
    "unconfirmed": "Values not confirmed by the drawing's own dimensions",
    "mismatch": "Listed as another type; the drawing looks like Type {o}",
    "other": "Something differs from the sheet",
}


def review_groups(results: list[TagResult], done: bool = False) -> list[dict]:
    """`done`: the tags "Confirm all" put in the report stay in the group they were closed in."""
    from .report import in_report
    groups: dict[tuple, list[str]] = {}
    for r in results:
        if needs_look(r):
            type_no = r.client_type if isinstance(r.client_type, int) else r.dwg_type
            kind, detail = reason(r)
        elif done and r.review_group and check.AUTO_CONFIRMED in r.notes and in_report(r):
            sheet, type_text, kind, detail = (r.review_group.split("|") + ["", "", "", ""])[:4]
            if sheet != r.sheet or kind not in REASON_TEXT:
                continue
            type_no = int(type_text) if type_text.isdigit() else None
        else:
            continue
        groups.setdefault((r.sheet, type_no, kind, detail), []).append(r.tag)
    out = []
    for (sheet, type_no, kind, detail), tags in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        out.append({"id": f"{sheet}|{type_no}|{kind}|{detail}", "sheet": sheet, "type": type_no, "kind": kind,
                    "other": detail, "text": REASON_TEXT[kind].format(o=detail), "tags": tags})
    return out
