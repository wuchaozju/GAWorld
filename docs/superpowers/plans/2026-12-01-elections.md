# 选举 (Elections) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让执政权可以由居民的选票决定 —— 而且默认仍然不是：配置与干预驱动换届仍是默认模式，内生选举是一个开关。

**Architecture:** 候选人是**政府档案**（已有的内置档案天然构成多党），投票私投后公开。选票的解析与计票下沉到 `gaworld/core/ballot.py`（按「选项集」参数化），于是 `gaworld/apps/referendum_api.py` 与域内的 `gaworld/elections/` 共用同一套实现 —— 域内包不得 import `gaworld.apps`（`tests/test_architecture.py` 硬门禁），所以共享代码只能往下沉。新当选的政府把竞选承诺转成公共部门的 `commitments`，于是「兑现承诺」可追踪、「违背承诺」可被民意惩罚。

**Tech Stack:** Python ≥3.11, pytest, `gaworld.kernel`（Plugin / 干预队列）, `gaworld.core.ballot`, `gaworld.public_sector.state`.

**Spec:** `docs/proposals/2026-12-01-public-sector-v2.md`（第 3 期）

> **已实施。** 第 3 期已落地（2026-12-08），落地时有五处语义被改过 —— 选票的词汇归领域、投票权重不再乘支持度、确定性回退按「谁给得多」选、候选人的名字与键名都算一票、平票与连任的承诺 —— 全部记在
> [设计文档 §16](../../proposals/2026-12-01-public-sector-v2.md) 里。
> 本计划下面的步骤是**当时的写法**，与最终行为不一致的地方以那一节为准。

**前置：**
- `docs/superpowers/plans/2026-12-01-public-sector-core-finance.md`（`state.py`、承诺、干预队列）
- `docs/superpowers/plans/2026-12-01-public-opinion.md`（支持度；没有它时选举退化为「按意见模块的默认值投票」，仍可运行）

---

## Hard constraints for every task

- 新代码只在 `gaworld/` 包内。
- 域内包不得 import `gaworld.apps`（`tests/test_architecture.py` 硬门禁，基线只许缩短）。
- `generative_city_sim.py` 有行数预算，不加行。
- 新 HTTP 路由登记进 `gaworld/apps/openapi.py`。
- 两份 locale 文件键相同、顺序相同。
- 测试里不碰 LLM —— 装一个假的 `ctx.llm`。
- **工作区有别人的未提交改动，只暂存本任务碰到的文件。**
- 选举模块默认关（`public_sector.modules.elections` 默认 `False`）→ 不追加 Epoch。

## Verified mechanics this plan relies on

| Fact | Where |
|---|---|
| `ctx.bus.collect(event, **ctx)` 把每个 handler 返回的 list 展平 | `gaworld/kernel/bus.py:130` |
| 干预经 `ctx.controller.intervene(name, ctx, **kwargs)` 入队，由注册它的插件在下一个 tick 执行 | `gaworld/public_sector/plugin.py:98` |
| 公投游戏已有的选票解析与计票：`parse_vote`（stance / strength / say）与 `tally`（counts / avg_strength / polarised） | `gaworld/apps/referendum_api.py:266`、`gaworld/apps/referendum_api.py:292` |
| 容错 JSON 解析走 `gaworld.llm.parsing.first_json_object` | `gaworld/llm/parsing.py:91` |
| 居民的档案里有 `values`（价值观与公共事务态度），行动生成提示词里已经用了它 | `gaworld/sim/_action.py:318` |

## File map

| File | Responsibility |
|---|---|
| `gaworld/core/ballot.py` | **New**: 选票的解析与计票（按选项集参数化） |
| `gaworld/apps/referendum_api.py` | **Modified**: 改用共享实现，公开签名与行为不变 |
| `gaworld/elections/__init__.py` | **New**: 包标记 |
| `gaworld/elections/model.py` | **New**: 候选人、选票权重、确定性票、承诺转化 |
| `gaworld/elections/plugin.py` | **New**: 选举日、私投、公开、结果入队 |
| `gaworld/settings/public_sector.py` | **Modified**: `modules.elections` 与 `options.elections_mode` 默认值 |
| `gaworld/settings/config_docs.py` | **Modified**: 登记新键 |
| `gaworld/apps/external_systems_api.py` · `gaworld/apps/openapi.py` | **Modified**: `/api/external-systems/public/elections` |
| `site/dashboard/external.js` + 两份 locale | **Modified**: 选举区块 |
| `tests/test_core_ballot.py` | **New**: 选票解析与计票 |
| `tests/test_elections.py` | **New**: 选举端到端 |

