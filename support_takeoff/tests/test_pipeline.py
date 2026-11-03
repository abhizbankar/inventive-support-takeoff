"""Tests against a sample job (its names: tests/samples.py).

    python -m unittest discover -s support_takeoff/tests -t .

Fixtures are the LIST output of the 130 sample DWGs (tests/fixtures/raw). How each type is measured is
read from the reference type sheet PDF, and the whole pipeline is compared with the engineer's
hand-made report.
"""
import re
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from support_takeoff import check, config, report
from support_takeoff.analyze.drawing import analyze_drawing, round_mm, to_exact
from support_takeoff.batch import judge_tag, match_tag, plan_batch
from support_takeoff.check import check_tag
from support_takeoff.client_list import UNIQUE, read_client_list
from support_takeoff.reader.list_parser import parse_list_output
from support_takeoff.type_library import build_library
from support_takeoff.tests.samples import NAMES

FIXTURES = Path(__file__).parent / "fixtures" / "raw"
# The sample job's files: next to the tool ("Reference - Support Take-off", or its old name) or inside it ("Reference").
REFERENCE = next((p for p in (config.PROJECT_DIR.parent / "Reference - Support Take-off",
                              config.PROJECT_DIR.parent / "Reference - Type Extractor", config.PROJECT_DIR / "Reference")
                  if p.is_dir()), config.PROJECT_DIR / "Reference")
def _find(name: str) -> Path:
    """A sample file anywhere under the Reference folder (it gets sorted into sub-folders, e.g. INT\\)."""
    return next(iter(sorted(REFERENCE.rglob(name))), REFERENCE / name)


def _sheet(word: str) -> Path:
    """The type-sheet PDF whose name contains `word` (the files get renamed and moved, e.g. "INT-EXT REF PDF\\Typical Internal.pdf")."""
    return next((p for p in sorted(REFERENCE.rglob("*.pdf")) if word in p.name.lower()), REFERENCE / f"{word}.pdf")


CLIENT_LIST = _find(NAMES["client_list"])
UPDATED = _find(NAMES["result"])


INTERNAL_PDF = _sheet("internal")
EXTERNAL_PDF = _sheet("external")

# The hand-made report has 351 for these; the drawings measure 351.57 mm and their own note says 35.2 (352).
KNOWN_MANUAL_ROUNDING = set(NAMES["rounding"])
T10, T11, OTHER_A, OTHER_B = NAMES["type10"], NAMES["type11"], NAMES["other_a"], NAMES["other_b"]

LIBRARIES = {}


def setUpModule():
    if not INTERNAL_PDF.is_file():
        raise unittest.SkipTest(f"Reference PDFs not found in {REFERENCE}")
    tmp = Path(tempfile.mkdtemp(prefix="sc_lib_"))
    LIBRARIES["internal"] = build_library(INTERNAL_PDF, "internal", tmp / "internal")
    LIBRARIES["external"] = build_library(EXTERNAL_PDF, "external", tmp / "external")


def types(support_class="internal") -> dict[int, dict]:
    return {t["type"]: t for t in LIBRARIES[support_class]["types"]}


def fixture(tag: str):
    return parse_list_output((FIXTURES / f"{tag}.txt").read_text(encoding="utf-8"))


def template(type_no: int, support_class="internal") -> dict:
    return types(support_class)[type_no]["template"]


class ListParserTest(unittest.TestCase):
    def test_every_listed_entity_is_parsed(self):
        for path in FIXTURES.glob("*.txt"):
            drawing = parse_list_output(path.read_text(encoding="utf-8"))
            self.assertEqual(drawing.found, len(drawing.entities), path.stem)
            self.assertEqual(drawing.precision, 4, path.stem)

    def test_type10_sample(self):
        drawing = fixture(T10)
        self.assertEqual(len(drawing.entities), 27)
        labels = sorted(e.props["label"] for e in drawing.of_kind("DIMENSION"))
        self.assertEqual(labels, ["A", "B", "C"])
        self.assertEqual(drawing.note_values, {"A": 27.0, "B": 25.0, "C": 25.0})


