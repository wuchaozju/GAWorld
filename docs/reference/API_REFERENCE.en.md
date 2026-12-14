# GAWorld API Reference

> **Type**: Reference | **Status**: ✅ Available | **Updated**: 2026-12-13 | [Documentation Index](../README.en.md)
> English | [中文](API_REFERENCE.md)

GAWorld exposes three API surfaces, covering everything from individual CLI commands to multi-service HTTP integration:

| Surface | Use case | Entry point |
| --- | --- | --- |
| **HTTP** | Dashboard / frontend / third-party system integration, machine-to-machine integration | `dashboard_server.py`、`twin_server.py`、`distributed_comm_server.py`、`external_environment_server.py`；Python client `gaworld.client` (see 3.4) |
| **CLI** | Local simulation runs, one-off tasks, batch experiments, subprocess pipelines | `python generative_city_sim.py <cmd>`、`python -m gaworld.<sub>` |
| **Python** | Embed the simulation kernel or subsystems in your own scripts / notebooks | `import gaworld`、`from gaworld.<sub> import …` |

> Conventions
> - Requests from and responses to all HTTP services use UTF‑8 JSON; `POST` body also uses JSON.
> - Common errors: `{"error": "..."}`; for the meaning of each Dashboard status code, see 1.1.0.
> - Dashboard (port 8766) requires authentication only when `GAWORLD_DASHBOARD_TOKEN` is set or account access is enabled (see Section 4); authentication policies for the other standalone services are described in their respective sections.
> - Default data/artifact directories: `data/` (input), `output/` (simulation artifacts).

---

## 1. HTTP API

At runtime, GAWorld starts three types of HTTP services. Unless otherwise specified, paths in this document are relative to each service's port prefix.

### 1.1 Dashboard Service (Default 8766)

Startup:

```bash
python generative_city_sim.py dashboard --host 127.0.0.1 --port 8766
# or the compatibility wrapper at the repository root (used by the old deployment script)
python dashboard_server.py
```

`http://127.0.0.1:8766/` is the project home page: entry points such as `/console`, `/dashboard`, `/board`, and `/m` are aggregated in the console. All `/api/*` paths are dispatched by `DashboardHandler._handle_api_get` / `_handle_api_post` (`gaworld/apps/dashboard_server.py`): the complete path prefix is passed to `gaworld/apps/<module>_api.py`'s `handle_get/handle_post` (prefix table in `gaworld/apps/routes.py`), while the rest are handled directly in the handler.

#### 1.1.0 API Conventions and Machine-Readable Description

**`GET /api/openapi.json`** (OpenAPI 3.1, source at `gaworld/apps/openapi.py`) describes **all** `/api/*` routes (about 280 operations), including those used exclusively by individual console panels; the table below serves as a guide, and the fields therein are authoritative. It can be imported directly into Swagger UI / Postman, or `openapi-generator` can be used to generate a client. Each operation automatically includes:

- `operationId`: `<method>_<路径段>`, with the parameter section using parameter names and `-`/`.` replaced by `_`. Examples: `GET /api/agents/{agent_id}/state` → `get_agents_agent_id_state`, `POST /api/games/rumor/run` → `post_games_rumor_run`. `gaworld.client` uses it to call any endpoint (3.4).
- `x-gaworld-access`: the level required after account access is enabled (`public` / `member` / `city` / `world` / `admin`, taken from `gaworld/accounts/policy.py`); `x-gaworld-quota: true` indicates requests that incur model calls and are rejected after the member's daily quota is exhausted.
- `/api/cluster/node*` and `/api/cluster/relay/*` used by distributed world nodes are marked `security: node` (node token).

`tests/test_openapi.py` validates in both directions that the documentation is not out of sync with the code: the documentation is valid; every GET in the documentation is requested individually and confirmed to be registered, and every POST path segment exists in the code; conversely, every `/api/…` route appearing in the server code and console scripts must be documented—**when adding a new route, also add an entry in `openapi.py`**, or the tests will fail.

**Status codes** (error bodies are always `{"error": "..."}`):

| Status | Meaning |
| --- | --- |
| 200 | Success |
| 202 | Queued / job started: background jobs return `{"job_id": …}` (interventions return the request record) |
| 400 | Invalid parameters (missing fields, incorrect types, or the JSON body is not an object) |
| 401 / 403 | Not logged in or invalid token / logged in but lacking permission |
| 404 | Object not found (resident, job, session…); nonexistent routes uniformly return `{"error": "Unknown endpoint"}` |
| 405 | The route exists but does not support this method; response header `Allow` and body `allowed` list the available methods (determined according to the OpenAPI documentation) |
| 409 | State conflict: a simulation is already running or queued, no running simulation is available for intervention, a parallel worlds experiment/research is already running, or the resident has already been claimed by someone else |
| 413 | Request body too large (distributed node upload) |
| 429 | The member's daily model-call quota has been exhausted |
| 500 / 502 | Server-side exception (the traceback is written to the server logs) / upstream model call failure |

**Background jobs**: Time-consuming requests (individual game rounds, group interviews, research analysis, live-human distillation, population synthesis, bulk imports, the arena, serious game design, and policy simulations) immediately return `202` + `{"job_id"}`, after which `…/jobs/{job_id}` under the same prefix is polled (`POST /api/games/rumor/run` → `GET /api/games/rumor/jobs/{job_id}`) until `status` is no longer `running`: read `result` for `done`, and read `error` for `failed` / `error`. Exceptions: the job id returned by evaluation `POST /api/bench/run` is in the `id` field; jobs for research `POST /api/research/studies/{id}/run` are in `/api/research/jobs/{job_id}`; parallel worlds use `GET /api/parallel-worlds/job?id=`.

**Current world**: After enabling the account, every request reads and writes the world specified by cookie `gaworld_world` (switch with `POST /api/worlds/select`); see 1.1.7.

#### 1.1.1 Top-level routes

Resident-related reads and writes are at `gaworld/apps/residents.py`; everything else is at `dashboard_server.py` itself.