---

### Task 1: 选票解析与计票下沉

**Files:**
- Create: `gaworld/core/ballot.py`
- Test: `tests/test_core_ballot.py`（新）

- [ ] **Step 1: 写失败的测试**

新建 `tests/test_core_ballot.py`：

```python
"""选票：公投与选举共用的解析与计票。

选票有两种用法：公投（支持 / 反对 / 弃权）和选举（在若干候选人里挑一个）。
解析放在 ``gaworld/core/`` 是因为域内的 ``gaworld/elections/`` 与外层的
``gaworld/apps/referendum_api.py`` 都要用它，而域内包不得反向依赖 apps。
"""

from __future__ import annotations

import unittest

from gaworld.core import ballot


class ParseTests(unittest.TestCase):
    def test_a_json_choice_is_read(self):
        vote = ballot.parse_ballot('{"choice": "welfare", "strength": 80, "say": "日子好过些了"}',
                                   ["welfare", "minimal"])
        self.assertEqual("welfare", vote["choice"])
        self.assertEqual(80, vote["strength"])
        self.assertIn("日子", vote["say"])

    def test_prose_around_the_json_is_tolerated(self):
        vote = ballot.parse_ballot('我认为 {"choice": "minimal", "strength": 60} 更好',
                                   ["welfare", "minimal"])
        self.assertEqual("minimal", vote["choice"])

    def test_a_free_text_choice_is_matched_against_the_options(self):
        vote = ballot.parse_ballot('{"choice": "小政府", "strength": 40}', ["welfare", "minimal"])
        self.assertEqual("minimal", vote["choice"])

    def test_an_unreadable_ballot_is_counted_but_lands_on_neither_side(self):
        vote = ballot.parse_ballot("完全不知道", ["welfare", "minimal"])
        self.assertEqual(ballot.OTHER, vote["choice"])
        self.assertEqual(0, vote["strength"])


class TallyTests(unittest.TestCase):
    def test_the_tally_counts_and_weights(self):
        votes = [
            {"choice": "welfare", "strength": 80},
            {"choice": "welfare", "strength": 40},
            {"choice": "minimal", "strength": 90},
            {"choice": "other", "strength": 0},
        ]
        result = ballot.tally_ballots(votes, ["welfare", "minimal"])
        self.assertEqual(2, result["counts"]["welfare"])
        self.assertEqual(1, result["counts"]["minimal"])
        self.assertEqual(4, result["cast"])
        self.assertAlmostEqual(1.2, result["weighted"]["welfare"], places=3)
        self.assertAlmostEqual(0.9, result["weighted"]["minimal"], places=3)

    def test_the_winner_is_the_heaviest_option(self):
        votes = [
            {"choice": "welfare", "strength": 80},
            {"choice": "minimal", "strength": 90},
        ]
        result = ballot.tally_ballots(votes, ["welfare", "minimal"])
        self.assertEqual("minimal", ballot.winner(result, ["welfare", "minimal"]))

    def test_a_tie_has_no_winner(self):
        votes = [
            {"choice": "welfare", "strength": 50},
            {"choice": "minimal", "strength": 50},
        ]
        result = ballot.tally_ballots(votes, ["welfare", "minimal"])
        self.assertIsNone(ballot.winner(result, ["welfare", "minimal"]))


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_core_ballot.py -q`

Expected: FAIL —— `ModuleNotFoundError: No module named 'gaworld.core.ballot'`。

- [ ] **Step 3: 实现 `gaworld/core/ballot.py`**

