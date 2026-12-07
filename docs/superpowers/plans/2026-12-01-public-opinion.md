# 民意 (Public Opinion) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让居民对现任政府有态度 —— 一个支持度、一个对制度的信任、和一件最具体的不满 —— 并且这个态度是从他身上真的发生的事里长出来的，不是编的。

**Architecture:** 新包 `gaworld/public_opinion/` 装两件事：`model.py` 是纯函数（事实抽取、确定性推导、提示词与解析、聚合），`plugin.py` 挂两条管线的每日一次感知上，并写一条 `public_sector.opinion` 记录。**事实决定方向，模型只解释和上色**：LLM 拿到的答案被夹在确定性结论的 ±0.15 以内，所以模型故障时可以无损回落到确定性结论，两条轨道也永远可比。态度写进记忆，于是它在下一次决策里看得见。

**Tech Stack:** Python ≥3.11, pytest, `gaworld.kernel`, `gaworld.llm.parsing`, `gaworld.memory.store`, `gaworld.public_sector.state`.

**Spec:** `docs/proposals/2026-12-01-public-sector-v2.md`（第 2 期）

> **已实施。** 第 2 期已落地（2026-12-06），落地时有四处语义被测试和一次端到端跑逼着
> 改过 —— 简报把支付记录吃掉、「没领到」与「没被登记」的区分、待遇被砍这一事实、
> 以及第一天还没有事实 —— 全部记在
> [设计文档 §15](../../proposals/2026-12-01-public-sector-v2.md) 里。
> 本计划下面的步骤是**当时的写法**，与最终行为不一致的地方以那一节为准。

**前置：** `docs/superpowers/plans/2026-12-01-public-sector-core-finance.md` 必须先完成 —— 本计划要用它定义的 `gaworld/public_sector/state.py`（尤其 `resident_dossier`）。

---

## Hard constraints for every task

- 新代码只在 `gaworld/` 包内。
- `generative_city_sim.py` 有行数预算，不加行。
- 新 HTTP 路由登记进 `gaworld/apps/openapi.py`。
- 两份 locale 文件键相同、顺序相同，新键追加在末尾。
- CSS 用 `site/tokens.css` 的 token。
- **测试里不碰 LLM** —— 装一个假的 `call_llm`（见 `tests/test_public_sector.py` 里既有的做法），并且必须有一条测试证明「模型挂了会回落到确定性结论」。
- **工作区有别人的未提交改动，只暂存本任务碰到的文件。**
- 民意模块默认关（`public_sector.modules.opinion` 默认 `False`）→ 不追加 Epoch。

## Verified mechanics this plan relies on

| Fact | Where |
|---|---|
| `ctx.llm` 是内核装配的模型调用入口，签名 `(prompt, task=..., agent_id=..., on_failure=...)` | `gaworld/kernel/context.py:69`、`gaworld/sim/_cognition.py:130` |
| 模型回复的容错解析走 `gaworld.llm.parsing` | `gaworld/llm/parsing.py` |
| 写一条记忆走 `gaworld.memory.store` | `gaworld/memory/store.py` |
| 每个居民每天已经在跑约 48 次模型调用（24 tick × 感知 + 行动），加一次约 +2% | `gaworld/sim/_cognition.py:130`、`gaworld/sim/_action.py:352` |
| 快进管线收集的是 `fast_forward.perception.sections`，不是 `perception.compose` | `generative_city_sim.py:2641` |
| `ctx.agent_ext(agent, plugin_id)` 是每个居民自己的命名空间 | `gaworld/kernel/context.py:48` |

## File map

