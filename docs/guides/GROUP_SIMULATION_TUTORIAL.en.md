# Group Simulation Tutorial

> **Type**: Tutorial | **Status**: ✅ Available | **Updated**: 2026-10-10 | [Document Index](../README.en.md)
> English | [中文](GROUP_SIMULATION_TUTORIAL.en.md)

> From “parameterizing a 500-person town” to “simulating it as a group” to “determining which questions this approximation can answer.”
> The entire process can be completed with **zero LLM cost**.
>
> Design document: [`GROUP_AGENT_DESIGN.md`](../design/GROUP_AGENT_DESIGN.md)｜Social network: [`SOCIAL_NETWORK_TUTORIAL.md`](./SOCIAL_NETWORK_TUTORIAL.md)

---

## Contents

- [0. What It Is and When to Use It](#0-what-it-is-and-when-to-use-it)
- [1. Five-Minute Quick Start](#1-five-minute-quick-start)
- [2. Generate the Population](#2-generate-the-population)
- [3. Group Simulation](#3-group-simulation)
- [4. Validation Gate: Is This Approximation Trustworthy?](#4-validation-gate-is-this-approximation-trustworthy)
- [5. Dashboard Panel](#5-dashboard-panel)
- [6. Feed the Generated Population into Individual Simulations](#6-feed-the-generated-population-into-the-individual-simulation)
- [6.5 Group Mode in the Main Run](#65-group-mode-in-the-main-run)
- [7. Parameter Quick Reference](#7-parameter-quick-reference)
- [8. Frequently Asked Questions](#8-faq)

---

## 0. What It Is and When to Use It

In GAWorld’s original individual simulations, each agent must go through the full cognition pipeline multiple times per day. This level of fidelity is appropriate for a few dozen agents, but it does not scale to hundreds—running 500 people for one day requires approximately **100,000 LLM calls**.

**Group simulation (group mode)** adds a coarser layer: it divides the population into several **cohorts**, each of which requires only **1 LLM call per day**, while also selecting a small number of individuals each day to run at full fidelity.

### When to Use It

| Research question | Use group mode? |
|---|---|
| Population-distribution metrics (how the distributions of income, mood, and need satisfaction change) | ✅ Suitable |
| Treatment effects and subgroup heterogeneity of policy shocks | ✅ Suitable |
| Extreme individuals, bankruptcy rates, and proportions of rare events | ✅ Suitable |
| Opinion diffusion, polarization, minority triggering, and information cascades | ⚠️ **Network coupling must be enabled**, and the validation gate must be run to confirm |
| A complete life narrative for an individual resident | ❌ Use individual mode, or set TA as focal |

This is not guesswork—see [§4 Validation Gate](#4-validation-gate-is-this-approximation-trustworthy); the four-layer decision will tell you directly.

### Three Concepts

- **Cohort**: a cell in attribute space (divided by `年龄段 × 行业 × 户籍` by default), yielding approximately 30–40 cohorts for 500 people. A cohort carries both a **mean** and **dispersion**—keeping only the mean reduces it to a “representative individual,” precisely what Kirman (1992) criticized.
- **Materialization**: selecting a batch of people each day according to the budget and running the entire individual pipeline for them. Four types: `focal` (those you explicitly choose to track), `event` (those involved in critical events that day), `tail` (outliers that the cohort mean cannot represent), `audit` (randomly sampled, **used to measure error rather than reduce it**).
- **Network coupling**: a zero-mean social-graph coupling term within a cohort. The cohort layer retains the mean, while the social graph determines who moves more within the group. **Without this, the validation gate’s L2 will definitely fail.**

---

## 1. Five-Minute Quick Start

```bash
# 1) Build a 500-person town (do not write files, just view the results)
python -m gaworld.population --size 500 --seed 42 --check

# 2) Run a 7-day group simulation (zero LLM cost)
python -m gaworld.group --size 500 --days 7 --no-llm

# 3) Validate whether this approximation is credible (a key step)
python -m gaworld.group.validate --size 100 --days 14 --network-coupling 0.7
```

If Step 3 fails, the **exit code is 1**, so it can be placed directly into CI.

---

## 2. Generate the Population

### 2.1 Preview (No Files Generated)

```bash
python -m gaworld.population --preset cn_county_town --size 500 --seed 42 --check
```

Output:

```
生成完成：500 人 | preset=cn_county_town seed=42
  IPF：2 轮，收敛，最大边缘偏差 0.0006
  关键指标（目标 → 实际）：
    median_age                 36.000 →     36.000
    employment_rate             0.680 →      0.692
    tertiary_rate               0.350 →      0.355
    income_median            6500.000 →   6500.000
    income_gini                 0.420 →      0.414
    household_mean_size         2.600 →      2.604
    mean_degree                12.000 →     12.000
  社交网络：3000 条边，平均度 12.0，聚类 0.115（随机图 0.024），平均路径 2.83，small-world σ=4.2
  被松弛的旋钮（相对误差最大的几个）：
    share_over_65          要求 0.14 → 实际 0.132 （偏差 5.7%）
```

**“Relaxed knobs” are the key.** Parameters that cannot be met are explicitly listed rather than pretending to have been met. In the example above, the elderly proportion differs by 5.7% because of integer rounding, which is acceptable; if any knob deviates by 30%+, your parameter combination has an inherent conflict, so change it.

### 2.2 Available Presets

| Preset | Characteristics |
|---|---|
| `cn_county_town` | Default, median age 36, employment rate 68%, median income 6500 |
| `cn_tier1_district` | Tier-1 urban district: younger population, higher education levels, high proportions of tech/finance workers, income 11000 |
| `aging_community` | Retirement community: median age 52, 65+ accounts for 34%, employment rate 42% |
| `college_town` | University town: median age 27, higher education rate 80%, shared housing 45% |
| `us_suburb` | American suburb: children account for 23%, home ownership 72%, Gini 0.48 |

Every preset passes the feasibility check on its own (a test locks this in).

### 2.3 Write Out the Files

```bash
python -m gaworld.population --size 500 --seed 42 --name my_town --out data/town
```

Produces three files:

| File | Contents |
|---|---|
| `my_town_state_init.csv` | **Exactly the same format** as `data/hangzhou_agents_state_init.csv` (including BOM) |
| `my_town_profiles.md` | A profile block with the same format as `data/hangzhou_profiles_with_names.md` |
| `my_town_manifest.json` | Complete spec, code reproducibility information, IPF convergence report, validation results |

Because the formats are exactly the same, **`build_agent` can read it without any changes** (see [§6](#6-feed-the-generated-population-into-the-individual-simulation)).

### 2.4 Fine-grained control with a JSON spec

```bash
cat > my_spec.json <<'EOF'
{
  "size": 800,
  "seed": 7,
  "name": "aging_town",
  "preset": "aging_community",
  "demography": { "median_age": 54, "share_over_65": 0.36 },
  "education_work": { "employment_rate": 0.38 },
  "income": { "median_monthly": 3800, "gini": 0.33 }
}
EOF

python -m gaworld.population --spec my_spec.json --out data/town
```

### 2.5 Parameter conflicts are blocked

Parameters are not mutually independent. For example, when single-person households account for 60%, the feasible range for average household size is `[1.4, 3.0]`:

```
1·s + 2·(1−s)  ≤  户均规模  ≤  1·s + max_size·(1−s)
```

Requiring 3.2 will produce an immediate error telling you which knob to turn:

```
[error] household.mean_size: 单人户占比 60% 且最大户规模 6 时，户均规模最多是 3.00，但设定为 3.20。
        建议：把 mean_size 降到 3.00 以下，调低 share_single_person，或放大 max_size。
```

Other checks of this kind include whether the median age is achievable, whether the employment rate + unemployment rate exceeds 100%, and whether three-generation households exceed the elderly supply.

---

## 3. Group simulation

### 3.1 Minimal run

```bash
python -m gaworld.group --size 500 --days 7 --no-llm
```

```
群体模拟完成：500 人 → 38 个群体，7 天
  LLM 调用（实测）：0
  实体化个体-天：140
  全个体模拟估算：693000（按 198 次/人/天）
  成本比：本次未调用 LLM（--no-llm），故不可比
  审计残差 L1 最大：0.0000
```

Under `--no-llm`, the group brief uses a deterministic fallback, making the entire run cost-free—ideal for tuning parameters, inspecting segmentation, and estimating costs.

### 3.2 Where the costs come from

500 people × 30 days, measured individually (mock LLM):

| Materialization budget | cohort-layer calls | Materialization-layer calls | Total | Relative to full individualization |
|---|---|---|---|---|
| 0 | 1,140 | 0 | 1,140 | **2605× cheaper** |
| 10 | 1,140 | 59,400 | 60,540 | 49× cheaper |
| **20** (default) | 1,140 | 118,800 | 119,940 | **25× cheaper** |
| 50 | 1,140 | 297,000 | 298,140 | 10× cheaper |

**Conclusion: the cohort layer is almost free, and costs are almost entirely determined by `--budget`.** Adjusting cohort granularity has little effect on cost.

### 3.3 Tracking specific residents

```bash
python -m gaworld.group --size 500 --days 7 --focal 7,42 --no-llm
```

focal residents run at full individual fidelity **every day**, even when the budget is exhausted, and will not be crowded out—silently dropping a person explicitly designated by the researcher is a failure mode that is difficult to detect.

### 3.4 Changing the segmentation dimensions

```bash
python -m gaworld.group --size 500 --axes age_band,district --days 7 --no-llm
```

Available axes: `age_band` `industry` `hukou` `employment` `gender` `district`. The more axes there are, the finer, more accurate, and more expensive the groups become. Entering an incorrect axis name will **produce an immediate error** rather than silently falling back to a coarser segmentation.

### 3.5 Enabling network coupling

```bash
python -m gaworld.group --size 500 --days 7 --network-coupling 0.7 --no-llm
```

This switch allows covariance between neighbors to be represented at the group level—**without enabling it, the L2 validation gate will definitely fail** (see §4). There is no additional cost; it is purely arithmetic over the existing social graph.

In Python:

```python
from gaworld.group.driver import GroupRunConfig, run_group_simulation

cfg = GroupRunConfig(days=7, materialization_budget=20, network_coupling=0.7)
result = run_group_simulation(agents, cfg, llm_fn=call_llm, neighbours=neighbours)
```

⚠️ Two safeguards:

- Using `network_coupling > 0` without passing `neighbours` (the social graph) will directly raise `ValueError`;
- When the CLI uses `--population` to read a state CSV, coupling cannot be enabled, and an explicit error will be raised—**there are no edges in the CSV**. Passing an intensity value that silently has no effect can lead people to believe the fix is working when it is not.

### 3.6 Using an existing population

```bash
python -m gaworld.group --population data/town/my_town_state_init.csv --days 3 --no-llm
```

Note that the state CSV has **no `industry` column** (the industry is inferred from occupation text at the individual level), so this path defaults to segmentation by `age_band,hukou`, resulting in substantially fewer groups (13 rather than 38 in the example above). To use the industry axis, generate it on the fly with `--size`, or pass complete agent records yourself through the API.

---

## 4. Validation gate: Is this approximation trustworthy?

**This is the most important step in the entire process.** Seeing only a "25× savings" without examining the validation verdict amounts to treating group mode as a free lunch.

```bash
python -m gaworld.group.validate --size 100 --days 14 --network-coupling 0.7
```

### 4.1 Four-layer verdict

| Layer | What it tests | Why it is listed separately |
|---|---|---|
| **L1 Distribution level** | Wasserstein-1 distance between the marginal distributions of key variables | Unlike the mean, it catches approximations whose "distribution collapses to a single point while remaining in the correct location" |
| **L2 Network level** | Covariation in states among neighbors (Moran's I) | Degree distribution and clustering are properties of the **static graph**, so the two layers are naturally identical, making the test tautological |
| **L3 Tails** | Proportion of extreme individuals, width of quantile intervals, time to first threshold crossing | The known failure mode of aggregate approximations is precisely **preserving the main distribution while flattening the tails** |
| **L4 Causal response** | Direction, magnitude, and subgroup heterogeneity of the ATE under the same policy shock | If an approximation matches the baseline but reverses the ATE, policy research will reach the opposite conclusion |

**L2 and L4 are the dividing lines**: if either layer fails, `gate_passed` is false and the exit code is 1.

### 4.2 Thresholds are not arbitrary

Both L1 and L2 verdicts are **relative to an empirically measured baseline**: first, run the reference layer against itself several times across seeds and measure its inherent run-to-run variation; the approximation passes only if its error falls within the same order of magnitude.

```
判定 = |群体 I − 参照 I| ≤ 2 × 参照层跨种子标准差
```

When a quantity is difficult to measure, tolerance is automatically loosened; when it is easy to measure, tolerance is automatically tightened. Absolute constants (such as "the ratio must be between 0.5–2.0") do not work here—empirical results show that the band is on the same order of magnitude as the estimator's own noise, so the verdict can flip depending on the seed.

### 4.3 Understanding the Output

```
✅ 通过  L2  网络级：邻居间的状态共变（Moran's I）是否落在参照层自身噪声量级内
          stress           参照 I=+0.069  群体 I=+0.090  比=1.28 z=0.87（容差 2.0σ，σ=0.025）
          emotion          参照 I=+0.035  群体 I=+0.139  （参照信号低于噪声地板，不参与判定）
```

- `z` is the standardized deviation, **and that is the criterion**; `比` is only a diagnostic for human readers.
- “Reference signal below the noise floor” means that the reference process itself did not generate a sufficiently strong contagion signal for this variable. Dividing two values close to 0 is meaningless, so it is excluded from the determination.
- When all four variables are **below** the floor, the entire layer reports **`⚠️ 无法判别`**—neither a pass nor a failure. If the watershed layer is indeterminate, the gate **does not count as passed**.

### 4.4 How to Set the Network Coupling Strength

N=100, 14 days, budget 20, 3 seeds:

| Coupling strength | 0.0 | 0.5 | **0.7** | 0.9 |
|---|---|---|---|---|
| Worst-case L2 z | 3.87 | 2.26 | **0.88** | 4.14 |
| Gate | ❌ | ❌ | **✅** | ❌ |

Too small = insufficient propagation (under-propagation); too large = overly aggressive propagation (over-propagation). Both extremes count as failures.

> ⚠️ **0.7 is not a universal constant.** It was calibrated for the reference process inside the validation gate (contagion weight 0.6).
> After switching to the real LLM-driven individual layer, it **must be recalibrated**—scan it using the same method and select the setting with the smallest z.
> The default is `0.0` (disabled) and must be explicitly enabled.

### 4.5 What This Gate Does and Does Not Validate

The reference layer runs the same transparent contagion process **agent by agent**. Therefore, it measures the error introduced by the step of “aggregating agents into a group,” which **does not equal** the reproducibility of group-level patterns with respect to the full 12-stage tick pipeline.

The latter requires a separate manual experiment: the tick stage (`gaworld/sim/_stages.py`) must read the complete run state, which can only be assembled by `run_simulation`. It cannot be adjusted externally or incorporated into CI.

### 4.6 How to Read the Validation Results on the Panel

CLI output is intended for people writing the methodology. The panel translates the same results into three sections:

**First section: a one-sentence conclusion.** “✅ This group simulation is credible” or “❌ It cannot be fully trusted yet.” The latter directly provides the most likely reason—in most cases, the coupling strength is still 0, prompting you to return to step 4, set it to 0.7, and rerun.

**Second section: a can-do / cannot-do checklist.** This explains what the four layers actually mean and is automatically divided into columns based on whether each layer passes:

| Layer | What you can use this run to do after it passes |
|---|---|
| L1 | Examine how overall distributions change (income, mood, and stress distributions) |
| L2 | Study phenomena transmitted through social networks, such as opinion diffusion, polarization, and word-of-mouth propagation |
| L3 | Examine marginalized groups (the proportion of people in extreme hardship) |
| L4 | Conduct policy experiments (how much impact a shock has and who is most affected) |

The failed items appear under “❌ Do not use for” on the right. This section is more important than any z value: it directly answers “Can the results of this run be used to draw conclusions?”

**Third section: a plain-language explanation of each item.** For every layer, it explains what the layer is asking, how far off this run was, and where the tolerance came from (“it was not chosen at random; first, each simulation was run several times with different random seeds, its own variability was measured, and that variability was then used as the ruler”). L2 also specifies which side of the discrepancy it is—“too weak” and “too strong” are completely different problems, but they look the same in terms of the z value.

The complete technical output (the kind shown in 4.3 above) is collapsed under “Expand full technical output” at the bottom, with nothing omitted.

> Implementation note: L2’s `ratio` is `NaN` when the reference signal is below the noise floor. Python’s `json.dumps`
> emits a bare `NaN`, which is **not valid JSON**—the browser’s `JSON.parse` will fail outright,
> so a single field prevents the entire validation result from being displayed. `job_status()` now uses `parse_constant`
> to consistently convert all non-finite floating-point values to `null`.

---

## 5. Dashboard Panel

```bash
python -m gaworld.apps.dashboard_server
# Open http://127.0.0.1:8766/console in the browser and switch to the 「人口与群体」 tab
```

The panel has five steps and is isomorphic with Agent Studio:

| Step | Content |
|---|---|
| 1 Select a template | preset / scale / seed; after a preset is selected, it displays what the preset is and when to use it |
| 2 Population structure | age, family, employment, and income controls + a **target vs. actual comparison table** + age pyramid / Lorenz curve / degree distribution |
| 3 Psychological state | nine-dimensional state means + **mean radar chart and P25–P75 envelope** |
| 4 Run the simulation | days / materialization budget / audit ratio / coupling strength / **backend model**; after the run, it displays a daily group briefing |
| 5 Inspect the results | plain-language interpretation of the four-layer determination + writes the population file and provides a directly accessible link |

Each step has its own primary button at the bottom (such as “Generate population →” and “Start simulation →”) and does not depend on the “Next” button in the footer—the primary action is hidden in a footer button whose label changes, so users who cannot find it may assume the feature is broken.

#### Several things on the panel are worth mentioning separately

**Presets have descriptions.** After selecting a template such as `college_town`, a card appears below explaining what kind of population it represents (for example, “a high proportion of students, many single-person households, and high mobility”) and when it should be used.

**The random seed is explained.** The page says, “Use a different number and you get a different group of people; enter the same number again and you get the same group of people”—rather than “byte-for-byte identical,” a phrase only implementers would understand.

**Metrics are labeled in both Chinese and English.** Labels such as “stress stress” and “economic security econ_security” come from the `labels` fields in the backend schema, so the panel no longer duplicates the Chinese names itself. Previously, identifiers were half Chinese and half English, making the same quantity look like two different things across cards.

**The output files can be opened directly.** After saving in step 5, three files are listed, each with “Open in a new tab ↗,” “Download,” and a collapsible preview of the first few lines:

| File | Description |
|---|---|
| State table State CSV | One row per person: id, name, age, household registration, residence + nine state variables |
| Profiles | A natural-language profile for each person, which the individual simulator reads to understand that person |
| Manifest | Complete parameters, fitting report, and validation results—this is what enables reproducibility of this group of people |

The links are repository-relative paths (the dashboard is statically hosted from the repository root), so they can be opened directly in the browser without searching through the file manager. The cards also show the absolute paths, which are what you should paste into `CONFIG["csv_path"]` / `CONFIG["md_path"]`.

**Validation results are stated in plain language.** See [4.6](#46-how-to-read-the-validation-results-on-the-panel).

**Choose a backend model.** The “Backend model” dropdown in step 4 lists the providers actually configured in `gaworld/llm/providers.py` (for example, ollama’s local model). It takes effect only when “Call a real LLM” is selected; if it is not selected, the default chain is used. Local models combined with group simulation are the most cost-effective option.

Two design reminders appear directly in the panel:

- **Coupling strength set to 0** → A yellow warning explains that this setting is suitable only for distribution-level and policy-effect-level questions.
- **“Call a real LLM” selected** → API charges will apply; this is disabled by default.

A persistent **parameter health check** panel on the right: purely mathematical checks, no people are generated, and it updates in real time with the sliders. When parameters conflict, it identifies which knob to adjust and displays the feasible range.

### API (you can also call it directly)

| Endpoint | Purpose |
|---|---|
| `GET /api/population/schema` | Knob contract (the panel’s single source of truth) |
| `POST /api/population/preview` | Feasibility preflight, with no generation |
| `POST /api/population/generate` | → `job_id` |
| `GET /api/population/jobs/{id}` | Polling progress |
| `POST /api/population/group-run` | Group simulation |
| `POST /api/population/validate` | Run the validation gate |

Both generation and simulation are **asynchronous jobs** (they return an id and polling progress), so generating 500 people does not freeze the browser.

---

## 6. Feed the generated population into the individual simulation

The generated file format is fully consistent with the existing data, so it can be substituted directly:

```python
# config.py / dashboard_config.json
CONFIG["csv_path"] = "data/town/my_town_state_init.csv"
CONFIG["md_path"]  = "data/town/my_town_profiles.md"
CONFIG["agent_ids"] = [1, 2, 3, 4, 5]   # Pick a few and run individual simulations
```

Validated: **all** 500 generated agents can be loaded through `build_agent`, and their map positions are valid.

⚠️ However, **do not** directly set `agent_ids` to 500 and run individual mode—that means starting with 100,000 LLM calls. For large-scale runs, use group mode, or first do the following.

### Incidentally: a performance fix unrelated to group simulation

The number of ticks in individual mode actually grows **superlinearly** with the number of agents: `build_master_timeline` takes the **union** of the fixed grid and each agent’s LLM-generated daily schedule times, and the LLM-generated `HH:MM` has no alignment logic.

```python
CONFIG["time_step_minutes"] = 30
CONFIG["time_grid_snap"] = True    # Default False
```

When enabled, the number of ticks always equals `1440 / step`, regardless of population size.

> ⚠️ Setting only `time_step_minutes` is **not enough**—that merely adds a lower bound to the number of ticks; the upper bound still grows with N.
> `time_grid_snap` must also be enabled. It is disabled by default because it changes the intraday timing, and traces from old runs are no longer byte-for-byte comparable.

---

## 6.5 Group mode in the main run

`python -m gaworld.group` is an independent driver whose individual layer is a placeholder, and its output is merely a group-run record. To let the console, parallel worlds, and the research workbench directly read a large-scale run, enable group mode in the main run:

```bash
# dashboard_config.json（或 GAWORLD_CONFIG_OVERRIDES）
#   "csv_path": "data/town/my_town_state_init.csv",
#   "md_path":  "data/town/my_town_profiles.md",
#   "agent_ids": 500,
#   "simulation_mode": "group",
#   "group": {"materialization_budget": 20, "audit_fraction": 0.03, "focal_ids": [7, 42]}
python generative_city_sim.py run --fast-forward --sim-days 30
```

**Only daily fast-forwarding is supported** (`long_run.enabled = true`, `unit = day`); otherwise, an error is reported before the run starts. In the per-tick loop, everyone must participate in perception, social interaction, and venue occupancy, so there is no way to put only some people through the full pipeline.

For each day:

1. **Start of day**: Select the people who will run separately that day—focal residents, the audit sample, and then the remaining slots are assigned to the people least represented by their groups (based on distance calculated from within-group dispersion). Each group makes one call, shifting its **other** members together according to the group’s changes.
2. **Fast-forward briefing** runs only for these individuals—this is the individual layer of ordinary fast-forward, not a placeholder.
3. **End of day** (before the daily boundary subsystems for the economy, family, and so on): their results are merged back into the group statistics; the audit sample’s own change minus the group’s prediction is that group’s **audit residual** for the day.

Groups only move the 7 state variables that the fast-forward briefing can also move (not `risk_preference` or `voice_propensity`); both layers describe the same set of quantities, and the audit compares the same thing.

The **shadow audit automatically adds samples**: when a group’s residual exceeds `group.residual_alarm` (default 0.08), its audit sample is multiplied by `audit_boost_factor` the next day (default 2, capped at `audit_boost_max` = 8 times); after `audit_cooldown_days` consecutive days (default 3) without an alert, it is reduced by one tier. Adding samples answers the question raised by the alert: does the residual mean that the group was not described well, or that those particular individuals happened to be sampled today?

**Artifacts** are the same as in a regular run: each resident’s state history (all 500 in `agent_state_history.csv`), the run manifest, plus three record tables:

| Record | Contents |
|---|---|
| `group.partition` | Group segmentation at the start of the run |
| `group.day` | Daily: list of individually run individuals (focus / tail / audit), changes and briefings for each group, audit residuals, alerts, audit multiplier adjustments, number of calls that day, and comparison with the “all-individual fast-forward” |
| `group.summary` | Entire run: number of days, number of calls, number of alerts, and groups whose audit sample was increased |

The console prints one line each day:

```
👥 Day 3：38 个群体 · 实体化 20 人（审计 15）· 本天调用 58 次（全个体快进约 500 次） · 审计残差 L1 最大 0.031（c007）
   ↳ c012 审计样本加大到 ×2（残差 0.094）
```

**Cannot be used to study network diffusion.** People within a group move together, without considering the social graph—this is precisely why validation gate L2 fails; the network coupling terms needed to fix it require the social graph from the population synthesizer, which is not connected in the main run. Distributions and policy effects (L1 / L4) can be examined.

**Cost**: number of calls per day = number of groups + number of individually run individuals (neither layer calls the model when `long_run.brief_llm = false`). The total cost depends mainly on `materialization_budget`, not on the number of groups.

**Group segmentation dimensions**: resident profiles in the main run usually have no `industry` column, so the industry is inferred from occupation text (from the same table as `JOB_INDUSTRY_MAP` in the economic system), and not everyone falls into “none”.

---

## 7. Parameter Quick Reference

### `python -m gaworld.population`

| Parameter | Default | Description |
|---|---|---|
| `--size` | 500 | Population size (20–5000) |
| `--preset` | `cn_county_town` | See §2.2 |
| `--seed` | 42 | Same seed + same parameters = byte-for-byte identical population |
| `--name` | `generated_town` | Output filename prefix |
| `--spec` | — | JSON spec file; can override every knob |
| `--out` | `output/population` | Output directory |
| `--check` | off | Preview only; does not write files |
| `--json` | off | Output the full report JSON |

### `python -m gaworld.group`

| Parameter | Default | Description |
|---|---|---|
| `--days` | 7 | Number of simulated days |
| `--budget` | 20 | Number of individuals materialized per day (**the only important cost knob**) |
| `--audit-fraction` | 0.03 | Audit sampling ratio |
| `--axes` | `age_band,industry,hukou` | Group segmentation dimension |
| `--focal` | — | Comma-separated agent ids; materialized every day |
| `--network-coupling` | 0.0 | Zero-mean within-group social graph coupling strength; unavailable in `--population` mode (CSV has no edges) |
| `--population` | — | Use an existing state CSV (segmentation axes degrade; see §3.6) |
| `--no-llm` | off | Deterministic run with zero LLM cost. **Without this parameter, LLM calls are actually made**—the estimated number of calls is printed before the run |
| `--verbose` | off | Print the daily group briefing |
| `--out` | — | Write the complete run record JSON |

### `python -m gaworld.group.validate`

| Parameter | Default | Description |
|---|---|---|
| `--size` | 100 | Paired experiment population size |
| `--days` | 14 | Number of simulated days |
| `--budget` | 20 | Materialization budget |
| `--network-coupling` | 0.0 | Graph coupling strength (see §4.4) |
| `--seed` | 1 | Initial seed (actually uses the three seed, seed+1, seed+2) |
| `--json` | off | Output the full decision JSON |

**Exit code**: 0 if the watershed layers (L2 + L4) pass; otherwise, 1.

### Configuration options

| Configuration | Default | Description |
|---|---|---|
| `CONFIG["time_grid_snap"]` | `False` | Align schedules to the time grid; `time_step_minutes` must also be set |
| `CONFIG["group"]["enabled"]` | `False` | `GroupPlugin`: Publish cohort statistics during individual runs (observation only; behavior is unchanged) |
| `CONFIG["group"]["cohort_axes"]` | Default: three axes | Partitioning dimensions for plugins |

---

## 8. FAQ

**Q: Too many or too few groups?** Adjust `--axes`. The more axes there are, the finer the granularity. Cells with fewer than 4 people are merged into the nearest group rather than discarded.

**Q: Did the number of groups decrease after loading `--population`?** The state CSV has no `industry` column, so it defaults to the two axes in `age_band,hukou`. See §3.6.

**Q: Why is the audit residual L1 always 0?** The individual layer of the independent driver (`python -m gaworld.group`) is a placeholder. With `--no-llm`, the prediction is zero, the actual value is zero, and the residual is zero—this is **correct**. In the main run, the individual layer in group mode (§6.5) is a fast-forward briefing, so the residual has values.

**Q: Why does a validation-gate layer report “indeterminate”?** The reference process did not generate a sufficiently strong signal for those variables. This is neither a pass nor a failure. Increase `--days` to allow the signal to accumulate, or check whether the reference process actually contains the mechanism you are trying to measure.

**Q: Can group mode be connected directly to `generative_city_sim.py`?** Yes; see §6.5: `simulation_mode: "group"` + daily fast-forward. The default is still `individual`, and when it is disabled, everything works exactly as before. Note that the validation gate was tested against a synthetic reference process, not against real residents; the audit residual in the main run is the online metric for the real individual layer.

**Q: How can I confirm that I have not broken individual mode?** The individual-mode code path has not been modified at all (except for `time_grid_snap`, which is disabled by default). Run `pytest tests`.

**Q: Why does clicking “Generate Population” on the panel do nothing?** First, upgrade to the current version. The old version had two problems: the main button existed only in the footer (the wording changes, making it difficult to recognize as the primary action), and after one request failed, the `busy` flag was not reset, so every subsequent click was silently swallowed. Now each step has its own primary button, and any request failure displays a red error in the footer and releases the lock.

**Q: Is Step 5 completely blank / does validation finish without displaying anything?** Upgrade first, as well. See the implementation note at the end of §4.6—`NaN` makes the entire JSON unparseable. If it remains blank after upgrading, open the browser console to check for errors and include the raw response from `/api/population/jobs/{id}`.

**Q: Do the metric names on the panel not match the CLI output?** They now match. The panel’s Chinese and English labels all come from the `labels` field of `GET /api/population/schema`, and the English name is the identifier used in both the CLI and the CSV columns.

**Q: Does the written file return a 404 when opened?** The output directory is outside the repository. The dashboard serves only the repository root as static content, so only files inside the repository can have links generated for them; files outside the repository are still listed with their paths, but without links.

---

## Related documentation

- [`GROUP_AGENT_DESIGN.md`](../design/GROUP_AGENT_DESIGN.md) — Design proposal, methodological basis, justification for the four candidate paths, and measured data
- [`SOCIAL_NETWORK_TUTORIAL.md`](./SOCIAL_NETWORK_TUTORIAL.md) — Dunbar circles and relationship roles
- [`TUTORIAL.v2.md`](TUTORIAL.en.md) — Complete GAWorld tutorial
- [`PLUGIN_AUTHORING.md`](../dev/PLUGIN_AUTHORING.en.md) — Writing plugins (`GroupPlugin` is a brief example)
