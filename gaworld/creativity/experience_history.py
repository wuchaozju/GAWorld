"""Isolated monthly exposure histories for the creativity study. No effect is assigned to creativity."""

from __future__ import annotations

import random
from copy import deepcopy
from datetime import date
from pathlib import Path
from typing import Any

from gaworld.kernel import Plugin, SimContext, build_kernel
from gaworld.sim.longrun import plan_horizon, span_days
from gaworld.sim.period import DayBoundary, emit_day_end, emit_day_start, settle_digest

Row = dict[str, Any]
ARMS = ("control", "exclusion", "lonely", "scarcity", "culture")
WAVES = (12, 18)
START = date(2025, 1, 1)
# Repertoires alternate by resident. Popularity is local to the synthetic setting.
PROGRAMS = (
    ("街巷环境录音", "独立影像放映", "无伴奏民谣", "方言故事会"),
    ("自然声音采集", "短片放映", "器乐合奏", "地方戏曲"),
)
RULES = {
    "ordinary_acceptance": 0.85,
    "exclusion_acceptance": 0.15,
    "ordinary_understanding": 0.80,
    "lonely_understanding": 0.15,
    "ordinary_resources": 100,
    "scarce_resources": 60,
    "ordinary_reach": 65,
    "minority_reach": 5,
}


def update(agent: Row, arm: str, month: int, seed: int, boundary: DayBoundary) -> None:
    """Sample opportunities with common random numbers, then carry the resulting state forward."""
    i = agent["id"]
    rng = random.Random(f"{seed}/{i}/{month}")
    base = agent["initial"]
    history = agent["history"]
    last = history[-1] if history else {}
    active = arm if month <= WAVES[0] else "control"
    # Four opportunities a month. A poor run of responses can deter one or two future applications.
    avoidance = last.get("avoidance", 0.0)
    applications = 4 - int(avoidance > 0.35) - int(avoidance > 0.65)
    cutoff = RULES["exclusion_acceptance" if active == "exclusion" else "ordinary_acceptance"]
    draws = [rng.random() for _ in range(4)]
    rejected = sum(u >= cutoff for u in draws[:applications])
    avoidance = 0.7 * avoidance + 0.3 * rejected / applications

    # Private conversations take place irrespective of the public activity roster.
    understanding = RULES["lonely_understanding" if active == "lonely" else "ordinary_understanding"]
    understood = sum(rng.random() < understanding for _ in range(4))
    disconnect = 0.7 * last.get("disconnect", 0.2) + 0.3 * (1 - understood / 4)

    # Points are a household allowance after fixed bills, independent of occupation and salary.
    budget = RULES["scarce_resources" if active == "scarcity" else "ordinary_resources"]
    need = rng.randint(78, 94)
    reserve = last.get("reserve", round(60 * base["econ_security"]))
    shortfall = max(0, need - budget - reserve)
    reserve = min(60, max(0, budget + reserve - need))
    # Same hours and art forms, different local audiences and channels. No task examples.
    niche = active == "culture"
    repertoire = PROGRAMS[agent["program"]]
    topic = repertoire[(month - 1) % len(repertoire)]
    reach = RULES["minority_reach" if niche else "ordinary_reach"]
    channel = "小众同好自办的专场，作品靠成员相互传阅" if niche else "本地主流公共专场，作品通过社区频道播出"

    state = agent["state"]
    stress_gap = 0.24 * (avoidance - 0.15) + 0.22 * (disconnect - 0.2) + 0.65 * shortfall / need
    target = {
        "stress": base["stress"] + stress_gap,
        "emotion": base["emotion"] - 0.7 * stress_gap,
        "econ_security": base["econ_security"] - 0.7 * shortfall / need - 0.12 * (1 - reserve / 60),
        "city_identity": base["city_identity"] - 0.27 * (avoidance - 0.15),
    }
    peer = agent["peers"][(month - 1) % len(agent["peers"])]
    # Give only the designated peer the month's public group contact. Keep network size fixed.
    digest = {
        "state_changes": {k: 0.30 * (v - state[k]) for k, v in target.items()},
        "relationships": [{"neighbor": peer, "closeness_delta": 0.018 - 0.08 * rejected / applications}],
    }
    settle_digest(
        agent,
        digest,
        boundary=boundary,
        unit="month",
        config={"long_run": {"max_state_delta": 0.15}},
        realism_cfg={},
        jitter=False,
        decay=False,
        stateful=False,
    )
    # Keep experimental memories in the private history only. The production memory store is not touched.
    memory = (
        f"第{month}月，我报名街区活动{applications}次，有{rejected}次组织者在仍有名额时拒绝我。"
        f"另有4次私下交谈，我感到被理解的有{understood}次。"
        f"生活用品额度{budget}点，需求{need}点，动用结余后缺{shortfall}点。"
        f"我参加了两小时{topic}，是{channel}，当地每百人约{reach}人平时接触这类作品。"
    )
    history.append(
        {
            "month": month,
            "day": boundary.day,
            "applications": applications,
            "rejected": rejected,
            "avoidance": round(avoidance, 6),
            "understood": understood,
            "disconnect": round(disconnect, 6),
            "budget": budget,
            "need": need,
            "shortfall": shortfall,
            "reserve": reserve,
            "topic": topic,
            "reach": reach,
            "niche_hours": 2 if niche else 0,
            "peer": peer,
            "mean_closeness": round(
                sum(agent["relationships"][str(k)]["closeness"] for k in agent["peers"])
                / len(agent["peers"]),
                6,
            ),
            **{k: round(state[k], 6) for k in target},
            "memory": memory,
        }
    )


