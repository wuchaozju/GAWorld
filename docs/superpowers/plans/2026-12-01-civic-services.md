# 公共服务 (Civic Services) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让学校、医院、诊所与政务窗口成为有质量、有容量、有覆盖范围的实体 —— 居民真的走到那儿就真的用上，而政府为它们出的钱进同一本账。

**Architecture:** 地点这一半已经存在：地图里已有 `education` / `medical` / `clinic` / `government` 分类的 POI，「学习 / 上课 / 看病 / 体检」本来就解析到它们，公务 / 警察 / 消防职业也指向 government POI。缺的是**服务属性**。新包 `gaworld/civic_services/` 给每个 POI 挂一份服务档案，政府按片区把日常预算摊进去提升 `quality`，居民到达时（`agent.moved`）结算服务获取。

**Tech Stack:** Python ≥3.11, pytest, `gaworld.kernel`（Plugin）, `gaworld.world.city_map`（POI 类别与片区）, `gaworld.health.model`, `gaworld.skills`.

**Spec:** `docs/proposals/2026-12-01-public-sector-v2.md`（第 4 期）

**前置：** `docs/superpowers/plans/2026-12-01-public-sector-core-finance.md`（预算账本 —— 公共服务的支出必须走那本账）。

---

## Hard constraints for every task

- 新代码只在 `gaworld/` 包内。
- 域内包不得 import `gaworld.apps`。
- `generative_city_sim.py` 有行数预算，不加行。
- 新 HTTP 路由登记进 `gaworld/apps/openapi.py`。
- 两份 locale 文件键相同、顺序相同。
- CSS 用 `site/tokens.css` 的 token，不硬编码色值。
- 测试里不碰 LLM。
- **工作区有别人的未提交改动，只暂存本任务碰到的文件。**
- 公共服务模块默认关（`public_sector.modules.services` 默认 `False`）→ 不追加 Epoch。

## Verified mechanics this plan relies on

| Fact | Where |
|---|---|
| 活动到 POI 类别的映射：「学习」「上课」→ education，「看病」「医院」「诊所」「体检」→ medical | `gaworld/world/city_map.py:1633`、`gaworld/world/city_map.py:1636` |
| 职业到工作地点的映射：「公务」「警察」「消防」→ government | `gaworld/world/city_map.py:1687` |
| 地图节点带 `category` 与 `district` 字段 | `gaworld/world/city_map.py:1993` |
| `agent.moved` 的载荷带 `agent`、`activity`、`movement`、`city_map`、`day`、`time_str`；`movement` 里有 `resolved_location` 与 `just_arrived` | `gaworld/sim/_stages.py:633` |
| 移动由 `gaworld.world.location.move_agent` 完成，通勤成本由它算出 | `gaworld/world/location.py:338` |
| 健康模型的每日更新在 `gaworld.health.model.daily_update`，事件带来的增量在 `event_health_deltas` / `apply_deltas` | `gaworld/health/model.py:403`、`gaworld/health/model.py:591` |

## File map

| File | Responsibility |
|---|---|
| `gaworld/civic_services/__init__.py` | **New**: 包标记 |
| `gaworld/civic_services/model.py` | **New**: 服务档案、预算分配、到达结算 |
| `gaworld/civic_services/plugin.py` | **New**: 装配服务档案、每日分配预算、挂 `agent.moved` |
| `gaworld/settings/public_sector.py` | **Modified**: `modules.services` 与 `civic_services` 默认值 |
| `gaworld/settings/config_docs.py` | **Modified**: 登记新键 |
| `gaworld/apps/external_systems_api.py` · `gaworld/apps/openapi.py` | **Modified**: `/api/external-systems/public/services` |
| `site/dashboard/external.js` + 两份 locale | **Modified**: 公共服务区块 |
| `tests/test_civic_services.py` | **New**: 服务档案、预算分配、到达结算 |

---

### Task 1: 服务档案与预算分配

**Files:**
- Create: `gaworld/civic_services/__init__.py`
- Create: `gaworld/civic_services/model.py`
- Test: `tests/test_civic_services.py`（新）

- [ ] **Step 1: 写失败的测试**

新建 `tests/test_civic_services.py`：

