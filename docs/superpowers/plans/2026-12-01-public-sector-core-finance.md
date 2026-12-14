# 政府核心与财政 (Public Sector Core & Finance) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 修掉公共部门的三个缺陷，并给它一本能审计的预算账本和一层会打折的政策执行 —— 让政府成为可检验的因果变量，而不只是改写经济规则的旋钮。

**Architecture:** 核心插件 `gaworld/public_sector/` 继续持有唯一一份政府状态（`ctx.plugin_state("public_sector")`），并新增三个纯函数模块：`offices.py`（处室能力与执行曲线）、`commitments.py`（承诺继承与违约）、`ledger.py`（预算账本与赤字策略），外加 `state.py` 作为跨插件的唯一读写出口。经济模块加一个收口函数 `finance.move_government_pool(runtime, delta, reason, day)`，所有碰政府池的路径都走它，于是收入与支出能被分开记账。预算留在核心，不单独成插件 —— 账本和「每天改写经济规则」是同一件事。

**Tech Stack:** Python ≥3.11, pytest, `gaworld.kernel`（Plugin / EventBus / SimContext）, `gaworld.economy.finance`, `gaworld.apps`（HTTP + openapi）, vanilla JS + CSS in `site/dashboard/`.

**Spec:** `docs/proposals/2026-12-01-public-sector-v2.md`（第 0 期与第 1 期）

> **已实施。** 第 0、1 期已落地（2026-12-04），落地过程中有六处语义被测试逼着改过 ——
> 赤字机制、法令与纲领的差别、紧缩公式等 —— 全部记在设计文档的
> [§14 实施中的修正](../../proposals/2026-12-01-public-sector-v2.md) 一节里。
> 本计划下面的步骤是**当时的写法**，与最终行为不一致的地方以那一节为准。

---

## Hard constraints for every task

- 新代码只在 `gaworld/` 包内，不加新的根目录模块。
- `generative_city_sim.py` 有行数预算（`tests/test_line_budget.py`）—— 不加行。
- 每个新 HTTP 路由都要登记进 `gaworld/apps/openapi.py`（`tests/test_openapi.py` 对未登记路由直接失败）。
- 两份 locale 文件（`site/dashboard/locales/zh-CN.json` 与 `en.json`）必须键相同、顺序相同（`tests/test_i18n.py`），新键追加在两个文件的末尾。
- CSS 用 `site/tokens.css` 的 token，不硬编码色值。
- 测试里不碰 LLM。
- **工作区有别人的未提交改动。只暂存本任务碰到的文件**（`git add <具体路径>`，不要 `git add .`）。
- 公共部门默认关，新开关默认关 → **不追加 Epoch**（判定依据见 spec §13；若你打算把政府流量加进 `conservation_audit.csv` 的列，那就必须追加，先回头问）。
- 域内包不得 import `gaworld.apps`（`tests/test_architecture.py` 硬门禁）。

## Verified mechanics this plan relies on

| Fact | Where |
|---|---|
| `ctx.plugin_state("public_sector")` 是跨插件共享状态的合法出口；文档原话「其他插件可以读，但不得 import 拥有者的内部」 | `gaworld/kernel/context.py:40` |
| `ctx.agent_ext(agent, "public_sector")` 是每个居民自己的命名空间 | `gaworld/kernel/context.py:48` |
| `ctx.rng` 是按 `config["random_seed"]` 播的 `random.Random` | `gaworld/kernel/context.py:87` |
| `ctx.bus.collect(event, **ctx)` 会把每个 handler 返回的 list 展平 | `gaworld/kernel/bus.py:130` |
| tick 管线收集 `perception.compose`（拼进 `step_env_context`）与 `perception.sections`（渲染进提示词的 extra_sections） | `gaworld/sim/_stages.py:319`、`gaworld/sim/_stages.py:338` |
| 快进/长周期管线**不发** `perception.compose`，它收集的是 `fast_forward.perception.sections` | `generative_city_sim.py:2641` |
| `organizations` 插件同时订阅 `fast_forward.perception.sections` 的现成写法 | `gaworld/organizations/plugin.py:35` |
| 经济模块的运行态在 `extension_state["economy_module"]`，`sectors` 是其中的部门池字典 | `gaworld/economy/finance.py:406` |
| 碰政府池的四处：医保报销 `_check_daily_shocks`、仪表盘注资 `_apply_sector_intervention`、彩票 `credit_event_bonus`、税费与奖金税 `on_day_end` | `gaworld/economy/finance.py:1104`、`:1602`、`:1757`、`:3021`、`:3112` |
| `conservation_audit.csv` 的列是显式白名单 `audit_fields`，加列就改变了默认运行的产物 | `gaworld/economy/finance.py:3322` |
| 公共部门的转移支付是直接改 `sectors["government"]`，双边记账所以守恒审计照过 | `gaworld/public_sector/plugin.py:275` |
| `derive_economy(base, policies)` 的签名不变；policies 里 `None` 表示「沿用经济系统自己的设置」 | `gaworld/public_sector/policy.py:172` |
| `policy.LEVERS` 是 8 根杠杆的唯一目录，`policy.TRANSFERS` 是 3 种转移支付 | `gaworld/public_sector/policy.py:54`、`gaworld/public_sector/policy.py:34` |
| 公共部门的现有测试用 `build_kernel` + `EconomyPlugin().setup(ctx)` + `PublicSectorPlugin().setup(ctx)` 驱动真实经济 | `tests/test_public_sector.py:153` |

## File map

| File | Responsibility |
|---|---|
| `gaworld/public_sector/policy.py` | **Modified**: 加 `policies_with()` —— 政府档案的政策叠加在册法令之后 |
| `gaworld/public_sector/offices.py` | **New**: 处室归属、能力值、执行曲线（`advance`）、登记率 |
| `gaworld/public_sector/commitments.py` | **New**: 承诺的资格谓词文法、保底下限、违约标记 |
| `gaworld/public_sector/ledger.py` | **New**: 年化收入、赤字率、赤字策略（举债/紧缩/冻结）、绩效指标 |
| `gaworld/public_sector/state.py` | **New**: 政府状态的唯一读写出口，供其它插件调用 |
| `gaworld/public_sector/plugin.py` | **Modified**: 瘦身 —— decrees 写 overrides 不写 config；每日推进执行曲线；结算日账并记 fiscal/metrics/deficit |
| `gaworld/settings/public_sector.py` | **Modified**: 新增 `options` / `modules` / `civic_services` 默认值 |
| `gaworld/economy/finance.py` | **Modified**: 新增 `move_government_pool()`；所有碰池子的路径改走它 |
| `gaworld/apps/external_systems_api.py` | **Modified**: 新增 fiscal/metrics/commitments 的 GET 路由 |
| `gaworld/apps/openapi.py` | **Modified**: 登记上面每个新路由 |
| `gaworld/settings/config_docs.py` | **Modified**: 登记每个新配置键的中英文案 |
| `site/dashboard/external.js` | **Modified**: public 页签加「公告 vs 实际生效」双列与财政/绩效两块 |
| `site/dashboard/locales/zh-CN.json` · `en.json` | **Modified**: 新面板文案 |
| `tests/test_public_sector.py` | **Modified**: 执行曲线、承诺、赤字、回归用例 |
| `tests/test_economy_gov_flow.py` | **New**: 政府池收口与流量记账 |
| `tests/test_public_sector_api.py` | **New**: 新路由与 openapi 登记 |

---

### Task 1: decree 不再污染全局 CONFIG

`decree` 现在原地改 `ctx.config` 里该政府的 `policies`，而 `on_simulation_end` 只还原 `economy`。`ctx.config` 就是全局 `CONFIG` 本体（`generative_city_sim.py:2219` 传的就是它），所以一次 decree 之后进程内的配置永久变了。改法：**法令记在插件状态里，政府档案一个字都不动。**

**Files:**
- Modify: `gaworld/public_sector/policy.py`（新增 `policies_with`）
- Modify: `gaworld/public_sector/plugin.py`（`decree` 与 `_apply` 改用 overrides；`_restore` 清 overrides）
- Test: `tests/test_public_sector.py`

- [ ] **Step 1: 写失败的测试**

追加到 `tests/test_public_sector.py` 的 `PluginRunTests` 类里：

```python
    def test_a_decree_does_not_mutate_the_config_it_reads(self):
        ctx, _agents = self._world("welfare")
        before = deepcopy(ctx.config["public_sector"]["governments"]["welfare"]["policies"])
        ctx.clock.day = 2
        ctx.controller.intervene(
            "public_sector.decree", ctx, lever="min_hourly_wage", value=18, note="上调"
        )
        after = ctx.config["public_sector"]["governments"]["welfare"]["policies"]
        self.assertEqual(before, after)
        row = self._records("public_sector.decree")[-1]
        self.assertEqual(18.0, row["to"])
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_public_sector.py::PluginRunTests::test_a_decree_does_not_mutate_the_config_it_reads -q`

Expected: FAIL —— `after` 与 `before` 不相等（`min_hourly_wage` 变成了 18.0）。

- [ ] **Step 3: 实现**

在 `gaworld/public_sector/policy.py` 的 `policies_of` 之后加：

```python
def policies_with(government: dict[str, Any], overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """The government's own policies with the live decrees layered on top.

    A decree is law, not a setting: it is kept beside the government rather
    than written into it, so a run never mutates the config it read.
    """
    policies = dict(policies_of(government))
    for key, value in (overrides or {}).items():
        policies[str(key)] = value
    return policies
```

在 `gaworld/public_sector/plugin.py` 的 `_apply` 里，把

```python
        economy = self._policy.derive_economy(state["base_economy"], self._policy.policies_of(government))
```

换成

```python
        economy = self._policy.derive_economy(
            state["base_economy"],
            self._policy.policies_with(government, (state.get("overrides") or {}).get(gid)),
        )
```

在 `decree` 里，把

```python
        policies = government.setdefault("policies", {})
        old_value = policies.get(lever)
        before = deepcopy(ctx.config.get("economy") or {})
        policies[lever] = new_value
        base = state.get("base_economy") or before
        economy = self._policy.derive_economy(base, self._policy.policies_of(government))
```