class SheetReaderTest(unittest.TestCase):
    """How to measure each letter is read from the PDF's red dimension lines."""

    def edges(self, type_no, letter):
        dim = next(d for d in template(type_no)["dims"] if d["letter"] == letter)
        return dim["view"], dim["axis"], [(e["kind"], e["dir"], e["index"], e["side"], e["inferred"]) for e in dim["edges"]]

    def test_type11_is_the_channel_length(self):
        self.assertEqual(self.edges(11, "A"), ("side", "x", [("channel", "h", 0, "min", False),
                                                              ("channel", "h", 0, "max", False)]))

    def test_type10(self):
        self.assertEqual(self.edges(10, "A"), ("top", "x", [("plate", "v", 0, "max", False),
                                                             ("channel", "h", 0, "max", False)]))
        self.assertEqual(self.edges(10, "B"), ("top", "y", [("channel", "h", 0, "max", False),
                                                             ("channel", "v", 0, "max", False)]))
        self.assertEqual(self.edges(10, "C"), ("top", "x", [("channel", "v", 0, "max", False),
                                                             ("channel", "h", 0, "max", False)]))

    def test_type3_branch_position_taken_from_the_top_view(self):
        view, axis, edges = self.edges(3, "B")
        self.assertEqual((view, axis), ("top", "x"))
        self.assertEqual(edges[0], ("channel", "v", 0, "max", True))

    def test_coverage_does_not_drop(self):
        def full(lib):
            return sum(1 for t in lib["types"] if not t["template"]["problems"]
                       and len(t["template"]["dims"]) == len(t["dims"]))
        self.assertGreaterEqual(full(LIBRARIES["internal"]), 17)
        self.assertGreaterEqual(full(LIBRARIES["external"]), 16)
        for n in (2, 3, 6, 9, 10, 11, 12, 28, 30):     # types on the sample job's client list
            self.assertFalse(template(n)["problems"], f"Type {n}")


class CheckTest(unittest.TestCase):
    def test_statuses(self):
        ok = check_tag(T11, 11, fixture(T11), types())
        self.assertEqual((ok.status, ok.dwg_type, ok.dims, ok.confidence), (check.OK, 11, {"A": 1212}, "verified"))
        bad = check_tag(T10, 11, fixture(T10), types())
        self.assertEqual((bad.status, bad.dwg_type, bad.dims), (check.MISMATCH, 10, {"A": 270, "B": 250, "C": 71}))
        self.assertEqual(check_tag("x", UNIQUE, None, types()).status, check.UNIQUE_SKIPPED)
        self.assertEqual(check_tag("x", 11, None, types()).status, check.NO_DWG)
        self.assertEqual(check_tag("x", 99, fixture(T11), types()).status, check.NOT_ON_SHEET)
        self.assertEqual(check_tag("x", None, fixture(T11), types()).status, check.NOT_IN_LIST)

    def test_type10_every_letter_confirmed_independently(self):
        result = check_tag(T10, 11, fixture(T10), types())
        self.assertEqual(result.confidence, "verified")
        self.assertIn(["the drawing's own dimension A", True], result.checks["A"])
        self.assertIn(["the same two edges in the front view", True], result.checks["C"])


class ExactnessTest(unittest.TestCase):
    """Values are exact; only a drawing that does not match the sheet is flagged."""

    def run_text(self, text: str, client_type=11):
        return check_tag("T", client_type, parse_list_output(text), types())

    def text(self, tag=None):
        tag = tag or T11
        return (FIXTURES / f"{tag}.txt").read_text(encoding="utf-8")

    def test_rounding_is_half_up_without_float_noise(self):
        res = Decimal("0.001")
        self.assertEqual(round_mm(to_exact(351.49999999999994, res)), 352)   # 35.15 units * 10 in floats
        self.assertEqual(round_mm(to_exact(351.4994, res)), 351)
        self.assertEqual(round_mm(to_exact(1018.38, res)), 1018)
        self.assertEqual(round_mm(Decimal("631.6")), 632)

    def test_half_millimetre_rounds_up_without_a_flag(self):
        text = self.text().replace("121.2000", "121.2500").replace("1125.3300", "1125.3800")   # 1212.5 mm
        result = self.run_text(text)
        self.assertEqual((result.status, result.dims, result.exact), (check.OK, {"A": 1213}, {"A": 1212.5}))

    def test_value_comes_from_the_geometry_not_the_drawing_labels(self):
        # the drawing's own dimension A moved by 0.1 mm: the channel is unchanged, so A is still 1212
        text = self.text().replace("2nd extension  defining point: X=   4.1300  Y= 121.2000",
                                   "2nd extension  defining point: X=   4.1300  Y= 121.2100")
        result = self.run_text(text)
        self.assertEqual((result.status, result.dims), (check.OK, {"A": 1212}))

    def test_drawing_unlike_the_sheet_goes_to_manual_work(self):
        # a second channel in the side view: Type 11's sheet shows one, so this is not Type 11
        extra = ("\n                  LWPOLYLINE  Layer: \"0\"\n                            Space: Model space\n"
                 "                   Handle = 999\n            Closed\n"
                 "          at point  X=1004.1300  Y=   4.1300  Z=   0.0000\n"
                 "          at point  X=1050.0000  Y=   4.1300  Z=   0.0000\n"
                 "          at point  X=1050.0000  Y=   8.2600  Z=   0.0000\n"
                 "          at point  X=1004.1300  Y=   8.2600  Z=   0.0000\n")
        result = self.run_text(self.text() + extra)
        self.assertNotEqual(result.status, check.OK)
        self.assertFalse(report.in_report(result) and result.dwg_type == 11)

    def test_drawing_at_another_scale_is_not_measured(self):
        # the same support drawn in mm instead of 10 mm units: its channels are 41.3 units wide, so they
        # are not recognised as channels and the tag goes to manual work instead of being measured 10x off
        text = re.sub(r"(X|Y)=\s*(-?[\d.]+)", lambda m: f"{m.group(1)}={float(m.group(2)) * 10:.4f}", self.text())
        result = self.run_text(text)
        self.assertEqual(result.status, check.NOT_RECOGNISED)
        self.assertFalse(report.in_report(result))

    def test_low_precision_drawing_is_flagged(self):
        text = re.sub(r"(-?\d+\.\d)\d{3}\b", r"\1", self.text())   # saved with 1 decimal
        self.assertEqual(parse_list_output(text).precision, 1)
        result = self.run_text(text)
        self.assertEqual(result.status, check.CHECK)
        self.assertFalse(report.in_report(result))


