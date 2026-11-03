# How it works

The type sheet PDF supplies only the instructions: which types exist, what each looks like, and between which edges each letter is measured. Every length comes from the DWG. Nothing about any type is built into the code.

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