| File | Responsibility |
|---|---|
| `gaworld/public_opinion/__init__.py` | **New**: 包标记 |
| `gaworld/public_opinion/model.py` | **New**: 事实抽取、确定性推导、提示词与解析、聚合 |
| `gaworld/public_opinion/plugin.py` | **New**: 每日一次的态度更新、记录、记忆 |
| `gaworld/public_sector/state.py` | **Modified**: 已有 `resident_dossier`（由核心计划提供，本计划直接用） |
| `gaworld/settings/public_sector.py` | **Modified**: `modules.opinion` 与 `options.opinion_source` 默认值 |
| `gaworld/settings/config_docs.py` | **Modified**: 登记新键的中英文案 |
| `gaworld/apps/external_systems_api.py` · `gaworld/apps/openapi.py` | **Modified**: `/api/external-systems/public/opinion` |
| `site/dashboard/external.js` + 两份 locale | **Modified**: 民意区块 |
| `tests/test_public_opinion.py` | **New**: 双轨、回落、聚合 |

---

### Task 1: 事实抽取与确定性推导

**Files:**
- Create: `gaworld/public_opinion/model.py`
- Create: `gaworld/public_opinion/__init__.py`
- Test: `tests/test_public_opinion.py`（新）

- [ ] **Step 1: 写失败的测试**

新建 `tests/test_public_opinion.py`：

```python
"""居民对现任政府的态度：事实决定方向，模型只解释和上色。

两条轨道（LLM 与确定性）必须在同一个事实上给出一致的**方向**，否则「双轨」
只是名字。确定性轨道完全可复现；LLM 轨道的答案被夹在确定性结论的 ±0.15
以内，所以模型故障时可以无损回落。
"""

from __future__ import annotations

import unittest

from gaworld.public_opinion import model


class FactsTests(unittest.TestCase):
    def test_a_resident_without_the_benefit_gets_the_missed_fact(self):
        agent = {"id": 1, "age": 30, "economy": {"employment_status": "unemployed"}}
        facts = model.facts_for(agent, {"paid": {}, "registered": {}, "grievance": ""})
        self.assertIn("unemployment_benefit_missed", facts)

    def test_a_resident_on_the_roll_and_paid_is_a_paid_fact(self):
        agent = {"id": 1, "age": 30, "economy": {"employment_status": "unemployed"}}
        dossier = {"paid": {"unemployment_benefit_daily": 80.0}, "registered": {}, "grievance": ""}
        facts = model.facts_for(agent, dossier)
        self.assertIn("unemployment_benefit_paid", facts)
        self.assertNotIn("unemployment_benefit_missed", facts)

    def test_somebody_left_off_the_roll_carries_that_fact(self):
        agent = {"id": 1, "age": 30, "economy": {}}
        dossier = {"paid": {}, "registered": {"pension_daily": False}, "grievance": ""}
        self.assertIn("not_registered", model.facts_for(agent, dossier))


class DeterministicTests(unittest.TestCase):
    def test_the_direction_comes_from_the_facts(self):
        self.assertGreater(
            model.deterministic_update(0.5, ["unemployment_benefit_paid"]),
            model.deterministic_update(0.5, ["unemployment_benefit_missed"]),
        )

    def test_the_same_facts_give_the_same_answer_every_time(self):
        first = model.deterministic_update(0.5, ["pension_paid"])
        second = model.deterministic_update(0.5, ["pension_paid"])
        self.assertEqual(first, second)

    def test_the_attitude_forgets_towards_neutral(self):
        self.assertLess(model.deterministic_update(0.9, []), 0.9)
        self.assertGreater(model.deterministic_update(0.1, []), 0.1)

    def test_the_support_stays_in_range(self):
        self.assertEqual(1.0, model.deterministic_update(1.0, ["unemployment_benefit_paid"] * 20))
        self.assertEqual(0.0, model.deterministic_update(0.0, ["disaster_loss"] * 20))


class ParseTests(unittest.TestCase):
    def test_a_labelled_score_is_read(self):
        value, say = model.parse_support("我对市政府有点支持，支持度：80。", baseline=0.5)
        self.assertAlmostEqual(0.8, value, places=3)
        self.assertTrue(say)

    def test_the_model_cannot_move_the_verdict_far_from_the_facts(self):
        value, _ = model.parse_support("支持度：0", baseline=0.5)
        self.assertAlmostEqual(0.5 - model.SWING, value, places=3)

    def test_an_unreadable_answer_falls_back_to_the_baseline(self):
        value, say = model.parse_support("", baseline=0.42)
        self.assertAlmostEqual(0.42, value, places=3)
        self.assertEqual("", say)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_public_opinion.py -q`

