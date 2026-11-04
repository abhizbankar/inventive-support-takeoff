# Support Take-off

Measures pipe-support drawings (DWG) against the client's type sheet (PDF) and writes the client report. A local FastAPI app with a plain JavaScript UI, used by engineers on Windows. Python 3.12.

GitHub holds the shared copy, development happens on a separate laptop, and reading drawings needs Windows. See **Where it lives** in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

@docs/LESSONS.md

## Setup and checks

- Fresh clone, or dependencies missing: follow **Setup** in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) first. Python missing: ask the user to install it.
- Before every commit, run the checks under **Tests and checks** there. They are the same as CI.

## Layout

- `support_takeoff/`: the app. `app.py` is the server, `static/` the pages, `tests/` the tests.
- `tools/`: portable build, screenshots, batch evaluation.
- `Screenshots/`: every screen, for the README and the user guide.
- `docs/`: `ARCHITECTURE.md` (how it fits together), `DEVELOPMENT.md` (setup, running, testing), `decisions/` (why things are the way they are), `ROADMAP.md` (open work, read this before picking up a feature), `user-guide.md` (every screen).

## Rules the tool is built on

- The type sheet PDF is instructions only: which types exist, and between which edges each letter runs. Every length comes from the DWG.
- Flag only where the drawing differs from the sheet. Measure everything else.
- Nothing about any type is hard-coded. A revised sheet must just work.
- Exact mm, never guessed. What can't be proved is held back for review, with the reason in plain words.
- The sheet's red arrows decide what a letter means. The client's hand-made Excel is not a reference.

## Confidential data

- Drawings, type sheets, client lists, results and taught rules stay on the PC and never go in the repo. Keep them git-ignored.
- No client or company names, real tags or project codes in code, tests, docs or commit messages. Use `TAG-0001`. Tests read real names from the ignored `support_takeoff/tests/fixtures/samples.json`.
- Screenshots are real but redacted (`tools/take_screenshots.py`). Look at each one before committing it.
- Never send client data to an online service, including searching for its part numbers, tags or document numbers. No paid AI API and no per-drawing AI calls: everything is coded rules.

## Git

These apply on every PC, in Windows and in WSL. A Windows clone gets no global git settings from Ubuntu, so the repo carries them.

- Author is always `Abhinav Bankar` with the GitHub noreply email in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). Never override it.
- No AI credit anywhere: no co-author or session trailers, no "Generated with" lines, no emojis, no mention of AI or assistants in commits, PRs, branch names, READMEs or code comments. `.claude/settings.json` and `.claude/git-hooks/` back this up; don't rely on them.
- Subject: imperative, capitalised, about 50 characters (72 at most), no full stop. One logical change per commit. No vague messages.
- Tell the user before every push, and wait for a yes.

## Docs

A change to setup, structure or behaviour updates the matching doc and screenshot in the same commit. Check the diff against them before committing.

- `README.md`: what it does, starting it, structure.
- `docs/user-guide.md`: every screen, button and download.
- `docs/ARCHITECTURE.md`: how drawings and sheets are read, matched and measured.
- `docs/DEVELOPMENT.md`: setup, settings, checks.
- `docs/ROADMAP.md`: remove what's finished, add what's found.
- `docs/LESSONS.md`: something learned the hard way gets one dated line. Under 50 lines; merge or drop stale ones.
- `docs/decisions/`: a significant decision gets a new numbered file. Never rewrite an old one.
- `Screenshots/`: retake a screenshot when its screen changes visibly.

## How the user likes the work done

- **UI:** symmetric, centred layouts with big controls, for laptops and desktops only. Check at 1366, 1536, 1920 and 2560 wide. Show a mockup before building a new screen, as a local file, never published.
- **Writing in the UI:** plain words for an engineer, saying what happened and what to do next.
- **Time estimates:** lead with minutes, then the breakdown.
- **Design skill:** load `frontend-design` for a new screen, a redesign or mockups. Skip it for a button, label or spacing fix.
- **Subagents:** set the model on every call, by importance: Sonnet for routine work, Opus for design checks and reviews, Fable for the most critical. They never read `data/`, the sample job or `tests/fixtures/`.
- **Packaging:** don't rebuild the portable package unless asked.
