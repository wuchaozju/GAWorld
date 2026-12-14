import json
import os
import re
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from gaworld.settings import CONFIG

DEFAULT_LIFE_EVENT_CONFIG = {
    "enabled": True,
    "event_dir": "output/life_events",
    "events_file": "events.json",
}

LIFE_EVENT_TEMPLATES = [
    {
        "key": "illness",
        "scale": "day",
        "title": "突然生病",
        "description": "身体突然不适，出现发热、乏力或疼痛，需要重新安排当天计划。",
        "severity": 0.70,
        "impact_tags": ["health", "stress", "routine"],
        "state_effects": {
            "emotion": -0.08,
            "stress": 0.14,
            "fatigue_debt": 0.12,
            "self_control": -0.06,
        },
    },
    {
        "key": "lottery",
        "scale": "month",
        "title": "意外中奖",
        "description": "意外中了一笔奖金，短期内对金钱、风险和未来计划产生强烈影响。",
        "severity": 0.80,
        "impact_tags": ["money", "emotion", "risk"],
        "state_effects": {
            "emotion": 0.16,
            "stress": -0.08,
            "econ_security": 0.18,
            "risk_preference": 0.08,
        },
    },
    {
        "key": "framed",
        "scale": "month",
        "title": "被人陷害",
        "description": "被卷入一场误会或恶意指控，需要解释、求助或处理声誉风险。",
        "severity": 0.86,
        "impact_tags": ["conflict", "trust", "stress"],
        "state_effects": {
            "emotion": -0.14,
            "stress": 0.18,
            "voice_propensity": 0.10,
            "self_control": -0.08,
        },
    },
    {
        "key": "promotion",
        "scale": "month",
        "title": "升职机会",
        "description": "获得一个重要的升职、项目负责或职业跃迁机会，需要投入更多精力。",
        "severity": 0.64,
        "impact_tags": ["career", "time_pressure", "emotion"],
        "state_effects": {
            "emotion": 0.08,
            "stress": 0.07,
            "econ_security": 0.08,
            "time_pressure": 0.12,
        },
    },
    {
        "key": "family_emergency",
        "scale": "day",
        "title": "家中急事",
        "description": "家人突然需要帮助，当前安排被迫让位给家庭责任。",
        "severity": 0.75,
        "impact_tags": ["family", "obligation", "routine"],
        "state_effects": {
            "emotion": -0.05,
            "stress": 0.16,
            "time_pressure": 0.12,
            "social_need": 0.08,
        },
    },
    {
        "key": "job_change",
        "scale": "year",
        "title": "换工作",
        "description": "离开原岗位换到一份新工作，收入水平、通勤和日常节奏都要重新适应。",
        "severity": 0.66,
        "impact_tags": ["career", "employment", "routine", "income"],
        "state_effects": {
            "emotion": 0.04,
            "stress": 0.12,
            "econ_security": -0.05,
            "time_pressure": 0.10,
        },
    },
    {
        "key": "unemployment",
        "scale": "year",
        "title": "失业",
        "description": "失去工作，收入中断，接下来的时间主要用于找工作和压缩开支。",
        "severity": 0.88,
        "impact_tags": ["career", "employment", "routine", "money"],
        "state_effects": {
            "emotion": -0.18,
            "stress": 0.22,
            "econ_security": -0.26,
            "self_control": -0.06,
        },
    },
    {
        "key": "relocation",
        "scale": "year",
        "title": "搬家",
        "description": "换到城市里另一个片区居住，通勤、熟悉的街区和日常动线都要重建。",
        "severity": 0.6,
        "impact_tags": ["housing", "routine", "mobility", "community"],
        "state_effects": {
            "city_identity": -0.10,
            "mobility_intent": -0.12,
            "stress": 0.08,
            "emotion": 0.03,
        },
    },
    {
        "key": "further_study",
        "scale": "year",
        "title": "进修深造",
        "description": "投入一段长期学习——读学位、考证或系统性转技能，挤占其他时间。",
        "severity": 0.55,
        "impact_tags": ["career", "growth", "time_pressure"],
        "state_effects": {
            "time_pressure": 0.12,
            "stress": 0.08,
            "econ_security": -0.05,
            "emotion": 0.04,
        },
    },
    {
        "key": "entrepreneurship",
        "scale": "year",
        "title": "开始创业",
        "description": "离开雇佣岗位自己做事，收入从稳定变成不确定，投入和风险同时抬高。",
        "severity": 0.8,
        # `employment` routes this through apply_employment_event, so the job
        # text and income band really change rather than only the mood.
        "impact_tags": ["career", "employment", "money", "risk"],
        "state_effects": {
            "econ_security": -0.18,
            "stress": 0.15,
            "emotion": 0.05,
            "risk_preference": 0.08,
        },
    },
    {
        "key": "chronic_condition",
        "scale": "year",
        "title": "长期健康问题",
        "description": "查出或逐渐形成一个需要长期管理的健康问题，作息、开销和精力都要重新安排。",
        "severity": 0.72,
        "impact_tags": ["health", "routine", "money"],
        "state_effects": {
            "stress": 0.14,
            "emotion": -0.10,
            "econ_security": -0.08,
            "fatigue_debt": 0.10,
        },
    },
    {
        "key": "marriage",
        "scale": "year",
        "title": "结婚",
        "description": "与伴侣登记结婚，家庭结构、开支和日常安排都要重新组织。",
        "severity": 0.72,
        "impact_tags": ["family", "relationship", "money"],
        "state_effects": {
            "emotion": 0.14,
            "stress": 0.08,
            "social_need": -0.12,
            "econ_security": -0.06,
        },
    },
    {
        "key": "childbirth",
        "scale": "year",
        "title": "迎来新生儿",
        "description": "家里添了孩子，睡眠、开销和全部日常节奏围着新成员重排。",
        "severity": 0.85,
        "impact_tags": ["family", "obligation", "routine", "money"],
        "state_effects": {
            "emotion": 0.12,
            "stress": 0.16,
            "fatigue_debt": 0.14,
            "econ_security": -0.10,
        },
    },
    {
        "key": "bereavement",
        "scale": "year",
        "title": "亲人离世",
        "description": "一位重要的家人去世，情绪、家庭责任和日常安排一起被打断。",
        "severity": 0.92,
        "impact_tags": ["family", "emotion", "obligation"],
        "state_effects": {
            "emotion": -0.24,
            "stress": 0.18,
            "social_need": 0.10,
            "self_control": -0.08,
        },
    },
    {
        "key": "retirement",
        "scale": "year",
        "title": "退休",
        "description": "正式退出职场，收入结构、时间安排和社交圈同时换了一套。",
        "severity": 0.7,
        # Routed to `apply_employment_event` by *key* (EMPLOYMENT_EVENT_KEYS),
        # deliberately not by the `employment` tag: that tag means "this is a
        # job change", and retirement is not one — it has no new employer, no
        # recovery and no way back. Keeping it untagged preserves the
        # invariant `tests/test_life_event_candidates.py` pins down.
        "impact_tags": ["career", "routine", "money"],
        "state_effects": {
            "time_pressure": -0.18,
            "stress": -0.08,
            "econ_security": -0.08,
            "social_need": 0.10,
        },
    },
    {
        "key": "relationship_break",
        "scale": "month",
        "title": "关系破裂",
        "description": "与重要朋友、伴侣或同事发生严重冲突，信任感和日常节奏受到冲击。",
        "severity": 0.78,
        "impact_tags": ["relationship", "conflict", "emotion"],
        "state_effects": {
            "emotion": -0.16,
            "stress": 0.14,
            "social_need": 0.10,
            "self_control": -0.06,
        },
    },
]

