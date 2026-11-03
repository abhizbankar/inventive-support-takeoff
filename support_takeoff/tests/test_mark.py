"""Tests for the quick-mark review: where each letter sits on the type sheet's picture, the points on a drawing, and
two marked points turned into the edges the tool measures between.

    python -m unittest support_takeoff.tests.test_mark -v
"""
import unittest

import pymupdf

from support_takeoff import mark
from support_takeoff.check import TagResult
from support_takeoff.sheet_reader import Element
from support_takeoff.tests.test_pipeline import EXTERNAL_PDF, INTERNAL_PDF, LIBRARIES, setUpModule  # noqa: F401

PDFS = {"internal": INTERNAL_PDF, "external": EXTERNAL_PDF}
# Letters whose red dimension line the sheet reader does not find (it can't measure them either): only their label
# is highlighted, and the types page says the highlight is incomplete.
EXPECTED_MISSES = ["external 16 A", "external 16 B", "external 16 C", "external 16 D", "external 24 B", "external 24 C"]


def _red_near(pix: pymupdf.Pixmap, x: float, y: float, reach: int = 4) -> bool:
    """A red line here: the sheets draw hairlines, which render as faint as (255, 240, 240) away from the arrowheads."""
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            px, py = int(round(x)) + dx, int(round(y)) + dy
            if 0 <= px < pix.width and 0 <= py < pix.height:
                r, g, b = pix.pixel(px, py)[:3]
                if r > 200 and r - g >= 12 and r - b >= 12:
                    return True
    return False


class PdfMarksTest(unittest.TestCase):
    """Each letter's red dimension line and label, kept so the review can light it up on the sheet's picture."""

    def test_every_letter_has_a_mark(self):
        misses = []
        for cls, library in LIBRARIES.items():
            for entry in library["types"]:
                dims = {d["letter"]: d for d in entry["template"]["dims"]}
                for letter in entry["dims"]:
                    m = dims.get(letter, {}).get("mark")
                    if not m:
                        misses.append(f"{cls} {entry['type']} {letter}")
                        self.assertIn(letter, entry["template"]["labels"], f"{cls} {entry['type']} {letter}: no label")
                        continue
                    x1, y1, x2, y2 = m["line"]
                    self.assertTrue(abs(x1 - x2) < 0.01 or abs(y1 - y2) < 0.01, f"{cls} {entry['type']} {letter}")
                    lx0, ly0, lx1, ly1 = m["label"]
                    self.assertGreater((lx1 - lx0) * (ly1 - ly0), 0)
        self.assertEqual(misses, EXPECTED_MISSES)

    def test_marks_land_on_red_pixels(self):
        for cls, library in LIBRARIES.items():
            doc = pymupdf.open(PDFS[cls])
            sample = [t for t in library["types"] if t["template"]["dims"]][:3]
            for entry in sample:
                page = doc[entry["page"] - 1]
                clip = pymupdf.Rect(entry["bbox"]) * page.rotation_matrix
                pix = page.get_pixmap(clip=clip, dpi=300)
                for d in entry["template"]["dims"]:
                    if not d.get("mark"):
                        continue
                    x1, y1, x2, y2 = d["mark"]["line"]
                    for p in ((x1, y1), ((x1 + x2) / 2, (y1 + y2) / 2), (x2, y2)):   # both arrow tips and the line
                        x, y = mark.to_image(p, page.rotation_matrix, list(clip), 300)
                        self.assertTrue(_red_near(pix, x, y), f"{cls} type {entry['type']} {d['letter']} at {x:.0f},{y:.0f}")


