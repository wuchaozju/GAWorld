#!/usr/bin/env python3
"""Audit prose for AI flavour and readability, in docs and in the site's UI copy.

Run it from the repo root::

    python scripts/readability_audit.py                 # ranked table, all targets
    python scripts/readability_audit.py --top 25        # only the worst offenders
    python scripts/readability_audit.py docs/guides/TUTORIAL.md   # one file, with detail
    python scripts/readability_audit.py --format json   # machine-readable

Why this exists: a Chinese technical document can be perfectly correct and
still be unreadable — every paragraph the same length, every transition
"值得注意的是", every bullet a fragment of marketing copy. That failure mode
is invisible to the linter and to a spell check, so it needs its own measure.

What is scored
--------------
``flavour``  AI-ish markers, weighted. Chinese connectives that announce
             that something is about to be said ("值得注意的是"), marketing
             vocabulary ("赋能", "一站式", "comprehensive"), and the two
             structural habits that read as machine-written: em-dash parentheticals
             and parallel three-part lists.
``readability``  Sentence length distribution, over-long paragraphs, passive
             "被" constructions, and bullet-list density (a document that is
             almost all bullets reads like a slide deck, not an explanation).

Only prose counts. Code fences, inline code, HTML tags, URLs, tables' pipe
rows and locale keys are stripped before scoring, so a config example full of
dashes cannot inflate the em-dash count.

Exit code is 0 unless ``--fail-on`` is given and a file scores above it.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

TEXT_SUFFIXES = {".md", ".markdown"}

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
}

#: Directories whose Markdown is user-facing prose.
DOC_ROOTS = ("docs", "site/documentation", "textbook")

#: The document that lists the markers itself scores high on them; it is
#: about the catalogue, not an example of it.
SELF_REFERENTIAL = {"docs/dev/PROSE_QUALITY.md"}

#: Site files whose visible text is authored copy (not generated assets).
SITE_TEXT_GLOBS = (
    "site/*.html",
    "site/*/*.html",
    "site/*/locales/*.json",
    "site/*.js",
    "site/*/*.js",
)

#: A run of Chinese text in a JavaScript source: the interface copy that the
#: dashboard writes into the page, plus the comments that explain it.
JS_LITERAL = re.compile(r"[\u4e00-\u9fff][\u4e00-\u9fff0-9A-Za-z，。、；：！？“”‘’（）《》「」【】…—·%\-/ ]*")

# --------------------------------------------------------------------------
# AI-flavour markers
# --------------------------------------------------------------------------
# Each entry is (marker, weight, note). Matching is case-insensitive for
# latin markers and literal for CJK ones.

ZH_MARKERS: tuple[tuple[str, float, str], ...] = (
    ("值得注意的是", 2.0, "announces the next sentence"),
    ("需要注意的是", 2.0, "announces the next sentence"),
    ("需要注意的是，", 1.0, "announces the next sentence"),
    ("不难发现", 2.5, "announces the next sentence"),
    ("我们可以看到", 3.0, "tells the reader what they can see"),
    ("你会发现", 3.0, "tells the reader what they will see"),
    ("让我们", 2.0, "chatty transition"),
    ("让我们一起", 2.5, "chatty transition"),
    ("接下来，让我们", 2.5, "chatty transition"),
    ("简单来说", 2.0, "filler transition"),
    ("简单地说", 2.0, "filler transition"),
    ("总而言之", 3.0, "stock conclusion"),
    ("综上所述", 3.0, "stock conclusion"),
    ("总而言之，", 1.0, "stock conclusion"),
    ("综上所述，", 1.0, "stock conclusion"),
    ("在某种程度上", 3.0, "vague hedge"),
    ("某种意义上", 2.5, "vague hedge"),
    ("旨在", 2.0, "mission-statement verb"),
    ("致力于", 2.0, "mission-statement verb"),
    ("赋能", 3.0, "marketing vocabulary"),
    ("闭环", 3.0, "marketing vocabulary"),
    ("抓手", 3.0, "marketing vocabulary"),
    ("一站式", 3.0, "marketing vocabulary"),
    ("全方位", 2.5, "marketing vocabulary"),
    ("多维度", 2.5, "marketing vocabulary"),
    ("保驾护航", 3.0, "marketing vocabulary"),
    ("深度赋能", 3.0, "marketing vocabulary"),
    ("重塑", 2.5, "marketing vocabulary"),
    ("助力", 2.0, "marketing vocabulary"),
    ("智能化", 2.0, "marketing vocabulary"),
    ("生态位", 2.5, "marketing vocabulary"),
    ("毫不夸张", 3.0, "sales register"),
    ("极大地", 2.0, "unearned intensifier"),
    ("有效地提升", 2.0, "unearned intensifier"),
    ("不仅仅是", 2.0, "not-only opener"),
    ("不只是", 1.5, "not-only opener"),
    ("如下图所示", 2.0, "figure reference"),
    ("如下所示", 2.0, "figure reference"),
    ("欢迎使用", 1.5, "marketing register"),
    ("尽享", 2.5, "marketing register"),
    ("干货", 2.5, "marketing register"),
    ("保姆级", 3.0, "marketing register"),
    ("神器", 2.5, "marketing register"),
    ("轻松驾驭", 3.0, "marketing register"),
    ("为你保驾", 2.5, "marketing register"),
    ("真正意义上", 2.0, "filler intensifier"),
    ("在当今", 1.5, "cliché opener"),
    ("值得一提", 2.0, "announces the next sentence"),
)

EN_MARKERS: tuple[tuple[str, float, str], ...] = (
    ("it's worth noting", 2.5, "announces the next sentence"),
    ("it is worth noting", 2.5, "announces the next sentence"),
    ("worth noting that", 2.0, "announces the next sentence"),
    ("needless to say", 2.0, "stock transition"),
    ("needless to say,", 2.0, "stock transition"),
    ("delve", 3.0, "stock vocabulary"),
    ("delves", 3.0, "stock vocabulary"),
    ("leverage", 2.0, "stock vocabulary"),
    ("leveraging", 2.0, "stock vocabulary"),
    ("harness the power", 3.0, "marketing vocabulary"),
    ("unleash", 2.5, "marketing vocabulary"),
    ("supercharge", 3.0, "marketing vocabulary"),
    ("game-changer", 3.0, "marketing vocabulary"),
    ("game changer", 3.0, "marketing vocabulary"),
    ("seamlessly", 2.5, "stock vocabulary"),
    ("seamless", 1.5, "stock vocabulary"),
    ("cutting-edge", 3.0, "stock vocabulary"),
    ("state-of-the-art", 2.5, "stock vocabulary"),
    ("robust", 1.5, "stock vocabulary"),
    ("comprehensive", 1.5, "stock vocabulary"),
    ("cutting edge", 2.5, "stock vocabulary"),
    ("in today's fast-paced", 3.0, "cliché opener"),
    ("in today's", 1.5, "cliché opener"),
    ("let's dive", 2.5, "chatty transition"),
    ("let's explore", 2.0, "chatty transition"),
    ("here's how", 1.5, "chatty transition"),
    ("here's what", 1.5, "chatty transition"),
    ("let's take a look", 2.0, "chatty transition"),
    ("navigating the", 2.5, "stock vocabulary"),
    ("landscape of", 2.5, "stock vocabulary"),
    ("tapestry", 3.0, "stock vocabulary"),
    ("testament to", 2.5, "stock vocabulary"),
    ("underscores", 2.0, "stock vocabulary"),
    ("pivotal", 2.0, "stock vocabulary"),
    ("realm of", 2.5, "stock vocabulary"),
    ("in essence", 2.0, "filler transition"),
    ("simply put", 1.5, "filler transition"),
    ("at the end of the day", 2.5, "filler transition"),
    ("moreover,", 2.0, "transitional crutch"),
    ("furthermore,", 2.0, "transitional crutch"),
    ("additionally,", 1.5, "transitional crutch"),
    ("in conclusion", 2.0, "stock conclusion"),
    ("empower", 2.5, "marketing vocabulary"),
    ("empowers", 2.5, "marketing vocabulary"),
    ("elevate", 2.0, "marketing vocabulary"),
    ("streamline", 2.0, "marketing vocabulary"),
    ("unlock the", 2.5, "marketing vocabulary"),
    ("whether you're", 2.0, "stock opener"),
    ("not only", 1.5, "not-only opener"),
)

#: Structural habits that read as machine-written regardless of vocabulary.
STRUCTURE_PATTERNS: tuple[tuple[str, float, str], ...] = (
    (r"——", 0.35, "em-dash parenthetical"),
    (r"——[^—]{0,40}——", 0.6, "double em-dash aside"),
    (r"不仅[^。；\n]{0,30}[，,][^。；\n]{0,30}而且", 1.5, "not-only-but-also"),
    (r"既[^。；\n]{0,25}又[^。；\n]{0,25}还", 1.5, "three-part parallel"),
    (r"首先[^。\n]{0,80}[，,][^。\n]{0,80}其次", 1.2, "first-second enumeration"),
    (r"从[^。\n]{0,20}到[^。\n]{0,20}[，,]再到", 1.2, "from-to-and-to list"),
    # Four or more items in one clause is the piling habit; two or three is
    # ordinary Chinese enumeration. A technical list of features is not a
    # defect, so this stays a hint.
    (r"[^。；\n]{0,24}(?:[^。；\n、]{1,14}、){3,}[^。；\n、]{1,14}", 0.4, "piling enumeration"),
    # The same verb repeated across items is the rhetorical kind of piling:
    # "承认局限、承认偏置、承认责任".
    (r"([\u4e00-\u9fff]{2,4})、\1", 1.5, "repeated-verb enumeration"),
    (r"在[^。\n]{1,12}的情况下", 1.0, "redundant 在…的情况下"),
    (r"通过[^。\n]{0,20}[，,][^。\n]{0,20}可以", 0.8, "through-verb-can pattern"),
    (r"!\s|！", 0.5, "exclamation mark"),
)

EMOJI_RE = re.compile("[\U0001f300-\U0001faff\U00002600-\U000027bf\U0001f1e6-\U0001f1ff✨⭐✅❌🔥🎯📌🚀]")


# --------------------------------------------------------------------------
# Extraction helpers
# --------------------------------------------------------------------------

FENCE_RE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)
FENCE_TILDE_RE = re.compile(r"^~~~.*?^~~~", re.MULTILINE | re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
HTML_BLOCK_RE = re.compile(r"<[^>]+>")
URL_RE = re.compile(r"https?://\S+")
LINK_TEXT_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
HEADING_RE = re.compile(r"^#{1,6}\s+.*$", re.MULTILINE)
MD_BOLD_RE = re.compile(r"\*\*[^*]+\*\*")
TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$", re.MULTILINE)
LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+", re.MULTILINE)
CJK_RE = re.compile(r"[一-鿿]")
LATIN_SENTENCE_RE = re.compile(r"[.!?](?:\s|$)")
CJK_SENTENCE_RE = re.compile(r"[。！？；]")
PASSIVE_RE = re.compile(r"被[^，。；\n]{1,12}")


def strip_noise(text: str) -> str:
    """Remove code, markup, tables and link targets, keeping prose."""
    text = FENCE_RE.sub(" ", text)
    text = FENCE_TILDE_RE.sub(" ", text)
    text = INLINE_CODE_RE.sub(" ", text)
    text = HTML_BLOCK_RE.sub(" ", text)
    text = URL_RE.sub(" ", text)
    text = LINK_TEXT_RE.sub(r"\1", text)
    text = TABLE_ROW_RE.sub(" ", text)
    text = HEADING_RE.sub(" ", text)
    return text


def prose_lines(text: str) -> list[str]:
    """Non-empty prose lines with blockquote/list markers removed."""
    out: list[str] = []
    for raw in strip_noise(text).splitlines():
        line = raw.strip()
        line = re.sub(r"^[>\-\*+\s]+", "", line)
        line = re.sub(r"^\d+[.)]\s*", "", line)
        if line:
            out.append(line)
    return out


#: A sentence ends at CJK full stops, or at a latin full stop followed by a
#: space and a capital. Both are needed: an English document scored with the
#: CJK rule alone collapses into one enormous "sentence".
SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？；!?])|(?<=\.)\s+(?=[A-Z0-9\"'(\[])")


def sentences(lines: list[str]) -> list[str]:
    out: list[str] = []
    for line in lines:
        if not line:
            continue
        for chunk in SENTENCE_SPLIT_RE.split(line):
            chunk = chunk.strip()
            if len(chunk.strip(" .。！？!?;；")) > 1:
                out.append(chunk)
    return out


def _length_of(s: str) -> int:
    """Length in characters, counting CJK as one and latin words as one each."""
    cjk = len(CJK_RE.findall(s))
    latin_words = len(re.findall(r"[A-Za-z][A-Za-z'-]*", s))
    return cjk + latin_words


def count_fragment_paragraphs(raw: str) -> tuple[int, int]:
    """Count single-sentence paragraphs, and paragraphs in total.

    In Markdown, consecutive lines are one paragraph, so a "one sentence per
    line" style is not choppy when rendered. What *is* choppy is a document
    where most paragraphs stand alone between blank lines and carry one
    short sentence — the reader gets a full stop every few words. A single
    such paragraph is a lead-in; most of them is a choppy style.

    Returns (single_sentence_paragraphs, total_paragraphs).
    """
    runs = 0
    total = 0
    in_fence = False
    block: list[str] = []

    def flush() -> None:
        nonlocal runs, total
        if not block:
            return
        total += 1
        if len(block) == 1:
            line = block[0].strip()
            if len(line) <= 30 and line[-1] in "。！？":
                runs += 1
        block.clear()

    for raw_line in raw.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("```"):
            flush()
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if not stripped:
            flush()
            continue
        if stripped.startswith(("|", ">", "#", "-", "*", "+")) or re.match(r"^\d+[.)]\s", stripped):
            flush()
            continue
        block.append(stripped)
    flush()
    return runs, total


@dataclass
class FileScore:
    path: str
    flavour: float = 0.0
    readability: float = 0.0
    markers: list[tuple[str, int, float]] = field(default_factory=list)
    stats: dict[str, float] = field(default_factory=dict)

    @property
    def total(self) -> float:
        return round(self.flavour + self.readability, 2)

    @property
    def per_kb(self) -> float:
        kb = max(self.stats.get("bytes", 1) / 1024.0, 1.0)
        return round(self.total / kb, 2)


def score_text(text: str, path: str, fragment_check: bool = True) -> FileScore:
    raw = text
    text = strip_noise(text)
    lines = prose_lines(raw)
    score = FileScore(path=path)
    score.stats["bytes"] = len(raw.encode("utf-8"))

    hits: dict[str, list[int]] = {}
    weight_total = 0.0
    if fragment_check:
        fragment_runs, fragment_total = count_fragment_paragraphs(raw)
    else:
        fragment_runs, fragment_total = 0, 0
    for marker, weight, note in ZH_MARKERS:
        n = raw.count(marker)
        if n:
            hits[f"{marker} — {note}"] = [n, weight]
            weight_total += n * weight
    for marker, weight, note in EN_MARKERS:
        n = len(re.findall(re.escape(marker), raw, re.IGNORECASE))
        if n:
            hits[f"{marker} — {note}"] = [n, weight]
            weight_total += n * weight
    for pattern, weight, note in STRUCTURE_PATTERNS:
        n = len(re.findall(pattern, text, re.MULTILINE))
        if n:
            hits[f"<{note}>"] = [n, weight]
            weight_total += n * weight

    emoji_n = len(EMOJI_RE.findall(text))
    if emoji_n:
        hits["emoji"] = [emoji_n, 0.4]
        weight_total += emoji_n * 0.4

    # Bold density: bold is a legitimate label marker in tables and headings,
    # but in running prose it is a tic. Measure it against prose paragraphs.
    prose_para = [ln for ln in lines if not ln.startswith(("-", "*", "+"))]
    bold_n = len(MD_BOLD_RE.findall("\n".join(prose_para)))
    para_n = max(len(prose_para), 1)
    bold_ratio = bold_n / para_n
    if bold_ratio > 0.5:
        hits["bold density"] = [bold_n, 3.0]
        weight_total += 3.0
    elif bold_ratio > 0.25:
        hits["bold density"] = [bold_n, 1.5]
        weight_total += 1.5

    # Only a high share of one-sentence paragraphs is a defect; a few of them
    # are lead-ins, and a CLI reference is one short paragraph per command.
    if fragment_total >= 8 and fragment_runs / fragment_total > 0.35:
        hits["fragment paragraphs"] = [fragment_runs, 1.5]
        weight_total += 1.5

    score.flavour = round(weight_total, 2)
    score.markers = sorted(
        ((k, v[0], v[1]) for k, v in hits.items()),
        key=lambda item: -item[1] * item[2],
    )

    # ---- readability -----------------------------------------------------
    # List items are fragments, not sentences: mixing them into the average
    # makes a bulleted document look as smooth as a written one.
    bullet_lines = [ln for ln in lines if ln.startswith(("-", "*", "+"))]
    body_lines = [ln for ln in lines if not ln.startswith(("-", "*", "+"))]
    sents = sentences(body_lines)
    lens = [_length_of(s) for s in sents] or [0]
    avg_len = sum(lens) / len(lens)
    # A Chinese sentence of 45 characters is ordinary academic register; the
    # same length in English would be twenty-five words. The threshold
    # follows the language of the sentence.
    long_ratio = sum(
        1 for text, n in zip(sents, lens, strict=False) if n > (60 if CJK_RE.search(text) else 45)
    ) / len(lens)
    para_lens = [_length_of(ln) for ln in body_lines]
    overlong_para = sum(1 for n in para_lens if n > 160) / max(len(para_lens), 1)
    passive_n = len(PASSIVE_RE.findall(text))
    passive_ratio = passive_n / max(len(sents), 1)
    bullet_lines = len(LIST_RE.findall(raw))
    bullet_ratio = bullet_lines / max(len(lines), 1)

    read = 0.0
    if avg_len > 34:
        read += (avg_len - 34) * 0.45
    if long_ratio > 0.15:
        read += (long_ratio - 0.15) * 25
    if overlong_para > 0.05:
        read += (overlong_para - 0.05) * 30
    if passive_ratio > 0.12:
        read += (passive_ratio - 0.12) * 30
    # A list-heavy document is only a problem when the lists crowd out the
    # prose almost entirely: a technical spec that is mostly tables and
    # bullets is written the way it should be.
    if bullet_ratio > 1.5:
        read += (bullet_ratio - 1.5) * 12

    score.readability = round(read, 2)
    score.stats.update(
        {
            "sentences": len(sents),
            "avg_sentence_chars": round(avg_len, 1),
            "long_sentence_ratio": round(long_ratio, 3),
            "overlong_paragraph_ratio": round(overlong_para, 3),
            "passive_per_sentence": round(passive_ratio, 3),
            "bullet_ratio": round(bullet_ratio, 3),
            "markers": len(hits),
        }
    )
    return score


# --------------------------------------------------------------------------
# File collection
# --------------------------------------------------------------------------


def iter_doc_files() -> list[Path]:
    seen: set[Path] = set()
    out: list[Path] = []
    for root_name in DOC_ROOTS:
        root = ROOT / root_name
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if path.suffix.lower() not in TEXT_SUFFIXES:
                continue
            rel = path.relative_to(ROOT)
            if str(rel) in SELF_REFERENTIAL:
                continue
            rel_parts = set(rel.parts)
            if rel_parts & SKIP_DIRS:
                continue
            if path in seen:
                continue
            seen.add(path)
            out.append(path)
    return out


def iter_site_files() -> list[Path]:
    out: list[Path] = []
    for pattern in SITE_TEXT_GLOBS:
        for path in sorted(ROOT.glob(pattern)):
            if path.is_file() and path.suffix.lower() in {".html", ".json"}:
                out.append(path)
    return out


def html_text(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    raw = re.sub(r"<script\b[^>]*>.*?</script>", " ", raw, flags=re.IGNORECASE | re.DOTALL)
    raw = re.sub(r"<style\b[^>]*>.*?</style>", " ", raw, flags=re.IGNORECASE | re.DOTALL)
    raw = re.sub(r"<!--.*?-->", " ", raw, flags=re.DOTALL)
    raw = re.sub(r"<(h[1-6]|p|li|td|th|button|a|span|div|section|label|summary|option)\b[^>]*>", "\n", raw)
    raw = re.sub(r"</(h[1-6]|p|li|td|th|button|a|span|div|section|label|summary|option)>", "\n", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    raw = raw.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return raw


def js_text(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    return "\n".join(match.group() for match in JS_LITERAL.finditer(raw))


def json_text(path: Path) -> str:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return ""
    parts: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, str):
            parts.append(node)
        elif isinstance(node, dict):
            for key, val in node.items():
                if not key.startswith("_"):
                    walk(val)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    return "\n".join(parts)


def collect(paths: list[Path]) -> list[FileScore]:
    scores: list[FileScore] = []
    for path in paths:
        try:
            if path.suffix.lower() == ".html":
                text = html_text(path)
            elif path.suffix.lower() == ".json":
                text = json_text(path)
            elif path.suffix.lower() == ".js":
                text = js_text(path)
            else:
                text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if not text.strip():
            continue
        # The fragment check reads lines of prose; a locale file or a page of
        # markup has one short string per line, which is not a fragment
        # paragraph.
        scores.append(
            score_text(
                text,
                str(path.relative_to(ROOT)),
                fragment_check=path.suffix.lower() in {".md", ".markdown"},
            )
        )
    return scores


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------


def print_table(scores: list[FileScore], top: int) -> None:
    if not scores:
        print("nothing scanned")
        return
    header = f"{'file':<58} {'flav':>7} {'read':>7} {'total':>7} {'sents':>6} {'avglen':>7}"
    print(header)
    print("-" * len(header))
    for score in scores[:top]:
        print(
            f"{score.path:<58} {score.flavour:>7.1f} {score.readability:>7.1f} "
            f"{score.total:>7.1f} {int(score.stats.get('sentences', 0)):>6} "
            f"{score.stats.get('avg_sentence_chars', 0):>7.1f}"
        )


def print_detail(score: FileScore) -> None:
    print(f"== {score.path}")
    print(
        f"   flavour {score.flavour}  readability {score.readability}  total {score.total}  "
        f"({score.stats.get('sentences', 0)} sentences, avg {score.stats.get('avg_sentence_chars', 0)} chars)"
    )
    if score.markers:
        print("   markers:")
        for name, count, weight in score.markers:
            print(f"     {count:>4}x  {name:<52} (w={weight})")
    else:
        print("   markers: none")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*", help="specific files to score")
    ap.add_argument("--top", type=int, default=30, help="how many rows in the table")
    ap.add_argument("--format", choices=("table", "json"), default="table")
    ap.add_argument("--fail-on", type=float, default=None, help="exit 1 if a file scores above this")
    ap.add_argument("--min-total", type=float, default=0.0, help="skip files scoring below this")
    args = ap.parse_args()

    if args.paths:
        targets = []
        for raw in args.paths:
            path = Path(raw) if Path(raw).is_absolute() else ROOT / raw
            if path.is_dir():
                targets.extend(sorted(path.rglob("*.md")))
                targets.extend(sorted(path.rglob("*.json")))
                targets.extend(sorted(path.rglob("*.html")))
                targets.extend(sorted(path.rglob("*.js")))
            else:
                targets.append(path)
    else:
        targets = iter_doc_files() + iter_site_files()

    scores = [s for s in collect(targets) if s.total >= args.min_total]
    scores.sort(key=lambda s: -s.total)

    if args.format == "json":
        payload = [
            {
                "path": s.path,
                "total": s.total,
                "flavour": s.flavour,
                "readability": s.readability,
                "stats": s.stats,
                "markers": [{"name": n, "count": c, "weight": w} for n, c, w in s.markers],
            }
            for s in scores
        ]
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif args.paths and len(args.paths) <= 5:
        for score in scores:
            print_detail(score)
    else:
        print_table(scores, args.top)

    if args.fail_on is not None:
        offenders = [s for s in scores if s.total > args.fail_on]
        if offenders:
            print(f"\n{len(offenders)} file(s) above {args.fail_on}:", file=sys.stderr)
            for s in offenders[:20]:
                print(f"  {s.total:>7.1f}  {s.path}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
