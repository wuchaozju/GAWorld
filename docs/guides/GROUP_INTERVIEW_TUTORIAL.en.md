# Group Interview Tutorial (Group Interview)

> **Type**: Tutorial | **Status**: ✅ Available | **Updated**: 2026-12-13 | [Documentation Index](../README.en.md)
> English | [中文](GROUP_INTERVIEW_TUTORIAL.md)

> Ask simulated residents across cities the same questions, compare answers, ask follow-ups and export a Markdown report.
>
> Panel: Console → **Group Interview** (`site/dashboard/survey.html`)
> Related: Group agents see [`GROUP_AGENT_DESIGN.md`](../design/GROUP_AGENT_DESIGN.md); city bundle see [`CITY_TUTORIAL.md`](CITY_TUTORIAL.en.md)

---

## Contents

- [0. How it differs from an individual interview](#0-how-it-differs-from-an-individual-interview)
- [1. Get it running in three minutes](#1-get-it-running-in-three-minutes)
- [2. Choose respondents: individual and group agents](#2-choose-respondents-individual-and-group-agents)
- [3. Create questions: three question types](#3-question-creation-three-question-types)
- [4. Multimodal: images and URLs](#4-multimodal-images-and-urls)
- [5. Continuous questioning: one round of follow-ups](#5-continuous-questioning-one-round-of-follow-ups)
- [6. Read the results: statistics and group distributions](#6-reading-the-results-statistics-and-group-distributions)
- [7. Exported Markdown document](#7-exported-markdown-document)
- [8. Cost and concurrency](#8-cost-and-concurrency)
- [9. HTTP interface](#9-http-api)
- [10. Storage location](#10-storage-locations)
- [11. Frequently asked questions](#11-frequently-asked-questions)

---

## 0. How it differs from an individual interview

Select a resident in Agent Studio and click **Interview this resident** beside their name. Add background and an outline (one question per line), or ask a question directly. Each answer draws on the recent conversation. Click **Follow up on this answer** to revisit an earlier turn. The same button on a dashboard resident profile opens their interview. You can switch residents and return to a conversation. Export the Markdown transcript before refreshing or leaving Studio.

The CLI also accepts individual questions with `python generative_city_sim.py interview --agent-id 31 --question "…"`.

A group interview answers a different question: “What does this group think, and will the answers vary by city, age, or household registration?” This is not simply individual interviews wrapped in a loop; the difference is structural:

| | Individual interview | Group interview |
|---|---|---|
| Respondents | One resident | Multiple residents **＋** cohort group agents, **across cities** |
| Question types | Free-form Q&A | Open-ended, multiple-choice, and yes/no questions (the latter two are **aggregated**) |
| Materials | Plain text | **Images** and **URLs** can be attached |
| Continuity | Ask one question at a time and follow up on any answer in Studio | Questions are answered one at a time, **with earlier answers visible while answering later ones**; multiple rounds of follow-up questions are supported |
| Output | Markdown export in Studio, JSON on stdout in the CLI | Session persisted to disk + statistics + group distributions + a complete Markdown document |
| Execution | One synchronous call | Background task, with processes split by city and progress tracking |

Interviews are not written to agents’ long-term memory. An interview is an observation of the population, not an intervention— a run in which “the resident remembers being surveyed” and a run in which they do not are two different experiments, and this should not happen as a side effect of asking questions.

---

## 1. Get it running in three minutes

1. Start the panel:

```bash
python -m gaworld.apps.dashboard_server --port 8766
```

2. Open `http://127.0.0.1:8766/site/dashboard/survey.html` (or the “Group Interview” tab in the console).
3. Under **Individual residents**, filter by city and age band. Select a few residents or enter a sample size and draw a random sample. Review the list and click **Write interview questions**.
4. Start with a yes/no question such as “Would you switch to the bus for your commute?” Add an open question such as “What matters most in that decision?” Review the estimated question count and click **Send questions to selected respondents**.
5. Compare the option shares and click **Read answers to this question** to see the reasons. Click **Download interview report (.md)** to save the full record.

---

## 2. Choose respondents: individual and group agents

**Roster sources**

In a personal world, the current city uses that world's copy of the residents, including edits and additions. The city appears only once in **All cities**. Other cities use their own population files in `data/cities/<slug>/`. Outside a personal world, the first entry is **Default world**.

**Individual residents**

Filter by city, age band and gender. Search by name, occupation, household registration, district or resident ID. Your selections stay in place when you change filters, cities or respondent types.

- The city’s bulk action selects only the residents currently shown in that city. Expand the list to show up to 30 more at a time.
- Random sampling draws without replacement from all matching residents, including those in collapsed cities and hidden rows. It skips anyone already selected individually. All cities share one pool. To draw five residents per city, filter and sample one city at a time.

**Cohort agents**

Each cohort answers once. Its response carries the weight of its membership. A cohort of eight supplies one response representing eight people. Interview a member individually to hear their own words.

**Avoid counting people twice**

If you select that cohort and one of its members separately, the count rises to nine. The panel flags the overlap. Remove the overlapping individuals to keep the cohort, or deselect the cohort if you want the individual responses.

Keep at least one cohort dimension selected.

| Dimension | Description |
|---|---|
| `age_band` | Age group (enabled by default) |
| `hukou` | Household registration (enabled by default) |
| `gender` | Gender |
| `district` | District, obtained from the first half of `residence` before the “·” |

Changing the dimensions regroups every city. Once the new groups load, the panel clears previously selected cohorts and keeps individual selections. Each session stores the member IDs so follow-ups use the original groups.

---

## 3. Question Creation: Three Question Types

| Question Type | What the Model Must Submit | How It Is Counted |
|---|---|---|
| `open` Open-ended question | 2–4 sentences | Not counted; a summary is generated |
| `choice` Multiple-choice question | Select from the given options **as written** (multiple selections may be allowed) + one sentence of reasoning | Counted by option |
| `boolean` Yes/no question | State 「Yes」 or 「No」 first + one sentence of reasoning | Two buckets: Yes／No |

Each round allows up to 20 questions. Use ↑ and ↓ to reorder questions together with their options and attachments. Respondents answer in that order and see their own previous exchanges.

Fill in or remove blank questions. Each multiple-choice question needs 2–12 distinct, non-empty options. The panel focuses the first field that needs correction. Responses marked `unparsed` remain available in the transcript and appear separately from the option counts.

---

## 4. Multimodal: Images and URLs

- **URLs** — Enter a full `http://` or `https://` address and click **Add URL**. Add or clear any pending address before submitting. The server fetches the page once for all respondents and keeps up to 1,800 characters of text.
- **Images** — Click **Add image**. Each image can be up to 5 MiB. Include a caption for models that cannot read the picture.

The provider configuration can specify whether a model supports images.

```json
{"llm": {"providers": {"gpt": {"type": "openai", "model": "gpt-5.4", "vision": true}}}}
```

Without an explicit setting, the system estimates image support from the model name. If the model lacks image support, it receives the caption and the answer is flagged. If the model rejects the image, the system retries once without it.

---

## 5. Continuous Questioning: One Round of Follow-ups

Click **Write follow-up questions**. Expand the list of earlier questions to review the outline, then write your questions and click **Send follow-ups to the same respondents**. The list is locked. Each respondent sees only their own previous exchanges. Question IDs continue across rounds, so a two-question first round leads to `q3` in the second.

To change respondents, start a **New interview** and choose a fresh list and questions. Completed interviews stay in your history. Before switching sessions or starting over, the panel asks you to confirm discarding any pending selections or questions.

**Past interviews** shows the 50 most recently updated interviews you can access. A title search appears once there are five entries. You can still view and download these reports after switching worlds.

Return to the original world, including the default world, to ask follow-ups or resume an active job. For older interviews without a world ID, anyone with existing permission to ask follow-ups can continue to do so.

---

## 6. Reading the Results: Statistics and Group Distributions

**These simulated responses do not establish real public opinion.**

- Each question shows how many responses were usable, missing or in error. The model uses up to the first 60 non-empty responses to draft a summary. Existing answers and tallies remain available if the summary fails.
- Multiple-choice and yes/no results show how many responses selected each option and how many residents they represent. Each option’s share uses the total number of residents represented by valid responses as the denominator. For multi-select questions, the panel calculates each share separately. The shares can add up to more than 100%.
- Expand a breakdown to compare groups by city, age band, gender, household registration or district. Each group uses the population represented by its own valid answers as the denominator. Only dimensions that split the sample appear.

Click **Read answers to this question** to jump to the relevant responses. In the transcript, filter by question and search for a respondent, option, quote or reason. Select **Only missing or flagged answers** to inspect blank responses, parsing problems, errors and issues with attachments. These filters affect only the transcript list. Statistics and the full report stay unchanged.

---

## 7. Exported Markdown Document

Click **Download interview report (.md)** to save the full session, including questions, summaries, statistics and responses from all rounds.

```
# <标题>
| 采访时间 / 受访者 / 代表人数 / 涉及城市 / 问题数 / 回答模型 |

## 访谈背景
## 一、汇总摘要        每题：摘要 + 统计表 + 有效回答说明
## 二、分组统计        每题每个维度一张交叉表
## 三、全部回答        每位受访者的全部问答，含降级与解析失败标记
## 附录 A：未能作答的受访者
## 附录 B：问题清单    题型、选项、附带的材料
```

Including provenance is a design requirement for this document: which model answered, when, who was asked, the original question, and what did not succeed. A document that silently omits six residents whose responses failed to parse is a document that exaggerates its sample.

Images are not embedded (one base64 PNG per question would turn a readable document into several megabytes of noise); their caption text is recorded in the appendix.

---

## 8. Cost and Concurrency

The editor estimates how many questions will be asked by multiplying the number of respondents by the number of filled-in questions in this round. Each individual or cohort counts as one respondent. For example, 80 respondents × 5 questions yields 400 expected requests for answers.

Summaries and retries can add model calls. By default each round regenerates summaries for questions with responses, including those asked in earlier rounds. Actual billable usage can differ from the estimate.

The panel sends `POST /api/interview/run` directly. The server validates the plan before starting the job. You can call `POST /api/interview/plan` separately to preview the plan without invoking a model. After a disconnect, the panel tries to resume the existing job. If it cannot find the job, check your history before resubmitting.

- **One subprocess per city** (`python -m gaworld.interview`, environment variable `GAWORLD_CONFIG_OVERRIDES={"city": "<slug>"}`). Because `build_agent`, the memory store, and the vector store all read module-level paths fixed when the configuration is loaded, switching cities within one process amounts to changing global configuration underneath the thread pool.
- Within each subprocess: **respondent profiles are built serially** (the memory store holds a single process-level SQLite connection), while **the question loop runs concurrently by respondent** (`concurrency`, default 4, maximum 16).
- A failed respondent does not affect the others; a failed city does not affect the other cities—each failed respondent receives an error-bearing record, and the document states who was not interviewed.

Limits: at most 500 respondents per run and at most 20 questions per round.

---

## 9. HTTP API

| Method | Path | Description |
|---|---|---|
| GET | `/api/interview/roster` | Cities, individuals, group agents, available models, available dimensions; `?cities=a,b&axes=age_band,hukou` |
| POST | `/api/interview/plan` | Validate respondents and questions and return the estimated number of requests for answers |
| POST | `/api/interview/run` | Validate and start a round, returning `job_id` and `plan` (202) |
| GET | `/api/interview/jobs` | Active jobs visible to you in the current world |
| GET | `/api/interview/jobs/<id>` | Job progress, results or errors in the current world |
| GET | `/api/interview/sessions` | Up to 50 most recently updated visible interviews |
| GET | `/api/interview/sessions/<id>` | Session details, including `followup_blocked: true` for a different world |
| GET | `/api/interview/sessions/<id>/export` | Markdown document + suggested filename |
| POST | `/api/interview/delete` | Delete one session |

> Studio sends each individual question to `POST /api/interview` with the resident ID, world and city, up to six recent turns, and any earlier answer selected for follow-up.

Only one interview round is allowed at a time: two concurrent rounds appending to the same session file would corrupt the records, while two rounds hitting the same model backend would only slow both down.

---

## 10. Storage Locations

```
output/interviews/<session_id>/
    session.json         问题、受访者、全部问答、统计
    report.md            渲染好的文档，每轮重新生成
    round-<n>/
        spec-<城市>.json     发给那座城市子进程的任务
        answers-<城市>.json  子进程写回的原始回答
        images/              这一轮问题里附的图片
```

Intentionally not placed under a city's runtime directory. Other runtime artifacts are redirected to `output/cities/<slug>/` because they belong to the history of a particular city; a cross-city session belongs to none of them—assigning it to one city makes it disappear when the city changes; storing a copy under each city makes the records diverge.

Images are stored as files, not kept in `session.json`. base64 is approximately one-third larger than the original file, and `session.json` reads the entire thing for every follow-up question and every time the panel opens a session—if kept there, a 3MB photo would become a 4MB string in every one of those reads, and the panel would also have to send it back to the browser (which already has the image). Instead, each attachment records a still-parsable file path, so the question record faithfully preserves what was asked at the time.

---

## 11. Frequently Asked Questions

Q: The multiple-choice statistics are lower than the number of respondents. Some answers did not follow the question type (`unparsed`). Both the panel and the document state how many there are. On smaller models, keeping the options shorter and fewer helps considerably.

Q: An entire city was not interviewed. That city's subprocess failed (timeout, configuration, or missing population file). The reason is in the session's `rounds[].failures` and is also stated at the top of the results page and in Appendix A of the document. Responses from other cities are unaffected.

**Why did the image have no effect?**

Check the answer for a warning about the attachment. Verify the image size, the model's image support and its provider configuration.

Q: Can interviews affect subsequent simulations? Not currently; this is intentional (see §0). Experiments that need to “treat interviews as interventions” should use event injection or `gaworld.kernel.interventions`, making the intervention explicit rather than a side effect of asking questions.

**Can I change respondents during a follow-up?**

Follow-ups use the original list. Start a **New interview** to choose different respondents.
