"""Keep instructions and result definitions consistent before and after translation."""

import json
import re
from html import unescape
from pathlib import Path

import pytest

from gaworld.settings import config_docs

SITE = Path(__file__).resolve().parents[1] / "site"
LOCALES = SITE / "dashboard" / "locales"


@pytest.mark.parametrize("language", ["zh-CN", "en"])
def test_console_pages_have_translations_for_text_and_hints(language):
    messages = json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))
    pattern = re.compile(r"""\bdata-i18n(?:-\w+)?\s*=\s*["']([\w.-]+)["']""")
    for folder in ("console", "dashboard", "terminal", "community", "simviz"):
        for page in (SITE / folder).glob("*.html"):
            keys = pattern.findall(page.read_text(encoding="utf-8"))
            assert not (missing := set(keys) - messages.keys()), (page.name, missing)


@pytest.mark.parametrize("language", ["zh-CN", "en"])
def test_roster_help_distinguishes_ids_from_counts(language):
    messages = json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))
    hint = messages["agent.ids_hint"]
    for mode in ("sim.by_id", "sim.first_n"):
        assert messages[mode] in hint
    assert "1,3,5" in hint
    # The raw configuration uses a list, even when selecting just one resident.
    help_for = config_docs.help_for if language == "zh-CN" else config_docs.help_en_for
    assert "[7]" in help_for("agent_ids")


@pytest.mark.parametrize("variant", ["dashboard", "terminal"])
@pytest.mark.parametrize(
    ("page", "key"),
    [
        ("external", "external.heading_services"),
        ("research", "policy.weight_hint"),
        ("survey", "survey.sub"),
        ("duel", "duel.sub"),
        ("referendum", "vote.shift_note"),
        ("referendum", "vote.strength_note"),
    ],
)
def test_offline_explanations_match_the_translated_page(variant, page, key):
    messages = json.loads((LOCALES / "zh-CN.json").read_text(encoding="utf-8"))
    source = (SITE / variant / f"{page}.html").read_text(encoding="utf-8")
    _, marker, rest = source.partition(f'data-i18n="{key}"')
    assert marker
    content = rest.partition(">")[2].partition("<")[0]
    assert unescape(content).strip() == messages[key]
