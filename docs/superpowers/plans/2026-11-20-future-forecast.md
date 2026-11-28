# 未来预测 (Future Forecast) Implementation Plan


> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a 「未来预测」 tab to the research workbench that answers two questions about a city at a future moment — *will this event happen there?* and *if it does, what will it look like?* — by running GAWorld's real simulation, not by letting agents discuss it.

**Architecture:** A new package `gaworld/forecast/` holds the domain logic (event bank, scenario, signature matching, simulation track, resident track, verdict, report). Three evidence tracks run side by side and are never mixed: the **机制轨** forks the city into isolated worlds and lets the city's own environment generator decide whether the event occurs (the primary answer); the **冲击轨** runs a paired world with the event injected to show *how* it would land; the **居民轨** asks N residents to forecast independently, never seeing each other or the simulation. Every conclusion is computed by code from simulation artifacts — the model only produces the city's own events and each resident's structured reaction.

**Tech Stack:** Python ≥3.11, pytest, `gaworld.parallel` (world forking, subprocess runner, causal estimators), `gaworld.events.life` (life-event channel), vanilla JS + CSS in `site/dashboard/`, node:test for the frontend.

**Spec:** `docs/superpowers/specs/2026-11-20-future-forecast-design.md`

---

## Hard constraints for every task

- New code only inside the `gaworld/` package. No new root-level modules.
- `generative_city_sim.py` has a line budget (`tests/test_line_budget.py`) — do not add lines to it.
- Never write into a city bundle. Every artifact goes under `output/forecast/<run_id>/`.
- Every new HTTP route needs an entry in `gaworld/apps/openapi.py` (`tests/test_openapi.py` fails on an undocumented route).
- Both locale files (`site/dashboard/locales/zh-CN.json` and `en.json`) must carry the same keys in the same order (`tests/test_i18n.py`). Append at the end of both.
- CSS uses the tokens in `site/tokens.css` (`var(--card)`, `var(--line)`, `var(--sunken)`, `var(--ink)`, `var(--muted)`, `var(--green)`). No hard-coded hex.
- No LLM is reached in the test suite. Mock `call_llm`.
- The repo has a dirty working tree from unrelated work. **Stage only the files this task touches.**

## Verified mechanics this plan relies on

| Fact | Where |
|---|---|
| `EnvironmentSystem.start_day` writes the day's city events to `output/environment/timeline.jsonl` with `scope: day|tick|life_event` and fields `id/type/topic/name/description/severity/scope/start_time/end_time/impact_tags/anomaly/anomaly_score` | `gaworld/env/system.py:602` |
| Fast-forward (`long_run.enabled`) skips the tick megaloop, so the `policy_events` channel is **inert**; the **life-event** channel is live there (`life.step` hook) | `generative_city_sim.py:3178`, `gaworld/events/plugin.py:257` |
| In fast-forward the state-history row for a step is appended **before** the `life.step` hook fires, so an event landing in step *k* first shows up in the state series at index *k+1* | `generative_city_sim.py:2992` vs `:3024` |
| `plan_horizon(1, total_days, unit, start_date=…)` returns the `Period` list of a fast-forward run; `period.end_day` is the sim day the step's hook sees | `gaworld/sim/_fastforward.py:292` |
| The simulator's start date is `CONFIG["calendar"]["start_date"]` (default "today") | `generative_city_sim.py:668`, `gaworld/sim/_utils.py:239` |
| `normalize_life_event` hard-codes `"scope": "agent"`; `life_events_for_agent` treats an empty `agent_ids` as "every resident" | `gaworld/events/life.py:946`, `:1062` |
| `bootstrap_ci(values, rng)` returns `(low, high, stderr)`; `sign_flip_p(values, rng)` returns a two-sided p; `bh_qvalues(pvalues)` returns q in input order | `gaworld/parallel/causal.py:106`, `:118`, `:141` |
| `read_state_series(path, panel=False)` returns `{steps, metrics: {metric: [per-step mean]}, agents: {id: {metric: value}}, rows}` | `gaworld/parallel/analysis.py:96` |
| `prepare_experiment(spec, repo_root, output_root=…, experiment_id=…, group=…)` creates `output_root/<id>/worlds/<world_id>/` and returns a manifest whose `worlds[id]["overrides"]` is the per-world config patch | `gaworld/parallel/runner.py:115` |
| `ExperimentRunner(manifest, repo_root, max_parallel=…, reset=…)` launches one subprocess per world with `GAWORLD_CONFIG_OVERRIDES` = that world's overrides | `gaworld/parallel/runner.py:269`, `:326` |
| `reset` clears `life_event_dir(CONFIG)`, so a pre-written event file must be written **after** the reset — or the reset must be skipped | `generative_city_sim.py:173` |
| `world_overrides` forces `long_run.unit = "day"` for `execution_mode="daily_brief"` and forces `long_run.enabled = False` for `"tick"`/`"lean_tick"` — so the forecast patches `long_run` onto the manifest itself | `gaworld/parallel/spec.py:288` |
| `ownership.stamp()` / `visible()` / `owned()` mark and filter member records; `ownership.spawn()` keeps a background job's asking user | `gaworld/accounts/ownership.py` |
| `JobStore(kind)` runs a background job and returns a `job_id`; `research_api` forwards `/api/research/<x>` to the delegate module | `gaworld/apps/game_jobs.py`, `gaworld/apps/research_api.py` |

These were checked against the running code, not just read:

```
sim start: 2026-11-20
day  span=7  after=7 : n=14 event_day=7   total_days=14
month span=3 after=2 : n=5  event_day=92  total_days=151
month span=12 after=2: n=14 event_day=365 total_days=426
life event  -> life_events/events.json   {"events": [...]}   scope="agent" (Task 4 patches it)
state panel -> {"agents": [...], "steps": n, "values": {metric: (agents × steps) array}}
bootstrap_ci -> (low, high, stderr)
```

The 12-month horizon ends on sim day 365 (the target), and the two
aftermath months take the *run* to day 426 — the horizon the forecast
answers about is still twelve months.

## File map

| File | Responsibility |
|---|---|
| `gaworld/forecast/__init__.py` | Package marker; re-exports the module entry points |
| `gaworld/forecast/events.py` | The event bank: `EventSpec`, the 14 built-in events, custom-event construction |
| `gaworld/forecast/scenario.py` | The normalized question: city, horizon, event, seeds, sample size; cost estimate |
| `gaworld/forecast/signature.py` | Reading the environment timeline; matching a signature (hit / suspect / miss) |
| `gaworld/forecast/judge.py` | **Added after the real run**: one model call per world reads the same-domain near-misses and says which of them really is the thing |
| `gaworld/forecast/simulation.py` | Building the paired worlds, injecting the shock, running them, reading their artifacts |
| `gaworld/forecast/effects.py` | Paired per-resident deltas between the shock and baseline worlds, with CI / p / q, the pre-event gap and the DiD; pooled over the seeds |
| `gaworld/forecast/residents.py` | The resident track: sampling, prompting, parsing the structured answer |
| `gaworld/forecast/verdict.py` | Mechanism frequency, resident rate, the agreement flag, the verdict band |
| `gaworld/forecast/report.py` | Markdown export of a finished run |
| `gaworld/forecast/run.py` | Orchestrator: three tracks → one run record → disk |
| `gaworld/apps/forecast_api.py` | HTTP delegate: list the bank, start a run, poll a job, fetch / export / delete a run |
| `gaworld/events/life.py` | **Modified**: `normalize_life_event` accepts `scope: "city"` |
| `site/dashboard/forecast.js` | The tab: pick city / horizon / event, run, read the verdict |
| `site/dashboard/forecast.css` | The tab's styles |
| `site/dashboard/research.html` | **Modified**: the tab button, the pane, the third headline copy |
| `site/dashboard/serious-game.js` | **Modified**: `forecast` joins the `?tab=` whitelist |
| `site/dashboard/locales/zh-CN.json`, `en.json` | **Modified**: the tab's strings |
| `tests/test_forecast.py` | The event bank, the scenario, the signature matching |
| `tests/test_forecast_life.py` | The city-wide life event |
| `tests/test_forecast_effects.py` | The paired effect, the pre-event gap, the DiD, the balance flag, the pooling over the seeds |
| `tests/test_forecast_residents.py` | The resident track: sampling, parsing, the rate |
| `tests/test_forecast_verdict.py` | The mechanism frequency, the bands, the agreement flag |
| `tests/test_forecast_sim.py` | Building and running the paired worlds, injecting the shock |
| `tests/test_forecast_run.py` | The orchestrator: three tracks, one run record |
| `tests/test_forecast_report.py` | The Markdown export |
| `tests/test_forecast_api.py` | The HTTP delegate |
| `tests/test_forecast_judge.py` | The near-miss judgement: the prompt, the parsing, and that a failed call never makes a hit |
| `site/dashboard/forecast.test.js` | The frontend's rendering and URL state |

---

## Execution order

The tasks are executed by a fresh subagent each, reviewed between tasks. The
backend tests are split one file per module instead of one long file, so the
tasks that do not depend on each other can run at the same time without two
agents writing the same file:

| Batch | Tasks | Files each agent owns |
|---|---|---|
| 1 | 1+2+3 (the domain layer), 4, 6, 7, 8 | `gaworld/forecast/{events,scenario,signature}.py` + `tests/test_forecast.py`; `gaworld/events/life.py` + `tests/test_forecast_life.py`; `gaworld/forecast/effects.py` + `tests/test_forecast_effects.py`; `gaworld/forecast/residents.py` + `tests/test_forecast_residents.py`; `gaworld/forecast/verdict.py` + `tests/test_forecast_verdict.py` |
| 2 | 5, 9 | `gaworld/forecast/simulation.py` + `tests/test_forecast_sim.py`; `gaworld/forecast/report.py` + `tests/test_forecast_report.py` |
| 3 | 10 | `gaworld/forecast/run.py` + `tests/test_forecast_run.py` |
| 4 | 11 | `gaworld/apps/forecast_api.py` + the four wiring files + `tests/test_forecast_api.py` |
| 5 | 12 | `site/dashboard/forecast.{js,css,test.js}` + the page, the locales |
| 6 | 13 | the three docs |

`gaworld/forecast/__init__.py` is created before Batch 1 so the agents do not
race on the package directory. **No agent commits** — the coordinator stages
and commits each batch, because concurrent `git commit`s would fight over
the index lock.

---

> **这些勾是事后补的**（2026-11-22）：十三项任务全部落地、测试全绿、提交都在 `Dev` 上，
> 但当时是按任务逐个派活、逐个提交的，勾选框没有跟着勾。真机验证（见文末）又改了几处规则，
> 所以这里补上勾、并把被改动的规则在正文里改写了一遍；下文若是与代码不一致，**以代码为准**。

### Task 1: The event bank

**Files:**
- Create: `gaworld/forecast/__init__.py`
- Create: `gaworld/forecast/events.py`
- Test: `tests/test_forecast.py`

- [x] **Step 1: Write the failing test**

Create `tests/test_forecast.py`:

```python
"""Tests for the 未来预测 module (gaworld.forecast.*).

What we defend:

* the event bank is closed and honest about which events a city can grow on
  its own and which can only be injected;
* a custom event without signature words degrades to exogenous instead of
  pretending the city can be watched for it;
* the scenario rejects an unknown city, a past horizon, an illegal seed count
  and an illegal sample size;
* a signature matches on severity AND the domain AND a literal keyword, and
  only the city's own day-level events count (a tick-scoped wobble and an
  intraday rule do not);
* the domain alone never makes a hit — the bank's natural events share one
  domain, so only the words tell 寒潮 from 暴雨; a same-domain event
  without the words is a *suspect*, never a hit;
* the city-wide shock is injected with an empty ``agent_ids`` and
  ``scope: "city"``, so every resident sees it once;
* the verdict bands and the two-track agreement flag are computed by code;
* the paired effect carries a bootstrap CI, a sign-flip p and a BH q, plus
  the pre-event gap and the DiD that the counterfactual module reads, so
  an unbalanced comparison is flagged rather than called.

No LLM is reached and no city bundle is read.
"""

from __future__ import annotations

import unittest

from gaworld.forecast import events as fce


class EventBankTests(unittest.TestCase):
    def test_bank_holds_both_origins(self):
        bank = fce.list_events()
        origins = {item["origin"] for item in bank}
        self.assertEqual(origins, {fce.ORIGIN_ENDOGENOUS, fce.ORIGIN_EXOGENOUS})

    def test_endogenous_events_carry_a_signature(self):
        for item in fce.list_events():
            if item["origin"] == fce.ORIGIN_ENDOGENOUS:
                self.assertTrue(item["signature"]["keywords"], item["id"])
                self.assertIn("min_severity", item["signature"])

    def test_exogenous_events_carry_no_signature(self):
        for item in fce.list_events():
            if item["origin"] == fce.ORIGIN_EXOGENOUS:
                self.assertEqual(item["signature"], {}, item["id"])

    def test_every_bank_entry_explains_its_mechanism(self):
        for item in fce.list_events():
            self.assertTrue(item["honest_note"].strip(), item["id"])
            self.assertTrue(item["shock_text"].strip(), item["id"])

    def test_no_event_claims_a_company_can_close(self):
        """The repo has no employer entity; the bank must not pretend one."""
        for item in fce.list_events():
            self.assertNotIn("倒闭", item["name"])
            self.assertNotIn("工厂倒闭", item["summary"])

    def test_lookup_by_id(self):
        spec = fce.event_by_id("cold_wave")
        self.assertIsNotNone(spec)
        self.assertEqual(spec.origin, fce.ORIGIN_ENDOGENOUS)
        self.assertIsNone(fce.event_by_id("no_such_event"))

    def test_custom_event_without_keywords_is_exogenous(self):
        spec = fce.custom_event({"name": "海啸", "description": "沿海巨浪"})
        self.assertEqual(spec.origin, fce.ORIGIN_EXOGENOUS)
        self.assertEqual(spec.signature, {})

    def test_custom_event_with_keywords_keeps_its_origin(self):
        spec = fce.custom_event(
            {"name": "雾霾", "description": "能见度低", "origin": "endogenous", "keywords": ["雾霾", "能见度"]}
        )
        self.assertEqual(spec.origin, fce.ORIGIN_ENDOGENOUS)
        self.assertEqual(spec.signature["keywords"], ["雾霾", "能见度"])

    def test_custom_event_without_a_name_is_refused(self):
        with self.assertRaises(ValueError):
            fce.custom_event({"description": "无名事件"})

    def test_custom_event_id_is_stable(self):
        first = fce.custom_event({"name": "海啸", "description": "沿海巨浪"})
        second = fce.custom_event({"name": "海啸", "description": "别的描述"})
        self.assertEqual(first.id, second.id)

    def test_resolve_prefers_the_bank_then_the_custom_payload(self):
        spec = fce.resolve_event("cold_wave")
        self.assertEqual(spec.id, "cold_wave")
        custom = fce.resolve_event("", {"name": "海啸", "description": "沿海巨浪"})
        self.assertTrue(custom.id.startswith("custom_"))


if __name__ == "__main__":
    unittest.main()
```

- [x] **Step 2: Run the test to verify it fails**

Run: `pytest tests/test_forecast.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.forecast'`

- [x] **Step 3: Write the implementation**

Create `gaworld/forecast/__init__.py`:

```python
"""未来预测 — forward simulation of a city at a future moment.

The module answers two questions by running the simulation, not by debating:
whether a city's own mechanisms produce an event, and what that event would
do to the people living there. See
``docs/superpowers/specs/2026-11-20-future-forecast-design.md``.
"""

from __future__ import annotations

__all__ = ["events", "scenario", "signature", "simulation", "effects", "residents", "verdict", "report", "run"]
```

Create `gaworld/forecast/events.py`:

```python
"""The event bank: what a city can grow on its own, and what only a shock
can produce.

The bank is closed on purpose. An event that is not in here is not something
GAWorld's environment generator can grow, so the module answers "this can
only be shocked into the city" instead of pretending to predict it. Every
entry carries an ``honest_note`` saying how far the mechanism actually goes,
because the repo has no health variable and no employer entity — the bank
stops at "行业景气回落" and never says "某厂倒闭".
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

ORIGIN_ENDOGENOUS = "endogenous"
ORIGIN_EXOGENOUS = "exogenous"

ORIGINS = (ORIGIN_ENDOGENOUS, ORIGIN_EXOGENOUS)


@dataclass(frozen=True)
class EventSpec:
    """One event the forecast module knows how to look for and to inject."""

    id: str
    name: str
    origin: str
    summary: str
    honest_note: str
    shock_text: str
    severity: float = 0.6
    forms: tuple[str, ...] = ()
    signature: dict[str, Any] = field(default_factory=dict)
    state_effects: dict[str, float] = field(default_factory=dict)
    impacts: tuple[str, ...] = ()

    @property
    def endogenous(self) -> bool:
        return self.origin == ORIGIN_ENDOGENOUS

    @property
    def detectable(self) -> bool:
        """Whether the city can be *watched* for this event."""
        return self.endogenous and bool(self.signature.get("keywords"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "origin": self.origin,
            "summary": self.summary,
            "honest_note": self.honest_note,
            "shock_text": self.shock_text,
            "severity": self.severity,
            "forms": list(self.forms),
            "signature": dict(self.signature),
            "state_effects": dict(self.state_effects),
            "impacts": list(self.impacts),
        }


def _sig(
    event_type: str,
    topic: str,
    keywords: list[str],
    min_severity: float = 0.3,
) -> dict[str, Any]:
    return {"type": event_type, "topic": topic, "keywords": list(keywords), "min_severity": min_severity}


#: The built-in bank. Endogenous entries are what the environment generator
#: can produce on its own (natural / macro / policy domains); exogenous
#: entries are only ever injected.
EVENT_BANK: tuple[EventSpec, ...] = (
    EventSpec(
        id="cold_wave",
        name="寒潮",
        origin=ORIGIN_ENDOGENOUS,
        summary="强冷空气南下，气温骤降并可能伴生雨雪冰冻。",
        honest_note="天气域的事件由环境生成器每天产出，可被签名匹配到。",
        shock_text="一股强冷空气今天抵达本市，气温骤降并伴有雨雪，路面结冰，生活出行受到明显影响。",
        severity=0.6,
        forms=("持续低温", "急剧降温", "雨雪冰冻", "供暖不足"),
        signature=_sig("natural", "extreme", ["寒潮", "冷空气", "大幅降温", "低温", "雨雪冰冻"], 0.3),
        state_effects={"stress": 0.15, "mobility_intent": -0.1, "econ_security": -0.05},
        impacts=("户外作业暂停", "公共交通班次减少", "取暖支出上升", "呼吸道不适增加"),
    ),
    EventSpec(
        id="rainstorm_flood",
        name="暴雨与内涝",
        origin=ORIGIN_ENDOGENOUS,
        summary="持续强降雨导致低洼路段积水与短时内涝。",
        honest_note="极端天气条目在天气状态池中，可被签名匹配到。",
        shock_text="今天本市出现持续强降雨，多处低洼路段积水，短时内涝，出行与营业受到影响。",
        severity=0.7,
        forms=("短时积水", "地下车库倒灌", "通勤延误", "商铺停业"),
        signature=_sig("natural", "extreme", ["暴雨", "强降雨", "内涝", "积水", "洪涝"], 0.4),
        state_effects={"stress": 0.2, "mobility_intent": -0.15, "energy": -0.1},
        impacts=("通勤时间翻倍", "低洼住户转移", "商铺临时停业", "城市运行成本上升"),
    ),
    EventSpec(
        id="heat_wave",
        name="高温热浪",
        origin=ORIGIN_ENDOGENOUS,
        summary="连续数日极端高温，电力负荷与健康压力上升。",
        honest_note="高温是天气状态池里的常驻条目，仓库没有健康变量，只能通过压力与需求间接观察。",
        shock_text="本市已连续多日最高气温超过 37℃，今天仍无明显缓解，空调与户外作业压力显著。",
        severity=0.6,
        forms=("连续高温", "夜间不降温", "用电高峰", "户外作业限制"),
        signature=_sig("natural", "weather", ["高温", "热浪", "酷暑"], 0.4),
        state_effects={"stress": 0.15, "energy": -0.15, "fatigue_debt": 0.1},
        impacts=("空调电费上升", "户外作业时段调整", "老人与慢病人群压力上升"),
    ),
    EventSpec(
        id="air_quality",
        name="空气质量恶化",
        origin=ORIGIN_ENDOGENOUS,
        summary="污染扩散条件差，PM2.5 浓度上升并触发预警。",
        honest_note="环境生成器有空气质量预警条目，可被签名匹配到；没有健康变量，只能看行为与压力。",
        shock_text="今天本市空气质量恶化，PM2.5 浓度明显上升并发布预警，户外活动受限。",
        severity=0.5,
        forms=("污染预警", "口罩出门", "户外活动取消", "敏感人群减少外出"),
        signature=_sig("natural", "extreme", ["空气质量", "雾霾", "污染", "PM2.5"], 0.3),
        state_effects={"stress": 0.1, "mobility_intent": -0.05, "city_identity": -0.05},
        impacts=("户外活动减少", "口罩与防护支出", "呼吸道敏感人群减少外出"),
    ),
    EventSpec(
        id="consumption_weak",
        name="消费走弱",
        origin=ORIGIN_ENDOGENOUS,
        summary="社会消费数据走弱，零售与服务需求回落。",
        honest_note="宏观条目由环境生成器产出，可被签名匹配到；后果通过经济账（营业额、恩格尔系数）观察。",
        shock_text="本月社会消费数据走弱，零售与服务需求回落，部分商户反映客流明显减少。",
        severity=0.5,
        forms=("客流下降", "打折清货", "储蓄意愿上升", "临时缩减开支"),
        signature=_sig("economic", "macro", ["消费", "零售", "需求走弱", "消费降级"], 0.3),
        state_effects={"econ_security": -0.1, "stress": 0.05},
        impacts=("小微商户营收下降", "家庭开支结构变化", "兼职与临时岗位减少"),
    ),
    EventSpec(
        id="industry_slowdown",
        name="制造业景气回落",
        origin=ORIGIN_ENDOGENOUS,
        summary="制造业景气回落，订单与产量下行。",
        honest_note="宏观条目可被签名匹配到；仓库没有公司/雇主实体，所以只能说到行业景气为止。",
        shock_text="本月制造业景气回落，订单与产量下行，产业链上下游同步承压。",
        severity=0.6,
        forms=("订单减少", "减产", "延迟发薪", "转向灵活就业"),
        signature=_sig("economic", "macro", ["制造业", "景气", "订单下滑", "产量回落"], 0.3),
        state_effects={"econ_security": -0.15, "stress": 0.1},
        impacts=("灵活就业岗位减少", "家庭收入预期下调", "转行与再培训需求上升"),
    ),
    EventSpec(
        id="employment_policy",
        name="就业促进政策出台",
        origin=ORIGIN_ENDOGENOUS,
        summary="地方政府发布就业促进政策细则。",
        honest_note="政策条目由环境配置的政策事件池产出；注意它在快进模式下不触发，只作环境事件出现。",
        shock_text="地方政府今天发布就业促进政策细则，涉及岗位补贴与灵活就业社保。",
        severity=0.4,
        forms=("岗位补贴", "社保减免", "见习岗位", "创业担保贷款"),
        signature=_sig("political", "policy", ["就业促进", "就业政策", "岗位补贴", "用工政策"], 0.2),
        state_effects={"econ_security": 0.05, "policy_sensitivity": 0.05},
        impacts=("灵活就业者参保成本下降", "求职预期改善", "政策知晓率低导致效果有限"),
    ),
    EventSpec(
        id="platform_compliance",
        name="平台用工合规检查启动",
        origin=ORIGIN_ENDOGENOUS,
        summary="平台用工合规检查启动，零工经济规则收紧。",
        honest_note="政策条目可被签名匹配到；后果落在平台依赖度与平台从业者的收入与压力上。",
        shock_text="今天平台用工合规检查启动，零工平台的派单规则与结算方式收紧。",
        severity=0.5,
        forms=("派单减少", "结算周期拉长", "要求实名与备案", "转向线下中介"),
        signature=_sig("political", "policy", ["合规检查", "平台用工", "用工规范", "平台监管"], 0.2),
        state_effects={"platform_dependence": -0.1, "econ_security": -0.05, "policy_sensitivity": 0.05},
        impacts=("平台从业者收入波动", "转向熟人中介与线下零工", "企业用工合规成本上升"),
    ),
    EventSpec(
        id="inflation_expectation",
        name="居民通胀预期上升",
        origin=ORIGIN_ENDOGENOUS,
        summary="物价上行预期增强，居民提前消费或增加储蓄。",
        honest_note="宏观条目可被签名匹配到；经济账里的恩格尔系数是主要观察口。",
        shock_text="物价上行预期增强，居民普遍预期未来物价继续上涨，部分家庭提前采购或转向储蓄。",
        severity=0.5,
        forms=("提前采购", "增加储蓄", "缩减可选消费", "比价行为增加"),
        signature=_sig("economic", "macro", ["通胀", "物价上涨", "涨价预期", "生活成本"], 0.3),
        state_effects={"stress": 0.1, "econ_security": -0.05},
        impacts=("食品与日用品支出上升", "可选消费被压缩", "家庭对收入波动的敏感度上升"),
    ),
    EventSpec(
        id="earthquake",
        name="地震",
        origin=ORIGIN_EXOGENOUS,
        summary="突发地震，城市设施与居民生活受到冲击。",
        honest_note="外生事件：环境生成器不会自发产出地震，仓库也没有建筑损毁模型，只能做冲击推演。",
        shock_text="今天上午本市发生地震，震感明显，部分区域供电与供水中断，余震持续。",
        severity=0.9,
        forms=("设施中断", "居民紧急避险", "临时安置", "互助救援"),
        impacts=("公共服务中断", "家庭财产损失", "社区互助增强", "通勤与工作长时间中断"),
    ),
    EventSpec(
        id="outbreak",
        name="疫情",
        origin=ORIGIN_EXOGENOUS,
        summary="突发传染病流行，人群接触大幅减少。",
        honest_note="外生事件；仓库没有健康变量，感染与治愈无法被建模，只能推演行为与社会经济后果。",
        shock_text="本市报告一起聚集性疫情，多个区域实施出行管控，公众聚集活动暂停。",
        severity=0.85,
        forms=("出行管控", "居家办公", "聚集取消", "抢购物资"),
        impacts=("服务业客流骤降", "家庭支出结构改变", "公共服务需求激增"),
    ),
    EventSpec(
        id="war",
        name="战争",
        origin=ORIGIN_EXOGENOUS,
        summary="战事波及本地，物价、供应与出行全面承压。",
        honest_note="外生事件；模型的资源与供应链只有粗粒度账本，不做战争推演。",
        shock_text="战事波及本地，物资供应紧张，物价快速上涨，出行与物流大面积受限。",
        severity=0.9,
        forms=("物资短缺", "物价飞涨", "人口外流", "抢购与囤积"),
        impacts=("基础物资价格失控", "家庭安全感下降", "外出意愿下降"),
    ),
    EventSpec(
        id="factory_accident",
        name="工厂事故",
        origin=ORIGIN_EXOGENOUS,
        summary="生产设施发生事故，局部生产与就业受影响。",
        honest_note="外生事件；仓库没有公司实体，无法指定是哪一家企业，只能作为区域性冲击。",
        shock_text="本市一处生产设施发生事故，局部生产中断，周边路段临时管制。",
        severity=0.8,
        forms=("局部停产", "路段管制", "噪音与污染", "周边收入受损"),
        impacts=("周边从业者收入中断", "通勤绕行", "社区安全感下降"),
    ),
    EventSpec(
        id="mass_layoff",
        name="大规模裁员",
        origin=ORIGIN_EXOGENOUS,
        summary="用工需求骤减，失业与收入下降。",
        honest_note="外生触发，但经济账对含“裁员/失业”的事件有确定性的收入扣减，所以后果是可算的。",
        shock_text="今天多家用工方宣布大规模裁员，相关岗位停止招聘，在岗人员收入预计明显下降。",
        severity=0.75,
        forms=("收入骤降", "求职潮", "消费收缩", "家庭支出压缩"),
        impacts=("失业率上升", "家庭收入预期下调", "消费与借贷意愿下降"),
    ),
)


def list_events() -> list[dict[str, Any]]:
    """The bank as JSON-friendly dicts, for the API and the page."""
    return [item.to_dict() for item in EVENT_BANK]


def event_by_id(event_id: str) -> EventSpec | None:
    wanted = str(event_id or "").strip()
    for item in EVENT_BANK:
        if item.id == wanted:
            return item
    return None


def custom_event(payload: dict[str, Any]) -> EventSpec:
    """Build a custom event from the request.

    A custom event with no signature words cannot be watched for in the
    city's own event stream, so it is treated as exogenous by default — the
    module then answers "how would this hit the city", never "will it
    happen".
    """
    if not isinstance(payload, dict):
        raise ValueError("自定义事件必须是对象")
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("自定义事件需要一个名字")
    description = str(payload.get("description") or "").strip()
    origin = str(payload.get("origin") or ORIGIN_EXOGENOUS).strip().lower()
    if origin not in ORIGINS:
        raise ValueError("事件来源只能是 endogenous 或 exogenous")
    keywords = [str(item).strip() for item in (payload.get("keywords") or []) if str(item).strip()]
    signature: dict[str, Any] = {}
    if origin == ORIGIN_ENDOGENOUS and keywords:
        try:
            min_severity = float(payload.get("min_severity") or 0.3)
        except (TypeError, ValueError):
            min_severity = 0.3
        signature = _sig(
            str(payload.get("type") or "").strip(),
            str(payload.get("topic") or "").strip(),
            keywords,
            max(0.0, min(1.0, min_severity)),
        )
    elif origin == ORIGIN_ENDOGENOUS:
        # Endogenous without signature words: the city cannot be watched.
        origin = ORIGIN_EXOGENOUS
    digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
    try:
        severity = max(0.0, min(1.0, float(payload.get("severity") or 0.6)))
    except (TypeError, ValueError):
        severity = 0.6
    return EventSpec(
        id=f"custom_{digest}",
        name=name,
        origin=origin,
        summary=description or name,
        honest_note=(
            "自定义内生事件：按签名词在城市自己的事件流里找。"
            if origin == ORIGIN_ENDOGENOUS
            else "自定义外生事件：城市机制里长不出来，只能做冲击推演。"
        ),
        shock_text=description or f"今天，{name} 发生在本市。",
        severity=severity,
        forms=tuple(str(item).strip() for item in (payload.get("forms") or []) if str(item).strip()),
        signature=signature,
        state_effects=dict(payload.get("state_effects") or {}),
        impacts=tuple(str(item).strip() for item in (payload.get("impacts") or []) if str(item).strip()),
    )


def resolve_event(event_id: str, custom: dict[str, Any] | None = None) -> EventSpec:
    """The event to forecast: a bank entry, or a custom one from the request."""
    spec = event_by_id(event_id)
    if spec is not None:
        return spec
    if custom:
        return custom_event(custom)
    raise ValueError(f"事件库里没有「{event_id}」，请改用库内事件或自定义一个")


__all__ = [
    "EVENT_BANK",
    "ORIGIN_ENDOGENOUS",
    "ORIGIN_EXOGENOUS",
    "ORIGINS",
    "EventSpec",
    "custom_event",
    "event_by_id",
    "list_events",
    "resolve_event",
]
```