```python
"""公共服务实体：学校、医院、诊所与政务窗口。

地点这一半地图已经有了 —— 缺的是服务属性：质量、容量、覆盖，以及政府为
它出的那笔钱。居民走到那儿就真的用上，用得好不好取决于质量。
"""

from __future__ import annotations

import unittest

from gaworld.civic_services import model


class ProfileTests(unittest.TestCase):
    def test_a_school_poi_becomes_a_service(self):
        node = {"id": "n1", "name": "城关小学", "category": "education", "district": "老城"}
        profile = model.profile_for(node, owner="government")
        self.assertEqual("school", profile["kind"])
        self.assertEqual("老城", profile["coverage"])
        self.assertEqual(0.0, profile["quality"])

    def test_a_private_poi_gets_no_government_money(self):
        node = {"id": "n2", "name": "康宁医院", "category": "medical", "district": "新城"}
        profile = model.profile_for(node, owner="private")
        self.assertEqual("hospital", profile["kind"])
        self.assertEqual("private", profile["owner"])

    def test_a_poi_that_is_not_a_service_stays_none(self):
        self.assertIsNone(model.profile_for({"id": "n3", "category": "commerce"}, owner="government"))


class BudgetTests(unittest.TestCase):
    def test_the_budget_lifts_the_quality_of_the_covered_services(self):
        profiles = {
            "n1": {"id": "n1", "kind": "school", "quality": 0.0, "coverage": "老城"},
            "n2": {"id": "n2", "kind": "hospital", "quality": 0.0, "coverage": "新城"},
        }
        model.allocate(profiles, {"education_budget_daily": 1000.0, "health_budget_daily": 0.0},
                       population={"老城": 100, "新城": 100})
        self.assertGreater(profiles["n1"]["quality"], 0.0)
        self.assertEqual(0.0, profiles["n2"]["quality"])

    def test_a_private_service_is_not_lifted_by_the_budget(self):
        profiles = {
            "n1": {"id": "n1", "kind": "school", "quality": 0.0, "coverage": "老城", "owner": "private"},
        }
        model.allocate(profiles, {"education_budget_daily": 1000.0}, population={"老城": 100})
        self.assertEqual(0.0, profiles["n1"]["quality"])

    def test_the_quality_never_passes_one(self):
        profiles = {
            "n1": {"id": "n1", "kind": "school", "quality": 0.0, "coverage": "老城"},
        }
        model.allocate(profiles, {"education_budget_daily": 10_000_000.0}, population={"老城": 1})
        self.assertLessEqual(profiles["n1"]["quality"], 1.0)


class DeliveryTests(unittest.TestCase):
    def test_a_resident_at_a_good_school_gets_the_service(self):
        profile = {"id": "n1", "kind": "school", "quality": 0.8, "coverage": "老城"}
        outcome = model.deliver(profile, agent={"age": 9, "job": "学生"}, travel_minutes=10)
        self.assertTrue(outcome["served"])
        self.assertEqual(1.0, outcome["effect"])
        self.assertEqual("", outcome["grievance"])

    def test_a_resident_at_a_bad_school_gets_less_and_a_grievance(self):
        profile = {"id": "n1", "kind": "school", "quality": 0.2, "coverage": "老城"}
        outcome = model.deliver(profile, agent={"age": 9, "job": "学生"}, travel_minutes=10)
        self.assertTrue(outcome["served"])
        self.assertLess(outcome["effect"], 1.0)
        self.assertTrue(outcome["grievance"])

    def test_a_long_commute_cancels_the_benefit(self):
        profile = {"id": "n1", "kind": "school", "quality": 0.9, "coverage": "老城"}
        outcome = model.deliver(profile, agent={"age": 9, "job": "学生"}, travel_minutes=180)
        self.assertLessEqual(outcome["effect"], 0.0)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_civic_services.py -q`

Expected: FAIL —— `ModuleNotFoundError: No module named 'gaworld.civic_services'`。

- [ ] **Step 3: 实现 `model.py`**

新建 `gaworld/civic_services/__init__.py`（空文件），再新建 `gaworld/civic_services/model.py`：

