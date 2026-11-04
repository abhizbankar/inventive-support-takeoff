# 11. GitHub is the shared copy

## Context

[0010](0010-keep-in-wsl-run-on-windows.md) kept the repo in WSL on one laptop. Development then moved to a separate laptop, and the personal laptop now only keeps and runs the tool.

## Decision

The private GitHub repo `abhizbankar/inventive-support-takeoff` is the shared copy, and `main` is the working branch. Development happens in a clone on the development laptop. The personal laptop keeps a clone in WSL at `a path in WSL`, and a run-only export at `D:\windows-forge\inventive-support-takeoff`. The export has no `.git`, so nothing is ever committed from it.

This replaces where 0010 keeps the repo. `start.bat`, CRLF `*.bat` files, Windows CI and the rules in [0008](0008-repo-carries-its-own-rules.md) all stay.

## Consequences

Updates reach every copy through GitHub. The history was re-signed once before the first push, so a folder from before that can't pull: clone afresh and move its `data\` across. The export needs refreshing by hand after a change, with the command in [DEVELOPMENT.md](../DEVELOPMENT.md).
