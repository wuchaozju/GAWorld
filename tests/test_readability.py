"""Tests for the prose tooling: the de-flavouring rules and the score ratchet.

The rules are deliberately conservative, so the tests pin down what they must
*not* touch as much as what they change: a code fence, an inline code span or
a front-matter block has to come through byte-identical, because a broken
command in a tutorial costs a reader more than a stray em-dash ever will.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


deai = _load("deai_text")
audit = _load("readability_audit")


# ---------------------------------------------------------------- deai rules


@pytest.mark.parametrize(
    ("before", "after"),
    [
        # A dash that carries a clause becomes a comma.
        ("他走了——再也没有回来。", "他走了，再也没有回来。"),
        # A dash that explains a short term becomes a colon.
        ("结论——就是这样", "结论：就是这样"),
        # A dash before an enumeration after a short head becomes a colon.
        ("选一批居民，扔进一场灾难——地震、疫情、洪水。", "选一批居民，扔进一场灾难：地震、疫情、洪水。"),
        # A pair of dashes is an aside.
        ("这个功能——也就是批量导出——很好用。", "这个功能（也就是批量导出）很好用。"),
    ],
)
def test_em_dash_is_repunctuated(before: str, after: str) -> None:
    assert deai.fix_em_dash(before) == after


def test_em_dash_leaves_ordinary_text_alone() -> None:
    text = "一个 dash 在英文里是 --，不在这里。"
    assert deai.fix_em_dash(text) == text


def test_redundant_case_is_shortened() -> None:
    assert deai.fix_redundant_case("在模型响应的情况下处理") == "在模型响应时处理"
    assert deai.fix_redundant_case("在资源紧张的情况下要降级") == "在资源紧张时要降级"
    # "在这种情况下" has no 的, so nothing to shorten.
    assert deai.fix_redundant_case("在这种情况下处理") == "在这种情况下处理"


def test_signposts_are_dropped_or_downgraded() -> None:
    assert deai.fix_signposts("值得注意的是，模型会失败。") == "模型会失败。"
    assert deai.fix_signposts("需要注意：模型会失败。") == "注意：模型会失败。"
    assert deai.fix_signposts("简单来说，答案是 3。") == "答案是 3。"


def test_code_fences_and_inline_code_are_protected() -> None:
    source = (
        "正文里有——一个破折号。\n\n```bash\necho —— 这里面也是破折号\n```\n\n还有 `inline —— code` 在行内。\n"
    )
    cleaned, counts = deai.clean_text(source)
    assert "```bash\necho —— 这里面也是破折号\n```" in cleaned
    assert "`inline —— code`" in cleaned
    assert "正文里有：一个破折号。" in cleaned
    assert counts["em-dash"] >= 1


def test_front_matter_is_protected() -> None:
    source = "---\ntitle: —— 测试\n---\n\n正文——句子。\n"
    cleaned, _ = deai.clean_text(source)
    assert "title: —— 测试" in cleaned
    assert "正文：句子。" in cleaned


def test_cleaning_is_idempotent() -> None:
    source = "值得注意的是，模型会失败——正如它本该的那样。\n"
    once, _ = deai.clean_text(source)
    twice, _ = deai.clean_text(once)
    assert once == twice


def test_emoji_are_only_removed_on_request() -> None:
    source = '"arena.generate": "🎲 随机出题"'
    kept, counts = deai.clean_text(source, drop_emoji=False)
    assert "🎲" in kept
    assert counts.get("emoji", 0) == 0

    stripped, counts = deai.clean_text(source, drop_emoji=True)
    assert "🎲" not in stripped
    assert '"arena.generate": "随机出题"' in stripped


def test_status_icons_survive_emoji_removal() -> None:
    source = "✅ 可用 ｜ 🚧 实现未落地 ｜ 📋 计划中 ｜ 🗄 归档"
    stripped, _ = deai.clean_text(source, drop_emoji=True)
    assert "✅" in stripped and "🚧" in stripped and "📋" in stripped and "🗄" in stripped


# --------------------------------------------------------------------- audit


def test_sentences_split_for_both_scripts() -> None:
    english = audit.sentences(["The model answers. It keeps the answer in memory."])
    assert len(english) == 2
    chinese = audit.sentences(["模型会回答。它把答案存进记忆。"])
    assert len(chinese) == 2


def test_markers_are_reported() -> None:
    score = audit.score_text("值得注意的是，这套系统赋能了研究。总而言之，它值得一试。", "x.md")
    names = {name for name, _count, _weight in score.markers}
    assert any("值得注意的是" in name for name in names)
    assert any("赋能" in name for name in names)
    assert score.flavour > 0


def test_clean_prose_scores_lower_than_flavoured_prose() -> None:
    plain = audit.score_text("模型把答案写进记忆。下一次调用会读到它。", "a.md")
    flavoured = audit.score_text(
        "总而言之，这套系统极大地赋能了研究者的想象力。值得注意的是，它还做到了无缝闭环。",
        "b.md",
    )
    assert flavoured.total > plain.total


def test_tables_and_code_do_not_inflate_the_score() -> None:
    clean = audit.score_text("| 列 | 说明 |\n| --- | --- |\n| a | b |\n", "t.md")
    assert clean.flavour == 0


# ------------------------------------------------------------------- ratchet


def test_ratchet_baseline_covers_the_current_tree() -> None:
    """The committed baseline must describe the tree as it is now."""
    baseline_path = SCRIPTS / "readability_baseline.json"
    if not baseline_path.exists():
        pytest.skip("baseline not generated yet")
    data = json.loads(baseline_path.read_text(encoding="utf-8"))
    scores = data.get("scores", {})
    assert scores, "baseline is empty"

    ratchet = _load("readability_ratchet")
    current = ratchet.current_scores()
    missing = sorted(set(current) - set(scores))
    assert not missing, f"files missing from the baseline: {missing[:5]}"


def test_ratchet_script_runs_clean() -> None:
    baseline_path = SCRIPTS / "readability_baseline.json"
    if not baseline_path.exists():
        pytest.skip("baseline not generated yet")
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "readability_ratchet.py")],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_repo_docs_keep_their_code_links_and_headings() -> None:
    """Over the real doc tree, the rules may only touch prose.

    A tutorial whose command block or link target changed is worse than one
    that reads a little flat, so this is checked on every document the tool
    is allowed to reach.
    """
    import re

    fences = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)
    headings = re.compile(r"^#{1,6}[ \t].*$", re.MULTILINE)
    links = re.compile(r"\]\(([^)\s]+)")
    inline = re.compile(r"`[^`\n]*`")

    checked = 0
    for path in deai.iter_targets([]):
        if path.suffix.lower() not in {".md", ".markdown"}:
            continue
        raw = path.read_text(encoding="utf-8")
        # The working copy has already been cleaned, so take the committed
        # version: that is the text the rules still have work to do.
        committed = subprocess.run(
            ["git", "show", f"HEAD:{path.relative_to(ROOT)}"],
            capture_output=True,
            text=True,
            cwd=ROOT,
            check=False,
        ).stdout
        if committed:
            raw = committed
        cleaned, _ = deai.clean_text(raw)
        if cleaned == raw:
            continue
        assert fences.findall(cleaned) == fences.findall(raw), f"code blocks changed in {path}"
        assert headings.findall(cleaned) == headings.findall(raw), f"headings changed in {path}"
        assert links.findall(cleaned) == links.findall(raw), f"link targets changed in {path}"
        assert inline.findall(cleaned) == inline.findall(raw), f"inline code changed in {path}"
        checked += 1
    assert checked, "the tree is already clean, so the check proved nothing"
