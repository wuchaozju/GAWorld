"""Run one city's share of a group interview, in its own process.

    python -m gaworld.interview --spec spec.json --out answers.json
    python -m gaworld.interview --variants variants.json --out new-directory [--live]
    python -m gaworld.interview --variants variants.json --verify new-directory/results.json

Why a process per city rather than a loop: ``build_agent``, the memory store
and the vector DB all read module-level paths fixed at config load, and the
selected city is what those paths point at. Interviewing residents of two
cities in one process means mutating that config mid-flight — under a thread
pool, against a process-global SQLite connection. A child per city with
``GAWORLD_CONFIG_OVERRIDES={"city": "<slug>"}`` gets the isolation for free
and costs one interpreter start per city.

Progress is emitted as JSON lines on **stdout** so the parent can drive a
real progress bar; the final payload is written to ``--out`` rather than
stdout so a warning printed by some import cannot corrupt it. That mistake
is easy to make and impossible to debug from the panel.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from gaworld.interview.local import CityInterviewer
from gaworld.interview.schema import normalize_spec


def _emit(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m gaworld.interview",
        description="Answer one round of a group interview as residents of the configured city.",
    )
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--spec", help="Path to the session-spec JSON.")
    inputs.add_argument(
        "--variants",
        type=Path,
        help=(
            "Compare open questions on saved branches. Preview by default. "
            "Open results.json in site/dashboard/variants.html."
        ),
    )
    destinations = parser.add_mutually_exclusive_group(required=True)
    destinations.add_argument(
        "--out", type=Path, help="Transcripts JSON file, or a new directory for variants."
    )
    destinations.add_argument(
        "--verify", type=Path, help="Rebuild variant hashes offline against results.json."
    )
    parser.add_argument(
        "--live", action="store_true", help="Send the variant prompts to the configured provider."
    )
    args = parser.parse_args(argv)
    if args.variants:
        from gaworld.interview.variants import run_variants

        # Imports of the normal interview runner attach the default simulation log.
        previous_log = os.environ.get("GAWORLD_LOG_FILE")
        os.environ["GAWORLD_LOG_FILE"] = ""
        try:
            result = run_variants(args.variants, args.out, live=args.live, verify=args.verify)
        except (OSError, KeyError, TypeError, ValueError) as exc:
            parser.error(
                str(exc) if isinstance(exc, (OSError, ValueError)) else "invalid variant specification"
            )
        finally:
            if previous_log is None:
                os.environ.pop("GAWORLD_LOG_FILE", None)
            else:
                os.environ["GAWORLD_LOG_FILE"] = previous_log
        _emit(
            {
                "type": "verified" if args.verify else result["mode"],
                "contexts": len(result["contexts"]),
                "answers": sum(len(c["answers"]) for c in result["contexts"]),
            }
        )
        return 0
    if args.live or args.verify:
        parser.error("--live and --verify require --variants")

    from gaworld.interview.runner import deserialize_material, run_round

    with open(args.spec, encoding="utf-8") as handle:
        payload = json.load(handle)

    spec = normalize_spec(payload)
    material = deserialize_material(payload.get("material"))
    # A research study interviewing a finished world passes that world's state
    # history, so residents answer as the run left them.
    interviewer = CityInterviewer(
        provider=spec.provider, final_state_csv=str(payload.get("final_state_csv") or "")
    )

    def report(done: int, total: int, message: str) -> None:
        _emit({"type": "progress", "done": done, "total": total, "message": message})

    def stage(message: str) -> None:
        # A separate event type: this is narration, not a completed turn, and
        # folding it into `progress` would make the parent's counter advance
        # for work that has not been paid for yet.
        _emit({"type": "stage", "message": message})

    transcripts = run_round(
        spec,
        persona_fn=lambda respondent: interviewer.persona(respondent, spec.questions),
        ask_fn=interviewer.ask,
        material=material,
        report=report,
        stage=stage,
    )

    result = {
        "transcripts": [transcript.to_dict() for transcript in transcripts],
        "city": str(payload.get("city") or ""),
    }
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False)
    _emit({"type": "done", "respondents": len(transcripts)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
