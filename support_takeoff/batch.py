"""Runs one batch: which tags are in scope, reading their DWGs, and checking each one."""
import threading
from pathlib import Path
from typing import Callable

from . import check, teach
from .check import TagResult, check_tag
from .client_list import UNIQUE, ClientList
from .reader.console import ReadResult, read_many
from .reader.list_parser import parse_list_output


def match_tag(stem: str, known: dict[str, str]) -> str:
    """Tag for a DWG file name: exact (case-insensitive), else the longest client tag inside the name."""
    key = stem.strip().upper()
    if key in known:
        return known[key]
    inside = [tag for upper, tag in known.items() if upper in key]
    return max(inside, key=len) if inside else stem.strip()


def plan_batch(dwgs: list[Path], client: ClientList) -> tuple[dict[str, Path], list[str]]:
    """DWG per tag, and the ordered tags in scope.

    Scope = every uploaded DWG, plus client tags of the same types that have no DWG (so a missing
    file in a Type 11 batch is flagged, without listing every other type as missing). A type is
    sheet + number when the list says Internal/External, since both sheets have a Type 11."""
    by_tag = client.by_tag()
    known = {t.upper(): t for t in by_tag}
    files = {}
    for path in dwgs:
        files.setdefault(match_tag(path.stem, known), path)
    batch_types = {(by_tag[t].sheet, by_tag[t].type) for t in files if t in by_tag and by_tag[t].type != UNIQUE}
    ordered = [t.tag for t in client.tags if t.tag in files or (t.sheet, t.type) in batch_types]
    ordered += sorted(t for t in files if t not in by_tag)
    return files, ordered


def _name(sheet: str) -> str:
    return sheet.capitalize()


def _fits_listed(r: TagResult) -> bool:
    """The drawing is the client list's type on this sheet (measured, or held back only for a look)."""
    return r.status == check.OK or (r.status == check.CHECK and r.dwg_type is not None and r.dwg_type == r.client_type)


NO_TYPE = "Matches no type on the {sheets} sheet{s}"


def _no_type_note(sheets) -> str:
    names = [_name(c) for c in sheets]
    return NO_TYPE.format(sheets=" or ".join(names), s="s" if len(names) > 1 else "")


def _unlisted(tag: str, per_sheet: dict[str, TagResult]) -> TagResult:
    """A drawing whose tag isn't in the client list. One that matches no type on any sheet in the run is a unique
    support and isn't counted; one that does is shown with what it looks like (the list may have missed it)."""
    looks = [f"{_name(c)} Type {' or '.join(map(str, r.candidates[:2]))}" for c, r in per_sheet.items() if r.candidates]
    if not looks:
        result = TagResult(tag, None, check.UNIQUE_SKIPPED)
        result.notes.append(f"Not in the client list and {_no_type_note(per_sheet).lower()}: "
                            "taken as a unique support, not counted")
        return result
    best = next(c for c, r in per_sheet.items() if r.candidates)
    result = per_sheet[best]
    result.sheet = best
    result.notes = [f"Not in the client list; the drawing looks like {' and '.join(looks)}"]
    result.dims, result.exact, result.drawn = {}, {}, {}
    return result