Expected: FAIL —— `ModuleNotFoundError: No module named 'gaworld.public_opinion'`。

- [ ] **Step 3: 实现 `model.py`**

新建 `gaworld/public_opinion/__init__.py`（空文件即可），再新建 `gaworld/public_opinion/model.py`：

```python
"""居民对现任政府的态度。

态度有两个来源：

* **LLM**（默认）—— 把居民身上正在发生的事实和现行政策交给模型，让它说
  一句话并给一个 0–100 的支持度；成本约每天每人一次。
* **确定性**（``opinion_source: deterministic``）—— 按可观测事件推导，既是
  模型挂掉时的降级路径，也是可复现的对照模式。

**事实决定方向，模型只解释和上色。** LLM 拿到的答案被夹在确定性结论的
±:data:`SWING` 以内，所以模型故障时可以无损回落，两条轨道也永远可比。
"""

from __future__ import annotations

import re
from typing import Any

#: 支持度与信任都归一到 [0, 1]。
NEUTRAL = 0.5

#: 每件事实的权重（确定性模式）。
WEIGHTS: dict[str, float] = {
    "unemployment_benefit_paid": 0.05,
    "unemployment_benefit_missed": -0.08,
    "pension_paid": 0.03,
    "pension_missed": -0.06,
    "basic_income_paid": 0.04,
    "not_registered": -0.07,
    "policy_change": 0.0,
    "disaster_loss": -0.10,
    "service_unmet": -0.04,
}

#: LLM 的支持度相对确定性结论的最大摆动。
SWING = 0.15

#: 每天向中性回归的比例（遗忘）。
FORGET = 0.98

#: 支持度怎么写在模型答案里。
_LABELLED = re.compile(r"(?:支持度|满意度|信心)\D{0,4}(\d{1,3})")
_BARE = re.compile(r"(\d{1,3})")


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    """Keep a score inside its range."""
    return max(low, min(high, float(value)))


def forget(current: float) -> float:
    """Yesterday's attitude fades a little."""
    return NEUTRAL + (float(current) - NEUTRAL) * FORGET


def facts_for(agent: dict[str, Any], dossier: dict[str, Any]) -> list[str]:
    """The things that happened to a resident that the government answers for.

    ``dossier`` is :func:`gaworld.public_sector.state.resident_dossier` —
    what the government did for this resident.
    """
    facts: list[str] = []
    paid = dossier.get("paid") or {}
    registered = dossier.get("registered") or {}
    economy = agent.get("economy") or {}
    employment = str(economy.get("employment_status") or agent.get("employment") or "")
    if paid.get("unemployment_benefit_daily"):
        facts.append("unemployment_benefit_paid")
    elif employment == "unemployed":
        facts.append("unemployment_benefit_missed")
    if paid.get("pension_daily"):
        facts.append("pension_paid")
    elif employment == "retired":
        facts.append("pension_missed")
    if paid.get("basic_income_daily"):
        facts.append("basic_income_paid")
    if registered and not any(bool(value) for value in registered.values()):
        facts.append("not_registered")
    security = float((agent.get("state") or {}).get("econ_security", NEUTRAL) or NEUTRAL)
    if security < 0.35:
        facts.append("disaster_loss")
    if dossier.get("grievance"):
        facts.append("service_unmet")
    return facts


def deterministic_update(current: float, facts: list[str]) -> float:
    """The support a resident ends the day with, given what happened.

    Yesterday's attitude fades a little; today's events land on top.
    """
    delta = sum(WEIGHTS.get(fact, 0.0) for fact in facts or [])
    return clamp(forget(current) + delta)


def clamp_to_baseline(value: float, baseline: float, swing: float = SWING) -> float:
    """Keep a model's answer near what the facts already imply."""
    base = float(baseline)
    return clamp(min(base + swing, max(base - swing, float(value))))


def parse_support(raw: str, baseline: float, swing: float = SWING) -> tuple[float, str]:
    """Read a support score out of the model's answer.

    The model is asked to answer around the baseline the facts already
    imply, so a wild number is clamped rather than obeyed: the facts
    decide the verdict, the model explains and colours it.
    """
    text = str(raw or "").strip()
    match = _LABELLED.search(text) or _BARE.search(text)
    if not match:
        return clamp(baseline), ""
    try:
        score = int(match.group(1))
    except (TypeError, ValueError):
        return clamp(baseline), ""
    score = max(0, min(100, score))
    return clamp_to_baseline(score / 100.0, baseline, swing), text[:160]


def prompt_for(
    agent: dict[str, Any],
    facts: list[str],
    baseline: float,
    government_name: str,
    policies: dict[str, Any],
) -> str:
    """The prompt that asks one resident what they make of the government."""
    lines = "\n".join(f"- {fact}" for fact in facts) or "- 今天没什么特别的事"
    from gaworld.public_sector import policy as ps_policy

    readable = "；".join(ps_policy.policy_lines(policies)) or "沿用现行规定"
    return f"""
你是{agent.get('name', '一个居民')}，{agent.get('age', '')}岁，职业是{agent.get('job', '')}。
你对这个城市的管理者一向{agent.get('values', '看重实际')}。

本市现任政府：{government_name}
现行政策：{readable}

你最近遇到的事：
{lines}

系统根据这些事算出的基准态度是 {round(baseline * 100)} 分（0 最不满，100 最支持）。
请用一句中文说明你对现任政府的看法，并给出 0–100 的支持度。
支持度与基准的差距不要超过 20 分。格式：
看法：<一句话>
支持度：<0-100 的整数>
""".strip()


def aggregate(agents: list[dict[str, Any]], read) -> dict[str, Any]:
    """The day's opinion, aggregated.

    ``read`` pulls one resident's attitude record out.
    """
    supports: list[float] = []
    trusts: list[float] = []
    by_age: dict[str, list[float]] = {}
    by_income: dict[str, list[float]] = {}
    grievances: list[str] = []
    for agent in agents or []:
        record = read(agent)
        if not record:
            continue
        support = float(record.get("support", NEUTRAL) or 0.0)
        trusts.append(float(record.get("trust", NEUTRAL) or 0.0))
        supports.append(support)
        age = int(agent.get("age", 0) or 0)
        band = "young" if age < 30 else ("working" if age < 60 else "old")
        by_age.setdefault(band, []).append(support)
        income = float(((agent.get("economy") or {}).get("daily_income")) or 0.0)
        tier = "low" if income < 200 else ("middle" if income < 500 else "high")
        by_income.setdefault(tier, []).append(support)
        if record.get("grievance"):
            grievances.append(str(record["grievance"]))
    histogram = [0, 0, 0, 0, 0]
    for support in supports:
        histogram[min(4, max(0, int(support * 5)))] += 1
    return {
        "residents": len(supports),
        "mean_support": round(sum(supports) / len(supports), 4) if supports else NEUTRAL,
        "mean_trust": round(sum(trusts) / len(trusts), 4) if trusts else NEUTRAL,
        "histogram": histogram,
        "by_age": {band: round(sum(values) / len(values), 4) for band, values in by_age.items()},
        "by_income": {tier: round(sum(values) / len(values), 4) for tier, values in by_income.items()},
        "top_grievances": sorted(set(grievances))[:3],
    }
```

