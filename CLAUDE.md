# Notes for working on this repo

## Setting up on a new PC (Windows)

1. Check `python --version` is 3.11 or newer. If Python is missing, ask the user to install it from python.org; don't install it silently.
2. Create the environment and install the pinned requirements:
   ```
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```
   (`start.bat` does the same on first run, and again whenever `requirements.txt` changes.)
3. Check a drawing reader exists: DWG TrueView or full AutoCAD (`accoreconsole.exe` under `C:\Program Files\Autodesk\`). Without one the app starts but can't read drawings. AutoCAD LT doesn't work.
4. Run the tests: `.venv\Scripts\python -m unittest discover -s support_takeoff/tests -t .` Tests that need the client sample job skip themselves when it isn't present. That's expected on a fresh clone.
5. Start the app: `start.bat`, or `.venv\Scripts\python -m support_takeoff`.

For a test copy next to the user's own, use another port and data folder, and no browser: set `SC_PORT=8799` and `SC_DATA_DIR=<a scratch folder>`, then run with `--no-browser`. The port comes from `SC_PORT`; there is no `--port` flag.

## Rules the tool is built on

- **The type sheet PDF is instructions only.** It says which types exist and between which edges each letter is measured. Every length comes from the DWG.
- **Flag only where the drawing differs from the sheet.** Measure everything else.
- **Nothing about any type is hard-coded.** Everything is read from the PDF, so a revised sheet just works.
- **Exact mm, never guessed.** If a value can't be proved from the drawing, the tag is held back for review, with the reason in plain words.
- **The client's hand-made Excel is not the reference.** The PDF's red arrows decide what a letter means.

## Confidential data

Drawings, type sheets, client lists, results and taught rules belong to the client. They stay on the PC and never go in the repo:
- `data/`, `Reference/`, `dist/`, `support_takeoff/tests/fixtures/`, and every `.dwg`, `.pdf`, `.xlsx` and `.ods` are git-ignored. Keep it that way.
- Don't put real tag numbers, project codes or client names in code, tests, comments or docs. Tests read the sample job's names from `support_takeoff/tests/fixtures/samples.json` (ignored); use neutral examples such as `TAG-0001` elsewhere.
- Screenshots for docs must have tag numbers, project codes and file names redacted.
- Never send client data to an online service.

## How the user likes the work done

- **UI:** symmetric, centred layouts with big controls, for laptop and desktop screens (not phones). Show a mockup before building a new screen.
- **Writing in the UI:** plain words for an engineer, saying what happened and what to do next.
- **Time estimates:** lead with minutes, then the breakdown.
- **Commits:** short, plain messages ("Add review page"). No AI attribution or co-author lines.
- **Packaging:** don't rebuild the portable package (`tools/build_portable.py`) unless asked.

## Keep the docs up to date

Docs change in the same commit as the behaviour they describe. Never leave them for later:
- `README.md`: what the tool does, setup, settings, project layout.
- `docs/user-guide.md`: every screen, button and download a user sees.
- `docs/how-it-works.md`: how drawings and sheets are read, matched and measured.
- `docs/learnings.md`: add a decision that turned out right, a trap that was hit, or a user correction, as soon as it's learned. Remove lessons that are no longer true.
- `docs/images/`: retake a screenshot when its screen changes visibly (real data, names redacted).
- `CLAUDE.md`: the setup steps, the rules, and the gotchas below.

Before each commit, check the diff against these files. `support_takeoff/tests/test_docs.py` fails when a doc links to a file or screenshot that doesn't exist.

## Gotchas learned the hard way

- **accoreconsole:** don't end the script with `QUIT`, because the console hangs. TrueView blocks AutoLISP, `DXFOUT` and `SAVEAS`; `LIST` is all that's needed.
- **Excel lock files** (`~$name.xlsx`) appear while a file is open in Excel; skip them when scanning folders.
- **openpyxl:** `ws.cell(r, c, None)` does not clear a cell; assign `cell.value = None`.
- **PowerShell:** don't rewrite UTF-8 files with `Set-Content` or `Out-File`, because they change the encoding. Inline `python -c` with quotes breaks in PowerShell; write a script file instead.
- **Restart after Python changes.** The app doesn't reload itself, so restart it after changing Python code. Changes to `static/` only need a browser refresh.
