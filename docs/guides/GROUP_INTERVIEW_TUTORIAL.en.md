# Group Interview Tutorial (Group Interview)

> **Type**: Tutorial | **Status**: ✅ Available | **Updated**: 2026-12-08 | [Documentation Index](../README.en.md)
> English | [中文](GROUP_INTERVIEW_TUTORIAL.en.md)

> Select a group of agents across cities, ask them the same set of questions, aggregate their responses into analyzable results, and export a Markdown document with citations.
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
3. **Step 1**: Select “All Cities” for the city, check a few individual residents, and then check one or two group agents. The “Number to ask this time” section on the right will display the number of respondents, the number of people represented, and the number of model calls in real time.
4. **Step 2**: Enter a title, add two or three questions, set one as a multiple-choice question, and fill in the options. Click “Start Interview”.
5. **Step 3**: Review the summary, option statistics, and distributions by city, age group, and household registration; expand an individual to see their verbatim responses, and click “Download Full Markdown”.

---

## 2. Choose respondents: individual and group agents

The roster is read directly from the **city bundle** (`data/cities/<slug>/agents.csv` + `profiles.md`), without going through the running configuration—otherwise, you would only see the residents of the currently selected city, making “across cities” impossible. When no city is selected, the default population (`data/hangzhou_*`) appears under the name Default World.

A group agent (cohort) is the cohort in `gaworld/group/cohort.py`: it divides the population into cells by attributes, with two sets of statistics for each cell: mean and dispersion. It answers on behalf of an entire group at once, so a town of 500 people is easy to survey; the tradeoff is that individual verbatim responses are unavailable.

The only available segmentation dimensions are those that can be reconstructed from disk:

| Dimension | Description |
|---|---|
| `age_band` | Age group (enabled by default) |
| `hukou` | Household registration (enabled by default) |
| `gender` | Gender |
| `district` | District, obtained from the first half of `residence` before the “·” |

> **Why there is no `industry`**: Industry exists only on the in-memory object used for population synthesis; it was never written to
> `agents.csv` was not written into the profile either. Listing it as a dimension would just stuff everyone into `industry=none`,
> which is an option that looks usable but is actually deceptive.

When a dimension changes, the cohort numbering (`c001`, `c002`…) points to a different group, so the panel clears the selected group agents. Respondent records therefore carry the member id, and subprocesses rebuild that group accordingly without redistributing it.

---

## 3. Question Creation: Three Question Types

| Question Type | What the Model Must Submit | How It Is Counted |
|---|---|---|
| `open` Open-ended question | 2–4 sentences | Not counted; a summary is generated |
| `choice` Multiple-choice question | Select from the given options **as written** (multiple selections may be allowed) + one sentence of reasoning | Counted by option |
| `boolean` Yes/no question | State 「Yes」 or 「No」 first + one sentence of reasoning | Two buckets: Yes／No |

