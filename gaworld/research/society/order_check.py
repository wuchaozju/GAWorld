"""Reverse each contested charter batch separately, holding the preceding history fixed."""

from __future__ import annotations

import argparse
import tempfile
from collections import Counter
from pathlib import Path

from gaworld.research.society.natural import read, simulate, write
from gaworld.research.society.natural_audit import audit_seed
from gaworld.research.society.natural_replay import RecordedChoices


def check_seed(root, protocol, roster):
    # Never feed an alternative resolution back into the next resident choice.
    # Replay the original prefix from scratch and reverse submissions on one day only.
    _, rows = audit_seed(root, protocol)
    counts = Counter(
        (row["day"], row["action"].split(":")[2]) for row in rows if row["choice"].startswith("charter.")
    )
    days = sorted({d for (d, _), n in counts.items() if n > 1})
    changes = []
    transitions = []
    for d in days:
        spec = dict(protocol, days=d)
        with tempfile.TemporaryDirectory(prefix="gaworld-order-") as p:
            target = Path(p) / "run"
            simulate(target, roster, int(root.name), d, RecordedChoices(root, spec), reverse_last_batch=True)
            _, alt = audit_seed(target, spec)
            before = {r["agent_id"]: r for r in rows if r["day"] == d}
            for r in alt:
                if r["day"] != d or not r["choice"].startswith("charter."):
                    continue
                prior = before[r["agent_id"]]
                if prior["action"] != r["action"]:
                    raise ValueError("different choice in order comparison")
                if prior["status"] != r["status"]:
                    changes.append(
                        {
                            "day": d,
                            "n": r["agent_id"],
                            "action": r["action"],
                            "before": prior["status"],
                            "reversed": r["status"],
                        }
                    )

            def formed(folder, d=d):
                return sorted(
                    c["organization_id"]
                    for c in read(folder / f"day-{d + 1}.json")["charters"]
                    if c["status"] == "formed" and c["resolved_day"] == d + 1
                )

            transitions.append({"decision_day": d, "before": formed(root), "reversed": formed(target)})
    return {"contested_days": days, "changed_receipts": changes, "formations": transitions}


def check_order(source, out):
    protocol = read(source / "protocol.json")
    roster = read(source / "roster.json")
    results = {str(s): check_seed(source / str(s), protocol, roster) for s in protocol["seeds"]}
    write(out, results)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    check_order(args.source, args.out)
