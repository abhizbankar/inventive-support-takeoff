"""Decides each tag's status (type check) and its measured dimensions.

The drawing's type is the type on the sheet whose views show the same channels and plates. Each
letter is measured between the edges the sheet's arrows point at (see analyze.measure), exactly, to
the drawing's coordinate resolution, and compared with independent evidence in the drawing (its own
dimension between the same edges, or the same edges in another view).

A tag is flagged for manual work only when its drawing does not match the type sheet exactly: another
type, no type, plates that differ from the picture, a letter whose edges are not in the drawing, or a
value the drawing itself contradicts. Everything that matches is measured and reported.
"""
from dataclasses import dataclass, field
from decimal import Decimal

from .analyze.drawing import Analysis, analyze_drawing, round_mm, to_exact
from .analyze.arrange import joints_agreement
from .analyze.measure import match, measure
from .client_list import UNIQUE
from .reader.list_parser import Drawing

OK = "OK"
CHECK = "NOT AN EXACT MATCH"      # the type's channels match but something else differs: do it by hand
MISMATCH = "TYPE MISMATCH"
NOT_RECOGNISED = "NOT RECOGNISED"
NOT_ON_SHEET = "TYPE NOT ON SHEET"
NO_DWG = "NO DWG"
NOT_IN_LIST = "DWG NOT IN LIST"
UNIQUE_SKIPPED = "UNIQUE – SKIPPED"
READ_FAILED = "READ FAILED"
WRONG_SHEET = "WRONG SHEET"       # the client list's Internal/External doesn't fit the drawing, the other sheet does
OTHER_SHEET = "OTHER SHEET"       # listed for the type sheet that isn't loaded in this run: not checked

# The note on a tag the review confirmed with the rest of its group ("Confirm all"), not looked at on its own
AUTO_CONFIRMED = "Confirmed with Confirm all in the review, not looked at one by one"

# Coordinates printed with fewer decimals than this cannot pin a length to the millimetre.
MIN_PRECISION = 2


@dataclass
class TagResult:
    tag: str
    client_type: int | str | None
    status: str
    dwg_type: int | None = None
    dims: dict[str, int] = field(default_factory=dict)           # whole mm, as reported
    exact: dict[str, float] = field(default_factory=dict)        # mm, to the drawing's resolution
    checks: dict[str, list] = field(default_factory=dict)        # letter -> [[what, agrees], ...]
    inferred: dict[str, str] = field(default_factory=dict)       # letter -> how its edge was inferred
    drawn: dict[str, dict] = field(default_factory=dict)         # letter -> {view, axis, c1, c2} for the preview
    confidence: str = ""     # "verified", "partly verified" or "check"
    notes: list[str] = field(default_factory=list)
    dwg_labels: dict[str, float] = field(default_factory=dict)
    sl_no: object = None
    deck: str = ""
    sha256: str = ""   # of the DWG, to find its cached geometry for the preview
    sheet: str = ""    # "internal" or "external": the type sheet this tag was checked against
    candidates: list = field(default_factory=list)   # types on that sheet whose channels fit, best first
    marked: list[str] = field(default_factory=list)  # letters an engineer marked on the drawing in the review
    review_group: str = ""   # the review group "Confirm all" closed it in, to look at it there again

    def to_dict(self) -> dict:
        return {"tag": self.tag, "client_type": self.client_type, "status": self.status, "dwg_type": self.dwg_type,
                "sheet": self.sheet,
                "dims": self.dims, "exact": self.exact, "checks": self.checks, "inferred": self.inferred,
                "confidence": self.confidence, "notes": self.notes, "dwg_labels": self.dwg_labels,
                "sl_no": self.sl_no, "deck": self.deck, "has_drawing": bool(self.sha256),
                "auto_confirmed": AUTO_CONFIRMED in self.notes}