- [x] **Step 4: Run the test to verify it passes**

Run: `pytest tests/test_forecast.py -v`
Expected: PASS — 12 tests

- [x] **Step 5: Commit**

```bash
git add gaworld/forecast/__init__.py gaworld/forecast/events.py tests/test_forecast.py
git commit -m "the forecast module starts from a closed event bank"
```

---

### Task 2: The scenario — city, horizon, event, seeds, sample

**Files:**
- Create: `gaworld/forecast/scenario.py`
- Modify: `tests/test_forecast.py`

- [x] **Step 1: Write the failing test**

Append to `tests/test_forecast.py`:

```python
from gaworld.forecast import scenario as fcs


class ScenarioTests(unittest.TestCase):
    CITIES = [
        {"slug": "wuzhen", "name": "乌镇", "count": 12},
        {"slug": "london", "name": "伦敦", "count": 30},
    ]

    def test_preset_horizon_becomes_a_step_plan(self):
        sc = fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "3m"},
            cities=self.CITIES,
        )
        self.assertEqual(sc.unit, "month")
        self.assertEqual(sc.span_steps, 3)
        self.assertEqual(sc.after_steps, 2)
        self.assertEqual(sc.total_steps, 5)
        self.assertGreater(sc.total_days, sc.span_steps * 28)

    def test_short_horizon_uses_day_granularity(self):
        sc = fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1w"},
            cities=self.CITIES,
        )
        self.assertEqual(sc.unit, "day")
        self.assertEqual(sc.span_steps, 7)
        self.assertEqual(sc.total_steps, 14)
        self.assertEqual(sc.total_days, 14)

    def test_event_day_lands_on_the_span_step(self):
        sc = fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1w"},
            cities=self.CITIES,
        )
        self.assertEqual(sc.event_day, 7)
        self.assertEqual(sc.event_step, 6)

    def test_unknown_city_is_refused(self):
        with self.assertRaises(ValueError):
            fcs.normalize_scenario({"city": "atlantis", "event": "cold_wave"}, cities=self.CITIES)

    def test_illegal_seed_count_is_refused(self):
        with self.assertRaises(ValueError):
            fcs.normalize_scenario(
                {"city": "wuzhen", "event": "cold_wave", "seeds": 4}, cities=self.CITIES
            )

    def test_illegal_sample_size_is_refused(self):
        with self.assertRaises(ValueError):
            fcs.normalize_scenario(
                {"city": "wuzhen", "event": "cold_wave", "residents": 7}, cities=self.CITIES
            )

    def test_horizon_longer_than_a_year_is_refused(self):
        with self.assertRaises(ValueError):
            fcs.normalize_scenario(
                {"city": "wuzhen", "event": "cold_wave", "horizon": {"days": 400}}, cities=self.CITIES
            )

    def test_a_past_target_is_refused(self):
        with self.assertRaises(ValueError):
            fcs.normalize_scenario(
                {"city": "wuzhen", "event": "cold_wave", "horizon": "1w"},
                cities=self.CITIES,
                today="2030-01-01",
            )

    def test_cost_estimate_counts_both_worlds(self):
        sc = fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "3m", "seeds": 3, "residents": 12},
            cities=self.CITIES,
        )
        estimate = fcs.estimate_calls(sc)
        self.assertEqual(estimate["worlds"], 6)
        self.assertEqual(estimate["briefs"], 6 * sc.total_steps * 12)
        self.assertGreater(estimate["total"], estimate["briefs"])

    def test_scenario_round_trips_to_json(self):
        sc = fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1m"}, cities=self.CITIES
        )
        payload = sc.to_dict()
        self.assertEqual(payload["event"]["id"], "cold_wave")
        self.assertEqual(payload["unit"], "month")
        self.assertIn("event_day", payload)
```

- [x] **Step 2: Run the test to verify it fails**

Run: `pytest tests/test_forecast.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.forecast.scenario'`

- [x] **Step 3: Write the implementation**

Create `gaworld/forecast/scenario.py`:

```python
"""The forecast question, normalized: city, horizon, event, seeds, sample.

The horizon is expressed in *steps*, because a step is what the simulator
actually runs: one day for short horizons, one month for long ones. The
target day is then read off the same ``plan_horizon`` the simulator uses, so
the forecast and the run can never disagree about when the event lands.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from gaworld.forecast.events import EventSpec, resolve_event

#: Preset horizons. ``unit`` decides how long a step is; ``after_steps`` is
#: how many steps of aftermath the shock world is observed for.
HORIZONS: dict[str, dict[str, Any]] = {
    "1w": {"label": "一周后", "unit": "day", "span_steps": 7, "after_steps": 7},
    "1m": {"label": "一个月后", "unit": "month", "span_steps": 1, "after_steps": 2},
    "3m": {"label": "三个月后", "unit": "month", "span_steps": 3, "after_steps": 2},
    "6m": {"label": "半年后", "unit": "month", "span_steps": 6, "after_steps": 2},
    "12m": {"label": "一年后", "unit": "month", "span_steps": 12, "after_steps": 2},
}

#: How many days one step of each unit covers. Used only to plan a horizon
#: that is long enough to hold the requested number of steps.
DAYS_PER_STEP = {"day": 1, "month": 31, "year": 366}

MAX_HORIZON_DAYS = 365
MAX_DAY_GRANULARITY_DAYS = 14
SEED_CHOICES = (3, 5, 8)
RESIDENT_CHOICES = (6, 12, 18, 24)
DEFAULT_SEEDS = 3
DEFAULT_RESIDENTS = 12


@dataclass(frozen=True)
class Scenario:
    """One normalized forecast question."""

    city: str
    city_name: str
    event: EventSpec
    horizon: str
    horizon_label: str
    unit: str
    span_steps: int
    after_steps: int
    total_steps: int
    total_days: int
    event_day: int
    event_step: int
    seeds: int
    residents: int
    seed: int
    provider: str
    agent_ids: tuple[int, ...]
    start_date: str

    @property
    def post_steps(self) -> range:
        """The steps after the event lands — where its effect shows up."""
        return range(self.span_steps, self.total_steps)

    def to_dict(self) -> dict[str, Any]:
        return {
            "city": self.city,
            "city_name": self.city_name,
            "event": self.event.to_dict(),
            "horizon": self.horizon,
            "horizon_label": self.horizon_label,
            "unit": self.unit,
            "span_steps": self.span_steps,
            "after_steps": self.after_steps,
            "total_steps": self.total_steps,
            "total_days": self.total_days,
            "event_day": self.event_day,
            "event_step": self.event_step,
            "seeds": self.seeds,
            "residents": self.residents,
            "seed": self.seed,
            "provider": self.provider,
            "agent_ids": list(self.agent_ids),
            "start_date": self.start_date,
        }


def sim_start_date() -> date:
    """The simulator's first day, read from the same config it reads."""
    from gaworld.settings import CONFIG
    from gaworld.sim._utils import _parse_sim_start_date

    calendar = CONFIG.get("calendar") or {}
    return _parse_sim_start_date(calendar.get("start_date", "today"))


def plan_steps(unit: str, span_steps: int, after_steps: int, start: date) -> list[Any]:
    """The simulator's own step plan, truncated to the requested steps.

    ``plan_horizon`` clips its last period to the horizon it is given, so the
    plan is built over a horizon one step longer than needed and truncated —
    every period that survives is a full one.
    """
    from gaworld.sim._fastforward import plan_horizon

    total_steps = span_steps + after_steps
    guess = (total_steps + 1) * DAYS_PER_STEP.get(unit, 31)
    periods = plan_horizon(1, guess, unit, start_date=start)
    return periods[:total_steps]


def _resolve_horizon(raw: Any) -> tuple[str, str, str, int, int]:
    """``(key, label, unit, span_steps, after_steps)`` for a preset or a custom span."""
    if isinstance(raw, str) and raw.strip():
        key = raw.strip()
        preset = HORIZONS.get(key)
        if preset is None:
            raise ValueError("未知的时间跨度，请用 1w / 1m / 3m / 6m / 12m 或自定义天数")
        return (
            key,
            preset["label"],
            preset["unit"],
            int(preset["span_steps"]),
            int(preset["after_steps"]),
        )

    if isinstance(raw, dict):
        days = raw.get("days")
        try:
            days = int(days)
        except (TypeError, ValueError):
            raise ValueError("自定义跨度需要一个整数天数") from None
        if days < 1:
            raise ValueError("跨度至少是 1 天")
        if days > MAX_HORIZON_DAYS:
            raise ValueError(f"跨度最多 {MAX_HORIZON_DAYS} 天")
        if days <= MAX_DAY_GRANULARITY_DAYS:
            return ("custom", f"{days} 天后", "day", days, 7)
        span_steps = max(1, int(days / 30 + 0.5))
        return ("custom", f"约 {span_steps} 个月后", "month", span_steps, 2)

    raise ValueError("请选择时间跨度")


def _city_entry(cities: list[dict[str, Any]], wanted: str) -> dict[str, Any] | None:
    for item in cities:
        if str(item.get("slug") or item.get("id") or "") == wanted:
            return item
    for item in cities:
        if str(item.get("name") or "") == wanted:
            return item
    return None


def normalize_scenario(
    payload: dict[str, Any],
    *,
    cities: list[dict[str, Any]] | None = None,
    today: str | None = None,
) -> Scenario:
    """Validate a forecast request into a :class:`Scenario`."""
    if not isinstance(payload, dict):
        raise ValueError("预测请求必须是对象")

    if cities is None:
        from gaworld.interview.roster import city_catalogue

        cities = city_catalogue()

    wanted = str(payload.get("city") or "").strip()
    if not wanted:
        raise ValueError("请选择一个城市")
    entry = _city_entry(cities, wanted)
    if entry is None:
        raise ValueError(f"找不到城市「{wanted}」")
    city = str(entry.get("slug") or entry.get("id") or wanted)
    city_name = str(entry.get("name") or city)

    event = resolve_event(str(payload.get("event") or ""), payload.get("custom_event"))

    key, label, unit, span_steps, after_steps = _resolve_horizon(payload.get("horizon"))

    seeds = int(payload.get("seeds") or DEFAULT_SEEDS)
    if seeds not in SEED_CHOICES:
        raise ValueError(f"种子数只能是 {', '.join(str(item) for item in SEED_CHOICES)}")
    residents = int(payload.get("residents") or DEFAULT_RESIDENTS)
    if residents not in RESIDENT_CHOICES:
        raise ValueError(f"居民样本只能是 {', '.join(str(item) for item in RESIDENT_CHOICES)}")
    seed = int(payload.get("seed") or 20261120)

    start = sim_start_date()
    periods = plan_steps(unit, span_steps, after_steps, start)
    if len(periods) < span_steps + after_steps:
        raise ValueError("时间跨度算不出足够的步数")
    event_day = int(periods[span_steps - 1].end_day)
    total_days = int(periods[-1].end_day)

    target = start + timedelta(days=event_day - 1)
    if today:
        limit = date.fromisoformat(today)
    else:
        limit = date.today()
    if target <= limit:
        raise ValueError("目标时刻必须在未来")

    return Scenario(
        city=city,
        city_name=city_name,
        event=event,
        horizon=key,
        horizon_label=label,
        unit=unit,
        span_steps=span_steps,
        after_steps=after_steps,
        total_steps=span_steps + after_steps,
        total_days=total_days,
        event_day=event_day,
        event_step=span_steps - 1,
        seeds=seeds,
        residents=residents,
        seed=seed,
        provider=str(payload.get("provider") or "").strip(),
        agent_ids=tuple(int(item) for item in (payload.get("agent_ids") or [])),
        start_date=start.isoformat(),
    )


def estimate_calls(scenario: Scenario) -> dict[str, int]:
    """How many model calls a run will make, before it starts.

    One brief per resident per step per world, one environment generation
    per step per world, one appraisal per resident in each shocked world,
    one judgement per world that has near-misses to read, and one
    rehearsal call per resident.
    """
    worlds = scenario.seeds * 2
    briefs = worlds * scenario.total_steps * scenario.residents
    environment = worlds * scenario.total_steps
    appraisal = scenario.seeds * scenario.residents
    judgement = worlds
    rehearsal = scenario.residents
    return {
        "worlds": worlds,
        "steps": scenario.total_steps,
        "residents": scenario.residents,
        "briefs": briefs,
        "environment": environment,
        "appraisal": appraisal,
        "judgement": judgement,
        "rehearsal": rehearsal,
        "total": briefs + environment + appraisal + judgement + rehearsal,
    }


def list_horizons() -> list[dict[str, Any]]:
    """The preset horizons, for the page."""
    return [
        {"key": key, "label": value["label"], "unit": value["unit"], "span_steps": value["span_steps"]}
        for key, value in HORIZONS.items()
    ]


__all__ = [
    "DEFAULT_RESIDENTS",
    "DEFAULT_SEEDS",
    "HORIZONS",
    "MAX_HORIZON_DAYS",
    "RESIDENT_CHOICES",
    "SEED_CHOICES",
    "Scenario",
    "estimate_calls",
    "list_horizons",
    "normalize_scenario",
    "plan_steps",
    "sim_start_date",
]
```

- [x] **Step 4: Run the test to verify it passes**

Run: `pytest tests/test_forecast.py -v`
Expected: PASS — 23 tests

- [x] **Step 5: Commit**

```bash
git add gaworld/forecast/scenario.py tests/test_forecast.py
git commit -m "the forecast question normalizes into city, horizon, event and sample"
```

---

### Task 3: Matching a signature against the city's own event stream

**Files:**
- Create: `gaworld/forecast/signature.py`
- Modify: `tests/test_forecast.py`

- [x] **Step 1: Write the failing test**

Append to `tests/test_forecast.py` (the sketch below is the shipped
class; the matching rule was rewritten after the real run, so the old
"type or topic is enough" test is gone):