_TEMPLATES_BY_KEY = {item["key"]: item for item in LIFE_EVENT_TEMPLATES}


#: 客观影响池：每个模板在现实里会波及哪些领域。
#:
#: 这些是**客观**后果——「生病」客观上要花钱、要占掉半天、家人要照料——与
#: 谁摊上它无关。个人差异由 :mod:`gaworld.events.appraisal` 的主体预估叠加上去，
#: 实际影响 = 客观池 × 主体预估。参数含义见 :mod:`gaworld.events.impact`。
TEMPLATE_IMPACTS: dict[str, list[dict[str, Any]]] = {
    "illness": [
        {
            "domain": "economy",
            "kind": "expense",
            "params": {"category": "healthcare", "amount": 800.0},
            "note": "看病要花钱",
        },
        {
            "domain": "economy",
            "kind": "income_change",
            "params": {"fraction": -0.3, "days": 2},
            "note": "看病期间误工",
        },
        {
            "domain": "schedule",
            "kind": "activity_replace",
            "params": {
                "targets": ["工作", "上班", "开会", "通勤"],
                "replacement": "就医",
                "window_minutes": 360,
            },
            "note": "当天的工作让位给看病",
        },
        {
            "domain": "family",
            "kind": "care_load",
            "params": {"delta": 0.15, "duty": "照顾生病的家人"},
            "note": "家里人要照顾他",
        },
    ],
    "lottery": [
        {
            "domain": "economy",
            "kind": "bonus",
            "params": {"category": "lottery", "amount": 20000.0},
            "note": "奖金到账",
        },
        {
            "domain": "schedule",
            "kind": "activity_add",
            "params": {"activity": "处理这笔奖金", "minutes": 60},
            "note": "突然多出来的钱要安排",
        },
        {
            "domain": "family",
            "kind": "care_load",
            "params": {"delta": 0.05, "duty": "商量这笔钱怎么用"},
            "note": "家里要一起商量这笔钱",
        },
    ],
    "framed": [
        {
            "domain": "economy",
            "kind": "expense",
            "params": {"category": "legal", "amount": 500.0},
            "note": "解释与善后要花钱花时间",
        },
        {
            "domain": "schedule",
            "kind": "activity_replace",
            "params": {
                "targets": ["工作", "上班", "开会", "社交"],
                "replacement": "处理麻烦",
                "window_minutes": 300,
            },
            "note": "上班时间被占去处理这件事",
        },
        {
            "domain": "environment",
            "kind": "condition",
            "params": {"key": "reputation", "label": "被卷进误会，周围的人开始侧目"},
            "note": "周围人的态度变了",
        },
    ],
    "promotion": [
        {
            "domain": "schedule",
            "kind": "activity_replace",
            "params": {
                "targets": ["休息", "时间", "娱乐", "社交"],
                "replacement": "准备升职",
                "window_minutes": 300,
            },
            "note": "要额外投入精力准备",
        },
        {
            "domain": "schedule",
            "kind": "activity_add",
            "params": {"activity": "准备竞聘材料", "minutes": 90},
            "note": "多了一件要做的事",
        },
        {
            "domain": "family",
            "kind": "care_load",
            "params": {"delta": 0.05, "duty": "配合他这几天的节奏"},
            "note": "家里要配合他的加班",
        },
    ],
    "family_emergency": [
        {
            "domain": "family",
            "kind": "care_load",
            "params": {"delta": 0.2, "duty": "处理家里的急事"},
            "note": "家庭责任突然压过来",
        },
        {
            "domain": "schedule",
            "kind": "activity_replace",
            "params": {
                "targets": ["工作", "上班", "娱乐", "购物", "社交"],
                "replacement": "处理家事",
                "window_minutes": 360,
            },
            "note": "原定的安排让位给家事",
        },
        {
            "domain": "economy",
            "kind": "expense",
            "params": {"category": "family", "amount": 300.0},
            "note": "临时要垫一笔开销",
        },
    ],
    "job_change": [
        {
            "domain": "schedule",
            "kind": "activity_replace",
            "params": {
                "targets": ["通勤", "上班", "工作"],
                "replacement": "适应新岗位",
                "window_minutes": 300,
            },
            "note": "通勤与作息要重新适应",
        },
        {
            "domain": "environment",
            "kind": "condition",
            "params": {"key": "new_job", "label": "换了新工作，日常节奏整个换了一套"},
            "note": "工作环境变了",
        },
    ],
    "unemployment": [
        {
            "domain": "schedule",
            "kind": "activity_replace",
            "params": {
                "targets": ["工作", "上班", "开会"],
                "replacement": "找工作",
                "window_minutes": 480,
            },
            "note": "接下来一段时间主要在找工作",
        },
        {
            "domain": "schedule",
            "kind": "activity_add",
            "params": {"activity": "投简历", "minutes": 60},
            "note": "多了一件每天都要做的事",
        },
        {
            "domain": "economy",
            "kind": "expense",
            "params": {"category": "job_search", "amount": 150.0},
            "note": "找工作本身也要花钱",
        },
        {
            "domain": "family",
            "kind": "care_load",
            "params": {"delta": 0.1, "duty": "一起撑过没收入的日子"},
            "note": "家里要一起扛",
        },
    ],
    "relocation": [
        {
            "domain": "economy",
            "kind": "expense",
            "params": {"category": "housing", "amount": 3000.0},
            "note": "搬家是一笔开销",
        },
        {
            "domain": "schedule",
            "kind": "activity_replace",
            "params": {
                "targets": ["通勤", "买菜", "购物", "办事", "散步"],
                "replacement": "收拾搬家",
                "window_minutes": 420,
            },
            "note": "原来的动线全部作废",
        },
        {
            "domain": "environment",
            "kind": "condition",
            "params": {"key": "new_district", "label": "搬到了新片区，熟悉的街区要重新认识"},
            "note": "生活环境变了",
        },
    ],
    "further_study": [
        {
            "domain": "schedule",
            "kind": "activity_replace",
            "params": {
                "targets": ["工作", "上班", "娱乐", "社交"],
                "replacement": "上课学习",
                "window_minutes": 480,
            },
            "note": "一大块时间被学习占住",
        },
        {
            "domain": "economy",
            "kind": "expense",
            "params": {"category": "education", "amount": 5000.0},
            "note": "学费与资料开销",
        },
        {
            "domain": "economy",
            "kind": "income_change",
            "params": {"fraction": -0.3, "days": 90},
            "note": "求学期间收入下降",
        },
    ],
    "entrepreneurship": [
        {
            "domain": "schedule",
            "kind": "activity_replace",
            "params": {
                "targets": ["上班", "工作", "开会"],
                "replacement": "筹备自己的事",
                "window_minutes": 480,
            },
            "note": "整天都是自己的事",
        },
        {
            "domain": "economy",
            "kind": "expense",
            "params": {"category": "business", "amount": 8000.0},
            "note": "起步要垫钱",
        },
        {
            "domain": "family",
            "kind": "care_load",
            "params": {"delta": 0.08, "duty": "接受他这段时间的不确定"},
            "note": "家里的收入也随他的投入起伏",
        },
    ],
    "chronic_condition": [
        {
            "domain": "economy",
            "kind": "expense",
            "params": {"category": "healthcare", "amount": 3000.0},
            "note": "长期医疗开销",
        },
        {
            "domain": "economy",
            "kind": "income_change",
            "params": {"fraction": -0.15, "days": 180},
            "note": "长期影响收入",
        },
        {
            "domain": "schedule",
            "kind": "activity_replace",
            "params": {
                "targets": ["工作", "上班", "开会"],
                "replacement": "复诊",
                "window_minutes": 180,
            },
            "note": "定期要去医院",
        },
        {
            "domain": "family",
            "kind": "care_load",
            "params": {"delta": 0.15, "duty": "陪他复诊、盯着吃药"},
            "note": "家人要陪着他管这件事",
        },
    ],
    "marriage": [
        {
            "domain": "economy",
            "kind": "expense",
            "params": {"category": "wedding", "amount": 8000.0},
            "note": "成家的开销",
        },
        {
            "domain": "family",
            "kind": "care_load",
            "params": {"delta": 0.12, "duty": "一起把家安顿好"},
            "note": "两个人的事要一起办",
        },
        {
            "domain": "schedule",
            "kind": "activity_replace",
            "params": {
                "targets": ["工作", "娱乐", "社交"],
                "replacement": "筹备婚礼",
                "window_minutes": 300,
            },
            "note": "接下来几个月要筹备",
        },
        {
            "domain": "environment",
            "kind": "condition",
            "params": {"key": "marriage", "label": "成了家，日常安排要多一个人商量"},
            "note": "生活结构变了",
        },
    ],
    "childbirth": [
        {
            "domain": "economy",
            "kind": "expense",
            "params": {"category": "childcare", "amount": 5000.0},
            "note": "养育开销",
        },
        {
            "domain": "economy",
            "kind": "income_change",
            "params": {"fraction": -0.2, "days": 180},
            "note": "照看孩子挤掉工作时间",
        },
        {
            "domain": "family",
            "kind": "care_load",
            "params": {"delta": 0.3, "duty": "夜里要起来照看孩子"},
            "note": "全家的作息都被打乱",
        },
        {
            "domain": "schedule",
            "kind": "activity_replace",
            "params": {
                "targets": ["工作", "上班", "社交", "娱乐"],
                "replacement": "照顾孩子",
                "window_minutes": 480,
            },
            "note": "原来的安排围着新成员重排",
        },
    ],
    "bereavement": [
        {
            "domain": "economy",
            "kind": "expense",
            "params": {"category": "funeral", "amount": 3000.0},
            "note": "丧事开销",
        },
        {
            "domain": "family",
            "kind": "care_load",
            "params": {"delta": 0.1, "duty": "一起处理家里的事"},
            "note": "家里的分工被打乱",
        },
        {
            "domain": "schedule",
            "kind": "activity_replace",
            "params": {
                "targets": ["工作", "上班", "娱乐", "社交"],
                "replacement": "处理丧事",
                "window_minutes": 420,
            },
            "note": "这段时间什么都不想干",
        },
        {
            "domain": "environment",
            "kind": "condition",
            "params": {"key": "bereavement", "label": "家里少了一个熟悉的人，屋里安静得不一样"},
            "note": "家里的氛围变了",
        },
    ],
    "retirement": [
        {
            "domain": "schedule",
            "kind": "activity_replace",
            "params": {
                "targets": ["工作", "上班", "开会"],
                "replacement": "过退休生活",
                "window_minutes": 480,
            },
            "note": "白天的时间整个空出来",
        },
        {
            "domain": "schedule",
            "kind": "activity_add",
            "params": {"activity": "安排退休后的生活", "minutes": 60},
            "note": "要重新安排一天到晚做什么",
        },
        {
            "domain": "family",
            "kind": "care_load",
            "params": {"delta": 0.05, "duty": "多出时间帮着照看家里人"},
            "note": "多出来的精力给了家里",
        },
    ],
    "relationship_break": [
        {
            "domain": "environment",
            "kind": "condition",
            "params": {"key": "relationship_break", "label": "和重要的人闹翻了，最近的来往断了"},
            "note": "关系圈出现空缺",
        },
        {
            "domain": "schedule",
            "kind": "activity_replace",
            "params": {
                "targets": ["社交", "聚会", "娱乐"],
                "replacement": "自己待着",
                "window_minutes": 240,
            },
            "note": "不想见人的时段",
        },
    ],
}

