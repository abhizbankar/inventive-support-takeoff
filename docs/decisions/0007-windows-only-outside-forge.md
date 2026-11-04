# 7. Windows only, kept outside ~/forge

## Context

The standard setup keeps projects in `~/forge` in Ubuntu, and says repos have no setup scripts. This tool reads drawings through `accoreconsole.exe`, a Windows program, and opens them in Windows CAD. The engineers use Windows and double-click to start things.

## Decision

The repo lives on a Windows drive and runs on Windows. It's the one exception to `~/forge`. `start.bat` stays: it's how engineers start the product, not a developer setup script. `docs/DEVELOPMENT.md` still lists every step by hand, and CI runs on Windows.

## Consequences

Work on it from Windows, with Windows tools and Windows VS Code. Nothing in the Ubuntu setup applies, which leads to [0008](0008-repo-carries-its-own-rules.md). `*.bat` files stay CRLF, the one exception to LF.