- [ ] **Step 4: 跑测试，确认通过**

Run: `python -m pytest tests/test_public_opinion.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add gaworld/public_opinion/ tests/test_public_opinion.py
git commit -m "public opinion: the facts decide the direction

Support and trust are derived from what actually happened to a resident —
benefit paid or missed, left off the roll, a bad month. The model only
explains and colours that verdict, which is why the two tracks can be
compared and why a model outage costs nothing."
```

---

### Task 2: 插件接线、记录与记忆

**Files:**
- Create: `gaworld/public_opinion/plugin.py`
- Modify: `gaworld/settings/public_sector.py`
- Test: `tests/test_public_opinion.py`

- [ ] **Step 1: 写失败的测试**

追加到 `tests/test_public_opinion.py`：

```python
class PluginOpinionTests(unittest.TestCase):
    def setUp(self):
        import os
        import tempfile

        from gaworld.economy.plugin import EconomyPlugin
        from gaworld.kernel import build_kernel
        from gaworld.public_opinion.plugin import PublicOpinionPlugin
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
                "modules": {"opinion": True},
                "options": {"opinion_source": "deterministic"},
                "governments": _governments(),
            },
        }
        self.ctx = build_kernel(config, load_entry_points=False)
        EconomyPlugin().setup(self.ctx)
        PublicSectorPlugin().setup(self.ctx)
        PublicOpinionPlugin().setup(self.ctx)
        self.agents = [_agent(1, "待业中", employment="unemployed")]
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

    def test_the_attitude_is_updated_once_a_day(self):
        agent = self.agents[0]
        self.ctx.clock.day = 1
        self.ctx.bus.collect("perception.compose", agent=agent, day=1, time_str="08:00")
        first = agent["ext"]["public_opinion"]["support"]
        self.ctx.bus.collect("perception.compose", agent=agent, day=1, time_str="09:00")
        self.assertEqual(first, agent["ext"]["public_opinion"]["support"])

    def test_a_missed_benefit_pushes_the_support_down(self):
        agent = self.agents[0]
        agent["economy"] = {"employment_status": "unemployed"}
        self.ctx.clock.day = 1
        self.ctx.bus.collect("perception.compose", agent=agent, day=1, time_str="08:00")
        self.assertLess(agent["ext"]["public_opinion"]["support"], 0.5)

    def test_the_day_is_aggregated_into_a_record(self):
        agent = self.agents[0]
        self.ctx.clock.day = 1
        self.ctx.bus.collect("perception.compose", agent=agent, day=1, time_str="08:00")
        self.ctx.bus.emit(
            "on_day_end",
            config=self.ctx.config, day=1, agents=self.agents, extension_state=self.ext,
        )
        rows = self._records("public_sector.opinion")
        self.assertTrue(rows)
        self.assertEqual(1, rows[-1]["residents"])
        self.assertIn("mean_support", rows[-1])
```

