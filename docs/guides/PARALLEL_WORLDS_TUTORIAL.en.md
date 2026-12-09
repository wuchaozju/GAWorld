# Parallel Worlds Tutorial (Parallel Worlds)

> **Type**: Tutorial | **Status**: ✅ Available | **Updated**: 2026-12-08 | [Documentation Index](../README.en.md)
> English | [中文](PARALLEL_WORLDS_TUTORIAL.md)

> Same people, a different event—see how history forks.
>
> Panel: Research Workbench **Parallel Worlds · Counterfactual Inference** tab (the old URLs `/console#worlds` and `worlds.html` will redirect automatically)｜
> Engine: `gaworld/parallel/` (counterfactual inference is in `causal.py`)｜Backend: `gaworld/apps/parallel_worlds_api.py`
> CLI：`python generative_city_sim.py parallel-worlds --spec worlds.json`

---

## Contents

- [0. What This Is and When to Use It](#0-what-this-is-and-when-to-use-it)
- [1. Five-Minute Quickstart](#1-five-minute-quickstart)
- [2. Panel Tour](#2-panel-tour)
- [3. How to Read the Three Charts](#3-how-to-read-the-three-charts)
- [4. What Else Can Differ Between Worlds: config Patches](#4-what-else-can-differ-between-worlds-config-patches)
- [5. A Complete Experiment: Dose-Response of Restriction Intensity](#5-a-complete-experiment-dose-response-of-traffic-restriction-intensity)
- [6. Run a Placebo First: Measure the Noise Floor](#6-run-a-placebo-first-quantify-the-noise-floor)
- [7. Output Files and Directory Structure](#7-output-files-and-directory-structure)
- [8. CLI Usage](#8-cli-usage)
- [9. Relationship with compare-event](#9-relationship-with-compare-event)
- [10. API Quick Reference](#10-api-quick-reference)
- [11. Parameter Quick Reference](#11-parameter-quick-reference)
- [12. FAQ](#12-frequently-asked-questions)
- [13. Counterfactual Inference: Effects, Intervals, Heterogeneity, and Replication](#13-counterfactual-inference-effects-intervals-heterogeneity-and-replication)

---

## 0. What This Is and When to Use It

The most valuable kind of question in social simulation is **counterfactual**:

> If that event had not happened, how would these people have turned out?

GAWorld has always been able to answer its simplest form—`compare-event` forks into two branches (event / no event), runs them, and compares the final row. But this only answers "Was there an impact?" and leaves two equally important questions unanswered:

| Question | Final Values Only | Parallel Worlds |
|---|---|---|
| Was there an impact? | ✅ | ✅ |
| **At which step** did the impact begin? | ❌ | ✅ Stepwise divergence + branch point |
| **Who** was affected? | ❌ (the population mean flattens individual differences) | ✅ Per-resident divergence |
| Which of two intensity levels had the stronger effect? | ❌ Requires two separate runs and manual comparison | ✅ N worlds in a single experiment |
| Event vs. policy | ❌ Events only | ✅ Worlds can also carry `config` patches |

Parallel Worlds generalizes this branching: up to 8 worlds in one experiment, each with its own event schedule, while sharing the same residents, random seed, number of days, and model. Apart from "what happened," every other condition is identical—so differences in the final state can be attributed to the event.

### When to Use It

| Scenario | Use Parallel Worlds? |
|---|---|
| To determine whether an event actually had an effect | ✅ Baseline + event world, the simplest use case |
| To find the dose-response of different intensities of the same event | ✅ Baseline + mild + severe, all in one run |
| To determine how many days a policy needs before its effects become visible | ✅ Examine the branch point and divergence curve |
| To identify the specific people truly affected by a policy | ✅ "Who Changed" table |
| To compare tax systems/environmental parameters rather than a specific event | ✅ Use world `config` patches |
| To create an ad hoc shock in a running simulation | ❌ Use the intervention queue in the [External Systems Panel](EXTERNAL_SYSTEMS_TUTORIAL.en.md) |
| To change a resident's state | ❌ Use Agent Studio |
| To run 500 residents × 30 days × 8 worlds | ⚠️ Calculate the cost first: this means 8 full simulations (see [§12](#12-frequently-asked-questions)) |

---

## 1. Five-Minute Quickstart

```bash
python generative_city_sim.py dashboard --port 8766
# Open http://127.0.0.1:8766/console in the browser and switch to the “Parallel Worlds · Counterfactual Inference” tab under “Research Workbench”
```

The shortest path:

1. Click a template (Layoff Shock / Traffic Restriction Intensity / Placebo Control / Rigorous Control), and 2–3 worlds will be populated on the left. "Rigorous Control" = baseline + treatment + placebo, replicated across 3 seeds—start with it when drawing conclusions.
2. Set "simulation days" to `2` and check "Fast Mode" to run through the workflow with the least expensive configuration.
3. Click "Run Parallel Worlds" in the lower-right corner. Progress will appear at the bottom for each world (`排队中 → 运行中 D1 → 完成`).
4. When the run finishes, the report will load automatically, populating the four charts on the right.

If you do not want to wait for the run to finish, you can first select any previous experiment with data from the history dropdown to familiarize yourself with how to read the charts. Existing `compare-event` results in the repository will automatically appear in this list (see [§9](#9-relationship-with-compare-event)).

---

## 2. Panel Tour

The page is **designed on the left and observed on the right**: define "what differs between worlds" on the left, and see "what difference that made" on the right.

### Left: World Design

| Area | Description |
|---|---|
| **Experimental setup** | Elements identical across all worlds: number of days, random seed, participating residents, unified model, and fast mode. **Consistency enables attribution**—so these do not appear within individual worlds |
| **Number of parallel worlds** | Maximum number of worlds to run simultaneously as processes (1–4). This is not the total number of worlds, but the concurrency level; 8 worlds with concurrency 2 means 4 batches |
| **Number of repeated seeds** | When greater than 1, the same design is run once for each `种子、种子+1、…` (each seed is an independent experiment, run sequentially), and the results are combined under “Cross-seed reproducibility” |
| **Parallel worlds** | Each card represents a world: its name, whether it serves as the baseline, and its event list. `⧉` duplicates a world, including its events; `✕` deletes it |
| **Role / dose** | Non-baseline worlds can be assigned the “treatment” or “placebo” role (the placebo provides a noise baseline), along with an optional dose value (used for dose-response analysis) |
| **Parameter sweep** | Select a numerical configuration option, enter several values, and automatically generate a “baseline + one world per value (+ placebo),” replacing the current world list; see [§4 Parameter sweep](#parameter-sweep-one-configuration-item-several-sets-of-values) |
| **Event** | Day / time / event name / description. The description is the text that residents “see” that day; the more specific it is, the better grounded their responses |

The baseline world is the reference point for all differences. If none is specified manually, the first world without events is used by default; if every world has events (for example, to compare three intensity levels), the first one is used.

### Right: observations

| Card | Question answered |
|---|---|
| **Divergence chart** | What these histories look like and where they diverge |
| **Trajectory comparison** | How a specific metric (mood / stress / economic security…) evolves across worlds |
| **Distance from baseline** | How far each step is from the baseline and when genuine divergence occurs |
| **Counterfactual inference** | Mean effect for each world × metric, 95% interval, p / q, DiD, and determination; the “control world” can be switched (see [§13](#13-counterfactual-inference-effects-intervals-heterogeneity-and-replication)） |
| **Mechanism clues / heterogeneity** | Which metric moves first and which residents the effects fall on |
| **Cross-seed reproducibility / dose-response** | Whether results reproduce across multiple seeds and whether effects change monotonically with dose |
| **End-state differences** | After the run, how far each world’s final metric values differ from the baseline |
| **Who was changed** | The final-state gap for the same resident across two worlds, ranked by magnitude |

Every world in the legend can be clicked away—all four charts will hide it simultaneously, allowing you to focus on just two worlds among many.

There is also a frame-by-frame replay link at the bottom: each world is a complete simulation, and its trajectory can be viewed frame by frame in the “Simulation replay” tab to see where residents went and what they thought that day.

---

## 3. How to read the three charts

### 3.1 Divergence chart

A dashed main trunk with one line per world. The distance of a line from the trunk = the degree of deviation from the baseline; the vertical direction only separates the worlds visually and does not mean “better” or “worse.”

- Open circle = **divergence point**: the step at which that history first stably departs from the baseline.
- Small filled dot = the location of an event, with the event name beside it.
- The baseline world is the main trunk itself (its deviation is always 0 by definition).

Three things are immediately visible: who diverges early, who diverges far, and how long the events take to cause divergence (lag).

### 3.2 Trajectory comparison

Select a metric to see how its population mean evolves over time across worlds. The vertical dashed line marks where an event occurs, and the color corresponds to the world that triggered it. Hover over it to read the specific values for each world at that step.

Check “Show only the difference from baseline” and each line will subtract the baseline world’s value at the same step—removing the absolute level and leaving only the difference itself. When the metric naturally changes little, this view magnifies the differences enough to make them visible.

> A broken curve = no resident reported data at that step (for example, someone exited early), so the chart leaves a gap rather than dropping to 0.

### 3.3 Distance from baseline

At each step, the mean absolute difference between all metrics in that world and the corresponding values in the baseline world, with one line per world. The horizontal red dashed line is the **divergence threshold** (default `0.02`).

The rule for identifying a divergence point is “cross and remain crossed”: a step counts as a divergence only if it crosses the threshold and remains above it for several consecutive steps. A single crossing followed by a return below the threshold reflects LLM randomness, not genuine divergence between the two histories.

---

## 4. What else can differ between worlds: config patches

Events answer “what happened.” But some experiments ask “what happens if the rules change”—such as the personal income tax threshold, commuting costs, or the frequency of environmental event generation. These are not events; they are configuration options.

Therefore, in addition to `events`, a world can carry a `config` patch:

```json
{
  "label": "低起征点世界",
  "events": [],
  "config": {
    "economy": {"tax": {"monthly_exemption": 3000}}
  }
}
```

A patch affects only this world and is **deep-merged**: the snippet above changes only the personal income tax threshold from 5000 to 3000, while the tax brackets and special deductions under `economy.tax` remain unchanged. Therefore, you only need to specify the leaf values you want to change.

The names of configuration options and the effects of changing them are explained individually in Chinese in the console’s “Configuration” tab (`/site/dashboard/settings.html`), and you can also consult `gaworld/settings/config_docs.py` directly.

### There are a few keys that cannot be changed

```
random_seed · sim_days · agent_ids · policy_events · stateful · distributed
memory_dir · log_dir · vector_db_path · state_output_dir
network_output_dir · environment_output_dir · diary_output_dir · visualization
```

The first half is the **control baseline**: if the seeds or number of days differ between worlds, differences in the report cannot be attributed. The second half is **disk isolation**: each world has its own memory, logs, state, and diary directory. If any two worlds share any of these, they will contaminate each other—and contamination appears as “this intervention seems to have had no effect,” which is exactly the conclusion the experiment should honestly reveal.

Writing these keys will not cause them to be silently ignored. It will immediately raise an error identifying which one is invalid.

### Parameter sweep: one configuration item, several sets of values

If you want to know “what value is appropriate for this parameter, and how sensitive the results are to it,” you do not need to manually create a series of worlds that differ by only one value. Select a numerical configuration item, provide several values, and the following will be generated automatically:

- **Baseline world**: no patch, retaining the current configuration value, dose = current value;
- **One world per value**: the patch changes only this leaf, dose = value, role = treatment;
- (Optional) **Placebo world**: an exact copy of the baseline. It has the same seed, and the difference between it and the baseline represents simulation variability, serving as the noise floor ([§6](#6-run-a-placebo-first-quantify-the-noise-floor)）。

After the run, view how each metric changes with the parameter in the “Dose-Response” card ([§13.7](#137-dose-response)): slope, R², and whether it is monotonic.

**Panel**: Expand “Parameter Sweep” in the “Parallel Worlds” card. The parameter field provides dropdown suggestions (all numerical configuration items and their current values). Enter the values separated by commas, then click “Generate Sweep Worlds.” The generated worlds will replace the current list, and each world card displays its own configuration patch. Events already present in the baseline world will be copied into every world—to examine “the impact of layoffs during an economic downturn,” first add a downturn event to the baseline world, then generate the sweep. After checking them, click “Run” as usual.

**Command line**:

```bash
python generative_city_sim.py parallel-worlds \
  --sweep economy.shocks.layoff_base_prob=0.0005,0.002,0.004 --placebo --fast --sim-days 30
```

When `--spec` is provided at the same time, the spec supplies shared settings (name, residents, concurrency, etc.) and the baseline world's events. The world list is generated by the sweep.

**Validation** (an error is raised if the request is invalid, rather than running N identical worlds and reporting “no effect”):

| Condition | Result |
|---|---|
| The path does not exist in the configuration, or is not numerical (boolean, string, list) | Error identifying the level at which validation failed |
| Experiment-level setting (a key in the table above) | Error |
| A decimal value is provided for an integer parameter | Error |
| The value equals the current value, or is duplicated | Skipped with an explanation (the current value is the baseline world) |
| There are fewer than 2 distinct values | Error—a dose-response analysis requires at least three points |
| The baseline + values (+ placebo) exceed 8 worlds | Error |

Whether the values fall within a reasonable range (for example, probabilities between 0–1) is not checked; every item in the configuration tab has an explanation. Sweep only one parameter at a time: the number of worlds in a multi-parameter grid grows multiplicatively, so 8 worlds are not enough and the results are difficult to read. If necessary, perform several separate sweeps or fix the other parameter.

---

### Compare office tool rollout dates

Choose **AI 办公工具上线** in Parallel Worlds and run at least three simulated days in tick or lean-tick mode. Both worlds time their work tasks. The tool becomes available on day 2 in one world and day 30 in the other. Edit the launch day on each world card. Daily-brief mode has no task observations.

Use External Systems → External Environment → Workplace technology rollout for shared settings, or set `config.work_technology` in each world's patch. The feature defaults off. Set the tool's `name` and first available day (`launch_day`). The probability `workplace_coverage` applies to workplaces, with a per-resident draw when the location is missing. An empty `industry` includes all industries. A nonempty value must match the resident's industry. Coverage is stable across worlds with the same seed and workplaces.

An eligible resident starting a task uses the tool with probability `adoption_probability`. The choice is stable for that day and can change the next day. Each new work action requires `task_minutes` working minutes. Adoption reduces this by the fraction `time_saving`, rounding up to at least one minute. These parameters are scenario assumptions. Outside work the task pauses. Unfinished tasks carry their original duration into the next working slot or day. A task can finish within a slot, and another can start at the next work decision. RealWork tracks background artifact generation separately in wall-clock seconds.

The observation summary shows adoption on the last observed day, total starts and completions, unfinished tasks, and mean working minutes per completed task. In the experiment directory, `technology_daily.csv` lists observations and differences from the baseline for matching days. The adoption rate divides actual users by eligible residents that day. An empty rate means no eligible residents. Each world's `records/technology.daily.jsonl` holds the daily counts. In `records/technology.tasks.jsonl`, follow a task by resident ID, start day and start time.


## 5. A complete experiment: dose-response of traffic restriction intensity

**Question**: Is the relationship between the intensity of traffic controls and the deterioration in resident state linear, or is there a tipping point?

### 5.1 Design

Three worlds on the same day and at the same time, differing only in intensity:

| World | Event |
|---|---|
| Baseline world | None |
| Mild restrictions | Day 2 07:00 “Temporary Traffic Restrictions”—single- and double-occupancy restrictions during rush hour, with a slight increase in commuting time |
| Severe restrictions | Day 2 07:00 “Comprehensive Traffic Control”—complete restrictions on all arterial roads, preventing some residents from reaching their workplaces |

Clicking the “Traffic Restriction Intensity” template on the panel creates these three worlds. Edit the descriptions directly. Alternatively, write a spec and use the CLI:

```json
{
  "name": "限行强度剂量反应",
  "sim_days": 4,
  "seed": 42,
  "agent_ids": [1, 2, 3, 4, 5],
  "max_parallel": 2,
  "worlds": [
    {"label": "基准世界", "events": []},
    {"label": "轻度限行", "events": [
      {"day": 2, "time": "07:00", "name": "临时交通限行",
       "description": "早晚高峰单双号限行，通勤时间小幅增加。"}]},
    {"label": "重度限行", "events": [
      {"day": 2, "time": "07:00", "name": "全面交通管制",
       "description": "主干道全面管制，通勤时间显著增加，部分人无法到岗。"}]}
  ]
}
```

```bash
python generative_city_sim.py parallel-worlds --spec worlds.json
```

### 5.2 Reading the results

Ask four questions in order:

1. Did they diverge? Check whether the deviation curves consistently cross the threshold. If the divergence point in both worlds occurs shortly after the event, this shows that the event did drive the system.
2. Is the dose monotonic? Compare `divergence_final` in the two worlds. If the severe value is significantly greater than the mild value, the response is monotonic; if they are close, saturation is present, and increasing the controls has not produced further change.
3. Which dimension changed? The “Final Differences” table is sorted by absolute difference, and its first row is the metric that was most affected. Is the first-row metric the same for the mild and severe conditions? If not, the change in intensity altered the mechanism of action, not merely its magnitude.
4. Who was affected? Select the severe world under “Who Was Changed” and see which residents rank highest—usually those with the longest commutes or jobs that are least amenable to remote work. Open their profiles to verify this explanation.

### 5.3 Interpretations that warrant caution

- Do not look only at the final value. A sharp jump on the day of the event followed by a return to baseline on the third day may have the same final value as a continuous decline, but the conclusions are entirely different. This is precisely why deviation curves exist.
- Do not skip step 0. If the two worlds already show clear divergence before the event occurs, the differences you observe include noise. Run [§6](#6-run-a-placebo-first-quantify-the-noise-floor) first.

---

## 6. Run a placebo first: quantify the noise floor

This is the most important methodological caveat in this toolkit.

GAWorld's cognition is LLM-driven. Unless deterministic cognition is enabled, even two worlds with exactly the same configuration will not produce exactly the same history. In other words, deviation naturally contains a component of noise unrelated to the event. If you do not quantify it first, you will mistake noise for an effect.

How: add a placebo world—an event that genuinely occurs but has no substantive impact on residents' lives.

```json
{"label": "安慰剂世界", "events": [
  {"day": 2, "time": "10:00", "name": "市政通告",
   "description": "市政部门发布一则例行通告，不涉及任何居民的实际生活。"}]}
```

The panel uses the placebo control template. Set this world’s role to “placebo”, and the panel will automatically use it as the noise floor: replace the divergence threshold with the placebo’s peak deviation, and judge an effect “robust” only when it exceeds the upper bound of the placebo interval (see [§13](#13-counterfactual-inference-effects-intervals-heterogeneity-and-replication)). The divergence it reports is the **noise floor**:

> The divergence of a real intervention must be clearly higher than that of the placebo for the conclusion to hold.

A real example: when the old `compare-event` result in the repository is opened in the panel, some runs already show a deviation of 0.045 at Step 0—the event has not even occurred yet, but the two branches have already diverged. That 0.045 is the noise floor for this run, and any “effect” below it cannot be treated as a conclusion.

There are two ways to reduce the noise floor:

- Enable **fast mode** (`fast`): perception, planning, and reflection all use deterministic templates without calling the model, and daily summaries and journal entries are skipped. Randomness drops substantially—but is **not zero** (schedule generation, action selection, and other stages may still call the LLM). The tradeoff is fidelity.
- Increase the number of days and residents: random noise is averaged out, whereas effects are systematic and are not.

No matter how low it is reduced, **the placebo world should still be run**: it provides the measured noise floor for this run, this model, and this configuration, which is more reliable than any prior assumption.

---

## 7. Output Files and Directory Structure

```
output/parallel_worlds/<时间戳>_<实验名>/
├── experiment.json           ← 清单：spec + 每个世界的路径 + 运行状态
├── report.json               ← 完整报告（面板读的就是它）
├── divergence_metrics.csv    ← 逐世界 × 逐指标的 baseline / 本世界 / Δ 明细
├── divergence_summary.md     ← 人读的结论摘要（最先看这个），含「反事实推断」一节
├── causal_effects.csv        ← 逐世界 × 逐指标的 ATE / 区间 / p / q / DiD / 判定
└── worlds/
    ├── <world_id>/
    │   ├── run.log           ← 这个世界的完整运行日志（进度和报错都从这读）
    │   ├── reset.log
    │   ├── state/agent_state_history.csv    ← 分析的原始输入
    │   ├── memory/ logs/ network/ environment/ diaries/ life_events/ intervention/
    │   └── visualization/simulation_trace.json   ← 可在「仿真回放」里逐帧看
    └── <world_id>/ ...
```

Each world is a complete simulation artifact tree—its structure is exactly the same as that of a normal `run` run, so any analysis tool designed for a single run can be applied to it directly.

`divergence_summary.md` looks like this:

```markdown
## 结论

- 基准世界：基准世界
- 轻度限行：第 6 步开始分叉，终局距离基准 0.0350（峰值 0.0350），最大变化为情绪下降 0.0500
- 重度限行：第 4 步开始分叉，终局距离基准 0.0700（峰值 0.0910），最大变化为压力上升 0.1000
```

---

## 8. CLI Usage

```bash
python generative_city_sim.py parallel-worlds --spec worlds.json
python generative_city_sim.py parallel-worlds --sweep economy.shocks.layoff_base_prob=0.0005,0.002,0.004 --fast
```

| Parameter | Description |
|---|---|
| `--spec` | Experiment definition JSON; see [§5.1](#51-design) for the format; required when `--sweep` is not provided |
| `--sweep 路径=取值1,取值2,…` | Parameter sweep: one baseline plus one world per value; see [§4 Parameter Sweep](#parameter-sweep-one-configuration-item-several-sets-of-values); when provided together with `--spec`, only its shared settings and the baseline world’s events are used |
| `--placebo` | Used with `--sweep`: adds an exact copy of the baseline as the noise floor |
| `--sim-days N` | Overrides the number of days in the spec |
| `--seed N` | Overrides the random seed (shared by all worlds) |
| `--llm-provider NAME` | Forces all worlds to use the same provider |
| `--fast` | Fast mode: deterministic cognition + skip daily summaries/journals + 3-person cohort |
| `--output-root DIR` | Output root directory, default `output/parallel_worlds` |

Command-line parameters override fields with the same names in the spec file, so the same spec can first be run as-is with `--fast --sim-days 2`, then run with the production configuration unchanged.

The panel and CLI use the same engine and the same spec format: an experiment designed in the panel can be copied into JSON for the CLI, and an experiment run through the CLI will also appear in the panel’s history list.

---

## 9. Relationship with compare-event

`compare-event` has not been replaced or modified—its output layout is depended upon by the benchmark and remains unchanged.

| | `compare-event` | `parallel-worlds` |
|---|---|---|
| Number of worlds | Fixed at 2 (with event / without event) | 2–8 |
| Events per world | 1 | Arbitrary |
| config differences | ✗ | ✓ |
| Comparison method | Final value + mean | Step-by-step deviation + divergence point + per-person |
| Concurrency control | Run both together | Process pool, 1–4 concurrent |
| Interface | CLI only | Panel + CLI |
| Output directory | `output/comparisons/` | `output/parallel_worlds/` |

Old results do not need to be migrated. The panel will adapt each `output/comparisons/<时间戳_事件名>/{without_event,with_event}` directory on the spot into a two-world experiment and open it with the new charts, without changing anything on disk. Those with the “(old)” marker in the history dropdown are such directories.

Old directories that crashed halfway through and did not leave state data will be listed as “(no data)” rather than hidden— there are quite a few empty shells of this kind in `output/`, so opening the latest one by default may show a blank page; this does not mean the page is broken.

---

## 10. API Quick Reference

These are all the interfaces used by the panel. All `NaN` / `Infinity` in responses have already been converted to `null` (otherwise `JSON.parse` would reject the entire response).

| Method | Path | Description |
|---|---|---|
| GET | `/api/parallel-worlds/overview` | Defaults, provider list, resident list, templates, scannable numeric parameters (`tunables`), historical experiments, current tasks |
| GET | `/api/parallel-worlds/experiments` | Historical experiment list (including `has_data` marker) |
| GET | `/api/parallel-worlds/experiment?root=<路径>[&baseline=<world_id>]` | Full report of a specific experiment (including `causal` and `replication`); `baseline` re-estimates using a different control world without rerunning |
| GET | `/api/parallel-worlds/heterogeneity?root=&world=&metric=[&baseline=]` | Grouped conditional effect of a world on a specific metric (computed on demand) |
| GET | `/api/parallel-worlds/interpretation?root=[&baseline=]` | Cached model interpretation (`null` if unavailable) |
| POST | `/api/parallel-worlds/interpret` | `{root, baseline?, provider?, language?}` → A single model call writes and caches the interpretation; `400` if the model response is unavailable |
| GET | `/api/parallel-worlds/job[?id=<job_id>]` | Task status; includes real-time snapshots of each world while running |
| POST | `/api/parallel-worlds/preview` | Validates only the spec and echoes the execution plan, **without running anything** |
| POST | `/api/parallel-worlds/sweep` | `{path, values, placebo?, events?}` → Expands into worlds for a parameter sweep (`worlds`, `current`, `dropped`), **without running anything**; `400` if the path cannot be swept or the values do not qualify. Sweepable parameters and current values are in `tunables` of `overview` |
| POST | `/api/parallel-worlds/start` | Creates the directory, forks worlds, and returns `job_id`; with `seeds: [42, 43, 44]`, runs one experiment per seed (the same `group`) sequentially |
| POST | `/api/parallel-worlds/stop` | Stops the current experiment |

Only one experiment may run at a time. A second `start` receives `409` rather than overloading the machine. An invalid spec returns `400`, and the error message identifies the world and the specific item. 

Main fields of `report.json` / `GET experiment`:

| Field | Content |
|---|---|
| `worlds[]` | Labels, events, and status for each world; `divergence_final` / `divergence_peak` / `split_step`; metric with the largest change |
| `trajectories[metric][world_id][]` | Population mean at each step (`null` = no data for that step) |
| `divergence[world_id][]` | Distance from the baseline at each step |
| `deltas[]` | Final-value / mean difference for each world × metric, sorted by absolute difference |
| `movers[world_id][]` | Per-person deviation (up to 60 people), including the metric with the largest change |
| `steps` / `steps_per_day` / `sim_days` | Timeline conversion |
| `split_threshold` | Threshold used to determine forking |
| `summary[]` | Human-readable conclusion line |
| `causal` | Counterfactual inference: `estimates[]`, `noise`, `dynamics`, `effect_curves`, `dose_response`, `warnings` (see §13) |
| `replication` | Aggregated results across seeds in the same group; `null` for a single seed |
| `split_threshold_source` | `placebo` (calibrated using the placebo deviation peak) or `default` |

---

## 11. Parameter Quick Reference

| Parameter | Location | Default | Description |
|---|---|---|---|
| `name` | spec | `平行世界实验` | Experiment name; also determines the output directory name |
| `sim_days` | spec | Follows `CONFIG` | Number of days each world runs |
| `seed` | spec | `42` | Shared by all worlds |
| `agent_ids` | spec | Follows `CONFIG` | Participating residents; if empty, follow the configuration |
| `llm_provider` | spec | follow the route | force all worlds to use the same model |
| `fast` | spec | `false` | deterministic cognition + skip daily summary/diary + 3 residents by default |
| `max_parallel` | spec | `2` | number of concurrent processes, ranging from 1–4 |
| `baseline_id` | spec | the world whose role is baseline; otherwise, the first event-free world | control baseline |
| `seeds` | start request | `[seed]` | repeated seeds, up to 6; each seed is one independent experiment |
| `worlds[]` | spec | — | 2–8 residents |
| `worlds[].events[]` | spec | `[]` | `{day, time, name, description}`; `day ≥ 1`, `time` in the form `09:30` |
| `worlds[].config` | spec | `{}` | configuration patch unique to this world; retained keys: see [§4](#4-what-else-can-differ-between-worlds-config-patches) |
| `worlds[].role` | spec | `""` | `treatment` / `placebo` / `baseline`; only `placebo` changes the analysis |
| `worlds[].dose` | spec | `null` | processing intensity (a number); dose-response is reported only when at least two worlds have a dose |
| fork threshold | `gaworld/parallel/analysis.py` | `0.02` | `DEFAULT_SPLIT_THRESHOLD` |
| per-resident table limit | same as above | `60` | `_MAX_MOVERS` |

---

## 12. Frequently Asked Questions

Q: How long does one run take, and how much does it cost? N worlds means N full simulations, with no sharing or discounts. 5 residents × 4 days × 3 worlds ≈ 3 ordinary runs of 5 residents over 4 days. First use `--fast --sim-days 2` to verify the workflow, then switch to the production configuration. `max_parallel` only affects wall-clock time, not the total number of calls.

Q: If one world fails, will the other worlds fail as well? No. Each world is an independent process, so one failure does not prevent the others from completing. The report is generated as usual, and the failed world is marked as having “no state data.” The reason for the failure (such as LLM quota 429 or Ollama not running) is displayed verbatim on the panel, while the complete logs are in `worlds/<world_id>/run.log`.

Q: Why have the two worlds already diverged before the event occurs? This is due to LLM randomness. This is normal and is precisely why placebo worlds are needed—see [§6](#6-run-a-placebo-first-quantify-the-noise-floor).

Q: What is a “step” on the x-axis, and how does it translate into days? A step is the simulator’s **intraday time-advancement unit** (each agent records its state once per tick). The `steps_per_day` in the report is the conversion ratio, and the `D1 / D2 / D3` gridlines on the panel are drawn accordingly.

Q: Can I stop midway, and can I still view a stopped experiment? Yes. “Stop” terminates all running world processes; worlds that have already finished are still analyzed and included in the report. Therefore, a half-finished experiment remains readable, with unfinished worlds marked as “stopped.”

Q: Will `reset` clear the memory of the main simulation I am running? No. Each world’s memories, logs, state, diary, and catalog of life events are redirected to its own directory and are fully isolated from the `output/` main tree.

Q: Can I run two experiments simultaneously? No; the second attempt will return `409`. One world is one full simulation, and running two experiments simultaneously only causes contention for both machine resources and model quota.

Q: How do I change the fork threshold? `build_report(..., split_threshold=…)` supports parameters; the panel currently uses the default `0.02`. The most reliable basis for judging whether a threshold is appropriate is still the deviation in the placebo worlds.

Q: Can one world contain multiple events? Yes, with no limit. Events are automatically ordered according to `(day, time)`. This enables “continuous shock” experiments—for example, layoffs on day 2 and subsidies on day 5—to test whether the second event can reverse the effect of the first.

---

## 13. Counterfactual Inference: Effects, Intervals, Heterogeneity, and Replication

The fork plot answers “how far apart are they,” while this section addresses what the research is really asking: what did this cause, how certain is the effect, and who bears it.

Parallel worlds are especially clean by design: each world contains the same residents and uses the same seed, so each person has a separate history in the treatment world and the control world—the individual effect is obtained by subtraction rather than inference. All calculations are performed in `gaworld/parallel/causal.py` with a fixed random seed, so the same artifacts always yield the same intervals.

### 13.1 What Was Estimated

| Metric | How it is computed |
|---|---|
| Individual effect | Same resident: treatment world − control world, taking the mean over the **post-event** window (worlds with no event and only config changes use the full period) |
| **ATE** | Mean of individual effects; the value in parentheses is the change relative to the control level |
| 95% interval | Bootstrap percentile interval from 2000 resamples by resident |
| p | Sign-flipping randomization test: under the null hypothesis of no effect, the sign of each resident’s effect may be flipped (exact enumeration for ≤12 residents; otherwise, 5000 iterations) |
| q | Benjamini–Hochberg correction across all “world × metric” tests in this experiment |
| d_z | Paired effect size = ATE ÷ standard deviation of individual effects |
| Pre-event difference / DiD | Mean gap between the two worlds before the event (should be ≈0 under the same seed); DiD = post-event difference − pre-event difference |

### 13.2 Decision Rules (fixed and manually verifiable)

| Verdict | Condition |
|---|---|
| **Robust** | q < 0.05, the interval excludes 0, the effect exceeds the upper bound of placebo noise, and pre-event balance holds |
| Within noise | Statistically significant, but \|ATE\| does not exceed the upper bound of the interval for the placebo world |
| Pre-event imbalance | Significant, but the pre-event difference > max(0.01, ¼\|ATE\|); use DiD in this case |
| Suggestive | Uncorrected p < 0.05 or the interval excludes 0, but it does not pass FDR |
| No effect / insufficient sample | The interval includes 0 and is not significant / fewer than 3 residents have data on both sides |

A placebo world’s own row does not participate in the noise decision; if the placebo itself moves “robustly,” the panel will issue a warning—the noise in this run is substantial.

### 13.3 Changing the Control World

The “control world” in the upper-right corner of the card can be changed to any world, for example, comparing “severe restrictions” with “mild restrictions” to obtain the effect of increasing the dose directly. No rerun is needed: this merely uses the same batch of outputs with a different subtrahend. The noise floor is still measured against the **baseline world in the design** (placebo − mild restrictions is a real comparison, not noise).

### 13.4 Mechanism Clues: Who Moves First

For each treatment world, calculate the paired effect curve step by step, recording the onset (the first stable crossing of the threshold, calibrated against the placebo when available), peak, persistence (final value ÷ peak), and half-life, then sort them by onset. Economic security moves first, stress follows, and emotion comes last—this is a clue to the causal chain, not proof. When “difference from baseline only” is enabled, the trend comparison chart will plot stepwise 95% bands for each world.

### 13.5 Heterogeneity: Who Bears the Effect

Select a world and metric, then estimate conditional average effects by grouping residents by attribute: sex, age group, and household registration status from the seed table (as well as any text column with 2–8 distinct values), plus “pre-event level” (split into two groups at the pre-event median for that metric—ceiling effects and regression to the mean most often emerge here). Each attribute receives a permutation-test p value to answer “does this attribute actually matter?” Attributes are read from the seed table for the current city, so they must be viewed in the city where the experiment was run.

### 13.6 Repetition Across Seeds

A seed is one sample of the entire simulation. Set “number of repeated seeds” to 3 or more, run the same design once for each seed, and aggregate by **seed**: each seed’s ATE, the mean, the t interval, and the number of seeds with consistent directions.

| Verdict | Condition |
|---|---|
| Cross-seed reproducibility | All seeds have consistent directions, and the seed-level 95% t interval excludes 0 |
| Consistent direction | Directions are consistent, but the interval still includes 0 (too few seeds or too much variation) |
| Contradiction across seeds | At least one seed yields the opposite direction—the conclusion from a single seed is untenable |

Experiments run by seed after converting the research workbench to a research study (`study_<id>_s<种子>`) are also recognized as the same group and aggregated here.

### 13.7 Dose-Response

Enter doses for two or more treatment worlds (e.g., mild = 1, severe = 2), and record the control world as 0 (or its own dose). Fit a straight line of “effect ~ dose” for each metric, and report the slope, R², and whether it is monotonic. The “traffic restriction intensity” template already includes doses; worlds generated by [parameter scan](#parameter-sweep-one-configuration-item-several-sets-of-values) also have doses (the baseline world’s dose is the current configuration value).

### 13.8 Model Interpretation

The “model interpretation” card gives a model the estimate table (the first 40 rows sorted by verdict), onset ordering, cross-seed repetition, dose-response results, and warnings, and asks it to write an overall conclusion, findings, limitations, and next experiments—using one model call, without recalculating any numbers. The constraints are implemented in code rather than only in the prompt (`gaworld/parallel/interpret.py`):

- Each finding must specify the “world × metric”; the code maps it back to the estimate table (the mapping also works when the model answers with Chinese labels), and includes the verdict for that row;
- If a finding points to a row that is not “robust,” the interface warns that it “must not be treated as a definitive effect”;
- Findings that cannot be mapped to any row remain visible but are marked as “not counted.”

Results are cached by control world under `interpretation.json` in the experiment directory: reopening them costs no calls, and switching to another control world produces a different interpretation. Research (“Convert to research”) also uses these estimates: resident pairwise tests for each seed are the second gate in hypothesis adjudication; see [Research Workbench Tutorial §6](RESEARCH_WORKBENCH_TUTORIAL.en.md#6-how-hypotheses-are-determined).

---

## 14. Later opening hours at a municipal counter

In the research workbench, open **Parallel Worlds**, choose **政务窗口延时开放**, review the resident IDs and run the experiment. The preset selects the first 24 residents in the current world, or everyone if fewer are available. You can edit the selection. The runner freezes the roster before launching both branches. By default every selected resident needs one certificate, six seeds (42–47) are used and follow-up lasts three days.

Each counter has one clerk, an eight-hour day and a 20-minute service time. Compare 09:00–17:00, 12:00–20:00 and a split shift of 08:00–12:00 plus 16:00–20:00. Each resident chooses the first feasible interval that day. Service must finish within the same interval. The seed assigns the same shift stratum, daily availability, one-way travel time and patience to each resident across branches. These are experimental assumptions. This counter-only run uses minute-level queue events and requires no model calls.

By default, residents attempt at most one visit per day. They check whether a visit and return are feasible before leaving. Arrivals are served in order, with seeded tie-breaking. Waiting ends when patience expires or the resident must start service to finish before closing and return in time. Unresolved cases can try again the next day. Completion rates include every applicant. Minutes per completion include round trips, waiting and service for all attempts divided by successful completions. An empty denominator displays as a dash.

For a two-interval schedule, set `civic_window.evening_rebooking` to `true` to allow a same-day second visit. Residents who leave the morning queue and return home can book the earliest evening slot that allows another round trip and 20 minutes of service. The counter assigns appointments in order of return home. Evening walk-ins use the time left between bookings. Set `civic_window.daily_rebooking_limit` to cap confirmed bookings per day. Zero disables bookings. Omitting the limit allows all feasible bookings. Unused bookings do not carry over. The resident timeline records both trips.

The cross-seed table averages the lower of the two shift completion rates within each seed, weighting seeds equally. Expand it to inspect individual seeds. The single-seed results include shift-specific counts. Select a resident to compare departures, arrivals, service starts, abandoned visits, completions and returns across both worlds. Days without a feasible trip appear on the timeline. Residents with different outcomes appear first. Reopen a run from experiment history. The experiment directory contains the frozen `applicants.json`, a `records/civic_window.json` inside each branch and the combined `report.json`.

## Wage claims and the direct link on a payslip

Choose the wage-relief preset under Parallel Worlds, select residents and run the experiment. The default freezes 24 identities from the active roster and follows synthetic wage debts for 14 days. Both arms receive the same pay details and have access to the service directory. Only the treatment notice also links directly to filing. Matched draws determine notice reading, availability, willingness to file, directory search time and same-day queue order.

The office verifies at most two claims per day before payroll settlement. Employer funding on days 3, 7 and 12 equals 25%, 20% and 20% of opening arrears, respectively. Both arms use the organization's existing repayment order. Filing never alters available funds or repayment priority. Recoveries count actual wage-arrears credits to resident accounts, including payments to nonfilers. Payday wages are excluded.

The results card shows filing rates for the entire opening cohort, credited and outstanding principal, time to filing, intake wait and time to first or full repayment. Means use only observed events. Pending cases and residents without a first or final credit are reported separately. Select a resident to compare timelines. The experiment directory includes `wage_outcomes.csv` (money in cents) and `report.json` with original wage transaction and repayment receipt IDs.

Choose **欠薪救济：已受理优先清偿** to keep direct filing links in both notices and change only the settlement order. The preset uses six consecutive seeds. At each disbursement, accepted wage claims receive priority, preserving ledger order within each tier. The results pair first payments among residents who filed in both worlds, show one-sided payments at cutoff, and total the difference in credits to residents who never filed in either world. Receiving full repayment early can remove the need to file. `wage_priority_pairs.csv` records each resident’s filing, acceptance, first and full payment dates and credited principal in cents, leaving unobserved dates blank.

## Related documentation

- [Complete Tutorial](TUTORIAL.en.md) ([§9 Event-Control Experiments](TUTORIAL.en.md#9-event-comparison-experiment)) · [Quick-Start Tutorial](TUTORIAL.en.md)
- [External Systems Tutorial](EXTERNAL_SYSTEMS_TUTORIAL.en.md) (runtime interventions in a running simulation)
- [Group Simulation Tutorial](GROUP_SIMULATION_TUTORIAL.en.md) (low-cost simulation at a scale of hundreds of residents)
- [Feature Overview](../FEATURES.md) · [Project Structure](../reference/PROJECT_STRUCTURE.md) · [Changelog](../../CHANGELOG.md)
