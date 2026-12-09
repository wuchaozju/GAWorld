"""健康模型：生理 / 心理双维度 + 慢性病。

这个模块是**纯函数**的：不碰 IO、不调模型、不认识总线。它回答四个问题：

1. **基线是谁的** —— 年龄、性格给出每个人天生的健康起点（``initial_health``）。
2. **时间怎么改** —— 每天向一个会自己移动的目标松弛（``daily_update``）：
   目标随年龄、慢性病、压力、疲劳上下漂移；急症压住目标；治好就放出来。
3. **事件怎么改** —— 一件人生事件对健康的影响是即时的（``event_health_deltas``）。
4. **健康反过来改什么** —— 看病、买药、体检、请假，以及这些要花的钱
   （``care_plan``）。

两条原则：

* **状态住在 ``agent["state"]`` 里**（``phys_health`` / ``mental_health`` /
  ``chronic_burden``），所以它自动出现在提示词、状态 CSV 和并行世界分析里；
  权威的明细（慢性病清单、病程、就医记录）住在 ``agent["ext"]["health"]``。
* **随机性留在合理范围内**（见项目偏好）：急症按概率发生，不按固定剧本；
  同种子的同一天必然复现。

设计：``docs/proposals/2026-11-22-agent-health-model.md``。
"""

from __future__ import annotations

import random
from typing import Any

PHYS_KEY = "phys_health"
MENTAL_KEY = "mental_health"
CHRONIC_KEY = "chronic_burden"

#: 插件命名空间（``agent["ext"][<id>]``）。
EXT_ID = "health"

DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": True,
    # 天生起点与衰老
    "phys_baseline": 0.92,
    "mental_baseline": 0.85,
    "age_decline_start": 30,
    "age_decline_per_year": 0.006,
    "phys_floor": 0.30,
    "mental_floor": 0.35,
    # 每日松弛速度：健康向"目标"回归的速度（越大恢复越快）
    "phys_recovery_rate": 0.025,
    "mental_recovery_rate": 0.012,
    # 压力 / 疲劳 / 社交对目标的拖累
    "stress_phys_drag": 0.10,
    "stress_mental_drag": 0.22,
    "fatigue_phys_drag": 0.08,
    "social_mental_recovery": 0.06,
    # 慢性病
    "chronic_prevalence_scale": 1.0,
    "max_chronic": 3,
    # 新发慢性病的每日概率（再按年龄放大）：人会慢慢老，也会慢慢有病。
    "chronic_onset_daily_probability": 0.0006,
    # 急症
    "illness_daily_probability": 0.004,
    "illness_recovery_days": 5,
    "illness_severity_drop": 0.18,
    "illness_phys_drag": 0.55,
    # 医疗行为与花销
    "clinic_cost": 260.0,
    "clinic_interval_days": 2,
    # 身体低于这个值就算没有急症也要去看医生。
    "clinic_phys_threshold": 0.30,
    "medication_cost": 120.0,
    "medication_interval_days": 30,
    "checkup_cost": 480.0,
    "checkup_interval_days": 365,
    # 请假门槛：身体低于这个值就不去上班
    "sick_leave_phys_threshold": 0.38,
    # 事件的健康影响是否按人格 / 处境再缩放
    "event_weight_enabled": True,
    # 明细日志条数上限
    "log_limit": 40,
}