#: 一件事在居民身上留多久（天）。没有它，每条影响都只有一天那么长，
#: 一次失业的影响会在第二天消失——那不是事件，是噪音。
TEMPLATE_DURATION: dict[str, int] = {
    "illness": 3,
    "lottery": 30,
    "framed": 14,
    "promotion": 30,
    "family_emergency": 3,
    "job_change": 30,
    "unemployment": 90,
    "relocation": 30,
    "further_study": 365,
    "entrepreneurship": 180,
    "chronic_condition": 365,
    "marriage": 60,
    "childbirth": 180,
    "bereavement": 30,
    "retirement": 365,
    "relationship_break": 14,
}

# 每个模板带上它的客观影响池。放在模板表之后，是为了让上面那张影响表
# 读起来像一张表，而不是被打散进十六个字典里。
LIFE_EVENT_TEMPLATES = [
    {
        **template,
        "impacts": [
            {
                **impact,
                "duration_days": impact.get("duration_days", TEMPLATE_DURATION.get(template["key"], 1)),
            }
            for impact in TEMPLATE_IMPACTS.get(template["key"], [])
        ],
    }
    for template in LIFE_EVENT_TEMPLATES
]

_TEMPLATES_BY_KEY = {item["key"]: item for item in LIFE_EVENT_TEMPLATES}