在文件顶部补上两个共用助手（与 `tests/test_public_sector.py` 同款）：

```python
from copy import deepcopy

from gaworld.settings.public_sector import public_sector_settings


def _governments():
    return deepcopy(public_sector_settings()["public_sector"]["governments"])


def _agent(agent_id, job, age=35, employment=None):
    agent = {
        "id": agent_id,
        "name": f"A{agent_id}",
        "age": age,
        "job": job,
        "personality": "务实",
        "values": "稳定",
        "daily_life": "规律",
        "state": {"emotion": 0.5, "stress": 0.5, "econ_security": 0.5, "risk_preference": 0.5},
    }
    if employment:
        agent["employment"] = employment
    return agent
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_public_opinion.py::PluginOpinionTests -q`

Expected: FAIL —— `ModuleNotFoundError: No module named 'gaworld.public_opinion.plugin'`。

- [ ] **Step 3: 实现 `plugin.py`**

新建 `gaworld/public_opinion/plugin.py`：

```python
"""PublicOpinionPlugin — what the residents make of the government in office.

Inert unless ``public_sector.modules.opinion`` is on. While on:

- each resident's **first perception of a day** refreshes their support
  for the government in office (and their trust in the institution). The
  first perception only — the rest of the day reads what already happened.
- the direction comes from what actually happened to that resident; the
  model explains and colours it. When the model is unavailable the
  deterministic conclusion stands unchanged.
- a change of government resets **support** but not **trust**: nobody has
  an opinion about a government they have not lived with yet, but the
  habit of distrusting the institution survives.
- the day's opinion is aggregated into ``public_sector.opinion``.
- a resident whose attitude moved a lot gets a memory, so the next
  decision sees it.
"""

from __future__ import annotations

from typing import Any

from gaworld.kernel import Plugin


class PublicOpinionPlugin(Plugin):
    id = "public_opinion"

    def setup(self, ctx):
        from gaworld.public_opinion import model

        self._model = model
        section = ctx.config.get("public_sector") or {}
        modules = section.get("modules") if isinstance(section, dict) else None
        options = section.get("options") if isinstance(section, dict) else None
        options = options if isinstance(options, dict) else {}
        self._source = str(options.get("opinion_source") or "llm")
        self._enabled = bool((modules or {}).get("opinion"))
        if not self._enabled:
            return
        ctx.bus.on("perception.compose", self._update, priority=3)
        ctx.bus.on("fast_forward.perception.sections", self._update, priority=3)
        ctx.bus.on("on_day_end", self._record, priority=-48)

    # -- the daily update -----------------------------------------------------

    def _update(self, hook_ctx):
        """Refresh one resident's attitude, once a day."""
        ctx = hook_ctx["sim"]
        agent = hook_ctx.get("agent")
        if not isinstance(agent, dict):
            return None
        day = hook_ctx.get("day")
        ext = ctx.agent_ext(agent, self.id)
        if ext.get("opinion_day") == day:
            return None
        ext["opinion_day"] = day

        from gaworld.public_sector import state as ps_state

        government = ps_state.current(ctx)
        dossier = ps_state.resident_dossier(ctx, agent)
        facts = self._model.facts_for(agent, dossier)
        current = float(ext.get("support", self._model.NEUTRAL) or 0.0)
        baseline = self._model.deterministic_update(current, facts)
        support, say = baseline, ""
        if self._source == "llm":
            support, say = self._ask(ctx, agent, facts, baseline, government)
        ext["support"] = support
        ext["trust"] = self._model.clamp(
            float(ext.get("trust", self._model.NEUTRAL) or 0.0)
            + (0.02 if support >= baseline else -0.02)
        )
        ext["facts"] = list(facts)
        if say:
            ext["reason"] = say
        ext["updated_day"] = day
        if abs(support - current) >= 0.05:
            self._remember(ctx, agent, support, say)
        return None

    def _ask(self, ctx, agent, facts, baseline, government) -> tuple[float, str]:
        """Ask the model, and fall back to the deterministic conclusion."""
        if ctx.llm is None:
            return baseline, ""
        from gaworld.public_sector import state as ps_state

        prompt = self._model.prompt_for(
            agent,
            facts,
            baseline,
            government.get("name") or "本市现任政府",
            ps_state.target_policies(ctx),
        )
        try:
            raw = ctx.llm(prompt, task="public_opinion", agent_id=agent.get("id"),
                          on_failure="empty")
        except Exception:  # noqa: BLE001 — a model outage must not stop the run
            return baseline, ""
        if not raw:
            return baseline, ""
        return self._model.parse_support(raw, baseline)

    def _remember(self, ctx, agent, support, say):
        """Write the attitude into the resident's memory.

        ``append_memory_record`` is the sanctioned entry point: it appends to
        the agent's long-term memory, persists it and indexes it for recall.
        """
        from gaworld.memory.store import append_memory_record

        mood = "支持" if support >= 0.5 else "不太支持"
        text = f"我对现任政府的态度有点变化，现在{mood}。"
        if say:
            text = f"我对现任政府：{say}"
        append_memory_record(
            agent, text, entry_type="opinion", day=ctx.clock.day, time_str=None
        )

    # -- the day's record -----------------------------------------------------

    def _record(self, hook_ctx):
        ctx = hook_ctx["sim"]
        if ctx.recorder is None:
            return
        from gaworld.public_sector import state as ps_state

        def read(agent):
            return ctx.agent_ext(agent, self.id).get("support") is not None and {
                "support": ctx.agent_ext(agent, self.id).get("support"),
                "trust": ctx.agent_ext(agent, self.id).get("trust"),
                "grievance": ctx.agent_ext(agent, self.id).get("grievance", ""),
            }

        row = self._model.aggregate(hook_ctx.get("agents") or [], read)
        row.update({
            "run": ctx.plugin_state("public_sector").get("run"),
            "day": hook_ctx.get("day"),
            "government": ps_state.current(ctx).get("id"),
        })
        ctx.recorder.record("public_sector.opinion", row)
```

