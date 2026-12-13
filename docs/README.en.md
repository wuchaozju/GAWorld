# GAWorld Docs Index (English)
> **Type**: Index ｜ **Status**: ✅ Available ｜ **Updated**: 2026-12-13 ｜ [Docs index](#find-docs-by-what-you-want-to-do)
> [中文](README.md) | English

## Find docs by what you want to do

[Research](#i-want-to-do-research) · [Cities and residents](#i-want-to-plug-in-a-subsystem) · [Games](#i-want-to-play--take-part) · [Development](#i-want-to-change-the-code) · [Deployment](#i-want-to-deploy-or-operate) · [Integrations](#i-want-to-bring-an-external-system-in) · [English editions](#which-documents-are-in-english) · [Status](#every-document-by-status)

### I am new here and want a first run

| Goal | Where to start |
| --- | --- |
| Try GAWorld without a model | Follow the [complete tutorial](guides/TUTORIAL.en.md) to install dependencies. Run one day for 50 residents with `--no-llm` and check for zero model calls. |
| Follow residents through a day | In a practice world, [test your model](guides/TUTORIAL.en.md#23-llm-configuration-required), [run one day for two residents](guides/TUTORIAL.en.md#3-complete-your-first-simulation-in-5-minutes) and inspect the [output files](guides/TUTORIAL.en.md#15-output-file-map). |
| Build a city | [Create a city from a place name](guides/CITY_TUTORIAL.en.md#1-get-started-in-five-minutes), then [switch to it](guides/CITY_TUTORIAL.en.md#4-switching-the-current-city). Check the city and resident list before running a simulation. |
| Ask residents about their choices | [Interview one resident](guides/GROUP_INTERVIEW_TUTORIAL.en.md#0-how-it-differs-from-an-individual-interview) in Agent Studio and follow up, or [send a questionnaire to a group](guides/GROUP_INTERVIEW_TUTORIAL.en.md#1-get-it-running-in-three-minutes). |
| Troubleshoot a run or find a command | Check the [FAQ](guides/TUTORIAL.en.md#16-frequently-asked-questions), [models and keys](reference/MODEL_PROVIDERS.md) (Chinese) and [command reference](guides/TUTORIAL.en.md#17-command-quick-reference). |

For an overview, read [What is GAWorld?](guides/TUTORIAL.en.md#1-what-is-gaworld) or the [full guide](guides/PROJECT_GUIDE.en.md). The [feature map](FEATURE_MAP.html) and [feature catalogue](FEATURES.md) cover the available tools in Chinese.

### I want to do research

[Choose a workbench tool](guides/RESEARCH_WORKBENCH_TUTORIAL.en.md#choose-a-tool-from-a-research-question) that fits your question. Findings apply to the selected models, simulated residents and scenarios. Claims about real populations or policy effects need independent empirical evidence.

| I want to | Document |
| --- | --- |
| Turn a paper into a repeatable experiment | [From paper to report](guides/RESEARCH_WORKBENCH_TUTORIAL.en.md#2-complete-tutorial-from-a-paper-to-a-report) · [Pre-run checks and cost](guides/RESEARCH_WORKBENCH_TUTORIAL.en.md#5-pre-run-checks-and-cost) |
| Draft a paper from a completed study | [Generate the draft, check the review and download Markdown](guides/RESEARCH_WORKBENCH_TUTORIAL.en.md#21-critical-review-and-automated-paper-writing) |
| Compare the same residents with and without an intervention | [Parallel worlds](guides/PARALLEL_WORLDS_TUTORIAL.en.md) · [Estimate noise with a placebo](guides/PARALLEL_WORLDS_TUTORIAL.en.md#6-run-a-placebo-first-quantify-the-noise-floor) |
| Run a worked example | [Later opening hours](guides/PARALLEL_WORLDS_TUTORIAL.en.md#14-later-opening-hours-at-a-municipal-counter) · [Wage claims](guides/PARALLEL_WORLDS_TUTORIAL.en.md#wage-claims-and-the-direct-link-on-a-payslip) |
| Compare a simulation with published human data | [Survey and experimental fit](guides/RESEARCH_WORKBENCH_TUTORIAL.en.md#15-social-surveyexperimental-fit) |
| Test rules, compare resident teams and reuse a method in Cooperation | [Organizational Intelligence and Governance](guides/ORGANIZATION_INTELLIGENCE_TUTORIAL.en.md) · [25 rule experiments](guides/RESEARCH_WORKBENCH_TUTORIAL.en.md#multi-agent-governance) |
| Repeat a study across models, cities or seeds | [Plan and budget a batch](guides/RESEARCH_WORKBENCH_TUTORIAL.en.md#multi-model-multi-city-and-repeated-experiment-batches) · [Find past records](guides/RESEARCH_WORKBENCH_TUTORIAL.en.md#find-past-records) |
| Run classic experiments with simulated residents | [Classic experiments](guides/CLASSIC_EXPERIMENTS.md) |
| Compare answers to the same questions across cities | [Group interviews](guides/GROUP_INTERVIEW_TUTORIAL.en.md) · [Read group statistics](guides/GROUP_INTERVIEW_TUTORIAL.en.md#6-reading-the-results-statistics-and-group-distributions) |
| Check when a group approximation is useful | [Simulate 500 residents](guides/GROUP_SIMULATION_TUTORIAL.en.md#1-five-minute-quick-start) · [Validation](guides/GROUP_SIMULATION_TUTORIAL.en.md#4-validation-gate-is-this-approximation-trustworthy) |
| Test whether residents behave like real people | [HumanLike Bench](guides/HUMANLIKE_BENCH_TUTORIAL.md) 🚧 |
| Use the workbench with a regular account | [Research Workbench Access](guides/RESEARCH_MEMBER_ACCESS.md) |
| Run a demand-estimation prompt experiment | [Demand Experiment](research/DEMAND_EXPERIMENT.md) |
| Test when speech tendencies transfer and recover | [Paired social speech experiments (in Chinese)](research/IMPLICIT_LEARNING.md) |
| Follow a resident’s invention through two trials | [Community tool cabinet and three paired creativity conditions (in Chinese)](research/RESIDENT_CREATIVITY.md) |

### I want to plug in a subsystem

| Subsystem | Document | Kind |
| --- | --- | --- |
| Group cities by country and compare benefit payments | [Country membership and governance](guides/CITY_TUTORIAL.en.md#country-membership-and-governance) | Tutorial |
| Manage references for residents to retrieve | [City and country libraries](guides/CITY_TUTORIAL.en.md#city-and-country-libraries) | Tutorial |
| Cities and maps | [Cities](guides/CITY_TUTORIAL.en.md) · [Map Modes](design/MAP_MODES.md) | Tutorial / design |
| Send material to specific residents, a city or all residents you manage | [Knowledge channel](guides/CITY_TUTORIAL.en.md#send-knowledge-to-residents) | Tutorial |
| Families and households | [Family Design](design/FAMILY_DESIGN.md) | Design |
| Social network | [Social Network Tutorial](guides/SOCIAL_NETWORK_TUTORIAL.md) · [Design](design/SOCIAL_NETWORK_DESIGN.md) | Tutorial / design |
| Skills | [Skill System](design/SKILL_SYSTEM.md) | Design + usage |
| Read the proposed mediation and review process for wage disputes | [City Legal System Design](design/LEGAL_SYSTEM.md) (in Chinese) | 📋 Planned |
| Public media (TV / newspaper / radio) | [Public Media Design](design/PUBLIC_MEDIA_DESIGN.md) (in Chinese) | Design |
| Real work tasks | [Usage](guides/REAL_WORK_USAGE.md) · [Design](design/REAL_WORK_DESIGN.md) | Tutorial / design |
| Manage organizations, universities and TV stations or compare team methods | [Organizations](guides/ORGANIZATIONS_TUTORIAL.md) · [Organizational Intelligence and Governance](guides/ORGANIZATION_INTELLIGENCE_TUTORIAL.en.md) | Tutorial |
| External systems (money / environment / services / government and policy) | [External Systems](guides/EXTERNAL_SYSTEMS_TUTORIAL.en.md) · [Schedule government changes and check policy outcomes and finances](guides/EXTERNAL_SYSTEMS_TUTORIAL.en.md#10-public-sector-panel) | Tutorial |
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
| Play a round with a city's agents | [Playground](guides/PLAYGROUND_TUTORIAL.en.md) |
| See what the Playground contains | [Games Overview](guides/GAMES_OVERVIEW.md) |
| Run a benchmark and rank residents | [Agent Arena](guides/ARENA_TUTORIAL.md) |
| Share my workspace | [Community](guides/COMMUNITY.md) |

### I want to change the code

| I want to | Document |
| --- | --- |
| Add a new subsystem | [Plugin Authoring Guide](dev/PLUGIN_AUTHORING.en.md) ✅ |
| See how the code is organised | [Project Structure](reference/PROJECT_STRUCTURE.md) |
| Verify the resident lifecycle | [Birth, death and settlement implementation plan](dev/2026-12-04-resident-lifecycle.md) (Chinese) |
| Track artificial society features | [Organizations, social mechanisms and research tools](dev/2026-12-13-artificial-society.md) (Chinese) |
| Review how the education system was implemented | [Schools and universities implementation plan](dev/2026-12-03-education-implementation.md) 🗄 (Chinese) |
| Write tests / know what to test | [Test Cases](dev/TEST_CASES.md) |
| Check the readability of docs and interface copy | [Readability tools](dev/PROSE_QUALITY.md) |
| Work on the mobile digital twin | [Mobile Digital Twin](dev/TWIN_MOBILE.md) · [Native iOS app, personal files and activity sync](dev/TWIN_MOBILE.md#原生-ios-app) |
| Let a phone compute resident decisions | [Mobile Agent Compute Design](design/MOBILE_AGENT_COMPUTE.md) (in Chinese) |
| Run and verify offline HBE experiments | [HBE P1 Guide](dev/HBE_OFFLINE_FOUNDATION.md) ✅ · [Acceptance Record](archive/2026-11-24-hbe-p1-acceptance.md) 🗄 (in Chinese) |
| Use HBE needs dynamics and bounded model choices | [HBE P2 Guide and Evidence](dev/HBE_P2.md) ✅ · [Implementation Plan](dev/2026-11-26-hbe-p2-implementation.md) (in Chinese) |
| Run paired HBE household and community experiments | [P3 guide and evidence](dev/HBE_P3.md) ✅ (in Chinese) |
| Run the HBE diary calibration and benchmark | [P4 guide and evidence](dev/HBE_P4.md) ✅ (in Chinese) |
| Inspect resident decisions and actual activities in the console | [HBE results guide](guides/HBE_RESULTS.en.md) ✅ |
| Close the physical-environment perception gap | [Gap Analysis](design/physical_env_perception_analysis.md) · [Changelog](dev/physical_env_perception_changelog.md) |
| Refactor the main loop (diagnosis + phased plan) | [Refactor Plan](dev/REFACTOR_PLAN.md) 📋 |
| Split up `run_simulation` | [Extraction Plan](dev/RUN_SIMULATION_EXTRACTION_PLAN.md) 📋 |
| Move domain logic out of the application layer | [P3 layering plan](dev/P3_LAYERING_PLAN.md) 🚧 |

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

## Status legend

| Status | How to use the document |
| --- | --- |
| ✅ Available | Check the prerequisites and configuration before you start. |
| 🚧 Implementation pending | Read the design. Some steps may be unavailable. |
| 📋 Planned | Use for background. The proposal may change. |
| 🗄 Archived | Use for historical context. Check the current guide for instructions. |

### Which documents are in English?

The [project introduction](../README.en.md), [full guide](guides/PROJECT_GUIDE.en.md) and this index have English editions. For individual topics, choose from the guides below. The file list [by status](#every-document-by-status) shows both languages. English editions use the `.en.md` suffix.

| Topic | English editions |
| --- | --- |
| Start and inspect a run | [Tutorial](guides/TUTORIAL.en.md) · [Behavior engine results](guides/HBE_RESULTS.en.md) |
| Build a population | [Cities](guides/CITY_TUTORIAL.en.md) · [Generate from a group](guides/COHORT_TUTORIAL.en.md) · [Schools](guides/SCHOOL_SYSTEM.en.md) |
| Run a study | [Research workbench](guides/RESEARCH_WORKBENCH_TUTORIAL.en.md) · [Organizational Intelligence and Governance](guides/ORGANIZATION_INTELLIGENCE_TUTORIAL.en.md) · [Parallel worlds](guides/PARALLEL_WORLDS_TUTORIAL.en.md) · [Group simulation](guides/GROUP_SIMULATION_TUTORIAL.en.md) |
| Interact with residents | [Group interviews](guides/GROUP_INTERVIEW_TUTORIAL.en.md) · [Playground](guides/PLAYGROUND_TUTORIAL.en.md) |
| Extend GAWorld | [External systems](guides/EXTERNAL_SYSTEMS_TUTORIAL.en.md) · [API reference](reference/API_REFERENCE.en.md) · [Plugin authoring](dev/PLUGIN_AUTHORING.en.md) |

## Directory layout

| Directory | What to look up |
| --- | --- |
| [`guides/`](guides) | Instructions, examples and common questions |
| [`design/`](design) | Subsystem design and architecture |
| [`reference/`](reference) | Interfaces, configuration and code structure |
| [`research/`](research) | Research methods and experimental design |
| [`dev/`](dev) | Development, testing and implementation plans |
| [`ops/`](ops) | Deployment and operations |
| [`integrations/`](integrations) | Connections to external systems |
| [`archive/`](archive) | Historical records |

### The three machine-read files at the root

Code and scripts read these files at fixed paths under `docs/`.

| File | Who reads it | Hand-editable? |
| --- | --- | --- |
| [`FEATURES.md`](FEATURES.md) | `CATALOGUE_PATH` in `gaworld/research/workbench.py` on every analysis | Yes — run `pytest tests/test_feature_registry.py` afterwards |
| [`features.toml`](features.toml) | The registry used by `scripts/build_feature_map.py` | Yes — run `python scripts/build_feature_map.py` afterwards |
| [`FEATURE_MAP.html`](FEATURE_MAP.html) | The generated artefact of the above | **No** — the test fails if you edit it |

### Other self-contained document sets

| Directory | What it is | Start at |
| --- | --- | --- |
| [`handbook/`](handbook) | GAWorld handbook | [`handbook/handbook.md`](handbook/handbook.md) |
| [`textbook/`](../textbook) | Companion textbook (its own workspace, with its own MANIFEST / STATUS) | [`textbook/README.md`](../textbook/README.md) |
| [`proposals/`](proposals) | Proposals: the design argument written before a subsystem starts | Named by date |
| [`reports/`](reports) | Verification reports: what was actually measured after a proposal landed | Named by date |
| [`plans/`](plans) · [`superpowers/`](superpowers) | Implementation plans and specs | Named by date |

---

## Every document, by status

[Status legend](#status-legend) · [Guides available in English](#which-documents-are-in-english)

### `guides/` — tutorials

| Document | In one line | Status | Updated |
| --- | --- | --- | --- |
| [TUTORIAL.en.md](guides/TUTORIAL.en.md) · [中文](guides/TUTORIAL.md) | Trial without a language model, first simulation, outputs and troubleshooting | ✅ | 2026-12-13 |
| [PROJECT_GUIDE.en.md](guides/PROJECT_GUIDE.en.md) · [中文](guides/PROJECT_GUIDE.zh-CN.md) | Complete user guide | ✅ | 2026-12-08 |
| [CITY_TUTORIAL.en.md](guides/CITY_TUTORIAL.en.md) · [中文](guides/CITY_TUTORIAL.md) | Build a city, review and add population samples, and prepare real streets for commuting and replay | ✅ | 2026-12-13 |
| [RESEARCH_WORKBENCH_TUTORIAL.en.md](guides/RESEARCH_WORKBENCH_TUTORIAL.en.md) · [中文](guides/RESEARCH_WORKBENCH_TUTORIAL.md) | Plan and preregister a study, check costs and compare models or cities | ✅ | 2026-12-13 |
| [PARALLEL_WORLDS_TUTORIAL.en.md](guides/PARALLEL_WORLDS_TUTORIAL.en.md) · [中文](guides/PARALLEL_WORLDS_TUTORIAL.md) | Counterfactual inference: ATE, bootstrap CI, placebo controls, office tool rollout, municipal counter hours and paired resident records | ✅ | 2026-12-08 |
| [PLAYGROUND_TUTORIAL.en.md](guides/PLAYGROUND_TUTORIAL.en.md) · [中文](guides/PLAYGROUND_TUTORIAL.md) | Game rules, scoring and APIs | ✅ | 2026-12-13 |
| [GAMES_OVERVIEW.md](guides/GAMES_OVERVIEW.md) | Playground catalogue: grouped by play family, reverse-indexed by research question | ✅ | 2026-12-13 |
| [EXTERNAL_SYSTEMS_TUTORIAL.en.md](guides/EXTERNAL_SYSTEMS_TUTORIAL.en.md) · [中文](guides/EXTERNAL_SYSTEMS_TUTORIAL.md) | Monitor money and the environment, check services and configure government policies | ✅ | 2026-12-13 |
| [CLASSIC_EXPERIMENTS.md](guides/CLASSIC_EXPERIMENTS.md) | Classic paradigms with residents as subjects | ✅ | 2026-10-05 |
| [GROUP_SIMULATION_TUTORIAL.en.md](guides/GROUP_SIMULATION_TUTORIAL.en.md) · [中文](guides/GROUP_SIMULATION_TUTORIAL.md) | Synthesise a town → simulate it as cohorts → check what the approximation can answer (zero LLM cost) | ✅ | 2026-10-10 |
| [GROUP_INTERVIEW_TUTORIAL.en.md](guides/GROUP_INTERVIEW_TUTORIAL.en.md) · [中文](guides/GROUP_INTERVIEW_TUTORIAL.md) | Follow up with one resident in Agent Studio or export survey results across cities | ✅ | 2026-12-13 |
| [ORGANIZATION_INTELLIGENCE_TUTORIAL.en.md](guides/ORGANIZATION_INTELLIGENCE_TUTORIAL.en.md) · [中文](guides/ORGANIZATION_INTELLIGENCE_TUTORIAL.md) | Design an organization from a rule or a paper, compare teams and reuse the method | ✅ | 2026-12-13 |
| [ORGANIZATIONS_TUTORIAL.md](guides/ORGANIZATIONS_TUTORIAL.md) | Community governance, firms, university records, TV stations and social mechanisms | ✅ | 2026-12-13 |
| [PERSONA_DISTILL_TUTORIAL.md](guides/PERSONA_DISTILL_TUTORIAL.md) | A name or a URL → a sourced portrait → a resident in the city | ✅ | 2026-10-22 |
| [COHORT_TUTORIAL.en.md](guides/COHORT_TUTORIAL.en.md) · [中文](guides/COHORT_TUTORIAL.md) | One sentence about a group → a researched distribution with its basis → a batch of residents | ✅ | 2026-12-05 |
| [SOCIAL_NETWORK_TUTORIAL.md](guides/SOCIAL_NETWORK_TUTORIAL.md) | Off-stage acquaintances: family, partners, friends, classmates, colleagues | ✅ | 2026-09-26 |
| [ENTERPRISE_PACK_TUTORIAL.md](guides/ENTERPRISE_PACK_TUTORIAL.md) | Anonymise enterprise user data → a multi-agent pack (zip download) | ✅ | 2026-10-02 |
| [BULK_IMPORT_TUTORIAL.md](guides/BULK_IMPORT_TUTORIAL.md) | Turn an external user table into residents in bulk | ✅ | 2026-09-26 |
| [ARENA_TUTORIAL.md](guides/ARENA_TUTORIAL.md) | Run a benchmark: rank residents, keep the Top-K, eliminate the rest | ✅ | 2026-09-26 |
| [COMMUNITY.md](guides/COMMUNITY.md) | The public research community and personal workspaces | ✅ | 2026-10-24 |
| [RESEARCH_MEMBER_ACCESS.md](guides/RESEARCH_MEMBER_ACCESS.md) | Permissions for using the workbench with a regular account | ✅ | 2026-12-13 |
| [POPULATION_EDUCATION_TUTORIAL.md](guides/POPULATION_EDUCATION_TUTORIAL.md) | Education background, the university-student sample, study entry conditions | ✅ | 2026-11-11 |
| [SCHOOL_SYSTEM.en.md](guides/SCHOOL_SYSTEM.en.md) · [中文](guides/SCHOOL_SYSTEM.md) | Run schools, manage admissions and check graduation records | ✅ | 2026-12-13 |
| [HBE_RESULTS.en.md](guides/HBE_RESULTS.en.md) · [中文](guides/HBE_RESULTS.md) | Check resident intentions, actual activities and offline results | ✅ | 2026-11-30 |
| [REAL_WORK_USAGE.md](guides/REAL_WORK_USAGE.md) | Real work tasks: which switch to flip, where the artefacts land | ✅ | 2026-05-25 |
| [HUMANLIKE_BENCH_TUTORIAL.md](guides/HUMANLIKE_BENCH_TUTORIAL.md) | The human-similarity benchmark: measuring whether residents behave like people | 🚧 | 2026-11-22 |

### `design/` — design and architecture

| Document | In one line | Status | Updated |
| --- | --- | --- | --- |
| [EDUCATION_SYSTEM.md](design/EDUCATION_SYSTEM.md) | School enrollment, university admissions, internships and graduation (in Chinese) | ✅ | 2026-12-03 |
| [BACKGROUND_POPULATION.md](design/BACKGROUND_POPULATION.md) | Design scenarios, compare commutes and interview background residents | ✅ | 2026-12-08 |
| [RESIDENT_LIFECYCLE.md](design/RESIDENT_LIFECYCLE.md) | Birth, death and settlement across simulation periods | ✅ | 2026-12-04 |
| [LEGAL_SYSTEM.md](design/LEGAL_SYSTEM.md) | Resident claims, wage disputes and repayment tracking (in Chinese) | 📋 | 2026-12-08 |
| [PUBLIC_MEDIA_DESIGN.md](design/PUBLIC_MEDIA_DESIGN.md) | The public-media layer: television, newspaper, radio and city-wide messages (in Chinese) | ✅ | 2026-12-13 |
| [MOBILE_AGENT_COMPUTE.md](design/MOBILE_AGENT_COMPUTE.md) | Mobile resident computation, server handoff and synchronization (in Chinese) | ✅ | 2026-11-28 |
| [FAMILY_DESIGN.md](design/FAMILY_DESIGN.md) | The family and household subsystem: household shapes, ties, duties, finances | ✅ | 2026-10-05 |
| [GROUP_AGENT_DESIGN.md](design/GROUP_AGENT_DESIGN.md) | Group simulation: the zero-mean coupling between the cohort layer and the social graph | ✅ | 2026-10-05 |
| [SOCIAL_NETWORK_DESIGN.md](design/SOCIAL_NETWORK_DESIGN.md) | Social ties and how friendships form and fade | ✅ | 2026-12-11 |
| [SKILL_SYSTEM.md](design/SKILL_SYSTEM.md) | Small reusable, rearrangeable skills: a global library plus skills residents distill themselves | ✅ | 2026-10-17 |
| [MAP_MODES.md](design/MAP_MODES.md) | Virtual maps versus real maps | ✅ | 2026-09-15 |
| [physical_env_perception_analysis.md](design/physical_env_perception_analysis.md) | Gap analysis for physical environment perception | ✅ | 2026-06-04 |
| [REAL_WORK_DESIGN.md](design/REAL_WORK_DESIGN.md) | The implementation design behind real work tasks | ✅ | 2026-05-12 |

### `reference/` — reference manual

| Document | In one line | Status | Updated |
| --- | --- | --- | --- |
| [API_REFERENCE.en.md](reference/API_REFERENCE.en.md) · [中文](reference/API_REFERENCE.md) | HTTP conventions, CLI commands and Python examples | ✅ | 2026-11-09 |
| [MODEL_PROVIDERS.md](reference/MODEL_PROVIDERS.md) | Choosing a model and using your own API key | ✅ | 2026-10-09 |
| [PROJECT_STRUCTURE.md](reference/PROJECT_STRUCTURE.md) | How the code is laid out, and where the kernel / plugin boundary is | ✅ | 2026-10-10 |
| [CHECKPOINTS.md](reference/CHECKPOINTS.md) | The storage layout for day-boundary checkpoints | ✅ | 2026-10-14 |

### `research/` · `dev/` · `ops/` · `integrations/`

| Document | In one line | Status | Updated |
| --- | --- | --- | --- |
| [research/DEMAND_EXPERIMENT.md](research/DEMAND_EXPERIMENT.md) | The demand-estimation prompt experiment | ✅ | 2026-09-15 |
| [research/IMPLICIT_LEARNING.md](research/IMPLICIT_LEARNING.md) | Social speech, context transfer and recovery from interruptions | ✅ | 2026-12-04 |
| [research/RESIDENT_CREATIVITY.md](research/RESIDENT_CREATIVITY.md) | Resident invention, cabinet trials and three paired conditions | ✅ | 2026-12-10 |
| [PLUGIN_AUTHORING.en.md](dev/PLUGIN_AUTHORING.en.md) · [中文](dev/PLUGIN_AUTHORING.md) | Writing a `gaworld.kernel.Plugin` subclass | ✅ | 2026-11-16 |
| [dev/TEST_CASES.md](dev/TEST_CASES.md) | Test case design: what the core suite and the full suite each cover | ✅ | 2026-10-17 |
| [dev/PROSE_QUALITY.md](dev/PROSE_QUALITY.md) | Readability checks for documentation and interface copy | ✅ | 2026-11-29 |
| [dev/TWIN_MOBILE.md](dev/TWIN_MOBILE.md) | Mobile digital twin and native iOS app | ✅ | 2026-12-13 |
| [dev/HBE_OFFLINE_FOUNDATION.md](dev/HBE_OFFLINE_FOUNDATION.md) | HBE P1 offline execution, recovery and acceptance | ✅ | 2026-11-26 |
| [dev/HBE_P2.md](dev/HBE_P2.md) | P2 dynamics, routing, model budgets and evidence boundaries | ✅ | 2026-11-27 |
| [dev/HBE_P3.md](dev/HBE_P3.md) | Multi-party consent, council notices and household grant experiments | ✅ | 2026-11-28 |
| [dev/HBE_P4.md](dev/HBE_P4.md) | Time-diary preparation, held-out calibration and a five-seed benchmark | ✅ | 2026-12-08 |
| [dev/2026-11-26-hbe-p2-implementation.md](dev/2026-11-26-hbe-p2-implementation.md) | P2 implementation and acceptance progress | ✅ | 2026-11-27 |
| [dev/2026-12-03-education-implementation.md](dev/2026-12-03-education-implementation.md) | Schools and universities implementation record | 🗄 | 2026-12-03 |
| [dev/2026-12-04-resident-lifecycle.md](dev/2026-12-04-resident-lifecycle.md) | Resident lifecycle implementation plan | ✅ | 2026-12-04 |
| [dev/physical_env_perception_changelog.md](dev/physical_env_perception_changelog.md) | What changed in physical environment perception, P0–P4 plus persistence | ✅ | 2026-06-04 |
| [dev/REFACTOR_PLAN.md](dev/REFACTOR_PLAN.md) | Diagnosis and phased plan for refactoring the main loop | 📋 | 2026-11-26 |
| [dev/RUN_SIMULATION_EXTRACTION_PLAN.md](dev/RUN_SIMULATION_EXTRACTION_PLAN.md) | The plan to break up `run_simulation` | 📋 | 2026-10-10 |
| [dev/P3_LAYERING_PLAN.md](dev/P3_LAYERING_PLAN.md) | Plan to move domain logic out of the application layer | 🚧 | 2026-11-28 |
| [ops/SERVER_DEPLOYMENT.md](ops/SERVER_DEPLOYMENT.md) | Server deployment and the automated deployment CLI | ✅ | 2026-11-04 |
| [integrations/API_TOKEN_INTEGRATION.md](integrations/API_TOKEN_INTEGRATION.md) | Bringing in external API tokens | ✅ | 2026-11-16 |
| [integrations/FOS_Integration.md](integrations/FOS_Integration.md) | FOS AI Scientist integration | ✅ | 2026-11-02 |
| [integrations/OPENCLAW_INTEGRATION.md](integrations/OPENCLAW_INTEGRATION.md) | OpenClaw Agent integration | ✅ | 2026-05-12 |
| [integrations/DISTRIBUTED_SOCIAL_MODE.md](integrations/DISTRIBUTED_SOCIAL_MODE.md) | The distributed multi-machine relay | ✅ | 2026-05-23 |

### `archive/` — historical archive

These records document past decisions and test results. Check the version and inputs before reproducing a run.

| Document | What it is | Archived |
| --- | --- | --- |
| [2026-11-24-hbe-p1-acceptance.md](archive/2026-11-24-hbe-p1-acceptance.md) | HBE P1 engineering checks after the performance fix | 2026-11-26 |
| [2026-11-23-hbe-p1-acceptance.md](archive/2026-11-23-hbe-p1-acceptance.md) | Timeout during the initial HBE P1 scale test | 2026-11-26 |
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

1. Place new documentation in the appropriate category. Keep the indexes and the three machine-read files at the root of `docs/`.
2. Put dated reports, audits and handoffs in `archive/`.
3. Below the title, include the type, status, update date and a link to the index. Use one of the four [status marks](#status-legend).
4. When the registry changes, run `python scripts/build_feature_map.py`. Check catalogue changes with `pytest tests/test_feature_registry.py`.
5. Update this index and the [Chinese index](README.md) when you add, move or retire a document. Keep the [English](../README.en.md) and [Chinese](../README.zh-CN.md) project links current.
6. For bilingual guides, link each edition to its counterpart below the metadata. Keep the dashboard catalogue in `site/dashboard/docs.js` in sync.
7. Move files with `git mv`. Update relative links, paths in code, the `doc` field in `docs/features.toml` and the dashboard catalogue. Run `python scripts/check_doc_links.py` and test links to specific sections.
