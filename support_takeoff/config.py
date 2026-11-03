"""Paths and tunables. Anything here can be overridden with an SC_* environment variable."""
import os
import re
from dataclasses import dataclass
from pathlib import Path

APP_NAME = os.environ.get("SC_APP_NAME", "Support Take-off")

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent


def _data_dir() -> Path:
    """data\\ next to the app, or the user's local app data when the app sits in a read-only folder."""
    if os.environ.get("SC_DATA_DIR"):
        return Path(os.environ["SC_DATA_DIR"])
    beside = PROJECT_DIR / "data"
    try:
        beside.mkdir(exist_ok=True)
        probe = beside / ".write-test"
        probe.write_text("")
        probe.unlink()
        return beside
    except OSError:
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Support Take-off" / "data"


DATA_DIR = _data_dir()
CACHE_DIR = DATA_DIR / "cache"
LIBRARY_DIR = DATA_DIR / "library"
JOBS_DIR = DATA_DIR / "jobs"
STATIC_DIR = PACKAGE_DIR / "static"

# How many accoreconsole processes may run at once. Each takes ~1.5 s per DWG.
POOL_SIZE = int(os.environ.get("SC_POOL_SIZE", "4"))
CONSOLE_TIMEOUT_S = int(os.environ.get("SC_CONSOLE_TIMEOUT", "30"))

# mm per DWG drawing unit. The model extractor draws every support at 1 unit = 10 mm. Fixed on purpose:
# inferring it from the drawing could silently pick a wrong scale if the client changes channel section.
DWG_UNIT_MM = float(os.environ.get("SC_DWG_UNIT_MM", "10"))
# Slotted channel widths in mm that count as members: 41.3 mm strut (internal sheet), 50 and 100 mm channel
# (external sheet). Each type sheet uses the sizes it draws; add one here (e.g. "41.3,50,100,21") if the
# client adds a section. A drawing whose members are another size matches no type and goes to manual work.
CHANNEL_WIDTHS_MM = tuple(float(w) for w in os.environ.get("SC_CHANNEL_WIDTHS_MM", "41.3,50,100").split(","))
CHANNEL_WIDTH_MM = CHANNEL_WIDTHS_MM[0]
# Geometric tolerance in mm when deciding that two faces touch or two widths are equal.
TOUCH_TOL_MM = 1.0
WIDTH_TOL_MM = 0.2

HOST = os.environ.get("SC_HOST", "127.0.0.1")
PORT = int(os.environ.get("SC_PORT", "8765"))

CLASSES = ("internal", "external")


@dataclass(frozen=True)
class Reader:
    """An installed AutoCAD or DWG TrueView whose headless console can read the drawings."""
    exe: Path
    name: str    # e.g. "AutoCAD Plant 3D 2025", "DWG TrueView 2027"

    @property
    def rank(self) -> tuple:
        year = re.search(r"20\d\d", self.name)
        return ("TrueView" not in self.name, int(year.group()) if year else 0)


def _registered_products():
    """(product name, install folder) for every AutoCAD-family product and DWG TrueView in the registry.

    The registry also finds installs outside C:\\Program Files and names verticals such as Plant 3D."""
    try:
        import winreg
    except ImportError:
        return
    for family in ("AutoCAD", "DWG TrueView"):
        try:
            root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Autodesk\{family}")
        except OSError:
            continue
        with root:
            for release in _subkeys(winreg, root):
                with winreg.OpenKey(root, release) as rel:
                    for product in _subkeys(winreg, rel):
                        if ":" not in product:     # ACAD-8101:409, dwgviewr-A128:409 (product:language)
                            continue
                        with winreg.OpenKey(rel, product) as key:
                            folder = _value(winreg, key, "AcadLocation") or _value(winreg, key, "Location")
                            name = _value(winreg, key, "ProductName") or f"{family} {release}"
                            if folder:
                                yield name, Path(folder)


def _subkeys(winreg, key):
    i = 0
    while True:
        try:
            yield winreg.EnumKey(key, i)
        except OSError:
            return
        i += 1


def _value(winreg, key, name):
    try:
        return str(winreg.QueryValueEx(key, name)[0]).strip()
    except OSError:
        return ""


def _clean(name: str) -> str:
    return re.sub(r"\s+-\s+\w+$", "", name).strip()     # "DWG TrueView 2027 - English" -> "DWG TrueView 2027"


def find_readers() -> list[Reader]:
    """Every installed console, best first: AutoCAD (any vertical) before TrueView, newest first.

    AutoCAD LT has no console, so it never appears here."""
    found: dict[Path, Reader] = {}
    for name, folder in _registered_products():
        exe = folder / "accoreconsole.exe"
        if exe.is_file():
            # Several verticals share one AutoCAD folder; keep the plainest name for it.
            reader = Reader(exe, _clean(name))
            if exe not in found or len(reader.name) < len(found[exe].name):
                found[exe] = reader
    roots = {Path(os.environ.get(var, default)) / "Autodesk"
             for var, default in (("ProgramFiles", r"C:\Program Files"), ("ProgramW6432", r"C:\Program Files"))}
    for root in roots:
        if root.is_dir():
            for d in root.iterdir():
                exe = d / "accoreconsole.exe"
                if exe.is_file() and exe not in found:
                    found[exe] = Reader(exe, _clean(d.name))
    return sorted(found.values(), key=lambda r: r.rank, reverse=True)


def find_reader() -> Reader | None:
    override = os.environ.get("SC_ACCORECONSOLE")
    if override:
        path = Path(override)
        return Reader(path, _clean(path.parent.name)) if path.is_file() else None
    readers = find_readers()
    return readers[0] if readers else None


def find_accoreconsole() -> Path | None:
    reader = find_reader()
    return reader.exe if reader else None


def autocad_lt_installed() -> bool:
    """AutoCAD LT can't run scripts headless; worth telling the user why it isn't used."""
    roots = {Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Autodesk"}
    return any(d.name.startswith("AutoCAD LT") for root in roots if root.is_dir() for d in root.iterdir())
