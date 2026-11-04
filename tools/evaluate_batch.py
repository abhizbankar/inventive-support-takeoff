"""Compares the tool with an engineer's hand-made report on a folder of drawings, type by type.

The drawings sit in one sub-folder per type ("TYPE 10"). The hand report is not the reference:
use the differences to find what to look at, then let the drawing and the sheet's arrows decide.

    python tools/evaluate_batch.py read <drawings> <hand report.xlsx> <type sheet.pdf> <out>
    python tools/evaluate_batch.py eval <drawings> <hand report.xlsx> <type sheet.pdf> <out>

"read" fills the drawing cache; "eval" compares. Keep <out> outside the repo: it holds client data.
"""
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from support_takeoff import config  # noqa: E402
from support_takeoff.check import check_tag  # noqa: E402
from support_takeoff.report import in_report  # noqa: E402
from support_takeoff.reader.console import read_many, read_one  # noqa: E402
from support_takeoff.reader.list_parser import parse_list_output  # noqa: E402
from support_takeoff.type_library import build_library  # noqa: E402

MODE, DWG_ROOT, HAND, PDF, OUT = sys.argv[1], *map(Path, sys.argv[2:6])
OUT.mkdir(parents=True, exist_ok=True)

dwgs = sorted(DWG_ROOT.rglob("*.dwg"))
folder_type = {p.stem: int(p.parent.name.split()[-1]) for p in dwgs}
path_of = {p.stem: p for p in dwgs}

if MODE == "read":
    accore = config.find_accoreconsole()
    print("reader:", accore, "| files:", len(dwgs), flush=True)
    start, done = time.time(), [0]

    def tick(r):
        done[0] += 1
        if r.error:
            print("  error", r.path.name, r.error, flush=True)
        if done[0] % 50 == 0:
            print(f"  {done[0]}/{len(dwgs)} in {time.time() - start:.0f}s", flush=True)

    read_many(dwgs, accore, on_result=tick)
    print(f"done in {time.time() - start:.0f}s", flush=True)
    sys.exit()

# the engineer's report
ws = openpyxl.load_workbook(HAND, data_only=True).worksheets[0]
rows = list(ws.iter_rows(values_only=True))
header = [str(h or "").strip().upper() for h in rows[0]]
letters = [h for h in header[2:] if len(h) == 1]
hand = {}
for r in rows[1:]:
    if not r[0]:
        continue
    hand[str(r[0]).strip()] = {"type": r[1], "dims": {l: r[header.index(l)] for l in letters if r[header.index(l)] not in (None, "")}}

lib = build_library(PDF, "external", OUT / "library")
types = {t["type"]: t for t in lib["types"]}

results = {}
for tag, path in path_of.items():
    rr = read_one(path, None)
    drawing = parse_list_output(rr.text) if rr.text else None
    h = hand.get(tag)
    # as the app would run it: the client's type is the folder's, the engineer's report is the truth
    res = check_tag(tag, folder_type[tag], drawing, types, read_error=rr.error)
    # and with the engineer's type, to see measuring apart from type detection
    res_h = check_tag(tag, h["type"], drawing, types, read_error=rr.error) if h else None
    results[tag] = {
        "folder": folder_type[tag], "hand_type": h and h["type"], "hand_dims": h and h["dims"],
        "status": res.status, "in_report": in_report(res), "dwg_type": res.dwg_type, "dims": res.dims, "exact": {k: float(v) for k, v in res.exact.items()},
        "notes": res.notes, "status_h": res_h and res_h.status, "dims_h": res_h and res_h.dims,
        "notes_h": res_h and res_h.notes,
    }
(OUT / "results.json").write_text(json.dumps(results, indent=1, default=str), encoding="utf-8")

missing_dwg = sorted(set(hand) - set(path_of))
missing_hand = sorted(set(path_of) - set(hand))
print(f"DWGs {len(path_of)}, hand rows {len(hand)}, hand rows without DWG {len(missing_dwg)} {missing_dwg[:5]}, DWGs without hand row {len(missing_hand)} {missing_hand[:5]}")
print("folder type != hand type:", [(t, r["folder"], r["hand_type"]) for t, r in results.items() if r["hand_type"] is not None and r["folder"] != r["hand_type"]])
print()

by_type = defaultdict(list)
for tag, r in results.items():
    by_type[r["hand_type"] if r["hand_type"] is not None else r["folder"]].append((tag, r))

total = Counter()
print(f"{'type':>4} {'n':>4} {'type ok':>8} {'sides ok':>9} {'wrong':>6} {'manual':>7}  statuses")
for t in sorted(by_type, key=lambda x: (str(type(x)), x)):
    items = by_type[t]
    type_ok = sum(1 for _, r in items if r["dwg_type"] == r["hand_type"])
    # in the report with exactly the engineer's sides
    exact = sum(1 for _, r in items if r["dwg_type"] == r["hand_type"] and r["dims"] and r["dims"] == r["hand_dims"])
    in_rep = [r for _, r in items if r["in_report"]]
    wrong = sum(1 for r in in_rep if not (r["dwg_type"] == r["hand_type"] and r["dims"] == r["hand_dims"]))
    manual = len(items) - len(in_rep)
    total.update(n=len(items), type_ok=type_ok, exact=exact, wrong=wrong, manual=manual)
    sts = Counter(r["status"] for _, r in items)
    print(f"{t!s:>4} {len(items):>4} {type_ok:>8} {exact:>9} {wrong:>6} {manual:>7}  {dict(sts)}")
print(f"\nall: {dict(total)}")


def side_diff(r):
    """'rounding' when every differing side is the drawing's exact value cut off instead of rounded."""
    kinds = set()
    for l in set(r["dims"]) | set(r["hand_dims"] or {}):
        a, b = r["dims"].get(l), (r["hand_dims"] or {}).get(l)
        if a == b:
            continue
        x = r["exact"].get(l)
        kinds.add("rounding" if x is not None and b is not None and int(x) == b and a == round(x + 1e-9) else "real")
    return "real" if "real" in kinds else "rounding" if kinds else "same"


print("\nin the report but not the engineer's values:")
wrong = [(t, r) for t, r in results.items() if r["in_report"]
         and not (r["dwg_type"] == r["hand_type"] and r["dims"] == r["hand_dims"])]
print("  by kind:", Counter("type" if r["dwg_type"] != r["hand_type"] else side_diff(r) for _, r in wrong))
for t, r in wrong:
    if r["dwg_type"] != r["hand_type"] or side_diff(r) == "real":
        print(f"  {t}: hand T{r['hand_type']} {r['hand_dims']} | tool T{r['dwg_type']} {r['status']} {r['dims']} exact {r['exact']}")

print("\nwhy the rest go to manual work (first note), by engineer's type:")
why = defaultdict(Counter)
for t, r in results.items():
    if not r["in_report"]:
        note = (r["notes"] or [r["status"]])[-1]
        why[r["hand_type"]][note[:110]] += 1
for ty in sorted(why, key=lambda x: -sum(why[x].values()))[:12]:
    print(f"  Type {ty}:")
    for n, c in why[ty].most_common(3):
        print(f"     {c:>3}  {n}")