| Method | Path | Purpose | Handler / Reference |
| --- | --- | --- | --- |
| GET | `/api/config` | Summary of the currently effective simulation configuration (merging `config.py` + `dashboard_config.json` + environment overrides) | `dashboard_server._config_summary` |
| POST | `/api/config` | Partially overwrite the configuration and write it back to `dashboard_config.json` of the current world | `dashboard_server._save_config_patch` |
| GET | `/api/agents` | List of all agent summaries (id, name, age, gender, status overview) | `residents.agents_summary` |
| POST | `/api/agents` | Create a new agent (body: `name, gender, age, hukou, residence, job, personality, daily_life, values, education_income, social_network, state`) | `residents.create_agent` |
| GET | `/api/agents/{id}/avatar` | Generated avatar (`image/svg+xml`) | `build_agent_avatar_svg` |
| GET | `/api/agents/{id}/profile` | A single agent's profile markdown + parsed structured fields | `residents.agent_profile` |
| POST | `/api/agents/{id}/profile` | Write `body.text` into the profile | `residents.save_agent_profile` |
| GET | `/api/agents/{id}/state` | Nine-dimensional state (emotion/energy/social/money, etc.) | `residents.agent_state` |
| POST | `/api/agents/{id}/state` | Rewrite/supplement nine-dimensional state: `{state, age?}` | `residents.save_agent_state` |
| GET | `/api/agents/{id}/big5` | Big Five personality (O/C/E/A/N) | `residents.agent_big5` |
| POST | `/api/agents/{id}/big5` | `{values: {openness…neuroticism}}`, 0–1 each; invalid → 400 | `residents.save_agent_big5` |
| GET | `/api/agents/{id}/detail` | Complete composite snapshot (profile + state + big5 + relationships + finances, etc.) | `residents.agent_detail` |
| GET | `/api/agents/{id}/autobiography` | Autobiography written from memories (one model call; failure 502) | `autobiography_api.handle_get` |
| POST | `/api/agents/{id}/autobiography` | Queue an autobiography to be written and return `{job_id}` immediately (202); the same resident is already running → 409 | `autobiography_api.handle_post` |
| GET | `/api/agents/{id}/autobiography/jobs/{job_id}` | Autobiography task progress (`status`/`progress`/`result`) | `autobiography_api.handle_get` |
| GET | `/api/agents/{id}/autobiography/download` | Download the saved autobiography Markdown | `autobiography_api.handle_download` |
| GET | `/api/agents/{id}/life-prediction` | Latest life prediction on disk (future autobiography); none → 404 | `life_prediction_api.handle_get` |
| POST | `/api/agents/{id}/life-prediction` | Queue life prediction generation and return `{job_id}` immediately (202). Body: `{direction?, randomness?, turbulence?}` (the last two items 0–100, default 50); the same resident is already running → 409 | `life_prediction_api.handle_post` |
| GET | `/api/agents/{id}/life-prediction/jobs/{job_id}` | Life prediction task progress | `life_prediction_api.handle_get` |
| GET | `/api/agents/{id}/life-prediction/download` | Download the saved life prediction Markdown | `life_prediction_api.handle_download` |
| GET | `/api/agents/{id}/memory` | Memory list + summaries + tag distribution | `residents.memory_payload` |
| POST | `/api/agents/{id}/memory` | Append a memory `{text, kind?}` | `residents.append_agent_memory` |
| GET | `/api/agents/{id}/goals` | Current goal tree | `residents.agent_goals_payload` |
| POST | `/api/agents/{id}/goals` | Rewrite the goal tree; invalid → 400 | `residents.save_agent_goals_payload` |
| POST | `/api/agents/{id}/relationships` | Write social relationships `{relations, removed?}` (POST only; read via `/detail`) | `residents.save_agent_relationships` |
| POST | `/api/agents/{id}/finance` | Write economic accounts `{accounts}` (POST only; read via `/detail`) | `residents.save_agent_finance` |
| GET | `/api/skills` | Skill library (name + trigger words + version) | `residents.skills_library` |
| GET | 404 for `/api/agents/{id}/…` | `{"error": "Agent not found"}` or `Profile not found` | — |
| GET | `/api/run/status?log_offset=N` | Simulation running status (started/stopped/progress/queue position/latest log offset) | `runs.run_status` |
| GET | `/api/run/log/export` | Export the run log as a Markdown file for download | `dashboard_server._run_log_markdown` |
| GET | `/api/trace/meta` | Metadata of the latest trace (output directory, agent count) | `dashboard_server._latest_trace_meta` |
| GET | `/api/trace/data` | Frame data of the latest trace | `dashboard_server._trace_payload` |
| GET | `/api/replay/runs` | All historical run directories, usable for `/api/analytics/{section}?run=<id>` | `dashboard_server._replay_runs` |
| GET | `/api/life-events` | Templates, severity multiplier setting and event history for the active world, including pending, consumed, cancelled and duplicate entries. | `dashboard_server._life_events_payload` |
| POST | `/api/life-events` | Queue a template, suggestion or custom event with `agent_id` or `agent_ids`. A `candidate_key` requires one resident. Other events target everyone if IDs are omitted or empty. Optional `resident_scope` verifies the world and city. Supports `title`, `description`, `severity` (0–1), `new_job`, `state_effects` and `impact_tags`. Suggestions retain their catalogue effects. Schedule with `schedule_mode=scheduled`, `day` (starting at 1) and optional `time` (HH:MM). | `dashboard_server._add_life_event` |
| POST | `/api/life-events/cancel` | Send `{"id":"event-id"}` to cancel a pending event and keep its history. Optionally include `resident_scope` to check the city and world. Returns 404 for unknown IDs and 409 for ambiguous IDs or events no longer pending. | `life_event_cancel_api.handle_post` |
| GET | `/api/life-events/candidates?agent_id=&limit=` | Rank suggestions for one resident using their current circumstances. | `dashboard_server._life_event_candidates_payload` |
| GET | `/api/todos` | The entire todo board | `dashboard_server._todo_board_payload` |
| POST | `/api/todos` | Replace the entire todo list with `body.items` | `dashboard_server._save_todo_board` |
| POST | `/api/todos/create` | Create a todo | `dashboard_server._create_todo_item` |
| POST | `/api/todos/update` | Modify a todo (complete, edit, move column); `body.id` is required | `dashboard_server._update_todo_item` |
| POST | `/api/todos/clear` | Clear the todo board | `dashboard_server._save_todo_board([])` |
| POST | `/api/todos/create-form` | Create a todo via the form (`application/x-www-form-urlencoded`); after completion, 303 → `/board` | `dashboard_server._create_todo_item` |
| POST | `/api/interview` | Single-agent interview (run `generative_city_sim.py interview` as a subprocess): `{agent_id, questions: str \| [str], context?, timeout?=300}` | `dashboard_server._interview_agent` |
| POST | `/api/fos-export` | Read simulation artifacts and use an LLM to generate an FOS (Frame‑of‑Science) prompt; body `output_dir?`, `hint?`, `english?` | `dashboard_server._fos_export` |
| POST | `/api/relationships/friends` | Establish bidirectional friendship relationships among a group of agents (a prerequisite for multi-agent interaction): `{agent_ids}` | `CollaborationService.make_friends` |