换成

```python
        overrides = state.setdefault("overrides", {}).setdefault(gid, {})
        old_value = overrides.get(str(lever), self._policy.policies_of(government).get(str(lever)))
        before = deepcopy(ctx.config.get("economy") or {})
        overrides[str(lever)] = new_value
        base = state.get("base_economy") or before
        economy = self._policy.derive_economy(
            base, self._policy.policies_with(government, overrides)
        )
```

在 `_restore` 里，第一行之后加一行：

```python
        state.pop("overrides", None)
```

- [ ] **Step 4: 跑测试，确认通过**

Run: `python -m pytest tests/test_public_sector.py -q`

Expected: PASS（36 个用例全绿）。

- [ ] **Step 5: 提交**

```bash
git add gaworld/public_sector/policy.py gaworld/public_sector/plugin.py tests/test_public_sector.py
git commit -m "public sector: a decree is law, not a setting

The decree intervention wrote the new value straight into the government
profile inside ctx.config, which is the global CONFIG object, and only the
economy was put back at the end of the run. The policies now live beside
the government as overrides and the config is never touched."
```

---

### Task 2: 政府池为负时停止发放转移支付

池子为负也照发钱：转移支付双边记账，货币守恒审计照样通过，但钱是凭空造的。本期先做最小的一步：**没钱就不发**，并把这件事记下来。完整的举债 / 紧缩策略在 Task 9。

**Files:**
- Modify: `gaworld/public_sector/plugin.py`（`_pay_transfers`）
- Test: `tests/test_public_sector.py`

- [ ] **Step 1: 写失败的测试**

```python
    def test_an_empty_pool_stops_the_payout_and_says_so(self):
        ctx, agents = self._world("welfare")
        self.ext["economy_module"]["sectors"]["government"] = -100.0
        before = {a["id"]: a["economy"]["lifetime_income"] for a in agents}
        self._day(ctx, agents, 1)
        gained = {a["id"]: round(a["economy"]["lifetime_income"] - before[a["id"]], 2) for a in agents}
        self.assertEqual(0.0, gained[2])
        self.assertEqual(0.0, gained[3])
        deficits = self._records("public_sector.deficit")
        self.assertTrue(deficits)
        self.assertEqual(-100.0, deficits[-1]["pool"])
        self.assertEqual("pool_empty", deficits[-1]["reason"])
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_public_sector.py::PluginRunTests::test_an_empty_pool_stops_the_payout_and_says_so -q`

Expected: FAIL —— 转移支付照发（`gained[2]` 是 80.0 而不是 0.0）。

- [ ] **Step 3: 实现**

在 `gaworld/public_sector/plugin.py` 的 `_pay_transfers` 里，在

```python
        sectors = economy.get("sectors")
```

之后立刻插入：

```python
        pool = round(float((sectors or {}).get("government", 0.0) or 0.0), 2)
        if pool <= 0:
            if ctx.recorder is not None:
                ctx.recorder.record(
                    "public_sector.deficit",
                    {
                        "run": state.get("run"),
                        "day": hook_ctx.get("day"),
                        "government": state.get("government"),
                        "pool": pool,
                        "reason": "pool_empty",
                    },
                )
            return
```

- [ ] **Step 4: 跑测试，确认通过**

Run: `python -m pytest tests/test_public_sector.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add gaworld/public_sector/plugin.py tests/test_public_sector.py
git commit -m "public sector: an empty pool stops the payout

Benefits were paid out of a pool that had gone negative. Both sides were
booked, so the money-conservation audit still passed while the money was
made up. The payout now stops at an empty pool and the event is recorded."
```

---

### Task 3: 快进管线里居民也能听到政府

`perception.compose` 只在 tick 管线发；快进与长周期管线收集的是 `fast_forward.perception.sections`。公共部门只订阅了前者 —— 所以 `--fast-forward` 跑的长周期仿真里，居民**永远**收不到施政简报和公告。这条最要紧，因为长周期跑恰好是研究主场景。

**Files:**
- Modify: `gaworld/public_sector/plugin.py`（`setup` 里加两个订阅）
- Test: `tests/test_public_sector.py`

- [ ] **Step 1: 写失败的测试**

```python
    def test_the_fast_forward_pipeline_also_reaches_residents(self):
        ctx, agents = self._world("welfare")
        ctx.clock.day = 1
        sections = ctx.bus.collect(
            "fast_forward.perception.sections",
            agent=agents[0], day=1, time_str="fast_forward",
        )
        self.assertTrue(any("公共部门" in str(s) for s in sections))

    def test_an_announcement_reaches_the_fast_forward_pipeline(self):
        ctx, agents = self._world("welfare")
        ctx.clock.day = 1
        ctx.controller.intervene("public_sector.broadcast", ctx, message="明日起停水。")
        sections = ctx.bus.collect(
            "fast_forward.perception.sections",
            agent=agents[0], day=1, time_str="fast_forward",
        )
        self.assertTrue(any("市政府公告" in str(s) for s in sections))
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_public_sector.py::PluginRunTests::test_the_fast_forward_pipeline_also_reaches_residents -q`

Expected: FAIL —— sections 里没有「公共部门」。

- [ ] **Step 3: 实现**

在 `gaworld/public_sector/plugin.py` 的 `setup` 里，把

```python
        ctx.bus.on("perception.compose", self._brief, priority=5)
        ctx.bus.on("perception.compose", self._announcement, priority=4)
```

换成

```python
        ctx.bus.on("perception.compose", self._brief, priority=5)
        ctx.bus.on("perception.compose", self._announcement, priority=4)
        # The fast-forward / long-horizon pipeline never emits
        # `perception.compose`; it collects `fast_forward.perception.sections`
        # instead. Without this, residents in a --fast-forward run never hear
        # from the government at all.
        ctx.bus.on("fast_forward.perception.sections", self._brief, priority=5)
        ctx.bus.on("fast_forward.perception.sections", self._announcement, priority=4)
```

- [ ] **Step 4: 跑测试，确认通过**

Run: `python -m pytest tests/test_public_sector.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add gaworld/public_sector/plugin.py tests/test_public_sector.py
git commit -m "public sector: the government reaches the fast-forward pipeline

perception.compose only fires in the tick pipeline; the long-horizon one
collects fast_forward.perception.sections. The brief and the announcements
were therefore invisible to every resident of a --fast-forward run."
```

---

### Task 4: 政府池收口，收入与支出能分开

今天政府**看不到**自己的收入端：经济模块只往池子里加钱，不记账，于是「赤字率」是猜的。改法：加一个收口函数，所有碰池子的路径都走它，池子余额照旧变，只是多记一笔流量。**算术完全不变**，`conservation_audit.csv` 的列不动 → 默认运行的产物不变。

**Files:**
- Modify: `gaworld/economy/finance.py`（新增 `move_government_pool`；改五处调用）
- Modify: `gaworld/public_sector/plugin.py`（转移支付走收口）
- Test: `tests/test_economy_gov_flow.py`（新文件）

- [ ] **Step 1: 写失败的测试**

新建 `tests/test_economy_gov_flow.py`：

```python
"""The government pool's books: one way in, one way out, and a flow record.

The public sector's ledger needs revenue and outlay *separated* — a balance
that only moves tells you nothing about whether the government is solvent.
So every path that touches the pool books its flow, and the arithmetic is
unchanged.
"""

from __future__ import annotations

import os
import tempfile
import unittest

from gaworld.economy import finance
from gaworld.economy.plugin import EconomyPlugin
from gaworld.kernel import build_kernel


class GovernmentPoolFlowTests(unittest.TestCase):
    def setUp(self):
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
        }
        self.ctx = build_kernel(config, load_entry_points=False)
        EconomyPlugin().setup(self.ctx)
        self.ext = {}
        self.ctx.bus.emit(
            "on_simulation_start",
            config=self.ctx.config,
            agents=[],
            extension_state=self.ext,
        )
        self.runtime = self.ext["economy_module"]

    def test_a_move_books_the_flow_and_moves_the_balance(self):
        finance.move_government_pool(self.runtime, 500.0, "tax", day=1)
        self.assertEqual(500.0, self.runtime["sectors"]["government"])
        flow = self.runtime["gov_flow"]["1"]
        self.assertEqual(500.0, flow["in"])
        self.assertEqual(0.0, flow["out"])
        self.assertEqual(500.0, flow["by_reason"]["tax"])

    def test_an_outflow_is_booked_as_an_outflow(self):
        finance.move_government_pool(self.runtime, -120.0, "pension", day=2)
        self.assertEqual(-120.0, self.runtime["sectors"]["government"])
        flow = self.runtime["gov_flow"]["2"]
        self.assertEqual(0.0, flow["in"])
        self.assertEqual(120.0, flow["out"])
        self.assertEqual(-120.0, flow["by_reason"]["pension"])

    def test_the_pool_still_totals_out(self):
        before = finance._system_total([], self.runtime["sectors"])
        finance.move_government_pool(self.runtime, 100.0, "tax", day=1)
        finance.move_government_pool(self.runtime, -40.0, "welfare", day=1)
        after = finance._system_total([], self.runtime["sectors"])
        self.assertAlmostEqual(before + 60.0, after, places=2)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_economy_gov_flow.py -q`

Expected: FAIL —— `AttributeError: module 'gaworld.economy.finance' has no attribute 'move_government_pool'`。

- [ ] **Step 3: 实现收口函数**

在 `gaworld/economy/finance.py` 的 `_sector_add` 之后加：

