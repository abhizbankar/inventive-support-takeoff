"""Finding the drawing reader: AutoCAD (any vertical) before DWG TrueView, newest first."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support_takeoff import config


def _install(root: Path, folder: str) -> Path:
    (root / folder).mkdir(parents=True)
    exe = root / folder / "accoreconsole.exe"
    exe.write_bytes(b"")
    return root / folder


class ReaderDetectionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sc_readers_"))
        self.program_files = self.tmp / "Program Files"
        (self.program_files / "Autodesk").mkdir(parents=True)
        env = {k: v for k, v in os.environ.items() if k != "SC_ACCORECONSOLE"}
        env.update(ProgramFiles=str(self.program_files), ProgramW6432=str(self.program_files))
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _registry(self, products):
        return mock.patch.object(config, "_registered_products", lambda: iter(products))

    def test_autocad_is_preferred_over_a_newer_trueview(self):
        acad = _install(self.tmp / "D", "AutoCAD 2025")            # installed on another drive: only the registry knows
        viewer = _install(self.program_files / "Autodesk", "DWG TrueView 2027 - English")
        products = [("AutoCAD Plant 3D 2025 - English", acad), ("AutoCAD 2025 - English", acad)]
        with self._registry(products):
            readers = config.find_readers()
            best = config.find_reader()
        self.assertEqual([r.name for r in readers], ["AutoCAD 2025", "DWG TrueView 2027"])
        self.assertEqual(best.exe, acad / "accoreconsole.exe")
        self.assertEqual(readers[1].exe, viewer / "accoreconsole.exe")

    def test_newest_autocad_wins(self):
        _install(self.program_files / "Autodesk", "AutoCAD 2024")
        _install(self.program_files / "Autodesk", "AutoCAD 2026")
        with self._registry([]):
            self.assertEqual(config.find_reader().name, "AutoCAD 2026")

    def test_autocad_lt_alone_is_reported_not_used(self):
        (self.program_files / "Autodesk" / "AutoCAD LT 2025").mkdir()   # LT has no accoreconsole.exe
        with self._registry([]):
            self.assertIsNone(config.find_reader())
            self.assertTrue(config.autocad_lt_installed())

    def test_override_wins(self):
        viewer = _install(self.program_files / "Autodesk", "DWG TrueView 2027 - English")
        acad = _install(self.program_files / "Autodesk", "AutoCAD 2025")
        with self._registry([]), mock.patch.dict(os.environ, {"SC_ACCORECONSOLE": str(viewer / "accoreconsole.exe")}):
            self.assertEqual(config.find_reader().exe, viewer / "accoreconsole.exe")
        self.assertTrue((acad / "accoreconsole.exe").is_file())


if __name__ == "__main__":
    unittest.main()
