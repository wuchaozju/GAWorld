"""Check that every relative link in the docs tree still resolves.

Run from the repo root:

    python scripts/check_doc_links.py          # report and exit 1 on breakage
    python scripts/check_doc_links.py --quiet  # only the summary

What counts as a link:

* Markdown inline links ``[text](target)`` and reference definitions.
* HTML ``href`` / ``src`` attributes (inline ``<script>`` and ``<style>``
  bodies are stripped first, so minified JavaScript is not mistaken for
  markup).

What does *not* count:

* Absolute URLs, ``mailto:``, ``tel:``, ``data:`` and bare anchors.
* Site-root paths such as ``/site/console/console.css``. These are URLs
  served by the dashboard, not files on disk; they are only reported when
  the same path also exists relative to the repo root.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCAN_DIRS = ("docs", "textbook", "site", "scripts", "tests", "deployment")
SKIP_DIRS = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
    "__pycache__",
    "output",
    "output_archive_202606",
    "outputs",
    "backup",
    ".claude",
    ".playwright-cli",
    ".superpowers",
    "vendor",
    "dist",
}
SKIP_SUFFIX = {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".pptx", ".docx", ".zip", ".epub", ".whl"}

MD_LINK = re.compile(r"\]\(([^)\s]+)")
MD_REFDEF = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*(\S+)\s*$", re.MULTILINE)
HTML_ATTR = re.compile(r"(?:href|src)\s*=\s*[\"']([^\"']+)[\"']")
SCRIPT_BLOCK = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
CODE_FENCE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)
SKIP_PREFIXES = ("http://", "https://", "mailto:", "tel:", "data:", "#", "//", "javascript:")

# Known-benign: a placeholder in a template document, not a real link.
ALLOW = {
    ("docs/handbook/tools/CHAPTER_BRIEF.md", "../images/文件名.png"),
}


def iter_files() -> list[Path]:
    out: list[Path] = []
    for top in SCAN_DIRS:
        base = ROOT / top
        if not base.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for name in filenames:
                p = Path(dirpath) / name
                if p.suffix.lower() in {".md", ".html"}:
                    out.append(p)
    return out


def targets_of(path: Path) -> list[str]:
    if "_templates" in path.parts:
        return []  # Jinja templates, not real documents
    text = path.read_text(encoding="utf-8", errors="surrogateescape")
    if path.suffix == ".html":
        text = SCRIPT_BLOCK.sub("", text)
        return HTML_ATTR.findall(text)
    text = CODE_FENCE.sub("", text)
    return MD_LINK.findall(text) + MD_REFDEF.findall(text)


def resolves(path: Path, target: str) -> bool:
    base = target.split("#", 1)[0].split("?", 1)[0]
    if not base:
        return True
    if base.startswith("/"):
        # Site-root URL served by the dashboard, not a file on disk.
        return True
    return (path.parent / base).exists() or (ROOT / base).exists()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--quiet", action="store_true", help="only print the summary")
    args = ap.parse_args()

    broken: list[tuple[str, str]] = []
    files = iter_files()
    for path in files:
        seen: set[str] = set()
        rel_source = str(path.relative_to(ROOT))
        for target in targets_of(path):
            target = target.strip()
            if not target or target.startswith(SKIP_PREFIXES) or target in seen:
                continue
            seen.add(target)
            if (rel_source, target) in ALLOW:
                continue
            if not resolves(path, target):
                broken.append((target, rel_source))

    if not args.quiet:
        for target, source in broken:
            print(f"BROKEN  {source}  ->  {target}")

    print(f"checked {len(files)} files, {len(broken)} broken link(s)")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