```python
"""一张选票。

选票有两种用法：公投（支持 / 反对 / 弃权）和选举（在若干候选人里挑一个）。
两者共用同一套解析与计票，所以解析放在这里 ——
``gaworld/apps/referendum_api.py`` 与域内的 ``gaworld/elections/`` 都依赖它，
而域内包不得反向依赖 ``gaworld.apps``（``tests/test_architecture.py`` 硬门禁）。
"""

from __future__ import annotations

from typing import Any

#: 弃权。
ABSTAIN = "abstain"

#: 「说不清」—— 计了票，但两边都不沾。
OTHER = "other"

#: 模型答案里可能出现的弃权说法。
_ABSTAIN_WORDS = ("弃权", "不投", "不选", "abstain")


def coerce_choice(value: Any, options: list[str]) -> str:
    """Map a free-text answer onto one of the options."""
    text = str(value or "").strip()
    if not text:
        return OTHER
    if text in options:
        return text
    for option in options:
        if option and option in text:
            return option
    lowered = text.lower()
    for option in options:
        if option and option.lower() in lowered:
            return option
    if any(word in text for word in _ABSTAIN_WORDS):
        return ABSTAIN
    return OTHER


def parse_ballot(raw: str, options: list[str]) -> dict[str, Any]:
    """Read one ballot, tolerating prose around the JSON.

    An unreadable reply becomes ``other`` with zero strength: it is counted
    as cast but it never lands on either side of the margin.
    """
    from gaworld.llm.parsing import first_json_object

    text = str(raw or "").strip()
    payload = first_json_object(text)
    if not payload:
        return {"choice": OTHER, "strength": 0, "say": text[:120]}
    try:
        strength = int(float(payload.get("strength", 50)))
    except (TypeError, ValueError):
        strength = 50
    return {
        "choice": coerce_choice(payload.get("choice"), options),
        "strength": max(0, min(100, strength)),
        "say": str(payload.get("say") or "").strip()[:200],
    }


def tally_ballots(votes: list[dict[str, Any]], options: list[str]) -> dict[str, Any]:
    """Counts per option, plus the weight each side carries."""
    counts = {option: 0 for option in options}
    counts[OTHER] = 0
    counts[ABSTAIN] = 0
    weighted = {option: 0.0 for option in options}
    for vote in votes or []:
        choice = str(vote.get("choice") or OTHER)
        if choice not in counts:
            choice = OTHER
        counts[choice] += 1
        if choice in weighted:
            weighted[choice] += float(vote.get("strength", 0) or 0) / 100.0
    return {
        "counts": counts,
        "weighted": {option: round(value, 3) for option, value in weighted.items()},
        "cast": len(votes or []),
    }


def winner(tally: dict[str, Any], options: list[str]) -> str | None:
    """The heaviest option, or ``None`` when the vote is tied."""
    weighted = (tally or {}).get("weighted") or {}
    best = None
    best_value = 0.0
    for option in options:
        value = float(weighted.get(option, 0.0) or 0.0)
        if value > best_value:
            best, best_value = option, value
    return best
```

- [ ] **Step 4: 跑测试，确认通过**

Run: `python -m pytest tests/test_core_ballot.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add gaworld/core/ballot.py tests/test_core_ballot.py
git commit -m "core: one ballot, two uses

Parsing a resident's answer and counting the room are shared by the
referendum game and by elections, so they live in gaworld/core — a domain
package may not import gaworld.apps."
```

---

### Task 2: 公投改用共享实现

`referendum_api.py` 现有的 `parse_vote` / `tally` 保留公开签名与行为（`stance` 取 `支持`/`反对`/`弃权`/`其他`），内部映射到通用的 `choice` 语义。既有测试不能破。

**Files:**
- Modify: `gaworld/apps/referendum_api.py`
- Test: `tests/test_referendum_api.py`（既有）

- [ ] **Step 1: 跑既有测试，确认基线**

Run: `python -m pytest tests/test_referendum_api.py -q`

Expected: PASS（记录基线）。

- [ ] **Step 2: 改写实现**

把 `gaworld/apps/referendum_api.py` 里的 `parse_vote` 改成：

```python
def parse_vote(raw: str) -> dict[str, Any]:
    """Read one resident's ballot, tolerating prose around the JSON.

    An unreadable reply becomes ``其他`` with zero strength: it is counted
    as cast but it never lands on either side of the margin.
    """
    from gaworld.core import ballot

    vote = ballot.parse_ballot(raw, list(STANCES))
    stance = vote["choice"]
    if stance not in STANCES:
        stance = OTHER_STANCE
    return {"stance": stance, "strength": vote["strength"], "say": vote["say"]}
```

