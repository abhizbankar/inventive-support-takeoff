"""Command line: list every DWG in a folder and save the raw LIST text.

    python -m support_takeoff.read "<dwg folder>" <out folder>
"""
import argparse
import sys
import time
from pathlib import Path

from . import config
from .reader.console import read_many
from .reader.list_parser import parse_list_output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--pool", type=int, default=config.POOL_SIZE)
    args = parser.parse_args(argv)

    accore = config.find_accoreconsole()
    print(f"console: {accore or 'NOT FOUND'}")
    dwgs = sorted(args.folder.glob("*.dwg"))
    args.out.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    failures = 0

    def report(result):
        nonlocal failures
        if result.error:
            failures += 1
            print(f"  FAIL {result.path.stem}: {result.error}")
            return
        drawing = parse_list_output(result.text)
        (args.out / f"{result.path.stem}.txt").write_text(result.text, encoding="utf-8")
        lost = "" if drawing.found == len(drawing.entities) else f"  (parsed {len(drawing.entities)} of {drawing.found})"
        print(f"  ok   {result.path.stem}: {len(drawing.entities)} entities{' [cache]' if result.cached else ''}{lost}")

    read_many(dwgs, accore, pool=args.pool, on_result=report)
    print(f"{len(dwgs)} DWGs, {failures} failed, {time.perf_counter() - started:.1f} s")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