```python
"""公共服务实体：学校、医院、诊所与政务窗口。

地点这一半地图已经有了 —— ``education`` / ``medical`` / ``clinic`` /
``government`` 分类的 POI，「学习」「看病」本来就解析到它们。缺的是**服务
属性**：质量、容量、覆盖，以及政府为它出的那笔钱。

三件事决定居民用得好不好：

* **质量** —— 政府按片区摊出来的日常预算换来的。
* **可达性** —— 好学校但太远，通勤长，净收益可能是负的。
* **达标线** —— ``quality >= 0.5`` 才算达标；不达标的效果按比例打折，
  并留下一件具体的不满。
"""

from __future__ import annotations

from typing import Any

#: POI 类别 → 服务种类。
KIND_OF: dict[str, str] = {
    "education": "school",
    "medical": "hospital",
    "clinic": "clinic",
    "government": "office",
}

#: 服务种类 → 哪一笔预算养它。
BUDGET_OF: dict[str, str] = {
    "school": "education_budget_daily",
    "hospital": "health_budget_daily",
    "clinic": "health_budget_daily",
    "office": "security_budget_daily",
}

#: 质量低于这条线算不达标。
SERVICE_FLOOR = 0.5

#: 每天每元预算能换多少质量（按片区人口折算前）。
QUALITY_PER_UNIT = 0.0002

#: 通勤超过这个分钟数，服务的净收益归零。
COMMUTE_LIMIT_MINUTES = 90.0


def profile_for(node: dict[str, Any], owner: str = "government") -> dict[str, Any] | None:
    """The service profile of a POI, or ``None`` if it is not a service."""
    category = str((node or {}).get("category") or "").lower()
    kind = KIND_OF.get(category)
    if kind is None:
        return None
    return {
        "id": str(node.get("id") or ""),
        "name": str(node.get("name") or ""),
        "kind": kind,
        "owner": str(owner or "government"),
        "quality": 0.0,
        "slots": 120,
        "coverage": str(node.get("district") or ""),
        "fee": 0.0,
    }


def allocate(
    profiles: dict[str, dict[str, Any]],
    budgets: dict[str, Any],
    population: dict[str, int],
) -> None:
    """Spread the day's service budgets over the services they cover.

    A private service is not lifted by the government's money: the
    government only sets a minimum standard for those.
    """
    for profile in (profiles or {}).values():
        budget_key = BUDGET_OF.get(str(profile.get("kind") or ""))
        if budget_key is None:
            continue
        try:
            budget = float((budgets or {}).get(budget_key, 0.0) or 0.0)
        except (TypeError, ValueError):
            budget = 0.0
        if budget <= 0 or str(profile.get("owner")) != "government":
            continue
        covered = max(1, int((population or {}).get(str(profile.get("coverage") or ""), 1)))
        lift = budget / covered * QUALITY_PER_UNIT
        profile["quality"] = round(min(1.0, float(profile.get("quality") or 0.0) + lift), 4)


def deliver(
    profile: dict[str, Any],
    agent: dict[str, Any],
    travel_minutes: int = 0,
) -> dict[str, Any]:
    """Settle one resident's use of a service.

    Returns ``served`` / ``effect`` / ``grievance``. A service that is
    too far away costs more than it gives, so the effect is zero and the
    resident has a grievance about the distance instead.
    """
    quality = float((profile or {}).get("quality") or 0.0)
    try:
        minutes = int(travel_minutes or 0)
    except (TypeError, ValueError):
        minutes = 0
    if minutes >= COMMUTE_LIMIT_MINUTES:
        return {
            "served": True,
            "effect": 0.0,
            "grievance": f"去{(profile or {}).get('name') or '那边'}太远了，来回要 {minutes} 分钟",
        }
    if quality >= SERVICE_FLOOR:
        return {"served": True, "effect": 1.0, "grievance": ""}
    effect = round(max(0.0, quality / SERVICE_FLOOR), 4)
    return {
        "served": True,
        "effect": effect,
        "grievance": f"{(profile or {}).get('name') or '那个地方'}的服务质量太差了",
    }
```

- [ ] **Step 4: 跑测试，确认通过**

Run: `python -m pytest tests/test_civic_services.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add gaworld/civic_services/ tests/test_civic_services.py
git commit -m "civic services: quality, reach and a floor

A POI is a place; a service is a place with quality, capacity and a
catchment. The budget lifts the government's own services, a private one
is only held to a standard, and a service too far away costs the resident
more than it gives."
```

---

### Task 2: 插件接线 —— 装配、预算与到达结算

**Files:**
- Create: `gaworld/civic_services/plugin.py`
- Modify: `gaworld/settings/public_sector.py`
- Test: `tests/test_civic_services.py`

