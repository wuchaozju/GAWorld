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

from gaworld.llm.reply import reply_object

#: The controlled vocabulary. Anything else is dropped, not guessed at.
OCCURS = ("yes", "no", "partial")
ONSET = ("already", "within_month", "within_half_year", "never")
WHO_HIT = ("self", "family", "colleague", "neighbour", "employer", "none")
DURATION = ("days", "weeks", "months", "long")
RESPONSE = ("prepare", "hoard", "seek_care", "stay_home", "relocate", "job_hunt", "seek_help", "wait")

#: What the codes read as in a Chinese report. The codes go to the model
#: (one vocabulary for every answer, so they can be counted); the reader
#: gets words. A code with no label is shown as the code itself.
OCCURS_LABELS = {"yes": "会发生", "no": "不会发生", "partial": "部分发生"}
ONSET_LABELS = {
    "already": "已经在发生",
    "within_month": "一个月内",
    "within_half_year": "半年内",
    "never": "不会发生",
}
WHO_HIT_LABELS = {
    "self": "自己",
    "family": "家人",
    "colleague": "同事",
    "neighbour": "邻居",
    "employer": "雇主",
    "none": "没有人",
}
DURATION_LABELS = {"days": "几天", "weeks": "几周", "months": "几个月", "long": "长期"}
RESPONSE_LABELS = {
    "prepare": "提前准备",
    "hoard": "囤货",
    "seek_care": "就医",
    "stay_home": "减少外出",
    "relocate": "搬走",
    "job_hunt": "找工作",
    "seek_help": "求助",
    "wait": "等待",
}

#: Every vocabulary's labels, keyed by the vocabulary's name.
LABELS = {
    "occurs": OCCURS_LABELS,
    "onset": ONSET_LABELS,
    "who_hit": WHO_HIT_LABELS,
    "duration": DURATION_LABELS,
    "response": RESPONSE_LABELS,
}


def label(vocabulary: str, code: str) -> str:
    """The reader's word for a code; the code itself when there is none."""
    return (LABELS.get(vocabulary) or {}).get(str(code or ""), str(code or ""))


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


#: How a resident may say yes, no and "partly". The schema shows the
#: allowed values as a list, and the model sometimes answers in the
#: language it is thinking in — the same question, another spelling.
YES_WORDS = ("yes", "true", "是", "会", "会发生", "y", "1")
NO_WORDS = ("no", "false", "否", "不会", "不会发生", "n", "0")
PARTIAL_WORDS = ("partial", "partly", "maybe", "可能", "部分发生", "部分", "不确定")


def _choice(value: Any, allowed: tuple[str, ...]) -> str | None:
    """One of ``allowed``, or nothing.

    Three shapes reach this function and all three are answers a resident
    actually gave: the plain token, a one-element list (the schema shows
    the options as a list, so the model writes ``"occurs": ["yes"]``), and
    a yes or no in Chinese. A resident who answered must not be thrown away
    over the shape of their answer — that is how four of six answers went
    missing in the first live run.
    """
    if isinstance(value, (list, tuple)):
        if len(value) != 1:
            return None
        value = value[0]
    text = ("yes" if value else "no") if isinstance(value, bool) else str(value or "").strip().lower()
    if text in allowed:
        return text
    if "partial" in allowed and text in PARTIAL_WORDS:
        return "partial"
    if "yes" in allowed and text in YES_WORDS:
        return "yes"
    if "no" in allowed and text in NO_WORDS:
        return "no"
    if "never" in allowed and text in NO_WORDS:
        # The onset vocabulary has its own word for "this will not happen".
        return "never"
    return None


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
        # The reader's words for the codes, so nothing has to be shown raw.
        "labels": {name: dict(values) for name, values in LABELS.items()},
    }


def sample_people(city: str, size: int, seed: int) -> list[dict[str, Any]]:
    """A seeded sample of the city's residents."""
    from gaworld.interview.roster import recruitment_population
    from gaworld.research.policy_sim import sample_residents

    return sample_residents(recruitment_population(city), size, seed)


def roster_city(city: str) -> str:
    """Resolve the empty picker slug the same way as recruitment_population."""
    from gaworld.settings import CONFIG
    from gaworld.worlds import paths

    if city:
        return city
    config = paths.effective_config() if paths.current_world() else CONFIG
    return str(config.get("city") or "")


def persona_text(city: str, person: dict[str, Any]) -> tuple[str, str]:
    """``(text, depth)`` for one resident.

    The depth is "full" when the city is the running world — then the
    resident's own dossier (state, money, relationships, memories) is
    readable — and "basic" otherwise, where only the persona card exists.
    """
    from gaworld.persona.card import load_persona, persona_block
    from gaworld.worlds import paths

    agent_id = int(person.get("id") or 0)
    card = load_persona(city, agent_id)
    text = persona_block(card)
    depth = "basic"
    try:
        # Agent IDs repeat across cities. The dossier reads the active world only.
        if roster_city(city) != (paths.effective_config().get("city") or ""):
            return text, depth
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
    "DURATION_LABELS",
    "LABELS",
    "OCCURS",
    "OCCURS_LABELS",
    "ONSET",
    "ONSET_LABELS",
    "RESPONSE",
    "RESPONSE_LABELS",
    "WHO_HIT",
    "WHO_HIT_LABELS",
    "aggregate",
    "build_prompt",
    "label",
    "parse_answer",
    "persona_text",
    "roster_city",
    "run_rehearsal",
    "sample_people",
]
