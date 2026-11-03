# Learnings

What building this tool taught us: the decisions that turned out right, the traps we hit, and what to keep in mind when changing it.

## Measuring

**The type sheet gives instructions, never values.** The PDF says which types exist and between which two edges each letter is measured. Every length comes from the DWG's own geometry. Reading values off the sheet, or off the drawing's own dimension text, gives wrong answers: the drawings' A/B/C labels are generic extents, not the sheet's letters.

**Nothing about a type is built into the code.** Every type's structure and measuring rule is read from the PDF when it is loaded. When the client revised a sheet, re-running the batch was enough; no code changed. Any "special case for Type N" would have broken that.

**Exact, then rounded once.** Coordinates are kept to the drawing's resolution (0.001 mm) as decimals, and rounded half-up to whole mm only at the end. Floating-point noise otherwise turns 351.5 into 351.

**Flag only what differs from the sheet.** Early versions flagged anything slightly unusual, which buried the real problems. The rule became: if the drawing matches its type on the sheet, measure it and report it; hold back only what differs, and say why in plain words.

**Never guess.** When a value can't be proved from the drawing (an edge missing from a view, two types that look the same, a drawing at another scale), the tag is held back for review instead of given a likely value. A wrong number in the client report costs far more than a tag to check.

**The hand-made report is not the reference.** When the tool disagreed with the engineers' own report, the drawing was usually right. In the sample job, 5 differences were hand rounding (351 for 351.57). The sheet's red arrows decide what a letter means; the old Excel doesn't.

**Look-alikes are real.** Some types have identical channels and plates on the sheet and can't be told apart from a drawing. The tool names them as look-alikes and goes by the type in the client list, rather than picking one.

## Reading DWGs

- **AutoCAD's headless console is enough.** `accoreconsole.exe`, shipped with AutoCAD and the free DWG TrueView, runs a script that `LIST`s every entity. Parsing that text needs no DXF conversion and no AutoLISP. TrueView blocks AutoLISP, `DXFOUT` and `SAVEAS` anyway.
- **Don't end the script with `QUIT`.** The console hangs. Let the script run out instead.
- **Work on a copy.** The console is given a temporary copy of each DWG, so a drawing open in AutoCAD is never locked or changed.
- **Cache by file hash.** Parsed geometry is cached by the DWG's SHA-256. Re-checks, and re-checks against a revised sheet, take seconds.
- **Be polite to the PC.** Four consoles at once, at below-normal priority, keep the machine usable while a batch runs.
- **AutoCAD LT can't be used.** It has no headless console. The page says so and points to DWG TrueView.

## Reading type sheets

- Sheets are drafted by hand and aren't consistent: views named differently, views turned 90°, plates drawn loosely, a member's outline cut where another crosses it. Each of these needed its own handling. When matching, the tool tries the views renamed, turned or mirrored, and keeps the arrangement whose parts lie as on the sheet.
- Where an arrow tip lands on a channel edge and a plate edge at the same point, use the channel edge. That's what the drawings' own dimensions do.
- Pages can be stored rotated. Convert page coordinates with the page's rotation matrix before drawing anything over a rendered picture.

## The review

**Make the common case one key.** Most held-back tags are right. The review shows the tool's values on the drawing, and Enter confirms and opens the next tag. Marking a side is two clicks and a letter.

**Teach once, apply to the rest.** The first tag of a type marked by hand becomes that type's rule, and the type's other held-back tags are measured again with it. A wrong lesson can be forgotten.

**Earn trust before bulk actions.** "Confirm all" unlocks only after five tags in a row are confirmed without a correction, and needs a second click. It skips tags that don't fully fit, says why for each, and marks the ones it confirmed so they can be looked over later. These are also marked in the report.

**Let people line things up their own way.** Engineers compare the sheet and the drawing by eye, so the sheet's picture can be turned and mirrored to lie as the drawing does. Only the structure moves; the writing stays readable.

**Tell people what happened in their words.** "No drawing for this tag in the folder" beats a status code. When the drawings and the list don't belong together, say that once, instead of listing every tag as missing.

## Confidential data

- Drawings, type sheets, client lists, results and taught rules stay on the PC. The repo ignores `data/`, `Reference/`, test fixtures and every `.dwg`, `.pdf`, `.xlsx` and `.ods`.
- Real tag numbers and project codes don't go in code or tests. The tests read the sample job's names from an ignored `fixtures/samples.json`, and skip what needs the job when it's absent.
- Screenshots for the docs are taken from a real run, with tag numbers, project codes and file names rewritten in the page before each capture.

## Windows traps

- **openpyxl:** `ws.cell(row, col, None)` does not clear a cell; assign `cell.value = None`.
- **Excel lock files:** `~$name.xlsx` appears while a file is open in Excel. Skip it when scanning folders, and expect moves to fail until Excel closes.
- **PowerShell and UTF-8:** `Set-Content` and `Out-File` change a file's encoding. Edit text files with an editor or Python instead.
- **Batch files need CRLF.** `.gitattributes` keeps `start.bat` with Windows line endings on every checkout.
- **Reinstall after a pull.** `start.bat` compares `requirements.txt` with the copy it last installed, and reinstalls when they differ.

## Working on it

- Run a second copy for testing on another port and data folder: set `SC_PORT=8799` and `SC_DATA_DIR` to a scratch folder, then start with `--no-browser`. There is no `--port` flag.
- The server doesn't reload itself: restart it after changing Python code. Changes to `static/` only need a browser refresh.
- Docs change in the same commit as the behaviour they describe, and new lessons go in this file when they're learned. `tests/test_docs.py` catches broken doc links and screenshots no doc uses.
- Check UI changes in a real browser at laptop and desktop widths. Layouts that looked fine in code clipped labels, overflowed panes or hid buttons more than once.
