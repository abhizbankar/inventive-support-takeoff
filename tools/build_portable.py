"""Build the package to send to users. They need no Python, no install and no admin rights.

    .venv\\Scripts\\python tools\\build_portable.py [--with-sheets]

Makes dist\\Support Take-off\\ and dist\\Support Take-off.zip, containing:
    Start Support Take-off.cmd   double-click to start
    README.txt                   for the user
    runtime\\                     python.org's embeddable Python (signed by the PSF) plus the app's packages
    app\\support_takeoff\\         the tool; app\\data\\ is created on first run

--with-sheets also ships the type sheets loaded on this PC, so the user doesn't have to load them.
Run it with the same Python version the package should carry (the .venv's).
"""
import argparse
import compileall
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
NAME = "Support Take-off"
VERSION = ".".join(map(str, sys.version_info[:3]))
EMBED_URL = f"https://www.python.org/ftp/python/{VERSION}/python-{VERSION}-embed-amd64.zip"

LAUNCHER = """@echo off
rem Support Take-off: double-click to start. Close this window to stop.
title Support Take-off
cd /d "%~dp0"
"%~dp0runtime\\python.exe" -m support_takeoff %*
if errorlevel 1 pause
"""

README = """Support Take-off
================

Matches support drawings (DWG) to the client's type sheet, measures their sides in mm
and writes the client report.

Start
-----
1. Copy the "Support Take-off" folder to your own PC, for example to Documents or C:\\Tools.
   Don't run it from a network drive or from inside the zip.
   If you downloaded the zip: right-click it, choose Properties, tick Unblock, click OK,
   then extract it. Otherwise Windows asks "Do you want to run this file?"; click Run.
2. Double-click "Start Support Take-off".
   Your browser opens the tool. Keep the black window open while you work.
   Close it to stop the tool.

You need AutoCAD (full AutoCAD or a vertical such as Plant 3D; AutoCAD LT can't be used)
or the free Autodesk DWG TrueView. The tool finds it by itself, and the top right of the
page shows which one it uses.

Nothing is installed and nothing leaves your PC. To remove the tool, delete the folder.
"""


def fetch_runtime(target: Path) -> None:
    cached = DIST / "_downloads" / Path(EMBED_URL).name
    if not cached.is_file():
        cached.parent.mkdir(parents=True, exist_ok=True)
        print(f"Downloading {EMBED_URL}")
        with urllib.request.urlopen(EMBED_URL, timeout=60) as res, cached.open("wb") as fh:
            shutil.copyfileobj(res, fh)
    with zipfile.ZipFile(cached) as zf:
        zf.extractall(target)
    # The ._pth file is the embeddable Python's whole search path: add the packages and the app.
    pth = next(target.glob("python3*._pth"))
    stdlib = next(target.glob("python3*.zip")).name
    pth.write_text("\n".join([stdlib, ".", r"Lib\site-packages", r"..\app", "import site", ""]), encoding="ascii")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--with-sheets", action="store_true", help="include the type sheets loaded on this PC")
    args = parser.parse_args()
    if sys.maxsize < 2**32:
        sys.exit("Run this with 64-bit Python.")

    out = DIST / NAME
    if out.exists():
        shutil.rmtree(out)
    runtime, app = out / "runtime", out / "app"
    fetch_runtime(runtime)

    site = runtime / "Lib" / "site-packages"
    print("Installing packages")
    pip = [sys.executable, "-m", "pip", "install", "--target", str(site), "--prefer-binary",
           "--disable-pip-version-check", "--no-warn-script-location", "-q"]
    wanted = [line.strip() for line in (ROOT / "requirements.txt").read_text().splitlines() if line.strip()]
    # PyMuPDF 2 pulls in ~110 MB of AI layout extras (onnxruntime, numpy, networkx…) that reading
    # vector lines and words never touches, so it goes in alone.
    pdf = [r for r in wanted if r.lower().startswith("pymupdf")]
    subprocess.run(pip + [r for r in wanted if r not in pdf], check=True)
    shutil.rmtree(site / "bin", ignore_errors=True)   # console-script launchers point at this PC's Python
    subprocess.run(pip + ["--no-deps"] + pdf, check=True)
    shutil.rmtree(site / "bin", ignore_errors=True)

    shutil.copytree(ROOT / "support_takeoff", app / "support_takeoff",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "tests"))
    if args.with_sheets:
        library = ROOT / "data" / "library"
        if library.is_dir():
            shutil.copytree(library, app / "data" / "library")
            print("Included the type sheets from", library)

    # Compiled once here, so the first start on the user's PC is quick.
    for folder in (app, site):
        compileall.compile_dir(folder, quiet=1, workers=0)

    # The packaged Python must start the app on its own (its data goes to a scratch folder, not the package).
    with tempfile.TemporaryDirectory() as scratch:
        subprocess.run([str(runtime / "python.exe"), "-c", "import support_takeoff.app, pymupdf; print('Self-check passed')"],
                       check=True, cwd=out, env={**os.environ, "SC_DATA_DIR": scratch})

    # Windows line endings, written once: newline="\r\n" turns each "\n" into CRLF (don't add "\r" as well).
    (out / f"Start {NAME}.cmd").write_text(LAUNCHER, encoding="ascii", newline="\r\n")
    (out / "README.txt").write_text(README, encoding="utf-8", newline="\r\n")

    archive = shutil.make_archive(str(DIST / NAME), "zip", DIST, NAME)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"Built {out} ({size / 1e6:.0f} MB)")
    print(f"Zip   {archive} ({Path(archive).stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