把 `tally` 改成：

```python
def tally(votes: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts per stance, plus the two numbers that describe the room."""
    from gaworld.core import ballot

    counts = ballot.tally_ballots(
        [{"choice": vote.get("stance"), "strength": vote.get("strength", 0)} for vote in votes or []],
        list(STANCES),
    )["counts"]
    strengths = [vote["strength"] for vote in votes or [] if vote.get("stance") in ("支持", "反对")]
    counts["avg_strength"] = round(statistics.mean(strengths), 1) if strengths else 0.0
    counts["polarised"] = sum(1 for vote in votes or [] if vote.get("strength", 0) >= POLARISED_AT)
    return counts
```

（`STANCES`、`OTHER_STANCE`、`POLARISED_AT` 是该文件已有的常量，沿用即可。）

- [ ] **Step 3: 跑测试，确认通过**

Run: `python -m pytest tests/test_referendum_api.py -q`

Expected: PASS —— 行为不变。

- [ ] **Step 4: 提交**

```bash
git add gaworld/apps/referendum_api.py
git commit -m "referendum: count the room with the shared ballot code"
```

---

### Task 3: 选举模型

**Files:**
- Create: `gaworld/elections/__init__.py`
- Create: `gaworld/elections/model.py`
- Test: `tests/test_elections.py`（新）

- [ ] **Step 1: 写失败的测试**

新建 `tests/test_elections.py`：

```python
"""选举：谁执政由居民决定。

候选人是政府档案；投票私投后公开；态度决定方向，模型给出理由。
"""

from __future__ import annotations

import unittest
from copy import deepcopy

from gaworld.elections import model
from gaworld.settings.public_sector import public_sector_settings


def _governments():
    return deepcopy(public_sector_settings()["public_sector"]["governments"])


class CandidateTests(unittest.TestCase):
    def test_the_incumbent_stands_against_the_rest(self):
        config = {"public_sector": {"governments": _governments()}}
        candidates = model.candidates(config, "welfare")
        self.assertEqual("welfare", candidates[0])
        self.assertIn("minimal", candidates)
        self.assertEqual(len(candidates), len(set(candidates)))

    def test_under_eighteens_do_not_vote(self):
        self.assertEqual(0.0, model.weight_for({"age": 12}, 0.9))
        self.assertGreater(model.weight_for({"age": 40}, 0.9), 0.0)


class BallotTests(unittest.TestCase):
    def test_a_resident_above_the_line_backs_the_incumbent(self):
        choice, strength = model.deterministic_ballot(0.7, ["welfare", "minimal"], "welfare")
        self.assertEqual("welfare", choice)
        self.assertEqual(70, strength)

    def test_a_resident_below_the_line_backs_the_challenger(self):
        choice, strength = model.deterministic_ballot(0.3, ["welfare", "minimal"], "welfare")
        self.assertEqual("minimal", choice)
        self.assertEqual(70, strength)

    def test_a_promises_become_commitments(self):
        from gaworld.public_sector import commitments as ps_commitments

        candidate = {"promises": [
            {"lever": "pension_daily", "floor": 120.0, "eligible": "age>=60", "note": "不削减养老金"}
        ]}
        rows = model.promises_to_commitments(candidate, 30)
        self.assertEqual(1, len(rows))
        self.assertEqual("pension_daily", rows[0]["lever"])
        self.assertEqual(30, rows[0]["since"])
        ps_commitments.validate(rows)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_elections.py -q`

Expected: FAIL —— `ModuleNotFoundError: No module named 'gaworld.elections'`。

- [ ] **Step 3: 实现 `model.py`**

新建 `gaworld/elections/__init__.py`（空文件），再新建 `gaworld/elections/model.py`：

