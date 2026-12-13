# External Systems Tutorial
> **Type**: Tutorial | **Status**: ✅ Available | **Updated**: 2026-12-13 | [Documentation Index](../README.en.md)
> English | [中文](EXTERNAL_SYSTEMS_TUTORIAL.md)

> Follow the flow of money, inspect environmental events and check services. Schedule a government change and see which policies took effect.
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
- [10. Government and policy (formerly Public sector)](#10-public-sector-panel)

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
| **Government and policy** | Choose a government, schedule changes, adjust taxes and benefits, and check finances, public opinion and elections | `gaworld/public_sector/`, `CONFIG["public_sector"]` (see [§10](#10-public-sector-panel)) |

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

The four tabs cover currency, the environment, services and government policy. To schedule a change of government, look up “government” in the console’s quick search and follow [section 10](#10-public-sector-panel).

Open Services directly at `/console#external?tab=services` or `/site/dashboard/external.html?tab=services`.
The four tabs use `currency`, `environment`, `services` and `public`, respectively.

When accounts are enabled, members have read-only access. Administrators save settings and create or delete governments in the active world. Check the selected world before editing. The command-line examples below use the default world.

If the observation area displays “Run a simulation before viewing this” across a large area the first time you open it, that is normal—the observation area reads the output from the previous run under `output/`, so there is nothing to read until you have run a simulation. Run one first:

```bash
python generative_city_sim.py run --sim-days 5
```

After the run, click **Refresh** at the top of the page. Each panel keeps its drafts when you refresh observations or switch tabs. **Saving configuration applies only to the current panel.** Closing or reloading the whole page discards unsaved drafts.

### No Need to Memorize These Terms

Almost every metric and knob on the panel has a gray ? beside it. Hover over it to see a plain-language explanation—it explains what the number means and what happens if you change it, rather than repeating the title. For example:

| What You See | What Appears on Hover |
|---|---|
| Conservation drift | The difference between total money and the adjusted baseline. The audit passes when the absolute difference is below 0.01 in every row checked, up to the latest 120 rows. |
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
| Conservation drift | Maximum absolute value of `system_total − initial_system_total` in the latest 120 audit rows, or all rows if fewer | Check any value of 0.01 or more. No verdict is available without records |
| Gini coefficient | Calculated from liquid assets (checking + savings + investments) | Displays `—` when there are fewer than 2 people or the total is 0 |
| Agents with debt | Number of people with outstanding debt / total population | — |

Below are the sector pool balances. The three pools are counterparties to all fund flows: the corporate pool pays wages and collects consumer spending; the government pool collects taxes and pays medical insurance reimbursements; the banking pool settles investment gains and losses and issues loans. Pools may be negative—a negative corporate pool is the mirror image of net household saving, not an error.

The charts show total money and daily aggregate income and expenses. Injecting or withdrawing funds from a sector pool changes total money.

In the **intervention queue**, find a pending intervention by ID to cancel it individually. Clearing all pending entries requires confirmation. Executed entries show the day they took effect and what changed. Clearing the queue leaves executed changes in place.

### 2.2 Edit Area: Interventions in the Running Monetary System

In the intervention form, fill in only the fields you want to change.

- **Cycle phase**: Set `macro.phase` directly.
- **Inflation rate / unemployment rate**: Absolute values, not increments. Values outside the clamp range are truncated to the boundary.
- **Corporate pool / government pool / banking pool**: Enter the **increment or decrement** (positive to inject, negative to withdraw), not the target balance.
- Leave the **effective day** blank for the next day boundary. Enter a positive integer N for the first day boundary on or after day N.
- **Notes**: For your reference only; recorded in `interventions.json`.

Capital injections also raise the conservation baseline (`initial_system_total`), so the daily audit will not mistakenly report your intentional capital injection as missing money; the cumulative injected amount is recorded separately in `intervention_injected_total` under `sectors.json`.

### 2.3 Edit Area: Configuration

The lower section contains the complete `CONFIG["economy"]` tree, with roughly 120 knobs: individual income tax brackets, social insurance contribution rates, Engel curves, consumption budget templates and income elasticities, portfolios and market common factors, credit, the macro cycle and stage-specific effects, shock probabilities, payment routing, acquaintance lending, and initial sector pool balances.

1. Search by field name or path, such as “Monthly exemption” or `economy.tax.monthly_exemption`.
2. Enter the new value. Edit lists such as tax brackets as JSON. Fix any JSON errors before saving.
3. Filter to changed fields and review the current panel before saving. Check the result for discarded keys.

> The upper limit of the final tax rate bracket is displayed as `"Infinity"` (a quoted string). This is intentional:
> `float("inf")` is a bare `Infinity` in JSON, and the browser will reject the entire response. When written back, it is restored to
> numeric infinity; directly editing this string is safe.

**Simulation settings take effect on the next run.** The default world stores overrides in `dashboard_config.json`. A separate world writes to `output/worlds/<id>/config.json`. Changes there affect only that world.

---

## 3. External Environment Panel

### 3.1 Observation Area

The environment generator produces four types of events each day (natural / economic / policy / technology), which enter each agent's context for the day. The panel reads `output/environment/timeline.jsonl`:

- Top: latest day, number of days generated, intraday tick count, average severity, and event counts by type;
- Below, the most recent 8 days are listed in reverse chronological order, with a one-sentence summary and several events for each day. Each event has a type badge, **severity bar** (turns red at ≥0.6), and **impact tags** (`mobility` / `stress` / `employment` …).

Filter the latest eight days by event type, severity of at least 0.6, or both. The summary above still covers all recorded days.

Severity is not decorative: it factors into `routine_change`'s schedule-change determination (weighted by `max(0, severity − severity_pivot)`), and high-severity events significantly increase the probability that an agent changes its plan for the day.

### 3.2 Editing Area

The panel has four groups of settings.

- **`external_environment`**: generator core. `generator.mode` selects `llm` or rules; `generator.description` is the city context fed to the LLM; daily probability of each event type (`natural.daily_weather_chance`, `economic.macro_event_chance`, `political.daily_policy_chance`, `technology.daily_tech_chance`); weather states and weights; intraday emergency probability.
- **`environment`**: legacy environment events, retained for compatibility.
- **`policy_events`**: scheduled policy shocks, a JSON array with each item in the form `{"day": 2, "time": "10:00", "name": "...", "description": "..."}`. This is how a policy event is precisely delivered to a specific day and time, with its effects inferred by the LLM from the description.
- **`work_technology`** controls the launch day, eligible industry and adoption probability of new workplace technology.

Changes take effect on the next run. To add an event to the current run, use a life event (`life_events`) or `Controller.intervene("inject_life_event", ...)`.

---

## 4. External Services Panel

### 4.1 Connectivity Probe

Click **Probe once** to send a `GET /health` request to each enabled service with a valid address. The server probes the active world’s **saved addresses**. Save any address changes before probing again. Refreshing observations does not send probes.

| Status | Meaning |
|---|---|
| `ok` | Received an HTTP 2xx response |
| `error` | Received a non-2xx response. Check the HTTP status code |
| `down` | Connection failed or timed out |
| `invalid` | The address is invalid. No request was sent |
| `disabled` | The configuration sets `enabled: false`. No request was sent |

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

The table uses the currency system as its example. Government changes, decrees and announcements use a separate kernel queue. See [section 10](#10-public-sector-panel) for timing.

|  | Configuration | Intervention Queue |
|---|---|---|
| Where it is written | Configuration file for the active world (see §2.3) | `interventions.json` in the active world’s economy output directory |
| When it takes effect | **Next run** | First day boundary on or after the specified day, or the next boundary if blank |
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

A deposit into or withdrawal from a sector pool changes the money stock and the audit baseline (`initial_system_total`) by the same amount. The intervention itself therefore adds no drift. Check `intervention_injected_total` in `sectors.json` for the cumulative net injection.

### 5.4 Three pitfalls

- An intervention queued while the simulation is idle waits for the next run. The economy module processes it according to its effective day.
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

Open **Currency** and record the Gini coefficient, sector balances and conservation audit result.

```bash
# 2) Rerun it; once it is running, set up two interventions on the panel
python generative_city_sim.py run --sim-days 20
```

Enter the first intervention in the form.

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

1. Check whether the audit passes. Maximum absolute drift must be below 0.01 across the most recent 120 rows, or all rows if fewer.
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

# Full observation (config + runtime of the four subsystems)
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

# Cancel one pending item. Replace the sample id with its actual queue id.
curl -s -X POST $BASE/api/external-systems/interventions/cancel \
  -H 'Content-Type: application/json' -d '{"id": "iv-12345678"}'

# Clear all pending interventions immediately through the API
curl -s -X POST $BASE/api/external-systems/interventions/cancel \
  -H 'Content-Type: application/json' -d '{"all": true}'
```

**Editable configuration subtrees** (all others are rejected):

| Panel | Subtree |
|---|---|
| Currency system | `economy` |
| External environment | `external_environment`, `environment`, `policy_events`, `work_technology` |
| External services | `external_environment_service`、`environment_server`、`external_rag`、`news`、`distributed`、`llm.routing` |
| Government and policy | `public_sector` |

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
├── macro_state.json          Final macroeconomic state
├── sectors.json              Sector pools, audit baseline and cumulative net injection
├── conservation_audit.csv    Daily audits (the panel reads up to the latest 120 rows)
├── daily_ledger.csv          Daily income, expenses and balances per resident
├── wealth_snapshot.csv       Final wealth snapshot used for the Gini coefficient
└── interventions.json        Pending and executed interventions

output/environment/timeline.jsonl   Daily environmental events
dashboard_config.json               Default world overrides
output/worlds/<id>/config.json      Individual world overrides
```

---

## 9. Frequently Asked Questions

What should I do if the panel shows “Unable to load”? First, check the browser console. This happened once historically: `economy.tax.brackets`’s final tier is `float("inf")`, and `json.dumps` outputs a raw `Infinity`, which the browser’s `JSON.parse` rejects for the entire response—the backend is working normally, but the page is completely blank. Such values are now transmitted as the string `"Infinity"`. If you add non-finite values to the configuration, be aware of the same pitfall.

**The observation area remains empty.** Run a simulation in the current world and click **Refresh** to load its latest output. When `economy.enabled` is off, the run produces no economic records.

“Discarded keys” is reported after saving. This means those keys do not exist in the currently effective configuration. Most likely, a key was misspelled, or you are using an old field that has been renamed. The panel only allows you to modify keys that already exist—this is intentional and prevents dead configuration entries that will never be read.

Scheduled interventions never run. There are three possible reasons: the simulation is not running (the intervention will wait until the next run); the effective date has not arrived; or `economy.enabled` is `false`—when the entire economic module is turned off, `on_day_start` returns early and does not consume the queue.

**The conservation audit failed.** Find rows in `conservation_audit.csv` where the absolute value of `drift` is 0.01 or higher. Check that day’s sector changes and audit baseline. Include the file when reporting an unexplained discrepancy.

**How do I distinguish similar fields?** Check the path and the help icon. For example, `economy.social_insurance.unemployment_rate` sets the employee’s unemployment insurance contribution rate. The macroeconomic unemployment rate at launch comes from `economy.macro.initial_unemployment_rate`.

I want to change a specific resident’s money, not the entire system. Use the financial panel in Agent Studio, or `POST /api/agents/{id}/finance`, or `sim.controller.intervene("set_agent_state", ...)`.

I changed the port for `environment_server`, but the service is still running on the old port. Saving the configuration does not restart the service process. Restart `python -m gaworld.apps.external_environment_server` yourself.

---

## 10. Public Sector Panel

Open **External → Government and policy** (formerly **Public sector**), use the console’s quick search for “government” or go to `/console#external?tab=public`.

**Try a change on day 3.** For this example, run the simulation in daily steps for at least five days.

1. In the next-run settings, check **Enable the public sector** and choose the status quo (`baseline`) as the starting government.
2. Add a change on day `3` and choose the welfare government (`welfare`). Optionally add a note such as “Raise pension benefits”. Use positive whole days, with one change per day. The preview sorts entries by day. You can remove any entry before saving.
3. In the government profiles, review or edit the daily pension for `welfare`. To keep the original policy, use **New government** to make a copy first, then select the copy for day 3.
4. Check the preview and save the settings for the next run. Enable economic settlement if you want to verify payments, then start the simulation.
5. Refresh observations, find the change on day 3 and compare the policy targets, effective values and pension spending. Pension spending can be zero if no eligible retirees are registered.

**National minimums.** The preview uses the higher of the local rate and the national minimum for each of unemployment benefits, pensions and basic income. For example, a national daily pension minimum of 100 yuan raises a local rate of 80 to 100 in the preview. Each run fixes national standards at launch. They apply across changes of government and decrees. An active national standard enables the public sector even if the local switch is off. See [Country membership and governance](CITY_TUTORIAL.en.md#country-membership-and-governance) to publish or withdraw a standard.

### 10.1 Policies in a government profile

Each entry in `CONFIG["public_sector"]["governments"]` has its own name, description and policies.

| Policy | What it changes | Neutral value |
|---|---|---|
| `income_tax_exemption` | Personal income tax threshold → `economy.tax.monthly_exemption` | `null` (uses the economic settings) |
| `income_tax_rate_scale` | All tax rate brackets × multiplier (quick deductions scale accordingly, so the tax amount is exactly × the multiplier) | `1.0` |
| `social_insurance_rate_scale` | Pension / medical / unemployment personal contribution rates × multiplier (housing provident fund unchanged) | `1.0` |
| `medical_reimbursement` | Reimbursement percentage range for emergency medical care `[lower, upper]` | `null` |
| `min_hourly_wage` | Minimum hourly wage → `economy.min_hourly_income` | `null` |
| `unemployment_benefit_daily` | Amount each unemployed resident receives from the government pool per day | `0` |
| `pension_daily` | Pension received by each retired resident per day | `0` |
| `basic_income_daily` | Daily basic income, regardless of employment or retirement status | `0` |

The six built-in profiles are Status quo, Welfare, Minimal, Developmental, Austerity and Basic income. The default status quo follows the economic settings and any national minimums.

Click a government name in the comparison table to select the starting government. Clearing a policy field in a profile restores its neutral value. Fill in both reimbursement limits or clear both.

Administrators can delete a government created in the active world once it is no longer selected or scheduled. Built-in profiles and governments inherited from the default configuration cannot be deleted in a separate world.

Transfers move funds from the government pool to residents’ accounts. Eligibility, registration, commitments and fiscal conditions can affect actual payments. A negative pool balance indicates debt. Check the fiscal records for income and spending in a given period. With `announce` enabled, residents receive a brief at their first perception each day. Policies remain in effect when briefs are off.

### 10.2 When a change takes effect

| Action | Timing |
|---|---|
| Save the starting government | At the start of the next run |
| Schedule a change for the next run | At the start of the specified day. If fast-forward skips that day, the change takes effect at the first period start after it |
| Select **Switch now** during a run | The simulation processes the queued `public_sector.set_government` request on the next tick |

The simulation recalculates economic rules from the opening economic settings and the new government’s policies. Tax, social insurance, reimbursement and minimum wage rules can phase in gradually. Daily transfers depend on eligibility and registration.

### 10.3 Checking the simulation records

The next-run settings control future plans. The records show the latest simulation in this world with government data. Editing a plan leaves past government changes and payments intact. For long runs, remember that transfer totals cover only the latest 120 settlements.

The panel flags older records without run IDs because they may span multiple runs. If a policy snapshot is missing, the brief uses the current government profile and recorded decrees. Missing settlement targets appear as “—”.

| Question | What to check |
|---|---|
| Who governed and when? | Check the day, government and reason for each change. Scheduled appointments and elections are separate mechanisms |
| How far has a policy progressed? | Compare targets and effective values from the same settlement. A gap can reflect the implementation delay or rate |
| How much did the government pay? | Check revenue, spending, debt and the government pool balance. Each program lists the recipient count and amount paid at the latest settlement, plus the total for the displayed period |
| How did simulated residents respond? | With the opinion module enabled, check support, trust and common grievances |
| What happened in elections? | Check each candidate’s vote count and the recorded winner. Weighted votes determine the result. Commitment events show promises made, inherited or broken |
| Which interventions went through? | Review executed decrees, changes in policy values and announcement delivery counts |

Opinion and elections are optional. To hold elections at the end of each term, enable the elections module and set `elections_mode` to `scheduled`. Missing data provides no evidence of zero votes or zero support. The results describe the simulated residents in this run.

### 10.4 Actions during a run

These actions require a running simulation with the public sector enabled. The simulation processes queued requests on the next tick. Refresh the records to check what happened.

- **Switch now** changes the government for this run. To start the next run with the same government, save it separately in the next-run settings.
- **Promulgate a policy** updates a policy of the government in office. For example, after raising the minimum hourly wage to 18 yuan, check the change to `min_hourly_income` in the decree record. A fiscal freeze can block new decrees.
- **Government announcement** delivers a message once to each resident at their next perception. You can also broadcast a decree when you issue it. Announcements still work when daily briefs are off.

When issuing a decree, enter a finite number within the policy’s allowed range. For medical reimbursement, enter both limits, for example 0.7 and 0.95, with `0 ≤ lower ≤ upper ≤ 1`. Leaving the field blank (both fields for reimbursement) restores the neutral value in §10.1.

### 10.5 API

Call `GET /api/external-systems/overview` for the starting configuration in `public.config.public_sector` and the latest government run ID (`run`) with its records in `public.runtime`. The separate `fiscal`, `metrics`, `opinion`, `elections` and `commitments` endpoints under `/api/external-systems/public/` can return records from multiple runs. Filter by `run` before combining them.

```bash
BASE=http://127.0.0.1:8766

# Create a new government (copy policies from welfare)
curl -s -X POST $BASE/api/external-systems/public/governments \
  -H 'Content-Type: application/json' \
  -d '{"id": "green_city", "name": "绿色政府", "base": "welfare"}'

# Delete the government created in the panel (built-in governments cannot be deleted)
curl -s -X POST $BASE/api/external-systems/public/governments/delete \
  -H 'Content-Type: application/json' -d '{"id": "green_city"}'

# Start with baseline, switch to welfare on day 3 (replaces the entire schedule)
curl -s -X POST $BASE/api/external-systems/config \
  -H 'Content-Type: application/json' \
  -d '{"config": {"public_sector": {"enabled": true, "government": "baseline",
        "schedule": [{"day": 3, "government": "welfare", "note": "Raise pension benefits"}]}}}'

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
