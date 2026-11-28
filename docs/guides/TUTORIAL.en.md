# GAWorld Complete Tutorial

> **Type**: Tutorial | **Status**: ✅ Available | **Updated**: 2026-10-05 | [Documentation Index](../README.en.md)
> English | [中文](TUTORIAL.en.md)

>
> This is GAWorld's **only complete tutorial**, and it is self-contained in a single file. To find other documentation, see the [Documentation Index](../README.en.md);
> For thematic tutorials beyond this tutorial, see the [Related Tutorial Index](#related-tutorial-index) at the end.
>
> - **Sections 1–3**: Quick Start (install dependencies → configure LLM → run your first simulation)
> - **Sections 4–13**: Detailed explanations of core concepts and features—existing features (Section 5), physical environment perception and reactive replanning (6),
> reusable Skill library (7), real-world task system (8), event comparison experiments (9), interviews and RAG (10),
> distributed relay multi-machine communication (11), Dashboard guide (12), large-scale populations (13)
> - **Sections 14–18**: Complete configuration table, output file map, FAQ, command quick reference, and microkernel plugin architecture

---

## Table of Contents

1. [What Is GAWorld?](#1-what-is-gaworld)
2. [Installation and LLM Configuration](#2-installation-and-llm-configuration)
3. [Run Your First Simulation in 5 Minutes](#3-complete-your-first-simulation-in-5-minutes)
    - [3.1 Long-Duration Fast-Forward: Run 10 / 60 / 600 Days](#31-long-term-fast-forward-run-10--60--600-days)
    - [3.2 Large-Span Simulation: Using "Months" and "Years" as Time Units](#32-large-scale-simulation-using-month-and-year-as-time-units)
4. [Core Concepts: Agents and the Simulation Loop](#4-core-concepts-agents-and-the-simulation-loop)
5. [Detailed Explanation of Existing Features](#5-detailed-overview-of-existing-features)
    - [5.7 Family and Household](#57-families-and-households)
    - [5.8 Big Five Personality](#58-big-five-personality)
    - [5.9 Leaving the City: Business Trips / Visiting Relatives / Travel](#59-leaving-the-city-business-trips--visiting-relatives--travel)
6. [New Feature 1: Physical Environment Perception and Reactive Replanning](#6-new-feature-1-physical-environment-perception-and-reactive-replanning)
7. [New Feature 2: Reusable Skill Library](#7-new-feature-two-reusable-skill-library)
8. [New Feature 3: Real-World Task System](#8-new-feature-three-real-world-task-system)
9. [Event Comparison Experiments](#9-event-comparison-experiment)
    - [9.1 Parallel Worlds: Two or More Branches](#91-parallel-worlds-two-or-more-branches)
10. [Interviews and RAG Injection](#10-interviews-and-rag-injection)
    - [10.1 Group Interviews: Ask a Group of People at Once](#101-group-interviews-asking-a-group-at-once)
11. [Distributed Relay: Multi-Machine Communication](#11-distributed-relay-multi-machine-communication)
12. [Dashboard User Guide](#12-dashboard-user-guide)
    - [12.1 Agent Studio (Single-Agent Builder/Viewer)](#121-agent-studio-single-agent-builderviewer)
    - [12.2 Population Studio (Population Generation and Group Simulation)](#122-population-studio-population-generation-and-group-simulation)
    - [12.3 External Systems Observatory (Currency / Environment / External Services)](#123-external-systems-observatory)
    - [12.4 Parallel Worlds Workbench](#124-parallel-worlds-laboratory)
    - [12.5 Family: Dashboard Cards and Workbench Editor Panel](#125-family-dashboard-card-and-workbench-editor-panel)
    - [12.6 Group Interview Panel](#126-group-interview-panel)
13. [Large-Scale Populations: Population Synthesis and Group Simulation](#13-large-scale-populations-population-synthesis-and-group-simulation)
14. [Complete Configuration and Switches Table](#14-configuration-and-switches-overview)
15. [Output File Map](#15-output-file-map)
16. [Frequently Asked Questions](#16-frequently-asked-questions)
17. [Command Quick Reference](#17-command-quick-reference)
18. [Microkernel Plugin Architecture: Extending GAWorld](#18-microkernel-plugin-architecture-extending-gaworld)

---

## 1. What Is GAWorld?

GAWorld (Generative Agent World) is a **generative multi-agent simulation system for urban social behavior experiments**. It combines persona profiles, long-term memory, social influence, environmental disturbances, policy events, economic conditions, map movement, lightweight platform intervention evaluations, and LLM decision-making into a **reproducible, comparable, and extensible** simulation workflow.

In one sentence: let a group of virtual urban residents "live" on your computer for a number of days—each with a job, social life, finances, emotions, habits, and memories—then use experiments to observe social phenomena.

Use Cases:

| Scenario | Description |
|------|------|
| Urban policy simulation | Effects of policies such as traffic restrictions, housing subsidies, and healthcare reform on resident behavior |
| Social behavior research | Information/misinformation dissemination, emotional contagion, polarization, and social network evolution |
| Agent memory experiments | Effects of long-term memory and habit formation on behavioral consistency |
| AI / complex systems education | Demonstrating how multi-agent systems give rise to complex social phenomena |

There is already a set of established experimental programs and papers under `docs/proposals/` (memory consistency, misinformation dissemination, polarization, macroeconomics, network evolution, travel behavior, etc.) that can serve as design references.

---

## 2. Installation and LLM Configuration

### 2.1 Environment Requirements

| Item | Requirement |
|------|------|
| Python | **Recommended ≥ 3.11** (3.10 can run the main workflow, but the full test suite depends on a few features introduced in 3.11) |
| Operating system | macOS / Linux / Windows |
| Memory | 16GB or more recommended |
| Network | Access to cloud LLM APIs; local Ollama can be used offline |

### 2.2 Installation

```bash
pip install -r requirements.txt
python generative_city_sim.py --help   # Seeing the help message means the installation was successful.
```

### 2.3 LLM Configuration (Required)

GAWorld requires at least one available LLM Provider; choose one of the following:

**① OpenAI-compatible (cloud)**

```bash
export OPENAI_API_KEY="your_key_here"
```

**② Anthropic-compatible (cloud / proxy)**

```bash
export ANTHROPIC_API_KEY="your_key_here"
# China-region Minimax’s Anthropic-compatible interface:
export ANTHROPIC_BASE_URL="https://api.minimaxi.com/anthropic"
export MINIMAX_API_KEY="your_key_here"   # or ANTHROPIC_AUTH_TOKEN
```

**③ Local Ollama (offline)**

```bash
brew install ollama        # macOS
ollama pull qwen2.5
ollama serve               # default port 11434
```

Then, in `config.py`, point `llm.routing.default` to the provider you have configured (such as `openai_gpt` / `ollama_qwen`). You can also use `llm.routing.tasks` to specify different models for different tasks (planning / reflection, etc.).

---

## 3. Complete Your First Simulation in 5 Minutes

```bash
pip install -r requirements.txt
export OPENAI_API_KEY="your_key_here"
python generative_city_sim.py run
```

Terminal output during the run (default `simple` mode, approximately 4 lines per tick):

```
── [李泽宇 @ 09:30] 上午工作 ──
Loc: 互联网公司
Act: 推进最重要的一项任务
Refl: 感受：情绪有一点波动；教训：下次要更早判断状态和代价；后续倾向：更偏向省力或稳妥
```

To view all fields (perception / plans / memory retrieval / needs status), switch to detailed mode:

```bash
GAWORLD_LOG_MODE=verbose python generative_city_sim.py run
GAWORLD_LOG_LEVEL=DEBUG  python generative_city_sim.py run   # Includes token counts and latency
```

After the run, view `output/`:

```
output/
├── logs/           运行日志（run.log 为完整结构化日志）
├── memory/         智能体记忆、成长进度、向量库
├── state/          状态时间序列 CSV
├── economy/        账本、财富快照、宏观状态、部门池与守恒审计
├── environment/    环境事件时间线
├── intervention/   PolicySim 风格干预指标
├── network/        社交网络图
├── work/           真实工作产物（启用后）
└── visualization/  轨迹回放数据
```

If you have changed key configuration (especially memory schema-related settings) or want to start over from Day 1:

```bash
python generative_city_sim.py reset && python generative_city_sim.py run
```

### 3.1 Long-Term Fast-Forward: Run 10 / 60 / 600 Days

In the default fine-grained mode, the **intra-day time-of-day cycle** must run once per day (one cognition LLM call per agent per tick, approximately dozens of times per agent per day), making tens or hundreds of days impractical to simulate. **Long-term fast-forward mode** compresses an entire day into **one “daily briefing” per agent** (only 1 LLM call per agent per day), skipping the intra-day time-of-day cycle to provide a “fast-forward + approximation” effect suitable for observing **long-term** evolution.

```bash
# Fast-forward run 600 days: each agent generates one daily summary per day.
python generative_city_sim.py run --sim-days 600 --fast-forward
```

- **Output is no longer organized by specific time points**; instead, each day produces one `Day N 简报` block: one row per agent + a prompt containing that day’s world events.
- **State will still “approximately advance” and be persisted**: states such as mood/stress are updated through bounded small increments, while goal progress, relationship closeness, memory, and diaries are written as usual, and end-of-day growth/interest/economic hooks still run—only at a coarser resolution. Thus, after 600 days, the agents have been genuinely shaped by the simulation.
- Turning off `--fast-forward` returns to the default time-step-by-time-step fine-grained mode.

Tuning parameters (the `long_run` section of `config.py` / `dashboard_config.json`):

| Field | Default | Purpose |
|---|---|---|
| `long_run.enabled` | `false` | Master switch for fast-forward (equivalent to `--fast-forward`) |
| `long_run.brief_llm` | `true` | Use an LLM to write briefings; if set to `false`, use **zero LLM calls** and generate deterministic briefings |
| `long_run.randomness` | `0.3` | **Randomness 0–1**: the higher the value, the more frequent **random events** and the greater the **state fluctuations** for agents during fast-forward; `0` = fully deterministic (no random events, no jitter) |
| `long_run.max_state_delta` | `0.15` | Upper bound for the approximated state increment per step (automatically ×2 / ×3 by month/year) |
| `long_run.brief_max_chars` | `240` | Soft length limit for each daily briefing |
| `long_run.unit` | `"day"` | **Step unit**: `day` / `month` / `year`; see 3.2 |
| `long_run.period_brief_max_chars` | `480` | Soft length limit for monthly briefings (annual briefings use 1.5×) |
| `long_run.hook_chunk_days` | `30` | Make-up block for day-boundary hooks at coarse granularity; see 3.2 |

**How randomness works**: each agent rolls once per day for a **random event** with probability `≈0.3×randomness` (unexpected expenses/opportunities/conflicts/health issues/interpersonal changes, etc.). When an event is triggered, it naturally appears in the briefing, and the agent’s state fluctuates noticeably as a result (marked with `⚡` in the logs); in addition, a layer of zero-mean jitter whose magnitude increases with `randomness` is added each day to states such as mood/stress (with greater jitter on random-event days). Set `random_seed` for reproducibility.

> It can also be enabled with one click on the Dashboard: check “Long-Term Fast-Forward” in the toolbar, select “Step Unit,” and drag
> the “Randomness” slider (see Section 12).

### 3.2 Large-Scale Simulation: Using “Month” and “Year” as Time Units

Fast-forwarding by day is sufficient to run for one or two years, but the call volume grows linearly with the number of days: 182,500 calls for 50 residents over 10 years. To run for **several years to several decades**, **one step** must cover more ground—compressing an entire month, or even an entire year, into **one “stage brief” per agent**.

```bash
# Run for 24 months, one month per step: one monthly brief per person per month
python generative_city_sim.py run --sim-months 24

# Run for 10 years, one year per step: 50 people × 10 years = 500 calls (if daily, 182,500 calls)
python generative_city_sim.py run --sim-years 10

# You can also write it separately: specify the duration in years while keeping the step size monthly (10 years = 120 steps)
python generative_city_sim.py run --sim-years 10 --time-unit month
```

Any of `--sim-months` / `--sim-years` / `--time-unit` automatically enables fast-forward mode.

**What happens in one step**

| Stage | Granularity |
|---|---|
| Cognition (briefs, state deltas, goal progress, social signals, intentions) | **1 LLM call per agent per step**; monthly/annual briefs also provide 2–4 `highlights` milestones, each written into memory |
| State-delta cap | Clamped according to `max_state_delta × 2` (month)/`× 3` (year)—one month can noticeably change a person, but cannot jump to an extreme in a single step |
| Unexpected events | Expected count `≈0.3 × randomness × 天数`, capped at 4 events per step, all written into the same brief |
| Simulation calendar | **Still advances by day**: each step spans a real calendar month/year (accounting correctly for leap years and months of different lengths), with consecutive day numbers |
| Relationship decay | Calculated from the “number of days since the last contact,” naturally covering the entire span |
| Day-boundary hooks such as economic, interest, and household-expense updates | **Caught up** according to `hook_chunk_days` (≤30 days), so running for one year deducts one year of rent and performs 12 monthly settlements, rather than deducting only one day |
| Weekly goal review | Once per step (in the final block), rather than once per catch-up block |

**Regarding income**: Fast-forward mode does not run the intraday clock loop, whereas wages are normally settled hour by hour. At coarse granularity, the economic module records one approximate salary payment using “macro-adjusted hourly wage × target work hours × workdays” (paid from the firms fund pool, preserving monetary conservation, and included in that month’s taxable income base). Otherwise, running for a full year would leave everyone bankrupt with “rent paid but no income earned.”

**Cost**: All intraday details and day-by-day trajectories disappear; within a step, only one narrative brief and a set of cumulative deltas remain. This is suitable for **long-term evolution** (career trajectories, generations, and the long-term effects of policies), but not for examining intraday behavior.

> The step-size unit applies only in fast-forward mode—the intraday schedule in fine-grained mode makes no sense for “one month.”

**Running on the Dashboard**: Check “Long-span Fast-Forward” in the toolbar and set the “Step-size Unit” to months or years; the “Simulation Days” field on the left will change to “Simulation Months”/“Simulation Years”—entering `10` + `年` means running for ten years. The browser submits only `{unit, count}`, while the server converts the value using the real calendar, producing exactly the same `sim_days` as the CLI’s `--sim-years 10`.

---

## 4. Core Concepts: Agents and the Simulation Loop

Each agent = **basic information + state variables + memory + finances + relationship network**.

State variables (normalized to [0,1]):

| Variable | Meaning | 0 → 1 |
|------|------|-------|
| emotion | Emotion | Extremely negative → highly positive |
| stress | Stress | None → extremely high |
| econ_security | Economic security | Extremely insecure → extremely secure |
| city_identity | City identity | Strong alienation → strong identification |

Plus enhanced variables such as `policy_sensitivity`, `platform_dependence`, `risk_preference`, `voice_propensity`, and `mobility_intent`.

Each agent follows a five-step loop at every time step:

```
① 感知 → ② 计划 → ③ 日程/动作生成 → ④ 动作执行 → ⑤ 反思与记忆更新
                                                        ↓（回到 ①）
```

Accumulated as the days progress: episode memory, long-term summaries, contextual habits, daily intentions, relationship changes, income/expense and asset changes, skill development, and location preferences.

> **New-feature integration points**: All three new features in this version are “attached” to this loop—physical perception occurs before ① Perception, Skill is injected at ① Perception and the work brief, and real work is triggered by occupation during ④ Action execution. These are described separately below.

---

## 5. Detailed Overview of Existing Features

The following features already existed in earlier tutorials. This section consolidates their key points, configuration switches, and file locations (the complete explanation from the original v1.0 tutorial has been incorporated into this section).

### 5.1 Memory System

Multi-layer memory architecture:

- **Short-term memory**: The current episode and the day’s activity log.
- **Episodic memory**: The context and outcome of each behavioral decision, written into `output/memory/agent_<id>_episodes.jsonl` one by one.
- **Long-term memory**: The agent’s summaries of its own cognition and goals, kept consistent across days.
- **Relationship memory**: Changes in relationships with other agents and the history of social interactions.

| File | Content |
|---|---|
| `agent_<id>.json` | Complete memory state |
| `agent_<id>_episodes.jsonl` | Event-by-event records |
| `agent_<id>_growth.json` | Interest/skill development progress |
| `growth_profiles.json` | Global interest profile cache |
| `vector_db.sqlite` | Vector database (semantic retrieval) |

**Recall mechanism**: At each perception stage, work follows the sequence "current context → vector retrieval → recall the most relevant history → inject into perception," making behavior consistent with memory.

### 5.2 Economic simulation

A closed-loop monetary system based on China's personal finance system (configuration in `CONFIG["economy"]`, source file `gaworld/settings/economy.py`, implementation `gaworld/economy/finance.py`):

- **Personal income tax and social insurance (actual withholding)**: Seven progressive tax brackets (3%→45%) and a monthly tax exemption of CNY 5,000; five social insurance types and the housing provident fund are withheld at individual contribution rates (pension 8% / medical 2% / unemployment 0.5% / housing provident fund 8%). At month-end, actual deductions are made from the demand deposit account based on **actual gross pay**; taxes enter the government pool, while housing provident fund contributions (individual + employer contributions) enter the housing provident fund account.
- **Engel coefficient consumption**: Low-income individuals devote a higher share of spending to food and have lower savings rates, while high-income individuals show the opposite pattern; spending is allocated across eight major categories according to income elasticity.
- **Multi-account investing + common market factors**: Four accounts—demand deposit / savings / investment / housing provident fund—and three portfolios: conservative / balanced / aggressive. Monthly return = the market-wide common factor (drawn once per month and shared by all agents; a market crash hits everyone simultaneously) + idiosyncratic noise. The systemic share is controlled by `investment.market_correlation` (default 0.7).
- **Macroeconomic cycle**: Four phases—expansion → peak → contraction → trough—with independent industry prosperity fluctuations and daily accumulation of inflation.

**Currency conservation and sector pools**: Every fund flow has a counterparty: the corporate pool (pays salaries, receives consumption spending), the government pool (collects taxes, pays medical reimbursements), and the banking pool (settles investment gains and losses, issues loans). After initialization, the total currency in the system is conserved down to the cent; daily audits are written to `conservation_audit.csv` (|drift| ≤ CNY 0.01), and GAWorld-Bench Track A treats this as a hard threshold. Sector pools may be negative (a negative corporate pool is the mirror image of net household saving).

**Cash constraints, credit, and acquaintance lending**: Expenditures are financed in the following order: demand deposit → savings withdrawal → bank credit limit (default: 2× monthly net salary, 18% annual interest, monthly compounding, automatic repayment of excess) → truncation. When liquidity falls below one month's expenses, non-essential consumption is reduced according to income elasticity (luxury categories are cut more heavily). Agents whose consumption is truncated enter a distress state: stress rises, and at the end of the day they may borrow interest-free from friends in their social network who have surplus, according to closeness×trust (bilateral accounting via `friend_debts`, prioritized over bank debt repayment at month-end).

**Payment routing to agents**: `routing.merchant_labor_share` of local consumption (default 35%) is transferred through the corporate pool to service-sector / commerce agents whose workplaces match; rent is routed to landlord-type agents (matched by occupational keywords), and remains in the corporate pool if no landlord is found. Currency therefore circulates among agents, allowing wealth distributions to emerge endogenously.

Individually and randomly triggered economic shock events:

| Event | Impact |
|---|---|
| Layoff | Income reduced by 50–85% (with the monthly tax base adjusted accordingly), recovery period of 30–90 days |
| Salary raise / promotion | Income increases, tax rate recalculated |
| Serious illness and medical treatment | Social insurance reimbursement of 50–85% (paid by the government pool), affecting mood and spending |
| Year-end bonus | Thirteenth month's salary (paid by the corporate pool, with bonus tax paid into the government pool) |

The economic module uses an independent random stream (derived from `random_seed`), so adding or removing random calls in other modules does not affect the reproducibility of the economic trajectory.

Economic data is written to `output/economy/` (`daily_ledger.csv` contains `debt` columns, `wealth_snapshot.csv`, `macro_state.json`, `sectors.json`, `conservation_audit.csv`, and `agents/agent_<id>_*`).

> There is no need to inspect a CSV to read these figures: the console's **External Systems** tab visualizes the macroeconomic state, sector pools, conservation audits, and
> wealth distribution as panels, and allows you to directly modify economic configurations or schedule a currency intervention in a **running** simulation.
> See [12.3](#123-external-systems-observatory) and [External Systems Tutorial](EXTERNAL_SYSTEMS_TUTORIAL.en.md).

### 5.3 Location system and transportation

Movement is determined by **category matching** rather than hardcoded locations: "activity type → location category → map node → best choice".

| Activity | Location category |
|---|---|
| Work | industry / commerce / government |
| School | education |
| Medical care | medical |
| Shopping | commerce |
| Leisure | leisure |
| Commuting | transit |

**Actual travel costs**: Bus fixed at 2 yuan; subway base fare 2 yuan + 0.45 yuan/km beyond 4 km; taxi base fare 13 yuan + 2.5 yuan/km beyond 3 km; private car fuel consumption + parking fee. During **peak hours** (7–9 / 17–19), travel time ×1.45 and taxi surcharge ×1.3. **Weather**: Rain or snow penalizes outdoor travel modes and automatically switches to covered modes. **Commute memory**: Accumulates frequently visited locations, preferred travel modes, and route statistics, then feeds back into habitual travel.

### 5.4 Dynamic Behavior System

Toggle `CONFIG["dynamic_behavior"]["enabled"]`. Inject context-aware schedule changes before LLM decision-making through six engines: interruption / emotion / need / social / environment / schedule.

- **Commitment-aware interruption**: Each activity has a commitment level (exam / surgery 0.95, work / class 0.70, social 0.50, leisure 0.20, browsing on a phone 0.15); interruption candidates must overcome the "commitment barrier + personality threshold (self-control + risk preference)".
- **Emotion-driven improvisation**: Happiness / stress / fatigue / boredom / anxiety / loneliness each have an improvisation pool (launch a campaign, take a solo walk, nap, find a friend to chat…).
- **Environmental event cascade**: For example, "rain → taxi queue → frustration", "congestion → lateness → work stress", "promotion → impulse to shop".
- Also includes need-based interruptions (hunger / fatigue / time pressure), social encounter chains, and post-interruption schedule insertion and recovery.

> The "physical environment perception and reactive replanning" in Section 6 further enhances the dynamic behavior system by connecting node-level crowding / operating status to interruptions and replanning as well.

### 5.5 Interests, Hobbies, and Skill Development

Toggle `CONFIG["interests"]["enabled"]`. Derive `growth_profile` for each agent (interests, planned skill development, practice progress), affecting schedules, action weights, and job choices; progress is stored in `output/memory/agent_<id>_growth.json`, and the global profile is cached in `growth_profiles.json`.

Growth dynamics (v2, pure rules, zero additional LLM calls; see `docs/proposals/2026-07-04-personal-growth-v2.md` for the design document):

- **Power-law learning**: Practice gains diminish as proficiency increases; continuous practice (streak) provides a momentum bonus; when proficiency crosses upward through 0.35 / 0.60 / 0.85, a milestone event (beginner / proficient / expert) is written to the episode's `growth_progress`.
- **Four development stages**: Based on the Hidi & Renninger model, derive the "triggering phase → maintenance phase → emergence phase → maturity phase" from proficiency + cumulative practice volume, and place it in the prompt context.
- **End-of-day forgetting decay** (`interests.decay`: `grace_days` / `daily_rate` / `floor`): If a skill is not practiced beyond the grace period, its proficiency drops; the retention rate increases with cumulative practice volume and is stage-aware (triggering phase ×1.5, maturity phase ×0.5), while discontinuing practice resets the streak to zero.
- **Interest set evolution** (`interests.evolution`: `retire_after_days` / `adopt_chance` / `max_new_per_day`): Stagnant entries in the triggering phase are dropped (retaining at least 1); new interests can be acquired from the day's social contacts (social contagion), indicated by 🌱 lines in the simulation log.

### 5.6 Intervention Evaluation

PolicySim-style recommendation and exposure evaluation, **completed locally, with no additional API calls and no model training**. At each step, construct a Feed (relationship recommendations / personalized recommendations / public topics) → apply exposure-control heuristics (similar-stance filtering + diversity promotion) → record five metrics: `stance_score`, `toxicity_score`, `misinformation_risk`, `cross_viewpoint_exposure`, `intervention_reward`, and write them to `output/intervention/intervention_metrics.csv`.

---

### 5.7 Families and Households

Before this feature, **all residents in the simulation were effectively single**—profile text almost never mentioned marriage or children, `build_agent()` had no family field, and the `spouse` / `child` roles in the social module existed only in each agent's own LLM-generated "off-stage roster": its deterministic fallback **never generates a spouse or children**, and A's spouse has no relationship whatsoever with B.

Families are now first-class entities.

**How it is determined** (`gaworld/family/assign.py`): First, sample marital status according to `年龄段 × 性别` (unmarried / married / divorced / widowed), then pair compatible residents as spouses **within the simulation**, assign an off-stage spouse to anyone unmatched, and finally generate children, co-residing elders, and non-co-residing parents.

The order is deliberately “state first, structure second,” because **household type is a readout of the allocation result, not a preallocated quota**. If you plan by household-type proportions first and then fill it with people, the household-type knob and the age pyramid will inevitably conflict, and one side will silently lose (e.g., 26% nuclear families are required, but the town has only 80 children). The eight household types—living alone / shared rental / living with parents / unmarried cohabitation / couple without children / nuclear family / single-parent / three-generation household—are read from the results, so they cannot contradict anything.

**Results of the default 51-person run**: approximately 71% married, 27% unmarried, and the rest divorced; around 40 households, of which 10 couples are spouses within the simulation.

**How households affect life**:

| Layer | What it does |
|---|---|
| Relationships | Household edges are written as ordinary relationship records recognized by the social module; kin roles automatically inherit decay rates, obligation baselines, and Dunbar protection; LLM-invented spouses that conflict with the household are pruned |
| Cohabitation | Residents in the same household **share the same home node**—this is the dividing line between “a family” and “two strangers with the same address”; only after sharing does the existing same-location encounter loop actually produce family interactions |
| Schedule | Dropping off children at kindergarten, helping with homework, caring for elderly relatives living in the same household, calling parents, and coming home for dinner are differentiated by weekday/weekend and injected into the schedule prompt as high-commitment items |
| Ledger | Childcare and eldercare expenses are shared among household members according to **income** through the economic module’s own spending channel (conservation); partners cover each other’s shortfalls when one runs out of cash (pure transfers) |
| Events | A child developing a fever is **one** event that lands on both parents in the same tick—this cannot be expressed by generating events independently for each agent |
| Emotions | Emotions and stress converge among household members; when everyone in the household is calm, no drift occurs |

**One trade-off you must know about**: `family.pairing.in_sim_pair_share` (`0.6` by default) is a **modeling knob, not a demographic fact**. If 51 people were sampled from a city with ten million residents, the real probability that any two of them would be spouses would be approximately zero; pairing them within the simulation is how to obtain “intra-household interactions.” For a demographically pure run, set it to `0.0`, and all spouses will become out-of-simulation family members.

**Common knobs** (configuration panel → “Family and Household” section, or directly edit `CONFIG["family"]`):

```python
CONFIG["family"]["enabled"] = False                      # Turn everything off and return to everyone being single.
CONFIG["family"]["pairing"]["in_sim_pair_share"] = 0.0   # Demographically pure: all spouses excluded.
CONFIG["family"]["fertility"]["p_any_child"] = [...]     # Low-fertility policy experiment
CONFIG["family"]["events"]["contagion_weight"] = 0.0     # Turn off intra-household emotional contagion
CONFIG["family"]["finance"]["enabled"] = False           # Only relationships and schedules, no bookkeeping
CONFIG["family"]["seed"] = 20260813                      # Swap in a new set of families.
```

**How to observe it taking effect**:

- At startup, the console prints one line containing `👪 家庭结构已生成：…` and each resident’s `[Family] …`;
- “Household status: …” and “Family responsibilities today: …” appear in the schedule prompt;
- Artifact `output/records/family.{summary,household,agent,finance}.jsonl`;
- The “Household Structure” card on the Dashboard main panel (see [12.5](#125-family-dashboard-card-and-workbench-editor-panel)).

⚠️ **Schedules are cached**. To see households genuinely change schedules, first use `python generative_city_sim.py reset` and then `run`; otherwise, existing residents will directly reuse the base schedules generated in the previous run.

For design trade-offs and pitfalls encountered, see [Household System Design](../design/FAMILY_DESIGN.md).

---

### 5.8 Big Five Personality

Switch `CONFIG["personality"]["enabled"]` (**ON by default**). Provided as a plugin—the plugin id is `big_five`, it is registered first in `gaworld/plugins/builtin_plugins()`, has only one hook, `agents.built`, attached, and its code is in `gaworld/personality/`.

Each resident carries a set of **offline-generated** Big Five (OCEAN) z-scores, which are read-only at runtime under `data/agents_big5.csv`; if the file is absent, values are sampled from population priors (`sampling.*`: `seed` / `correlations` / `rescale`). **Personality does not drift within a run**—it is this person’s underlying character, not yet another state variable that floats around.

**Three channels** (`personality.channels`, all enabled by default and individually disableable):

| Channel | What it does |
|---|---|
| `rules` | Deterministic and token-free. It adds an additive weight term `trait_style_fit` to `choose_action` (displayed as “Personality Tendency” in the decision basis); it multiplicatively fine-tunes interruption thresholds, spontaneous impulse probability, probability of small talk while co-located, decision noise, impulse-bypass probability, and spending/savings propensity; it also adds a personal baseline to emotions |
| `prompt` | Writes personality as second-person **behavioral anchor sentences**, injecting them into four types of prompts: schedule generation, intraday activity adjustment, goal derivation, and news reaction. Each segment contains at most two sentences and is rendered probabilistically (the more extreme the personality, the more certain it is to be included); it **never writes numbers or dimension names** |
| `voice` | The same anchor sentences are injected only into diary prompts, making it possible to attribute changes in writing style and changes in decisions separately |

**Common knobs** (`CONFIG["personality"]`, defined in `gaworld/settings/personality.py`):

```python
CONFIG["personality"]["enabled"] = False               # Turn it off entirely
CONFIG["personality"]["channels"]["prompt"] = False    # Keep only the rule channel (or keep only voice for attribution experiments)
CONFIG["personality"]["strength"] = 0.0                # Control group: the data remains, but personality has no effect
CONFIG["personality"]["style_fit_amplitude"] = 0.30    # The magnitude of personality’s weight in action selection
CONFIG["personality"]["modifier_band"] = 0.25          # The upper and lower bounds of multiplicative adjustment
CONFIG["personality"]["residual_ratio"] = 0.6          # Individual differences unrelated to personality for each person
CONFIG["personality"]["profile_path"] = "data/agents_big5.csv"   # Personality score table, read-only at runtime
```

`prompt.render_midpoint` / `prompt.render_spread` / `prompt.strong_z` / `prompt.max_dims` also control the rendering probability of anchor sentences and the number of items per segment; `emotion_baseline.*` (`contagion_weight` 0.06, `recovery_rate` 0.08, `n_recovery_slope` 0.30, `n_baseline_slope` 0.12, `e_baseline_slope` 0.04) controls the personal emotional baseline.

**Where personality scores come from: sample OCEAN first, then write the character profile accordingly**

The old process worked in reverse—read the “Personality and Emotional Traits” section in each person’s profile and have the LLM assign scores. This does not work for this corpus: the median length of that text is only **20 characters**, making it a label rather than a description; meanwhile, the five individual-level state variables `policy_sensitivity` / `platform_dependence` / `risk_preference` / `voice_propensity` / `mobility_intent` are in the same profile, immediately adjacent to it. The prose and the numbers were inherently two ways for the same author to describe the same person, so scoring the prose merely reads the numbers back—openness has a correlation with `mobility_intent` as high as **0.90**, and the collinearity gate fails on the O, C, and E dimensions.

Now, `scripts/author_personality.py` **first samples the five dimensional scores, then writes the behavioral description accordingly**: independence is guaranteed by the sampler and is no longer measured afterward. Only two real, literature-backed correlations are retained—openness ↔ `risk_preference` and extraversion ↔ `voice_propensity`, both with r≈0.3; C / A / N are sampled independently, without fabricating pairings. Only dimensions that clearly deviate from the mean (|z| ≥ 0.5, averaging 3.0 per person) are written into the text. The profile therefore gains a `**人格与行为倾向**` field, while the original `**性格与情绪特征**` remains unchanged in the file.

```bash
python scripts/author_personality.py --agents 1-5 --dry-run   # Look at prompts and sampling scores—no cost
python scripts/author_personality.py --agents 1-5             # Try it out; write output/traits/authored_preview.md
python scripts/author_personality.py --apply                  # Full run; automatically back up .v1.md; write md + CSV
python scripts/big5_collinearity.py --annotate                # Must run
python scripts/big5_effect_ceiling.py                         # Review the magnitude
```

`--apply` backs up the old corpus to `data/hangzhou_profiles_with_names.v1.md`. The meanings of the two gates remain unchanged: `big5_effect_ceiling.py` is the true `choose_action` estimated via Monte Carlo, reporting how large the correlation between personality and behavior can be at a given magnitude; `big5_collinearity.py --annotate` checks whether the five dimensions are linear combinations of existing state variables and writes failed dimensions back to the CSV.

`scripts/calibrate_big5.py` was **not removed**; its role simply changed: first, to score externally imported agents (the social media import path); second, to serve as a control group—use it to rescore the new corpus and compare the results with the sampled ground truth to determine how accurate the scorer actually is.

**The two provenance columns will follow the data all the way into the run artifacts.** Dimensions not described in the character profile are recorded as `unstated` with a value of **exactly 0** (no behavioral tendency and not included in the prompt), while dimensions that fail the collinearity gate are recorded by `--annotate` as `redundant`. Both are included in the agent record, in `output/traits/agent_traits.csv`, and in the recorder payload, and are **printed at every run startup**. After reverse generation, both columns are empty for the current corpus, so only one line is printed at startup:

```
🧬 大五人格已就绪：51 人（标定 51 / 先验采样 0），启用通道 rules+prompt+voice
```

Both columns remain meaningful: externally imported agents still follow the scoring path and may therefore still leave `unstated`.

Current status of this corpus (after `--apply` processed 51 people):

| | Before reverse generation | After reverse generation |
|---|---|---|
| Coverage | N 35/51, C 26, O 17, E 13, A 11 | **All five dimensions 51/51** |
| Worst adjusted R² for collinearity | 0.77 (fail) | **0.05 (pass)** |
| Population standard deviation | 0.45–0.74 | **1.00** |
| `style_fit_amplitude = 0.30` | PASS | Still PASS |
| `data/agents_big5.csv`’s `source` | `llm_median3` | `sampled_authored` |

All five dimensions can now be discussed independently.

**One behavioral change**: when profile contains `人格与行为倾向`, `personality_line` renders this section **rather than** the old `性格与情绪特征` row—the two contradict each other for 9 of the 51 people, and they already appear side by side in the adjacent lines of every prompt. `agent["personality"]` itself is unchanged, so keyword matching against it in the four subsystems (`dynamic.py`’s archetype table and the wealth drivers in `is_extrovert` and `finance.py`, and `_heuristic_schedule`’s sleep prompt) behaves exactly as before.

**How to observe it taking effect**:

- Artifact `output/traits/agent_traits.csv` (`personality.output_dir`): the **effective** five-dimensional scores, sources, and enabled channels from this run; the trial run also has `output/traits/authored_preview.md`, while the scoring path has `output/traits/calibration_audit.csv`;
- An additional “personality tendency” item appears in the decision basis;
- Second-person behavioral anchor sentences appear in the prompts for schedule adjustment, intraday activity adjustment, goal derivation, and news response.

**Backward compatibility**: agents without personality data, or with the channel disabled, behave **bit-for-bit identically** to before this subsystem was added.

See the design document at [`docs/proposals/2026-08-20-big-five-personality.md`](../proposals/2026-08-20-big-five-personality.md), and the change that generated the corpus in reverse at [`docs/proposals/2026-08-21-personality-corpus-rewrite.md`](../proposals/2026-08-21-personality-corpus-rewrite.md).

---

### 5.9 Leaving the city: business trips / visiting relatives / travel

Switch `CONFIG["travel"]["enabled"]` (**OFF by default**). Plugin id `travel`.

Before this feature, the city was a closed box: N residents meant that exactly N people were always present.

But “out of town” already existed in the simulation; it simply could be **imagined but not visited**:

- The social layer generates off-town friends and relatives living in other provinces for every resident, with their profiles explicitly stating which city they live in;
- Among the permitted channels for these relationships is `visit` (visiting);
- The family layer also assigns a weekly routine responsibility—“make time to call your parents **or go back and see them**.”

The latter half could never be carried out. This feature supplies precisely that missing step: the displacement itself.

**Who goes, and why** (`gaworld/travel/trigger.py`). This deliberately **does not introduce a single unified “travel probability” knob**—business trips, visiting relatives, and travel are driven by three different forces, and combining them into one number would represent none of them accurately. All three drivers are derived from state already present in the system:

| Type | Driver | What they do out of town | Income |
|---|---|---|---|
| **Business trip** | Occupation (sales / foreign trade / consulting score far higher than librarian) + weekday | Activity remains “work” | Unchanged |
| **Visiting relatives** | Relationship `obligation` + days since last contact | Spend time with family and help handle household matters | None |
| **Travel** | Weekend + sufficient liquid savings + high Big Five openness + accumulated stress | Sightsee, eat, and walk around | None |

**Visiting relatives is the core.** The social module’s `decay_relationships` raises `obligation` (the “guilt” signal) every day for relatives whom residents have neglected to contact, and this quantity previously had **no outlet**—it could only keep rising. Now it has one: crossing the threshold pulls the person back to their hometown, where a visit resets `last_contact_day`, raises closeness, and lets obligation fall. This forms a closed loop rather than adding yet another sample.

**Destinations are based on real distances.** This reuses the digital twin’s 34 provincial capital points and `haversine_km` (offline design, no network connection), with the origin taken from the map’s own geometric center node—every node on the map already has real longitude and latitude. There are two distance tiers: high-speed rail for trips within 1200 km and air travel beyond that (plus 2 hours of ground travel). When visiting relatives, the destination is the city listed in the off-town relative’s profile.

> The fare coefficients (high-speed rail at 0.45 元/km, air travel at 0.75 元/km) are **modeling assumptions** and only determine how expensive a trip is;
> They do not support any conclusions.

**What happens while away** (this is where the feature’s actual workload lies):

| Aspect | Behavior |
|---|---|
| Location | `locations["current"]` is written as “out of town (Beijing)”. It is **display text, not a node id**—it does not count toward congestion at any location in the city |
| Encounter | Does not form a co-presence pair with anyone in this city, **nor with another person who is also away from home** (two unrelated people in Beijing would share the same tag; without excluding them, they would be judged as standing side by side) |
| Transportation | Takes the “stay in place” branch during the move phase, generating no commuting fare and contributing no traffic to road congestion |
| Local environment | Turns the snapshot of the “physical environment around them” into silence—otherwise it would report **this city’s** weather to a resident who is in Beijing |
| Family | Co-residence responsibilities naturally disappear (the person is not home), but this is now **explicitly stated**: “You are not home, so your family will have to hold down the home front for the next few days,” rather than silently evaporating |
| Perception | Every tick tells them: “You are not currently in this city; you are in Beijing (day 2 of visiting relatives, with 3 days left before returning)” |
| Accounting | The round-trip ticket is booked in full on the departure date; while away, `daily_surcharge` is recorded each day for accommodation and eating out; all expenses go through the economic module’s conservation spending channel |

**Coming back is not teleportation.** The itinerary separately records `home_node` (the real node name), from which the return trip is rebuilt. This may appear redundant, but it is the easiest pitfall in the entire feature: the map’s pathfinding function **does not report an error** for a nonexistent starting point, but instead returns an “empty route, 0 km”—calculating the return trip directly from the tag yields a free journey home in one tick, entirely silently.

**Travel decisions are entirely rule-based and reproducible by seed, with no LLM calls.** Who goes where on which day is exactly the same across two runs with the same seed. Days spent away are compressed by default: no schedule is generated for the day, there is no step-by-step perception / planning / reflection, and the daily summary is called only once per day (`compress_away_days`).

**Common knobs** (configuration panel → options related to “leaving this city,” or directly edit `CONFIG["travel"]`):

```python
CONFIG["travel"]["enabled"] = True                             # On (off by default)
CONFIG["travel"]["max_away_share"] = 0.15                      # Maximum number of people away on the same day
CONFIG["travel"]["family"]["obligation_threshold"] = 0.72      # How guilty must one feel before setting off
CONFIG["travel"]["business"]["base_daily_prob"] = 0.004        # Base probability of business travel (then adjusted by occupation)
CONFIG["travel"]["leisure"]["min_cash_months"] = 1.5           # No travel if savings are insufficient
CONFIG["travel"]["daily_surcharge"] = 180.0                    # Average daily expenses while away
CONFIG["travel"]["paid_leave_days_per_year"] = 5               # Annual paid leave (working days)
CONFIG["travel"]["compress_away_days"] = True                  # One model call per day while away
CONFIG["travel"]["seed"] = 20260919                            # Choose another set of departure days
```

**How to observe it taking effect**:

- `[Travel Day 12] 出发去北京（探亲，3 天，1123 km，飞机）` and `[Travel Day 15] 从北京回到本市` appear in the logs; on weekdays spent away, `带薪年假（今年第 1/5 天，…元）` or `无薪假` also appears, along with one daily summary line;
- Artifacts `output/records/travel.depart.jsonl` / `travel.return.jsonl`, with each line containing a complete itinerary;
- “You are not currently in this city; you are in …” appears in the perception text.

⚠️ **The default is off for a reason**: it changes how many people remain in the city each day, thereby changing encounter density and social dynamics. **Runs before and after enabling it are incomparable**, in the same category as monetary changes and road congestion.

**Income during leave**: for workdays occupied by visiting relatives / travel, employed residents receive one day of paid annual leave at their contractual wage, up to `paid_leave_days_per_year` days per year (default 5, the statutory minimum tier), after which unpaid leave is recorded; weekends do not count, and business trips already count as work. (Before 2026-10-03, no money was paid here, while the economic module would change people away to “work”—both issues have now been fixed.)

See the complete design and the pitfalls encountered in [`docs/proposals/2026-09-19-agents-leaving-the-city.md`](../proposals/2026-09-19-agents-leaving-the-city.md).

---

## 6. New Feature 1: Physical Environment Perception and Reactive Replanning

> Modules: `gaworld/world/local_physical.py`, `gaworld/memory/spatial_preferences.py`.
> Design principles: **everything is configuration-gated and purely rule-based (with no new LLM calls), and backward-compatible**—when data is missing, every layer automatically idles. All switches are in `CONFIG["environment"]`.
> Complete design and parameter table: [`docs/physical_env_perception_changelog.md`](../dev/physical_env_perception_changelog.md).

It connects node-level `occupancy` (occupancy) and `is_open` (open for business) states, which were already defined in the city map but never invoked, to the cognition loop, enabling agents to genuinely perceive and react to the physical environment **around them at the present moment**. It consists of five layers (P0–P4):

### P0 — Local physical perception

Every tick, node occupancy is recalculated from “who is where” and written to simulation time so that open-for-business determinations take effect. Before perception, each agent generates a snapshot of their current location (**crowding / whether open / local weather / anomaly flags**), which can optionally be injected into the perception context as a “physical environment around you: …” fragment.

### P1 — Structured event reactions

The dynamic behavior classifier prioritizes structured signals (`type` / `topic` / `impact_tags`) over keyword guessing and uses `impact_tags` (mobility, stress, public_service…) as an interruption-priority bonus. Local physical states are also converted into interruption candidates: crowded → “go somewhere less crowded”; closed → “go somewhere else that is open” (irreversible; the location must be changed).

### P2 — Anomalies as first-class citizens

`env/system.py` Assign each event an `anomaly` / `anomaly_score` to represent deviation from the norm—ordinary weather and small fluctuations do not count; only extreme / sudden / emergency / high severity events do. Anomalies increase interruption priority, can force unrecoverable reactions, and have a stronger emotional impact. Local "sudden surge in foot traffic" (high occupancy and a large increase from the previous tick) emerges as a `crowd_anomaly` interruption.

### P3 — Same-Day Replanning

`sim/_schedule.py`'s `replan_affected_interval` only reschedules the **affected contiguous interval** (relocation / postponement / removal), leaving activities outside the window unchanged. When the winning interruption is a persistent anomaly, subsequent activities disrupted within the window are postponed until after the window rather than merely patching the current step.

### P4 — Structured Spatial Learning (Persistent)

`spatial_preferences.py` accumulates anomalous experiences **bound to locations** (crowding and closure, excluding citywide macro anomalies) into an avoidance score for that location, weighted by time period and decayed daily. Once the avoidance score exceeds the threshold, `redirect_for_aversion` directs agents to similar alternative locations with lower avoidance scores. Preferences are persisted per agent in `output/memory/agent_<id>_env_preferences.json` (only `stateful=True`) and retained across runs.

### How to Toggle / Tune Parameters

Four independent switches; setting any module `enabled` to `False` rolls back that layer:

```python
from gaworld.settings import CONFIG
env = CONFIG["environment"]
env["local_physical"]["enabled"]       # P0/P2 emergent anomalies
env["anomaly"]["enabled"]              # P2 detection
env["replan"]["enabled"]              # P3 interval rearrangement
env["spatial_preferences"]["enabled"]  # P4 learning + persistence (also requires top-level stateful=True)
```

Common thresholds (default values): `local_physical.crowd_busy_ratio=0.6` / `crowd_packed_ratio=0.9`, `anomaly.severity_threshold=0.65`, `replan.window_minutes=120`, `spatial_preferences.avoid_threshold=1.5` / `half_life_days=7.0`.

### How to Observe It in Effect

1. Use the `verbose` logs to see whether perception contains a "physical environment around them" segment;
2. Run a scenario that causes crowding / closure / an emergency (see Section 9, `compare-event`), and check the logs for "change location / postpone" interruptions and replanning records;
3. Run `stateful=True` for several more days and check whether avoidance scores accumulate in `output/memory/agent_<id>_env_preferences.json` and trigger relocations.

---

## 7. New Feature Two: Reusable Skill Library

> Module: `gaworld/skills/`. Full design and API: [`docs/SKILL_SYSTEM.md`](../design/SKILL_SYSTEM.md)].

Alongside "interest / skill growth," the Skill library gives agents a set of **reusable, rearrangeable small skills**, with an approach similar to Claude Code's Skill. Each Skill is a **Markdown + YAML frontmatter** file (`name` / `description` / `triggers` / body), from two sources:

- **Global library** `data/skills/*.md`: manually written and mountable by all agents (the repository already includes `poster-layout-grid.md` and `structured-code-review.md`);
- **Private library** `output/memory/agent_<id>_skills/*.md`: automatically **distilled** by an agent from its own recent experiences.

At runtime, Skills are automatically injected into the `perception` prompt and the `【可用技能】` section of the work brief, affecting cognition and work products.

### 7.1 Add a Global Skill

Create `your-skill.md` under `data/skills/`:

```markdown
---
name: 海报网格排版
description: 用三栏网格 + 单一主色，快速给宣传海报定排版
triggers: [海报, 排版, 设计, poster]
source: global
---

1. 先选一个主色（占面积 ≥ 60%），再选 1 个对比色和 1 个中性色。
2. 把版面切成上 / 中 / 下三带，标题在上、主图在中、信息在下。
3. 留白边距 ≥ 8%；字号梯度按 4:2:1。
```

`skill_id` is the filename with `.md` removed (Chinese is supported). It can be discovered after restarting the simulation or `registry.reload()`.

### 7.2 Mount It to an Agent

```python
from gaworld.skills import SkillRegistry
SkillRegistry().attach_to_agent(agent, "your-skill")   # Attach global skills to the agent
```

Private skills do not need to be mounted; `list_for_agent` automatically includes them. For the same id, **private takes precedence over global**.

### 7.3 Enable "Automatically Distill Private Skills from Experiences"

**Disabled** by default. Enable it:

```python
CONFIG["memory"]["skill_consolidation"]["enabled"] = True
# every_days=5 runs once every 5 simulation days; lookback_days=5; min_episodes=4
```

Afterward, `run_daily_memory_lifecycle` periodically runs the distillation once for each agent and writes the result to its private directory (overwriting files with the same name and improving with each revision).

### 7.4 Injection Switch

```python
CONFIG["skills"]["inject_into_cognition"]   # perception prompt includes skill list (default ON)
CONFIG["skills"]["inject_into_work_brief"]  # working brief includes [Available Skills] (default ON)
CONFIG["skills"]["max_per_prompt"]          # cognition injection limit (default 4)
```

When the switch is off or there are no skills, the prompt remains unchanged—this is essential for backward compatibility.

---

## 8. New Feature Three: Real-World Task System

> Module: `gaworld/work/`. Usage details: [`docs/REAL_WORK_USAGE.md`](REAL_WORK_USAGE.md); design: [`docs/REAL_WORK_DESIGN.md`](../design/REAL_WORK_DESIGN.md).

Enable residents to perform **real** work based on their **occupation / skills / interests**, and browse, accept, and settle jobs on a mock job opportunity market. The output is real files:

| deliverable | Artifact | Typical occupation |
|---|---|---|
| `html_landing` | `index.html` | Designer |
| `poster_svg` | `poster.svg` | Designer |
| `py_script` / `py_test` | `main.py` / `test_main.py` | Programmer |
| `md_article` | `article.md` | New media |
| `lesson_plan` | `lesson_plan.md` | Teacher |
| `research_note` | `research_note.md` | Researcher |

### 8.1 Enable

Through the configuration gate (the `real_work` block of `gaworld/settings/integrations.py`):

```python
CONFIG["real_work"]["enabled"] = True
CONFIG["real_work"]["market"]["enabled"] = True
```

Override mechanisms such as `dashboard_config.json` / `GAWORLD_CONFIG_OVERRIDES` are also available. After enabling, run `python generative_city_sim.py run` normally and you will see the logs:

```
INFO gaworld.work.runtime derived capabilities for N agents (cache=output/work/capabilities.json)
INFO gaworld.work.worker  WorkerPool started (workers=2, timeout=600s)
```

### 8.2 Where the outputs are

```
output/work/
├── capabilities.json     职业 → 能力 映射缓存（LLM 派生）
├── queue.jsonl           任务队列事件日志
├── market.jsonl          市场事件日志
└── agent_<id>/<task_id>/ 该 agent 该任务的真实产物
```

`agent_<id>` corresponds to the id in the seed CSV, making it easy to trace the source.

### 8.3 Integration with other systems

- **Interest / skill growth**: Skills / interests planned for development in `growth_profile` are incorporated into the capability matching surface (without changing the schema);
- **Skill library**: When the router delivers a brief, it uses `chosen_action + activity` text to match the Skills held by the agent, appending up to 3 to the end of the brief—**the adapter requires no changes**, and the Skill guidance naturally enters the work context.

### 8.4 Common knobs (`CONFIG["real_work"]`)

| Item | Default | Effect |
|---|---|---|
| `max_concurrent_tasks` | 2 | Number of concurrent background LLM adapters (higher is faster but more expensive) |
| `task_timeout_seconds` | 600 | Per-adapter timeout (can be increased to 1200 when local ollama is slow) |
| `market.max_taken_per_agent_per_day` | 2 | Maximum number of jobs accepted per agent per simulation day |
| `market.browse_probability_base` | 0.15 | Base probability of browsing the market |
| `market.expire_after_sim_days` | 5 | Expiration threshold |

Extend the task pool: add entries to `gaworld/work/market_seed.json`; for a custom adapter, see `REAL_WORK_USAGE.md` §6.

> **Reproducibility reminder**: Do not touch the global `random` inside the adapter. If randomness is needed, use a local instance of `random.Random(seed)`; otherwise, the reproducibility of `random_seed` will be broken at `max_concurrent_tasks > 1`.

---

## 9. Event comparison experiment

GAWorld's flagship advanced feature: run **event / no-event** branches in parallel and generate a comparison report.

```bash
python generative_city_sim.py compare-event \
  --event-name "临时交通限行" \
  --event-description "主干道限行导致通勤时间上升并影响出行决策" \
  --event-day 2 \
  --event-time 09:00 \
  --sim-days 3 \
  --llm-provider openai_gpt \
  --seed 42
```

The results are written to `output/comparisons/<时间戳_事件名>/`:

```
comparison_summary.md     ← 指标摘要（最重要）
comparison_metrics.csv    ← baseline / event / delta 全明细
with_event/    ...        ← 有事件分支（logs / memory / state / intervention）
without_event/ ...        ← 无事件分支（对照）
```

The report includes both conventional state metrics (changes in mood / stress / economic security / travel cost) and intervention metrics (differences in stance / toxicity / misinformation / cross_viewpoint). `--seed` ensures reproducibility.

> This is a good entry point for observing **whether a new feature is effective**: choose an event that causes crowding / closure / emergencies and compare the differences in replanning and location-avoidance behavior between the two branches.

### 9.1 Parallel worlds: two or more branches

`compare-event` forks deterministically into two branches and compares the **last row**. When you need to ask a different question—which intensity is harsher, **at which step** the two histories diverge, or exactly **who** is affected—use parallel worlds: each experiment supports up to 8 worlds sharing the same residents, seed, number of days, and model, with the occurrence of events as the only difference.

```bash
cat > worlds.json <<'JSON'
{
  "name": "限行强度剂量反应",
  "sim_days": 4,
  "seed": 42,
  "worlds": [
    {"label": "基准世界", "events": []},
    {"label": "轻度限行", "events": [
      {"day": 2, "time": "07:00", "name": "临时交通限行",
       "description": "早晚高峰单双号限行，通勤时间小幅增加。"}]},
    {"label": "重度限行", "events": [
      {"day": 2, "time": "07:00", "name": "全面交通管制",
       "description": "主干道全面管制，部分居民无法到岗。"}]}
  ]
}
JSON

python generative_city_sim.py parallel-worlds --spec worlds.json --fast
```

The results are written to `output/parallel_worlds/<时间戳_实验名>/`:

```
divergence_summary.md      ← 人读的结论（最先看这个）
divergence_metrics.csv     ← 逐世界 × 逐指标的 baseline / 本世界 / Δ 明细
report.json                ← 完整报告（面板读的就是它）
experiment.json            ← 清单：spec + 各世界路径 + 运行状态
worlds/<world_id>/ ...     ← 每个世界一棵完整的仿真产物树（含 run.log 与可回放 trace）
```

Three additional things compared with `compare-event`:

- **Stepwise divergence**: the average absolute difference between each world and the baseline at every step, and the first step at which it **stably** crosses the threshold (crossing for only one step and then falling back counts as LLM randomness, not divergence).
- **Per-resident impact**: the difference in final outcomes for the same resident across two worlds, ranked by magnitude—a population mean would obscure individual differences.
- **Worlds can still take `config` patches**: they modify rules rather than events and are used for controlled comparisons of tax rates / environmental parameters. Patches are deep-merged; write only the leaf nodes that need changing. Seeds, days, resident rosters, and each world’s output directory are reserved keys, and attempting to set them causes an immediate error (they are the comparison baseline and isolation boundaries that make comparisons valid).

⚠️ **Run the placebo first**. GAWorld’s cognition is LLM-driven, so two worlds with identical configurations will not produce exactly the same history; the divergence naturally contains some event-independent noise. Add an event world in which “an event occurred but had no substantive impact”; its divergence represents the noise floor. A real intervention must be clearly higher for the conclusion to hold.

See [Parallel Worlds Tutorial](PARALLEL_WORLDS_TUTORIAL.en.md) for the complete tutorial (panel tour, how to read charts, dose-response experiments, and API quick reference).

---

## 10. Interviews and RAG Injection

**Interviewing a single agent** (answers based on its current memory and state):

```bash
python generative_city_sim.py interview --agent-id 31 --question "你今天为什么选择这个行动？"
python generative_city_sim.py interview --agent-id 31 --questions-file questions.txt
```

### 10.1 Group interviews: asking a group at once

A single-person interview answers “What does resident #31 think?” To answer “**How do this group** think, and will the answers vary by city／age／household registration?”, use the console’s “Group Interview” tab (`/site/dashboard/survey.html`). Its difference from a single-person interview is structural, not merely a matter of wrapping it in a loop:

| | Single-person interview | Group interview |
|---|---|---|
| Interviewee | One resident | Multiple residents **+** cohort group agents, **across cities** |
| Question type | Free-form Q&A | Open-ended／multiple-choice／yes-or-no questions (the latter two are **counted statistically**) |
| Materials | Plain text | May include **images** (passed directly to the model) and **URLs** (body text is scraped) |
| Continuity | One batch | Answers one question at a time and can see its own previous answers while answering later questions; multi-turn follow-ups are supported |
| Output | JSON on stdout | Session persisted to disk + statistics + group distributions + a complete Markdown document |

Three steps: select interviewees → create questions → review the results (then ask follow-ups or download the document). Before starting, the panel displays **how many model calls this round will require** (number of interviewees × number of questions)—80 people × 5 questions equals 400 calls.

Two properties worth knowing:

- **Interviews do not write to an agent’s long-term memory.** They are an observation of the population, not an intervention: a run in which a “resident remembers being surveyed” and one in which they do not are two different experiments, and this should not happen as a side effect of asking questions.
- **If a multiple-choice answer says anything outside the available options, it is not forcibly assigned to a bucket**. Instead, it is marked as unresolved; the original wording still enters the document, but it is excluded from the statistics, with the number of such responses stated—otherwise, you would be inventing an opinion on the respondent’s behalf or silently reducing the denominator.

The portion for a particular city can also be run independently (the panel invokes it as separate processes by city):

```bash
python -m gaworld.interview --spec round.json --out answers.json
```

See [Group Interview Tutorial](GROUP_INTERVIEW_TUTORIAL.en.md) for the complete tutorial (interviewee pools, question types, multimodal fallback, follow-ups, how to read group distributions, HTTP interface, and where data is stored).

**Injecting external knowledge** (changing cognition):

```bash
python generative_city_sim.py rag-add --agent-id 31 \
  --text "周末更倾向于骑行和逛书店" --timestamp "2026-02-18 09:30" --source "manual"

python generative_city_sim.py rag-import --agent-id 31 \
  --file output/test_extra_info.txt --source "profile_notes"
```

**Creating new agents from social content**:

```bash
python generative_city_sim.py create-agent-from-social --url "https://weibo.com/..."
python generative_city_sim.py create-agent-from-social --file output/source_page.txt --name "新智能体"
```

---

## 11. Distributed Relay: Multi-machine Communication

> Modules: relay client `gaworld/distributed/comm.py` (`DistributedRelayClient`) and relay server `gaworld/apps/distributed_comm_server.py`.
> Design principles: **configuration-gated, automatic fallback when the connection cannot be established (silent idle operation at `fail_fast=False`), and backward compatibility**—when disabled or running on a single machine, behavior is entirely unaffected. All switches are in `CONFIG["distributed"]`.

When an experiment’s agent population exceeds the computing capacity of a single machine, or when you want to run different population groups on different machines, you can enable **distributed mode**: use one relay server as a “rendezvous point,” with each machine (node) running only the agents assigned to it. Agents on different machines exchange messages through the relay (inbox / cross-machine communication). Received remote messages are injected into the recipient’s **perception context** as a “Cross-machine communication message: …” fragment, thereby influencing its subsequent LLM decisions. This is a rule-based lightweight communication mechanism that does not incur additional LLM usage on the sending side.

### 11.1 Architecture

```
        ┌───────────────── relay 服务器 (HTTP, :8877) ─────────────────┐
        │     目录登记 · 消息收发 · 状态持久化 relay_state.json          │
        └────────▲──────────────────────────────────────▲──────────────┘
                 │ register / poll / send                │
        ┌────────┴────────┐                     ┌────────┴────────┐
        │  Node A (机器1)  │  ←──— 跨机消息 ——──→ │  Node B (机器2)  │
        │ local_agent_ids │                     │ local_agent_ids │
        │   = [1, 2, 3]   │                     │   = [4, 5, 6]   │
        └─────────────────┘                     └─────────────────┘
```

- **relay server**: an independent HTTP service, default `0.0.0.0:8877`, that persists directories and messages to `output/distributed/relay_state.json` (retaining at most `max_messages` messages, 20000 by default). Main endpoints: `/health`, `/register`, `/directory`, `/message/send`, `/message/poll`, `/snapshot`.
- **relay client**: Each simulation process creates one `CONFIG["distributed"]` `DistributedRelayClient` and attaches it to the simulation loop—on startup, `register_agents` registers local agents and switches back to the **full cluster directory**; on each tick, `poll_messages` retrieves messages addressed to local agents (at most `max_inbound_per_step` per agent per step); after each agent action, with probability `send_probability`, `send_agent_messages` delivers an update templated from its activity/reflection/outcome to a remote agent (at most `max_outbound_per_step` per step).
- **cluster**: A logical grouping in which only agents in the **same cluster** can see and communicate with each other; `node_id` identifies the machine (leave blank to use `主机名-pid` automatically).
- **Agent partition**: Each machine uses `local_agent_ids` to specify the subset it is responsible for (when distributed mode is enabled and the value is non-empty, it **overrides** the top-level `agent_ids`); remote peers are discovered automatically from the relay directory by default, but can also be explicitly pinned using `peer_agent_ids`.

> The same relay server also serves as the backend for OpenClaw external agent access (with additional token authentication and tick clock synchronization); see [`docs/OPENCLAW_INTEGRATION.md`](../integrations/OPENCLAW_INTEGRATION.md).

### 11.2 Configuration (`CONFIG["distributed"]`)

| Field | Default | Purpose |
|---|---|---|
| `enabled` | `True` | Whether the local machine participates in distributed communication |
| `cluster` | `"default"` | Cluster name; **all machines must use the same value** |
| `node_id` | `""` | Machine identifier; leave blank to use `主机名-pid` automatically |
| `local_agent_ids` | `[]` | Subset of agents handled by the local machine; when distributed mode is enabled and the value is non-empty, it overrides `agent_ids` |
| `peer_agent_ids` | `[]` | Explicit remote peers; when empty, peers are discovered from the relay directory |
| `send_probability` | `0.18` | Probability of sending a message to a remote peer after each action |
| `max_outbound_per_step` | `1` | Maximum number of outgoing messages per step (if set to `0`, messages are received only, not sent) |
| `max_inbound_per_step` | `3` | Maximum number of incoming messages injected per agent per step |
| `message_max_chars` | `160` | Maximum length of a single message before truncation |
| `fail_fast` | `False` | Whether to raise an exception on relay errors or silently degrade |
| `relay.base_url` | `http://127.0.0.1:8877` | Relay address used by the client connection |
| `relay.timeout` | `3` | HTTP timeout (seconds) |
| `server.host` / `server.port` | `0.0.0.0` / `8877` | `serve-distributed` default binding |
| `server.state_path` | `output/distributed/relay_state.json` | Path for persisting server state |
| `server.max_messages` | `20000` | Maximum number of messages retained by the relay |

### 11.3 Running on two machines

**① Start the relay server on one machine (or on a separate machine):**

```bash
python generative_city_sim.py serve-distributed --host 0.0.0.0 --port 8877
# Seeing [distributed-relay] listening on http://0.0.0.0:8877 means success
```

**② Configure it on each node** (modify `config.py`, or override it using dashboard / `GAWORLD_CONFIG_OVERRIDES`):

```python
CONFIG["distributed"]["enabled"]           = True
CONFIG["distributed"]["cluster"]           = "myexp"        # All machines write the same one
CONFIG["distributed"]["relay"]["base_url"] = "http://<relay-ip>:8877"  # Remote machines fill in the reachable IP of relay
# Each machine is assigned a non-overlapping subset:
CONFIG["distributed"]["local_agent_ids"]   = [1, 2, 3]      # Node A
# CONFIG["distributed"]["local_agent_ids"] = [4, 5, 6]      # Node B
```

**③ Run each node normally:**

```bash
python generative_city_sim.py run
```

When an agent on Node A triggers an outgoing message, the message is delivered to the relay according to `to_agent`; the agent on Node B receives it during the next poll and sees “cross-machine communication message: …” in its perception.

> **Want to validate it on a single machine first?** After starting the relay, open two terminals and set `enabled=True`, `base_url=http://127.0.0.1:8877`, and `local_agent_ids` to two non-overlapping subsets to simulate two nodes on one machine.

### 11.4 How to observe it taking effect

```bash
curl http://<relay-ip>:8877/health                      # {"ok": true}
curl http://<relay-ip>:8877/snapshot                    # Cluster count / registered agent count / total message count
curl "http://<relay-ip>:8877/directory?cluster=myexp"   # See all agents registered on each machine
```

Run it together with `GAWORLD_LOG_MODE=verbose`; the perception context should contain a 「cross-machine communication message」 segment, and the number of messages in `output/distributed/relay_state.json` should also increase as the run proceeds.

### 11.5 Common Pitfalls

- **Cannot see each other** → Most likely, the `cluster` names differ, or `base_url` is still set to the default `127.0.0.1` (remote machines must specify a reachable IP for relay and allow that port through the firewall).
- **Duplicate agents** → The `local_agent_ids` **must not overlap** across machines; each agent should exist on only one machine.
- **No cross-machine messages at all** → Make sure relay has started and that the node `enabled=True` on each machine are correct; during debugging, set `fail_fast` to `True` so connection problems throw errors directly instead of silently degrading.
- **Receive only, do not send** (for example, when a machine is used only for observation) → Set `max_outbound_per_step` to `0`.

---

## 12. Dashboard User Guide

GAWorld includes a local Dashboard for web-based configuration, run control, memory inspection, and interviews, making it suitable for users who prefer not to use the command line.

Launch:

```bash
python generative_city_sim.py dashboard --port 8766
# Open http://127.0.0.1:8766/dashboard in the browser
```

Feature panels:

| Panel | Purpose |
|---|---|
| Configuration Editor | Edit simulation parameters (days, LLM routing, etc.) |
| Long-Period Fast-Forward | Select 「Long-Period Fast-Forward」 on the toolbar → a fast-forward mode that produces one brief per step; the adjacent 「Randomness」 slider controls the frequency of random events and the magnitude of state fluctuations (use it with a relatively large number of simulation days; see [3.1](#31-long-term-fast-forward-run-10--60--600-days)） |
| Step Unit | 「Step Unit」 dropdown on the toolbar: day / month / year. After selecting month or year, the duration field on the left changes to 「Simulation Months」/「Simulation Years」; entering 10 + years means running for ten years (see [3.2](#32-large-scale-simulation-using-month-and-year-as-time-units)） |
| Profile Editor | Edit agent profiles |
| Run Control | Start / stop the simulation |
| Trajectory Replay | Visually inspect agent movement trajectories |
| Memory Viewer | Inspect the memory contents of an individual agent |
| Interview Runner | Ask agents questions and view their answers |
| Log Viewer | View runtime logs in real time |
| Life Events | Schedule an event for a specified resident (birthday / illness / job change / unemployment / relationship breakdown…), with configurable title, description, intensity, and occurrence time. **「Job Change」 and 「Unemployment」 are not plain-text events**: they actually rewrite the person's occupation and income—selecting 「Job Change」 adds a 「New Occupation」 input field, and leaving it blank automatically transfers the person to a different industry (see the 「Employment Events」 row in [FEATURES](../FEATURES.md)） |
| External Systems | Observe and edit the world itself: currency systems, external environment generators, and external service connections (see [12.3](#123-external-systems-observatory)） |

**Configuration overrides**: Dashboard changes are written to `dashboard_config.json` and **override** the base configuration in `config.py` during runtime (`config.py` ← base, `dashboard_config.json` ← override). To restore the original values, delete `dashboard_config.json`.

### 12.1 Agent Studio (Single-Agent Builder/Viewer)

Click **「Agent Studio ↗」** in the console toolbar, or open `http://127.0.0.1:8766/site/dashboard/studio.html` directly. It focuses on **one** agent and presents and edits it in seven steps, with every field corresponding to GAWorld's actual seed model:

| Step | Content | Data Source |
|---|---|---|
| 1 Identity | Name, gender, age, household registration, place of residence, narrative profile | State CSV + profile MD |
| 2 State · Personality | Nine `[0,1]` state variables (sliders + editable radar chart) | State CSV |
| 3 Abilities · Skills | Global skill library | `data/skills` |
| 4 Memory | Episode/habit/intention/schedule counts + memory graph | `output/memory` |
| 5 Social · Relationships | Real Dunbar layers (inner/close/acquaintance/weak) + closeness ranking; **family editor panel** (marital status / partner / children / elder co-residents) | `output/memory/*_relationships.json`; see Families in [12.5](#125-family-dashboard-card-and-workbench-editor-panel) |
| 6 Behavior · Goals | State dials that drive behavior | State CSV |
| 7 Review · Deploy | Summary, optional interview, save, run the simulation using this resident | — |

**Write-back rules**: State variables and identities are written to the state CSV (`data/hangzhou_agents_state_init.csv`) and **synchronized** into the `**核心状态变量**` and `**研究增强变量初始化**` locations in the profile MD (the CSV is the source of truth to prevent drift); narrative edits are written to the profile block; "Create" appends one CSV row and one profile block (reusing the import-agent format and preserving the BOM). The social and financial panels read simulation artifacts and gracefully degrade to placeholders when no simulation has been run.

**Backend APIs** (`gaworld/apps/dashboard_server.py`): `GET /api/agents/{id}/state`, `GET /api/agents/{id}/detail`, `GET /api/skills`, `POST /api/agents/{id}/state`, `POST /api/agents` (Create). Tests: `tests/test_dashboard_studio.py`.

---

### 12.2 Population Studio (Population Generation and Group Simulation)

Agent Studio creates one resident; Population Studio creates a town and simulates it through group simulation. Use the console's **Population and Group** tab, or go directly to `http://127.0.0.1:8766/site/dashboard/population.html`.

Five steps: **Select Template → Population Structure → Psychological State → Run Simulation → Inspect Results**.

- After selecting a preset in Step 1, you will see what kind of population it represents and when you should use it; the random-seed explanation says, "Change the number and you get a different batch of people; enter the same number again and you get the original batch."
- Step 2 provides a **target vs. actual comparison table**: knobs that miss their targets show the relative deviation instead of pretending the target was met; it also includes an age pyramid, an income Lorenz curve, and a social-network degree distribution.
- The radar chart in Step 3 shows the **mean + P25–P75 envelope**—a group is a distribution, and plotting only a mean polygon would produce false positives.
- Step 4 lets you select a **backend model** (a provider configured in `gaworld/llm/providers.py`, such as local ollama). Once the run finishes, it displays a daily group briefing and the **measured** number of LLM calls.
- Step 5 turns the L1–L4 verdicts into a one-sentence conclusion + a "Can be used for / Should not be used for" list, and turns the three generated population files into directly clickable links (with previews of the first few lines).

All metrics are **labeled bilingually** ("压力 stress"). Labels come from the `labels` field in `GET /api/population/schema`—the panels no longer maintain their own copies of Chinese names, so the same metric cannot take on two different forms across cards.

A permanent **Parameter Health Check** appears on the right: it generates no people, returns instantly, and directly identifies which knob to adjust when parameters conflict, along with the reachable range.

**Backend APIs** (`dashboard_server.py` forwards to `gaworld/apps/population_api.py`): `GET /api/population/schema`, `POST /api/population/preview`, `POST /api/population/generate` → `job_id`, `GET /api/population/jobs/{id}`, `POST /api/population/group-run`, `POST /api/population/validate`. Both generation and simulation are asynchronous jobs. Tests: `tests/test_dashboard_population.py`.

---

### 12.3 External Systems Observatory

> This section is a **summary**. For the complete tutorial (including the principles of intervention mechanisms, conservation accounting, and the full parameters and APIs), see
> [External Systems Tutorial](EXTERNAL_SYSTEMS_TUTORIAL.en.md).

The first two panels target the **agent**; this panel targets **the world itself**. Use the console's **External Systems** tab, or go directly to `http://127.0.0.1:8766/site/dashboard/external.html`.

Three subpanels, each with observation on the left and editing on the right:

| Subpanel | Observe | Edit |
|---|---|---|
| **Monetary System** | Cycle stage, inflation, unemployment, cumulative price index, three sector pools for corporations/government/banks, currency-conservation curve and drift, wealth distribution and Gini coefficient, and population-wide daily revenue and expenditure | Interventions in **running** simulations (changing macroeconomic state and injecting funds into sector pools) + the complete `CONFIG["economy"]` tree |
| **External Environment** | Natural, economic, policy, and technology events from recent days in `timeline.jsonl`, with severity and impact labels | `external_environment`, `environment`, `policy_events` (scheduled policy shocks) |
| **External-facing services** | Immediate connectivity probing for external environment services and distributed relays, LLM routing, news cache status | The above service configurations + `external_rag`, `news`, `llm.routing` (model lists are read-only; credentials are not exposed) |

**The configuration form grows from the configuration itself**: `economy` A single subtree has about 120 leaves; the panel renders controls according to the JSON shape, while the backend coerces the patch according to the types in the existing configuration (`"0.09"` → `0.09`), discards unknown keys, and reports them in the response. About 150 knobs are therefore editable, and adding a new knob requires no panel code changes.

**No need to memorize terminology**: almost every metric and knob has a **?** beside it; hovering over it gives a plain-language explanation of “what this number means and what changing it will do”—for example, the unemployment rate explicitly tells you that it does not actually make anyone lose their job. The descriptions are in `external.js`’s `HELP` table and use a two-level lookup by “full path → final key name,” so `unemployment_rate` in social security and the unemployment rate in macroeconomics are not explained as the same thing. `help.js` is reused (`data-help` properties + dark popover, with keyboard focus support).

**The two kinds of “changes” must be distinguished**:

- A **configuration** is written to `dashboard_config.json` and takes effect on the **next** run, making it suitable for controlled experiments;
- An **intervention** is written to `output/economy/interventions.json` and consumed by a running simulation at the **next day boundary**.

Do not write interventions into `output/economy/macro_state.json`—that is an *artifact* of the run. The simulation rebuilds the macro state from configuration at `on_simulation_start` and never reads it back, so changing it may appear to take effect while actually doing nothing. Interventions run **after** cycle advancement, so the values you set will not be multiplied away by that day’s cycle drift; however, that day’s price accumulation has already been completed, so the inflation rate you set will only participate in accumulation starting the next day. Prices are only posted to the ledger when `economy.macro.inflation` is enabled (by default, it is only displayed). Funding the department pool simultaneously shifts the conservation baseline `initial_system_total`, so the daily audit records intentional funding as funding rather than reporting drift (missing money).

**Backend API** (`dashboard_server.py` forwards to `gaworld/apps/external_systems_api.py`): `GET /api/external-systems/{overview,health,interventions}`, `POST /api/external-systems/{config,interventions,interventions/cancel}`. Tests are in `tests/test_dashboard_external_systems.py` and `site/dashboard/external.test.js`.

---

### 12.4 Parallel Worlds Laboratory

Console “**Parallel Worlds**” tab → `http://127.0.0.1:8766/site/dashboard/worlds.html`. [Interactive version of §9.1](#91-parallel-worlds-two-or-more-branches): **design on the left, observe on the right**].

On the left, define what differs between worlds: experiment settings (days / seed / residents / model / concurrency, identical across all worlds), world cards (rename, set as baseline, duplicate, delete), and the event list for each world (day / time / name / description). Three templates (layoff shock / traffic restriction intensity / placebo control) can be opened and edited directly.

On the right, see what difference resulted:

| Card | What to read |
|---|---|
| Divergence chart | Distance from the main trunk＝degree of divergence; hollow point＝the fork step; filled point＝event location |
| Trajectory comparison | Population mean trajectory for a metric; switch metrics, view only the difference from the baseline, or hover for readings |
| Distance from the baseline | Stepwise divergence curve + divergence threshold line |
| Terminal differences | Final value / mean difference for each metric in each world relative to the baseline, sorted by absolute difference |
| Who was changed | Per-person degree of divergence, sorted by magnitude |

Deselecting a world in the legend hides it across all four charts simultaneously. The “frame-by-frame replay” link at the bottom sends any world’s trajectory to the [simulation replay page in §12](#12-dashboard-user-guide)—each world is a complete simulation.

At runtime, progress is displayed for each world at the bottom (`排队中 → 运行中 D2 → 完成`). A failure in one world does not affect the others; the failure reason (quota, unable to connect to the model, etc.) is displayed as-is, and the complete logs are in `worlds/<world_id>/run.log`. Only one experiment may run at a time.

The history dropdown can open any previous experiment, including **existing `compare-event` results**—they will be adapted on the spot and opened as new charts for a two-world experiment, with nothing changed on disk; directories that crashed partway through and left no state data will be listed as 「(No Data)」 rather than hidden.

---

### 12.5 Family: Dashboard Card and Workbench Editor Panel

The family has two entry points on the panel, and they intentionally show **different things**—because they are not asking the same question.

The **main panel's "Family Structure" card** (next to "Character Settings") answers "What family is this run using?", so it reads the run artifacts persisted by the recorder: number of households / number of married couples in the simulation / number with children / proportion of singles, housing-type distribution bars, and the current selected resident's co-residents, family members living elsewhere, and cumulative child-rearing and eldercare spending for this round. Before any simulation has been run, it is an empty card rather than an error.

The **family editor panel in Step 5 of the workbench** answers "What will the next round become after I save?", so it **re-derives** the assignments and displays the results for you.

There is a constraint that must be clarified first: **families are re-derived at the start of every run from (roster, configuration, seed)**. Therefore, edits in the workbench **cannot be "changes to results"**—such changes would be overwritten on the next run. The panel writes **overrides**, which are persisted to `data/family_overrides.json` and read by the allocator **during assignment**. Therefore, once you specify a family and save it, the housing type, co-residence, schedules, and accounts will all follow automatically.

Four items can be changed, each with an "Auto" option:

| Item | Semantics |
|---|---|
| Marital status | Left blank = sampled by age group; otherwise fixed as unmarried / married / divorced / widowed |
| Spouse | Auto / **No spouse** (none is generated even if the status is married) / another resident from the specified list / an out-of-simulation character |
| Children | Unchecked = sampled according to the fertility rate; checked and left blank = **fixed as having no children**; otherwise, enter each child's name / gender / age / whether they live with the resident |
| Co-resident elder | Same as above |

"Unchecked" and "checked and left blank" are two different things; do not confuse them: the former means "you draw it," while the latter means "I said there are none."

**Specifying an in-simulation spouse is a declaration about another person**: it takes effect in both directions, the two automatically share a residence, and a resident originally paired with the other person automatically falls back to an out-of-simulation spouse, **bypassing the age-gap restriction** (you are deliberately overriding demographics, and the matcher should not quietly veto you). Two contradictory specifications are resolved by ascending resident ID, and conflicts are displayed directly in the panel.

Clicking "Save and Preview" writes to disk and immediately displays the new results; clicking "Restore Automatic Generation" removes this override. Both actions affect only the **next run**, not the round currently in progress.

Backend `gaworld/apps/family_api.py`: `GET /api/family/overview` (card), `GET /api/family/preview?agent_id=N` (editor), `POST /api/family/override`.

### 12.6 Group Interview Panel

Console "Group Interview" tab → `/site/dashboard/survey.html`. Three steps:

1. **Select respondents** — The city dropdown allows either "All Cities" or a specific city; the roster is read directly from the city bundle (`data/cities/<slug>/`), so respondents can be selected across cities. In addition to individual residents, you can select **cohort group agents** (divided by "Group Division Dimension": age group / household registration / gender / district), with each group agent answering on behalf of an entire group. The right panel displays the number of respondents, the number of people represented, and the **number of model calls** in real time.
2. **Create questions** — For each question, select a question type (open-ended / multiple choice / true-or-false); for multiple-choice questions, enter the options and allow multiple selections if needed; each question may include an image or URL; optionally select the model used to answer.
3. **View results** — For each question, provide a summary, option statistics (number of respondents / number represented / proportion), and grouped distributions by city / age group / gender / household registration / district (only dimensions in which the samples actually differ are plotted), followed by each respondent's verbatim response. "Continue with Follow-up Questions" asks another round in the same session, and "Download Full Markdown" exports the document.

Running a round is a **background task**: one subprocess per city, with a progress bar describing each step. Only one round is allowed at a time (two concurrent rounds appending to the same session file would corrupt the record).

Backend `gaworld/apps/interview_api.py`: `GET /api/interview/roster`, `POST /api/interview/plan` / `run`, `GET /api/interview/jobs/<id>`, `GET /api/interview/sessions[/<id>[/export]]`. Sessions are stored at `output/interviews/<session_id>/`. See the [Group Interview Tutorial](GROUP_INTERVIEW_TUTORIAL.en.md)] for details.

---

## 13. Large-Scale Populations: Population Synthesis and Group Simulation

> This section is a **summary**. For the full tutorial (including all parameters, the cost table, and the rationale for the decision thresholds), see
> [Group Simulation Tutorial](GROUP_SIMULATION_TUTORIAL.en.md).

In individual simulation, each agent must complete the full cognition pipeline multiple times per day—running 500 agents for one day requires approximately **100,000 LLM calls**. Group mode adds a coarser layer: the population is divided into **cohorts (groups)**, with each cohort requiring only **1** LLM call per day, while a small batch of individuals is promoted to full fidelity each day according to the budget.

### 13.1 Three commands

```bash
# Build a 500-person town (do not write files; only view the results)
python -m gaworld.population --preset cn_county_town --size 500 --seed 42 --check

# Run a 7-day group simulation (zero LLM cost)
python -m gaworld.group --size 500 --days 7 --no-llm

# Verify which types of research questions this approximation can answer (exit with code 1 if the watershed layer is outdated)
python -m gaworld.group.validate --size 100 --days 14 --network-coupling 0.7
```

Use `python -m gaworld.population --size 500 --name my_town --out data/town` to write the files. The resulting state CSV and profile Markdown are **fully consistent with the existing formats** and can be entered directly into `CONFIG["csv_path"]` / `CONFIG["md_path"]` without any changes to `build_agent`.

### 13.2 Where the cost comes from

500 people × 30 days, measured call by call (full-individual baseline: 2.97 million calls):

| Materialization budget | cohort layer | Materialization layer | Total | Relative to full-individual |
|---|---|---|---|---|
| 0 | 1,140 | 0 | 1,140 | 2605× savings |
| **20** (default) | 1,140 | 118,800 | 119,940 | **25× savings** |
| 50 | 1,140 | 297,000 | 298,140 | 10× savings |

**The cohort layer is almost free; the cost is almost entirely determined by `--budget`.** Adjusting group granularity has little impact on cost.

### 13.3 When it can and cannot be used

| Research question | Suitable? |
|---|---|
| Population-distribution metrics, policy treatment effects and subgroup heterogeneity, proportion of extreme individuals | ✅ |
| Opinion diffusion, polarization, minority tipping | ⚠️ Network coupling must be enabled, followed by confirmation through the validation gate |
| Complete life narrative of a single resident | ❌ Use individual mode, or set them to `--focal` |

This is not a guess: the validation gate’s four-layer determination will tell you directly. **L2 (network level) and L4 (causal response) are the dividing line.**

Key empirical result: without network coupling, L2 will always fail, and **this cannot be solved by parameter tuning**—passing L2 requires materializing more than 80% of the population, which amounts to abandoning the cohort layer. After enabling a zero-mean within-group graph coupling term (`network_coupling=0.7`), all four layers pass.

> ⚠️ 0.7 is calibrated against the reference process within the validation gate and is **not a universal constant**. After switching to the real LLM-driven individual layer
> it must be recalibrated. The default is `0.0` (disabled).

### 13.4 Bonus: a performance fix unrelated to groups

The number of ticks in individual mode actually grows **superlinearly** with the number of agents: the main timeline is the **union** of a fixed grid and each agent’s LLM-generated schedule times, and the LLM-generated `HH:MM` has no alignment logic.

```python
CONFIG["time_step_minutes"] = 30
CONFIG["time_grid_snap"] = True    # Default False
```

Once enabled, the number of ticks is always equal to `1440 / step`, regardless of population size. **Setting only `time_step_minutes` is not enough**—that merely establishes a lower bound on the number of ticks. It is disabled by default because it changes intraday timing.

---

## 14. Configuration and switches overview

Basic configuration entry point: `config.py` (the actual stratification is in `gaworld/settings/`). Common fields:

| Configuration | Function |
|---|---|
| `agent_ids` / `sim_days` / `seconds_per_day` | Participating agents, simulation days, real seconds per day |
| `long_run` | **New**: long-horizon fast-forward (one summary per step, skip the intraday time loop; `--fast-forward` is equivalent; `long_run.randomness` controls emergencies and fluctuations, see [3.1](#31-long-term-fast-forward-run-10--60--600-days)); `long_run.unit` = `day`/`month`/`year` determines the length of a step; month or year must be used when running for multiple years, see [3.2](#32-large-scale-simulation-using-month-and-year-as-time-units) |
| `llm.routing.default` / `llm.routing.tasks` | Default provider / per-task override |
| `economy` | Personal income tax, social security, Engel consumption, investment, macroeconomic cycles, shocks, sector-pool conservation, credit (`credit`), inter-agent routing (`routing`), acquaintance lending (`friend_loans`); **can be visually edited in the console’s “External Systems” tab**, see [12.3](#123-external-systems-observatory) |
| `family` | **New**: Family and Household—marital status distribution, pairing (including `in_sim_pair_share` as a modeling knob), fertility, co-residence, family responsibilities, family finances, family events, and intra-household emotional contagion; **can be visually edited in the “Family and Household” section of the configuration panel**, with per-person assignment described in [12.5](#125-family-dashboard-card-and-workbench-editor-panel) |
| `interests` | Interest / skill development (switches, caps, insertion propensity, persistence, end-of-day decay `decay`, interest-set evolution `evolution`) |
| `personality` | **New**: Big Five personality (OCEAN, plugin `big_five`, default ON)—`channels` switches for the `rules` / `prompt` / `voice` channels, with `strength=0` as the control group, plus `style_fit_amplitude` / `modifier_band` / `residual_ratio`, anchor-sentence rendering `prompt.*`, personal emotion baseline `emotion_baseline.*`, and population priors when no calibration file is available `sampling.*`; see [5.8](#58-big-five-personality) |
| `dynamic_behavior` | Dynamic behavior system switches |
| `travel` | **New**: Leaving the city—triggers for business trips / visiting relatives / travel, destinations, duration, ticket prices, and out-of-town expenses; `max_away_share` is the cap on the number of people away (**default OFF**; runs before and after enabling it are not comparable); see [5.9](#59-leaving-the-city-business-trips--visiting-relatives--travel) |
| `environment.local_physical` / `.anomaly` / `.replan` / `.spatial_preferences` | **New**: Physical perception and reactive replanning |
| `local_physical.rooms` | **New**: Indoor rooms—household allocation, room assignment based on activities, and encounters only when sharing a room; when venue capacity is also enabled, capacity is calculated per room (**default OFF**; see [Indoor Room Design](../proposals/2026-10-04-indoor-rooms.md)) |
| `external_environment` | External environment generator: daily probabilities for four event types, weather pool, generation method (`llm` / rules), and intraday emergencies (editable in the panel; see [12.3](#123-external-systems-observatory)) |
| `external_environment_service` / `environment_server` / `external_rag` / `news` | External service connections: remote environment services, external information injection, and news sources (editable in the panel, with immediate connectivity checks) |
| `skills` | **New**: Skill library (global catalog, injection switch, per-prompt cap) |
| `memory.skill_consolidation` | **New**: Experience → Skill distillation (default OFF) |
| `real_work` | **New**: Real-world task system |
| `intervention` | PolicySim-style intervention evaluation |
| `policy_events` / `distributed` | Policy events / multi-agent communication (relay; see Section 11 for details) |
| `time_grid_snap` | **New**: Schedules aligned to the `time_step_minutes` grid, with the tick count fixed at `1440/step` (default OFF; setting only `time_step_minutes` is insufficient; see [13.4](#134-bonus-a-performance-fix-unrelated-to-groups)) |
| `simulation_mode` / `group.*` | **New**: `simulation_mode: "group"` enables group mode in the main run with **day-by-day fast-forward**—the group advances most people, `group.materialization_budget` runs ordinary fast-forward briefings for individuals, `group.audit_fraction` audits sample size for group error and automatically adds samples beyond `group.residual_alarm`; cannot be used for network diffusion problems, see [Group Simulation Tutorial §6.5](GROUP_SIMULATION_TUTORIAL.en.md#65-group-mode-in-the-main-run) |
| `group.enabled` | **New**: `GroupPlugin` — publish cohort assignments and day-by-day drift to the recorder during individual runs; observation only, with no behavioral changes |

Log mode: `GAWORLD_LOG_MODE=simple|verbose`; `GAWORLD_LOG_LEVEL=DEBUG` displays token / latency.

> Dashboard modifications are written to `dashboard_config.json` and override `config.py` at runtime; when model routing does not behave as expected, check both locations.

---

## 15. Output File Map

```
output/
├── logs/        run.log（完整）、agent_<id>.log
├── memory/      agent_<id>.json、agent_<id>_episodes.jsonl
│                agent_<id>_growth.json、growth_profiles.json
│                agent_<id>_env_preferences.json   ← 新：地点规避偏好
│                agent_<id>_skills/*.md            ← 新：私有 Skill
│                vector_db.sqlite
├── economy/     daily_ledger.csv（含 debt 列）、wealth_snapshot.csv、macro_state.json
│                sectors.json、conservation_audit.csv    ← 新：部门池 + 每日守恒审计
│                interventions.json                      ← 新：货币干预队列（面板写入，仿真在日边界消费）
│                agents/agent_<id>_ledger.csv、agent_<id>_snapshot.json
├── environment/ timeline.jsonl
├── intervention/intervention_metrics.csv
├── network/     social_network.png
├── records/     family.{summary,household,agent,finance}.jsonl  ← 新：家庭结构与家庭开支
│                travel.{depart,return}.jsonl                 ← 新：离城出行（谁、去哪、几天、多少钱）
│                （以及其它插件的统一事件流）
├── traits/      agent_traits.csv        ← 新：本次运行实际生效的五维人格分、来源与启用通道
│                calibration_audit.csv   ← 新：标定脚本产出的审计表
├── visualization/ simulation_trace.json、latest_frame.json
├── work/        capabilities.json、queue.jsonl、market.jsonl、agent_<id>/<task_id>/  ← 新
├── comparisons/ <事件名>/comparison_summary.md、comparison_metrics.csv
├── interviews/  <session_id>/session.json、report.md          ← 新：群体采访
│                <session_id>/round-<n>/（每城市的任务与原始回答、附的图片）
│                跨城市的会话不属于任何一座城，所以不在 output/cities/ 下
└── parallel_worlds/ <实验名>/divergence_summary.md、divergence_metrics.csv  ← 新：平行世界
                     report.json、experiment.json、worlds/<world_id>/（每个世界一棵完整产物树）
```

---

## 16. Frequently Asked Questions

**Q: Error indicating a missing API key** — Check whether the environment variable is set and whether `config.py` in `llm.routing.default` points to the configured provider.

**Q: The run is very slow** — Decrease `sim_days`, reduce `agent_ids`, disable `intervention` / `dynamic_behavior`, and use a faster model; if `real_work` is enabled, lower `max_concurrent_tasks` or disable it first.

**Q: Behavior becomes abnormal after changing the configuration** — The simulation has stateful memory, so run `reset` before `run`.

**Q: A new feature appears not to take effect** —
1. Physical awareness: Confirm `CONFIG["environment"]["local_physical"]["enabled"]=True` and use `verbose` to check whether “the physical environment around you” appears in perception; P4 also requires the top-level `stateful=True` before it is persisted.
2. Skill injection: Confirm `CONFIG["skills"]["inject_into_*"]=True` and ensure that the agent actually holds or has mounted the Skill.
3. Real work: Confirm `CONFIG["real_work"]["enabled"]=True` and check `WorkerPool started`; if the agent cannot receive a job, the market most likely has no job matching its `job_label` or the daily quota has been exhausted.

**Q: Automatically distilling a private Skill produces no file** — It is OFF by default and requires `CONFIG["memory"]["skill_consolidation"]["enabled"]=True`; it is also skipped when there are fewer than `min_episodes` recent episodes (default 4).

**Q: Restoring the original configuration after changing it in the Dashboard** — Dashboard modifications are written to `dashboard_config.json` and override `config.py` at runtime; deleting the file restores the original configuration in `config.py`.

**Q: The memory file appears to be garbled** — It is in JSON format; use `cat output/memory/agent_31.json | python -m json.tool` to format it for viewing.

**Q: The complete Python test suite reports errors** — Some test cases require Python ≥ 3.11, so it is recommended to run `pytest tests` on 3.11+.

---

## 17. Command Quick Reference

```bash
# Basic
python generative_city_sim.py run                  # Run simulation
python generative_city_sim.py run --sim-days 600 --fast-forward  # Long-duration fast-forward: one daily briefing per day
python generative_city_sim.py run --sim-months 24  # Large time span: one month at a time, one monthly briefing per person
python generative_city_sim.py run --sim-years 10   # Large time span: one year at a time (10 years × 50 people ≈ 500 calls)
python generative_city_sim.py reset                # Reset (from Day 1)
python generative_city_sim.py --help               # Help

# Services
python generative_city_sim.py dashboard --port 8766
python generative_city_sim.py serve-viz --port 8000
python generative_city_sim.py serve-distributed --host 0.0.0.0 --port 8877

# Interview / RAG / Create
python generative_city_sim.py interview --agent-id 31 --question "..."
python -m gaworld.interview --spec round.json --out answers.json   # Group interview: the one for a certain city
python generative_city_sim.py rag-add --agent-id 31 --text "..."
python generative_city_sim.py rag-import --agent-id 31 --file ...
python generative_city_sim.py create-agent-from-social --url "..."

# Experiments / Map
python generative_city_sim.py compare-event --event-name "..." --sim-days 3 --seed 42
python generative_city_sim.py parallel-worlds --spec worlds.json --fast   # N parallel worlds (Section 9.1)
python scripts/generate_citymap.py --description "..."

# Population synthesis and group simulation (see Section 13 / GROUP_SIMULATION_TUTORIAL.md for details)
python -m gaworld.population --size 500 --seed 42 --check          # Preview without writing files
python -m gaworld.population --size 500 --name my_town --out data/town
python -m gaworld.group --size 500 --days 7 --no-llm               # Group simulation at zero cost
python -m gaworld.group --size 500 --days 7 --focal 7,42 --no-llm  # Track specified residents
python -m gaworld.group --size 500 --days 7 --network-coupling 0.7 --no-llm  # Enable social graph coupling
python -m gaworld.group.validate --size 100 --days 14 --network-coupling 0.7

# Logging mode
GAWORLD_LOG_MODE=verbose python generative_city_sim.py run
GAWORLD_LOG_LEVEL=DEBUG  python generative_city_sim.py run
```

---

## 18. Microkernel Plugin Architecture: Extending GAWorld

Since 2026-07, all GAWorld subsystems (interventions, skills, interest growth, life events, economics, physical awareness, real work, dynamic behavior, and spatial preferences) have run on a unified microkernel plugin interface. This means that three types of operations that previously required source-code changes can now all be performed through configuration:

### 17.1 Cognitive Ablation Experiments: Changing Pipeline Order

Each agent step is a sequence of 12 named stages. To perform an ablation experiment such as “What happens to an agent without reflection?”, simply omit the corresponding stage in the configuration:

```python
CONFIG["pipeline"]["agent_step"] = [
    "prepare", "perceive", "interrupts", "plan", "adjust_activity",
    "move", "select_action",              # Omit "reflect" = ablate reflection
    "update_state", "broadcast", "memorize", "record",
]
```

You can also insert a custom stage at any position (using an import path in the `"my_pkg.stages:deliberate"` form), with the stage signature being `fn(agent, step, ctx)`. Note that `prepare` and `record` are structural stages (hook emission and log persistence occur within them), so the ablation target should be an intermediate cognitive stage.

### 17.2 Writing Plugins: Adding Subsystems Without Changing the Core

A minimal plugin—enabling agents to hear rumors during perception:

```python
# my_pkg/rumor.py
from gaworld.kernel import Plugin

class RumorPlugin(Plugin):
    id = "rumor"
    def setup(self, ctx):
        ctx.bus.on("perception.compose", self.inject)
    def inject(self, hook_ctx):
        return ["有人跟你提起：城东要修新地铁线（真实性存疑）"]
```

Choose one of two activation methods:

```python
# Configuration declaration (the path only needs to be importable)
CONFIG["plugins"] = [{"class": "my_pkg.rumor:RumorPlugin"}]
```

```toml
# 或 pip 包的 entry point（安装即自动装配）
[project.entry-points."gaworld.plugins"]
rumor = "my_pkg.rumor:RumorPlugin"
```

For the event catalog (21 events, including perception injection, interrupt collection, action filtering, state effects, and episode assembly), the three hook semantics (observe / collect / filter), and state and data ownership conventions, see the Plugin Author’s Guide](../dev/PLUGIN_AUTHORING.en.md). The 9 built-in plugins are themselves the best reference implementations.

### 17.3 Runtime Interventions: Changing the World While the Simulation Is Running

`Controller.intervene` provides auditable runtime interventions (every call is recorded in `output/records/controller.intervention.jsonl`):

```python
sim.controller.intervene("set_agent_state", sim, agent_id=31, key="stress", value=0.8)
sim.controller.intervene("update_config", sim, path="economy.credit.apr", value=0.15)
sim.controller.intervene("inject_life_event", sim, event={"title": "老友来电", "day": 2, "time": "19:00", "agent_ids": [31]})
sim.controller.intervene("remove_agent", sim, agent_id=7)   # Takes effect at the next day boundary
```

They can be called from plugin hooks, tests, or notebooks (`sim` is `hook_ctx["sim"]` in the hook context).

### 17.4 Action Validation

The `move` action passes through the Controller validation chain: `location_exists` (enabled by default, blocks hallucinated locations) and `venue_open` (disabled by default—hard-blocking access to enclosed venues changes simulation dynamics; enable `CONFIG["controller"]["validators"]["venue_open"] = True` when needed). Rejected actions are written to the audit log, and the reason appears in the agent’s perception at the next time step ("The previous action was blocked: …"), allowing the agent to respond.

---

## Related documentation

- [English README](../../README.en.md) · [Chinese README](../../README.zh-CN.md)
- [Documentation index](../README.en.md) — the entry point for all documentation, organized by “what you want to do”
- [Plugin author guide](../dev/PLUGIN_AUTHORING.en.md) · [Microkernel architecture design](../proposals/2026-07-11-microkernel-plugin-architecture.md)
- [Physical environment perception and reactive replanning](../dev/physical_env_perception_changelog.md)
- [Skill system design and usage](../design/SKILL_SYSTEM.md)
- [Real work system — usage](REAL_WORK_USAGE.md) · [design](../design/REAL_WORK_DESIGN.md)
- [External systems tutorial](EXTERNAL_SYSTEMS_TUTORIAL.en.md) (currency system / external environment / observation and editing of external services)
- [Parallel worlds tutorial](PARALLEL_WORLDS_TUTORIAL.en.md) (multi-branch counterfactual experiments: design, chart interpretation, dose-response, and placebo controls)
- [Group simulation tutorial](GROUP_SIMULATION_TUTORIAL.en.md) · [design](../design/GROUP_AGENT_DESIGN.md)
- [Project structure](../reference/PROJECT_STRUCTURE.md) · [Repository guidelines](../../AGENTS.md) · [Changelog](../../CHANGELOG.md)

---

## Related tutorial index

| Scenario | Tutorial |
| --- | --- |
| Create a city from scratch | [City tutorial](CITY_TUTORIAL.en.md) |
| Synthesize hundreds of residents from templates | [Group simulation tutorial](GROUP_SIMULATION_TUTORIAL.en.md) |
| **Batch import external users as residents** | **[Batch import tutorial](../guides/BULK_IMPORT_TUTORIAL.md)** |
| Distill a mental model from a real person | [Real-person distillation tutorial](../guides/PERSONA_DISTILL_TUTORIAL.md) |
| Sample the same group of residents across cities | [Parallel worlds tutorial](PARALLEL_WORLDS_TUTORIAL.en.md) |
| Send a questionnaire to a group and aggregate the results | [Group interview tutorial](GROUP_INTERVIEW_TUTORIAL.en.md) |
| Integrate external systems / ERP / customer service tickets | [External systems tutorial](EXTERNAL_SYSTEMS_TUTORIAL.en.md) |
| Adjust the social network among residents | [Social network tutorial](../guides/SOCIAL_NETWORK_TUTORIAL.md) |
| Run a benchmark for a group of residents to determine retention and elimination | [Colosseum tutorial](../guides/ARENA_TUTORIAL.md) |
| Play a game with residents (persuasion game, etc.) | [Playground tutorial](PLAYGROUND_TUTORIAL.en.md) |
