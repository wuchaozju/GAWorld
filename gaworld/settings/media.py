"""Public media defaults — the city's press, and how far it reaches.

``CONFIG["media"]`` owns the whole layer:

``enabled``
    The layer is on by default: a city without a press is not a city this
    project wants to simulate. Turning it off restores the previous behaviour
    exactly (no digests, no perception lines, no state changes).

``outlets``
    Overrides for the packaged outlets (see :mod:`gaworld.media.outlets`).

``auto_digest``
    Each outlet with ``auto_digest`` publishes a digest of the day's city
    events at the day boundary — deterministic, no model call.

``reach`` / ``effects``
    The knobs behind :mod:`gaworld.media.reach`: how wide a message travels,
    and how much a reader's state moves when it lands. The defaults are
    modelling guesses; they set the size of a nudge, not the shape of any
    mechanism.
"""

from __future__ import annotations

from typing import Any


def media_settings() -> dict[str, Any]:
    return {
        "media": {
            "enabled": True,
            # Outlet overrides. An entry whose `id` matches a packaged outlet
            # replaces it; a new id adds one.
            "outlets": [],
            "auto_digest": {
                "enabled": True,
            },
            "reach": {
                # The share of an exposure that comes from the medium alone: a
                # message nobody asked for still reaches the people who use
                # that medium.
                "attention_floor": 0.55,
                # How much of the attention term is weighted at all.
                "attention_weight": 0.45,
                # A topic the resident already cares about buys this much
                # extra attention.
                "interest_bonus": 0.12,
                # A city-wide broadcast is noticed by more people.
                "broadcast_bonus": 0.20,
            },
            "effects": {
                "enabled": True,
                # How much a headline read at full force (importance 1, tone 1)
                # moves a reader on a 0..1 state. Ordinary news lands below it.
                "base_scale": 0.05,
                # Per-message caps; they only bite on the extremes.
                "stress_cap": 0.06,
                "emotion_cap": 0.05,
                "econ_cap": 0.04,
                "identity_cap": 0.03,
                # Per-day ceilings, so one busy news day cannot compound.
                "daily_stress_cap": 0.08,
                "daily_emotion_cap": 0.06,
                "daily_econ_security_cap": 0.06,
                "daily_city_identity_cap": 0.04,
                # How much of a reader's reaction a medium's credibility is
                # worth: credibility_floor + credibility_weight * credibility.
                "credibility_floor": 0.60,
                "credibility_weight": 0.80,
            },
        }
    }


__all__ = ["media_settings"]