STATE_EFFECT_KEYS = {
    "emotion",
    "stress",
    "econ_security",
    "city_identity",
    "policy_sensitivity",
    "platform_dependence",
    "risk_preference",
    "voice_propensity",
    "mobility_intent",
    "energy",
    "hunger",
    "social_need",
    "fatigue_debt",
    "self_control",
    "time_pressure",
    "stance_score",
    "toxicity_score",
    "misinformation_risk",
    "cross_viewpoint_exposure",
    "intervention_reward",
    # 健康：身体与精神分开记账（gaworld/health/）。
    "phys_health",
    "mental_health",
}


#: Life stages, as (min_age, key, label, what this stage is usually about).
#: Ordered oldest-first so the first match wins.
LIFE_STAGES: tuple[tuple[int, str, str, str], ...] = (
    (75, "elderly", "高龄", "健康与照护是主线，生活半径收窄，与子女和老友的联系变得重要"),
    (60, "retirement", "退休年龄", "从岗位上退下来或准备退下来，重心转向健康、家庭与闲暇"),
    (50, "late_career", "中年后期", "事业定型，开始考虑养老与父母的照护，健康问题开始出现"),
    (35, "midlife", "中年", "工作与家庭双线负荷最重，上有老下有小，变动的代价变高"),
    (25, "early_career", "青年", "职业与关系逐步定型，成家、买房、攒钱这类长期决定集中在这一段"),
    (18, "young_adult", "青年初期", "刚进入社会或还在读书，流动性最高，什么都还没定下来"),
    (0, "minor", "未成年", "以学业和家庭为中心"),
)


