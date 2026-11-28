"""Putting morally-charged options on the table — deterministic candidate generation.

Two jobs, both of them about **variance**:

* decide whether a prosocial and/or an opportunistic option belongs on this
  resident's menu in this situation, and
* pick which one, reproducibly.

The draws are keyed on ``(agent id, day, activity, kind)`` and hashed, never
taken from the global random state, so two runs of the same seed produce the
same menu for the same resident and the same day. That is the same contract
the personality subsystem keeps, and it is what makes an ablation arm
comparable to the arm before it.

**At most one of each kind per activity.** A menu with four opportunistic
options is not a repertoire, it is a menu of bad choices, and it would let
the scorer find a dark act whenever one existed at all. One keeps the
selection meaningful: the resident is choosing between a good deed and an
unfair share, not among four variations of each.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from gaworld.moral.catalog import (
    OPPORTUNISTIC_CATALOG,
    PROSOCIAL_CATALOG,
    context_of,
)
from gaworld.moral.traits import (
    exploitative_trigger,
    moral_context,
    moral_credit_of,
    prosocial_trigger,
    uniform,
)

#: The prompt line that asks the action generator for a wider repertoire.
#:
#: This is an *instruction*, not a personality anchor, and the difference
#: matters. It asks for options, it does not tell the model who to be: the
#: character of the options is left to the profile and to the anchor
#: sentences. It is also emitted only for residents whose character makes
#: such options plausible — asking every resident to imagine taking
#: advantage of their colleagues would widen the repertoire of the whole
#: town and make the moral scores unfalsifiable.
WIDER_REPERTOIRE_HINT = (
    "5) 其中可以有一两个不那么光彩、但符合这个人和当前处境的选择"
    "（比如把难处推给别人、顺手占点便宜、少说一句实话、或者反过来替人担下一点事），"
    "写得像这个人真的会做出来的动作，不要写成口号。"
)


def wider_repertoire_hint(agent: Mapping[str, Any], *, channel: str = "rules") -> str:
    """The extra instruction line for the action generator, or ``""``.

    Empty for a resident with no dark traits and no communal lean: their
    repertoire is the four standard types, exactly as it was before this
    subsystem existed.
    """
    from gaworld.moral.traits import communal_of, darkness_of

    darkness = darkness_of(agent, channel)
    communal = communal_of(agent, channel)
    if max(abs(darkness), abs(communal)) < 0.5:
        return ""
    return WIDER_REPERTOIRE_HINT


def _pick(
    agent: Mapping[str, Any],
    options: tuple[tuple[str, float], ...],
    *,
    day: Any,
    activity: str,
    kind: str,
) -> str:
    """One entry out of ``options``, chosen deterministically."""
    if not options:
        return ""
    index = int(uniform(agent, f"moral:{kind}:{day}:{activity}:pick") * len(options))
    return options[min(index, len(options) - 1)][0]


def candidates_for(
    agent: Mapping[str, Any],
    activity: Any,
    *,
    location: Any = "",
    day: Any = 0,
    channel: str = "rules",
) -> list[str]:
    """The morally-charged options this resident's menu holds right now.

    Returns at most two strings — one prosocial, one opportunistic — and an
    empty list when neither trigger fires. The strings are ordinary action
    phrases in the same shape as the ones the LLM produces, so the scorer
    treats them identically.
    """
    if not isinstance(agent, Mapping):
        return []
    activity_text = str(activity or "")
    context = context_of(activity_text, location)
    prosocial_options = tuple((text, cost) for text, cost, ctxs in PROSOCIAL_CATALOG if context in ctxs)
    exploitative_options = tuple(
        (text, gain) for text, gain, ctxs in OPPORTUNISTIC_CATALOG if context in ctxs
    )
    if not prosocial_options and not exploitative_options:
        return []

    situation = moral_context(agent, activity_text, location)
    out: list[str] = []

    p_prosocial = prosocial_trigger(agent, scarcity=situation["scarcity"], channel=channel)
    if uniform(agent, f"moral:prosocial:{day}:{activity_text}:draw") < p_prosocial:
        chosen = _pick(agent, prosocial_options, day=day, activity=activity_text, kind="prosocial")
        if chosen:
            out.append(chosen)

    p_exploitative = exploitative_trigger(
        agent,
        witness=situation["witness"],
        opportunity=situation["opportunity"],
        credit=moral_credit_of(agent),
        channel=channel,
    )
    if uniform(agent, f"moral:exploitative:{day}:{activity_text}:draw") < p_exploitative:
        chosen = _pick(agent, exploitative_options, day=day, activity=activity_text, kind="exploitative")
        if chosen:
            out.append(chosen)

    return out


__all__ = [
    "WIDER_REPERTOIRE_HINT",
    "candidates_for",
    "wider_repertoire_hint",
]