```python
def move_government_pool(runtime, delta, reason="", day=None):
    """Move money in or out of the government pool and book the flow.

    Every path that touches the pool goes through here, so the public
    sector's ledger can split revenue from outlay instead of inferring it
    from the balance's day-to-day delta. The arithmetic is unchanged — this
    only adds a record.

    ``runtime`` is the economy module's runtime dict (the one that holds
    ``sectors``); ``day`` is the simulation day the movement belongs to.
    """
    if not isinstance(runtime, dict):
        return 0.0
    sectors = runtime.get("sectors")
    if not isinstance(sectors, dict):
        return 0.0
    amount = round(_to_float(delta, 0.0), 2)
    sectors["government"] = round(_to_float(sectors.get("government"), 0.0) + amount, 2)
    flows = runtime.setdefault("gov_flow", {})
    key = str(day)
    flow = flows.get(key)
    if not isinstance(flow, dict):
        flow = {"day": day, "in": 0.0, "out": 0.0, "by_reason": {}}
        flows[key] = flow
    side = "in" if amount >= 0 else "out"
    flow[side] = round(float(flow.get(side, 0.0) or 0.0) + abs(amount), 2)
    if reason:
        reasons = flow.setdefault("by_reason", {})
        reasons[str(reason)] = round(float(reasons.get(reason, 0.0) or 0.0) + amount, 2)
    return sectors["government"]
```

- [ ] **Step 4: 把五处碰池子的路径改走收口**

逐处替换（文件 `gaworld/economy/finance.py`）：

1. **医保报销**（约 1104 行，在 `_check_daily_shocks` 里）：把
   `_sector_add(sectors, "government", -reimbursed)` 换成
   `move_government_pool(runtime, -reimbursed, "medical_reimbursement", day=day)`。
   `_check_daily_shocks` 的签名加一个 `runtime=None` 参数，函数体开头加
   `runtime = runtime if isinstance(runtime, dict) else {}`，并在
   `on_day_start` 里的调用处（2797 行附近）补上 `runtime=runtime`。
   `day` 取 `context.get("day")` —— `on_day_start(context)` 拿得到。

2. **仪表盘注资**（约 1602 行，在 `_apply_sector_intervention(runtime, sectors, deltas)` 里）：
   把 `_sector_add(sectors, name, amount)` 换成
   `move_government_pool(runtime, amount, f"intervention:{name}", day=day)`。
   该函数加一个 `day=None` 参数，由它的调用方传入。

3. **彩票 / 国家抽成**（约 1757 行，在 `credit_event_bonus(agent, category, amount, context=None)` 里）：
   把 `_sector_add(sectors, "government", -value)` 换成
   `move_government_pool(runtime, -value, "state_share", day=day)`，
   其中 `runtime = _economy_state(context)`、`day = (context or {}).get("day")`。
   `context` 可能是 `None`，这时退回到 `_sector_add`（少记一笔流量，但不丢钱）。

4. **个税与社保**（约 3021 行，在 `on_day_end(context)` 里）：
   把 `_sector_add(sectors, "government", round(withheld - hf_indiv, 2))` 换成
   `move_government_pool(runtime, round(withheld - hf_indiv, 2), "tax_and_insurance", day=day)`。

5. **奖金税**（约 3112 行，同一个 `on_day_end` 里）：
   把 `_sector_add(sectors, "government", bonus_tax)` 换成
   `move_government_pool(runtime, bonus_tax, "bonus_tax", day=day)`。

6. **公共部门的转移支付**（`gaworld/public_sector/plugin.py` 约 275 行）：
   把
   ```python
            if isinstance(sectors, dict):
                sectors["government"] = round(float(sectors.get("government", 0.0) or 0) - total, 2)
   ```
   换成
   ```python
            if isinstance(sectors, dict):
                from gaworld.economy import finance

                finance.move_government_pool(
                    economy, -total, "transfers", day=hook_ctx.get("day")
                )
   ```
   （`economy` 已经是 `hook_ctx["extension_state"]["economy_module"]`，也就是 runtime。）

- [ ] **Step 5: 跑测试，确认通过**

Run: `python -m pytest tests/test_economy_gov_flow.py tests/test_public_sector.py -q`

Expected: PASS —— 转移支付照发（两边记账照旧），守恒审计不变。

- [ ] **Step 6: 提交**

```bash
git add gaworld/economy/finance.py gaworld/public_sector/plugin.py tests/test_economy_gov_flow.py
git commit -m "economy: one way into the government pool, and it books the flow

The public sector could not see its own revenue: the economy only added to
the pool without recording it, so a deficit ratio was a guess. Every path
that touches the pool now goes through move_government_pool, which leaves
the arithmetic untouched and books the flow by reason."
```

---

### Task 5: 处室与执行度（政策打折）

政府有处室，处室有能力值，于是政策**不再瞬间生效**：居民承受的是**生效值**，不是**公告值**。这个差（宣布 20、实到 16）是制度真实感最省事的落点。

规则类杠杆（税率、社保、报销、最低时薪）按数值打折；**转移支付不打折，改用登记率** —— 福利处能力弱意味着有更大比例的合资格居民根本没被登记在册、拿不到钱。

**Files:**
- Create: `gaworld/public_sector/offices.py`
- Modify: `gaworld/public_sector/plugin.py`（每日推进曲线；`_apply` 记录档案）
- Test: `tests/test_public_sector.py`

- [ ] **Step 1: 写失败的测试**

在 `tests/test_public_sector.py` 顶部加 import：`from gaworld.public_sector import offices`，然后追加一个测试类：

```python
class OfficeExecutionTests(unittest.TestCase):
    def setUp(self):
        self.base = deepcopy(finance.DEFAULT_ECONOMY_CONFIG)

    def test_a_rule_lever_climbs_toward_its_target(self):
        start = offices.base_value("min_hourly_wage", self.base)
        self.assertEqual(8.0, start)
        value = start
        for _ in range(20):
            value = offices.advance(value, 12.0, 0.25)
        self.assertAlmostEqual(12.0, value, places=2)

    def test_a_pair_lever_moves_both_ends(self):
        start = offices.base_value("medical_reimbursement", self.base)
        self.assertEqual([0.5, 0.85], start)
        value = offices.advance(start, [0.7, 0.95], 0.5)
        self.assertEqual([0.6, 0.9], value)

    def test_an_inherited_lever_stays_inherited(self):
        self.assertIsNone(offices.advance(None, None, 0.25))

    def test_the_welfare_office_capacity_is_the_registration_rate(self):
        government = {"offices": {"welfare": 0.6}}
        self.assertAlmostEqual(0.6, offices.registration_rate(government))
        self.assertAlmostEqual(1.0, offices.registration_rate({}))


class PluginExecutionTests(PluginRunTests):
    def _world(self, government="welfare", schedule=None, enabled=True, announce=True, options=None):
        ctx, agents = super()._world(government, schedule, enabled, announce)
        ctx.config["public_sector"].setdefault("options", {}).update(options or {})
        return ctx, agents

    def test_a_policy_phases_in_over_several_days(self):
        ctx, _agents = self._world("welfare", options={"execution_rate": 0.25, "execution_delay_days": 1})
        self.assertEqual(8.0, ctx.config["economy"]["min_hourly_income"])
        ctx.clock.day = 1
        ctx.bus.emit("on_day_start", config=ctx.config, day=1, agents=[], extension_state=self.ext)
        self.assertAlmostEqual(9.0, ctx.config["economy"]["min_hourly_income"], places=3)
```

**注意**：`PluginExecutionTests` 继承 `PluginRunTests` 会把父类的测试也跑一遍 —— 那没问题，但**父类的 `test_a_scheduled_change_rederives_from_the_base` 在有执行曲线之后不再成立**，它会在 Task 7 被改写。在 Task 5 跑测试时若只有这一条红，是预期的。

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_public_sector.py::OfficeExecutionTests -q`

Expected: FAIL —— `ModuleNotFoundError: No module named 'gaworld.public_sector.offices'`。

- [ ] **Step 3: 实现 `offices.py`**

新建 `gaworld/public_sector/offices.py`：

```python
"""处室与执行度：政策不是瞬间生效的。

每一根杠杆归一个处室管，处室有能力值。能力有两处用法：

* **规则类杠杆**（税率、社保、报销、最低时薪）—— 能力是推进速度的乘子，
  政策公布后按 ``execution_rate × capacity`` 每日向目标值靠近。
* **转移支付** —— 能力是**登记率**，也就是有多大比例的合资格居民真的被
  登记在册、真的拿到了钱。

两种用法分开，是因为把「数值打折」和「发不出去」混成一个数会让面板上的
「公告 vs 生效」读不出含义。
"""

from __future__ import annotations

from typing import Any

#: 每根杠杆归哪个处室管。
OFFICE_OF: dict[str, str] = {
    "income_tax_exemption": "tax",
    "income_tax_rate_scale": "tax",
    "social_insurance_rate_scale": "social",
    "medical_reimbursement": "medical",
    "min_hourly_wage": "labor",
    "unemployment_benefit_daily": "welfare",
    "pension_daily": "welfare",
    "basic_income_daily": "welfare",
}

#: 转移支付不打折，改用登记率。
TRANSFER_LEVERS = frozenset(
    {"unemployment_benefit_daily", "pension_daily", "basic_income_daily"}
)


def office_of(lever: str) -> str:
    """The office that owns a lever."""
    return OFFICE_OF.get(str(lever), "tax")


def capacity_for(government: dict[str, Any] | None, lever: str) -> float:
    """The capacity of the office that owns a lever, clamped to [0, 1]."""
    offices = (government or {}).get("offices")
    value = offices.get(office_of(lever)) if isinstance(offices, dict) else None
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 1.0


def registration_rate(government: dict[str, Any] | None) -> float:
    """The share of eligible residents the welfare office has on the roll."""
    return capacity_for(government, "unemployment_benefit_daily")


def base_value(lever: str, base_economy: dict[str, Any]) -> Any:
    """What the lever reads before any government touches it.

    This is where the execution curve starts: a new government does not
    begin from zero, it begins from whatever the economy itself says.
    """
    key = str(lever)
    economy = base_economy if isinstance(base_economy, dict) else {}
    if key == "income_tax_exemption":
        return float((economy.get("tax") or {}).get("monthly_exemption", 0.0) or 0.0)
    if key in ("income_tax_rate_scale", "social_insurance_rate_scale"):
        return 1.0
    if key == "medical_reimbursement":
        span = (economy.get("social_insurance") or {}).get("medical_reimbursement_range")
        if isinstance(span, (list, tuple)) and len(span) == 2:
            return [float(span[0]), float(span[1])]
        return None
    if key == "min_hourly_wage":
        return float(economy.get("min_hourly_income", 0.0) or 0.0)
    return 0.0


