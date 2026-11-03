"""How well the drawings folder and the client list belong together, so the page can say so plainly.

    python -m unittest support_takeoff.tests.test_list_match -v
"""
import unittest
from types import SimpleNamespace

from support_takeoff import app as app_module
from support_takeoff import check
from support_takeoff.check import TagResult


def client(*tags):
    return SimpleNamespace(tags=[SimpleNamespace(tag=t) for t in tags])


class ListMatchTest(unittest.TestCase):
    def test_no_drawing_in_the_list(self):
        final = [TagResult("TAG-0004", None, check.NOT_IN_LIST),
                 TagResult("TAG-0005", None, check.NOT_IN_LIST)]
        match = app_module._list_match(client("TAG-0001", "TAG-0002", "TAG-0003"), final)
        self.assertEqual(match, {"listed": 3, "drawings": 2, "in_list": 0,
                                 "list_example": "TAG-0001", "drawing_example": "TAG-0004"})

    def test_a_drawing_marked_unique_earlier_is_still_not_in_the_list(self):
        final = [TagResult("TAG-0004", None, check.UNIQUE_SKIPPED),
                 TagResult("TAG-0005", None, check.NOT_IN_LIST)]
        self.assertEqual(app_module._list_match(client("TAG-0001"), final)["in_list"], 0)

    def test_some_drawings_in_the_list(self):
        final = [TagResult("A-1", 3, check.OK), TagResult("A-2", 3, check.NO_DWG),
                 TagResult("B-9", None, check.NOT_IN_LIST)]
        match = app_module._list_match(client("A-1", "A-2"), final)
        self.assertEqual((match["listed"], match["drawings"], match["in_list"]), (2, 2, 1))


if __name__ == "__main__":
    unittest.main()