- [ ] **Step 1: 写失败的测试**

追加到 `tests/test_civic_services.py`：

```python
class PluginServiceTests(unittest.TestCase):
    def setUp(self):
        import os
        import tempfile

        from gaworld.civic_services.plugin import CivicServicesPlugin
        from gaworld.kernel import build_kernel

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.tmp.name
        config = {
            "stateful": False,
            "random_seed": 3,
            "memory_dir": os.path.join(root, "memory"),
            "log_dir": os.path.join(root, "logs"),
            "records": {"output_dir": os.path.join(root, "records")},
            "public_sector": {
                "enabled": True,
                "government": "baseline",
                "modules": {"services": True},
                "options": {},
                "civic_services": {
                    "education_budget_daily": 1000.0,
                    "health_budget_daily": 0.0,
                    "security_budget_daily": 0.0,
                },
            },
        }
        self.ctx = build_kernel(config, load_entry_points=False)
        CivicServicesPlugin().setup(self.ctx)
        self.city_map = {
            "nodes": {
                "n1": {"id": "n1", "name": "城关小学", "category": "education", "district": "老城"},
                "n2": {"id": "n2", "name": "老城商店", "category": "commerce", "district": "老城"},
            },
            "districts": {"老城": 100},
        }
        self.agent = {
            "id": 1, "name": "A1", "age": 9, "job": "学生",
            "personality": "安静", "values": "好学", "daily_life": "上学",
            "state": {"emotion": 0.5, "stress": 0.5, "econ_security": 0.5, "risk_preference": 0.5},
        }
        self.ctx.set_agents([self.agent])

    def test_the_service_profiles_are_built_from_the_map(self):
        state = self.ctx.plugin_state("civic_services")
        self.assertIn("n1", state["profiles"])
        self.assertNotIn("n2", state["profiles"])

    def test_the_daily_budget_lifts_the_quality(self):
        self.ctx.clock.day = 1
        self.ctx.bus.emit(
            "on_day_start", config=self.ctx.config, day=1, agents=[self.agent],
            extension_state={},
        )
        profile = self.ctx.plugin_state("civic_services")["profiles"]["n1"]
        self.assertGreater(profile["quality"], 0.0)

    def test_arriving_at_a_service_settles_it(self):
        self.ctx.clock.day = 1
        self.ctx.bus.emit(
            "on_day_start", config=self.ctx.config, day=1, agents=[self.agent],
            extension_state={},
        )
        self.ctx.bus.emit(
            "agent.moved",
            agent=self.agent,
            activity="上学",
            movement={"resolved_location": "城关小学", "just_arrived": True,
                      "travel": {"minutes": 10}},
            city_map=self.city_map,
            day=1,
            time_str="08:00",
        )
        record = self.agent["ext"]["civic_services"]
        self.assertEqual(1, record["services"])
        self.assertGreater(record["last_effect"], 0.0)
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_civic_services.py::PluginServiceTests -q`

Expected: FAIL —— `ModuleNotFoundError: No module named 'gaworld.civic_services.plugin'`。

- [ ] **Step 3: 实现 `plugin.py`**

新建 `gaworld/civic_services/plugin.py`：