```python
class SignatureTests(unittest.TestCase):
    SIGNATURE: ClassVar[dict[str, Any]] = {
        "type": "natural",
        "topic": "extreme",
        "keywords": ["寒潮"],
        "min_severity": 0.3,
    }

    def test_keyword_hit(self):
        result = fcsig.match_stream([_event()], self.SIGNATURE)
        self.assertTrue(result["hit"])
        self.assertEqual(len(result["matches"]), 1)
        self.assertEqual(result["first_day"], 1)

    def test_a_domain_match_alone_is_not_a_hit(self):
        """The domain cannot tell the bank's events apart — 寒潮, 暴雨 and
        空气质量恶化 all live in the natural domain — so only the words
        make it a hit."""
        result = fcsig.match_stream([_event(name="天气异动")], self.SIGNATURE)
        self.assertFalse(result["hit"])
        self.assertEqual(len(result["suspects"]), 0)

    def test_severity_below_the_floor_is_a_miss(self):
        result = fcsig.match_stream([_event(severity=0.1)], self.SIGNATURE)
        self.assertFalse(result["hit"])
        self.assertEqual(result["suspects"], [])

    def test_unrelated_event_is_a_miss(self):
        result = fcsig.match_stream(
            [_event(name="消费走弱", event_type="economic", topic="macro")], self.SIGNATURE
        )
        self.assertFalse(result["hit"])

    def test_tick_scoped_events_do_not_count(self):
        result = fcsig.match_stream([_event(scope="tick")], self.SIGNATURE)
        self.assertFalse(result["hit"])

    def test_a_city_scoped_event_counts(self):
        """The simulator nests a day's events inside one day record, and
        each of them is a city-wide event — the record carries the day
        scope, not the event."""
        result = fcsig.match_stream([_event(scope="city")], self.SIGNATURE)
        self.assertTrue(result["hit"])

    def test_an_intraday_rule_is_not_a_city_event(self):
        result = fcsig.match_stream([_event(topic="intraday", scope="city")], self.SIGNATURE)
        self.assertFalse(result["hit"])

    def test_a_suspect_is_the_same_domain_without_the_words(self):
        # A suspect is in the signature's domain, clears the floor and
        # never says the thing. It is reported separately and never counts
        # as a hit — with or without a judge.
        events = [_event(name="初冬降温与昼夜温差", topic="weather")]
        result = fcsig.match_stream(events, self.SIGNATURE)
        self.assertFalse(result["hit"])
        self.assertEqual(result["suspects"], [])
        judged = fcsig.match_stream(events, self.SIGNATURE, judge=lambda items, sig: [True])
        self.assertFalse(judged["hit"])
        self.assertEqual(len(judged["suspects"]), 1)

    def test_an_event_outside_the_domain_is_not_even_a_suspect(self):
        events = [
            _event(
                name="剧烈天气过程",
                description="气温断崖式下降",
                event_type="weather",
                topic="anomaly",
            )
        ]
        result = fcsig.match_stream(events, self.SIGNATURE)
        self.assertFalse(result["hit"])
        self.assertEqual(result["suspects"], [])
        judged = fcsig.match_stream(events, self.SIGNATURE, judge=lambda items, sig: [True])
        self.assertFalse(judged["hit"])
        self.assertEqual(len(judged["suspects"]), 0)

    def test_earliest_hit_is_the_occurrence(self):
        events = [_event(), _event(name="第二轮寒潮")]
        events[1]["day"] = 5
        result = fcsig.match_stream(events, self.SIGNATURE)
        self.assertEqual(result["first_day"], 1)
        self.assertEqual(len(result["matches"]), 2)

    def test_timeline_reader_keeps_only_day_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "timeline.jsonl")
            lines = [
                {"scope": "day", "day": 1, "events": [_event()]},
                {"scope": "tick", "day": 1, "events": [_event(scope="tick")]},
                {"scope": "day", "day": 2, "events": []},
            ]
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("\n".join(json.dumps(item, ensure_ascii=False) for item in lines))
            events = fcsig.read_timeline(path)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["day"], 1)

    def test_timeline_reader_flattens_the_nested_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "timeline.jsonl"
            lines = [
                {"scope": "day", "day": 7, "events": [_event(name="寒潮"), _event(name="晴朗")]},
            ]
            path.write_text(
                "\n".join(json.dumps(item, ensure_ascii=False) for item in lines),
                encoding="utf-8",
            )
            events = fcsig.read_timeline(str(path))
            self.assertEqual([item["name"] for item in events], ["寒潮", "晴朗"])
            self.assertEqual([item["day"] for item in events], [7, 7])

    def test_a_real_day_record_is_matched(self):
        """The shape the simulator actually writes: a day record whose
        nested events are city-scoped. Read end to end, the signature has
        to find them — this is the path the mechanism track lives on."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "timeline.jsonl"
            record = {
                "scope": "day",
                "day": 3,
                "events": [
                    _event(name="寒潮来袭", topic="extreme", severity=0.32, scope="city"),
                ],
            }
            path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            events = fcsig.read_timeline(str(path))
            result = fcsig.match_stream(events, self.SIGNATURE)
            self.assertTrue(result["hit"])
            self.assertEqual(result["first_day"], 3)

    def test_a_milder_weather_event_is_a_suspect_not_a_hit(self):
        """What the city actually writes for a cold spell: the same domain,
        never the word. That is the suspect path, and it does not count."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "timeline.jsonl"
            record = {
                "scope": "day",
                "day": 2,
                "events": [
                    _event(name="初冬降温与昼夜温差", topic="weather", severity=0.32, scope="city"),
                ],
            }
            path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            events = fcsig.read_timeline(str(path))
            result = fcsig.match_stream(events, self.SIGNATURE)
            self.assertFalse(result["hit"])
            judged = fcsig.match_stream(events, self.SIGNATURE, judge=lambda items, sig: [True])
            self.assertFalse(judged["hit"])
            self.assertEqual(len(judged["suspects"]), 1)

    def test_missing_timeline_is_empty(self):
        self.assertEqual(fcsig.read_timeline("/nonexistent/timeline.jsonl"), [])


if __name__ == "__main__":
    unittest.main()
```

- [x] **Step 2: Run the test to verify it fails**

Run: `pytest tests/test_forecast.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.forecast.signature'`

- [x] **Step 3: Write the implementation**

Create `gaworld/forecast/signature.py` (the sketch below is the file as
shipped — the matching rule was rewritten after the real run; see the
verification section at the end):

```python
"""Matching a bank's signature against the city's own event stream.

A hit is a *literal* match: the severity clears the floor, the event is in
the signature's domain, **and** its text carries one of the signature's
words. A suspect is an event that clears the floor and sits in the same
domain but never says the thing — a model call picks the ones that read
like it, and a suspect never counts as a hit: it is reported separately so
the reader can see the near-misses.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from typing import Any

#: How many suspect candidates are handed to the judge in one call.
MAX_JUDGE_CANDIDATES = 8

Judge = Callable[[list[dict[str, Any]], dict[str, Any]], list[bool]]


def read_timeline(path: str) -> list[dict[str, Any]]:
    """The day's city-level events the environment generator produced.

    The simulator writes **one line per step**, with the step's events nested
    inside it (``{"scope": "day", "day": 42, "events": [...]}``), so the lines
    are flattened here and every event inherits its step's day number.

    Only ``scope: day`` lines are read: a tick-scoped wobble is not a
    city-level event happening.
    """
    events: list[dict[str, Any]] = []
    if not path or not os.path.exists(path):
        return events
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(payload, dict):
                    continue
                if str(payload.get("scope") or "") != "day":
                    continue
                day = int(payload.get("day") or 0)
                nested = payload.get("events")
                if not isinstance(nested, list):
                    nested = []
                for event in nested:
                    if not isinstance(event, dict):
                        continue
                    item = dict(event)
                    item["day"] = day
                    item.setdefault("date", str(payload.get("date") or ""))
                    events.append(item)
    except OSError:
        return events
    return events


def _severity(event: dict[str, Any]) -> float:
    try:
        return float(event.get("severity", 0.0))
    except (TypeError, ValueError):
        return 0.0


def _day(event: dict[str, Any]) -> int:
    """The sim day an event belongs to.

    A stream that carries no day numbers is one day's events, so they all
    land on day 1 and the earliest hit is the occurrence.
    """
    try:
        day = int(event.get("day") or 0)
    except (TypeError, ValueError):
        day = 0
    return day or 1


def _text(event: dict[str, Any]) -> str:
    return f"{event.get('name') or ''} {event.get('description') or ''}"


def domain_match(event: dict[str, Any], signature: dict[str, Any]) -> bool:
    """Whether the event sits in the domain the signature names.

    The domain is the broad gate: "this is a natural event", "this is a
    policy event". On its own it cannot tell the bank's natural events
    apart — they all share one domain — so it never makes a hit by
    itself; it decides what may be *suspected*.
    """
    wanted_type = str(signature.get("type") or "").strip()
    wanted_topic = str(signature.get("topic") or "").strip()
    if not wanted_type and not wanted_topic:
        return True
    if wanted_type and str(event.get("type") or "") == wanted_type:
        return True
    return bool(wanted_topic and str(event.get("topic") or "") == wanted_topic)


def literal_hit(event: dict[str, Any], signature: dict[str, Any]) -> bool:
    """Whether the event names the thing.

    All three have to hold: the severity clears the floor, the event is in
    the signature's domain, and its text carries one of the signature's
    words.

    The words are what tell the bank's events apart. The domain alone
    cannot: 寒潮, 暴雨 and 空气质量恶化 all live in the same natural
    domain, so a rule that let the domain decide would answer every
    natural question with the same number — and 短时强降雨预警 would count
    as a cold wave.
    """
    floor = float(signature.get("min_severity") or 0.0)
    if _severity(event) < floor:
        return False
    if not domain_match(event, signature):
        return False
    text = _text(event)
    return any(str(word) and str(word) in text for word in (signature.get("keywords") or []))


def _is_city_day_event(event: dict[str, Any]) -> bool:
    """Whether the event is one of the city's own day-level events.

    The simulator nests a day's events inside one ``scope: "day"`` record,
    and each of those events is a city-wide event in its own right — the
    scope of the *record* is what says "this is a day", not the scope of
    the event inside it. Reading the event's scope as if it were the
    record's would throw every real event away.

    What genuinely is not a city-level event happening is a tick-level
    wobble (``scope: "tick"``) and an intraday rule (``topic:
    "intraday"``) — a moment inside a day, not the day.
    """
    scope = str(event.get("scope") or "").strip().lower()
    if scope in {"tick", "agent", "intraday"}:
        return False
    return str(event.get("topic") or "").strip().lower() != "intraday"


def _brief(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": str(event.get("name") or ""),
        "type": str(event.get("type") or ""),
        "topic": str(event.get("topic") or ""),
        "severity": _severity(event),
        "day": _day(event),
        "description": str(event.get("description") or "")[:200],
    }


def match_stream(
    events: list[dict[str, Any]],
    signature: dict[str, Any],
    *,
    judge: Judge | None = None,
) -> dict[str, Any]:
    """Match one signature against a city's event stream.

    ``judge`` receives the suspect candidates and the signature and returns
    one boolean per candidate. Without it, nothing is ever suspected — the
    module never guesses on its own.

    Only the city's own day-level events count: a tick-scoped wobble is not
    a city-level event happening.
    """
    result: dict[str, Any] = {
        "hit": False,
        "matches": [],
        "suspects": [],
        "first_day": None,
        "scanned": len(events),
    }
    if not signature or not signature.get("keywords"):
        return result

    floor = float(signature.get("min_severity") or 0.0)
    candidates: list[dict[str, Any]] = []
    for event in events:
        if not _is_city_day_event(event):
            continue
        if literal_hit(event, signature):
            result["matches"].append(_brief(event))
        elif _severity(event) >= floor and domain_match(event, signature):
            candidates.append(event)

    if judge and candidates:
        picked = candidates[:MAX_JUDGE_CANDIDATES]
        try:
            verdicts = list(judge([_brief(item) for item in picked], dict(signature)))
        except Exception:  # a failed judgement is not a hit and not a crash
            verdicts = []
        for index, item in enumerate(picked):
            if index < len(verdicts) and bool(verdicts[index]):
                result["suspects"].append(_brief(item))

    if result["matches"]:
        result["hit"] = True
        result["first_day"] = min(int(item.get("day") or 0) for item in result["matches"])
    return result


__all__ = [
    "MAX_JUDGE_CANDIDATES",
    "Judge",
    "domain_match",
    "literal_hit",
    "match_stream",
    "read_timeline",
]
```

- [x] **Step 4: Run the test to verify it passes**

Run: `pytest tests/test_forecast.py -v`
Expected: PASS — 33 tests

- [x] **Step 5: Commit**

```bash
git add gaworld/forecast/signature.py tests/test_forecast.py
git commit -m "the forecast watches the city's own event stream for the event's signature"
```

---

### Task 4: Let a life event be city-wide

**Files:**
- Modify: `gaworld/events/life.py:975` (`normalize_life_event`)
- Modify: `tests/test_forecast.py`

The forecast injects its shock through the life-event channel, because the `policy_events` channel is inert in fast-forward (the tick megaloop is skipped). But `normalize_life_event` hard-codes `"scope": "agent"`, so a city-wide shock would be filed as something personal to each resident. Two lines of change make the scope explicit.

- [x] **Step 1: Write the failing test**

Append to `tests/test_forecast.py`:

```python
from gaworld.events import life as life_events


class LifeEventScopeTests(unittest.TestCase):
    def test_scope_defaults_to_agent(self):
        event = life_events.normalize_life_event({"title": "个人事件", "description": "只有我"})
        self.assertEqual(event["scope"], "agent")

    def test_city_scope_is_accepted(self):
        event = life_events.normalize_life_event(
            {"title": "全城事件", "description": "所有人", "scope": "city"}
        )
        self.assertEqual(event["scope"], "city")

    def test_unknown_scope_falls_back_to_agent(self):
        event = life_events.normalize_life_event(
            {"title": "怪事件", "description": "x", "scope": "planet"}
        )
        self.assertEqual(event["scope"], "agent")

    def test_empty_agent_ids_reach_every_resident(self):
        event = life_events.normalize_life_event(
            {"title": "全城事件", "description": "所有人", "scope": "city", "agent_ids": []}
        )
        self.assertEqual(event["agent_ids"], [])
```

- [x] **Step 2: Run the test to verify it fails**

Run: `pytest tests/test_forecast.py::LifeEventScopeTests -v`
Expected: FAIL — `AssertionError: 'agent' != 'city'`

- [x] **Step 3: Write the implementation**

In `gaworld/events/life.py`, inside `normalize_life_event`, replace:

```python
        "scope": "agent",
```

with:

```python
        # "city" marks a shock every resident sees; the default stays "agent"
        # so every existing caller keeps filing personal events as personal.
        "scope": (
            str(payload.get("scope") or "").strip().lower()
            if str(payload.get("scope") or "").strip().lower() in ("agent", "city")
            else "agent"
        ),
```

- [x] **Step 4: Run the test to verify it passes**

Run: `pytest tests/test_forecast.py -v`
Expected: PASS — 37 tests

Then confirm nothing else broke:

Run: `pytest tests/test_life_events.py tests/test_events.py -q` (skip any file that does not exist — list them first with `ls tests | grep -i event`)
Expected: PASS

- [x] **Step 5: Commit**

```bash
git add gaworld/events/life.py tests/test_forecast.py
git commit -m "a life event can be filed as city-wide, not only as personal"
```

---

### Task 5: Running the paired worlds

**Files:**
- Create: `gaworld/forecast/simulation.py`
- Modify: `tests/test_forecast.py`

Two facts shape this task:

- The `policy_events` channel is **inert** under fast-forward (the tick megaloop is skipped at `generative_city_sim.py:3178`), so the shock is injected through the **life-event** queue instead, which is drained on every fast-forward step (`gaworld/events/plugin.py:257`).
- The simulator writes **one timeline line per step**, with the step's events nested inside it (`{"scope": "day", "day": N, "events": [...]}`), so the reader must flatten it.

- [x] **Step 1: Write the failing test**

Append to `tests/test_forecast.py`:

```python
import os

from gaworld.forecast import simulation as fsim


class SimulationTests(unittest.TestCase):
    def _scenario(self):
        from gaworld.forecast import scenario as fcs

        return fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1w", "residents": 6},
            cities=[{"slug": "wuzhen", "name": "乌镇"}],
        )

    def test_world_ids_pair_a_quiet_and_a_shocked_world(self):
        self.assertEqual(fsim.world_ids(1), ("s1-baseline", "s1-shock"))

    def test_spec_runs_both_worlds_for_the_same_span(self):
        scenario = self._scenario()
        spec = fsim.build_spec(scenario, seed_index=1, seed=7, agent_ids=[1, 2])
        self.assertEqual(len(spec.worlds), 2)
        self.assertEqual(spec.baseline_id, "s1-baseline")
        self.assertEqual(spec.sim_days, scenario.total_days)
        self.assertEqual(spec.agent_ids, [1, 2])
        # The event is not a policy event: it is injected through the
        # life-event channel, because policy events never fire under
        # fast-forward.
        self.assertEqual(spec.world("s1-shock").events, [])

    def test_spec_leaves_the_step_unit_to_the_forecast(self):
        scenario = self._scenario()
        spec = fsim.build_spec(scenario, seed_index=1, seed=7, agent_ids=[1])
        self.assertEqual(spec.execution_mode, "")

    def test_overrides_carry_the_chosen_step_unit(self):
        scenario = self._scenario()
        manifest = {"worlds": {"s1-baseline": {"overrides": {}}, "s1-shock": {"overrides": {}}}}
        fsim.patch_overrides(manifest, scenario)
        for entry in manifest["worlds"].values():
            self.assertTrue(entry["overrides"]["long_run"]["enabled"])
            self.assertEqual(entry["overrides"]["long_run"]["unit"], scenario.unit)
            self.assertEqual(entry["overrides"]["sim_days"], scenario.total_days)

    def test_injection_is_city_wide_and_scheduled(self):
        scenario = self._scenario()
        with tempfile.TemporaryDirectory() as tmp:
            world_dir = os.path.join(tmp, "s1-shock")
            fsim.inject_shock(tmp, world_dir, scenario)
            path = os.path.join(world_dir, "life_events", "events.json")
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            events = payload["events"] if isinstance(payload, dict) else payload
            self.assertEqual(len(events), 1)
            event = events[0]
            self.assertEqual(event["scope"], "city")
            self.assertEqual(event["agent_ids"], [])
            self.assertEqual(event["day"], scenario.event_day)
            self.assertEqual(event["schedule_mode"], "scheduled")
            self.assertIn(scenario.event.name, event["title"])

    def test_injection_carries_no_hard_coded_state_effects(self):
        """The delta must come from the model's appraisal, not from us."""
        scenario = self._scenario()
        with tempfile.TemporaryDirectory() as tmp:
            world_dir = os.path.join(tmp, "s1-shock")
            fsim.inject_shock(tmp, world_dir, scenario)
            path = os.path.join(world_dir, "life_events", "events.json")
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            events = payload["events"] if isinstance(payload, dict) else payload
            self.assertEqual(events[0]["state_effects"], {})

    def test_read_world_only_counts_the_detection_window(self):
        scenario = self._scenario()
        with tempfile.TemporaryDirectory() as tmp:
            world_dir = os.path.join(tmp, "s1-baseline")
            os.makedirs(os.path.join(world_dir, "environment"))
            lines = [
                {"scope": "day", "day": 1, "events": [{"name": "晴朗", "type": "natural", "topic": "weather", "severity": 0.1}]},
                {"scope": "day", "day": 3, "events": [{"name": "寒潮来袭", "type": "natural", "topic": "extreme", "severity": 0.7}]},
                {"scope": "day", "day": 12, "events": [{"name": "第二轮寒潮", "type": "natural", "topic": "extreme", "severity": 0.8}]},
            ]
            Path(world_dir, "environment", "timeline.jsonl").write_text(
                "\n".join(json.dumps(item, ensure_ascii=False) for item in lines), encoding="utf-8"
            )
            result = fsim.WorldResult(
                world_id="s1-baseline", seed=7, role="baseline", directory=world_dir
            )
            result.timeline = os.path.join(world_dir, "environment", "timeline.jsonl")
            fsim.read_world(tmp, result, scenario)
            # The third line is after the target day, so it cannot be the answer.
            self.assertTrue(result.matched["hit"])
            self.assertEqual(result.matched["first_day"], 3)
            self.assertEqual(len(result.matched["matches"]), 1)
```

- [x] **Step 2: Run the test to verify it fails**

Run: `pytest tests/test_forecast.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.forecast.simulation'`

- [x] **Step 3: Write the implementation**

Create `gaworld/forecast/simulation.py`:

```python
"""Running the simulation track: paired worlds, one quiet and one shocked.

The two worlds of a seed share everything — the same residents, the same
random seed, the same horizon, the same model — and differ only in whether
the event was injected. The quiet world is the one that answers "will this
happen by itself"; the shocked world answers "what would it do".

The shock travels through the **life-event** channel, not through
``policy_events``: under fast-forward the tick megaloop is skipped, so the
policy-event channel never fires, while the life-event queue is drained on
every step.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from gaworld.parallel.runner import ExperimentRunner, prepare_experiment, write_manifest
from gaworld.parallel.spec import ExperimentSpec, WorldSpec

#: Where a forecast's artifacts live, relative to the repo root.
FORECAST_ROOT = "output/forecast"

BASELINE = "baseline"
SHOCK = "shock"


@dataclass
class WorldResult:
    """One world of one seed, and what came out of it."""

    world_id: str
    seed: int
    role: str
    directory: str
    status: str = "pending"
    error: str = ""
    timeline: str = ""
    state_csv: str = ""
    responses_dir: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)
    matched: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status == "done"

    def to_dict(self) -> dict[str, Any]:
        return {
            "world_id": self.world_id,
            "seed": self.seed,
            "role": self.role,
            "directory": self.directory,
            "status": self.status,
            "error": self.error,
            "timeline": self.timeline,
            "state_csv": self.state_csv,
            "responses_dir": self.responses_dir,
            "events": list(self.events),
            "matched": dict(self.matched),
        }


def world_ids(seed_index: int) -> tuple[str, str]:
    """The two world ids of one seed."""
    return (f"s{seed_index}-baseline", f"s{seed_index}-shock")


def build_spec(
    scenario: Any,
    *,
    seed_index: int,
    seed: int,
    agent_ids: list[int],
) -> ExperimentSpec:
    """The experiment of one seed: a quiet world and a shocked one."""
    baseline_id, shock_id = world_ids(seed_index)
    return ExperimentSpec(
        name=f"未来预测 · {scenario.city_name} · {scenario.event.name}",
        note=f"第 {seed_index} 组种子 · {scenario.horizon_label}",
        worlds=[
            WorldSpec(id=baseline_id, label=f"第 {seed_index} 组 · 不注入", role=BASELINE, events=[]),
            WorldSpec(
                id=shock_id,
                label=f"第 {seed_index} 组 · 注入「{scenario.event.name}」",
                role="treatment",
                events=[],
            ),
        ],
        baseline_id=baseline_id,
        sim_days=int(scenario.total_days),
        agent_ids=list(agent_ids),
        seed=int(seed),
        llm_provider=scenario.provider or None,
        fast=False,
        # Left empty on purpose: ``world_overrides`` decides the step unit from
        # the execution mode alone — it forces unit="day" for "daily_brief" and
        # disables fast-forward for "tick". The forecast needs the unit the
        # scenario chose, so it writes it onto the manifest itself.
        execution_mode="",
        max_parallel=2,
    )


def patch_overrides(manifest: dict[str, Any], scenario: Any) -> None:
    """Write the chosen step unit and horizon onto every world."""
    for entry in manifest["worlds"].values():
        overrides = entry["overrides"]
        overrides["long_run"] = {
            "enabled": True,
            "unit": scenario.unit,
            "brief_llm": True,
        }
        overrides["simulate_realtime"] = False
        overrides["sim_days"] = int(scenario.total_days)
        if scenario.agent_ids:
            overrides["agent_ids"] = list(scenario.agent_ids)


def inject_shock(repo_root: str, world_dir: str, scenario: Any) -> str:
    """Put the event into the shocked world as a city-wide life event.

    An empty ``agent_ids`` reaches every resident and ``scope="city"`` says
    the event is not personal. The event carries no ``state_effects``: the
    difference between the two worlds must come from the model's own
    appraisal of the event, not from a delta this module invented.
    """
    from gaworld.events.life import add_life_event

    absolute = os.path.join(repo_root, world_dir, "life_events")
    payload = {
        "title": scenario.event.name,
        "description": scenario.event.shock_text,
        "severity": float(scenario.event.severity),
        "scope": "city",
        "agent_ids": [],
        "day": int(scenario.event_day),
        "time": "23:59",
        "schedule_mode": "scheduled",
        "created_by": "forecast",
    }
    event = add_life_event(payload, {"life_events": {"event_dir": absolute}})
    return str(event.get("id") or "")


def _state_by_id(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(item.get("id")): item
        for item in (manifest.get("world_timings") or [])
        if isinstance(item, dict)
    }


def run_seed(
    scenario: Any,
    *,
    seed_index: int,
    seed: int,
    agent_ids: list[int],
    repo_root: str,
    run_dir: str,
    progress: Any = None,
) -> tuple[WorldResult, WorldResult]:
    """Run one seed's two worlds and return both results.

    The runner's ``reset`` is skipped: the reset clears the world's own
    life-event directory, which is where the shock has just been written, and
    a freshly created world directory has nothing to clear anyway.
    """
    from gaworld.settings import CONFIG

    spec = build_spec(scenario, seed_index=seed_index, seed=seed, agent_ids=agent_ids)
    manifest = prepare_experiment(
        spec,
        repo_root,
        output_root=run_dir,
        experiment_id=f"s{seed_index}",
        base_config=CONFIG,
        group=scenario.city,
    )
    patch_overrides(manifest, scenario)
    write_manifest(repo_root, manifest)

    baseline_id, shock_id = world_ids(seed_index)
    inject_shock(repo_root, manifest["worlds"][shock_id]["dir"], scenario)

    runner = ExperimentRunner(manifest, repo_root, max_parallel=2, reset=False)
    runner.run(on_progress=progress)

    states = _state_by_id(manifest)
    results = []
    for world_id, role in ((baseline_id, BASELINE), (shock_id, SHOCK)):
        entry = manifest["worlds"][world_id]
        state = states.get(world_id) or {}
        results.append(
            WorldResult(
                world_id=world_id,
                seed=int(seed),
                role=role,
                directory=entry["dir"],
                status=str(state.get("status") or "unknown"),
                error=str(state.get("error") or ""),
                timeline=os.path.join(entry["dir"], "environment", "timeline.jsonl"),
                state_csv=entry["state_csv"],
                # The impact plugin owns its own namespace under the world
                # (``output_root`` is the world directory), so its appraisal
                # records land in ``<world>/event_impact/``.
                responses_dir=os.path.join(entry["dir"], "event_impact"),
            )
        )
    return results[0], results[1]


def read_world(repo_root: str, result: WorldResult, scenario: Any, *, judge: Any = None) -> WorldResult:
    """Read a world's own events and match the event's signature.

    Only the events up to the target day count: something that happens after
    the forecast's horizon is not the forecast's answer.
    """
    from gaworld.forecast.signature import match_stream, read_timeline

    timeline = os.path.join(repo_root, result.timeline)
    events = read_timeline(timeline)
    window = [item for item in events if int(item.get("day") or 0) <= scenario.event_day]
    result.events = window
    result.matched = match_stream(window, scenario.event.signature, judge=judge)
    return result


def read_appraisals(repo_root: str, result: WorldResult) -> list[dict[str, Any]]:
    """Every resident's appraisal of the events they received."""
    import csv

    directory = os.path.join(repo_root, result.responses_dir)
    if not os.path.isdir(directory):
        return []
    rows: list[dict[str, Any]] = []
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".csv"):
            continue
        try:
            with open(os.path.join(directory, name), newline="", encoding="utf-8") as handle:
                rows.extend(dict(row) for row in csv.DictReader(handle))
        except OSError:
            continue
    return rows


__all__ = [
    "BASELINE",
    "FORECAST_ROOT",
    "SHOCK",
    "WorldResult",
    "build_spec",
    "inject_shock",
    "patch_overrides",
    "read_appraisals",
    "read_world",
    "run_seed",
    "world_ids",
]
```

