"""健康子系统的默认配置。

健康（默认开）把两件此前只有"情绪"能表达的事分开记账：**身体**与**精神**。
两维都是 0..1 的标量，住在 ``agent["state"]`` 里（``phys_health`` /
``mental_health`` / ``chronic_burden``），所以提示词、状态 CSV、并行世界分析
都能直接读到。

这里只放旋钮，模型在 :mod:`gaworld.health.model`。每个旋钮的中文说明在
``gaworld/settings/config_docs.py``，面板上能看到。
"""

from __future__ import annotations

from typing import Any


def health_settings() -> dict[str, Any]:
    return {
        "health": {
            # 总开关。关掉之后健康完全不参与仿真（等价于引入之前）。
            "enabled": True,
            # 记录目录：每天一行健康快照，供面板与研究读取。
            "output_dir": "",
            # ---- 天生起点与衰老 ----
            # 年轻人的身体起点。
            "phys_baseline": 0.92,
            # 年轻人的心理起点。
            "mental_baseline": 0.85,
            # 从这个年龄开始，逐年衰减。
            "age_decline_start": 30,
            # 每年衰减多少（身体；心理取其一半）。
            "age_decline_per_year": 0.006,
            # 衰减到底的硬下限。
            "phys_floor": 0.30,
            "mental_floor": 0.35,
            # ---- 每日恢复速度 ----
            # 健康向"目标"回归的速度：越大恢复越快。
            "phys_recovery_rate": 0.025,
            # 心理恢复比身体慢——情绪上的事不会一觉醒来就过去。
            "mental_recovery_rate": 0.012,
            # ---- 压力 / 疲劳 / 社交对目标的拖累 ----
            "stress_phys_drag": 0.10,
            "stress_mental_drag": 0.22,
            "fatigue_phys_drag": 0.08,
            "social_mental_recovery": 0.06,
            # ---- 慢性病 ----
            # 患病率整体缩放：1.0 是目录里的先验。
            "chronic_prevalence_scale": 1.0,
            # 一个人最多带几种慢性病。
            "max_chronic": 3,
            # 新发慢性病的每日概率（按年龄放大）：人会慢慢老，也会慢慢有病。
            "chronic_onset_daily_probability": 0.0006,
            # ---- 偶发急症 ----
            # 每天每个人突然生小病的概率（再按年龄调整）。
            "illness_daily_probability": 0.004,
            # 不看医生的话，病自己好要几天。
            "illness_recovery_days": 5,
            # 每天病势下降多少。
            "illness_severity_drop": 0.18,
            # 病势对身体的压制强度。
            "illness_phys_drag": 0.55,
            # ---- 医疗行为与花销 ----
            # 一次门诊的基础花费（按病情轻重上浮）。
            "clinic_cost": 260.0,
            # 看完一次病，几天之内不再重复挂号。
            "clinic_interval_days": 2,
            # 身体低于这个值就算没有急症也要去看医生。
            "clinic_phys_threshold": 0.30,
            # 一种慢性病每个月的药费。
            "medication_cost": 120.0,
            # 买药的间隔（天）。
            "medication_interval_days": 30,
            # 一次体检的花费。
            "checkup_cost": 480.0,
            # 体检间隔（天）：一年一次。
            "checkup_interval_days": 365,
            # 身体低于这个值就不去上班。
            "sick_leave_phys_threshold": 0.38,
        }
    }
