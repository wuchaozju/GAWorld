"""Parsing structured output out of a model reply.

Moved out of ``gaworld/apps/games_api.py`` on 2026-11: reading a JSON object out
of a chatty answer is an LLM concern, and ``gaworld/research`` needs it without
dragging the dashboard in. The playground's games import it from here too.

``repair_inner_quotes`` / ``loads_tolerant`` joined later, from
``gaworld/sim/_schedule.py``. They fix the same class of failure — a reply that
is almost JSON — and ``gaworld/cognition`` and ``gaworld/events`` need them
without importing a sim private module.
"""

from __future__ import annotations

import json
from typing import Any

__all__ = ["first_json_object", "loads_tolerant", "repair_inner_quotes"]

#: Characters that can legally follow a JSON string's closing quote.
_JSON_STRING_DELIMITERS = ",]}:"


def repair_inner_quotes(blob: str) -> str:
    """Escape ASCII quotes that appear *inside* a JSON string value.

    The models write Chinese quoted speech with ASCII quotes --
    ``"同事提议一起下楼吃时以"来不及"为由拒绝"`` -- which closes the string
    early and makes the whole object unparseable. Measured on 848 real
    ``actions`` responses, this accounted for 36 of 354 parse failures (4.2%
    of all calls) with no truncation involved.

    In this grammar a string only ends when the next non-space character is one
    of ``, ] } :`` — so any other quote is content. That rule is what makes the
    repair safe rather than a guess, and it was checked rather than assumed:
    on the 494 responses that already parsed, the repaired text yields a
    byte-identical result, 494/494.
    """
    out: list[str] = []
    index = 0
    length = len(blob)
    in_string = False
    while index < length:
        char = blob[index]
        if not in_string:
            out.append(char)
            if char == '"':
                in_string = True
            index += 1
            continue
        if char == "\\" and index + 1 < length:
            out.append(blob[index : index + 2])
            index += 2
            continue
        if char == '"':
            probe = index + 1
            while probe < length and blob[probe] in " \t\r\n":
                probe += 1
            if probe < length and blob[probe] in _JSON_STRING_DELIMITERS:
                out.append(char)
                in_string = False
            else:
                out.append('\\"')
            index += 1
            continue
        out.append(char)
        index += 1
    return "".join(out)


def loads_tolerant(blob: str) -> Any:
    """``json.loads``, retried once on quote-repaired text. ``None`` on failure.

    Only ever reached on input ``json.loads`` has already rejected, so it
    cannot change the behaviour of any call that works today -- which is what
    makes it safe to put behind every parser rather than just the one whose
    failures were measured.
    """
    if not blob:
        return None
    try:
        return json.loads(blob)
    except (ValueError, TypeError):
        pass
    try:
        return json.loads(repair_inner_quotes(blob))
    except (ValueError, TypeError):
        return None


def first_json_object(text: Any) -> dict[str, Any]:
    """The first complete JSON object in a model reply, or ``{}``.

    A depth scan rather than a regex, because the two ways a reply goes wrong
    are both fatal to a ``{...}`` match: a stray closing brace (``{"a": 1}}``) and
    a sentence after the object. Greedy matching swallows the junk and fails;
    non-greedy stops at the first ``}`` and fails on any nested object. This
    walks the braces, honours strings, and returns the first balanced object
    that actually parses — a fenced ```json block included, since the fence
    contains no braces of its own.

    Shared by every playground game that asks for structured output.
    """
    if not isinstance(text, str):
        return {}
    start = text.find("{")
    while start >= 0:
        depth = 0
        in_string = False
        escaped = False
        for index in range(start, len(text)):
            char = text[index]
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    in_string = False
                continue
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    try:
                        payload = json.loads(text[start : index + 1])
                    except ValueError:
                        break
                    return payload if isinstance(payload, dict) else {}
        start = text.find("{", start + 1)
    return {}