def advance(current: Any, target: Any, step: float) -> Any:
    """One day of the curve: move ``current`` a ``step`` of the way to ``target``.

    A ``None`` target means "inherit the economy's own setting", so there is
    nothing to phase in and the value stays ``None``. A pair target (the
    medical reimbursement range) moves both ends independently.
    """
    if target is None:
        return None
    if current is None:
        return target
    if isinstance(target, (list, tuple)):
        if not isinstance(current, (list, tuple)) or len(current) != len(target):
            return [float(target[0]), float(target[1])]
        return [
            round(float(c) + (float(t) - float(c)) * step, 4)
            for c, t in zip(current, target)
        ]
    return round(float(current) + (float(target) - float(current)) * step, 4)


def options_of(ctx) -> dict[str, Any]:
    """The public sector's ``options`` block."""
    section = (getattr(ctx, "config", {}) or {}).get("public_sector") or {}
    options = section.get("options") if isinstance(section, dict) else None
    return options if isinstance(options, dict) else {}


def step_for(ctx, government: dict[str, Any] | None, lever: str) -> float:
    """How far one day moves a rule lever toward its target."""
    try:
        rate = float(options_of(ctx).get("execution_rate", 0.25))
    except (TypeError, ValueError):
        rate = 0.25
    return max(0.0, min(1.0, rate * capacity_for(government, lever)))


def delay_for(ctx) -> int:
    """How many days pass before a policy starts moving."""
    try:
        return max(0, int(options_of(ctx).get("execution_delay_days", 1)))
    except (TypeError, ValueError):
        return 1
```

- [ ] **Step 4: 让插件每日推进曲线**

在 `gaworld/public_sector/plugin.py` 的 `setup` 里，把

```python
        ctx.bus.on("on_day_start", self._day_start, priority=50)
```

保留不变，并在 `_day_start` 的末尾（schedule 循环之后）加一行：

```python
        self._advance(ctx, today)
```

在 `gaworld/public_sector/plugin.py` 里新增三个方法：

```python
    def _government(self, ctx, gid):
        section = ctx.config.get("public_sector") or {}
        table = section.get("governments") if isinstance(section, dict) else None
        government = (table or {}).get(str(gid))
        return government if isinstance(government, dict) else {}

    def _sync_targets(self, ctx, day, *, reset: bool) -> None:
        """Reset the execution curve wherever the announced target moved."""
        from gaworld.public_sector import offices

        state = self._state(ctx)
        gid = str(state.get("government") or "")
        government = self._government(ctx, gid)
        target = self._policy.policies_with(
            government, (state.get("overrides") or {}).get(gid)
        )
        previous = state.get("target_policies") or {}
        effective = state.setdefault("effective_policies", {})
        since = state.setdefault("policy_since", {})
        base = state.get("base_economy") or {}
        for lever in self._policy.LEVERS:
            want = target.get(lever)
            if lever in self._policy.TRANSFERS:
                # Transfers are paid in full; the welfare office's capacity
                # decides who is on the roll, not the amount.
                effective[lever] = want
                continue
            if previous.get(lever) != want:
                if want is None:
                    effective[lever] = None
                elif reset or effective.get(lever) is None:
                    effective[lever] = offices.base_value(lever, base)
                since[lever] = day
        state["target_policies"] = dict(target)

    def _advance(self, ctx, day) -> None:
        """Move every rule lever one day toward its target, then re-derive."""
        from gaworld.public_sector import offices

        state = self._state(ctx)
        effective = state.get("effective_policies") or {}
        target = state.get("target_policies") or {}
        since = state.get("policy_since") or {}
        delay = offices.delay_for(ctx)
        government = self._government(ctx, str(state.get("government") or ""))
        moved = False
        for lever in self._policy.LEVERS:
            if lever in self._policy.TRANSFERS:
                continue
            want = target.get(lever)
            if want is None:
                continue
            start = since.get(lever)
            try:
                waited = day - int(start)
            except (TypeError, ValueError):
                waited = 0
            if waited < delay:
                continue
            step = offices.step_for(ctx, government, lever)
            new = offices.advance(effective.get(lever), want, step)
            if new != effective.get(lever):
                effective[lever] = new
                moved = True
        if moved:
            self._rederive(ctx)

    def _rederive(self, ctx) -> None:
        """Write the effective policies into the live economy."""
        state = self._state(ctx)
        effective = dict(state.get("effective_policies") or {})
        for lever, spec in self._policy.LEVERS.items():
            effective.setdefault(lever, spec["neutral"])
        economy = self._policy.derive_economy(state.get("base_economy") or {}, effective)
        live = ctx.config.setdefault("economy", {})
        live.clear()
        live.update(economy)
```

在 `_apply` 里，`self._policy.derive_economy(...)` 之后加一行，把新政府的目标同步进曲线（`reset=True` 表示换人重置）：

```python
        self._sync_targets(ctx, day, reset=True)
```

在 `_start` 里，`self._apply(ctx, None, day=0, ...)` 之前不用改 —— `_apply` 内部会调 `_sync_targets`。

- [ ] **Step 5: 跑测试**

Run: `python -m pytest tests/test_public_sector.py -q`

Expected: 只有 `test_a_scheduled_change_rederives_from_the_base` 红（它在 Task 7 被改写），其余全绿。

- [ ] **Step 6: 提交**

```bash
git add gaworld/public_sector/offices.py gaworld/public_sector/plugin.py tests/test_public_sector.py
git commit -m "public sector: policies phase in through ministries

A decree used to land on the economy in full, the same day. Now each lever
belongs to a ministry with a capacity, and the value the residents bear
climbs toward the announced one over several days. Transfers are not
discounted but rationed: the welfare ministry's capacity is the share of
eligible residents it has on the roll."
```

---

### Task 6: 转移支付的登记率

福利处的能力不是「钱发少一点」，是**有人根本没被登记在册**。登记一次抽签定终身（每届政府重新登记），没登记者拿不到钱。

**Files:**
- Modify: `gaworld/public_sector/plugin.py`（`_apply` 清花名册；`_pay_transfers` 按花名册发）
- Test: `tests/test_public_sector.py`

- [ ] **Step 1: 写失败的测试**

```python
    def test_a_resident_left_off_the_roll_gets_nothing(self):
        ctx, agents = self._world("welfare")
        ctx.config["public_sector"]["governments"]["welfare"]["offices"] = {"welfare": 0.0}
        ctx.controller.intervene("public_sector.set_government", ctx, government="welfare")
        before = {a["id"]: a["economy"]["lifetime_income"] for a in agents}
        self._day(ctx, agents, 1)
        gained = {a["id"]: round(a["economy"]["lifetime_income"] - before[a["id"]], 2) for a in agents}
        self.assertEqual(0.0, gained[2])
        self.assertEqual(0.0, gained[3])
        roll = agents[2].get("ext", {}).get("public_sector", {}).get("registered", {})
        self.assertFalse(roll.get("unemployment_benefit_daily"))
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_public_sector.py::PluginRunTests::test_a_resident_left_off_the_roll_gets_nothing -q`

Expected: FAIL —— 转移支付照发（`gained[2]` 是 80.0）。

- [ ] **Step 3: 实现**

在 `gaworld/public_sector/plugin.py` 里新增一个方法：

```python
    def _registered(self, ctx, agent, key) -> bool:
        """Whether this resident is on the roll for a transfer program.

        Registration is drawn once per tenure and then sticks: a resident
        who is never registered never gets the benefit, and that exclusion
        is what turns the welfare office's capacity into an inequality.
        """
        from gaworld.public_sector import offices

        state = self._state(ctx)
        ext = ctx.agent_ext(agent, self.id)
        roll = ext.setdefault("registered", {})
        if key not in roll:
            rate = offices.registration_rate(state.get("government_profile") or {})
            roll[key] = bool(ctx.rng.random() < rate)
        return bool(roll[key])
```

在 `_apply` 里（`state["government_profile"] = dict(government)` 之后）加：

```python
        # A new government re-registers the beneficiaries: the roll is redrawn.
        for agent in ctx.agents or []:
            ctx.agent_ext(agent, self.id).pop("registered", None)
```

在 `_pay_transfers` 里，把

```python
            for key, amount in amounts.items():
                if amount > 0 and self._policy.TRANSFERS[key][0] in groups:
                    paid[key] = round(amount * days * factor, 2)
```

换成

```python
            for key, amount in amounts.items():
                if amount <= 0 or self._policy.TRANSFERS[key][0] not in groups:
                    continue
                if not self._registered(ctx, agent, key):
                    continue
                paid[key] = round(amount * days * factor, 2)
```

- [ ] **Step 4: 跑测试，确认通过**

Run: `python -m pytest tests/test_public_sector.py -q`

Expected: PASS —— 默认 `capacity` 是 1.0，`rng.random() < 1.0` 恒真，所以既有「该拿到的人拿到」那条仍然成立。

- [ ] **Step 5: 提交**

```bash
git add gaworld/public_sector/plugin.py tests/test_public_sector.py
git commit -m "public sector: the welfare ministry has a roll, and not everyone is on it

