# Inventive Support Take-off

Measures pipe-support drawings against the client's type sheet and writes the client report, so engineers don't have to open every DWG by hand.

![The start page: type sheet, client list and drawings](Screenshots/01-start.png)

Everything runs on your own PC. No drawing, sheet or list leaves it.

## Features

- Find which type on the client's typical-support PDF each drawing (DWG) is
- Check that type against the client's support list
- Measure the sides (A, B, C…) in exact mm from the drawing's own geometry
- Write the client report (TAG NUMBER, TYPE, A–Z) as Excel and .ods, with a QC sheet
- Hold back any drawing that differs from the sheet, with the reason in plain words, instead of guessing
- Review held-back tags in a few clicks: confirm the values, or mark a side once and the tool measures the rest of that type the same way
- Keep working through a revised type sheet with no code change, because every type is read from the PDF

## How it works

1. **Read the sheet.** The type sheet PDF says which types exist and, through its red arrows, between which edges each letter runs.
2. **Read the drawings.** `accoreconsole.exe` lists each DWG's geometry from a temporary copy, so the original is never touched.
3. **Match and measure.** Each drawing is matched to a type, and every length comes from the drawing itself.
4. **Hold back what can't be proved.** Anything that differs from the sheet goes to review, with the reason in plain words.
5. **Write the report.** The measured tags go into the client report, with a QC sheet and a commented copy of the client list.

## Where it stands

The goal is more than 300 supports in a few hours. By hand, an engineer does about 300 in a 9-hour shift. Of the 72 types on the two sheets, 51 are measured automatically and the other 21 go to manual work. Open work is in the [roadmap](docs/ROADMAP.md).

## Screenshots

All 8 screens are in [Screenshots/](Screenshots/). Client names and tags are redacted.

| | |
| --- | --- |
| ![Results](Screenshots/02-results.png) **Results.** How many tags were measured, which need a look, and the client report ready to download. | ![A tag's detail](Screenshots/03-tag-detail.png) **A tag's detail.** The measured sides, the drawing with each side drawn on it, and the type on the sheet. |
| ![Review a group](Screenshots/04-review-group.png) **Tags to check.** The held-back tags of one type side by side, to confirm in one go. | ![Mark the sides](Screenshots/05-mark-the-sides.png) **Mark the sides.** Click two points on the drawing and type the letter. Pointing at a letter lights it up on the sheet. |
| ![Auto confirmed](Screenshots/06-auto-confirmed.png) **Fixed by auto confirm.** Tags confirmed with *Confirm all* stay greyed in their own tab, to look over later. | ![Sheet turned](Screenshots/07-sheet-turned.png) **Turn or mirror the sheet** to lie as the drawing does. The writing stays the right way up. |

![The type sheets page](Screenshots/08-type-sheets.png)

## Tech stack

| Part | Built with |
| --- | --- |
| Pages | Plain HTML, CSS and JavaScript |
| Server | Python 3.12, FastAPI, uvicorn |
| Reading drawings | `accoreconsole.exe`, from DWG TrueView or AutoCAD |
| Reading type sheets | PyMuPDF |
| Reports | openpyxl, odfpy |

## Getting started

Requirements: Windows, Python 3.12 (3.11 or newer works; tick "Add python.exe to PATH" when installing it from [python.org](https://www.python.org/downloads/)), and **DWG TrueView** (free, from Autodesk) or **AutoCAD**. AutoCAD LT has no headless console and can't be used.

```powershell
git clone https://github.com/abhizbankar/inventive-support-takeoff.git
cd inventive-support-takeoff
.\start.bat
```

Or double-click `start.bat`. The first run creates a private Python environment in `.venv\` and installs the requirements, which takes about a minute and needs internet. The browser then opens <http://127.0.0.1:8765>. Later runs start in a few seconds. After a `git pull` that changes `requirements.txt`, `start.bat` installs the new versions by itself.

Load your files in the three panels: the type sheet PDF, the client list (Excel) and the folder of DWGs. Then click **Run check**. The [user guide](docs/user-guide.md) covers every screen.

Full setup, settings and the checks CI runs: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). How it is built: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). All the docs: [docs/](docs/README.md).

## Project structure

```
start.bat                  set up and start (Windows)
requirements.txt           pinned Python packages
support_takeoff/
  app.py                   the local web server and its API
  reader/                  runs accoreconsole and parses its LIST output
  analyze/                 views, channels, plates and joints of a drawing
  sheet_reader.py          reads each type's views and red dimension lines from the PDF
  type_library.py          builds and caches the type library of a sheet
  check.py                 matches a drawing to a type and measures it
  batch.py                 a folder of drawings against a client list
  teach.py, mark.py        the review: confirming, marking sides, taught rules
  report.py                the client report, QC sheet and commented client list
  static/                  the pages
  tests/
tools/                     portable build, screenshots, batch evaluation
Screenshots/               every screen, for this README and the user guide
docs/                      user guide, architecture, development notes and decisions
```

## License

Proprietary. All rights reserved.
