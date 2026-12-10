# GAWorld Docs Index (English)

> **This is the one entry point to every GAWorld document.** Find what you need by
> *what you want to do*, not by file name.
>
> 中文版：[文档索引](README.en.md) ｜ English: this page ｜ [中文完整使用指南](guides/PROJECT_GUIDE.zh-CN.md) ｜ [English guide](guides/PROJECT_GUIDE.en.md)
>
> Layout: `guides/` tutorials · `design/` design & architecture · `reference/` reference ·
> `research/` research methods · `dev/` development & testing · `ops/` operations ·
> `integrations/` external systems · `archive/` historical archive.

---

## Status legend

| Mark | Meaning | Can I follow it? |
| --- | --- | --- |
| ✅ | **Available** — implemented and runnable | Yes, follow it as written |
| 🚧 | **Design settled, not implemented** — the document describes a decided design; the code does not exist yet | Read the design, do not try to configure it |
| 📋 | **Planned / awaiting review** — a diagnosis, a breakdown or an implementation plan; no code touched yet | Background reading only |
| 🗄 | **Archived** — a one-off record (merge report, audit snapshot, weekly report) | For history only; it may be out of date |

### Which documents are in English?

Thirteen documents are currently written in English:

- this index
- [`README.en.md`](../README.en.md) — the repository front page
- [`PROJECT_GUIDE.en.md`](guides/PROJECT_GUIDE.en.md) — the complete usage guide
- the ten core tutorials, each with a Chinese original beside it:
  [Complete Tutorial](guides/TUTORIAL.en.md) ·
  [Cities](guides/CITY_TUTORIAL.en.md) ·
  [Parallel Worlds](guides/PARALLEL_WORLDS_TUTORIAL.en.md) ·
  [Research Workbench](guides/RESEARCH_WORKBENCH_TUTORIAL.en.md) ·
  [Playground](guides/PLAYGROUND_TUTORIAL.en.md) ·
  [Group Simulation](guides/GROUP_SIMULATION_TUTORIAL.en.md) ·
  [Group Interview](guides/GROUP_INTERVIEW_TUTORIAL.en.md) ·
  [External Systems](guides/EXTERNAL_SYSTEMS_TUTORIAL.en.md) ·
  [API Reference](reference/API_REFERENCE.en.md) ·
  [Plugin Authoring](dev/PLUGIN_AUTHORING.en.md)

Every other document is Chinese. The [English guide](guides/PROJECT_GUIDE.en.md) annotates each
linked document with `(in Chinese; …)` and summarises what it covers, so an English reader
can find the right document before opening a page they cannot read. The dashboard's
documentation panel does the same: every entry carries an English title and summary over
the Chinese original.

---

## Find docs by what you want to do

### I am new here and want a first run

| Step | Document | What it covers |
| --- | --- | --- |
| 1 | [Complete Tutorial](guides/TUTORIAL.en.md) | Install, configure an LLM, run a first simulation (sections 1–3 are the quickstart) |
| 2 | [Feature Catalogue](FEATURES.md) | What the system can do — 109 features, one line each |
| 3 | [Feature Map (HTML)](FEATURE_MAP.html) | The same catalogue as a collapsible three-level map, regrouped by *user × capability* |
| 4 | [Full English Guide](guides/PROJECT_GUIDE.en.md) / [中文完整使用指南](guides/PROJECT_GUIDE.zh-CN.md) | The long-form guide in both languages |

### I want to do research

