"""The page's own files are checked for a newer version on every load, so an update shows without a hard refresh.

    python -m unittest support_takeoff.tests.test_static -v
"""
import unittest

from fastapi.testclient import TestClient

from support_takeoff import app as app_module


class StaticCacheTest(unittest.TestCase):
    def test_scripts_and_pages_are_revalidated(self):
        client = TestClient(app_module.app)
        for path in ("/static/review.js", "/static/mark.js", "/static/app.css", "/review", "/",
                     "/tag", "/static/tag.js", "/static/tagview.js", "/static/tag.css"):
            res = client.get(path)
            self.assertEqual(res.status_code, 200, path)
            self.assertIn("no-cache", res.headers.get("cache-control", ""), path)

    def test_every_page_checks_the_browser_first(self):
        # oldbrowser.js must run before the page's own scripts, which old browsers can't run.
        client = TestClient(app_module.app)
        self.assertEqual(client.get("/static/oldbrowser.js").status_code, 200)
        for path in ("/", "/review", "/tag", "/types"):
            page = client.get(path).text
            first = page.find("<script")
            self.assertGreater(first, -1, path)
            self.assertTrue(page.startswith('<script src="/static/oldbrowser.js">', first), path)


if __name__ == "__main__":
    unittest.main()