class ExperienceHistory(Plugin):
    """Experiment-only driver. Installed only into the isolated kernel below."""

    id = "creativity_history"

    def setup(self, ctx: SimContext) -> None:
        ctx.bus.on("on_day_end", self.advance, critical=True)

    def advance(self, event: Row) -> None:
        ctx = event["sim"]
        for agent in ctx.agents:
            update(agent, ctx.config["arm"], event["month"], ctx.config["random_seed"], event["boundary_obj"])


def simulate(pop: Row, seed: int, out: Path) -> list[Row]:
    periods = plan_horizon(1, span_days("month", WAVES[-1], start_date=START), "month", start_date=START)
    results: list[Row] = []
    for arm in ARMS:
        cfg = {
            "random_seed": seed,
            "arm": arm,
            "records": {"output_dir": str(out / "records")},
            "plugins": [{"class": "gaworld.creativity.experience_history:ExperienceHistory"}],
        }
        ctx = build_kernel(cfg, load_entry_points=False)
        if ctx.registry.setup_all(ctx) != [ExperienceHistory.id]:
            raise RuntimeError("经历插件装配失败")
        agents = []
        for p in pop["people"]:
            if p["age"] < 18:
                continue
            peers = sorted(int(j) for j, v in p["relationships"].items() if v["tie_origin"] == "elective")
            if len(peers) < 3:
                raise ValueError("试验需要至少三位自主交友联系人")
            random.Random(seed + p["id"]).shuffle(peers)
            agents.append(
                {
                    "id": p["id"],
                    "initial": p["state"].copy(),
                    "state": p["state"].copy(),
                    "peers": peers[:3],
                    "relationships": deepcopy(p["relationships"]),
                    "history": [],
                    "program": p["id"] % 2,
                }
            )
        ctx.set_agents(agents)
        for period in periods:
            boundary = DayBoundary.coarse_period(period)
            ctx.clock.start_day(boundary.start_day)
            emit_day_start(ctx.bus, boundary)
            ctx.clock.start_day(boundary.end_day)
            emit_day_end(ctx.bus, boundary, month=period.index, boundary_obj=boundary)
        results.extend({"agent_id": a["id"], "arm": arm, "months": a["history"]} for a in agents)
        ctx.registry.teardown_all(ctx)
        ctx.recorder.close()
    return results


def describe(profile: str, months: list[Row]) -> str:
    """Summarize only the elapsed path, retaining an early, late and current memory."""

    def block(start: int, end: int) -> str:
        data = months[start:end]
        parts = {
            k: sum(v[k] for v in data)
            for k in ("rejected", "applications", "understood", "shortfall", "niche_hours")
        }
        return (
            f"第{start + 1}到{end}月共报名{parts['applications']}次，被拒{parts['rejected']}次。"
            f"私下谈心{4 * len(data)}次，其中感到被理解{parts['understood']}次。"
            f"生活用品累计缺口{parts['shortfall']}点。文化活动{2 * len(data)}小时，其中小众专场{parts['niche_hours']}小时。"
        )

    now = months[-1]
    history = [block(0, 12)]
    if len(months) > 12:
        history.append(block(12, len(months)))
    return "\n".join(
        [
            "起初的个人资料",
            profile,
            "后来发生的事情",
            *history,
            *(months[k - 1]["memory"] for k in (3, 9, len(months))),
            f"现在是第{len(months)}个月末，压力{now['stress']:.2f}，心情愉快程度{now['emotion']:.2f}，"
            f"经济安全感{now['econ_security']:.2f}，本地归属感{now['city_identity']:.2f}，"
            f"想得到理解却感到孤单的程度{now['disconnect']:.2f}，下次不想报名的倾向{now['avoidance']:.2f}，"
            f"与三位常来往朋友的平均亲近度{now['mean_closeness']:.2f}。以上数值均为0到1。"
            "本次答题的时间与材料已备好，不占生活额度。",
        ]
    )