- [x] **Step 4: Run the test to verify it passes**

Run: `pytest tests/test_forecast.py -v`
Expected: PASS — 45 tests

- [x] **Step 5: Commit**

```bash
git add gaworld/forecast/simulation.py tests/test_forecast.py
git commit -m "the forecast runs a quiet world and a shocked one side by side"
```

---

### Task 6: The paired effect between the two worlds

**Files:**
- Create: `gaworld/forecast/effects.py`
- Modify: `tests/test_forecast.py`

- [x] **Step 1: Write the failing test**

Create `tests/test_forecast_effects.py` (the sketch below is the shipped file; it also covers the pre-event gap, the DiD, the balance flag and the pooling over the seeds — all added after the real run):

```python
"""The paired effect between the quiet world and the shocked one."""

import csv
import os
import tempfile
import unittest
from pathlib import Path

from gaworld.forecast import effects as ffx


def _state_csv(path, rows):
    """Write a long-format agent_state_history.csv."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["agent_id", "step", "metric", "value"])
        for agent, step, metric, value in rows:
            writer.writerow([agent, step, metric, value])


class EffectsTests(unittest.TestCase):
    def _pair(self, tmp, shock_levels=(0.45, 0.50, 0.55)):
        """Two worlds with the same residents.

        The shocked world rises after the event step; the three residents do
        not rise by the same amount, because a cohort with no spread gives
        the bootstrap nothing to resample.
        """
        baseline = os.path.join(tmp, "baseline.csv")
        shock = os.path.join(tmp, "shock.csv")
        base_rows = []
        shock_rows = []
        for agent, level in zip(("1", "2", "3"), shock_levels, strict=True):
            for step in range(4):
                base_rows.append((agent, step, "stress", 0.20))
                shock_rows.append((agent, step, "stress", 0.20 if step < 2 else level))
        _state_csv(baseline, base_rows)
        _state_csv(shock, shock_rows)
        return baseline, shock

    def test_effect_is_measured_after_the_event_step(self):
        with tempfile.TemporaryDirectory() as tmp:
            baseline, shock = self._pair(tmp)
            rows = ffx.paired_effects(baseline, shock, event_step=1)
            row = next(item for item in rows if item["metric"] == "stress")
            self.assertEqual(row["n"], 3)
            self.assertAlmostEqual(row["mean"], 0.30, places=6)
            self.assertLess(row["ci_low"], row["mean"])
            self.assertGreater(row["ci_high"], row["mean"])
            self.assertEqual(len(row["per_agent"]), 3)

    def test_a_uniform_cohort_reports_a_zero_width_interval(self):
        # Every resident moved by the same amount: the bootstrap has no
        # spread to resample and the interval comes back zero-width. That is
        # the honest reading — the report says so instead of widening it.
        with tempfile.TemporaryDirectory() as tmp:
            baseline, shock = self._pair(tmp, shock_levels=(0.50, 0.50, 0.50))
            rows = ffx.paired_effects(baseline, shock, event_step=1)
            row = next(item for item in rows if item["metric"] == "stress")
            self.assertAlmostEqual(row["mean"], 0.30, places=6)
            self.assertEqual(row["ci_low"], row["ci_high"])
            self.assertGreater(row["p"], 0.05)

    def test_an_event_after_the_last_step_yields_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            baseline, shock = self._pair(tmp)
            rows = ffx.paired_effects(baseline, shock, event_step=9)
            self.assertEqual(rows, [])

    def test_a_metric_only_one_world_reports_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            baseline, shock = self._pair(tmp)
            _state_csv(shock, [("1", 0, "emotion", 0.5)])
            rows = ffx.paired_effects(baseline, shock, event_step=0)
            self.assertNotIn("emotion", {item["metric"] for item in rows})

    def test_missing_files_yield_no_effects(self):
        self.assertEqual(ffx.paired_effects("/no/baseline.csv", "/no/shock.csv", event_step=0), [])

    def test_two_worlds_that_start_alike_are_balanced(self):
        with tempfile.TemporaryDirectory() as tmp:
            baseline, shock = self._pair(tmp)
            rows = ffx.paired_effects(baseline, shock, event_step=1)
            row = next(item for item in rows if item["metric"] == "stress")
            self.assertAlmostEqual(row["pre_gap"], 0.0, places=6)
            self.assertAlmostEqual(row["did"], row["mean"], places=6)
            self.assertTrue(row["balanced"])

    def test_a_gap_before_the_event_is_reported_and_the_did_cancels_it(self):
        """The model writes the city's own days, and it does not write them
        the same way twice — so the two worlds can already differ before the
        event. That gap is reported, and the DiD removes it."""
        with tempfile.TemporaryDirectory() as tmp:
            baseline = os.path.join(tmp, "baseline.csv")
            shock = os.path.join(tmp, "shock.csv")
            base_rows = []
            shock_rows = []
            for agent, level in zip(("1", "2", "3"), (0.05, 0.10, 0.15), strict=True):
                for step in range(4):
                    base_rows.append((agent, step, "stress", 0.20))
                    # The two worlds already differ by 0.15 before the event.
                    shock_rows.append((agent, step, "stress", 0.35 if step < 2 else 0.35 + level))
            _state_csv(baseline, base_rows)
            _state_csv(shock, shock_rows)
            rows = ffx.paired_effects(baseline, shock, event_step=1)
            row = next(item for item in rows if item["metric"] == "stress")
            self.assertAlmostEqual(row["pre_gap"], 0.15, places=6)
            self.assertAlmostEqual(row["mean"], 0.25, places=6)
            self.assertAlmostEqual(row["did"], 0.10, places=6)
            self.assertFalse(row["balanced"])

    def test_a_significant_effect_on_unbalanced_worlds_is_flagged(self):
        """The same ladder the counterfactual module climbs: a significant
        effect on worlds that started apart is flagged, not called."""
        with tempfile.TemporaryDirectory() as tmp:
            baseline = os.path.join(tmp, "baseline.csv")
            shock = os.path.join(tmp, "shock.csv")
            base_rows = []
            shock_rows = []
            for agent in range(1, 13):
                for step in range(4):
                    base_rows.append((str(agent), step, "stress", 0.20))
                    shock_rows.append((str(agent), step, "stress", 0.35 if step < 2 else 0.55))
            _state_csv(baseline, base_rows)
            _state_csv(shock, shock_rows)
            rows = ffx.paired_effects(baseline, shock, event_step=1)
            row = next(item for item in rows if item["metric"] == "stress")
            self.assertEqual(row["n"], 12)
            self.assertFalse(row["balanced"])
            self.assertEqual(row["verdict"], "unbalanced")

    def test_pooling_is_over_the_seeds_not_the_residents(self):
        """A seed is one draw of the whole simulation, so the unit of
        replication is the seed — the pooled interval is a t-interval over
        the seeds."""
        rows = [
            {"metric": "stress", "seed": "s1", "n": 6, "mean": 0.30, "pre_gap": 0.0, "did": 0.30, "balanced": True},
            {"metric": "stress", "seed": "s2", "n": 6, "mean": 0.32, "pre_gap": 0.0, "did": 0.32, "balanced": True},
            {"metric": "stress", "seed": "s3", "n": 6, "mean": 0.34, "pre_gap": 0.0, "did": 0.34, "balanced": True},
        ]
        pooled = ffx.pool_effects(rows)
        self.assertEqual(len(pooled), 1)
        row = pooled[0]
        self.assertEqual(row["seeds"], 3)
        self.assertAlmostEqual(row["mean"], 0.32, places=6)
        self.assertLess(row["ci_low"], row["mean"])
        self.assertGreater(row["ci_high"], row["mean"])
        self.assertEqual(row["verdict"], "replicated")
        self.assertEqual(len(row["per_seed"]), 3)

    def test_pooling_keeps_one_unbalanced_seed_unbalanced(self):
        rows = [
            {"metric": "stress", "seed": "s1", "n": 6, "mean": 0.10, "pre_gap": 0.0, "did": 0.10, "balanced": True},
            {"metric": "stress", "seed": "s2", "n": 6, "mean": 0.20, "pre_gap": 0.5, "did": -0.3, "balanced": False},
        ]
        row = ffx.pool_effects(rows)[0]
        self.assertFalse(row["balanced"])
        self.assertEqual(row["seeds"], 2)


if __name__ == "__main__":
    unittest.main()
```

- [x] **Step 2: Run the test to verify it fails**

Run: `pytest tests/test_forecast.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.forecast.effects'`

- [x] **Step 3: Write the implementation**

Create `gaworld/forecast/effects.py`:

```python
"""The paired difference between the shocked world and the quiet one.

The observation window starts **after** the step the event landed on: in
fast-forward the state row for a step is written before that step's life
events are applied, so the event's effect first shows up one step later.

The statistics are the ones the parallel-worlds module already ships —
bootstrap CI over residents, an exact sign-flip p and a BH q — so a
forecast's numbers mean the same thing as a counterfactual's.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from gaworld.parallel.analysis import read_state_series
from gaworld.parallel.causal import bh_qvalues, bootstrap_ci, sign_flip_p

#: The nine core states.
CORE_METRICS = (
    "emotion",
    "stress",
    "econ_security",
    "city_identity",
    "policy_sensitivity",
    "platform_dependence",
    "risk_preference",
    "voice_propensity",
    "mobility_intent",
)

#: The six physiological needs.
NEED_METRICS = (
    "energy",
    "hunger",
    "fatigue_debt",
    "self_control",
    "social_need",
    "time_pressure",
)

#: The fixed seed of the resampling, so a re-read of the same artifacts
#: gives the same interval.
RNG_SEED = 20261120


def _row_means(values: np.ndarray) -> np.ndarray:
    """Per-row mean, with all-NaN rows left as NaN instead of a warning."""
    if values.size == 0:
        return np.full(values.shape[0], np.nan)
    with np.errstate(invalid="ignore"):
        means = np.nanmean(values, axis=1)
    empty = np.all(np.isnan(values), axis=1)
    means[empty] = np.nan
    return means


def paired_effects(
    baseline_csv: str,
    shock_csv: str,
    *,
    event_step: int,
    metrics: tuple[str, ...] | None = None,
) -> list[dict[str, Any]]:
    """The per-resident difference between two worlds, metric by metric."""
    base = read_state_series(baseline_csv, panel=True)
    shock = read_state_series(shock_csv, panel=True)
    base_panel = base.get("panel") or {}
    shock_panel = shock.get("panel") or {}
    base_values = base_panel.get("values") or {}
    shock_values = shock_panel.get("values") or {}
    base_agents = list(base_panel.get("agents") or [])
    shock_agents = list(shock_panel.get("agents") or [])

    rows: list[dict[str, Any]] = []
    for metric in metrics or (CORE_METRICS + NEED_METRICS):
        base_grid = base_values.get(metric)
        shock_grid = shock_values.get(metric)
        if base_grid is None or shock_grid is None:
            continue
        common = [agent for agent in base_agents if agent in set(shock_agents)]
        if not common:
            continue
        base_index = {agent: position for position, agent in enumerate(base_agents)}
        shock_index = {agent: position for position, agent in enumerate(shock_agents)}
        base_rows = base_grid[np.array([base_index[agent] for agent in common], dtype=int)]
        shock_rows = shock_grid[np.array([shock_index[agent] for agent in common], dtype=int)]

        start = int(event_step) + 1
        steps = min(base_rows.shape[1], shock_rows.shape[1])
        if start >= steps:
            continue
        post = _row_means(shock_rows[:, start:steps]) - _row_means(base_rows[:, start:steps])
        # The gap the two worlds already had before the event. The row for
        # the event's own step is still written before that step's life
        # events are applied, so it belongs to the before-window.
        pre_stop = min(int(event_step) + 1, steps)
        pre = _row_means(shock_rows[:, :pre_stop] - base_rows[:, :pre_stop])

        valid = ~np.isnan(post)
        if not valid.any():
            continue
        values = post[valid]
        both = valid & ~np.isnan(pre)
        did_values = (post[both] - pre[both]) if both.any() else np.array([])
        rng = np.random.default_rng(RNG_SEED)
        low, high, stderr = bootstrap_ci(values, rng)
        p = sign_flip_p(values, np.random.default_rng(RNG_SEED + 1))
        mean = float(np.mean(values))
        pre_gap = float(np.mean(pre[~np.isnan(pre)])) if (~np.isnan(pre)).any() else None
        row = {
            "metric": metric,
            "n": int(values.size),
            "mean": mean,
            "median": float(np.median(values)),
            "ci_low": float(low),
            "ci_high": float(high),
            "stderr": float(stderr),
            "p": float(p),
            "pre_gap": pre_gap,
            "did": float(np.mean(did_values)) if did_values.size else None,
            "balanced": (
                None if pre_gap is None else bool(abs(pre_gap) <= max(BALANCE_TOLERANCE, 0.25 * abs(mean)))
            ),
            "per_agent": {
                agent: float(value) for agent, value in zip(common, post, strict=True) if not np.isnan(value)
            },
        }
        rows.append(row)

    for row, q in zip(rows, bh_qvalues([item["p"] for item in rows]), strict=True):
        row["q"] = float(q)
    for row in rows:
        row["verdict"] = _effect_verdict(row)
    return rows


def pool_effects(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per metric, pooled over the seeds.

    A seed is one draw of the whole simulation, so the unit of replication
    is the seed-level effect and not the resident: the interval is a
    t-interval over the seeds, the same pooling the counterfactual module
    does. Pooling the residents across the seeds instead would pretend
    three worlds were three dozen residents.

    The balance flag is carried over conservatively: one unbalanced seed
    makes the pooled row unbalanced.
    """
    by_metric: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_metric.setdefault(str(row.get("metric") or ""), []).append(row)

    def _mean_of(per_seed: list[dict[str, Any]], key: str) -> float | None:
        values = [float(row[key]) for row in per_seed if row.get(key) is not None]
        return float(np.mean(values)) if values else None

    out: list[dict[str, Any]] = []
    for metric, per_seed in by_metric.items():
        means = [float(row["mean"]) for row in per_seed if row.get("mean") is not None]
        if not means:
            continue
        n = len(means)
        mean = float(np.mean(means))
        interval = t_interval(means)
        half = (interval[1] - mean) if interval is not None else None
        sign = 1.0 if mean > 0 else -1.0 if mean < 0 else 0.0
        agree = sum(1 for value in means if value * sign > 0)
        if n < 2:
            verdict = "single"
        elif agree == n and half is not None and abs(mean) > half:
            verdict = "replicated"
        elif agree == n:
            verdict = "consistent"
        else:
            verdict = "mixed"

        out.append(
            {
                "metric": metric,
                "seeds": n,
                "n": int(per_seed[0].get("n") or 0),
                "mean": mean,
                "median": float(np.median(means)),
                "ci_low": (mean - half) if half is not None else None,
                "ci_high": (mean + half) if half is not None else None,
                "p": _mean_of(per_seed, "p"),
                "q": _mean_of(per_seed, "q"),
                "pre_gap": _mean_of(per_seed, "pre_gap"),
                "did": _mean_of(per_seed, "did"),
                "balanced": all(row.get("balanced") is not False for row in per_seed),
                "verdict": verdict,
                "per_seed": [
                    {
                        "seed": row.get("seed"),
                        "mean": row.get("mean"),
                        "ci_low": row.get("ci_low"),
                        "ci_high": row.get("ci_high"),
                        "did": row.get("did"),
                        "pre_gap": row.get("pre_gap"),
                        "balanced": row.get("balanced"),
                    }
                    for row in per_seed
                ],
            }
        )
    return out


# The effects are pooled over the seeds: a seed is one draw of the whole
# simulation, so the seed — not the resident — is the unit of replication.

```

- [x] **Step 4: Run the test to verify it passes**

Run: `pytest tests/test_forecast.py -v`
Expected: PASS — 49 tests

- [x] **Step 5: Commit**

```bash
git add gaworld/forecast/effects.py tests/test_forecast.py
git commit -m "the forecast pairs the two worlds resident by resident"
```

---

### Task 7: The resident track

**Files:**
- Create: `gaworld/forecast/residents.py`
- Modify: `tests/test_forecast.py`

- [x] **Step 1: Write the failing test**

Append to `tests/test_forecast.py`:

```python
from gaworld.forecast import residents as fcr


class ResidentTests(unittest.TestCase):
    def test_parsing_clamps_to_the_vocabulary(self):
        answer = fcr.parse_answer(
            '{"occurs": "yes", "confidence": 0.7, "onset": "within_month", '
            '"form": "本地行业停摆", "severity": 0.6, "who_hit": ["family"], '
            '"duration": "weeks", "response": ["prepare"], "first_sign": "物价", '
            '"one_line": "会有一阵子紧日子"}'
        )
        self.assertEqual(answer["occurs"], "yes")
        self.assertEqual(answer["onset"], "within_month")
        self.assertEqual(answer["who_hit"], ["family"])
        self.assertEqual(answer["duration"], "weeks")
        self.assertEqual(answer["response"], ["prepare"])

    def test_parsing_rejects_an_unknown_occurs(self):
        answer = fcr.parse_answer('{"occurs": "maybe"}')
        self.assertIsNone(answer["occurs"])
        self.assertEqual(answer["confidence"], 0.0)

    def test_parsing_survives_a_broken_answer(self):
        answer = fcr.parse_answer("not json at all")
        self.assertIsNone(answer["occurs"])

    def test_aggregate_counts_partial_as_half(self):
        answers = [
            {"occurs": "yes", "confidence": 0.8},
            {"occurs": "partial", "confidence": 0.4},
            {"occurs": "no", "confidence": 0.9},
            {"occurs": "no", "confidence": 0.1},
        ]
        summary = fcr.aggregate(answers)
        self.assertEqual(summary["n"], 4)
        self.assertAlmostEqual(summary["rate"], 0.375, places=6)
        self.assertEqual(summary["invalid"], 0)

    def test_aggregate_excludes_unanswered_residents(self):
        summary = fcr.aggregate([{"occurs": "yes"}, {"occurs": None}, {}])
        self.assertEqual(summary["n"], 1)
        self.assertEqual(summary["invalid"], 2)
        self.assertAlmostEqual(summary["rate"], 1.0, places=6)

    def test_aggregate_of_nothing_is_not_a_rate(self):
        summary = fcr.aggregate([])
        self.assertIsNone(summary["rate"])
        self.assertEqual(summary["n"], 0)

    def test_rehearsal_never_shows_another_resident(self):
        prompts = []

        def react(prompt):
            prompts.append(prompt)
            return '{"occurs": "yes"}'

        from gaworld.forecast import scenario as fcs

        scenario = fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1w", "residents": 6},
            cities=[{"slug": "wuzhen", "name": "乌镇"}],
        )
        result = fcr.run_rehearsal(
            scenario,
            people=[{"id": 1, "name": "甲", "age": 30, "gender": "女", "hukou": "本地", "job": "店员"}],
            react=react,
        )
        self.assertEqual(result["n"], 1)
        self.assertEqual(len(prompts), 1)
        self.assertNotIn("乙", prompts[0])

    def test_rehearsal_reports_the_profile_depth(self):
        from gaworld.forecast import scenario as fcs

        scenario = fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1w", "residents": 6},
            cities=[{"slug": "wuzhen", "name": "乌镇"}],
        )
        result = fcr.run_rehearsal(
            scenario,
            people=[{"id": 1, "name": "甲", "age": 30, "gender": "女", "hukou": "本地", "job": "店员"}],
            react=lambda prompt: '{"occurs": "no"}',
        )
        self.assertIn(result["profile_depth"], ("basic", "full"))
```

- [x] **Step 2: Run the test to verify it fails**

Run: `pytest tests/test_forecast.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.forecast.residents'`

- [x] **Step 3: Write the implementation**

Create `gaworld/forecast/residents.py`:

