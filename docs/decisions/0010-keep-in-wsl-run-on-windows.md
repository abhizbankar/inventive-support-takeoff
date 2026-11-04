# 10. Keep the repo in WSL, run it on Windows

## Context

[0007](0007-windows-only-outside-forge.md) kept the repo on a Windows drive. Development moved to a new laptop, where the user keeps projects in `~/forge` in Ubuntu on WSL and publishes from there. The tool still reads drawings through `accoreconsole.exe`, a Windows program.

## Decision

The repo's home is `~/forge/inventive-support-takeoff` in WSL. Storing, pushing, documentation and changes that need no drawings happen there. This replaces only where 0007 keeps the repo.

Anything that reads real drawings runs from a Windows clone. `start.bat`, CRLF `*.bat` files, Windows CI and the rules in [0008](0008-repo-carries-its-own-rules.md) all stay.

## Consequences

In WSL the app starts and the tests run, but no drawing can be read, so a change to reading or measuring can't be proved there. That needs a Windows PC with TrueView or AutoCAD and the sample job. Git hooks must stay executable in git, because Linux git skips them otherwise.
