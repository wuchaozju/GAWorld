"""Moral character defaults — the dark side, off by default.

Three channels rather than one switch, for the same reason the personality
subsystem has them: the point of the subsystem is being able to tell "the
decisions changed" apart from "the prose changed". ``rules`` is the
deterministic modulation (the candidate menu and the two pull components),
``prompt`` is the anchor sentences in decision prompts, ``voice`` is the
anchor sentences in the diary only.

**The whole subsystem is off by default.** This is not caution for its own
sake: a run with the moral layer on produces a *different population*, and
every run before it is then incomparable with it. Since the comparability
epoch is the mechanism that keeps analyses honest about that, a subsystem
that defaults on would need an epoch; one that defaults off is told apart by
the config snapshot in the run manifest, which is the same treatment the
travel and public-sector layers get.

The amplitudes are not free parameters. ``amplitude`` is sized against the
existing ``choose_action`` components (``growth_drive``=0.6, ``habit``~0.9),
and it is deliberately smaller than the personality amplitude of 0.30 per
unit of z: a moral pull is a *trade-off* against other components, not a
preference, and a resident who is pulled hard towards a bad act and pulled
hard towards a good one at the same time is a resident with no character.
"""

from __future__ import annotations

from typing import Any


def moral_settings() -> dict[str, Any]:
    return {
        "moral": {
            # Off by default. Turn it on deliberately, and stamp the run with
            # its own epoch when the numbers matter.
            "enabled": False,
            "channels": {"rules": True, "prompt": False, "voice": False},
            # Calibrated scores, one row per agent, read from this CSV when it
            # exists. Absent, the plugin samples from the population prior
            # instead, so a fresh clone still runs.
            "profile_path": "data/agents_moral.csv",
            "output_dir": "output/moral",
            # Global dial on every channel at once.
            "strength": 1.0,
            # Additive component size in choose_action's units. Sized against
            # the components already there (growth_drive=0.6, habit~0.9).
            "amplitude": 0.45,
            # Multiplicative band, for small per-tick base rates.
            "modifier_band": 0.30,
            # Idiosyncratic per-agent slack, as a ratio of the trait signal.
            # Without it the trait -> behaviour map is exact and the observed
            # correlation grows towards 1.0 with the observation window, which
            # would make any effect-size criterion a measure of the window
            # instead of of character.
            "residual_ratio": 0.6,
            # How much banked moral credit suppresses the next prosocial act.
            "licensing_discount": 1.20,
            # How much banked moral credit unlocks the next exploitative act.
            "licensing_bonus": 0.80,
            # How much scarcity suppresses prosocial pulls.
            "scarcity_damping": 0.60,
            # How much a witness suppresses exploitative pulls.
            "witness_damping": 0.70,
            # How much of the act's personal gain weighs into an exploitative
            # pull, and how much of its cost weighs against a prosocial one.
            "gain_weight": 0.80,
            "cost_weight": 0.70,
            # How much moral credit one prosocial act banks, how much of it
            # fades per day, and how much an opportunistic act spends. The
            # spending happens whether or not anybody saw it: self-
            # justification is consumed by the act itself, and being caught
            # is what makes the bill larger.
            "credit_gain": 0.12,
            # A proportional fade, not a flat subtraction: a flat one reaches
            # zero after a fixed number of days and turns the credit into a
            # hard cutoff rather than a fade. 0.06 puts the half-life at
            # about eleven days.
            "credit_decay": 0.06,
            "transgression_penalty": 0.15,
            # Layer D — the reputation an exposure costs. It lands on the
            # *relationship*: trust down, friction up, a betrayal recorded on
            # the tie. The decision loop already reads those scalars off
            # every tie, so the neighbours withdraw through machinery that
            # was already there — no new scoring term, no new prompt.
            "reputation": {
                # Off with the subsystem; part of the ``rules`` channel.
                "enabled": True,
                # How many of the actor's closest ties may witness one act.
                "max_witnesses": 3,
                # How likely a witness is to pass it on. Not every witness
                # gossips, and the ones who do are the interesting ones.
                "gossip_probability": 0.35,
                # How far the news travels. Two hops is "the colleague of the
                # colleague" — it leaves the immediate circle without the
                # whole city knowing by lunchtime.
                "max_hops": 2,
                # How much a secondhand report costs, relative to seeing it
                # yourself. Hearsay is weaker evidence.
                "hearsay_factor": 0.45,
                # How much trust a direct witness loses, how much friction
                # they gain, and how little closeness moves. One betrayal
                # damages a tie; it does not delete it.
                "trust_hit": 0.18,
                "friction_rise": 0.16,
                "closeness_hit": 0.05,
                # Per-day proportional fade of the betrayal score. What
                # happened happened — the history stays — but how hot it is
                # cools.
                "betrayal_decay": 0.03,
                # Cap on the stored history, so a long run cannot grow
                # without bound.
                "max_history": 20,
            },
            "prompt": {
                # Same knobs and the same meaning as the personality
                # subsystem's, so an operator reading both files is not
                # learning two vocabularies.
                "render_midpoint": 0.5,
                "render_spread": 0.4,
                "strong_z": 1.5,
                "max_dims": 2,
                "floor_z": 0.25,
            },
            "sampling": {
                # Used only when profile_path is missing. The prior's means
                # are not zero: psychopathy is a rare construct and communal
                # orientation is common, and rescaling that away would
                # flatten exactly the skew the constructs are about.
                "seed": 20261122,
            },
        }
    }