def _channels_note(analysis: Analysis) -> str:
    parts = []
    for name in ("front", "side", "top"):
        view = analysis.views.get(name)
        if view:
            sizes = ", ".join(f"{m.length_mm:.0f}" for m in view.members)
            parts.append(f"{name}: {len(view.members)} channel(s)" + (f" [{sizes} mm]" if sizes else ""))
    return "The drawing has " + "; ".join(parts) if parts else "No views found in the drawing"


def _fmt(value: Decimal) -> str:
    return format(value.normalize(), "f")


OWN_DIMENSION = "the drawing's own dimension"


def _measure(entry: dict, analysis: Analysis, result: TagResult, strict: str = "") -> None:
    """`strict`: why the match alone is not proof (views renamed or turned by the tool, or plates that differ
    from the sheet). Every value must then equal one of the drawing's own dimensions between the same edges."""
    res = analysis.resolution_mm
    problems = []
    if analysis.precision < MIN_PRECISION:
        problems.append(f"The drawing shows coordinates to {analysis.precision} decimal(s) only, so lengths "
                        f"are uncertain by up to {_fmt(res)} mm: check the values by hand")

    measured = {m.letter: m for m in measure(entry["template"], analysis)}
    turned = next((m.turned for m in measured.values() if m.turned), "")
    if turned:
        lead = ("Its views lie the other way round from the sheet's" if turned.startswith("the drawing's")
                else "Its plates sit on other members than the sheet's, so its views were turned")
        result.notes.append(f"{lead}: {turned}")
        strict = strict or "its views had to be turned to put the plates where the sheet has them"
    for letter in entry["dims"]:
        m = measured.get(letter)
        if m is None:
            problems.append(f"{letter}: the tool could not read from the type sheet how {letter} is measured")
            continue
        if m.problem:
            problems.append(f"{letter} could not be measured: {m.problem}")
            continue
        exact = to_exact(m.value_mm, res)
        result.exact[letter] = float(exact)
        result.dims[letter] = round_mm(exact)
        result.drawn[letter] = {"view": m.view, "axis": m.axis, "c1": m.c1, "c2": m.c2}
        result.checks[letter] = m.checks
        if m.inferred:
            result.inferred[letter] = m.note
        for what, ok in m.checks:
            if not ok:
                problems.append(f"{letter} = {_fmt(exact)} mm does not agree with {what}")
        why = strict or ("the sheet shows a different number of plates, so the plate it ends at was found by its "
                         "place" if m.loose else "")
        if why and not any(ok and what.startswith(OWN_DIMENSION) for what, ok in m.checks):
            problems.append(f"{letter} = {_fmt(exact)} mm is not confirmed by a dimension on the drawing, and {why}: "
                            f"check it by hand")

    result.notes += problems
    if problems:
        result.confidence = "check"
        if result.status == OK:
            result.status = CHECK
    elif result.dims and all(any(ok for _, ok in result.checks.get(letter, [])) for letter in result.dims):
        result.confidence = "verified"
    else:
        result.confidence = "partly verified"


