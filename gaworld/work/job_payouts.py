"""World-local ledger shared by the job board and the economy plugin."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from gaworld.logging_setup import get_logger

_LOG = get_logger(__name__)


def ledger_path(root: str | Path) -> Path:
    return Path(root) / "job-board" / "jobs.sqlite"


def payouts_by_agent(root: str | Path | None) -> dict[int, dict[str, int]]:
    """Read one snapshot per period, without opening the board in an unrelated run."""
    if not root:
        return {}
    db = ledger_path(root)
    if not db.is_file():
        return {}
    payouts: dict[int, dict[str, int]] = {}
    try:
        with closing(sqlite3.connect(db.absolute().as_uri() + "?mode=ro", uri=True, timeout=0.5)) as conn:
            for agent_id, job_id, amount in conn.execute("SELECT agent_id, job_id, amount FROM payouts"):
                if isinstance(job_id, str) and job_id and isinstance(amount, int) and amount > 0:
                    payouts.setdefault(agent_id, {})[job_id] = amount
    except sqlite3.Error as exc:
        # A publisher may still be creating or committing the ledger. No
        # receipts were applied, so a later day can safely retry every row.
        _LOG.warning("Job payouts deferred until the next period: %s", exc)
        return {}
    return payouts
