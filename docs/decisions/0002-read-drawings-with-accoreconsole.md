# 2. Read drawings with accoreconsole and LIST

## Context

Engineers have AutoCAD, and the free DWG TrueView covers other PCs. Both ship `accoreconsole.exe`, a headless engine. TrueView blocks AutoLISP, `DXFOUT` and `SAVEAS`. The tool must be quick and must not load a shared server.

## Decision

Run the console on a temporary copy of each DWG with a script that `LIST`s every entity, and parse the text. No conversion software. Four consoles at once at below-normal priority, about 1.5 s a drawing. Results are cached by the file's SHA-256 hash.

## Consequences

Re-runs take seconds and the PC stays usable. AutoCAD LT can't be used. Writing into a DWG isn't possible through TrueView. Parsing depends on the console's text layout, run with `/l en-US`.
