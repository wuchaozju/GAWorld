"""External information a resident picked up: what it looks like, where it goes.

These four functions used to live in ``generative_city_sim.py``, between the
CLI's ``# 入口`` banner and its memory helpers. They are not the CLI's: they
compose a timestamped, keyword-tagged note and put it into an agent's memory
and vector store.

They moved because ``gaworld/sim/rag_bootstrap.py`` — the orchestrator that
seeds a resident's background from the news — has to live outside the CLI
(``gaworld/interview/local.py`` needs it), and it cannot reach back into the
CLI for the writer. The CLI keeps its old private names as aliases.
"""

from __future__ import annotations

import re
from typing import Any

from gaworld.core.text import sanitize_extra_text
from gaworld.memory.store import (
    load_agent_memory,
    save_agent_memory,
    vector_db_add_entry,
)
from gaworld.sim._rag import _append_external_payload_to_agent

__all__ = [
    "compose_external_info_text",
    "sanitize_timestamp_text",
    "store_external_info_for_agent",
    "upsert_external_info",
]


def sanitize_timestamp_text(timestamp: Any) -> str:
    """A timestamp reduced to one short line, or "" when there is none."""
    if timestamp is None:
        return ""
    cleaned = re.sub(r"\s+", " ", str(timestamp)).strip()
    return cleaned[:64]


def compose_external_info_text(
    text: Any,
    timestamp: Any = None,
    source: Any = None,
) -> str:
    """The stored form of one piece of external information.

    A tagged header (time, source), the body, and the body's bigrams — the
    retrieval side matches on the keywords, not on the prose.
    """
    body = sanitize_extra_text(text)
    if not body:
        return ""
    ts = sanitize_timestamp_text(timestamp)
    src = sanitize_extra_text(source, max_chars=80) if source else ""
    tags = ["额外信息"]
    if ts:
        tags.append(f"时间:{ts}")
    if src:
        tags.append(f"来源:{src}")
    keyword_tokens = []
    for chunk in re.findall(r"[一-鿿]{2,}|[A-Za-z0-9]{3,}", body):
        token = chunk.strip().lower()
        if not token:
            continue
        if re.match(r"^[一-鿿]{5,}$", token):
            for i in range(len(token) - 1):
                keyword_tokens.append(token[i : i + 2])
        else:
            keyword_tokens.append(token)
    deduped = []
    seen = set()
    for token in keyword_tokens:
        if token in seen:
            continue
        seen.add(token)
        deduped.append(token)
        if len(deduped) >= 24:
            break
    keyword_hint = f" 关键词: {' '.join(deduped)}" if deduped else ""
    return f"[{' | '.join(tags)}] {body}{keyword_hint}"


def store_external_info_for_agent(
    agent: dict[str, Any],
    text: Any,
    timestamp: Any = None,
    source: Any = None,
    persist: bool = True,
) -> str:
    """Put one piece of external information into an agent's memory.

    Returns the stored payload, or "" when there was nothing to store.
    """
    if not isinstance(agent, dict) or "id" not in agent:
        return ""
    payload = compose_external_info_text(text, timestamp=timestamp, source=source)
    if not payload:
        return ""
    sim_time = sanitize_timestamp_text(timestamp) or "external"
    vector_db_add_entry(agent["id"], "external_info", payload, sim_day=None, sim_time=sim_time)
    _append_external_payload_to_agent(agent, payload)
    if persist:
        save_agent_memory(agent)
    return payload


def upsert_external_info(
    agent_id: Any,
    text: Any,
    timestamp: Any = None,
    source: Any = None,
) -> str:
    """Store one piece of external information for an agent that has no object."""
    payload = compose_external_info_text(text, timestamp=timestamp, source=source)
    if not payload:
        return ""
    sim_time = sanitize_timestamp_text(timestamp) or "external"
    vector_db_add_entry(agent_id, "external_info", payload, sim_day=None, sim_time=sim_time)
    existing = load_agent_memory(agent_id)
    existing.append(payload)
    save_agent_memory({"id": agent_id, "memory": existing})
    return payload
