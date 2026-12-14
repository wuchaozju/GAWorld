# Generate residents from a described group

> **Type**: Tutorial ｜ **Status**: ✅ Available ｜ **Updated**: 2026-12-05 ｜ [Docs index](../README.md)
> [中文](COHORT_TUTORIAL.md) | English

Describe a group in one sentence — "delivery riders in Hangzhou", "enrolled students aged 18-22", "retired factory workers over 50" — and the system researches that group's public characteristics, turns them into a **distribution table with its basis attached**, and, once you have reviewed and edited it, generates a batch of residents from it into the running world.

What separates this from the other three ways of making residents is the **basis**:

| Path | Where the people come from | Basis |
| --- | --- | --- |
| Parametric population synthesis | Knobs (median age, employment rate, Gini…) | The parameters you set; the whole town moves together |
| Bulk import | Your own user table | Your data |
| Persona distillation | One real person | Public material found about them |
| **Generate from a group** | The **statistics** of a group | Public material found about it, plus your edits |

## 1. Three steps

1. **Research** — six search facets (demographics / education, hukou and marriage / income / working hours / psychology / size of the occupation), up to 6 pages read in full, and two model calls (`task="cohort_distill"`) that turn the material into a structured distribution. This writes only into the archive, never the world.
2. **Review** — every dimension sits next to its basis, its source links and the evidence strength. You can change any share, and fill in a dimension the sources never covered.
3. **Generate** — sample residents from the distribution and append them to the active world's state CSV and profile Markdown.

Steps 1 and 3 are never joined automatically: nothing becomes a resident before somebody has looked at the distribution.

## 2. Quick start

1. Open **Agent Studio** (`/site/dashboard/studio.html`) and press **「＋ 按群体生成」** (Generate from a group) in the top-right.
2. Write one full sentence in 「群体描述」, e.g. `杭州的外卖员，25-35 岁`. Optionally add a 「群体标签」 (group label, e.g. `外卖员`) and a 「地区」 (region).
3. Press **检索分布** and wait for the progress bar (real searches plus two model calls — usually tens of seconds).
4. Review the distribution (section 3) and edit what needs editing.
5. Press **预览** to see who would be created (nothing is written), then **生成到当前世界**.

> **The group label is not decoration.** With it, search hits are filtered on that word, so landing pages and unrelated results are dropped before any page is read. Without it there is no such filter, and whether the material is on topic is decided by the model while distilling — material that is plainly about something else fails the job instead of being turned into a distribution anyway.
>
> **Constraints in the description stay out of the query.** For `杭州的外卖员，25-35 岁` the search uses `杭州的外卖员`; the age band goes only to the distillation prompt. No report states all three conditions at once, so pasting the whole sentence into a query returns nothing.

## 3. What the distribution contains

Ten dimensions, each carrying a **basis label**:

| Dimension | Values | Default when there is no evidence |
| --- | --- | --- |
| Gender `gender` | 男 / 女 | 50% each |
| Age `age` | Numeric bands, e.g. `18-24`, `25-34` | 18-34 |
| Education `education` | 小学及以下 / 初中 / 高中/中专 / 大专 / 本科 / 硕士及以上 | 未知 |
| Enrolment `student_status` | 非在读 / 大专 / 本科 / 硕士 / 博士 … | 非在读 |
| Hukou `hukou` | 本地 / 省内 / 外省 / 外国 | 本地 50% / 省内 25% / 外省 25% |
| Marital status `marital` | 未婚 / 已婚 / 离异 / 丧偶 | 未知 |
| Job `job` | Free text, e.g. 「专送骑手」, 「众包骑手」 | The group label itself (「学生」 for anyone enrolled) |
| Monthly income `income_monthly` | Numeric bands, e.g. `5000-8000元` | Left empty; the profile says the income level was not found |
| Working hours `work_hours` | Free text, e.g. 「每天10小时以上」 | Left empty |
| Residence `residence` | Free text | The most common residence among the world's residents |

There are also the nine **state variable means** (emotion / stress / economic security / city identity / policy sensitivity / platform dependence / risk preference / voice propensity / mobility intent; 0–1, 0.5 is neutral) and the **narrative pools** (personality, way of speaking, daily routine, values, what they care most about, social circle). Each resident draws one line per pool, so fifty people do not read as one sentence fifty times.

### Basis labels

| Label | Meaning |
| --- | --- |
| **Evidence** | The material contains this distribution; the source links are right below it |
| **Model estimate** | The material supports it indirectly and the model gave an estimate. The panel says so |
| **No evidence** | The material does not cover it. The distribution stays empty, generation uses the default above, and the result lists which defaults were used |
| **Typed by operator** | You changed this dimension's shares, or it had no evidence and you filled it in |

**A dimension with no evidence is never invented.** That is the constraint the whole pipeline exists to keep: once it is written into a resident, an invented distribution looks exactly like a researched one, so the honest move is to leave it empty and say which default will be used.

### Two conventions you should know

