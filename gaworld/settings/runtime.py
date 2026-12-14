"""Core simulation, memory, behavior, and policy defaults."""

from __future__ import annotations

from typing import Any


def simulation_settings() -> dict[str, Any]:
    return {
        # Simulation
        "agent_ids": [1, 2, 3, 4, 5],
        "sim_days": 2,
        "resident_lifecycle": {
            # 运行中登记出生、年龄与自然死亡；死亡风险是可调整的仿真假设。
            "enabled": False,
            # 健康居民在 30 岁及以下的基准年死亡概率。
            "annual_mortality": 0.0005,
            # 30 岁以后，死亡风险率每隔多少岁翻倍。
            "age_doubling_years": 8.0,
            # 身体健康从 1 降至 0 时，基准风险率的额外倍数。
            "frailty_multiplier": 2.0,
        },
        "seconds_per_day": 10,
        # When False, simulation runs as fast as the CPU/LLM backend allows.
        "simulate_realtime": False,
        "print_agent_profile": False,
        # Time step for simulation timeline (minutes). None/0 uses schedule times only.
        # "time_step_minutes": "2 hours",
        "time_step_minutes": None,
        # Snap every agent's daily schedule onto the ``time_step_minutes`` grid.
        # Without this, the master timeline is the *union* of the grid and every
        # agent's LLM-authored times, so tick count — and therefore total LLM
        # cost — grows super-linearly with the agent count. Snapping pins the
        # tick count at ``1440 / time_step_minutes`` regardless of population
        # size, which is what makes 100+ agent runs affordable.
        # OFF by default: it changes intra-day timing, so existing runs and
        # same-seed traces stay bit-comparable until you opt in. Requires
        # ``time_step_minutes`` to be set; ignored otherwise.
        "time_grid_snap": False,
        # Long-horizon fast-forward mode. When enabled, each *step* is
        # compressed into a single per-agent brief (one LLM call/agent/step)
        # instead of the intra-day tick megaloop, so 60/600-day — and, at
        # month/year granularity, decade-scale — horizons stay tractable.
        # State / goals / relationships still evolve, but approximately. OFF by
        # default so the normal fine-grained loop is unchanged.
        "long_run": {
            "enabled": False,
            # Step unit: "day" | "month" | "year". A coarser unit compresses a
            # whole month/year into one brief per agent, which is what makes
            # multi-year runs affordable (10 years x 50 residents = 500 calls
            # at "year" vs 182,500 at "day"). Sim days still advance normally
            # underneath; only the cognition granularity changes.
            "unit": "day",
            # Use one LLM call per agent per step to author the brief + deltas.
            # When False, the brief is produced deterministically (zero LLM).
            "brief_llm": True,
            # Clamp for the magnitude of any single per-day approximate state
            # delta the digest may apply. Month/year steps scale this up (x2 /
            # x3) since the delta is cumulative over a wider window.
            "max_state_delta": 0.15,
            # Randomness of the long run, 0..1. Higher → more frequent sudden
            # ("burst") events and larger state swings. 0 = fully deterministic
            # (no bursts, no jitter). At month/year granularity the expected
            # burst count scales with the number of days the step covers.
            "randomness": 0.3,
            # Soft length cap (characters) for each agent's daily brief.
            "brief_max_chars": 240,
            # Same, for a month brief; a year brief gets 1.5x this.
            "period_brief_max_chars": 480,
            # A month/year step replays the day-boundary hooks (economy
            # settlement, interest decay, household duties) in chunks of at
            # most this many days, so a year does not book a single day of
            # rent. Capped at 30 so a chunk crosses at most one monthly
            # settlement boundary.
            "hook_chunk_days": 30,
        },
        # Who is simulated how. "individual" (default): every resident runs
        # the full pipeline. "group": cohorts carry most of the population at
        # one model call per cohort per day, and a materialised few (focal,
        # tail, audit sample) run the ordinary fast-forward brief. Group mode
        # needs day-step fast-forward (long_run.enabled, unit "day") and is not
        # for network-diffusion questions. See gaworld/group/plugin.py.
        "simulation_mode": "individual",
        "background_population": {
            "enabled": False,
            "size": 50_000,
            "seed": 42,
            "closure_line": 1,
            "closure_start": 8,
            "closure_end": 12,
        },
        # The cohort tier. ``enabled`` alone, in an individual run, only
        # records cohort statistics each day and changes nothing.
        "group": {
            "enabled": False,
            # Partition axes; empty = age band x industry x hukou.
            "cohort_axes": [],
            # Smaller cells are merged into their nearest cohort.
            "min_cohort_size": 4,
            # Residents run at individual fidelity per day (focal and the audit
            # sample come first, the rest goes to the cohort's tail).
            "materialization_budget": 20,
            # Share of the population held out each day to measure how far the
            # cohorts' predictions are from what individuals actually did.
            "audit_fraction": 0.03,
            # Residents always run individually.
            "focal_ids": [],
            # Clamp on one cohort's daily state change.
            "max_state_delta": 0.12,
            # Audit residual (L1 over the state variables) that counts as an alarm.
            "residual_alarm": 0.08,
            # An alarm multiplies that cohort's audit share by this for the next
            # day, up to audit_boost_max; it steps back down after
            # audit_cooldown_days days under the alarm.
            "audit_boost_factor": 2,
            "audit_boost_max": 8,
            "audit_cooldown_days": 3,
        },
        # Calendar settings for weekday/weekend simulation.
        "calendar": {
            "start_date": "today",
            "start_weekday": "monday",
            "weekend_days": ["saturday", "sunday"],
        },
        # External RAG information (added via CLI/file import).
        "external_rag": {
            "top_k": 2,
            "bootstrap": {
                "enabled": True,
                "use_seed_script": True,
                "only_when_empty": True,
                "profile_items": 3,
                "web_items": 1,
                "use_web_search": True,
                "prefer_cached_news": True,
                "max_chars_per_item": 280,
            },
            # Runtime absorption: at each sim-day boundary, pull a small
            # number of fresh external snippets aimed at the agent's
            # current growth focus / values. Default OFF; opt in with
            # `external_rag.runtime_absorb=true`. Wired by
            # gaworld/memory/ingest.py and the day-tick hook in
            # generative_city_sim.py.
            "runtime_absorb": False,
            "daily_quota_per_agent": 1,
        },
        # Local news for the selected city (gaworld/city/news.py). Only does
        # anything when `city` is set, so it is opt-in by construction. The TTL
        # is REAL hours, not sim days: a 365-day run finishing in an afternoon
        # performs a handful of fetches rather than 365.
        "city_news": {
            "enabled": True,
            "ttl_hours": 6.0,
        },
        # Simulation background (time/city/societal status prompt)
        "background": "2025年冬季，中国·杭州。经济发展中等偏稳，青年就业压力上升，生活成本偏高；社会秩序稳定但政策与舆论压力较高。",
        # Data sources
        "csv_path": "data/hangzhou_agents_state_init.csv",
        "md_path": "data/hangzhou_profiles_with_names.md",
        "map_path": "data/citymap.md",
        # Where residents live and work on the map. "nearest" was the original
        # behaviour: take the closest node matching the job's category, which
        # sends everyone with the same kind of job to the same building —
        # measured on the default map, 56% of commuters at one node and 89%
        # of the road network carrying nothing. "gravity" samples instead,
        # weighting a node by its capacity and against its distance, so large
        # employers draw more people and distant ones fewer.
        # NB: this changes who lives and works where, so runs made before it
        # are not directly comparable.
        "location_assignment": {
            "mode": "gravity",
            # 0 = no cap. A fixed top-k cuts the candidate pool at whatever
            # distance the k-th nearest node happens to sit at, which on the
            # default map hid 8 of 20 residential blocks behind a 3 km line
            # drawn across a 19 km city. The search radius and the gravity
            # weight are the limits that mean something.
            "workplace_candidates": 0,
            "home_candidates": 0,
            "distance_decay": 1.5,
            "home_distance_decay": 0.5,
        },
        # Map mode: "virtual" = procedural grid map from `map_path`;
        # "real" = real Hangzhou geography from the OSM bundle at `real_map_path`
        # (generate it with `python3 scripts/dev/fetch_hangzhou_osm.py`).
        #"map_mode": "virtual",
        "map_mode": "real",
        "real_routes": False,
        "real_map_path": "data/hangzhou_real.geojson",
        # Mobile digital twin. The twin server is a SEPARATE process from the
        # dashboard (see gaworld/apps/twin_server.py) because the dashboard
        # accepts unauthenticated config-write and process-spawn POSTs and
        # must never be exposed publicly.
        "twin": {
            "enabled": False,
            "root": "output/twin",
            "bindings_path": "data/twin_bindings.json",
            # How stale a snapshot may be before the mirror channel stops
            # applying it and the phone shows "not synced".
            "snapshot_ttl_minutes": 30,
            # A GPS fix farther than this from every map node is reported as
            # out of map rather than snapped to the nearest edge node.
            "max_snap_km": 3.0,
        },
        # Root of the run artifact tree. Selecting a city repoints this (and
        # every path below it) at `output/cities/<slug>/`, so two cities never
        # share one memory store or one world clock.
        "run_output_dir": "output",
        # Memory / logs
        "stateful": True,
        "memory_dir": "output/memory",
        "log_dir": "output/logs",
        "diary_output_dir": "output/diaries",
        "environment_output_dir": "output/environment",
        # Declared rather than left to the fallbacks inlined at each read site:
        # a city's run root has to repoint them, and an undeclared key cannot be
        # repointed or shown in the settings panel. Values match those fallbacks.
        "state_output_dir": "output/state",
        "network_output_dir": "output/network",
        "agent_import_output_dir": "output/imported_agents",
        "visualization": {
            "enabled": True,
            "output_dir": "output/visualization",
            "site_path": "site/simviz/index.html",
            # Avoid rewriting the full trace file on every tick.
            "flush_every_frames": 24,
        },
        "environment_config_path": "data/environment_config.json",
        # Memory model compatibility gate.
        # When version changes and stateful mode is enabled, run `reset` once.
        "memory_model_version": 3,
        "require_clean_reset_on_memory_model_change": True,
        # Vector DB (memory + logs)
        "vector_db_path": "output/memory/vector_db.sqlite",
        "vector_db_dim": 256,
        "vector_db_top_k": 3,
        "vector_db_max_chars": 2000,
        # Embedding source for `_embed_text`:
        #   "hash" — CRC32 hashed bag-of-words (default; zero-dep, weak).
        #   "llm"  — Call provider's /embeddings endpoint with hash
        #            fallback. Set up via llm.embedding_* settings below.
        "vector_db_embedding_provider": "hash",
        # Memory model knobs. All default to behavior-preserving values so
        # the existing test suite is not affected unless flags flip ON.
        "memory": {
            # Recall-time scoring: weight cos_sim by salience and apply
            # exponential decay on age in days. When False, scoring stays
            # at pure cos_sim (legacy behavior).
            "salience_weight": True,
            "decay_halflife_days": 14,
            # Multiply hit score by (1 + growth_boost_strength * priority)
            # when the hit text matches a GrowthItem template/name. Light
            # touch, default ON because it can only re-rank existing hits.
            "growth_boost": True,
            "growth_boost_strength": 0.15,
            # Periodic consolidation: every N sim-days, summarize recent
            # episodic entries into one or more `semantic` memories.
            "consolidation": {
                "enabled": True,
                "every_days": 3,
                "lookback_days": 3,
                "max_outputs": 3,
            },
            # Periodic decay/forgetting: drop low-salience entries that
            # haven't been recalled in a long time.
            "decay": {
                "enabled": True,
                "every_days": 7,
                "min_age_days": 30,
                "salience_floor": 0.20,
            },
            # Periodic experience → private Skill distillation. Runs on
            # its own cadence inside ``run_daily_memory_lifecycle``.
            "skill_consolidation": {
                "enabled": True,
                "every_days": 3,
                "lookback_days": 3,
                "min_episodes": 2,
            },
        },
        # Skill subsystem (file-backed; library at ``global_dir``, private
        # per-agent skills under the memory dir).
        "skills": {
            "global_dir": "data/skills",
            "inject_into_cognition": True,
            "inject_into_work_brief": True,
            "max_per_prompt": 4,
            # 接到工作时在整个技能库里按任务搜索合适的技能（关掉 = 只看自己已有的）；用上并交付成功的技能会挂到居民身上
            "auto_search": True,
            # 额外的技能目录（*.md 或 <名字>/SKILL.md），并入公共技能库一起搜索
            "search_dirs": [],
            # 联网技能市场：本地技能不够时去 skills.sh 搜索，只下载 SKILL.md 文本、从不执行；结果缓存在 cache_dir
            "online": {
                "enabled": False,
                "api_base": "https://skills.sh",
                "cache_dir": "output/skills_market",
                "min_installs": 100,  # 安装数低于此值的技能不用
                "timeout_seconds": 10,
            },
        },
        # Policy events (description only; effect inferred by LLM)
        "policy_events": [
            {
                "day": 2,
                "time": "10:00",
                "name": "Platform worker protection policy",
                "description": (
                    "Increase social security coverage and wage transparency, "
                    "strengthen platform labor oversight."
                ),
            }
        ],
        # Manual "life events" queue. The dashboard can add targeted events while
        # a simulation is running; the simulator consumes due events on each tick.
        "life_events": {
            "enabled": True,
            "event_dir": "output/life_events",
            "events_file": "events.json",
            # Scale a life event's ``state_effects`` deltas by its severity so a
            # serious event moves the agent's state more than a mild one. The
            # multiplier is ``clip(1 + amplify * (severity - 0.5), 0.5, 1.8)``;
            # an event without a severity falls back to factor 1.0 (unchanged).
            "severity_state_amplify": 0.8,
            # Deterministic same-day reshaping (Part B): a serious,
            # routine-impacting event bends the rest of the day around it
            # instead of only rolling the probabilistic routine-change dice
            # (which a high-commitment activity would usually win).
            "reshape": {
                "enabled": True,
                "severity_threshold": 0.7,
                "window_minutes": 240,
            },
            # Cross-day aftermath (Part C): a serious event leaves a residual
            # that decays over days, is fed to the next days' planning as a
            # "still affecting you" constraint, and applies a small lingering
            # state pressure. Extends impact beyond the single firing tick and
            # the 2-day recency window of ``_recent_life_events_for_prompt``.
            "aftermath": {
                "enabled": True,
                "min_severity": 0.55,
                "decay_per_day": 0.5,
                "min_residual": 0.15,
                "max_age_days": 6,
                "max_items": 4,
                "state_pressure_scale": 0.5,
            },
        },
        # Routine change (chance to deviate from schedule during the day)
        "routine_change": {
            "enabled": True,
            "base_chance": 0.08,
            "event_boost": 0.08,
            "policy_boost": 0.05,
            "max_chance": 0.45,
            # Global "how loosely agents follow their daily routine" knob, 0..1
            # (dashboard-settable). Higher → committed activities resist less,
            # agents feel more free-floating restlessness, and the deviation
            # probability is lifted, so they break from the schedule more often.
            # 0 = strictly follow the tuned defaults (behavior-preserving).
            # Does not apply to sleep slots.
            "randomness": 0.0,
            # Severity-weighting of env/life events on the routine-change
            # decision. Previously events were counted (each +0.10 trigger,
            # +event_boost prob) regardless of how serious they were, so a
            # 0.86 "framed" life event moved the schedule no more than a
            # trivial one. Now each event contributes in proportion to
            # ``max(0, severity - severity_pivot)``. Defaults are tuned so a
            # plain event with the fallback severity (0.5) reproduces the old
            # magnitude, while a high-severity life event nearly guarantees a
            # re-plan.
            "severity_pivot": 0.4,
            "event_trigger_scale": 1.0,
            "event_trigger_cap": 0.6,
        },
        "daily_planning": {
            "anchor_minutes": 30,
            "random_delay_max_minutes": 10,
            # Use yesterday's plan (not a fixed per-archetype template) as
            # today's base schedule, so day-to-day changes accumulate instead
            # of resetting each morning.
            "autoregressive": True,
            "flexible": {
                "enabled": True,
                "min_items": 6,
                "max_items": 12,
                "max_time_shift_minutes": 120,
                "min_gap_minutes": 15,
                "allow_insertions": True,
                # Fraction of base-schedule anchors a candidate must stay near to
                # be accepted (else it's rejected back to the base). Lowered from
                # the former hard-coded 0.45 so the day is less template-locked.
                "min_anchor_match": 0.30,
            },
        },
        "spontaneity": {
            "enabled": True,
            "base_thought_chance": 0.18,
            "max_thought_chance": 0.68,
            "event_boost": 0.10,
            "policy_boost": 0.08,
            "social_boost": 0.08,
            "low_self_control_boost": 0.22,
            "stress_boost": 0.18,
            "fatigue_boost": 0.14,
            "hunger_boost": 0.12,
            "impulse_activity_chance": 0.10,
            "random_action_chance": 0.05,
            "max_override_bonus": 0.35,
        },
        # Concurrency (S3): each *_workers knob caps the parallelism for one
        # stage of the main loop. Default is serial for legacy compatibility.
        "concurrency": {
            "enabled": False,
            "day_routine_workers": 1,
        },
        # Inclusive stage/model/search timings, emitted by PerformancePlugin.
        # Percentiles cover the most recent sample_limit calls per operation.
        "performance": {"enabled": True, "sample_limit": 512},
        # Reusing a resident's effect assessment within a simulation day
        # skips a fresh model sample and can change the subsequent trajectory.
        "cognition_cache": {
            "enabled": False,
            "event_effect": True,
            "policy_effect": True,
            # Stable daily candidates and per-activity location preferences
            # change generation prompts. Existing effect-only runs opt in separately.
            "action_space": False,
            "location_bias": False,
            "max_entries": 50_000,
        },
        # Structured run manifest + HTML report (S4).
        # A cheap end-of-run summary that fixes what the JSON logs alone
        # cannot: git commit, dependency versions, seed, effective config,
        # LLM stats, and the shape of everything written under output/.
        # See gaworld/core/run_manifest.py.
        "run_manifest": {
            "enabled": True,
            # Where the JSON + HTML land. Relative paths resolve from
            # the process cwd.
            "output_dir": "output/run_manifests",
            # Also render a single-file HTML report next to the JSON.
            # The report is self-contained (no CDN, no scripts) and can
            # be opened offline.
            "html_report": True,
            # Snapshot a partial manifest at run start so a crashed run
            # still leaves a breadcrumb.
            "partial_write": True,
            # A finished run is reported as "degraded" instead of "ok" when
            # more than this share of its model requests were lost after
            # every fallback (those decisions used heuristic defaults).
            "degraded_failure_share": 0.05,
        },
        # 事件影响级联：事件不再只是一行提示词，而会真的改写环境、家庭、经济与日程；
        # 居民对同一件事的预估由人格、状态与处境决定（实际影响 = 客观影响 × 主体预估）。
        "event_impact": {
            "enabled": True,
            # 评估层：规则层永远运行；模型层只在严重度达到门槛时调用一次。
            "appraisal": {
                "enabled": True,
                "llm_enabled": True,
                # 低于这个严重度只走规则层，不浪费模型调用。
                "llm_min_severity": 0.55,
                # 一个 tick 内每个居民最多评估几个事件。
                "max_events_per_step": 2,
            },
            # 级联层：把影响池缩放筛选后落到各领域。
            "cascade": {
                "enabled": True,
                # 每个事件最多落地几条影响。
                "max_impacts_per_event": 4,
            },
            # 事件应对记录（思考 / 预估 / 计划 / 实际落地）。留空则写到插件自己的
            # 目录（output/event_impact/）。
            "output_dir": "",
        },
        # 时间合理性：居民的行为要对得上钟点。日程里时间与活动对不上的项会被挪回
        # 合理窗口，动作层面不合时机的动作会被降权（不是删除，所以仍有可能发生），
        # 模型临时改程时提出的新活动也要过这一关。默认开启；关掉即回到旧行为。
        "time_plausibility": {
            "enabled": True,
            # 把日程里越界的时间点挪回合理窗口。
            "repair_schedule": True,
            # 动作层面：不合时机的动作降权。
            "gate_actions": True,
            # 改程层面：拒绝时间上不成立的新活动。
            "gate_activity_changes": True,
            # 一个日程项最多能被挪动多少分钟（挪不动就留在原处，不丢内容）。
            "max_shift_minutes": 180,
            # 相邻日程项之间的最小间隔（分钟）。
            "min_gap_minutes": 15,
            # 灰区（略微提前/延后）的动作权重惩罚。
            "soft_penalty": 0.35,
            # 明显不合时机的动作权重惩罚。
            "hard_penalty": 2.0,
            # 允许「不合理但偶尔发生」的概率——随机性要在合理范围内。
            "deviation_chance": 0.04,
        },
    }
