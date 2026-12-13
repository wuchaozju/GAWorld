"""Per-key documentation for the CONFIG tree, for the dashboard 配置 panel.

The config tree has ~600 leaves spread across the fragments in this package.
A hand-written catalogue for all of them would be longer than the settings
modules themselves and would go stale the first time someone adds a knob, so
the help text comes from two sources merged at read time:

* **The comments already sitting above each key in ``gaworld/settings/*.py``.**
  Those comments *are* this project's config documentation — extracting them
  costs one AST walk and can never drift from the code it describes. A key
  gets the comment block immediately above it, or its trailing inline comment.
* **A curated override table** (:data:`MANUAL_HELP`) for the knobs an operator
  actually reaches for, where the source comment is missing, English-only, or
  written for a maintainer rather than for the person turning the dial.

Manual text wins over extracted text. Following the convention already set by
``site/dashboard/external.js``: a help string says *what changes if you change
this*, not what the key is named. "仿真天数：仿真的天数" is worth nothing.

Labels are resolved full-path-first, then by last segment, because the same
leaf name means different things in different subtrees (``timeout`` under a
provider is an HTTP timeout; ``enabled`` is everywhere).
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from functools import lru_cache
from pathlib import Path
from typing import Any

from .behavior import human_realism_settings, intervention_settings, news_settings
from .economy import economy_settings
from .education import education_settings
from .environment import environment_settings
from .family import family_settings
from .health import health_settings
from .integrations import integration_settings
from .llm import llm_settings
from .media import media_settings
from .moral import moral_settings
from .organizations import organizations_settings
from .personality import personality_settings
from .public_sector import public_sector_settings
from .runtime import simulation_settings

_SETTINGS_DIR = Path(__file__).resolve().parent

#: Longest help string served to the browser. Some source comments are
#: multi-paragraph design notes; a tooltip that fills the viewport is worse
#: than a truncated one.
_MAX_HELP_CHARS = 420


# ---------------------------------------------------------------------------
# Sections — one per config fragment, so the grouping cannot drift from the
# code. ``build_default_config`` composes exactly these, in this order.
# ---------------------------------------------------------------------------

#: ``(id, module, factory, title, help)``. ``factory`` is called to learn which
#: top-level CONFIG keys belong to the section.
SECTIONS: tuple[tuple[str, str, Any, str, str], ...] = (
    (
        "simulation",
        "runtime",
        simulation_settings,
        "仿真运行",
        "选择参与模拟的居民，设置运行天数、时间推进方式和记忆保存位置。这里的修改从下次运行开始生效。",
    ),
    (
        "llm",
        "llm",
        llm_settings,
        "语言模型",
        "先在模型列表中添加可用的模型，再选择默认模型或为不同任务单独指定。密钥在“环境变量”中设置。",
    ),
    (
        "environment",
        "environment",
        environment_settings,
        "环境与感知",
        "设置居民如何判断拥挤和异常情况。还可以连接天气、新闻等外部服务，或配置多台机器之间的消息传递。",
    ),
    (
        "news",
        "behavior",
        news_settings,
        "新闻与主动检索",
        "选择居民能看的新闻、社交媒体和专业网站，设置阅读和搜索频率，以及每次记住多少内容。",
    ),
    (
        "media",
        "media",
        media_settings,
        "公共媒体",
        "让本市的电视台、报纸、广播和网络媒体每天发布要闻，也可以手动发消息。每位居民能看到什么，取决于媒体的覆盖范围和个人阅读习惯。",
    ),
    (
        "intervention",
        "behavior",
        intervention_settings,
        "推荐与干预评估",
        "设置每次推荐几条消息、何时减少推荐有害或不实内容，以及居民改变立场的速度。系统按规则计算，无需额外调用模型。",
    ),
    (
        "human_realism",
        "behavior",
        human_realism_settings,
        "人的真实性",
        "调整居民形成习惯、发展兴趣和回顾目标的方式。也可以设置疲劳和饥饿何时打断日程。",
    ),
    (
        "economy",
        "economy",
        economy_settings,
        "经济系统",
        "设置下次运行的税率、社保、消费、投资、信贷和经济周期。要调整当前这轮模拟，请到“外部系统 → 货币系统”。",
    ),
    (
        "public_sector",
        "public_sector",
        public_sector_settings,
        "公共部门",
        "默认关闭。开启后，政府政策会调整税率、社保、医保报销和最低时薪，也可以按天发放补助或养老金。要选择政府或安排换届，请到“外部系统 → 公共部门”。",
    ),
    ("education", "education", education_settings, "学校与大学", "设置校历、学校、招生容量、实习与助学金。"),
    (
        "organizations",
        "organizations",
        organizations_settings,
        "持久组织",
        "默认关闭。社区、企业和居民可参与组织治理、经营、公共预算与社会实验。"
        "需要开启经济系统、关闭下方的分布式中继，并使用单机逐步仿真或按日快进。"
        "这里的中继开关与「环境与感知」共用同一项配置。",
    ),
    (
        "family",
        "family",
        family_settings,
        "家庭与户",
        "设置居民结婚、同住和照顾家人的情况。家庭关系会影响接送孩子、一起吃饭等日程，也会改变育儿和赡养支出。",
    ),
    (
        "personality",
        "personality",
        personality_settings,
        "大五人格",
        "分别设置大五人格对行动选择、决策提示和日记文风的影响。想知道是哪一项起作用，可以每次只改一个开关。",
    ),
    (
        "health",
        "health",
        health_settings,
        "健康",
        "身体和心理健康分别按 0 到 1 记录。年龄、疾病、压力、疲劳和生活事件都可能改变分数，进而影响就医、请假和医疗支出。",
    ),
    (
        "moral",
        "moral",
        moral_settings,
        "道德取向（阴暗面）",
        "默认关闭。开启后，模拟居民的个人利益和集体利益偏好会影响行为。可分别调整行动规则、决策提示和日记文风。比较实验时请注意两组是否使用了相同的人格设置。",
    ),
    (
        "integrations",
        "integrations",
        integration_settings,
        "扩展与真实工作",
        "配置自定义扩展和多人协作。开启实际工作后，居民的任务可以在本机生成文件。连接 Moltbook 后，居民可以向外部平台发帖。",
    ),
)

#: Top-level CONFIG keys that exist only because ``data/environment_config.json``
#: injects them — no Python fragment declares them, so :func:`section_index`
#: cannot place them. They are the weather/news generator settings, and users
#: look for those under 环境, not in a catch-all bucket.

# ---------------------------------------------------------------------------
# English twins.
#
# Bilingual by table rather than by translation call: the payload carries both
# languages and the browser picks, so the server never needs to know the
# reader's locale and the response stays cacheable.
#
# A key missing from these tables falls back to the Chinese. That is deliberate
# and visible in the panel — an English reader sees the Chinese text, which is
# true ("nobody has written this yet") rather than a machine-shaped guess.
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Section groups.
#
# The panel's navigation used to be a flat strip of sixteen tabs, which reads as
# one undifferentiated list: a user looking for "通胀" had no idea whether it
# lived under 经济 or 环境, and could not tell the neighbouring tabs apart.
#
# Groups give the rail a shape a person can navigate: what runs the simulation
# and what thinks for it / what the residents live in / what they feel like /
# what the society does / what connects outward / what the host machine needs.
# The grouping is declared here rather than in the browser so it cannot drift
# when a section is added.
#
# A section with no entry lands in ``other``, which the panel renders last.
# ---------------------------------------------------------------------------

#: ``section id -> group id``.
SECTION_GROUP: dict[str, str] = {
    # 跑起来需要什么
    "simulation": "run",
    "llm": "run",
    # 居民住在什么样的世界里
    "environment": "world",
    "news": "world",
    "media": "world",
    "intervention": "world",
    # 他们像什么样的人
    "human_realism": "people",
    "personality": "people",
    "health": "people",
    "moral": "people",
    # 他们组成什么样的社会
    "economy": "society",
    "public_sector": "society",
    "organizations": "society",
    "family": "society",
    # 往外接到什么
    "integrations": "outside",
}

#: ``group id -> (Chinese title, English title)``.
SECTION_GROUPS: dict[str, tuple[str, str]] = {
    "run": ("跑起来", "Running"),
    "world": ("居民的世界", "Residents' world"),
    "people": ("他们是谁", "Who they are"),
    "society": ("他们组成的社会", "The society they form"),
    "outside": ("对外连接", "Outside connections"),
    "other": ("其他", "Other"),
}

#: ``section id -> (title, help)``.
SECTION_EN: dict[str, tuple[str, str]] = {
    "education": ("Schools and universities", "Configure terms, school places, university courses, placements and student aid."),
    "organizations": ("Persistent organizations", "Configure governance, firms, public budgets and social experiments. Enable the economy and turn off the distributed relay below for single-machine ticks or daily fast-forward. The relay setting is shared with Environment and perception."),
    "simulation": (
        "Simulation run",
        "Choose residents, set the duration and pace, and decide where to save memories. "
        "Changes apply to the next run.",
    ),
    "llm": (
        "Language models",
        "Add available models, then choose a default or assign models to specific tasks. Set "
        "keys under Environment variables.",
    ),
    "environment": (
        "Environment and perception",
        "Set how residents detect crowds and unusual events. Connect weather and news "
        "services or configure messaging between machines.",
    ),
    "news": (
        "News and active search",
        "Choose news, social media and specialist sources. Set how often residents read or "
        "search and how much they remember.",
    ),
    "media": (
        "Public media",
        "Local TV, newspapers, radio and online outlets can publish daily news. You can also "
        "post updates manually. Reach and reading habits affect what each resident sees.",
    ),
    "intervention": (
        "Recommendation and intervention",
        "Set the number of recommendations, when to reduce harmful or false content, and how "
        "quickly opinions change. These rules require no extra model calls.",
    ),
    "human_realism": (
        "Human realism",
        "Adjust how residents form habits, develop interests and review goals. Set when "
        "hunger or fatigue interrupts their plans.",
    ),
    "economy": (
        "Economy",
        "Set taxes, insurance, spending, investment, credit and economic cycles for the next "
        "run. To change an active run, go to External systems → Currency.",
    ),
    "public_sector": (
        "Public sector",
        "Off by default. Government policy can change taxes, insurance, health coverage and "
        "minimum wages, and provide daily benefits or pensions. Choose a government or "
        "schedule a transition under External systems → Public sector.",
    ),
    "family": (
        "Households",
        "Set marriage, living arrangements and care responsibilities. Households affect "
        "school pickups, meals, childcare costs and support for older relatives.",
    ),
    "personality": (
        "Big Five",
        "Control how the Big Five traits affect actions, decision prompts and diary style. "
        "Change one switch at a time to test each effect.",
    ),
    "health": (
        "Health",
        "Physical and mental health each use a 0–1 scale. Age, illness, stress, fatigue and "
        "life events can affect scores, care, sick leave and spending.",
    ),
    "moral": (
        "Moral character (the dark side)",
        "Off by default. Model how residents weigh their own interests against those of "
        "others. Adjust action rules, decision prompts and diary style separately. Check "
        "that compared runs use the same traits.",
    ),
    "integrations": (
        "Extensions and real work",
        "Configure extensions and multiplayer sessions. Real work lets tasks create files "
        "locally. Connecting Moltbook allows residents to publish posts on that external "
        "service.",
    ),
}

#: ``LABELS`` twin. Same keys, resolved the same full-path-first way.
LABELS_EN: dict[str, str] = {
    "background_population": "Background residents",
    "background_population.size": "Background population size",
    "background_population.seed": "Population and commute seed",
    "background_population.closure_line": "Suspended bus line (0 for normal service)",
    "background_population.closure_start": "First day of suspension",
    "background_population.closure_end": "Last day of suspension",
    "implicit_learning": "Implicit learning",
    "implicit_learning.version": "Learning version (1 meeting only, 2 shared social cues)",
    "implicit_learning.apply_bias": "Apply learned choice weights",
    "implicit_learning.interruption_probability": "Audience interruption probability",
    "enabled": "Enabled",
    "media": "Public media: the city's own press (television / newspaper / radio / online).",
    "media.enabled": "Off means residents only read the outside world's sources; the city has no press of its own.",
    "media.outlets": "The outlets. An entry replaces a packaged outlet by id (city TV / city daily / traffic radio / local net), a new id adds one. The reach ceiling is how far one message can travel; the credibility is how hard it lands on a reader.",
    "media.auto_digest": "The daily broadcast: every outlet with auto_digest publishes a digest of the day's city affairs. No model call, fully reproducible.",
    "media.auto_digest.enabled": "Off leaves only hand-published messages.",
    "media.reach": "The reach model: the chance a resident meets a message, from the outlet's reach ceiling, that person's media habits (age / job / education / platform dependence) and their attention.",
    "media.reach.attention_floor": "The attention floor: public media reaches the uninterested too, by this much.",
    "media.reach.attention_weight": "How much attention counts in the exposure.",
    "media.reach.interest_bonus": "Extra attention when the topic matches the resident's interests.",
    "media.reach.broadcast_bonus": "Extra attention for a city-wide broadcast.",
    "media.effects": "What a message does to the reader: stress, mood, economic security and city identity, each with a per-message and a per-day ceiling.",
    "media.effects.enabled": "Off leaves the message in perception and memory only.",
    "media.effects.base_scale": "How far a headline read at full force (importance 1, tone ±1) pushes a 0..1 state. Ordinary news lands below it.",
    "media.effects.stress_cap": "Per-message ceiling on stress.",
    "media.effects.emotion_cap": "Per-message ceiling on mood.",
    "media.effects.econ_cap": "Per-message ceiling on economic security.",
    "media.effects.identity_cap": "Per-message ceiling on city identity.",
    "media.effects.daily_stress_cap": "The per-day ceiling on stress, so a busy news day cannot compound.",
    "media.effects.daily_emotion_cap": "The per-day ceiling on mood.",
    "media.effects.daily_econ_security_cap": "The per-day ceiling on economic security.",
    "media.effects.daily_city_identity_cap": "The per-day ceiling on city identity.",
    "media.effects.credibility_floor": "The floor of how much of a reaction an outlet's credibility is worth.",
    "media.effects.credibility_weight": "The weight of credibility in a reaction: the more credible the outlet, the further a reader is pushed.",
    "output_dir": "Output directory",
    "cache_path": "Cache file",
    "timeout": "Timeout (s)",
    "url": "URL",
    "base_url": "Base URL",
    "host": "Listen address",
    "port": "Port",
    "seed": "Random seed",
    "mode": "Mode",
    "model": "Model",
    "type": "Type",
    "api_key": "API key (plaintext)",
    "api_key_env": "Key env var",
    "api_key_envs": "Key env var candidates",
    "max_tokens": "Max tokens",
    "temperature": "Temperature",
    "stream": "Streaming",
    "max_chars": "Max characters",
    "top_k": "Recall count",
    "randomness": "Randomness",
    "max_items": "Item cap",
    "state_path": "State file",
    "description": "Description",
    "every_days": "Interval (days)",
    "lookback_days": "Look-back days",
    "min_age_days": "Min age (days)",
    "max_outputs": "Output cap",
    "min_episodes": "Min episodes",
    "floor": "Floor",
    "daily_rate": "Daily rate",
    "grace_days": "Grace days",
    "adopt_chance": "Adoption chance",
    "retire_after_days": "Retire after idle (days)",
    "max_new_per_day": "New per day cap",
    "salience_floor": "Salience floor",
    "interval_minutes": "Interval (min)",
    "max_per_day": "Daily cap",
    "trigger_salience": "Trigger salience",
    "hint_chars": "Hint length",
    "agent_ids": "Residents",
    "sim_days": "Simulation days",
    "seconds_per_day": "Seconds per day",
    "simulate_realtime": "Wait in real time",
    "print_agent_profile": "Print agent profile",
    "time_step_minutes": "Time step (min)",
    "time_grid_snap": "Snap to time grid",
    "long_run": "Long-run fast-forward",
    "brief_llm": "Briefing LLM",
    "max_state_delta": "Max state change per step",
    "brief_max_chars": "Daily briefing char cap",
    "unit": "Step unit",
    "period_brief_max_chars": "Period briefing char cap",
    "hook_chunk_days": "Day-hook catch-up block (days)",
    "simulation_mode": "Simulation mode",
    "group": "Cohort tier",
    "cohort_axes": "Cohort axes",
    "min_cohort_size": "Smallest cohort",
    "materialization_budget": "Individuals per day",
    "audit_fraction": "Audit sample share",
    "focal_ids": "Focal residents",
    "residual_alarm": "Audit residual alarm",
    "audit_boost_factor": "Audit boost factor",
    "audit_boost_max": "Audit boost cap",
    "audit_cooldown_days": "Audit cool-down (days)",
    "action_space": "Action space generation",
    "activities_per_call": "Activities asked per call",
    "personality": "Big Five",
    "channels": "Active channels",
    "rules": "Rules channel",
    "prompt": "Prompt channel",
    "voice": "Voice channel",
    "profile_path": "Personality score table",
    # ---- moral character ----
    "amplitude": "Trade-off amplitude",
    "licensing_discount": "Licensing · suppresses prosocial",
    "licensing_bonus": "Licensing · unlocks exploitative",
    "scarcity_damping": "Scarcity · suppresses prosocial",
    "witness_damping": "Witnesses · suppress exploitative",
    "gain_weight": "Personal-gain weight",
    "cost_weight": "Personal-cost weight",
    "credit_gain": "Credit banked per good deed",
    "transgression_penalty": "Credit spent per opportunistic act",
    "credit_decay": "Credit lost per day",
    # ---- moral reputation ----
    "reputation": "Reputation layer",
    "max_witnesses": "Witnesses per act",
    "gossip_probability": "Chance a witness tells somebody",
    "max_hops": "How far the news travels",
    "hearsay_factor": "Cost of a secondhand report",
    "trust_hit": "Trust lost by a witness",
    "friction_rise": "Friction gained by a witness",
    "closeness_hit": "Closeness lost by a witness",
    "betrayal_decay": "Betrayal score lost per day",
    "max_history": "Betrayals remembered per tie",
    "strength": "Overall strength",
    "style_fit_amplitude": "Action preference amplitude",
    "modifier_band": "Multiplicative modifier cap",
    "residual_ratio": "Individual variance ratio",
    "render_midpoint": "Write-in threshold",
    "render_spread": "Threshold transition band",
    "strong_z": "Strong-description threshold",
    "max_dims": "Max dimensions per passage",
    "floor_z": "Do-not-write floor",
    "emotion_baseline": "Mood baseline",
    "contagion_weight": "Household contagion strength",
    "recovery_rate": "Recovery rate",
    "n_recovery_slope": "Neuroticism · slower recovery",
    "n_baseline_slope": "Neuroticism · lower baseline",
    "e_baseline_slope": "Extraversion · higher baseline",
    "sampling": "Prior sampling",
    "correlations": "Inter-dimension correlations",
    "rescale": "Rescale after sampling",
    "calendar": "Calendar",
    "start_date": "Start date",
    "start_weekday": "Start weekday",
    "weekend_days": "Weekend",
    "background": "Period background",
    "csv_path": "Resident state table",
    "md_path": "Agent profile document",
    "map_path": "Virtual map",
    "real_routes": "Real routes",
    "map_mode": "Map mode",
    "real_map_path": "Real map data",
    "run_output_dir": "Run output root",
    "stateful": "Keep memory across runs",
    "memory_dir": "Memory directory",
    "log_dir": "Log directory",
    "diary_output_dir": "Diary directory",
    "environment_output_dir": "Environment output directory",
    "visualization": "Trace visualisation",
    "site_path": "Page path",
    "flush_every_frames": "Flush every N frames",
    "environment_config_path": "Environment config file",
    "memory_model_version": "Memory format version",
    "require_clean_reset_on_memory_model_change": "Force reset on format change",
    "vector_db_path": "Vector store file",
    "vector_db_dim": "Vector dimensions",
    "vector_db_top_k": "Vector recall count",
    "vector_db_max_chars": "Per-entry char cap",
    "vector_db_embedding_provider": "Embedding method",
    "memory": "Memory",
    "salience_weight": "Salience weighting",
    "decay_halflife_days": "Decay half-life (days)",
    "growth_boost": "Growth-related weighting",
    "growth_boost_strength": "Growth weighting strength",
    "consolidation": "Consolidation",
    "decay": "Forgetting",
    "skill_consolidation": "Skill consolidation",
    "skills": "Skill library",
    "global_dir": "Shared skills directory",
    "inject_into_cognition": "Include skills in decision prompts",
    "inject_into_work_brief": "List skills in work briefings",
    "max_per_prompt": "Maximum skills per prompt",
    "auto_search": "Search the library for work",
    "search_dirs": "Extra skill directories",
    "skills.online": "Online skill market",
    "skills.online.api_base": "Market address",
    "skills.online.cache_dir": "Download cache",
    "skills.online.min_installs": "Minimum installs",
    "policy_events": "Preset policy events",
    "life_events": "Life-event queue",
    "event_dir": "Event directory",
    "events_file": "Event file",
    "severity_state_amplify": "Severity amplification",
    "reshape": "Same-day schedule rewrite",
    "severity_threshold": "Severity threshold",
    "window_minutes": "Effect window (min)",
    "aftermath": "Event aftermath",
    "min_severity": "Min severity",
    "decay_per_day": "Daily decay",
    "min_residual": "Residual floor",
    "max_age_days": "Max duration (days)",
    "state_pressure_scale": "State pressure scale",
    "routine_change": "Schedule deviation",
    "base_chance": "Base chance",
    "event_boost": "Event boost",
    "policy_boost": "Policy boost",
    "max_chance": "Chance cap",
    "severity_pivot": "Severity pivot",
    "time_plausibility": "Time plausibility",
    "repair_schedule": "Repair schedule",
    "gate_actions": "Action time gate",
    "gate_activity_changes": "Routine-change time gate",
    "max_shift_minutes": "Max shift (min)",
    "soft_penalty": "Soft penalty",
    "hard_penalty": "Hard penalty",
    "deviation_chance": "Deviation chance",
    "event_trigger_scale": "Event trigger scale",
    "event_trigger_cap": "Event trigger cap",
    "daily_planning": "Daily planning",
    "anchor_minutes": "Anchor granularity (min)",
    "random_delay_max_minutes": "Max random delay (min)",
    "autoregressive": "Base on yesterday",
    "flexible": "Flexible schedule",
    "min_items": "Min items",
    "max_items_": "Max items",
    "max_time_shift_minutes": "Max shift (min)",
    "min_gap_minutes": "Min gap (min)",
    "allow_insertions": "Allow new activities",
    "min_anchor_match": "Anchor match floor",
    "spontaneity": "Spontaneity",
    "base_thought_chance": "Base stray-thought chance",
    "max_thought_chance": "Stray-thought chance cap",
    "social_boost": "Social boost",
    "low_self_control_boost": "Low self-control boost",
    "stress_boost": "Stress boost",
    "fatigue_boost": "Fatigue boost",
    "hunger_boost": "Hunger boost",
    "impulse_activity_chance": "Impulsive action chance",
    "random_action_chance": "Random action chance",
    "max_override_bonus": "Override bonus cap",
    "concurrency": "Concurrency",
    "performance": "Runtime timings",
    "sample_limit": "Recent timing samples",
    "cognition_cache": "Cognition cache",
    "cognition_cache.action_space": "Cache candidate actions",
    "cognition_cache.location_bias": "Cache location preferences by activity",
    "cognition_cache.event_effect": "Reuse event assessments",
    "cognition_cache.policy_effect": "Reuse policy assessments",
    "cognition_cache.max_entries": "Maximum cached assessments",
    "run_manifest": "Run manifest",
    "html_report": "HTML report",
    "partial_write": "Partial manifest at start",
    "degraded_failure_share": "Lost-request share for 'degraded'",
    "day_routine_workers": "Schedule generation workers",
    "external_rag": "External sources for residents",
    "bootstrap": "Provide background information at startup",
    "use_seed_script": "Use the seed script",
    "only_when_empty": "Only when empty",
    "profile_items": "Profile items",
    "web_items": "Web items",
    "use_web_search": "Use web search",
    "prefer_cached_news": "Prefer cached news",
    "max_chars_per_item": "Per-item char cap",
    "runtime_absorb": "Keep absorbing during the run",
    "daily_quota_per_agent": "Per-resident daily quota",
    "local_physical": "Local environment perception",
    "home": "Per-agent home design + at-home perception",
    "home.llm_enrich": "Polish the procedural home via LLM",
    "home.record_observations": "Append per-tick home observations",
    "home.inject_into_perception": "Add the home snippet to perception",
    "record_occupancy": "Record where everyone is",
    "travel.business": "Business travel",
    "travel.leisure": "Leisure travel",
    "use_profile_income": "Use the income the profile states",
    "profile_income_jitter": "Income jitter",
    "location_assignment": "Home & workplace assignment",
    "location_assignment.mode": "Assignment mode",
    "workplace_candidates": "Workplace candidates (0 = all)",
    "home_candidates": "Home candidates (0 = all)",
    "distance_decay": "Distance decay (workplace)",
    "home_distance_decay": "Distance decay (home)",
    "traffic": "Road congestion",
    "traffic.alpha": "BPR alpha",
    "traffic.beta": "BPR beta",
    "traffic.decay": "Congestion carry-over",
    "agents_represent": "Travellers per resident",
    "local_physical.capacity": "Venue capacity",
    "local_physical.capacity.categories": "Capped categories",
    "local_physical.capacity.agents_represent": "People per resident (blank = traffic's)",
    "local_physical.capacity.redirect_top_k": "Alternatives tried before refusing",
    "local_physical.rooms": "Rooms",
    "max_congestion": "Congestion ceiling",
    "mode_pcu": "Car-equivalents per mode",
    "road_capacity": "Capacity by road class",
    "suppress_rush_hour_mult": "Stand down the static rush-hour multiplier",
    "crowd_busy_ratio": "Busy threshold",
    "crowd_packed_ratio": "Packed threshold",
    "inject_into_perception": "Include surroundings in resident observations",
    "crowd_anomaly_ratio": "Anomalous crowding threshold",
    "crowd_anomaly_jump": "Crowding spike threshold",
    "anomaly": "Anomaly detection",
    "intraday_threshold": "Intraday shock threshold",
    "distributed": "Distributed relay",
    "cluster": "Cluster name",
    "node_id": "Node ID",
    "local_agent_ids": "Local residents",
    "peer_agent_ids": "Peer residents",
    "send_probability": "Send probability",
    "max_outbound_per_step": "Max outbound per step",
    "max_inbound_per_step": "Max inbound per step",
    "message_max_chars": "Message char cap",
    "fail_fast": "Fail fast",
    "relay": "Relay client",
    "server": "Relay server",
    "max_messages": "Message cap",
    "use_llm": "Generate with an LLM",
    "news": "News and search",
    "sources_path": "Source list",
    "cache_ttl_hours": "Homepage cache TTL (real hours)",
    "sources": "Information sources",
    "registry_path": "Source registry",
    "feed_cache_path": "Feed cache",
    "ttl_hours": "Fetch interval (real hours)",
    "per_source_limit": "Items kept per source",
    "feed_visit_ratio": "Read-own-feeds ratio",
    "full_read": "Fetch the article body",
    "full_read_min_chars": "Body fetch threshold (chars)",
    "diet": "Media diet",
    "max_sources": "Sources per resident",
    "en_weight": "Foreign-language weight",
    "search_api": "Search API keys",
    "brave_api_key_env": "Brave key env var",
    "tavily_api_key_env": "Tavily key env var",
    "use_cache_first": "Prefer the cache",
    "daily_chance": "Daily reading chance",
    "max_reads_per_day": "Max reads per day",
    "memory_excerpt_chars": "Excerpt length written to memory",
    "user_agent": "User-Agent",
    "info_seek": "Active search",
    "base_daily_chance": "Daily base chance",
    "max_seeks_per_day": "Max searches per day",
    "preferred_sites_per_agent": "Preferred sites per resident",
    "prefer_source_visit_ratio": "Direct source-visit ratio",
    "engines": "Search engines",
    "max_results": "Result count",
    "content_timeout": "Body-text timeout",
    "content_max_chars": "Body-text char cap",
    "x_mcp": "X / MCP",
    "bearer_token_env": "Token env var",
    "min_interval_seconds": "Min interval (s)",
    "cooldown_on_429_seconds": "429 cool-down (s)",
    "cache_ttl_seconds": "Cache TTL (s)",
    "contextual_keywords": "Contextual keywords",
    "contextual_max_keywords": "Keyword cap",
    "event_driven": "Event-driven search",
    "max_extra_seeks_per_day": "Extra searches per day cap",
    "stress_threshold": "Stress threshold",
    "curiosity_threshold": "Curiosity threshold",
    "trigger_chance_on_event": "Trigger chance",
    "intervention": "Recommendation and intervention",
    "recommendation": "Recommendation",
    "source_weights": "Source weights",
    "relational": "Acquaintance sources",
    "personalized": "Personalised sources",
    "headline": "Headline sources",
    "exposure_control": "Exposure suppression",
    "toxicity_threshold": "Toxicity threshold",
    "misinformation_threshold": "Misinformation threshold",
    "suppression_factor": "Suppression strength",
    "stance": "Stance update",
    "alpha": "Inertia coefficient",
    "positive_keywords": "Positive terms",
    "negative_keywords": "Negative terms",
    "toxicity_keywords": "Toxicity terms",
    "misinformation_keywords": "Misinformation terms",
    "objectives": "Objective weights",
    "cross_viewpoint_weight": "Cross-viewpoint weight",
    "engagement_weight": "Engagement weight",
    "toxicity_penalty_weight": "Toxicity penalty weight",
    "misinformation_penalty_weight": "Misinformation penalty weight",
    "interests": "Interests and growth",
    "daily_insert_chance": "Daily new-interest chance",
    "weekend_boost": "Weekend boost",
    "progress_minutes_per_step": "Progress per step (min)",
    "evolution": "Interest turnover",
    "goals": "Goal system",
    "review_interval_days": "Review interval (days)",
    "event_review_severity": "Event-triggered review threshold",
    "max_life_goals": "Life goal cap",
    "max_long_term": "Long-term goal cap",
    "max_short_term": "Short-term goal cap",
    "max_daily_progress_delta": "Daily progress cap",
    "review_log_keep": "Review records kept",
    "relevance_floor": "Relevance floor",
    "relevance_cap": "Relevance cap",
    "max_reviews_per_day": "Daily review cap",
    "human_realism": "Human realism",
    "max_extra_calls_per_agent_day": "Extra calls per resident per day",
    "max_episodes_per_agent": "Episodes per resident cap",
    "daily_consolidation_top_k": "Daily consolidation count",
    "salience_threshold": "Salience threshold",
    "decay_half_life_days": "Decay half-life (days)",
    "recall": "Recall",
    "base_top_k": "Base recall",
    "max_top_k": "Recall cap",
    "planning_top_k": "Recall when planning",
    "action_top_k": "Recall when acting",
    "reflection_top_k": "Recall when reflecting",
    "interview_top_k": "Recall when interviewed",
    "surface_min_score": "Minimum score to surface",
    "effect_scale": "Effect scale",
    "review": "Review",
    "behavior": "Behaviour dynamics",
    "habit_learning_rate": "Habit formation rate",
    "habit_min_occurrences": "Occurrences to become a habit",
    "inertia_weight": "Inertia weight",
    "decision_noise": "Decision noise",
    "fatigue_work_gain": "Fatigue gain from work",
    "fatigue_sleep_recovery": "Recovery from sleep",
    "self_control_recovery": "Self-control recovery",
    "time_pressure_decay": "Time-pressure decay",
    "commitment_weights": "Commitment weights",
    "high": "High",
    "medium": "Medium",
    "low": "Low",
    "avoidance_bonus_scale": "Avoidance bonus scale",
    "need_weights": "Need weights",
    "energy": "Energy",
    "hunger": "Hunger",
    "social_need": "Social",
    "dynamic_behavior": "Dynamic behaviour",
    "travel": "Leaving the city",
    "max_away_share": "Max share away",
    "fare_per_km": "Fare per km",
    "daily_surcharge": "Daily cost away",
    "paid_leave_days_per_year": "Paid leave days a year",
    "compress_away_days": "Compress days away",
    "obligation_threshold": "Obligation threshold",
    "daily_prob_over_threshold": "Daily chance once due",
    "min_cash_months": "Cash floor (months)",
    "base_daily_prob": "Base daily chance",
    "rail": "Rail", "air": "Air",
    "extensions": "Extension hooks",
    "strict": "Strict mode",
    "hooks": "Hook table",
    "collaboration": "Collaboration sessions",
    "sessions_dir": "Session directory",
    "max_concurrent_sessions": "Concurrent session cap",
    "max_context_events": "Context event cap",
    "step_retries": "Step retries",
    "discussion": "Discussion",
    "default_rounds": "Default rounds",
    "min_rounds": "Min rounds",
    "max_rounds": "Max rounds",
    "crowdsourcing": "Swarm crowdsourcing",
    "max_pool_size": "Maximum participants",
    "max_participants_per_round": "Participants per round cap",
    "max_parallel_calls": "Parallel model calls",
    "default_strategy": "Default crowd strategy",
    "learning_rate": "Bid learning rate",
    "real_work": "Real work execution",
    "queue_path": "Task queue",
    "artifacts_dir": "Artifacts directory",
    "capabilities_cache": "Capability cache",
    "max_concurrent_tasks": "Concurrent task cap",
    "task_timeout_seconds": "Task timeout (s)",
    "tick_ingest_limit": "Ingest per tick cap",
    "adapters": "Adapters",
    "web_design": "Web design",
    "code": "Coding",
    "write_pytest": "Write tests too",
    "content": "Copywriting",
    "teaching": "Teaching",
    "market": "Job market",
    "seed_path": "Seed file",
    "store_path": "Store file",
    "browse_top_k": "Listings browsed",
    "max_taken_per_agent_per_day": "Jobs taken per resident per day",
    "browse_probability_base": "Base browsing chance",
    "expire_after_sim_days": "Expire after (days)",
    "resident_feed": "Online Community",
    "moltbook": "Moltbook",
    "accounts_path": "Accounts file",
    "moltbook.log_dir": "Action log directory",
    "submolt": "Default submolt",
    "min_post_interval_seconds": "Min seconds between posts",
    "compose_with_llm": "Model writes the post",
    "read_feed": "Read the feed after posting",
    "feed_limit": "Feed posts read",
    "timeout_seconds": "Request timeout (s)",
    "auto_replenish": "Auto-replenish",
    "replenish_threshold": "Replenish threshold",
    "external_hooks": "External hooks",
    "webhook_url": "Webhook URL",
    "mcp_server": "MCP service",
    "llm": "Language models",
    "providers": "Available backends",
    "routing": "Task routing",
    "default": "Default backend",
    "tasks": "Per-task override",
    "model_name": "Legacy model name",
    "ollama_url": "Legacy Ollama URL",
    "llm_timeout": "Legacy timeout (s)",
    "authorization_scheme": "Auth scheme",
    "authorization_retry_schemes": "Auth retry schemes",
    "include_x_api_key": "Send x-api-key",
    "economy": "Economy / money system",
    "public_sector": "Public sector",
    "public_sector.modules": "Public service modules",
    "public_sector.modules.opinion": "Public opinion module",
    "public_sector.modules.elections": "Elections module",
    "public_sector.modules.services": "Public services switch",
    "public_sector.options": "Government options",
    "public_sector.options.deficit_policy": "Deficit policy",
    "public_sector.options.deficit_limit": "Deficit limit",
    "public_sector.options.admin_cost_rate": "Administrative cost rate",
    "public_sector.options.execution_rate": "Policy implementation rate",
    "public_sector.options.execution_delay_days": "Policy implementation delay (days)",
    "media": "Public media",
    "media.outlets": "Media outlets",
    "media.auto_digest": "Daily digests",
    "media.reach": "Message reach",
    "media.reach.attention_floor": "Attention floor",
    "media.reach.attention_weight": "Attention weight",
    "media.reach.interest_bonus": "Interest bonus",
    "media.reach.broadcast_bonus": "Broadcast bonus",
    "media.effects": "Exposure effects",
    "media.effects.base_scale": "Base effect size",
    "media.effects.stress_cap": "Stress cap per message",
    "media.effects.emotion_cap": "Emotion cap per message",
    "media.effects.econ_cap": "Economic security cap per message",
    "media.effects.identity_cap": "City identity cap per message",
    "media.effects.daily_stress_cap": "Daily stress cap",
    "media.effects.daily_emotion_cap": "Daily emotion cap",
    "media.effects.daily_econ_security_cap": "Daily economic security cap",
    "media.effects.daily_city_identity_cap": "Daily city identity cap",
    "media.effects.credibility_floor": "Credibility floor",
    "media.effects.credibility_weight": "Credibility weight",
    "government": "Government in office",
    "announce": "Tell residents daily",
    "public_sector.schedule": "Changes of government",
    "governments": "Governments",
    "policies": "Policies",
    "public_sector.modules": "Optional subsystems",
    "public_sector.options": "Options",
    "public_sector.modules.opinion": "Public opinion",
    "public_sector.modules.elections": "Elections",
    "public_sector.modules.services": "Civic services",
    "public_sector.options.deficit_policy": "Deficit policy",
    "public_sector.options.deficit_limit": "Deficit warning line",
    "public_sector.options.admin_cost_rate": "Administration cost rate",
    "public_sector.options.execution_rate": "Policy progress rate",
    "public_sector.options.execution_delay_days": "Policy delay (days)",
    "public_sector.options.opinion_source": "Where the attitude comes from",
    "public_sector.options.elections_mode": "How an election happens",
    "name": "Name",
    "income_tax_exemption": "Income-tax threshold (CNY/month)",
    "income_tax_rate_scale": "Income-tax burden (× baseline)",
    "social_insurance_rate_scale": "Social-insurance contributions (× baseline)",
    "medical_reimbursement": "Medical reimbursement [min, max]",
    "min_hourly_wage": "Minimum hourly wage",
    "unemployment_benefit_daily": "Unemployment benefit (CNY/day)",
    "pension_daily": "Pension (CNY/day)",
    "basic_income_daily": "Basic income (CNY/day)",
    "medical_reimbursement_range": "Medical reimbursement range",
    "currency": "Currency",
    "tax": "Income tax",
    "monthly_exemption": "Monthly exemption",
    "default_special_deduction": "Special deductions",
    "brackets": "Bracket table [cap, rate, quick deduction]",
    "social_insurance": "Social insurance (employee share)",
    "pension_rate": "Pension",
    "medical_rate": "Medical",
    "unemployment_rate": "Unemployment",
    "work_injury_rate": "Work injury",
    "maternity_rate": "Maternity",
    "housing_fund_rate": "Housing fund (employee)",
    "housing_fund_employer_rate": "Housing fund (employer)",
    "base_cap": "Contribution base cap",
    "base_floor": "Contribution base floor",
    "spending": "Spending",
    "engel_curve": "Engel curve [income, food share, savings rate]",
    "budget_template": "Budget allocation template",
    "income_elasticity": "Income elasticity",
    "daily_variance": "Daily variance",
    "investment": "Investment",
    "asset_returns": "Asset returns [mean, volatility]",
    "portfolio_profiles": "Portfolio profiles",
    "auto_save_enabled": "Automatic saving",
    "checking_buffer_months": "Current-account buffer (months)",
    "market_correlation": "Market common-factor correlation",
    "credit": "Credit",
    "credit_limit_months": "Credit limit (months)",
    "annual_interest_rate": "Annual interest rate",
    "hardship_liquidity_months": "Hardship liquidity (months)",
    "min_spend_factor": "Minimum spend factor",
    "macro": "Macro cycle",
    "initial_inflation_rate": "Initial inflation rate",
    "economy.macro.inflation": "Endogenous inflation",
    "economy.macro.inflation.driver": "Driver",
    "economy.macro.inflation.anchor": "Inflation anchor (annual)",
    "economy.macro.inflation.sensitivity": "Gap sensitivity",
    "economy.macro.inflation.baseline_days": "Demand baseline days",
    "economy.macro.inflation.window_days": "Demand window days",
    "economy.macro.inflation.natural_unemployment": "Natural unemployment (phillips)",
    "economy.macro.inflation.suppress_phase_expense_mult": "Suppress the phase expense multiplier",
    "economy.macro.inflation.wage_indexation": "Wage indexation share",
    "initial_unemployment_rate": "Initial unemployment rate",
    "unemployment_from_agents": "Count unemployment from the residents",
    "cycle_phase_duration_days": "Phase duration range (days)",
    "phases": "Phase order",
    "phase_effects": "Per-phase effects",
    "income_mult": "Income multiplier",
    "expense_mult": "Spending multiplier",
    "layoff_risk": "Layoff chance",
    "raise_chance": "Raise chance",
    "industry_conditions": "Industry conditions",
    "expansion": "Expansion",
    "peak": "Peak",
    "contraction": "Contraction",
    "trough": "Trough",
    "conservative": "Conservative",
    "moderate": "Moderate",
    "aggressive": "Aggressive",
    "shocks": "Shock events",
    "layoff_base_prob": "Layoff base probability",
    "raise_base_prob": "Raise base probability",
    "medical_emergency_prob": "Medical emergency probability",
    "medical_cost_range": "Medical cost range",
    "year_end_bonus_enabled": "Year-end bonus",
    "year_end_bonus_months": "Year-end bonus (months)",
    "economy.routing": "Payment routing",
    "merchant_labor_share": "Merchant labour share",
    "landlord_share": "Landlord share",
    "landlord_keywords": "Landlord keywords",
    "friend_loans": "Loans between acquaintances",
    "max_outstanding_months": "Max outstanding (months)",
    "lender_buffer_months": "Lender buffer (months)",
    "willingness_factor": "Lending willingness factor",
    "sectors": "Opening balances by sector",
    "initial_firms_balance": "Opening business balance",
    "initial_government_balance": "Opening government balance",
    "initial_bank_balance": "Opening bank balance",
    "initial_savings_months_min": "Opening savings floor (months)",
    "initial_savings_months_max": "Opening savings cap (months)",
    "inheritance_enabled": "Enable inheritance / family assets",
    "inheritance_base_probability": "Inheritance base probability",
    "inheritance_age_peak_low": "Inheritance age peak floor",
    "inheritance_age_peak_high": "Inheritance age peak cap",
    "inheritance_ratio_min": "Inheritance multiple floor",
    "inheritance_ratio_max": "Inheritance multiple cap",
    "inheritance_hukou_bonus": "Hukou bonus",
    "hours_per_step": "Hours per step",
    "work_days_per_month": "Work days per month",
    "work_hours_per_day": "Work hours per day",
    "rent_income_ratio": "Rent-to-income ratio",
    "daily_utilities_cost": "Daily utilities",
    "base_living_cost_per_hour": "Base living cost per hour",
    "min_hourly_income": "Minimum hourly income",
    "income_volatility": "Income volatility",
    "target_work_hours_per_day": "Target work hours",
    "asset_safety_days": "Asset safety days",
    "income_seek_threshold": "Money-seeking threshold",
    "income_seek_probability_scale": "Money-seeking probability scale",
    "income_seek_activities": "Money-seeking activity terms",
    "expense_ranges": "Spending ranges by category",
    "external_environment": "External environment generator",
    "max_events_per_tick": "Max events per tick",
    "generator": "Generation method",
    "history_days": "Look-back days",
    "natural": "Natural events",
    "daily_weather_chance": "Daily weather chance",
    "extreme_chance": "Extreme weather chance",
    "weather_states": "Weather states and weights",
    "extreme_events": "Possible extreme events",
    "economic": "Economic events",
    "daily_market_volatility": "Daily market volatility",
    "daily_market_drift": "Daily market drift",
    "market_news_threshold_pct": "Market report threshold (%)",
    "macro_event_chance": "Macro event chance",
    "macro_events": "Possible economic events",
    "political": "Policy events",
    "daily_policy_chance": "Daily policy chance",
    "technology": "Technology events",
    "work_technology": "Workplace technology rollout",
    "workplace_coverage": "Share of workplaces with access (0–1)",
    "launch_day": "First day of access",
    "work_technology.industry": "Eligible industry (empty for all)",
    "adoption_probability": "Daily probability of using the tool (0–1)",
    "task_minutes": "Unassisted working minutes per task",
    "time_saving": "Fraction of working time saved (0–1)",
    "daily_tech_chance": "Daily technology chance",
    "tech_events": "Possible technology events",
    "intraday": "Intraday shocks",
    "natural_shock_chance": "Natural shock chance",
    "economic_shock_chance": "Economic shock chance",
    "political_shock_chance": "Policy shock chance",
    "technology_shock_chance": "Technology shock chance",
    "environment": "Legacy environment events",
    "event_chance": "Event chance",
    "natural_events": "Possible natural events",
    "social_events": "Possible social events",
    "external_environment_service": "External environment service (client)",
    "fallback_to_empty": "Skip the day’s events if the service is unavailable",
    "environment_server": "External environment service (local server)",
    "family": "Households",
    "overrides_path": "Hand-pinned households (file)",
    "marital_status_bands": "Marital status distribution (by age band)",
    "cohabitation": "Unmarried cohabitation",
    "age_min": "Start age",
    "age_max": "End age",
    "share": "Share",
    "pairing": "Spouse matching",
    "prefer_in_sim": "Prefer pairing inside the run",
    "in_sim_pair_share": "In-run pairing share",
    "max_age_gap": "Max age gap",
    "spouse_age_gap_mean": "Mean spouse age gap",
    "same_district_bonus": "Same-district weighting",
    "fertility": "Fertility",
    "p_any_child": "Chance of having children (by age band)",
    "p_second_child": "Second-child chance",
    "p_third_child": "Third-child chance",
    "parent_age_at_first_birth": "Age range at first birth",
    "coresident_child_max_age": "Max age of a co-resident child",
    "coresidence": "Co-residence",
    "with_parents_local": "Local hukou living with parents",
    "with_parents_migrant": "Migrant hukou living with parents",
    "shared_rental_share": "Shared-rental share",
    "multigen_base": "Base three-generation chance",
    "multigen_with_young_child": "Three-generation chance with a young child",
    "young_child_max_age": "Young-child age cap",
    "elder_with_child_age": "Age an elder moves in with a child",
    "elder_with_child_share": "Elders living with a child share",
    "duties": "Household duties",
    "school_age_max": "School-age cap",
    "preschool_age_max": "Preschool-age cap",
    "elder_care_age": "Age at which an elder needs care",
    "family.finance": "Household finances",
    "pooling_rate": "Partner pooling rate",
    "child_cost_monthly": "Monthly cost per child",
    "preschool_extra_monthly": "Extra monthly cost, preschool",
    "elder_support_monthly": "Elder support (monthly)",
    "elder_support_min_age": "Age support begins",
    "coresident_elder_monthly": "Monthly cost, co-resident elder",
    "shared_rent_discount": "Shared-rent discount",
    "spouse_bailout_enabled": "Partner covers a cash gap",
    "dual_income_security_bonus": "Dual-income security bonus",
    "sole_earner_stress": "Sole-earner stress",
    "family.events": "Household events",
    "daily_probability": "Daily event chance per household",
    "contagion_enabled": "Enable in-household mood contagion",
    "remote_contagion_weight": "Remote-family contagion strength",
    "family.members_as_agents": "Family members as residents",
    "min_child_age": "Youngest child promoted",
    "min_elder_age": "Youngest elder promoted",
    "max_new_agents": "Most new residents",
    # Health
    "health": "Health",
    "phys_baseline": "Physical baseline",
    "mental_baseline": "Mental baseline",
    "age_decline_start": "Age where decline starts",
    "age_decline_per_year": "Decline per year",
    "phys_floor": "Physical floor",
    "mental_floor": "Mental floor",
    "phys_recovery_rate": "Physical recovery speed",
    "mental_recovery_rate": "Mental recovery speed",
    "stress_phys_drag": "Stress drag on the body",
    "stress_mental_drag": "Stress drag on the mind",
    "fatigue_phys_drag": "Fatigue drag on the body",
    "social_mental_recovery": "Recovery from social contact",
    "chronic_prevalence_scale": "Chronic-disease prevalence scale",
    "max_chronic": "Most chronic conditions",
    "illness_daily_probability": "Daily chance of a sudden illness",
    "illness_recovery_days": "Days to heal on your own",
    "illness_severity_drop": "Severity lost per day",
    "illness_phys_drag": "How hard illness suppresses the body",
    "clinic_cost": "Cost of one clinic visit",
    "clinic_interval_days": "Days between clinic visits",
    "medication_cost": "Monthly medication per condition",
    "medication_interval_days": "Days between medication refills",
    "checkup_cost": "Cost of one checkup",
    "checkup_interval_days": "Days between checkups",
    "sick_leave_phys_threshold": "Health level that triggers sick leave",
    # Top-level groups that had no label of their own.
    "city_news": "City news",
    "event_impact": "Event impact cascade",
    "twin": "Twin world",
    "replan": "Replanning",
    "openclaw": "OpenClaw bridge",
    "spatial_preferences": "Spatial preferences",
    "transport_habit": "Transport habits",
    "car_ownership": "Car ownership",
    "two_wheeler_ownership": "Two-wheeler ownership",
    "mode_choice": "Travel mode choice",
    "organizations": "Persistent organizations",
    "moral": "Moral orientation",
    "agent_import_output_dir": "Imported-residents output directory",
    "network_output_dir": "Social-network output directory",
    "state_output_dir": "State output directory",
    # Economy: expense ranges / budget template / income elasticity share one
    # vocabulary but play different roles, so each is labelled by full path.
    "economy.expense_ranges.food": "Food · spending range",
    "economy.expense_ranges.clothing": "Clothing · spending range",
    "economy.expense_ranges.transport": "Transport · spending range",
    "economy.expense_ranges.housing": "Housing · spending range",
    "economy.expense_ranges.leisure": "Leisure · spending range",
    "economy.expense_ranges.education": "Education · spending range",
    "economy.expense_ranges.healthcare": "Healthcare · spending range",
    "economy.expense_ranges.misc": "Miscellaneous · spending range",
    "economy.spending.budget_template.food": "Food · budget share",
    "economy.spending.budget_template.housing": "Housing · budget share",
    "economy.spending.budget_template.transport": "Transport · budget share",
    "economy.spending.budget_template.clothing": "Clothing · budget share",
    "economy.spending.budget_template.leisure": "Leisure · budget share",
    "economy.spending.budget_template.education": "Education · budget share",
    "economy.spending.budget_template.healthcare": "Healthcare · budget share",
    "economy.spending.budget_template.misc": "Miscellaneous · budget share",
    "economy.spending.income_elasticity.food": "Food · income elasticity",
    "economy.spending.income_elasticity.housing": "Housing · income elasticity",
    "economy.spending.income_elasticity.transport": "Transport · income elasticity",
    "economy.spending.income_elasticity.clothing": "Clothing · income elasticity",
    "economy.spending.income_elasticity.leisure": "Leisure · income elasticity",
    "economy.spending.income_elasticity.education": "Education · income elasticity",
    "economy.spending.income_elasticity.healthcare": "Healthcare · income elasticity",
    "economy.spending.income_elasticity.misc": "Miscellaneous · income elasticity",
    # Economy: hukou bonus / asset returns / portfolios.
    "economy.inheritance_hukou_bonus.urban": "Urban hukou bonus",
    "economy.inheritance_hukou_bonus.city": "City hukou bonus",
    "economy.inheritance_hukou_bonus.town": "Town hukou bonus",
    "economy.inheritance_hukou_bonus.rural": "Rural hukou bonus",
    "economy.inheritance_hukou_bonus.village": "Village hukou bonus",
    "economy.investment.asset_returns.deposits": "Deposits · return range",
    "economy.investment.asset_returns.funds": "Funds · return range",
    "economy.investment.asset_returns.stocks": "Stocks · return range",
    "economy.investment.portfolio_profiles.conservative.deposits": "Conservative · deposits share",
    "economy.investment.portfolio_profiles.conservative.funds": "Conservative · funds share",
    "economy.investment.portfolio_profiles.conservative.stocks": "Conservative · stocks share",
    "economy.investment.portfolio_profiles.moderate.deposits": "Moderate · deposits share",
    "economy.investment.portfolio_profiles.moderate.funds": "Moderate · funds share",
    "economy.investment.portfolio_profiles.moderate.stocks": "Moderate · stocks share",
    "economy.investment.portfolio_profiles.aggressive.deposits": "Aggressive · deposits share",
    "economy.investment.portfolio_profiles.aggressive.funds": "Aggressive · funds share",
    "economy.investment.portfolio_profiles.aggressive.stocks": "Aggressive · stocks share",
    "economy.macro.industry_conditions.tech": "Tech industry conditions",
    "economy.macro.industry_conditions.finance": "Finance industry conditions",
    "economy.macro.industry_conditions.medical": "Medical industry conditions",
    "economy.macro.industry_conditions.education": "Education industry conditions",
    "economy.macro.industry_conditions.service": "Services industry conditions",
    "economy.macro.industry_conditions.trade": "Trade industry conditions",
    # Environment: traffic.
    "traffic.mode_pcu.car": "Car · passenger-car equivalent",
    "traffic.mode_pcu.taxi": "Taxi · passenger-car equivalent",
    "traffic.mode_pcu.bus": "Bus · passenger-car equivalent",
    "traffic.mode_pcu.e-bike": "E-bike · passenger-car equivalent",
    "traffic.mode_pcu.bike": "Bicycle · passenger-car equivalent",
    "traffic.mode_pcu.walk": "Walking · passenger-car equivalent",
    "traffic.mode_pcu.metro": "Metro · passenger-car equivalent",
    "traffic.road_capacity.arterial": "Arterial road · one-way capacity",
    "traffic.road_capacity.collector": "Collector road · one-way capacity",
    "traffic.road_capacity.local": "Local road · one-way capacity",
    "traffic.road_capacity.road": "Road · one-way capacity",
    # Environment: spatial preferences / transport habits / vehicle ownership.
    "spatial_preferences.anomaly_weight": "Anomalous-place weight",
    "spatial_preferences.avoid_threshold": "Avoidance threshold",
    "spatial_preferences.half_life_days": "Preference half-life (days)",
    "transport_habit.deviation_probability": "Chance of deviating from the usual habit",
    "car_ownership.pivot_income_multiple": "Income multiple at which a car is bought",
    "car_ownership.spread": "Car-ownership spread",
    "car_ownership.driving_age": "Minimum driving age",
    "two_wheeler_ownership.pivot_income_multiple": "Income multiple at which a two-wheeler is bought",
    "two_wheeler_ownership.spread": "Two-wheeler ownership spread",
    "two_wheeler_ownership.riding_age": "Minimum riding age",
    "mode_choice.scored": "Pick travel mode by score",
    # Big Five: correlations between personality dimensions.
    "personality.sampling.correlations.oc": "Openness × Conscientiousness correlation",
    "personality.sampling.correlations.oe": "Openness × Agreeableness correlation",
    "personality.sampling.correlations.oa": "Openness × Extraversion correlation",
    "personality.sampling.correlations.on": "Openness × Neuroticism correlation",
    "personality.sampling.correlations.ce": "Conscientiousness × Emotional stability correlation",
    "personality.sampling.correlations.ca": "Conscientiousness × Agreeableness correlation",
    "personality.sampling.correlations.cn": "Conscientiousness × Neuroticism correlation",
    "personality.sampling.correlations.ea": "Extraversion × Agreeableness correlation",
    "personality.sampling.correlations.en": "Extraversion × Neuroticism correlation",
    "personality.sampling.correlations.an": "Agreeableness × Neuroticism correlation",
    # Travel away.
    "travel.business.days": "Business trip · days away",
    "travel.family.days": "Family visit · days away",
    "travel.leisure.days": "Leisure trip · days away",
    # Health / family / organizations / event impact.
    "health.chronic_onset_daily_probability": "Daily probability of a chronic illness",
    "health.clinic_phys_threshold": "Health level that triggers a clinic visit",
    "family.members_as_agents.elders": "Co-resident elders become residents too",
    "organizations.governance.threshold": "Vote threshold",
    "organizations.governance.voting_days": "Voting days",
    "organizations.seeds": "Starting organizations",
    "organizations.participation": "Member voice and exit",
    "organizations.founding": "Resident charters",
    "organizations.elections": "Leadership elections and recall",
    "organizations.elections.term_days":"Term of office (days)",
    "organizations.elections.voting_days":"Election voting period (days)",
    "organizations.diffusion":"Institutional learning",
    "organizations.diffusion.observe":"Observe published peer outcomes",
    "organizations.diffusion.visible_days":"Publication visibility (days)",
    "organizations.opinions":"Perceived majority",
    "organizations.opinions.feedback":"Release anonymous feedback",
    "organizations.opinions.minimum":"Minimum responses to release",
    "organizations.agenda":"Public agenda",
    "organizations.agenda.slots":"Daily display slots",
    "organizations.agenda.ranking":"Issue ranking",
    "organizations.agenda.days":"Petition period (days)",
    "organizations.collective":"Collective action",
    "organizations.collective.workers":"Volunteers needed",
    "organizations.collective.cost_cents":"Project cost (cents)",
    "organizations.collective.duration":"Pledge period (days)",
    "organizations.mobility":"Intergenerational mobility",
    "organizations.mobility.bequests":"Transfer positive checking balances to children at death",
    "organizations.labor":"Collective bargaining",
    "organizations.labor.days":"Days per negotiation stage",
    "organizations.delivery":"Policy delivery",
    "organizations.delivery.budget_cents":"Funding per agency (cents)",
    "organizations.delivery.grant_cents":"Grant per applicant (cents)",
    "organizations.delivery.capacity":"Cases per day",
    "organizations.delivery.days":"Processing period (days)",
    "organizations.migration":"Intercity moves",
    "organizations.migration.cities":"City identifiers within the world",
    "organizations.budget":"Participatory budget",
    "organizations.budget.budget_cents":"Maximum reserve per community (cents)",
    "organizations.spillover":"Network spillover experiment",
    "organizations.spillover.amount_cents":"Transfer per recipient (cents)",
    "organizations.spillover.seed":"Assignment seed",
    "organizations.factions": "Issue coalitions",
    "organizations.norms": "Shared space norms",
    "organizations.norms.observe": "Observe other members",
    "organizations.norms.feedback": "Allow praise and reminders",
    "organizations.norms.window_days": "Observation window (days)",
    "organizations.norms.threshold_percent": "Minimum share of members (%)",
    "organizations.business": "Company operations",
    "organizations.business.capacity": "Initial daily capacity",
    "organizations.business.unit_cost_cents": "Unit production cost (cents)",
    "organizations.business.price_cents": "Initial unit price (cents)",
    "organizations.business.equipment_cents": "Cost per additional unit of capacity (cents)",
    "organizations.business.bankruptcy_days": "Consecutive days of unpaid payroll before bankruptcy",
    "organizations.agreements": "Organization agreements and succession",
    "organizations.agreements.decision_days": "Signing period (days)",
    "organizations.founding.minimum_members": "Minimum founding members",
    "organizations.founding.recruitment_days": "Recruitment period (days)",
    "organizations.participation.petition_days": "Days for signing a petition",
    "organizations.participation.petition_percent": "Signatures required (%)",
    "event_impact.appraisal.llm_enabled": "Let a model appraise the impact",
    "event_impact.appraisal.llm_min_severity": "Lowest severity that calls the model",
    "event_impact.appraisal.max_events_per_step": "Events appraised per step",
    "event_impact.cascade.max_impacts_per_event": "Impacts cascaded per event",
    # Language models / OpenClaw / twin.
    "llm.routing.fallback": "Backup model service if a call fails",
    "llm.routing.tasks.schedule": "Model service for scheduling",
    "llm.providers.deepseek_flash.thinking": "Deep thinking",
    "llm.providers.deepseek_pro.thinking": "Deep thinking",
    "llm.providers.glm_5.thinking": "Deep thinking",
    "openclaw.auth_tokens": "Auth tokens",
    "openclaw.id_range_start": "First resident id",
    "openclaw.push_tick_to_relay": "Push ticks to the relay",
    "openclaw.bridge_defaults.poll_interval_seconds": "Poll interval (seconds)",
    "openclaw.bridge_defaults.openclaw_gateway_url": "Gateway URL",
    "openclaw.bridge_defaults.openclaw_timeout": "Gateway timeout (seconds)",
    "openclaw.bridge_defaults.max_inbound_per_cycle": "Messages received per cycle",
    "twin.root": "Twin data root",
    "twin.bindings_path": "Bindings file path",
    "twin.snapshot_ttl_minutes": "Snapshot lifetime (minutes)",
    "twin.max_snap_km": "Maximum match distance (km)",
    # Schedule replanning.
    "replan.defer_gap_minutes": "Deferral gap (minutes)",
    # Intermediate groups. A group is a collapsible block in the tree, so it is
    # a thing the reader sees and needs a name for — the same argument as for a
    # leaf. The provider entries double as the backend roster.
    "llm.providers.ollama_local": "Local Ollama (Gemma3n)",
    "llm.providers.ollama_gemma4": "Local Ollama (Gemma 4)",
    "llm.providers.ollama_qwen": "Local Ollama (Qwen3.5)",
    "llm.providers.omlx_qwen": "Local MLX server (Qwen3.5)",
    "llm.providers.openai_gpt": "OpenAI (GPT-5.4)",
    "llm.providers.chatgpt_subscription": "ChatGPT subscription (via Codex)",
    "llm.providers.minimax": "MiniMax (M2.7)",
    "llm.providers.deepseek_flash": "DeepSeek (Flash)",
    "llm.providers.deepseek_pro": "DeepSeek (Pro)",
    "llm.providers.glm_5": "Zhipu GLM-5",
    "llm.providers.local_qwen4b": "Local vLLM (Qwen3 4B)",
    "event_impact.appraisal": "Event appraisal",
    "event_impact.cascade": "Impact cascade",
    "openclaw.bridge_defaults": "Bridge defaults",
    "organizations.governance": "Organization governance",
    "public_sector.governments.baseline": "Status quo",
    "public_sector.governments.welfare": "Welfare state",
    "public_sector.governments.minimal": "Minimal state",
    "public_sector.governments.developmental": "Developmental state",
    "public_sector.governments.austerity": "Austerity state",
    "public_sector.governments.basic_income": "Basic income pilot",
}

#: ``MANUAL_HELP`` twin, key for key. Anything absent falls back to the
#: Chinese; the extracted source comments have no English at all, by design
#: (see :func:`help_en_for`).
MANUAL_HELP_EN: dict[str, str] = {
    "agent_ids": (
        "A count of 7 selects the first seven residents. In an ID list, [7] selects only "
        "resident 7 and [1, 3, 5] selects three residents."
    ),
    "sim_days": (
        "How many days to simulate. Longer runs usually take more time and model calls with "
        "the same settings."
    ),
    "seconds_per_day": (
        "Real seconds per simulated day. This sets the pace during real-time runs and only "
        "affects playback otherwise."
    ),
    "simulate_realtime": (
        "Turn on to pace the simulation for live viewing. Turn off to proceed as soon as "
        "each step finishes."
    ),
    "print_agent_profile": (
        "Print every resident's profile to the terminal before starting. For debugging — it "
        "makes the log long."
    ),
    "time_step_minutes": (
        "The granularity of intra-day progress. Blank means advancing only at the times the "
        "schedule names; 60 means one step per hour — the smaller the step, the more LLM "
        "calls per day."
    ),
    "time_grid_snap": (
        "Snap everyone's schedule to the grid above. Without it the set of moments is “the "
        "grid ∪ each person's own times”, which explodes as the population grows; with it the "
        "count is fixed at 1440/step, which is what makes 100+ residents runnable at all. The "
        "cost is that intra-day times get moved."
    ),
    "long_run": (
        "Fast-forward summarizes each resident once per step and skips activities within the "
        "day. Use it for long-term changes. Run step by step to see when people leave home "
        "or whom they meet."
    ),
    "long_run.enabled": (
        "Skip individual activities within the day. Monthly and yearly steps automatically enable fast-forward."
    ),
    "long_run.unit": (
        "Choose day, month or year for each step. Month and year automatically enable "
        "fast-forward and produce one summary per resident per month or year."
    ),
    "long_run.brief_llm": (
        "Have a model write the briefing (costly, detailed) or assemble it by rule (no calls, "
        "dry)."
    ),
    "long_run.max_state_delta": (
        "How much a state variable may move in one fast-forward step. Stops mood jumping from "
        "0.2 to 0.9 inside a day; month and year steps relax it automatically (×2 / ×3), "
        "because the change is accumulated over the whole span."
    ),
    "long_run.randomness": (
        "How random the fast-forward is: higher means more frequent shocks and wider state "
        "swings. 0 = fully deterministic, so the same seed always reproduces. At coarse "
        "granularity the expected number of shocks scales with the days per step."
    ),
    "long_run.brief_max_chars": (
        "Character cap on each daily briefing; anything over is truncated."
    ),
    "long_run.period_brief_max_chars": (
        "Character cap on a monthly briefing; the yearly one gets 1.5× this."
    ),
    "long_run.hook_chunk_days": (
        "At coarse granularity, how often the day-boundary hooks (economic settlement, "
        "interest decay, household costs) are caught up. Capped at 30 so one block spans at "
        "most one month-end settlement — otherwise a year-long run would deduct a single "
        "day's rent."
    ),
    "simulation_mode": (
        "Use individual to simulate each resident separately. In group mode, most residents "
        "update together by group. This requires daily fast-forward and is unsuitable for "
        "tracing person-to-person spread."
    ),
    "group": (
        "The cohort tier. In group mode it carries the population; in an individual run, "
        "`enabled` only records cohort statistics each day."
    ),
    "group.enabled": (
        "Individual runs only: record each day how the population clusters and drifts, "
        "changing nothing. Group mode does not need it."
    ),
    "group.cohort_axes": (
        "What residents are grouped by. Empty = age band × industry × hukou. Finer cohorts "
        "cost more calls and describe their members better."
    ),
    "group.min_cohort_size": "Cells smaller than this are merged into the nearest cohort.",
    "group.materialization_budget": (
        "How many residents run the ordinary fast-forward brief each day: focal residents and "
        "the audit sample first, then those their cohort describes worst. This, not the "
        "cohort count, is what the run costs."
    ),
    "group.audit_fraction": (
        "Share of the town sampled each day to check the cohorts: they run individually and "
        "their own change is compared with what their cohort predicted. Without it a group run "
        "reports no error at all."
    ),
    "group.focal_ids": "Residents who always run individually — the people a study follows.",
    "group.max_state_delta": "How far one cohort may move its members in a day.",
    "group.residual_alarm": (
        "Audit residual (summed over the state variables) above which a cohort counts as "
        "mis-describing its members."
    ),
    "group.audit_boost_factor": (
        "After an alarm, that cohort's audit sample is multiplied by this for the next day."
    ),
    "group.audit_boost_max": "Ceiling on that multiplier.",
    "group.audit_cooldown_days": (
        "Days under the alarm before a raised audit steps back down."
    ),
    "calendar": (
        "The simulation calendar: which day it starts, what weekday that is, and which days "
        "count as the weekend. Weekends change the schedule template and the chance of going "
        "out."
    ),
    "calendar.start_date": "The opening date. `today` uses today's real date.",
    "calendar.start_weekday": (
        "What weekday day 1 is. It also decides which later days fall on a weekend."
    ),
    "calendar.weekend_days": (
        "Which days count as the weekend. Weekend schedule templates and activity weights "
        "differ from weekdays."
    ),
    "external_rag": (
        "The channel that feeds outside material to residents: a batch of background at the "
        "start, with optional continuous absorption during the run."
    ),
    "external_rag.top_k": (
        "How many pieces of external material a recall may return. Raising it takes prompt "
        "room away from the resident's own memories."
    ),
    "external_rag.bootstrap": (
        "Give each resident a batch of background material before the run, so they do not all "
        "look newborn on day one."
    ),
    "external_rag.runtime_absorb": (
        "At each day boundary, fetch a small batch of fresh material relevant to the current "
        "growth goals. Off by default; turning it on adds network requests."
    ),
    "background": (
        "The period setting of the whole world, present in every thinking prompt. Changing it "
        "means changing the social environment the residents live in."
    ),
    "csv_path": (
        "The residents' initial state table (nine 0–1 variables). A different path means a "
        "different set of people."
    ),
    "md_path": "The resident profile document. This is the file Agent Studio edits.",
    "map_path": "The virtual map definition, used only when map_mode = virtual.",
    "real_routes": "Route tick-level trips on the city’s offline street network and replay the recorded path.",
    "map_mode": (
        "A procedurally generated grid map (`virtual`) or the real OSM road network (`real`). "
        "`real` is more faithful but the map data has to be fetched by a script first."
    ),
    "real_map_path": (
        "Path to the real map data bundle, used only when map_mode = real. A missing file "
        "falls back to the virtual map."
    ),
    "stateful": (
        "Keep memory across runs. With this off every run starts from blank memory, which "
        "suits a clean controlled experiment."
    ),
    "run_output_dir": (
        "Root of the run artifact tree — memory, logs, diaries, charts, the economy ledger. "
        "Selecting a city repoints this at output/cities/<slug>/, so two cities never share "
        "one memory store or one world clock."
    ),
    "memory_dir": (
        "Where memory and the vector store land on disk. A different directory is a different "
        "set of memories; the old one stays."
    ),
    "log_dir": "Run log directory.",
    "diary_output_dir": "Where each resident's daily diary is written.",
    "environment_output_dir": "Where environment events are written.",
    "visualization": (
        "Trace visualisation: whether to record per-frame positions, where to write them, and "
        "how often to flush."
    ),
    "visualization.flush_every_frames": (
        "How many frames to accumulate before writing. Lower is more live but writes to disk "
        "more often."
    ),
    "environment_config_path": (
        "Where the environment config file lives. Note: this file overrides CONFIG last, so "
        "any key it sets cannot be changed from above."
    ),
    "memory_model_version": (
        "The memory format version. A change to it means old memories are incompatible and a "
        "reset is needed first."
    ),
    "require_clean_reset_on_memory_model_change": (
        "Fail loudly when the memory format changed but nothing was reset, rather than "
        "forcing old memories through and producing strange results."
    ),
    "vector_db_path": (
        "The memory vector store file. Deleting it wipes all long-term memory."
    ),
    "vector_db_dim": (
        "Vector dimensionality. Changing it invalidates the existing store, which must be "
        "rebuilt."
    ),
    "vector_db_top_k": (
        "How many memories a retrieval returns. Higher means longer, costlier prompts."
    ),
    "vector_db_max_chars": "Character cap on a single memory as it goes into the store.",
    "vector_db_embedding_provider": (
        "How text becomes a vector: `hash` is a dependency-free but crude bag-of-words hash; "
        "`llm` calls the model's embedding API for much better retrieval, at a cost per "
        "entry."
    ),
    "memory": (
        "Memory mechanics: how a recall is scored, how often memories are consolidated, and "
        "when forgetting starts."
    ),
    "memory.salience_weight": (
        "Score recalls on “how important was this” and “how long ago” as well as textual "
        "similarity. Off falls back to pure similarity."
    ),
    "memory.decay_halflife_days": (
        "Half-life of a memory's weight, in days. Lower means only recent things come to "
        "mind."
    ),
    "memory.growth_boost": (
        "Memories relevant to the current growth goals are ranked higher."
    ),
    "memory.consolidation": (
        "Periodically summarise recent scattered episodes into one long-term memory — the "
        "“sleep on it” pass."
    ),
    "memory.decay": (
        "Periodically drop memories that have not been recalled in a long time and were not "
        "important, so the store does not grow without bound."
    ),
    "memory.skill_consolidation": (
        "Periodically settle repeatedly-performed activities into a private skill."
    ),
    "skills": (
        "The skill library: where shared skills are read from, whether to inject them into "
        "the thinking and work prompts, and how many at a time."
    ),
    "skills.auto_search": (
        "When a resident takes on work, search the whole skill library for the skills that fit "
        "the task (off = only the skills they already hold). A skill used in work that was "
        "delivered is attached to the resident."
    ),
    "skills.online": (
        "When local skills leave free slots, search skills.sh. Only the SKILL.md text is "
        "downloaded, never executed, and cached in cache_dir. Needs the network; off by default."
    ),
    "policy_events": (
        "Policy events scheduled in advance. They fire on time, for “with policy / without "
        "policy” controlled experiments."
    ),
    "life_events": (
        "You can add life events for a resident during a run. The simulation checks for "
        "pending events at the next step."
    ),
    "life_events.severity_state_amplify": (
        "How much an event's severity amplifies its state impact. 0 = the state effect is the "
        "same however severe the event."
    ),
    "life_events.reshape": (
        "A severe event rewrites the rest of that day's schedule directly, rather than "
        "rolling once for “change plans?” — otherwise a high-commitment activity always wins "
        "and someone carries on to the office after a disaster."
    ),
    "life_events.aftermath": (
        "The wake of a severe event persists for several days, decaying daily, and enters "
        "later plans as a “you have not recovered yet” constraint."
    ),
    "event_impact": (
        "Events change the world, and each resident reads the same event differently: the "
        "event's objective impacts are scaled by that person's appraisal of them."
    ),
    "event_impact.enabled": (
        "Off = events stay a line of prompt text plus a fixed set of state deltas."
    ),
    "event_impact.appraisal": (
        "How an event is read: the rule layer always runs, the model layer only above a "
        "severity floor."
    ),
    "event_impact.appraisal.llm_min_severity": (
        "Below this severity the model is not asked at all — the rule layer answers on its "
        "own. Small things are not worth a model call."
    ),
    "event_impact.appraisal.max_events_per_step": (
        "How many events one resident may be assessed against in a single step."
    ),
    "event_impact.cascade.max_impacts_per_event": (
        "How many impacts one event may land. The most strongly felt ones win."
    ),
    "event_impact.output_dir": (
        "Where the event responses are recorded (thought, appraisal, plan, what actually "
        "landed). Empty = the plugin's own directory."
    ),
    "routine_change": "How likely a resident is to deviate from their schedule.",
    "routine_change.enabled": (
        "Off means everyone follows their schedule exactly, as if wound up."
    ),
    "routine_change.base_chance": (
        "The baseline chance, at each moment, of changing plans when nothing has happened."
    ),
    "routine_change.event_boost": (
        "How much a nearby event raises the chance of changing plans."
    ),
    "routine_change.policy_boost": (
        "How much a policy event raises the chance of changing plans."
    ),
    "routine_change.max_chance": (
        "Cap on the chance of changing plans, so the boosts cannot stack into “certain "
        "chaos”."
    ),
    "routine_change.randomness": (
        "The overall “how loose is the schedule” knob, 0–1. Higher is more impulsive: "
        "high-commitment activities are abandoned more readily and there is more aimless "
        "restlessness. 0 = strictly the tuned defaults. Sleeping hours are unaffected."
    ),
    "routine_change.severity_pivot": (
        "An event only starts pushing toward a change of plans once its severity passes this. "
        "Anything below counts as 0."
    ),
    "time_plausibility": "Whether a resident's behaviour belongs to the hour it happens in.",
    "time_plausibility.enabled": (
        "Off returns the simulator to its old behaviour: the model may put anything at any "
        "hour."
    ),
    "time_plausibility.repair_schedule": (
        "Move a schedule item whose hour contradicts its activity back into that activity's "
        "window (“work lunch” at 08:30 becomes 10:30)."
    ),
    "time_plausibility.gate_actions": (
        "De-weight actions that make no sense at this hour instead of deleting them, so they "
        "stay possible — just unlikely."
    ),
    "time_plausibility.gate_activity_changes": (
        "Refuse a new activity a routine change proposes when it contradicts the clock."
    ),
    "time_plausibility.max_shift_minutes": (
        "How far one schedule item may be moved. An item that cannot be placed within this "
        "distance stays where it is — a resident's activity is never dropped."
    ),
    "time_plausibility.min_gap_minutes": "Minimum gap between two schedule items.",
    "time_plausibility.soft_penalty": (
        "Weight penalty for an action just outside its window (a little early or late)."
    ),
    "time_plausibility.hard_penalty": (
        "Weight penalty for an action clearly out of place (a work wrap-up at 06:00)."
    ),
    "time_plausibility.deviation_chance": (
        "The chance that an implausible hour survives anyway. The randomness is bounded, not "
        "removed: odd hours are rare, not impossible."
    ),
    "daily_planning": "How each morning's schedule is drawn up.",
    "daily_planning.autoregressive": (
        "Draft today from what actually happened yesterday, so changes accumulate day by day; "
        "off returns to a fixed template every morning, which resets the life each day."
    ),
    "daily_planning.flexible.min_anchor_match": (
        "How much of a newly drafted schedule must still sit on the baseline anchors to be "
        "accepted; otherwise it is rejected back to the baseline. Lower = freer days, but "
        "also more drift."
    ),
    "spontaneity": (
        "Spontaneity: whether a stray thought arrives and something else gets done on the "
        "spur of the moment. Stress, fatigue and hunger all push these chances up."
    ),
    "concurrency": (
        "Concurrency. Serial by default so the same seed reproduces; parallel is faster but "
        "intra-day ordering is no longer strictly consistent."
    ),
    "concurrency.day_routine_workers": (
        "Worker threads during daily schedule generation. Bounded by what the model server "
        "can take concurrently."
    ),
    "performance": "Inclusive stage, model-task and memory-search timings; cumulative reports use the records directory.",
    "performance.enabled": "Record runtime timings without changing model calls or simulation decisions.",
    "cognition_cache": (
        "Reuse event and policy assessments within a day and optionally reuse actions across days. "
        "Fast-forward runs do not use this cache."
    ),
    "cognition_cache.enabled": (
        "Off by default. Reusing an assessment saves a model call but can reduce random variation "
        "and change the course of a simulation. State updates still run at every tick."
    ),
    "cognition_cache.event_effect": "Reuse the same resident's assessment of a recurring event.",
    "cognition_cache.policy_effect": "Reuse the same resident's assessment of an unchanged policy.",
    "cognition_cache.action_space": "Requires the master switch. Batch missing daily activities using the resident profile. Current memory informs selection. This changes how candidates are generated.",
    "cognition_cache.location_bias": "Requires the master switch. Reuse preferences for matching residents, places, maps, activities and choices. Stateful runs save these preferences in the world memory directory.",
    "cognition_cache.max_entries": "Maximum number of assessments held in memory across all residents in this run.",
    "performance.sample_limit": "Recent samples per operation for P50/P95 (1–4096). Collection covers agents.built through on_simulation_end; final plots/narrative are excluded. Nested timing categories overlap.",
    "run_manifest": (
        "Structured end-of-run summary written under output/run_manifests/: git commit, "
        "dependency versions, seed, effective config, LLM stats, and artefact index. Six "
        "months later this is what tells you which run produced which output."
    ),
    "run_manifest.enabled": "Whether to write the JSON manifest at all.",
    "run_manifest.output_dir": "Where the JSON (and optional HTML) go.",
    "run_manifest.html_report": (
        "Also render a single-file HTML report next to the JSON. Self-contained; opens "
        "offline with a double-click."
    ),
    "run_manifest.partial_write": (
        "Snapshot a partial manifest at run start. Costs nothing on success; on a crash it "
        "leaves a breadcrumb showing what the run was about to do."
    ),
    "run_manifest.degraded_failure_share": (
        "A finished run is marked 'degraded' instead of 'ok' when more than this share of "
        "its model requests failed on every provider, fallbacks included — those decisions "
        "fell back to heuristic defaults."
    ),
    "llm": (
        "Set up available models, then select a default and any task-specific models."
    ),
    "llm.providers": (
        "List available models and store their keys in environment variables. For group "
        "interviews, set vision to indicate image support or leave it unset to infer support "
        "from the name. Text-only models receive image descriptions."
    ),
    "llm.routing": "Choose a model for each task. Tasks without an assignment use the default.",
    "llm.routing.default": (
        "Tasks without an individual assignment use this model."
    ),
    "llm.routing.tasks": (
        "List only tasks that need a different model. For example, assign scheduling to a "
        "local model."
    ),
    "model_name": (
        "Legacy single-model field, effective only on the old code paths that do not go "
        "through llm.routing."
    ),
    "ollama_url": (
        "Legacy Ollama URL, effective only on the old code paths that do not go through "
        "llm.routing."
    ),
    "llm_timeout": (
        "Legacy global timeout (seconds). New code uses each provider's own timeout."
    ),
    "economy.use_profile_income": (
        "Pay each resident the income their own profile states, instead of working "
        "a salary out from their job title. With this off the ledger and the "
        "resident's self-description disagree — measured across 326 residents they "
        "correlated at only 0.31, the ledger paid 1.39x the stated figure at the "
        "median, and the income spread the population was built with was flattened. "
        "A profile that states no income falls back to the job band either way."
    ),
    "economy.profile_income_jitter": (
        "How far a salary may sit either side of the stated figure, so a town is not "
        "made of exact round numbers. 0 pays the stated figure exactly."
    ),
    "location_assignment": (
        "Where residents end up living and working. \"nearest\" gives everyone with "
        "the same kind of job the closest matching building, which piles most of the "
        "town into a handful of addresses and leaves most roads empty. \"gravity\" "
        "picks among nearby candidates, favouring larger places and closer ones. "
        "Changing this changes who lives and works where, so earlier runs are not "
        "directly comparable."
    ),
    "traffic": (
        "Whether the roads get busy. Trips agents actually made this tick are added up "
        "per road, and a road carrying more than it can handle slows the next trip "
        "down. Off by default — switching it on changes every journey time, so runs "
        "made before and after are not comparable."
    ),
    "traffic.agents_represent": (
        "How many real travellers one simulated resident stands for. The population is "
        "a sample, so at 1 the roads are always empty and nothing ever gets congested. "
        "This is a modelling dial, not a fact about the town: never argue a result from "
        "one value of it — show that the result holds across a range."
    ),
    "traffic.suppress_rush_hour_mult": (
        "The old fixed peak-hour slowdown is a stand-in for the very thing this layer "
        "now works out from actual traffic. Leave this on, or peak hours are penalised "
        "twice. Taxi peak fares are a pricing rule and are unaffected either way."
    ),
    "local_physical": (
        "What a resident perceives about where they are: how crowded it is, whether it is "
        "open. With this off they know nothing about their surroundings."
    ),
    "local_physical.record_occupancy": (
        "Write the head count per location, every tick, to output/records. The perception "
        "loop already works this out and then throws it away; this keeps it. Off by default "
        "\u2014 it is one row per tick and nothing but the Track B redistribution analysis "
        "reads it."
    ),
    "local_physical.capacity": (
        "A full venue turns people away. A trip to a shop or leisure place whose crowd would "
        "exceed its capacity goes to the nearest place of the same kind that is open and has "
        "room, or is refused and the resident stays put. Off by default: it changes who is "
        "where, so runs before and after are not comparable."
    ),
    "local_physical.capacity.categories": (
        "Which kinds of place can be full. Homes, work, school, hospitals and stations are "
        "never capped: being turned away from those is not something this models."
    ),
    "local_physical.capacity.agents_represent": (
        "How many real people one resident stands for when counting a crowd. Blank uses the "
        "road-congestion value. A modelling knob: at 1 a 600-person venue never fills in a "
        "500-resident town, so any finding about refusals must hold across several values."
    ),
    "local_physical.capacity.redirect_top_k": (
        "How many nearby places of the same kind to try before refusing. 0 refuses at once."
    ),
    "local_physical.rooms": (
        "Off by default. When enabled, encounters require a shared room. Neighbors in "
        "separate flats no longer meet just because they share a building. Venue limits are "
        "divided by room area. Keep this setting the same across runs you compare."
    ),
    "home": (
        "Designs each agent's home (rooms, furniture, ambiance) and feeds an at-home "
        "snippet (current room + lighting/sound/temperature/tidiness) into perception "
        "when the resident is actually at their home node. Procedural and deterministic by "
        "default so two runs with the same seed produce the same homes; ``llm_enrich`` "
        "optionally polishes furniture names and the home's overall vibe."
    ),
    "home.llm_enrich": (
        "Polish the procedural home with a single LLM call per agent (furniture names + a "
        "one-line vibe). Off by default \u2014 the procedural output is already useful and "
        "the polish call does not affect at-home observation, only the prose."
    ),
    "home.inject_into_perception": (
        "Whether to inject the at-home room/ambiance line into the agent's perception "
        "context. Off keeps the snapshot recorded but out of the prompt."
    ),
    "home.record_observations": (
        "Append one observation row per tick to ``output/home/agent_<id>.jsonl``. The "
        "loop already computes the snapshot for perception; this keeps it for downstream "
        "analysis (the at-home dashboard panel reads the same file)."
    ),
    "anomaly": (
        "What counts as an “anomaly”. Ordinary rain and small market moves do not; extreme "
        "weather, accidents and high-severity events do. This only tunes *how* an anomaly is "
        "judged — how strongly they react to one is fixed in the behaviour code."
    ),
    "distributed": (
        "When several machines run a simulation together, specify their residents and the "
        "relay address. Leave off when using one machine."
    ),
    "news.enabled": (
        "Off means residents read no news at all and the outside world is invisible to them."
    ),
    "news.use_cache_first": (
        "Prefer cached news over going to the network every time. Saves time and quota at the "
        "cost of freshness."
    ),
    "news.daily_chance": "The chance each resident reads the news on a given day.",
    "news.max_reads_per_day": (
        "How many items one resident may read per day, so nobody doomscrolls all day."
    ),
    "news.info_seek": (
        "Active search: not only what they happen to see, but what they go looking for. This "
        "is the bulk of the network requests."
    ),
    "news.info_seek.search_api": (
        "Which environment variables hold the Brave / Tavily API keys. The keys "
        "themselves live in .env or the environment, never here."
    ),
    "news.cache_ttl_hours": (
        "How often the homepages in the source list are re-fetched, in real hours. "
        "Restarting a run ten times in an afternoon does not change the homepages ten times."
    ),
    "news.sources": (
        "The information-source layer: news RSS, Reddit / Hacker News, the Weibo / Baidu / "
        "Bilibili hot lists and trade sites, all in one registry. Every resident gets a "
        "media diet drawn from it by job, interests, platform dependence and openness; an "
        "active search reads from the diet first, then falls back to the homepage cache or "
        "a web search. Off = only the homepage list and search, as before."
    ),
    "news.sources.registry_path": (
        "The source registry (JSON). Adding a feed, dropping a site this network cannot "
        "reach, or retagging a source is an edit here, not a code change."
    ),
    "news.sources.ttl_hours": (
        "How often one source is really fetched again, in real hours. However fast the "
        "simulation runs, the news only changes a few times an afternoon."
    ),
    "news.sources.per_source_limit": "Items kept per source; new ones push out old ones.",
    "news.sources.feed_visit_ratio": (
        "Chance that one active search reads the resident's own sources; the rest go to the "
        "homepage cache / web search. 1 = diet only, 0 = the source layer is effectively off."
    ),
    "news.sources.full_read": (
        "When a feed excerpt is short, fetch the article body before reading. Hot lists and "
        "Reddit are never fetched — those links open onto a login wall."
    ),
    "news.sources.full_read_min_chars": "Excerpts shorter than this trigger the body fetch.",
    "news.sources.diet": (
        "How a media diet is drawn: job → domain tags, interest keywords, platform "
        "dependence scaling the social share, openness widening the diet towards "
        "unrelated and foreign-language sources. Written to output/infosources/diets.json."
    ),
    "news.sources.diet.max_sources": "Sources per resident. More means a thinner share each.",
    "news.sources.diet.en_weight": (
        "Base weight of a source in a language the resident does not read natively. 0.5 "
        "gives an equally relevant English source half the chance of a Chinese one; high "
        "openness raises it."
    ),
    "news.info_seek.engines": (
        "Search engines tried in order. `x` needs a token configured; without one it is "
        "skipped silently."
    ),
    "intervention.enabled": (
        "Off takes the recommendation and intervention layer out entirely — the feed is "
        "presented as-is."
    ),
    "intervention.exposure_control": (
        "Push down the exposure of toxic and misleading content. The lower the threshold, the "
        "harder it pushes."
    ),
    "intervention.stance.alpha": (
        "Inertia in stance updates: the closer to 1, the harder a single item is to be "
        "persuaded by."
    ),
    "interests": (
        "Interests and skill growth: they appear, they get practised, and they regress when "
        "left alone too long."
    ),
    "interests.decay": (
        "An unpractised interest loses a level. `grace_days` is the reprieve; the more it has "
        "been practised, the harder it is to forget."
    ),
    "interests.evolution": (
        "The interests themselves turn over: old ones retire and new ones are “caught” from "
        "friends."
    ),
    "goals": (
        "Three tiers of goal (life / long-term / short-term). It sits upstream of the daily "
        "schedule — what gets scheduled depends on what the current goals are."
    ),
    "goals.review_interval_days": (
        "How many days between goal reviews. A review calls a model, so a shorter interval "
        "costs more."
    ),
    "goals.event_review_severity": (
        "An event above this severity triggers an unscheduled review immediately rather than "
        "waiting for the next cycle."
    ),
    "goals.max_reviews_per_day": (
        "How many periodic reviews may happen per simulated day (event-triggered ones are "
        "exempt). Anyone over the limit is pushed to the next day, so a large population does "
        "not all burn money on the same one."
    ),
    "human_realism": (
        "The master switch and parameters for experience accumulation and habit/need "
        "dynamics."
    ),
    "human_realism.dynamic_friendships": "Residents can become friends through in-person conversations and reciprocal exchanges in the online community. Inactive ties can fade.",
    "human_realism.llm.max_extra_calls_per_agent_day": (
        "How many extra model calls per resident per day are allowed in the name of realism. "
        "This is the cost gate."
    ),
    "human_realism.memory.recall": (
        "How many memories each stage recalls (planning, acting, reflecting, being "
        "interviewed). Raising them all = longer prompts everywhere."
    ),
    "human_realism.behavior.habit_learning_rate": (
        "How fast habits form. Higher means a few repetitions are enough to set one."
    ),
    "human_realism.behavior.habit_min_occurrences": (
        "Minimum repetitions of one action to form a habit. It must also account for more than "
        "half of recent choices in that context. The window holds twice this many choices."
    ),
    "human_realism.behavior.inertia_weight": (
        "Inertia weight: higher means a stronger pull to carry on with whatever is already "
        "underway."
    ),
    "human_realism.behavior.decision_noise": (
        "Decision noise: higher is less predictable, and also less like having a stable "
        "personality."
    ),
    "human_realism.behavior.commitment_weights": (
        "How hard high / medium / low-commitment activities are to interrupt."
    ),
    "human_realism.behavior.need_weights": (
        "Which of energy, hunger and social need interrupts the current activity most "
        "readily."
    ),
    "dynamic_behavior": (
        "Spontaneous impulses, chance encounters, need-driven interruptions and "
        "environment-triggered changes of plan — off makes people look very regimented."
    ),
    "travel": (
        "Residents leave town for a few days — a business trip, a visit to family in "
        "another province, a holiday — and come back. While away they hold no place in "
        "the city, meet nobody here, and add nothing to the roads. Off by default: it "
        "changes who is present on any given day, so earlier runs are not comparable."
    ),
    "travel.max_away_share": (
        "Ceiling on how many residents may be out of town at once. Without it three "
        "independent triggers can empty the city."
    ),
    "travel.family.obligation_threshold": (
        "How much relationship obligation makes an in-person visit due. Obligation "
        "towards neglected family already rises every day; this is what finally spends it."
    ),
    "travel.family.daily_prob_over_threshold": (
        "Once obligation is past the threshold, the chance of actually setting off on "
        "any given day. People go within the week; they do not leave the moment the "
        "guilt lands."
    ),
    "travel.business.base_daily_prob": (
        "Base chance of a work trip on a weekday, then modulated by occupation — sales, "
        "trade and consulting run far above the average."
    ),
    "travel.leisure.min_cash_months": (
        "Nobody travels for pleasure while liquid savings cover fewer months of spending "
        "than this."
    ),
    "travel.daily_surcharge": (
        "Daily lodging and eating-out cost while away, settled through the economy's "
        "conserved spending channel."
    ),
    "travel.paid_leave_days_per_year": (
        "Working days a family visit or holiday may take as paid annual leave per "
        "simulated year; each pays one day's salary (gross monthly / working days a "
        "month). Later ones are unpaid. 5 is the statutory minimum for 1–10 years of "
        "service. Business trips are work, and weekends are not leave."
    ),
    "travel.compress_away_days": (
        "A day out of town skips the daily routine and the per-step perceive / plan / "
        "act / reflect calls; one day digest (one model call) writes a memory and a "
        "bounded state change instead. The ledger, the timeline and the end-of-day "
        "summary carry on as usual."
    ),
    "travel.fare_per_km": (
        "One-way fare per kilometre (rail or air). A modelling guess: it decides whether "
        "a trip is expensive, and supports no conclusion of its own."
    ),
    "extensions": (
        "Custom extension hooks, written as \"module:function\". With `strict` on, a hook "
        "that fails to load aborts the run instead of being skipped silently."
    ),
    "collaboration": (
        "Concurrency, context length and retry count for multi-agent sessions (discussions, "
        "cooperation tasks)."
    ),
    "collaboration.max_concurrent_sessions": (
        "How many collaboration sessions run at once. Each one is burning model calls, so "
        "this is the cost gate."
    ),
    "collaboration.discussion.default_rounds": (
        "How many rounds a discussion runs by default. Rounds × participants is the total "
        "call count."
    ),
    "crowdsourcing": (
        "Swarm crowdsourcing: one task handed to a large pool of residents who answer it "
        "independently, get scored, and — over several rounds — the pool narrows towards "
        "whoever did well."
    ),
    "crowdsourcing.max_pool_size": (
        "How many residents one crowd session may draw from. The pool is what makes this "
        "‘crowdsourcing’ rather than a small group."
    ),
    "crowdsourcing.max_participants_per_round": (
        "How many residents may act in a single round. Every acting resident costs at least "
        "one model call, so this is the main cost dial."
    ),
    "crowdsourcing.max_parallel_calls": (
        "How many model calls a crowd session makes at once. Raising it shortens the wall "
        "clock but does not change the total."
    ),
    "crowdsourcing.default_strategy": (
        "Which mechanism a new crowd session uses when the caller does not pick one: "
        "market (bid-driven, arXiv:2610.22322), vote, elite or debate."
    ),
    "crowdsourcing.learning_rate": (
        "How strongly a round's local credit moves an agent's own next bid. This is the "
        "self-orchestration feedback of market-based post-training: 0 freezes the bids, "
        "1 lets one round rewrite them."
    ),
    "real_work": (
        "Real work execution: hand “work” activities to a local adapter so they actually "
        "produce code, copy or design files into artifacts_dir."
    ),
    "real_work.enabled": (
        "Off makes “work” just a word on the schedule that produces no files."
    ),
    "real_work.max_concurrent_tasks": "How many real tasks execute at once.",
    "real_work.task_timeout_seconds": (
        "Timeout for a single task. A stuck task is abandoned after this."
    ),
    "real_work.market": "A simulated job market: residents can browse it and take on tasks.",
    "real_work.external_hooks": (
        "Forward tasks to an external webhook or MCP service. Blank keeps everything local."
    ),
    "moltbook": (
        "Moltbook, the social network for AI agents. Which residents are connected is decided "
        "per resident in Agent Studio (step 7); this block says how a connected resident "
        "behaves. Every call it makes is recorded under log_dir."
    ),
    "resident_feed.enabled": "In a single-machine simulation, residents can visit the community during free time and share public posts, reply or simply read. Fast-forward samples up to 12 residents per reporting period.",
    "moltbook.enabled": (
        "Off keeps every resident off Moltbook for the next run, whatever the per-resident "
        "switches say."
    ),
    "moltbook.min_post_interval_seconds": (
        "Wall-clock spacing between two posts by the same resident. Moltbook allows one per 30 "
        "minutes; simulated days that fall inside the gap are folded into the next post."
    ),
    "moltbook.compose_with_llm": (
        "On, the model writes the day up in the resident's own voice (one call per post). Off "
        "posts a plain digest of the day's actions."
    ),
    "moltbook.read_feed": (
        "After posting, read the top of the feed and record what was seen — so the log shows "
        "what the resident read, not just what it wrote."
    ),
    "economy": (
        "The full rule set for money. What you change here is the starting condition of the "
        "next run; to act on the run already going, queue an intervention under “External → "
        "Money system”."
    ),
    "public_sector": (
        "Which government is in office and what it does. When on, it rewrites the economy's income "
        "tax, social insurance, medical reimbursement and minimum wage, and pays residents daily out "
        "of the government pool."
    ),
    "public_sector.enabled": (
        "Enables the local government and its fiscal settlement. Published national transfer standards "
        "also activate settlement for member cities when a simulation starts."
    ),
    "public_sector.government": (
        "The government in office at the start — a key from “Governments” below (e.g. welfare). A "
        "typo stops the run from starting rather than quietly running a different government."
    ),
    "public_sector.announce": (
        "On: each resident's first perception of the day carries a one-line brief of the government "
        "and its policies (and what they were last paid); a change of government is announced to "
        "everyone. Off: the policies still apply, residents just aren't told."
    ),
    "public_sector.schedule": (
        "Changes of government during the run, e.g. [{\"day\": 30, \"government\": \"welfare\", "
        "\"note\": \"election\"}]. Takes effect at the start of that day — use it to compare before "
        "and after."
    ),
    "public_sector.governments": (
        "Each government's name, platform and policies. A policy left null, or a scale of 1, keeps "
        "the economy's own setting; a transfer of 0 is not paid."
    ),
    "public_sector.modules": (
        "Which optional subsystems are assembled. Each one is a separate plugin; the core does not "
        "know they exist."
    ),
    "public_sector.modules.opinion": (
        "Assemble the public-opinion module: each resident refreshes their support for the "
        "government in office once a day, and writes it into their memory."
    ),
    "public_sector.modules.elections": (
        "Assemble the elections module: who governs can be decided by the residents' votes."
    ),
    "public_sector.modules.services": (
        "Assemble the civic-services module: schools, clinics and counters become places with a "
        "quality, a capacity and a catchment."
    ),
    "public_sector.options": "The knobs of the government itself.",
    "public_sector.options.deficit_policy": (
        "What the government does when it runs out of money: \"debt\" borrows and pays interest "
        "(the default), \"austerity\" brakes the adjustable spending, \"freeze\" refuses new decrees."
    ),
    "public_sector.options.deficit_limit": (
        "The warning line: the debt as a share of the annualized revenue. Past it, the deficit "
        "policy takes over (default 0.30)."
    ),
    "public_sector.options.admin_cost_rate": (
        "Administration costs what running the programs costs, as a share of the spending "
        "(default 2%)."
    ),
    "public_sector.options.execution_rate": (
        "How far a policy moves toward its announced value each day (default 0.25, so about eight "
        "days to ninety percent). The ministry's capacity multiplies it."
    ),
    "public_sector.options.execution_delay_days": (
        "How many days pass before a policy starts moving at all (default 1)."
    ),
    "public_sector.options.opinion_source": (
        "Where the residents' attitude comes from: \"llm\" asks the model — and falls back to the "
        "deterministic conclusion when the model is unavailable (the default); \"deterministic\" "
        "skips the model altogether, which is cheaper and exactly reproducible."
    ),
    "public_sector.options.elections_mode": (
        "How an election happens: \"off\" never (the default), \"scheduled\" when the term is up, "
        "\"event\" only when an intervention asks for one. The ballot is private first and public "
        "second, so the room's mood is not mistaken for the city's."
    ),
    "economy.social_insurance.medical_reimbursement_range": (
        "The share of a medical emergency the insurance pays, drawn from this range per event. With "
        "the public sector on, the government's policy sets it."
    ),
    "economy.enabled": (
        "Off means residents have no accounts, draw no wages and spend nothing — the economic "
        "layer is out entirely."
    ),
    "economy.hours_per_step": (
        "How many working hours one simulated step is worth. It sets both earning and "
        "spending, so changing it scales the whole economy's tempo proportionally."
    ),
    "economy.initial_savings_months_min": (
        "Opening savings floor, counted in months of spending. Together with the cap it sets "
        "the starting spread of wealth."
    ),
    "economy.initial_savings_months_max": (
        "Opening savings cap, counted in months of spending."
    ),
    "economy.inheritance_enabled": (
        "Let some residents start with family money. Off puts everyone on the same starting "
        "line, so any wealth gap has to be produced by the run itself."
    ),
    "economy.tax": (
        "Personal income tax. `brackets` is the rate table, one row per band as [upper bound, "
        "rate, quick deduction]; the last row's bound is infinite."
    ),
    "economy.tax.monthly_exemption": (
        "The monthly exemption; tax applies to income above it."
    ),
    "economy.social_insurance": (
        "The employee's share of the five insurances and the housing fund. It comes straight "
        "out of the wage and is the main gap between gross and take-home pay."
    ),
    "economy.spending": (
        "How money is spent. `engel_curve` is the empirical curve where the food share falls "
        "as income rises, one row per point as [income, food share, savings rate]."
    ),
    "economy.investment": (
        "The investment return model: mean and volatility per asset class, plus conservative "
        "/ moderate / aggressive portfolio profiles."
    ),
    "economy.credit": (
        "Credit: how much can be borrowed (as a multiple of monthly income) and at what "
        "annual rate. The higher the rate, the harder it is for a debtor to recover."
    ),
    "economy.macro": (
        "The macro cycle: expansion → peak → contraction → trough. Raise and layoff chances "
        "differ by phase."
    ),
    "economy.macro.phase_effects": (
        "In this phase, layoff_risk and raise_chance add to the monthly base probabilities "
        "of a layoff and a raise. Enter 0.01 to add one percentage point."
    ),
    "economy.macro.initial_inflation_rate": (
        "Starting annual inflation rate. On its own this number is display-only: nothing in "
        "the ledger reads it or the price index. Switch on macro.inflation for prices to reach "
        "spending."
    ),
    "economy.macro.inflation": (
        "Prices that actually reach the ledger. Spending (and rent) is multiplied by the price "
        "index, and the inflation rate is driven by the residents: by real consumption against "
        "its first-month baseline (demand), by the counted unemployment (phillips), or left to "
        "the cycle's random walk (exogenous). Off by default; runs before and after are not "
        "comparable."
    ),
    "economy.macro.inflation.driver": (
        "demand: more real spending than at the start pushes inflation up, less pulls it down. "
        "phillips: unemployment above its natural rate pulls inflation down. exogenous: the old "
        "random walk, now priced in."
    ),
    "economy.macro.inflation.sensitivity": (
        "How strongly the gap moves inflation: 0.5 means spending 10% above baseline adds 5 "
        "points to the anchor. A guessed knob — read results across several values."
    ),
    "economy.macro.inflation.wage_indexation": (
        "Share of last month's price rise added to wages at the month-end settlement. 0: wages "
        "never follow and residents can afford less and less; 1: prices barely matter."
    ),
    "economy.macro.inflation.suppress_phase_expense_mult": (
        "Set the cycle phase's own expense multiplier to 1 while the price index is on, so the "
        "cycle does not make things dearer twice."
    ),
    "economy.macro.unemployment_from_agents": (
        "Work the unemployment figure out by counting who actually holds a job, "
        "instead of letting it drift on its own. With this off the town can report "
        "5.2% unemployment while every resident is employed. Nothing in the "
        "simulation reads the figure either way, so this only decides whether the "
        "number you are shown is true. Retirees and students stay out of the count."
    ),
    "economy.macro.initial_unemployment_rate": (
        "A business-climate indicator; on its own it costs nobody their job. What actually "
        "drives layoffs is each phase's layoff_risk."
    ),
    "economy.shocks": (
        "Individual-level accidents: layoffs, raises, medical emergencies. Layoff and raise "
        "chances (here and each phase's layoff_risk / raise_chance) are per resident per "
        "month; the medical emergency chance is per resident per day."
    ),
    "economy.routing": (
        "Choose who receives each type of payment. For example, rent goes to the landlord. "
        "Other spending follows the rules here."
    ),
    "economy.friend_loans": (
        "The rules for lending between acquaintances: how many months may be owed, how much "
        "buffer the lender keeps, and how willing they are to lend."
    ),
    "economy.sectors": (
        "Opening balances of the firms / government / bank pools. Those three plus every "
        "resident account make up the system's total money, which is conserved under normal "
        "operation."
    ),
    "economy.rent_income_ratio": (
        "Rent as a share of income — the largest fixed outgoing for most residents."
    ),
    "economy.income_seek_threshold": (
        "How low assets have to fall before a resident starts actively seeking money. Higher "
        "means they start worrying about money sooner."
    ),
    "external_environment": (
        "The machine that generates weather, markets, policy and technology news each day. "
        "Those events enter every resident's situation for that day. Note: this entire "
        "subtree is supplied by data/environment_config.json, which overrides CONFIG last — "
        "changes made here are overwritten by it."
    ),
    "external_environment.generator.mode": (
        "Have an LLM invent events (more varied, costs money) or draw them by rule from the "
        "event pools (free, repetitive)."
    ),
    "external_environment.natural": (
        "Weather and extreme weather. Extreme weather is judged an anomaly and can disrupt "
        "the day's schedule outright."
    ),
    "external_environment.economic": (
        "Market moves and macro news. A move is only reported as news once it passes the "
        "threshold."
    ),
    "external_environment.political": (
        "Policy events. A policy raises everyone's chance of changing their schedule."
    ),
    "external_environment.intraday": (
        "Intraday shocks: not generated once in the morning but inserted at random through "
        "the day, which is what most readily interrupts an activity in progress."
    ),
    "external_environment_service": (
        "Take environment events from an external service instead of generating them locally. "
        "On a multi-machine run this is what lets every node see the same world."
    ),
    "external_environment_service.fallback_to_empty": (
        "If the service is unreachable, skip its events for that day and continue. "
        "When disabled, a connection failure produces an error."
    ),
    "environment": (
        "Legacy environment events, kept for compatibility. The current logic is under "
        "external_environment; with both on, events come from both."
    ),
    "family": (
        "The master switch for households. Off returns to the state before they existed: "
        "every resident single, with no family in their schedule or their accounts."
    ),
    "family.seed": (
        "A different number resamples the households. Under the same seed a given resident "
        "gets the same family on every run."
    ),
    "family.overrides_path": (
        "Households pinned by hand under “Agent Studio → Social · Relationships” live in this "
        "file. Households are regenerated every run, and records in this file win over the "
        "automatic sampling, so a hand-pinned household is never overwritten. Deleting the "
        "file restores full automatic generation."
    ),
    "family.marital_status_bands": (
        "The never-married / married / divorced / widowed split within each age band. This "
        "table decides how many people are still single — to marry the city later, raise "
        "`never` in the 25–34 band."
    ),
    "family.pairing.in_sim_pair_share": (
        "What share of married residents have another resident on the roster as their spouse "
        "(rather than someone off-screen). Note: drawing a few dozen people from a city of "
        "ten million, the real chance of them being married to each other is essentially zero "
        "— this value is a deliberate trade to keep family interaction inside the simulation, "
        "not a demographic fact. Set it to 0 for the demographically pure run, where every "
        "spouse is off-screen."
    ),
    "family.pairing.max_age_gap": (
        "The largest age gap at which two residents can be paired as spouses. Lowering it "
        "leaves fewer possible pairs, and the rest get off-screen spouses."
    ),
    "family.fertility.p_any_child": (
        "The chance of having at least one child, per age band. Lowering it across the board "
        "is a low-fertility experiment — fewer children means less school-run in the schedule "
        "and less childcare cost on the books."
    ),
    "family.fertility.coresident_child_max_age": (
        "A child above this age counts as having moved out: still family, but no longer "
        "co-resident, and no longer generating childcare duties or costs."
    ),
    "family.coresidence.with_parents_local": (
        "How many never-married residents with local hukou live with their parents. Migrant "
        "hukou uses the value below; the large gap between the two is deliberate."
    ),
    "family.coresidence.multigen_with_young_child": (
        "The chance an elder moves in to help when there is a preschool-age child. Three "
        "generations under one roof in a Chinese city is mostly driven by “somebody has to "
        "watch the child”, not by a free-floating household-type share."
    ),
    "family.duties.max_per_day": (
        "How many household duties may be pushed into the schedule prompt in a day. Raise it "
        "and the schedule fills with chores; set it to 0 to keep the family relationships but "
        "leave the schedule alone."
    ),
    "family.finance.pooling_rate": (
        "When a partner is short of cash, the largest share of their own surplus the other "
        "will put in. It is a transfer between the two accounts and creates no money."
    ),
    "family.finance.child_cost_monthly": (
        "Monthly cost per child (childcare, tuition, sundries). It is split by income among "
        "the earners in the household and flows through the economy module's normal spending "
        "path."
    ),
    "personality.channels": (
        "Rules affect actions, spending and mood. The prompt switch adds situational "
        "personality cues to decisions. It is off by default and does not remove the "
        "resident’s existing personality description. Voice affects only diary style. Toggle "
        "each separately to distinguish behavior changes from writing style."
    ),
    "action_space.activities_per_call": (
        "Maximum activities to generate per model call. Larger batches produce longer "
        "replies that can exceed the output limit. Reduce this number if replies get cut "
        "off."
    ),
    "personality.profile_path": (
        "Each resident's five personality scores (z-scores; positive is high, negative is "
        "low). Calibrated once offline by scripts/calibrate_big5.py from the “personality and "
        "emotional traits” passage in their profile, then frozen here and only read at run "
        "time: rescoring on every start would cost money and would stop two runs on the same "
        "seed from matching. When the file is absent, population-prior sampling is used "
        "instead."
    ),
    "personality.strength": (
        "The overall strength of the personality switch. It scales every channel together: 0 "
        "means personality has no effect while the data is still there (useful as a control "
        "group), above 1 lets personality override the situation."
    ),
    "personality.style_fit_amplitude": (
        "How much weight personality carries in choosing an action. The frame of reference is "
        "the weights already beside it: growth motivation 0.6, habit inertia about 0.9. Past "
        "0.9 personality is as strong as habit, which does not match the empirical magnitude "
        "where personality explains only ten to twenty per cent of behavioural variance. "
        "After changing it, run scripts/big5_effect_ceiling.py and check the implied "
        "correlation still lands in 0.10–0.40."
    ),
    "personality.modifier_band": (
        "Bounds on the multiplicative modifier. Modifiers of this kind act on small "
        "probabilities that compound at every time step (interruption, impulse, chance "
        "encounter), so the band is deliberately narrow — widening it goes out of control "
        "after a few dozen steps."
    ),
    "personality.residual_ratio": (
        "How much of a person's individual variation has nothing to do with personality. At "
        "0, personality and behaviour become an exact mapping and the correlation approaches "
        "1 over a long enough observation window — at which point what is being measured is "
        "the number of days, not personality."
    ),
    "personality.prompt.render_midpoint": (
        "How pronounced a dimension has to be before it is written into the prompt. It is not "
        "a hard threshold: whether it is written is drawn probabilistically, so someone "
        "exactly at the midpoint is a coin flip and the more extreme they are the more "
        "certain it becomes. A hard threshold would cut continuous personality into "
        "high/medium/low and leave a discontinuity at the boundary."
    ),
    "personality.prompt.render_spread": (
        "The width of the transition band for that probability. Narrower approaches a hard "
        "threshold; wider means even unremarkable people get a few words of description."
    ),
    "personality.prompt.floor_z": (
        "Minimum distance from the mean for adding a personality cue, measured in standard "
        "deviations and ignoring direction. Below this threshold, no cue is added even if "
        "other conditions are met."
    ),
    "personality.prompt.max_dims": (
        "How many personality descriptions one prompt may carry. These prompts already hold a "
        "dozen-odd pieces of context, and too much personality crowds out the day's actual "
        "situation — personality overriding situation is the most common distortion."
    ),
    "personality.emotion_baseline": (
        "Give mood a baseline that belongs to the individual. The original contagion only "
        "pulled people toward their neighbours' average mood with nothing pulling them back "
        "toward themselves, so over a long run the whole city's mood converged on one number "
        "and individual variation was erased. Neuroticism cannot do anything until this is "
        "fixed."
    ),
    "personality.emotion_baseline.contagion_weight": (
        "How fast someone is carried along by the mood around them. It was hardcoded at 0.1; "
        "lowering it is what lets a personal baseline pull back at all."
    ),
    "personality.emotion_baseline.recovery_rate": (
        "How far each step returns toward one's own mood baseline — the other end of the same "
        "scale as the contagion strength above. Higher is more emotionally resilient, lower "
        "is more easily carried along by those nearby."
    ),
    "personality.sampling": (
        "How personality is generated on the spot when there is no calibration file. "
        "Synthetic populations take this path — their personality descriptions are themselves "
        "templates assembled from stress and propensity to speak, so scoring them in reverse "
        "would only recover the state variables and add no information."
    ),
    "personality.sampling.correlations": (
        "The correlations between the five dimensions. They are not orthogonal: neuroticism "
        "correlates negatively with the other four, and agreeableness / conscientiousness / "
        "extraversion correlate weakly and positively with each other. Zeroing them all "
        "manufactures people who do not exist — someone both extremely neurotic and extremely "
        "emotionally stable, say."
    ),
    "personality.sampling.rescale": (
        "After sampling, pull the population back to mean 0 and standard deviation 1. With "
        "only fifty-odd people the mean itself wobbles by around 0.14 standard deviations, "
        "and without the correction a whole city can come out systematically introverted or "
        "anxious — which would be misread as a finding."
    ),
    "family.finance.elder_support_monthly": (
        "How much is sent each month to an elder who lives elsewhere. It only starts once the "
        "parents reach the age threshold below."
    ),
    "family.events.daily_probability": (
        "The chance of one household event per household per day (a child's fever, a row, a "
        "family meal). The event lands on everyone in the household at once."
    ),
    "family.members_as_agents": (
        "Turn co-resident school-age children and co-resident elders into residents in their "
        "own right, once, before day 1: their own schedule, perception, memory and place on "
        "the map, living at the household's home (a child's daytime place is the nearest "
        "school). They stay dependants in the ledger — no account; the household keeps paying "
        "for them — and never travel on their own. Off by default: every promoted member costs "
        "as much model time as any other resident."
    ),
    "family.members_as_agents.min_elder_age": (
        "Co-resident parents younger than this are often still working; they would need a job "
        "and an income of their own, so they stay off-screen."
    ),
    "family.members_as_agents.min_child_age": (
        "Co-resident children from this age up to 17 become residents (school age). Younger "
        "children stay off-screen."
    ),
    "family.members_as_agents.max_new_agents": (
        "The most such residents one run may add — a hard ceiling on the cost."
    ),
    "family.events.contagion_weight": (
        "How strongly co-resident family influence each other's mood and stress. It moves "
        "people toward each other rather than adding or subtracting out of nowhere: a "
        "household that is uniformly calm produces no drift at all. Set it to 0 to switch "
        "contagion off."
    ),
    "family.cohabitation": (
        "The people who are unmarried but living together. They get a “partner” rather than a "
        "“spouse”, and no children in common."
    ),
    "family.cohabitation.share": (
        "Of the never-married residents in this age range, how many live with a partner."
    ),
    "family.pairing": (
        "How married residents are matched to a spouse. Same-sex partnerships are not "
        "modelled; anyone who genuinely cannot be matched gets an off-screen spouse rather "
        "than being returned to single."
    ),
    "family.pairing.prefer_in_sim": (
        "Try to pair residents who are in the run with each other first. Off puts every "
        "spouse off-screen, so nobody's household contains another person who acts on their "
        "own."
    ),
    "family.pairing.spouse_age_gap_mean": (
        "How many years older an off-screen spouse is (positive means the husband is older). "
        "In-run pairing uses the two residents' real ages and is unaffected by this."
    ),
    "family.pairing.same_district_bonus": (
        "The weighting applied when two residents live in the same district. Raising it "
        "concentrates couples within a district."
    ),
    "family.fertility": (
        "Who has children, how many, and how old they are. These few knobs directly decide "
        "the school runs in the schedule and the childcare costs on the books."
    ),
    "family.fertility.p_second_child": (
        "The share of households with one child who have a second."
    ),
    "family.fertility.p_third_child": (
        "The share of households with two children who have a third."
    ),
    "family.fertility.parent_age_at_first_birth": (
        "The parents' age range at a first birth. A child's age is derived backwards from "
        "this, so raising it makes children younger overall."
    ),
    "family.coresidence": (
        "Who lives with whom. Co-residence is the crux: only family who live together share a "
        "home, generate daily care, and pass moods to each other."
    ),
    "family.coresidence.with_parents_migrant": (
        "The share of never-married residents with migrant hukou who live with their parents. "
        "Much lower than for local hukou by design."
    ),
    "family.coresidence.shared_rental_share": (
        "Among never-married residents who live neither with parents nor with a partner, how "
        "many share a rental rather than living alone. Someone in a shared rental at least "
        "has a flatmate at home."
    ),
    "family.coresidence.multigen_base": (
        "The chance an elder moves in when there is no young child."
    ),
    "family.coresidence.young_child_max_age": (
        "Up to what age a child counts as needing someone watching them all day. It affects "
        "both the three-generation chance and the childcare cost."
    ),
    "family.coresidence.elder_with_child_age": (
        "The age at which a resident may in turn move in with an adult child."
    ),
    "family.coresidence.elder_with_child_share": (
        "Of the elders who reach that age, how many actually live with an adult child."
    ),
    "family.duties": (
        "How household duties enter the schedule: the school run, homework, elder care, being "
        "home for dinner. Weekdays and weekends get different duties."
    ),
    "family.duties.school_age_max": (
        "Up to what age a child still needs the school run and help with homework. Above it "
        "only light duties such as “taking an interest in their schooling” remain."
    ),
    "family.duties.preschool_age_max": (
        "Up to what age a child counts as preschool. Preschool children take the most time "
        "and the most money, and also raise the chance of an elder moving in to help."
    ),
    "family.duties.elder_care_age": (
        "The age at which a co-resident elder generates real care duties (medication, "
        "hospital visits) rather than just shared meals."
    ),
    "family.finance": (
        "The household's money: raising children, supporting elders, and partners covering "
        "each other's shortfalls. Every flow is conserved — nothing is created or destroyed."
    ),
    "family.finance.preschool_extra_monthly": (
        "What a preschool child costs per month on top of the base (nursery, childcare)."
    ),
    "family.finance.elder_support_min_age": (
        "The age at which parents start needing support payments."
    ),
    "family.finance.coresident_elder_monthly": (
        "The monthly cost of a co-resident elder. Lower than support sent away, but not zero."
    ),
    "family.finance.shared_rent_discount": (
        "When several people live together, what percentage of a solo rent one person "
        "actually bears."
    ),
    "family.finance.spouse_bailout_enabled": (
        "When one partner runs out of cash, the other covers it first rather than letting "
        "them borrow. Off means the couple's finances are entirely separate."
    ),
    "family.finance.dual_income_security_bonus": (
        "How much economic security a second income in the household adds per day. The number "
        "is small; it works by accumulated tendency rather than a one-off jolt."
    ),
    "family.finance.sole_earner_stress": (
        "How much stress is added per day by supporting the household alone, scaled by the "
        "care burden."
    ),
    "family.events": (
        "What happens inside a household, and how a family's moods affect each other."
    ),
    "family.events.contagion_enabled": (
        "Whether the moods and stress of co-resident family affect each other."
    ),
    "family.events.remote_contagion_weight": (
        "The influence of family who live elsewhere (an adult child in another city, an ex). "
        "An order of magnitude lower than co-resident by default."
    ),
    # ---- moral character ----
    "moral": (
        "The moral orientation of each resident: the dimension Big Five cannot reach. The Dark "
        "Triad (machiavellianism, narcissism, psychopathy) decides how likely somebody is to take "
        "an unfair share under pressure; communal orientation decides how much they are willing "
        "to carry for somebody else. The whole subsystem is off by default — turning it on "
        "replaces the population, and earlier runs stop being comparable."
    ),
    "moral.enabled": (
        "Whether the moral orientation layer runs. Off by default. Once it is on, residents' action "
        "menus and both trade-off terms change, so a run that uses it should carry its own "
        "comparability epoch."
    ),
    "moral.channels": (
        "Which routes the moral orientation takes into the residents, switchable one by one. rules "
        "is deterministic — what goes on the action menu and how large the two trade-off terms are "
        "— costs nothing and reproduces exactly; prompt writes the way they deal with people into "
        "the decision prompts; voice changes only the diary. The split is what lets an experiment "
        "tell \u201cthe decisions changed\u201d apart from \u201cthe prose changed\u201d."
    ),
    "moral.profile_path": (
        "Each resident's moral scores (z scores; positive is high): mach machiavellianism, narc "
        "narcissism, psych psychopathy, communal communal orientation. When the file is absent the "
        "scores are drawn from the population prior, so a fresh clone still runs."
    ),
    "moral.output_dir": (
        "Where the scores actually in force are written out (agent_moral.csv). With that on disk, "
        "nobody can later read the run as having used somebody else's settings."
    ),
    "moral.strength": (
        "Scales every channel at once. At 0 the moral layer does nothing while the data is still "
        "there, which makes it a convenient control arm."
    ),
    "moral.amplitude": (
        "How much weight the two trade-off terms carry in \u201cwhich action gets chosen\u201d. The "
        "reference is the weights already there: growth drive 0.6, habit inertia about 0.9. "
        "Deliberately larger than the Big Five amplitude per unit of z — Big Five governs what "
        "somebody leans towards, morality governs whether they will bear a cost for somebody else, "
        "and a trade-off is not a preference: it takes two pulls arguing to be one."
    ),
    "moral.licensing_discount": (
        "How much banked moral credit suppresses the next prosocial act. This is moral licensing: "
        "somebody who has done good deeds finds the next one harder and the next bad one easier "
        "(Gino & Ariely, 2010)."
    ),
    "moral.licensing_bonus": (
        "How much banked moral credit lifts the next exploitative act. The other end of the same "
        "licensing effect: the more sure you are that you are a good person, the easier it is to "
        "let yourself go over small things."
    ),
    "moral.scarcity_damping": (
        "The tighter life gets, the less anybody can afford to help others. This wires economic "
        "insecurity into the prosocial term."
    ),
    "moral.witness_damping": (
        "With somebody watching, taking an unfair share becomes harder. This is the strongest brake "
        "in the subsystem: a private opportunity is worth roughly twice a public one, which is the "
        "direction the \u201cnobody is watching\u201d effect sizes in the literature point."
    ),
    "moral.gain_weight": (
        "How much the act gains the actor weighs in the exploitative term. An unfair share nobody "
        "gains from is not worth taking, so this decides whether it is \u201cworth it\u201d, not "
        "whether it happens."
    ),
    "moral.cost_weight": (
        "How much the act costs the actor weighs against the prosocial term. Helping at no cost is "
        "not helping, or the model would reward a kind of altruism nobody performs."
    ),
    "moral.credit_gain": (
        "How much credit one prosocial act banks; the costlier the act, the more it banks. Credit is "
        "a balance of self-justification, not a virtue score."
    ),
    "moral.credit_decay": (
        "How much credit fades per day, proportionally. Proportional rather than a flat "
        "subtraction: a flat one reaches zero after a fixed number of days and turns the credit "
        "into a hard cutoff instead of a fade. 0.06 puts the half-life at about eleven days."
    ),
    "moral.transgression_penalty": (
        "How much credit one opportunistic act spends. The bill is charged whether or not anybody "
        "saw it — self-justification is consumed by the act itself, and being caught is what makes "
        "the bill larger."
    ),
    "moral.reputation": (
        "What the neighbours do about it. The reputation an exposure costs lands on the "
        "relationship — trust down, friction up, a betrayal recorded on the tie — so the decision "
        "loop, which already reads those scalars, withdraws from the actor without any new scoring "
        "term. The news travels at most a couple of hops and each retelling is weaker than the "
        "original, so one bad act costs the actor some ties rather than all of them."
    ),
    "moral.reputation.enabled": (
        "Whether a caught act costs the actor their standing. Off with the moral subsystem, and "
        "part of the rules channel."
    ),
    "moral.reputation.max_witnesses": (
        "How many of the actor's closest ties may witness one act. Zero means the act stays "
        "between the actor and the bookkeeping."
    ),
    "moral.reputation.gossip_probability": (
        "How likely a witness is to pass the news on. Not every witness gossips, and the ones who "
        "do are the interesting ones."
    ),
    "moral.reputation.max_hops": (
        "How far the news travels. Two hops is the colleague of the colleague — enough to leave the "
        "immediate circle, not enough for the whole city to know by lunchtime."
    ),
    "moral.reputation.hearsay_factor": (
        "How much a secondhand report costs the actor, relative to seeing it yourself. Hearsay is "
        "weaker evidence, so the trust lost is smaller."
    ),
    "moral.reputation.trust_hit": (
        "How much trust a witness loses in the actor."
    ),
    "moral.reputation.friction_rise": (
        "How much friction a witness gains with the actor. This is the term the decision loop "
        "reads most directly."
    ),
    "moral.reputation.closeness_hit": (
        "How much closeness a witness loses. Small on purpose: one betrayal damages a tie, it does "
        "not delete it."
    ),
    "moral.reputation.betrayal_decay": (
        "How much of the betrayal score fades per day. What happened happened — the history stays "
        "— but how hot it is cools."
    ),
    "moral.reputation.max_history": (
        "How many betrayals one tie remembers. A cap, so a long run cannot grow without bound."
    ),
    "moral.sampling": (
        "How the moral scores are drawn when there is no calibrated file. The prior's means are "
        "deliberately not zero: psychopathy is a rare construct and communal orientation is common, "
        "and rescaling that skew away would flatten the most important thing about both."
    ),
    "moral.sampling.seed": (
        "The seed for the prior draw. Fix it and two runs draw the same people."
    ),
    "moral.prompt": (
        "How the moral orientation reaches the prompts. Same names and same meaning as the "
        "personality knobs."
    ),
}

SECTION_EXTRA_KEYS: dict[str, tuple[str, ...]] = {
    "environment": (
        "external_environment",
        "external_environment_service",
        "environment",
    ),
}


# ---------------------------------------------------------------------------
# Curated overrides
# ---------------------------------------------------------------------------

#: Full dotted path -> help text. Wins over the extracted source comment.
MANUAL_HELP: dict[str, str] = {
    # ---- 仿真运行 ----
    "agent_ids": "按人数选择时，填 7 会选前七位居民。按编号选择时，列表 [7] 只选 7 号，[1, 3, 5] 选三位。",
    "sim_days": "模拟持续多少天。其他设置相同时，天数越多，通常需要的时间和模型调用次数也越多。",
    "seconds_per_day": "一个模拟日对应的真实秒数。开启实时等待时控制运行速度，关闭后只影响回放速度。",
    "simulate_realtime": "开启后，系统会按设定的节奏等待，方便实时观看。关闭后，当前一步算完就会继续下一步。",
    "print_agent_profile": "开跑前把每位居民的人物设定打印到终端。调试用，日志会很长。",
    "time_step_minutes": "日内推进的时间粒度。留空表示只在日程写明的时刻推进；填 60 就是每小时一步——步长越小，一天的 LLM 调用越多。",
    "time_grid_snap": "把所有人的日程都对齐到上面的时间格。不开时，总时刻数是「网格 ∪ 每个人自己的时间点」，人一多刻数就爆炸；开了就固定在 1440/步长，这是 100 人以上跑得起的前提。代价是日内时间会被挪动。",
    "long_run": "快进时，每位居民每步生成一份简报，跳过一天内的具体活动。适合看长期变化。如果要看居民几点出门或碰到谁，请使用逐步模拟。",
    "long_run.enabled": "开启后跳过一天内的逐项活动。按月或按年模拟时，系统自动开启快进。",
    "long_run.unit": "选择每步代表一天（day）、一个月（month）或一年（year）。按月或按年会自动快进，每位居民每月或每年只生成一份简报。",
    "long_run.brief_llm": "简报用模型写（贵、有细节）还是按规则拼（零调用、干巴）。",
    "long_run.max_state_delta": "快进时单步状态最多变化多少。防止一天之内情绪从 0.2 跳到 0.9；按月/按年步长会自动放宽（×2 / ×3），因为变化是整段累计的。",
    "long_run.randomness": "快进期间的随机程度：越高，突发事件越频繁、状态波动越大。0 = 完全确定，同种子必然复现。粗粒度下突发事件的期望个数按步长天数放大。",
    "long_run.brief_max_chars": "每条日简报的字数上限，超了会被截断。",
    "long_run.period_brief_max_chars": "月度简报的字数上限；年度简报按 1.5 倍算。",
    "simulation_mode": "选 individual 时逐人模拟。选 group 时，多数居民按群体一起更新，少数人单独模拟。群体模式需要按天快进，不适合追踪消息如何在人与人之间传播。",
    "group": "群体层。群体模式下由它推进人口；普通运行里打开 enabled 只每天记录群体统计。",
    "group.enabled": "只对普通运行有用：每天记录人口怎么分群、怎么漂移，不改变任何人。群体模式不需要它。",
    "group.cohort_axes": "按什么分群。留空 = 年龄段 × 行业 × 户籍。分得越细调用越多、越能代表群里的人。",
    "group.min_cohort_size": "人数少于这个的格子并入最近的群体。",
    "group.materialization_budget": "每天有多少人单独跑普通的快进简报：先焦点居民和审计样本，剩下的给群体最描述不了的人。运行花多少主要看它，不看群体数。",
    "group.audit_fraction": "每天抽多少比例的人核对群体：他们单独跑，再拿自己的变化和群体的预测比。没有它，群体运行就报不出任何误差。",
    "group.focal_ids": "始终单独跑的居民——研究要跟踪的人。",
    "group.max_state_delta": "一个群体一天最多把成员推多远。",
    "group.residual_alarm": "审计残差（各状态变量之和）超过它，就算这个群体没描述好它的成员。",
    "group.audit_boost_factor": "告警后，这个群体第二天的审计样本乘以这个倍数。",
    "group.audit_boost_max": "这个倍数的上限。",
    "group.audit_cooldown_days": "连续多少天不告警，加大的审计才降回去。",
    "long_run.hook_chunk_days": "粗粒度下，日边界钩子（经济结算、兴趣衰减、家庭开销）每多少天补跑一次。上限 30，保证一个区块最多跨一次月结算——否则跑一年只会扣一天房租。",
    "calendar": "仿真日历：从哪天开始、开局是周几、哪几天算周末。周末会改变日程模板和外出概率。",
    "calendar.start_date": "开局日期。填 today 表示用今天的真实日期。",
    "calendar.start_weekday": "第 1 天是周几。会连带决定后面哪些天落在周末。",
    "calendar.weekend_days": "哪几天算周末。周末的日程模板和活动权重与工作日不同。",
    "external_rag": "把外部资料喂给居民的通道：开局灌一批背景信息，运行中还可以持续吸收。",
    "external_rag.top_k": "每次回忆时最多召回几条外部资料。调大会挤占提示词里留给个人记忆的位置。",
    "external_rag.bootstrap": "开跑前给每位居民灌一批背景资料，避免第一天所有人都像刚出生。",
    "external_rag.runtime_absorb": "运行中每到日界再抓一小批与当前成长目标相关的新资料。默认关，开了会增加联网请求。",
    "background": "整个世界的时代背景，会进入每一次思考的提示词。改它等于换一个社会环境设定。",
    "csv_path": "居民初始状态表（九个 0–1 变量）。改路径等于换一批人。",
    "md_path": "居民人物设定文档。Agent Studio 编辑的就是这个文件。",
    "map_path": "虚拟地图定义文件，仅在 map_mode = virtual 时使用。",
    "real_routes": "逐时模拟按城市离线路网计算路程与耗时，回放显示同一条轨迹。",
    "map_mode": "用程序生成的网格地图（virtual），还是真实杭州的 OSM 路网（real）。real 更真实，但需要先跑脚本把地图数据抓下来。",
    "real_map_path": "真实地图数据包路径，仅在 map_mode = real 时使用。缺文件会退回虚拟地图。",
    "stateful": "跨轮次保留记忆。关掉后每次运行都从空白记忆开始，适合做干净的对照实验。",
    "run_output_dir": "运行产物的根目录——记忆、日志、日记、图表、经济账本都在它下面。选了城市会自动指向 output/cities/<slug>/，两座城市因此不共用一套记忆、也不共用一个世界时钟。",
    "memory_dir": "记忆与向量库的落盘目录。换目录等于换一套记忆，旧的还在。",
    "log_dir": "运行日志目录。",
    "diary_output_dir": "每位居民每天的日记输出目录。",
    "environment_output_dir": "环境事件的输出目录。",
    "visualization": "轨迹可视化：是否记录每帧位置、写到哪、多久刷一次盘。",
    "visualization.flush_every_frames": "攒够多少帧才写一次文件。调小更实时但磁盘写得更频繁。",
    "environment_config_path": "环境配置文件的位置。注意：这个文件会在最后再覆盖一次 CONFIG，所以它里面写了的项，改上面的没用。",
    "memory_model_version": "记忆格式版本号。它一变就说明旧记忆不兼容，需要先 reset 一次。",
    "require_clean_reset_on_memory_model_change": "记忆格式变了却没重置时直接报错，而不是拿旧记忆硬跑出一堆诡异结果。",
    "vector_db_path": "记忆向量库文件。删掉它等于清空全部长期记忆。",
    "vector_db_dim": "向量维度。改了之后旧库不可用，必须重建。",
    "vector_db_top_k": "每次检索返回几条记忆。调大提示词更长、更贵。",
    "vector_db_max_chars": "单条记忆入库时的字数上限。",
    "vector_db_embedding_provider": "怎么把文字变成向量：hash 是零依赖但很粗糙的哈希词袋；llm 调用模型的 embedding 接口，检索质量高但每条都要花钱。",
    "memory": "记忆机制：回忆时怎么打分、多久整理一次、什么时候开始遗忘。",
    "memory.salience_weight": "回忆打分时把「这件事有多重要」和「过去多久」算进去，而不是只看文字相似度。关掉即退回纯相似度。",
    "memory.decay_halflife_days": "记忆权重的半衰期（天）。越小，越容易只想起最近的事。",
    "memory.growth_boost": "和当前成长目标相关的记忆会被排到更前面。",
    "memory.consolidation": "定期把最近的零散经历总结成一条长期记忆，模拟「睡一觉整理一下」。",
    "memory.decay": "定期把很久没想起、又不重要的记忆删掉，防止记忆库无限膨胀。",
    "memory.skill_consolidation": "定期把反复做成的事沉淀成一条私人技能。",
    "skills": "技能库：公共技能从哪读，要不要塞进思考和工作提示词，一次最多塞几条。",
    "skills.auto_search": "接到工作时在整个技能库里按任务搜索合适的技能（关掉 = 只看自己已有的）。交付成功后，用上的技能会挂到居民身上。",
    "skills.online": "本地技能不够时去 skills.sh 搜索。只下载 SKILL.md 文本、从不执行，缓存在 cache_dir。需要联网，默认关。",
    "policy_events": "预先排好的政策事件。到点自动触发，用来做「有政策 / 无政策」对照实验。",
    "life_events": "在模拟运行中也能为居民添加生活事件。系统会在下一步检查并处理待执行的事件。",
    "life_events.severity_state_amplify": "事件严重度对状态冲击的放大系数。0 = 不论多严重，状态影响都一样。",
    "life_events.reshape": "严重事件当天直接改写后面的日程，而不是只掷一次「要不要改计划」的骰子——不然一个高承诺度的活动总会赢，出了大事人还在照常上班。",
    "life_events.aftermath": "严重事件的余波会延续好几天并逐日衰减，作为「你还没缓过来」写进后面几天的计划约束。",
    "event_impact": "事件影响级联：事件真的改写经济、家庭、日程与环境；同一件事对不同居民的后果不同，因为预估由人格、状态与处境决定。",
    "event_impact.enabled": "关掉后事件退回旧行为：只有一行提示词加一组固定的心理状态增量。",
    "event_impact.appraisal": "怎么读这件事：规则层永远跑，模型层只在严重度过线时才问。",
    "event_impact.appraisal.llm_min_severity": "低于这个严重度就不问模型，只由规则层作答——小事不值得一次模型调用。",
    "event_impact.appraisal.max_events_per_step": "一个居民每步最多被评估几个事件。",
    "event_impact.cascade.max_impacts_per_event": "一个事件最多落地几条影响，命中最深的优先。",
    "event_impact.output_dir": "事件应对记录（思考、预估、计划、实际落地）写到哪里；留空则写插件自己的目录。",
    "routine_change": "居民有多大概率临时偏离既定日程。",
    "routine_change.enabled": "关掉后所有人严格照日程执行，像上了发条。",
    "routine_change.base_chance": "没有任何事发生时，每个时刻临时改计划的基础概率。",
    "routine_change.event_boost": "身边发生事件时，改计划概率往上加多少。",
    "routine_change.policy_boost": "有政策事件时，改计划概率往上加多少。",
    "routine_change.max_chance": "改计划概率的上限，防止叠加到「几乎必然乱套」。",
    "routine_change.randomness": "总的「日程有多松」旋钮，0–1。越高越随性：高承诺活动更容易被放弃、无端的躁动更多。0 = 严格按调好的默认值走。睡觉时段不受影响。",
    "routine_change.severity_pivot": "事件严重度超过这个值才开始推动改计划。低于它的小事按 0 计。",
    "time_plausibility": "居民的行为对不对得上它发生的那个钟点。",
    "time_plausibility.enabled": "关掉即回到旧行为：模型几点想做什么就做什么。",
    "time_plausibility.repair_schedule": "把日程里「时间与活动对不上」的项挪回该活动的合理窗口（08:30 的工作餐挪到 10:30）。",
    "time_plausibility.gate_actions": "不合时机的动作降权而不是删除——仍有可能发生，只是几乎不发生。",
    "time_plausibility.gate_activity_changes": "模型临时改程提出的新活动若与钟点矛盾，退回原计划。",
    "time_plausibility.max_shift_minutes": "一个日程项最多能被挪多远。挪不动就留在原处——绝不丢掉居民的一项活动。",
    "time_plausibility.min_gap_minutes": "相邻日程项之间的最小间隔。",
    "time_plausibility.soft_penalty": "略微提前/延后的动作，权重罚多少。",
    "time_plausibility.hard_penalty": "明显不合时机的动作，权重罚多少。",
    "time_plausibility.deviation_chance": "不合理时刻仍然放行的概率。随机性被关在笼子里，不是被取消：离谱的时刻很少，但并非不可能。",
    "daily_planning": "每天早上怎么排当天的日程。",
    "daily_planning.autoregressive": "以昨天的实际安排为底稿排今天，变化会一天天累积；关掉则每天回到固定模板，等于每天重置人生。",
    "daily_planning.flexible.min_anchor_match": "新排的日程至少要有多大比例贴着基准锚点才被接受，否则打回基准。调低 = 日子更自由但也更飘。",
    "spontaneity": "自发性：会不会突然冒出念头、临时起意做点别的。压力、疲劳、饥饿都会把这些概率往上推。",
    "concurrency": "并行度。默认串行以保证同种子可复现；开并行会快，但日内顺序不再严格一致。",
    "concurrency.day_routine_workers": "每日日程生成阶段的并发线程数。受限于模型服务端的并发能力。",
    "performance": "记录认知阶段、模型任务和记忆检索耗时，累计报告写入当前运行的 records 目录。",
    "performance.enabled": "记录耗时，不改变模型调用和模拟决策。",
    "cognition_cache": "精细模式下可复用当天事件与政策影响评估，也可单独勾选跨日候选动作库和地点动作偏好。快进模式不使用此缓存。",
    "cognition_cache.enabled": "默认关闭。复用评估可减少模型调用，但也可能减少随机波动，改变模拟轨迹。每一步仍会更新居民状态。",
    "cognition_cache.event_effect": "同一事件重复出现时，复用该居民对事件影响的评估。",
    "cognition_cache.policy_effect": "政策持续生效且内容未变时，复用该居民对政策影响的评估。",
    "cognition_cache.action_space": "需打开认知缓存总开关。按居民档案为当天日程批量补齐动作，选择时仍参考当前记忆。会改变候选生成方式，可能影响仿真结果。",
    "cognition_cache.location_bias": "需打开认知缓存总开关。按居民、地点、活动复用偏好，地图或候选变化时重算。开启状态持久化后可在同一世界续用。",
    "cognition_cache.max_entries": "本次运行中所有居民合计最多可在内存中保留多少条评估结果。",
    "performance.sample_limit": "每类操作保留多少个最近耗时样本计算 P50/P95（1–4096）。采集从居民构建完成到仿真结束钩子，末尾绘图和总结模型调用不计入；阶段包含内部模型和检索时间，不可相加。",
    "run_manifest": (
        "运行清单：结束时把 git commit、依赖版本、seed、effective config、LLM 调用统计、"
        "artefacts 索引写到 output/run_manifests/。半年后翻回来能立刻回想起是哪一次跑出来的。"
    ),
    "run_manifest.enabled": "是否写清单。",
    "run_manifest.output_dir": "清单落盘路径（JSON、可选 HTML）。",
    "run_manifest.html_report": (
        "同时渲染一份自包含的 HTML 报告（无外部依赖、可离线双击打开）。"
    ),
    "run_manifest.partial_write": (
        "开跑时先写一份 partial 清单：正常结束不需要，异常崩溃时能留下线索。"
    ),
    "run_manifest.degraded_failure_share": (
        "模型请求在所有备用后端上都失败的比例超过它，跑完的运行就记为 degraded 而不是 ok"
        "——那些决策退回了规则默认值，这次运行已经不是配置描述的那次运行。"
    ),
    # ---- 语言模型 ----
    "llm": "先配置可用模型，再选择默认模型和需要单独指定模型的任务。",
    "llm.providers": (
        "列出可用模型。密钥请放在环境变量中。群体采访需要发图时，用 vision 指明模型能否读图。留空时系统按模型名判断。纯文本模型只会收到图片说明。"
    ),
    "llm.routing": "为每种任务选择模型。没有单独设置的任务使用默认模型。",
    "llm.routing.default": "没有单独指定模型的任务都使用这个模型。",
    "llm.routing.tasks": "只填写需要换用其他模型的任务。例如，安排日程时可以单独使用本地模型。",
    "model_name": "旧版单模型字段，只在没走 llm.routing 的老代码路径上生效。",
    "ollama_url": "旧版 Ollama 地址，只在没走 llm.routing 的老代码路径上生效。",
    "llm_timeout": "旧版全局超时（秒）。新代码用各 provider 自己的 timeout。",
    # ---- 环境 ----
    "local_physical": "居民对当前所在地点的感知：挤不挤、开没开门。关掉后人对周围环境一无所知。",
    "local_physical.record_occupancy": "把每一步每个地点的人数写进 output/records。感知循环本来就算了这个数，算完就扔，这里只是把它留下来。默认关——每步一行，而且目前只有 Track B 的重分布分析会读它。",
    "local_physical.capacity": "场所满了就进不去：去商店或休闲场所时，如果人数会超过容量，就改去最近的、同类、开着门且有空位的地方；都满就去不成，原地不动，下一步的感知里会知道为什么。默认关——它改变每个时刻谁在哪，开启前后的 run 不可比。",
    "local_physical.capacity.categories": "哪些类别的地方会满。住宅、单位、学校、医院、车站永远不限：被它们拒之门外不是这里要模拟的事。",
    "local_physical.capacity.agents_represent": "数人头时一个居民代表多少真人。留空沿用道路拥堵的设定。这是建模旋钮：取 1 时，500 人的小镇永远挤不满一个 600 人容量的地方，所以关于「被拒多少」的结论要在几个取值下都成立。",
    "local_physical.capacity.redirect_top_k": "被拒之前先试附近几个同类场所。0 = 满了直接拒绝。",
    "local_physical.rooms": "默认关闭。开启后，居民只有在同一房间才可能偶遇。例如两户邻居都在家时，不会因为同住一栋楼就碰面。若已限制场所人数，房间容量按面积占比分配。这个开关会改变相遇机会，比较两轮模拟时请保持一致。",
    "home": "给每个居民设计一个家（房间、家具、氛围），居民真的在家时，把一句在家情况（所在房间 + 光线、声音、温度、整洁度）写进感知。默认按程序生成、可复现：同一个种子跑两次，家一模一样；`llm_enrich` 可以再润色家具名和整体氛围。",
    "home.llm_enrich": "每个居民调一次大模型，润色家具名并写一句氛围描述。默认关——程序生成的结果已经够用，润色只改文字，不影响在家观察。",
    "home.inject_into_perception": "是否把在家的房间与氛围那一句写进居民的感知上下文。关掉后照样记录，只是不进提示词。",
    "home.record_observations": "每一步往 `output/home/agent_<id>.jsonl` 追加一行观察。感知循环本来就算了这份快照，这里把它留下来供后续分析（在家面板读的就是这个文件）。",
    "economy.use_profile_income": "按居民简历上写的收入给他发工资，而不是照职业名再算一个。关掉的话，账本和这个人的自我描述是两回事——实测 326 人相关系数只有 0.31，账本中位数比简历高 39%，人口本来的贫富差距也被抹平了。简历上没写收入的人，两种设置下都回落到按职业估算。",
    "economy.profile_income_jitter": "工资可以在简历那个数上下浮动多少，免得整座城的收入都是整数。设 0 就严格照简历发。",
    "location_assignment": "居民最后住在哪、在哪上班。\u300cnearest\u300d是原来的做法：同一类职业都被派去最近的那栋楼，结果整座镇挤在少数几个地址里，大部分路上一个人都没有。\u300cgravity\u300d改成在附近的候选里挑，容量大的、离得近的更容易被选中。改这个会改变谁住哪、谁在哪上班，所以之前的运行结果不能直接拿来比。",
    "traffic": "路上堵不堵。把这一步里居民实际走过的路按路段累加，某段路承载超过通行能力，下一步走这条路就会变慢。默认关——打开后每一趟出行的时长和花费都会变，打开前后的运行结果不可直接比较。",
    "traffic.agents_represent": "一个仿真居民代表多少真实出行者。仿真人口是抽样，填 1 的话路上永远是空的，拥堵根本不会发生。这是个建模旋钮，不是这座城的事实：不要拿某一个取值下的结果去立论，要证明结论在一段取值范围内都成立。",
    "traffic.suppress_rush_hour_mult": "旧的固定高峰减速倍数，是对「高峰期路上更慢」的静态代替，而这正是本层现在要从真实车流算出来的东西。保持打开，否则高峰被罚两次。打车的高峰加价是计价规则，不受影响。",
    "anomaly": "什么才算「异常」。普通的下雨和小幅行情波动不算；极端天气、突发事故、高严重度事件才算。这里只调「怎么判定异常」，判定之后反应有多大是写死在行为代码里的。",
    "distributed": "多台机器一起模拟时，指定各自负责的居民和传递消息的中继地址。只用一台机器时可以关闭。",
    # ---- 新闻 ----
    "news.enabled": "关掉后居民完全不看新闻，外部世界对他们不可见。",
    "news.use_cache_first": "优先用缓存的新闻而不是每次真的联网。省时间省配额，代价是内容不新。",
    "news.daily_chance": "每位居民每天看新闻的概率。",
    "news.max_reads_per_day": "每人每天最多读几条，防止一个人刷一整天。",
    "news.info_seek": "主动检索：不只是被动刷到，还会自己去搜。这是联网请求的大头。",
    "news.info_seek.engines": "按顺序尝试的搜索引擎，谁先有结果用谁。x 要配 Token、brave / tavily 要配 API key，没配会被静默跳过；ddg 不用密钥；baidu / google / bing 是爬结果页，最不可靠，放最后兜底。",
    "news.info_seek.search_api": "brave / tavily 的密钥从哪个环境变量读。密钥本身写在 .env 或环境里，不写在这。",
    "news.cache_ttl_hours": "源清单里那些首页多久重抓一次（真实小时）。一下午重启十次仿真，首页并没有变十次。",
    "news.sources": "信息源层：新闻站 RSS、Reddit / Hacker News、微博 / 百度 / B站热榜、专业网站，都登记在注册表里；每位居民按职业、兴趣、平台依赖和开放性分到一份「信息食谱」，主动检索时先从自己的食谱里读，再退回首页缓存或搜索。关掉就回到只有首页清单和搜索的老路。",
    "news.sources.registry_path": "信息源注册表（JSON）。加一个 RSS、删一个本网络抓不到的站、改标签，都改这个文件，不用动代码。",
    "news.sources.ttl_hours": "同一个源多久真的重新抓一次，按真实时间算。仿真跑得再快，一个下午里新闻也就更新这么几次。",
    "news.sources.per_source_limit": "每个源在缓存里最多留几条，新的顶掉旧的。",
    "news.sources.feed_visit_ratio": "一次主动检索有多大概率去读自己的信息源，其余走首页缓存 / 上网搜索。1 = 只看自己的食谱，0 = 等于关掉信息源层。",
    "news.sources.full_read": "信息流里的摘要太短时，去把文章正文抓回来再读。热榜和 Reddit 不抓——那些链接打开是登录墙。",
    "news.sources.full_read_min_chars": "摘要短于多少字才去抓正文。",
    "news.sources.diet": "信息食谱怎么分配：职业匹配领域标签、兴趣词、平台依赖度放大社交媒体的份额、开放性把食谱拓宽到不对口和外语的源。结果写在 output/infosources/diets.json。",
    "news.sources.diet.max_sources": "每位居民的食谱里最多几个源。多了每个源分到的概率就薄。",
    "news.sources.diet.en_weight": "非母语信息源的基础权重。0.5 表示同样对口的英文源只有中文源一半的机会；开放性高的人会往上抬。",
    # ---- 干预 ----
    "intervention.enabled": "关掉后推荐与干预这一层完全不参与，信息流按原样呈现。",
    "intervention.exposure_control": "把毒性/不实内容的曝光压下去。阈值越低压得越狠。",
    "intervention.stance.alpha": "立场更新的惯性：越接近 1 越不容易被单条内容说服。",
    # ---- 人的真实性 ----
    "interests": "兴趣与技能成长：会新增、会练熟，也会因为长期不碰而退步。",
    "interests.decay": "长期不练的兴趣会掉级。grace_days 是宽限期，练得越多越不容易忘。",
    "interests.evolution": "兴趣本身会换：老的退役，新的从朋友那里「传染」过来。",
    "goals": "三层目标（人生 / 长期 / 短期），它是每日日程的上游——日程排什么，取决于当前目标是什么。",
    "goals.review_interval_days": "隔多少天做一次目标复盘。复盘会调用模型，间隔越短越贵。",
    "goals.event_review_severity": "严重度超过这个值的事件会立刻触发一次计划外复盘，不等到下个周期。",
    "goals.max_reviews_per_day": "每个仿真日最多做几次周期性复盘（事件触发的不受限）。超出的人排到第二天，防止大规模人口在同一天集体烧钱。",
    "human_realism": "经验积累与习惯/需求动力学的总开关及其参数。",
    "human_realism.dynamic_friendships": "居民可以通过线下交谈或线上社区互相回复结识朋友。长期失联的普通关系会退出活跃联系人。",
    "human_realism.llm.max_extra_calls_per_agent_day": "为了「更真实」每人每天最多额外调用几次模型。这是成本闸门。",
    "human_realism.memory.recall": "各个环节（计划、行动、反思、采访）各召回几条记忆。全都调大 = 提示词全面变长。",
    "human_realism.behavior.habit_learning_rate": "习惯养成的速度。越大，重复几次就固化成习惯。",
    "human_realism.behavior.habit_min_occurrences": "同一情境下，形成习惯所需的最少重复次数。只看最近两倍于此数的选择，同一动作还需占一半以上。",
    "human_realism.behavior.inertia_weight": "惯性权重：越大越倾向于继续做正在做的事。",
    "human_realism.behavior.decision_noise": "决策噪声：越大越不可预测，也越不像有稳定人格。",
    "human_realism.behavior.commitment_weights": "高/中/低承诺度的活动各有多难被打断。",
    "human_realism.behavior.need_weights": "精力、饥饿、社交需求三者谁更容易打断当前活动。",
    "dynamic_behavior": "自发冲动、偶遇、需求打断、环境触发的临时改变——关掉后人会显得很按部就班。",
    "travel": "居民会离开本市几天：出差、去外省探亲、旅行，然后回来。在外期间他不占本市任何地点、不与本市任何人照面、也不上本市的路。默认关闭——它改变每天城里还剩多少人，开启前后的 run 不可比。",
    "travel.max_away_share": "同一天最多允许多少比例的居民在外。没有这个上限，三个触发叠加会把城市掏空。",
    "travel.daily_surcharge": "在外每天的住宿与外食开销，走经济系统的守恒支出通道结算。",
    "travel.paid_leave_days_per_year": "探亲或旅行每个仿真年可以按带薪年假请的工作日数，每天发一天的工资（税前月薪 ÷ 每月工作日）；超出的按无薪假。5 是工龄 1–10 年的法定最低档。出差算工作，周末不算假。",
    "travel.compress_away_days": "在外的日子不再生成当天日程、不再逐步调用感知 / 计划 / 行动 / 反思；改为每天一次日摘要（一次模型调用），写一条记忆和有上限的状态变化。账本、时间线和日终总结照常。",
    "travel.fare_per_km": "每公里票价（高铁／飞机），单程。这是建模猜测值，只决定一趟出行贵不贵，不支撑任何结论。",
    "travel.business.base_daily_prob": "工作日出差的基础概率，再按职业调制——销售、外贸、咨询远高于平均。",
    "travel.family.obligation_threshold": "关系责任感涨到多少就该回去看看。对疏于联系的家人，这个量本来每天都在涨却无处可去，探亲是它唯一的出口。",
    "travel.family.daily_prob_over_threshold": "越过责任感阈值之后，每天真正动身的概率。人是在一周内回去，不是内疚落地当天就走。",
    "travel.leisure.min_cash_months": "流动储蓄低于这么多个月的开销就不去旅行。",
    # ---- 集成 ----
    "extensions": "自定义扩展钩子，写成 \"模块:函数\"。strict 打开时钩子加载失败会直接终止，而不是静默跳过。",
    "collaboration": "多人协作会话（讨论、合作任务）的并发数、上下文长度和重试次数。",
    "collaboration.max_concurrent_sessions": "同时进行的协作会话数。每个会话都在烧模型调用，这是成本闸门。",
    "collaboration.discussion.default_rounds": "一场讨论默认几轮。轮数直接乘上参与人数等于总调用数。",
    "crowdsourcing": "群体智能众包：一个任务交给一大群居民各自独立作答，评分后多轮收敛，把参与池筛向表现好的那一批。",
    "crowdsourcing.max_pool_size": "一场众包最多能动用多少位居民。参与池的规模正是「众包」区别于小规模合作的要点。",
    "crowdsourcing.max_participants_per_round": "每轮最多允许多少位居民真正动手。每位动手的居民至少一次模型调用，这是主要的成本旋钮。",
    "crowdsourcing.max_parallel_calls": "一场众包同时发起多少个模型调用。调大只缩短墙钟时间，不改变总调用数。",
    "crowdsourcing.default_strategy": "调用方没有指定时，新众包用哪种机制：market（竞价驱动，arXiv:2610.22322）、vote、elite 或 debate。",
    "crowdsourcing.learning_rate": "一轮的局部信用对智能体下一轮报价的推动强度。这是市场式后训练里的自组织反馈：0 表示报价冻结，1 表示一轮就能改写报价。",
    "real_work": "真实工作执行：把「工作」类活动派给本地适配器，真的产出代码/文案/设计文件到 artifacts_dir。",
    "real_work.enabled": "关掉后「工作」只是日程上的一个词，不会产出任何文件。",
    "real_work.max_concurrent_tasks": "同时执行的真实任务数。",
    "real_work.task_timeout_seconds": "单个任务的超时。卡住的任务会在这之后被放弃。",
    "real_work.market": "模拟的接活市场：居民可以去浏览并接任务。",
    "real_work.external_hooks": "把任务转发到外部 webhook 或 MCP 服务。留空表示只在本地跑。",
    "moltbook": "Moltbook：AI 智能体的社交网络。哪些居民接进去在智能体工作台（第 7 步）逐人决定；这里只管接进去之后怎么表现。它发出的每一次调用都记在 log_dir 下。",
    "resident_feed.enabled": "下次单机仿真生效。居民可在空闲时逛社区，发公开帖、回复或只读。快进时每个报告周期最多 12 人。",
    "moltbook.enabled": "关掉后下一次运行所有居民都不上 Moltbook，不管逐人开关怎么设。",
    "moltbook.min_post_interval_seconds": "同一居民两次发帖之间的真实时间间隔。Moltbook 限制 30 分钟一帖；落在间隔里的仿真日会并进下一篇帖子，不会丢。",
    "moltbook.compose_with_llm": "开着时由模型用居民自己的口吻把这一天写成帖子（每帖一次调用）；关掉则发一份当天行动的原样摘要。",
    "moltbook.read_feed": "发完帖顺手读一遍信息流前几篇并记下来——记录里因此既有他说了什么，也有他看到了什么。",
    # ---- 公共部门 ----
    "public_sector": "哪个政府在执政、推行什么政策。打开后它改写经济系统里的个税、社保、医保报销和最低时薪，并从政府池按天给居民发钱。",
    "public_sector.enabled": "开启本市政府与财政结算。所属国家有生效的补贴标准时，城市也会在仿真启动时启用公共部门结算。",
    "public_sector.government": "开局执政的政府，填下面「政府档案」里的键名（如 welfare）。写错了仿真不会启动，免得悄悄换成别的政府跑完一整轮。",
    "public_sector.announce": "开着时每位居民每天第一次感知会读到一句现任政府和政策的简报（以及上次领到的补贴）；换届当刻会通知所有人。关掉则政策照样生效，只是居民不知道。",
    "public_sector.schedule": "仿真中途的换届，如 [{\"day\": 30, \"government\": \"welfare\", \"note\": \"换届选举\"}]。到那天的日开始生效；比较「换届前 / 换届后」用这里。",
    "public_sector.governments": "每个政府的名称、施政说明和政策。政策里留空（null）或倍数为 1 的项沿用经济系统的设置；三种转移支付填 0 就是不发。",
    "public_sector.modules": "装配哪些可选子系统。每一个都是独立的插件包，核心不知道它们存在。",
    "public_sector.modules.opinion": "装配民意模块：每位居民每天刷新一次对现任政府的支持度，并写进自己的记忆。",
    "public_sector.modules.elections": "装配选举模块：执政者可以由居民的选票决定。",
    "public_sector.modules.services": "装配公共服务模块：学校、诊所与政务窗口成为有质量、有容量、有片区的实体。",
    "public_sector.options": "政府自己的那几个旋钮。",
    "public_sector.options.deficit_policy": "财政吃紧时怎么办：debt 举债付息（默认）、austerity 自动削减可调支出、freeze 拒绝颁布新政策。",
    "public_sector.options.deficit_limit": "赤字警戒线：欠款占年化收入的比例，超过就由赤字政策接管（默认 0.30）。",
    "public_sector.options.admin_cost_rate": "行政成本：运转这些项目本身的开销，按支出比例计（默认 2%）。",
    "public_sector.options.execution_rate": "政策推进速度：每天向公告值靠近多少（默认 0.25，约八天到九成）。处室能力再乘在上面。",
    "public_sector.options.execution_delay_days": "政策生效的滞后天数：公布之后过几天才开始推进（默认 1 天）。",
    "public_sector.options.opinion_source": "态度从哪来：llm 让模型回答（模型不可用时自动回落到确定性结论，默认），deterministic 完全不用模型，零成本且完全可复现。",
    "public_sector.options.elections_mode": "选举怎么发生：off 不选（默认）、scheduled 任期满自动选、event 只在干预要求时选。先私投再公开，免得把房间里最响的声音当成全城的心意。",
    "economy.social_insurance.medical_reimbursement_range": "每次突发医疗时医保报销的比例，在这个区间里随机取。公共部门打开时由现任政府的政策决定。",
    # ---- 经济 ----
    "economy": "钱的全套规则。这里改的是下一次运行的初始条件；要动正在跑的那一轮，去「外部系统 → 货币系统」排一次干预。",
    "economy.enabled": "关掉后居民没有账户、不发工资也不花钱，经济这一层完全不参与。",
    "economy.hours_per_step": "一个仿真步折算多少工时。它同时决定挣多少和花多少，改动会等比放大整个经济的节奏。",
    "economy.initial_savings_months_min": "开局存款下限，按「几个月的支出」算。和上限一起决定了开局的贫富起点。",
    "economy.initial_savings_months_max": "开局存款上限，按「几个月的支出」算。",
    "economy.inheritance_enabled": "让一部分人开局就有家底。关掉后所有人从同一条起跑线出发，贫富差距只能靠仿真过程拉开。",
    "economy.tax": "个人所得税。brackets 是税率表，每行 [本级上限, 税率, 速算扣除数]，最后一行的上限是无穷大。",
    "economy.tax.monthly_exemption": "每月起征点，收入减掉它之后才计税。",
    "economy.social_insurance": "五险一金的个人缴纳比例。它直接从工资里扣，是「税前工资」和「到手工资」的主要差额。",
    "economy.spending": "怎么花钱。engel_curve 是收入越高、食品占比越低的经验曲线，每行 [收入, 食品占比, 储蓄率]。",
    "economy.investment": "投资收益模型：各类资产的均值/波动，以及保守/稳健/激进三种组合画像。",
    "economy.credit": "信贷：能借多少（按月收入的倍数）、年利率多少。利率越高，欠债的人越难翻身。",
    "economy.macro": "宏观周期：扩张 → 顶峰 → 收缩 → 谷底循环。不同阶段的涨薪和裁员概率不一样。",
    "economy.macro.phase_effects": "在这个经济阶段，layoff_risk 和 raise_chance 分别表示每月裁员和涨薪概率在基础值上增加多少。填 0.01 表示增加 1 个百分点。",
    "economy.macro.initial_inflation_rate": "初始年通胀率。单靠它只是一个显示用的数字：账本里没有任何东西读它或物价指数。要让物价真的进账本，打开 macro.inflation。",
    "economy.macro.inflation": "让物价真的进账本：支出（含房租）乘以物价指数，通胀率由居民决定——按实际消费相对开头一个月的偏离（demand）、按统计出的失业率（phillips），或沿用周期随机游走（exogenous）。默认关；开启前后的 run 不可比。",
    "economy.macro.inflation.driver": "demand：实际消费比开头多，通胀就往上走，少就往下走。phillips：失业率高于自然失业率时通胀往下走。exogenous：原来的随机游走，只是现在真的计入价格。",
    "economy.macro.inflation.sensitivity": "缺口对通胀的拉动强度：0.5 表示消费比基线高 10%，通胀在锚点上加 5 个百分点。这是猜的旋钮，结论要在几个取值下都成立。",
    "economy.macro.inflation.wage_indexation": "月结时把上个月物价涨幅的多大比例加到工资上。0：工资从不跟涨，居民越来越买不起；1：物价几乎不起作用。",
    "economy.macro.inflation.suppress_phase_expense_mult": "物价指数开着时，把周期相位自带的支出倍数按 1 计，免得「周期让东西变贵」算两遍。",
    "economy.macro.unemployment_from_agents": "失业率按「到底有多少人真的有工作」统计出来，而不是让它自己随机漂。关掉的话，会出现全城人人有工作、面板上却写着 5.2% 失业的情况。仿真里没有任何东西读这个数，所以它只决定你看到的数字是不是真的。退休和在读学生不计入。",
    "economy.macro.initial_unemployment_rate": "一个景气指标，本身不会让谁丢工作；真正决定裁员的是各阶段的 layoff_risk。",
    "economy.shocks": "个体层面的意外：裁员、涨薪、医疗急症。裁员和涨薪的概率（这里的和各阶段的 layoff_risk / raise_chance）是每人每月的；医疗急症的概率是每人每天的。",
    "economy.routing": "设置居民的每笔支出由谁收取。例如房租付给房东，其他支出按这里的规则分配。",
    "economy.friend_loans": "熟人之间借钱的规则：最多欠几个月、出借方要留多少缓冲、有多大意愿借。",
    "economy.sectors": "企业池 / 政府池 / 银行池的初始余额。这三个池子加上所有居民账户构成系统总货币，正常情况下总量守恒。",
    "economy.rent_income_ratio": "房租占收入的比例，是大多数居民最大的一笔固定支出。",
    "economy.income_seek_threshold": "资产低到什么程度就开始主动找钱。越高，居民越早为钱发愁。",
    # ---- 外部环境生成器（来自 environment_config.json）----
    "external_environment": "每天生成天气、行情、政策、科技新闻的那台机器。这些事件会进入每位居民当天的情境。注意：这一整棵子树由 data/environment_config.json 提供，它在最后覆盖 CONFIG——在这里改会被它盖掉。",
    "external_environment.generator.mode": "用 LLM 编事件（更多样、要花钱）还是按规则从事件池里抽（免费、重复度高）。",
    "external_environment.natural": "天气与极端天气。极端天气会被判定为异常，可能直接打乱当天日程。",
    "external_environment.economic": "行情波动与宏观新闻。波动超过阈值才会被播报成一条新闻。",
    "external_environment.political": "政策事件。政策会提高全员改变日程的概率。",
    "external_environment.intraday": "日内突发：不在早上一次性生成，而是白天随机插进来，最容易打断正在进行的活动。",
    "external_environment_service": "从外部服务拿环境事件，而不是本机生成。多机联跑时让所有节点看到同一个世界。",
    "external_environment_service.fallback_to_empty": "开启后，如果外部服务无法连接，系统会跳过当天的外部环境事件，继续模拟。关闭时会报告错误。",
    "environment": "旧版环境事件（保留兼容）。新逻辑在 external_environment 里；两边都开会同时产生事件。",
    # ---- 家庭与户 ----
    "family": "家庭系统总开关。关掉就回到改动前的状态：所有居民都是单身，日程和账目里没有家人。",
    "family.seed": "换一个数字就重抽一批家庭。同一个种子下，同一位居民每次运行都是同一个家。",
    "family.overrides_path": "在「智能体工作台 → 社交·关系」里手工指定的家庭存在这个文件里。家庭每次运行都会重新生成，这个文件里的记录优先于自动抽样，所以手工指定的家庭不会被冲掉。删掉文件就等于全部恢复自动生成。",
    "family.marital_status_bands": "每个年龄段里未婚/已婚/离异/丧偶各占多少。这张表决定了「有多少人还是单身」——想让全城更晚婚，把 25-34 段的 never 调高。",
    "family.pairing.in_sim_pair_share": "多少比例的已婚居民，配偶是名单里的另一位居民（而不是场外的人）。注意：从一座千万人口的城市里抽几十个人，他们互为夫妻的真实概率约等于 0——这个值是为了让家庭互动发生在仿真内部而做的取舍，不是人口学事实。调到 0 就是人口学纯净的跑法：所有配偶都在场外。",
    "family.pairing.max_age_gap": "两位居民能配成夫妻的最大年龄差。调小了能配上的对数会变少，剩下的人会拿到场外配偶。",
    "family.fertility.p_any_child": "各年龄段「至少有一个孩子」的概率。整体调低就是一次低生育率实验——孩子少了，日程里的接送和账上的育儿开销会跟着一起变。",
    "family.fertility.coresident_child_max_age": "超过这个岁数的孩子算已经独立搬出去：还是亲人，但不再共居、不再产生带娃责任和开销。",
    "family.coresidence.with_parents_local": "本地户籍的未婚居民有多少和父母同住。外地户籍走下面那个值，两者差距很大是刻意的。",
    "family.coresidence.multigen_with_young_child": "有学龄前孩子时，老人搬来同住帮忙带的概率。三代同堂在中国城市多半是「有人得看孩子」带来的，不是凭空的户型占比。",
    "family.duties.max_per_day": "一天最多往日程提示里塞几条家庭责任。调大了日程会被家务填满，调到 0 等于只保留家庭关系、不影响日程。",
    "family.finance.pooling_rate": "伴侣手头紧时，另一方最多拿出自己富余现金的多大比例去补。这是两人账户之间的转账，不凭空产生钱。",
    "family.finance.child_cost_monthly": "每个孩子每月的花销（托育、学费、杂项）。这笔钱按收入在家里挣钱的人之间分摊，走的是经济模块正常的支出通道。",
    # ---- 大五人格 ----
    "personality.channels": "rules 调整行动、消费和情绪等规则。prompt 在决策时补充与当前处境有关的性格提示，默认关闭。关闭后，居民档案中的人格描述仍然保留。voice 只影响日记文风。想区分行为变化和文风变化，可以分别开关这三项。",
    "action_space.activities_per_call": "一次最多让模型生成几项活动。数值越大，单次回答越长，可能超过输出上限。如果回答经常被截断，可以调小这个数，分几次生成。",
    "personality.profile_path": "每位居民的五个人格分数（z 分，正数偏高、负数偏低）。由 scripts/calibrate_big5.py 从人物设定里的「性格与情绪特征」离线标定一次后冻结在这里，运行时只读不改：每次开跑都重新打分既费钱，也会让同一个种子的两次运行对不上。文件不在时改用人群先验采样。",
    "personality.strength": "人格总开关的力度。所有通道一起缩放，调到 0 等于人格不起作用但数据还在（可以拿来做对照组），调到 1 以上会让人格盖过情境。",
    "personality.style_fit_amplitude": "人格在「选哪个动作」里占多大权重。参照系是旁边已有的权重项：成长动机 0.6、习惯惯性约 0.9。调过 0.9 人格就和习惯一样强了，那不符合人格只解释一到两成行为差异的实证量级。改完先跑 scripts/big5_effect_ceiling.py 看隐含相关落没落在 0.10-0.40。",
    "personality.modifier_band": "乘性调节的上下限。这类调节作用在每个时间步都会复合的小概率上（打断、冲动、偶遇），所以band 刻意留窄——放宽会在几十步之后失控。",
    "personality.residual_ratio": "每个人身上与人格无关的个体差异有多大。设成 0 会让人格与行为变成精确映射，观测窗口一长相关就趋近 1，那时测到的是天数不是人格。",
    "personality.prompt.render_midpoint": "一个维度要多突出才会被写进提示词。这不是硬阈值：写不写按概率抽，刚好卡在中点的人是五五开，越极端越必然被写。用硬阈值会把连续的人格切成高/中/低三类，还在阈值处留一个跳变。",
    "personality.prompt.render_spread": "上面那个概率的过渡带宽度。调小就接近硬阈值，调大则连普通人也会被描述几句。",
    "personality.prompt.floor_z": "设定添加性格提示所需的最低偏离程度。系统看的是居民得分与平均值相差多少个标准差，取绝对值。低于这个门槛时，即使满足其他条件也不会添加提示。",
    "personality.prompt.max_dims": "每段提示词最多写几条人格描述。这些提示词本来就有十几段上下文，人格写多了会把当天的处境挤掉——人格压过处境正是最常见的失真。",
    "personality.emotion_baseline": "给情绪一个属于个人的基准线。原先的情绪传染只把人往邻居的平均情绪上拉、没有任何东西把他拉回自己，跑久了全城情绪会收敛成一个数——个体差异被抹平。神经质要能起作用，必须先修这里。",
    "personality.emotion_baseline.contagion_weight": "被周围人情绪带走的速度。原来写死是 0.1，调低后个人基线才拉得回来。",
    "personality.emotion_baseline.recovery_rate": "每一步往自己的情绪基准线回多少，和上面的传染强度是同一根天平的两头。越大情绪越有韧性，越小越容易被周围人带走。",
    "personality.sampling": "没有标定文件时怎么现场生成人格。合成人口走的就是这条路——它的性格描述本身是由压力和表达倾向拼出来的模板，拿去反向打分只会把状态变量原样捞回来，等于什么信息都没加。",
    "personality.sampling.correlations": "五个维度之间的相关。人格维度并不正交：神经质与其余四维负相关，宜人性/尽责性/外向性之间弱正相关。全填 0 会造出现实中不存在的人（比如又极度神经质又极度情绪稳定的组合）。",
    "personality.sampling.rescale": "抽完之后把人群拉回均值 0、标准差 1。五十来个人的样本，均值本身就有约 0.14 个标准差的抖动，不拉回来整座城可能系统性偏内向或偏焦虑，而这会被误读成一个发现。",
    "family.finance.elder_support_monthly": "给不同住的老人每月寄多少赡养费。父母年龄到了下面那个阈值才开始算。",
    "family.events.daily_probability": "每户每天发生一件家庭事件的概率（孩子发烧、夫妻吵架、家庭聚餐……）。事件会同时落到全家人身上。",
    "family.members_as_agents": "开局前把同住的学龄子女和同住长辈变成真正的居民：有自己的日程、感知、记忆和地图上的位置，住在这户的家里（孩子白天去最近的学校）。账本上他们仍是被抚养人——没有账户，费用照旧由这户承担——也不会独自出行。默认关闭：每多一个这样的居民，模型开销就和普通居民一样多一份。",
    "family.members_as_agents.min_elder_age": "比这个年龄小的同住父母往往还在工作，需要自己的工作和收入，所以仍留在场外。",
    "family.members_as_agents.min_child_age": "从这个年龄到 17 岁的同住子女成为居民（学龄）。更小的孩子仍在场外。",
    "family.members_as_agents.max_new_agents": "一次运行最多新增多少位这样的居民——开销的硬上限。",
    "family.events.contagion_weight": "同住家人之间情绪和压力的互相影响强度。它是「向对方靠拢」而不是凭空加减：全家都平静时不会产生任何漂移。调到 0 就关掉传染。",
    "family.cohabitation": "未婚但住在一起的那部分人。他们拿到的是「伴侣」而不是「配偶」，也不会有共同子女。",
    "family.cohabitation.share": "这个年龄区间内的未婚居民里，有多少和伴侣同居。",
    "family.pairing": "怎么给已婚居民找配偶。同性伴侣未建模；实在配不上的人会拿到一位场外配偶，而不是被退回单身。",
    "family.pairing.prefer_in_sim": "先尝试在参与仿真的居民之间配对。关掉之后所有配偶都在场外，家里就不会有另一个会自己行动的人。",
    "family.pairing.spouse_age_gap_mean": "场外配偶比本人大几岁（男方年长为正）。仿真内配对用的是两人的真实年龄，不受这个值影响。",
    "family.pairing.same_district_bonus": "两人住在同一个城区时，配成夫妻的加权。调高会让夫妻更集中在同一片区。",
    "family.fertility": "谁有孩子、有几个、孩子多大。这几个旋钮直接决定了日程里的接送和账上的育儿开销。",
    "family.fertility.p_second_child": "已经有一个孩子的家庭再生第二个的比例。",
    "family.fertility.p_third_child": "已经有两个孩子的家庭再生第三个的比例。",
    "family.fertility.parent_age_at_first_birth": "父母生头胎时的年龄区间。孩子的岁数是从这里倒推的，所以调高会让孩子整体偏小。",
    "family.coresidence": "谁和谁住在一起。同住是关键：只有共居的家人才会共享住处、产生日常照料、互相传染情绪。",
    "family.coresidence.with_parents_migrant": "外地户籍的未婚居民和父母同住的比例。默认远低于本地户籍，这是刻意的。",
    "family.coresidence.shared_rental_share": "既不和父母住、也没有伴侣的未婚居民里，有多少是合租而不是独居。合租的人在家里至少还有个室友。",
    "family.coresidence.multigen_base": "没有幼儿时，老人搬来同住的概率。",
    "family.coresidence.young_child_max_age": "多大以内算「需要有人全天看着」的幼儿。它同时影响三代同堂的概率和托育开销。",
    "family.coresidence.elder_with_child_age": "居民本人到了这个岁数，就可能反过来和成年子女同住。",
    "family.coresidence.elder_with_child_share": "到龄老人里有多少真的和成年子女住在一起。",
    "family.duties": "家庭责任怎么进日程：接送、陪写作业、照料老人、回家吃晚饭。工作日和周末给的是不同的责任。",
    "family.duties.school_age_max": "多大以内的孩子还需要接送和陪写作业。超过这个岁数只剩下「关心学业」这类轻责任。",
    "family.duties.preschool_age_max": "多大以内算学龄前。学龄前的孩子最费时间也最费钱，还会拉高老人来同住帮忙的概率。",
    "family.duties.elder_care_age": "同住的老人到了这个岁数就会产生实打实的照料责任（吃药、陪诊），而不只是一起吃饭。",
    "family.finance": "家里的钱：养孩子、养老人，以及伴侣之间互相补窟窿。所有流水都守恒，不会凭空产生或消失。",
    "family.finance.preschool_extra_monthly": "学龄前孩子在基础开销之外每月多花的钱（托班、看护）。",
    "family.finance.elder_support_min_age": "父母到了这个岁数才开始需要赡养费。",
    "family.finance.coresident_elder_monthly": "同住老人每月的花销。比寄出去的赡养费低，但不是零。",
    "family.finance.shared_rent_discount": "多人同住时，一个人实际承担的房租相当于独居的百分之多少。",
    "family.finance.spouse_bailout_enabled": "一方现金见底时，另一方先补上，而不是让他先去借钱。关掉之后夫妻就是各花各的。",
    "family.finance.dual_income_security_bonus": "家里有第二份收入时，每天给经济安全感加多少。数值很小，靠的是长期累积的倾向而不是一次性冲击。",
    "family.finance.sole_earner_stress": "独自养家时每天增加多少压力，按照护负担放大。",
    "family.events": "家庭里发生的事，以及一家人情绪的互相影响。",
    "family.events.contagion_enabled": "是否让同住家人之间的情绪和压力互相影响。",
    "family.events.remote_contagion_weight": "不同住的家人（外地的成年子女、前任）的影响强度。默认比同住低一个数量级。",
    # ---- 道德取向（阴暗面）----
    "moral": (
        "每个居民的道德取向：大五人格管不到的那一维。黑暗三角（马基雅维利主义/自恋/精神病态）"
        "决定一个人在什么条件下更可能占人便宜，共同体导向决定他愿不愿意为别人多担一点。"
        "整个子系统默认关闭——打开它等于换一批人，之前跑出来的结果不再可比。"
    ),
    "moral.enabled": (
        "是否启用道德取向层。默认关闭。这个开关一开，居民的动作菜单和两项权衡分量都会变，"
        "所以用它做实验时要给这轮运行单独标一个可比性版本。"
    ),
    "moral.channels": (
        "道德取向从哪几条路影响居民，可以分别关掉。rules 是确定性规则（往菜单里放什么动作、"
        "两个权衡分量算多大），零调用且可复现；prompt 把处世方式写成句子进决策提示词；"
        "voice 只影响日记文风。分开是为了能区分「决策变了」和「文风变了」。"
    ),
    "moral.profile_path": (
        "每位居民的道德分数（z 分，正数偏高、负数偏低）：mach 马基雅维利主义、narc 自恋、"
        "psych 精神病态、communal 共同体导向。文件不存在时按先验现场抽样，所以新克隆也能跑。"
    ),
    "moral.output_dir": (
        "把这一轮实际生效的分数写出来（agent_moral.csv）。有了它，别人回头看这轮结果时"
        "不会以为用的是别处的配置。"
    ),
    "moral.strength": (
        "所有通道一起缩放的力度。调到 0 等于道德层不起作用但数据还在，可以拿来做对照组。"
    ),
    "moral.amplitude": (
        "两项权衡分量在「选哪个动作」里占多大权重。参照系是旁边已有的权重项：成长动机 0.6、"
        "习惯惯性约 0.9。刻意比大五人格的单项幅度大一点——大五管的是「倾向什么」，"
        "道德管的是「愿不愿意为别人吃亏」，后者是取舍不是偏好，两项同时拉扯才叫取舍。"
    ),
    "moral.licensing_discount": (
        "攒下的道德信用会把下一次利他行为压低多少。这就是「道德许可」：干过好事的人，"
        "下一件好事做得更勉强，而下一件坏事做得更顺手（Gino & Ariely 2010）。"
    ),
    "moral.licensing_bonus": (
        "攒下的道德信用会把下一次利己行为抬高多少。同样是道德许可的另一头："
        "越是觉得自己是好人，越容易在小事上放纵自己。"
    ),
    "moral.scarcity_damping": (
        "日子越过越紧，人越顾不上帮别人。这个系数把经济不安全感接进利他分量。"
    ),
    "moral.witness_damping": (
        "有人在看着，占便宜就更难发生。这是整套机制里最强的一道刹车：私下机会大约是"
        "当众机会的两倍——「没人看着」在文献里的效应量本来就很大。"
    ),
    "moral.gain_weight": (
        "这件事对当事人自己有多大好处，占机会主义分量的多少。不占便宜就没人会去做，"
        "所以这一项决定的是「值不值得」，不是「会不会」。"
    ),
    "moral.cost_weight": (
        "这件事要当事人自己付出多少，占利他分量的多少。帮人不花钱的好事不算好事，"
        "否则模型会奖励一种没人真会做的利他。"
    ),
    "moral.credit_gain": (
        "做一件利他的事攒多少信用，代价越大攒得越多。信用是自我正当化的余额，不是美德分。"
    ),
    "moral.credit_decay": (
        "信用每天按比例衰减多少。是比例衰减不是定额扣减——定额扣减会在固定天数后归零，"
        "把「信用」变成一道硬闸门而不是渐淡。0.06 相当于半衰期约十一天。"
    ),
    "moral.transgression_penalty": (
        "做一件不端的事要花掉多少信用。不管有没有人看见，这笔账都要算——"
        "自我正当化是被这个行为本身消耗掉的；被人当场撞见，只是让账单更大。"
    ),
    "moral.reputation": (
        "邻居们对此的反应。曝光的代价落在**关系**上——信任下降、摩擦上升、这段关系上记一条"
        "背叛史——于是决策环（它本来就在读这三个标量）会自然地疏远行为人，不用另加任何评分项。"
        "消息最多传两跳，且每转述一次就衰减一次，所以一次不端让行为人失去的是几段关系，"
        "而不是全部关系。"
    ),
    "moral.reputation.enabled": (
        "被撞见的不端行为是否要让行为人付出声誉代价。随道德子系统一起关闭，属于 rules 通道。"
    ),
    "moral.reputation.max_witnesses": (
        "一次行为最多可能被行为人最亲近的几个人看见。设为 0 表示这件事只留在行为人与账本之间。"
    ),
    "moral.reputation.gossip_probability": (
        "目击者把消息转述出去的概率。不是每个目击者都爱传闲话，而爱传的那些人才有意思。"
    ),
    "moral.reputation.max_hops": (
        "消息能传多远。两跳就是「同事的同事」——足够走出身边的小圈子，又不至于让全镇午饭前都知道。"
    ),
    "moral.reputation.hearsay_factor": (
        "二手消息让行为人付出的代价，是亲眼看见的几分之几。耳听为虚，信任损失更小。"
    ),
    "moral.reputation.trust_hit": (
        "目击者对行为人损失多少信任。"
    ),
    "moral.reputation.friction_rise": (
        "目击者对行为人增加多少摩擦。决策环直接读的就是这一项。"
    ),
    "moral.reputation.closeness_hit": (
        "目击者损失多少亲近。刻意压得很小：一次背叛是伤害一段关系，不是删掉一段关系。"
    ),
    "moral.reputation.betrayal_decay": (
        "背叛分每天衰减多少。发生过的事仍然发生过——历史留着——但它不再那么烫。"
    ),
    "moral.reputation.max_history": (
        "一段关系记多少条背叛。是个上限，长周期运行时不会无限膨胀。"
    ),
    "moral.sampling": (
        "没有标定文件时怎么现场生成道德分数。先验的均值不是零是有意的：精神病态本来就稀有，"
        "共同体导向本来就普遍，把这个偏斜拉平，就把这两个构念最要紧的东西抹掉了。"
    ),
    "moral.sampling.seed": (
        "先验抽样的随机种子。固定它，两次运行抽到的是同一批人。"
    ),
    "moral.prompt": (
        "把道德取向写进提示词的参数。和人格那套同名同义，读一遍就知道怎么调。"
    ),

}

#: Full dotted path (or bare last segment) -> Chinese label. Full path wins.
LABELS: dict[str, str] = {
    "background_population": "背景居民",
    "background_population.size": "背景居民人数",
    "background_population.seed": "人口与通勤随机种子",
    "background_population.closure_line": "停运公交线路（0 为正常开行）",
    "background_population.closure_start": "停运首日",
    "background_population.closure_end": "停运末日",
    "implicit_learning": "内隐学习",
    "implicit_learning.version": "学习版本（1 仅例会，2 跨社交场景）",
    "implicit_learning.apply_bias": "应用习得的动作权重",
    "implicit_learning.interruption_probability": "听众打断发言的概率",
    # 通用
    "media": "公共媒体：城市自己的新闻业（电视台 / 报纸 / 广播 / 网络媒体）。",
    "media.enabled": "关掉这一层，居民就只读城外的信息源，城内不再有任何媒体。",
    "media.outlets": "媒体机构列表：按 id 覆盖内置的四家（城市电视台 / 城市日报 / 城市交通广播 / 本地生活网），新的 id 新增一家。触达上限决定一条消息最多能走多远，可信度决定读者被推动多少。",
    "media.auto_digest": "每日自动播报：每家勾选了 auto_digest 的媒体每天发一条当日城市要闻。零模型调用、可复现。",
    "media.auto_digest.enabled": "关掉就没有自动要闻，只剩手动发布的消息。",
    "media.reach": "触达模型：一条消息被某个居民看到的概率，由媒体的触达上限、这个人的媒介习惯（年龄 / 职业 / 学历 / 平台依赖）与注意力共同决定。",
    "media.reach.attention_floor": "注意力下限：公共媒体不只抵达关心的人，没兴趣的居民也有这一份。",
    "media.reach.attention_weight": "注意力在触达里的权重，越大越看重「他会不会注意到」。",
    "media.reach.interest_bonus": "话题命中兴趣词时额外加多少注意力。",
    "media.reach.broadcast_bonus": "全市广播额外加多少注意力。",
    "media.effects": "读到消息之后改状态的部分：压力、情绪、经济安全感、城市认同，以及各自的单条与单日上限。",
    "media.effects.enabled": "关掉就只进感知与记忆，不改任何状态。",
    "media.effects.base_scale": "一条满力度的头条（重要性 1、语气 ±1）在 0..1 的状态尺上推多大。普通新闻落在这之下。",
    "media.effects.stress_cap": "单条消息对压力的上限。",
    "media.effects.emotion_cap": "单条消息对情绪的上限。",
    "media.effects.econ_cap": "单条消息对经济安全感的上限。",
    "media.effects.identity_cap": "单条消息对城市认同的上限。",
    "media.effects.daily_stress_cap": "一天之内所有消息加起来对压力的上限：头条再多也不会叠成一次崩溃。",
    "media.effects.daily_emotion_cap": "一天之内所有消息加起来对情绪的上限。",
    "media.effects.daily_econ_security_cap": "一天之内所有消息加起来对经济安全感的上限。",
    "media.effects.daily_city_identity_cap": "一天之内所有消息加起来对城市认同的上限。",
    "media.effects.credibility_floor": "媒体可信度换算成反应力度的底线。",
    "media.effects.credibility_weight": "媒体可信度换算成反应力度的权重：可信度越高，读者被推得越动。",
    "enabled": "启用", "output_dir": "输出目录", "cache_path": "缓存文件", "timeout": "超时(秒)",
    "url": "地址", "base_url": "地址", "host": "监听地址", "port": "端口", "seed": "随机种子",
    "mode": "模式", "model": "模型", "type": "类型", "api_key": "密钥（明文）",
    "api_key_env": "密钥环境变量", "api_key_envs": "密钥环境变量候选", "max_tokens": "最大 token",
    "temperature": "温度", "stream": "流式输出", "max_chars": "最大字数", "top_k": "召回条数",
    "randomness": "随机性", "max_items": "条目上限", "state_path": "状态文件", "description": "说明",
    "every_days": "间隔天数", "lookback_days": "回看天数", "min_age_days": "最小年龄(天)",
    "max_outputs": "产出上限", "min_episodes": "最少经历数", "floor": "下限", "daily_rate": "每日速率",
    "grace_days": "宽限天数", "adopt_chance": "采纳概率", "retire_after_days": "闲置退役天数",
    "max_new_per_day": "每日新增上限", "salience_floor": "重要度下限", "interval_minutes": "间隔(分钟)",
    "max_per_day": "每日上限", "trigger_salience": "触发重要度", "hint_chars": "提示长度",
    # 仿真
    "agent_ids": "参与居民", "sim_days": "仿真天数", "seconds_per_day": "每天秒数",
    "simulate_realtime": "实时等待", "print_agent_profile": "打印人物设定",
    "time_step_minutes": "时间步长(分钟)", "time_grid_snap": "对齐时间格",
    "long_run": "长时段快进", "brief_llm": "简报用 LLM", "max_state_delta": "单步状态变化上限",
    "brief_max_chars": "日简报字数上限", "unit": "步长单位",
    "period_brief_max_chars": "阶段简报字数上限", "hook_chunk_days": "日钩子补跑区块(天)",
    "simulation_mode": "仿真模式", "group": "群体层", "cohort_axes": "分群维度",
    "min_cohort_size": "最小群体人数", "materialization_budget": "每天单独跑的人数",
    "audit_fraction": "审计抽样比例", "focal_ids": "焦点居民", "residual_alarm": "审计残差告警线",
    "audit_boost_factor": "告警后审计倍数", "audit_boost_max": "审计倍数上限",
    "audit_cooldown_days": "审计回落天数",
    "action_space": "动作空间生成", "activities_per_call": "每次调用问几个活动",
    # 大五人格
    "personality": "大五人格", "channels": "生效通道", "rules": "规则通道", "prompt": "提示词通道",
    # ---- 道德取向 ----
    "amplitude": "权衡幅度",
    "licensing_discount": "道德许可·抑制利他",
    "licensing_bonus": "道德许可·解锁利己",
    "scarcity_damping": "匮乏·抑制利他",
    "witness_damping": "目击者·抑制利己",
    "gain_weight": "个人收益权重",
    "cost_weight": "自我付出权重",
    "credit_gain": "一次善举攒多少信用",
    "transgression_penalty": "一次不端花掉多少信用",
    "credit_decay": "信用每日衰减",
    # ---- 声誉传播 ----
    "reputation": "声誉传播",
    "max_witnesses": "一次最多几个目击者",
    "gossip_probability": "目击者转述概率",
    "max_hops": "消息传多远",
    "hearsay_factor": "二手消息的折价",
    "trust_hit": "目击者损失多少信任",
    "friction_rise": "目击者增加多少摩擦",
    "closeness_hit": "目击者损失多少亲近",
    "betrayal_decay": "背叛分每日衰减",
    "max_history": "每段关系记多少条背叛",
    "voice": "文风通道", "profile_path": "人格分数表", "strength": "总力度",
    "style_fit_amplitude": "动作偏好幅度", "modifier_band": "乘性调节上限",
    "residual_ratio": "个体差异比例", "render_midpoint": "写入门槛", "render_spread": "门槛过渡带",
    "strong_z": "强描述阈值", "max_dims": "每段最多几条", "floor_z": "不写下限",
    "emotion_baseline": "情绪基准线",
    "recovery_rate": "回归速率",
    "n_recovery_slope": "神经质·回归放缓", "n_baseline_slope": "神经质·基线下移",
    "e_baseline_slope": "外向性·基线上移",
    "sampling": "先验采样", "correlations": "维度间相关",
    "rescale": "采样后重标定",
    "calendar": "日历", "start_date": "开局日期", "start_weekday": "开局星期", "weekend_days": "周末",
    "background": "时代背景", "csv_path": "居民状态表", "md_path": "人物设定文档",
    "real_routes": "真实路线",
    "map_path": "虚拟地图", "map_mode": "地图模式", "real_map_path": "真实地图数据",
    "run_output_dir": "运行产物根目录",
    "stateful": "跨轮保留记忆", "memory_dir": "记忆目录", "log_dir": "日志目录",
    "diary_output_dir": "日记目录", "environment_output_dir": "环境输出目录",
    "visualization": "轨迹可视化", "site_path": "页面路径", "flush_every_frames": "刷盘帧间隔",
    "environment_config_path": "环境配置文件", "memory_model_version": "记忆格式版本",
    "require_clean_reset_on_memory_model_change": "格式变更强制重置",
    "vector_db_path": "向量库文件", "vector_db_dim": "向量维度", "vector_db_top_k": "向量召回条数",
    "vector_db_max_chars": "单条入库字数上限", "vector_db_embedding_provider": "向量化方式",
    "memory": "记忆机制", "salience_weight": "重要度加权", "decay_halflife_days": "衰减半衰期(天)",
    "growth_boost": "成长相关加权", "growth_boost_strength": "成长加权强度",
    "consolidation": "记忆整理", "decay": "遗忘", "skill_consolidation": "技能沉淀",
    "skills": "技能库", "global_dir": "公共技能目录", "inject_into_cognition": "居民做决定时提供技能提示",
    "inject_into_work_brief": "在工作简报中列出技能", "max_per_prompt": "每次最多提供的技能数",
    "auto_search": "工作时自动搜技能", "search_dirs": "额外技能目录", "skills.online": "联网技能市场",
    "skills.online.api_base": "市场地址", "skills.online.cache_dir": "下载缓存目录",
    "skills.online.min_installs": "最低安装数",
    "policy_events": "预设政策事件", "life_events": "生活事件队列", "event_dir": "事件目录",
    "events_file": "事件文件", "severity_state_amplify": "严重度放大系数",
    "reshape": "当天日程改写", "severity_threshold": "严重度阈值", "window_minutes": "影响窗口(分钟)",
    "aftermath": "事件余波", "min_severity": "最小严重度", "decay_per_day": "每日衰减",
    "min_residual": "残留下限", "max_age_days": "最长持续(天)", "state_pressure_scale": "状态压力系数",
    "routine_change": "日程偏离", "base_chance": "基础概率", "event_boost": "事件加成",
    "policy_boost": "政策加成", "max_chance": "概率上限", "severity_pivot": "严重度支点",
    "event_trigger_scale": "事件触发系数", "event_trigger_cap": "事件触发上限",
    "time_plausibility": "时间合理性", "repair_schedule": "修复日程",
    "gate_actions": "动作时段闸门", "gate_activity_changes": "改程时段闸门",
    "max_shift_minutes": "最大挪动(分钟)", "soft_penalty": "灰区惩罚",
    "hard_penalty": "离谱惩罚", "deviation_chance": "例外概率",
    "daily_planning": "每日排程", "anchor_minutes": "锚点粒度(分钟)",
    "random_delay_max_minutes": "随机延迟上限(分钟)", "autoregressive": "以昨天为底稿",
    "flexible": "弹性日程", "min_items": "最少条目", "max_items_": "最多条目",
    "max_time_shift_minutes": "最大挪动(分钟)", "min_gap_minutes": "最小间隔(分钟)",
    "allow_insertions": "允许插入新活动", "min_anchor_match": "锚点贴合下限",
    "spontaneity": "自发性", "base_thought_chance": "冒念头基础概率",
    "max_thought_chance": "冒念头概率上限", "social_boost": "社交加成",
    "low_self_control_boost": "自控力低加成", "stress_boost": "压力加成",
    "fatigue_boost": "疲劳加成", "hunger_boost": "饥饿加成",
    "impulse_activity_chance": "冲动行为概率", "random_action_chance": "随机行为概率",
    "max_override_bonus": "覆盖加成上限",
    "concurrency": "并行度", "day_routine_workers": "日程生成并发数",
    "performance": "运行耗时", "sample_limit": "最近耗时样本数",
    "cognition_cache": "认知缓存",
    "cognition_cache.action_space": "候选动作库缓存",
    "cognition_cache.location_bias": "地点动作偏好缓存",
    "cognition_cache.event_effect": "复用事件影响评估",
    "cognition_cache.policy_effect": "复用政策影响评估",
    "cognition_cache.max_entries": "缓存条数上限",
    "run_manifest": "运行清单", "html_report": "HTML 报告", "partial_write": "开跑时写 partial",
    "degraded_failure_share": "判为降级的失败请求占比",
    "external_rag": "为居民提供外部资料", "bootstrap": "模拟开始时提供背景资料", "use_seed_script": "使用种子脚本",
    "only_when_empty": "仅在为空时", "profile_items": "画像条数", "web_items": "网络条数",
    "use_web_search": "使用联网搜索", "prefer_cached_news": "优先用缓存新闻",
    "max_chars_per_item": "单条最大字数", "runtime_absorb": "运行中持续吸收",
    "daily_quota_per_agent": "每人每日配额",
    # 环境 / 感知
    "local_physical": "本地环境感知", "crowd_busy_ratio": "拥挤阈值", "crowd_packed_ratio": "爆满阈值",
    "record_occupancy": "记录每个人在哪",
    "local_physical.capacity": "场所容量", "local_physical.capacity.categories": "会满的场所类别",
    "local_physical.capacity.agents_represent": "一个居民代表多少人（留空=沿用拥堵设定）",
    "local_physical.capacity.redirect_top_k": "被拒前尝试的同类场所数",
    "local_physical.rooms": "房间（同屋才算碰面）",
    "home": "居民的家与在家感知", "home.llm_enrich": "用大模型润色住宅",
    "home.record_observations": "逐步记录在家观察", "home.inject_into_perception": "把在家情况写进感知",
    "use_profile_income": "按简历上的收入发薪", "profile_income_jitter": "收入抖动幅度",
    "location_assignment": "住处与工作地分配", "location_assignment.mode": "分配方式",
    "workplace_candidates": "工作地候选数(0=不限)", "home_candidates": "住处候选数(0=不限)",
    "distance_decay": "距离衰减指数(工作地)", "home_distance_decay": "距离衰减指数(住处)",
    "traffic": "道路拥堵", "traffic.alpha": "BPR alpha", "traffic.beta": "BPR beta",
    "traffic.decay": "拥堵遗留权重", "agents_represent": "一个居民代表多少出行者",
    "max_congestion": "拥堵倍数上限", "mode_pcu": "各出行方式折算车当量",
    "road_capacity": "各等级道路通行能力", "suppress_rush_hour_mult": "让静态高峰倍数让位",
    "inject_into_perception": "让居民感知周围环境", "crowd_anomaly_ratio": "异常拥挤阈值",
    "crowd_anomaly_jump": "拥挤突增阈值",
    "anomaly": "异常判定", "intraday_threshold": "日内突发阈值",
    "distributed": "分布式中继", "cluster": "集群名", "node_id": "节点 ID",
    "local_agent_ids": "本地居民", "peer_agent_ids": "对端居民", "send_probability": "发送概率",
    "max_outbound_per_step": "每步最多外发", "max_inbound_per_step": "每步最多接收",
    "message_max_chars": "消息最大字数", "fail_fast": "失败即停", "relay": "中继客户端",
    "server": "中继服务端", "max_messages": "消息上限", "use_llm": "使用 LLM 生成",
    # 新闻
    "news": "新闻与检索", "sources_path": "源清单", "use_cache_first": "优先用缓存",
    "cache_ttl_hours": "首页缓存刷新间隔(真实小时)",
    "sources": "信息源", "registry_path": "信息源注册表", "feed_cache_path": "信息流缓存",
    "ttl_hours": "抓取间隔(真实小时)", "per_source_limit": "每源保留条数",
    "feed_visit_ratio": "看自己信息源的比例", "full_read": "抓取正文",
    "full_read_min_chars": "摘要短于多少字才抓正文", "diet": "信息食谱",
    "max_sources": "每人信息源数", "en_weight": "外语信息源权重",
    "search_api": "搜索 API 密钥", "brave_api_key_env": "Brave 密钥环境变量",
    "tavily_api_key_env": "Tavily 密钥环境变量",
    "daily_chance": "每日阅读概率", "max_reads_per_day": "每日最多阅读",
    "memory_excerpt_chars": "写入记忆的摘录长度", "user_agent": "User-Agent",
    "info_seek": "主动检索", "base_daily_chance": "每日基准概率", "max_seeks_per_day": "每日最多检索",
    "preferred_sites_per_agent": "每人偏好站点数", "prefer_source_visit_ratio": "直访源站比例",
    "engines": "搜索引擎", "max_results": "结果条数", "content_timeout": "正文超时",
    "content_max_chars": "正文最大字数", "x_mcp": "X / MCP", "bearer_token_env": "Token 环境变量",
    "min_interval_seconds": "最小间隔(秒)", "cooldown_on_429_seconds": "429 冷却(秒)",
    "cache_ttl_seconds": "缓存 TTL(秒)", "contextual_keywords": "上下文关键词",
    "contextual_max_keywords": "关键词上限", "event_driven": "事件驱动检索",
    "max_extra_seeks_per_day": "每日额外检索上限", "stress_threshold": "压力阈值",
    "curiosity_threshold": "好奇阈值", "trigger_chance_on_event": "触发概率",
    # 干预
    "intervention": "推荐与干预", "recommendation": "推荐", "source_weights": "来源权重",
    "relational": "熟人来源", "personalized": "个性化来源", "headline": "头条来源",
    "exposure_control": "曝光抑制", "toxicity_threshold": "毒性阈值",
    "misinformation_threshold": "不实内容阈值", "suppression_factor": "抑制强度",
    "stance": "立场更新", "alpha": "惯性系数", "positive_keywords": "正面词",
    "negative_keywords": "负面词", "toxicity_keywords": "毒性词",
    "misinformation_keywords": "不实内容词", "objectives": "目标权重",
    "cross_viewpoint_weight": "跨观点权重", "engagement_weight": "互动权重",
    "toxicity_penalty_weight": "毒性惩罚权重", "misinformation_penalty_weight": "不实惩罚权重",
    # 人的真实性
    "interests": "兴趣与成长", "daily_insert_chance": "每日新增概率", "weekend_boost": "周末加成",
    "progress_minutes_per_step": "每步进度(分钟)", "evolution": "兴趣更替",
    "goals": "目标体系", "review_interval_days": "复盘间隔(天)",
    "event_review_severity": "事件触发复盘阈值", "max_life_goals": "人生目标上限",
    "max_long_term": "长期目标上限", "max_short_term": "短期目标上限",
    "max_daily_progress_delta": "单日进度上限", "review_log_keep": "复盘记录保留条数",
    "relevance_floor": "相关度下限", "relevance_cap": "相关度上限",
    "max_reviews_per_day": "每日复盘上限",
    "human_realism": "人的真实性", "max_extra_calls_per_agent_day": "每人每日额外调用上限",
    "max_episodes_per_agent": "每人经历上限", "daily_consolidation_top_k": "每日整理条数",
    "salience_threshold": "重要度阈值", "decay_half_life_days": "衰减半衰期(天)",
    "recall": "回忆", "base_top_k": "基础召回", "max_top_k": "召回上限",
    "planning_top_k": "计划时召回", "action_top_k": "行动时召回",
    "reflection_top_k": "反思时召回", "interview_top_k": "采访时召回",
    "surface_min_score": "浮现最低分", "effect_scale": "影响系数", "review": "回顾",
    "behavior": "行为动力学", "habit_learning_rate": "习惯养成速度",
    "habit_min_occurrences": "成为习惯的最少次数", "inertia_weight": "惯性权重",
    "decision_noise": "决策噪声", "fatigue_work_gain": "工作疲劳增速",
    "fatigue_sleep_recovery": "睡眠恢复", "self_control_recovery": "自控力恢复",
    "time_pressure_decay": "时间压力衰减", "commitment_weights": "承诺度权重",
    "high": "高", "medium": "中", "low": "低", "avoidance_bonus_scale": "回避加成系数",
    "need_weights": "需求权重", "energy": "精力", "hunger": "饥饿", "social_need": "社交",
    "dynamic_behavior": "动态行为",
    # 离城出行
    "travel": "离开本市", "max_away_share": "在外人数上限", "fare_per_km": "每公里票价",
    "daily_surcharge": "在外日均开销", "paid_leave_days_per_year": "每年带薪年假天数",
    "compress_away_days": "压缩在外的日子",
    "travel.business": "出差", "travel.leisure": "旅行",
    "obligation_threshold": "责任感阈值", "daily_prob_over_threshold": "越线后每日概率",
    "min_cash_months": "现金下限（月）", "base_daily_prob": "基础日概率",
    "rail": "高铁", "air": "飞机",
    # 集成
    "extensions": "扩展钩子", "strict": "严格模式", "hooks": "钩子表",
    "collaboration": "协作会话", "sessions_dir": "会话目录",
    "max_concurrent_sessions": "并发会话上限", "max_context_events": "上下文事件上限",
    "step_retries": "步骤重试次数", "discussion": "讨论", "default_rounds": "默认轮数",
    "min_rounds": "最少轮数", "max_rounds": "最多轮数",
    "crowdsourcing": "群体智能众包", "max_pool_size": "最多参与人数",
    "max_participants_per_round": "每轮参与人数上限", "max_parallel_calls": "并发模型调用数",
    "default_strategy": "默认众包策略", "learning_rate": "报价学习率",
    "real_work": "真实工作执行", "queue_path": "任务队列", "artifacts_dir": "产物目录",
    "capabilities_cache": "能力缓存", "max_concurrent_tasks": "并发任务上限",
    "task_timeout_seconds": "任务超时(秒)", "tick_ingest_limit": "每 tick 摄入上限",
    "adapters": "适配器", "web_design": "网页设计", "code": "编码",
    "write_pytest": "同时写测试", "content": "文案", "teaching": "教学",
    "market": "接活市场", "seed_path": "种子文件", "store_path": "存储文件",
    "browse_top_k": "浏览条数", "max_taken_per_agent_per_day": "每人每日接单上限",
    "browse_probability_base": "浏览基础概率", "expire_after_sim_days": "过期天数",
    "auto_replenish": "自动补货", "replenish_threshold": "补货阈值",
    "external_hooks": "外部钩子", "webhook_url": "Webhook 地址", "mcp_server": "MCP 服务",
    "resident_feed": "线上社区",
    "moltbook": "Moltbook", "accounts_path": "账号文件", "moltbook.log_dir": "行动记录目录",
    "submolt": "默认版块", "min_post_interval_seconds": "发帖最小间隔(秒)",
    "compose_with_llm": "由模型写帖子", "read_feed": "发帖后浏览信息流", "feed_limit": "浏览条数",
    "timeout_seconds": "请求超时(秒)",
    # LLM
    "llm": "语言模型", "providers": "可用后端", "routing": "任务路由",
    "default": "默认后端", "tasks": "按任务指定", "model_name": "旧版模型名",
    "ollama_url": "旧版 Ollama 地址", "llm_timeout": "旧版超时(秒)",
    "authorization_scheme": "鉴权方式", "authorization_retry_schemes": "鉴权重试方式",
    "include_x_api_key": "附带 x-api-key",
    # 经济（与 site/dashboard/external.js 的标签表保持一致）
    "economy": "经济 / 货币系统", "currency": "币种",
    "public_sector": "公共部门", "government": "现任政府", "announce": "每天告知居民",
    "public_sector.modules": "公共服务模块",
    "public_sector.modules.opinion": "舆情模块",
    "public_sector.modules.elections": "选举模块",
    "public_sector.modules.services": "公共服务模块开关",
    "public_sector.options": "施政参数",
    "public_sector.options.deficit_policy": "财政赤字处理方式",
    "public_sector.options.deficit_limit": "赤字上限",
    "public_sector.options.admin_cost_rate": "行政成本比例",
    "public_sector.options.execution_rate": "政策执行速率",
    "public_sector.options.execution_delay_days": "政策执行延迟（天）",
    "media": "公共媒体",
    "media.outlets": "媒体机构",
    "media.auto_digest": "每日摘要",
    "media.reach": "消息传播范围",
    "media.reach.attention_floor": "基础关注度",
    "media.reach.attention_weight": "关注度权重",
    "media.reach.interest_bonus": "兴趣匹配加成",
    "media.reach.broadcast_bonus": "全城广播加成",
    "media.effects": "阅读影响",
    "media.effects.base_scale": "基础影响强度",
    "media.effects.stress_cap": "单条压力影响上限",
    "media.effects.emotion_cap": "单条情绪影响上限",
    "media.effects.econ_cap": "单条经济安全感影响上限",
    "media.effects.identity_cap": "单条城市认同影响上限",
    "media.effects.daily_stress_cap": "每日压力影响上限",
    "media.effects.daily_emotion_cap": "每日情绪影响上限",
    "media.effects.daily_econ_security_cap": "每日经济安全感影响上限",
    "media.effects.daily_city_identity_cap": "每日城市认同影响上限",
    "media.effects.credibility_floor": "可信度基础影响",
    "media.effects.credibility_weight": "可信度权重",
    "public_sector.schedule": "换届安排", "governments": "政府档案", "policies": "政策",
    "public_sector.modules": "可选子系统", "public_sector.options": "参数",
    "public_sector.modules.opinion": "民意模块",
    "public_sector.modules.elections": "选举模块",
    "public_sector.modules.services": "公共服务模块",
    "public_sector.options.deficit_policy": "赤字政策",
    "public_sector.options.deficit_limit": "赤字警戒线",
    "public_sector.options.admin_cost_rate": "行政成本比例",
    "public_sector.options.execution_rate": "政策推进速度",
    "public_sector.options.execution_delay_days": "政策生效滞后（天）",
    "public_sector.options.opinion_source": "态度从哪来",
    "public_sector.options.elections_mode": "选举怎么发生",
    "name": "名称", "income_tax_exemption": "个税起征点（元/月）",
    "income_tax_rate_scale": "个税税负（基准的倍数）",
    "social_insurance_rate_scale": "社保个人缴费（基准的倍数）",
    "medical_reimbursement": "医保报销比例 [下限, 上限]", "min_hourly_wage": "最低时薪",
    "unemployment_benefit_daily": "失业救济（元/天）", "pension_daily": "养老金（元/天）",
    "basic_income_daily": "基本收入（元/天）", "medical_reimbursement_range": "医保报销比例区间",
    "tax": "个人所得税", "monthly_exemption": "月起征点",
    "default_special_deduction": "专项附加扣除", "brackets": "税率表 [上限, 税率, 速算扣除]",
    "social_insurance": "社会保险（个人缴纳比例）", "pension_rate": "养老", "medical_rate": "医疗",
    "unemployment_rate": "失业", "work_injury_rate": "工伤", "maternity_rate": "生育",
    "housing_fund_rate": "公积金（个人）", "housing_fund_employer_rate": "公积金（单位）",
    "base_cap": "缴费基数上限", "base_floor": "缴费基数下限",
    "spending": "消费", "engel_curve": "恩格尔曲线 [收入, 食品占比, 储蓄率]",
    "budget_template": "预算分配模板", "income_elasticity": "收入弹性", "daily_variance": "日波动",
    "investment": "投资", "asset_returns": "资产收益 [均值, 波动]", "portfolio_profiles": "组合画像",
    "auto_save_enabled": "自动储蓄", "checking_buffer_months": "活期缓冲月数",
    "market_correlation": "市场共同因子相关度",
    "credit": "信贷", "credit_limit_months": "授信月数", "annual_interest_rate": "年利率",
    "hardship_liquidity_months": "困难期流动性月数", "min_spend_factor": "最低消费系数",
    "macro": "宏观周期", "initial_inflation_rate": "初始通胀率",
    "economy.macro.inflation": "内生通胀", "economy.macro.inflation.driver": "驱动方式",
    "economy.macro.inflation.anchor": "通胀锚点（年化）", "economy.macro.inflation.sensitivity": "缺口敏感度",
    "economy.macro.inflation.baseline_days": "需求基线天数", "economy.macro.inflation.window_days": "需求滑动窗口天数",
    "economy.macro.inflation.natural_unemployment": "自然失业率（phillips）",
    "economy.macro.inflation.suppress_phase_expense_mult": "压掉周期支出倍数",
    "economy.macro.inflation.wage_indexation": "工资跟涨比例",
    "initial_unemployment_rate": "初始失业率", "unemployment_from_agents": "失业率按居民实际统计", "cycle_phase_duration_days": "阶段时长区间（天）",
    "phases": "阶段顺序", "phase_effects": "各阶段效应", "income_mult": "收入乘数",
    "expense_mult": "支出乘数", "layoff_risk": "裁员概率", "raise_chance": "涨薪概率",
    "industry_conditions": "行业景气度", "expansion": "扩张期", "peak": "顶峰期",
    "contraction": "收缩期", "trough": "谷底期",
    "conservative": "保守型", "moderate": "稳健型", "aggressive": "激进型",
    "shocks": "冲击事件", "layoff_base_prob": "裁员基准概率", "raise_base_prob": "涨薪基准概率",
    "medical_emergency_prob": "医疗急症概率", "medical_cost_range": "医疗支出区间",
    "year_end_bonus_enabled": "年终奖", "year_end_bonus_months": "年终奖月数",
    "economy.routing": "支付路由", "merchant_labor_share": "商户劳动分成",
    "landlord_share": "房东分成", "landlord_keywords": "房东关键词",
    "friend_loans": "熟人借贷", "max_outstanding_months": "最大未偿月数",
    "lender_buffer_months": "出借方缓冲月数", "willingness_factor": "出借意愿系数",
    "sectors": "各部门的初始余额", "initial_firms_balance": "企业部门初始余额",
    "initial_government_balance": "政府初始余额", "initial_bank_balance": "银行初始余额",
    "initial_savings_months_min": "初始存款下限（月）",
    "initial_savings_months_max": "初始存款上限（月）",
    "inheritance_enabled": "启用继承/家庭资产", "inheritance_base_probability": "继承基准概率",
    "inheritance_age_peak_low": "继承年龄峰值下限", "inheritance_age_peak_high": "继承年龄峰值上限",
    "inheritance_ratio_min": "继承倍数下限", "inheritance_ratio_max": "继承倍数上限",
    "inheritance_hukou_bonus": "户籍加成", "hours_per_step": "每步小时数",
    "work_days_per_month": "月工作日", "work_hours_per_day": "日工作小时",
    "rent_income_ratio": "房租收入比", "daily_utilities_cost": "日水电",
    "base_living_cost_per_hour": "基础生活成本/小时", "min_hourly_income": "最低时薪",
    "income_volatility": "收入波动", "target_work_hours_per_day": "目标工时",
    "asset_safety_days": "资产安全天数", "income_seek_threshold": "求财阈值",
    "income_seek_probability_scale": "求财概率系数", "income_seek_activities": "求财行为词",
    "expense_ranges": "各类支出区间",
    # 外部环境生成器
    "external_environment": "外部环境生成器", "max_events_per_tick": "每 tick 最多事件数",
    "generator": "生成方式", "history_days": "回看天数",
    "natural": "自然事件", "daily_weather_chance": "每日天气概率",
    "extreme_chance": "极端天气概率", "weather_states": "天气状态与权重",
    "extreme_events": "备选极端事件", "economic": "经济事件",
    "daily_market_volatility": "市场日波动", "daily_market_drift": "市场日漂移",
    "market_news_threshold_pct": "行情播报阈值(%)", "macro_event_chance": "宏观事件概率",
    "macro_events": "备选宏观经济事件", "political": "政策事件",
    "daily_policy_chance": "每日政策概率", "technology": "科技事件",
    "work_technology": "工作场所新技术投放",
    "workplace_coverage": "工作场所覆盖比例（0–1）",
    "launch_day": "技术上线日",
    "work_technology.industry": "适用行业（留空为全部）",
    "adoption_probability": "居民每日采用概率（0–1）",
    "task_minutes": "常规任务工时（分钟）",
    "time_saving": "采用后节省工时比例（0–1）",
    "daily_tech_chance": "每日科技概率", "tech_events": "备选科技事件",
    "intraday": "日内突发", "natural_shock_chance": "自然突发概率",
    "economic_shock_chance": "经济突发概率", "political_shock_chance": "政策突发概率",
    "technology_shock_chance": "科技突发概率",
    "environment": "旧版环境事件（兼容）", "event_chance": "事件概率",
    "natural_events": "备选自然事件", "social_events": "备选社会事件",
    "external_environment_service": "外部环境服务（客户端）",
    "fallback_to_empty": "服务不可用时跳过当天事件",
    "environment_server": "外部环境服务（本机服务端）",
    # 家庭与户
    "family": "家庭与户", "overrides_path": "手工指定的家庭（文件）",
    "marital_status_bands": "婚姻状态分布（按年龄段）",
    "cohabitation": "未婚同居", "age_min": "起始年龄", "age_max": "结束年龄", "share": "比例",
    "pairing": "配偶匹配", "prefer_in_sim": "优先在仿真内配对",
    "in_sim_pair_share": "仿真内配对比例", "max_age_gap": "最大年龄差",
    "spouse_age_gap_mean": "夫妻年龄差均值", "same_district_bonus": "同区加权",
    "fertility": "生育", "p_any_child": "有孩子的概率（按年龄段）",
    "p_second_child": "生二孩概率", "p_third_child": "生三孩概率",
    "parent_age_at_first_birth": "初育年龄区间", "coresident_child_max_age": "子女同住年龄上限",
    "coresidence": "共居", "with_parents_local": "本地户籍与父母同住",
    "with_parents_migrant": "外地户籍与父母同住", "shared_rental_share": "合租比例",
    "multigen_base": "三代同堂基础概率", "multigen_with_young_child": "有幼儿时三代同堂概率",
    "young_child_max_age": "幼儿年龄上限", "elder_with_child_age": "老人投靠子女年龄",
    "elder_with_child_share": "老人与子女同住比例",
    "duties": "家庭责任", "school_age_max": "学龄年龄上限", "preschool_age_max": "学龄前年龄上限",
    "elder_care_age": "需照护的老人年龄",
    "family.finance": "家庭财务", "pooling_rate": "伴侣互助比例",
    "child_cost_monthly": "每孩月开销", "preschool_extra_monthly": "学龄前额外月开销",
    "elder_support_monthly": "赡养费（月）", "elder_support_min_age": "开始赡养的年龄",
    "coresident_elder_monthly": "同住老人月开销", "shared_rent_discount": "合租房租折扣",
    "spouse_bailout_enabled": "伴侣补现金缺口", "dual_income_security_bonus": "双职工安全感加成",
    "sole_earner_stress": "独自养家压力",
    "family.events": "家庭事件", "daily_probability": "每户每日事件概率",
    "family.members_as_agents": "家人成为居民", "min_child_age": "最小升级子女年龄",
    "min_elder_age": "最小升级长辈年龄", "max_new_agents": "新居民上限",
    "contagion_enabled": "启用户内情绪传染", "contagion_weight": "同住传染强度",
    "remote_contagion_weight": "异地家人传染强度",
    # 健康
    "health": "健康", "phys_baseline": "身体起点", "mental_baseline": "心理起点",
    "age_decline_start": "开始衰老的年龄", "age_decline_per_year": "每年衰减幅度",
    "phys_floor": "身体下限", "mental_floor": "心理下限",
    "phys_recovery_rate": "身体恢复速度", "mental_recovery_rate": "心理恢复速度",
    "stress_phys_drag": "压力对身体的拖累", "stress_mental_drag": "压力对精神的拖累",
    "fatigue_phys_drag": "疲劳对身体的拖累", "social_mental_recovery": "社交带来的恢复",
    "chronic_prevalence_scale": "慢性病患病率缩放", "max_chronic": "慢性病数量上限",
    "illness_daily_probability": "每日突发小病概率", "illness_recovery_days": "自愈天数",
    "illness_severity_drop": "每日病势下降", "illness_phys_drag": "病势对身体压制",
    "clinic_cost": "一次门诊花费", "clinic_interval_days": "复诊间隔天数",
    "medication_cost": "每种慢病月药费", "medication_interval_days": "买药间隔天数",
    "checkup_cost": "一次体检花费", "checkup_interval_days": "体检间隔天数",
    "sick_leave_phys_threshold": "请假的身体门槛",
    # ---- 顶层分组（还没有中文标签的那些） ----
    # 这些键本身就是一棵子树的名字。面板把分组标题渲染成它的标签，
    # 没有标签就只剩一个英文蛇形词（`city_news` / `event_impact` / `twin`）。
    "city_news": "城市新闻", "event_impact": "事件影响级联",
    "twin": "孪生世界", "replan": "重规划", "openclaw": "OpenClaw 桥接",
    "spatial_preferences": "空间偏好", "transport_habit": "出行习惯",
    "car_ownership": "汽车拥有", "two_wheeler_ownership": "两轮车拥有",
    "mode_choice": "出行方式选择", "organizations": "持久组织",
    "moral": "道德取向", "agent_import_output_dir": "导入居民输出目录",
    "network_output_dir": "社交网络输出目录", "state_output_dir": "状态输出目录",
    # ---- 经济：支出结构 / 预算模板 / 收入弹性 共用同一批词 ----
    # 三个子树各有一套 food/housing/... ，含义相同（花在哪儿）但角色不同
    # （区间 / 模板 / 弹性），所以按全路径写，不能只写末段。
    "economy.expense_ranges.food": "食品支出区间", "economy.expense_ranges.clothing": "衣着支出区间",
    "economy.expense_ranges.transport": "交通支出区间", "economy.expense_ranges.housing": "住房支出区间",
    "economy.expense_ranges.leisure": "休闲支出区间", "economy.expense_ranges.education": "教育支出区间",
    "economy.expense_ranges.healthcare": "医疗支出区间", "economy.expense_ranges.misc": "其他支出区间",
    "economy.spending.budget_template.food": "食品·预算占比", "economy.spending.budget_template.housing": "住房·预算占比",
    "economy.spending.budget_template.transport": "交通·预算占比", "economy.spending.budget_template.clothing": "衣着·预算占比",
    "economy.spending.budget_template.leisure": "休闲·预算占比", "economy.spending.budget_template.education": "教育·预算占比",
    "economy.spending.budget_template.healthcare": "医疗·预算占比", "economy.spending.budget_template.misc": "其他·预算占比",
    "economy.spending.income_elasticity.food": "食品·收入弹性", "economy.spending.income_elasticity.housing": "住房·收入弹性",
    "economy.spending.income_elasticity.transport": "交通·收入弹性", "economy.spending.income_elasticity.clothing": "衣着·收入弹性",
    "economy.spending.income_elasticity.leisure": "休闲·收入弹性", "economy.spending.income_elasticity.education": "教育·收入弹性",
    "economy.spending.income_elasticity.healthcare": "医疗·收入弹性", "economy.spending.income_elasticity.misc": "其他·收入弹性",
    # ---- 经济：户籍加成 / 资产收益 / 组合 ----
    "economy.inheritance_hukou_bonus.urban": "城镇户籍加成", "economy.inheritance_hukou_bonus.city": "城市户籍加成",
    "economy.inheritance_hukou_bonus.town": "县城户籍加成", "economy.inheritance_hukou_bonus.rural": "农村户籍加成",
    "economy.inheritance_hukou_bonus.village": "乡村户籍加成",
    "economy.investment.asset_returns.deposits": "存款收益率区间", "economy.investment.asset_returns.funds": "基金收益率区间",
    "economy.investment.asset_returns.stocks": "股票收益率区间",
    "economy.investment.portfolio_profiles.conservative.deposits": "保守型·存款占比",
    "economy.investment.portfolio_profiles.conservative.funds": "保守型·基金占比",
    "economy.investment.portfolio_profiles.conservative.stocks": "保守型·股票占比",
    "economy.investment.portfolio_profiles.moderate.deposits": "稳健型·存款占比",
    "economy.investment.portfolio_profiles.moderate.funds": "稳健型·基金占比",
    "economy.investment.portfolio_profiles.moderate.stocks": "稳健型·股票占比",
    "economy.investment.portfolio_profiles.aggressive.deposits": "激进型·存款占比",
    "economy.investment.portfolio_profiles.aggressive.funds": "激进型·基金占比",
    "economy.investment.portfolio_profiles.aggressive.stocks": "激进型·股票占比",
    "economy.macro.industry_conditions.tech": "科技业景气度", "economy.macro.industry_conditions.finance": "金融业景气度",
    "economy.macro.industry_conditions.medical": "医疗业景气度", "economy.macro.industry_conditions.education": "教育业景气度",
    "economy.macro.industry_conditions.service": "服务业景气度", "economy.macro.industry_conditions.trade": "贸易业景气度",
    # ---- 环境：交通 ----
    "traffic.mode_pcu.car": "小汽车·通行当量", "traffic.mode_pcu.taxi": "出租车·通行当量",
    "traffic.mode_pcu.bus": "公交车·通行当量", "traffic.mode_pcu.e-bike": "电动车·通行当量",
    "traffic.mode_pcu.bike": "自行车·通行当量", "traffic.mode_pcu.walk": "步行·通行当量",
    "traffic.mode_pcu.metro": "地铁·通行当量",
    "traffic.road_capacity.arterial": "主干道·单向通行量", "traffic.road_capacity.collector": "次干道·单向通行量",
    "traffic.road_capacity.local": "支路·单向通行量", "traffic.road_capacity.road": "道路·单向通行量",
    # ---- 环境：空间偏好 / 出行习惯 / 车辆拥有 ----
    "spatial_preferences.anomaly_weight": "异常地点权重", "spatial_preferences.avoid_threshold": "回避阈值",
    "spatial_preferences.half_life_days": "偏好半衰期(天)",
    "transport_habit.deviation_probability": "偏离既定习惯的概率",
    "car_ownership.pivot_income_multiple": "购车收入倍数", "car_ownership.spread": "购车离散度",
    "car_ownership.driving_age": "最低驾驶年龄",
    "two_wheeler_ownership.pivot_income_multiple": "购车收入倍数", "two_wheeler_ownership.spread": "购车离散度",
    "two_wheeler_ownership.riding_age": "最低骑行年龄",
    "mode_choice.scored": "按打分选择出行方式",
    # ---- 大五人格：人格维度间的相关（oc=开放性·尽责性 …） ----
    "personality.sampling.correlations.oc": "开放性×尽责性 相关", "personality.sampling.correlations.oe": "开放性×宜人性 相关",
    "personality.sampling.correlations.oa": "开放性×外向性 相关", "personality.sampling.correlations.on": "开放性×神经质 相关",
    "personality.sampling.correlations.ce": "尽责性×情绪稳定 相关", "personality.sampling.correlations.ca": "尽责性×宜人性 相关",
    "personality.sampling.correlations.cn": "尽责性×神经质 相关", "personality.sampling.correlations.ea": "外向性×宜人性 相关",
    "personality.sampling.correlations.en": "外向性×神经质 相关", "personality.sampling.correlations.an": "宜人性×神经质 相关",
    # ---- 外出旅行 ----
    "travel.business.days": "出差·在外天数", "travel.family.days": "探亲·在外天数",
    "travel.leisure.days": "旅行·在外天数",
    # ---- 健康 / 家庭 / 组织 / 事件影响 ----
    "health.chronic_onset_daily_probability": "慢性病每日发病率", "health.clinic_phys_threshold": "就医的身体门槛",
    "family.members_as_agents.elders": "同住长辈也成为居民",
    "organizations.governance.threshold": "表决通过门槛", "organizations.governance.voting_days": "表决天数",
    "organizations.seeds": "初始组织",
    "organizations.participation": "成员发声与退出",
    "organizations.founding": "居民自发结社",
    "organizations.elections": "负责人选举与罢免",
    "organizations.elections.term_days":"任期（天）",
    "organizations.elections.voting_days":"选举投票期（天）",
    "organizations.diffusion":"制度学习与扩散",
    "organizations.diffusion.observe":"观察同类组织公开业绩",
    "organizations.diffusion.visible_days":"公开业绩可见期（天）",
    "organizations.opinions":"多数意见误判",
    "organizations.opinions.feedback":"公开匿名汇总",
    "organizations.opinions.minimum":"汇总所需最少答复数",
    "organizations.agenda":"公共议程",
    "organizations.agenda.slots":"每日展示名额",
    "organizations.agenda.ranking":"诉求排序",
    "organizations.agenda.days":"征集期限（天）",
    "organizations.collective":"集体行动",
    "organizations.collective.workers":"所需劳动人数",
    "organizations.collective.cost_cents":"项目费用（分）",
    "organizations.collective.duration":"募集天数",
    "organizations.mobility":"代际流动",
    "organizations.mobility.bequests":"去世时分配活期存款给子女",
    "organizations.labor":"劳资协商",
    "organizations.labor.days":"每轮协商天数",
    "organizations.delivery":"政策执行",
    "organizations.delivery.budget_cents":"每个机构的专项拨款（分）",
    "organizations.delivery.grant_cents":"每人补助（分）",
    "organizations.delivery.capacity":"每日办理上限",
    "organizations.delivery.days":"办理期限（天）",
    "organizations.migration":"跨城流动",
    "organizations.migration.cities":"同一世界内的城市代号列表",
    "organizations.budget":"参与式预算",
    "organizations.budget.budget_cents":"每个社区预留上限（分）",
    "organizations.spillover":"网络溢出实验",
    "organizations.spillover.amount_cents":"每人干预金额（分）",
    "organizations.spillover.seed":"随机分配种子",
    "organizations.factions": "组织内部派系",
    "organizations.norms": "公共空间规范",
    "organizations.norms.observe": "观察其他成员的做法",
    "organizations.norms.feedback": "允许赞许与提醒",
    "organizations.norms.window_days": "观察窗口（天）",
    "organizations.norms.threshold_percent": "最低成员占比（%）",
    "organizations.business": "企业经营",
    "organizations.business.capacity": "初始日产能（件）",
    "organizations.business.unit_cost_cents": "生产成本（分/件）",
    "organizations.business.price_cents": "初始单价（分）",
    "organizations.business.equipment_cents": "增加一件日产能的设备费用（分）",
    "organizations.business.bankruptcy_days": "触发破产的连续欠薪天数",
    "organizations.agreements": "组织签约与重组",
    "organizations.agreements.decision_days": "签署期限（天）",
    "organizations.founding.minimum_members": "成立所需人数（含发起人）",
    "organizations.founding.recruitment_days": "招募期限（天）",
    "organizations.participation.petition_days": "联署期限（天）",
    "organizations.participation.petition_percent": "联署门槛（%）",
    "event_impact.appraisal.llm_enabled": "用模型评估影响", "event_impact.appraisal.llm_min_severity": "调用模型的最低严重度",
    "event_impact.appraisal.max_events_per_step": "每步最多评估事件数",
    "event_impact.cascade.max_impacts_per_event": "每个事件最多级联影响数",
    # ---- 语言模型 / OpenClaw / 孪生 ----
    "llm.routing.fallback": "调用失败时的备用模型服务", "llm.routing.tasks.schedule": "日程安排使用的模型服务",
    "llm.providers.deepseek_flash.thinking": "深度思考", "llm.providers.deepseek_pro.thinking": "深度思考",
    "llm.providers.glm_5.thinking": "深度思考",
    "openclaw.auth_tokens": "授权令牌", "openclaw.id_range_start": "居民编号起点",
    "openclaw.push_tick_to_relay": "把 tick 推给中继",
    "openclaw.bridge_defaults.poll_interval_seconds": "轮询间隔(秒)",
    "openclaw.bridge_defaults.openclaw_gateway_url": "网关地址",
    "openclaw.bridge_defaults.openclaw_timeout": "网关超时(秒)",
    "openclaw.bridge_defaults.max_inbound_per_cycle": "每轮最多接收消息数",
    "twin.root": "孪生数据根目录", "twin.bindings_path": "绑定文件路径",
    "twin.snapshot_ttl_minutes": "快照保留(分钟)", "twin.max_snap_km": "最大匹配距离(公里)",
    # ---- 日程重规划 ----
    "replan.defer_gap_minutes": "延后间隔(分钟)",
    # ---- 中间分组：树里的折叠块也得有名字 ----
    "llm.providers.ollama_local": "本地 Ollama（Gemma3n）",
    "llm.providers.ollama_gemma4": "本地 Ollama（Gemma 4）",
    "llm.providers.ollama_qwen": "本地 Ollama（Qwen3.5）",
    "llm.providers.omlx_qwen": "本地 MLX 服务（Qwen3.5）",
    "llm.providers.openai_gpt": "OpenAI（GPT-5.4）",
    "llm.providers.chatgpt_subscription": "ChatGPT 订阅（通过 Codex）",
    "llm.providers.minimax": "MiniMax（M2.7）",
    "llm.providers.deepseek_flash": "DeepSeek（Flash 快速版）",
    "llm.providers.deepseek_pro": "DeepSeek（Pro 深度版）",
    "llm.providers.glm_5": "智谱 GLM-5",
    "llm.providers.local_qwen4b": "本地 vLLM（Qwen3 4B）",
    "event_impact.appraisal": "事件评估",
    "event_impact.cascade": "影响级联",
    "openclaw.bridge_defaults": "桥接默认参数",
    "organizations.governance": "组织治理规则",
    "public_sector.governments.baseline": "现行体制",
    "public_sector.governments.welfare": "福利型政府",
    "public_sector.governments.minimal": "小政府",
    "public_sector.governments.developmental": "发展型政府",
    "public_sector.governments.austerity": "紧缩型政府",
    "public_sector.governments.basic_income": "基本收入试点",
}


# ---------------------------------------------------------------------------
# Source-comment extraction
# ---------------------------------------------------------------------------


def _comment_maps(source: str) -> tuple[dict[int, str], dict[int, str]]:
    """Split a module's comments into standalone-line and trailing-inline maps."""
    standalone: dict[int, str] = {}
    inline: dict[int, str] = {}
    try:
        tokens = tokenize.generate_tokens(io.StringIO(source).readline)
        for tok in tokens:
            if tok.type != tokenize.COMMENT:
                continue
            text = tok.string.lstrip("#").strip()
            if not text:
                continue
            target = standalone if tok.line.lstrip().startswith("#") else inline
            target[tok.start[0]] = text
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return {}, {}
    return standalone, inline