def life_stage(agent):
    """Which stage of life this person is in, from their current age.

    Age now advances over long runs, but nothing consumed the change: a
    resident could go from 34 to 64 while every prompt still framed them as a
    mid-career adult. A stage is the cheapest honest way to let the rest of
    the simulation notice — it is derived, never stored, so it can never drift
    out of sync with ``age``.

    Returns ``(key, label, focus)``; an agent with no usable age gets the
    mid-life default rather than nothing, matching how the economy treats a
    missing age.
    """
    try:
        age = int(float(agent.get("age", 0) or 0)) if isinstance(agent, dict) else 0
    except (TypeError, ValueError):
        age = 0
    if age <= 0:
        return ("midlife", "中年", LIFE_STAGES[3][3])
    for floor, key, label, focus in LIFE_STAGES:
        if age >= floor:
            return (key, label, focus)
    return ("minor", "未成年", LIFE_STAGES[-1][3])


def life_move_eligible(template_key, agent):
    """Can this particular person plausibly do this, right now?

    Scale filtering says a year may contain a marriage; this says *this*
    resident may. Without it the menu offers childbirth to a 70-year-old and
    retirement to a 28-year-old, and a model asked for eventful years will
    take them.

    The rules themselves live in :mod:`gaworld.events.candidates`, next to the
    candidate pool the dashboard ranks with. There used to be a second copy
    here, reading the agent directly — two tables for one question, which is
    how an eligibility bug gets fixed on one path and left on the other. This
    is now a thin adapter over the shared gates.
    """
    from gaworld.events.candidates import candidate_applies, context_from_agent

    if not isinstance(agent, dict):
        return True
    return candidate_applies(str(template_key or ""), context_from_agent(agent))


def life_event_config(config=None):
    cfg = dict(DEFAULT_LIFE_EVENT_CONFIG)
    raw = (config or CONFIG).get("life_events", {})
    if isinstance(raw, dict):
        cfg.update(raw)
    return cfg


def life_event_dir(config=None):
    return str(life_event_config(config).get("event_dir") or "output/life_events")


def life_event_path(config=None):
    cfg = life_event_config(config)
    events_file = str(cfg.get("events_file") or "events.json")
    if os.path.isabs(events_file):
        return events_file
    return os.path.join(str(cfg.get("event_dir") or "output/life_events"), events_file)


def life_event_lock_path(config=None):
    return os.path.join(life_event_dir(config), "events.lock")


def _now_text():
    return time.strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def _event_lock(config=None):
    lock_path = life_event_lock_path(config)
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    with open(lock_path, "a+", encoding="utf-8") as lock_file:
        try:
            import fcntl

            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass
        try:
            yield
        finally:
            try:
                import fcntl

                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            except (ImportError, OSError):
                pass


def _read_events_unlocked(config=None):
    path = life_event_path(config)
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
    except (json.JSONDecodeError, OSError):
        return []
    if isinstance(payload, dict):
        payload = payload.get("events", [])
    if not isinstance(payload, list):
        return []
    return [item for item in payload if isinstance(item, dict)]


