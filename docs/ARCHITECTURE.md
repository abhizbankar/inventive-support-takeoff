# Architecture

## Overview

Support Take-off is a local web app. The engineer loads a type sheet PDF, a client list and a folder of DWGs. The tool reads each drawing's geometry, matches it to a type on the sheet, measures the type's letters, and writes the client report. What it can't prove is held back for review in the browser.

The type sheet PDF supplies only the instructions: which types exist, what each looks like, and between which edges each letter is measured. Every length comes from the DWG. Nothing about any type is built into the code.

## Components

| Component | Responsibility | Lives in |
| --- | --- | --- |
| Server | Pages, API, jobs, downloads | `support_takeoff/app.py` |
| Settings | Paths, tunables, finding the drawing reader | `support_takeoff/config.py` |
| Drawing reader | Runs accoreconsole, caches and parses its `LIST` output | `support_takeoff/reader/` |
| Drawing analysis | Views, members, joints, arranging views, measuring | `support_takeoff/analyze/` |
| Sheet reader | A type's views, parts and red dimension lines from the PDF | `support_takeoff/sheet_reader.py` |
| Type library | Builds and caches a sheet's types and pictures | `support_takeoff/type_library.py` |
| Check | Matches one drawing to a type and measures it | `support_takeoff/check.py` |
| Batch | A folder of drawings against a client list | `support_takeoff/batch.py`, `client_list.py` |
| Review | Confirming, marking sides, taught rules | `support_takeoff/teach.py`, `mark.py` |
| Report | Client report, QC sheet, commented client list | `support_takeoff/report.py` |
| Drawing pictures | The SVGs of a drawing with its sides | `support_takeoff/preview.py` |
| Pages | Start and results, type sheets, tag detail, review | `support_takeoff/static/` |

## How a job flows

1. `POST /api/library/{class}` stores a sheet and builds its type library once.
2. `POST /api/jobs` takes the client list and drawings and starts a job. The page polls `GET /api/jobs/{id}`.
3. `reader/console.py` reads each DWG, or takes it from the cache by hash. `list_parser.py` turns the text into entities.
4. `check.py` uses `analyze/` to match and measure each tag against the library, and returns a `TagResult` with status, sides and notes.
5. Anything not proved lands in `GET /api/jobs/{id}/review`, grouped by type and reason.
6. The review page confirms, marks or re-types tags through `/confirm`, `/confirm-rest`, `/mark/{tag}`, `/teach` and `/unique`.
7. `GET /api/jobs/{id}/download/{kind}` writes the report from the current results.

## Pages

| Page | Files | What it does |
| --- | --- | --- |
| `/` | `index.html`, `app.js`, `app.css` | Load files, run the check, results |
| `/types` | `types.html`, `types.js`, `types.css` | The types on the sheets, and which are measured automatically |
| `/tag` | `tag.html`, `tag.js`, `tag.css`, `tagview.js` | One tag's detail in its own window |
| `/review` | `review.html`, `review.js`, `review.css`, `mark.js`, `mark.css` | Check and confirm, Mark the sides, Fixed by auto confirm |
| All | `zoom.js` | Zoom and pan, and turning or mirroring the sheet |
| All | `oldbrowser.js` | Loaded first in each page's head. In a browser older than about Chrome or Edge 111, Firefox 113 or Safari 16.4 (tested with `color-mix()`, which all of them gained then), it hides the page and shows how to update instead, because the page's scripts and styles would half-work there. Plain ES5 and old CSS, so it runs in the browsers it is for. |

## Reading the drawings

AutoCAD and DWG TrueView ship `accoreconsole.exe`, AutoCAD's headless engine. The tool runs it on a temporary copy of each DWG with a script that `LIST`s every entity, and parses the text it prints into geometry. That needs no conversion software and no AutoLISP (which TrueView blocks).

- Four drawings are read at once, at below-normal priority, about 1.5 s each, so the PC stays usable.
- The parsed geometry is cached by the file's SHA-256 hash. Re-running a batch, or re-checking it against a revised sheet, takes seconds.
- Each DWG has a TOP, FRONT and SIDE view, each in its own frame, at 1 drawing unit = 10 mm (`SC_DWG_UNIT_MM`). Channels are closed rectangles of a known width: 41.3 mm strut, or 50 and 100 mm channel (`SC_CHANNEL_WIDTHS_MM`).

The tool finds a reader by itself, in the registry and under Program Files: full AutoCAD first (including verticals such as Plant 3D), newest version first, then DWG TrueView. AutoCAD LT has no headless console; the page says so and points to TrueView.

## Reading the type sheet

For every `TYPE n` label on the PDF, the tool reads:
- the type's views (FRONT, SIDE, TOP) and the channels and plates in each;
- every red dimension line. Its arrow tips show which two edges each letter spans, for example "from the branch's outer face to the main channel's end".

