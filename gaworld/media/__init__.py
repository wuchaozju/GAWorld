"""Public media — the city's press.

The information-source layer (:mod:`gaworld.infosources`) is what a resident
reads from *outside* the city. This package is what the city says to itself:
the evening news on the television, the paper on the doorstep, the bulletin
on the radio, the thread on the local forum — and how far each of those
travels, and what it does to the people it reaches.

- :mod:`gaworld.media.schema` — ``Outlet`` (a standing medium) and
  ``Message`` (one published item).
- :mod:`gaworld.media.outlets` — the packaged outlets and their config.
- :mod:`gaworld.media.reach` — who sees a message, and what it does to them.
- :mod:`gaworld.media.digest` — the day's city events, turned into each
  outlet's daily broadcast.
- :mod:`gaworld.media.plugin` — the plugin that publishes, delivers and
  measures.

Design: ``docs/design/PUBLIC_MEDIA_DESIGN.md``.
"""

from __future__ import annotations

__all__ = ["digest", "outlets", "reach", "schema"]
