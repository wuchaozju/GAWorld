#!/usr/bin/env python3
"""Remove machine-written habits from prose, without touching meaning.

Run it from the repo root::

    python scripts/deai_text.py                     # rewrite docs/, textbook/, site/ copy
    python scripts/deai_text.py --check             # exit 1 if anything would change
    python scripts/deai_text.py --dry-run          # show the diff, write nothing
    python scripts/deai_text.py path/to/file.md     # one file

What it does
------------
Only the habits that are wrong in *every* context are handled here; anything
that needs judgement is left for a human (the audit script reports those).

* ``——``  A Chinese em-dash aside becomes a parenthetical, or a full stop when
  it is carrying a whole clause. A dash used as a sentence break is not the
  same as a dash used as an aside, so the two cases are separated by the
  length and punctuation of what follows.
* ``在 X 的情况下``  becomes ``X 时``.
* ``值得注意的是`` / ``需要注意的是``  become ``注意：`` — or disappear when
  the sentence that follows needs no signpost.
* ``简单来说`` / ``总而言之`` / ``综上所述``  disappear.
* ``不仅仅是``  becomes ``不只是``.
* Emoji  disappear from interface strings. The four status icons in the docs
  legend (✅ 🚧 📋 🗄) are kept: they carry meaning there.

What it never does
------------------
It does not touch code fences, inline code, HTML, link targets, front matter,
tables, or any file under an archive directory. It does not reorder sentences,
rename technical terms, or "improve" a technical statement. A reader must not
be able to tell that a tool ran, apart from the punctuation being calmer.

Every rule is idempotent: running the tool twice changes nothing the second
time. ``tests/test_deai_text.py`` checks that, and checks that the protected
regions survive.
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: Roots the tool walks when no file is named.
TARGET_ROOTS = ("docs", "textbook", "site")

#: Paths whose contents are generated and must not be hand-edited: the Sphinx
#: output under site/home/docs, the vendored libraries, and the textbook's
#: merged/compiled artefacts (the merge script rebuilds them from the chapters).
SKIP_PREFIXES = (
    "site/home/docs",
    "site/vendor",
    "site/documentation/_static",
    "site/documentation/_templates",
    "textbook/textbook-complete",
)

SKIP_DIRS = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "node_modules",
    "output",
    "outputs",
    "backup",
    "vendor",
    "dist",
    "archive",
    "results",
    "_static",
}

#: The docs legend uses these four icons as status markers; they carry meaning.
KEEP_EMOJI = set("✅🚧📋🗄")

EMOJI_RE = re.compile("[\U0001f300-\U0001faff\U00002600-\U000027bf\U0001f1e6-\U0001f1ff✨⭐✅❌🔥🎯📌🚀]")

FENCE_RE = re.compile(r"^(```|~~~).*?^\1", re.MULTILINE | re.DOTALL)
FRONT_MATTER_RE = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)


# --------------------------------------------------------------------------
# Region splitting: we only ever rewrite prose regions of a file.
# --------------------------------------------------------------------------


class Region:
    """A span of a file that is safe to rewrite."""

    __slots__ = ("end", "start", "text")

    def __init__(self, start: int, end: int, text: str) -> None:
        self.start = start
        self.end = end
        self.text = text


def prose_regions(text: str, protect_inline_code: bool = True) -> list[Region]:
    """Return the spans of *text* that contain prose rather than code.

    Code fences, front matter, HTML comments and inline code are excluded.
    Markdown tables are kept: their cells are prose too, and the rules below
    are conservative enough for table cells.
    """
    protected: list[tuple[int, int]] = []
    for match in FRONT_MATTER_RE.finditer(text):
        protected.append((match.start(), match.end()))
    for match in FENCE_RE.finditer(text):
        protected.append((match.start(), match.end()))
    for match in HTML_COMMENT_RE.finditer(text):
        protected.append((match.start(), match.end()))

    # Inline code: protect each span separately. In JavaScript a backtick
    # pair is a template literal, not inline code, so the caller can turn
    # this off and let the rules work on the Chinese copy inside.
    if protect_inline_code:
        for match in re.finditer(r"`[^`\n]*`", text):
            protected.append((match.start(), match.end()))

    # Headings are prose, but their text is referenced from tables of
    # contents and from anchors in other documents, so they stay as they are.
    for match in re.finditer(r"^#{1,6}[ \t].*$\n?", text, re.MULTILINE):
        protected.append((match.start(), match.end()))

    # HTML: script and style bodies are code, not prose.
    for match in re.finditer(r"<(script|style)\b[^>]*>.*?</\1>", text, re.IGNORECASE | re.DOTALL):
        protected.append((match.start(), match.end()))
    for match in re.finditer(r"\sstyle\s*=\s*(\"[^\"]*\"|'[^']*')", text, re.IGNORECASE):
        protected.append((match.start(), match.end()))

    protected.sort()
    regions: list[Region] = []
    cursor = 0
    for start, end in protected:
        if start > cursor:
            regions.append(Region(cursor, start, text[cursor:start]))
        cursor = max(cursor, end)
    if cursor < len(text):
        regions.append(Region(cursor, len(text), text[cursor:]))
    return regions


# --------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------


LINE_END_DASH = re.compile(r"(?<=\S)——(?=\n)")
#: A line that starts a block rather than a sentence: a dash in front of it
#: is a structural break, not a sentence break.
BLOCK_START = re.compile(r"^\s*(?:#{1,6}\s|[-*+]\s|\d+[.)]\s|\||>|```|~~~)")


def fix_line_end_dash(text: str) -> str:
    """A dash at the end of a line introduces the next line.

    ``不给数字——`` followed by ``全部写成定性描述`` becomes ``不给数字：`` plus
    the same next line. A dash in front of a list or a heading is structural
    and stays where it is.
    """

    def one(match: re.Match[str]) -> str:
        tail_start = match.end()
        rest = text[tail_start:]
        lines = rest.split("\n")
        following = [line for line in lines[1:] if line.strip()]
        if not following:
            return "——"
        nxt = following[0]
        if BLOCK_START.match(nxt):
            return "——"
        if re.match(r"\s*(然后|接着|随后|之后|最后|再|所以|因此|但|而)", nxt):
            return "，"
        return "："

    return LINE_END_DASH.sub(one, text)


def fix_em_dash(text: str) -> str:
    """Turn ``——`` asides into parentheses, and dash-sentence-breaks into stops.

    ``这个功能——也就是批量导出——很好用`` -> ``这个功能（也就是批量导出）很好用``
    ``他走了——再也没有回来`` -> ``他走了，再也没有回来``
    ``结论——就是这样`` -> ``结论：就是这样``

    The four passes run in order and each one feeds the next: a dash at the
    end of a line, a pair of dashes around an aside, a dash inside a
    sentence, and a dash that was written with spaces around it.
    """
    # 1. A dash at the end of a line introduces the next line.
    current = fix_line_end_dash(text)

    # 2. A pair of dashes is an aside: the text between them becomes a
    #    parenthetical.
    paired = re.compile(r"(?<=\S)——(?P<mid>[^\n。！？!?]{1,60}?)——(?=\S)")

    def fix_paired(match: re.Match[str]) -> str:
        return "（" + match.group("mid").strip() + "）"

    previous = None
    while previous != current:
        previous = current
        current = paired.sub(fix_paired, current)

    # 3. A single dash carries the rest of the clause. How to punctuate it
    #    depends on what follows: a long tail continues the sentence, a short
    #    one explains the term before the colon.
    single = re.compile(r"(?<=\S)——(?=[^\n。！？!?])")

    def fix_single(current: str) -> str:
        def one(match: re.Match[str]) -> str:
            head = current[: match.start()]
            tail_start = match.end()
            boundary = re.search(r"[。！？!?\n]", current[tail_start:])
            tail_end = tail_start + boundary.start() if boundary else len(current)
            tail = current[tail_start:tail_end]
            if "\x01" in tail:
                # The dash sits at the edge of a protected span (an inline
                # code span, say): the sentence continues on the other side.
                return "，"
            if not tail:
                # The dash sits at the edge of a protected span (an inline
                # code span, say), so the tail is not visible from here.
                return "，"
            # A tail that opens with a continuation word is the same sentence
            # continuing, not an explanation of the term before it.
            if re.match(r"(然后|接着|随后|之后|最后|再|同时|并)", tail):
                return "，"
            # The head is read as the last clause before the dash.
            head_clause = re.split(r"[，,：:；;]", head)[-1].strip()
            if head_clause.endswith(("：", ":")):
                return "，"
            # A short head followed by an enumeration reads as "head: items".
            if "、" in tail and len(head_clause) <= 12:
                return "："
            if re.search(r"[，,；;]", tail) or len(tail) > 30:
                return "，"
            # A short tail after a short head reads as an explanation of the
            # term before it; anything longer is a continuation, not a gloss.
            if len(tail) <= 6 and len(head_clause) <= 10:
                return "："
            return "，"

        return single.sub(one, current)

    previous = None
    while previous != current:
        previous = current
        current = fix_single(current)

    # 4. A dash that follows a space is the same habit in a different
    #    costume: it shows up in code comments and in list items. The space
    #    goes with it.
    spaced = re.compile(r" —— ?(?=[^\n。！？!?])")

    def fix_spaced(current: str) -> str:
        def one(match: re.Match[str]) -> str:
            # A dash at the start of a line introduces a new point; it is a
            # bullet, not a break inside a sentence. The indentation the dash
            # sat in has to survive: it is what keeps the line inside its
            # list item.
            line_start = current.rfind("\n", 0, match.start()) + 1
            indent = current[line_start : match.start()]
            if not indent.strip():
                return " " if indent else ""
            tail_start = match.end()
            boundary = re.search(r"[。！？!?\n]", current[tail_start:])
            tail_end = tail_start + boundary.start() if boundary else len(current)
            tail = current[tail_start:tail_end]
            if not tail:
                return " ——"
            if re.match(r"(然后|接着|随后|之后|最后|再|同时|并)", tail):
                return "，"
            if len(tail) <= 6 and "、" not in tail:
                return "："
            return "，"

        return spaced.sub(one, current)

    previous = None
    while previous != current:
        previous = current
        current = fix_spaced(current)
    return current


def fix_redundant_case(text: str) -> str:
    """``在 X 的情况下`` -> ``X 时``."""
    text = re.sub(r"在([^，。；\n]{1,14})的情况下", r"在\1时", text)
    text = re.sub(r"在([^，。；\n]{1,14})的情况(?!下)", r"在\1时", text)
    return text


def fix_signposts(text: str) -> str:
    """Remove or downgrade signposts that announce what the next sentence does."""
    # A signpost before a colon or a list is doing real work: keep it as 注意.
    text = re.sub(r"(?:值得注意的是|需要注意的是|需要注意|请注意)[：:]\s*", "注意：", text)
    # Before an ordinary sentence the signpost is redundant.
    text = re.sub(r"(?:值得注意的是|需要注意的是|值得注意的是)[，,]\s*", "", text)
    text = re.sub(r"^#{0,6}\s*(?:值得注意的是|需要注意的是)[，,]\s*", "", text, flags=re.MULTILINE)
    for filler in ("简单来说，", "简单来说，", "简单地说，", "简而言之，", "总而言之，", "综上所述，"):
        text = text.replace(filler, "")
    # "不仅仅是 A，更是 B" -> "不只是 A，更是 B"
    text = text.replace("不仅仅是", "不只是")
    return text


def strip_emoji(text: str) -> str:
    """Drop decorative emoji, keep the four status icons.

    The surrounding space is tidied too, but only the space that belonged to
    the emoji: collapsing runs of spaces would destroy indentation.
    """
    out = list(text)
    index = 0
    while index < len(out):
        ch = out[index]
        if ch in KEEP_EMOJI or not EMOJI_RE.match(ch):
            index += 1
            continue
        # Remove the emoji, then one adjacent space if the emoji had one.
        after = index + 1
        before = index - 1
        if after < len(out) and out[after] in " \t" and (before < 0 or out[before] not in " \t"):
            # The emoji opened the string: take its space with it.
            del out[after]
        elif before >= 0 and out[before] in " \t":
            del out[before]
            index -= 1
        elif after < len(out) and out[after] in " \t":
            del out[after]
        del out[index]
    return "".join(out)


RULES = (
    ("em-dash", fix_em_dash),
    ("redundant 在…的情况下", fix_redundant_case),
    ("signpost", fix_signposts),
)


CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def clean_text(text: str, drop_emoji: bool = False, require_cjk: bool = False) -> tuple[str, dict[str, int]]:
    """Apply every rule to the prose regions of *text*.

    Returns the cleaned text and a count of how many times each rule fired.

    ``require_cjk`` restricts the rules to regions that actually contain
    Chinese. It is used for the dashboard's JavaScript, where the interface
    copy lives in string literals but the code around it must not be touched.
    """
    counts: dict[str, int] = {name: 0 for name, _ in RULES}
    if drop_emoji:
        counts["emoji"] = 0

    regions = prose_regions(text, protect_inline_code=not require_cjk)
    out: list[str] = []
    cursor = 0
    for region in regions:
        out.append(text[cursor : region.start])
        body = region.text
        if require_cjk and not CJK_RE.search(body):
            out.append(body)
            cursor = region.end
            continue
        # A region can begin right after an inline code span, with a dash as
        # its first character, or end right before one with a dash as its
        # last. The rules look at the characters on both sides, so a
        # sentinel stands in for the code span that is not in this region.
        prefix = ""
        suffix = ""
        if body.startswith("——") and region.start > 0 and text[region.start - 1] not in " \t\n":
            prefix = "\x00"
        if body.endswith("——") and region.end < len(text) and text[region.end] not in " \t\n":
            suffix = "\x01"
        for name, rule in RULES:
            new_body = rule(prefix + body + suffix)
            if new_body != prefix + body + suffix:
                counts[name] += 1
                body = (
                    new_body[len(prefix) : len(new_body) - len(suffix)] if suffix else new_body[len(prefix) :]
                )
        if drop_emoji:
            new_body = strip_emoji(body)
            if new_body != body:
                counts["emoji"] += 1
                body = new_body
        out.append(body)
        cursor = region.end
    out.append(text[cursor:])
    return "".join(out), counts


# --------------------------------------------------------------------------
# File walking
# --------------------------------------------------------------------------


def iter_targets(paths: list[str]) -> list[Path]:
    if paths:
        return [Path(p) if Path(p).is_absolute() else ROOT / p for p in paths]

    found: list[Path] = []
    for root_name in TARGET_ROOTS:
        root = ROOT / root_name
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix.lower() not in {".md", ".markdown", ".json", ".html", ".js"}:
                continue
            if path.name.endswith(".test.js"):
                continue
            rel = path.relative_to(ROOT)
            if set(rel.parts) & SKIP_DIRS:
                continue
            rel_text = rel.as_posix()
            if any(rel_text.startswith(prefix) for prefix in SKIP_PREFIXES):
                continue
            found.append(path)
    return found


def is_locale_file(path: Path) -> bool:
    return path.suffix.lower() == ".json" and path.parent.name == "locales"


def process(path: Path, drop_emoji: bool) -> tuple[str, dict[str, int]]:
    raw = path.read_text(encoding="utf-8")
    return clean_text(
        raw,
        drop_emoji=drop_emoji,
        require_cjk=path.suffix.lower() == ".js",
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*", help="files to process (default: the whole doc tree)")
    ap.add_argument("--check", action="store_true", help="do not write; exit 1 if a file would change")
    ap.add_argument("--dry-run", action="store_true", help="print a diff, write nothing")
    ap.add_argument("--quiet", action="store_true", help="only print the summary")
    ap.add_argument(
        "--emoji",
        action="store_true",
        help="also drop decorative emoji from dashboard locale strings (off by default)",
    )
    args = ap.parse_args()

    targets = iter_targets(args.paths)
    changed = 0
    rule_totals: dict[str, int] = {}

    for path in targets:
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        # Emoji carry meaning in most places (status marks, check marks), so
        # they are only removed when the caller asks for it, and never in HTML.
        drop_emoji = args.emoji and is_locale_file(path)
        new_text, counts = process(path, drop_emoji)
        if new_text == raw:
            continue
        changed += 1
        for key, value in counts.items():
            rule_totals[key] = rule_totals.get(key, 0) + value
        rel = path.relative_to(ROOT) if path.is_absolute() else path
        if args.dry_run:
            diff = difflib.unified_diff(
                raw.splitlines(keepends=True),
                new_text.splitlines(keepends=True),
                fromfile=str(rel),
                tofile=str(rel),
            )
            sys.stdout.writelines(diff)
        elif not args.check:
            path.write_text(new_text, encoding="utf-8")
            if not args.quiet:
                fired = ", ".join(f"{k}×{v}" for k, v in counts.items() if v)
                print(f"{rel}: {fired}")

    print(f"\n{changed} file(s) changed; rules fired: {rule_totals}")
    if args.check and changed:
        print("run `python scripts/deai_text.py` to apply", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