The ministry's capacity now decides how many eligible residents are
registered for a transfer rather than how much each payment is worth. A
resident who is left off the roll never gets the benefit, which is the
inequality the capacity was standing in for."
```

### Task 7: 改写「换届从 base 重算」那条既有测试

`test_a_scheduled_change_rederives_from_the_base` 断言 welfare → minimal → welfare 之后，经济配置与第一天的 welfare 完全相同。有了执行曲线之后这不再成立 —— 而且**不该**成立：花八天才落地的政策，换回原政府后不可能瞬间回到原处。要保住的是**目标**相同，**生效值**是重新往上爬。

**Files:**
- Modify: `tests/test_public_sector.py`
- Test: `tests/test_public_sector.py`

- [ ] **Step 1: 改写测试**

把

```python
    def test_a_scheduled_change_rederives_from_the_base(self):
        ctx, agents = self._world(
            "welfare", schedule=[{"day": 2, "government": "minimal"}, {"day": 3, "government": "welfare"}]
        )
        welfare_economy = deepcopy(ctx.config["economy"])
        self._day(ctx, agents, 1)
        self._day(ctx, agents, 2)
        self.assertEqual(5.0, ctx.config["economy"]["min_hourly_income"])
        self._day(ctx, agents, 3)
        self.assertEqual(welfare_economy, ctx.config["economy"])
        sources = [row["source"] for row in self._records("public_sector.change")]
        self.assertEqual(["config", "schedule", "schedule"], sources)
```

换成

```python
    def test_a_scheduled_change_rederives_from_the_base(self):
        ctx, agents = self._world(
            "welfare", schedule=[{"day": 2, "government": "minimal"}, {"day": 3, "government": "welfare"}]
        )
        self._day(ctx, agents, 1)
        self._day(ctx, agents, 2)
        self.assertEqual(5.0, ctx.config["economy"]["min_hourly_income"])
        self._day(ctx, agents, 3)
        # The announced target is back where it was ...
        self.assertEqual(12.0, ctx.config["economy"]["min_hourly_income"])
        # ... and the live value climbs back toward it rather than snapping.
        sources = [row["source"] for row in self._records("public_sector.change")]
        self.assertEqual(["config", "schedule", "schedule"], sources)
```

并在同一个类里加一条新测试，把「生效值是往上爬的」钉住：

```python
    def test_the_effective_value_climbs_back_toward_the_target(self):
        ctx, agents = self._world(
            "welfare",
            schedule=[{"day": 2, "government": "minimal"}, {"day": 3, "government": "welfare"}],
            options={"execution_rate": 0.25, "execution_delay_days": 1},
        )
        self._day(ctx, agents, 1)
        climbed = ctx.config["economy"]["min_hourly_income"]
        self.assertGreater(climbed, 8.0)
        self.assertLess(climbed, 12.0)
        self._day(ctx, agents, 2)
        self._day(ctx, agents, 3)
        back = ctx.config["economy"]["min_hourly_income"]
        self.assertGreater(back, 5.0)
        self.assertLess(back, 12.0)
```

并给 `PluginRunTests._world` 加一个 `options` 参数：在签名末尾加 `options=None`，并在构造 `config` 的 `"public_sector"` 块里加

```python
                "options": options or {},
```

- [ ] **Step 2: 跑测试，确认通过**

Run: `python -m pytest tests/test_public_sector.py -q`

Expected: PASS。

- [ ] **Step 3: 提交**

```bash
git add tests/test_public_sector.py
git commit -m "public sector: the target snaps back, the effective value climbs

A policy that took eight days to phase in cannot snap back the moment the
same government returns. The announced target is restored immediately; the
value residents bear climbs back toward it."
```

---

### Task 8: 政府状态接口（`state.py`）

跨插件的合法出口。内核文档原话：「其他插件可以读，但不得 import 拥有者的内部」—— 所以其它插件只能通过 `ctx.plugin_state("public_sector")` 拿状态，而这份状态由 `state.py` 包成有名有姓的读写。

**Files:**
- Create: `gaworld/public_sector/state.py`
- Modify: `gaworld/public_sector/plugin.py`（`_apply` 里存政府档案）
- Test: `tests/test_public_sector.py`

- [ ] **Step 1: 写失败的测试**

```python
class GovernmentStateTests(PluginRunTests):
    def test_the_state_interface_exposes_the_government_in_office(self):
        from gaworld.public_sector import state

        ctx, _agents = self._world("welfare")
        current = state.current(ctx)
        self.assertEqual("welfare", current["id"])
        self.assertEqual("福利型政府", current["name"])
        self.assertEqual(0, current["since_day"])
        self.assertTrue(state.target_policies(ctx))
        self.assertTrue(state.effective_policies(ctx))
        self.assertEqual([], state.commitments(ctx))
        self.assertIn("today", state.ledger(ctx))

    def test_the_announced_and_the_effective_value_are_different_things(self):
        from gaworld.public_sector import state

        ctx, _agents = self._world("welfare", options={"execution_rate": 0.25})
        target = state.target_policies(ctx)
        effective = state.effective_policies(ctx)
        self.assertEqual(12.0, target["min_hourly_wage"])
        self.assertEqual(8.0, effective["min_hourly_wage"])
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_public_sector.py::GovernmentStateTests -q`

Expected: FAIL —— `ModuleNotFoundError: No module named 'gaworld.public_sector.state'`。

- [ ] **Step 3: 实现 `state.py`**

新建 `gaworld/public_sector/state.py`：

```python
"""政府状态：核心插件持有的那一份，其它插件的合法出口。

跨插件只走 ``ctx.plugin_state("public_sector")`` —— 内核文档原话是「其他插件
可以读，但不得 import 拥有者的内部」。本模块把那份原始字典包成有名有姓的
读写，免得每个插件都自己去翻 ``ctx.config``。
"""

from __future__ import annotations

from typing import Any


def _state(ctx) -> dict[str, Any]:
    return ctx.plugin_state("public_sector")


def current(ctx) -> dict[str, Any]:
    """The government in office."""
    state = _state(ctx)
    return {
        "id": str(state.get("government") or ""),
        "name": str(state.get("government_name") or ""),
        "since_day": state.get("since_day"),
        "term_days": state.get("term_days"),
    }


def target_policies(ctx) -> dict[str, Any]:
    """The announced policy values — what the government says it is doing."""
    return dict(_state(ctx).get("target_policies") or {})


def effective_policies(ctx) -> dict[str, Any]:
    """The values the residents actually bear."""
    return dict(_state(ctx).get("effective_policies") or {})


def commitments(ctx) -> list[dict[str, Any]]:
    """The promises in force, including the ones already breached."""
    return list(_state(ctx).get("commitments") or [])


def ledger(ctx) -> dict[str, Any]:
    """Today's books and the running rows."""
    state = _state(ctx)
    return {
        "today": dict(state.get("today") or {}),
        "rows": list(state.get("ledger_rows") or []),
    }


def office_capacity(ctx, lever: str) -> float:
    """The capacity of the office that owns a lever."""
    from gaworld.public_sector import offices

    return offices.capacity_for(_state(ctx).get("government_profile") or {}, lever)


def government_profile(ctx) -> dict[str, Any]:
    """The raw profile of the government in office."""
    return dict(_state(ctx).get("government_profile") or {})


def resident_dossier(ctx, agent) -> dict[str, Any]:
    """What the government has done for this resident.

    The opinion module reads this instead of digging into the public
    sector's private agent state: it is the one place that says what a
    resident is owed and whether they got it.
    """
    ext = ctx.agent_ext(agent, "public_sector")
    paid = (ext.get("last_paid") or {}).get("items") or {}
    registered = ext.get("registered") or {}
    return {
        "paid": {str(key): float(value or 0.0) for key, value in paid.items()},
        "registered": {str(key): bool(value) for key, value in registered.items()},
        "grievance": str(ext.get("grievance") or ""),
    }
```

- [ ] **Step 4: 让插件存下政府档案**

在 `gaworld/public_sector/plugin.py` 的 `_apply` 里，`state.update(...)` 那一行之后加：

```python
        state["government_profile"] = dict(government)
        state["government_name"] = str(government.get("name") or gid)
        state["term_days"] = int(government.get("term_days") or 365)
```

- [ ] **Step 5: 跑测试，确认通过**

Run: `python -m pytest tests/test_public_sector.py -q`

Expected: PASS。

- [ ] **Step 6: 提交**

```bash
git add gaworld/public_sector/state.py gaworld/public_sector/plugin.py tests/test_public_sector.py
git commit -m "public sector: one door onto the government state

Other plugins may read the plugin state but must not import the owner's
internals, so the state gets named accessors instead of everyone digging
through ctx.config."
```

---

### Task 9: 预算账本、赤字策略与绩效指标

账本与「每天改写经济规则」是同一件事，所以留在核心。收入端来自 Task 4 的收口记账，支出端是转移支付 + 医保报销 + 行政成本 + 债务利息。

**Files:**
- Create: `gaworld/public_sector/ledger.py`
- Modify: `gaworld/public_sector/plugin.py`（`_record_day` 之前加结算）
- Modify: `gaworld/settings/public_sector.py`（`options` 默认值）
- Test: `tests/test_public_sector.py`

- [ ] **Step 1: 写失败的测试**

```python
class LedgerTests(unittest.TestCase):
    def test_the_annualized_revenue_scales_a_short_window(self):
        from gaworld.public_sector import ledger

        flows = [{"revenue": 100.0} for _ in range(10)]
        self.assertAlmostEqual(3650.0, ledger.annualized_revenue(flows), places=2)

    def test_the_deficit_ratio_is_the_debt_over_the_annualized_revenue(self):
        from gaworld.public_sector import ledger

        self.assertAlmostEqual(0.5, ledger.deficit_ratio(1000.0, 2000.0), places=4)
        self.assertEqual(0.0, ledger.deficit_ratio(0.0, 2000.0))

    def test_the_austerity_brace_solves_for_the_spend_that_survives(self):
        from gaworld.public_sector import ledger

        # Debt 1000, revenue 2000, limit 0.30 -> the shortfall is 1000 - 600.
        self.assertAlmostEqual(0.5, ledger.austerity_factor(1000.0, 2000.0, 0.30, 800.0), places=4)
        # Under the limit nothing is cut.
        self.assertEqual(1.0, ledger.austerity_factor(100.0, 2000.0, 0.30, 800.0))
        # Never cuts more than half in one step.
        self.assertEqual(0.5, ledger.austerity_factor(9000.0, 2000.0, 0.30, 800.0))

    def test_the_deficit_policy_decides_today(self):
        from gaworld.public_sector import ledger

        self.assertEqual("", ledger.policy_response("debt", debt=9000.0, annualized=2000.0, limit=0.3))
        self.assertEqual("austerity", ledger.policy_response("austerity", debt=9000.0, annualized=2000.0, limit=0.3))
        self.assertEqual("freeze", ledger.policy_response("freeze", debt=9000.0, annualized=2000.0, limit=0.3))
        self.assertEqual("", ledger.policy_response("austerity", debt=100.0, annualized=2000.0, limit=0.3))