class PointsTest(unittest.TestCase):
    """A drawing as points to click, and two clicked points as the edges the tool measures between."""

    def setUp(self):
        self.channel = Element("channel", "v", [0, 0, 4.13, 56])
        self.plate = Element("plate", "h", [0, 56, 4.13, 56.6])
        self.points = mark.corner_points({"top": [self.channel, self.plate], "front": [Element("channel", "h", [0, 0, 30, 4.13])]})

    def at(self, view, x, y):
        return next(p["id"] for p in self.points if p["view"] == view and abs(p["x"] - x) < 1e-9 and abs(p["y"] - y) < 1e-9)

    def test_corners_once_channel_first(self):
        top = [p for p in self.points if p["view"] == "top"]
        self.assertEqual(len(top), 6)
        shared = [p for p in top if abs(p["y"] - 56) < 1e-9]
        self.assertEqual([p["i"] for p in shared], [0, 0])

    def test_pick_becomes_edges(self):
        picks, why = mark.picks_from_marks(self.points, {"A": {"points": [self.at("top", 0, 0), self.at("top", 0, 56)], "axis": "y"}})
        self.assertEqual(why, "")
        self.assertEqual(picks, {"A": [{"view": "top", "i": 0, "side": "min", "axis": "y"},
                                       {"view": "top", "i": 0, "side": "max", "axis": "y"}]})

    def test_other_view_refused(self):
        self.assertEqual(mark.picks_from_marks(self.points, {"C": {"points": [self.at("top", 0, 0), self.at("front", 30, 0)], "axis": "x"}}),
                         ({}, "C: both points must be in the same view"))

    def test_zero_length_refused(self):
        self.assertEqual(mark.picks_from_marks(self.points, {"C": {"points": [self.at("top", 0, 0), self.at("top", 4.13, 0)], "axis": "y"}}),
                         ({}, "C: the two points give no length that way"))

    def test_diagonal_measured_along_axis(self):
        picks, why = mark.picks_from_marks(self.points, {"D": {"points": [self.at("top", 0, 0), self.at("top", 4.13, 56.6)], "axis": "x"}})
        self.assertEqual([(e["i"], e["side"], e["axis"]) for e in picks["D"]], [(0, "min", "x"), (1, "max", "x")])

    def test_every_corner_of_every_shape_is_a_point(self):
        # a bracket (trapezoid) the tool doesn't count as a channel or plate, sharing one corner with the channel
        bracket = [(4.13, 10), (8, 10), (8, 14), (4.13, 16)]
        points = mark.corner_points({"top": [self.channel]}, {"top": [bracket]})
        loose = [(p["x"], p["y"]) for p in points if p["i"] is None]
        self.assertEqual(sorted(loose), [(4.13, 10), (4.13, 16), (8, 10), (8, 14)])
        self.assertEqual(len(points), 8)

    def test_loose_point_measures_from_its_coordinate(self):
        points = mark.corner_points({"top": [self.channel]}, {"top": [[(4.13, 10), (8, 10), (8, 14)]]})
        at = {(p["x"], p["y"]): p["id"] for p in points}
        picks, why = mark.picks_from_marks(points, {"D": {"points": [at[(0, 0)], at[(8, 14)]], "axis": "x"}})
        self.assertEqual(why, "")
        self.assertEqual(picks["D"], [{"view": "top", "i": 0, "side": "min", "axis": "x"},
                                      {"view": "top", "i": None, "coord": 8, "axis": "x"}])

    def test_unknown_point_and_axis_refused(self):
        self.assertEqual(mark.picks_from_marks(self.points, {"A": {"points": [0, 999], "axis": "y"}}), ({}, "A: unknown point"))
        self.assertEqual(mark.picks_from_marks(self.points, {"A": {"points": [0], "axis": "y"}}), ({}, "A: mark two points"))
        self.assertEqual(mark.picks_from_marks(self.points, {"A": {"points": [0, 1], "axis": "z"}}),
                         ({}, "A: a length runs across or up and down"))


class LetterStatesTest(unittest.TestCase):
    def test_unproved_value_is_check_even_when_its_checks_pass(self):
        r = TagResult("T", 1, "NOT AN EXACT MATCH", exact={"A": 265.0, "B": 265.0}, checks={"A": [["x", True]], "B": [["x", True]]},
                      notes=["A = 265 mm is not confirmed by a dimension on the drawing, and its plates differ: check it by hand"])
        states = {s["letter"]: s["status"] for s in mark.letter_states(r, ["A", "B", "C"])}
        self.assertEqual(states, {"A": "check", "B": "agrees", "C": "missing"})


if __name__ == "__main__":
    unittest.main()