def judge_tag(tag: str, client_type, sheet: str, drawing, libraries: dict[str, dict[int, dict]],
              read_error: str | None = None, unique: frozenset = frozenset()) -> TagResult:
    """Check one tag against the type sheet the client list gives it (`sheet`; "" when the list doesn't say).

    `libraries` holds the sheets in this run. A tag listed for a sheet that isn't in the run is not checked.
    When its drawing doesn't fit its own sheet but its listed type fits the other one exactly, the
    Internal/External value is flagged rather than measured with the wrong sheet's instructions.
    When the list doesn't say, the drawing is checked against every sheet in the run: the one sheet whose
    listed type it is decides. If none or both do, nothing is measured and it goes to manual work.
    `unique`: tags marked as unique supports in an earlier review."""
    if client_type == UNIQUE:
        return TagResult(tag, client_type, check.UNIQUE_SKIPPED, sheet=sheet)
    if tag in unique:
        result = TagResult(tag, client_type, check.UNIQUE_SKIPPED, sheet=sheet)
        result.notes.append("Marked as a unique support in an earlier review: not counted")
        return result
    if sheet and sheet not in libraries:
        result = TagResult(tag, client_type, check.OTHER_SHEET, sheet=sheet)
        result.notes.append(f"Listed as {_name(sheet)}: check it with the {_name(sheet)} type sheet")
        return result
    if read_error or drawing is None:
        result = check_tag(tag, client_type, drawing, libraries[sheet or next(iter(libraries))], read_error)
        result.sheet = sheet
        return result
    if sheet:
        result = check_tag(tag, client_type, drawing, libraries[sheet], read_error)
        result.sheet = sheet
        if client_type is None:
            return _unlisted(tag, {sheet: result})
        others = [c for c in libraries if c != sheet]
        if others and result.status in (check.MISMATCH, check.NOT_RECOGNISED, check.CHECK):
            again = check_tag(tag, client_type, drawing, libraries[others[0]])
            if again.status == check.OK:
                wrong = TagResult(tag, client_type, check.WRONG_SHEET, dwg_type=again.dwg_type, sheet=sheet)
                wrong.notes.append(f"Listed as {_name(sheet)}, but the drawing is {_name(others[0])} Type {again.dwg_type}")
                return wrong
            if again.dwg_type is not None:
                result.notes.append(f"On the {_name(others[0])} sheet it would be Type {again.dwg_type}")
        if not result.candidates and result.status == check.NOT_RECOGNISED:
            result.notes.insert(0, _no_type_note([sheet]))
        return result

    # The list doesn't say Internal or External: the drawing does.
    per_sheet = {c: check_tag(tag, client_type, drawing, lib) for c, lib in libraries.items()}
    for c, r in per_sheet.items():
        r.sheet = c
    if client_type is None:
        return _unlisted(tag, per_sheet)
    fit = [c for c, r in per_sheet.items() if _fits_listed(r)]
    if len(fit) == 1:
        result = per_sheet[fit[0]]
        others = [_name(c) for c in per_sheet if c != fit[0]]
        if others:
            result.notes.insert(0, f"{_name(fit[0])} sheet: the drawing is its Type {client_type} "
                                   f"(not the {others[0]} sheet's)")
        return result
    if len(fit) > 1:
        result = per_sheet[fit[0]]
        result.status, result.confidence, result.sheet = check.CHECK, "check", ""
        result.dims, result.exact, result.drawn = {}, {}, {}
        result.notes.insert(0, f"Fits Type {client_type} on both the Internal and External sheets: "
                               "say which sheet in the client list")
        return result
    # fits neither as listed: show what it is closest to
    if not any(r.candidates for r in per_sheet.values()):
        result = per_sheet[next(iter(per_sheet))]
        result.status, result.sheet = check.NOT_RECOGNISED, ""
        result.dims, result.exact, result.drawn = {}, {}, {}
        result.notes = [_no_type_note(per_sheet) + ": a unique support? Mark it unique, or measure it by clicking"]
        return result
    order = {check.MISMATCH: 0, check.CHECK: 1, check.NOT_RECOGNISED: 2}
    ranked = sorted((c for c in per_sheet if per_sheet[c].candidates),
                    key=lambda c: (order.get(per_sheet[c].status, 3), list(per_sheet).index(c)))
    result = per_sheet[ranked[0]]
    if len(ranked) > 1:
        other = per_sheet[ranked[1]]
        result.notes.append(f"On the {_name(ranked[1])} sheet its channels fit Type "
                            f"{', '.join(map(str, other.candidates[:3]))}")
    return result


def run_batch(dwgs: list[Path], client: ClientList, libraries: dict[str, dict[int, dict]], accore: Path | None,
              pool: int, on_result: Callable[[TagResult, int, int], None] | None = None) -> list[TagResult]:
    """`libraries`: per type sheet in this run ("internal" and/or "external"), its entries by type number.

    With one sheet, every tag is checked against it, except tags the client list puts on the other sheet.
    With both, each tag is checked against the sheet its row names, or, when the list doesn't say, against
    both, and its drawing decides (see judge_tag)."""
    files, ordered = plan_batch(dwgs, client)
    by_tag = client.by_tag()
    results: dict[str, TagResult] = {}
    lock = threading.Lock()
    unique = frozenset(teach.unique_tags())

    def sheet_for(tag: str) -> str:
        entry = by_tag.get(tag)
        if entry and entry.sheet:
            return entry.sheet
        return next(iter(libraries)) if len(libraries) == 1 else ""

    def judge(tag: str, client_type, drawing, read_error=None) -> TagResult:
        return judge_tag(tag, client_type, sheet_for(tag), drawing, libraries, read_error, unique)

    def emit(result: TagResult):
        entry = by_tag.get(result.tag)
        if entry:
            result.sl_no, result.deck = entry.sl_no, entry.deck
        with lock:
            results[result.tag] = result
            done = len(results)
        if on_result:
            on_result(result, done, len(ordered))

    to_read = []
    for tag in ordered:
        client_type = by_tag[tag].type if tag in by_tag else None
        sheet = sheet_for(tag)
        if tag not in files:
            emit(TagResult(tag, client_type, check.NO_DWG, sheet=sheet))
        elif client_type == UNIQUE or tag in unique or (sheet and sheet not in libraries):
            emit(judge(tag, client_type, None))   # not checked, so not opened
        else:
            to_read.append(files[tag])
    path_tag = {path: tag for tag, path in files.items()}

    def on_read(read: ReadResult):
        tag = path_tag[read.path]
        client_type = by_tag[tag].type if tag in by_tag else None
        try:
            drawing = parse_list_output(read.text) if read.text else None
            result = judge(tag, client_type, drawing, read_error=read.error)
        except Exception as exc:  # one bad drawing must not stop the batch
            result = TagResult(tag, client_type, check.READ_FAILED, notes=[f"analysis failed: {exc}"])
        result.sha256 = read.sha256
        emit(result)

    read_many(to_read, accore, pool=pool, on_result=on_read)
    return [results[t] for t in ordered if t in results]