def _write_events_unlocked(events, config=None):
    path = life_event_path(config)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump({"events": events}, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


def _coerce_agent_ids(value):
    if value in (None, "", "all", "*"):
        return []
    if isinstance(value, str):
        value = re.split(r"[,，\s]+", value.strip())
    elif not isinstance(value, (list, tuple, set)):
        value = [value]
    out = []
    seen = set()
    for raw in value:
        if raw in (None, ""):
            continue
        try:
            agent_id = int(raw)
        except (TypeError, ValueError):
            continue
        if agent_id <= 0 or agent_id in seen:
            continue
        seen.add(agent_id)
        out.append(agent_id)
    return out


def _clean_time(value):
    text = str(value or "").strip()
    if re.match(r"^\d{1,2}:\d{2}$", text):
        hh, mm = text.split(":")
        hh_i = int(hh)
        mm_i = int(mm)
        if 0 <= hh_i <= 23 and 0 <= mm_i <= 59:
            return f"{hh_i:02d}:{mm_i:02d}"
    return ""


def _clean_day(value):
    if value in (None, ""):
        return None
    try:
        day = int(value)
    except (TypeError, ValueError):
        return None
    return day if day > 0 else None


def _clean_state_effects(value):
    if not isinstance(value, dict):
        return {}
    effects = {}
    for key, raw in value.items():
        key = str(key).strip()
        if key not in STATE_EFFECT_KEYS:
            continue
        try:
            effects[key] = max(-0.35, min(0.35, float(raw)))
        except (TypeError, ValueError):
            continue
    return effects


def _clean_tags(value):
    if isinstance(value, str):
        value = re.split(r"[,，\s]+", value)
    if not isinstance(value, (list, tuple, set)):
        return []
    out = []
    seen = set()
    for raw in value:
        tag = str(raw or "").strip()
        if not tag or tag in seen:
            continue
        seen.add(tag)
        out.append(tag[:32])
    return out


def _clean_impacts(value):
    """Raw impact specs into plain dicts (the queue is persisted as JSON)."""
    from gaworld.events.impact import normalize_impacts

    return [impact.to_dict() for impact in normalize_impacts(value)]


def normalize_life_event(payload, current_frame=None):
    payload = payload if isinstance(payload, dict) else {}
    template_key = str(payload.get("template_key") or payload.get("template") or "").strip()
    template = _TEMPLATES_BY_KEY.get(template_key, {})
    title = str(payload.get("title") or template.get("title") or "人生事件").strip()
    description = str(payload.get("description") or template.get("description") or title).strip()
    if not description:
        raise ValueError("事件描述不能为空")
    severity = payload.get("severity", template.get("severity", 0.6))
    try:
        severity = max(0.0, min(1.0, float(severity)))
    except (TypeError, ValueError):
        severity = 0.6

    schedule_mode = str(payload.get("schedule_mode") or payload.get("mode") or "").strip().lower()
    if schedule_mode not in {"immediate", "scheduled"}:
        schedule_mode = "scheduled" if payload.get("day") or payload.get("time") else "immediate"
    day = _clean_day(payload.get("day"))
    event_time = _clean_time(payload.get("time"))
    if schedule_mode == "scheduled" and day is None and isinstance(current_frame, dict):
        day = _clean_day(current_frame.get("day"))
        event_time = event_time or _clean_time(current_frame.get("time"))
    if schedule_mode == "scheduled" and day is None:
        schedule_mode = "immediate"

    state_effects = dict(template.get("state_effects", {}))
    state_effects.update(_clean_state_effects(payload.get("state_effects")))
    return {
        "id": str(payload.get("id") or uuid.uuid4()),
        "status": "pending",
        "template_key": template_key or "custom",
        "title": title[:80],
        "description": description[:1200],
        "severity": severity,
        # "city" marks a shock every resident sees; the default stays "agent"
        # so every existing caller keeps filing personal events as personal.
        "scope": (
            str(payload.get("scope") or "").strip().lower()
            if str(payload.get("scope") or "").strip().lower() in ("agent", "city")
            else "agent"
        ),
        "agent_ids": _coerce_agent_ids(payload.get("agent_ids", payload.get("agent_id"))),
        "schedule_mode": schedule_mode,
        "day": day,
        "time": event_time,
        "impact_tags": _clean_tags(payload.get("impact_tags", template.get("impact_tags", []))),
        "state_effects": _clean_state_effects(state_effects),
        # The event's own objective impact pool, as plain dicts: the queue is
        # persisted as JSON, so Impact objects cannot ride along here.
        "impacts": _clean_impacts(payload.get("impacts")),
        # Destination job for a 换工作 event; empty means "let the economy pick".
        "new_job": str(payload.get("new_job") or "").strip()[:60],
        "created_at": str(payload.get("created_at") or _now_text()),
        "created_by": str(payload.get("created_by") or "dashboard")[:80],
        "triggered_at": "",
    }


def list_life_event_templates():
    return [dict(item) for item in LIFE_EVENT_TEMPLATES]


def list_life_events(config=None, include_consumed=True):
    with _event_lock(config):
        events = _read_events_unlocked(config)
    if include_consumed:
        return events
    return [item for item in events if item.get("status", "pending") == "pending"]


def add_life_event(payload, config=None, current_frame=None, *, generated=False):
    event = normalize_life_event(payload, current_frame=current_frame)
    lifecycle = ((config or CONFIG).get("resident_lifecycle") or {}).get("enabled")
    if generated and lifecycle:
        event["simulation_generated"] = True
    with _event_lock(config):
        events = _read_events_unlocked(config)
        if lifecycle and isinstance(payload, dict) and payload.get("id"):
            for existing in events:
                if existing.get("id") == event["id"] and existing.get("status", "pending") == "pending":
                    return existing
        events.append(event)
        _write_events_unlocked(events, config)
    return event


class LifeEventConflict(ValueError):
    """The requested event is ambiguous or is no longer pending."""


def cancel_life_event(event_id: str, config=None) -> dict[str, Any]:
    """Cancel one pending event under the same lock used to deliver it."""
    if not isinstance(event_id, str) or not event_id.strip():
        raise ValueError("请提供要取消的人生事件 id")
    with _event_lock(config):
        events = _read_events_unlocked(config)
        matches = [event for event in events if event.get("id") == event_id]
        if not matches:
            raise LookupError("当前世界中找不到该人生事件")
        if len(matches) != 1:
            raise LifeEventConflict("存在多条相同 id 的人生事件，无法确定要取消哪一条")
        event = matches[0]
        if (
            event.get("status", "pending") != "pending"
            or event.get("triggered_at")
            or event.get("triggered_day")
        ):
            raise LifeEventConflict("只能取消待触发的人生事件，请刷新事件列表")
        event["status"] = "cancelled"
        event["cancelled_at"] = _now_text()
        _write_events_unlocked(events, config)
        return event


def _time_to_minutes(value):
    cleaned = _clean_time(value)
    if not cleaned:
        return None
    hh, mm = cleaned.split(":")
    return int(hh) * 60 + int(mm)


def _event_is_due(event, day, time_str):
    if event.get("status", "pending") != "pending":
        return False
    if event.get("schedule_mode") == "immediate":
        return True
    event_day = _clean_day(event.get("day"))
    if event_day is None:
        return True
    if event_day < int(day):
        return True
    if event_day > int(day):
        return False
    event_minutes = _time_to_minutes(event.get("time"))
    current_minutes = _time_to_minutes(time_str)
    if event_minutes is None or current_minutes is None:
        return True
    return event_minutes <= current_minutes


@dataclass
class LifecycleEventDelivery:
    """Per-process cursor over external requests delivered after the restored roster."""

    run_id: str
    replay: list[dict]
    delivered_ids: set[str]


def prepare_lifecycle_queue(config, run_id, completed_day, *, restored):
    """Recover deliveries without rolling back the world's durable, externally editable queue."""
    delivery = LifecycleEventDelivery(run_id, [], set())
    if restored:
        for event in list_life_events(config):
            if event.get("consumed_run_id") != run_id or event.get("status") != "consumed":
                continue
            key = event["id"]
            if key not in delivery.delivered_ids and event["triggered_day"] > completed_day:
                delivery.replay.append(event)
            delivery.delivered_ids.add(key)
    return delivery


def _take_replays(delivery, day, time_str):
    ready = []
    remaining = []
    now = _time_to_minutes(time_str)
    for event in delivery.replay:
        original = _time_to_minutes(event["triggered_time"])
        due = event["triggered_day"] < day or (
            event["triggered_day"] == day and (now is None or original is None or original <= now)
        )
        (ready if due else remaining).append(event)
    delivery.replay = remaining
    return ready


def drain_due_life_events(day, time_str, config=None, delivery=None):
    due = []
    with _event_lock(config):
        events = _read_events_unlocked(config)
        accepted = set()
        changed = False
        for event in events:
            if not _event_is_due(event, day, time_str):
                continue
            changed = True
            # Household and social proposals are generated again by their producers.
            # External interventions may only exist in this queue.
            if delivery is not None and not event.get("simulation_generated"):
                key = event["id"]
                if key in delivery.delivered_ids or key in accepted:
                    event["status"] = "duplicate"
                    continue
                accepted.add(key)
                event["consumed_run_id"] = delivery.run_id
            event["status"] = "consumed"
            event["triggered_day"] = int(day)
            event["triggered_time"] = str(time_str)
            event["triggered_at"] = _now_text()
            due.append(dict(event))
        if changed:
            _write_events_unlocked(events, config)
        if delivery is not None:
            delivery.delivered_ids.update(accepted)
            if delivery.replay:
                due = _take_replays(delivery, int(day), time_str) + due
    return due


def life_events_for_agent(events, agent_id):
    agent_id = int(agent_id)
    selected = []
    for event in events or []:
        ids = _coerce_agent_ids(event.get("agent_ids"))
        if not ids or agent_id in ids:
            selected.append(event)
    return selected


def consumed_life_events_for_agent(events, agent_id):
    """Past events for a recap or biography, including older single-resident records."""
    fired = []
    for event in events or []:
        # Older personal histories have a single resident ID and no queue status.
        if "agent_ids" not in event and ("agent_id" in event or "resident_id" in event):
            if event.get("status", "consumed") == "consumed" and int(agent_id) in _coerce_agent_ids(
                event.get("agent_id") or event.get("resident_id")
            ):
                fired.append(event)
        elif event.get("status") == "consumed":
            fired.append(event)
    return life_events_for_agent(fired, agent_id)


DEFAULT_AFTERMATH_CONFIG = {
    "enabled": True,
    "min_severity": 0.55,
    "decay_per_day": 0.5,
    "min_residual": 0.15,
    "max_age_days": 6,
    "max_items": 4,
    "state_pressure_scale": 0.5,
}


def aftermath_config(config=None):
    cfg = dict(DEFAULT_AFTERMATH_CONFIG)
    raw = (config or CONFIG).get("life_events", {})
    if isinstance(raw, dict) and isinstance(raw.get("aftermath"), dict):
        cfg.update(raw["aftermath"])
    return cfg


def _clip01(value):
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 0.0


def push_event_aftermath(agent, event, day, config=None):
    """Record a decaying aftermath for a serious event on ``agent``.

    No-op for mild events (severity below ``min_severity``) or when the
    aftermath channel is disabled. Re-firing the same event id refreshes the
    existing entry rather than duplicating it.
    """
    if not isinstance(agent, dict) or not isinstance(event, dict):
        return None
    cfg = aftermath_config(config)
    if not cfg.get("enabled", True):
        return None
    try:
        severity = float(event.get("severity", 0.0) or 0.0)
    except (TypeError, ValueError):
        severity = 0.0
    if severity < float(cfg.get("min_severity", 0.55)):
        return None
    try:
        started_day = int(day)
    except (TypeError, ValueError):
        return None

    entries = agent.setdefault("event_aftermath", [])
    event_id = str(event.get("id") or "")
    state_effects = event.get("state_effects", {})
    if not isinstance(state_effects, dict):
        state_effects = {}
    entry = {
        "id": event_id,
        "template_key": str(event.get("template_key", "custom") or "custom"),
        "title": str(event.get("title", "突发事件") or "突发事件"),
        "tags": _clean_tags(event.get("impact_tags")),
        "severity": severity,
        "residual": severity,
        "state_effects": {k: float(v) for k, v in state_effects.items() if isinstance(v, (int, float))},
        "started_day": started_day,
        "last_day": started_day,
    }
    if event_id:
        for i, existing in enumerate(entries):
            if str(existing.get("id", "")) == event_id:
                entries[i] = entry
                return entry
    entries.append(entry)
    max_items = max(1, int(cfg.get("max_items", 4)))
    if len(entries) > max_items:
        entries.sort(key=lambda e: float(e.get("residual", 0.0)), reverse=True)
        del entries[max_items:]
    return entry


def decay_event_aftermath(agent, day, config=None):
    """Advance aftermath decay to ``day`` (idempotent per day) and prune.

    Each entry decays once per elapsed day by ``residual *= (1 - decay_per_day)``
    and is dropped when its residual falls below ``min_residual`` or it exceeds
    ``max_age_days``. Returns the surviving entries.
    """
    if not isinstance(agent, dict):
        return []
    entries = agent.get("event_aftermath")
    if not entries:
        return []
    cfg = aftermath_config(config)
    try:
        current_day = int(day)
    except (TypeError, ValueError):
        return entries
    decay = float(cfg.get("decay_per_day", 0.5))
    min_residual = float(cfg.get("min_residual", 0.15))
    max_age = int(cfg.get("max_age_days", 6))
    survivors = []
    for entry in entries:
        try:
            last_day = int(entry.get("last_day", entry.get("started_day", current_day)))
            started_day = int(entry.get("started_day", current_day))
        except (TypeError, ValueError):
            continue
        elapsed = current_day - last_day
        residual = float(entry.get("residual", 0.0))
        if elapsed > 0:
            residual *= (1.0 - decay) ** elapsed
            entry["residual"] = residual
            entry["last_day"] = current_day
        if residual < min_residual:
            continue
        if current_day - started_day > max_age:
            continue
        survivors.append(entry)
    agent["event_aftermath"] = survivors
    return survivors


def apply_aftermath_state_pressure(agent, config=None):
    """Apply a small lingering state nudge from active aftermath entries.

    Each entry re-applies its event's ``state_effects`` scaled by the entry's
    current residual and ``state_pressure_scale`` — so a serious illness keeps
    fatigue/stress somewhat elevated for a day or two, fading as it decays.
    """
    if not isinstance(agent, dict):
        return
    cfg = aftermath_config(config)
    scale = float(cfg.get("state_pressure_scale", 0.5))
    if scale <= 0:
        return
    entries = agent.get("event_aftermath") or []
    state = agent.get("state")
    if not isinstance(state, dict):
        return
    for entry in entries:
        residual = float(entry.get("residual", 0.0))
        effects = entry.get("state_effects", {})
        if not isinstance(effects, dict):
            continue
        for key, delta in effects.items():
            if key not in state:
                continue
            try:
                state[key] = _clip01(float(state[key]) + float(delta) * residual * scale)
            except (TypeError, ValueError):
                continue


def format_life_event(event):
    title = str(event.get("title") or "人生事件").strip()
    desc = str(event.get("description") or "").strip()
    severity = float(event.get("severity", 0.0) or 0.0)
    tags = ", ".join(_clean_tags(event.get("impact_tags")))
    tag_text = f" tags={tags}" if tags else ""
    return f"{title}({severity:.2f})：{desc}{tag_text}".strip()
