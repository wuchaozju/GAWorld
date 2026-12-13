"""Replay archived responses offline through the same kernel, with fresh organization IDs."""

from __future__ import annotations

import argparse
import hashlib
import tempfile
from pathlib import Path

from gaworld.research.society.natural import read, simulate, write
from gaworld.research.society.natural_audit import audit_seed


def replace_ids(value, mapping):
    """Only translate references with an observed counterpart in the fresh run."""
    if isinstance(value, str):
        for old, new in mapping.items():
            value = value.replace(old, new)
        return value
    if isinstance(value, dict):
        return {
            replace_ids(k, mapping): replace_ids(v, mapping) for k, v in value.items() if k != "created_at"
        }
    if isinstance(value, list):
        return [replace_ids(v, mapping) for v in value]
    return value


class RecordedChoices:
    def __init__(self, root, protocol):
        self.records = iter(
            read(root / "calls" / f"{day:04}-{n:04}.json")
            for day in range(1, protocol["days"] + 1)
            for n in protocol["residents"]
        )
        self.mapping = {}

    def __call__(self, prompt, menu, seed):
        row = next(self.records)
        # The generation is random. Register original vs replayed command IDs by
        # the corresponding position inside each candidate, then verify the
        # entire menu AND the resident perception after consistent translation.
        if seed != row["seed"] or len(menu) != len(row["menu"]):
            raise ValueError("changed seed or menu size")
        for a, b in zip(row["menu"], menu, strict=True):
            for old, new in zip(a.split(":"), b.split(":"), strict=True):
                if len(old) == len(new) == 64:
                    self.mapping.setdefault(old, new)
        if (
            replace_ids(row["menu"], self.mapping) != menu
            or replace_ids(row["prompt"], self.mapping) != prompt
        ):
            raise ValueError(f"changed context on day {row['day']} for resident {row['agent_id']}")
        return replace_ids(
            {k: v for k, v in row.items() if k not in ("day", "agent_id", "seed", "menu", "prompt")},
            self.mapping,
        )


def replay_seed(root, protocol, roster):
    audit_seed(root, protocol)
    with tempfile.TemporaryDirectory(prefix="gaworld-replay-") as path:
        target = Path(path) / "run"
        choices = RecordedChoices(root, protocol)
        simulate(target, roster, int(root.name), protocol["days"], choices)
        audit_seed(target, protocol)
        mapping = choices.mapping
        for day in range(1, protocol["days"] + 2):
            old = read(root / f"day-{day}.json")
            new = read(target / f"day-{day}.json")
            mapping.setdefault(old["generation_id"], new["generation_id"])
            for a, b in zip(old["commands"], new["commands"], strict=True):
                mapping.setdefault(a["command_id"], b["command_id"])
            if len(set(mapping.values())) != len(mapping) or replace_ids(old, mapping) != replace_ids(
                new, {}
            ):
                raise ValueError(f"changed daily state on day {day}")
        for name in ("conservation_audit.csv", "daily_ledger.csv"):
            if (root / "economy" / name).read_bytes() != (target / "economy" / name).read_bytes():
                raise ValueError("financial replay mismatch")
    return {
        "decisions": len(roster) * protocol["days"],
        "days_checked": protocol["days"] + 1,
        "daily_state_match": True,
        "ledger_match": True,
        "model_calls": 0,
    }


def replay(source, out):
    protocol = read(source / "protocol.json")
    if hashlib.sha256((source / "roster.json").read_bytes()).hexdigest() != protocol["sha256"]["roster.json"]:
        raise ValueError("roster mismatch")
    roster = read(source / "roster.json")
    results = {str(s): replay_seed(source / str(s), protocol, roster) for s in protocol["seeds"]}
    write(out, results)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    replay(args.source, args.out)