#: 慢性病目录。``prevalence`` 是"该年龄段里有多少人有"的先验，
#: ``phys_burden`` / ``mental_burden`` 是每天对健康目标的拖累，
#: ``medication`` 表示需要长期用药（每月一笔药费）。
CHRONIC_CATALOG: dict[str, dict[str, Any]] = {
    "hypertension": {
        "label": "高血压",
        "min_age": 35,
        "prevalence": 0.10,
        "phys_burden": 0.006,
        "mental_burden": 0.002,
        "medication": True,
    },
    "hyperlipidemia": {
        "label": "血脂异常",
        "min_age": 35,
        "prevalence": 0.09,
        "phys_burden": 0.004,
        "mental_burden": 0.002,
        "medication": True,
    },
    "diabetes": {
        "label": "糖尿病",
        "min_age": 40,
        "prevalence": 0.06,
        "phys_burden": 0.009,
        "mental_burden": 0.004,
        "medication": True,
    },
    "gastritis": {
        "label": "慢性胃炎",
        "min_age": 25,
        "prevalence": 0.10,
        "phys_burden": 0.004,
        "mental_burden": 0.002,
        "medication": True,
    },
    "arthritis": {
        "label": "关节炎",
        "min_age": 45,
        "prevalence": 0.10,
        "phys_burden": 0.007,
        "mental_burden": 0.002,
        "medication": True,
    },
    "asthma": {
        "label": "哮喘",
        "min_age": 8,
        "prevalence": 0.03,
        "phys_burden": 0.008,
        "mental_burden": 0.004,
        "medication": True,
    },
    "insomnia": {
        "label": "长期失眠",
        "min_age": 20,
        "prevalence": 0.07,
        "phys_burden": 0.004,
        "mental_burden": 0.006,
        "medication": True,
    },
    "depression": {
        "label": "抑郁倾向",
        "min_age": 15,
        "prevalence": 0.04,
        "phys_burden": 0.003,
        "mental_burden": 0.010,
        "medication": True,
    },
}

#: 人生事件 → 健康的即时影响。数值是"标准强度"下的位移，
#: 实际按事件严重度缩放（见 :func:`event_health_deltas`）。
#: 事件自带 ``state_effects`` 里已写了同名键的，以事件自己的为准，这里不重复扣。
EVENT_HEALTH_DELTAS: dict[str, dict[str, float]] = {
    "illness": {"phys_health": -0.22, "mental_health": -0.07},
    "chronic_condition": {"phys_health": -0.16, "mental_health": -0.10},
    "injury": {"phys_health": -0.18, "mental_health": -0.09},
    "bereavement": {"phys_health": -0.04, "mental_health": -0.18},
    "relationship_break": {"phys_health": -0.01, "mental_health": -0.12},
    "framed": {"phys_health": -0.02, "mental_health": -0.13},
    "family_emergency": {"phys_health": -0.02, "mental_health": -0.05},
    "unemployment": {"phys_health": -0.03, "mental_health": -0.11},
    "childbirth": {"phys_health": -0.09, "mental_health": -0.03},
    "relocation": {"phys_health": -0.01, "mental_health": -0.04},
    "marriage": {"phys_health": 0.02, "mental_health": 0.08},
    "promotion": {"phys_health": 0.01, "mental_health": 0.06},
    "retirement": {"phys_health": 0.01, "mental_health": 0.05},
    "further_study": {"phys_health": -0.01, "mental_health": 0.02},
    "entrepreneurship": {"phys_health": -0.02, "mental_health": 0.01},
}

#: 没有任何表项、但带 ``health`` 标签的事件的兜底影响。
GENERIC_HEALTH_DELTA = {"phys_health": -0.06, "mental_health": -0.04}


def clip01(value: Any, default: float = 0.0) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return float(default)


def health_config(config: Any = None) -> dict[str, Any]:
    """``CONFIG["health"]`` 合并在默认配置之上。"""
    cfg = {k: (dict(v) if isinstance(v, dict) else v) for k, v in DEFAULT_CONFIG.items()}
    raw = (config or {}).get("health") if isinstance(config, dict) else None
    if isinstance(raw, dict):
        for key, value in raw.items():
            cfg[key] = value
    return cfg


def age_of(agent: Any) -> int:
    try:
        age = int(float(agent.get("age", 0) or 0))
    except (TypeError, ValueError):
        return 0
    return max(0, age)


def health_ext(agent: Any) -> dict[str, Any]:
    """这个居民的健康明细（权威副本）。"""
    if not isinstance(agent, dict):
        return {}
    ext = agent.setdefault("ext", {})
    if not isinstance(ext, dict):
        ext = {}
        agent["ext"] = ext
    store = ext.setdefault(EXT_ID, {})
    return store if isinstance(store, dict) else {}


