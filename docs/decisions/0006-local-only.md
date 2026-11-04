# 6. Everything stays on the PC

## Context

The drawings are the client's confidential property. No cloud service may see them.

## Decision

The tool is a local web app on `127.0.0.1`: FastAPI with plain JavaScript and a bundled font. Drawings, sheets, lists, results and taught rules stay under `data\`. All are git-ignored, and tests read real names from an ignored file. Screenshots are real but have names rewritten in the page before capture.

## Consequences

The repo can be shared without client data, but CI can't test real drawings, and a new PC needs the sample job copied by hand. Check `git status` and search for client names before each push.
