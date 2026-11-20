"""The resident track: each resident forecasts alone.

Nobody sees anybody else's answer, and nobody sees what the simulation
found. The track exists to say whether the residents' own reading agrees
with the mechanism track — when they disagree, the report says so instead of
averaging them away.

A resident of the running world gets the full dossier (state, money,
relationships, memories); a resident of any other city gets the basic
persona card. The report says which, because a reader should not assume
every answer rests on the same amount of information.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from gaworld.apps.game_reactions import reply_object

#: The controlled vocabulary. Anything else is dropped, not guessed at.
OCCURS = ("yes", "no", "partial")
ONSET = ("already", "within_month", "within_half_year", "never")
WHO_HIT = ("self", "family", "colleague", "neighbour", "employer", "none")
DURATION = ("days", "weeks", "months", "long")
RESPONSE = ("prepare", "hoard", "seek_care", "stay_home", "relocate", "job_hunt", "seek_help", "wait")

#: The answer contract, written into the prompt.
ANSWER_SCHEMA = {
    "occurs": list(OCCURS),
    "confidence": "0-1",
    "onset": list(ONSET),
    "form": "具体形式（短句）",
    "severity": "0-1",
    "who_hit": list(WHO_HIT),
    "duration": list(DURATION),
    "response": list(RESPONSE),
    "first_sign": "最早会出现的征兆（短句）",
    "one_line": "一句话结论",
}


def _choice(value: Any, allowed: tuple[str, ...]) -> str | None:
    text = str(value or "").strip().lower()
    return text if text in allowed else None


def _choices(value: Any, allowed: tuple[str, ...]) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        return []
    out: list[str] = []
    for item in items:
        picked = _choice(item, allowed)
        if picked and picked not in out:
            out.append(picked)
    return out


def _unit(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number != number:  # NaN
        return 0.0
    return max(0.0, min(1.0, number))


def parse_answer(raw: str) -> dict[str, Any]:
    """One resident's answer, clamped onto the fixed vocabulary.

    An unreadable answer is an *invalid* answer, not a neutral one: it is
    left out of the denominator and the denominator is reported.
    """
    answer: dict[str, Any] = {
        "occurs": None,
        "confidence": 0.0,
        "onset": None,
        "form": "",
        "severity": 0.0,
        "who_hit": [],
        "duration": None,
        "response": [],
        "first_sign": "",
        "one_line": "",
    }
    try:
        payload, _ = reply_object(str(raw or ""))
    except Exception:
        payload = {}
    if not isinstance(payload, dict):
        return answer
    answer["occurs"] = _choice(payload.get("occurs"), OCCURS)
    answer["confidence"] = _unit(payload.get("confidence"))
    answer["onset"] = _choice(payload.get("onset"), ONSET)
    answer["form"] = str(payload.get("form") or "").strip()[:60]
    answer["severity"] = _unit(payload.get("severity"))
    answer["who_hit"] = _choices(payload.get("who_hit"), WHO_HIT)
    answer["duration"] = _choice(payload.get("duration"), DURATION)
    answer["response"] = _choices(payload.get("response"), RESPONSE)
    answer["first_sign"] = str(payload.get("first_sign") or "").strip()[:120]
    answer["one_line"] = str(payload.get("one_line") or "").strip()[:200]
    return answer


def aggregate(answers: list[dict[str, Any]]) -> dict[str, Any]:
    """The resident track's own reading.

    A "partial" counts as half, because a resident who expects the event to
    happen only in part has not said no. Confidence is reported separately
    and is *not* folded into the rate — that would count the same evidence
    twice.
    """
    valid = [item for item in answers if item.get("occurs") in OCCURS]
    yes = sum(1 for item in valid if item.get("occurs") == "yes")
    partial = sum(1 for item in valid if item.get("occurs") == "partial")
    rate = (yes + 0.5 * partial) / len(valid) if valid else None
    confidences = [float(item.get("confidence") or 0.0) for item in valid]
    forms: dict[str, int] = {}
    responses: dict[str, int] = {}
    for item in valid:
        form = str(item.get("form") or "").strip()
        if form:
            forms[form] = forms.get(form, 0) + 1
        for response in item.get("response") or []:
            responses[response] = responses.get(response, 0) + 1
    return {
        "n": len(valid),
        "invalid": len(answers) - len(valid),
        "yes": yes,
        "partial": partial,
        "no": len(valid) - yes - partial,
        "rate": rate,
        "mean_confidence": (sum(confidences) / len(confidences)) if confidences else None,
        "forms": dict(sorted(forms.items(), key=lambda item: -item[1])),
        "responses": dict(sorted(responses.items(), key=lambda item: -item[1])),
    }


def sample_people(city: str, size: int, seed: int) -> list[dict[str, Any]]:
    """A seeded sample of the city's residents."""
    from gaworld.interview.roster import load_population
    from gaworld.research.policy_sim import sample_residents

    return sample_residents(load_population(city), size, seed)