def state_of(agent: Any) -> dict[str, Any]:
    if not isinstance(agent, dict):
        return {}
    state = agent.setdefault("state", {})
    return state if isinstance(state, dict) else {}


def sync_detail(agent: Any) -> None:
    """把 ``agent["state"]`` 里的健康数值读回明细。

    方向是**明细追状态**，不是反过来：``agent["state"]`` 是权威副本——事件
    插件会直接往 ``state["phys_health"]`` 上写自定义的 ``state_effects``，
    明细若反过来覆盖 state，那道位移就被吃掉了。

    放在 ``state`` 里也是因为那一条通道已经被提示词、状态 CSV、并行世界分析
    和行为层读着；放一份在那儿比让每个读者各写一遍解析要稳。
    """
    store = health_ext(agent)
    state = state_of(agent)
    if not store:
        return
    if PHYS_KEY in state:
        store["phys"] = clip01(state.get(PHYS_KEY, 0.85))
    if MENTAL_KEY in state:
        store["mental"] = clip01(state.get(MENTAL_KEY, 0.75))
    if CHRONIC_KEY in state:
        store["chronic_burden"] = clip01(state.get(CHRONIC_KEY, 0.0))


def _current(agent: Any, dim: str, default: float = 0.5) -> float:
    """当前值：``state`` 优先（它可能被别的子系统直接写过），明细兜底。"""
    state = state_of(agent)
    if dim in state:
        return clip01(state.get(dim, default), default)
    store = health_ext(agent)
    key = {PHYS_KEY: "phys", MENTAL_KEY: "mental", CHRONIC_KEY: "chronic_burden"}.get(dim, dim)
    return clip01(store.get(key, default), default)


def _write(agent: Any, dim: str, value: float) -> None:
    """写回：``state`` 与明细同时更新。"""
    store = health_ext(agent)
    state = state_of(agent)
    key = {PHYS_KEY: "phys", MENTAL_KEY: "mental", CHRONIC_KEY: "chronic_burden"}.get(dim, dim)
    store[key] = clip01(value)
    state[dim] = clip01(value)


# ---------------------------------------------------------------------------
# 1. 基线
# ---------------------------------------------------------------------------


def phys_baseline(age: int, config: dict[str, Any] | None = None) -> float:
    """这个年龄的人，天生的身体起点。"""
    cfg = config or DEFAULT_CONFIG
    base = float(cfg.get("phys_baseline", 0.92))
    start = int(cfg.get("age_decline_start", 30))
    per_year = float(cfg.get("age_decline_per_year", 0.006))
    floor = float(cfg.get("phys_floor", 0.30))
    years = max(0, int(age) - start)
    return clip01(max(floor, base - per_year * years))


def mental_baseline(age: int, config: dict[str, Any] | None = None) -> float:
    """这个年龄的人，天生的心理起点。"""
    cfg = config or DEFAULT_CONFIG
    base = float(cfg.get("mental_baseline", 0.85))
    start = int(cfg.get("age_decline_start", 30))
    per_year = float(cfg.get("age_decline_per_year", 0.006)) * 0.5
    floor = float(cfg.get("mental_floor", 0.35))
    years = max(0, int(age) - start)
    return clip01(max(floor, base - per_year * years))


def _personality_shift(agent: Any) -> tuple[float, float]:
    """性格对健康起点的偏移：神经质高的心理起点略低，宜人性高的恢复略好。

    只用已经在场的字段，不为健康去新增人格数据；字段缺失时偏移为 0。
    """
    if not isinstance(agent, dict):
        return 0.0, 0.0
    traits = agent.get("traits")
    if not isinstance(traits, dict):
        traits = agent.get("big5") if isinstance(agent.get("big5"), dict) else {}
    neuro = 0.0
    if isinstance(traits, dict):
        try:
            neuro = float(traits.get("neuroticism", 0.0) or 0.0)
        except (TypeError, ValueError):
            neuro = 0.0
    # 神经质是 z 分（-2..2），每 +1 个 z 分，心理起点低 0.04
    mental_shift = -0.04 * max(-2.0, min(2.0, neuro))
    return 0.0, mental_shift