#### 1.1.2 Simulation Run Control

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/run/start` | Start a simulation subprocess in the current world (or queue it when capacity is full): `{config?, reset?}`，`config` are configuration patches (`sim_span`, `time_step_minutes`, `agent_ids`…), written before startup; `reset` clears the artifacts first. Already running or queued → **409** |
| POST | `/api/run/stop` | Stop the simulation in the current world |
| POST | `/api/run/schedule` | Scheduled startup: `{at, config?, reset?}`, `at` are ISO times or `HH:MM` |
| POST | `/api/run/schedule/cancel` | Cancel a scheduled simulation |

#### 1.1.3 Analytics Dashboard

`/api/analytics/{section}` (or `/api/analytics/{section}?run=<run_id>`): aggregate the artifacts of a run.

| Method | Path | Section Meaning |
| --- | --- | --- |
| GET | `/api/analytics/runs` | List all runs available for analysis |
| GET | `/api/analytics/overview` | Overview (agent count, memory/event counts, health) |
| GET | `/api/analytics/state-history` | Nine-dimensional state time series (by agent dimension) |
| GET | `/api/analytics/economy` | Economic ledger time series: income/expenditure/balance/savings/investment/debt/Engel coefficient/economic security |
| GET | `/api/analytics/social` | Social network structure (degree distribution, centrality, clustering) |
| GET | `/api/analytics/behavior` | Behavioral habit heatmap (morning/noon/afternoon/evening/night × activity) |
| GET | `/api/analytics/events` | Event timeline |

Unknown section → 404 `Unknown analytics section`; `run` is not in the list → 404 `Unknown run`. Reference: `dashboard_server._analytics_payload`.

#### 1.1.4 Submodule Routes (Split by Namespace)

The following sub-namespaces are dispatched at the `dashboard_server.py` top level to separate modules; all paths begin with `/api/<ns>/`; see their respective files for detailed fields.

| Namespace | Module | Main Paths | Documentation |
| --- | --- | --- | --- |
| `population` | `gaworld/apps/population_api.py` | `GET /api/population/schema`、`GET /api/population/jobs/{id}`、`GET /api/population/export`、`GET /api/population/last`；`POST /api/population/preview`、`POST /api/population/generate`、`POST /api/population/group-run`、`POST /api/population/validate` | [CITY_TUTORIAL](../guides/CITY_TUTORIAL.en.md) |
| `import` | `gaworld/apps/import_api.py` | `GET /api/import/schema`、`GET /api/import/jobs/{id}`；`POST /api/import/preview`、`POST /api/import/run` | [BULK_IMPORT_TUTORIAL](../guides/BULK_IMPORT_TUTORIAL.md) |
| `arena` | `gaworld/apps/arena_api.py` | `GET /api/arena/tasks`、`/api/arena/agents`、`/api/arena/jobs/{id}`；`POST /api/arena/generate`、`/api/arena/run`、`/api/arena/retain`、`/api/arena/refill`、`/api/arena/state` | [ARENA_TUTORIAL](../guides/ARENA_TUTORIAL.md) |
| `games/` | `gaworld/apps/games_api.py` | Playground. `GET /api/games/agents?city=`, `/api/games/persuasion/sessions[/{id}]`; `POST /api/games/persuasion/start` (body `{city, agent_id, question, max_turns}` → complete session, including `initial_answer`), `/api/games/persuasion/say` (`{session_id, message}`, settled together when the final round ends), `/api/games/persuasion/settle` (`{session_id}` → follow-up question + judge, `outcome ∈ {success, failed}`). Sessions exist only in memory (≤ 50 games). **Who is human** forwarded to `whois_api.py`: `GET /api/games/whois/catalogue` (topic and participant limit) `\|/rooms` (your own room) `\|/rooms/{id}?seat=` (without `seat` is the host view, including seat links and who has not spoken / voted; with `seat`, only seat numbers, chat history, and your own status are visible, with no identity before the reveal); `POST /api/games/whois/rooms` (`{city, agent_ids?, agents, humans, rounds, topic_id\|custom}`, the first round starts when the room is created and does not block, residents write in the background), `/rooms/{id}/say` (`{seat, text}`), `/rooms/{id}/vote` (`{seat, verdicts: {座位号: "human"\|"resident"}, reason?}`, must cover every seat except your own), `/rooms/{id}/next` (host: collect this round without waiting for absentees), `/rooms/{id}/reveal` (host: reveal without waiting for those who have not voted). Rooms exist only in memory and are archived to `output/games/whois/` at reveal time for Bench Track D. **Disaster mode** forwarded to `gaworld/apps/disaster_api.py`: `GET /api/games/disaster/catalogue\|/api/games/disaster/runs\|/api/games/disaster/jobs/{id}`; `POST /api/games/disaster/run` (body `{city, agent_ids, disaster_id|custom, stages}` → `{job_id}`, when the job finishes `result` contains the entire scenario deduction: per-resident `reactions` + per-scene `stats` + `summary`). **Rumor Diffusion Bureau** forwarded to `gaworld/apps/rumor_api.py`: `GET /api/games/rumor/catalogue\|/api/games/rumor/graph?city=&agent_ids=1,2,3` (relationship graph preview, **consumes no model calls**) `\|/api/games/rumor/runs\|/api/games/rumor/jobs/{id}`; `POST /api/games/rumor/run` (body `{city, agent_ids, rumor_id|custom, seeds, rounds}` → `{job_id}`, when the job finishes `result` contains `nodes` / `edges` / `transmissions` (propagation tree) / per-round `rounds` / `stats` (including `superspreader`, `firewalls`) / `summary`). Relationship graphs are inferred from profiles (same residential community / same surname / same occupation / same school / same age), with each resident limited to 6 edges. **Two-Team Competition** forwarded to `gaworld/apps/duel_api.py`: `GET /api/games/duel/catalogue` (built-in task, each with its own pair of opposing approaches) `\|/api/games/duel/runs\|/api/games/duel/jobs/{id}`; `POST /api/games/duel/run` (body `{city, team_a, team_b, task_id|custom, rounds}` → `{job_id}`, when the job finishes `result` contains per-team `members[].moves` / per-round `plans` / `verdict` (four-dimensional scoring, anonymized ordering, `order`) / `judge_said` / `stats`). Judges receive “Approach 1 / Approach 2” in random order, and the winner is determined by the **total score**, not by the model; custom tasks must provide two approaches, and the same person cannot be on both teams. **Referendum Bureau** forwarded to `referendum_api.py`: `GET /api/games/referendum/catalogue\|/runs\|/jobs/{id}`; `POST /api/games/referendum/run` (body `{city, agent_ids, motion_id|custom, campaign}` → `{job_id}`, first declare your position privately and then vote publicly, `result` contains per-resident `private`/`public`, `flips`, `stats.swing`). **Guess-the-Person Game** forwarded to `guess_api.py`: `GET /api/games/guess/catalogue\|/scoreboard\|/rounds/{id}`; `POST /api/games/guess/deal` (deal cards, **consumes no calls**), `/answer` (`{round_id, guess}` → correct or incorrect), `/again` (ask the same person the same question again to measure profile stability). **Novel-Writing Game** `novel_api.py`: `GET /api/games/novel/catalogue\|/agents?city=\|/runs\|/jobs/{id}`; `POST /api/games/novel/run` (`{city, agent_ids, style_id\|style_custom, target_words, chunks_per_chapter, outline?, title_hint?}`). **Jury** `jury_api.py`: `GET /api/games/jury/catalogue\|/runs\|/jobs/{id}`; `POST /api/games/jury/run` (`{city, agent_ids, case_id\|custom, rounds, question_key?}`). **News Commentary** `commentary_api.py`: `GET /api/games/commentary/catalogue\|/runs\|/jobs/{id}`; `POST /api/games/commentary/run` (`{city, agent_ids, url\|title+body}`). All `…/run` return **202** + `{job_id}`. Background jobs use `gaworld/apps/game_jobs.py`’s `JobStore`, one per game. The arena remains in the `arena` namespace | [PLAYGROUND_TUTORIAL](../guides/PLAYGROUND_TUTORIAL.en.md) |
| `family` | `gaworld/apps/family_api.py` | `GET /api/family/overview`（same as `/api/family`）`\|/api/family/preview?agent_id=`（same as `GET /api/family/override`）`\|/api/family/agent?agent_id=`；`POST /api/family/override`（`{agent_id, override\|clear}`） | [FAMILY_DESIGN](../design/FAMILY_DESIGN.md) |
| `interview/`（with a trailing slash, avoiding the legacy single-agent interface） | `gaworld/apps/interview_api.py` | `GET /api/interview/roster\|/api/interview/sessions\|/api/interview/jobs/{id}\|/api/interview/sessions/{id}[/export]`；`POST /api/interview/plan`、`/api/interview/run`、`/api/interview/delete` | [GROUP_INTERVIEW_TUTORIAL](../guides/GROUP_INTERVIEW_TUTORIAL.en.md) |
| `research/` | `gaworld/apps/research_api.py` | `GET /api/research/context\|/api/research/plans\|/api/research/jobs/{id}\|/api/research/plans/{id}[/export]\|/api/research/studies[/{id}]`；`POST /api/research/digest`、`/api/research/analyze`、`/api/research/extract`、`/api/research/delete`、`/api/research/studies`（with optional `design_index` experimental design choices）、`/api/research/studies/{id}`（actions: update / approve / run / pause / resume / stop / reset / delete；another study is running → 409）。**Serious games** `serious_game_api.py`：`GET /api/research/games\|/games/{game_id}\|/games/jobs/{id}\|/games/sessions/{id}[/export]?seat=`；`POST /api/research/games/design`（202）、`/games/sessions`、`/games/sessions/{id}/act\|resolve\|delete`、`/games/{game_id}/update\|delete`。**Social survey/experimental fit** `replication_api.py`：`GET /api/research/replication\|/replication/{run_id}[/export]\|/replication/jobs/{id}`；`POST /api/research/replication/extract`（202，`{text, title, provider}`）、`/replication/check`（`{spec}`）、`/replication/run`（202，`{spec, city, sample_size, seed, design, provider}`）、`/replication/{run_id}/delete` | [EXPERIMENTS_REPORT](../archive/EXPERIMENTS_REPORT.md) |
| `research/policy` | `gaworld/apps/policy_sim_api.py` | Resident responses and saved runs, economic policy and relocation. See the policy endpoints below. | [Research Workbench §14](../guides/RESEARCH_WORKBENCH_TUTORIAL.en.md#14-policy-simulation-and-optimization) |
| `persona/` | `gaworld/apps/persona_api.py` | `GET /api/persona/list\|/api/persona/jobs/{id}\|/api/persona/detail/{slug}`；`POST /api/persona/distill`、`/api/persona/deploy`、`/api/persona/install-skill`、`/api/persona/delete` | [PERSONA_DISTILL_TUTORIAL](../guides/PERSONA_DISTILL_TUTORIAL.md) |
| `external-systems` | `gaworld/apps/external_systems_api.py` | `GET /api/external-systems/overview\|/api/external-systems/health\|/api/external-systems/interventions`；`POST /api/external-systems/config`、`/api/external-systems/interventions`、`/api/external-systems/interventions/cancel` | [EXTERNAL_SYSTEMS_TUTORIAL](../guides/EXTERNAL_SYSTEMS_TUTORIAL.en.md) |
| `parallel-worlds` | `gaworld/apps/parallel_worlds_api.py` | `GET /api/parallel-worlds/overview\|/api/parallel-worlds/experiments\|/api/parallel-worlds/experiment?root={root}[&baseline={world}]\|/api/parallel-worlds/heterogeneity?root=&world=&metric=[&baseline=]\|/api/parallel-worlds/interpretation?root=[&baseline=]\|/api/parallel-worlds/job?id={id}`; `POST /api/parallel-worlds/preview`, `/api/parallel-worlds/sweep` (expand several sets of values for a numeric parameter into worlds without running them), `/api/parallel-worlds/start` (can take `seeds: [..]` to repeat multiple seeds), `/api/parallel-worlds/stop`, `/api/parallel-worlds/interpret` | [PARALLEL_WORLDS_TUTORIAL](../guides/PARALLEL_WORLDS_TUTORIAL.en.md) |
| `settings` | `gaworld/apps/settings_api.py` | `GET /api/settings/overview`；`POST /api/settings/save`、`/api/settings/reset`、`/api/settings/reset-all`、`/api/settings/llm/provider`、`/api/settings/llm/test` | — |
| `city` | `gaworld/apps/city_api.py` | `GET /api/city/overview\|/api/city/detail?city=\|/api/city/catalogue\|/api/city/agents?city=&q=&limit=&offset=\|/api/city/agent?city=&id=\|/api/city/map?city=\|/api/city/knowledge?city=\|/api/city/news?city=`；`POST /api/city/create`、`/api/city/population`、`/api/city/agent`、`/api/city/migrate`、`/api/city/knowledge`、`/api/city/news`、`/api/city/select`、`/api/city/delete` | [CITY_TUTORIAL](../guides/CITY_TUTORIAL.en.md) |
| `infosources/` (read-only) | `gaworld/apps/infosources_api.py` | `GET /api/infosources/sources` (registry + number of cached entries per source, last fetch time), `/api/infosources/feed?source_id=&limit=` (entries in the cache), `/api/infosources/diets[?agent_id=]` (which sources each resident reads, weights, and rationale), `/api/infosources/reads?url=&source_id=&agent_id=&limit=` (`infosources.read` records, newest first). Writes go through intervention: `POST /api/interventions/inject_info_item` | — |
| `bench/` | `gaworld/apps/bench_api.py` | `POST /api/bench/run`（body `kind: "bench"\|"rubric"` + whitelist options, corresponding to the CLI parameters `benchmark/gaworld_bench.py` / `rubric_bench.py`: bench supports `track`（`A｜B｜C｜D`）`, all, synthetic, output_dir, games_dir, comparisons_root, run, days, seed, seeds, resume, fast, llm_provider`; rubric supports `output_dir, synthetic, synthetic_mode, judges, samples_per_judge, min_days, ablate, dim`; paths must be within the repository）→ `202` + job; only one may run at a time (result files are shared), otherwise `409`. `GET /api/bench/jobs[/{id}]`（status, command, log tail, **scorecard snapshot for that run**）、`/api/bench/scorecard`（two latest scorecards）、`/api/bench/reports[/{name}]`（historical report Markdown）. Track R human anchor calibration: `GET /api/bench/calibration`（calibration set list, number of annotations per person, conclusions）、`GET /api/bench/calibration/{set_id}?annotator=`（questions, including only that annotator’s own annotations; excluding which questions were corrupted）、`POST /api/bench/calibration/build`（`output_dir?, n?, seed?`, defaults to the current world’s run directory）、`POST …/{set_id}/label`（`annotator, task_id, score: 0｜1｜2｜null, note?`）、`POST …/{set_id}/analyze`; judge scoring uses `POST /api/bench/run`（`kind: "calibration", judge: true, set, judges`, which calls the model） | [GAWORLD_BENCH_DESIGN](../../benchmark/GAWORLD_BENCH_DESIGN.md) |
| `economy/`（read-only） | `gaworld/apps/economy_api.py` | `GET /api/economy/overview`（macroeconomic state, departmental funding pools, currency-conservation audit, wealth distribution, city daily ledger—the same data as the External Systems panel）、`/api/economy/loans`（resident-to-resident lending graph: `borrower → lender, amount`, bank liabilities ranking, and whether borrower and lender accounts reconcile: `consistent` / `mismatches`）、`/api/economy/ledger?agent_id=&limit=`（period-by-period ledger for an individual resident + current debts/lending）. Economic interventions still use `POST /api/external-systems/interventions`（scheduled by day） | — |
| `moltbook` | `gaworld/apps/moltbook_api.py` | `GET /api/moltbook/agent?id=`；`POST /api/moltbook/toggle`（`{agent_id, enabled, name?}`）、`/api/moltbook/refresh`（`{agent_id}`） | — |
| `home` | `gaworld/apps/home_api.py` | `GET /api/home`（residents with floor-plan designs）、`/api/home/{agent_id}?tail=`（floor plan + latest at-home observations; not yet designed → 404） | — |
| Single-agent legacy interface | `dashboard_server._interview_agent` | `POST /api/interview`（body `{agent_id, questions, context?, timeout?}`, see 1.1.1） | [TUTORIAL](../guides/TUTORIAL.en.md) |

##### Policy simulation endpoints

Resident responses run as a background job. The other two experiments return results immediately.

| Method and path | Request and response |
| --- | --- |
| `GET /api/research/policy` | Visible `runs`, sampling settings and `scoring_version`. Version 2 supports custom scoring and comparisons on a common sample. |
| `POST /api/research/policy/run` | `{policy, candidate?, city?, city_name?, sample_size?, seed?, verify?, provider?, goal?, weights?, max_hurt_rate?}` → HTTP 202 and `{job_id}`. |
| `GET /api/research/policy/jobs/{job_id}` | Read `result.run_id` on completion. |
| `GET /api/research/policy/{run_id}` | Top-level `metrics` cover each version’s valid responses. The `comparison` uses only residents with valid responses to all versions. It includes the common count `n`, number `excluded`, per-version `metrics`, `deltas` relative to A, `groups` and `ineligible` versions above the cap. |
| `GET /api/research/policy/{run_id}/export` | `{filename, markdown}`. |
| `POST /api/research/policy/{run_id}/delete` | Deletes a saved run and returns `{deleted, run_id}`. |
| `POST /api/research/policy/economic-test` | `{city?, lever, value, alternatives?, budget}`. The primary candidate’s results remain at the top level. The `options` array contains all results in input order, including the primary candidate. |
| `POST /api/research/policy/housing-renewal` | `{rent_increase?, subsidy?, vacancies?, seed?}` → `design`, unsubsidized `control` and subsidized `candidate`. Both scenarios include household results. |

Supply `policy` and an optional `candidate`, up to 4,000 characters each. The `sample_size` ranges from 3 to 30 and `seed` is an integer from 0 to 2147483647. The optional `goal` gives the model up to 600 characters of guidance for the revision. Supply all four keys in `weights` (`support`, `wellbeing`, `finance` and `compliance`). Values must be nonnegative and sum to more than zero. The server divides each by the sum. The `max_hurt_rate` cap on the share reporting wellbeing below zero ranges from 0 to 1. Omit it or send `null` for no cap.

When `comparison.status` is `ranked`, `best` names the highest-scoring version within the cap. It is an empty string for one version (`single`), fewer than three complete responses across versions (`insufficient`), or all versions over the cap (`over_limit`).

For economic policy, `alternatives` holds up to seven extra numbers. All values, including `value`, must be distinct. Candidate values and the budget accept up to two decimal places. The `budget` caps additional net fiscal spending in CNY over 30 days for this sample. The `recommended_value` identifies the candidate with the largest increase in total disposable income within budget. Only `null` indicates keeping the current value. The number `0` is a valid recommendation.

#### 1.1.5 Collaboration (discussion / cooperation)

> The path starts with `/api/collaboration/` and is directly routed by `dashboard_server` to `CollaborationService`（see `gaworld/collaboration/`）.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/collaboration/sessions?kind=&status=` | List existing sessions（`discussion` or `cooperation`） |
| GET | `/api/collaboration/sessions/{id}` | Details of a single session |
| GET | `/api/collaboration/sessions/{id}/events?after=N` | Incremental event stream (for polling) |
| POST | `/api/collaboration/sessions` | Create: `body.kind=discussion&agent_ids=[…]&topic=…&max_rounds=6`, or `kind=cooperation&agent_ids=[…]&task=…&leader_id=…&role_overrides={…}` |
| POST | `/api/collaboration/sessions/{id}/pause` | Pause |
| POST | `/api/collaboration/sessions/{id}/resume` | Resume |
| POST | `/api/collaboration/sessions/{id}/cancel` | Cancel |

