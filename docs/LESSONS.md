# Lessons

Things learned the hard way in this repo. One line each, newest first: `- YYYY-MM-DD: what to do or avoid, and why`.
Keep it under ~50 lines; merge or remove lines that no longer apply.

- 2026-11-05: Use `TAG-0001` in test data too; tag-shaped values sat in one test until a scan of the whole history before the first push.
- 2026-11-04: Mark `.claude/git-hooks/*` executable in git (`git update-index --chmod=+x`); Windows doesn't record it, and Linux git silently skips the hook.
- 2026-11-04: Clone to a short path; `pip` hits the Windows path limit in a deep folder and fails with a misleading error.
- 2026-11-04: Keep rules, hooks and identity in the repo: a Windows clone gets nothing from the Ubuntu setup's global config.
- 2026-11-03: Compare `requirements.txt` with the last installed copy in `start.bat`; otherwise a pull with new packages runs on old ones.
- 2026-11-03: Keep `*.bat` as CRLF in `.gitattributes`; batch files misbehave with LF.
- 2026-11-03: A fresh clone found a test package missing from requirements. Test setup from a real clone, not the working folder.
- 2026-11-03: Guard zero-size boxes in `zoom.js`: a hidden box gives `scale(NaN)`, DOMMatrix throws and stops every other box.
- 2026-11-03: Keep a tag's group on the result (`review_group`), or auto-confirmed tags vanish from their tab after a reload.
- 2026-11-03: Screenshot redaction must wait for `document.body` and run once per frame, or the capture times out.
- 2026-10-30: Measure from the sheet's arrow tips: a letter can run to a plate's outer face even when the hand report says otherwise.
- 2026-10-30: Where an arrow tip hits a channel edge and a plate edge at one point, use the channel edge; sheets draw plates loosely.
- 2026-10-30: An L of two channels looks the same turned 90°; the end plate or bracket decides which member is which.
- 2026-10-30: Drawing TOP views aren't reliably plan views (see ARCHITECTURE); never settle a turn or type by guessing.
- 2026-10-29: Keep decimals and round half-up once at the end; floating point turned 351.5 into 351.
- 2026-10-29: Sheet labels can differ from the drawing's views; try views renamed, turned or mirrored, and prefer the sheet's names.
- 2026-10-29: Match sections by end-on profile and size. External drawings use 50 and 100 mm angles and channels, not only 41.3 mm strut.
- 2026-10-29: Don't add "please confirm" flags for things that match the sheet; they buried the real problems.
- 2026-10-29: Convert PDF coordinates with the page's rotation matrix before drawing over a rendered picture; pages can be stored rotated.
- 2026-10-29: Don't end an accoreconsole script with `QUIT`; the console hangs. Let the script run out.
- 2026-10-29: TrueView blocks AutoLISP, `DXFOUT` and `SAVEAS`. `LIST` is enough.
- 2026-10-29: Give accoreconsole a temporary copy of the DWG, so a drawing open in AutoCAD is never locked or changed.
- 2026-10-29: AutoCAD LT has no headless console and can't be used; say so on the page.
- 2026-10-29: Skip `~$name.xlsx` lock files when scanning folders; moves fail until Excel closes.
- 2026-10-29: `ws.cell(r, c, None)` does not clear a cell in openpyxl; assign `cell.value = None`.
- 2026-10-29: Don't rewrite UTF-8 files with PowerShell `Set-Content` or `Out-File`; they change the encoding.
- 2026-10-29: Inline `python -c` with quotes breaks in PowerShell; use a script file.
- 2026-10-29: The port comes from `SC_PORT`; there is no `--port` flag. Restart after Python changes; `static/` only needs a refresh.
- 2026-10-29: Check UI at real widths in a browser; layouts that looked fine in code clipped labels and hid buttons.
