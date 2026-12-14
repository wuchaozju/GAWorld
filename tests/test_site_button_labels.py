"""Keep literal translation keys used by site actions covered in both locales."""

import json
import re
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "site"
# Include JS templates and nested label spans as well as static controls.
CONTROL = re.compile(
    r"""<(?P<tag>button|summary)\b[^>]*>.*?</(?P=tag)>|"""
    r"""<a\b(?=[^>]*\bclass=["'][^"']*\bbutton\b)[^>]*>.*?</a>""",
    re.IGNORECASE | re.DOTALL,
)
LABEL = re.compile(r"""\bdata-i18n(?:-aria|-title)?=["']([\w.-]+)["']""")
CALL = re.compile(r"""\b(?:__f?|t)\(\s*["']([\w-]+\.[\w.-]+)["']\s*[,)]""")
BUSY = re.compile(r"""^[^*/\n]*?\b(?:set|with)ButtonBusy\([^,\n]+,\s*["']([\w.-]+)["']""", re.MULTILINE)


def test_site_button_translations():
    sources = {}
    for path in SITE.rglob("*"):
        if path.suffix not in {".html", ".js"} or path.name.endswith(".test.js"):
            continue
        if {"output", "vendor"} & set(path.relative_to(SITE).parts):
            continue
        source = path.read_text(encoding="utf-8")
        keys = BUSY.findall(source)
        for match in CONTROL.finditer(source):
            keys.extend(LABEL.findall(match[0]))
            keys.extend(CALL.findall(match[0]))
        for key in keys:
            sources.setdefault(key, path.relative_to(SITE))
    for locale in ("zh-CN", "en"):
        strings = json.loads((SITE / "dashboard/locales" / f"{locale}.json").read_text(encoding="utf-8"))
        missing = {key: str(path) for key, path in sources.items() if strings.get(key, key) == key}
        assert not missing, f"{locale} button translations: {missing}"


def test_replay_toggle_has_an_accessible_name_in_each_map():
    for path in ("citymap/index.html", "citymap/viewer.html", "terminal/citymap.html"):
        markup = (SITE / path).read_text(encoding="utf-8")
        toggle = re.search(r'<button\b[^>]*id="btn-play"[^>]*>', markup)
        assert toggle and 'aria-label="播放或暂停回放"' in toggle[0], path
