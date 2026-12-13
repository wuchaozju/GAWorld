"""Appearance works across independent pages and console frames."""

import re
import subprocess
from pathlib import Path
from urllib.parse import urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[1]


def test_theme_behavior_node_suite():
    result = subprocess.run(
        ["node", "--test", str(ROOT / "site/theme.test.js")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_main_pages_apply_theme_before_styles_and_load_city_lab_last():
    pages = [ROOT / "site/index.html", ROOT / "site/console/index.html", ROOT / "site/simviz/index.html"]
    pages += list((ROOT / "site/dashboard").glob("*.html"))
    for page in pages:
        html = page.read_text(encoding="utf-8")
        # Redirect-only documents have no interface to theme.
        if '<meta http-equiv="refresh"' in html:
            continue
        head = html.split("</head>")[0]
        # The local interview viewer must resolve the same assets over file: and HTTP.
        base = "/" + page.relative_to(ROOT).as_posix()
        scripts = re.finditer(r'<script src="([^"]+)"></script>', head)
        theme = [s for s in scripts if urljoin(base, s[1]) == "/site/theme.js"]
        assert len(theme) == 1, page.name
        assert theme[0].start() < head.index('rel="stylesheet"'), page.name
        sheets = [urljoin(base, href) for href in re.findall(r'<link rel="stylesheet" href="([^"]+)"', head)]
        assert sheets[-1] == "/site/city-lab.css", page.name
        for sheet in sheets:
            assert sheet.startswith("/site/"), sheet
            assert (ROOT / urlsplit(sheet).path.lstrip("/")).is_file(), sheet