class MetricsTests(PluginRunTests):
    def test_the_metrics_are_computed_from_the_residents(self):
        from gaworld.public_sector import ledger

        ctx, agents = self._world("welfare")
        for agent in agents:
            agent.setdefault("economy", {}).setdefault("accounts", {})["checking"] = 100.0
        row = ledger.metrics(agents)
        self.assertIn("unemployment_rate", row)
        self.assertIn("gini", row)
        self.assertIn("median_income", row)
        self.assertGreaterEqual(row["gini"], 0.0)
        self.assertLessEqual(row["gini"], 1.0)
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_public_sector.py::LedgerTests -q`

Expected: FAIL —— `ModuleNotFoundError: No module named 'gaworld.public_sector.ledger'`。

- [ ] **Step 3: 实现 `ledger.py`**

新建 `gaworld/public_sector/ledger.py`：

```python
"""政府的账本：进多少、出多少、欠多少，以及做得好不好。

账本和「每天改写经济规则」是同一件事，所以留在公共部门的核心里，不单独
成插件。收入端由经济模块的 ``move_government_pool`` 逐笔记账，支出端是
转移支付 + 医保报销 + 行政成本 + 债务利息。
"""

from __future__ import annotations

from typing import Any

#: 年化收入取近多少天的流水。
REVENUE_WINDOW_DAYS = 30

#: 每天的利息按年利率的 1/365 计。
DAILY_INTEREST = 0.03 / 365.0


def annualized_revenue(rows: list[dict[str, Any]]) -> float:
    """The last window of inflow, scaled to a year."""
    window = list(rows[-REVENUE_WINDOW_DAYS:])
    if not window:
        return 0.0
    total = sum(float(row.get("revenue") or 0.0) for row in window)
    return round(total * (365.0 / len(window)), 2)


def deficit_ratio(debt: float, annualized: float) -> float:
    """The debt over the annualized revenue."""
    if annualized <= 0:
        return 1.0 if debt > 0 else 0.0
    return round(debt / annualized, 4)


def austerity_factor(debt: float, annualized: float, limit: float, adjustable: float) -> float:
    """The share of adjustable spending that survives the deficit brake.

    Solves ``(debt − c·adjustable) / revenue ≤ limit`` for ``c`` and clamps
    it to [0.5, 1.0] — a government never cuts more than half in one step.
    """
    if debt <= 0 or annualized <= 0 or adjustable <= 0:
        return 1.0
    need = (debt - limit * annualized) / adjustable
    return round(max(0.5, min(1.0, need)), 4)


def policy_response(policy_name: str, *, debt: float, annualized: float, limit: float) -> str:
    """What the deficit policy demands today: "", "austerity" or "freeze"."""
    if policy_name == "debt" or debt <= 0:
        return ""
    if deficit_ratio(debt, annualized) <= limit:
        return ""
    return str(policy_name)


def gini_of(values: list[float]) -> float:
    """The Gini coefficient of a list of non-negative numbers."""
    data = sorted(float(v) for v in values if v is not None)
    total = sum(data)
    if len(data) < 2 or total <= 0:
        return 0.0
    weighted = sum((index + 1) * value for index, value in enumerate(data))
    n = len(data)
    return round((2.0 * weighted) / (n * total) - (n + 1.0) / n, 4)


def metrics(agents: list[dict[str, Any]]) -> dict[str, Any]:
    """The day's performance numbers, read off the residents themselves."""
    incomes: list[float] = []
    employed = 0
    total = 0
    for agent in agents or []:
        if not isinstance(agent, dict):
            continue
        econ = agent.get("economy")
        if not isinstance(econ, dict):
            continue
        total += 1
        status = str((agent.get("employment") or {}).get("status") or agent.get("employment") or "")
        if status and status != "unemployed":
            employed += 1
        income = econ.get("daily_income")
        if income is None:
            income = econ.get("lifetime_income", 0.0)
        incomes.append(float(income or 0.0))
    incomes.sort()
    median = 0.0
    if incomes:
        middle = len(incomes) // 2
        if len(incomes) % 2:
            median = incomes[middle]
        else:
            median = (incomes[middle - 1] + incomes[middle]) / 2.0
    return {
        "unemployment_rate": round(1.0 - (employed / total), 4) if total else 0.0,
        "gini": gini_of(incomes),
        "median_income": round(median, 2),
        "residents": total,
    }
```

- [ ] **Step 4: 配置默认值**

在 `gaworld/settings/public_sector.py` 的 `public_sector_settings()` 返回值里，`"schedule": [],` 之后加：

```python
            # Which optional subsystems are assembled. Each one is a separate
            # plugin package; the core does not know they exist.
            "modules": {"opinion": False, "elections": False, "services": False},
            "options": {
                "deficit_policy": "debt",
                "deficit_limit": 0.30,
                "admin_cost_rate": 0.02,
                "execution_rate": 0.25,
                "execution_delay_days": 1,
            },
```

- [ ] **Step 5: 让插件结算这一天并记 fiscal**

在 `gaworld/public_sector/plugin.py` 的 `_record_day` 之前，新增一个 `_settle_fiscal` 方法，并在 `setup` 里注册（**优先级 -50，与 `_record_day` 同级但在它之前**）：

```python
        ctx.bus.on("on_day_end", self._settle_fiscal, priority=-50)
        ctx.bus.on("on_day_end", self._record_day, priority=-49)
```

（把原来的 `ctx.bus.on("on_day_end", self._record_day, priority=-50)` 改成上面两行。）

`_settle_fiscal` 的实现：

```python
    def _settle_fiscal(self, hook_ctx):
        """Close the day's books: revenue, outlay, debt, and the deficit rule."""
        from gaworld.public_sector import ledger

        ctx = hook_ctx["sim"]
        state = self._state(ctx)
        runtime = (hook_ctx.get("extension_state") or {}).get("economy_module") or {}
        flows = runtime.get("gov_flow") or {}
        flow = flows.get(str(hook_ctx.get("day"))) or {}
        sectors = runtime.get("sectors") if isinstance(runtime.get("sectors"), dict) else {}
        pool = round(float(sectors.get("government", 0.0) or 0.0), 2)
        revenue = round(float(flow.get("in") or 0.0), 2)
        program_out = round(float(flow.get("out") or 0.0), 2)
        transfers = state.get("today", {}).get("totals", {})
        transfer_total = round(sum(float(v or 0.0) for v in (transfers or {}).values()), 2)
        options = (ctx.config.get("public_sector") or {}).get("options") or {}
        try:
            admin_rate = float(options.get("admin_cost_rate", 0.02))
        except (TypeError, ValueError):
            admin_rate = 0.02
        admin_cost = round((transfer_total + program_out) * admin_rate, 2)
        if admin_cost:
            from gaworld.economy import finance

            finance.move_government_pool(runtime, -admin_cost, "admin", day=hook_ctx.get("day"))
            program_out = round(program_out + admin_cost, 2)
        debt = max(0.0, -pool)
        interest = round(debt * ledger.DAILY_INTEREST, 2)
        if interest:
            from gaworld.economy import finance

            finance.move_government_pool(runtime, -interest, "interest", day=hook_ctx.get("day"))
            program_out = round(program_out + interest, 2)
        rows = state.setdefault("ledger_rows", [])
        rows.append({
            "day": hook_ctx.get("day"),
            "revenue": revenue,
            "outlay": program_out,
            "net": round(revenue - program_out, 2),
            "pool": pool,
            "debt": round(debt, 2),
            "interest": interest,
            "admin_cost": admin_cost,
            "by_reason": flow.get("by_reason") or {},
        })
        annualized = ledger.annualized_revenue(rows)
        try:
            limit = float(options.get("deficit_limit", 0.30))
        except (TypeError, ValueError):
            limit = 0.30
        response = ledger.policy_response(
            str(options.get("deficit_policy") or "debt"),
            debt=debt, annualized=annualized, limit=limit,
        )
        adjustable = sum(
            float(v or 0.0) for v in (transfers or {}).values()
        )
        state["deficit_response"] = response
        state["austerity_factor"] = (
            ledger.austerity_factor(debt, annualized, limit, adjustable)
            if response == "austerity" else 1.0
        )
        if ctx.recorder is not None:
            ctx.recorder.record(
                "public_sector.fiscal",
                {
                    "run": state.get("run"),
                    "day": hook_ctx.get("day"),
                    "government": state.get("government"),
                    "revenue": revenue,
                    "outlay": program_out,
                    "net": round(revenue - program_out, 2),
                    "pool": pool,
                    "debt": round(debt, 2),
                    "deficit_ratio": ledger.deficit_ratio(debt, annualized),
                    "annualized_revenue": annualized,
                    "response": response,
                    "by_reason": flow.get("by_reason") or {},
                },
            )
            ctx.recorder.record(
                "public_sector.metrics",
                dict(
                    {"run": state.get("run"), "day": hook_ctx.get("day"),
                     "government": state.get("government")},
                    **ledger.metrics(hook_ctx.get("agents") or []),
                ),
            )
```

- [ ] **Step 6: 让转移支付吃紧缩系数**

在 `_pay_transfers` 里，计算 `amounts` 之后加一行：

```python
        factor = float(state.get("austerity_factor") or 1.0)
```

并在计算每笔实付时，把

```python
            if amount > 0 and self._policy.TRANSFERS[key][0] in groups:
                paid[key] = round(amount * days, 2)
```

换成

```python
            if amount > 0 and self._policy.TRANSFERS[key][0] in groups:
                paid[key] = round(amount * days * factor, 2)