```python
"""选举：谁执政由居民决定。

候选人是**政府档案** —— 已有的几个内置档案天然构成多党。投票私投后公开：
先问每个居民私下支持谁，再公布票数，避免从众把结果压平。

**态度决定方向，模型给出理由。** 居民对现任政府的支持度高于一半就投现任，
低于一半就投挑战者；模型只负责说出理由和强度。
"""

from __future__ import annotations

from typing import Any


def candidates(config: dict[str, Any], current: str) -> list[str]:
    """The governments standing for election: the incumbent first, then the rest."""
    from gaworld.public_sector import policy

    table = policy.governments(config)
    ordered: list[str] = []
    if str(current) in table:
        ordered.append(str(current))
    ordered.extend(sorted(gid for gid in table if gid != str(current)))
    return ordered


def weight_for(agent: dict[str, Any], support: float) -> float:
    """How much a resident's vote counts.

    Under eighteen, nothing. Older and better-off residents turn out more.
    """
    try:
        age = int(agent.get("age", 0) or 0)
    except (TypeError, ValueError):
        age = 0
    if age < 18:
        return 0.0
    participation = 0.3
    if 18 <= age < 30:
        participation = 0.8
    elif age >= 60:
        participation = 0.9
    income = float(((agent.get("economy") or {}).get("daily_income")) or 0.0)
    if income > 200:
        participation = min(1.0, participation + 0.1)
    return round(max(0.0, min(1.0, participation)) * max(0.0, min(1.0, support)), 4)


def deterministic_ballot(support: float, options: list[str], current: str) -> tuple[str, int]:
    """Which candidate a resident backs when there is no model to ask.

    Support for the incumbent decides the direction: at or above half they
    back the incumbent, below half they back the challenger.
    """
    value = max(0.0, min(1.0, float(support)))
    challenger = next((gid for gid in options if gid != str(current)), None)
    if challenger is None:
        return (str(current), int(round(value * 100)))
    if value >= 0.5:
        return str(current), int(round(value * 100))
    return challenger, int(round((1.0 - value) * 100))


def prompt_for(agent: dict[str, Any], options: list[str], names: dict[str, str],
               support: float, current: str) -> str:
    """The prompt that asks one resident who they back."""
    from gaworld.public_sector import policy as ps_policy

    table = "\n".join(f"- {gid}：{names.get(gid, gid)}" for gid in options)
    return f"""
你是{agent.get('name', '一个居民')}，{agent.get('age', '')}岁，职业是{agent.get('job', '')}。
你一向{agent.get('values', '看重实际')}。

本市要换届选举，候选人有：
{table}

你对现任政府（{names.get(current, current)}）的支持度是 {round(support * 100)} 分（0 最不满，100 最支持）。
请在候选人里挑一个，写一句你为什么选它，并给出你对这个选择的把握（0-100）。
格式：
选择：<候选人键名>
理由：<一句话>
把握：<0-100 的整数>
""".strip()


def promises_to_commitments(candidate: dict[str, Any], day: int) -> list[dict[str, Any]]:
    """A candidate's promises, as the commitments they will be held to."""
    from gaworld.public_sector import commitments as ps_commitments

    rows: list[dict[str, Any]] = []
    for row in candidate.get("promises") or []:
        item = {
            "lever": str(row.get("lever") or ""),
            "floor": row.get("floor"),
            "eligible": str(row.get("eligible") or "all"),
            "since": day,
            "note": str(row.get("note") or "")[:200],
        }
        ps_commitments.validate([item])
        rows.append(item)
    return rows
```

- [ ] **Step 4: 跑测试，确认通过**

Run: `python -m pytest tests/test_elections.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add gaworld/elections/ tests/test_elections.py
git commit -m "elections: candidates are governments, votes are private

A government's profile is its platform, so the built-in archives are the
parties. The incumbent's support decides which way a resident leans; the
model only supplies the reason and the strength."
```

---

### Task 4: 选举插件

**Files:**
- Create: `gaworld/elections/plugin.py`
- Modify: `gaworld/settings/public_sector.py`
- Test: `tests/test_elections.py`

- [ ] **Step 1: 写失败的测试**

追加到 `tests/test_elections.py`：