def _clean(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    # Section banners like "---- Tax ----" head a group; they read as noise in
    # a tooltip attached to one key.
    text = re.sub(r"^-{2,}\s*|\s*-{2,}$", "", text).strip()
    if len(text) > _MAX_HELP_CHARS:
        text = text[: _MAX_HELP_CHARS - 1].rstrip() + "…"
    return text


def _comment_for(lineno: int, standalone: dict[int, str], inline: dict[int, str]) -> str:
    """The comment block directly above ``lineno``, else its inline comment."""
    block: list[str] = []
    cursor = lineno - 1
    while cursor in standalone:
        block.append(standalone[cursor])
        cursor -= 1
    if block:
        return _clean(" ".join(reversed(block)))
    return _clean(inline.get(lineno, ""))


def _walk_dict(
    node: ast.Dict,
    prefix: str,
    out: dict[str, str],
    standalone: dict[int, str],
    inline: dict[int, str],
) -> None:
    for key_node, value_node in zip(node.keys, node.values):
        if not isinstance(key_node, ast.Constant) or not isinstance(key_node.value, str):
            continue
        path = f"{prefix}.{key_node.value}" if prefix else key_node.value
        text = _comment_for(key_node.lineno, standalone, inline)
        if text and path not in out:
            out[path] = text
        if isinstance(value_node, ast.Dict):
            _walk_dict(value_node, path, out, standalone, inline)


@lru_cache(maxsize=1)
def source_help() -> dict[str, str]:
    """Extract ``path -> comment`` for every key literal in the settings fragments.

    Silently yields whatever it can: a parse failure in one module must not take
    down the whole 配置 panel, since the help text is a nicety and the values are
    not.
    """
    out: dict[str, str] = {}
    for _id, module, factory, _title, _help in SECTIONS:
        path = _SETTINGS_DIR / f"{module}.py"
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except (OSError, SyntaxError):
            continue
        standalone, inline = _comment_maps(source)
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef) or node.name != factory.__name__:
                continue
            for stmt in ast.walk(node):
                if isinstance(stmt, ast.Return) and isinstance(stmt.value, ast.Dict):
                    _walk_dict(stmt.value, "", out, standalone, inline)
    return out