| I want to | Document |
| --- | --- |
| Turn a paper into a runnable study | [Research Workbench](guides/RESEARCH_WORKBENCH_TUTORIAL.en.md) |
| Run the same people through a different world and see how history forks | [Parallel Worlds](guides/PARALLEL_WORLDS_TUTORIAL.en.md) |
| Use residents as subjects in classic paradigms | [Classic Experiments](guides/CLASSIC_EXPERIMENTS.md) |
| Ask one question set to many residents across cities | [Group Interview](guides/GROUP_INTERVIEW_TUTORIAL.en.md) · [Group Simulation](guides/GROUP_SIMULATION_TUTORIAL.en.md) |
| Simulate hundreds of people without burning LLM budget | [Group Simulation](guides/GROUP_SIMULATION_TUTORIAL.en.md) (the zero-LLM-cost path) |
| Test whether residents behave like real people | [HumanLike Bench](guides/HUMANLIKE_BENCH_TUTORIAL.md) 🚧 |
| Use the workbench with a regular account | [Research Workbench Access](guides/RESEARCH_MEMBER_ACCESS.md) |
| Run a demand-estimation prompt experiment | [Demand Experiment](research/DEMAND_EXPERIMENT.md) |
| Test when speech tendencies transfer and recover | [Paired social speech experiments (in Chinese)](research/IMPLICIT_LEARNING.md) |
| Follow a resident’s invention through two trials | [Community tool cabinet and three paired creativity conditions (in Chinese)](research/RESIDENT_CREATIVITY.md) |

