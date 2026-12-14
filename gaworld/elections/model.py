"""选举的算术：候选人、选票的权重、没模型时的投票、以及承诺的转化。

**态度决定方向，模型给出理由。** 居民对现任政府的支持度高于一半就投现任，
低于一半就投挑战者；模型只负责说出理由和强度。
"""

from __future__ import annotations

from typing import Any


def candidates(config: dict[str, Any], current: str) -> list[str]:
    """The governments standing for election: the incumbent first, then the rest."""
    from gaworld.public_sector import policy

    table = policy.governments(config)
    ordered: list[str] = []
    if str(current) in table:
        ordered.append(str(current))
    ordered.extend(sorted(gid for gid in table if gid != str(current)))
    return ordered


def names_of(config: dict[str, Any], candidates: list[str]) -> dict[str, str]:
    """The display name of each candidate — the name the residents know."""
    from gaworld.public_sector import policy

    table = policy.governments(config)
    return {gid: str((table.get(gid) or {}).get("name") or gid) for gid in candidates}


def weight_for(agent: dict[str, Any]) -> float:
    """How much a resident's vote counts.

    Under eighteen, nothing. Younger and older residents turn out more; a
    resident with money pays attention.

    The weight is **how much** a vote counts, not **which way** it goes: the
    direction comes from the resident's support for the government in office.
    """
    try:
        age = int(agent.get("age", 0) or 0)
    except (TypeError, ValueError):
        age = 0
    if age < 18:
        return 0.0
    participation = 0.8 if age < 30 else (1.0 if age < 60 else 0.9)
    income = float(((agent.get("economy") or {}).get("daily_income")) or 0.0)
    if income > 200:
        participation = min(1.0, participation + 0.1)
    return round(max(0.0, min(1.0, participation)), 4)


def deterministic_ballot(
    support: float,
    options: list[str],
    current: str,
    preference: dict[str, float] | None = None,
) -> tuple[str, int]:
    """Which candidate a resident backs when there is no model to ask.

    Support for the incumbent decides the direction: at or above half they
    back the incumbent, below half they back a challenger. Doubt goes to
    the government in office — the incumbency advantage is real.

    ``preference`` says what each candidate would pay this resident; the
    one that pays most is the one a resident in need backs. Without it the
    fallback picks the first challenger, which is arbitrary.
    """
    value = max(0.0, min(1.0, float(support)))
    challengers = [gid for gid in options if gid != str(current)]
    if not challengers:
        return str(current), round(value * 100)
    if value >= 0.5:
        return str(current), round(value * 100)
    if preference:
        challenger = max(challengers, key=lambda gid: float(preference.get(gid, 0.0) or 0.0))
    else:
        challenger = challengers[0]
    return challenger, round((1.0 - value) * 100)


def prompt_for(
    agent: dict[str, Any],
    choices: list[str],
    names: dict[str, str],
    support: float,
    current: str,
) -> str:
    """The prompt that asks one resident who they back.

    ``choices`` are the words the model may answer with — the name of each
    candidate and its key — so a model that says "小政府" and one that says
    "minimal" are both counted.
    """
    table = "\n".join(f"- {names.get(gid, gid)}（{gid}）" for gid in choices if gid in names)
    return f"""
你是{agent.get("name", "一个居民")}，{agent.get("age", "")}岁，职业是{agent.get("job", "")}。
你一向{agent.get("values", "看重实际")}。

本市要换届选举，候选人有：
{table}

你对现任政府（{names.get(current, current)}）的支持度是 {round(support * 100)} 分（0 最不满，100 最支持）。
请在候选人里挑一个，写一句你为什么选它，并给出你对这个选择的把握（0-100）。
格式：
选择：<候选人名字>
理由：<一句话>
把握：<0-100 的整数>
""".strip()


def promises_to_commitments(candidate: dict[str, Any], day: int) -> list[dict[str, Any]]:
    """A candidate's promises, as the commitments they will be held to."""
    from gaworld.public_sector import commitments as ps_commitments

    rows: list[dict[str, Any]] = []
    for row in candidate.get("promises") or []:
        item = {
            "lever": str(row.get("lever") or ""),
            "floor": row.get("floor"),
            "eligible": str(row.get("eligible") or "all"),
            "since": day,
            "note": str(row.get("note") or "")[:200],
        }
        ps_commitments.validate([item])
        rows.append(item)
    return rows


__all__ = [
    "candidates",
    "deterministic_ballot",
    "names_of",
    "promises_to_commitments",
    "prompt_for",
    "weight_for",
]