```

- [ ] **Step 7: 跑测试，确认通过**

Run: `python -m pytest tests/test_public_sector.py -q`

Expected: PASS。

- [ ] **Step 8: 提交**

```bash
git add gaworld/public_sector/ledger.py gaworld/public_sector/plugin.py gaworld/settings/public_sector.py tests/test_public_sector.py
git commit -m "public sector: the government's books

Revenue and outlay are now separated (the pool books its flows), the
administration costs what running the programs costs, and a deficit has a
policy: borrow, brake the adjustable spending, or freeze new decrees."
```

---

### Task 10: 承诺继承与违约

换届时未兑现的承诺按资格条件保底 —— 已退休的保住，新的按新政策。要打破它必须显式动作，违约会被记录，并成为日后民意惩罚的依据。

**Files:**
- Create: `gaworld/public_sector/commitments.py`
- Modify: `gaworld/public_sector/plugin.py`（`_apply` 时算保底；转移支付时按人取保底；注册 `breach_commitment` 干预）
- Test: `tests/test_public_sector.py`

- [ ] **Step 1: 写失败的测试**

```python
class CommitmentTests(PluginRunTests):
    def test_the_eligibility_predicate_only_speaks_two_languages(self):
        from gaworld.public_sector import commitments

        self.assertEqual(("all", 0), commitments.parse_eligible("all"))
        self.assertEqual(("age", 60), commitments.parse_eligible("age>=60"))
        with self.assertRaises(ValueError):
            commitments.parse_eligible("income>20000")

    def test_a_promise_holds_the_floor_for_the_eligible(self):
        from gaworld.public_sector import commitments

        row = {"lever": "pension_daily", "floor": 120.0, "eligible": "age>=60"}
        self.assertTrue(commitments.eligible(row, {"age": 68}))
        self.assertFalse(commitments.eligible(row, {"age": 40}))
        self.assertEqual(120.0, commitments.floors_for([row], "pension_daily"))

    def test_a_breached_promise_stops_holding(self):
        from gaworld.public_sector import commitments

        row = {"lever": "pension_daily", "floor": 120.0, "eligible": "all", "breached": True}
        self.assertIsNone(commitments.floors_for([row], "pension_daily"))

    def test_a_change_of_government_keeps_the_promise(self):
        ctx, agents = self._world(
            "welfare",
            schedule=[{"day": 2, "government": "minimal"}],
        )
        ctx.controller.intervene(
            "public_sector.decree", ctx, lever="pension_daily", value=120, note="承诺"
        )
        ctx.controller.intervene(
            "public_sector.add_commitment", ctx, lever="pension_daily", floor=120, eligible="age>=60"
        )
        self._day(ctx, agents, 2)
        row = self._records("public_sector.commitment")[-1]
        self.assertEqual("inherited", row["event"])
        self.assertEqual(120.0, row["floor"])
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_public_sector.py::CommitmentTests -q`

Expected: FAIL —— `ModuleNotFoundError: No module named 'gaworld.public_sector.commitments'`。

- [ ] **Step 3: 实现 `commitments.py`**

新建 `gaworld/public_sector/commitments.py`：

```python
"""承诺继承：换届时未兑现的承诺不能凭空消失。

一份承诺是「这根杠杆不能低于这个值，对这些人是这样」。它在换届时给新政府
的值兜底；要打破它必须显式动作（``public_sector.breach_commitment``），
破约会被记下来，并成为民意惩罚的依据。

资格条件只支持两种写法：``all``（全体）或 ``age>=N``（年龄不低于 N）。
别的一律拒绝 —— 一个没人能核对的承诺不是承诺。
"""

from __future__ import annotations

import re
from typing import Any

_ALL = "all"
_AGE_AT_LEAST = re.compile(r"^age\s*>=\s*(\d+)$")


def parse_eligible(text: Any) -> tuple[str, int]:
    """Read an ``eligible`` predicate into ``(kind, age)``."""
    raw = str(text if text is not None else "all").strip().lower()
    if raw in ("", _ALL):
        return _ALL, 0
    match = _AGE_AT_LEAST.match(raw)
    if not match:
        raise ValueError(f"承诺的资格条件只能是 all 或 age>=N：{text!r}")
    return "age", int(match.group(1))


def eligible(commitment: dict[str, Any], agent: dict[str, Any]) -> bool:
    """Whether a resident falls under a commitment."""
    kind, age = parse_eligible(commitment.get("eligible"))
    if kind == _ALL:
        return True
    try:
        return int(agent.get("age", 0) or 0) >= age
    except (TypeError, ValueError):
        return False


def floors_for(
    commitments: list[dict[str, Any]], lever: str, agent: dict[str, Any] | None = None
) -> float | None:
    """The floor a promise puts on a lever.

    ``agent`` is ``None`` for a rule lever (the floor is global) and a
    resident for a transfer (the floor is per person).
    """
    best: float | None = None
    for row in commitments or []:
        if str(row.get("lever")) != str(lever):
            continue
        if row.get("breached"):
            continue
        if agent is not None and not eligible(row, agent):
            continue
        try:
            value = float(row.get("floor"))
        except (TypeError, ValueError):
            continue
        best = value if best is None else max(best, value)
    return best


def validate(rows: list[dict[str, Any]]) -> None:
    """Refuse a promise whose lever or predicate means nothing."""
    for row in rows or []:
        if not row.get("lever"):
            raise ValueError("承诺必须指明一根杠杆")
        parse_eligible(row.get("eligible"))
        if row.get("floor") is None:
            raise ValueError("承诺必须有一个下限")
```

- [ ] **Step 4: 插件里接上承诺**

在 `gaworld/public_sector/plugin.py` 的 `setup` 里，注册两个新干预：

```python
        ctx.controller.register_intervention("public_sector.add_commitment", self.add_commitment)
        ctx.controller.register_intervention("public_sector.breach_commitment", self.breach_commitment)
```

新增两个方法：

```python
    def add_commitment(self, ctx, lever: str = "", floor: float = 0.0, eligible: str = "all",
                       note: str = "") -> dict[str, Any]:
        """Make a promise that the next government has to honour."""
        from gaworld.public_sector import commitments

        if not lever:
            raise ValueError("add_commitment requires `lever`")
        row = {
            "lever": str(lever),
            "floor": float(floor or 0.0),
            "eligible": str(eligible or "all"),
            "since": ctx.clock.day,
            "note": str(note or "")[:200],
        }
        commitments.validate([row])
        state = self._state(ctx)
        state.setdefault("commitments", []).append(row)
        if ctx.recorder is not None:
            ctx.recorder.record(
                "public_sector.commitment",
                {"run": state.get("run"), "day": ctx.clock.day, "event": "made", **row},
            )
        return row

    def breach_commitment(self, ctx, lever: str = "", reason: str = "") -> dict[str, Any]:
        """Break a promise on the record, so the residents can hold it against
        the government."""
        from gaworld.public_sector import commitments

        state = self._state(ctx)
        for row in state.get("commitments") or []:
            if str(row.get("lever")) != str(lever) or row.get("breached"):
                continue
            row["breached"] = True
            row["breached_on"] = ctx.clock.day
            row["breach_reason"] = str(reason or "")[:200]
            if ctx.recorder is not None:
                ctx.recorder.record(
                    "public_sector.commitment",
                    {
                        "run": state.get("run"), "day": ctx.clock.day, "event": "breached",
                        "lever": row.get("lever"), "floor": row.get("floor"),
                        "reason": row.get("breach_reason"),
                    },
                )
            return row
        raise ValueError(f"没有可违约的承诺：{lever}")
```

在 `_apply` 里（换政府之后），把新政府的目标按承诺兜底。`_apply` 里在 `self._sync_targets(ctx, day, reset=True)` 之前插入：

```python
        from gaworld.public_sector import commitments

        rows = state.get("commitments") or []
        for lever in self._policy.LEVERS:
            floor = commitments.floors_for(rows, lever)
            if floor is None:
                continue
            current = self._policy.policies_of(government).get(lever)
            if current is None or float(current) < floor:
                government = dict(government)
                policies = dict(self._policy.policies_of(government))
                policies[lever] = floor
                government["policies"] = policies
                if ctx.recorder is not None:
                    ctx.recorder.record(
                        "public_sector.commitment",
                        {
                            "run": state.get("run"), "day": day, "event": "inherited",
                            "government": gid, "lever": lever, "floor": floor,
                        },
                    )
```

注意这里的 `government` 是 `_apply` 的局部变量，改成新字典后要同步给 `state["government_profile"]` —— 把 `_apply` 里写 `state["government_profile"] = dict(government)` 的那一行改成放在本段之后。

- [ ] **Step 5: 跑测试，确认通过**

Run: `python -m pytest tests/test_public_sector.py -q`

Expected: PASS。

- [ ] **Step 6: 提交**

```bash
git add gaworld/public_sector/commitments.py gaworld/public_sector/plugin.py tests/test_public_sector.py
git commit -m "public sector: a promise survives the change of government