```python
"""The resident track: each resident forecasts alone.

Nobody sees anybody else's answer, and nobody sees what the simulation
found. The track exists to say whether the residents' own reading agrees
with the mechanism track — when they disagree, the report says so instead of
averaging them away.

A resident of the running world gets the full dossier (state, money,
relationships, memories); a resident of any other city gets the basic
persona card. The report says which, because a reader should not assume
every answer rests on the same amount of information.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from gaworld.apps.game_reactions import reply_object

#: The controlled vocabulary. Anything else is dropped, not guessed at.
OCCURS = ("yes", "no", "partial")
ONSET = ("already", "within_month", "within_half_year", "never")
WHO_HIT = ("self", "family", "colleague", "neighbour", "employer", "none")
DURATION = ("days", "weeks", "months", "long")
RESPONSE = ("prepare", "hoard", "seek_care", "stay_home", "relocate", "job_hunt", "seek_help", "wait")

#: What the codes read as in a Chinese report. The codes go to the model
#: (one vocabulary for every answer, so they can be counted); the reader
#: gets words. A code with no label is shown as the code itself.
OCCURS_LABELS = {"yes": "会发生", "no": "不会发生", "partial": "部分发生"}
ONSET_LABELS = {
    "already": "已经在发生",
    "within_month": "一个月内",
    "within_half_year": "半年内",
    "never": "不会发生",
}
WHO_HIT_LABELS = {
    "self": "自己",
    "family": "家人",
    "colleague": "同事",
    "neighbour": "邻居",
    "employer": "雇主",
    "none": "没有人",
}
DURATION_LABELS = {"days": "几天", "weeks": "几周", "months": "几个月", "long": "长期"}
RESPONSE_LABELS = {
    "prepare": "提前准备",
    "hoard": "囤货",
    "seek_care": "就医",
    "stay_home": "减少外出",
    "relocate": "搬走",
    "job_hunt": "找工作",
    "seek_help": "求助",
    "wait": "等待",
}

#: Every vocabulary's labels, keyed by the vocabulary's name.
LABELS = {
    "occurs": OCCURS_LABELS,
    "onset": ONSET_LABELS,
    "who_hit": WHO_HIT_LABELS,
    "duration": DURATION_LABELS,
    "response": RESPONSE_LABELS,
}


def label(vocabulary: str, code: str) -> str:
    """The reader's word for a code; the code itself when there is none."""
    return (LABELS.get(vocabulary) or {}).get(str(code or ""), str(code or ""))

#: The answer contract, written into the prompt.
ANSWER_SCHEMA = {
    "occurs": list(OCCURS),
    "confidence": "0-1",
    "onset": list(ONSET),
    "form": "具体形式（短句）",
    "severity": "0-1",
    "who_hit": list(WHO_HIT),
    "duration": list(DURATION),
    "response": list(RESPONSE),
    "first_sign": "最早会出现的征兆（短句）",
    "one_line": "一句话结论",
}


def _choice(value: Any, allowed: tuple[str, ...]) -> str | None:
    text = str(value or "").strip().lower()
    return text if text in allowed else None


def _choices(value: Any, allowed: tuple[str, ...]) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        return []
    out: list[str] = []
    for item in items:
        picked = _choice(item, allowed)
        if picked and picked not in out:
            out.append(picked)
    return out


def _unit(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number != number:  # NaN
        return 0.0
    return max(0.0, min(1.0, number))


def parse_answer(raw: str) -> dict[str, Any]:
    """One resident's answer, clamped onto the fixed vocabulary.

    An unreadable answer is an *invalid* answer, not a neutral one: it is
    left out of the denominator and the denominator is reported.
    """
    answer: dict[str, Any] = {
        "occurs": None,
        "confidence": 0.0,
        "onset": None,
        "form": "",
        "severity": 0.0,
        "who_hit": [],
        "duration": None,
        "response": [],
        "first_sign": "",
        "one_line": "",
    }
    try:
        payload, _ = reply_object(str(raw or ""))
    except Exception:
        payload = {}
    if not isinstance(payload, dict):
        return answer
    answer["occurs"] = _choice(payload.get("occurs"), OCCURS)
    answer["confidence"] = _unit(payload.get("confidence"))
    answer["onset"] = _choice(payload.get("onset"), ONSET)
    answer["form"] = str(payload.get("form") or "").strip()[:60]
    answer["severity"] = _unit(payload.get("severity"))
    answer["who_hit"] = _choices(payload.get("who_hit"), WHO_HIT)
    answer["duration"] = _choice(payload.get("duration"), DURATION)
    answer["response"] = _choices(payload.get("response"), RESPONSE)
    answer["first_sign"] = str(payload.get("first_sign") or "").strip()[:120]
    answer["one_line"] = str(payload.get("one_line") or "").strip()[:200]
    return answer


def aggregate(answers: list[dict[str, Any]]) -> dict[str, Any]:
    """The resident track's own reading.

    A "partial" counts as half, because a resident who expects the event to
    happen only in part has not said no. Confidence is reported separately
    and is *not* folded into the rate — that would count the same evidence
    twice.
    """
    valid = [item for item in answers if item.get("occurs") in OCCURS]
    yes = sum(1 for item in valid if item.get("occurs") == "yes")
    partial = sum(1 for item in valid if item.get("occurs") == "partial")
    rate = (yes + 0.5 * partial) / len(valid) if valid else None
    confidences = [float(item.get("confidence") or 0.0) for item in valid]
    forms: dict[str, int] = {}
    responses: dict[str, int] = {}
    for item in valid:
        form = str(item.get("form") or "").strip()
        if form:
            forms[form] = forms.get(form, 0) + 1
        for response in item.get("response") or []:
            responses[response] = responses.get(response, 0) + 1
    return {
        "n": len(valid),
        "invalid": len(answers) - len(valid),
        "yes": yes,
        "partial": partial,
        "no": len(valid) - yes - partial,
        "rate": rate,
        "mean_confidence": (sum(confidences) / len(confidences)) if confidences else None,
        "forms": dict(sorted(forms.items(), key=lambda item: -item[1])),
        "responses": dict(sorted(responses.items(), key=lambda item: -item[1])),
        # The reader's words for the codes, so nothing has to be shown raw.
        "labels": {name: dict(values) for name, values in LABELS.items()},
    }


def sample_people(city: str, size: int, seed: int) -> list[dict[str, Any]]:
    """A seeded sample of the city's residents."""
    from gaworld.interview.roster import load_population
    from gaworld.research.policy_sim import sample_residents

    return sample_residents(load_population(city), size, seed)


def persona_text(city: str, person: dict[str, Any]) -> tuple[str, str]:
    """``(text, depth)`` for one resident.

    The depth is "full" when the city is the running world — then the
    resident's own dossier (state, money, relationships, memories) is
    readable — and "basic" otherwise, where only the persona card exists.
    """
    from gaworld.apps.games_api import load_persona, persona_block

    agent_id = int(person.get("id") or 0)
    card = load_persona(city, agent_id)
    text = persona_block(card)
    depth = "basic"
    try:
        from gaworld.apps import resident_dossier

        materials = resident_dossier.gather(agent_id)
        dossier = resident_dossier.format(materials)
        if dossier and len(dossier) > len(text):
            text = f"{text}\n\n{dossier}"
            depth = "full"
    except Exception:
        pass
    return text, depth


def build_prompt(text: str, scenario: Any, context: str = "") -> str:
    """The question one resident answers alone."""
    schema = json.dumps(ANSWER_SCHEMA, ensure_ascii=False, indent=2)
    event = scenario.event
    return f"""你是下面这位居民。请只根据你自己的处境，判断一件事未来会不会落到你所在的城市。

【你】
{text}

【城市】
{scenario.city_name}
{context}

【要判断的事】
{event.name}
{event.summary}

【距离现在】
{scenario.horizon_label}

【重要】
这是你一个人的判断。不要假设别人知道这件事，也不要替别人回答。
只输出一个 JSON 对象，不要任何其他文字。字段如下：
{schema}
"""


def run_rehearsal(
    scenario: Any,
    *,
    people: list[dict[str, Any]],
    react: Callable[[str], str],
    context: str = "",
) -> dict[str, Any]:
    """Ask each resident once, then aggregate by code."""
    answers: list[dict[str, Any]] = []
    depth = "basic"
    for person in people:
        try:
            text, person_depth = persona_text(scenario.city, person)
        except Exception:
            text = f"你是{scenario.city_name}的居民{person.get('name') or ''}，{person.get('age') or ''}岁。"
            person_depth = "basic"
        depth = person_depth if person_depth == "full" else depth
        prompt = build_prompt(text, scenario, context)
        try:
            raw = react(prompt)
        except Exception:
            raw = ""
        answer = parse_answer(raw)
        answer["agent_id"] = int(person.get("id") or 0)
        answer["agent_name"] = str(person.get("name") or "")
        answers.append(answer)

    summary = aggregate(answers)
    summary["profile_depth"] = depth
    summary["answers"] = answers
    return summary


__all__ = [
    "ANSWER_SCHEMA",
    "DURATION",
    "OCCURS",
    "ONSET",
    "RESPONSE",
    "WHO_HIT",
    "aggregate",
    "build_prompt",
    "parse_answer",
    "persona_text",
    "run_rehearsal",
    "sample_people",
]
```

- [x] **Step 4: Run the test to verify it passes**

Run: `pytest tests/test_forecast.py -v`
Expected: PASS — 57 tests

- [x] **Step 5: Commit**

```bash
git add gaworld/forecast/residents.py tests/test_forecast.py
git commit -m "each resident forecasts alone, and the answers are clamped onto a vocabulary"
```

---

### Task 8: The verdict

**Files:**
- Create: `gaworld/forecast/verdict.py`
- Modify: `tests/test_forecast.py`

- [x] **Step 1: Write the failing test**

Append to `tests/test_forecast.py`:

```python
from gaworld.forecast import verdict as fcv


class VerdictTests(unittest.TestCase):
    def test_frequency_counts_only_the_quiet_worlds(self):
        # Three quiet worlds (one per seed) and one shocked world. The shocked
        # world always "hits" — the event was injected into it — so counting it
        # would report 2/4 instead of 1/3.
        worlds = [
            {"role": "baseline", "matched": {"hit": True}, "status": "done"},
            {"role": "baseline", "matched": {"hit": False}, "status": "done"},
            {"role": "baseline", "matched": {"hit": False}, "status": "done"},
            {"role": "shock", "matched": {"hit": True}, "status": "done"},
        ]
        mechanism = fcv.mechanism_frequency(worlds, seeds=3)
        self.assertEqual(mechanism["hits"], 1)
        self.assertEqual(mechanism["ok_worlds"], 3)
        self.assertAlmostEqual(mechanism["frequency"], 1 / 3, places=6)

    def test_a_failed_world_does_not_count_as_a_hit(self):
        worlds = [
            {"role": "baseline", "matched": {"hit": True}, "status": "done"},
            {"role": "baseline", "matched": {"hit": False}, "status": "error"},
        ]
        mechanism = fcv.mechanism_frequency(worlds, seeds=2)
        self.assertEqual(mechanism["ok_worlds"], 1)
        self.assertEqual(mechanism["hits"], 1)
        self.assertAlmostEqual(mechanism["frequency"], 1.0, places=6)

    def test_bands(self):
        self.assertEqual(fcv.band(0.9)["key"], "near_certain")
        self.assertEqual(fcv.band(0.6)["key"], "likely")
        self.assertEqual(fcv.band(0.3)["key"], "risk")
        self.assertEqual(fcv.band(0.1)["key"], "unlikely")

    def test_too_few_surviving_worlds_is_insufficient(self):
        band = fcv.band(0.0, ok_worlds=1, seeds=3)
        self.assertEqual(band["key"], "insufficient")

    def test_agreement_is_about_the_same_side_of_one_half(self):
        self.assertEqual(fcv.agreement(0.8, 0.7), "consistent")
        self.assertEqual(fcv.agreement(0.2, 0.7), "divergent")
        self.assertEqual(fcv.agreement(0.2, None), "unknown")

    def test_a_half_lands_on_the_same_side(self):
        self.assertEqual(fcv.agreement(0.5, 0.9), "consistent")
        self.assertEqual(fcv.agreement(0.5, 0.1), "divergent")
```

- [x] **Step 2: Run the test to verify it fails**

Run: `pytest tests/test_forecast.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.forecast.verdict'`

- [x] **Step 3: Write the implementation**

Create `gaworld/forecast/verdict.py`:

```python
"""The verdict, computed by code.

Nothing here asks a model whether an event will happen. The mechanism track
counts how many of the quiet worlds grew the event on their own; the
resident track counts how many residents expected it; the band is a lookup
on the first number.

The number is an *empirical frequency under these seeds, this model and
this setup* — not a calibrated probability, and the report says so.
"""

from __future__ import annotations

from typing import Any

#: ``(lower bound inclusive, key, label)``, highest first.
BANDS: tuple[tuple[float, str, str], ...] = (
    (0.8, "near_certain", "几乎必然发生"),
    (0.5, "likely", "更可能发生"),
    (0.2, "risk", "存在风险"),
    (0.0, "unlikely", "在本次设定下不太可能"),
)

#: Below this many surviving quiet worlds the frequency is not worth a band.
MIN_WORLDS_FOR_A_BAND = 2


def band(frequency: float | None, *, ok_worlds: int = 0, seeds: int = 0) -> dict[str, Any]:
    """The verdict band for a mechanism frequency."""
    if frequency is None:
        return {"key": "insufficient", "label": "证据不足", "frequency": None}
    if seeds and ok_worlds < MIN_WORLDS_FOR_A_BAND:
        return {"key": "insufficient", "label": "证据不足", "frequency": frequency}
    for lower, key, label in BANDS:
        if frequency >= lower:
            return {"key": key, "label": label, "frequency": frequency}
    return {"key": "unlikely", "label": "在本次设定下不太可能", "frequency": frequency}


def mechanism_frequency(worlds: list[dict[str, Any]], *, seeds: int) -> dict[str, Any]:
    """How often the city grew the event by itself.

    Only the **quiet** worlds count: a shocked world has the event injected
    into it, so it always "hits" and says nothing about the city.
    """
    quiet = [world for world in worlds if world.get("role") == "baseline"]
    alive = [world for world in quiet if world.get("status") == "done"]
    hits = [world for world in alive if (world.get("matched") or {}).get("hit")]
    suspects = sum(len((world.get("matched") or {}).get("suspects") or []) for world in alive)
    frequency = (len(hits) / len(alive)) if alive else None
    return {
        "hits": len(hits),
        "ok_worlds": len(alive),
        "quiet_worlds": len(quiet),
        "seeds": int(seeds),
        "frequency": frequency,
        "suspects": suspects,
        "hit_events": [
            {
                "world_id": world.get("world_id"),
                "first_day": (world.get("matched") or {}).get("first_day"),
                "matches": (world.get("matched") or {}).get("matches") or [],
            }
            for world in hits
        ],
    }


def resident_rate(rehearsal: dict[str, Any] | None) -> dict[str, Any]:
    """What the residents expected, as its own number."""
    if not rehearsal:
        return {"rate": None, "n": 0, "invalid": 0}
    return {
        "rate": rehearsal.get("rate"),
        "n": rehearsal.get("n", 0),
        "invalid": rehearsal.get("invalid", 0),
        "mean_confidence": rehearsal.get("mean_confidence"),
        "forms": rehearsal.get("forms") or {},
        "responses": rehearsal.get("responses") or {},
        # The reader's words for the codes, so nothing is shown raw.
        "labels": rehearsal.get("labels") or {},
    }


def agreement(mechanism: float | None, resident: float | None) -> str:
    """Whether the two tracks read the same way.

    Same side of one half = consistent; opposite sides = divergent; a
    missing reading = unknown.
    """
    if mechanism is None or resident is None:
        return "unknown"
    return "consistent" if (mechanism >= 0.5) == (resident >= 0.5) else "divergent"


__all__ = [
    "BANDS",
    "MIN_WORLDS_FOR_A_BAND",
    "agreement",
    "band",
    "mechanism_frequency",
    "resident_rate",
]
```

- [x] **Step 4: Run the test to verify it passes**

Run: `pytest tests/test_forecast.py -v`
Expected: PASS — 63 tests

- [x] **Step 5: Commit**

```bash
git add gaworld/forecast/verdict.py tests/test_forecast.py
git commit -m "the verdict is counted from the simulation, never asked for"
```

---

### Task 9: The Markdown report

**Files:**
- Create: `gaworld/forecast/report.py`
- Modify: `tests/test_forecast.py`

- [x] **Step 1: Write the failing test**

Append to `tests/test_forecast.py`:

```python
from gaworld.forecast import report as fcrp


class ReportTests(unittest.TestCase):
    RUN = {
        "id": "fc_20261120_120000",
        "city_name": "乌镇",
        "event": {"id": "cold_wave", "name": "寒潮", "origin": "endogenous", "honest_note": "天气域"},
        "horizon_label": "三个月后",
        "seeds": 3,
        "residents": 12,
        "mechanism": {"frequency": 0.6666667, "hits": 2, "ok_worlds": 3, "suspects": 1,
                      "hit_events": [{"world_id": "s1-baseline", "first_day": 2,
                                      "matches": [{"name": "寒潮", "type": "natural", "severity": 0.7}]}]},
        "resident": {"rate": 0.5, "n": 12, "invalid": 0, "forms": {"本地行业停摆": 3}, "responses": {"prepare": 5}},
        "agreement": "consistent",
        "verdict": {"key": "likely", "label": "更可能发生"},
        "impact": {"effects": [{"metric": "stress", "mean": 0.12, "ci_low": 0.02, "ci_high": 0.2, "p": 0.03, "q": 0.09, "n": 12}]},
        "cost": {"total": 438},
    }

    def test_report_states_that_it_is_not_a_calibrated_probability(self):
        text = fcrp.export_markdown(self.RUN)
        self.assertIn("经验频率", text)
        self.assertIn("不是", text)

    def test_report_names_the_verdict_and_the_agreement(self):
        text = fcrp.export_markdown(self.RUN)
        self.assertIn("更可能发生", text)
        self.assertIn("两轨一致", text)

    def test_report_lists_the_effects_with_their_intervals(self):
        text = fcrp.export_markdown(self.RUN)
        self.assertIn("stress", text)
        self.assertIn("0.12", text)
```

- [x] **Step 2: Run the test to verify it fails**

Run: `pytest tests/test_forecast.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.forecast.report'`

- [x] **Step 3: Write the implementation**

Create `gaworld/forecast/report.py`:

```python
"""The Markdown export of a finished forecast.

The report leads with what the number is not: an empirical frequency under
these seeds, this model and this setup — not a calibrated probability. A
reader who skips the disclaimer should still find the disclaimer in the
first paragraph.
"""

from __future__ import annotations

from typing import Any

from gaworld.parallel.analysis import metric_label


#: How a pooled effect replicated across the seeds.
_REPLICATION = {
    "replicated": "各组同向，且区间不含 0",
    "consistent": "各组同向",
    "mixed": "各组方向不一",
    "single": "只有一组",
}


def _metric_cell(metric: str) -> str:
    """The metric's display name *and* its key, so either one can be matched.

    The label is what every other surface calls it; the key is what the run
    record and the analysis tables carry, so a reader looking a metric up by
    its key still finds it in the report.
    """
    key = str(metric or "")
    if not key:
        return "—"
    label = metric_label(key)
    return key if label == key else f"{label}（{key}）"


def _pct(value: Any) -> str:
    try:
        return f"{float(value) * 100:.0f}%"
    except (TypeError, ValueError):
        return "—"


def _number(value: Any, digits: int = 3) -> str:
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def export_markdown(run: dict[str, Any]) -> str:
    """The run, as Markdown."""
    event = run.get("event") or {}
    mechanism = run.get("mechanism") or {}
    resident = run.get("resident") or {}
    verdict = run.get("verdict") or {}
    impact = run.get("impact") or {}

    lines = [
        f"# 未来预测 · {run.get('city_name') or run.get('city') or '默认世界'} · {event.get('name') or '—'}",
        "",
        f"- 目标时刻：{run.get('horizon_label') or '—'}",
        f"- 种子组数：{run.get('seeds') or 0}（每组一个不注入、一个注入）",
        f"- 居民样本：{run.get('residents') or 0} 位",
        "",
        "> **这是什么**：在这 "
        f"{run.get('seeds') or 0} "
        "组种子、这套模型、这组设定下的**经验频率**，"
        "**不是**校准过的概率。所有指标只读方向，不作数大小。",
        "",
        "## 结论",
        "",
        f"- 判定：**{verdict.get('label') or '—'}**",
        f"- 机制频率：{_pct(mechanism.get('frequency'))}"
        f"（{mechanism.get('hits') or 0}/{mechanism.get('ok_worlds') or 0} 个不注入的世界自己长出了这个事件）",
        f"- 居民预期：{_pct(resident.get('rate'))}"
        f"（{resident.get('n') or 0} 位有效回答，{resident.get('invalid') or 0} 位无效）",
        f"- 两轨：{ {'consistent': '两轨一致', 'divergent': '两轨分歧', 'unknown': '无法比较'}.get(run.get('agreement') or 'unknown', '无法比较') }",
        "",
    ]

    if event.get("origin") == "exogenous":
        lines += [
            "> **这个事件城市自己长不出来**（外生事件），"
            "上面的机制频率必然是 0；页面只回答「如果发生，会怎样」。",
            "",
        ]

    lines += [
        "## 机制轨：城市自己长出来的事件",
        "",
    ]
    hit_events = mechanism.get("hit_events") or []
    if hit_events:
        for item in hit_events:
            for match in item.get("matches") or []:
                lines.append(
                    f"- 种子 {item.get('world_id')}：第 {item.get('first_day')} 天出现"
                    f"「{match.get('name')}」（{match.get('type')}，严重度 {_number(match.get('severity'), 2)}）"
                )
    else:
        lines.append("- 没有一个不注入的世界自己长出了这个事件。")
    if mechanism.get("suspects"):
        lines.append(f"- 另有 {mechanism['suspects']} 条疑似（描述相近但没有字面命中），不计入命中数。")
    lines.append("")

    lines += ["## 冲击轨：注入之后", ""]
    effects = impact.get("effects") or []
    if effects:
        lines += [
            "| 指标 | 平均变化 | 95% 区间 | 事件前差 | DiD | 组数 | 复现 |",
            "|---|---|---|---|---|---|---|",
        ]
        for row in effects:
            interval = f"[{_number(row.get('ci_low'))}, {_number(row.get('ci_high'))}]"
            if row.get("ci_low") is not None and row.get("ci_low") == row.get("ci_high"):
                interval += "（区间退化：所有居民变化相同）"
            lines.append(
                f"| {_metric_cell(row.get('metric') or '')} "
                f"| {_number(row.get('mean'))} "
                f"| {interval} "
                f"| {_number(row.get('pre_gap'), 4)} | {_number(row.get('did'), 4)} "
                f"| {row.get('seeds') or 1} "
                f"| {_REPLICATION.get(str(row.get('verdict') or ''), '—')} |"
            )
        lines += [
            "",
            "每一组种子是一个完整仿真，**种子才是重复单位**，所以区间是各组之间的 t 区间，"
            "不是把居民当重复单位算出来的。",
        ]
        if any(row.get("balanced") is False for row in effects):
            lines += [
                "",
                "> **两个世界在事件之前就已经不一样**（城市自己写的那几天，模型每次写得不同），"
                "所以「平均变化」里混着这层差距；**DiD** 才是更该看的那一列。",
            ]
    else:
        lines.append("- 没有可比较的状态读数（世界可能没有跑完）。")
    lines.append("")

    lines += ["## 居民轨：他们自己怎么说", ""]
    forms = resident.get("forms") or {}
    if forms:
        lines.append("具体形式：" + "、".join(f"{name}（{count}）" for name, count in forms.items()))
        lines.append("")
    responses = resident.get("responses") or {}
    if responses:
        words = (resident.get("labels") or {}).get("response") or {}
        lines.append(
            "应对方式："
            + "、".join(f"{words.get(name) or name}（{count}）" for name, count in responses.items())
        )
        lines.append("")
    cost = run.get("cost") or {}
    lines += ["## 这次跑了多少", "", f"- 预计模型调用：约 {cost.get('total') or 0} 次", ""]

    lines += [
        "## 机制说明",
        "",
        str(event.get("honest_note") or ""),
        "",
        f"- 事件库机制状态：{ '内生（城市可自己长出）' if event.get('origin') == 'endogenous' else '外生（只能注入）' }",
        "",
    ]
    return "\n".join(lines)


__all__ = ["export_markdown"]
```

- [x] **Step 4: Run the test to verify it passes**

Run: `pytest tests/test_forecast.py -v`
Expected: PASS — 66 tests

- [x] **Step 5: Commit**

```bash
git add gaworld/forecast/report.py tests/test_forecast.py
git commit -m "the forecast report says what its number is not"
```

---

### Task 10: The orchestrator and the run store

**Files:**
- Create: `gaworld/forecast/run.py`
- Modify: `tests/test_forecast.py`

- [x] **Step 1: Write the failing test**

Append to `tests/test_forecast.py`:

```python
from gaworld.forecast import run as fcrun


class RunStoreTests(unittest.TestCase):
    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            fcrun.set_root(tmp)
            try:
                fcrun.save_run({"id": "fc_test_1", "city": "wuzhen"})
                loaded = fcrun.load_run("fc_test_1")
                self.assertEqual(loaded["city"], "wuzhen")
                self.assertEqual([item["id"] for item in fcrun.list_runs()], ["fc_test_1"])
            finally:
                fcrun.set_root(None)

    def test_a_bad_id_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            fcrun.set_root(tmp)
            try:
                self.assertIsNone(fcrun.load_run("../etc/passwd"))
                self.assertFalse(fcrun.delete_run("../etc/passwd"))
            finally:
                fcrun.set_root(None)

    def test_delete_removes_the_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            fcrun.set_root(tmp)
            try:
                fcrun.save_run({"id": "fc_test_2"})
                self.assertTrue(fcrun.delete_run("fc_test_2"))
                self.assertIsNone(fcrun.load_run("fc_test_2"))
            finally:
                fcrun.set_root(None)


class OrchestratorTests(unittest.TestCase):
    def test_a_run_reads_all_three_tracks(self):
        from gaworld.forecast import scenario as fcs

        scenario = fcs.normalize_scenario(
            {"city": "wuzhen", "event": "cold_wave", "horizon": "1w", "seeds": 8, "residents": 6},
            cities=[{"slug": "wuzhen", "name": "乌镇"}],
        )
        # Every seed's pair, and exactly one quiet world grows the event: the
        # frequency is 1/8, so the band is "unlikely" (a single quiet world
        # would be "insufficient" — the band needs two) and the residents'
        # 0.5 sits on the other side of the half, so the two tracks diverge.
        run = fcrun.run_forecast(
            scenario,
            simulate=lambda sc, run_id: [
                world
                for index in range(1, sc.seeds + 1)
                for world in (
                    {
                        "world_id": f"s{index}-baseline",
                        "role": "baseline",
                        "status": "done",
                        "matched": {"hit": index == 1, "matches": [], "suspects": []},
                    },
                    {
                        "world_id": f"s{index}-shock",
                        "role": "shock",
                        "status": "done",
                        "matched": {"hit": False, "matches": [], "suspects": []},
                    },
                )
            ],
            rehearse=lambda sc: {"rate": 0.5, "n": 6, "invalid": 0, "forms": {}, "responses": {}, "answers": []},
            effects=lambda sc, worlds: [
                {"metric": "stress", "mean": 0.1, "ci_low": 0.0, "ci_high": 0.2, "p": 0.1, "q": 0.1, "n": 6, "per_agent": {}}
            ],
        )
        self.assertEqual(run["mechanism"]["hits"], 1)
        self.assertEqual(run["verdict"]["key"], "unlikely")
        self.assertEqual(run["agreement"], "divergent")
        self.assertEqual(len(run["impact"]["effects"]), 1)
        self.assertTrue(run["id"].startswith("fc_"))
```

