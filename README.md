# Inventive Support Take-off

Measures pipe-support drawings against the client's type sheet, so nobody has to open every DWG by hand.

For each support drawing (DWG), the tool:
- finds which type on the client's typical-support PDF it is;
- checks that type against the client's support list;
- measures its sides (A, B, C…) in mm, exactly, from the drawing's own geometry;
- writes the client report (TAG NUMBER, TYPE, A–Z) as Excel and .ods, with a QC sheet.

Drawings that don't match the sheet exactly are never guessed. They are held back for a quick review, where an engineer checks the lengths or marks the sides with a few clicks.

Everything runs on your own PC. No drawing, sheet or list leaves it.

![The start page: type sheet, client list and drawings](docs/images/01-start.png)

## Quick start

1. Install **Python 3.11 or newer** from [python.org](https://www.python.org/downloads/) (tick "Add python.exe to PATH").
2. Install **DWG TrueView** (free, from Autodesk) or have **AutoCAD**. The tool reads drawings through their built-in headless console, `accoreconsole.exe`. AutoCAD LT has no such console and can't be used.
3. Clone this repo and double-click **`start.bat`**.

The first run creates a private Python environment in `.venv\` and installs the requirements. It takes about a minute and needs internet. The browser then opens `http://127.0.0.1:8765`. Later runs start in a few seconds. After a `git pull` that changes `requirements.txt`, `start.bat` installs the new versions by itself.

Then load your files in the three panels: the type sheet PDF, the client list (Excel) and the folder of DWGs. Then click **Run check**.

## What it looks like

| | |
|---|---|
| ![Results](docs/images/02-results.png) **Results.** How many tags were measured, which need a look, and the client report ready to download. | ![A tag's detail](docs/images/03-tag-detail.png) **A tag's detail.** The measured sides, the drawing with each side drawn on it, and the type on the sheet. |
| ![Review a group](docs/images/04-review-group.png) **Tags to check.** The held-back tags of one type side by side, to confirm in one go. | ![Mark the sides](docs/images/05-mark-the-sides.png) **Mark the sides.** Click two points on the drawing and type the letter. Pointing at a letter lights it up on the sheet. |
| ![Auto confirmed](docs/images/06-auto-confirmed.png) **Fixed by auto confirm.** Tags confirmed with *Confirm all* stay greyed in their own tab, to look over later. | ![Sheet turned](docs/images/07-sheet-turned.png) **Turn or mirror the sheet** to lie as the drawing does. The writing stays the right way up. |

![The type sheets page](docs/images/08-type-sheets.png)

## Documentation

- [User guide](docs/user-guide.md): loading files, reading the results, reviewing held-back tags, downloads.
- [How it works](docs/how-it-works.md): reading DWGs and type sheets, matching, measuring, and what is never guessed.
- [Learnings](docs/learnings.md): the decisions that turned out right, and the traps hit along the way.

## Settings

Set these as environment variables before running `start.bat`:

| Variable | Default | What it sets |
|---|---|---|
| `SC_PORT` | `8765` | the local port the page is served on |
| `SC_DATA_DIR` | `data\` | where the drawing cache, type libraries, taught rules and job files are kept |
| `SC_ACCORECONSOLE` | found automatically | path to a specific `accoreconsole.exe` |
| `SC_POOL_SIZE` | `4` | drawings read at once |
| `SC_APP_NAME` | Support Take-off | the name in the page header and browser tab |
| `SC_DWG_UNIT_MM` | `10` | mm per drawing unit |
| `SC_CHANNEL_WIDTHS_MM` | `41.3,50,100` | member widths that count as channels; add a size if the client uses another section |

`start.bat --no-browser` starts the app without opening the browser.

## Tests

```
.venv\Scripts\python -m unittest discover -s support_takeoff/tests -t .
```

The tests that need a real sample job (type sheet PDFs, drawings and the hand-made report) look for it next to the repo, in `..\Reference - Support Take-off\`, and for the job's tag names in `support_takeoff/tests/fixtures/samples.json`. Neither is in the repo, because they are client data. Without them those tests skip themselves, and the rest still run.

## Project layout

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
  report.py                the client report (.xlsx, .ods), QC sheet and commented client list
  static/                  the pages (plain HTML, CSS and JavaScript)
  tests/
tools/build_portable.py    builds a self-contained zip with its own Python (not published yet)
docs/                      user guide, how it works, screenshots
```