@unittest.skipUnless(CLIENT_LIST.is_file() and UPDATED.is_file(), "Reference files not present")
class RegressionTest(unittest.TestCase):
    def test_matches_hand_made_report(self):
        client = {t.tag: t.type for t in read_client_list(CLIENT_LIST).tags}
        expected = {r.tag: r for r in report.read_report(UPDATED)}
        tags = sorted(p.stem for p in FIXTURES.glob("*.txt"))
        self.assertEqual(len(tags), 130)
        for tag in tags:
            with self.subTest(tag=tag):
                result = check_tag(tag, client[tag], fixture(tag), types())
                want = expected[tag]
                self.assertEqual(result.dwg_type, want.type)
                if tag in KNOWN_MANUAL_ROUNDING:
                    self.assertEqual((result.dims, result.exact, want.dims), ({"A": 352}, {"A": 351.57}, {"A": 351}))
                else:
                    self.assertEqual(result.dims, want.dims)
                self.assertEqual(result.status, check.MISMATCH if tag == T10 else check.OK)
                self.assertEqual(result.confidence, "verified")
                self.assertTrue(report.in_report(result))

    def test_batch_scope(self):
        client = read_client_list(CLIENT_LIST)
        files, ordered = plan_batch([Path(f"{p.stem}.dwg") for p in FIXTURES.glob("*.txt")], client)
        self.assertEqual((len(files), len(ordered)), (130, 130))
        known = {t.tag.upper(): t.tag for t in client.tags}
        self.assertEqual(match_tag(T10.lower(), known), T10)
        self.assertEqual(match_tag(f"{T10} rev A", known), T10)


class ReportTest(unittest.TestCase):
    def test_round_trip_and_merge(self):
        results = [check.TagResult("T-1", 11, check.OK, 11, {"A": 420}, confidence="verified"),
                   check.TagResult("T-2", 11, check.MISMATCH, 10, {"A": 270, "B": 250, "C": 71}, confidence="verified"),
                   check.TagResult("T-3", 11, check.CHECK, 11, {"A": 5}, confidence="check"),
                   check.TagResult("T-4", 11, check.NO_DWG)]
        existing = [report.ReportRow("OLD-1", 2, {"A": 485, "B": 500}), report.ReportRow("T-1", 11, {"A": 1})]
        rows = report.merge_rows(existing, results)
        self.assertEqual([r.tag for r in rows], ["OLD-1", "T-1", "T-2"])   # T-3 is manual work, T-4 has no drawing
        self.assertEqual(rows[1].dims, {"A": 420})
        with tempfile.TemporaryDirectory() as tmp:
            for suffix, writer in ((".xlsx", report.write_xlsx), (".ods", report.write_ods)):
                path = Path(tmp) / f"out{suffix}"
                writer(path, rows, report.qc_rows(results))
                back = report.read_report(path)
                self.assertEqual([(r.tag, r.type, r.dims) for r in back], [(r.tag, r.type, r.dims) for r in rows])

    def test_safe_filename(self):
        self.assertEqual(report.safe_filename("PROJECT INTERNAL SUPPORT_UPDATED.xlsx"), "PROJECT INTERNAL SUPPORT_UPDATED")
        self.assertEqual(report.safe_filename('a/b:c*?"'), "a_b_c___")
        self.assertEqual(report.safe_filename("  "), "SUPPORT_UPDATED")