```python
"""CivicServicesPlugin — schools, clinics and counters as places with a service.

Inert unless ``public_sector.modules.services`` is on. While on:

- the city's POIs get a service profile at the start of the run: quality,
  capacity, catchment, and whether the government runs it.
- the day's service budgets are spread over the services they cover, so a
  government's spending shows up as quality rather than as a number nobody
  sees.
- a resident who arrives at a service **uses** it: the effect of what they
  get depends on the quality and on how far they had to travel. A service
  that falls short leaves a grievance, which the opinion module picks up.
- the day's service numbers land in ``public_sector.service``.
"""

from __future__ import annotations

from typing import Any

from gaworld.kernel import Plugin


class CivicServicesPlugin(Plugin):
    id = "civic_services"

    def setup(self, ctx):
        from gaworld.civic_services import model

        self._model = model
        section = ctx.config.get("public_sector") or {}
        modules = section.get("modules") if isinstance(section, dict) else None
        self._enabled = bool((modules or {}).get("services"))
        if not self._enabled:
            return
        self._budgets = dict(section.get("civic_services") or {})
        ctx.bus.on("on_simulation_start", self._start, priority=40)
        ctx.bus.on("on_day_start", self._allocate, priority=40)
        ctx.bus.on("agent.moved", self._arrive, priority=9)
        ctx.bus.on("on_day_end", self._record, priority=-47)

    # -- the profiles ---------------------------------------------------------

    def _start(self, hook_ctx):
        ctx = hook_ctx["sim"]
        city_map = hook_ctx.get("city_map") or {}
        state = ctx.plugin_state(self.id)
        profiles: dict[str, dict[str, Any]] = {}
        for node in (city_map.get("nodes") or {}).values():
            profile = self._model.profile_for(node, owner="government")
            if profile:
                profiles[profile["id"]] = profile
        state["profiles"] = profiles
        state["served"] = {}

    # -- the daily budget -----------------------------------------------------

    def _allocate(self, hook_ctx):
        ctx = hook_ctx["sim"]
        state = ctx.plugin_state(self.id)
        profiles = state.get("profiles") or {}
        if not profiles:
            return
        population = self._population_of(ctx, hook_ctx.get("city_map") or {})
        self._model.allocate(profiles, self._budgets, population)
        state["population"] = population

    def _population_of(self, ctx, city_map) -> dict[str, int]:
        """How many residents live in each district."""
        counts: dict[str, int] = {}
        for node in (city_map.get("nodes") or {}).values():
            district = str(node.get("district") or "")
            counts.setdefault(district, 0)
        for agent in ctx.agents or []:
            if not isinstance(agent, dict):
                continue
            district = str(agent.get("district") or "")
            if district:
                counts[district] = counts.get(district, 0) + 1
        return counts

    # -- arriving -------------------------------------------------------------

    def _arrive(self, hook_ctx):
        """Settle the service a resident just walked into."""
        ctx = hook_ctx["sim"]
        agent = hook_ctx.get("agent")
        if not isinstance(agent, dict):
            return
        movement = hook_ctx.get("movement") or {}
        if not movement.get("just_arrived"):
            return
        state = ctx.plugin_state(self.id)
        profiles = state.get("profiles") or {}
        location = str(movement.get("resolved_location") or "")
        profile = profiles.get(location)
        if profile is None:
            for candidate in profiles.values():
                if str(candidate.get("name") or "") == location:
                    profile = candidate
                    break
        if profile is None:
            return
        travel = movement.get("travel") or {}
        outcome = self._model.deliver(profile, agent, travel.get("minutes", 0))
        ext = ctx.agent_ext(agent, self.id)
        ext["services"] = int(ext.get("services") or 0) + 1
        ext["last_effect"] = outcome["effect"]
        ext["last_service"] = profile["id"]
        if outcome.get("grievance"):
            ext["grievance"] = str(outcome["grievance"])[:200]
        state.setdefault("served", {}).setdefault(profile["id"], 0)
        state["served"][profile["id"]] += 1

    # -- the day's record -----------------------------------------------------

    def _record(self, hook_ctx):
        ctx = hook_ctx["sim"]
        if ctx.recorder is None:
            return
        state = ctx.plugin_state(self.id)
        profiles = state.get("profiles") or {}
        served = state.get("served") or {}
        ctx.recorder.record(
            "public_sector.service",
            {
                "run": ctx.plugin_state("public_sector").get("run"),
                "day": hook_ctx.get("day"),
                "government": ctx.plugin_state("public_sector").get("government"),
                "budgets": dict(self._budgets),
                "services": [
                    {
                        "id": profile["id"],
                        "name": profile.get("name"),
                        "kind": profile.get("kind"),
                        "coverage": profile.get("coverage"),
                        "quality": profile.get("quality"),
                        "served": int(served.get(profile["id"], 0)),
                    }
                    for profile in profiles.values()
                ],
            },
        )
        state["served"] = {}
```

**注意**：`_allocate` 依赖 `_population_of`，两者都要实现。`_population_of` 的片区人口来自 `agent["district"]`；若居民的档案里没有这个字段，计数会是 0，`allocate` 里的 `max(1, …)` 会兜住，不会除零。

- [ ] **Step 4: 配置默认值**

在 `gaworld/settings/public_sector.py` 的 `"public_sector"` 返回值里加：