# ---------------------------------------------------------------------------
# Public resolution
# ---------------------------------------------------------------------------


def help_for(path: str) -> str:
    """Help text for a dotted config path. Manual text wins over source comments."""
    if path in MANUAL_HELP:
        return MANUAL_HELP[path]
    return source_help().get(path, "")


def help_en_for(path: str) -> str:
    """English help for a dotted config path, or ``""`` when none is written.

    Only the curated table has an English twin. The extracted source comments
    do not and will not: they are Python comments aimed at whoever maintains
    the settings modules, and translating them would mean keeping two copies of
    a code comment in step. An empty string here is the honest answer — the
    panel falls back to the Chinese, which is the only text that exists.
    """
    return MANUAL_HELP_EN.get(path, "")


# Shared paths in the society settings tree. Keep repeated program fields scoped
# to education (e.g. "high" is a school stage here, not an intensity).
_SOCIETY_LABELS = {
    "resident_lifecycle": ("居民生命周期", "Resident lifecycle"),
    "resident_lifecycle.annual_mortality": ("年死亡率", "Annual mortality"),
    "resident_lifecycle.age_doubling_years": ("死亡风险翻倍间隔（年）", "Mortality doubling time (years)"),
    "resident_lifecycle.frailty_multiplier": ("衰弱风险倍数", "Frailty multiplier"),
    "human_realism.dynamic_friendships": ("动态朋友关系", "Evolving friendships"),
    "creativity": ("居民创造力", "Resident creativity"),
    "civic_window": ("政务服务窗口", "Civic service desk"),
    "civic_window.opening_hour": ("开门时间（小时）", "Opening hour"),
    "education": ("学校与大学", "Schools and universities"),
    "education.terms": ("学期安排", "Academic calendar"),
    "education.programs": ("培养项目", "Programs"),
    "education.students": ("在读学生", "Enrolled students"),
    "education.aid_budget_cents": ("助学金预算（分）", "Student aid budget (cents)"),
    "education.aid_source": ("助学金来源", "Student aid source"),
    "promises": ("竞选承诺", "Campaign pledges"),
}
_PROGRAM_LABELS = {
    "preschool": ("学前教育", "Preschool"),
    "primary": ("小学", "Primary school"),
    "middle": ("初中", "Junior high school"),
    "high": ("普通高中", "Senior high school"),
    "vocational": ("中职", "Vocational school"),
    "college": ("大专", "Junior college"),
    "nursing": ("护理学", "Nursing"),
    "accounting": ("会计学", "Accounting"),
    "masters": ("硕士", "Master's program"),
    "doctorate": ("博士", "Doctoral program"),
    "capacity": ("名额", "Places"),
    "courses": ("课程", "Courses"),
    "department": ("院系", "Department"),
    "entry_degrees": ("入学学历要求", "Entry qualifications"),
    "mentors": ("导师配置", "Supervision"),
    "导师组": ("导师组名额", "Supervisor group capacity"),
    "milestones": ("培养环节", "Milestones"),
    "practice": ("实习安排", "Placement"),
    "provider": ("实习单位", "Placement provider"),
    "school": ("学校", "School"),
    "stage": ("学段", "Stage"),
    "terms": ("学期数", "Number of terms"),
    "version": ("培养方案版本", "Curriculum version"),
}
for _path, (_zh, _en) in _SOCIETY_LABELS.items():
    LABELS[_path] = _zh
    LABELS_EN[_path] = _en


