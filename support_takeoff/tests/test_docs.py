"""The docs stay in step with the repo: every page and picture they link to exists.

    python -m unittest support_takeoff.tests.test_docs -v
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = [ROOT / "README.md", ROOT / "CLAUDE.md", *sorted((ROOT / "docs").glob("*.md"))]
LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")


class DocsTest(unittest.TestCase):
    def test_linked_files_exist(self):
        for doc in DOCS:
            for target in LINK.findall(doc.read_text(encoding="utf-8")):
                if re.match(r"[a-z]+:", target):   # a web address
                    continue
                with self.subTest(doc=doc.name, link=target):
                    self.assertTrue((doc.parent / target).exists(), f"{doc.name} links to {target}, which doesn't exist")

    def test_every_screenshot_is_used(self):
        used = "".join(d.read_text(encoding="utf-8") for d in DOCS)
        for image in sorted((ROOT / "docs" / "images").glob("*.png")):
            with self.subTest(image=image.name):
                self.assertIn(image.name, used, f"{image.name} isn't shown in any doc: use it or remove it")

    def test_the_docs_are_there(self):
        for name in ("user-guide.md", "how-it-works.md", "learnings.md"):
            self.assertTrue((ROOT / "docs" / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()