```python
            # Public services: the daily budgets that lift a service's quality.
            "civic_services": {
                "education_budget_daily": 0.0,
                "health_budget_daily": 0.0,
                "security_budget_daily": 0.0,
            },
```

- [ ] **Step 5: 跑测试，确认通过**

Run: `python -m pytest tests/test_civic_services.py -q`

Expected: PASS。

- [ ] **Step 6: 提交**

```bash
git add gaworld/civic_services/plugin.py gaworld/settings/public_sector.py tests/test_civic_services.py
git commit -m "civic services: the map's places become services

A POI gets a profile at the start of the run, the day's budgets lift the
government's own services, and a resident who arrives uses the service —
how well it goes depends on the quality and on how far they had to travel."
```

---

### Task 3: 接入技能与健康

**Files:**
- Modify: `gaworld/civic_services/plugin.py`
- Test: `tests/test_civic_services.py`

- [ ] **Step 1: 写失败的测试**

```python
class OutcomeTests(unittest.TestCase):
    def test_a_good_school_moves_the_skills_faster(self):
        from gaworld.civic_services import model

        before = 0.1
        after = model.learning_gain(before, effect=1.0)
        self.assertGreater(after, before)

    def test_a_bad_school_moves_them_less(self):
        from gaworld.civic_services import model

        self.assertLess(model.learning_gain(0.1, effect=0.2), model.learning_gain(0.1, effect=1.0))

    def test_a_good_clinic_heals_faster(self):
        from gaworld.civic_services import model

        self.assertGreater(model.recovery_factor(1.0), model.recovery_factor(0.3))
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_civic_services.py::OutcomeTests -q`

Expected: FAIL —— `model.learning_gain` 不存在。

- [ ] **Step 3: 实现**

在 `gaworld/civic_services/model.py` 末尾加：

```python
#: 一次有效的学校服务把技能推进多少。
LEARNING_STEP = 0.02


def learning_gain(current: float, effect: float) -> float:
    """The skill a resident walks away with.

    The service does not teach; it makes the resident's own learning
    faster. A poor school slows it down.
    """
    value = float(current or 0.0) + LEARNING_STEP * max(0.0, float(effect or 0.0))
    return round(min(1.0, value), 4)


def recovery_factor(effect: float) -> float:
    """How much faster a resident recovers when the clinic is any good."""
    return round(0.5 + 0.5 * max(0.0, min(1.0, float(effect or 0.0))), 4)
```

在 `gaworld/civic_services/plugin.py` 的 `_arrive` 里，`ext["last_service"] = profile["id"]` 之后加：

```python
        if profile.get("kind") == "school":
            skills = agent.get("skills")
            if isinstance(skills, dict):
                for key in list(skills)[:3]:
                    skills[key] = self._model.learning_gain(
                        skills.get(key, 0.0), outcome["effect"]
                    )
```

在 `gaworld/health/model.py` 的 `daily_update` 里，读一个 `civic_services` 的恢复系数：把恢复速度乘上 `gaworld.civic_services.model.recovery_factor(最后一次的服务效果)`。实现时先跑

```bash
grep -n "def daily_update" -A 40 gaworld/health/model.py
```

找到恢复那一段，把它的系数换成：

```python
    from gaworld.civic_services import model as cs_model

    service = agent.get("ext", {}).get("civic_services") or {}
    service_factor = cs_model.recovery_factor(service.get("last_effect", 0.0))
```

再乘进恢复量。**注意**：`gaworld/health/` 不得反向依赖 `gaworld/apps`，但依赖 `gaworld/civic_services` 是允许的（域内包之间的依赖不受限）。

- [ ] **Step 4: 跑测试，确认通过**

Run: `python -m pytest tests/test_civic_services.py tests/test_health.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add gaworld/civic_services/model.py gaworld/civic_services/plugin.py gaworld/health/model.py tests/test_civic_services.py
git commit -m "civic services: a good school and a good clinic show up in the outcome

The service does not teach and does not heal; it makes the resident's own
learning and recovery faster, and a poor service slows both down."
```

---

### Task 4: 配置登记、API 与面板

**Files:**
- Modify: `gaworld/settings/config_docs.py`
- Modify: `gaworld/apps/external_systems_api.py`
- Modify: `gaworld/apps/openapi.py`
- Modify: `site/dashboard/external.js` + 两份 locale
- Test: `tests/test_civic_services.py`

