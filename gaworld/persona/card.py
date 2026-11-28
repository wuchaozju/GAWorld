"""A resident's persona card, and the prompt preamble built from it.

Moved out of ``gaworld/apps/games_api.py`` on 2026-11. The card is
``(that resident's roster row + their profile Markdown)``, and the block is what
every prompt that speaks *as* that resident starts with — the playground games,
``gaworld/research`` scenarios and ``gaworld/forecast`` all build on it, which is
why it never belonged to the HTTP layer.
"""

from __future__ import annotations

from typing import Any

#: How much of the profile Markdown goes into the persona block. Long enough
#: for personality + values (the parts that decide whether somebody budges),
#: short enough that the transcript still fits alongside it.
PERSONA_CHARS = 1500


def load_persona(city: str, agent_id: int) -> dict[str, Any]:
    """Persona card for one resident: the CSV row plus their profile block."""
    from gaworld.interview.roster import recruitment_population, recruitment_profile

    people = {int(person["id"]): person for person in recruitment_population(city)}
    person = people.get(int(agent_id))
    if person is None:
        raise ValueError(f"城市 {city or '默认世界'} 里没有 #{agent_id} 这个人")
    return {
        "agent_id": int(agent_id),
        "name": person["name"],
        "age": person["age"],
        "gender": person["gender"],
        "job": person["job"],
        "profile_md": recruitment_profile(city, int(agent_id)),
    }


def persona_block(persona: dict[str, Any]) -> str:
    """Render the persona card as the system-style preamble of every prompt.

    Public because every game in the playground needs the same preamble —
    :mod:`gaworld.apps.disaster_api` and :mod:`gaworld.apps.rumor_api` build
    their prompts on top of it.
    """
    head = (
        f"你是{persona.get('name') or '这位居民'}，"
        f"{persona.get('age') or ''}岁，{persona.get('gender') or ''}。"
    )
    job = str(persona.get("job") or "").strip()
    if job:
        head += f"职业：{job}。"
    profile = str(persona.get("profile_md") or "").strip()
    if not profile:
        return head
    return head + "\n\n你的详细档案：\n" + profile[:PERSONA_CHARS]