```python
class ElectionRunTests(unittest.TestCase):
    def setUp(self):
        import os
        import tempfile

        from gaworld.economy.plugin import EconomyPlugin
        from gaworld.elections.plugin import ElectionsPlugin
        from gaworld.kernel import build_kernel
        from gaworld.public_sector.plugin import PublicSectorPlugin

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.tmp.name
        config = {
            "stateful": False,
            "random_seed": 3,
            "memory_dir": os.path.join(root, "memory"),
            "log_dir": os.path.join(root, "logs"),
            "records": {"output_dir": os.path.join(root, "records")},
            "economy": {
                "enabled": True,
                "output_dir": os.path.join(root, "economy"),
                "shocks": {"enabled": False},
            },
            "public_sector": {
                "enabled": True,
                "government": "welfare",
                "announce": False,
                "schedule": [],
                "modules": {"opinion": False, "elections": True, "services": False},
                "options": {"elections_mode": "event"},
                "governments": _governments(),
            },
        }
        self.ctx = build_kernel(config, load_entry_points=False)
        EconomyPlugin().setup(self.ctx)
        PublicSectorPlugin().setup(self.ctx)
        ElectionsPlugin().setup(self.ctx)
        self.agents = [
            {"id": 1, "name": "A1", "age": 40, "job": "工人", "personality": "务实",
             "values": "稳定", "daily_life": "规律",
             "state": {"emotion": 0.5, "stress": 0.5, "econ_security": 0.5, "risk_preference": 0.5}},
        ]
        self.ctx.set_agents(self.agents)
        self.ext = {}
        self.ctx.bus.emit(
            "on_simulation_start",
            config=self.ctx.config, agents=self.agents, extension_state=self.ext,
        )

    def _records(self, table):
        import json
        import os

        path = os.path.join(self.tmp.name, "records", f"{table}.jsonl")
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def test_a_election_is_recorded_and_the_winner_takes_office(self):
        self.ctx.clock.day = 5
        result = self.ctx.controller.intervene(
            "public_sector.hold_election", self.ctx, note="提前换届"
        )
        self.assertTrue(result)
        rows = self._records("public_sector.election")
        self.assertTrue(rows)
        self.assertIn("welfare", rows[-1]["candidates"])
        self.assertIn(rows[-1]["winner"], ("welfare", "minimal", None))

    def test_the_winning_government_is_queued_to_take_office(self):
        self.ctx.clock.day = 5
        self.ctx.controller.intervene("public_sector.hold_election", self.ctx, note="")
        changes = self._records("public_sector.change")
        self.assertTrue(any(row.get("source") == "election" for row in changes))
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_elections.py::ElectionRunTests -q`

Expected: FAIL —— `ModuleNotFoundError: No module named 'gaworld.elections.plugin'`。

- [ ] **Step 3: 实现 `plugin.py`**

新建 `gaworld/elections/plugin.py`：