See [GROUP_AGENT_DESIGN](../design/GROUP_AGENT_DESIGN.md) for detailed fields.

#### 1.1.6 General Interventions and Real-Time Event Stream (kernel)

> Modules: `gaworld/apps/kernel_api.py` (HTTP) + `gaworld/kernel/remote.py` (cross-process queue).

The simulation is a **child process** started by the dashboard. Since the HTTP side cannot access `SimContext`, interventions use the file queue `output/kernel/interventions.json`: at simulation startup, a manifest is written (pid + the names of all interventions registered by the kernel and each plugin), and it is consumed via `controller.intervene` **at the start of every tick and every day**—just like in-process calls, they are audited into the `controller.intervention` record table. Interventions newly registered by plugins automatically appear here, with no need for a new route.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/interventions` | `{running, registered, pending, applied}`; `registered` are the intervention names actually available in the current run |
| POST | `/api/interventions/{name}` | The JSON body is the kwargs for that intervention; returns `202` + `{id, status:"pending"}`. No running simulation → `409`; unregistered name → `404` (with `registered`) |
| GET | `/api/interventions/{id}` | Poll a single request: `pending` → `applied` (with `result`, `applied_at.day/time`) or `failed` (with `error`) |
| GET | `/api/events/stream?tables=a,b` | **SSE**: every newly added row in each Recorder table (`output/records/<table>.jsonl`) is pushed as an event, with `event:` as the table name; events are pushed from the moment the connection is established, with no historical replay; an idle keep-alive comment is sent every 15 s |

Built-in interventions: `set_agent_state` (`agent_id, key, value`), `update_config` (`path, value`), `remove_agent` (`agent_id`, effective at the start of the next day), `inject_life_event` (life-events plugin), `inject_info_item` (information-source plugin: `source_id, title, excerpt?, url?`, pins one item to the top of that source until the current run ends; residents who read it and their reactions are recorded in `infosources.read`, and propagation can be tracked with `/api/infosources/reads?url=`), `set_agent_twin_state` (registered only after the first tick following the activation of twins). `GET /api/interventions` takes precedence.

```bash
curl -X POST localhost:8766/api/interventions/set_agent_state \
     -H 'Content-Type: application/json' -d '{"agent_id": 3, "key": "stress", "value": 0.9}'
