"""The sample job's own names (tags and file names), read from fixtures/samples.json next to the fixtures, so the
client's names stay with the client's files and out of the code. Without them the tests that need the sample job
skip themselves; the placeholders below only keep the module importable."""
import json
from pathlib import Path

_FILE = Path(__file__).parent / "fixtures" / "samples.json"
_PLACEHOLDERS = {
    "client_list": "Sample - Client list.xlsx",   # the sample job's client list
    "result": "Sample - Result.ods",               # its hand-made report
    "type10": "SAMPLE-T10",                        # a drawing listed as Type 11 that is really Type 10 (A=270 B=250 C=71)
    "type11": "SAMPLE-T11",                        # a Type 11 drawing, A=1212
    "other_a": "SAMPLE-A",                         # two more Type 11 tags on the client list
    "other_b": "SAMPLE-B",
    "rounding": [],                                # tags the hand-made report rounds down (351 for 351.57)
}
NAMES = {**_PLACEHOLDERS, **(json.loads(_FILE.read_text(encoding="utf-8")) if _FILE.is_file() else {})}
