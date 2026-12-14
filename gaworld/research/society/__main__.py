"""Research commands take explicit local inputs. Outputs never overwrite a prior study."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from gaworld.research.society.records import evolution, trace


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    scan = sub.add_parser("emergence")
    scan.add_argument("archive")
    scan.add_argument("--baseline-days", type=int, required=True)
    sub.add_parser("evolution").add_argument("archive")
    spill = sub.add_parser("spillover")
    spill.add_argument("file")
    inspect = sub.add_parser("trace")
    inspect.add_argument("archive")
    inspect.add_argument("--organization", required=True)
    inspect.add_argument("--day", type=int, required=True)
    for child in sub.choices.values():
        child.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == "spillover":
            from gaworld.research.society.spillover import analyze

            result = analyze(args.file)
        if args.action == "emergence":
            from gaworld.research.society.emergence import scan as detect_changes

            result = detect_changes(args.archive, args.baseline_days)
        if args.action == "evolution":
            result = evolution(args.archive)
        if args.action == "trace":
            result = trace(args.archive, args.organization, args.day)
        text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as handle:
            handle.write(text + "\n")
        print(str(args.out))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