curl -N 'localhost:8766/api/events/stream?tables=controller.intervention,traffic.tick'
```

Note:
- Interventions take effect on the **next tick**, not when the request returns; for subsystems whose configuration was snapshotted at startup, `update_config` takes effect only on the next run (same as the dashboard configuration override).
- After enabling an account, `update_config` sent by members through this interface can only modify simulation parameters (the `CONFIG_PARAM_SECTIONS` of `gaworld/accounts/policy.py`), and cannot modify path, address, credential-related keys, or replace entire sections; otherwise, 403. Administrators and single-player mode are unrestricted. In-process `controller.intervene` is not subject to this restriction.
- When a new run starts, pending requests left over from the previous run are discarded; once the simulation process has exited (including due to a crash), it is considered not running.
- Each parallel world has its own queue (`<world_dir>/kernel/interventions.json`); this interface applies only to the main run.
- The event stream contains only the tables written to Recorder. Common tables: `agent.step` (one row per agent per tick: `agent_id, name, scheduled_activity, activity, action, location, target_location, changed, change_reason`; long text such as perception/planning/reflection still appears only in the trace), `controller.intervention` / `controller.intervention_failed`, `infosources.injected` / `infosources.read` (`agent_id, name, source_id, title, url, thought`), `traffic.tick`, `travel.*`, `family.*`. Fast-forward (month/year granularity) mode does not pass through the per-tick pipeline and produces no `agent.step`.

#### 1.1.7 Accounts, Worlds, Distribution, and Multiplayer Co-Play

These routes require the user in the request, the account store, or a cookie, so they are dispatched directly by `dashboard_server` (not in `routes.py`'s prefix table). Without an account store, `/api/auth/me` and `/api/worlds` return `{"mode": "single"}`; the others return 404 `账号功能未开启`.

| Module | Path | Description |
| --- | --- | --- |
| `accounts_api.py` | `GET /api/auth/me`; `POST /api/auth/login` (`{nickname, password}`), `/register` (`{code, nickname, password}`), `/reset` (`{code, password}`), `/logout`, `/password` (`{old, new}`) | Login/registration/reset sets a `gaworld_session` cookie (HttpOnly, SameSite=Strict); login failure returns 401 |
| `accounts_api.py` (administrator) | `GET /api/auth/users\|/invites\|/audit\|/usage`; `POST /api/auth/invites` (`{count, label, expires_days, can_create_city}`), `/api/auth/invites/{id}/revoke`, `/api/auth/users/{id}/reset`, `/api/auth/users/{id}/city` (`{allow}`) | For the teacher console |
| `worlds_api.py` | `GET /api/worlds`, `/api/worlds/{id}/trail`, `/api/worlds/settings` (administrator); `POST /api/worlds/create` (`{name, city}`), `/select` (`{id}`, with `""` as the shared default world), `/{id}/visibility` (`private\|class\|open`), `/{id}/stop`, `/{id}/delete`, `/settings` (run slots, daily quota), `/broadcast` (`{title, description, severity, world_ids}`, administrator) | `create` / `select` sets a `gaworld_world` cookie; all subsequent requests apply to that world |
| `cluster_api.py` (world owner) | `GET /api/cluster`; `POST /api/cluster/nodes` (`{name, agent_ids}` → returns a node token once), `/api/cluster/nodes/{id}/agents`, `/api/cluster/nodes/{id}/delete` | Takes effect on the next run |
| `cluster_api.py` (node, `Authorization: Bearer <world>.<node>.<secret>`) | `GET /api/cluster/node\|/node/bundle\|/node/interventions\|/relay/directory`; `POST /api/cluster/node/heartbeat\|/node/records\|/node/sync\|/relay/register\|/relay/message/send\|/relay/message/poll` | Used by `python -m gaworld.cluster join`; node tokens are restricted to their own world |
| `play_api.py` | `GET /api/play`; `POST /api/play/claim` (`{agent_id}`, two-minute lease, renewed every 30 s), `/release`, `/act` (`{text}`), `/say` (`{target_id, text}`) | Someone else is playing this resident → 409 |

### 1.2 Twin service (default 8767) — mobile "agent digital twin"

Start:

```bash
python -m gaworld.apps.twin_server --host 0.0.0.0 --port 8767
# or with a publication invitation code
python -m gaworld.apps.twin_server --issue-code          # Not bound
python -m gaworld.apps.twin_server --issue-code 31       # Bind agent 31
```

`http://<host>:8767/m/` loads the mobile PWA; authentication follows "invitation code → token → subsequent header `Authorization: Bearer …`".

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/twin/auth` | Exchange an invitation code for a token; body `{code}` → `{token, agent_id}` |
| GET | `/api/twin/snapshot` | Current resident snapshot (location, mood, energy, etc.) |
| GET | `/api/twin/profile` | Personal information card |
| GET | `/api/twin/trail?since_ts=…` | Activity trajectory since the most recent report |
| GET | `/api/twin/agents` | Optional neighbor/object list |
| GET | `/api/twin/life` | Life event stream |
| GET | `/api/twin/reports?since_ts=…` | Historical report stream |
| GET | `/api/twin/places?q=&limit=` | Map point-of-interest search |
| POST | `/api/twin/report` | Client submits one behavior/event report |
| POST | `/api/twin/bind` | `body.agent_id` switches the current token to the specified agent |
| POST | `/api/twin/amend` | `body.{target, op, patch?, amend_id?}`, revises a historical report |

> Key requirement: The Twin service must be deployed behind HTTPS (Cloudflare Tunnel, etc.), because the browser Geolocation API requires TLS.

### 1.3 Agent Relay service (default 8877) — distributed multi-machine communication

Start:

```bash
python generative_city_sim.py serve-distributed \
  --host 0.0.0.0 --port 8877 \
  --state-path output/distributed/relay_state.json \
  --max-messages 20000
