"""Alias for :mod:`gaworld.llm.reply` — the canonical module.

This file used to own the bounded recovery of structured model replies. It
moved to ``gaworld/llm/reply.py`` because two packages outside
``gaworld/apps`` (``gaworld/forecast``) need it, and reading an object out of
a model reply is not an HTTP concern (see ``tests/test_architecture.py``).

The module object is replaced in ``sys.modules`` rather than re-exported member
by member, so both import paths are the same object and patching either one
works. New code should import from ``gaworld.llm.reply`` directly.
"""

from __future__ import annotations

import sys

from gaworld.llm import reply as _reply

sys.modules[__name__] = _reply
