"""Reading a type sheet reports how far it has got, so the page can show a progress bar instead of a still message.

    python -m unittest support_takeoff.tests.test_progress -v
"""
import tempfile
import unittest
from pathlib import Path

import pymupdf

from support_takeoff.tests.test_pipeline import INTERNAL_PDF
from support_takeoff.type_library import build_library


class ProgressTest(unittest.TestCase):
    def test_reading_a_sheet_counts_pages_then_types(self):
        if not INTERNAL_PDF.is_file():
            self.skipTest("Reference PDF not found")
        seen = []
        library = build_library(INTERNAL_PDF, "internal", Path(tempfile.mkdtemp()), on_progress=lambda *a: seen.append(a))
        pages, types = len(pymupdf.open(INTERNAL_PDF)), len(library["types"])
        totals = {total for _, total, _ in seen}
        self.assertEqual(totals, {pages + types})
        done = [d for d, _, _ in seen]
        self.assertEqual(done, sorted(done))
        self.assertEqual(done[-1], pages + types)
        self.assertTrue(seen[0][2].startswith("Reading page 1 of"))
        self.assertTrue(any(text.startswith("Reading the types: Type ") for _, _, text in seen))


class ProgressEndpointTest(unittest.TestCase):
    def test_progress_while_reading_and_idle_after(self):
        from fastapi.testclient import TestClient
        from support_takeoff import app as app_module
        client = TestClient(app_module.app)
        self.assertEqual(client.get("/api/library/internal/progress").json(), {"state": "idle"})
        seen = []

        def read(report):
            report(3, 48, "Reading page 3 of 8")
            seen.append(client.get("/api/library/internal/progress").json())
        app_module._reading("internal", read)
        self.assertEqual(seen, [{"state": "reading", "done": 3, "total": 48, "text": "Reading page 3 of 8"}])
        self.assertEqual(client.get("/api/library/internal/progress").json(), {"state": "idle"})


if __name__ == "__main__":
    unittest.main()
