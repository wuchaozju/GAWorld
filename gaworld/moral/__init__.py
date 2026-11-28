"""Moral character — the dark side, as a resident trait with consequences.

``traits``, ``catalog`` and ``anchors`` are stdlib-only leaves; ``plugin`` is
the only module that touches CONFIG, the filesystem or the kernel. Consumers
import the functions below and nothing else — no module outside this package
should index ``agent["ext"]["moral"]`` directly.

The three channels mirror the personality subsystem's, so an experiment can
tell "the decisions changed" apart from "the prose changed": ``rules`` is the
deterministic modulation (candidate menu and scoring), ``prompt`` is the
anchor sentences in decision prompts, ``voice`` is the anchor sentences in the
diary only.

``reputation`` is layer D: what the neighbours do about a caught act. It
lands on the relationship rather than on a new scoring term, because the
decision loop already reads trust, friction and closeness off every tie.
"""

from typing import Any

from gaworld.moral.anchors import anchor_block, anchor_lines, moral_line
from gaworld.moral.candidates import candidates_for, wider_repertoire_hint
from gaworld.moral.catalog import context_of, cost_gain
from gaworld.moral.reputation import (
    REPUTATION_DEFAULTS,
    SOURCE_DIRECT,
    SOURCE_HEARSAY,
    apply_betrayal,
    betrayal_of,
    decay_betrayal,
    ensure_reputation_fields,
    history_of,
    signature_for,
    witness_candidates,
)
from gaworld.moral.traits import (
    apply_credit,
    communal_of,
    darkness_of,
    moral_context,
    moral_credit_of,
    moral_fit,
    moral_tags,
    traits_of,
)


def moral_extra(agent: Any, scene: str, **kwargs: Any) -> list[str]:
    """The moral paragraph for one prompt, as a list to splice into a join.

    A **list**, not a string, and that is the whole point. The personality
    subsystem's prompt-wiring guard requires every site to render the profile
    through ``personality_line(agent, "<scene>")``, and a call site that
    *replaced* that call with its own renderer would break the guard — and
    with it the guarantee that every prompt shows the same profile.

    So the moral paragraph is spliced in **alongside** the personality line
    rather than instead of it::

        "\\n".join([..., personality_line(agent, "action"),
                    *moral_extra(agent, "action"), ...])

    When the moral channel is off the list is empty, the join is unchanged,
    and the prompt is byte-identical to a run without the moral layer. That
    is the same contract the personality subsystem keeps, and the reason the
    moral layer can be switched on for one experiment and off for the next
    without either run being contaminated by the other.
    """
    moral = moral_line(agent, scene, **kwargs)
    return [moral] if moral else []


__all__ = [
    "REPUTATION_DEFAULTS",
    "SOURCE_DIRECT",
    "SOURCE_HEARSAY",
    "anchor_block",
    "anchor_lines",
    "apply_betrayal",
    "apply_credit",
    "betrayal_of",
    "candidates_for",
    "communal_of",
    "context_of",
    "cost_gain",
    "darkness_of",
    "decay_betrayal",
    "ensure_reputation_fields",
    "history_of",
    "moral_context",
    "moral_credit_of",
    "moral_extra",
    "moral_fit",
    "moral_line",
    "moral_tags",
    "signature_for",
    "traits_of",
    "wider_repertoire_hint",
    "witness_candidates",
]
