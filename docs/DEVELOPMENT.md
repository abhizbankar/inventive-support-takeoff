# Development

## Where it lives

The private GitHub repo is the shared copy, and it reads drawings only on Windows ([why](decisions/0011-github-is-the-shared-copy.md)).

| Copy | Where | Use |
| --- | --- | --- |
| Development clone | A Windows folder on the development laptop, set up as below | Changes, commits, pushes, reading real drawings |
| WSL clone | `a path in WSL` on the personal laptop | Keeping up to date with `git pull` |
| Run-only export | `D:\windows-forge\inventive-support-takeoff` on the personal laptop | Running the tool. It has no `.git`, so never commit from it |

In WSL, from a fresh clone. The global git setup supplies the identity, signing and hooks:

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m unittest discover -s support_takeoff/tests -t .
```

Refresh the run-only export from the WSL clone after a pull. This leaves `data\` and `.venv\` alone, but a file removed from the repo stays until it's deleted by hand:

```bash
git archive main | tar -x -C /mnt/d/windows-forge/inventive-support-takeoff
```

Seventeen tests run: 13 pass and 4 skip, because the sample job isn't there. The app starts with `SC_PORT=8799 .venv/bin/python -m support_takeoff --no-browser`, but it can't read a drawing. Reaching Windows `accoreconsole.exe` from WSL hasn't been tried. Run the rest of this page's commands in PowerShell on Windows.

## Setup

From a fresh clone, in order. Every step is safe to repeat.

1. Requirements:
   - Windows 10 or 11
   - [Git for Windows](https://git-scm.com/download/win)
   - Python 3.12, the version in `.python-version` (3.11 or newer works). From [python.org](https://www.python.org/downloads/), with "Add python.exe to PATH" ticked.
   - DWG TrueView (free, from Autodesk) or full AutoCAD. Without one the app and most tests still work, but no drawing can be read. AutoCAD LT can't be used.
2. Clone it to a Windows folder, for example:
   ```powershell
   git clone https://github.com/abhizbankar/inventive-support-takeoff.git C:\dev\inventive-support-takeoff
   cd C:\dev\inventive-support-takeoff
   ```
3. Dependencies:
   ```powershell
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```
4. Git identity and hooks. These are per clone, and clones don't carry them:
   ```powershell
   git config user.name "Abhinav Bankar"
   git config user.email "142757052+abhizbankar@users.noreply.github.com"
   git config core.hooksPath .claude/git-hooks
   ```
   `commit-msg` keeps commits under your name only. `pre-commit` refuses `.env` files and personal settings.
5. Sample job (optional, see below).
6. Confirm: run the checks below. All of them pass, and the tests that need the sample job skip themselves.

### The sample job

The sample job is client data, so it is never in the repo. Without it the app starts empty and the tests that need real files skip. With it, those tests run too. Only copy it to a PC that is allowed to hold client data.

| What | Where it goes |
| --- | --- |
| The type sheet PDFs, drawings and hand reports | `..\Reference - Support Take-off\`, next to the repo. Sub-folders are fine; the tests search it. The sheets must have `internal` and `external` in their file names |
| The job's names | `support_takeoff\tests\fixtures\samples.json` |
| Saved console output | `support_takeoff\tests\fixtures\raw\` |
| Your loaded sheets, drawing cache and taught rules | `data\` |

`samples.json` looks like this. [`tests/samples.py`](../support_takeoff/tests/samples.py) says what each name is.

```json
{
  "client_list": "<file name>.xlsx",
  "result": "<file name>.ods",
  "type10": "<tag>",
  "type11": "<tag>",
  "other_a": "<tag>",
  "other_b": "<tag>",
  "rounding": ["<tag>"],
  "redact": {"tag": "<regex for a tag number>", "names": {"<regex>": "<neutral text>"}}
}
```

## Configuration

Environment variables, all optional. For the engineers' view, see the [README](../README.md).

| Variable | Purpose | Default |
| --- | --- | --- |
| `SC_PORT` | local port of the page | `8765` |
| `SC_HOST` | local address | `127.0.0.1` |
| `SC_DATA_DIR` | drawing cache, libraries, taught rules, jobs | `data\` |
| `SC_ACCORECONSOLE` | path to a specific `accoreconsole.exe` | found automatically |
| `SC_POOL_SIZE` | drawings read at once | `4` |
| `SC_CONSOLE_TIMEOUT` | seconds allowed per drawing | `30` |
| `SC_APP_NAME` | name in the header and tab | `Support Take-off` |
| `SC_DWG_UNIT_MM` | mm per drawing unit | `10` |
| `SC_CHANNEL_WIDTHS_MM` | member widths that count as channels | `41.3,50,100` |

## Running locally

```powershell
.venv\Scripts\python -m support_takeoff
```

Then open <http://127.0.0.1:8765>. Engineers double-click `start.bat`, which also sets up `.venv` and keeps it in step with `requirements.txt`.

To test beside a running copy, use another port and data folder. There is no `--port` flag:

```powershell
$env:SC_PORT = "8799"; $env:SC_DATA_DIR = "$env:TEMP\st-data"
.venv\Scripts\python -m support_takeoff --no-browser
```

The server doesn't reload itself. Restart it after changing Python; `static/` only needs a browser refresh.

## Tests and checks

The same command as CI. There is no linter or type checker set up yet.

- Tests: `.venv\Scripts\python -m unittest discover -s support_takeoff/tests -t .`
- One test: `.venv\Scripts\python -m unittest support_takeoff.tests.test_docs -v`

With the sample job the whole run takes about 2 minutes. Without it, 17 tests run in seconds and the 4 test files that need real files skip. CI runs on Windows without client data or TrueView, so it can't prove anything about real drawings: run the sample job before trusting a change to reading or measuring.

`tests/test_docs.py` fails on broken doc links, unused screenshots, undated lessons and misnumbered decisions.

For a change to the UI, check it in a real browser at 1366, 1536, 1920 and 2560 wide.

## Tools

| Tool | Use |
| --- | --- |
| `tools/take_screenshots.py` | Retakes `Screenshots/` from a real check on a test copy on port 8799, with names redacted. Needs Playwright: `pip install playwright` in a separate environment |
| `tools/evaluate_batch.py` | Compares the tool with a hand-made report, type by type. Run after any change to reading or measuring |
| `tools/build_portable.py` | Builds a self-contained zip for engineers. Not published yet; don't run it unless asked |

## Publishing

This is a private repo on GitHub. `main` is the working branch. Ask before every push. Commits made on a laptop with no signing key aren't signed ([why](decisions/0008-repo-carries-its-own-rules.md)).

## Troubleshooting

- **Page says no drawing reader:** install DWG TrueView, or set `SC_ACCORECONSOLE`.
- **Tests skip:** expected without the sample job.
- **`pip` fails with "No such file or directory" and a long path hint:** the clone's path is too long for Windows. Use a short one, such as `C:\dev\inventive-support-takeoff`.
- **A batch of drawings reads slowly once, then quickly:** expected. Results are cached by file hash.
- **Commit refused for `CLAUDE.md`:** the `.gitignore` opt-in lines were removed. Put `!CLAUDE.md` and `!.claude/` back.
- **Port already in use:** the app opens the copy already running, or the next free port.
