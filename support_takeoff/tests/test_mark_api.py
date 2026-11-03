"""The quick-mark review's endpoints on a job built from a sample drawing: marking a side sets it exactly and confirms
the tag, the first marked tag teaches the type once, and hand-marked or confirmed tags are never overwritten.

    python -m unittest support_takeoff.tests.test_mark_api -v
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from support_takeoff import app as app_module
from support_takeoff import check, config, report, teach
from support_takeoff.check import check_tag
from support_takeoff.tests.samples import NAMES
from support_takeoff.tests.test_pipeline import FIXTURES, INTERNAL_PDF
from support_takeoff.type_library import build_library

SAMPLE = NAMES["type10"]   # a Type 10 drawing: A, B and C


def setUpModule():
    if not INTERNAL_PDF.is_file() or not (FIXTURES / f"{SAMPLE}.txt").is_file():
        raise unittest.SkipTest("Reference PDF or sample drawings not found")


class MarkEndpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="sc_mark_"))
        cls.saved = (config.CACHE_DIR, config.LIBRARY_DIR, teach.TAUGHT_DIR)
        config.CACHE_DIR, config.LIBRARY_DIR, teach.TAUGHT_DIR = cls.tmp / "cache", cls.tmp / "library", cls.tmp / "taught"
        config.CACHE_DIR.mkdir(parents=True)
        build_library(INTERNAL_PDF, "internal", config.LIBRARY_DIR / "internal")
        shutil.copy(FIXTURES / f"{SAMPLE}.txt", config.CACHE_DIR / "sample.txt")
        cls.client = TestClient(app_module.app)

    @classmethod
    def tearDownClass(cls):
        config.CACHE_DIR, config.LIBRARY_DIR, teach.TAUGHT_DIR = cls.saved
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        types = app_module._types_for("internal")
        drawing = app_module.parse_list_output((config.CACHE_DIR / "sample.txt").read_text(encoding="utf-8"))
        job = app_module.Job("t", "internal", "", self.tmp, self.tmp / "list.xlsx", [], state="done")
        for tag in ("T1", "T2", "T3"):
            r = check_tag(tag, 10, drawing, types)
            r.sha256, r.sheet = "sample", "internal"
            job.results[tag] = r
            job.order.append(tag)
        app_module.JOBS["t"] = job
        self.job = job
        shutil.rmtree(teach.TAUGHT_DIR, ignore_errors=True)

    def get(self, tag="T1"):
        res = self.client.get(f"/api/jobs/t/mark/{tag}")
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def marks_like_tool(self, data, letter):
        """The two points on the edges the tool measured `letter` between."""
        line = next(l["line"] for l in data["letters"] if l["letter"] == letter)
        pts = [p for p in data["drawing"]["points"] if p["view"] == line["view"]]
        ids = [next(p["id"] for p in pts if abs(p[line["axis"]] - c) < 1e-9) for c in (line["c1"], line["c2"])]
        return {letter: {"points": ids, "axis": line["axis"]}}

    def post(self, tag, marks, status=200):
        res = self.client.post(f"/api/jobs/t/mark/{tag}", json={"type": 10, "marks": marks})
        self.assertEqual(res.status_code, status, res.text)
        return res.json()

    def test_get_lists_points_and_letters(self):
        data = self.get()
        self.assertTrue(data["drawing"]["points"])
        self.assertEqual([l["letter"] for l in data["letters"]], ["A", "B", "C"])
        self.assertTrue(data["has_type"])

    def test_mark_sets_value_and_confirms(self):
        before = self.job.results["T1"].exact["A"]
        self.post("T1", self.marks_like_tool(self.get(), "A"))
        r = self.job.results["T1"]
        self.assertEqual((r.exact["A"], r.confidence, r.marked), (before, "confirmed", ["A"]))

    def test_teaching_spares_marked_and_confirmed(self):
        data = self.get()
        t2 = self.job.results["T2"]
        t2.marked, t2.exact["A"] = ["A"], 123.0
        out = self.post("T1", self.marks_like_tool(data, "A"))
        self.assertTrue(out["taught"])
        self.assertEqual(self.job.results["T2"].exact["A"], 123.0)
        self.assertIn("T3", out["measured_again"])
        rules = json.loads((teach.TAUGHT_DIR / "internal.json").read_text(encoding="utf-8"))
        again = self.post("T3", self.marks_like_tool(self.get("T3"), "A"))
        self.assertFalse(again["taught"])
        self.assertEqual(json.loads((teach.TAUGHT_DIR / "internal.json").read_text(encoding="utf-8")), rules)
        self.assertEqual(len(self.job.taught), 1)

    def test_corner_of_any_shape_measures_this_drawing_only(self):
        data = self.get()
        loose = [p for p in data["drawing"]["points"] if p["i"] is None]
        self.assertTrue(loose, "the sample drawing has shapes besides its channels and plates")
        a = loose[0]
        b = next(p for p in data["drawing"]["points"] if p["view"] == a["view"] and abs(p["x"] - a["x"]) > 1e-6)
        out = self.post("T1", {"A": {"points": [a["id"], b["id"]], "axis": "x"}})
        self.assertFalse(out["taught"])
        r = self.job.results["T1"]
        self.assertAlmostEqual(r.exact["A"], abs(a["x"] - b["x"]) * 10, places=6)
        self.assertEqual(r.marked, ["A"])

    def test_choices_offer_the_listed_and_the_drawings_type(self):
        self.job.results["T1"].client_type = 11   # listed as 11; the drawing is a Type 10
        choices = {c["type"]: c["why"] for c in self.get()["choices"]}
        self.assertIn("listed", choices[11])
        self.assertIn("drawing", choices[10])

    def test_another_type_is_measured_as_that_type_and_confirmed_as_it(self):
        r = self.job.results["T1"]
        r.client_type, r.dwg_type, r.status = 11, 11, check.CHECK   # as if the tool had taken it for the listed type
        r.dims, r.exact = {"A": 999}, {"A": 999.0}
        data = self.client.get("/api/jobs/t/mark/T1?type=10").json()
        self.assertEqual({l["letter"]: l["value"] for l in data["letters"]}, {"A": 270, "B": 250, "C": 71})
        self.post("T1", {})   # the sides as the tool measured them for Type 10
        self.assertEqual((r.dwg_type, r.dims, r.confidence), (10, {"A": 270, "B": 250, "C": 71}, "confirmed"))

    def held_back(self):
        for r in self.job.results.values():
            r.status, r.confidence = check.CHECK, "check"

    def test_confirm_rest_takes_only_complete_tags_of_the_type(self):
        self.held_back()
        t3 = self.job.results["T3"]
        del t3.dims["C"], t3.exact["C"]
        res = self.client.post("/api/jobs/t/confirm-rest", json={"type": 10, "tags": ["T1", "T2", "T3"]})
        self.assertEqual(res.status_code, 200, res.text)
        out = res.json()
        self.assertEqual(out["confirmed"], ["T1", "T2"])
        self.assertIn("C", out["skipped"]["T3"])
        self.assertEqual((self.job.results["T1"].status, self.job.results["T1"].confidence), (check.OK, "confirmed"))
        self.assertEqual(t3.confidence, "check")

    def test_confirm_rest_measures_as_the_chosen_type_and_skips_unique(self):
        self.held_back()
        t1 = self.job.results["T1"]
        t1.dwg_type, t1.dims, t1.exact = 11, {"A": 999}, {"A": 999.0}   # taken for another type; the drawing is a 10
        self.job.results["T2"].status = check.UNIQUE_SKIPPED
        out = self.client.post("/api/jobs/t/confirm-rest", json={"type": 10, "tags": ["T1", "T2", "T3"]}).json()
        self.assertEqual(out["confirmed"], ["T1", "T3"])
        self.assertEqual((t1.dwg_type, t1.dims), (10, {"A": 270, "B": 250, "C": 71}))
        self.assertIn("unique", out["skipped"]["T2"])

    def test_confirm_rest_marks_its_tags_auto_confirmed_until_checked_one_by_one(self):
        self.held_back()
        self.client.post("/api/jobs/t/confirm-rest", json={"type": 10, "tags": ["T1", "T2"]})
        rows = {r["tag"]: r for r in self.client.get("/api/jobs/t").json()["rows"]}
        self.assertEqual((rows["T1"]["auto_confirmed"], rows["T3"]["auto_confirmed"]), (True, False))
        self.assertIn("Confirm all", report.review_note(self.job.results["T1"]))
        self.post("T1", {})   # looked at on its own and confirmed
        self.assertFalse(self.job.results["T1"].to_dict()["auto_confirmed"])
        self.assertNotIn("Confirm all", report.review_note(self.job.results["T1"]))

    def test_auto_confirmed_tags_stay_in_their_group_for_the_review_page_only(self):
        self.held_back()
        group = self.client.get("/api/jobs/t/review").json()["groups"][0]
        self.client.post("/api/jobs/t/confirm-rest", json={"type": 10, "tags": ["T1", "T2", "T3"], "group": group["id"]})
        self.assertEqual(self.client.get("/api/jobs/t/review").json()["groups"], [])   # nothing left on the results
        again = self.client.get("/api/jobs/t/review?done=1").json()["groups"]
        self.assertEqual([(g["id"], g["tags"]) for g in again], [(group["id"], ["T1", "T2", "T3"])])

    def test_sheet_picture_without_its_text_and_the_text_to_lay_over_it(self):
        shutil.copy(INTERNAL_PDF, config.LIBRARY_DIR / "internal" / "source.pdf")
        texts = self.client.get("/api/library/internal/type_10/texts")
        self.assertEqual(texts.status_code, 200, texts.text)
        out = texts.json()
        letters = {t["text"] for t in out["texts"]}
        self.assertTrue({"A", "B", "C"} <= letters, letters)
        a = next(t for t in out["texts"] if t["text"] == "A")
        self.assertTrue(0 <= a["x"] <= out["width"] and 0 <= a["y"] <= out["height"] and a["size"] > 0)
        self.assertIn("angle", a)
        import pymupdf
        large = pymupdf.Pixmap(self.client.get("/api/library/internal/type_10/large.png").content)
        bare = pymupdf.Pixmap(self.client.get("/api/library/internal/type_10/bare.png").content)
        self.assertEqual((bare.width, bare.height), (large.width, large.height))
        # where the A was, the picture without text is lighter: the letter is gone, its dimension line stays
        x, y, r = int(a["x"]), int(a["y"]), max(2, int(a["size"] / 3))
        ink = lambda pix: sum(255 - pix.pixel(i, j)[0] for i in range(x - r, x + r) for j in range(y - r, y + r))
        self.assertLess(ink(bare), ink(large) * 0.6)

    def test_confirm_rest_skips_drawings_that_dont_fit_the_type(self):
        self.held_back()
        out = self.client.post("/api/jobs/t/confirm-rest", json={"type": 11, "tags": ["T1"]}).json()
        self.assertEqual(out["confirmed"], [])
        self.assertIn("doesn't fit Type 11", out["skipped"]["T1"])

    def test_tag_without_values_refused(self):
        r = self.job.results["T1"]
        r.client_type, r.dwg_type, r.exact, r.dims = 99, None, {}, {}   # a type not on the sheet, nothing measured
        res = self.client.post("/api/jobs/t/mark/T1", json={"type": None, "marks": {}})
        self.assertEqual(res.status_code, 422)
        self.assertIn("nothing to confirm", res.json()["detail"])

    def test_unique_tag_not_confirmed(self):
        self.job.results["T1"].status = check.UNIQUE_SKIPPED
        self.assertIn("unique", self.post("T1", {}, status=422)["detail"])

    def test_teaching_skips_unique_tags(self):
        self.job.results["T2"].status = check.UNIQUE_SKIPPED
        out = self.post("T1", self.marks_like_tool(self.get(), "A"))
        self.assertTrue(out["taught"])
        self.assertNotIn("T2", out["measured_again"])
        self.assertEqual(self.job.results["T2"].status, check.UNIQUE_SKIPPED)

    def test_other_type_starts_unmeasured_and_is_confirmed_as_that_type(self):
        res = self.client.get("/api/jobs/t/mark/T1?type=1")
        self.assertEqual({l["status"] for l in res.json()["letters"]}, {"missing"})
        pts = [p for p in res.json()["drawing"]["points"] if p["view"] == "top"]
        a = pts[0]
        b = next(p for p in pts if abs(p["x"] - a["x"]) > 1e-6)
        marks = {L: {"points": [a["id"], b["id"]], "axis": "x"} for L in ("A", "B", "C")}
        res = self.client.post("/api/jobs/t/mark/T1", json={"type": 1, "marks": {"A": marks["A"]}})
        self.assertEqual(res.status_code, 422, "the tool's Type 10 values must not stand in for Type 1's B and C")
        res = self.client.post("/api/jobs/t/mark/T1", json={"type": 1, "marks": marks})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual((self.job.results["T1"].dwg_type, sorted(self.job.results["T1"].exact)), (1, ["A", "B", "C"]))

    def test_confirm_refused_while_a_letter_has_no_value(self):
        self.job.results["T1"].exact.pop("B")
        self.assertIn("Mark B first", self.post("T1", {}, status=422)["detail"])

    def test_zero_length_refused(self):
        data = self.get()
        line = next(l["line"] for l in data["letters"] if l["letter"] == "A")
        pts = [p for p in data["drawing"]["points"] if p["view"] == line["view"]]
        a = pts[0]
        b = next(p for p in pts[1:] if abs(p[line["axis"]] - a[line["axis"]]) < 1e-9)
        out = self.post("T1", {"A": {"points": [a["id"], b["id"]], "axis": line["axis"]}}, status=422)
        self.assertIn("give no length", out["detail"])

    def test_mark_without_cached_drawing(self):
        self.job.results["T1"].sha256 = "missing"
        res = self.client.get("/api/jobs/t/mark/T1")
        self.assertEqual(res.status_code, 404)
        self.assertIn("no longer cached", res.json()["detail"])


if __name__ == "__main__":
    unittest.main()
