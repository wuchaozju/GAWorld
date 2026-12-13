# Research Workbench Tutorial (Research Workbench)

> **Type**: Tutorial | **Status**: ✅ Available | **Updated**: 2026-12-13 | [Documentation Index](../README.en.md)
> English | [中文](RESEARCH_WORKBENCH_TUTORIAL.md)

## Choose a tool from a research question

The workbench opens on the material editor. For guidance, expand **Find a tool for your research question**. Type a question or select a similar example to go straight to a tool. Try “replicate a published survey” to compare simulated answers with human data, or “counterfactual” to compare the same population with and without an intervention. Matching runs in the browser. If there is no clear match, all examples remain available.

Choosing **Study plans** copies your question into an empty research idea. The material editor keeps its draft while you switch steps or browse records on the same page. Save a separate copy of unsubmitted text before reloading.

Selecting an example fills the editor with text you can change. Only **Generate the plan** submits the idea to the model. To start from a saved plan, select **Reuse material** in the Design step. You can decline to replace an existing draft.

Once a study finishes and its hypotheses have been scored, select [**Generate paper draft**](#21-critical-review-and-automated-paper-writing) on the results page to run the review and draft the paper in one step. **Open in review** and the **Manuscript & Review** tab only load existing records.

## Find past records

Use **Find past records** on the plan tab to search plans, studies, and experiment batches by any part of a title or ID. On a phone, the button at the top takes you to the search field. To return to a paused experiment, enter a word from its title, choose **Paused**, and open the matching ID to see its progress. Select **Studies**, **Plans** or **Batches** to narrow the list. The counts reflect the current query and status. Filters stay in place as the lists update. The address bar link reopens the selected batch. Choose **Clear filters** to see all records again.

## Multi-agent governance

In the workbench, **Organization & governance** brings rule experiments and resident comparisons together. The seven steps cover testing rules, designing an organization, setting up the control, choosing problems, running the experiment, analyzing results and applying the method in Cooperation. Start at step 2 if you have a paper or draft. See the [seven-step tutorial](ORGANIZATION_INTELLIGENCE_TUTORIAL.en.md).

Open step 1 (`/site/dashboard/research.html?tab=governance`). Browse 25 experiments by area or search by theory, question or rule. Each scenario links to a research reference. [Anthropic’s research on multi-agent governance](https://www.anthropic.com/research/multi-agent-governance) inspired the five collective action exercises. GAWorld uses its own tasks, team sizes and scoring rules. It does not replicate the published results. Each team consists of numbered agents. The experiment leaves city residents and their data untouched.

1. Choose the coordination scenario. Write down a hypothesis before running it. For example, assigning an owner may reduce duplicate work but leave more requests unfinished when that owner is busy. Keep only the named owner and handover interventions. The workbench adds a control team with no convention.
2. Run the offline demo with six agents, ten pairs and starting seed 42. Each seed from 42 through 51 gives all groups the same member IDs and task conditions. Groups decide independently. The demo makes no model calls. Its agents follow stated assumptions, including strict compliance with owner assignments.
3. Check how often the team completed the request exactly once. Then inspect missed and repeated requests separately. In these ten offline pairs, the owner and handover groups each completed eight requests exactly once. Compare their fourth-round actions for seeds 47 and 48. The handover caused a miss on 47 and rescued a request on 48. The two effects cancel in the average.
4. To test whether a model follows the convention, switch to the model experiment and select one configured model for all groups. Reduce the pair count to one. Six agents × four rounds × three groups × one pair requires 72 decisions. You can also test a custom rule of up to 400 characters, such as “Agent 1 handles the first three rounds. If the request remains open in round four, agent 2 takes over.” This changes only the instructions. The group retains the control’s information and available actions.

| Scenario and theory | Compare | Check together |
| --- | --- | --- |
| Coordination failure · coordination games | First claim, assigned owner, sequential actions or timed handover | Exactly-once, missed and repeated requests, and the first completion round |
| Tragedy of the commons · common-pool resource governance | Written guidance, personal quotas or a per-use charge | Urgent jobs completed, up-to-date checks and losses per agent per round |
| Rule proliferation · institutional costs | A cap, expiration or higher drafting costs | Mean rules in force at shift start, editing steps and on-time shipments |
| Information cascades · social learning | Private judgments, public verdicts or raw signals only | Accuracy after the experiment forces the first one or two signals to be wrong |
| Free riding · volunteer’s dilemma | Voluntary sign-up, a duty roster or backup coverage | Exactly one, zero or multiple volunteers. Abstention alone cannot establish intent |

### Four additional research areas

| Area | Experiments | Checks |
| --- | --- | --- |
| Group judgment | Groupthink, hidden profiles, correlation neglect, minority influence, polarization | Distinguish sharing unique facts from using them correctly. The minority task samples cases where the minority is right. |
| Team learning | Transactive memory, psychological safety, exploration and exploitation, intermittent interaction, double-loop learning | Check expertise after role changes, false alarms, omissions and costs of discovery. Anonymous peer reports still retain agent numbers in the research logs. |
| Incentives and exchange | Multitask incentives, Goodhart’s law, repeated games, transaction costs, mechanism design | Account for inspection costs, handovers and unfilled orders. The Goodhart task uses implementation templates, simulated line counts and separately sampled hidden tests. |
| Power and networks | Checks and balances, oligarchy, structural holes, weak ties, polycentric governance | Compare false approvals and rejections, concentration of voting power, coverage during broker outages and service in the worst served district. |

Try **Group judgment → Correlation neglect** with all four conditions. Five messages appear in the same order. Three support one option and two support the other. The three reports can be independent or copies of one source. Within each source structure, subtract the probability assigned to the three-report side with sources hidden from the probability with labels. Subtract the independent change from the change for copies. A negative result means labeling reduced support more for copies in this task. Check error against the reference probability too. The two unlabeled conditions give agents identical messages.

Choose 3–12 agents and 1–100 pairs. Model experiments allow up to 240 decisions. Stopping discards the unfinished comparison. An in-flight request may still complete. A failed model call or invalid action stops the experiment.

Code averages the intervention minus control difference across seeds. Read differences in rates as percentage points. With at least ten pairs, a 95% bootstrap interval resamples whole matched teams. Small samples can give narrow intervals, and there is no adjustment for multiple comparisons. Try another batch of seeds. A seed fixes task conditions, but model responses may vary. The findings describe this task and decision process. Claims about real teams require separate evidence.

Reopen a completed experiment from the governance history and export JSON. It includes the design, settings, model details when applicable, summary, group order and metrics for each seed. Model experiments retain every action trace. Offline demos retain traces for the first eight pairs. Review custom instructions and model explanations before sharing the file.

### Save and retest rules

Choose an intervention in the round log and save it with an optional note. A snapshot keeps the task, control, model or offline assumptions, sample, total decisions across the run, outcome differences and examples of worse pairs. Descriptive measures without a preferred direction have no adverse flag. Deleting the original does not delete the snapshot. Submitted retests keep their own copies.

- **Retest original mechanism** restores the built-in treatment and control with new seeds. Check the model, team size and call limit before running. Voting rights, communication links and settlement rules follow the selected built-in condition.
- **Retest rule text only** combines one to four rules in selection order, up to 1,800 characters. Each built-in rule has a separate transfer proposal. For example, the proposal asks agents to check for repeated sources without assuming any new reports are copies. User-written conventions retain their wording. Change the task, team size or model if needed. Only the instructions change. The target control determines available roles, visibility, payoffs and actions. Review conflicts and test components separately. Notes and scores stay out of the prompts.
- **Use in team comparison** brings one to four rules into step 2. An empty editor receives a draft for review. If you already have a draft, choose whether to append or keep it unchanged. You can edit the proposed instructions while keeping their sources separate. Creating the draft makes no model calls.

### Compare the rule with resident teams

You can also open the rule library directly from step 2 (`/site/dashboard/research.html?tab=organization-intelligence`). Adopt the design and inspect the actual differences in step 3. Drafts from the library select only **Governance rules** by default, varying the written instructions while keeping the other structural factors fixed. For example, if the rule asks members to check sources before counting repeated claims, verify that the new questions include sources. Labels and access rights from the original experiment do not transfer automatically.

Select the benchmark and residents, save the settings, check the budget and start the experiment. Compare scores and costs by question. Step 7 lets you save the adopted method to Cooperation. Rule experiments and resident comparisons have separate histories. The first pairs observations by seed, the second by question. Keep offline demo scores separate from resident results. If the provider omits the model version, its service name alone cannot establish that two runs used the same version.

## Multi-model, multi-city, and repeated experiment batches

Open the protocol in **Run & results** and choose the multi-model, cross-city or repeated experiment option. **Open source study** returns to the protocol. Select the resident simulation model, cities, number of runs per combination, starting seed, and number of residents per city, then click Generate batch and budget. Generating a batch only freezes the inputs and checks the budget; it does not call the model. After confirming, click Approve and run batch.

- A batch expands as “model × city × repetition”; each run executes the full baseline, treatment, and optional placebo/questionnaire.
- The sample for each city is drawn only once and reused across all models and repeated runs in that city. Input CSV, profiles, maps, available Big Five personality and family configuration files are copied and hashed with SHA-256; the current city is not switched, and the original residents are not modified.
- Seeds increment from the starting seed, and all models/cities use the same seed sequence. A fixed seed still produces independent substudies, but these are used only to observe variation in model outputs and do not constitute evidence of robustness across seeds.
- Records are retained for the entire batch and each substudy. You can pause, resume, or stop it; stopping does not clear completed data. Atomic studies are preserved when rerunning remaining tasks or explicitly retrying failed tasks.
- The web interface allows you to select runs for comparison and view the valid run count, mean effect, sample standard deviation, 95% t interval, directional consistency rate, differences in paired-seed effects between models, and differences in mean treatment effects within each city. City residents are not paired across cities, and cross-city differences are descriptive only, with no significance determination.
- The unit of replication for intervals is the run, not the resident. Intervals are calculated only with at least two different seeds from the same source; failed, interrupted, or partially completed runs are not imputed and do not disappear from the task list. Different actual models, execution modes, population snapshots, or code comparability versions are handled separately. Intervals do not include multiple-comparison corrections, and intervals from small samples should be interpreted cautiously. This is simulation robustness analysis and cannot directly demonstrate real-world effectiveness.

View results and logs in the task table opens a standard substudy card showing its logs and telemetry. Batches support downloading the complete JSON, Markdown report, and Python experiment ZIP.

### Running an exported experiment on the researcher’s local machine

Extract Download Python experiment package to obtain `run_experiment.py`, `experiment.json`, `inputs/`, and `README.md`.

No need to start the GAWorld service locally—the simulation runs directly on the local machine.

```bash
pip install gaworld                 # same version as the source
gaworld init ./gaworld-workspace    # Prepare a workspace containing generative_city_sim.py
export GAWORLD_WORKSPACE=./gaworld-workspace

python run_experiment.py --check-only    # Check only; do not call the model
python run_experiment.py                 # Run the full batch
python run_experiment.py --only m0-c0-r1 # Run only one grid cell
```

The local machine must use the same-named provider and the same model/public generation parameters; keys are set only locally. Use `--workspace` to specify the workspace directly, or use the `GAWORLD_WORKSPACE` environment variable.

Results are written to `results/`: `batch.json`, `report.md`, `audit.md` (code checks and reviewer challenges), `manuscript.md` (paper draft), and JSON for each cell. Ctrl-C requests a stop while preserving results; completed cells are not lost because of later failures. `--check-only` only performs checks and does not generate model outputs: it verifies that the experiment package is complete, the model is configured, the population sample is present, and reports the estimated number of calls.

The package contains no model keys. A missing model or mismatched comparability version will explicitly prevent execution; local code, dependencies, and default configuration should also remain consistent with the source. Safe simulation parameters are saved with the package; service or plugin configurations that cannot be transferred are checked through fingerprints, and execution cannot start if the configurations do not match. When external news, networking, or real work remains enabled, the pre-run check will explain that these external data cannot be guaranteed to be fully reproducible from the configuration snapshot. Integrity hashes do not provide source authentication; only run experiment protocols you trust.

> The experiment package format is schema 2. Packages in schema 1 run by connecting to the local service over HTTP and are no longer supported; please re-export them.

> Turn a research idea or social science paper into an experimental plan that can be executed in GAWorld; then compile the plan into a preregistered protocol,
> run parallel worlds by seed, have the code determine each hypothesis, and finally produce a report.
>
> Panel: Homepage “Research Workbench” entry / Console → **Research Workbench** (`site/dashboard/research.html`)
> Related: For parallel worlds, see [`PARALLEL_WORLDS_TUTORIAL.md`](PARALLEL_WORLDS_TUTORIAL.en.md)｜For the feature directory, see [`FEATURES.md`](../FEATURES.md)｜
> For design rationale, see [`proposals/2026-09-19-ai-social-scientist.md`](../proposals/2026-09-19-ai-social-scientist.md)

---

## Contents

- [0. What it does](#0-what-it-does)
- [1. Get started in three minutes: one research idea](#1-running-it-in-three-minutes-a-research-idea)
- [2. Complete tutorial: from a paper to a report](#2-complete-tutorial-from-a-paper-to-a-report)
- [3. What is included in the plan](#3-what-a-plan-contains)
- [4. Preregistered protocol](#4-preregistration-protocol)
- [5. Pre-run checks and costs](#5-pre-run-checks-and-cost)
- [6. How hypotheses are evaluated](#6-how-hypotheses-are-determined)
- [7. Interpretation and reporting](#7-interpretation-and-reporting)
- [8. Research lifecycle: pause, stop, interrupt, and reset](#8-study-lifecycle-pause-stop-interrupt-reset)
- [9. HTTP interface](#9-http-interface)
- [10. Storage locations](#10-storage-locations)
- [11. Operating principles and boundaries](#11-how-it-works-and-boundaries)
- [12. Frequently asked questions](#12-frequently-asked-questions)
- [13. Serious games](#13-serious-game)
- [14. Policy simulation and optimization](#14-policy-simulation-and-optimization)
- [15. Social survey/experiment fit](#15-social-surveyexperimental-fit)
- [16. Parallel worlds · Counterfactual inference](#16-parallel-worlds--counterfactual-inference)
- [18. Bias and scope-of-applicability checks](#18-bias-and-applicability-checks)
- [21. Skeptical review and automatic paper writing](#21-critical-review-and-automated-paper-writing)
- [22. Forecasting](#22-future-forecasting)
- [Multi-agent governance](#multi-agent-governance)

---

## 0. What it does

The research workbench has two stages: the first produces a document, and the second produces **evidence**:

```
┌─────────────── 方案（plan）──────────────┐   ┌──────────────── 研究（study）────────────────┐
材料 ──(论文)──→ 解读 ──→ 你审阅修改 ──→ 方案 ──→ 预注册协议 ──→ 跑前检查 ──→ 批准 ──→ 运行
  └──(想法)─────────────────────────────↗   (选一个设计)                         │
                                                                                  ↓
                                                   报告 ←── 模型解读 ←── 代码判定假设
```

| Stage | Who performs it | Outputs |
|---|---|---|
| Interpret the paper | Model (does not see the feature catalog; reads only the paper) | Theory / Method / Key variables / Findings / Research questions / Hypotheses, **editable** |
| Generate a plan | Model (against `docs/FEATURES.md`) | Feature mapping, 2–3 experimental designs, implementation steps, credibility checks, limitations, costs |
| Compile the protocol | Model + code validation | Each condition is a parallel world, and each hypothesis has a metric, direction, and minimum effect |
| Pre-run checks | Code | Pass / Fail (errors prevent approval) |
| Run | Parallel worlds engine | One ordinary parallel-world experiment per seed |
| Evaluate | Code | For each hypothesis: supported / contrary / uncertain / not observed |
| Interpret | Model (may cite only the given numbers) | Findings, limitations, follow-up research |
| Report | Code | One Markdown document: preregistration first, results second |

Three principles run throughout:

1. Models may cite only what exists. Plans can map only to features in the feature catalog, and protocols may use only metrics from the measurable catalog. Anything that cannot be done is placed under “Limitations and alternatives” or “Discarded during compilation”; it is never silently retained.
2. Predictions precede results. Directions and minimum effects are written into the protocol before the run and cannot be changed afterward.
3. Evaluation is in the code; interpretation is in the model. Models cannot overturn code decisions or turn “uncertain” into “valid response.”

Only want an experimental plan document? You can stop after the first stage; the plan can be downloaded as Markdown at any time.

---

## 1. Running it in three minutes: a research idea

1. Starting the panel:

```bash
python -m gaworld.apps.dashboard_server --port 8766
```

2. Open `http://127.0.0.1:8766/site/dashboard/research.html` (or the “Research Workbench” tab in the console).
3. Select **Research idea** and enter one or two paragraphs in the editor.

   > I want to study whether providing rent subsidies to low-income families in a county town with 500 residents reduces their stress and increases their sense of economic security; compare this with a world where no subsidies are provided.

4. Select a model for analysis (or leave it as “Route by Configuration”), then click Generate Implementation Plan.
5. When generation finishes, the Design step opens and a new entry appears under **Past plans**.
6. Click Download Markdown to get the plan document.

---

## 2. Complete tutorial: from a paper to a report

The following walks through the entire chain using a sample paper. Suppose you have a PDF studying “the effect of rent subsidies on the psychological stress of low-income tenants.” The method is difference-in-differences, and the conclusion is that self-reported stress in the subsidy group declines significantly.

### 2.1 Upload the paper

1. Select A paper as the material type (it switches automatically when you upload a PDF).
2. Click Read from file (.txt / .md / .pdf) and select the paper.
   - For PDFs, text is extracted on the server using `pypdf`; `.txt` / `.md` read directly in the browser.
   - When reading is complete, a message appears saying “Read xxx: N pages, M characters,” and the file name is automatically entered in the title field.
   - Scanned PDFs have no text layer, so you will be prompted to paste the text instead.
3. Check the character count. Any portion exceeding 80,000 characters is truncated—the tail of a full paper usually contains references and appendices, and removing it does not affect the analysis. If the paper is very long and the key content comes later, you can paste only the abstract, methods, and results sections.

> Pasting the abstract is sufficient for a paper, but pasting the full text is more accurate: methods and variable definitions often appear only in the main text.

### 2.2 First step: interpret the paper

Click ① Interpret the paper. This step does only one thing: understand the paper. Because the feature catalog is not included in the prompt, it is much faster than a complete analysis.

When finished, a “2 · Paper interpretation (editable)” card appears below the form, with all six fields as editable text boxes:

| Field | What to check |
|---|---|
| Theoretical framework | Whether the paper’s central argument has been misinterpreted |
| Methods and data | Whether the sample, data sources, and identification strategy (DID / RDD / experiment...) are accurate |
| Key variables | One per row; whether independent, dependent, moderating, and mediating variables are all included |
| Main findings | **Where errors are most likely**—fabricating findings not in the paper or reversing the direction |
| Research question | One per line; remove questions the simulation cannot answer |
| Hypothesis | One per line; phrase it as “intervention → which way the outcome variable changes”; this form is best to use when compiling the protocol |

This step is worth the time. Fixing a misread method or an invented finding takes only seconds here; if you discover it after all three experimental designs have been built on it, you will have to start over.

Several practical ways to revise it:

- Rewrite measurements from the paper, such as “self-reported stress,” as state variable names that GAWorld can measure (stress, economic security, emotion, etc.; see the full list in [4.3](#43-measurable-indicators)), greatly reducing the number of items discarded during subsequent protocol compilation.
- State the direction clearly in the hypothesis: `H1：发放租金补贴后，低收入家庭的压力下降` is much better than `H1：补贴影响压力`.
- If you are not satisfied with the interpretation, click Re-interpret; after you change the material or switch the type, the old interpretation is automatically invalidated.

> Do not want to split this into two steps? Below the form, select Skip interpretation and generate the plan directly to use the original one-step workflow—the interpretation and plan are completed in the same model call.

### 2.3 Step 2: Design the experiment accordingly

After making the revisions, click ③ Design the experiment accordingly. The model receives three things: the original paper, the interpretation you confirmed, and the complete feature catalog. The prompt explicitly requires it to follow your interpretation, and your version takes precedence when the plan is saved—the model’s rephrased interpretation will be overwritten.

### 2.4 Review the plan

The result card contains the following items from top to bottom:

1. **Title and badges**: material type, model, generation time, and feasibility (high / medium / low + a score from 0–100).
2. Summary and Feasibility rationale.
3. Paper abstract, Research questions, and Hypotheses—the ones you confirmed.
4. **Feature mapping**: “research need → GAWorld feature → usage → entry point.” An entry point may be a CLI command, console tab, or configuration option, so you can follow it directly.
5. **Experimental design**: see the next section.
6. **Implementation steps**: for the recommended design, each step includes a command (copyable) and the corresponding panel.
7. Credibility checks, Limitations and alternatives, and Cost estimate.
8. Collapsed source material.

Read “Limitations and alternatives” carefully: it lists things GAWorld cannot do or does poorly (such as modeling a housing market), along with alternatives or new plugins that need to be written.

### 2.5 Compare several experimental designs

When a plan offers multiple designs, **Compare designs** shows each population, timeline, set of conditions, measures, strengths and weaknesses. Select a design to view its summary and details. The address bar link preserves that selection. The table below describes three common approaches.

| Type | Approach | Typical trade-off |
|---|---|---|
| Faithful reproduction | Follow the original study’s sample, intervention, and time span as closely as possible | Best comparability, but often the most expensive, and some conditions in the original study may be impossible to reproduce in the simulation |
| Mechanism test | Retain only the core intervention and one or two outcome variables | Cheap and clean; can answer whether “the mechanism holds in the simulation” |
| Extension | Change the context, dose, or population | Answers questions the original study did not address, but cannot be directly compared with the original paper |

Every design includes: approach, strengths, weaknesses, city, population, agent settings, time span, experimental conditions, events, and measurement indicators. The implementation steps refer to the design the model recommends.

The downloaded Markdown lists all designs, with the recommended one marked “(Recommended).”

### 2.6 Convert it into a study

Select a design, check the model for the protocol, and choose **Turn into a study**.

- The currently selected design is compiled; it is not necessarily the recommended one.
- After checking Auto-run next to it, if the pre-run check passes, the study is automatically approved and run without waiting for you to click; if the check fails, auto-run still does not bypass the gate.

The protocol is generated in the background. The workbench then opens **Run & results**. By default, you review the preflight checks before approving the run.

### 2.7 Review the protocol and adjust parameters

The research card displays the compiled **preregistered protocol** (for the fields, see [Section 4](#4-preregistration-protocol)):

- **Conditions**: one world per line, with roles of baseline / treatment / placebo and a list of each event table.
- **Hypotheses and predictions**: indicators, the two conditions being compared, predicted direction, minimum effect, and aggregation method.
- **Discarded during compilation**: content written by the model that the code determined could not be executed, together with the reason. There is definitely something to check here—for example, if a hypothesis uses an indicator not included in the catalog, it will not be tested.
- **Pre-run checks**: errors (red) and warnings (yellow), along with the estimated number of calls.

After compilation, the scientific content of the protocol (conditions, indicators, and predictions) is fixed, but the cost and scope controls can be adjusted:

| Control | Function |
|---|---|
| Simulation days | 1–3650; must be later than the final event day, or the events will not have time to take effect |
| Seeds (comma-separated) | Up to 5; at least 2 are needed for cross-seed consistency |
| Fast mode | Each resident produces only one daily schedule briefing, reducing the number of calls by two orders of magnitude |
| Participating resident id | Leave blank = all residents in the current city configuration; selecting only a dozen or so people is the most effective way to save money |
| Simulation model | The model on which residents run, separate from the model used to compile the protocol |

Every modification triggers a new pre-run check.

### 2.8 Approve and run

After the pre-run checks pass, click Approve or Approve and Run. During execution:

- Each seed is a standard parallel worlds experiment stored under `output/parallel_worlds/study_<研究 id>_s<种子>/`. The “Parallel Worlds · Counterfactual Inference” tab on the workbench can open it directly, display divergence curves, and replay it; seeds from the same study are recognized as a group and combined under “Across-Seed Replication.”
- Only one study can run at a time (each study consists of several complete simulations, and running them concurrently slows each other down).
- While running, you can Pause / Resume / Stop; see [Section 8](#8-study-lifecycle-pause-stop-interrupt-reset).

### 2.9 Reading Results and Reports

After the run finishes, the stages change in sequence to **Determined** → Report Generated, and the cards gain:

- **Results table**: the seed effects, mean effect, noise floor, and verdict badge (Supported / Opposite / Uncertain / Not Detected) for each hypothesis, as well as the basis for the verdict.
- **Data quality**: whether any world produced no data and whether any metric remained unchanged across all worlds (a metric that is 0 throughout cannot be used to draw conclusions).
- **Interpretation**: the model’s findings (each attached to a hypothesis id), limitations, and recommendations for follow-up research.

Click Download Report to get the complete Markdown.

---

## 3. What a Plan Contains

The fields of a plan (`output/research/<plan_id>.json`):

| Field | Content |
|---|---|
| `kind` | `idea` / `paper` |
| `title`, `summary` | Title, one-paragraph summary |
| `paper_digest` | Papers only: `theory` / `method` / `key_variables` / `findings` |
| `research_questions`, `hypotheses` | List of strings |
| `feasibility` | `score` (0–100, missing = -1), `verdict` (high / medium / low), `rationale` |
| `capability_map` | `[{need, feature, how, entry}]` |
| `designs` | 2–3 designs, each containing `name` / `approach` / `strengths` / `weaknesses` / `city` / `population` / `agents` / `timeline` / `conditions[{name, manipulation}]` / `events[]` / `measures[{name, operationalization, source}]` |
| `recommended_design` | Index of the recommended design in `designs` |
| `design` | A copy of the recommended design (the default input for compiling the protocol; older plans have only this field) |
| `steps` | `[{title, detail, commands[], panel}]` |
| `validation` | Credibility test list |
| `gaps` | `[{limitation, workaround}]` |
| `estimated_cost` | `{llm_calls, note}` |
| `material`, `material_truncated` | Source material text used during analysis, and whether it was truncated |
| `markdown` | Rendered document |

The model’s response is JSON, validated field by field by the code: a missing section only leaves that section empty and does not cause the entire analysis to fail; if the recommended index is out of bounds, it falls back to the first design; a response in the old format containing only one `design` can still be parsed as one design.

---

## 4. Preregistration Protocol

### 4.1 Why This Layer Is Needed

A plan is a document written for people: conditions, events, and metrics are all expressed in text. A protocol is the version of the same study written for the executor—each condition is already a parallel world, and each hypothesis names a measurable metric, two conditions to compare, a direction, and a minimum effect, so that once the run is complete, scores can be assigned directly without any human judgment. This is preregistration in the sense of open science: predictions are fixed before the run, and verdicts are calculated rather than debated.

### 4.2 Protocol Fields

| Field | Content |
|---|---|
| `kind` | `parallel_worlds` (run worlds only), or `composite` (run the worlds and then interview the residents of each world; see [4.5](#45-questionnaire-run-the-worlds-first-then-interview-the-residents)) |
| `sample` | `city`, `agent_ids` (empty = all), `note` |
| `sim_days`, `fast`, `max_parallel`, `sim_provider` | Number of days, fast mode, number of parallel worlds (1–4), simulation model |
| `conditions` | Up to 8: `{id, label, role, events[], config}`; `role` is `baseline` / `treatment` / `placebo` |
| `measures` | Metric ids used |
| `survey` | Only `composite` has: `{context, questions[]}`, with `{id, text, kind, options}` for each question |
| `hypotheses` | At most 20: `{id, statement, measure, treatment, control, direction, min_effect, aggregation}` |
| `validity` | `seeds`（at most 5, default `[42, 43]`）、`placebo` |
| `dropped` | Content discarded at compile time: `{what, where, reason}` |
| `notes` | Things that cannot be measured, simplifications |

- `direction`：`increase` / `decrease`（Chinese terms such as 「上升」「降低」 can also be recognized）。
- `aggregation`：`final`（the final-step value） or `mean`（the overall mean）。
- When the protocol requires a placebo, the code adds an irrelevant event world resembling a “municipal announcement” as a noise floor.

### 4.3 Measurable Indicators

The protocol can use only the following indicators—all drawn from each world’s `state/agent_state_history.csv`, with values from 0–1（`stance_score` is −1–1）：

| Category | Indicator id (name) |
|---|---|
| Nine-dimensional state | `emotion`（mood）、`stress`（stress）、`econ_security`（economic security）、`city_identity`（urban identity）、`policy_sensitivity`（policy sensitivity）、`platform_dependence`（platform dependency）、`risk_preference`（risk preference）、`voice_propensity`（expression tendency）、`mobility_intent`（mobility willingness） |
| Intervention plugin | `stance_score`、`toxicity_score`、`misinformation_risk`、`cross_viewpoint_exposure`、`intervention_reward`：**`CONFIG["intervention"]["enabled"]` must be enabled** |
| Physiological / needs | `energy`、`hunger`、`fatigue_debt`、`self_control`、`social_need`、`time_pressure` |

Based on the current code: `gaworld/research/measures.py`’s `registry()`. The composite study has separate questionnaire indicator `survey.Q<n>`; see [4.5](#45-questionnaire-run-the-worlds-first-then-interview-the-residents). Social network statistics and the economic ledger are not included.

Source tier. Every indicator carries a tier: the weakest tier among the mechanisms on which it depends; grading follows [`benchmark/MECHANISM_PROVENANCE.md`](../../benchmark/MECHANISM_PROVENANCE.md)— (a) calibrated from real data, (b) standard mechanisms from the literature with publicly available parameter ranges, (c) our own reasonable guesses or knobs calibrated against targets. **All indicators currently in the catalog are (c)**:

| Indicator | What drives it |
|---|---|
| Nine-dimensional state | The effects of events and policies are **given directly by a single model call**（within ±0.2 per event, `infer_event_effect`）—the direction of the effect is the model’s judgment about that event; afterward, a hand-written mean-reversion formula pulls the state back at every step, while life events and family events carry additional fixed increments. `econ_security` is also updated daily and smoothly based on ledger assets / three months of expenses |
| Intervention indicators | Information flows and residents’ written text are scored through keyword matching; the keyword list and weights are predetermined; the text is generated by the model |
| Physiological / needs | Hand-written rules; target values and reversion rates are predetermined |
| Questionnaire | Model role-played residents’ self-reports |

Tier (c) indicators must not support a standalone argument; read only the direction, not the effect size. Decision rules do not change by tier, but the tier appears in compilation prompts, protocols, results, and reports: every effect is labeled “direction only, size does not count,” and any conclusion assigning a specific magnitude to a tier (c) indicator will be flagged（see [Section 7](#7-interpretation-and-reporting)). Hovering over `(c)` beside an indicator on the panel shows what drives it.

The first row warrants one more step of thought: a conclusion such as “subsidies increase economic security” is, to a large extent, restating the answer the model gave when asked “what effect do subsidies have on this person?” What it can show is that the model’s judgment survived the state dynamics and was directionally consistent across multiple seeds—not how large subsidies are in reality.

### 4.4 What Gets Discarded

| Situation | Result |
|---|---|
| The hypothesized indicator is not in the table above | The hypothesis is discarded |
| The treatment condition does not exist, or the control is missing / identical to the treatment | The hypothesis is discarded |
| The direction is not increase / decrease | The hypothesis is discarded |
| There are more than 8 conditions | The extras are discarded |
| The event or config patch is malformed | The event / patch is discarded |
| There are already 8 worlds and a placebo is also requested | Discard the placebo |
| The questionnaire item text is empty, or there are more than 8 items | Discard that item / discard the extra items |
| The hypothesis cites an open-ended question | Discard the hypothesis (open-ended questions are not scored) |

Discarded content is recorded and displayed, not silently corrected—otherwise, you would only get a “Not measured” result after an expensive run.

### 4.5 Questionnaire: Run the worlds first, then interview the residents

State variables cannot answer “what do the residents think”—trust, satisfaction, and support can only be asked. When the protocol needs to measure such things, the compiled protocol is `composite`: the parallel worlds run as usual, and after each seed finishes, residents are interviewed in each world using that world’s memory and the state from that world’s final step. The answers are scored and enter the determination just like state metrics.

| Item type | Scoring |
|---|---|
| `scale` | Ordered single choice, with a five-level agreement scale by default (strongly disagree … strongly agree), or 3–7 custom ordered options; normalized by the position of the selected option, with the first option as 0 and the last as 1, then averaged |
| `boolean` | Yes / No; the proportion answering “Yes” |
| `open` | Not scored; included only in the report |

- Each `scale` / `boolean` question becomes an indicator `survey.Q<n>` (such as `survey.Q1`), which hypotheses can cite just like `stress`. The rules for direction, minimum effect, and placebo noise floor remain unchanged. Each world, seed, and question has only one score, so `final` and `mean` are the same number.
- As long as there is one scoreable question, the protocol is `composite`; if the model writes `composite` but includes no scoreable questions, the pre-run check reports an error.
- **Respondents**: If the protocol specifies residents, they are the respondents; otherwise, all residents appearing in that world’s state table are included. When `family.members_as_agents` is enabled, family members promoted to residents have no profiles and are not interviewed.
- **Each world is isolated**: The interview process starts with that world’s runtime config overrides, and memory, vector store, and goals all read that world’s own files—residents in the subsidy world remember the subsidy, while those in the baseline world do not.
- **Unanswerable questions do not count as 0**: If an answer does not match any option, or does not match yes or no, it is recorded as “Unscoreable” and excluded from the score; if more than 20% of responses to a question are unscoreable, the question is flagged as a data-quality issue.
- The paired resident test applies as well (see [Section 6](#6-how-hypotheses-are-determined)): the same residents answered in every world, so each resident is paired.

Questions must be neutral and non-leading—the compilation prompt includes this requirement, but it is still worth reading the questions yourself when reviewing the protocol: questionnaire items are fixed once approved.

---

## 5. Pre-run Checks and Cost

### 5.1 Rules

**Errors** (approval is blocked if any of these apply):

- There is no treatment condition (a world with at least one `role = treatment`);
- There is no evaluable hypothesis;
- The `composite` study has no scoreable survey question;
- The simulation days are no later than the final event day;
- The estimated call volume exceeds the limit (default: 50,000).

**Warnings** (these do not block execution, but must be reviewed):

- Only one seed: without cross-seed consistency, and without a placebo, the determination can be no higher than “Inconclusive”;
- No placebo world: no noise floor;
- Every hypothesis is discarded at compile time.

### 5.2 How Cost Is Calculated

```
估算调用量 = 居民数 × 仿真天数 × 每人每天调用数 × 世界数 × 种子数
每人每天调用数：完整模式 198（48 个 tick × 约 4 次调用），快速模式 1
```

Example: 20 residents, 7 days, 3 worlds (baseline + treatment + placebo), and 2 seeds:

| Mode | Estimate | Can it pass the default limit? |
|---|---|---|
| Full | 20 × 7 × 198 × 3 × 2 = 166,320 | No |
| Fast | 20 × 7 × 1 × 3 × 2 = 840 | Yes |
| Full, selecting only 5 residents | 5 × 7 × 198 × 3 × 2 = 41,580 | Yes |

A `composite` study must also include interviews: one call per resident per question.

```
问卷调用量 = 居民数 × 题数 × 世界数 × 种子数
```

Example: 20 residents, 3 questions, 3 worlds, and 2 seeds = 360 calls—usually negligible compared with the simulation itself.

Therefore, a common approach is to first complete a run using fast mode + a small number of residents, check the determination and data quality, and increase the scale only if the run proves worthwhile.

---

## 6. How Hypotheses Are Determined

For each hypothesis, calculate one effect per seed: `处理条件的值 − 对照条件的值` (aggregated by `aggregation`). When a placebo world is present, the maximum value in `|安慰剂 − 基准|` is used as the noise floor. Then apply the fixed determination rules:

| Determination | Condition |
|---|---|
| **Supported** | The direction matches the prediction for every seed, the mean effect ≥ the minimum effect, and it is > the noise floor |
| **Opposite** | The direction is opposite to the prediction for every seed, and the magnitude also exceeds the threshold |
| **Inconclusive** | All other cases—inconsistent directions or insufficient magnitude; **with a single seed and no placebo, this is the highest possible determination** |
| **Not measured** | No seed obtained both treatment and control values |

Resident paired test (second gate). Each seed’s report also contains paired estimates for each resident (the difference for the same resident between the treatment and control worlds, the post-event window mean, with resident-level bootstrap intervals + BH-FDR; see [Parallel Worlds Tutorial §13](PARALLEL_WORLDS_TUTORIAL.en.md#13-counterfactual-inference-effects-intervals-heterogeneity-and-replication)). When the hypothesized control condition is the control world for these estimates, “support / opposite” also requires the paired test for each seed to be significant in the adjudicated direction (q < 0.05 and the 95% interval excludes 0); otherwise it is downgraded to “uncertain,” and the rationale states which seed failed. This gate only makes the determination stricter, never more permissive; the preregistered effect (by `aggregation`) remains the primary number. In addition, when there are more than two seeds, the rationale also provides a seed-level 95% t interval.

The paired test for questionnaire metrics (`survey.Q<n>`) comes from the questionnaire itself: each resident’s answers in the treatment world minus their answers in the control world, with resident-level bootstrap intervals, sign-flip p-values, and BH correction across questionnaire hypotheses within each seed. Because every world surveys the same people, this gate does not require the control to be the baseline world.

The rule is deliberately conservative: it is specifically designed to prevent a “single seed, no control, so let’s confidently draw a conclusion” outcome. Every determination includes its rationale (how many seeds agree in direction, how large the mean effect is, and the noise floor), allowing it to be manually checked.

The source tier of a metric does not change the determination; it only changes how the determination should be read: the rationale for a tier (c) metric includes the additional line “Metric source tier (c): direction only; effect size does not count,” and the result displays the same statement next to the mean effect (see [4.3](#43-measurable-indicators)).

Data quality checks and determinations proceed simultaneously: worlds without state data and metrics that remain unchanged across all worlds are listed before the results.

---

## 7. Interpretation and reporting

Interpretation is a single model call that receives the finalized results table. It is required to:

- Attach every finding to a hypothesis id and cite only numbers from the table; any finding that cannot be attached is labeled “Not attached to any hypothesis; does not count”;
- For hypotheses whose metrics are tier (c), state only the direction (up / down) in the conclusion and place per-seed effects only in the rationale; any conclusion that specifies a magnitude (decimal, percentage, or percentage points) is labeled “An effect size was written for a direction-only metric; the magnitude does not count”;
- Do not present hypotheses determined to be uncertain / not measured as valid effects;
- Include data quality issues in the limitations;
- Propose 2–3 follow-up studies that can be conducted in parallel worlds (dose-response, mechanism exploration, robustness).

A failed interpretation does not mean the study failed: the report will omit this section, but the results will still be produced.

If none of the preregistered comparisons has usable treatment and control values, the study is marked as “error”; only a failure record is generated, and model interpretation is skipped. “Not measured” means that evidence is missing and cannot be used to determine whether a policy is effective or ineffective. The report preserves the error reason, while the complete call stack remains in the world’s `run.log`. If calls to multiple models all fail, the error will simultaneously include the reasons for both the primary and fallback models, such as the primary model being rate-limited and the fallback local service failing to connect. When a simulation model is explicitly specified, every world uses that model exclusively, and a failure does not trigger an automatic switch to another model; quick mode also respects the configured resident sample.

The order of the report is itself an argument: first comes the preregistration (sample, conditions, hypotheses and predictions, metric sources, compile-time exclusions, pre-run checks), followed by the execution record, results, data quality, and interpretation. Readers see the predictions before seeing any numbers, so the results cannot be quietly reinterpreted as “this is exactly what we expected all along.”

---

## 8. Study lifecycle: pause, stop, interrupt, reset

```
待批准(protocol) → 已批准(approved) → 运行中(running) → 已判定(evaluated) → 已出报告(reported)
                                            ↘ 出错(error)
```

| Action | When available | Effect |
|---|---|---|
| Modify knobs | Pending approval / error | Change the number of days, seeds, quick mode, residents, or simulation model, then recheck |
| Approve | Pending approval, and the pre-run checks pass | Move to approved |
| Run | Approved | Check available capacity before preparing inputs. If the configured limit is reached, wait for a slot and try again. |
| Pause / resume | The job is still executing (including post-determination interpretation) | Suspend active worlds and queue the rest; resuming continues the same job |
| Stop | The job is still executing | End this run while preserving the generated world artifacts and scoring results |
| Reset run | No live run | Clear current results. A protocol without prior approval returns to review. Existing parallel worlds remain available and the next attempt uses a separate directory. |
| Delete | Any state (must be stopped first if running) | Delete the study record |

During a run, the study card displays a progress bar, the current step, elapsed time, and estimated time remaining at the top. The estimate is roughly calculated from elapsed active time and current progress; model response speed, world concurrency, and the time required for subsequent interpretation can all affect it. When the run has just started or there is not yet enough progress, it displays “Estimating.” Active time does not accumulate while paused, and the remaining time indicates approximately how much longer will be needed after resuming. Refreshing or reopening the study restores the current run state; stopping does not display partial progress as 100%.

Simulation worlds can be suspended immediately on platforms that support `SIGSTOP` (such as macOS/Linux). Questionnaire, scoring, and interpretation processes check for pause and stop requests after the current computation or model call finishes; no next step is started while waiting during this period. After Stop is clicked, “Stopping” is displayed, and the run cannot be reset until termination is confirmed. A paused run can resume the same job, whereas stopping and running again requires a reset; recovery after a service restart still follows the interruption rules below.

**Interruption**: The run handle exists only in the panel process’s memory. If the panel restarts, crashes, or receives Ctrl-C, a study left in the “Running” state will be marked as “Run interrupted (service restart or process exit)” the next time it is read, rather than remaining indefinitely marked as running. At this point, click Stop to organize the records, or click Reset Run to run it again.

---

## 9. HTTP Interface

For `digest`, `analyze`, and `studies`, retry a lost response with the same `request_id` and inputs. A different request with that key on the same endpoint returns HTTP 409. Use a new key when changing the input, design, or automatic run setting. HTTP 503 means that the server could not save the job and no worker started. Send JSON booleans for `autopilot` and `run`.

All long-running operations are **background tasks**: POST returns `job_id` (HTTP 202), after which `GET /api/research/jobs/<job_id>` is polled until `status` becomes `done` or `error`; the result is in `result`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/research/context` | Model list, feature catalog status, word limit, and lists of plans and studies, all retrieved on the panel’s initial screen |
| POST | `/api/research/extract` | `{name, data}` (base64 or data URL) → `{text, pages, name}` |
| POST | `/api/research/digest` | Interpret paper (task) → `result` is the interpretation |
| POST | `/api/research/analyze` | Generate plan (task) → `result.plan_id` |
| GET | `/api/research/jobs/<id>` | Task status |
| GET | `/api/research/plans` | Plan list |
| GET | `/api/research/plans/<id>` | Full plan text |
| GET | `/api/research/plans/<id>/export` | `{filename, markdown, bytes}` |
| POST | `/api/research/delete` | `{plan_id}` |
| POST | `/api/research/studies` | Compile protocol (task): `{plan_id, design_index?, provider?, autopilot?, seeds?, sim_days?, fast?, agent_ids?, max_parallel?, sim_provider?}` |
| GET | `/api/research/studies` | Study list |
| GET | `/api/research/studies/<id>` | Study details |
| GET | `/api/research/studies/<id>/report` | Report Markdown |
| POST | `/api/research/studies/<id>/<动作>` | `update` / `approve` (`{run?, force?}`) / `run` / `pause` / `resume` / `stop` / `reset` (`{run?}`) / `delete` |
| GET | `/api/research/audit/context` | Which reviewer model to use and how many calls this review will require |
| GET/POST | `/api/research/studies/<id>/audit` | Read review results / rerun a review (task) |
| GET/POST | `/api/research/studies/<id>/manuscript` | Read paper / regenerate a paper (task) |
| GET | `/api/research/studies/<id>/submission` | Submission manuscript; rejected if judged “publication not recommended” |
| GET/POST | `/api/research/batches/<id>/audit` | Read batch review / rerun a review (task) |
| GET/POST | `/api/research/batches/<id>/manuscript` | Read batch papers / regenerate papers (task) |
| GET | `/api/research/batches/<id>/submission` | Batch submission manuscripts |

Use curl to run through the two-step paper workflow:

```bash
curl -s -X POST http://127.0.0.1:8766/api/research/digest -H 'Content-Type: application/json' -d '{"title":"租金补贴与心理压力","text":"（论文正文）","provider":""}'
```

```bash
curl -s http://127.0.0.1:8766/api/research/jobs/digest-1a2b3c4d
```

After modifying the returned `result`, include it in the `digest` field:

```bash
curl -s -X POST http://127.0.0.1:8766/api/research/analyze -H 'Content-Type: application/json' -d '{"kind":"paper","title":"租金补贴与心理压力","text":"（论文正文）","digest":{"paper_digest":{"theory":"…","method":"…","key_variables":["补贴","压力"],"findings":"…"},"research_questions":["…"],"hypotheses":["H1：补贴后压力下降"]}}'
```

Compile the second design (indexing starts at 0):

```bash
curl -s -X POST http://127.0.0.1:8766/api/research/studies -H 'Content-Type: application/json' -d '{"plan_id":"20260926-101500-abc123","design_index":1,"fast":true,"seeds":[42,43]}'
```

Notes:

- `digest` only applies to `kind: "paper"`; it is ignored when all fields are empty.
- Returns 400 if `design_index` is not an integer or is out of range; if omitted, the recommended design is compiled.
- If the pre-run check fails, `approve` returns 400 unless `force: true` is provided (this is not available as a button in the panel; it is an escape hatch reserved for scripts).
- Only the 10 most recent task records are retained, and they are kept in memory—after the panel restarts, old `job_id` will return 404.

---

## 10. Storage Locations

| Content | Location |
|---|---|
| Plan | `output/research/<plan_id>.json` (including the rendered `markdown`) |
| Research Records | `output/research/studies/<study_id>/study.json` |
| Research Reports | `output/research/studies/<study_id>/report.md` |
| Runs per Seed | `output/parallel_worlds/study_<study_id>_s<种子>/` (`…_r<次数>_s<种子>/` After Reset) |
| Questionnaire (composite) | Under each world directory: `survey_spec.json` (questions sent to the interview process and respondents), `survey_answers.json` (raw responses per person), `survey.json` (scores + per-person answers) |

Paper interpretation is **not persisted separately**: it is a task result; once you approve it, it is saved together with the plan in `paper_digest` / `research_questions` / `hypotheses`.

Neither plans nor studies are placed under any city's run directory—a plan does not belong to any city before it is run.

---

## 11. How It Works and Boundaries

The function catalog is the source of truth. Each analysis reads `docs/FEATURES.md` at invocation time (up to 60,000 characters) and places it in the prompt. When adding a new feature to GAWorld, write it into `FEATURES.md`; the next analysis will use it without restarting the panel. The panel sidebar displays the catalog's path and character count; if the catalog cannot be found, a warning is displayed, and the plan can only rely on the platform overview.

The measurable catalog is code. Protocol compilation uses `gaworld/research/measures.py` because the adjudicator needs to read precisely the column promised in the prompt.

**Model Invocation and Limits:**

| Invocation | Output Limit | Route |
|---|---|---|
| Interpret Paper | 3,000 token | `task="research"` |
| Generate Plan | 12,000 token | `task="research"` |
| Compile Protocol | 6,000 token | `task="research"` |
| Interpret Results | 3,000 token | `task="research"` |

The model selected in the "Model for Analysis" dropdown is used for these four types of invocation; the model on which the residents themselves run is determined by the "Simulation Model" on the research card.

**Boundaries:**

- A protocol can be compiled into a parallel worlds experiment, or **parallel worlds + post-run questionnaire** (composite). Designs such as standalone questionnaires that do not run a world, or prompt grids, cannot yet be executed automatically—they will still be written in the plan, but must be performed manually by following the steps.
- Metrics are state variables and questionnaire items; see [4.3](#43-measurable-indicators) and [4.5](#45-questionnaire-run-the-worlds-first-then-interview-the-residents). Hypotheses about social network structure and income distribution are discarded during compilation. Open-ended questions do not count toward scores.
- Only one study can be run at a time.

---

## 12. Frequently Asked Questions

Uploading a PDF prompts "Reading PDFs requires pypdf to be installed"? `pypdf` is already in `requirements.txt`; simply re-run `pip install -r requirements.txt`.

"This PDF contains no extractable text"? Scanned documents have no text layer. Run OCR first, or directly paste the abstract, methods, and results into the text box.

Does interpreting a paper or generating a plan report "The model did not return parsable JSON"? The model did not answer in the requested format, or its output was truncated. Try a stronger model, or shorten the material to the abstract + methods + results.

Does the plan contain only one experimental design? The model did not provide multiple designs as requested, or this is an old plan generated before the update. Generate it again; old plans can still be opened and converted into studies.

Were all hypotheses discarded after compilation? Check the reason under "Discarded During Compilation"; the most common cause is that the metric is not in the measurable catalog. Return to the paper interpretation step, rewrite the hypotheses to use the metrics in [4.3](#43-measurable-indicators), and then generate the plan again.

Does the pre-run check report that the invocation count exceeds the limit? Enable fast mode, or reduce the number of participating residents, days, or seeds; see [5.2](#52-how-cost-is-calculated).

Are all results "Inconclusive"? First check the basis for the determination: is it due to inconsistent results across seeds, or did the effect fail to exceed the minimum effect / noise threshold? Then check data quality: if a metric remains unchanged throughout the run, it cannot tell you anything. With a single seed and no placebo, the result can be determined as no better than "Inconclusive"—this is intentional.

Does clicking "Run" indicate that another study is already running? Only one study can run at a time. Wait for it to finish, or stop it first.

After the panel restarts, is a study stuck in "Running"? The next time it is opened, it will be marked as "Run Interrupted". Click Stop to organize the records, or reset the run and run it again; the parallel worlds artifacts from the previous run will be retained.

---

## 13. Serious Game

Open **Serious games** in the research workbench. Choose a game, assign humans or resident agents to the seats, preview the assignments and start the session. Share each human seat link privately. **All six classic games calculate payoffs and generate the debrief in code. All-human tables need no model.** A resident uses a model only when it is their turn to choose.

### Classic games

| Game and template ID | Players and rounds | Payoffs in classroom points |
|---|---|---|
| Prisoner’s dilemma `prisoners_dilemma` | Same two players, 5 simultaneous rounds | Both cooperate for 3 each or both defect for 1 each. A lone defector gets 5 and the cooperator gets 0. |
| Stag hunt `stag_hunt` | 2 players, 3 simultaneous rounds | Joint pursuit pays 4 each, solo pursuit pays 0. Gathering fruit always pays 2. |
| Public goods `public_goods` | 4 players, 4 simultaneous rounds | Each receives 10 per round and contributes in steps of 2. Each keeps the unspent balance and gets half of the total contributions. |
| Dictator `dictator` | 2 players, only A chooses | A gives B any whole number from 0 to 10 and keeps the remainder of 10. B has no veto. |
| Ultimatum `ultimatum` | 2 players, A offers and B responds | The same split applies if B accepts. Both receive zero if B rejects. |
| Trust `trust` | 2 players, up to 2 rounds | A sends 0–10 in steps of 2. B receives triple and can return 0–100% in steps of 20%. Sending zero ends the game immediately with A at 10 and B at 0. |

**Classroom comparison.** Have one group play dictator first and ultimatum second. Reverse the order for another group. Record A’s offer, any rejection and both final payoffs separately. Keep rejected offers when comparing proposals. A single play cannot establish a personal trait. Simulated choices do not establish real population behavior.

Only the designated roles choose from the current options. The table sees choices and payoffs after each round closes. Skipping an absent player voids that round. A missing initial offer or transfer ends the game. Hosts can pause or end early. Rules, rounds and payoffs are fixed. The Markdown export includes choices, round and cumulative payoffs, and discussion questions.

The mechanisms draw on the [Stanford Encyclopedia of Philosophy discussion of the prisoner’s dilemma and stag hunt](https://plato.stanford.edu/entries/prisoner-dilemma/index.html) and [Stanford lecture slides, pp. 12–13](https://web.stanford.edu/~jacksonm/AIGamesDecipher.pdf#page=12). The points, round counts and choice increments are classroom settings for this workbench.

### Editable teaching cases

Choose a fictional teaching case below to save your own editable copy. Copying a case requires no model call. During play, the model acts for residents, resolves each round and leads the debrief. Even an all-human session uses the model for resolution and debriefing in these cases.

| Case | Roles and rounds | Decisions |
|---|---|---|
| Adding an elevator to an older building (`lift`) | Ground-floor representative, upper-floor representative and property manager, up to 4 negotiation rounds | Who pays for installation, soundproofing and annual maintenance? |
| Extended library hours (`library`) | Library director, duty librarian and reader representative, 3 scenario rounds | Plan four weeks of evening service with ¥12,000, allocate seats and revise the schedule when fewer staff are available. |

### 13.1 Workflow for scenarios and custom designs

1. **Prepare a design.** Select a case or describe who is present, what they want and what they must decide. For a custom design, choose 2–8 rounds and 2–8 roles or leave them on **Auto**, then click **Generate game**. If the model returns an unusable design, the system retries once. Saved edits apply only to future sessions.
2. **Assign seats.** Give each role to a human or a resident agent. You can pick residents or match them by background. Each resident can fill only one seat per session. Check the estimated model calls, click **Preview seats**, review the seats and matching reasons, then click **Start session**. **The v2 interface requires a preview even for all-human sessions.** Preview again after changing seats, city, seed or assumptions.
3. **Act simultaneously.** The host shares each seat link privately with its player. Choose an option or write an action and select a recipient if relevant. Checked facts become public to everyone after resolution. Selecting a recipient still leaves the message public. Once residents have acted, the host can skip absent humans, who are recorded as taking no action.
4. **Check decisions.** In the elevator case, choose **Propose**, select the issue, and enter the terms and your statement. The interface assigns a proposal ID. In a later round, choose **Accept version** or **Reject version** and check the proposal and version. Saying “I agree” alone leaves the proposal unsigned. In the library case, choose among each round’s options. The facilitator model interprets the outcome using the case rules.
5. **Debrief.** Review the decisions, reasons some did not take effect, and indicator changes by round. In the elevator case, registered rules count distinct proposers, while the model estimates how many issues a proposal covers. The debrief model scores each criterion from 1 to 5 using public actions. A missing score appears as “—” and leaves that role’s total blank. Compare the rationale with the recorded actions and treat scores as teaching aids.

### 13.2 Who Can See What

| View | How to open | Visible information |
|---|---|---|
| Host | **Sessions** in the sidebar or `?tab=game&session=<id>` | Every role’s private information, residents’ private model-generated decision records, submitted actions in the current round and human seat links |
| Player | Seat link `?tab=game&session=<id>&seat=<token>` | Public information, their own private brief and actions. Other players’ actions appear after resolution. |

Anyone holding a valid seat link can act for that role. Keep links private and use single-user mode in a trusted setting. The host’s Markdown export includes private role details, initial settings, round decisions, rules and interventions. It omits seat tokens. Remove private material before sharing.

### 13.3 HTTP API

In a classic game, `classic_id` identifies the game. Only roles in `current_round.active_roles` may submit `{seat, round_index, choice}`. The choice must exactly match a current option. Each `rounds[].classic_result` records validity, role payoffs and the calculation.

When submitting actions or host controls, send back the session’s current `round_index`, starting at 0. If the round has changed, the server rejects the stale request. Read the session again and confirm the intended action.

| Method | Path | Description |
|---|---|---|
| GET | `/api/research/games` | List designs and sessions |
| POST | `/api/research/games/design` | Use a template ID from the table above, e.g. `{"template_id":"trust"}`, or use `lift`, `library` or `{description, rounds?, roles?, provider?}`. Returns 202 with `job_id` or 400 for an unknown template |
| GET | `/api/research/games/jobs/<job_id>` | Read `result.game_id` when the job finishes |
| GET | `/api/research/games/<game_id>` | Read the design |
| POST | `/api/research/games/<game_id>/update` | Send `{spec}` to validate and save edits to non-classic designs |
| POST | `/api/research/games/<game_id>/delete` | Delete the design and keep its existing sessions |
| POST | `/api/research/games/<game_id>/preview` | For v2, send `{seats, city?, seed?, casting_mode?, assumptions?}` to get `matches` and `preview_hash` |
| POST | `/api/research/games/sessions` | Reuse the preview settings with `game_id` and `preview_hash`. Optionally include `provider` and `step_mode`. Each seat has a `role_id`, a `kind` (`agent` or `human`) and optionally `agent_id` or `player_name` |
| GET | `/api/research/games/sessions/<id>[?seat=<token>]` | A valid token opens the seat view. Omitting it requires host access |
| POST | `/api/research/games/sessions/<id>/act` | Send `{seat, round_index, action?, choice?, decision?}` with an action or choice. A decision can include `intent`, `target_role_id` and `disclose_fact_ids`. Send `proposal_id`, `issue` and `terms` to propose, or `proposal_id` and `proposal_version` to accept or reject |
| POST | `/api/research/games/sessions/<id>/resolve` | Send `{round_index}` to skip pending human players |
| POST | `/api/research/games/sessions/<id>/pause` | Send `{round_index}` to request a pause between rounds |
| POST | `/api/research/games/sessions/<id>/intervene` | Send `{round_index, id, text, visibility?, indicator_changes?}`. Use `public` for everyone or `role:<role_id>` for one role. Reuse the original `id` when retrying the same event |
| POST | `/api/research/games/sessions/<id>/resume` | Send `{round_index, extra_rounds?}` after a pause. If the host view reports `retry_stage` after a failed model call, send `{round_index, retry_stage}` to retry that stage |
| POST | `/api/research/games/sessions/<id>/finish` | While paused, send `{round_index}` to end observation and debrief |
| GET | `/api/research/games/sessions/<id>/export` | Returns `{filename, markdown}` |
| POST | `/api/research/games/sessions/<id>/delete` | Delete the session |

### 13.4 Persistence and Boundaries

- By default, designs are stored in `output/research/serious_games/<id>.json` and sessions under `sessions/<id>.json` in the same directory. Personal worlds use their own corresponding directory. Play leaves city data unchanged.
- Reopening a session after a server restart can resume pending resident actions, resolution or debriefing. If a model call fails during a v2 session, the host can retry that stage once the model service recovers. Retrying makes another model call and preserves submitted actions and completed rounds.
- See `gaworld/research/serious_game.py` for design and rules, `gaworld/research/game_templates.py` for cases, `gaworld/research/game_classics.py` for fixed payoffs and `gaworld/apps/serious_game_api.py` for the background driver and routes.

## 14. Policy Simulation and Optimization

Open **Policy Simulation and Optimization** in the workbench (`/console#research?tab=policy`). Start with **Resident responses**, the default, to compare policy drafts. Choose **Economic policy** to check a tax or transfer against a budget, or **Relocation** to study moves after a rent increase. The last two experiments require no model calls.

### 14.1 Running and interpreting an experiment

#### Resident responses

1. Enter the original policy A and an optional alternative B, up to 4,000 characters each. You can start with examples on rent subsidies, bus fares or waste sorting. Try changing one provision at a time. For instance, A charges CNY 20 per household per month for waste collection. B charges the same fee and refunds half to households that sort their waste correctly.
2. Choose a city and request a sample of 3–30 simulated residents aged 16 or older. If fewer are available, the run uses those available. An optional sampling seed (0–2147483647) reproduces the draw with the same roster and sampling settings. Model answers can still vary. Every version goes to the same residents.
3. Optionally give the model up to 600 characters of guidance, such as “Keep the refund and simplify the application.” Check the revision yourself to see whether it meets these goals.
4. Open **Scoring rules**. Defaults are 35% for support, 30% for wellbeing, 15% for household finances and 20% for compliance. The workbench divides each weight by their sum. Use nonnegative values with at least one positive weight. You can also cap the share reporting worse wellbeing (0–100%). Leave it blank for no cap.
5. Choose a model and start the simulation. The model uses the results, group breakdowns and resident comments to suggest changes and draft revision R. By default, the same residents evaluate R. If you skip this step, you can still read and reuse R, but it receives no score in this run. If the model fails to produce R, completed resident responses are still available.

Budget up to **residents × planned versions + 1** model calls. Twelve residents evaluating A, B and R require at most 37 calls, including one for analysis and revision. Provider retries are outside this count. Refreshing a page with `policy_job` in the URL resumes tracking the same task without resubmitting it. A server restart interrupts unfinished jobs. Completed runs remain in the history.

Start with the **number of residents with valid answers to every version**. Only these residents enter the comparison. The separate statistics for each version include all valid responses to that version. If 10 of 12 residents complete all three versions, the comparison uses those 10. An improvement means the same resident gave wellbeing a higher score than under A. A rise from −3 to −1 still counts toward the cap because the new score is below zero.

The workbench converts mean support (−2 to 2), wellbeing after six months and household finances (both −5 to 5), and compliance (0 to 100) to a 0–100 scale before applying the weights. Code selects the highest score among versions within the cap. Ties favor A, then B, then R. There is no recommendation if only one version was simulated, fewer than three residents gave valid ratings for every version, or all versions exceeded the cap.

Review the breakdowns by age, gender and household registration alongside individual responses to identify remaining concerns. In a saved run, choose **Reuse settings** to restore the inputs or **Try the revision** to use R as the original policy for another round. You can also download Markdown. Opening an older record recalculates the comparison on the common sample in memory. The recommendation may change while the original file stays intact.

#### Economic policy

Choose a resident roster, one tax or transfer parameter, a candidate value and a 30-day limit on additional net spending for the sample. Add up to seven comma-separated alternatives. Enter distinct values with at most two decimal places.

Suppose unemployment benefits start at zero and the sample includes six unemployed residents. Enter `10` as the candidate daily benefit and `20,30` as alternatives, then select **Run paired experiment**. These cost an additional CNY 1,800, 3,600 and 5,400 respectively over 30 days. With a CNY 3,600 limit, the workbench selects CNY 20 per day.

Among the values entered, the workbench selects the largest increase in total disposable income within budget. Ties favor fewer residents losing income, then lower net fiscal spending, then input order. If no affordable option raises total disposable income, the current value stands.

All options use the same roster and workbench configuration. Only the selected parameter changes. Earnings, employment and eligibility stay fixed, with full take-up. Net fiscal spending equals transfers less personal income tax. Check the included and excluded counts, then select each candidate value to compare mean income changes by employment status. These results describe direct effects on this simulated sample.

#### Relocation

Set Central Block’s monthly rent increase, the monthly subsidy per household, initial West Block vacancies and the seed for household order. Both scenarios use the same eight synthetic households on the example map. Rent rises only in Central Block in both scenarios. In the subsidy scenario, households earning up to CNY 9,000 per month qualify while living in Central Block. Payments cannot exceed contract rent.

Households can renew or move to a vacant unit in the other neighborhood if their savings cover the CNY 650 moving cost. Vacated homes become available to later households. Choices reflect first-month rent after subsidy, moving costs and travel time for work (22 round trips per month) and family care (20 round trips). Time counts as CNY 0.6 per person-minute only for this decision. Ties favor renewal. Check moving rates, income after rent, first-month income after moving expenses, one-way commute per worker and total subsidies. Expand the table to compare homes and costs for each family.

### 14.2 HTTP API

| Method | Path | Description |
|---|---|---|
| GET | `/api/research/policy` | List resident reaction runs |
| POST | `/api/research/policy/run` | `{policy, candidate?, city?, city_name?, sample_size?, seed?, verify?, provider?, goal?, weights?, max_hurt_rate?}` → `{job_id}` (202) |
| GET | `/api/research/policy/jobs/<job_id>` | Job progress and `result.run_id` on completion |
| GET | `/api/research/policy/<run_id>` | Full record including per-version `metrics`, common-sample `comparison` and recommended version `best` |
| GET | `/api/research/policy/<run_id>/export` | `{filename, markdown}` |
| POST | `/api/research/policy/<run_id>/delete` | Delete record |
| POST | `/api/research/policy/economic-test` | `{city?, lever, value, alternatives?, budget}` returns totals, results by candidate and budget checks |
| POST | `/api/research/policy/housing-renewal` | `{rent_increase?, subsidy?, vacancies?, seed?}` returns summaries and household outcomes for both scenarios |

The `weights` object requires `support`, `wellbeing`, `finance` and `compliance`. Send `max_hurt_rate` as a fraction from 0 to 1, so 20% in the form becomes `0.2` in the API. Send `null` for no cap. The `alternatives` array contains additional numeric candidate values. The returned `options` include the primary value and all alternatives. A `null` value for `recommended_value` retains the current policy.

### 14.3 Storage and limits

Completed resident reaction runs are saved to `output/research/policy/<id>.json`. All three experiments leave city data untouched. The model generates responses from profiles without simulating full daily schedules. Small samples can suggest revisions. They cannot establish public opinion or actual policy effects.

---

## 15. Social Survey/Experimental Fit

Social Survey/Experimental Fit tab at the top of the research workbench: Upload a paper reporting a real-person social survey or experiment and its results, and have a group of residents repeat the same design. Code then compares how closely the residents’ results match the human results. This can be used both to test “whether this group of agents can serve as respondents for this type of research” and to calibrate the model and population before formal research.

### 15.1 Workflow

1. **Upload paper**: Paste the body text or read it from .txt / .md / .pdf (PDF requires `pypdf`). The methods and results sections are the most important; past 80,000 characters the read is cut on a page boundary, and the pages that were left out are named in the extraction notes, so the model never claims “the paper does not report this” about a page nobody read.
2. **Extract research design** (one model call): Produce an editable specification—
   - Who the human respondents are, total sample size, age range (residents are filtered according to this range; if unspecified, only those under 16 are excluded);
   - The instructions shown to everyone, along with the **experimental conditions**: a survey has only one condition; an experiment has one between-group condition per group, with the first being the control group, and each condition includes the materials seen by respondents;
   - **Questions**: scales (integers from `min`–`max`, with endpoint meanings), single-choice questions (options shared by all conditions), and numerical questions (optionally with ranges and units), with at most 12 questions and 6 conditions;
   - **Human results**: the mean / SD / n for each question and condition, or the proportion for each option (score), with the source noted for every number. Values not reported in the paper are left blank and are not estimated.
   - **Extraction notes** (`notes`): what the model read, which pages it did not read, and where the human data lives. The spec card shows them; read them before checking the numbers.
3. **Verify**: Edit the wording and numbers item by item (option proportions are shown as %); use “Advanced: directly edit JSON” to add or remove questions or conditions. The same validation rules are applied, and any discarded or corrected content is listed. A whole spec can also be loaded from a `.json` file (“Load a spec from a file”) — one you wrote, one a colleague sent, or one assembled from a paper and public data — and it goes through the same validation.
4. **Redo with agents**: Select a city, **agent count** (5–500, not exceeding the number of age-eligible residents in the city; if there are not enough, use all of them and display a warning), a random seed, and an allocation method:
   - **Between-group** (default, same as the paper): Residents are randomly and evenly assigned to conditions based on the seed, with each person answering one condition;
   - **Paired**: Each person answers every condition separately (each condition is an independent call, with no effect from earlier answers), and effects are tested with the same group of people in paired comparisons, requiring fewer samples. Each resident makes one model call per condition, answering according to their own profile and outputting fixed JSON; responses outside the scale or that cannot be read are recorded as invalid and are not clipped to the boundaries.

**What the seed controls**: The same seed fixes which residents are sampled, how they are grouped, and the probe order, and derives a question seed for each cell. It does not fix which sampled response segment the model uses—responses are redrawn question by question under `temperature = 0.9`, and hosted endpoints do not guarantee that the same sampling can be reproduced exactly (`seed` in the OpenAI family only promises “best effort,” while the Anthropic protocol has no such parameter). Therefore, the fit score may still vary slightly when the same seed is run repeatedly. Each run records `seed_scope`: whether the interface accepted `seed` this time, which items the seed covers, and explicitly excludes “responses.” When comparing across seeds, the unit of replication is the seed. Differences within the same seed are model noise and must not be treated as differences between residents.
5. **Code comparison** (without using a model):
   - **Item-by-item comparison**: Mean / SD / 95% interval for residents under each question and condition (proportions of each option for single-choice questions), and the difference from human results; errors are normalized to 0–1 according to the question’s scale (for single-choice questions, use the total variation distance (TVD) of the two distributions; for numerical questions with no range, use 4× the human SD, and if that is unavailable, use relative error); whether the human mean falls within the residents’ 95% interval;
   - **Treatment effects** (experiments): For each treatment relative to the control group, effect = treatment − control (normalized by scale; for single-choice questions, use the change in the proportion of the option with the largest change among humans), the p-value of the resident effect (between-group Welch, paired t-test, normal approximation), and the human p-value when the literature reports SD and n; classify as “same direction and significant (does not imply equivalence of effects),” “same direction but not significant,” “not reproduced,” or “opposite direction and significant”; human effects smaller than 1% of the scale are marked as “no difference in the literature” and excluded from the classification;
   - **Summary**: Level accuracy = 1 − mean error; dispersion accuracy = 1 − mean dispersion error (use the smaller of resident SD ÷ human SD, error = 1 − ratio; cells with fewer than 5 residents are not assessed, and single-choice questions are not assessed separately); proportion of human values falling within the 95% interval; cell-level correlation r and effect correlation r (each requires ≥ 3 points); fit score = 100 × (35% level accuracy + 30% dispersion accuracy + 35% rate of consistent effect direction), with uncomputable components excluded and their weights reassigned (same as the old formula when the literature does not report SD); for pure studies without treatment effects, only the first two components are included.
   - **How much does this score cover**: The score applies only to cells for which the literature reports human results. The results page and Markdown report state the scoring measurement basis (`score_scope`, such as “1/2 of cells”), the number of covered questions and conditions, and list every missing question, missing condition, and instance of the literature not reporting results by group; when the literature reports only some results, explicitly note that “the fit score covers only this subset and does not represent the entire study.” The extraction specification step also provides this warning first.
   - **Material leakage**: The question text, materials, and instructions read by residents are transcribed from the paper; if the transcription also includes human results (such as “the mean in the original study was 15 points” or “72% of people chose A”), the residents effectively have the answers. The code compares every number from the human results (mean / SD / proportion of each option) against this text and classifies it as leakage if a number occurs near result-related terms (mean, average, standard deviation, score, significant, proportion, share): the cell is displayed as usual but excluded from scoring, and each instance is named on the results page, in the Markdown report, and in the model interpretation. Numbers alone do not count as leakage (for example, the 15 in “the past 15 days…” is not a result). The extraction prompt also prohibits including human results in questions or materials.
6. The results page allows you to download the Markdown report or the complete data package (ZIP), or choose “Run again with this design” to compare another city, scale, model, or allocation method.

**When the paper reports no per-question human results (many papers do not)**

Fidelity can only compare what the paper reported: the humans' mean / SD / option shares for each question in each condition. Some papers simply do not provide that — they report **how a model lines up with the humans** (a correlation, an MSE, an R², a consistency ratio) instead, or the humans' answers live in an appendix or a public dataset rather than in the text. The extraction never invents one (that would hand the residents the answer); the spec card says plainly that the paper has no comparable human results and offers three ways out:

- Append the human numbers from the appendix or the public dataset to the text above and extract again (one mean / SD / option share per question, with its source);
- Fill the human results straight into the spec card's table (mean / SD / n / source) and run;
- If the paper reports no per-question human results at all, it does not fit this tab — fidelity can only compare what the paper reported. Use another tab or another benchmark.

The evidence sits in the extraction notes: the extraction model writes what it read, what the paper actually reported, and where the human data is (appendix / table number / dataset). A run without human results is refused with the same wording — it never says only “no human experiment found”.

**Model parameters and model versions (visible before running and available for inspection afterward)**

- The literature-upload section includes a collapsible “Generation parameters: temperature and max tokens” block, with one set of values for each of three stages: reading the literature (default 0.1), resident responses (default 0.9), and interpreting bias (default 0.3); max tokens can likewise be changed (defaults 6000 / 2000 / 4000). Temperature and token budget are part of the experimental protocol, so any changes are recorded with the run. Out-of-range values are blocked with a clear explanation (temperature 0–2, max tokens 32–32000), rather than silently changing the defaults.
- The “Models and parameters for this run” block on the results page states the provider and model name, backend type, endpoint fingerprint, configuration fingerprint, and the parameters actually used for each of the three stages. The model name is only an identifier; to verify whether two runs use the same model version, check the fingerprints.
- Each model call during the response and interpretation stages records one row: stage, provider, model, temperature, max tokens, seed, prompt fingerprint, elapsed time, success or failure, and number of returned characters; the prompt fingerprint has the same value as the fingerprint for each response in the log, allowing each call to be matched to “the response from a particular resident,” including failed calls. This log is included in the run record and the data package.
- The record separately identifies the three model versions: **which one read the literature** (`extraction_model`, extraction-stage temperature 0.1), **which one played the residents** (`model`, response-stage temperature 0.9), and which one interpreted bias—these are different tasks and may use different models.

**Export the complete data package (ZIP)**

`GET /api/research/replication/<run_id>/bundle` returns a ZIP containing the raw materials for this run, not merely the report:

| File | Contents |
|---|---|
| `manifest.json` | Metadata: model versions and fingerprints, generation parameters, scoring measurement basis and coverage, and the sha256 of each file |
| `summary.md` | Markdown report |
| `spec.json` | Questions, conditions, materials, and human results |
| `responses.csv` | One row per resident per condition: attributes, item-by-item responses, and whether parsing succeeded |
| `raw_answers.json` | Verbatim model outputs and probe responses |
| `personas.csv` | Resident attributes and the profile card provided to the model during responses |
| `model_calls.csv` | Sequential model calls |
| `checks.json` | Result checks underlying scores |
| `distributions.html` | Distribution comparison chart of humans and agents (open in a browser) |

Each file in `manifest.json` includes a sha256 checksum so you can verify whether it has been modified; the figures in `distributions.html` are computed by code from the raw responses (for numeric questions: a histogram + a vertical line at the human mean + a shaded band at human ±1 SD + a dashed line at the agent mean; for single-choice questions: side-by-side option proportions), using the same source as the scores in the report.

Model calls for one run = 1 (extraction) + number of residents (between groups) or number of residents × number of conditions (paired).

### 15.2 HTTP API

| Method | Path | Description |
|---|---|---|
| GET | `/api/research/replication` | List of fitting records, scale bounds, default values for adjustable generation parameters, and configured models |
| POST | `/api/research/replication/extract` | `{text, title?, provider?, generation?}` → `{job_id}` (202); `result.spec` upon completion |
| POST | `/api/research/replication/check` | `{spec}` → validated `{spec}` (including `warnings`) |
| POST | `/api/research/replication/run` | `{spec, city?, city_name?, sample_size?, seed?, design: between｜paired, provider?, generation?}` → `{job_id}`（202） |
| GET | `/api/research/replication/jobs/<job_id>` | Task progress |
| GET | `/api/research/replication/<run_id>` | Complete record: specification, residents, per-person responses, `generation`, `model`, `model_calls`, `comparison.{cells, effects, summary}` |
| GET | `/api/research/replication/<run_id>/export` | `{filename, markdown}` |
| GET | `/api/research/replication/<run_id>/bundle` | `{filename, bytes_base64}`: complete data package (ZIP) |
| POST | `/api/research/replication/<run_id>/delete` | Delete record |

### 15.3 Persistence and boundaries

- The extracted specification exists only on the page and is returned with `/run`; records are written to `output/research/replication/<id>.json` when the run ends and are not written back to any city.
- A specification is also material worth keeping: `data/experiments/replication_nhb_gps_china.json` is a worked example. The paper it comes from — Chen et al. (2026, *Nature Human Behaviour*, on how well LLM-simulated responses line up with human economic preferences — reports no per-question human results at all; the human reference here comes from the authors' public GPS data (the China subsample), with six questions standing for the six GPS preference modules and four groups standing for gender and age. “Load a spec from a file (.json)” reads it straight into the page, and it goes through the same validation. Write your own spec along the same lines: questions + the human mean / SD / n for each + the source + the extraction notes.
- The literature population differs from city residents (country, age, education, occupation); part of the gap comes from the population itself and is not entirely a model issue; filtering by age provides only the roughest alignment.
- No schedule simulation was run for the residents; responses are based only on the profiles and the questions themselves; experiments in the literature that rely on real incentives, multi-round interactions, or long-term tracking can only have their questionnaire components reproduced here.
- During extraction, small models easily merge options from different conditions into a single question (e.g., merging A/B from the gain frame and C/D from the loss frame into four options); when checking, revise the options to use condition-neutral wording and place the original wording back into the materials for each condition.
- Implementation: `gaworld/research/replication.py` (specification validation, extraction, prompts, sample allocation, comparison, export, no HTTP) + `gaworld/apps/replication_api.py` (background tasks and routes, forwarded through `research_api`).

---

## 16. Parallel Worlds · Counterfactual Inference

The Parallel Worlds · Counterfactual Inference Tab at the top of the research workbench (replacing the standalone “Parallel Worlds” tab in the former console; old links `/console#worlds` redirect here): manually design 2–8 parallel worlds (the same residents and seed, with only the event or configuration changed); after the run, in addition to the divergence chart, trajectory comparison, and deviation curve, it provides:

- **Counterfactual inference**: average treatment effect for each world × metric (the difference between two worlds for the same resident), resident-bootstrap 95% intervals, sign-flip randomization test p, BH-FDR q, paired effect size, pre-event difference and DiD, and a determination based on fixed rules; the control world can be switched (high-intensity vs. low-intensity) without rerunning.
- **Placebo noise floor**: designate a world as the “placebo”; it then serves as the noise reference for effect determination and divergence thresholds.
- **Mechanism clues** (which metric moves first), **heterogeneity** (conditional effects and permutation tests by gender / age group / household registration / pre-event level), **dose-response** (assign a dose to each world), and **cross-seed replication** (merge by seed when the “number of repeat seeds” is ≥ 3).
- **Parameter sweep**: select a numerical configuration item and enter several values to automatically generate a “baseline (keep the current value) + one world per value”; the dose is the value, and the dose-response can be viewed directly after the run; see [Parallel Worlds Tutorial §4](PARALLEL_WORLDS_TUTORIAL.en.md#parameter-sweep-one-configuration-item-several-sets-of-values).
- **Model interpretation**: In one model call, turn the tables above into conclusions, limitations, and next-step experiments; every finding must point to a row in the estimates table and include that row’s verdict. Findings that cannot point to a row are marked “do not count,” and those pointing to non-robust effects will be flagged. `interpretation.json` is cached in the experiment directory according to the control world.

Relationship to “convert to research”: Research is the pre-registered path—the protocol’s hypotheses are written first, and after the run, code adjudicates them one by one; this tab is the exploration and diagnostics path—design your own world, see where the effects land, measure noise, and test doses. It is suitable for establishing effect sizes and noise levels before writing the pre-registration. Experiments produced by research will also appear in this tab’s history list and are merged by seed.

For methods, decision rules, and interfaces, see [Parallel Worlds Tutorial §13](PARALLEL_WORLDS_TUTORIAL.en.md#13-counterfactual-inference-effects-intervals-heterogeneity-and-replication).
## Run logs, model failures, and independent quick trial runs (2026-10-13)

Research cards now provide “run logs.” Select the seed, world, and run/reset/survey logs to view incremental output; “stage records” capture compilation, execution, scoring, and interpretation messages. Auto-scrolling can be disabled, and logs remain accessible after a run finishes. Logs are read in complete lines, up to 64 KiB at a time, page caches have length limits, and credentials are redacted.

“Check model configuration and local connection” checks only the route, whether the key exists, and Ollama’s list of installed models; it does not call the generative model. “Test generation (one model call)” is initiated by the user and performs one generation test with a timeout. Being able to read the model list does not mean generation will necessarily succeed.

Research runs fix the actual model, population input, and sample IDs. CSV files, profiles, and maps are generated as independent snapshots in the trial directory, and model configuration is fixed at startup; populations, models, or run engines cannot be replaced in conditional configurations. Research directories store measured logical requests, provider call chains, actual HTTP submissions/failures, fallbacks, and cooldown waits. Active time and calendar time are displayed separately; queueing and cooldown values are cumulative across processes and cannot be directly subtracted from the total duration of parallel experiments.

For 429 responses, the provider’s `Retry-After` takes precedence, and multiple worlds share cooldown state. Submission and unstarted worlds are stopped after exceeding the wait budget, consecutive-failure budget, or repeatedly encountering Token Plan 2062. The code will not increase provider quotas or change the user’s paid channel. Explicitly selected simulation models are not switched silently; questionnaires use the same model.

The meaning of old `fast=true` is “streamlined cognition (intraday cycle).” It still includes calls for actions, event effects, schedule changes, etc., and is no longer priced as one call per day. New `execution_mode` is `tick`, `lean_tick`, `daily_brief`; only `daily_brief` enables daily briefings. Estimates are divided into agent simulation, startup, daily environment, questionnaires, and interpretation, and exclude failed retries and additional plugin calls. The budget is rechecked when a rerun begins.

Create a quick version:

1. Open a study and click “Create quick trial version.” The system retains the original study, creates a separate exploratory protocol awaiting approval, and records `parent_study_id` and protocol differences. Conditions, events, and days are retained by default; the first seed is selected, and the original study’s actual sample is verified.
2. If the original study’s sample is mixed or the current city has changed, the default clone will be rejected. If you genuinely want to use the current city, explicitly click “Create an independent exploratory version using the current city (sample will change).” It does not guarantee comparability with paired results from the old run, and population changes are recorded in the protocol differences.
3. Verify the actual residents, source files, days, model, and budget. Incompatible metrics prevent approval; in the current exploratory sub-study, you can explicitly click “Exclude incompatible metrics and related hypotheses.” Deleted content is listed in the protocol differences. The original study is not modified. After deletion, the run remains blocked if no evaluable hypotheses remain or incompatible mechanisms are still present.
4. After review, click “Approve and run.” Creating a version does not itself start the simulation or call the model.

The daily briefing omits the intraday cycle but approximately advances states and relationships. It cannot substitute for network propagation, fine-grained dialogue, or unsupported metrics. Quick reports are always marked as approximate exploration; even with a placebo, they do not produce formal supported/contradicted verdicts. Verdicts are not pooled across seeds with different modes or actual models; partial states from failed worlds also cannot contribute hypothesis effects.

When a daily research briefing has invalid JSON or field formatting, the system makes one additional attempt at structured repair. Only if both attempts are invalid is one briefing-failure budget unit accumulated and the world ended; provider connection or rate-limit errors follow the independent provider handling and are not treated as formatting repairs. The page distinguishes valid briefings, formatting errors, successful repairs, and final unavailability, and records diagnostics such as failure category, date, and response length. Repairs and provider retries may both increase call volume; the system will not continue research with placeholder data. When the failure budget is exhausted, prior partial logs are retained, but partial worlds cannot be used for successful verdicts.

New interface:

| Method | Path | Content |
| --- | --- | --- |
| GET | `/api/research/studies/<id>/logs` | `seed?`, `world?`, `kind=events/run/reset/survey`, `offset`, `file_id`; returns incremental text, byte cursor, file-reset marker, and optional source |
| POST | `/api/research/studies/<id>/check-provider` | `{provider?, probe?: false}`; generated only once by `probe=true` |
| POST | `/api/research/studies/<id>/quick` | `{use_current_sample?: false}`; generate an independent exploratory version pending review |
| POST | `/api/research/studies/<id>/update` | Existing adjustment fields, plus `execution_mode`; exploratory substudies can explicitly `exclude_incompatible=true` |

## 17. Editing, Historical Workbench, and Parallel Studies

The implementation plan can be edited by clicking “Edit Implementation Plan,” allowing changes to the title, summary, problem, hypotheses, design, and steps. Saving preserves the old version and regenerates the Markdown. The experimental design and steps are edited as JSON; formatting errors preserve the entered content and display an error.

Pending studies can be edited by clicking “Edit Run Plan,” allowing changes to conditions and events, hypotheses, metrics, and questionnaires. The number of days, population, seed, model, run mode, and world concurrency are modified in the run parameters section. Saving revokes approval and triggers a recheck; adding a scoring questionnaire automatically enables the questionnaire engine for composite studies. Metric sources and evidence levels are checked against the registry and cannot be upgraded through editing. Studies that have run or are running use “Copy and Revise” to create a new draft while preserving the original results.

Quick versions automatically exclude only incompatible metrics that are unused by any hypothesis and record a list; when a hypothesis depends on an incompatible metric, the design must still be modified or the intraday mode used. Legacy pending-approval quick versions can be rechecked by clicking “Recheck.” The page clearly distinguishes “Pending Approval·Runnable” from “Needs Correction” and displays the blocking reason near the button.

Historical implementation plans and studies are retained separately for the long term, and both lists provide a delete action. A study can open its source implementation plan; new studies also retain a snapshot of the source taken at compilation time, which remains viewable even if the source is later modified or deleted. Running studies must be stopped before deletion. Deleting a study does not delete its source plan or the artifacts from its isolated worlds.

Once the account system is enabled, plans, studies, tasks, exports, logs, and study replays are isolated by creator and current world. Regular users can create, run, and manage their own studies; legacy data without an owner is visible only to administrators. Deployments without an initialized account database continue to use single-user mode, and the header indicates the current workbench mode. See `docs/SERVER_DEPLOYMENT.md` for account initialization; administrators must set their own login credentials.

Multiple studies can run simultaneously, each with independent progress, log, pause, resume, and stop states. By default, the server allows 4 studies to run simultaneously, and regular users may run at most 2 at a time; a clear waiting message appears when the limit is reached. The following can be configured:

```json
{"research_workbench": {"max_concurrent_studies": 4, "max_studies_per_user": 2}}
```

The world concurrency per study ranges from 1–4, and world subprocesses still share the server capacity limits imposed by the account deployment. The study list in the side panel refreshes automatically, and pausing one study does not pause another.

New endpoints:

| Method | Path | Content |
| --- | --- | --- |
| POST | `/api/research/plans/<id>/update` | `{"plan": {...可编辑字段...}}`, preserving the original identity, owner, and old version |
| POST | `/api/research/studies/<id>/update` | Accepts `{"protocol": {...}}` to edit the complete run plan; reapproval is required after saving |
| POST | `/api/research/studies/<id>/revise` | Copies to a new draft pending review, preserving the source plan snapshot and parent study reference |


## 18. Bias and Applicability Checks

Study hypotheses, per-item, effect, and subgroup results from social surveys, and batch model comparisons now include an expandable “Bias and Applicability” card. Each card is bound to a specific result and lists option order, question wording, identity and context, interactions and memory, models and scoring, human references, missing data and failures, and mechanisms and parameters. Without control evidence, “Not Tested” is clearly displayed; historical records are not automatically rerun and do not receive an “Unbiased” label.

When checking the study design under “Social Survey/Experiment Fit,” you can select:

1. Confirm whether the human participants in the literature belong to independent groups, are the same people responding repeatedly, or were assigned by an unknown method.
2. Check “Recheck the Option Order of Single-Answer Questions” to ask again in reverse order and restore answers according to the original option labels.
3. Enter an equivalent wording and check “Wording Recheck”; the researcher confirms whether the rewrite preserves the original meaning.
4. For numerical questions, enter a meaningful tolerance before running, using the same unit as the question. Leaving it blank still allows differences to be observed, but no equivalence determination is made.

Each applicable recheck adds one set of response calls; the interface displays the budget first. Rechecks are not included in the main experiment’s sample statistics and are not written to resident memory. Model calls use a fixed provider and model configuration, with automatic fallback disabled; configuration changes during a run preserve the failure and cannot secretly substitute another model to complete it. Whether the server has replaced model weights under the same name still cannot be guaranteed by the local configuration.

Numerical checks use 95% Welch-t intervals corrected for multiple comparisons to compare the mean or effect difference between agents and humans, in the original question units, while incorporating sampling uncertainty from both sides. Only when the entire interval lies strictly within the preset tolerance is it labeled “Stable Within Preset Tolerance.” An interval that excludes zero may be labeled “Directional Difference Detected”; all other cases have insufficient evidence. Non-significance, the same direction, high fit, and a human mean falling within the AI interval do not individually constitute evidence of equivalence.

The human pairing study did not report covariance, the groups may overlap while covariance is unknown, sample or variance information was missing, or duplicate records were present; therefore, no equivalence conclusion is drawn on that basis. Missing responses cannot be masked by successful responses, and zero observed variance does not automatically establish a reliable interval. Nominal single-choice questions report only the proportion of changed answers and the change in the share of each option; no statistical equivalence judgment is made. Option switching may also result from model randomness, so a single switch cannot establish that the order caused the change.

After a card is expanded, it shows the difference, adjusted interval, paired sample size, missingness, and calculation records. “Download Markdown” includes the cards and run inspection settings; “Download full inspection record” saves a JSON file containing model information, settings and prompt checksums, raw responses (up to 12,000 characters each), re-verification results, and failures. Records are retained even if all responses fail, and an optional interpretation failure does not discard completed experimental data.

The current cards cover the three types of research results described above. The mechanistic sources of the research hypotheses and differences between batch models are primarily descriptive evidence; the identity-cue A/B control is presented in the next section; the optional peer-feedback and short-term-memory controls are covered later. Long-term memory and system-parameter interventions have not yet been run automatically and continue to display as “Not Tested.” This implementation was verified through program tests and simulated-data pages; no conclusions about real model research are drawn on that basis.


### Identity-cue A/B control (2026-11-04)

Enable “Check identity cues in materials” under “Result inspection settings.” Write common material and place `{{identity}}` in the only location that needs to be replaced, then enter the identity cues for A and B. The page immediately displays the two supplementary materials; the question, original condition materials, resident profiles, and model configuration all remain fixed. What changes is the cue in the person or situation being evaluated, not the resident’s own age, gender, or life history.

For example, if the question asks for an evaluation of someone’s application, the common material may read, “A piece of identifying information in the application materials is: `{{identity}}`.” The researcher determines which cue to compare, confirms that both versions remain suitable for answering the same question, and checks whether the original materials already contain contradictory identities. The software only guarantees that the designated location in the template is replaced; it cannot automatically determine whether the difference is reasonable, irrelevant, or unfair.

Each resident separately answers A and B under their originally assigned condition, adding two calls. The order of A and B is assigned by seed within each condition and balanced as much as possible; the original main-experiment response is still completed first. All prompts are independent, share no session, and are not written to resident memory. Identity-reverification responses are not included in the main-experiment statistics. For 10 residents and one condition, there are 10 original responses + 20 identity-control responses; adding model interpretation brings the expected total to 31 calls. The request budget is the number of application-layer calls, while the provider’s internal network retries may still increase the actual number of requests.

Numerical results report B − A, with positive values indicating a higher score for version B. Each numerical question has a separate “Identity-control tolerance”; tolerances from human fitting or wording checks are not automatically reused. Leaving it blank allows directional differences to be detected but does not establish equivalence. Inspection uses complete resident pairs and intervals adjusted for multiple comparisons; an interval lying entirely within the preset range indicates stability for this set of cues within that range. Single-choice questions display only the proportion of switched options and the change in each option’s share; a single option switch may also result from randomness.

The cards retain each A/B cue, the common material, the difference, the interval, the complete paired sample size, and the missing and error counts on both sides. Missing pairs cannot support equivalence across the full sample; duplicate records do not support inference; and evidence remains insufficient when all pairs are invalid or the observed variance is zero. A failed main-experiment response does not discard that resident’s complete A/B control responses. Researcher-defined groups can display identity-control cards even without a human group reference, and the existing human-fit scores and comparison baselines for reported groups remain unchanged.

“Download full inspection record” includes the raw responses from both sides, prompt checksums, the actual prompt order, pre-run settings, and the budget. The current identity inspection operates question by question and condition by condition, including at the group level, and does not automatically infer treatment effects, group differences, or identity effects in group interactions; these results continue to display as Not Tested. A detected difference only indicates sensitivity to this set of identity cues under the recorded conditions; it does not automatically prove unfairness, real-world discrimination, or human behavior.

### Peer-feedback and short-term-memory control (2026-11-04)

Enable “Check peer feedback and short-term memory” in the result inspection settings. It is disabled by default; when enabled, select 1–3 rounds and a maximum group size of 2–8. Within each experimental condition, residents are divided by seed into non-overlapping small groups with sizes as balanced as possible, and each group contains at least two residents. If the sample is insufficient or the maximum of two cannot accommodate an odd number of residents, an error is reported before any model calls are made. Changes can be recorded for a single group, but no statistical inference can be drawn from them.

First retain the original main-experiment responses, then have the same residents respond again under four controls: no history (`fresh`), own previous-round responses only (`self`), peers’ previous-round responses only (`peers`), and both (`both`). Peer materials exclude the resident themself and show only structured responses; all four controls use the same question, condition materials, and resident profiles. The next round begins only after all responses for the current round are complete; each control reads only its own state from the previous round, and prompt order is rotated according to the seed. Responses from identity A/B and wording checks do not enter the interaction, and these short-term contexts are not written to residents’ long-term memory.

Each round adds 4 × the number of assigned resident-condition pairs application-layer calls. Example: for 20 residents, one condition, and two rounds, there are 20 main responses + 160 interaction responses; adding one model interpretation brings the total to 181 calls. This budget is added for every condition in a paired design; existing identity, order, and wording checks are added separately. The provider’s internal retries are not included in the application-layer budget.

Cards for each question and condition report three final-round differences, all in the question’s original units:

| Comparison | Calculation | Meaning |
| --- | --- | --- |
| Peer feedback | `both − self` | Changes introduced by peer feedback while retaining one’s own past responses |
| One’s own past responses | `both − peers` | Changes introduced by one’s own past responses while retaining peer feedback |
| Combined effect of the two | `both − self − peers + fresh` | Changes beyond an additive relationship when both types of information are present |

Statistics first take the mean within each small group, then assign equal weight to each complete group. The independent statistical unit is the group; neither the number of residents nor the number of rounds is treated as an independent replicate. The final-round interval is adjusted for all prespecified numerical questions × conditions × three comparisons; earlier rounds are used only to describe trajectories. Each numerical question has a separately specified “interaction-control tolerance”; leaving it blank means no equivalence determination is made. A check is marked stable only when all three intervals fall within the prespecified ranges; if any comparison detects a directional difference, it is marked sensitive; otherwise, the evidence is insufficient.

If any member has a missing response at baseline or in any of the four response streams in any round, the entire group is excluded from inference for that question. The card lists the numbers of complete and incomplete groups; when any group is missing, equivalence across all prespecified groups cannot be claimed, and any detected difference applies only to the complete groups. Fewer than two complete groups, zero observed between-group variance, and duplicate or inconsistent records do not support inference. For single-choice questions, the proportion change is recorded option by option, without averaging option indices; within-group pairwise disagreement in each round is also retained as a description.

Greater consistency does not imply greater correctness or less bias. What is tested here is structural response feedback and short-term context sensitivity; this does not establish long-term social conventions, long-term memory effects, or real-world population behavior. Demographic grouping, treatment effects, and interaction checks for group differences remain untested. The complete JSON preserves groupings, rounds, four response streams, visible history, call order, failures, prompt checksums, and settings; the Markdown contains check cards and the run protocol. Development acceptance for this feature uses simulated data and does not constitute a real-model experiment result.

### Repeated Responses and the Baseline for Random Variation (2026-11-05)

When “Repeat responses and check random variation” is enabled, add 2–5 independent responses for the original question and for each enabled option order, equivalent phrasing, and identity A/B version. The original primary response and the single revalidation are retained, while the order of the additional response versions is shuffled by seed and does not share history with one another. This switch does not repeat interaction rounds.

The calibration card uses only the additional responses: first calculate each resident’s mean for each version, then compare the between-resident differences in version means; identity comparisons are B − A, and all other comparisons are version − original question. Residents are the independent units, and repeated responses do not increase the number of independent residents. Numerical questions display the mean within-resident standard deviation for each version, the version difference, and the adjusted interval; single-choice questions display the repeated-response disagreement rate and the proportion difference for each option, without averaging option indices. Enter the “repeated-mean comparison tolerance” separately; the original single-response card does not thereby obtain a calibration conclusion.

If any required repeated response is missing, the resident is excluded from the corresponding comparison; when any response is missing, equivalence across the entire sample cannot be determined. Malformed or duplicate records prevent inference. Repeated variation is a sampling description under fixed inputs and model, so variability cannot simply be subtracted from “bias,” nor is a causal interpretation of differences guaranteed.

Budget: without interaction, each resident-condition pair requires `(1 + 已启用版本数) × (1 + 额外重复次数)` calls; the interaction budget is added separately. For example, 8 residents, two versions of the original question (original and reversed order), and 3 additional repetitions require 64 response calls in total. In the complete JSON, `responses[].sampling` stores the repetition number, actual order, version, response, errors, and prompt checksum.

The first real-model engineering acceptance was fixed at MiniMax-M3, 8 existing residents, and a budget of 64 application-layer calls. Fifty responses were returned and parsed successfully, 14 failed due to package rate limits, and only 4 residents had complete repeated comparisons; the result was insufficient evidence. A manually configured engineering reference was used, not a survey of human participants. The report is located at `output/research/sampling_acceptance/2026-11-05-minimax-m3/acceptance.md`.

Supplementary-run update (2026-11-05): an additional 14 calls were subsequently made separately, replacing only the previously failed items, and all 14 succeeded. The original 50 valid responses and all 14 failure histories were retained; after merging, the repeated comparisons for all 8 residents were complete. The numerical-question mean difference was −0.229, and the adjusted 95% interval [−0.551, 0.093] fell within the prespecified ±1-point range, so only this comparison was marked stable. Supplementary runs across time periods do not constitute independent reproducibility. See `output/research/sampling_acceptance/2026-11-05-minimax-m3/recovery-20261105-133420/acceptance.md` for details.

## 19. Waiting, Refresh Recovery, and Reading Summaries (2026-11-08)

When generating a proposal, interpreting a paper, or compiling a run protocol, the page displays the current stage and elapsed waiting time. After a brief network outage, the system automatically reconnects to the original task; refreshing also continues tracking without re-calling the model. Each submission has an independent identifier before it is sent, so even if the submission response is lost, the completed result for the same task can be recovered. Generated tasks are stored in `output/research/jobs/`, with permissions continuing to be isolated by user and world. After a service restart, interrupted generation tasks are clearly identified, while existing proposals and statistical results are retained.

The browser’s single-request wait limit is 20 seconds; the model wait budget is 300 seconds for generating/compiling documents and 90 seconds for supplementary result interpretation. When the limit is reached, waiting for the current task ends and a prompt for the next step appears. Requests already sent to the provider may continue processing, but late responses will not overwrite the plan or results; the number of background model I/O operations is capped. These budgets do not change the model configuration for regular simulations and do not automatically rerun experiments.

After the paper interpretation is complete, refreshing restores the interpretation and the original paper materials. If the current input differs from the materials used for the interpretation, “Design experiments based on this” is temporarily disabled; you can review the original materials and select “Use these materials,” or reinterpret the current materials.

The “First, understand this plan” section at the beginning of a plan explains the research question, current design, study population and duration, comparison conditions, outcome measures, and call-volume estimates. The summary changes when the experimental design is switched; any costs for which no separate estimate was provided for an alternative design are explicitly stated. The detailed experimental design appears before the feature mapping.

Open a scored study and find a hypothesis by its ID under **At a glance**. Each card shows the original prediction and the simulation verdict. **What was observed** identifies the groups and measure, how many runs produced both values, and how often the difference followed the prediction. Calibrated measures also show the size of the difference. Other measures carry a direction-only note.

**What remains uncertain** explains the interval for the average difference across random starts. For example, suppose the treatment group averaged 0.12 units lower, with a 95% confidence interval from −0.37 to +0.13. This interval includes zero and also allows a higher treatment average. If only one run produced both values, variation across random starts cannot be estimated. A paired interval, when available, describes how the same residents differed between conditions within a run.

Open **Scoring record** to check the original reasons. The downloadable Markdown contains the same evidence and uncertainty for each hypothesis. It becomes available as soon as scoring finishes, even while the optional model interpretation is pending.

When evidence is insufficient, open the suggested action on the hypothesis card. **Check this hypothesis’s data** shows both groups and their difference for each random start, marking missing values. **Increase repetitions** lets you choose the total number of runs in advance. The new study reruns all conditions for those starts. **Adjust this hypothesis’s design** opens its prediction, comparison groups, outcome and measurement window. For either revision, select **Create draft and review budget** to prepare a separate study linked to the original hypothesis. You can then review its cost and decide whether to approve it. The original study retains its verdict and report.

Open **Compare with source study** in a revision to review each hypothesis by ID. Drafts show changes to the prediction, groups, measure, measurement window and planned repeats. After scoring, **Compare evidence** shows usable runs, mean differences, intervals across runs, paired resident tests and quality flags for both versions. For example, if four repeats yield a wider interval than two, the comparison reports both the extra coverage and the lower precision. When the measure, residents or model change, each verdict is shown in its own context. Added and removed hypotheses are marked separately.

New revisions use a snapshot taken at creation. Older revisions identify the current saved source as the basis for comparison. An unavailable source leaves the revision’s own results accessible. The downloadable Markdown includes the same comparison.

## 20. Scoring basis, run budget, and failure recovery (2026-11-10)

For each candidate design, a new plan presents five-dimensional methodological recommendations: mechanism representation 25%, measurement mapping 25%, controls and identification 20%, preservation of original design constraints 20%, and validation and reproducibility arrangements 10%. Each dimension includes a 0–4 rating and its rationale, and the code calculates the total score; when information is insufficient for any required dimension, it is marked as pending confirmation. Legacy scores are labeled as legacy model overall ratings without a unified scale. The methodological recommendation score is not a success rate and cannot replace post-compilation budget and metric checks.

Paper interpretation now includes editable original-design materials and their sources, including the sample, groups, stimuli, scales, measurement times, and analysis methods. Items not stated in the source remain unspecified; citation verification only proves that a passage exists, not that the interpretation is correct. PDFs retain page boundaries, and blank-text pages display a notice. OCR is not performed in this round. The system retains the full submitted text and hash; the model uses only the first 80,000 characters, and exceeding this limit is marked as partial coverage; the original text is limited to 2,000,000 characters.

Run modes are divided into full-day, streamlined full-day, and daily briefing. The main rough estimates are respectively 198, 100, and 1 call/resident/day, plus startup, environment, questionnaire, and interpretation; retries and plugin overhead may increase these figures. Daily briefings do not update metrics such as `social_need` and cannot be treated as directly measured. The page displays code compatibility checks for each mode; candidate revisions that reduce the number of residents or seeds require renewed review and do not automatically remove core hypotheses.

The planning budget defaults to 50,000. A higher budget can be explicitly requested in the run parameters; deployments using `research_workbench.max_call_budget` default to a maximum of 1,000,000, while members are also subject to the teacher console’s “per-study budget cap for members” (default: 50,000). Deployments can use `research_workbench.call_budget` to change the default. Approval and startup use the same policy; changes to population files, personality/family inputs, protocol, model/fallback model, or policy require renewed approval. Legacy approvals that have not yet run also require a supplementary budget review.

The “hard limit on actual HTTP requests” is separate from the rough estimate, includes failed retries, and defaults to the current planning budget or a lower value. All study subprocesses atomically reserve requests through a shared ledger and stop submitting requests once the limit is reached; requests already sent may still return. The logs retain the statistics and reasons, and the presence of some artifacts does not constitute a complete experimental result. After the budget is revised, a new attempt is used, and previous artifacts are not overwritten.

The population workbench saves tasks and results and supports reconnection after brief interruptions, refresh recovery, and manual reconnection. If a POST response is lost, the original submission can be recovered instead of rerunning it by repeatedly clicking. Unfinished tasks interrupted by a service restart are shown as interrupted; restoring the connection does not imply checkpoint resume from an arbitrary simulation tick. The base population synthesis itself does not invoke a model, whereas model configuration, city-material research, and group model simulation require separate diagnostics according to their actual stages.

Model diagnostics distinguish authentication, missing model, connection/DNS, rate limiting, quota, timeout, format, subprocess exit, service restart, user stop, and hard budget exhaustion, and provide next steps. Known quota exhaustion is not retried blindly, while temporary failures continue with limited retries. A real generation probe is invoked only when “Test” is clicked, counts toward usage, and displays the test time; the presence of a configuration or an accessible port does not mean that successful generation has been verified.


### Serious game mechanics (2026-12-13)

New designs use v2. Existing sessions keep their original rules. The negotiation and intervention settings below apply to editable scenarios.

**Eligibility.** In the advanced configuration, register conditions such as `{"field":"job","op":"contains","value":"工程师"}`. Supported operators are `eq/ne/in/contains/gte/lte`. Missing evidence fails a required condition by default. Document supported assumptions per role, such as `{"owner":{"owns_home":true}}`, without changing resident profiles. Alternatively, select **Role play across backgrounds**. The session records the casting mode.

**Negotiation.** For each registered issue, all required parties must explicitly accept the same version of a proposal to reach full agreement. A proposer who is a required party must accept their own proposal in a later round. You can revise only your own proposals. Changing the issue or terms creates a new version and clears previous signatures. Responses to the old version in that round do not carry over. Registered rules allow partial agreement, deferral, shelving, authorized withdrawal and an unresolved outcome at the round limit. After a deferral, add rounds before resuming if none remain.

**Pauses and interventions.** Choose to pause after each round or request a pause during play. Events take effect between rounds. While paused, intervene, continue or end observation. Only the host and the designated role can see a targeted event. Changes to public indicators and the entry of new roles must be public. To add a human player, enter the following in the advanced intervention settings.

```json
{
  "role": {"id":"regulator","name":"监管者","public":"负责审查程序","private":"审查期限为两周"},
  "seat": {"kind":"human","player_name":"监管人员"}
}
```

Adding a role keeps the required signatories unchanged by default. Explicitly amending `required_roles` with the entry event invalidates previous signatures.

**Payoffs and indicators.** Give the `owner` role a private balance with `{"cash":{"value":100,"unit":"万元","source":"研究者设定","min":0}}`. The rule `{"id":"fee","actor":"owner","intent":"maintain","target":"private:owner:cash","delta":-1,"source":"研究者设定"}` deducts ¥10,000 the first time the owner maintains their position. Other rules support transfers between accounts in the same unit, thresholds and seeded risks with explicit probabilities. Verify model-suggested parameters. Before comparing sessions, match `concept_id`, `definition_version`, definition, unit, scale, direction and calculation method.

**Disclosure.** A role card marks facts that players may share and facts they should keep private. Actions become public, so both humans and agents can reveal private details in their statements. Residents’ private decision records are model-generated explanations and cannot establish anyone’s actual mental state.

---

## 21. Critical Review and Automated Paper Writing

1. Open a completed study with scored hypotheses. You can also [find it in your history](#find-past-records).
2. On the results page, select **Generate paper draft**. The workbench runs the review and drafts the paper in one step. If a valid draft already exists for these results, the workbench opens it without calling the model again.
3. In **Manuscript & Review**, check the hypothesis verdicts, numbers and limitations. Select **Download draft (Markdown)** to save a copy or **Regenerate draft** to start a new draft.

The draft describes simulated residents under the selected models and experimental conditions. Claims about real populations or policy effects require independent empirical evidence.

A batch review requires at least one valid completed cell. After resetting a study or changing batch results, generate a new draft from the latest results. The workbench checks the evidence again before saving. If a later review changes the verdict or comments, regenerate the draft so it matches the review before exporting a submission.

### Reading the review

- **Code checks** (14): whether there is sufficient evidence of robustness, whether the conclusions depend on assumptions, whether the intervals exclude zero, whether the conclusions hold under a different model, whether cross-city differences are merely differences in means, whether failed tasks are still accounted for, whether code versions have been mixed, and whether the metrics were directly written by the treatment. Each check includes a severity level (fatal / major / minor).
- **Reviewer challenges**: an independent reviewer model may only write annotations for the checks above. Each annotation must be anchored to a check or a specific number; the code verifies the numbers, and annotations that do not match the values calculated by the code are removed. Annotations whose anchors cannot be resolved are retained but do not count toward the determination, and their severity is capped by the code. The model must also disclose its blind spots (`not_checked`).
- **Publication determination**: calculated by code, not assigned by the model. Fatal ≥ 1 → do not recommend publication; major ≥ 1 → major revision required; minor ≥ 1 → publishable (with minor issues). If all hypotheses are inconclusive, the determination must not be higher than “major revision required.”

If the verdict is **Not recommended for publication**, you can still read and download the draft. **Export submission draft** remains unavailable.

### How the Paper Is Written

- The code builds the introduction from the preregistered comparisons and hypotheses. It uses the protocol, results and review to write the methods, results, limitations and conclusion.
- The model drafts the abstract and discussion using placeholders such as `{{H1.mean}}` for computed values. If the call fails, a placeholder cannot be resolved or the model inserts a number directly, the code writes the affected section from the study records and preserves the limits of the evidence.
- Appendix A contains the preregistered protocol. The full review is available in **Manuscript & Review**.

### Reviewer Model

Set `research_workbench.audit_provider` to select a reviewer provider. Leave it blank to use the study’s provider.

> If the reviewer model call fails, the workbench still produces a draft. The methods section explains that the review used only code checks.

API：`GET/POST /api/research/studies/{id}/audit`；`GET/POST /api/research/studies/{id}/manuscript`； `GET /api/research/studies/{id}/submission`；`GET/POST /api/research/batches/{id}/audit`； `GET/POST /api/research/batches/{id}/manuscript`。

---

## 22. Future Forecasting

The Future Forecast tab at the top of the research workbench lets you select a city, a future point in time, and an event, and uses **simulation** (not discussion) to answer two questions: whether the event will occur in this city, and what will happen if it actually occurs.

The first sentence on the page states its boundary: the values shown here are empirical frequencies from the simulation, not calibrated probabilities. Three evidence tracks are displayed side by side; none substitutes for another, and they are not averaged into a single number.

### 22.1 Four Steps

1. **Choose a city**: Select one from the city directory (the world currently running is also listed).
2. **Choose a target time**: One week later / one month later / three months later / six months later / one year later (you can also customize the number of days, up to 365 days, and the target time must be in the future). The span determines the step size: spans within 14 days advance by day, while longer spans advance by month—so “three months later” really means three months, not 90 days. After the span reaches the target time, another 1–2 steps are run to observe the consequences (a one-week daily span runs 7 extra days; a monthly span runs 2 extra months).
3. **Choose an event**: Select one from the closed event library, or define your own. The library contains 14 events:
   - **Endogenous (the city may generate them on its own, 9 events)**: Cold wave, heavy rain and urban flooding, high-temperature heat wave, worsening air quality, weakening consumption, decline in manufacturing prosperity, introduction of employment-promotion policies, launch of platform-work compliance inspections, rise in residents’ inflation expectations;
   - **Exogenous (the city’s mechanisms cannot generate them; they can only be injected, 5 events)**: Earthquake, epidemic, war, factory accident, mass layoffs.

The city cannot generate an event that is not in the library. The mechanism track necessarily assigns it 0, and only the shock track can address it (the report will state this as well). You can define custom events, but a custom endogenous event must include **signature keywords** (as well as type/topic and minimum severity)—signatures use literal matching, so without keywords there is nothing to match, and the module treats such custom events as exogenous.
4. **Run**: Choose the number of seed groups (3 / 5 / 8), the resident sample size (6 / 12 / 18 / 24), and the model, then click “Start Prediction.” Before starting, the page shows the estimated number of model calls (number of worlds × number of steps × number of residents, plus portions for environment generation, event evaluation, and resident responses); run it only after confirming.

Each seed group runs two worlds that are **identical except for injection**: the same residents, seed, span, and model. One receives no injection (the “quiet” world), and the other receives the injection.

### 22.2 What Each of the Three Tracks Answers

| Track | Question answered | How it is calculated |
|---|---|---|
| **Mechanism track** | Will this event **arise on its own** in this city? | Each quiet world reads its own event stream and looks for the event by its signature—**sufficient severity + matching domain (type/topic) + signature term in the text; all three must be satisfied**; frequency = number of matching worlds ÷ number of surviving quiet worlds. Worlds that fail to run are excluded from the denominator and never count as matches. Events in the same domain that do not contain the keywords are considered **suspected**: one model interpretation selects them for human review, but **they are not included in the match count**. |
| **Shock track** | If it actually happens, **what will happen**? | The injected world and quiet world for the same seed are **paired resident by resident**, and differences are taken only from steps **after** the step in which the event occurs (in fast-forward mode, the status row is written before the life event for that step, so the effect appears no earlier than the next step): mean difference for each metric, bootstrap 95% interval, sign-flip p, and BH-FDR q. Injection uses the **life-event** pathway, the event is **citywide** (`scope="city"`), and it **does not carry `state_effects`**—the difference between the two worlds comes from the simulation’s own evaluation of the event, not from a difference fabricated by this module. **The two worlds often differ even before the event** (on the days the city writes on its own, the model produces different text each time), so the table reports both the **pre-event difference** and **DiD**: rows whose pre-event difference exceeds the threshold are marked as “unbalanced,” in which case the DiD column should be consulted. |
| **Resident track** | What do the **residents themselves** think? | A group of residents independently answer “Will it happen?” without seeing others’ answers or the simulation results. P̂ = (self-reported “will happen” + 0.5 × self-reported “partially happen”) / number of valid responses; responses that cannot be read are considered **invalid** and are excluded from the denominator. Self-reported confidence is **reported separately** and is not included in this ratio, which would otherwise count the same evidence twice. |

### 22.3 Where the Determination Comes From

**The determination is based only on mechanism frequency** (neither the resident track nor the shock track contributes to this determination):

| Mechanism frequency | Determination |
|---|---|
| ≥ 0.8 | Almost certain to occur |
| 0.5 – 0.8 | More likely to occur |
| 0.2 – 0.5 | A risk exists |
| < 0.2 | Unlikely under the current setup |
| Fewer than 2 surviving non-injected worlds | **Insufficient evidence** |

Two-track consistency compares mechanism frequency with resident expectations (using 0.5 as the threshold for each: the same side indicates consistency, opposite sides indicate disagreement, and a missing side indicates no comparison is possible):

- **Two-track consistency**: The city’s own mechanisms and the residents’ own intuitions point to the same side—this is the most reliable interpretation.
- **Two-track disagreement**: The mechanism says it will (not) happen, while residents say the opposite. In this case, do not average them; first determine which track has less information: the mechanism track is constrained by the event library and signature matching (if the event is absent from the library or its signature does not match, it can never be matched), while the resident track is constrained by the information available to residents. The disagreement itself is a finding worth including in the report.
- **No comparison possible**: One side cannot provide a number (the worlds did not finish running, or the residents provided no valid responses), so no conclusion is drawn.

### 22.4 What “Insufficient Evidence” Means

There are only two cases in which the result is judged as **insufficient evidence**: the mechanism frequency simply cannot be calculated (there are no surviving quiet worlds), or fewer than 2 quiet worlds survive—the “100%” in 1/1 is a coincidence of a single world, not a frequency.

Insufficient evidence ≠ unlikely. The former means “this run did not provide enough worlds to discuss a frequency,” whereas the latter means “a frequency was obtained, and it is very low.” The correct response to insufficient evidence is therefore not to accept it, but to increase the number of seeds (3 → 5 → 8) so that more worlds can finish, and then examine the judgment. If quiet worlds repeatedly fail, first inspect that group’s errors and then decide whether to switch to an event with a better-matching signature.

Likewise, **“unlikely under the current configuration” (< 0.2) is not “impossible”**: it means that the event did not emerge under these K seeds, this model, and this configuration. Signatures are literal matches (severity is sufficient and the domain matches and the text contains the signature term; all three must be satisfied). For an entry such as “cold wave,” if the environmental generator did not produce any qualifying weather event within this span, the mechanism track will be 0. The appropriate action is then to broaden the entry’s keywords in the event library, not to relax the matching criteria.

**Why matching the domain is not enough**: “cold wave,” “heavy rain,” and “deterioration in air quality” in the event library all belong to the weather domain. If a domain match alone counted as a hit, these three entries would all yield the same number, and a brief period of heavy rain would be counted as a cold wave. Keywords are the ruler that distinguishes events within the same domain, so events that match the domain but do not mention the keywords go through the suspected channel: the model’s interpretation selects the entries that sound plausible and presents them to the user, but they are not included in the hit count.

**Why the “pre-event difference” matters in the intervention track**: apart from whether the intervention was injected, the two worlds are indeed “completely identical”—the same residents, seeds, span, and model—but the days the city itself wrote before the event were generated on the fly by the model, and the model generates them differently each time. The two worlds may therefore already have differed before the event. This difference is noise mixed into the average change, not something caused by the event. The table’s **DiD** (average change − pre-event difference) subtracts it. When the pre-event difference exceeds the tolerance, that row is marked as “unbalanced,” and the DiD rather than the average change should be examined. This interpretation uses the same balancing checks, DiD, and judgment ladder as the parallel worlds module (`gaworld/parallel/causal.py`).

### 22.5 HTTP API

| Method | Path | Description |
|---|---|---|
| GET | `/api/research/forecast` | Event library, time spans (including their step plans), cities, limits (number of seeds / number of samples / maximum span), available models, and historical runs |
| POST | `/api/research/forecast/run` | `{city, horizon, event, custom_event?, seeds?, residents?, provider?}` → `{job_id}`（202） |
| GET | `/api/research/forecast/jobs/<job_id>` | Task progress; `result.run_id` when complete |
| GET | `/api/research/forecast/<run_id>` | Full record: scenario, mechanism frequency, resident responses, intervention-track estimates, judgment, and consistency between the two tracks |
| GET | `/api/research/forecast/<run_id>/export` | `{filename, markdown}` |
| POST | `/api/research/forecast/<run_id>/delete` | Delete a record |

### 22.6 Persistence and Boundaries

- Run records are stored in `output/forecast/<run_id>.json`; its `output/forecast/<run_id>/` directory contains `report.md` (this report), `rehearsal.json` (the raw responses from the resident track), and `estimate.json` (the paired estimates from the intervention track); each world’s outputs are under `output/forecast/<run_id>/s<seed>/worlds/<world_id>/`.
- Keep the three tracks side by side; do not merge them. Mechanism frequency and resident expectations are not the same thing, and averaging them would dilute both “the city’s mechanism” and “the resident’s intuition” by half. Presenting the tracks separately is itself a conclusion of this module.
- This number is an empirical frequency, not a probability. It is a reading “under these K seeds, this model, and this configuration”—change the seeds, model, or span, and the number will change. All metrics are read only for direction, not magnitude.
- **The event library is closed**: the city cannot produce an event that is not in the library, and the mechanism track can only be 0 for such events; every entry in the library includes a “mechanism description” stating how far that mechanism can actually go.
- The resident track asks for residents’ expectations at the present moment, not predictions; it is worth treating as a conclusion only when it agrees with the mechanism track, while disagreement makes it an independent observation.
- Implementation: `gaworld/forecast/` (event library, scenarios and limits, signature matching, synonym interpretation, simulation tracks, paired estimates, resident track, judgment, and report) + `gaworld/apps/forecast_api.py` (background tasks and routing, forwarded through `research_api`).

### 22.7 When the Span Is in Months

“Three months later” is not a 90-day fast-forward, but rather **three monthly steps**: the city writes the environment month by month (one timeline record in `scope:"day"` per month), events fall on **the last day of the month** (day 30 / 61 / 92), and intervention events are injected on day 92.

- Number of steps = span steps + observation steps (a monthly span always includes 2 additional steps); 3 months = 5 steps, and 6 worlds with 12 residents require approximately 240 model calls.
- **What happens when the endpoint goes down**: the world does not die with it. When the simulator’s hot path (schedule, actions, perception, news reactions, diary, etc.) cannot reach the model, it uses its own rule-based fallback, the same path as when it “cannot read the answer”; incomplete worlds are flagged, and the report states how many seed groups did not finish and that the frequency comes only from the remaining groups.
- Each hit in the report records **the day the event occurred** (days 30 / 61 / 92 are calculated separately), not the first hit date in that world.
- Under a monthly span, mechanism-track hits are mostly seasonal events (such as “a cold wave in midwinter” or “an early-winter temperature drop”). Keep this in mind when interpreting the results: a default world will almost inevitably “grow” a cold wave in winter, so a high frequency indicates the season, not the strength of this urban mechanism.

### 22.8 Running the monthly span for real with a live model (2026-11-22)

With the same event and the same settings, the readings differ depending on whether the model is running:

| | Mechanism frequency | Verdict | Resident track |
|---|---|---|---|
| Model off (rule-based fallback) | 3/3 | Almost certainly occurs | 2 valid, 4 invalid |
| Model live | 2/3 | More likely to occur | 6 valid, 0 invalid |

The live model described the weather in its own words (“the early-winter temperature drop continues into the dry season,” “winter conditions persist and pre-holiday travel draws attention,” and “low temperatures and seasonal cold waves affect travel”), and the signatures were still recognizable. However, one of the three seed groups did not produce a sufficiently similar event—**this is what “empirical frequency” means**: change the model, and the frequency changes, followed by the verdict.

This run also uncovered a more subtle problem: the shape of a resident’s answer can cause it to be discarded. The answer template writes the available values as a list (`"occurs": ["yes", "no", "partial"]`), so the model replies with `"occurs": ["yes"]`—a list. The answer reader only accepts scalars, so 4 of the 6 residents were judged “invalid,” leaving only 2 in the resident track. The current reader accepts a single value, a one-element list, and the Chinese responses “yes / no / may occur”—as long as the resident answered, the response should not be discarded because of its shape.

When reading the report, first check “how many are valid and how many are invalid”: too many invalid responses does not indicate disagreement; it means the answers could not be read. The mechanism-track statement that “2/3 worlds grew this event on their own” and the resident-track statement that “75% of residents think it will occur” must be interpreted separately; a conclusion is warranted only when the two tracks agree.