Send sourced knowledge to residents in one or more cities. [City tutorial](guides/CITY_TUTORIAL.en.md#send-knowledge-to-residents)

### I want to plug in a subsystem

| Subsystem | Document | Kind |
| --- | --- | --- |
| Group cities by country and compare benefit payments | [Country membership and governance](guides/CITY_TUTORIAL.en.md#country-membership-and-governance) | Tutorial |
| Manage references for residents to retrieve | [City and country libraries](guides/CITY_TUTORIAL.en.md#city-and-country-libraries) | Tutorial |
| Cities and maps | [Cities](guides/CITY_TUTORIAL.en.md) · [Map Modes](design/MAP_MODES.md) | Tutorial / design |
| Families and households | [Family Design](design/FAMILY_DESIGN.md) | Design |
| Social network | [Social Network Tutorial](guides/SOCIAL_NETWORK_TUTORIAL.md) · [Design](design/SOCIAL_NETWORK_DESIGN.md) | Tutorial / design |
| Skills | [Skill System](design/SKILL_SYSTEM.md) | Design + usage |
| Explore how residents pursue unpaid wages | [City Legal System Design](design/LEGAL_SYSTEM.md) (in Chinese) | 📋 Planned |
| Public media (TV / newspaper / radio) | [Public Media Design](design/PUBLIC_MEDIA_DESIGN.md) (in Chinese) | Design |
| Real work tasks | [Usage](guides/REAL_WORK_USAGE.md) · [Design](design/REAL_WORK_DESIGN.md) | Tutorial / design |
| Persistent organizations and organization intelligence | [Organizations](guides/ORGANIZATIONS_TUTORIAL.md) · [Organization Intelligence](guides/ORGANIZATION_INTELLIGENCE_TUTORIAL.md) | Tutorial |
| External systems (money / environment / outward services) | [External Systems](guides/EXTERNAL_SYSTEMS_TUTORIAL.en.md) | Tutorial |
| Run school admissions and verify university graduation | [Running schools and universities](guides/SCHOOL_SYSTEM.en.md) · [中文](guides/SCHOOL_SYSTEM.md) | Tutorial |
| Build background scenarios, compare custom daily indicators or bus service, and interview residents | [Background resident scenario editor](design/BACKGROUND_POPULATION.md) (Chinese) | Available |
| Track a resident from birth to death | [Resident lifecycle design and usage](design/RESIDENT_LIFECYCLE.md) (Chinese) | Available |
| Follow residents through school and university | [City education system design](design/EDUCATION_SYSTEM.md) (Chinese) | ✅ Available |
| Population and education background | [Population & Education](guides/POPULATION_EDUCATION_TUTORIAL.md) | Tutorial |
| Distil a real person into a resident | [Persona Distillation](guides/PERSONA_DISTILL_TUTORIAL.md) | Tutorial |
| Generate a whole group of residents from one description | [Generate from a group](guides/COHORT_TUTORIAL.en.md) · [中文](guides/COHORT_TUTORIAL.md) | Tutorial |
| Import residents in bulk | [Bulk Import](guides/BULK_IMPORT_TUTORIAL.md) · [Enterprise Pack](guides/ENTERPRISE_PACK_TUTORIAL.md) | Tutorial |

### I want to play / take part

| I want to | Document |
| --- | --- |
| Play a round with a city's agents | [Playground](guides/PLAYGROUND_TUTORIAL.en.md) (14 games) |
| See what the Playground contains | [Games Overview](guides/GAMES_OVERVIEW.md) |
| Run a benchmark and rank residents | [Agent Arena](guides/ARENA_TUTORIAL.md) |
| Share my workspace | [Community](guides/COMMUNITY.md) |

### I want to change the code

| I want to | Document |
| --- | --- |
| Add a new subsystem | [Plugin Authoring Guide](dev/PLUGIN_AUTHORING.en.md) ✅ |
| See how the code is organised | [Project Structure](reference/PROJECT_STRUCTURE.md) |
| Verify the resident lifecycle | [Birth, death and settlement implementation plan](dev/2026-12-04-resident-lifecycle.md) (Chinese) |
| Implement and verify the city education system | [Schools and universities implementation plan](dev/2026-12-03-education-implementation.md) (Chinese) |
| Write tests / know what to test | [Test Cases](dev/TEST_CASES.md) |
| Work on the mobile digital twin | [Mobile Digital Twin](dev/TWIN_MOBILE.md) |
| Let a phone compute resident decisions | [Mobile Agent Compute Design](design/MOBILE_AGENT_COMPUTE.md) (in Chinese) |
| Run and verify offline HBE experiments | [HBE P1 Guide](dev/HBE_OFFLINE_FOUNDATION.md) ✅ · [Acceptance Record](archive/2026-11-24-hbe-p1-acceptance.md) 🗄 (in Chinese) |
| Use HBE needs dynamics and bounded model choices | [HBE P2 Guide and Evidence](dev/HBE_P2.md) ✅ · [Implementation Plan](dev/2026-11-26-hbe-p2-implementation.md) (in Chinese) |
| Run paired HBE household and community experiments | [P3 guide and evidence](dev/HBE_P3.md) ✅ (in Chinese) |
| Run the HBE diary calibration and benchmark | [P4 guide and evidence](dev/HBE_P4.md) ✅ (in Chinese) |
| Inspect resident decisions and actual activities in the console | [HBE results guide](guides/HBE_RESULTS.en.md) ✅ |
| Close the physical-environment perception gap | [Gap Analysis](design/physical_env_perception_analysis.md) · [Changelog](dev/physical_env_perception_changelog.md) |
| Refactor the main loop (diagnosis + phased plan) | [Refactor Plan](dev/REFACTOR_PLAN.md) 📋 |
| Split up `run_simulation` | [Extraction Plan](dev/RUN_SIMULATION_EXTRACTION_PLAN.md) 📋 |

### I want to deploy or operate

| I want to | Document |
| --- | --- |
| Deploy to my own server | [Server Deployment](ops/SERVER_DEPLOYMENT.md) ✅ |
| Plug in external API tokens | [API Token Integration](integrations/API_TOKEN_INTEGRATION.md) ✅ |
| Use my own model and key | [Model Providers](reference/MODEL_PROVIDERS.md) ✅ |
| Run a distributed multi-machine relay | [Distributed Social Mode](integrations/DISTRIBUTED_SOCIAL_MODE.md) ✅ |
| Look up an HTTP endpoint | [API Reference](reference/API_REFERENCE.en.md) |
| Understand the checkpoint storage layout | [Checkpoints](reference/CHECKPOINTS.md) |

### I want to bring an external system in

| System | Document |
| --- | --- |
| FOS AI Scientist | [FOS Integration](integrations/FOS_Integration.md) ✅ |
| OpenClaw Agent | [OpenClaw Integration](integrations/OPENCLAW_INTEGRATION.md) ✅ |

---

## Directory layout

| Directory | Holds | Count |
| --- | --- | --- |
| [`guides/`](guides) | Usage tutorials: read these when you are about to do something | 24 |
| [`design/`](design) | Subsystem design and architecture: read these to learn *why* it works this way | 11 |
| [`reference/`](reference) | Reference manual: interfaces, configuration, code structure | 4 |
| [`research/`](research) | Research methods and experimental design | 3 |
| [`dev/`](dev) | Development, testing and implementation plans | 7 |
| [`ops/`](ops) | Deployment and operations | 1 |
| [`integrations/`](integrations) | Wiring to external systems | 4 |
| [`archive/`](archive) | Historical archive: one-off records, not guaranteed current | 14 |

### The three machine-read files at the root

These stay at the root of `docs/` because code and scripts read them by a fixed path:

| File | Who reads it | Hand-editable? |
| --- | --- | --- |
| [`FEATURES.md`](FEATURES.md) | `CATALOGUE_PATH` in `gaworld/research/workbench.py`; the workbench re-reads it on every analysis | Yes — run `pytest tests/test_feature_registry.py` afterwards |
| [`features.toml`](features.toml) | The feature registry; `scripts/build_feature_map.py` generates the file below from it | Yes — run `python scripts/build_feature_map.py` afterwards |
| [`FEATURE_MAP.html`](FEATURE_MAP.html) | The generated artefact of the above | **No** — the test fails if you edit it |

### Other self-contained document sets

| Directory | What it is | Start at |
| --- | --- | --- |
| [`handbook/`](handbook) | GAWorld handbook (a 27-chapter course) | `handbook/handbook.md` |
| [`textbook/`](../textbook) | Companion textbook (its own workspace, with its own MANIFEST / STATUS) | `textbook/README.md` |
| [`proposals/`](proposals) | Proposals: the design argument written before a subsystem starts | Named by date |
| [`reports/`](reports) | Verification reports: what was actually measured after a proposal landed | Named by date |
| [`plans/`](plans) · [`superpowers/`](superpowers) | Implementation plans and specs | Named by date |

---

## Every document, by status

### `guides/` — tutorials

| Document | In one line | Status | Updated |
| --- | --- | --- | --- |
| [TUTORIAL.md](guides/TUTORIAL.md) | The complete tutorial: install → configure an LLM → run → core concepts | ✅ | 2026-10-05 |
| [TUTORIAL.en.md](guides/TUTORIAL.en.md) | Tutorial (English edition) | ✅ | 2026-10-05 |
| [PROJECT_GUIDE.en.md](guides/PROJECT_GUIDE.en.md) | The complete guide, in English | ✅ | 2026-10-13 |
| [PROJECT_GUIDE.zh-CN.md](guides/PROJECT_GUIDE.zh-CN.md) | The complete guide, in Chinese | ✅ | 2026-10-13 |
| [CITY_TUTORIAL.md](guides/CITY_TUTORIAL.md) | Build a city and prepare real streets for commuting and replay | ✅ | 2026-12-04 |
| [CITY_TUTORIAL.en.md](guides/CITY_TUTORIAL.en.md) | Cities (English edition) | ✅ | 2026-12-04 |
| [RESEARCH_WORKBENCH_TUTORIAL.md](guides/RESEARCH_WORKBENCH_TUTORIAL.md) | Paper → pre-registered protocol → parallel worlds → code-scored results, plus paired economic policy experiments | ✅ | 2026-12-02 |
| [RESEARCH_WORKBENCH_TUTORIAL.en.md](guides/RESEARCH_WORKBENCH_TUTORIAL.en.md) | Research Workbench (English edition) | ✅ | 2026-12-02 |
| [PARALLEL_WORLDS_TUTORIAL.md](guides/PARALLEL_WORLDS_TUTORIAL.md) | Counterfactual inference: ATE, bootstrap CI, placebo controls, office tool rollout, municipal counter hours and paired resident records | ✅ | 2026-12-08 |
| [PARALLEL_WORLDS_TUTORIAL.en.md](guides/PARALLEL_WORLDS_TUTORIAL.en.md) | Parallel Worlds (English edition), office tool rollout, municipal counter hours and paired resident records | ✅ | 2026-12-08 |
| [PLAYGROUND_TUTORIAL.md](guides/PLAYGROUND_TUTORIAL.md) | The Playground: how each of the 14 games runs, how it is scored, its API | ✅ | 2026-11-11 |
| [PLAYGROUND_TUTORIAL.en.md](guides/PLAYGROUND_TUTORIAL.en.md) | Playground (English edition) | ✅ | 2026-11-11 |
| [GAMES_OVERVIEW.md](guides/GAMES_OVERVIEW.md) | Playground catalogue: grouped by play family, reverse-indexed by research question | ✅ | 2026-10-17 |
| [EXTERNAL_SYSTEMS_TUTORIAL.md](guides/EXTERNAL_SYSTEMS_TUTORIAL.md) | Money system, external environment, outward services: observe and edit | ✅ | 2026-10-17 |
| [EXTERNAL_SYSTEMS_TUTORIAL.en.md](guides/EXTERNAL_SYSTEMS_TUTORIAL.en.md) | External Systems (English edition) | ✅ | 2026-10-17 |
| [CLASSIC_EXPERIMENTS.md](guides/CLASSIC_EXPERIMENTS.md) | Classic paradigms with residents as subjects | ✅ | 2026-10-05 |
| [GROUP_SIMULATION_TUTORIAL.md](guides/GROUP_SIMULATION_TUTORIAL.md) | Synthesise a town → simulate it as cohorts → check what the approximation can answer (zero LLM cost) | ✅ | 2026-10-10 |
| [GROUP_SIMULATION_TUTORIAL.en.md](guides/GROUP_SIMULATION_TUTORIAL.en.md) | Group Simulation (English edition) | ✅ | 2026-10-10 |
| [GROUP_INTERVIEW_TUTORIAL.md](guides/GROUP_INTERVIEW_TUTORIAL.md) | Ask one question set to residents across cities and aggregate the answers | ✅ | 2026-09-26 |
| [GROUP_INTERVIEW_TUTORIAL.en.md](guides/GROUP_INTERVIEW_TUTORIAL.en.md) | Group Interview (English edition) | ✅ | 2026-09-26 |
| [ORGANIZATION_INTELLIGENCE_TUTORIAL.md](guides/ORGANIZATION_INTELLIGENCE_TUTORIAL.md) | Compare ways of organising and use them for collaborative tasks | ✅ | 2026-11-09 |
| [ORGANIZATIONS_TUTORIAL.md](guides/ORGANIZATIONS_TUTORIAL.md) | Persistent organizations: community funding and enterprise hiring | ✅ | 2026-10-05 |
| [PERSONA_DISTILL_TUTORIAL.md](guides/PERSONA_DISTILL_TUTORIAL.md) | A name or a URL → a sourced portrait → a resident in the city | ✅ | 2026-10-22 |
| [COHORT_TUTORIAL.md](guides/COHORT_TUTORIAL.md) | One sentence about a group → a researched distribution with its basis → a batch of residents | ✅ | 2026-12-05 |
| [COHORT_TUTORIAL.en.md](guides/COHORT_TUTORIAL.en.md) | Generate from a group (English edition) | ✅ | 2026-12-05 |
| [SOCIAL_NETWORK_TUTORIAL.md](guides/SOCIAL_NETWORK_TUTORIAL.md) | Off-stage acquaintances: family, partners, friends, classmates, colleagues | ✅ | 2026-09-26 |
| [ENTERPRISE_PACK_TUTORIAL.md](guides/ENTERPRISE_PACK_TUTORIAL.md) | Anonymise enterprise user data → a multi-agent pack (zip download) | ✅ | 2026-10-02 |
| [BULK_IMPORT_TUTORIAL.md](guides/BULK_IMPORT_TUTORIAL.md) | Turn an external user table into residents in bulk | ✅ | 2026-09-26 |
| [ARENA_TUTORIAL.md](guides/ARENA_TUTORIAL.md) | Run a benchmark: rank residents, keep the Top-K, eliminate the rest | ✅ | 2026-09-26 |
| [COMMUNITY.md](guides/COMMUNITY.md) | The public research community and personal workspaces | ✅ | 2026-10-24 |
| [RESEARCH_MEMBER_ACCESS.md](guides/RESEARCH_MEMBER_ACCESS.md) | Permissions for using the workbench with a regular account | ✅ | 2026-10-15 |
| [POPULATION_EDUCATION_TUTORIAL.md](guides/POPULATION_EDUCATION_TUTORIAL.md) | Education background, the university-student sample, study entry conditions | ✅ | 2026-11-11 |
| [REAL_WORK_USAGE.md](guides/REAL_WORK_USAGE.md) | Real work tasks: which switch to flip, where the artefacts land | ✅ | 2026-05-25 |
| [HUMANLIKE_BENCH_TUTORIAL.md](guides/HUMANLIKE_BENCH_TUTORIAL.md) | The human-similarity benchmark: measuring whether residents behave like people | 🚧 | 2026-11-22 |

### `design/` — design and architecture

| Document | In one line | Status | Updated |
| --- | --- | --- | --- |
| [EDUCATION_SYSTEM.md](design/EDUCATION_SYSTEM.md) | School enrollment, university admissions, internships and graduation (in Chinese) | ✅ | 2026-12-03 |
| [LEGAL_SYSTEM.md](design/LEGAL_SYSTEM.md) | Resident claims, wage disputes and repayment tracking (in Chinese) | 📋 | 2026-12-03 |
| [PUBLIC_MEDIA_DESIGN.md](design/PUBLIC_MEDIA_DESIGN.md) | The public-media layer: television, newspaper, radio and city-wide messages (in Chinese) | ✅ | 2026-12-02 |
| [MOBILE_AGENT_COMPUTE.md](design/MOBILE_AGENT_COMPUTE.md) | Mobile resident computation, server handoff and synchronization (in Chinese) | ✅ | 2026-11-28 |
| [FAMILY_DESIGN.md](design/FAMILY_DESIGN.md) | The family and household subsystem: household shapes, ties, duties, finances | ✅ | 2026-10-05 |
| [GROUP_AGENT_DESIGN.md](design/GROUP_AGENT_DESIGN.md) | Group simulation: the zero-mean coupling between the cohort layer and the social graph | ✅ | 2026-10-05 |
| [SOCIAL_NETWORK_DESIGN.md](design/SOCIAL_NETWORK_DESIGN.md) | The implementation plan for the social network extension | ✅ | 2026-09-26 |
| [SKILL_SYSTEM.md](design/SKILL_SYSTEM.md) | Small reusable, rearrangeable skills: a global library plus skills residents distill themselves | ✅ | 2026-10-17 |
| [MAP_MODES.md](design/MAP_MODES.md) | Virtual maps versus real maps | ✅ | 2026-09-15 |
| [physical_env_perception_analysis.md](design/physical_env_perception_analysis.md) | Gap analysis for physical environment perception | ✅ | 2026-06-04 |
| [REAL_WORK_DESIGN.md](design/REAL_WORK_DESIGN.md) | The implementation design behind real work tasks | ✅ | 2026-05-12 |

### `reference/` — reference manual

| Document | In one line | Status | Updated |
| --- | --- | --- | --- |
| [API_REFERENCE.md](reference/API_REFERENCE.md) | Request and response conventions for every HTTP endpoint | ✅ | 2026-11-09 |
| [API_REFERENCE.en.md](reference/API_REFERENCE.en.md) | API Reference (English edition) | ✅ | 2026-11-09 |
| [MODEL_PROVIDERS.md](reference/MODEL_PROVIDERS.md) | Choosing a model and using your own API key | ✅ | 2026-10-09 |
| [PROJECT_STRUCTURE.md](reference/PROJECT_STRUCTURE.md) | How the code is laid out, and where the kernel / plugin boundary is | ✅ | 2026-10-10 |
| [CHECKPOINTS.md](reference/CHECKPOINTS.md) | The storage layout for day-boundary checkpoints | ✅ | 2026-10-14 |

### `research/` · `dev/` · `ops/` · `integrations/`

| Document | In one line | Status | Updated |
| --- | --- | --- | --- |
| [research/DEMAND_EXPERIMENT.md](research/DEMAND_EXPERIMENT.md) | The demand-estimation prompt experiment | ✅ | 2026-09-15 |
| [research/IMPLICIT_LEARNING.md](research/IMPLICIT_LEARNING.md) | Social speech, context transfer and recovery from interruptions | ✅ | 2026-12-04 |
| [research/RESIDENT_CREATIVITY.md](research/RESIDENT_CREATIVITY.md) | Resident invention, cabinet trials and three paired conditions | ✅ | 2026-12-10 |
| [dev/PLUGIN_AUTHORING.md](dev/PLUGIN_AUTHORING.md) | Writing a `gaworld.kernel.Plugin` subclass | ✅ | 2026-11-16 |
| [PLUGIN_AUTHORING.en.md](dev/PLUGIN_AUTHORING.en.md) | Plugin Authoring (English edition) | ✅ | 2026-11-16 |
| [dev/TEST_CASES.md](dev/TEST_CASES.md) | Test case design: what the core suite and the full suite each cover | ✅ | 2026-10-17 |
| [dev/TWIN_MOBILE.md](dev/TWIN_MOBILE.md) | The mobile digital twin: your real location driving your own agent | ✅ | 2026-09-17 |
| [dev/HBE_OFFLINE_FOUNDATION.md](dev/HBE_OFFLINE_FOUNDATION.md) | HBE P1 offline execution, recovery and acceptance | ✅ | 2026-11-26 |
| [dev/HBE_P2.md](dev/HBE_P2.md) | P2 dynamics, routing, model budgets and evidence boundaries | ✅ | 2026-11-26 |
| [dev/HBE_P3.md](dev/HBE_P3.md) | Multi-party consent, council notices and household grant experiments | ✅ | 2026-11-28 |
| [dev/HBE_P4.md](dev/HBE_P4.md) | Time-diary preparation, held-out calibration and a five-seed benchmark | ✅ | 2026-11-30 |
| [guides/HBE_RESULTS.en.md](guides/HBE_RESULTS.en.md) | HBE console results and offline reproduction | ✅ | 2026-11-30 |
| [dev/2026-11-26-hbe-p2-implementation.md](dev/2026-11-26-hbe-p2-implementation.md) | P2 implementation and acceptance progress | 🚧 | 2026-11-26 |
| [dev/physical_env_perception_changelog.md](dev/physical_env_perception_changelog.md) | What changed in physical environment perception, P0–P4 plus persistence | ✅ | 2026-06-04 |
| [dev/REFACTOR_PLAN.md](dev/REFACTOR_PLAN.md) | Diagnosis and phased plan for refactoring the main loop | 📋 | 2026-10-10 |
| [dev/RUN_SIMULATION_EXTRACTION_PLAN.md](dev/RUN_SIMULATION_EXTRACTION_PLAN.md) | The plan to break up `run_simulation` | 📋 | 2026-10-10 |
| [ops/SERVER_DEPLOYMENT.md](ops/SERVER_DEPLOYMENT.md) | Server deployment and the automated deployment CLI | ✅ | 2026-11-04 |
| [integrations/API_TOKEN_INTEGRATION.md](integrations/API_TOKEN_INTEGRATION.md) | Bringing in external API tokens | ✅ | 2026-11-16 |
| [integrations/FOS_Integration.md](integrations/FOS_Integration.md) | FOS AI Scientist integration | ✅ | 2026-11-02 |
| [integrations/OPENCLAW_INTEGRATION.md](integrations/OPENCLAW_INTEGRATION.md) | OpenClaw Agent integration | ✅ | 2026-05-12 |
| [integrations/DISTRIBUTED_SOCIAL_MODE.md](integrations/DISTRIBUTED_SOCIAL_MODE.md) | The distributed multi-machine relay | ✅ | 2026-05-23 |

### `archive/` — historical archive

One-off records, not guaranteed current. They are kept to trace decisions, not as a basis for current work.

| Document | What it is | Archived |
| --- | --- | --- |
| [DEV_MAIN_MERGE_REVIEW_2026-10-07.md](archive/DEV_MAIN_MERGE_REVIEW_2026-10-07.md) | Dev → main merge review and release notes | 2026-10-07 |
| [MERGE_LATEST_DEV_REPORT_2026-09-04.md](archive/MERGE_LATEST_DEV_REPORT_2026-09-04.md) | Dev merge report | 2026-09-04 |
| [PUBLIC_DEPLOYMENT_HANDOFF_2026-09-17.md](archive/PUBLIC_DEPLOYMENT_HANDOFF_2026-09-17.md) | Public-network access and acceptance handoff | 2026-09-17 |
| [TWIN_DEPLOYMENT_2026-09-16.md](archive/TWIN_DEPLOYMENT_2026-09-16.md) | Mobile digital twin deployment and test record | 2026-09-17 |
| [WEEKLY_REPORT_2026-09-06.md](archive/WEEKLY_REPORT_2026-09-06.md) | Project weekly report | 2026-09-17 |
| [PHASE4_AUDIT.md](archive/PHASE4_AUDIT.md) | Phase 4 robustness audit | 2026-05-24 |
| [REFACTOR_BASELINE.md](archive/REFACTOR_BASELINE.md) | Refactor phase 0 baseline snapshot | 2026-05-24 |
| [EXPERIMENTS_REPORT.md](archive/EXPERIMENTS_REPORT.md) | The simulation experiment report of the 2026-06-06 run | 2026-06-13 |
| [ideas.md](archive/ideas.md) | Research direction brainstorm | 2026-05-16 |
| [TUTORIAL_v1.md](archive/TUTORIAL_v1.md) | Tutorial v1 (superseded by and folded into [TUTORIAL.md](guides/TUTORIAL.md)) | 2026-09-26 |
| [session-notes/](archive/session-notes) | Four planning leftovers and session notes from the repository root: a findings / progress / plan set for the personal-growth system, plus a local run record | 2026-07-04 |

---

## Maintenance conventions

1. **New documents go into a category directory**, never flat in the root of `docs/`. The root
   keeps only the three machine-read files: `FEATURES.md` / `features.toml` / `FEATURE_MAP.html`.
2. **One-off records** (merge reports, audit snapshots, weekly reports, handoffs) go into
   `archive/`, with the date written into the document.
3. **Status is stated at the top of the document**: a single line under the title reading
   `> 类型 ｜ 状态 ｜ 更新日期`, using one of the four marks above.
4. **When the feature catalogue changes**, re-run the test: `pytest tests/test_feature_registry.py`.
5. **When a path in this index changes**, update the documentation entry points in
   `../README.md` and `../README.en.md` as well.
6. **When you move a document**, use `git mv` and fix every reference in the same change
   (relative links in Markdown, `docs/...` strings in code, the `doc` field in
   `../docs/features.toml`, and the documentation panel manifest at
   `site/dashboard/docs.js`). Then run `python scripts/check_doc_links.py` to check for
   broken links.
7. **This index has an English twin** at `docs/README.en.md`. When you add, move or retire a
   document, update both.
