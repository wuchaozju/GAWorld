#!/usr/bin/env python3
"""Keep prose from getting more machine-written than it is today.

The lint ratchet (``scripts/lint_ratchet.py``) keeps the *code* from getting
worse. This one keeps the *writing* from getting worse. It reads the scores
from ``scripts/readability_audit.py`` and compares them with a committed
baseline.

Run it from the repo root::

    python scripts/readability_ratchet.py                  # fail on regressions
    python scripts/readability_ratchet.py --update-baseline
    python scripts/readability_ratchet.py --list           # show the ranking

The rules:

* A file may not score above its baseline by more than ``--tolerance``
  (default 2.0). Small wobbles are allowed; a rewrite that brings the
  machine-written habits back is not.
* A file that is not in the baseline yet must stay under ``--new-file-limit``
  (default 40). A new document can be added; it just cannot arrive with the
  whole catalogue of tics.

Both numbers come from the same scorer the audit script uses, so "the score
went up" means the same thing in both places.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import readability_audit as audit  # noqa: E402

BASELINE_PATH = ROOT / "scripts" / "readability_baseline.json"


def current_scores() -> dict[str, float]:
    paths = audit.iter_doc_files() + audit.iter_site_files()
    scores = audit.collect(paths)
    return {score.path: score.total for score in scores}


def load_baseline(path: Path) -> dict[str, float]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(key): float(value) for key, value in data.get("scores", {}).items()}


def save_baseline(path: Path, scores: dict[str, float]) -> None:
    payload = {
        "_comment": (
            "Scores from scripts/readability_audit.py. Regenerate with "
            "`python scripts/readability_ratchet.py --update-baseline` after a "
            "prose cleanup; never hand-edit to silence a regression."
        ),
        "scores": {key: round(value, 2) for key, value in sorted(scores.items())},
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--baseline", type=Path, default=BASELINE_PATH)
    ap.add_argument("--tolerance", type=float, default=2.0, help="how much a file may drift up")
    ap.add_argument(
        "--new-file-limit", type=float, default=40.0, help="score ceiling for files not in the baseline"
    )
    ap.add_argument(
        "--update-baseline", action="store_true", help="rewrite the baseline with the current scores"
    )
    ap.add_argument("--list", action="store_true", help="print the current ranking and exit")
    args = ap.parse_args()

    scores = current_scores()

    if args.update_baseline:
        save_baseline(args.baseline, scores)
        print(f"baseline written: {len(scores)} files -> {args.baseline.relative_to(ROOT)}")
        return 0

    if args.list:
        for path, value in sorted(scores.items(), key=lambda item: -item[1]):
            print(f"{value:8.2f}  {path}")
        return 0

    baseline = load_baseline(args.baseline)
    if not baseline:
        print(f"no baseline at {args.baseline}; run --update-baseline first", file=sys.stderr)
        return 1

    regressions: list[tuple[str, float, float]] = []
    newcomers: list[tuple[str, float]] = []

    for path, value in scores.items():
        if path in baseline:
            allowed = baseline[path] + args.tolerance
            if value > allowed:
                regressions.append((path, value, allowed))
        elif value > args.new_file_limit:
            newcomers.append((path, value))

    if regressions:
        print(f"{len(regressions)} file(s) got more machine-written:", file=sys.stderr)
        for path, value, allowed in sorted(regressions, key=lambda item: -(item[1] - item[2])):
            print(f"  {value:8.2f} (allowed {allowed:.2f})  {path}", file=sys.stderr)
    if newcomers:
        print(f"{len(newcomers)} new file(s) above the {args.new_file_limit:.0f} limit:", file=sys.stderr)
        for path, value in sorted(newcomers, key=lambda item: -item[1]):
            print(f"  {value:8.2f}  {path}", file=sys.stderr)

    if regressions or newcomers:
        print(
            "\nFix the prose, or accept the new state with "
            "`python scripts/readability_ratchet.py --update-baseline`.",
            file=sys.stderr,
        )
        return 1

    print(f"prose ratchet ok: {len(scores)} files within baseline")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
