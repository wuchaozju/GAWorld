# Organizational Intelligence and Governance
> **Type**: Tutorial ｜ **Status**: ✅ Available ｜ **Updated**: 2026-12-13 ｜ [Docs index](../README.en.md)
> [中文](ORGANIZATION_INTELLIGENCE_TUTORIAL.md) | English

In the console, open **Research Workbench → Organization & governance**. Start with a small experiment if you want to find a promising team rule. If you already have a paper, a draft or a method in mind, go straight to step 2. Both previous links still work.

| Starting point | Link | What you can do |
| --- | --- | --- |
| Step 1 · Test rules | `/site/dashboard/research.html?tab=governance` | Compare institutions under matched conditions with numbered agents. Inspect failures and costs. |
| Step 2 · Design team | `/site/dashboard/research.html?tab=organization-intelligence` | Start with saved rules, source material or an example. Compare ways of organizing the same simulated residents. |

## Run a study in seven steps

1. **Test rules**. Choose one of [25 experiments](RESEARCH_WORKBENCH_TUTORIAL.en.md#multi-agent-governance). Use the offline demo to inspect the behavioral assumptions or explicitly run a model experiment. Inspect the trade-offs and save a treatment to the rule library. Select one to four rules and choose **Use in team comparison**. You can skip this step.
2. **Design team**. You can also click **Choose saved rules** here. An empty editor receives a draft for review. Edit the proposed instructions separately from the source records. If a draft exists, choose whether to append to it or keep it unchanged. Alternatively, paste a description, upload a text-based PDF, TXT or Markdown file and choose **Analyze organization**, or use the editable example. Check the roles, rules, communication, review and decision process, then adopt the method. Building a draft from the library and opening the example make no model calls. Analyzing source material calls the model.
3. **Set baseline**. Choose a random network, a fully connected team, a hierarchy, independent work followed by pooling, or a custom baseline. A draft from the rule library selects only **Governance rules** by default to compare the written instructions. Check the actual differences, including roles, communication, discussion rounds, review, revisions, decision procedure and any vote before discussion. Changing several factors together tests their combined effect.
4. **Pick tasks**. Use the built-in distributed information or constrained resource allocation tasks. You can also [import a benchmark](#import-a-benchmark). Preview the questions and verify which role sees each private observation.
5. **Run study**. Select one resident per role. Set repeats, minimum improvement and resource limits. Review the estimated calls and timing, save the settings, then start the experiment. Saving makes no experiment calls. Running the tasks and grading open responses use the model. Each group gets an isolated snapshot of the same residents, questions and model. The study leaves resident memories untouched.
6. **Analyze**. Read the paired score difference and interval alongside completion, model calls and elapsed time. Check missing measurements in the question records. Download the report, question scores, settings or call log. Duplicate the settings to start a separate study.
7. **Reuse**. Name the version and save it to Cooperation. Open a cooperation task, select that method and match the team size to its roles. Refresh the list if needed. The saved roles and decision process take over the default assignments.

## Test a single rule

Suppose that labeling sources reduced the weight given to repeated reports in the correlation neglect experiment. In step 2, edit the transferred suggestion to read “Check sources before combining reports. Count repeated accounts of the same record as one piece of evidence.” Verify that the new questions actually include sources. Original source labels, evidence, incentives and access restrictions stay with the original task.

In step 3, select only **Governance rules** (`rules`). Only the instructions sent to members count toward the text difference. Citations and source labels do not. If both groups have identical instructions, revise the design. To test the communication structure alone, clear **Governance rules** so both groups receive the same text.

Check that only this instruction differs between the two groups. Choose questions containing duplicate reports. Check whether the team spotted the repetition, then examine accuracy and cost. If you transfer four rules together, the result applies to that combination. Test components separately to investigate each contribution.

The **rule library** stores proposed rules and their original evidence. The **organization library** in Cooperation stores the adopted method and its evidence scope. It omits answers and experiment conversations. Save changes as a new version. Existing studies and tasks retain their snapshots.

Cooperation also offers four built-in methods. Random networks, fully connected teams, hierarchies and independent work followed by pooling adapt to the number of members you choose. A saved method carries its own role count.

## Compare several organizations

After adopting a method in step 2, return to the design and add previously saved methods. You can compare **one control and up to three candidates**. All candidates must have the same number of roles. The first candidate determines how the common control is aligned. Check the actual differences for each additional candidate.

Each candidate gets a separate paired comparison and interval against the same control. The first candidate supplies the primary result. The unit count is questions × repeats × groups. When a new design holds communication fixed, even a random network shares the control’s actual connections for that trial. Older studies keep their original sampling scheme. Review the differences recorded for each group.

## Review costs

The comparison summary lists each study’s date, status, verdict, groups, calls, input and output characters, and elapsed call time. Character counts alone do not establish token usage or a monetary cost.

## Import a benchmark

Use a JSONL or CSV file up to 2 MB with 1–1,000 questions. Each row requires a unique string `id`, a `category`, a `prompt` and the fields required by the scorer. Here is a two-question JSONL example for exact scoring.

```jsonl
{"id":"q1","category":"logic","prompt":"All A are B. If x is A, is x B? Put yes or no in answer.","reference":"yes"}
{"id":"q2","category":"pooling","prompt":"Which option has the largest total? Put A or B in answer.","options":["A","B"],"observations":["First values are 10 for A and 2 for B.","Second values are 1 for A and 12 for B."],"reference":"B"}
```

The second question needs two roles because it has two private observations. Without `observations`, everyone sees the public prompt. Only the assigned role sees each private item directly. The method controls how members share their work.

```csv
id,category,prompt,reference
q1,logic,Return A,A
q2,logic,Return B,B
```

Map different column names with a JSON object such as `{"prompt":"question","reference":"answer"}`. In CSV, encode `options`, `observations` and `constraints` as JSON cells and escape quotation marks according to CSV rules.

| Scorer | What to supply |
| --- | --- |
| Exact match | The final JSON `answer` must match the JSON value of `reference`. |
| Choice accuracy | Supply `options` as IDs or an object keyed by ID. The reference must identify one option. |
| Constraints and objective | Provide `costs`, `values`, `capacity` and `optimum` in `constraints`. The answer lists zero-based project indices. The server checks the optimum, divides feasible value by the optimum and assigns zero for constraint violations. Include the necessary task data in the prompt or observations. |
| Model rubric | Supply a `rubric` describing the 0–1 scale. The fixed grader does not see the candidate or control label. Grading requests count toward the budget. |

The scoring service keeps reference answers and optima out of member prompts. Uploaded benchmarks cannot supply executable scorers.

## Interpret results

Higher scores on the 0–1 scale are better. The analysis pairs groups within a question and repeat, then aggregates by question. The 95% bootstrap interval resamples whole questions. Repeating a question cannot increase the number of independent questions.

- With fewer than 30 independent questions the result is exploratory. Reaching 30 alone does not guarantee statistical power.
- With complete data, a lower bound above the specified minimum improvement supports a gain. An upper bound below its negative supports a loss. Other intervals provide insufficient evidence of improvement. They cannot establish equivalence.
- Incomplete evidence or inconsistent protocols prevent a verdict. Unmeasured units, such as calls blocked by budget limits or missing grader scores, appear separately. Inspect completion, failures and costs even if a verdict is unavailable.

The saved method records the original team size, model, task set and result status. Changes to these conditions require new evidence.

## Scope and records

Organization comparisons support fixed roles, sharing prior-round messages along communication links, review and limited revisions, and voting or synthesis. Each question starts fresh. Cross-question learning, turnover and evolving rules require separate study designs.

| Record | Where to look |
| --- | --- |
| Rule experiment | Step 1 history and the rule library. Offline results reflect specified behavioral assumptions. |
| Resident comparison | The organization comparison history and cost summary, including questions and call records. |
| Team handover | Expand **Two other studies** below the organization comparison. The fixed program simulates replacing members while retaining practices and records. New runs remain available through `/api/research/team-handover/`. |
| Early model study | The same section retains existing studies for inspection and, where available, resumption. New studies use the current comparison workflow. |

Old study identifiers still work. Rule experiments pair by seed. Resident comparisons pair by question. Keep those findings separate, including their scores and intervals. Distinguish program simulations, mock model tests and live model runs.

## Custom controls and recovery

In step 3, choose the custom baseline, describe its roles, communication and decision process, then generate the control rules. This calls the selected model. Check that role counts match, inspect the full rules and adopt the baseline. After editing, adopt it again. Verify the actual differences in the preview.

Pausing waits for in-flight requests to complete and saves their answers. Resume to reuse recorded responses and finish outstanding tasks. After a rate limit, check the earliest retry time. Waiting does not guarantee renewed quota. Inspect the call log and retry controls before continuing.

Saving changes creates a separate study. Deleting an experiment removes its evidence. If the execution version changes, recovery verifies previous prompts and responses before allowing continuation. Keep changed members, tasks, models or critical rules in a new study.