```

References: [OPENCLAW_INTEGRATION](../integrations/OPENCLAW_INTEGRATION.md), [EXTERNAL_SYSTEMS_TUTORIAL](../guides/EXTERNAL_SYSTEMS_TUTORIAL.en.md).

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Health check `{ok:true}` |
| GET | `/snapshot` | Snapshot of the entire cluster's current tick / online nodes |
| GET | `/directory?cluster=` | Node directory |
| GET | `/tick` | Current tick |
| GET | `/agents/profiles?cluster=` | List of all agent profiles |
| GET | `/agents/profile/{id}?cluster=` | Individual agent profile |
| GET | `/social/snapshot?cluster=&limit=20` | Social relationship snapshot |
| POST | `/register` | Register a node + the agents it carries; a token is required when `agent_type=openclaw` |
| POST | `/tick` | Push one tick update: `{day, time, background}` |
| POST | `/auth/token` | Enter/refresh token: `{cluster, token}` |
| POST | `/message/send` | Post a message: `{cluster, node_id, message}` |
| POST | `/message/poll` | Fetch messages: `{cluster, recipient_ids, since:{id:ts}, limit}` |

### 1.4 External Environment Service

A standalone process that simulates the "external world" (weather/stock market/policy) and drives the simulation with low-frequency ticks.

Startup:

```bash
python -m gaworld.apps.external_environment_server
```

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Service liveness |
| GET | `/snapshot` | Full snapshot of the current external world |
| POST | `/day/start` | Notify that "a new day has begun", advance and lock the day's environment |
| POST | `/tick` | Further advance the tick; body is determined by backend |

> Field schema aligned with the simulation side `gaworld/env/`.

---

## 2. CLI Entry Point

### 2.1 Top-level command: `python generative_city_sim.py <cmd>`

Reference: `_build_arg_parser` in `generative_city_sim.py`.

| Command | Main Arguments | Purpose |
| --- | --- | --- |
| `run` | `--sim-days`、`--sim-years`、`--sim-months`、`--time-unit`、`--seed`、`--fast-forward`、`--resume-from` | Run one complete simulation |
| `reset` | — | Clear state, memory, logs, and cache under `output/` |
| `interview` | `--agent-id`、`--question` (repeatable)、`--questions-file`、`--context` | Interview a single agent; output to stdout and `output/interviews/` |
| `create-agent-from-social` | `--url\|--file\|--text` (mutually exclusive)、`--name` | Generate a new agent from a social media page or text |
| `rag-add` | `--agent-id`、`--text`、`--timestamp?`、`--source?` | Inject one piece of external RAG information into the specified agent |
| `rag-import` | `--agent-id`、`--file`、`--format?`、`--source?` | Batch inject RAG from a file/directory |
| `compare-event` | `--event-name`、`--event-description`、`--event-day`、`--event-time?`、`--sim-days?`、`--seed?`、other | Compare two runs, with and without events, and produce a comparison report |
| `parallel-worlds` | `--spec worlds.json` or `--sweep 路径=取值1,取值2,…` (parameter sweep, may add `--placebo`)、`--sim-days`、`--seed`、other | Parallel worlds experiment; see [PARALLEL_WORLDS_TUTORIAL](../guides/PARALLEL_WORLDS_TUTORIAL.en.md) |
| `serve-viz` | `--host`、`--port` | Run a static site + `GET /api/replay/runs` for the replay visualization page |
| `dashboard` | `--host`、`--port` | Start the Dashboard service (see 1.1) |
| `serve-distributed` | `--host`、`--port`、`--state-path`、`--max-messages` | Start Agent Relay (see 1.3) |

### 2.2 Submodule entry point: `python -m gaworld.<module>`

| Command | Module | Purpose |
| --- | --- | --- |
| `python -m gaworld.city` | `gaworld/city/__main__.py` | City management: `create / list / show / add-agents / add-agent / migrate / knowledge / news / use / delete`; see [CITY_TUTORIAL](../guides/CITY_TUTORIAL.en.md) |
| `python -m gaworld.interview` | `gaworld/interview/__main__.py` | Group interviews (spawning subprocesses by city): `--spec round.json --out answers.json`; see [GROUP_INTERVIEW_TUTORIAL](../guides/GROUP_INTERVIEW_TUTORIAL.en.md) |
| `python -m gaworld.population` | `gaworld/population/__main__.py` | Parameterized population synthesis: `--size`, `--seed`, `--out`, `--check` |
| `python -m gaworld.group` | `gaworld/group/__main__.py` | Group-mode simulation: `--size`, `--days`, `--no-llm`, `--focal 7,42`, `--network-coupling` |
| `python -m gaworld.group.validate` | `gaworld/group/validate.py` | Group-mode L1–L4 validation gates |
| `python -m gaworld.apps.twin_server` | `gaworld/apps/twin_server.py` | Twin service (see 1.2) |
| `python -m gaworld.apps.distributed_comm_server` | `gaworld/apps/distributed_comm_server.py` | Agent Relay (see 1.3) |
| `python -m gaworld.apps.external_environment_server` | `gaworld/apps/external_environment_server.py` | External Environment (see 1.4) |

### 2.3 Auxiliary Scripts

```bash
# Generate a single map (placeholder / incremental)
python scripts/generate_citymap.py --description "a small city with about 1000 residents, in east china"

