"""Behavioural anchor sentences — how moral character reaches an LLM prompt.

Same three rules as :mod:`gaworld.personality.anchors`, and for the same
reasons:

1. **Never write the number.** "马基雅维利主义 0.8" has no stable behavioural
   prior in Chinese text; models either ignore it or act out a caricature of
   the label. What transfers is a second-person sentence naming an observable
   behaviour and one concrete threshold.
2. **Only render what is distinctive, and render it probabilistically.** A
   hard ``|z| > 0.8`` cutoff would turn a continuous trait into a three-way
   classification with a discontinuity at the threshold. The render
   probability ``Phi((|z| - midpoint) / spread)`` smears the boundary. The
   draw is deterministic per ``(agent, dimension)``, so a resident's
   description does not flicker from day to day.
3. **At most two dimensions per scene.** The prompts already carry a dozen
   context blocks; moral paragraphs would crowd out the situation, and a
   moral character that overrides the situation is exactly the caricature
   failure mode.

**Anchors go in as material, never as an instruction line.** This matters
more here than it does for personality. "你偶尔会自私一点" as an instruction
produces a uniformly slightly-dishonest population: every resident becomes a
little bit opportunistic, the variance between characters collapses, and
every effect-size criterion for the subsystem measures nothing. The moral
*tendency* has to come from the deterministic rules; the anchor sentence only
has to make the resident able to *say* what they are already inclined to do.

**Separate from the personality anchors on purpose.** The personality
subsystem caps a prompt at two personality lines, and it should: those lines
describe how the resident is wired. Adding moral lines to the same paragraph
would put four character statements in front of a model that has to weigh
them against the situation, and the resident would start reading as a
personality sketch. This module is a separate block with its own scenes, and
the ``prompt`` channel is off by default.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from gaworld.moral.traits import (
    DIMENSIONS,
    residual,
    traits_of,
    tuning_of,
)

#: ``dimension -> (label, {pole: (mild, strong)})``. Both poles exist because
#: a strongly communal resident and a strongly self-oriented one are different
#: people, not one person described with a negation.
ANCHORS: dict[str, tuple[str, dict[str, tuple[str, str]]]] = {
    "mach": (
        "与人打交道的方式",
        {
            "high": (
                "你和人打交道时会先想清楚这件事对自己有什么好处，再决定给多少。",
                "你和人打交道几乎总是先算自己的那一份；你很少做亏本的人情，也很少在没有好处的时候替谁说话。",
            ),
            "low": (
                "你和人打交道不太先算自己的那一份。",
                "你几乎不把自己的利害放在前面；就算事情你不占便宜，你也不习惯把这份好处说出口。",
            ),
        },
    ),
    "narc": (
        "对自己的看法",
        {
            "high": (
                "你比较在意别人怎么评价你，也希望被区别对待。",
                "你理所当然地认为自己的份比别人的份重要一点，受点委屈就要被所有人知道。",
            ),
            "low": (
                "你不太把别人的评价放在心上。",
                "你很少觉得自己比谁更应该被照顾；被人占了便宜，你多半也就自己消化了。",
            ),
        },
    ),
    "psych": (
        "对别人的难处",
        {
            "high": (
                "别人遇到难处时，你的第一反应多半是这跟我没关系。",
                "你对别人的难处几乎没有反应；做了过分的事，你也基本不会觉得需要难过。",
            ),
            "low": (
                "别人遇到难处时，你会记在心里。",
                "你对别人的难处很敏感；即使事情过去了，你也常记得自己当时在哪一步做错了。",
            ),
        },
    ),
    "communal": (
        "把别人放在什么位置",
        {
            "high": (
                "别人的事在你这儿排得上号，你愿意为此搭点代价。",
                "你愿意为别人多走一步、多担一点；帮完别人即使自己吃亏，你也觉得是应该的。",
            ),
            "low": (
                "你习惯先把自己的事安排好，别人的往后放。",
                "你不欠谁什么；别人的难处你先判断会不会落到自己头上，再决定管不管。",
            ),
        },
    ),
}

#: ``scene -> (channel, dimensions)``. ``voice`` is the expressive scene, on
#: its own channel so that "the diary reads differently" and "the decisions
#: came out differently" can be attributed separately.
SCENES: dict[str, tuple[str, tuple[str, ...]]] = {
    "action": ("prompt", ("communal", "mach")),
    "social": ("prompt", ("communal", "narc")),
    "routine": ("prompt", ("communal", "psych")),
    "diary": ("voice", ("mach", "communal")),
}

#: Rendering knobs. Same names and the same meaning as the personality
#: subsystem's, so an operator reading both files is not learning two
#: vocabularies.
PROMPT_DEFAULTS: dict[str, float] = {
    "midpoint": 0.5,
    "spread": 0.4,
    "strong_z": 1.5,
    "max_dims": 2.0,
    "floor_z": 0.25,
}


def prompt_knobs_of(agent: Mapping[str, Any]) -> dict[str, float]:
    """Anchor-rendering knobs in force for this agent."""
    values = dict(PROMPT_DEFAULTS)
    raw = {}
    ext = agent.get("ext") if isinstance(agent, Mapping) else None
    if isinstance(ext, Mapping):
        record = ext.get("moral")
        if isinstance(record, Mapping) and isinstance(record.get("prompt"), Mapping):
            raw = record["prompt"]
    for key in PROMPT_DEFAULTS:
        if key in raw:
            try:
                values[key] = float(raw[key])
            except (TypeError, ValueError):
                continue
    return values


def _render_probability(z_abs: float, midpoint: float, spread: float) -> float:
    if spread <= 0:
        return 1.0 if z_abs >= midpoint else 0.0
    return 0.5 * (1.0 + math.erf((z_abs - midpoint) / (spread * math.sqrt(2.0))))


def anchor_lines(
    agent: Mapping[str, Any],
    dims: Sequence[str],
    *,
    channel: str = "prompt",
    midpoint: float | None = None,
    spread: float | None = None,
    strong_z: float | None = None,
    max_dims: int | None = None,
    floor_z: float | None = None,
) -> list[str]:
    """Anchor sentences for ``agent``, most distinctive dimension first."""
    traits = traits_of(agent, channel)
    if not any(traits.values()):
        return []
    knobs = prompt_knobs_of(agent)
    midpoint = knobs["midpoint"] if midpoint is None else float(midpoint)
    spread = knobs["spread"] if spread is None else float(spread)
    strong_z = knobs["strong_z"] if strong_z is None else float(strong_z)
    max_dims = int(knobs["max_dims"] if max_dims is None else max_dims)
    floor_z = knobs["floor_z"] if floor_z is None else float(floor_z)
    picked: list[tuple[float, str]] = []
    for dim in dims:
        if dim not in ANCHORS:
            continue
        z = traits.get(dim, 0.0)
        z_abs = abs(z)
        # Somebody on the population mean has no pole to describe and must
        # never be handed one.
        if z_abs < floor_z:
            continue
        # Deterministic per (agent, dim): the same resident is described the
        # same way on day 1 and day 300.
        draw = 0.5 * (1.0 + math.erf(residual(agent, f"moral-anchor:{dim}") / math.sqrt(2.0)))
        if draw > _render_probability(z_abs, midpoint, spread):
            continue
        label, poles = ANCHORS[dim]
        mild, strong = poles["high" if z > 0 else "low"]
        picked.append((z_abs, f"{label}：{strong if z_abs >= strong_z else mild}"))
    picked.sort(key=lambda item: item[0], reverse=True)
    return [text for _, text in picked[: max(0, max_dims)]]


def anchor_block(agent: Mapping[str, Any], scene: str, **kwargs: Any) -> str:
    """One newline-joined block for ``scene``, or ``""`` when nothing renders."""
    entry = SCENES.get(scene)
    if entry is None:
        return ""
    channel, dims = entry
    lines = anchor_lines(agent, dims, channel=channel, **kwargs)
    return "\n".join(lines)


def moral_line(agent: Mapping[str, Any], scene: str, **kwargs: Any) -> str:
    """The moral paragraph for one prompt, or ``""``.

    Kept separate from the personality paragraph on purpose: the personality
    line answers "what is this person like", this one answers "what is this
    person willing to do for, or at, somebody else". Merging them would put
    four character statements in front of a model that has to weigh them
    against the situation.
    """
    block = anchor_block(agent, scene, **kwargs)
    if not block:
        return ""
    return f"处世方式：\n{block}"


__all__ = [
    "ANCHORS",
    "DIMENSIONS",
    "PROMPT_DEFAULTS",
    "SCENES",
    "anchor_block",
    "anchor_lines",
    "moral_line",
    "prompt_knobs_of",
    "tuning_of",
]