def persona_text(city: str, person: dict[str, Any]) -> tuple[str, str]:
    """``(text, depth)`` for one resident.

    The depth is "full" when the city is the running world — then the
    resident's own dossier (state, money, relationships, memories) is
    readable — and "basic" otherwise, where only the persona card exists.
    """
    from gaworld.apps.games_api import load_persona, persona_block

    agent_id = int(person.get("id") or 0)
    card = load_persona(city, agent_id)
    text = persona_block(card)
    depth = "basic"
    try:
        from gaworld.apps import resident_dossier

        materials = resident_dossier.gather(agent_id)
        dossier = resident_dossier.format(materials)
        if dossier and len(dossier) > len(text):
            text = f"{text}\n\n{dossier}"
            depth = "full"
    except Exception:
        pass
    return text, depth


def build_prompt(text: str, scenario: Any, context: str = "") -> str:
    """The question one resident answers alone."""
    schema = json.dumps(ANSWER_SCHEMA, ensure_ascii=False, indent=2)
    event = scenario.event
    return f"""你是下面这位居民。请只根据你自己的处境，判断一件事未来会不会落到你所在的城市。

【你】
{text}

【城市】
{scenario.city_name}
{context}

【要判断的事】
{event.name}
{event.summary}

【距离现在】
{scenario.horizon_label}

【重要】
这是你一个人的判断。不要假设别人知道这件事，也不要替别人回答。
只输出一个 JSON 对象，不要任何其他文字。字段如下：
{schema}
"""


def run_rehearsal(
    scenario: Any,
    *,
    people: list[dict[str, Any]],
    react: Callable[[str], str],
    context: str = "",
) -> dict[str, Any]:
    """Ask each resident once, then aggregate by code."""
    answers: list[dict[str, Any]] = []
    depth = "basic"
    for person in people:
        try:
            text, person_depth = persona_text(scenario.city, person)
        except Exception:
            text = f"你是{scenario.city_name}的居民{person.get('name') or ''}，{person.get('age') or ''}岁。"
            person_depth = "basic"
        depth = person_depth if person_depth == "full" else depth
        prompt = build_prompt(text, scenario, context)
        try:
            raw = react(prompt)
        except Exception:
            raw = ""
        answer = parse_answer(raw)
        answer["agent_id"] = int(person.get("id") or 0)
        answer["agent_name"] = str(person.get("name") or "")
        answers.append(answer)

    summary = aggregate(answers)
    summary["profile_depth"] = depth
    summary["answers"] = answers
    return summary


__all__ = [
    "ANSWER_SCHEMA",
    "DURATION",
    "OCCURS",
    "ONSET",
    "RESPONSE",
    "WHO_HIT",
    "aggregate",
    "build_prompt",
    "parse_answer",
    "persona_text",
    "run_rehearsal",
    "sample_people",
]