- [ ] **Step 1: 配置文档**

追加四条中英文案：

```
public_sector.modules.services → "公共部门是否装配公共服务模块：开启后学校、医院、诊所与政务窗口成为有质量与容量的实体，居民走到那儿就真的用上。"
public_sector.civic_services.education_budget_daily → "教育日常预算：按片区摊到辖区内的学校上，换成它们的服务质量。"
public_sector.civic_services.health_budget_daily → "医疗日常预算：按片区摊到辖区内的医院与诊所上。"
public_sector.civic_services.security_budget_daily → "政务与安全日常预算：摊到辖区内的政务窗口上。"
```

- [ ] **Step 2: 路由**

在 `gaworld/apps/external_systems_api.py` 加：

```python
def public_services(limit: int = 30) -> dict[str, Any]:
    """Every public service, its quality and how many people used it."""
    rows = _read_records("public_sector.service")
    return {"rows": rows[-max(1, int(limit or 30)):]}
```

在 `gaworld/apps/openapi.py` 加：

```python
        "/api/external-systems/public/services": {
            "get": _op("external-systems", "Every public service, its quality and how many people used it"),
        },
```

- [ ] **Step 3: 面板**

在 public 页签加「公共服务」区块：按片区的 quality 热力 + 今日服务量。文案走 `__()` / `__f()`，新键追加到两份 locale 的末尾；颜色一律用 `site/tokens.css` 的 token。

- [ ] **Step 4: 跑测试**

Run: `python -m pytest tests/test_civic_services.py tests/test_openapi.py tests/test_dashboard_external_systems.py -q` 与 `node --test site/dashboard/external.test.js`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add gaworld/settings/config_docs.py gaworld/apps/external_systems_api.py gaworld/apps/openapi.py site/dashboard/external.js site/dashboard/locales/zh-CN.json site/dashboard/locales/en.json
git commit -m "civic services: the panel shows what the city got for its money"
```

---

### Task 5: 收尾

- [ ] **Step 1: 跑核心与全量套件**

Run: `python -m pytest --suite core -q` 然后 `python -m pytest tests -q`

Expected: PASS。

- [ ] **Step 2: 跑门禁**

Run: `python -m pytest tests/test_architecture.py tests/test_line_budget.py tests/test_openapi.py tests/test_i18n.py -q`

Expected: PASS。

- [ ] **Step 3: 复核 Epoch**

公共服务模块默认关 → 默认运行的产出不变 → **不追加 Epoch**。注意 `gaworld/health/model.py` 的改动在公共服务模块**关闭时**也生效 —— 所以那处改动必须写成「没有服务记录时系数为 1.0」，否则默认运行会变。实现后用

```bash
git diff <base> -- gaworld/health/model.py
```

确认系数在缺省路径上是 1.0。

- [ ] **Step 4: lint 棘轮**

```bash
ruff format gaworld/civic_services/
ruff check --fix gaworld/civic_services/ gaworld/health/model.py
python scripts/lint_ratchet.py
```

- [ ] **Step 5: 提交**

```bash
git add -u gaworld/ tests/ site/
git commit -m "civic services: the module is in"
```

---

## Self-review

**Spec coverage** —— spec §7 的每一节都有任务：载体（Task 1 的 `profile_for`）、服务档案（Task 1）、政府怎么配置（Task 1 的 `allocate` + Task 4 的配置）、到达结算（Task 2 的 `_arrive`）、可达性（Task 1 的 `deliver`）、闭环（Task 2 的 `_allocate` 与核心计划的预算账本共用）、接入 skills/health（Task 3）。

**Type consistency** —— `model.profile_for/allocate/deliver/learning_gain/recovery_factor` 在 Task 1 与 Task 3 定义；Task 2 只用不重定义。

**已知留白** —— 公共服务的支出接入核心计划的预算账本（`public_sector.fiscal` 的 `outlay`）在本计划里只做到「预算 → quality」这一半；把 `civic_services` 的三项预算计入账本的 `outlay`，需要核心计划的 `ledger.py` 在 Task 9 里加一条读取 —— 实施时在 `gaworld/public_sector/ledger.py` 的 `_settle_fiscal` 之前把 `civic_services` 的三项预算加进 `program_out`，并用 `finance.move_government_pool` 记一笔 `"civic_services"` 的原因。
