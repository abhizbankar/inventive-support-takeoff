# 9. The portable package waits

## Context

Engineers shouldn't need to install Python. `tools/build_portable.py` builds a zip with its own Python.

## Decision

The script stays in the repo, but the package isn't built or published for now. Git users run `start.bat`.

## Consequences

Don't rebuild it unless asked. PyMuPDF 2 pulls in about 110 MB of extras that the build leaves out, so check that list when upgrading it.
