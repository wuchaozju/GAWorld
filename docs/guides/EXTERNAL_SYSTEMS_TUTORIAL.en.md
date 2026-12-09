# External Systems Tutorial (External Systems)

> **Type**: Tutorial | **Status**: ✅ Available | **Updated**: 2026-12-04 | [Documentation Index](../README.en.md)
> English | [中文](EXTERNAL_SYSTEMS_TUTORIAL.md)

> Look after the world itself, not just the people living in it: monetary systems, external environment generators, external service connections—
> Observe them, then change them directly.
>
> Panel: **External Systems** tab in the console ｜ Backend: `gaworld/apps/external_systems_api.py`
> Related: [Meeting Minutes on Improvements to the Economic System](../proposals/2026-07-04-currency-system-panel.md)

---

## Table of Contents

- [0. What It Is and When to Use It](#0-what-it-is-and-when-to-use-it)
- [1. Five-Minute Quickstart](#1-five-minute-quickstart)
- [2. Monetary System Panel](#2-monetary-system-panel)
- [3. External Environment Panel](#3-external-environment-panel)
- [4. External Services Panel](#4-external-services-panel)
- [5. Two Ways to “Change”: Configuration vs. Runtime Intervention](#5-two-ways-to-change-configuration-vs-runtime-intervention)
- [6. A Complete Experiment: Fiscal Stimulus](#6-a-complete-experiment-fiscal-stimulus)
- [7. API Quick Reference](#7-api-quick-reference)
- [8. Parameter Quick Reference](#8-parameter-quick-reference)
- [9. FAQ](#9-frequently-asked-questions)
- [10. Public Sector Panel](#10-public-sector-panel)

---

## 0. What It Is and When to Use It

Most of GAWorld’s interface revolves around the **agent**: who this resident is, what they remember, and who their friends are. But in a social experiment, what you usually manipulate is not an individual resident, but the world they live in—how high inflation has risen, whether the government pool has money, whether it will rain today, and where external information comes from.

These things have always existed in GAWorld, but previously you could **only read CSV files and manually edit JSON**:

| What You Want to Do | Before | Now |
|---|---|---|
| See where the money went after this run | `less output/economy/conservation_audit.csv` | A conservation curve on the panel |
| Change the personal income tax threshold from 5000 to 6000 | Hand-code `dashboard_config.json` | Change one number in the form |
| Trigger an economic recession starting on day 20 | Impossible | Queue an intervention to take effect automatically at the scheduled time |
| Verify that the external environment service is reachable | `curl .../health` | Click “Probe Once” |

### Four Subsystems

| Panel | What It Manages | Underlying |
|---|---|---|
| **Monetary System** | Macroeconomic cycles, inflation, unemployment, three sector pools for enterprises/government/banks, monetary conservation, wealth distribution | `gaworld/economy/finance.py`, `CONFIG["economy"]` |
| **External Environment** | Daily generation of natural/economic/policy/technological events, weather pool, policy shock scheduling | `gaworld/env/system.py`, `CONFIG["external_environment"]` |
| **External Services** | External environment services, distributed relay, external information injection, news sources, LLM routing | The corresponding connection configuration in `CONFIG` |
| **Public Sector** | Who governs, what policies are implemented (personal income tax, social security, medical insurance reimbursement, minimum wage, unemployment benefits/pensions/basic income), and leadership transitions | `gaworld/public_sector/`, `CONFIG["public_sector"]` (see [§10](#10-public-sector-panel)) |

### When to Use It

| Scenario | Use the External Systems Panel? |
|---|---|
| You want to see whether money is conserved in this simulation and what the wealth distribution looks like | ✅ The observation area exists for exactly this purpose |
| You want to run a comparative experiment on the tax system/social security/consumption structure | ✅ Change the configuration; it takes effect on the next run |
| You want to create a recession or fiscal stimulus halfway through a simulation | ✅ Use the intervention queue |
| You want to change a resident’s savings or stress level | ❌ Use Agent Studio, or `Controller.intervene` |
| You want to conduct a strictly reproducible comparative experiment | ⚠️ Use **configurations** for two groups; do not use the intervention queue (see [§5](#5-two-ways-to-change-configuration-vs-runtime-intervention)) |

---

## 1. Five-Minute Quickstart

```bash
python generative_city_sim.py dashboard --port 8766
# Open http://127.0.0.1:8766/console in the browser and switch to the "External Systems" tab
```

Three tabs from left to right: Monetary System / External Environment / External Services. Each has “Observe” on the left and “Edit” on the right.

If the observation area displays “Run a simulation before viewing this” across a large area the first time you open it, that is normal—the observation area reads the output from the previous run under `output/`, so there is nothing to read until you have run a simulation. Run one first:

```bash
python generative_city_sim.py run --sim-days 5
```

After the run finishes, return to the panel and click “Refresh Observations” in the lower-right corner.

### No Need to Memorize These Terms

Almost every metric and knob on the panel has a gray ? beside it. Hover over it to see a plain-language explanation—it explains what the number means and what happens if you change it, rather than repeating the title. For example:

| What You See | What Appears on Hover |
|---|---|
| Conservation drift | “How much does today’s total money differ from the starting amount? If this number is not 0, the program has a problem—money should only change hands, not appear or disappear from nowhere.” |
| Unemployment rate | “A macroeconomy indicator. It does not actually cause anyone to lose their job—the real determinant of layoffs is the ‘layoff probability’ at each stage. To make **a specific person** unemployed, use the ‘unemployment’ template under life events.” |
| Monthly tax threshold | “Monthly income below this amount is not taxed. China’s current threshold is 5,000 yuan. Raising it = a tax cut for everyone.” |
| Corporate pool ± | “Enter the amount to add or subtract, not the new total. Entering 50000 means injecting 50,000 into this pool…” |

Although the event severity bar, type badge, and service status column do not have ?, hovering over them with the mouse (the cursor changes to a question mark) also brings up a description. Keyboard users can also focus these tooltips with Tab.

Therefore, the sections below can be used as a reference manual—you do not need to read them in full for daily use.

---

## 2. Monetary System Panel

### 2.1 How to Read the Observation Area

The eight metrics at the top:

| Metric | Meaning | How to Tell It Is Abnormal |
|---|---|---|
| Cycle phase | Expansion / Peak / Contraction / Trough, rotating through four phases | — |
| Inflation rate (annualized) | `macro.inflation_rate`, clamped to 0.1%–15% | — |
| Unemployment rate | `macro.unemployment_rate`, clamped to 2%–20%. **Note that this is an updated number and does not actually make anyone unemployed**—the random layoff probability comes from `phase_effects.layoff_risk`; to make a specific person unemployed or change jobs, use the “unemployment”/“job change” life event templates (which overwrite `agent["job"]` itself; see [FEATURES](../FEATURES.md)) | — |
| Cumulative price index | Compounded daily starting from 1.0. **By default, this is display-only**: nothing in the ledger reads it (the documentation before 2026-10-03 says it affects the spending side, but that is not the code’s behavior). Once `economy.macro.inflation` is enabled, spending and rent are multiplied by it, and the inflation rate is determined by residents | When enabled, if wage growth is below 1, it will continuously erode real income |
| Total system money | All agent accounts + three sector pools | — |
| Conservation drift | Maximum absolute value of `system_total − initial_system_total` per day | **Any non-zero value is a bug**, not a setting |
| Gini coefficient | Calculated from liquid assets (checking + savings + investments) | Displays `—` when there are fewer than 2 people or the total is 0 |
| Agents with debt | Number of people with outstanding debt / total population | — |

Below are the sector pool balances. The three pools are counterparties to all fund flows: the corporate pool pays wages and collects consumer spending; the government pool collects taxes and pays medical insurance reimbursements; the banking pool settles investment gains and losses and issues loans. Pools may be negative—a negative corporate pool is the mirror image of net household saving, not an error.

Below that are two hand-drawn SVG curves: **Total system money** (which should be a horizontal line) and aggregate daily inflows and outflows.

Finally, there is the **intervention queue**: one list of pending interventions and another of executed interventions. The executed entry tells you which day it took effect and what it actually changed.

### 2.2 Edit Area: Interventions in the Running Monetary System

The form in the upper-right corner enqueues an intervention. Fields left blank are not changed.

- **Cycle phase**: Set `macro.phase` directly.
- **Inflation rate / unemployment rate**: Absolute values, not increments. Values outside the clamp range are truncated to the boundary.
- **Corporate pool / government pool / banking pool**: Enter the **increment or decrement** (positive to inject, negative to withdraw), not the target balance.
- **Effective day**: Leave blank = the next day boundary; enter N = the first day boundary on day N or later.
- **Notes**: For your reference only; recorded in `interventions.json`.

Capital injections also raise the conservation baseline (`initial_system_total`), so the daily audit will not mistakenly report your intentional capital injection as missing money; the cumulative injected amount is recorded separately in `intervention_injected_total` under `sectors.json`.

### 2.3 Edit Area: Configuration

The lower section contains the complete `CONFIG["economy"]` tree, with roughly 120 knobs: individual income tax brackets, social insurance contribution rates, Engel curves, consumption budget templates and income elasticities, portfolios and market common factors, credit, the macro cycle and stage-specific effects, shock probabilities, payment routing, acquaintance lending, and initial sector pool balances.

- Number → number input, Boolean → checkbox, string → text field;
- **lists are degraded to JSON text fields** (tax rate brackets, Engel curves, and weather weights all fall into this category), and entries that cannot be parsed are highlighted in red and block saving;
- Modified fields turn green and are counted, with “N unsaved configuration changes” displayed at the top;
- After saving, the bottom section tells you what was actually written and which keys were discarded.

> The upper limit of the final tax rate bracket is displayed as `"Infinity"` (a quoted string). This is intentional:
> `float("inf")` is a bare `Infinity` in JSON, and the browser will reject the entire response. When written back, it is restored to
> numeric infinity; directly editing this string is safe.

**Configuration changes are written to `dashboard_config.json`, runtime overrides are written to `config.py`, and they take effect on the next run—without affecting the current run.**

---

## 3. External Environment Panel

### 3.1 Observation Area

The environment generator produces four types of events each day (natural / economic / policy / technology), which enter each agent's context for the day. The panel reads `output/environment/timeline.jsonl`:

- Top: latest day, number of days generated, intraday tick count, average severity, and event counts by type;
- Below, the most recent 8 days are listed in reverse chronological order, with a one-sentence summary and several events for each day. Each event has a type badge, **severity bar** (turns red at ≥0.6), and **impact tags** (`mobility` / `stress` / `employment` …).

Severity is not decorative: it factors into `routine_change`'s schedule-change determination (weighted by `max(0, severity − severity_pivot)`), and high-severity events significantly increase the probability that an agent changes its plan for the day.

### 3.2 Editing Area

Three configuration trees:

- **`external_environment`**: generator core. `generator.mode` selects `llm` or rules; `generator.description` is the city context fed to the LLM; daily probability of each event type (`natural.daily_weather_chance`, `economic.macro_event_chance`, `political.daily_policy_chance`, `technology.daily_tech_chance`); weather states and weights; intraday emergency probability.
- **`environment`**: legacy environment events, retained for compatibility.
- **`policy_events`**: scheduled policy shocks, a JSON array with each item in the form `{"day": 2, "time": "10:00", "name": "...", "description": "..."}`. This is how a policy event is precisely delivered to a specific day and time, with its effects inferred by the LLM from the description.

Changes take effect on the next run. To add an event to the current run, use a life event (`life_events`) or `Controller.intervene("inject_life_event", ...)`.

---

## 4. External Services Panel

### 4.1 Connectivity Probe

It lists the places where the simulation needs to make outbound calls. Clicking "Probe Once" actually sends one `GET /health`:

| Status | Meaning |
|---|---|
| Reachable | HTTP 2xx |
| Unreachable | Cannot connect (with errno) |
| Abnormal | Connected, but the status code is incorrect |
| Disabled | `enabled: false` in the configuration; no request was sent |

Probes are on demand and do not poll in the background; the page displays "Not Probed" when opened.

Two targets:
- **External Environment Service** (`external_environment_service.base_url`)—moves environment generation into a separate process; start it with `python -m gaworld.apps.external_environment_server`.
- **Distributed Relay** (`distributed.relay.base_url`)—multi-machine communication; see [Complete Tutorial Section 11](TUTORIAL.en.md#11-distributed-relay-multi-machine-communication).

### 4.2 LLM Routing and External Information Sources

The model list is read-only—the provider configuration contains keys, so the panel neither displays nor allows them to be edited. What can be edited is the **routing**: `llm.routing.default` (default model) and `llm.routing.tasks` (task-specific override, e.g., assigning `schedule` separately to an inexpensive local model).

The news cache shows the number of entries and whether the file exists. Other editable service configurations include `external_rag` (number of items recalled for external information injection, cold start, continuous absorption during runtime), `news` (source list, cache policy, active retrieval `info_seek`), `environment_server`, and `distributed`.

> After changing the server-side configurations (`environment_server`, `distributed.server`), the service process must be restarted separately—
> they are not part of the simulation and will not reload merely because the configuration was saved.

---

## 5. Two Ways to "Change": Configuration vs. Runtime Intervention

This is the only part of this module that truly needs to be understood.

|  | Configuration | Intervention Queue |
|---|---|---|
| Where it is written | `dashboard_config.json` | `output/economy/interventions.json` |
| When it takes effect | **Next** run | **Next day boundary** during a run |
| Scope of impact | Initial conditions and rules for the entire simulation | One-time resetting of macro state / depositing money into the pool |
| Reproducibility | ✅ Same seed + same configuration = same result | ⚠️ Depends on when you clicked the button |
| Suitable for | Controlled experiments | Exploration, demonstrations, creating temporary shocks |

### 5.1 Why not directly edit `macro_state.json`

Because that file is an artifact of the run, not an input. The simulation uses `_init_macro_state(cfg)` in `on_simulation_start` to reconstruct the macrostate from configuration and never reads this file back—changing it will appear to take effect, but actually nothing happens.

Moreover, the Dashboard launches the simulation as a subprocess. The runtime economic state lives in that process's `context["extension_state"]`, which the web page cannot access. Therefore, there is only one usable channel: a file queue actively fetched by the running simulation at day boundaries. This follows the same pattern as the existing life-event queue.

### 5.2 Order of application

In `on_day_start`, interventions are ordered **after periodic advancement**:

```
_advance_macro_cycle(...)      # 先按周期规则漂移
_consume_interventions(...)    # 再把你设的值盖上去
```

This prevents values you set from being immediately multiplied away by periodic drift, so the panel displays them as set. However, there are two caveats: the day's price accumulation has already been completed during periodic advancement, so the inflation rate you set participates in accumulation starting the next day; and prices enter the ledger only when `economy.macro.inflation` is open—by default, it is merely a number. Under endogenous drivers (demand / phillips), the next day's inflation rate is recalculated by residents and overrides the value you set; to directly change prices, edit `cumulative_inflation`.

### 5.3 How conservation remains honest

Injecting funds into a sector pool = creating money out of thin air, changing the system's total. If nothing is done, the next day's conservation audit will report a nonzero drift—and drift means "money leaked somewhere; this is a bug." Therefore, injections will:

1. move the same amount in `initial_system_total` (the audit baseline moves with it, so drift remains 0);
2. record the cumulative injected amount in `runtime["intervention_injected_total"]` and persist it to `sectors.json`.

A deliberate injection is therefore recorded as an injection rather than disguised as normal activity.

### 5.4 Three pitfalls

- An intervention scheduled while the simulation is not running will not be lost. It will wait until the next run and take effect on day 1. To clear it, use the panel's "Clear Pending Interventions".
- **`reset` does not clear `output/economy/`** (it clears directories such as memory / logs / environment / visualization), so the queue survives a reset.
- Interventions are not included in controlled experiments. For an A/B test, use configuration: run two rounds, changing initial conditions such as `economy.macro.initial_inflation_rate` in the second round, or use `compare-event` for event controls.

---

## 6. A complete experiment: fiscal stimulus

Question: Will injecting 50,000 yuan into the government pool during a contraction change the wealth distribution through the consumption feedback loop?

```bash
# 1) Baseline: run for 20 days and record the results
python generative_city_sim.py run --sim-days 20
cp -r output/economy /tmp/econ_baseline
```

Open the panel's "Monetary System" and note the Gini coefficient, sector pool balances, and conservation drift (which should be 0).

```bash
# 2) Rerun it; once it is running, set up two interventions on the panel
python generative_city_sim.py run --sim-days 20
```

In the upper-right corner of the panel:

| Field | Value | Meaning |
|---|---|---|
| Cycle phase | contraction | Enters recession starting on day 5 |
| Effective date | 5 | |
| Notes | Recession begins | |

Click "Add to Intervention Queue". Then schedule a second intervention:

| Field | Value |
|---|---|
| Government pool ± | `50000` |
| Effective date | `8` |
| Notes | Fiscal stimulus |

After the run:

```bash
# 3) Comparison
python - <<'PY'
import csv
for tag, path in (("baseline", "/tmp/econ_baseline"), ("stimulus", "output/economy")):
    rows = list(csv.DictReader(open(f"{path}/wealth_snapshot.csv")))
    bal = sorted(float(r["balance"]) for r in rows)
    print(tag, "n=", len(bal), "total=", round(sum(bal), 2), "median=", bal[len(bal)//2])
PY
```

Three things to check on the panel:

1. Conservation drift is still 0 — the injection was recorded correctly and did not become leaked money;
2. `intervention_injected_total` = 50000 — an additional row labeled "Of which: cumulative manual injection" appears below the sector pool table;
3. The intervention queue's "Executed" section shows two entries, landing on day 5 and day 8 respectively.

> Reminder: this is not a rigorous controlled experiment—the interventions in the two rounds were triggered manually, so their timing cannot be reproduced. For a publication-quality
> controlled experiment, encode the stimulus in the configuration (for example, increase `economy.sectors.initial_government_balance`)
> or use `compare-event`.

---

## 7. API Quick Reference

Every action performed through the panel has a corresponding HTTP endpoint that can be called directly (`dashboard_server.py` forwards to `gaworld/apps/external_systems_api.py`).

```bash
BASE=http://127.0.0.1:8766

# Full observation (config + runtime of the three subsystems)
curl -s $BASE/api/external-systems/overview | python -m json.tool | head -40

# Connectivity probing
curl -s $BASE/api/external-systems/health

# View the intervention queue
curl -s $BASE/api/external-systems/interventions

# Change the configuration (only the whitelisted subtree is accepted; all other keys are discarded and reported in `dropped`)
curl -s -X POST $BASE/api/external-systems/config \
  -H 'Content-Type: application/json' \
  -d '{"config": {"economy": {"tax": {"monthly_exemption": 6000}}}}'

# Queue an intervention
curl -s -X POST $BASE/api/external-systems/interventions \
  -H 'Content-Type: application/json' \
  -d '{"macro": {"phase": "contraction", "inflation_rate": 0.09},
       "sector_delta": {"government": 50000},
       "day": 8, "note": "财政刺激"}'

# Clear pending interventions
curl -s -X POST $BASE/api/external-systems/interventions/cancel \
  -H 'Content-Type: application/json' -d '{"all": true}'
```

**Editable configuration subtrees** (all others are rejected):

| Panel | Subtree |
|---|---|
| Currency system | `economy` |
| External environment | `external_environment`、`environment`、`policy_events` |
| External services | `external_environment_service`、`environment_server`、`external_rag`、`news`、`distributed`、`llm.routing` |
| Public sector | `public_sector` |

Patches are **coerced to the types specified by the existing configuration**: `"0.09"` → `0.09`, `"false"` → `False`. Unrecognized keys are discarded directly and listed in the response’s `dropped`. Therefore, misspelling a key name will not silently add a field to the configuration that the simulation will never read.

---

## 8. Parameter Quick Reference

### Fields Available for Interventions

```json
{
  "day": 8,                    // 留空 = 下一个日边界
  "note": "财政刺激",
  "macro": {
    "phase": "contraction",           // expansion | peak | contraction | trough
    "phase_day_counter": 0,
    "phase_duration": 90,
    "inflation_rate": 0.09,           // 钳制 0.001–0.15
    "unemployment_rate": 0.12,        // 钳制 0.02–0.20
    "cumulative_inflation": 1.05,
    "industry_conditions": {"tech": 0.8}   // 每项钳制 0.5–1.5
  },
  "sector_delta": {"firms": 0, "government": 50000, "bank": 0}   // 增减量
}
```

### Frequently Modified Configuration Items

| Key | Purpose |
|---|---|
| `economy.tax.monthly_exemption` / `.brackets` | Tax threshold / tax rate table |
| `economy.social_insurance.*_rate` | Personal contribution rate for the five social insurance programs and housing fund |
| `economy.macro.initial_inflation_rate` / `.initial_unemployment_rate` | Initial macroeconomic values |
| `economy.macro.phase_effects.<阶段>.layoff_risk` | Monthly per-capita layoff probability at each stage (this is what actually makes people unemployed) |
| `economy.sectors.initial_*_balance` | Initial balances of the three sector pools |
| `economy.credit.credit_limit_months` / `.annual_interest_rate` | Credit limit / annual interest rate |
| `economy.routing.merchant_labor_share` | Proportion of consumption transferred to service-sector agents through the enterprise pool |
| `external_environment.generator.mode` | `llm` (stylistic flair, costs money) or rule |
| `external_environment.*.daily_*_chance` | Daily probabilities for the four event types |
| `policy_events` | Scheduled policy shocks |
| `llm.routing.default` / `.tasks` | Default model / task-specific override |

### Related Files

```
output/economy/
├── macro_state.json          最后一天的宏观状态（产物，仿真不回读）
├── sectors.json              部门池 + 守恒基准 + 人为注入累计
├── conservation_audit.csv    每日守恒审计（drift 应恒为 0）
├── daily_ledger.csv          每人每天的收支与余额
├── wealth_snapshot.csv       结束时的财富快照（基尼从这里算）
└── interventions.json        ← 干预队列（pending / applied）

output/environment/timeline.jsonl   每天的环境事件
dashboard_config.json               面板保存的配置覆盖
```

---

## 9. Frequently Asked Questions

What should I do if the panel shows “Unable to load”? First, check the browser console. This happened once historically: `economy.tax.brackets`’s final tier is `float("inf")`, and `json.dumps` outputs a raw `Infinity`, which the browser’s `JSON.parse` rejects for the entire response—the backend is working normally, but the page is completely blank. Such values are now transmitted as the string `"Infinity"`. If you add non-finite values to the configuration, be aware of the same pitfall.

The observation area remains empty. The observation area reads the output of the run before the last, stored under `output/`. There will be nothing to display if the simulation has never run; after running it, click “Refresh observations.” In addition, no economic files will be produced if `economy.enabled` is turned off.

“Discarded keys” is reported after saving. This means those keys do not exist in the currently effective configuration. Most likely, a key was misspelled, or you are using an old field that has been renamed. The panel only allows you to modify keys that already exist—this is intentional and prevents dead configuration entries that will never be read.

Scheduled interventions never run. There are three possible reasons: the simulation is not running (the intervention will wait until the next run); the effective date has not arrived; or `economy.enabled` is `false`—when the entire economic module is turned off, `on_day_start` returns early and does not consume the queue.

The conservation drift is not 0. If you have not injected funds into the sector pools, this is a genuine bug; please submit a report including `conservation_audit.csv`. If you injected funds but the baseline did not change, check whether `sectors.json` was manually edited while bypassing the panel.

You do not know what a certain knob does. Hover over the ? next to it. Its description is in the `HELP` table under `site/dashboard/external.js`; use the two-level lookup “full path → final key name”—so `economy.social_insurance.unemployment_rate` (social insurance contribution rate) and the macroeconomic unemployment rate will not be interpreted as the same thing. To add an explanation, add a row to that table.

I want to change a specific resident’s money, not the entire system. Use the financial panel in Agent Studio, or `POST /api/agents/{id}/finance`, or `sim.controller.intervene("set_agent_state", ...)`.

I changed the port for `environment_server`, but the service is still running on the old port. Saving the configuration does not restart the service process. Restart `python -m gaworld.apps.external_environment_server` yourself.

---

## 10. Public Sector Panel

The government under “Currency System” is merely a funding pool: taxes and social insurance flow in, while medical insurance reimbursements flow out. The public sector gives this pool a real government behind it—one that implements a set of policies that rewrite the public environment in which residents live.

### 10.1 Government and Policies

Each government is an entry in `CONFIG["public_sector"]["governments"]`: a name, a description of its governance, and a set of policies. All policies are grounded in rules that the simulation will actually execute:

| Policy | What it changes | Neutral value |
|---|---|---|
| `income_tax_exemption` | Personal income tax threshold → `economy.tax.monthly_exemption` | `null` (uses the economic settings) |
| `income_tax_rate_scale` | All tax rate brackets × multiplier (quick deductions scale accordingly, so the tax amount is exactly × the multiplier) | `1.0` |
| `social_insurance_rate_scale` | Pension / medical / unemployment personal contribution rates × multiplier (housing provident fund unchanged) | `1.0` |
| `medical_reimbursement` | Reimbursement percentage range for emergency medical care `[下限, 上限]` | `null` |
| `min_hourly_wage` | Minimum hourly wage → `economy.min_hourly_income` | `null` |
| `unemployment_benefit_daily` | Amount each unemployed resident receives from the government pool per day | `0` |
| `pension_daily` | Pension received by each retired resident per day | `0` |
| `basic_income_daily` | Unconditional payment received by each resident with an account per day | `0` |

Six governments are built in: Current System (all neutral, equivalent to being off), Welfare State, Small Government, Developmental, Austerity, and Basic Income Pilot. All can be edited directly; the panel’s “New Government” feature copies any government before you modify it.

All three types of transfer payments are **booked on both sides**: resident checking account + x, government pool − x, so the currency-conservation audit still passes. A negative government pool means a fiscal deficit. Taxes and social insurance enter the pool during monthly settlements every 30 days, so the balance curve is sawtooth-shaped.

For residents: each person reads a governance brief on their first perception of each day (along with the subsidy they last received); when the government changes, everyone learns at their next perception that “X has taken office.” Turn off this message with `announce: false`; the policies still take effect.

### 10.2 Three Ways to Change the Government

| Method | Where | When it takes effect |
|---|---|---|
| Who governs the next run | “Set as Governing Government” in the editor (check “Enable Public Sector”) | At the start of the next run |
| Change governments by day during a run | `public_sector.schedule` in the configuration, e.g. `[{"day": 30, "government": "welfare", "note": "换届选举"}]` | At the start of that day |
| Immediately change governments in a running simulation | “Change Government Now” in the editor | On the next tick (via the kernel intervention queue `public_sector.set_government`) |

A government change always rederives the configuration from the economic settings at the start of the run rather than layering it on top of the previous government: Welfare State → Small Government → Welfare State produces a final government identical to the first. Only runs launched with the public sector enabled can change governments midway through.

If a government name is misspelled (in `government` or `schedule`), the simulation will not start—it quietly switches to a different government and completes the entire run, which is worse than an error.

### 10.3 Observation Area

- **Current Government**: name, description, policy highlights, and the original text of the brief read by residents.
- **Government Comparison**: one policy per row and one government per column, with ★ marking the selected governing government.
- **Fiscal and Transfer Payments**: daily transfer payments and government pool balances from the most recent run (`output/records/public_sector.daily.jsonl`), along with government change records (`public_sector.change.jsonl`). Both tables accumulate across runs, but the panel displays only the latest run.
- **This run's policies and announcements**: the policies promulgated during the run (what changed, and which economic settings moved) and the announcements sent (how many residents read them).

### 10.4 Promulgating a Policy and Broadcasting

A government can do more than change hands: while the city is running right now it can do two things.

**Promulgate a policy** (“Promulgate a policy” in the editor): pick a policy, give it a new value, promulgate. What changes is that policy of the government in office, and the economic rules are re-derived from the run's base—so the residents' environment changes at once (income-tax threshold, tax load, social-insurance contributions, medical reimbursement, minimum wage, and the three daily transfers) instead of stacking on the last policy. The panel records which settings the decree moved (`economy.min_hourly_income 12 → 18`).

> An empty new value puts the lever back to neutral (`null` means “inherit the economy's setting”, a multiplier of 1 means the baseline, a transfer of 0 is not paid). The value is clamped to the lever's allowed range, and a lever that does not exist is refused in the panel, before it can reach the run.

**Broadcast** (“Government announcement” in the editor): one sentence to every resident. Each of them reads it once, at their next perception, as “市政府公告: …”; the panel counts the residents who have read it (“read by 42/50 residents”). Ticking “Also broadcast it to every resident” on a decree sends the decree and the announcement together. An announcement is not affected by the `announce` setting: the daily brief can be switched off, but an announcement you send explicitly always gets through.

Both travel through the kernel intervention queue (`public_sector.decree` / `public_sector.broadcast`) and are executed by the simulation itself at the next tick, so only a run launched with the public sector enabled can take them.

The records land in `output/records/public_sector.decree.jsonl` and `public_sector.broadcast.jsonl`, next to the rest of that run's records.

### 10.5 API

```bash
# Create a new government (copy policies from welfare)
curl -s -X POST $BASE/api/external-systems/public/governments \
  -H 'Content-Type: application/json' \
  -d '{"id": "green_city", "name": "绿色政府", "base": "welfare"}'

# Delete the government created in the panel (built-in governments cannot be deleted)
curl -s -X POST $BASE/api/external-systems/public/governments/delete \
  -H 'Content-Type: application/json' -d '{"id": "green_city"}'

# Who will govern the next run
curl -s -X POST $BASE/api/external-systems/config \
  -H 'Content-Type: application/json' \
  -d '{"config": {"public_sector": {"enabled": true, "government": "welfare"}}}'

# Immediately change the government of the running simulation (202; 409 if no simulation is running or the public sector is not enabled)
curl -s -X POST $BASE/api/external-systems/public/switch \
  -H 'Content-Type: application/json' -d '{"government": "austerity", "note": "选举"}'

# Promulgate a policy into the running simulation (202; the value is checked before it is queued, an unknown lever is a 400)
curl -s -X POST $BASE/api/external-systems/public/decree \
  -H 'Content-Type: application/json' \
  -d '{"lever": "min_hourly_wage", "value": 18, "note": "上调最低工资", "broadcast": true}'

# Broadcast an announcement to every resident (202)
curl -s -X POST $BASE/api/external-systems/public/broadcast \
  -H 'Content-Type: application/json' -d '{"message": "明日起最低时薪上调到 18 元。"}'
```

---

## Reading city indicators

Open **Replay & Analysis → Detailed analysis → City indicators**, choose a run and select an observation day. The panel reads that run’s replay. Daily settlements capture the final resident states. Fast-forward periods have no trip observations. Older replays support a well-being estimate from the last resident frame of each day. Traffic scoring requires a free-flow baseline for every recorded departure.

| Indicator | Measurement |
| --- | --- |
| Traffic flow | Total free-flow minutes divided by total simulated trip minutes, multiplied by 100. Each departure counts once. |
| Resident well-being | Mean of 50 × (emotion + 1 − stress), one score per resident. The share below 40 is shown separately. |
| Economic development | Equal weights for employment among the labour force, real disposable income per person-day and real consumption per person-day. The first observation with three positive components sets the base of 100. The simulation price index deflates amounts when it affects the ledger. |
| Rent burden | Median household ratio of paid rent to disposable income among identified renters. Households with non-positive income are counted separately. |
| Community aid | Share of residents requesting a friend loan who received a payment at settlement, including partial payments. |
| Income distribution | Share of recorded disposable income received by the bottom 40% of residents with accounts. A fractional boundary resident preserves the 40% cutoff in small populations. |
| Social equity (district access gap) | For each service, compare 30-minute access rates among home districts with observed demand. Report the largest within-service gap in percentage points. Expand the counts to distinguish equally low access from equally high access. Each resident counts once per service per day. At least two known districts must be represented for the same service. |
| Social equity (income groups) | Rank all residents with a current settlement by cumulative personal disposable income in the current economic window. Residents at or below the nearest-rank 40th percentile form the low-income group, including ties. For each service, compare the share of residents with observed demand who can reach it in 30 minutes. The gap is the other group’s rate minus the low-income rate in percentage points. Missing income is counted separately. A gap requires demand in both groups. |

Economic, rent and income distribution measures accumulate within windows of up to 30 consecutive simulated days from the first settlement. Each weekly trend row shows the last available economic observation in that week. The world’s records directory also contains `city.indicators.jsonl`, with each observation tagged by run ID.

The scenario panel measures 30-minute service access for residents with explicit medical, school or administrative activities. Select a known disaster onset day to measure recovery separately for commutes, employment and stress. The preceding seven consecutive days establish the maximum baseline commute and stress and the minimum employment. A measure recovers on its first day back within its threshold. Zero days means the onset-day measure was within the threshold. Missing records, no identified demand and ongoing disruption have separate displays.

## Related Documentation

- [Full Tutorial](TUTORIAL.en.md) ([§5.2 Economic Simulation](TUTORIAL.en.md#52-economic-simulation) · [§12.3 External Systems Observatory](TUTORIAL.en.md#123-external-systems-observatory))
- [Discussion Minutes on Economic/Monetary System Improvements](../proposals/2026-07-04-currency-system-panel.md)—The origins and evolution of department pools, conservation, credit, and common market factors
- [Group Simulation Tutorial](GROUP_SIMULATION_TUTORIAL.en.md) · [Project Structure](../reference/PROJECT_STRUCTURE.md)
- [Parallel Worlds Tutorial](PARALLEL_WORLDS_TUTORIAL.en.md) (use this when conducting strictly reproducible controlled experiments rather than an intervention cohort)
- Tests: `tests/test_dashboard_external_systems.py`, `tests/test_public_sector.py`, `site/dashboard/external.test.js`