**注意**：`append_memory_record(agent, text, entry_type="memory", day=None, time_str=None) -> bool` 是记忆的写入入口（`gaworld/memory/store.py:290`）—— 它负责追加到 `agent["memory"]`、落盘并写进向量库，所以**不要**自己去动 `agent["memory"]`。

- [ ] **Step 4: 配置默认值**

在 `gaworld/settings/public_sector.py` 里，把

```python
            "modules": {"opinion": False, "elections": False, "services": False},
```

改成

```python
            "modules": {"opinion": False, "elections": False, "services": False},
```

（不变），并在 `"options"` 里加一行：

```python
                "opinion_source": "llm",
```

- [ ] **Step 5: 跑测试，确认通过**

Run: `python -m pytest tests/test_public_opinion.py tests/test_public_sector.py -q`

Expected: PASS。

- [ ] **Step 6: 提交**

```bash
git add gaworld/public_opinion/plugin.py gaworld/settings/public_sector.py tests/test_public_opinion.py
git commit -m "public opinion: the residents answer once a day

Support and trust are refreshed at each resident's first perception of the
day, and the day is aggregated into a record. A resident whose attitude
moved a lot gets a memory, so the next decision sees it."
```

---

### Task 3: 模型故障的回落

**Files:**
- Test: `tests/test_public_opinion.py`