The parser is lenient about form but strict about **content**: the model wraps the JSON in ```` ```json ```` 里、 前面加一段客套话、把选项写成「B. 不支持」，都能读出来；但**答了选项之外的东西** 会被标成 `unparsed`, and the original words still enter the document, just not the statistics.

This boundary is intentional. Putting it into a bucket amounts to inventing an opinion for the respondent; silently discarding it would shrink the denominator without explanation—and that is exactly how a survey with three valid responses claims to have 「100% support」. The document and panel will both state how many responses were not parsed.

---

## 4. Multimodal: Images and URLs

Two kinds of material can be attached to a question:

- **URL**: Fetch it once and compress it to ≤1800 characters using the existing body extractor (`gaworld/io/web_scrape.py`), then inject it into the question. Fetch it once in the parent process for everyone—otherwise each subprocess fetches it separately, placing unnecessary pressure on someone else’s server and, worse, potentially showing the 1st and 40th respondents different versions of the page.
- **Image**: Send it to the model as an actual image. All three wire formats are supported: OpenAI’s `image_url` data URL, Anthropic’s `image` block, and Ollama’s `images` array.

Whether the image can actually be 「seen」 depends on the model. This can be explicitly declared in the provider configuration:

```json
{"llm": {"providers": {"gpt": {"type": "openai", "model": "gpt-5.4", "vision": true}}}}
```

If nothing is declared, support is determined heuristically from the model name. When judged unsupported, the image is downgraded to the 「description」 you entered, and the response is tagged 「material downgraded」—answering 「What does this image show?」 with a sentence-long caption and answering it from the image are two different measurements, and only one is the question you thought you were asking.

If the model rejects the image on the spot (`vision` was set incorrectly, or the endpoint does not support an image part), the image is automatically removed and the question is asked again once, with 「model rejected image input」 recorded. Dropping one image and explaining why is better than losing an entire interview over one configuration error.

---

## 5. Continuous Questioning: One Round of Follow-ups

Questions for the same respondent are asked one at a time, and each question’s prompt replays his own previous questions and answers. On the results page, click 「Continue with follow-ups」, enter a new question, and run another round; the new round’s prompt will include the questions and answers from all preceding rounds.

Question numbering continues across rounds (the second round starts at `q3`) without reusing old numbers—reusing them would merge the statistics for two different questions.

This 「memory」 exists only in the conversation history and is not written to episodic memory.

---

## 6. Reading the Results: Statistics and Group Distributions

Each question provides three things:

1. **Summary**: One model call reads all responses and writes the mainstream view + noteworthy minority views + points of disagreement and what they relate to.
2. **Option statistics**: Three numbers for each option—
   - `受访者`: How many respondents selected it
   - `代表人数`: How many residents these respondents represent (an 8-person cohort counts as 8 people)
   - `占比`: Represented population / total population represented by valid responses

Both counts are reported because, after mixing individual and group agents, an unweighted number describes the sampling design, not the population.

3. **Group distributions**: Cross-tabulated by city／age band／gender／registered residence status／district. Each group is normalized to 100% using its own valid responses—the question is 「Do older people answer differently from younger people?」, which is a question of proportions; absolute counts would allow the shape of a large group to completely obscure dissent within a small group.

Only dimensions that vary in the sample are charted. Drawing a single-bar 「by city」 chart for a survey conducted in one city amounts to asking readers to inspect a distribution that was never measured.

---

## 7. Exported Markdown Document

「Download full Markdown」 provides a standalone document in this order: Summary → Statistics → **Each person’s verbatim responses**:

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

One call = one respondent × one question. 80 people × 5 questions = 400 calls. This is precisely the cost of continuous memory: when a respondent answers the 4th question while seeing his own answer to the 1st, a round cannot be compressed into a single call.

So the panel first `POST /api/interview/plan` before starting and displays this number.

Execution structure:

- **One subprocess per city** (`python -m gaworld.interview`, environment variable `GAWORLD_CONFIG_OVERRIDES={"city": "<slug>"}`). Because `build_agent`, the memory store, and the vector store all read module-level paths fixed when the configuration is loaded, switching cities within one process amounts to changing global configuration underneath the thread pool.
- Within each subprocess: **respondent profiles are built serially** (the memory store holds a single process-level SQLite connection), while **the question loop runs concurrently by respondent** (`concurrency`, default 4, maximum 16).
- A failed respondent does not affect the others; a failed city does not affect the other cities—each failed respondent receives an error-bearing record, and the document states who was not interviewed.

Limits: at most 500 respondents per run and at most 20 questions per round.

---

## 9. HTTP API

| Method | Path | Description |
|---|---|---|
| GET | `/api/interview/roster` | Cities, individuals, group agents, available models, available dimensions; `?cities=a,b&axes=age_band,hukou` |
| POST | `/api/interview/plan` | Validate and report “how many people to ask and how many calls,” at no cost |
| POST | `/api/interview/run` | Start a round and return `job_id` (202) |
| GET | `/api/interview/jobs/<id>` | Progress / results / errors |
| GET | `/api/interview/sessions` | List of historical sessions |
| GET | `/api/interview/sessions/<id>` | Full contents of one session |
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

Q: The images seem not to be working. First check whether the responses contain “material degradation.” If they do, the model selected by routing was deemed incapable of supporting images—add `"vision": true` to the provider configuration, or switch to a multimodal model.

Q: Can interviews affect subsequent simulations? Not currently; this is intentional (see §0). Experiments that need to “treat interviews as interventions” should use event injection or `gaworld.kernel.interventions`, making the intervention explicit rather than a side effect of asking questions.

Q: Can the respondent be changed during follow-up questions? No. Follow-up questions reuse the session's own respondent list—otherwise, changing the selected list would allow the sample to be quietly redefined midway through a series. To change respondents, start a new session.