Some details make this reliable on real sheets:
- Each view's picture is taken whole, as one connected drawing, and given to the view title under it.
- Where an arrow tip lands on a channel edge and a plate edge at the same point, the channel edge is used: sheets draw plates loosely, and the drawings' own dimensions run to the channel.
- The tool works out which member sizes a sheet draws, and a match compares size as well as direction.
- Types whose pictures have the same channels and plates can't be told apart from a drawing. They are named as look-alikes, and the tool then goes by the type in the client list.

The result is a type library per sheet, cached beside the PDF. If a revised sheet is drafted differently, the affected types show "Can't read …" and their tags go to manual work.

## Matching

A drawing is a type when every view has the same channels, of the same sizes, as that type's picture.
- **Views named or turned differently.** Some sheets name or turn views differently from the drawings. The tool then tries the views in another order, turned or mirrored, and keeps the arrangement whose parts and lengths lie as on the sheet, preferring the sheet's own names.
- **Brackets and joints.** A bracket drawn over a member, and a member whose outline is cut where another crosses it, are read as the one member they are.
- **Type mismatches.** A drawing is reported as another type only when it fits that type exactly, with the sheet's views as named, and no other type fits as well.

## Measuring

- Each letter is the distance between the same two edges in the DWG, computed exactly. Coordinates resolve 0.001 mm, and values are rounded half-up to whole mm.
- The tool then looks for independent confirmation: the drawing's own dimension between those edges, or the same edges in another view.
- Where the sheet's picture leaves an edge out of the view a letter is drawn in, the edge is taken from a view that shows it, and the detail says so.

## What goes in the report

Only drawings that match the sheet exactly, with every letter measured, go in the report on their own. Some matches also need the drawing's own proof: views that had to be renamed or turned, plates that differ from the picture, or a plate edge found by its place. In those cases every side must equal one of the drawing's own dimensions between the same edges, or the tag is held back for review.

Held-back tags are grouped by type and reason. An engineer confirms them, marks the sides that are wrong, or picks the right type. Marking a side on the first tag of a type teaches the type: the rule is saved in `data\taught\` and used in every later check. Every confirmation made in the review is listed in the report's **FIXED IN REVIEW** column, so it can be checked again.

## The review page's sheet pictures

Each type's picture is rendered from the PDF at 300 dpi. When an engineer turns or mirrors it, the page shows a copy rendered with the writing removed and lays each piece of the sheet's writing back over it. The writing goes where it now lies, at its original angle, so letters and view names stay readable.

## Data on disk

Everything is kept under `data\` (or `SC_DATA_DIR`):
- `cache\`: parsed drawing geometry, by file hash;
- `library\`: each sheet's PDF, type library and pictures;
- `taught\`: rules taught in the review, and tags marked unique;
- `jobs\`: the files of each check.

None of it is in the repo, because it is client data.

## External services

None at run time. The app talks only to `accoreconsole.exe` on the same PC and to the browser on `127.0.0.1`. The font is bundled in `static/fonts/`.

## What real drawings look like

Worth knowing before changing the reader or the measuring:

- **Source.** The DWGs are exported from a 3D model by an in-house script fed a tag list. The script struggles to align orientation, so a drawing's TOP view isn't reliably the plan view.
- **Views.** Each DWG has three views on their own layers (`PLAN VIEW`, `ELEVATION`, `SIDE VIEW`), at 1 unit = 10 mm.
- **Parts.** A member is a closed 4-point polyline, with a 16-point end-on profile. Internal drawings use 41.3 mm strut. External ones use 50 and 100 mm members, some angles and some channels, so matching compares the end-on profile.
- **Their own labels.** A DWG's red A, B and C dimensions are generic extents, not the sheet's letters. They are used only as a cross-check.
- **Sheets.** The sheets are drafted by hand and aren't consistent: views named differently, turned 90°, plates drawn loosely, a member's outline cut where another crosses it. One sheet's FRONT can be the drawing's TOP.
- **Which sheet.** Both sheets are loaded by default and the drawing decides Internal or External, so the client list needs no sheet column. On the sample job no drawing fit both sheets or the wrong one.
- **Unique supports.** A drawing that matches no type is unique only if its tag isn't in the client list. A listed tag that matches nothing is a tool failure until proved otherwise: all of them in the samples were typical by the hand reports. So unlisted with no match is unique automatically, and listed with no match goes to review with a **Mark as unique** button.
- **Rounding in hand reports.** Of 355 values where half-up and cutting off give different answers, 262 fit half-up and 186 fit cutting off. Every drawing uses the same dimension style, so this is human inconsistency, not a display setting.
- **Folders aren't proof.** 11 external tags sat in a folder whose type differed from the hand report's type.
- **Hand reports.** They mix half-up rounding with cutting off, carry typing slips, and sometimes swap A and B. Differences from them are a list of things to check, not errors.
- **Client lists.** Tags marked `UNIQUE` are skipped. A tag that isn't listed and matches no type is unique. A listed tag that matches nothing goes to review, where it can be marked unique (`taught\unique.json`).

Why it is built this way: see [decisions/](decisions/README.md).