def label_for(path: str) -> str:
    """Chinese label for a dotted config path, falling back to the raw key."""
    if path in LABELS:
        return LABELS[path]
    last = path.rsplit(".", 1)[-1]
    if path.startswith("education.programs.") and last in _PROGRAM_LABELS:
        return _PROGRAM_LABELS[last][0]
    return LABELS.get(last, last)


def label_en_for(path: str) -> str:
    """English label for a dotted config path, or ``""`` when none is written.

    Resolved full-path-first then by last segment, matching :func:`label_for`,
    so a subtree that overrides a common leaf name keeps its own wording.
    """
    if path in LABELS_EN:
        return LABELS_EN[path]
    last = path.rsplit(".", 1)[-1]
    if path.startswith("education.programs.") and last in _PROGRAM_LABELS:
        return _PROGRAM_LABELS[last][1]
    return LABELS_EN.get(path.rsplit(".", 1)[-1], "")


def section_index() -> dict[str, str]:
    """Map every top-level CONFIG key to the section id that owns it."""
    index: dict[str, str] = {}
    for section_id, _module, factory, _title, _help in SECTIONS:
        for key in factory():
            index.setdefault(key, section_id)
    for section_id, keys in SECTION_EXTRA_KEYS.items():
        for key in keys:
            index.setdefault(key, section_id)
    return index


def section_meta() -> list[dict[str, str]]:
    """Ordered section descriptors for the panel's navigation.

    Bilingual: every descriptor carries both languages and the client picks.
    The server stays locale-agnostic, so the payload is cacheable and a
    language switch in the browser needs no refetch.
    """
    out: list[dict[str, str]] = []
    for section_id, _module, _factory, title, help_text in SECTIONS:
        english = SECTION_EN.get(section_id, ("", ""))
        out.append({
            "id": section_id,
            "title": title,
            "help": help_text,
            "title_en": english[0],
            "help_en": english[1],
            "group": SECTION_GROUP.get(section_id, "other"),
        })
    return out


__all__ = [
    "LABELS",
    "MANUAL_HELP",
    "SECTIONS",
    "SECTION_GROUPS",
    "help_for",
    "label_for",
    "section_index",
    "section_meta",
    "source_help",
]
