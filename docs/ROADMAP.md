# Roadmap

Open work, so anyone can pick up the next feature. Remove what's finished and add what's found, in the same commit.

**The goal:** more than 300 supports in a few hours. By hand, an engineer does about 300 in a 9-hour shift.

## Where it stands

- External sheet: on a sample of 899 drawings (last evaluated 2026-10-29), 801 types were right, 544 tags equalled the hand values exactly, 415 went in the report and 477 went to manual work. Don't claim external support works until every type there is either correct or goes to manual work.
- 51 of the 72 types on the two sheets are measured automatically. The other 21 go to manual work.

## Next up

| Work | What's needed | Open question |
| --- | --- | --- |
| Lower the manual share on Types 1, 2 and 9 | Find out why they're held back, and loosen safety stops only where the drawing proves the value | Which stops are safe to loosen |
| External: letters drawn at an angle (Types 16, 24, 27) | The sheet reader only follows lines along the axes | |
| External: arrow tips on angle cleats or end-on angles (Types 5 C, 23 D, 24 A, 26 B) | Recognise those parts on the sheet | |
| Write the marks into the DWG | Needs AutoCAD, not TrueView, which can't save | Per tag or as a batch? Is AutoCAD available? |
| Mirror the drawing itself on Mark the sides, view only | About 30 to 40 minutes. Advanced already has per-view mirror, flip and turn | Asked for? It was only offered |
| True orientation in the drawings | The in-house script that exports drawings from the Navisworks model, fed an Excel tag list, struggles with orientation. Have it write orientation or member roles into each DWG as text, which TrueView can read | Waiting on the script from the user |
| Publish the portable package for engineers | `tools/build_portable.py` is ready | The user decides when |

## Known limits

- Some types are the same geometry and differ only by real-world orientation, so a drawing can't separate them. The tool goes by the client list.
- After a 90° turn of the sheet, long labels can overlap the structure or run past the edge. The turned writing is redrawn in Arial.
- CI can't see client data or read drawings, so it won't catch a measuring regression.
- There is no linter or type checker set up.
- The quick-mark design and plan were kept out of the repo. What they built is described in `docs/user-guide.md` and `docs/ARCHITECTURE.md`.
- `tools/take_screenshots.py` and `tools/evaluate_batch.py` were made path-neutral and compile, but haven't been run since. Expect small fixes on first use.
- Commits made on a laptop with no signing key aren't signed.