# One-click deployment (dashboard + relay to systemd / nohup)
python scripts/deploy_services.py deploy --repo "$HOME/GAWorld" --branch Dev \
  --process-manager systemd-user --host 0.0.0.0 \
  --dashboard-port 8766 --relay-port 8877
```

For more deployment parameters, see [SERVER_DEPLOYMENT](../ops/SERVER_DEPLOYMENT.md).

---

## 3. Python API

> `gaworld/` is the migration target for the legacy flat architecture; currently, `from gaworld import …` exposes only the version number and `.env` loader (`gaworld/__init__.py`).
> The actual "Python public API" callable by embedded scripts falls into two categories:
> 1. Top-level submodule functions (such as `gaworld.city.create`), invoked by the corresponding subprocess CLI;
> Service objects exported by submodules (`CollaborationService`, `TwinBackend`, `DistributedRelayBackend`, etc.) are typically used directly `import` by HTTP service internal or external integration code.

### 3.1 City Management (`gaworld.city`)

```python
from gaworld.city import (
    create, list_cities, show, add_agents, add_agent,
    migrate, rebuild_knowledge, refresh_news, select, remove,
)
```

| Function | Purpose | Corresponding CLI |
| --- | --- | --- |
| `create(name, size, *, offline=False, scale=None, …)` | Create a city bundle by place name (including an OSM road network or procedural fallback map) | `python -m gaworld.city create <name>` |
| `list_cities()` | List all cities under `data/cities/` | `python -m gaworld.city list` |
| `show(slug)` | Metadata for a city (population, map path, CSV path) | `python -m gaworld.city show <slug>` |
| `add_agents(slug, *, size=200)` | Add bulk population to a city | `python -m gaworld.city add-agents <slug>` |
| `add_agent(slug, *, name="…", age=30, …)` | Add one specified resident | `python -m gaworld.city add-agent <slug>` |
| `migrate(slug, agent_id)` | Migrate a resident from the current city to the target city | `python -m gaworld.city migrate <slug>` |
| `rebuild_knowledge(slug)` | Rebuild the city's local knowledge base (news/places) | `python -m gaworld.city knowledge <slug>` |
| `refresh_news(slug)` | Crawl the latest news sources | `python -m gaworld.city news <slug>` |
| `select(slug)` | Switch to the specified city: write `dashboard_config.json` so that both the simulation and the panel can see it | `python -m gaworld.city use <slug>` |
| `remove(slug, *, yes=False)` | Delete the bundle | `python -m gaworld.city delete <slug> --yes` |

For details on field meanings, the bundle file structure, and the cross-city read-only interface, see [CITY_TUTORIAL](../guides/CITY_TUTORIAL.en.md).

### 3.2 Simulation Kernel and Subsystems

| Module | Main Exports | Purpose |
| --- | --- | --- |
| `gaworld.kernel` | `Plugin`, `Clock`, `Bus`, `Registry`, `Recorder`, `Controller`, `Context`, `Intervention` | Microkernel extension points; see [PLUGIN_AUTHORING](../dev/PLUGIN_AUTHORING.en.md) |
| `gaworld.plugins` | `builtin_plugins()` | Returns the registration list of the 9 built-in plugins |
| `gaworld.core` | `Agent` (dataclass adapter), `Runner` (concurrent executor) | Agent model and parallel execution |
| `gaworld.sim` | `Pipeline` (cognition pipeline), `_action`, `_cognition` | Core simulation logic (plugin-based) |
| `gaworld.personality` | Big Five traits / anchors | Big Five personality |
| `gaworld.memory` | `store`, `experience`, `consolidation`, `decay` | Memory system |
| `gaworld.skills` | `schemas`, `registry`, `consolidation` | Skill system |
| `gaworld.infosources` | `registry/channels/feed/diet/search` | External information sources (news/social/professional sites → information recipes for each resident) |
| `gaworld.events` | Life events | Major resident events |
| `gaworld.family` | assign / overrides / ties / duties / finance / events | Family and household |
| `gaworld.economy` | Finance system | Economic module |
| `gaworld.work` | router / queue / market / adapters | Work module |
| `gaworld.world` | City map | Spatial perception and road congestion |
| `gaworld.travel` | destination / trigger / itinerary | Leaving the city (business/visiting relatives/travel) |
| `gaworld.policy` | Intervention strategies | External intervention entry point |
| `gaworld.behavior` | dynamic / plugin | Dynamic behavior module |
| `gaworld.cognition` | realism | Human realism |
| `gaworld.interview` | schema / roster / prompt / runner / aggregate / report / store / session | Group interview system |
| `gaworld.persona` | research / distill / render / store | Real-person distillation (name/URL → resident + mental framework) |
| `gaworld.moltbook` | accounts / client / log | Resident agent social network |
| `gaworld.llm` | `gaworld.llm.providers` packaging + routing | Switch/test/use LLM providers |
| `gaworld.collaboration` | `CollaborationService` | Discussion/cooperation tasks, backend for 1.1.5 routing |
| `gaworld.twin` | `TwinBackend` + `binding.issue_code` | Twin service backend; `issue_code(agent_id=None, label="", path=…)` issues invitation codes |
| `gaworld.distributed` | `DistributedRelayBackend` | Agent Relay backend |
| `gaworld.integrations` | External system (e.g., OpenClaw) adaptation | Cross-cluster access |
| `gaworld.io` | `web_scrape`, `http_guard`, `avatar` | Web scraping/avatar and other tools |
| `gaworld.config` | Read `CONFIG` (already layered to `gaworld/settings/`) | Configuration |
| `gaworld.env_loader` | `load_env_file(path)` | Load `.env`; actual environment variables take precedence when `override=True` is absent |
| `gaworld.logging_setup` | Log format and level | Logs |

### 3.3 Embedded Example

```python
# 1. Run the simulation in your own script
from gaworld.kernel import Controller, Clock
from gaworld.plugins import builtin_plugins