```python
"""ElectionsPlugin — who governs, decided by the residents.

Inert unless ``public_sector.modules.elections`` is on. While on:

- ``options.elections_mode`` decides how an election happens: ``off``,
  ``scheduled`` (every ``term_days``) or ``event`` (only when the
  intervention asks for one).
- the ballot is **private first, public second**: every resident is asked
  on their own, and only then are the counts published. Asking once and
  calling it a vote would measure the room's mood, not the city's.
- the winner takes office through the public sector's own
  ``set_government`` intervention, so a change of government goes through
  exactly one door.
- the winner's promises become commitments, so they can be tracked and
  broken.
"""

from __future__ import annotations

from typing import Any

from gaworld.kernel import Plugin


class ElectionsPlugin(Plugin):
    id = "elections"

    def setup(self, ctx):
        from gaworld.elections import model

        self._model = model
        section = ctx.config.get("public_sector") or {}
        modules = section.get("modules") if isinstance(section, dict) else None
        options = section.get("options") if isinstance(section, dict) else None
        options = options if isinstance(options, dict) else {}
        self._mode = str(options.get("elections_mode") or "off")
        self._enabled = bool((modules or {}).get("elections")) and self._mode != "off"
        if not self._enabled:
            return
        ctx.bus.on("on_day_start", self._maybe_elect, priority=45)
        ctx.controller.register_intervention("public_sector.hold_election", self.hold_election)

    # -- the schedule ---------------------------------------------------------

    def _maybe_elect(self, hook_ctx):
        """Hold the election that the term is due for."""
        if self._mode != "scheduled":
            return
        ctx = hook_ctx["sim"]
        from gaworld.public_sector import state as ps_state

        current = ps_state.current(ctx)
        term = int(current.get("term_days") or 365)
        since = int(current.get("since_day") or 0)
        day = int(hook_ctx.get("day") or 0)
        if day - since < term:
            return
        self.hold_election(ctx, note="任期届满")

    # -- the ballot -----------------------------------------------------------

    def hold_election(self, ctx, note: str = "") -> dict[str, Any]:
        """Run one election and queue the winner to take office."""
        from gaworld.core import ballot
        from gaworld.public_sector import policy, state as ps_state

        current = ps_state.current(ctx)
        incumbent = str(current.get("id") or "")
        options = self._model.candidates(ctx.config, incumbent)
        names = {
            gid: str((policy.governments(ctx.config).get(gid) or {}).get("name") or gid)
            for gid in options
        }
        votes: list[dict[str, Any]] = []
        for agent in ctx.agents or []:
            if not isinstance(agent, dict):
                continue
            support = self._support_of(ctx, agent)
            weight = self._model.weight_for(agent, support)
            if weight <= 0:
                continue
            vote = self._ask(ctx, agent, options, names, support, incumbent)
            vote["weight"] = weight
            votes.append(vote)
        tally = ballot.tally_ballots(
            [
                {"choice": vote.get("choice"), "strength": int(float(vote.get("strength", 0) or 0) * float(vote.get("weight", 0) or 0))}
                for vote in votes
            ],
            options,
        )
        won = ballot.winner(tally, options)
        winner = won or incumbent
        row = {
            "run": ctx.plugin_state("public_sector").get("run"),
            "day": ctx.clock.day,
            "incumbent": incumbent,
            "candidates": options,
            "names": names,
            "counts": tally.get("counts"),
            "weighted": tally.get("weighted"),
            "cast": tally.get("cast"),
            "winner": won,
            "note": str(note or "")[:200],
        }
        if ctx.recorder is not None:
            ctx.recorder.record("public_sector.election", row)
        if won and won != incumbent:
            ctx.controller.intervene(
                "public_sector.set_government", ctx, government=won, note="选举"
            )
            self._adopt_promises(ctx, won)
        return row

    def _support_of(self, ctx, agent) -> float:
        """The resident's support for the government in office."""
        record = ctx.agent_ext(agent, "public_opinion")
        try:
            return float(record.get("support", 0.5) or 0.0)
        except (TypeError, ValueError):
            return 0.5

    def _ask(self, ctx, agent, options, names, support, incumbent) -> dict[str, Any]:
        """One resident's private ballot, with a deterministic fallback."""
        from gaworld.core import ballot

        choice, strength = self._model.deterministic_ballot(support, options, incumbent)
        say = ""
        if ctx.llm is not None:
            prompt = self._model.prompt_for(agent, options, names, support, incumbent)
            try:
                raw = ctx.llm(prompt, task="election", agent_id=agent.get("id"), on_failure="empty")
            except Exception:  # noqa: BLE001 — a model outage must not stop the election
                raw = ""
            if raw:
                vote = ballot.parse_ballot(raw, options)
                if vote.get("choice") in options:
                    choice = str(vote["choice"])
                    strength = int(vote.get("strength", strength) or strength)
                    say = str(vote.get("say") or "")
        return {"choice": choice, "strength": strength, "say": say}

    def _adopt_promises(self, ctx, winner) -> None:
        """The winner's promises become commitments."""
        from gaworld.public_sector import policy

        candidate = policy.governments(ctx.config).get(winner) or {}
        rows = self._model.promises_to_commitments(candidate, ctx.clock.day)
        state = ctx.plugin_state("public_sector")
        existing = state.setdefault("commitments", [])
        for row in rows:
            if any(
                str(other.get("lever")) == row["lever"] and not other.get("breached")
                for other in existing
            ):
                continue
            existing.append(row)
            if ctx.recorder is not None:
                ctx.recorder.record(
                    "public_sector.commitment",
                    {"run": state.get("run"), "day": ctx.clock.day, "event": "promised", **row},
                )
```

- [ ] **Step 4: 配置默认值**

在 `gaworld/settings/public_sector.py` 的 `"options"` 里加一行：

```python
                "elections_mode": "off",
```

- [ ] **Step 5: 跑测试，确认通过**

