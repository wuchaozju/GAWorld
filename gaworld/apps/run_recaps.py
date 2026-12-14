"""Capture each launched simulator's own recap, even between two status polls."""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from gaworld.accounts import ownership
from gaworld.logging_setup import get_logger

_LOG = get_logger("gaworld.dashboard")
_HISTORY = 8
_MAX_BYTES = 96 * 1024


@dataclass
class PendingRecap:
    """The path is minted here, never supplied by a request or a result file."""

    path: Path
    record: dict[str, Any]
    start: float = field(default_factory=time.monotonic)
    stopped: bool = False

    @classmethod
    def prepare(cls, log_path, config, env):
        uid = uuid.uuid4().hex
        path = Path(log_path).resolve().with_name(f".{uid}.recap.json")
        env["GAWORLD_RECAP_PATH"] = str(path)
        ids = config.get("agent_ids") or []
        return cls(
            path,
            {
                **ownership.stamp(),
                "id": uid,
                "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "city": str(config.get("city") or ""),
                "distributed": bool((config.get("cluster") or {}).get("enabled")),
                "requested_residents": len(ids) if isinstance(ids, list) else None,
                "requested_days": config.get("sim_days"),
            },
        )

    def _read(self):
        try:
            with self.path.open("rb") as source:
                raw = source.read(_MAX_BYTES + 1)
            if len(raw) <= _MAX_BYTES:
                summary = json.loads(raw)
                if isinstance(summary, dict):
                    # Reject non-finite floats before they can break the status response.
                    json.dumps(summary, allow_nan=False)
                    return summary
        except FileNotFoundError:
            pass  # The child can exit before the first day boundary.
        except (OSError, ValueError, RecursionError) as exc:
            _LOG.warning("Could not read simulation recap: %s", exc)
        finally:
            try:
                self.path.unlink(missing_ok=True)
                # A hard stop can interrupt the child's atomic replacement.
                self.path.with_suffix(".json.tmp").unlink(missing_ok=True)
            except OSError as exc:
                _LOG.warning("Could not remove temporary simulation recap: %s", exc)
        return None

    def finish(self, state, code):
        """Under the run lock, exactly once, from the waiter or the next poll/start."""
        if state.get("pending_recap") is not self or not isinstance(code, int):
            return
        result = {
            **self.record,
            "ended_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "elapsed_seconds": round(time.monotonic() - self.start, 1),
            "outcome": "stopped" if self.stopped else "failed" if code else "completed",
            "returncode": code,
            "summary": self._read(),
        }
        state["recaps"] = [*state.get("recaps", ()), result][-_HISTORY:]
        state.pop("pending_recap", None)

    def watch(self, state, proc, lock):
        # A scheduled run may have no browser connected at the moment it ends.
        def wait():
            code = proc.wait()
            with lock:
                self.finish(state, code)

        try:
            ownership.spawn(wait, name="simulation-recap")
        except RuntimeError as exc:
            _LOG.warning("Recap will be collected on the next status check: %s", exc)


def snapshot(state, code, after=None):
    pending = state.get("pending_recap")
    if pending:
        pending.finish(state, code)
    records = ownership.owned(state.get("recaps", ()))
    if after:
        for index, record in enumerate(records):
            if record["id"] == after:
                records = records[index + 1 :]
                break
    return {"simulation_id": state.get("simulation_id"), "recaps": records}