- [x] **Step 2: Run the test to verify it fails**

Run: `pytest tests/test_forecast.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.forecast.run'`

- [x] **Step 3: Write the implementation**

Create `gaworld/forecast/run.py`:

```python
"""The orchestrator: three tracks, one run record, one directory.

The three tracks are run side by side and their readings are kept side by
side. Nothing averages them into one number, because a mechanism frequency
and a resident's expectation are not the same kind of thing.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable

from gaworld.forecast import effects as ffx
from gaworld.forecast import report as fcrp
from gaworld.forecast import residents as fcr
from gaworld.forecast import simulation as fsim
from gaworld.forecast import verdict as fcv

#: Where the runs live, relative to the repo root.
FORECAST_DIRNAME = "output/forecast"

_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")

#: Overridden by the tests; ``None`` means the repo's own output tree.
_ROOT_OVERRIDE: str | None = None


def set_root(root: str | None) -> None:
    """Point the store at another directory. Used by tests."""
    global _ROOT_OVERRIDE
    _ROOT_OVERRIDE = root


def forecast_root() -> Path:
    if _ROOT_OVERRIDE:
        return Path(_ROOT_OVERRIDE)
    from gaworld.settings.overrides import PROJECT_ROOT

    return Path(PROJECT_ROOT) / FORECAST_DIRNAME


def _safe_id(value: str) -> str:
    if not _ID_RE.fullmatch(str(value or "")):
        raise KeyError(value)
    return str(value)


def new_run_id() -> str:
    return f"fc_{time.strftime('%Y%m%d_%H%M%S')}"


def save_run(run: dict[str, Any]) -> None:
    path = forecast_root() / f"{_safe_id(run['id'])}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def load_run(run_id: str) -> dict[str, Any] | None:
    try:
        path = forecast_root() / f"{_safe_id(run_id)}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
    except (KeyError, OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def delete_run(run_id: str) -> bool:
    try:
        path = forecast_root() / f"{_safe_id(run_id)}.json"
    except KeyError:
        return False
    if not path.exists():
        return False
    path.unlink()
    return True


def list_runs() -> list[dict[str, Any]]:
    root = forecast_root()
    rows: list[dict[str, Any]] = []
    for path in sorted(root.glob("*.json")) if root.exists() else []:
        data = load_run(path.stem)
        if data:
            rows.append(data)
    rows.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
    return rows


def run_forecast(
    scenario: Any,
    *,
    simulate: Callable[[Any, str], list[dict[str, Any]]] | None = None,
    rehearse: Callable[[Any], dict[str, Any]] | None = None,
    effects: Callable[[Any, list[dict[str, Any]]], list[dict[str, Any]]] | None = None,
    progress: Callable[[float, str], None] | None = None,
    repo_root: str | None = None,
) -> dict[str, Any]:
    """Run the three tracks and assemble the run record.

    The three callables are injected so the whole orchestration is testable
    without a simulator: ``simulate`` returns the world's readings,
    ``rehearse`` the residents' answers, ``effects`` the paired difference.
    """
    from gaworld.forecast.scenario import estimate_calls

    def say(fraction: float, message: str) -> None:
        if progress:
            progress(fraction, message)

    run_id = new_run_id()
    say(0.02, "正在准备世界…")

    worlds: list[dict[str, Any]] = []
    if simulate is not None:
        worlds = list(simulate(scenario, run_id))
    say(0.7, "正在读居民的回答…")

    rehearsal: dict[str, Any] = {}
    if rehearse is not None:
        rehearsal = dict(rehearse(scenario))
    say(0.85, "正在比较两个世界…")

    impact_effects: list[dict[str, Any]] = []
    if effects is not None:
        impact_effects = list(effects(scenario, worlds))

    mechanism = fcv.mechanism_frequency(worlds, seeds=scenario.seeds)
    resident = fcv.resident_rate(rehearsal)
    verdict = fcv.band(
        mechanism["frequency"], ok_worlds=mechanism["ok_worlds"], seeds=scenario.seeds
    )
    agreement = fcv.agreement(mechanism["frequency"], resident["rate"])

    run: dict[str, Any] = {
        "id": run_id,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "scenario": scenario.to_dict(),
        "city": scenario.city,
        "city_name": scenario.city_name,
        "event": scenario.event.to_dict(),
        "horizon": scenario.horizon,
        "horizon_label": scenario.horizon_label,
        "seeds": scenario.seeds,
        "residents": scenario.residents,
        "cost": estimate_calls(scenario),
        "mechanism": mechanism,
        "resident": resident,
        "agreement": agreement,
        "verdict": verdict,
        "impact": {"effects": impact_effects},
        "worlds": worlds,
        "rehearsal": rehearsal,
    }
    say(0.95, "正在写报告…")
    run["report"] = _write_report(run)
    return run


def _write_report(run: dict[str, Any]) -> str:
    """The run's own directory: the Markdown report and the raw readings."""
    directory = forecast_root() / run["id"]
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "report.md"
    path.write_text(fcrp.export_markdown(run), encoding="utf-8")
    (directory / "rehearsal.json").write_text(
        json.dumps(run.get("rehearsal") or {}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (directory / "estimate.json").write_text(
        json.dumps(run.get("impact") or {}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return os.path.relpath(path, forecast_root().parent.parent)


def default_simulate(
    scenario: Any,
    run_id: str,
    *,
    progress: Any = None,
    repo_root: str | None = None,
) -> list[dict[str, Any]]:
    """The real simulation track: every seed's pair of worlds.

    The worlds live under the run's own directory
    (``output/forecast/<run_id>/s1/worlds/s1-baseline``), so a run's
    artifacts are all in one place and a run can be deleted as one.
    """
    from gaworld.settings.overrides import PROJECT_ROOT

    root = repo_root or str(PROJECT_ROOT)
    run_dir = os.path.join(FORECAST_DIRNAME, run_id)
    people = fcr.sample_people(scenario.city, scenario.residents, scenario.seed)
    agent_ids = [int(person["id"]) for person in people] or list(scenario.agent_ids)

    worlds: list[dict[str, Any]] = []
    for index in range(1, scenario.seeds + 1):
        seed = scenario.seed + index - 1
        if progress:
            progress(0.05 + 0.6 * (index - 1) / scenario.seeds, f"正在跑第 {index}/{scenario.seeds} 组世界…")
        baseline, shock = fsim.run_seed(
            scenario,
            seed_index=index,
            seed=seed,
            agent_ids=agent_ids,
            repo_root=root,
            run_dir=run_dir,
        )
        for result in (baseline, shock):
            fsim.read_world(root, result, scenario)
            worlds.append(result.to_dict())
    return worlds


def default_rehearse(scenario: Any, *, react: Callable[[str], str]) -> dict[str, Any]:
    """The real resident track."""
    people = fcr.sample_people(scenario.city, scenario.residents, scenario.seed)
    return fcr.run_rehearsal(scenario, people=people, react=react)


def default_effects(scenario: Any, worlds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The real paired difference between the two worlds of each seed."""
    from gaworld.settings.overrides import PROJECT_ROOT

    root = str(PROJECT_ROOT)
    rows: list[dict[str, Any]] = []
    quiet = {world.get("world_id"): world for world in worlds if world.get("role") == "baseline"}
    for world in worlds:
        if world.get("role") != "shock":
            continue
        seed_index = str(world.get("world_id") or "").split("-")[0]
        baseline = quiet.get(f"{seed_index}-baseline") or {}
        if not baseline:
            continue
        rows.extend(
            ffx.paired_effects(
                os.path.join(root, baseline.get("state_csv") or ""),
                os.path.join(root, world.get("state_csv") or ""),
                event_step=scenario.event_step,
            )
        )
    return rows


__all__ = [
    "FORECAST_DIRNAME",
    "default_effects",
    "default_rehearse",
    "default_simulate",
    "delete_run",
    "forecast_root",
    "list_runs",
    "load_run",
    "new_run_id",
    "run_forecast",
    "save_run",
    "set_root",
]
```

- [x] **Step 4: Run the test to verify it passes**

Run: `pytest tests/test_forecast.py -v`
Expected: PASS — 70 tests

- [x] **Step 5: Commit**

```bash
git add gaworld/forecast/run.py tests/test_forecast.py
git commit -m "the forecast keeps the three tracks side by side in one run record"
```

---

### Task 11: The HTTP routes

**Files:**
- Create: `gaworld/apps/forecast_api.py`
- Modify: `gaworld/apps/research_api.py` (forwarding)
- Modify: `gaworld/apps/openapi.py` (the documented paths + the tag)
- Modify: `gaworld/accounts/policy.py` (quota + member writes + owner delete)
- Modify: `tests/test_forecast.py`

- [x] **Step 1: Write the failing test**

Append to `tests/test_forecast.py`:

```python
from gaworld.apps import forecast_api, research_api


class ForecastApiTests(unittest.TestCase):
    def setUp(self):
        forecast_api.reset()

    def test_the_bank_is_listed(self):
        payload, status = forecast_api.handle_get("/api/research/forecast")
        self.assertEqual(status, 200)
        self.assertTrue(payload["events"])
        self.assertTrue(payload["horizons"])
        self.assertTrue(payload["cities"])
        self.assertIn("limits", payload)

    def test_horizons_carry_their_step_plan(self):
        payload, _ = forecast_api.handle_get("/api/research/forecast")
        for horizon in payload["horizons"]:
            self.assertIn("total_steps", horizon)
            self.assertIn("event_day", horizon)
            self.assertEqual(horizon["total_steps"], horizon["span_steps"] + horizon["after_steps"])

    def test_research_api_forwards_the_forecast_paths(self):
        payload, status = research_api.handle_get("/api/research/forecast")
        self.assertEqual(status, 200)
        self.assertTrue(payload["events"])

    def test_a_bad_request_is_a_400(self):
        payload, status = forecast_api.handle_post("/api/research/forecast/run", {"city": "atlantis"})
        self.assertEqual(status, 400)
        self.assertIn("error", payload)

    def test_a_missing_event_is_a_400(self):
        payload, status = forecast_api.handle_post(
            "/api/research/forecast/run", {"city": "wuzhen", "event": "no_such_event"}
        )
        self.assertEqual(status, 400)

    def test_an_unknown_run_is_a_404(self):
        payload, status = forecast_api.handle_get("/api/research/forecast/fc_nope")
        self.assertEqual(status, 404)
```

- [x] **Step 2: Run the test to verify it fails**

Run: `pytest tests/test_forecast.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.apps.forecast_api'`

- [x] **Step 3: Write the delegate module**

Create `gaworld/apps/forecast_api.py`:

```python
"""Dashboard backend for 未来预测 — the research workbench's forecast tab.

Reached through :mod:`gaworld.apps.research_api`, which forwards everything
under ``/api/research/forecast`` here.

A run is ``seeds × 2 worlds × steps × residents`` model calls, so it is a job
on a :class:`JobStore`; the finished run is written to ``output/forecast/``
and listed from disk, so a restart loses only runs still in flight.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from gaworld.accounts import ownership
from gaworld.apps.game_jobs import JobStore
from gaworld.forecast import events as fce
from gaworld.forecast import residents as fcr
from gaworld.forecast import run as fcrun
from gaworld.forecast import scenario as fcs

_JOBS = JobStore("forecast")

#: Injected by tests; ``None`` means the configured provider via ``call_llm``.
_LLM_OVERRIDE: Callable[[str, str, str], str] | None = None

PREFIX = "/api/research/forecast"


def _llm(provider: str, task: str, temperature: float, max_tokens: int) -> Callable[[str], str]:
    def call(prompt: str) -> str:
        if _LLM_OVERRIDE is not None:
            return _LLM_OVERRIDE(prompt, task, provider)
        from gaworld.llm.providers import call_llm

        return str(
            call_llm(
                prompt,
                task=f"research.forecast.{task}",
                provider=provider or None,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        )

    return call


def reset() -> None:
    """Drop in-memory jobs. Used by tests; production code never calls it."""
    _JOBS.reset()


def _horizon_plans() -> list[dict[str, Any]]:
    """The preset horizons with their step plans and their cost."""
    from gaworld.forecast.scenario import plan_steps, sim_start_date

    start = sim_start_date()
    plans: list[dict[str, Any]] = []
    for key, preset in fcs.HORIZONS.items():
        periods = plan_steps(preset["unit"], preset["span_steps"], preset["after_steps"], start)
        total_steps = preset["span_steps"] + preset["after_steps"]
        plans.append(
            {
                "key": key,
                "label": preset["label"],
                "unit": preset["unit"],
                "span_steps": preset["span_steps"],
                "after_steps": preset["after_steps"],
                "total_steps": total_steps,
                "total_days": int(periods[-1].end_day),
                "event_day": int(periods[preset["span_steps"] - 1].end_day),
                "event_step": preset["span_steps"] - 1,
            }
        )
    return plans


def overview() -> dict[str, Any]:
    """What the page needs to draw itself."""
    from gaworld.apps.research_api import _providers
    from gaworld.interview.roster import city_catalogue

    return {
        "events": fce.list_events(),
        "cities": city_catalogue(),
        "horizons": _horizon_plans(),
        "limits": {
            "seeds": list(fcs.SEED_CHOICES),
            "residents": list(fcs.RESIDENT_CHOICES),
            "max_horizon_days": fcs.MAX_HORIZON_DAYS,
            "default_seeds": fcs.DEFAULT_SEEDS,
            "default_residents": fcs.DEFAULT_RESIDENTS,
        },
        "providers": _providers(),
        "runs": ownership.owned(fcrun.list_runs()),
    }


def start_run(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate the request and start the job."""
    payload = payload if isinstance(payload, dict) else {}
    provider = str(payload.get("provider") or "")
    scenario = fcs.normalize_scenario(payload)

    def work(progress: Callable[[float, str], None]) -> dict[str, Any]:
        # One model call per world reads the same-domain near-misses; one
        # per resident asks them what they expect. Without the first the
        # near-misses are simply not shown.
        judge = _llm(provider, "judge", temperature=0.0, max_tokens=300)
        run = fcrun.run_forecast(
            scenario,
            simulate=lambda sc, run_id: fcrun.default_simulate(
                sc, run_id, progress=progress, react=judge
            ),
            rehearse=lambda sc: fcrun.default_rehearse(
                sc, react=_llm(provider, "rehearse", temperature=0.7, max_tokens=400)
            ),
            effects=lambda sc, worlds: fcrun.default_effects(sc, worlds),
            progress=progress,
        )
        run.update(ownership.stamp())
        fcrun.save_run(run)
        return {"run_id": run["id"]}

    return {"job_id": _JOBS.run(work)}


def _parts(path: str) -> list[str]:
    """``/api/research/forecast/a/b`` → ``["a", "b"]``."""
    return [part for part in path[len(PREFIX) :].split("/") if part]


def handle_get(path: str, query: dict[str, Any] | None = None) -> tuple[dict[str, Any], int]:
    parts = _parts(path)
    if not parts:
        return overview(), 200
    if parts[0] == "jobs" and len(parts) == 2:
        record = _JOBS.status(parts[1])
        return (record, 200) if record else ({"error": "Unknown job"}, 404)
    run = fcrun.load_run(parts[0])
    if run is None or not ownership.visible(run):
        return {"error": "Unknown forecast run"}, 404
    if len(parts) == 1:
        return run, 200
    if len(parts) == 2 and parts[1] == "export":
        from gaworld.forecast import report as fcrp

        return {"filename": f"{run['id']}.md", "markdown": fcrp.export_markdown(run)}, 200
    return {"error": "Unknown endpoint"}, 404


def handle_post(path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    payload = payload if isinstance(payload, dict) else {}
    parts = _parts(path)
    try:
        if parts == ["run"]:
            return start_run(payload), 202
        if len(parts) == 2 and parts[1] == "delete":
            if not ownership.visible(fcrun.load_run(parts[0])):
                return {"error": "Unknown forecast run"}, 404
            return {"deleted": fcrun.delete_run(parts[0]), "run_id": parts[0]}, 200
    except ValueError as exc:
        return {"error": str(exc)}, 400
    return {"error": "Unknown endpoint"}, 404


__all__ = ["handle_get", "handle_post", "overview", "reset", "start_run"]
```

- [x] **Step 4: Wire the forwarding**

In `gaworld/apps/research_api.py`, add next to `_is_policy_path`:

```python
def _is_forecast_path(path: str) -> bool:
    return path == "/api/research/forecast" or path.startswith("/api/research/forecast/")
```

In `handle_get`, add this branch **before** the generic `try:`:

```python
    if _is_forecast_path(path):
        from gaworld.apps import forecast_api

        return forecast_api.handle_get(path, query)
```

In `handle_post`, add the same branch before the generic `try:`:

```python
    if _is_forecast_path(path):
        from gaworld.apps import forecast_api

        return forecast_api.handle_post(path, payload)
```

- [x] **Step 5: Document the routes**

In `gaworld/apps/openapi.py`:

1. Add `"forecast"` to the `TAGS` tuple (after `"policy-sim"`).
2. In `_studies()`, add these entries:

```python
        "/api/research/forecast": {
            "get": _op("forecast", "The event bank, the horizons, the limits and the runs")
        },
        "/api/research/forecast/jobs/{job_id}": _job("forecast"),
        "/api/research/forecast/run": {
            "post": _started(
                "forecast",
                "Predict a future event in a city by simulation",
                _obj(
                    ("city", "event"),
                    city=STR,
                    event=STR,
                    horizon=STR,
                    custom_event=_d(OBJ, "A custom event, when the event is not in the bank"),
                    seeds=INT,
                    residents=INT,
                    provider=STR,
                ),
            )
        },
        "/api/research/forecast/{run_id}": {
            "get": _op("forecast", "One run", errors={"404": "Unknown forecast run"})
        },
        "/api/research/forecast/{run_id}/export": {"get": _op("forecast", "A run as Markdown")},
        "/api/research/forecast/{run_id}/delete": {"post": _op("forecast", "Delete a run")},
```

- [x] **Step 6: Open the routes to members and count their model calls**

In `gaworld/accounts/policy.py`:

1. Add `"/api/research/forecast/run",` to `QUOTA_GATED_EXACT`.
2. Add `"/api/research/forecast",` to `MEMBER_WRITES_PREFIX`.
3. In the delete-owner check, add `"/api/research/forecast/",` to the tuple of prefixes:

```python
                (
                    "/api/research/games/",
                    "/api/research/policy/",
                    "/api/research/replication/",
                    "/api/research/studies/",
                    "/api/research/forecast/",
                )
```

- [x] **Step 7: Run the test to verify it passes**

Run: `pytest tests/test_forecast.py -v`
Expected: PASS — 76 tests

Then the wiring tests:

```bash
pytest tests/test_openapi.py tests/test_i18n.py tests/test_accounts_policy.py -q
```

Expected: PASS. If `tests/test_accounts_policy.py` does not exist, find the right file with `ls tests | grep -i polic` and run that instead.

- [x] **Step 8: Commit**

```bash
git add gaworld/apps/forecast_api.py gaworld/apps/research_api.py gaworld/apps/openapi.py gaworld/accounts/policy.py tests/test_forecast.py
git commit -m "the research workbench can start and read a forecast run"
```

---

### Task 12: The tab

**Files:**
- Create: `site/dashboard/forecast.js`
- Create: `site/dashboard/forecast.css`
- Create: `site/dashboard/forecast.test.js`
- Modify: `site/dashboard/research.html`
- Modify: `site/dashboard/serious-game.js`
- Modify: `site/dashboard/locales/zh-CN.json`
- Modify: `site/dashboard/locales/en.json`

- [x] **Step 1: Write the failing test**

Create `site/dashboard/forecast.test.js`:

```javascript
/* Headless render smoke test for the Future Forecast panel.
 *
 *   node site/dashboard/forecast.test.js
 *
 * Plain node, no framework, no browser — the same convention as
 * worlds.test.js. The panel draws strings into elements by id, so the test
 * stubs a DOM, feeds it one finished run, and asserts on the rendered HTML.
 * A typo'd element id, an unescaped label or a missing locale key would
 * leave every Python test green and the page blank.
 */
"use strict";

var path = require("path");
var HERE = __dirname;

var OVERVIEW = {
  events: [
    { id: "cold_wave", name: "寒潮", origin: "endogenous", summary: "强冷空气南下。",
      honest_note: "天气域的事件由环境生成器每天产出。",
      forms: ["持续低温", "急剧降温"], signature: { type: "natural", topic: "extreme",
      keywords: ["寒潮"], min_severity: 0.3 }, state_effects: {}, impacts: [] },
    { id: "earthquake", name: "地震", origin: "exogenous", summary: "突发地震。",
      honest_note: "外生事件：环境生成器不会自发产出地震。", forms: [], signature: {},
      state_effects: {}, impacts: [] },
  ],
  horizons: [
    { key: "1w", label: "一周后", unit: "day", span_steps: 7, after_steps: 7, total_steps: 14,
      total_days: 14, event_day: 7, event_step: 6 },
    { key: "3m", label: "三个月后", unit: "month", span_steps: 3, after_steps: 2, total_steps: 5,
      total_days: 150, event_day: 90, event_step: 2 },
  ],
  cities: [{ slug: "wuzhen", name: "乌镇" }, { slug: "london", name: "伦敦" }],
  limits: { seeds: [3, 5, 8], residents: [6, 12, 18, 24], max_horizon_days: 365,
    default_seeds: 3, default_residents: 12 },
  providers: [{ id: "minimax", label: "MiniMax" }],
  runs: [{ id: "fc_20261120_120000", city_name: "乌镇", created_at: "2026-11-20 12:00:00",
    verdict: { label: "更可能发生" } }],
};

var RUN = {
  id: "fc_20261120_120000",
  city: "wuzhen",
  city_name: "乌镇",
  event: { id: "cold_wave", name: "寒潮", origin: "endogenous",
    honest_note: "天气域的事件由环境生成器每天产出。" },
  horizon_label: "三个月后",
  seeds: 3,
  residents: 12,
  mechanism: { frequency: 0.6666667, hits: 2, ok_worlds: 3, suspects: 1,
    hit_events: [{ world_id: "s1-baseline", first_day: 2,
      matches: [{ name: "<script>alert(1)</script>寒潮", type: "natural", severity: 0.7 }] }] },
  resident: { rate: 0.5, n: 12, invalid: 0, forms: { "本地行业停摆": 3 },
    responses: { prepare: 5 } },
  agreement: "consistent",
  verdict: { key: "likely", label: "更可能发生" },
  impact: { effects: [{ metric: "stress", mean: 0.12, ci_low: 0.02, ci_high: 0.2,
    p: 0.03, q: 0.09, n: 12 }] },
  cost: { total: 438, worlds: 6, steps: 5 },
};

var els = {};

function makeEl(id) {
  return {
    id: id, innerHTML: "", textContent: "", value: "", disabled: false, hidden: false,
    dataset: {},
    classList: { toggle: function () {}, add: function () {}, remove: function () {} },
    addEventListener: function () {},
    getAttribute: function () { return null; },
    setAttribute: function () {},
    querySelector: function () { return null; },
    querySelectorAll: function () { return []; },
  };
}

global.document = {
  readyState: "complete",
  getElementById: function (id) { els[id] = els[id] || makeEl(id); return els[id]; },
  querySelectorAll: function () { return []; },
  addEventListener: function () {},
  createElement: function () { return makeEl("created"); },
};
global.setInterval = function () { return 0; };
global.clearInterval = function () {};

/* The panel reads window.location and window.__; both are stubbed so the
   script can be loaded outside a browser. */
global.window = {
  location: { search: "", pathname: "/site/dashboard/research.html" },
  history: { replaceState: function () {} },
  alert: function () {},
  confirm: function () { return true; },
};

/* The panel reads the form's current values, so the elements it renders into
   are created up front with the values the assertions expect: three months,
   three seeds, twelve residents — 6 worlds × 5 steps × 12 residents = 360
   briefs, plus the environment, appraisal and rehearsal calls = 438. */
[
  "fcCity", "fcHorizon", "fcEvent", "fcSeeds", "fcSample", "fcProvider",
  "fcCustomWrap", "fcCustomName", "fcCustomDescription", "fcCustomOrigin",
  "fcCustomKeywords", "fcStart", "fcEventNote", "fcEstimate", "fcProgress",
  "fcVerdict", "fcTracks", "fcImpact", "fcResidentTrack",
].forEach(function (id) {
  els[id] = makeEl(id);
});
els.fcHorizon.value = "3m";
els.fcSeeds.value = "3";
els.fcSample.value = "12";
els.fcEvent.value = "cold_wave";

var LOCALE = require(path.join(HERE, "locales", "zh-CN.json"));
var missingKeys = [];
global.__ = function (key) {
  if (Object.prototype.hasOwnProperty.call(LOCALE, key)) return LOCALE[key];
  missingKeys.push(key);
  return key;
};
global.__f = function (key, params) {
  var text = global.__(key);
  Object.keys(params || {}).forEach(function (name) {
    text = text.split("{" + name + "}").join(String(params[name]));
  });
  return text;
};
global.window.__ = global.__;
global.window.__f = global.__f;

var requested = [];
global.fetch = function (url) {
  requested.push(String(url));
  var body = String(url).indexOf("/api/research/forecast/") >= 0 ? RUN : OVERVIEW;
  return Promise.resolve({
    ok: true, status: 200,
    json: function () { return Promise.resolve(JSON.parse(JSON.stringify(body))); },
  });
};

require(path.join(HERE, "forecast.js"));

setTimeout(function () {
  var verdict = els.fcVerdict.innerHTML;
  var tracks = els.fcTracks.innerHTML;
  var impact = els.fcImpact.innerHTML;
  var residents = els.fcResidentTrack.innerHTML;
  var estimate = els.fcEstimate.innerHTML;
  var all = [verdict, tracks, impact, residents, estimate].join("");

  var checks = [
    ["the verdict is shown", verdict.indexOf("更可能发生") >= 0],
    ["the disclaimer is on the page", all.indexOf("经验频率") >= 0],
    ["the mechanism track shows its frequency", tracks.indexOf("67%") >= 0],
    ["the resident track shows its rate", tracks.indexOf("50%") >= 0],
    ["the two tracks' agreement is stated", tracks.indexOf("两轨一致") >= 0],
    ["the effects table shows the interval", impact.indexOf("0.120") >= 0],
    ["the residents' forms are listed", residents.indexOf("本地行业停摆") >= 0],
    ["the cost estimate is shown before running", estimate.indexOf("438") >= 0],
    ["labels are escaped", all.indexOf("<script>alert") < 0],
    ["nothing leaks undefined or NaN", all.indexOf("undefined") < 0 && all.indexOf("NaN") < 0],
    ["every locale key the panel asks for exists", missingKeys.length === 0],
  ];

  var failed = 0;
  checks.forEach(function (pair) {
    if (!pair[1]) failed++;
    process.stdout.write((pair[1] ? "  ok   " : "  FAIL ") + pair[0] + "\n");
  });
  if (missingKeys.length) process.stdout.write("    missing: " + missingKeys.join(", ") + "\n");
  if (failed) {
    process.stdout.write("forecast.test.js: " + failed + " check(s) failed\n");
    process.exit(1);
  }
  process.stdout.write("forecast.test.js: all " + checks.length + " checks passed\n");
}, 0);
```

- [x] **Step 2: Run the test to verify it fails**

Run: `node site/dashboard/forecast.test.js`
Expected: FAIL — `Cannot find module '.../forecast.js'`

- [x] **Step 3: Write the panel**

Create `site/dashboard/forecast.js`:

```javascript
/* 研究工作台 · 未来预测 — 选城市 + 目标时刻 + 事件 → 用仿真（不是讨论）预测这件事会不会发生、会怎么发生。
 *
 * GET  /api/research/forecast           事件库、时间跨度、限额、历史运行
 * POST /api/research/forecast/run       开一个后台任务，返回 job_id
 * GET  /api/research/forecast/jobs/<id> 轮询任务
 * GET  /api/research/forecast/<run_id>  读一次运行
 *
 * 三条证据轨并排呈现：机制轨（城市自己会不会长出来）、冲击轨（注入之后会怎样）、
 * 居民轨（他们自己怎么说）。数字由后端从仿真产物里算出来，页面只负责摆出来。
 * Tab 切换由 serious-game.js 统一管理。
 */
(function () {
  "use strict";

  var JOB_POLL_MS = 1500;

  /* The forecast's own keys carry their own prefix ("forecast.…"), so this
     helper looks them up verbatim — a missing key shows up in the page as the
     key itself, and the panel test fails on it. */
  function t(key, fallback) {
    if (typeof window === "undefined" || typeof window.__ !== "function") return fallback;
    var value = window.__(key);
    return value && value !== key ? value : fallback;
  }

  function tf(key, fallback, params) {
    var text = t(key, fallback);
    Object.keys(params || {}).forEach(function (name) {
      text = text.split("{" + name + "}").join(String(params[name]));
    });
    return text;
  }

  function $(id) {
    return document.getElementById(id);
  }

  function esc(text) {
    return String(text == null ? "" : text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function pct(value) {
    if (value === null || value === undefined) return "—";
    return Math.round(Number(value) * 100) + "%";
  }

  function num(value, digits) {
    if (value === null || value === undefined) return "—";
    return Number(value).toFixed(digits === undefined ? 3 : digits);
  }

  function api(method, path, body) {
    return fetch(path, {
      method: method,
      headers: { "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    })
      .then(function (res) {
        return res
          .json()
          .catch(function () {
            throw new Error("HTTP " + res.status);
          })
          .then(function (data) {
            if (!res.ok) throw new Error((data && data.error) || "HTTP " + res.status);
            return data;
          });
      })
      .catch(function (err) {
        if (err instanceof TypeError) {
          throw new Error(tf("forecast.no_backend", "连不上后端：{error}", { error: err.message }));
        }
        throw err;
      });
  }

  var state = { overview: null, run: null, busy: false, jobTimer: null };

  function queryParam(name) {
    if (typeof window === "undefined" || !window.location) return "";
    try {
      return new URLSearchParams(window.location.search || "").get(name) || "";
    } catch (err) {
      return "";
    }
  }

  function setUrl(runId) {
    if (typeof window === "undefined" || !window.history || !window.location) return;
    var query = new URLSearchParams(window.location.search || "");
    if (runId) query.set("fc", runId);
    else query.delete("fc");
    var text = query.toString();
    window.history.replaceState(null, "", window.location.pathname + (text ? "?" + text : ""));
  }

  function selectedHorizon() {
    var overview = state.overview;
    if (!overview) return null;
    var wanted = $("fcHorizon") ? $("fcHorizon").value : "";
    for (var i = 0; i < overview.horizons.length; i++) {
      if (overview.horizons[i].key === wanted) return overview.horizons[i];
    }
    return overview.horizons[0] || null;
  }

  /* The same formula the server uses (gaworld/forecast/scenario.py):
   * one brief per resident per step per world, one environment generation
   * per step per world, one appraisal per resident per shocked world, one
   * near-miss judgement per world, and one rehearsal call per resident. */
  function estimateCalls() {
    var horizon = selectedHorizon();
    if (!horizon) return null;
    var seeds = Number(($("fcSeeds") || {}).value || 3);
    var residents = Number(($("fcSample") || {}).value || 12);
    var worlds = seeds * 2;
    var briefs = worlds * horizon.total_steps * residents;
    var environment = worlds * horizon.total_steps;
    var appraisal = seeds * residents;
    var judgement = worlds;
    var rehearsal = residents;
    return {
      worlds: worlds,
      steps: horizon.total_steps,
      briefs: briefs,
      total: briefs + environment + appraisal + judgement + rehearsal,
    };
  }

  function renderEstimate() {
    var box = $("fcEstimate");
    if (!box) return;
    var estimate = estimateCalls();
    if (!estimate) {
      box.textContent = "";
      return;
    }
    box.innerHTML =
      "<p>" +
      esc(tf("forecast.estimate", "预计约 {calls} 次模型调用（{worlds} 个世界 × {steps} 步 × {residents} 位居民）。开跑前请确认。",
        { calls: estimate.total, worlds: estimate.worlds, steps: estimate.steps, residents: Number(($("fcSample") || {}).value || 12) })) +
      "</p>";
  }

  function renderBank() {
    var select = $("fcEvent");
    if (!select) return;
    var overview = state.overview;
    var chosen = select.value;
    var endogenous = (overview.events || []).filter(function (item) { return item.origin === "endogenous"; });
    var exogenous = (overview.events || []).filter(function (item) { return item.origin === "exogenous"; });
    var html = "<option value=\"custom\">" + esc(t("forecast.custom", "自定义事件…")) + "</option>";
    html += "<optgroup label=\"" + esc(t("forecast.endogenous", "内生（城市可能自己长出来）")) + "\">";
    endogenous.forEach(function (item) {
      html += "<option value=\"" + esc(item.id) + "\">" + esc(item.name) + "</option>";
    });
    html += "</optgroup><optgroup label=\"" + esc(t("forecast.exogenous", "外生（只能注入）")) + "\">";
    exogenous.forEach(function (item) {
      html += "<option value=\"" + esc(item.id) + "\">" + esc(item.name) + "</option>";
    });
    html += "</optgroup>";
    select.innerHTML = html;
    if (chosen) select.value = chosen;
    renderEventNote();
  }

  function renderEventNote() {
    var box = $("fcEventNote");
    if (!box) return;
    var select = $("fcEvent");
    var id = select ? select.value : "";
    var custom = $("fcCustomWrap");
    if (custom) custom.hidden = id !== "custom";
    var overview = state.overview;
    var found = null;
    (overview.events || []).forEach(function (item) {
      if (item.id === id) found = item;
    });
    if (!found) {
      box.innerHTML = "";
      return;
    }
    box.innerHTML =
      "<p class=\"fc-note\">" + esc(found.summary) + "</p>" +
      "<p class=\"fc-note fc-note-dim\">" + esc(found.honest_note) + "</p>";
  }

  function renderVerdict(run) {
    var box = $("fcVerdict");
    if (!box) return;
    if (!run) {
      box.innerHTML = "";
      return;
    }
    var mechanism = run.mechanism || {};
    var resident = run.resident || {};
    var agreement = run.agreement || "unknown";
    var agreementLabel = agreement === "consistent"
      ? t("forecast.agree_same", "两轨一致")
      : agreement === "divergent"
        ? t("forecast.agree_diff", "两轨分歧")
        : t("forecast.agree_unknown", "无法比较");
    box.innerHTML =
      "<h3>" + esc((run.verdict || {}).label || "—") + "</h3>" +
      "<p class=\"fc-disclaimer\">" +
      esc(tf("forecast.disclaimer", "这是在 {seeds} 组种子、这套模型、这组设定下的经验频率，不是校准过的概率。",
        { seeds: run.seeds || 0 })) +
      "</p>" +
      "</p>";
    void mechanism;
    void resident;
  }

  function renderTracks(run) {
    var box = $("fcTracks");
    if (!box) return;
    if (!run) {
      box.innerHTML = "";
      return;
    }
    var mechanism = run.mechanism || {};
    var resident = run.resident || {};
    var exogenous = (run.event || {}).origin === "exogenous";
    var agreement = run.agreement || "unknown";
    var agreementLabel = agreement === "consistent"
      ? t("forecast.agree_same", "两轨一致")
      : agreement === "divergent"
        ? t("forecast.agree_diff", "两轨分歧")
        : t("forecast.agree_unknown", "无法比较");
    box.innerHTML =
      "<p class=\"fc-agreement\">" + esc(agreementLabel) + "</p>" +
      "<article class=\"fc-track\"><h4>" + esc(t("forecast.track_mechanism", "机制轨 · 城市自己会长出来吗")) + "</h4>" +
      "<p class=\"fc-big\">" + esc(pct(mechanism.frequency)) + "</p>" +
      "<p>" + esc(tf("forecast.hits", "{hits}/{ok} 个不注入的世界自己长出了这个事件。",
        { hits: mechanism.hits || 0, ok: mechanism.ok_worlds || 0 })) + "</p>" +
      (exogenous
        ? "<p class=\"fc-note fc-note-dim\">" + esc(t("forecast.exogenous_note", "这是外生事件，城市机制里长不出来，只能做冲击推演。")) + "</p>"
        : "") +
      (mechanism.suspects ? "<p class=\"fc-note\">" + esc(tf("forecast.suspects", "另有 {n} 条疑似，不计入命中数。", { n: mechanism.suspects })) + "</p>" : "") +
      "</article>" +
      "<article class=\"fc-track\"><h4>" + esc(t("forecast.track_resident", "居民轨 · 他们自己怎么说")) + "</h4>" +
      "<p class=\"fc-big\">" + esc(pct(resident.rate)) + "</p>" +
      "<p>" + esc(tf("forecast.resident_n", "{n} 位有效回答，{bad} 位无效。",
        { n: resident.n || 0, bad: resident.invalid || 0 })) + "</p>" +
      "</article>";
  }

  function renderImpact(run) {
    var box = $("fcImpact");
    if (!box) return;
    if (!run) {
      box.innerHTML = "";
      return;
    }
    var effects = (run.impact || {}).effects || [];
    if (!effects.length) {
      box.innerHTML = "<p>" + esc(t("forecast.no_effects", "没有可比较的状态读数（世界可能没有跑完）。")) + "</p>";
      return;
    }
    var replication = {
      replicated: t("forecast.repl_replicated", "各组同向，且区间不含 0"),
      consistent: t("forecast.repl_consistent", "各组同向"),
      mixed: t("forecast.repl_mixed", "各组方向不一"),
      single: t("forecast.repl_single", "只有一组")
    };
    var html = "<table class=\"rw-table\"><thead><tr><th>" + esc(t("forecast.metric", "指标")) +
      "</th><th>" + esc(t("forecast.change", "平均变化")) + "</th><th>95% CI</th><th>" +
      esc(t("forecast.pre_gap", "事件前差")) + "</th><th>" + esc(t("forecast.did", "DiD")) + "</th><th>" +
      esc(t("forecast.seed_groups", "组数")) + "</th><th>" + esc(t("forecast.replication", "复现")) + "</th><th>" +
      esc(t("forecast.n", "人数")) + "</th></tr></thead><tbody>";
    var unbalanced = false;
    effects.forEach(function (row) {
      if (row.balanced === false) unbalanced = true;
      html += "<tr><td>" + esc(row.metric) + "</td><td>" + esc(num(row.mean)) + "</td><td>[" +
        esc(num(row.ci_low)) + ", " + esc(num(row.ci_high)) + "]</td><td>" +
        esc(num(row.pre_gap)) + "</td><td>" + esc(num(row.did)) + "</td><td>" +
        esc(row.seeds || 1) + "</td><td>" + esc(replication[row.verdict] || "—") + "</td><td>" +
        esc(row.n || 0) + "</td></tr>";
    });
    box.innerHTML = html + "</tbody></table>";
    if (unbalanced) {
      box.innerHTML += "<p class=\"fc-note\">" +
        esc(t("forecast.unbalanced_note", "两个世界在事件之前就已经不一样，DiD 才是更该看的那一列。")) +
        "</p>";
    }
  }

  function renderResidents(run) {
    var box = $("fcResidentTrack");
    if (!box) return;
    if (!run) {
      box.innerHTML = "";
      return;
    }
    var resident = run.resident || {};
    var forms = resident.forms || {};
    var responses = resident.responses || {};
    var html = "";
    if (Object.keys(forms).length) {
      html += "<p>" + esc(t("forecast.forms", "具体形式：")) + esc(
        Object.keys(forms).map(function (name) { return name + "（" + forms[name] + "）"; }).join("、")) + "</p>";
    }
    if (Object.keys(responses).length) {
      html += "<p>" + esc(t("forecast.responses", "应对方式：")) + esc(
        Object.keys(responses).map(function (name) { return name + "（" + responses[name] + "）"; }).join("、")) + "</p>";
    }
    box.innerHTML = html || "<p>" + esc(t("forecast.no_residents", "没有可读的居民回答。")) + "</p>";
  }

  function renderRun(run) {
    state.run = run;
    renderVerdict(run);
    renderTracks(run);
    renderImpact(run);
    renderResidents(run);
    setUrl(run ? run.id : "");
  }

  function setProgress(text, mode) {
    var el = $("fcProgress");
    if (!el) return;
    el.textContent = text || "";
    el.classList.toggle("is-error", mode === "error");
  }

  function buildPayload() {
    var eventId = $("fcEvent") ? $("fcEvent").value : "";
    var payload = {
      city: $("fcCity") ? $("fcCity").value : "",
      horizon: $("fcHorizon") ? $("fcHorizon").value : "1w",
      seeds: Number(($("fcSeeds") || {}).value || 3),
      residents: Number(($("fcSample") || {}).value || 12),
      provider: $("fcProvider") ? $("fcProvider").value : "",
    };
    if (eventId === "custom") {
      payload.event = "";
      payload.custom_event = {
        name: $("fcCustomName") ? $("fcCustomName").value : "",
        description: $("fcCustomDescription") ? $("fcCustomDescription").value : "",
        origin: $("fcCustomOrigin") ? $("fcCustomOrigin").value : "exogenous",
        keywords: ($("fcCustomKeywords") ? $("fcCustomKeywords").value : "")
          .split(/[,，\s]+/)
          .filter(Boolean),
      };
    } else {
      payload.event = eventId;
    }
    return payload;
  }

  function pollJob(jobId) {
    api("GET", "/api/research/forecast/jobs/" + jobId)
      .then(function (record) {
        if (record.status === "done") {
          setProgress("");
          state.busy = false;
          var runId = (record.result || {}).run_id;
          return api("GET", "/api/research/forecast/" + runId).then(renderRun);
        }
        if (record.status === "failed" || record.status === "error") {
          setProgress(record.error || t("forecast.failed", "运行失败"), "error");
          state.busy = false;
          return null;
        }
        setProgress(record.message || t("forecast.running", "正在预测…"));
        state.jobTimer = setTimeout(function () { pollJob(jobId); }, JOB_POLL_MS);
        return null;
      })
      .catch(function (err) {
        setProgress(err.message, "error");
        state.busy = false;
      });
  }

  function start() {
    if (state.busy) return;
    state.busy = true;
    setProgress(t("forecast.starting", "正在提交…"));
    api("POST", "/api/research/forecast/run", buildPayload())
      .then(function (data) {
        setProgress(t("forecast.running", "正在预测…"));
        pollJob(data.job_id);
      })
      .catch(function (err) {
        setProgress(err.message, "error");
        state.busy = false;
      });
  }

  function fillOptions(el, items, valueOf, labelOf) {
    if (!el) return;
    el.innerHTML = items.map(function (item) {
      return "<option value=\"" + esc(valueOf(item)) + "\">" + esc(labelOf(item)) + "</option>";
    }).join("");
  }

  function load() {
    api("GET", "/api/research/forecast")
      .then(function (overview) {
        state.overview = overview;
        var limits = overview.limits || {};
        fillOptions($("fcCity"), overview.cities || [],
          function (item) { return item.slug === undefined ? item.id : item.slug; },
          function (item) { return item.name || item.slug || item.id; });
        fillOptions($("fcHorizon"), overview.horizons || [], function (item) { return item.key; },
          function (item) { return item.label; });
        fillOptions($("fcSeeds"), limits.seeds || [], function (item) { return item; },
          function (item) { return item; });
        fillOptions($("fcSample"), limits.residents || [], function (item) { return item; },
          function (item) { return item; });
        fillOptions($("fcProvider"), overview.providers || [], function (item) { return item.id || item; },
          function (item) { return item.label || item.id || item; });
        if ($("fcSeeds")) $("fcSeeds").value = String(limits.default_seeds || 3);
        if ($("fcSample")) $("fcSample").value = String(limits.default_residents || 12);
        renderBank();
        renderEstimate();
        var wanted = queryParam("fc");
        if (!wanted && (overview.runs || []).length) {
          /* No run named in the URL: open the newest one, so the tab shows
             something the moment it is switched to. */
          wanted = overview.runs[0].id;
        }
        if (wanted) {
          return api("GET", "/api/research/forecast/" + wanted).then(renderRun).catch(function () { return null; });
        }
        return null;
      })
      .catch(function (err) {
        setProgress(err.message, "error");
      });
  }

  function boot() {
    var startButton = $("fcStart");
    if (startButton) startButton.addEventListener("click", start);
    var eventSelect = $("fcEvent");
    if (eventSelect) eventSelect.addEventListener("change", renderEventNote);
    ["fcHorizon", "fcSeeds", "fcSample"].forEach(function (id) {
      var el = $(id);
      if (el) el.addEventListener("change", renderEstimate);
    });
    load();
  }

  if (document.readyState === "complete" || document.readyState === "interactive") {
    setTimeout(boot, 0);
  } else {
    document.addEventListener("DOMContentLoaded", boot);
  }
})();
```

- [x] **Step 4: Write the styles**

Create `site/dashboard/forecast.css`:

```css
/* 未来预测 tab — the three evidence tracks sit side by side, and every
   surface names a token so the dark theme stays readable. */
.fc-pane { display: grid; gap: 1rem; grid-template-columns: minmax(0, 1fr); }
.fc-form { display: grid; gap: .75rem; grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr)); }
.fc-field { display: grid; gap: .3rem; }
.fc-field label { color: var(--muted); font-size: .86rem; }
.fc-tracks { display: grid; gap: 1rem; grid-template-columns: repeat(auto-fit, minmax(16rem, 1fr)); }
.fc-track { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 1rem; }
.fc-track h4 { margin: 0 0 .5rem; font-size: .95rem; }
.fc-big { font-size: 2rem; font-weight: 700; margin: .25rem 0 .5rem; }
.fc-note { color: var(--muted); font-size: .88rem; line-height: 1.6; margin: .25rem 0; }
.fc-note-dim { opacity: .8; }
.fc-disclaimer { color: var(--muted); font-size: .88rem; line-height: 1.7; }
.fc-agreement { font-weight: 600; }
.rw-forecast-intro { display: none; }
.studio-shell:has(#rwTabForecast[aria-selected="true"]) .rw-default-intro,
.studio-shell:has(#rwTabForecast[aria-selected="true"]) .rw-topmeta { display: none; }
.studio-shell:has(#rwTabForecast[aria-selected="true"]) .rw-forecast-intro { display: block; }
```

- [x] **Step 5: Wire the tab into the page**

In `site/dashboard/research.html`:

1. Add the stylesheet after the `organization-intelligence.css` link:

```html
  <link rel="stylesheet" href="/site/dashboard/forecast.css" />
```

2. Add the third headline copy inside the `<header class="studio-top">`, after the organization-intelligence pair:

```html
          <h1 class="rw-forecast-intro" data-i18n="forecast.headline">这件事，会在这座城市发生吗？</h1>
          <p class="sub rw-forecast-intro" data-i18n="forecast.sub">选一个城市、一个未来的时刻、一个事件，用仿真（不是讨论）预测它会不会发生，以及发生时会是什么样。</p>
```

3. Add the tab button after the `rwTabWorlds` button:

```html
      <button type="button" class="rw-tab" role="tab" id="rwTabForecast" data-tab="forecast" aria-selected="false" aria-controls="rwPaneForecast" data-i18n="forecast.tab">未来预测</button>
```

4. Add the pane after the `rwPaneWorlds` section:

```html
    <section class="studio-main rw-main fc-pane" id="rwPaneForecast" role="tabpanel" aria-labelledby="rwTabForecast" hidden>
      <div class="fc-form">
        <div class="fc-field"><label for="fcCity" data-i18n="forecast.city">城市</label><select id="fcCity"></select></div>
        <div class="fc-field"><label for="fcHorizon" data-i18n="forecast.horizon">目标时刻</label><select id="fcHorizon"></select></div>
        <div class="fc-field"><label for="fcEvent" data-i18n="forecast.event">事件</label><select id="fcEvent"></select></div>
        <div class="fc-field"><label for="fcSeeds" data-i18n="forecast.seeds">种子组数</label><select id="fcSeeds"></select></div>
        <div class="fc-field"><label for="fcSample" data-i18n="forecast.residents">居民样本</label><select id="fcSample"></select></div>
        <div class="fc-field"><label for="fcProvider" data-i18n="forecast.provider">模型</label><select id="fcProvider"></select></div>
      </div>
      <div class="fc-field" id="fcCustomWrap" hidden>
        <label for="fcCustomName" data-i18n="forecast.custom_name">自定义事件名</label>
        <input id="fcCustomName" type="text" />
        <label for="fcCustomDescription" data-i18n="forecast.custom_description">描述</label>
        <textarea id="fcCustomDescription" rows="2"></textarea>
        <label for="fcCustomOrigin" data-i18n="forecast.custom_origin">来源</label>
        <select id="fcCustomOrigin">
          <option value="exogenous" data-i18n="forecast.exogenous">外生（只能注入）</option>
          <option value="endogenous" data-i18n="forecast.endogenous">内生（城市可能自己长出来）</option>
        </select>
        <label for="fcCustomKeywords" data-i18n="forecast.custom_keywords">签名关键词（内生必填，逗号分隔）</label>
        <input id="fcCustomKeywords" type="text" />
      </div>
      <p id="fcEventNote" class="fc-note"></p>
      <p id="fcEstimate" class="fc-note"></p>
      <p id="fcProgress" class="fc-note"></p>
      <button type="button" id="fcStart" class="rw-btn" data-i18n="forecast.start">开始预测</button>
      <div id="fcVerdict"></div>
      <div id="fcTracks" class="fc-tracks"></div>
      <h3 data-i18n="forecast.impact">冲击轨 · 注入之后会怎样</h3>
      <div id="fcImpact"></div>
      <h3 data-i18n="forecast.resident_track">居民轨 · 他们自己怎么说</h3>
      <div id="fcResidentTrack"></div>
    </section>
```

5. Add the script after `policy-sim.js`:

```html
  <script src="/site/dashboard/forecast.js"></script>
```

In `site/dashboard/serious-game.js`, add `"forecast"` to the whitelist on the line that reads:

```javascript
    else if (["policy", "replication", "worlds", "organization-intelligence"].indexOf(query.get("tab")) >= 0) showTab(query.get("tab"));
```

so it becomes:

```javascript
    else if (["policy", "replication", "worlds", "organization-intelligence", "forecast"].indexOf(query.get("tab")) >= 0) showTab(query.get("tab"));
```

- [x] **Step 6: Add the locale strings**

Append these keys to the **end** of `site/dashboard/locales/zh-CN.json` (inside the object, before the closing brace) and to `site/dashboard/locales/en.json`, in the **same order**:

| key | zh-CN | en |
|---|---|---|
| `forecast.headline` | 这件事，会在这座城市发生吗？ | Will this happen in this city? |
| `forecast.sub` | 选一个城市、一个未来的时刻、一个事件，用仿真（不是讨论）预测它会不会发生，以及发生时会是什么样。 | Pick a city, a future moment and an event; simulation (not discussion) says whether it happens, and what it looks like. |
| `forecast.tab` | 未来预测 | Future forecast |
| `forecast.city` | 城市 | City |
| `forecast.horizon` | 目标时刻 | Target moment |
| `forecast.event` | 事件 | Event |
| `forecast.seeds` | 种子组数 | Seeds |
| `forecast.residents` | 居民样本 | Resident sample |
| `forecast.provider` | 模型 | Model |
| `forecast.custom` | 自定义事件… | Custom event… |
| `forecast.custom_name` | 自定义事件名 | Custom event name |
| `forecast.custom_description` | 描述 | Description |
| `forecast.custom_origin` | 来源 | Origin |
| `forecast.custom_keywords` | 签名关键词（内生必填，逗号分隔） | Signature words (required for endogenous, comma-separated) |
| `forecast.endogenous` | 内生（城市可能自己长出来） | Endogenous (the city may grow it) |
| `forecast.exogenous` | 外生（只能注入） | Exogenous (injection only) |
| `forecast.start` | 开始预测 | Run the forecast |
| `forecast.starting` | 正在提交… | Submitting… |
| `forecast.running` | 正在预测… | Forecasting… |
| `forecast.failed` | 运行失败 | The run failed |
| `forecast.estimate` | 预计约 {calls} 次模型调用（{worlds} 个世界 × {steps} 步 × {residents} 位居民）。开跑前请确认。 | About {calls} model calls ({worlds} worlds × {steps} steps × {residents} residents). Confirm before starting. |
| `forecast.disclaimer` | 这是在 {seeds} 组种子、这套模型、这组设定下的经验频率，不是校准过的概率。 | An empirical frequency under {seeds} seeds, this model and this setup — not a calibrated probability. |
| `forecast.track_mechanism` | 机制轨 · 城市自己会长出来吗 | Mechanism · will the city grow it |
| `forecast.track_resident` | 居民轨 · 他们自己怎么说 | Residents · what they say |
| `forecast.hits` | {hits}/{ok} 个不注入的世界自己长出了这个事件。 | {hits}/{ok} worlds grew the event on their own. |
| `forecast.suspects` | 另有 {n} 条疑似，不计入命中数。 | {n} more suspected, not counted as hits. |
| `forecast.resident_n` | {n} 位有效回答，{bad} 位无效。 | {n} valid answers, {bad} unusable. |
| `forecast.agree_same` | 两轨一致 | The two tracks agree |
| `forecast.agree_diff` | 两轨分歧 | The two tracks disagree |
| `forecast.agree_unknown` | 无法比较 | Not comparable |
| `forecast.exogenous_note` | 这是外生事件，城市机制里长不出来，只能做冲击推演。 | This event is exogenous: the city cannot grow it, so only the shock track applies. |
| `forecast.impact` | 冲击轨 · 注入之后会怎样 | Shock track · what happens after the injection |
| `forecast.resident_track` | 居民轨 · 他们自己怎么说 | Resident track · what they say |
| `forecast.metric` | 指标 | Metric |
| `forecast.change` | 平均变化 | Mean change |
| `forecast.n` | 人数 | Residents |
| `forecast.pre_gap` | 事件前差 | Pre-event gap |
| `forecast.did` | DiD | DiD |
| `forecast.seed_groups` | 组数 | Seeds |
| `forecast.replication` | 复现 | Replication |
| `forecast.repl_replicated` | 各组同向，且区间不含 0 | Same direction in every seed, interval excludes 0 |
| `forecast.repl_consistent` | 各组同向 | Same direction in every seed |
| `forecast.repl_mixed` | 各组方向不一 | Directions differ across seeds |
| `forecast.repl_single` | 只有一组 | One seed only |
| `forecast.unbalanced_note` | 两个世界在事件之前就已经不一样… | The two worlds already differed before the event… |
| `forecast.forms` | 具体形式： | Forms: |
| `forecast.responses` | 应对方式： | Responses: |
| `forecast.no_effects` | 没有可比较的状态读数（世界可能没有跑完）。 | No comparable readings (the worlds may not have finished). |
| `forecast.no_residents` | 没有可读的居民回答。 | No readable resident answers. |
| `forecast.no_backend` | 连不上后端：{error} | Cannot reach the backend: {error} |

- [x] **Step 7: Run the tests**

```bash
node site/dashboard/forecast.test.js
pytest tests/test_i18n.py tests/test_i18n_js.py -q
```

Expected: PASS.

- [x] **Step 8: Commit**

```bash
git add site/dashboard/forecast.js site/dashboard/forecast.css site/dashboard/forecast.test.js site/dashboard/research.html site/dashboard/serious-game.js site/dashboard/locales/zh-CN.json site/dashboard/locales/en.json
git commit -m "the workbench has a forecast tab that runs the simulation, not a discussion"
```

---

### Task 13: The docs and the full regression

**Files:**
- Modify: `docs/FEATURES.md`
- Modify: `docs/features.toml`
- Modify: `docs/guides/RESEARCH_WORKBENCH_TUTORIAL.md`

- [x] **Step 1: Add the feature to the registry**

`docs/features.toml` is the machine-readable feature registry that
`docs/FEATURE_MAP.html` is generated from. It is a nested TOML structure —
`[[axis]]` → `[[axis.group]]` → `[[axis.group.feature]]` — not a flat list.
Add this under the research axis's `研究设计` group, right after the
`组织智能` entry:

```toml
[[axis.group.feature]]
name = "未来预测"
desc = "选城市、目标时刻与事件，用仿真预测会不会发生、发生时会怎样"
entry = "`/site/dashboard/research.html?tab=forecast`"
features = ["未来预测（研究工作台页签）"]
doc = "docs/guides/RESEARCH_WORKBENCH_TUTORIAL.md"
```

The `features` list must name a row or a `##` heading of `docs/FEATURES.md`
exactly — the registry test checks both directions.

- [x] **Step 2: Document the tab**

In `docs/FEATURES.md`, add a table row next to the other research-workbench
rows (the `组织智能（研究工作台页签）` row is the model). Its first cell must
be exactly `未来预测（研究工作台页签）`:

```markdown
| 未来预测（研究工作台页签） | 选城市、目标时刻与事件，用**仿真**（不是讨论）预测事件是否发生、发生时会怎样。三条证据轨并排：机制轨（城市自己会不会长出来）、冲击轨（注入之后会怎样）、居民轨（他们自己怎么说）；判定是"经验频率"不是校准概率 | `/site/dashboard/research.html?tab=forecast`；`/api/research/forecast`；详见 [研究工作台教程](../../guides/RESEARCH_WORKBENCH_TUTORIAL.md) |
```

Say in the row: what the three tracks are, that the verdict is an empirical
frequency rather than a calibrated probability, that the event bank is
closed, and that the cost is shown before a run starts.

- [x] **Step 3: Document the workflow**

In `docs/guides/RESEARCH_WORKBENCH_TUTORIAL.md`, add a section for the new tab:
the four steps (pick a city, pick a moment, pick an event, run), what each
track answers, how to read the two-track agreement, and what a "证据不足"
verdict means.

- [x] **Step 3b: Rebuild the feature map**

`docs/FEATURE_MAP.html` is generated from the registry and the registry test
fails when it is stale:

```bash
python scripts/build_feature_map.py
```

This rewrites one generated file. If it rewrites anything else, revert that.

- [x] **Step 4: Run the whole regression**

```bash
pytest tests -q
```

Expected: PASS. If the full suite is too slow, at minimum:

```bash
pytest --suite core
pytest tests/test_feature_registry.py tests/test_openapi.py tests/test_i18n.py -q
python scripts/lint_ratchet.py
node site/dashboard/forecast.test.js
```

Expected: PASS, and the ratchet reports no new findings.

- [x] **Step 5: Commit**

```bash
git add docs/FEATURES.md docs/features.toml docs/FEATURE_MAP.html docs/guides/RESEARCH_WORKBENCH_TUTORIAL.md
git commit -m "the forecast module is documented as a research-workbench feature"
```

---

## Self-review of this plan

**Spec coverage** — every section of the spec maps to a task:

| Spec section | Task |
|---|---|
| §2 三条证据轨 | 5 (机制+冲击), 7 (居民), 10 (orchestrator keeps them apart) |
| §3 已核实的关键机制 | Folded into tasks 5 (life-event channel), 3 (timeline shape), 6 (state series) |
| §4 事件库 / §4.1 签名 / §4.2 字段 | 1, 3 |
| §5 判定口径 / P̂_居民 / 两轨标记 | 7 (`aggregate`), 8 (`band`, `agreement`) |
| §6 仿真怎么跑 / 6.0–6.4 | 2 (step plan, event day, granularity), 5 (worlds, injection), 6 (paired window) |
| §7 居民轨 | 7 |
| §8 预算与限额 | 2 (`estimate_calls`, the caps), 11 (`limits` in the overview), 12 (the estimate on the page) |
| §9 落盘 | 5 (`FORECAST_ROOT`), 10 (`save_run`, `_write_report`) |
| §10 接口 | 11 |
| §11 前端 | 12 |
| §12 代码位置 | The file map above |
| §13 错误处理 | 2 (validation), 8 (insufficient band), 11 (400/404) |
| §14 测试 | Every task writes its test; 13 runs the regression |
| §15 明确不做 | Nothing in this plan does probability calibration, multi-city comparison, memory writes or a CLI |

**Two places the plan is stricter than the spec, on purpose:**

- The spec's §6.1 fixed the granularity rule by the horizon length (≤14 days → day, otherwise month). The plan keeps that rule, but Task 5's `patch_overrides` writes the unit onto the manifest *after* `prepare_experiment`, because `world_overrides` otherwise forces `unit="day"` for `daily_brief` and disables fast-forward for `tick`. Without that, a three-month forecast would silently run as 90 daily steps.
- The spec's §4.2 lists `state_effects` as an event field. The plan keeps the field but **does not inject it**: Task 5's test asserts the injected event carries no `state_effects`, so the difference between the two worlds comes from the simulation's own appraisal of the event rather than from a delta the module invented.

**Checked, not assumed:** the step plan, the life-event file, the
state-series panel shape and the bootstrap's return order were all run
against the working code before this plan was written (the output is in the
table above). The one thing the plan *does* settle by construction is the
timeline shape — the simulator writes one line per step with the step's
events nested inside it, so `read_timeline` flattens them rather than
reading flat event records.

**One thing the plan cannot settle on paper:** whether the environment generator actually produces a matchable event for a given bank entry at a given granularity. The signature matching is literal (severity + type/topic + keyword), and the generator is asked for structural trends at month granularity — so an event like 寒潮 may simply never appear in a three-month run. That is a real finding, not a bug: the band then reads "在本次设定下不太可能" or "证据不足", and the report says the bank entry's `honest_note`. If a first real run shows the generator never matches anything, the follow-up is to widen the bank entries' keyword lists, not to loosen the matcher.


---

## 真机验证（2026-11-21）：三个只有真跑才会暴露的缺陷

十三项任务全部落地之后，本模块第一次对着**真的模拟器**跑了一遍：默认世界、2 天自定义跨度、
2 位居民、1 组种子、两个世界（一个不注入、一个注入）。全部走生产路径——`prepare_experiment`
写清单、`inject_shock` 注入生命事件、两个世界在子进程里真的跑起来、模块再把产物读回来。

**跑通了的**（这些是真跑才确认的）：两个世界都 `status: done`；注入的事件落在
`life_events/events.json`，`scope="city"`、`day=2`、时间 `23:59`、**`state_effects` 为空**；
时间线与 `state/agent_state_history.csv` 都写了；**影响插件真的在快进里评了这次事件**——
`<world>/event_impact/event_responses.csv` 里有 2 行（两位居民各一行），带
`objective_severity` / `perceived_severity` / `coping_style`；`read_world` / `read_appraisals` /
`paired_effects` 都读得到；注入轨的差值方向也是对的——寒潮让压力上去了、情绪下来了。

**三个缺陷，都是假模型测不出来的：**

1. **`match_stream` 的作用域过滤读错了层级。** 模拟器把一天的事件**嵌在一条
   `scope:"day"` 的记录里**，而记录里的每一条事件自己是 `scope:"city"`。计划里的过滤
   （"只有 `scope: day` 的事件算数"）按**事件**去读，于是把每一条真事件都丢了——
   机制轨永远命中不了，频率恒为 0，判定永远是「不太可能/证据不足」。
   改成：`read_timeline` 过滤**记录**（本来就是对的），`match_stream` 只排除
   `scope` 为 `tick`/`agent` 或 `topic` 为 `intraday` 的那些。

2. **默认世界（slug 为空串）选不了。** 城市目录里第一个就是默认世界，它的 slug 是空串；
   `normalize_scenario` 把空串当成「没选城市」，于是这个模块在默认世界上根本跑不起来。
   改成：缺 `city` 键才是没选城市；空串是默认世界。

3. **注入轨的两个世界其实没有配对。** 城市自己写的那几天是**模型现场写的**，模型每次写得
   不同（默认的 MiniMax-M3 走 Anthropic 协议，不接受 `seed` 参数），所以同一组种子的两个
   世界**在事件之前就已经不一样**。原来的「事件后的差」把这个差距一起算了进去。
   仓库里本来就有答案——`gaworld/parallel/causal.py` 的平衡检查、DiD 与判定阶梯。
   照搬过来：多给**事件前差**与 **DiD** 两列，事件前差超容差的行标成「不平衡」，
   报告与页面都提示该看 DiD。

**外加一条设计上的修正：签名匹配的规则。** 原规则是「严重度够 **且**（领域对得上 **或** 带关键词）」
——真跑之后发现这会让事件库失去意义：寒潮、暴雨、空气质量恶化同属天气域，领域对得上就算命中，
于是这三条给出同一个数字，而且一场短时强降雨会被算成寒潮。**关键词才是把同一域里的事件分开的那把尺子**，
所以改成三者都要满足；「领域对得上但没说关键词」的走**疑似**通道：一次模型判读（每个世界一次）
把它们挑出来给人看，但**不计入命中数**——频率仍然只由代码算。事件库的关键词也按城市真的会用词写宽了
（`寒流`/`气温骤降`/`消费数据走弱`/`景气回落`/`就业补贴`……）。

**因此**：计划正文里关于签名规则与作用域的两处表述，以及 `docs/guides/RESEARCH_WORKBENCH_TUTORIAL.md` §22.2/§22.4，
都已按上面的结论改写；`gaworld/forecast/judge.py` 是新增文件（近义判读），
`gaworld/forecast/effects.py` 多了事件前差与 DiD，`estimate_calls` 多了每个世界一次的判读调用。

**再来一轮真跑，又补了两条：**

- **冲击轨的估计要按种子汇总，不是一条一种子摆一行。** 一组种子是一次完整仿真，
  所以**重复单位是种子**，不是居民——把三个世界的居民摊在一起算区间，等于假装三个世界是三十几个居民。
  照搬 `gaworld/parallel/causal.py` 的 `pool_replicates`：每种子的效应先算出来，
  再对它们做 t 区间，判定按「各组同向 / 方向不一 / 只有一组」走。
  报告与页面于是每个指标只占一行。
- **跑不完的世界要写出来。** 一次真跑里第三组种子在世界中途退出（模型端点当时断了），
  报告于是只拿剩下两组说话——这是对的，但**必须写明少了哪几组**：
  世界没跑完是一种结果，不能被算成「这件事没发生」。所以报告与页面在种子数对不上时，
  会直接说明有几组没跑完、频率只来自剩下的几组。

**最后一次真跑的样子**（默认世界、寒潮、2 天跨度、3 组种子、6 位居民）：机制轨在
s1-baseline 的第 1 天命中「初冬晴冷与西北风影响」（严重度 0.35），频率 50%（1/2 组跑完的种子）；
冲击轨汇总后压力 +0.078（DiD +0.081，各组同向）、情绪 −0.070（DiD −0.077）；
判读与居民轨在模型端点断掉时**没有硬编**：判读读不出答案就没有「疑似」，居民回答无效就写「无法比较」。


**第三轮真跑，又挖出一条更底层的：模型端点断了，世界会跟着死。**

模块自己扛得住（种子跑不完就写明少了哪几组 ✓），但**世界扛不住**：
模拟器给日程生成准备了一个「答案读不懂就用启发式日程」的兜底，
可**端点不可达时 `call_llm` 是抛异常的**，异常一路冒到世界外面，整个世界当场退出。
一次真跑里第三组种子就是这样没的——不是模块的错，是世界根本没跑完。

这条对**任何**长跑都成立，不只是预测：配额、网络抖动、端点被收回，
都会在跑到一半的时候把一个已经跑了几十分钟的世界打掉。

修法照抄仓库里已有的写法（`gaworld/events/appraisal_llm.py` 的注释写着
「Never raises: a failed call must not take the event down」）：
`call_llm` 多一个 `on_failure="empty"`——调用失败时返回空答案而不是抛异常，
**默认仍然是 `"raise"`**（实验宁可少一个格子，也不能拿一个空格子冒充答案）。
模拟器的热路径（日程、动作空间、感知、新闻反应、日记、日常改动、外部知识冷启动、
周末/每日作息、计划、反思、访谈、事件效应、环境生成）改用它，
而这些调用点**本来就有「答案读不懂」的兜底**——端点不可达应该读起来跟答案读不懂一样。

修完之后再真跑：端点全程不通，世界**零异常退出**，
时间线与影响评估照常写出，模型调用失败的地方全部落到它自己的规则路径上。


**第四轮真跑：月跨度，模型全程是活的（2026-11-22）**

前三轮都是日跨度。这轮跑的是**三个月后**（5 步、事件落在第 92 天）、3 组种子、6 位居民、约 240 次调用，
6 个世界全部 `status: done`、零异常——月跨度没有暴露新结构性的坑，但暴露了两件事：

1. **同一个模块，模型开着跑和关着跑，读数不一样。** 模型关掉时三组种子全部长出寒潮
   （频率 100%，判定「几乎必然发生」）；模型活着时只有两组长出（频率 67%，判定「更可能发生」）。
   活模型把天气写成自己的话（「初冬降温与干燥季延续」「冬季气候维持且节前出行受关注」
   「低温与季节性寒潮影响出行」）——签名照样认得出，但有一组种子没长出够像的事件。
   这正是「经验频率」三个字的含义：**换一套模型，频率就会动，判定也会跟着动。**

2. **居民的回答会被形状吃掉——这是这一轮最值钱的缺陷。** 6 位居民里有 4 位被判成「无效」，
   居民轨只剩 2 位（75%）。读原始回答才发现：模型其实都答了（`one_line` 里明明白白写着
   「三个月内大概率会受一次寒潮影响」），但它回的是 `"occurs": ["yes"]`——**一个列表**。
   原因在模板上：答案模板把可选值写成一个列表（`"occurs": ["yes", "no", "partial"]`），
   模型照着学，把「我选 yes」也写成了列表；而读答案的人只认标量，于是这些回答**全被判成无效**。
   假模型测不出来：假模型每次都回标量。

   修法：读法接受三种形状——标量、**单元素列表**、以及中文的「是／否／可能发生」；
   `onset` 的「不会发生」另有一个词（`never`）。原则是**人回答了就不该因为形状被丢掉**。
   改完重跑居民轨：6 位全部有效（3 位「会发生」、3 位「部分发生」，频率仍是 75%——
   这次是 6 个有效回答算出来的 75%，不是 2 个有效回答算出来的 75%）。
   读报告时先看「几位有效、几位无效」：**无效偏多不是分歧，是读不懂**。

顺带记一笔：这次跑的机器**磁盘满了**（另一条工作线的 benchmark 正在写 13 GB），
第三组种子写清单时 `OSError: [Errno 28] No space left on device` 直接把世界打没。
预测模块自己不占地方（6 个世界一共 36 MB），但**它和任何长跑一样，磁盘是前提**——
真跑前先看一眼 `df`，比跑到一半再查便宜得多。