Run: `python -m pytest tests/test_elections.py -q`

Expected: PASS。

- [ ] **Step 6: 提交**

```bash
git add gaworld/elections/plugin.py gaworld/settings/public_sector.py tests/test_elections.py
git commit -m "elections: the residents decide who governs

The ballot is private first and public second, the winner takes office
through the public sector's own intervention, and the winner's promises
become commitments they can be tracked and broken against."
```

---

### Task 5: 配置登记、API 与面板

**Files:**
- Modify: `gaworld/settings/config_docs.py`
- Modify: `gaworld/apps/external_systems_api.py`
- Modify: `gaworld/apps/openapi.py`
- Modify: `site/dashboard/external.js` + 两份 locale
- Test: `tests/test_elections.py`

- [ ] **Step 1: 配置文档**

追加两条中英文案：

```
public_sector.modules.elections → "公共部门是否装配选举模块：开启后执政权可以由居民的选票决定。"
public_sector.options.elections_mode → "选举怎么发生：off 不选（默认）、scheduled 每届任期满自动选、event 只在干预要求时选。"
```

- [ ] **Step 2: 路由**

在 `gaworld/apps/external_systems_api.py` 加：

```python
def public_elections(limit: int = 50) -> dict[str, Any]:
    """Every election held in this world, and who won."""
    rows = _read_records("public_sector.election")
    return {"rows": rows[-max(1, int(limit or 50)):]}
```

在 `gaworld/apps/openapi.py` 加：

```python
        "/api/external-systems/public/elections": {
            "get": _op("external-systems", "Every election held in this world, and who won"),
        },
```

- [ ] **Step 3: 面板**

在 public 页签加「选举」区块：历次结果表 + 连任率 + 平均任期。文案走 `__()` / `__f()`，新键追加到两份 locale 的末尾。

- [ ] **Step 4: 跑测试**

Run: `python -m pytest tests/test_elections.py tests/test_openapi.py tests/test_dashboard_external_systems.py -q` 与 `node --test site/dashboard/external.test.js`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add gaworld/settings/config_docs.py gaworld/apps/external_systems_api.py gaworld/apps/openapi.py site/dashboard/external.js site/dashboard/locales/zh-CN.json site/dashboard/locales/en.json
git commit -m "elections: the panel shows who won"
```

---

### Task 6: 收尾

- [ ] **Step 1: 跑核心与全量套件**

Run: `python -m pytest --suite core -q` 然后 `python -m pytest tests -q`

Expected: PASS。

- [ ] **Step 2: 跑门禁**

Run: `python -m pytest tests/test_architecture.py tests/test_line_budget.py tests/test_openapi.py tests/test_i18n.py -q`

Expected: PASS —— **架构基线不得新增条目**：`gaworld/elections/` 只能 import `gaworld.core`、`gaworld.kernel`、`gaworld.public_sector`，绝不能 import `gaworld.apps`。

- [ ] **Step 3: 复核 Epoch**

选举模块默认关 → 默认运行的产出不变 → **不追加 Epoch**。

- [ ] **Step 4: lint 棘轮**

```bash
ruff format gaworld/core/ballot.py gaworld/elections/
ruff check --fix gaworld/core/ballot.py gaworld/elections/ gaworld/apps/referendum_api.py
python scripts/lint_ratchet.py
```

- [ ] **Step 5: 提交**

```bash
git add -u gaworld/ tests/ site/
git commit -m "elections: the module is in"
```

---

## Self-review

**Spec coverage** —— spec §6 的每一节都有任务：模式（Task 4 的 `_maybe_elect`）、候选人与纲领（Task 3）、私投→公开（Task 4）、投票解析下沉（Task 1、2）、结果与承诺（Task 4 的 `_adopt_promises`）、记录（Task 4）、配置与面板（Task 5）。

**Type consistency** —— `ballot.parse_ballot/tally_ballots/winner/OTHER/ABSTAIN` 在 Task 1 定义；`model.candidates/weight_for/deterministic_ballot/prompt_for/promises_to_commitments` 在 Task 3 定义；Task 4 只用不重定义。

**已知留白** —— §7 公共服务由 `docs/superpowers/plans/2026-12-01-civic-services.md` 承接。