A new government used to cut the pension to zero the day it took office.
A promise now puts a floor under a lever for the residents it names, and
breaking it takes an explicit action that lands on the record."
```

---

### Task 11: 配置登记（`config_docs.py`）

每个新配置键都要有中英文案，否则面板上会出现没有说明的旋钮。

**Files:**
- Modify: `gaworld/settings/config_docs.py`
- Test: `tests/test_dashboard_settings.py`

- [ ] **Step 1: 写失败的测试**

在 `tests/test_dashboard_settings.py` 里加：

```python
    def test_the_public_sector_options_are_documented(self):
        from gaworld.settings import config_docs

        for key in (
            "public_sector.options.deficit_policy",
            "public_sector.options.deficit_limit",
            "public_sector.options.admin_cost_rate",
            "public_sector.options.execution_rate",
            "public_sector.options.execution_delay_days",
            "public_sector.modules.opinion",
            "public_sector.modules.elections",
            "public_sector.modules.services",
        ):
            with self.subTest(key=key):
                self.assertTrue(config_docs.help_for(key).strip())
                self.assertTrue(config_docs.label_for(key).strip())
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_dashboard_settings.py -q`

Expected: FAIL —— `help_for` 返回空。

- [ ] **Step 3: 实现**

在 `gaworld/settings/config_docs.py` 里找到 `public_sector` 那一段的帮助文案字典，按该文件既有的键名写法追加这八条（键名以该文件里 `public_sector.schedule` 的写法为准）：

```
public_sector.modules.opinion → "公共部门是否装配民意模块：开启后居民每天对政府生成一次支持度与信任。"
public_sector.modules.elections → "公共部门是否装配选举模块：开启后执政权可以由居民的选票决定。"
public_sector.modules.services → "公共部门是否装配公共服务模块：开启后学校、医院、诊所与政务窗口成为有质量与容量的实体。"
public_sector.options.deficit_policy → "财政吃紧时怎么办：debt 举债付息（默认）、austerity 自动削减可调支出、freeze 冻结新政策。"
public_sector.options.deficit_limit → "赤字警戒线：欠款占年化收入的比例，超过就触发紧缩或冻结（默认 0.30）。"
public_sector.options.admin_cost_rate → "行政成本：运转这些项目本身的开销，按支出比例计（默认 2%）。"
public_sector.options.execution_rate → "政策推进速度：每天向公告值靠近的比例（默认 0.25，约八天到九成）。处室能力再乘在上面。"
public_sector.options.execution_delay_days → "政策生效的滞后天数：公布之后过几天才开始推进（默认 1 天）。"
```

英文孪生按该文件既有英文文案字典的写法追加同样八条。

- [ ] **Step 4: 跑测试，确认通过**

Run: `python -m pytest tests/test_dashboard_settings.py -q`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add gaworld/settings/config_docs.py tests/test_dashboard_settings.py
git commit -m "public sector: document the new knobs"
```

---

### Task 12: 面板与 API

面板上加「公告 vs 实际生效」双列和财政/绩效两块；API 加三条 GET 路由，每个都要登记进 openapi。

**Files:**
- Modify: `gaworld/apps/external_systems_api.py`
- Modify: `gaworld/apps/openapi.py`
- Modify: `site/dashboard/external.js`
- Modify: `site/dashboard/locales/zh-CN.json` · `en.json`
- Test: `tests/test_public_sector_api.py`（新）

- [ ] **Step 1: 写失败的测试**

新建 `tests/test_public_sector_api.py`：

```python
"""The public sector's new read-only routes and their openapi entries."""

from __future__ import annotations

import unittest

from gaworld.apps import openapi


class PublicSectorRouteTests(unittest.TestCase):
    def test_the_new_routes_are_documented(self):
        document = openapi.build_document()
        paths = document["paths"]
        for path in (
            "/api/external-systems/public/fiscal",
            "/api/external-systems/public/metrics",
            "/api/external-systems/public/commitments",
        ):
            with self.subTest(path=path):
                self.assertIn(path, paths)
                self.assertIn("get", paths[path])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: 跑测试，确认失败**

Run: `python -m pytest tests/test_public_sector_api.py -q`

Expected: FAIL —— 路由不在 `paths` 里。

- [ ] **Step 3: 实现路由**

在 `gaworld/apps/external_systems_api.py` 里，`public_runtime` 附近新增三个读取函数，沿用该文件既有的 `_read_records` 助手：

```python
def public_fiscal(limit: int = 120) -> dict[str, Any]:
    """The government's daily books."""
    rows = _read_records("public_sector.fiscal")
    return {"rows": rows[-max(1, int(limit or 120)):]}


def public_metrics(limit: int = 120) -> dict[str, Any]:
    """The day's performance numbers."""
    rows = _read_records("public_sector.metrics")
    return {"rows": rows[-max(1, int(limit or 120)):]}
```

`commitments` 复用 `_read_records("public_sector.commitment")`。

路由按该文件既有的写法注册（形如 `Route("external_systems_api", "/api/external-systems", ...)`），把三条挂到 `/api/external-systems/public/...` 下。

在 `gaworld/apps/openapi.py` 的路径表里，紧挨着 `/api/external-systems/public/broadcast` 之后加三条，格式照抄相邻条目：

```python
        "/api/external-systems/public/fiscal": {
            "get": _op("external-systems", "The government's daily books: revenue, outlay, debt"),
        },
        "/api/external-systems/public/metrics": {
            "get": _op("external-systems", "The day's performance numbers: unemployment, gini, median income"),
        },
        "/api/external-systems/public/commitments": {
            "get": _op("external-systems", "The promises in force, and the ones broken"),
        },
```

- [ ] **Step 4: 跑测试，确认通过**

Run: `python -m pytest tests/test_public_sector_api.py tests/test_openapi.py -q`

Expected: PASS。

- [ ] **Step 5: 面板**

在 `site/dashboard/external.js` 的 public 页签渲染里，「现任政府」那张卡下面加一块「公告 vs 实际生效」：

- 用 `publicRuntime().effective_policies`（由服务端补进 `public_runtime` 的返回）与 `publicRuntime().governments` 里现任政府的 `policies` 逐根杠杆对照；
- 差距大于 0.05 的杠杆用警示色标出，文案是「公告 X，实际 Y」；
- 文案一律走 `__()` / `__f()`，占位符键不许用 `__()`；
- 新文案追加到 `site/dashboard/locales/zh-CN.json` 与 `en.json` 的**末尾**，两个文件键相同、顺序相同。

在 `public_runtime` 的返回里补上 `effective_policies`：

```python
        "effective_policies": effective,
```

其中 `effective` 从 `ctx.plugin_state` 之外拿不到 —— 改从记录里取：在 `public_runtime` 里读最近一条 `public_sector.daily` 的 `effective_policies` 字段。

- [ ] **Step 6: 跑面板测试**

Run: `python -m pytest tests/test_dashboard_external_systems.py -q` 与 `node --test site/dashboard/external.test.js`

Expected: PASS。

- [ ] **Step 7: 提交**

```bash
git add gaworld/apps/external_systems_api.py gaworld/apps/openapi.py site/dashboard/external.js site/dashboard/locales/zh-CN.json site/dashboard/locales/en.json tests/test_public_sector_api.py
git commit -m "public sector: the panel shows what was announced and what landed"
```

---

### Task 13: 收尾 —— 全量测试与 Epoch 判定复核

**Files:**
- Test: 全部

- [ ] **Step 1: 跑核心套件**

Run: `python -m pytest --suite core -q`

Expected: PASS。

- [ ] **Step 2: 跑全量套件**

Run: `python -m pytest tests -q`

Expected: PASS（新增的三个测试文件也在内）。

- [ ] **Step 3: 跑架构与行数门禁**

Run: `python -m pytest tests/test_architecture.py tests/test_line_budget.py tests/test_openapi.py tests/test_i18n.py -q`

Expected: PASS —— 架构基线**不得新增条目**（`tests/architecture_baseline.json` 只许缩短）。

- [ ] **Step 4: 复核 Epoch 判定**

确认这一期**没有**改变默认配置（公共部门默认关）的产出：

```bash
git diff <base> -- gaworld/economy/finance.py | grep -n "audit_fields"
```

Expected: 无输出 —— `conservation_audit.csv` 的列没动，`gov_flow` 只是内存里的新记账。

若这条命令**有**输出（说明列被改了），**停下来**，回到 `gaworld/core/comparability.py` 追加一个新的 `Epoch`（追加，不改旧的编号），并在本计划之外单独提交。

- [ ] **Step 5: 跑 lint 棘轮**

Run: `python scripts/lint_ratchet.py`

Expected: 不新增发现。**不要**对整个目录跑 `ruff format` —— 仓库带着几百个不干净的文件，只格式化你动过的那几个：

```bash
ruff format gaworld/public_sector/offices.py gaworld/public_sector/commitments.py gaworld/public_sector/ledger.py gaworld/public_sector/state.py
ruff check --fix gaworld/public_sector/ gaworld/economy/finance.py gaworld/apps/external_systems_api.py
python scripts/lint_ratchet.py
```

- [ ] **Step 6: 提交收尾**

```bash
git add -u gaworld/ tests/ site/
git commit -m "public sector: the core and its books"
```

---

## Self-review

**Spec coverage** — spec 的每一节都有任务：

| Spec 节 | 任务 |
|---|---|
| §1.3 三个缺陷 | Task 1（decree 污染）、Task 2（负池）、Task 3（快进不可见） |
| §4.3 处室与执行度 | Task 5（打折）、Task 6（登记率） |
| §4.6 base/target/effective | Task 5（`_sync_targets` / `_advance` / `_rederive`）、Task 7（测试改写） |
| §4.5 预算账本与赤字策略 | Task 9 |
| §4.4 承诺继承与违约 | Task 10 |
| §8.3 政府池收口 | Task 4 |
| §8.1 记录格式 | Task 2（deficit）、Task 9（fiscal/metrics）、Task 10（commitment） |
| §8.4 面板 | Task 11 |
| §8.5 API | Task 11 |
| §9 配置 | Task 9（默认值）、Task 11（文档登记） |
| §10 测试 | 每个任务自带 |
| §13 Epoch 判定 | Task 13 Step 4 |
| §5 民意 / §6 选举 / §7 公共服务 | **不在本计划** —— 见下面三份计划 |

**Type consistency** —— `state.current/target_policies/effective_policies/commitments/ledger/office_capacity` 在 Task 7 定义，Task 8/9 只用不重定义；`offices.advance/base_value/capacity_for/registration_rate/step_for/delay_for` 在 Task 5 定义，Task 9 只用 `options_of`；`ledger.annualized_revenue/deficit_ratio/austerity_factor/policy_response/metrics` 在 Task 9 定义，Task 10 不用。

**已知留白** —— spec §5/§6/§7 由三份独立计划承接：

- `docs/superpowers/plans/2026-12-01-public-opinion.md`
- `docs/superpowers/plans/2026-12-01-elections.md`
- `docs/superpowers/plans/2026-12-01-civic-services.md`