- **Open-ended bands are capped**: `25岁以上` is sampled across 25–80 (80 is the oldest age the seed file accepts); `8000元以上` is sampled across 8000–12800 (top = floor × 1.6). Editing the shares in the panel changes the sampled band with them.
- **A dimension the model calls uncertain is taken back**: if the model both lists a dimension as "no basis" and gives an estimate for it, the system treats it as unknown and empties the shares.

## 4. Review, edit, preview

- Every share can be edited. Free-text and band dimensions get a 「＋」 to add a category; controlled vocabularies (gender, education, enrolment, hukou, marital status) only accept their own labels.
- An edited dimension's label becomes **Typed by operator**. It no longer passes as evidence, and it is not recorded as a model estimate either — and that label survives saving and reloading.
- **保存修改** (Save edits) updates the archived distribution and creates nobody.
- **预览** (Preview) computes who would be created with the same seed and the same sampler, and **writes nothing**. The people in the preview are the people that appear after you press generate.
- The **seed** decides the whole batch; the same distribution with the same seed always yields the same people. Changing one dimension's shares does not reshuffle everybody's income — each dimension of each resident draws from its own sub-stream.

## 5. Generating into the running world

After pressing **生成到当前世界** (the panel allows up to 200):

1. every resident's structural fields and narrative are sampled from the distribution;
2. each one goes through `residents.create_agent`, appending to the active world's state CSV and profile Markdown;
3. the batch is recorded in the archive: size, seed, the ids created, how many failed, which defaults were used.

The result page lists every new resident's id and two things you need to know about:

- **Not created**: one resident failed (most often an education/age conflict) while the rest landed normally; each failure states its reason;
- **Enrolment repairs**: a sampled combination such as "本科 graduate, aged 19" does not pass the education rules, so it is repaired (the completed degree becomes the prerequisite of the enrolled stage, and the age is raised to the youngest workable value when needed — both the before and the after are written into the result). Repairs are counted, not silent.

Afterwards Agent Studio reloads the resident list and jumps to the first new resident.

## 6. Optional: let a model write each narrative

Tick **「用模型逐人撰写叙事」** and each resident gets one model call after creation, with the structural facts locked: the model writes only personality / daily life / values / motivations / concerns / social context / behavioural tendencies / way of speaking, and an answer that contradicts a structural fact is rejected. This reuses the logic behind Agent Studio's 「＋ AI 生成画像」.

The price is **N residents = N calls**. Unticked, the whole batch costs zero model calls: narratives come from the group's phrase pools plus templates keyed on the resident's own attributes.

## 7. Archive and audit

```
<the active world's output root>/cohorts/<cohort id>/
├── cohort.json      the distribution (what the panel re-opens)
├── research.md      the raw material, verbatim, with every source URL
├── generated.json   one record per batch: size, seed, resident ids, failures, defaults, repairs
└── owner.json       who researched it (used for visibility when accounts are on)
```

"Where did 92% male come from" has to be answerable with a URL rather than a model's recollection — that is what `research.md` is kept for, and it is also what makes a re-research diffable against the old one.

Deleting the archive (panel or `POST /api/cohort/delete`) removes those four files only; **residents already created are untouched**.

## 8. API

| Method | Path | What it does |
| --- | --- | --- |
| POST | `/api/cohort/research` | Start the research job (202 + `job_id`); `description` (required), `group`, `region`, `keywords`, `provider` |
| GET | `/api/cohort/jobs/{job_id}` | Poll progress and result |
| GET | `/api/cohort/list` | Researched cohorts plus the distribution schema and defaults |
| GET | `/api/cohort/detail/{cohort_id}` | One cohort's distribution, sources and generation history |
| POST | `/api/cohort/preview` | Preview (at most 10), nothing written |
| POST | `/api/cohort/save` | Save edited shares only |
| POST | `/api/cohort/generate` | Start the generation job (202 + `job_id`); `cohort_id`, `size`, `seed`, `enrich`, `distribution`, `provider` |
| POST | `/api/cohort/delete` | Delete the archive |

`research` / `save` / `generate` write inside the active world's own directory, so they are **world writes**: with accounts on, only that world's owner may call them (an admin in the shared default world). `preview` writes nothing and any member may call it.

## 9. Limits

- **Research is not a census.** Most material is platform reports, surveys or press coverage, and the sample is often "respondents among practitioners". The distribution's `boundaries` are shown in the panel — read them together with the sources.
- **Dimensions are sampled independently.** Unless the material itself gives a joint distribution, age and income are each drawn from their own shares; if income is unrelated to age in your distribution, it stays unrelated in the sample.
- **The industry field can be empty.** When a job title contains none of the keywords the economy module recognises (`JOB_INDUSTRY_MAP`), `industry` is left empty and downstream code re-derives it from the job text.
- **Generation changes the running world.** Residents are appended, never overwritten, but the state CSV and the profile file are rewritten. Preview a large batch first.
- **A failed search does not fall back to a guess.** One dead engine costs one facet; with no material at all the job fails rather than shipping an empty distribution as if it were a result.