plugins = builtin_plugins()
ctrl = Controller.from_plugins(plugins, config=CONFIG, world=current_city)
clock = Clock(start_day=1)
ctrl.run_until(day=clock.sim_days=7)

# 2. Give a specified resident one interview
from gaworld.interview.runner import run_interview
answer = run_interview(agent_id=31, question="今天最想做什么？")

# 3. Start a Twin service (embedded in your own application)
from gaworld.apps.twin_server import build_backend, run_server
run_server(host="0.0.0.0", port=8767, backend=build_backend())
```

> Tip: When embedding scripts/Notebooks, it is recommended to first run `from gaworld.env_loader import load_env_file; load_env_file(".env")` to ensure that credentials such as `MINIMAX_API_KEY` are read (`gaworld/__init__.py` automatically runs when the package is `import`).

### 3.4 HTTP Client (`gaworld.client`)

Uses only the standard library while connecting to a running Dashboard. Named methods cover common workflows; all other interfaces use `call(operationId, …)`—the operation table is read from `/api/openapi.json` on the first call, so routes newly added to the server do not require client changes.

```python
from gaworld.client import GAWorldClient, ConflictError, JobFailed

gw = GAWorldClient("http://127.0.0.1:8766")      # token defaults to $GAWORLD_DASHBOARD_TOKEN and is sent as Bearer
gw.login("老师", "…")                              # When enabling an account: save the session cookie
gw.use_world("")                                   # Switch the current world ("" is the shared default world)

gw.start_run(config={"sim_span": {"unit": "day", "count": 3}})     # Existing run → ConflictError (409)
req = gw.intervene("set_agent_state", agent_id=3, key="stress", value=0.9)
gw.wait_intervention(req["id"])                    # Wait for the simulation to apply at the next tick

result = gw.run_job("/api/games/rumor/run",        # Start a job → poll …/jobs/{id} → return the result
                    {"city": "wuzhen", "agent_ids": [1, 2, 3], "rumor_id": "water"})

gw.call("get_city_agents", city="wuzhen", limit=20)          # Fill path parameters by name and put the rest in the query string
gw.call("post_agents_agent_id_memory", {"text": "搬了新家"}, agent_id=3)

for table, row in gw.events(["agent.step"]):       # Follow /api/events/stream
    print(table, row["name"], row["activity"])
```

| Method | Purpose |
| --- | --- |
| `call(operation_id, body=None, **params)` / `operations()` | Call any interface according to `operationId` / list all operations |
| `get(path, **query)` / `post(path, body)` / `request(method, path, body, params)` | Raw request; returns decoded JSON, or `bytes` for non-JSON responses (avatar, zip, Markdown downloads) |
| `login` / `logout` / `me` / `worlds` / `use_world` | Account and current world |
| `agents` / `agent(id)` / `run_status` / `start_run` / `stop_run` | Residents and runs |
| `interventions` / `intervene(name, **kwargs)` / `wait_intervention(id)` | General interventions (1.1.6) |
| `run_job(path, body, poll=None)` / `wait_job(poll_path)` | Background jobs; raises `JobFailed` on failure and `TimeoutError` on timeout |
| `events(tables=None)` | Event stream, producing `(表名, 行)` |

Errors raise exceptions based on status code: `AuthError` (401/403), `NotFoundError` (404), `ConflictError` (409), and `QuotaError` (429); all others use the base class `APIError`. All carry `status`, `message` (the server-side `error`), and `body`.

---

## 4. Authentication / Error Conventions / Debugging

- **Dashboard (8766)**：Static paths beginning with a dot (`/.env`, `/.git/`) always return 404. After setting the `GAWORLD_DASHBOARD_TOKEN` environment variable, all requests require a token: scripts use `Authorization: Bearer <token>`, while browsers open `/?token=<token>` once to obtain an HttpOnly + SameSite=Strict cookie; if it is not set, no authentication is required (local use only is recommended). See [SERVER_DEPLOYMENT](../ops/SERVER_DEPLOYMENT.md#访问控制对外暴露前必读).
- **Twin (8767)**：HTTPS is required; clients use `Authorization: Bearer <token>` to access `/api/twin/*`.
- **Agent Relay (8877)**：`agent_type=native` is passed through directly; after entering a token in `POST /auth/token`, both registration and message sending validate the token in `agent_type=openclaw`.
- **External Environment**：The internal subnet is sufficient.
- After enabling accounts (`python -m gaworld.accounts init`), Dashboard also accepts the `gaworld_session` cookie (set in `POST /api/auth/login`); see `x-gaworld-access` in OpenAPI for the level required by each operation; token holders are always administrators.
- The error format is unified: `{"error": "message"}`; for the meaning of each Dashboard status code (including 405 / 409 / 429), see 1.1.0. 5xx indicates a backend exception (Dashboard writes the traceback to the server logs).
- Debugging endpoints:
  - `GET /api/replay/runs` lists all historical runs; use `/api/analytics/{section}?run=<id>` to review them.
  - `GET /api/run/status?log_offset=N` polls running progress; `log_offset` is used to retrieve logs incrementally.
  - Use `GET /api/events/stream` with `curl -N` to view new rows in each Recorder table in real time (see 1.1.6).
  - Use `GET /api/agents/{id}/detail` to retrieve profile + state + big5 + relationships + finances in one call, commonly for frontend panels such as Agent Studio.

---

## 5. Related Documentation

- [TUTORIAL](../guides/TUTORIAL.en.md) — End-to-end introduction
- [FEATURES](../FEATURES.md) — Features and how to enable them
- [CITY_TUTORIAL](../guides/CITY_TUTORIAL.en.md) — City bundle
- [GROUP_INTERVIEW_TUTORIAL](../guides/GROUP_INTERVIEW_TUTORIAL.en.md) — Group interviews
- [PARALLEL_WORLDS_TUTORIAL](../guides/PARALLEL_WORLDS_TUTORIAL.en.md) — Parallel worlds experiment
- [PERSONA_DISTILL_TUTORIAL](../guides/PERSONA_DISTILL_TUTORIAL.md) — Real-person distillation
- [OPENCLAW_INTEGRATION](../integrations/OPENCLAW_INTEGRATION.md) / [EXTERNAL_SYSTEMS_TUTORIAL](../guides/EXTERNAL_SYSTEMS_TUTORIAL.en.md) — External systems
- [SERVER_DEPLOYMENT](../ops/SERVER_DEPLOYMENT.md) — Production deployment
- [PLUGIN_AUTHORING](../dev/PLUGIN_AUTHORING.en.md) — Plugin development