class MixedListTest(unittest.TestCase):
    """A client list that marks each tag Internal or External, checked against both sheets at once."""

    def _list_with_sheet(self, tmp: Path, values: dict[str, str]) -> Path:
        import openpyxl
        wb = openpyxl.load_workbook(CLIENT_LIST)
        ws = wb.active
        client = read_client_list(CLIENT_LIST)
        col = ws.max_column + 1
        ws.cell(row=client.header_row, column=col, value="Int/Ext")
        for t in client.tags:
            ws.cell(row=t.row, column=col, value=values.get(t.tag, "Internal"))
        path = tmp / "mixed.xlsx"
        wb.save(path)
        return path

    def test_sheet_column_is_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            client = read_client_list(self._list_with_sheet(Path(tmp), {OTHER_A: "ext.",
                                                                         OTHER_B: ""}))
        by_tag = client.by_tag()
        self.assertTrue(client.has_sheet_column)
        self.assertEqual((by_tag[OTHER_A].sheet, by_tag[T11].sheet), ("external", "internal"))
        self.assertEqual([t.tag for t in client.without_sheet()], [OTHER_B])
        self.assertFalse(read_client_list(CLIENT_LIST).has_sheet_column)

    def test_fill_in_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "template.xlsx"
            report.write_sheet_template(read_client_list(CLIENT_LIST), out)
            client = read_client_list(out)
            import openpyxl
            ws = openpyxl.load_workbook(out)[client.sheet]
            col = client.columns["sheet"]
            first = client.without_sheet()[0]
            self.assertEqual(client.headers["sheet"], "Sheet")
            self.assertEqual(len(client.without_sheet()), sum(t.type != UNIQUE for t in client.tags))
            self.assertEqual(ws.cell(row=first.row, column=col).fill.fgColor.rgb[-6:], report.MISSING_FILL)
            self.assertEqual(ws.data_validations.dataValidation[0].formula1, '"Internal,External"')

    def test_each_tag_against_its_own_sheet(self):
        both = {"internal": types(), "external": types("external")}
        drawing = fixture(T11)
        ok = judge_tag(T11, 11, "internal", drawing, both)
        self.assertEqual((ok.status, ok.sheet, ok.dims), (check.OK, "internal", {"A": 1212}))
        wrong = judge_tag(T11, 11, "external", drawing, both)
        self.assertEqual((wrong.status, wrong.dims), (check.WRONG_SHEET, {}))
        self.assertEqual(wrong.notes[0], "Listed as External, but the drawing is Internal Type 11")
        other = judge_tag(T11, 11, "external", drawing, {"internal": types()})
        self.assertEqual(other.status, check.OTHER_SHEET)
        # the list doesn't say: the one sheet whose Type 11 the drawing is decides
        found = judge_tag(T11, 11, "", drawing, both)
        self.assertEqual((found.status, found.sheet, found.dims), (check.OK, "internal", {"A": 1212}))
        self.assertTrue(found.notes[0].startswith("Internal sheet: the drawing is its Type 11"))
        stray = judge_tag("X-1", None, "", drawing, both)
        self.assertEqual(stray.status, check.NOT_IN_LIST)
        self.assertTrue(stray.notes[0].startswith("Not in the client list; the drawing looks like Internal Type 11"))
        unique = judge_tag("X-2", None, "", drawing, {"internal": {}, "external": {}})
        self.assertEqual(unique.status, check.UNIQUE_SKIPPED)
        marked = judge_tag(T11, 11, "", drawing, both, unique=frozenset({T11}))
        self.assertEqual(marked.status, check.UNIQUE_SKIPPED)

    def test_scope_keeps_sheets_apart(self):
        with tempfile.TemporaryDirectory() as tmp:
            client = read_client_list(self._list_with_sheet(Path(tmp), {OTHER_A: "External"}))
        files, ordered = plan_batch([Path(f"{T11}.dwg")], client)
        self.assertNotIn(OTHER_A, ordered)   # an external Type 11 isn't missing from an internal batch
        self.assertIn(OTHER_B, ordered)


class TypeLibraryTest(unittest.TestCase):
    def test_both_sheets(self):
        dims = {t["type"]: "".join(t["dims"]) for t in LIBRARIES["internal"]["types"]}
        self.assertEqual((len(dims), len(LIBRARIES["external"]["types"])), (40, 32))
        self.assertEqual((dims[1], dims[2], dims[6], dims[7], dims[8], dims[10], dims[11], dims[22]),
                         ("ABC", "AB", "A", "ABCDE", "ABCDEFGH", "ABC", "A", "ABCDEFGHIJKLMNOP"))
        self.assertEqual(types()[10]["fittings"], ["X/Z"])
        self.assertEqual(types("external")[31]["dims"], ["A", "B"])


if __name__ == "__main__":
    unittest.main()