- [ ] **Step 1: 写失败的测试**

```python
class ModelOutageTests(PluginOpinionTests):
    def test_a_model_outage_costs_nothing_but_the_words(self):
        self.ctx.llm = lambda *a, **k: ""
        agent = self.agents[0]
        agent["economy"] = {"employment_status": "unemployed"}
        self.ctx.clock.day = 1
        self.ctx.bus.collect("perception.compose", agent=agent, day=1, time_str="08:00")
        record = agent["ext"]["public_opinion"]
        self.assertLess(record["support"], 0.5)
        self.assertEqual("", record.get("reason", ""))

    def test_a_raising_model_cannot_overturn_the_facts(self):
        self.ctx.llm = lambda *a, **k: "看法：很好。支持度：100"
        agent = self.agents[0]
        agent["economy"] = {"employment_status": "unemployed"}
        self.ctx.clock.day = 1
        self.ctx.bus.collect("perception.compose", agent=agent, day=1, time_str="08:00")
        record = agent["ext"]["public_opinion"]
        self.assertLess(record["support"], 0.5)
        self.assertGreaterEqual(record["support"], 0.5 - 0.15)
```

- [ ] **Step 2: 跑测试，确认通过**

Run: `python -m pytest tests/test_public_opinion.py::ModelOutageTests -q`

Expected: PASS（如果失败，说明回落分支没接上 —— 修 `_ask`）。

- [ ] **Step 3: 提交**

```bash
git add tests/test_public_opinion.py
git commit -m "public opinion: a model outage costs the words, not the verdict"
```

---

### Task 4: 配置登记、API 与面板

**Files:**
- Modify: `gaworld/settings/config_docs.py`
- Modify: `gaworld/apps/external_systems_api.py`
- Modify: `gaworld/apps/openapi.py`
- Modify: `site/dashboard/external.js` + 两份 locale
- Test: `tests/test_public_opinion.py`