def check_tag(tag: str, client_type, drawing: Drawing | None, types: dict[int, dict],
              read_error: str | None = None) -> TagResult:
    """`types`: the type library's entries by type number."""
    result = TagResult(tag, client_type, status="")
    if client_type == UNIQUE:
        result.status = UNIQUE_SKIPPED
        return result
    if read_error:
        result.status = READ_FAILED
        result.notes.append(read_error)
        return result
    if drawing is None:
        result.status = NO_DWG
        return result

    analysis = analyze_drawing(drawing)
    result.dwg_labels = {k: float(to_exact(v, analysis.resolution_mm)) for k, v in sorted(analysis.dwg_dims.items())}
    if analysis.blocks:
        result.notes.append(f"{analysis.blocks} block reference(s) in the DWG were not looked inside")
    found = {t: a for t, entry in types.items() if (a := match(entry["template"], analysis)) is not None}
    scores = {t: a.score for t, a in found.items()}
    joints = {t: joints_agreement(types[t]["template"], analysis, a) for t, a in found.items()}
    # the better match first; between equal ones, the one whose channels meet (T or corner) as the drawing's do,
    # then the one needing fewer views renamed or turned
    ranked = sorted(scores, key=lambda t: (-scores[t], -joints[t], found[t].changes, t))
    result.candidates = ranked

    if client_type is None:
        result.status = NOT_IN_LIST
        if not ranked:
            result.notes.append(_channels_note(analysis))
            return result
        result.dwg_type = ranked[0]
        result.notes.insert(0, f"Tag is not in the client list; the drawing matches Type {ranked[0]}")
    elif client_type not in types:
        result.status = NOT_ON_SHEET
        result.notes.append(f"Type {client_type} is not on the type sheet")
        return result
    elif client_type in scores:
        result.status, result.dwg_type = OK, client_type
        if scores[client_type] < 2:
            better = [t for t in ranked if scores[t] > scores[client_type]]
            accepted = {int(t) for t in types[client_type].get("accept_lookalike", [])}
            if better and better[0] in accepted:
                result.notes.append(f"It also fits Type {better[0]} exactly; drawings like this were confirmed as "
                                    f"Type {client_type} in an earlier review")
            elif better:
                result.notes.append(f"Its channels match Type {client_type} but its plates differ from the sheet; "
                                    f"Type {better[0]} on the sheet matches it exactly")
                result.status = CHECK
            else:
                # plates are drawn loosely on the sheets: the drawing's own dimensions must then prove every side
                result.notes.append(f"Its channels match Type {client_type}; its plates differ from the sheet's picture")
    elif ranked and scores[ranked[0]] < 2:
        # channels alone are not enough to say the client's type is wrong: plates and cleats tell types apart
        result.status = NOT_RECOGNISED
        result.notes.append(f"Its channels fit Type {', '.join(map(str, ranked[:3]))}, but its plates don't match "
                            f"Type {client_type} or any other type on the sheet exactly")
        return result
    elif ranked:
        listed = f"Type {client_type}" if client_type != "" else "no type"
        # renaming or turning a sheet's views is the tool's choice, not evidence: types that fit equally well
        # however their views are named are told apart by nothing in the drawing
        tied = [t for t in ranked[1:] if scores[t] == scores[ranked[0]] and joints[t] == joints[ranked[0]]]
        if tied:
            # two types fit the drawing equally: which one it is can't be told from the drawing
            result.status = NOT_RECOGNISED
            result.notes.append(f"Client list says {listed}; the drawing fits Type {ranked[0]} and "
                                f"{', '.join(map(str, tied))} equally well: check which type it is")
            return result
        if found[ranked[0]].changes:
            # the other type fits only with its views renamed or turned, which is the tool's choice, not proof
            result.status = NOT_RECOGNISED
            result.notes.append(f"Client list says {listed}; the drawing fits Type {ranked[0]} only with the "
                                f"sheet's views renamed or turned ({found[ranked[0]].describe()}): check which type it is")
            return result
        result.status, result.dwg_type = MISMATCH, ranked[0]
        result.notes.insert(0, f"Client list says {listed}; the drawing matches Type {ranked[0]}")
        if len(ranked) > 1:
            result.notes.append("Its channels also fit Type " + ", ".join(map(str, ranked[1:4])) + " (plates differ)")
    else:
        result.status = NOT_RECOGNISED
        result.notes.append(f"No type on the sheet has the same channels. {_channels_note(analysis)}")
        return result

    reasons = []
    if found[result.dwg_type].changes:
        result.notes.append(f"Views lined up with the sheet's: {found[result.dwg_type].describe()}")
        reasons.append("its views had to be lined up with the sheet's")
    if scores[result.dwg_type] < 2:
        reasons.append("its plates differ from the sheet's picture")
    if types[result.dwg_type].get("taught"):
        result.notes.append(f"{', '.join(types[result.dwg_type]['taught'])} measured as taught in an earlier review")
    _measure(types[result.dwg_type], analysis, result, " and ".join(reasons))
    return result