def initial_health(
    agent: Any,
    rng: random.Random | None = None,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """给一个居民定下健康起点：基线 + 慢性病 + 少量个体差异。

    同一个 ``rng`` 状态下结果可复现（居民编号参与采样，所以顺序无关）。
    """
    cfg = config or DEFAULT_CONFIG
    rand = rng or random.Random()
    age = age_of(agent)
    _, mental_shift = _personality_shift(agent)

    phys = phys_baseline(age, cfg) + rand.uniform(-0.05, 0.05)
    mental = mental_baseline(age, cfg) + mental_shift + rand.uniform(-0.05, 0.05)

    chronic = sample_chronic(agent, rand, cfg)

    store = health_ext(agent)
    store.clear()
    store.update(
        {
            "phys": clip01(phys),
            "mental": clip01(mental),
            "baseline_phys": clip01(phys),
            "baseline_mental": clip01(mental),
            "chronic": chronic,
            "chronic_burden": 0.0,
            "sick": None,
            "last_visit_day": None,
            "last_medication_day": None,
            "last_checkup_day": None,
            "absent_days": 0,
            "log": [],
        }
    )
    _write(agent, PHYS_KEY, clip01(phys))
    _write(agent, MENTAL_KEY, clip01(mental))
    _write(agent, CHRONIC_KEY, 0.0)
    return store


def sample_chronic(
    agent: Any,
    rng: random.Random | None = None,
    config: dict[str, Any] | None = None,
) -> list[str]:
    """按年龄先验抽慢性病。儿童与老人患病率更高。"""
    cfg = config or DEFAULT_CONFIG
    rand = rng or random.Random()
    age = age_of(agent)
    scale = float(cfg.get("chronic_prevalence_scale", 1.0))
    max_chronic = int(cfg.get("max_chronic", 3))
    picked: list[str] = []
    for key, spec in CHRONIC_CATALOG.items():
        if age < int(spec.get("min_age", 0)):
            continue
        # 年龄曲线：中年后患病率上升
        age_factor = 1.0
        if age >= 60:
            age_factor = 1.8
        elif age >= 40:
            age_factor = 1.3
        elif age <= 12:
            age_factor = 0.5
        prob = float(spec.get("prevalence", 0.0)) * scale * age_factor
        if rand.random() < prob:
            picked.append(key)
        if len(picked) >= max_chronic:
            break
    return picked


def chronic_specs(store: dict[str, Any]) -> list[dict[str, Any]]:
    """当前慢性病清单（带完整规格）。"""
    out = []
    for key in store.get("chronic") or []:
        spec = CHRONIC_CATALOG.get(str(key))
        if spec:
            out.append(spec)
    return out


def chronic_burden(store: dict[str, Any]) -> float:
    """慢性病对健康的合计拖累（0..1 的目标位移）。"""
    phys = sum(float(s.get("phys_burden", 0.0)) for s in chronic_specs(store))
    mental = sum(float(s.get("mental_burden", 0.0)) for s in chronic_specs(store))
    return clip01(phys + mental)


# ---------------------------------------------------------------------------
# 2. 时间：每天向一个会移动的目标松弛
# ---------------------------------------------------------------------------


def daily_update(
    agent: Any,
    day: Any,
    config: dict[str, Any] | None = None,
    rng: random.Random | None = None,
    span_days: int = 1,
) -> dict[str, Any]:
    """推进健康状态一天（``span_days`` > 1 时按整天跨度推进）。

    返回这一段里发生的事：健康位移、慢性病、急症起止。
    """
    cfg = config or DEFAULT_CONFIG
    rand = rng or random.Random()
    store = health_ext(agent)
    if not store:
        initial_health(agent, rand, cfg)
    state = state_of(agent)
    span = max(1, int(span_days or 1))

    age = age_of(agent)
    stress = clip01(state.get("stress", 0.5), 0.5)
    fatigue = clip01(state.get("fatigue_debt", 0.2), 0.2)
    social_need = clip01(state.get("social_need", 0.4), 0.4)
    emotion = clip01(state.get("emotion", 0.5), 0.5)

    specs = chronic_specs(store)
    phys_burden = sum(float(s.get("phys_burden", 0.0)) for s in specs)
    mental_burden = sum(float(s.get("mental_burden", 0.0)) for s in specs)

    # --- 目标：身体 ---------------------------------------------------
    phys_target = phys_baseline(age, cfg) - phys_burden
    phys_target -= float(cfg.get("stress_phys_drag", 0.10)) * max(0.0, stress - 0.55) / 0.45
    phys_target -= float(cfg.get("fatigue_phys_drag", 0.08)) * max(0.0, fatigue - 0.5) / 0.5
    phys_target = clip01(phys_target)

    # --- 目标：心理 ---------------------------------------------------
    mental_target = mental_baseline(age, cfg) - mental_burden
    mental_target -= float(cfg.get("stress_mental_drag", 0.22)) * max(0.0, stress - 0.45) / 0.55
    mental_target += float(cfg.get("social_mental_recovery", 0.06)) * max(0.0, 0.45 - social_need) / 0.45
    mental_target += 0.04 * (emotion - 0.5)
    mental_target = clip01(mental_target)

    # --- 急症：压住身体目标 -------------------------------------------
    sick = store.get("sick") if isinstance(store.get("sick"), dict) else None
    severity = float(sick.get("severity", 0.0)) if sick else 0.0
    if sick:
        phys_target = min(phys_target, clip01(1.0 - float(cfg.get("illness_phys_drag", 0.55)) * severity))

    # --- 松弛：向目标回归（跨度越大，回归越彻底） -----------------------
    # A clinic the resident actually used and liked heals them faster; one
    # they never used leaves the ordinary rate alone.
    service_factor = float(store.get("service_factor") or 1.0) or 1.0
    phys_rate = float(cfg.get("phys_recovery_rate", 0.025)) * service_factor
    mental_rate = float(cfg.get("mental_recovery_rate", 0.012)) * service_factor
    phys_before = _current(agent, PHYS_KEY, phys_target)
    mental_before = _current(agent, MENTAL_KEY, mental_target)
    phys_after = phys_before + (phys_target - phys_before) * (1.0 - (1.0 - phys_rate) ** span)
    mental_after = mental_before + (mental_target - mental_before) * (1.0 - (1.0 - mental_rate) ** span)

    # --- 急症起止 -------------------------------------------------------
    events: list[dict[str, Any]] = []
    started = None
    if not sick:
        prob = float(cfg.get("illness_daily_probability", 0.004))
        age_factor = 1.8 if age >= 60 else (0.7 if age <= 12 else 1.0)
        span_prob = 1.0 - (1.0 - min(0.9, prob * age_factor)) ** span
        if rand.random() < span_prob:
            severity = round(rand.uniform(0.25, 0.75), 3)
            started = {
                "label": rand.choice(["感冒", "肠胃炎", "腰肌劳损", "扁桃体发炎", "偏头痛"]),
                "severity": severity,
                "started_day": day,
                "recovery_days": max(1, int(cfg.get("illness_recovery_days", 5))),
            }
            store["sick"] = started
            phys_after = min(phys_after, clip01(1.0 - float(cfg.get("illness_phys_drag", 0.55)) * severity))
            events.append({"kind": "illness_start", "label": started["label"], "severity": severity})
    elif sick:
        # 病程：自己好一部分，看病能好更多
        drop = float(cfg.get("illness_severity_drop", 0.18)) * span
        new_severity = max(0.0, severity - drop)
        store["sick"] = {**sick, "severity": round(new_severity, 3)}
        if new_severity <= 0.01:
            store["sick"] = None
            events.append({"kind": "illness_end", "label": str(sick.get("label", ""))})
        else:
            phys_after = min(
                phys_after, clip01(1.0 - float(cfg.get("illness_phys_drag", 0.55)) * new_severity)
            )

    # --- 新发慢性病：人会慢慢老，也会慢慢有病 ---------------------------
    onset_prob = float(cfg.get("chronic_onset_daily_probability", 0.0006))
    if age >= 60:
        onset_prob *= 3.0
    elif age >= 40:
        onset_prob *= 1.8
    elif age < 18:
        onset_prob *= 0.3
    chronic = store.setdefault("chronic", [])
    if len(chronic) < int(cfg.get("max_chronic", 3)):
        span_prob = 1.0 - (1.0 - min(0.5, onset_prob)) ** span
        if rand.random() < span_prob:
            candidates = [
                key
                for key, spec in CHRONIC_CATALOG.items()
                if age >= int(spec.get("min_age", 0)) and key not in chronic
            ]
            if candidates:
                new_key = rand.choice(candidates)
                chronic.append(new_key)
                events.append(
                    {
                        "kind": "chronic_onset",
                        "label": str(CHRONIC_CATALOG[new_key]["label"]),
                    }
                )

    _write(agent, PHYS_KEY, phys_after)
    _write(agent, MENTAL_KEY, mental_after)
    _write(agent, CHRONIC_KEY, chronic_burden(store))

    changes = {
        "phys_delta": round(_current(agent, PHYS_KEY) - phys_before, 4),
        "mental_delta": round(_current(agent, MENTAL_KEY) - mental_before, 4),
        "phys": _current(agent, PHYS_KEY),
        "mental": _current(agent, MENTAL_KEY),
        "events": events,
    }
    _log_change(store, day, changes, cfg)
    return changes


def _log_change(store: dict[str, Any], day: Any, changes: dict[str, Any], cfg: dict[str, Any]) -> None:
    """健康变化留痕（最近 N 条）。"""
    log = store.setdefault("log", [])
    log.append(
        {
            "day": day,
            "phys": changes.get("phys"),
            "mental": changes.get("mental"),
            "events": [e.get("kind") for e in changes.get("events") or []],
        }
    )
    limit = int(cfg.get("log_limit", 40))
    if limit > 0 and len(log) > limit:
        del log[:-limit]


# ---------------------------------------------------------------------------
# 3. 事件：即时的健康位移
# ---------------------------------------------------------------------------


def event_health_deltas(
    event: Any,
    config: dict[str, Any] | None = None,
) -> dict[str, float]:
    """一件人生事件对健康的即时位移。

    事件自己 ``state_effects`` 里已经写了 ``phys_health`` / ``mental_health``
    的，以事件自己的为准，这里不重复扣（否则同一个事件会被打两次）。
    """
    if not isinstance(event, dict):
        return {}
    key = str(event.get("template_key", "") or "")
    own = event.get("state_effects")
    own = own if isinstance(own, dict) else {}

    table = EVENT_HEALTH_DELTAS.get(key)
    if table is None:
        tags = event.get("impact_tags")
        tags = [str(t) for t in tags] if isinstance(tags, (list, tuple)) else []
        if "health" in tags:
            table = GENERIC_HEALTH_DELTA
        else:
            return {}

    try:
        severity = float(event.get("severity", 0.6) or 0.6)
    except (TypeError, ValueError):
        severity = 0.6
    factor = max(0.5, min(1.5, severity / 0.7))

    out: dict[str, float] = {}
    for dim, delta in table.items():
        if dim in own:
            continue  # 事件自己带了这个维度，跳过
        out[dim] = round(float(delta) * factor, 4)
    return out


def apply_deltas(agent: Any, deltas: dict[str, float]) -> dict[str, float]:
    """把健康位移落到状态上（0..1 截断）。返回真正生效的位移。"""
    if not isinstance(agent, dict) or not deltas:
        return {}
    store = health_ext(agent)
    if not store:
        initial_health(agent)
        store = health_ext(agent)
    applied: dict[str, float] = {}
    for dim, raw in deltas.items():
        if dim not in (PHYS_KEY, MENTAL_KEY):
            continue
        try:
            delta = float(raw)
        except (TypeError, ValueError):
            continue
        current = _current(agent, dim, 0.85 if dim == PHYS_KEY else 0.75)
        _write(agent, dim, current + delta)
        applied[dim] = round(_current(agent, dim) - current, 4)
    return applied


def add_chronic(agent: Any, key: str, day: Any = None) -> bool:
    """确诊一个慢性病。返回是否真的加上了。"""
    spec = CHRONIC_CATALOG.get(str(key))
    if not spec:
        return False
    store = health_ext(agent)
    chronic = store.setdefault("chronic", [])
    if key in chronic:
        return False
    chronic.append(key)
    _write(agent, CHRONIC_KEY, chronic_burden(store))
    return True


# ---------------------------------------------------------------------------
# 4. 读数
# ---------------------------------------------------------------------------


def phys_band(value: float) -> str:
    if value >= 0.80:
        return "健康"
    if value >= 0.60:
        return "尚可"
    if value >= 0.40:
        return "欠佳"
    return "较差"


def mental_band(value: float) -> str:
    if value >= 0.75:
        return "平稳"
    if value >= 0.55:
        return "尚可"
    if value >= 0.35:
        return "起伏"
    return "低落"


def status(agent: Any) -> dict[str, Any]:
    """健康读数（供面板、日志与提示词使用）。"""
    store = health_ext(agent)
    phys = _current(agent, PHYS_KEY, 0.85)
    mental = _current(agent, MENTAL_KEY, 0.75)
    sick = store.get("sick") if isinstance(store.get("sick"), dict) else None
    labels = [str(CHRONIC_CATALOG[k]["label"]) for k in (store.get("chronic") or []) if k in CHRONIC_CATALOG]
    return {
        "phys": phys,
        "mental": mental,
        "phys_band": phys_band(phys),
        "mental_band": mental_band(mental),
        "chronic": labels,
        "chronic_burden": _current(agent, CHRONIC_KEY, 0.0),
        "sick": bool(sick),
        "sick_label": str(sick.get("label", "")) if sick else "",
        "sick_severity": float(sick.get("severity", 0.0)) if sick else 0.0,
    }


def format_context(agent: Any) -> str:
    """一句给居民看的中文健康描述。"""
    info = status(agent)
    parts = [
        f"身体{info['phys_band']}（phys_health={info['phys']:.2f}）",
        f"精神{info['mental_band']}（mental_health={info['mental']:.2f}）",
    ]
    if info["chronic"]:
        parts.append("长期有" + "、".join(info["chronic"]))
    if info["sick"]:
        parts.append(f"正在{info['sick_label']}，得好好休息")
    return "健康状况：" + "，".join(parts)


# ---------------------------------------------------------------------------
# 5. 健康反过来改什么：看病、买药、体检、请假
# ---------------------------------------------------------------------------


def care_plan(
    agent: Any,
    day: Any,
    config: dict[str, Any] | None = None,
    rng: random.Random | None = None,
    span_days: int = 1,
) -> list[dict[str, Any]]:
    """今天这个人该做什么医疗动作，各要花多少钱。

    动作种类：

    * ``clinic`` —— 看病：急症未处理或身体低于阈值时去。
    * ``medicine`` —— 买药：慢性病需要长期用药时按月买。
    * ``checkup`` —— 体检：按间隔做一次。
    * ``sick_leave`` —— 请假：身体撑不住时不去上班（不花钱）。

    ``span_days`` > 1（长时段快进的一个月 / 一年）时，按月买药与体检按跨度
    折算成多次；看病与请假是"当天的事"，跨度再大也只算一次。
    """
    cfg = config or DEFAULT_CONFIG
    rand = rng or random.Random()
    store = health_ext(agent)
    if not store:
        initial_health(agent, rand, cfg)
        store = health_ext(agent)
    try:
        day_int = int(day)
    except (TypeError, ValueError):
        day_int = 0
    actions: list[dict[str, Any]] = []
    info = status(agent)

    # 看病
    last_visit = store.get("last_visit_day")
    interval = int(cfg.get("clinic_interval_days", 2))
    visit_ready = last_visit is None or day_int - int(last_visit) >= interval
    frail = info["phys"] < float(cfg.get("clinic_phys_threshold", 0.30))
    if visit_ready and (info["sick"] or frail):
        severity = max(0.3, info["sick_severity"])
        cost = round(float(cfg.get("clinic_cost", 260.0)) * (0.6 + severity), 2)
        actions.append(
            {
                "kind": "clinic",
                "label": "去医院看病",
                "cost": cost,
                "severity": round(severity, 3),
            }
        )
        store["last_visit_day"] = day_int
        # 看完病：病好得快一些，身体稍微回来一点
        sick = store.get("sick")
        if isinstance(sick, dict):
            new_sev = max(0.0, float(sick.get("severity", 0.0)) - 0.30)
            if new_sev <= 0.01:
                store["sick"] = None
            else:
                store["sick"] = {**sick, "severity": round(new_sev, 3)}
        apply_deltas(agent, {PHYS_KEY: 0.03})

    # 买药：按月。开局第一个月还没到，不在这一天扣钱。
    needs_med = [s for s in chronic_specs(store) if s.get("medication")]
    last_med = store.get("last_medication_day")
    med_interval = max(1, int(cfg.get("medication_interval_days", 30)))
    if needs_med:
        elapsed = day_int - int(last_med) if last_med is not None else day_int
        times = int(elapsed // med_interval)
        if times >= 1:
            cost = round(float(cfg.get("medication_cost", 120.0)) * len(needs_med) * times, 2)
            actions.append(
                {
                    "kind": "medicine",
                    "label": "买药（" + "、".join(str(s.get("label", "")) for s in needs_med) + "）",
                    "cost": cost,
                    "times": times,
                }
            )
            store["last_medication_day"] = day_int

    # 体检：一年一次。第一年还没到，不安排。
    last_checkup = store.get("last_checkup_day")
    check_interval = max(1, int(cfg.get("checkup_interval_days", 365)))
    if last_checkup is None:
        check_due = day_int >= check_interval
    else:
        check_due = day_int - int(last_checkup) >= check_interval
    if check_due:
        times = 1
        if last_checkup is not None:
            times = max(1, int((day_int - int(last_checkup)) // check_interval))
        actions.append(
            {
                "kind": "checkup",
                "label": "体检",
                "cost": round(float(cfg.get("checkup_cost", 480.0)) * times, 2),
                "times": times,
            }
        )
        store["last_checkup_day"] = day_int

    # 请假
    threshold = float(cfg.get("sick_leave_phys_threshold", 0.38))
    infant = agent.get("born_in_run") and age_of(agent) < 3
    if not infant and (info["phys"] < threshold or (info["sick"] and info["sick_severity"] > 0.6)):
        actions.append(
            {
                "kind": "sick_leave",
                "label": "身体撑不住，请假休息",
                "cost": 0.0,
            }
        )
        store["absent_days"] = int(store.get("absent_days", 0)) + 1

    return actions


__all__ = [
    "CHRONIC_CATALOG",
    "CHRONIC_KEY",
    "DEFAULT_CONFIG",
    "EVENT_HEALTH_DELTAS",
    "EXT_ID",
    "MENTAL_KEY",
    "PHYS_KEY",
    "add_chronic",
    "age_of",
    "apply_deltas",
    "care_plan",
    "chronic_burden",
    "chronic_specs",
    "clip01",
    "daily_update",
    "event_health_deltas",
    "format_context",
    "health_config",
    "health_ext",
    "initial_health",
    "mental_band",
    "mental_baseline",
    "phys_band",
    "phys_baseline",
    "sample_chronic",
    "state_of",
    "status",
    "sync_detail",
]