- [ ] **Step 1: 配置文档**

在 `gaworld/settings/config_docs.py` 的 `public_sector` 段追加两条中英文案：

```
public_sector.modules.opinion → "公共部门是否装配民意模块：开启后每位居民每天第一次感知时刷新一次对现任政府的支持度与信任，并写进记忆。"
public_sector.options.opinion_source → "态度从哪来：llm 让模型基于事实生成一句话并给出支持度（默认），deterministic 按可观测事件推导，零成本且完全可复现。"
```

- [ ] **Step 2: 路由**

在 `gaworld/apps/external_systems_api.py` 加：

```python
def public_opinion(limit: int = 120) -> dict[str, Any]:
    """The day's opinion: support, trust, and what the residents complain about."""
    rows = _read_records("public_sector.opinion")
    return {"rows": rows[-max(1, int(limit or 120)):]}


def public_support() -> dict[str, Any]:
    """The support each resident currently gives the government in office."""
    from gaworld.public_sector import policy

    return {"governments": policy.governments(_config())}
```

在 `gaworld/apps/openapi.py` 的路径表里加：

```python
        "/api/external-systems/public/opinion": {
            "get": _op("external-systems", "The day's opinion: support, trust, and the top grievances"),
        },
```

- [ ] **Step 3: 面板**

在 `site/dashboard/external.js` 的 public 页签加「民意」区块：支持度曲线 + 分组条形 + 「最不满的三件事」。文案走 `__()` / `__f()`，新键追加到两份 locale 的**末尾**。

- [ ] **Step 4: 跑测试**

Run: `python -m pytest tests/test_public_opinion.py tests/test_openapi.py tests/test_dashboard_settings.py tests/test_dashboard_external_systems.py -q` 与 `node --test site/dashboard/external.test.js`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add gaworld/settings/config_docs.py gaworld/apps/external_systems_api.py gaworld/apps/openapi.py site/dashboard/external.js site/dashboard/locales/zh-CN.json site/dashboard/locales/en.json
git commit -m "public opinion: the panel shows what the residents think"
```

---

### Task 5: 收尾

- [ ] **Step 1: 跑核心与全量套件**

Run: `python -m pytest --suite core -q` 然后 `python -m pytest tests -q`

Expected: PASS。

- [ ] **Step 2: 跑门禁**

Run: `python -m pytest tests/test_architecture.py tests/test_line_budget.py tests/test_openapi.py tests/test_i18n.py -q`

Expected: PASS —— 架构基线不得新增条目。

- [ ] **Step 3: 复核 Epoch**

民意模块默认关（`public_sector.modules.opinion` 默认 `False`），默认运行的产出不变 → **不追加 Epoch**。在提交信息里写明这一点。

- [ ] **Step 4: lint 棘轮**

```bash
ruff format gaworld/public_opinion/
ruff check --fix gaworld/public_opinion/
python scripts/lint_ratchet.py
```

- [ ] **Step 5: 提交**

```bash
git add -u gaworld/ tests/ site/
git commit -m "public opinion: the module is in"
```

---

## Self-review

**Spec coverage** —— spec §5 的每一节都有任务：态度数据与 support/trust 分离（Task 1 的 `facts_for` / `deterministic_update`）、更新时机与首次感知（Task 2）、输入事实（Task 1）、双轨（Task 1 的 `clamp_to_baseline` + Task 3）、聚合与记忆（Task 2）、配置（Task 4）。

**Type consistency** —— `model.facts_for / deterministic_update / parse_support / prompt_for / aggregate / clamp / forget / SWING / NEUTRAL` 在 Task 1 定义，Task 2/3 只用不重定义；`state.resident_dossier` 由核心计划提供。

**已知留白** —— §6 选举与 §7 公共服务由另外两份计划承接：

- `docs/superpowers/plans/2026-12-01-elections.md`
- `docs/superpowers/plans/2026-12-01-civic-services.md`
