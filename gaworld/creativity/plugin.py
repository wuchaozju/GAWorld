"""Opt-in cabinet visits inside ordinary resident action selection."""

from __future__ import annotations

import json
from pathlib import Path

from gaworld.creativity.cabinet import ORIGINAL, evaluate, event_tape
from gaworld.creativity.workshop import heldout, incumbent, novelty, submit, try_version
from gaworld.kernel import Plugin
from gaworld.personality.traits import traits_of
from gaworld.skills.registry import SkillRegistry, get_default_registry
from gaworld.skills.schemas import Skill
from gaworld.work.project_methods import repertoire
from gaworld.world.away import is_away

STEPS = (
    "琢磨工具柜里难找的工具",
    "试用自己的工具柜方案",
    "按试用记录改进工具柜方案",
    "试用第二版工具柜方案",
    "换两种借还情境复核工具柜做法",
    "在工具柜张贴经过复核的做法",
)
VISITS = ("工具柜", "社区志愿", "社区活动", "社区维修", "小区志愿")


def _state(agent):
    return agent.get("ext", {}).get("creativity", {})


def _action(author):
    return f"在工具柜照着居民{author}张贴的做法试一次"


class CabinetCreativityPlugin(Plugin):
    id = "creativity"

    def setup(self, ctx):
        if not (ctx.config.get(self.id) or {}).get("enabled"):
            return
        seed = ctx.config.get("random_seed")
        self.seed = 42 if seed is None else int(seed)
        registry = get_default_registry()
        memory = ctx.config.get("memory_dir") or registry.memory_dir
        self.skills = (
            registry
            if Path(memory).resolve() == Path(registry.memory_dir).resolve()
            else SkillRegistry(memory_dir=memory)
        )
        ordinary = evaluate(ORIGINAL, event_tape("ordinary", self.seed))
        self.slow_searches = [r for r in ordinary["searches"] if len(r["visits"]) > 2]
        ctx.bus.on("perception.sections", self.perception)
        ctx.bus.on("action.candidates", self.candidates)
        ctx.bus.on("action.score_components", self.score)
        ctx.bus.on("action.outcome", self.advance)

    def perception(self, ctx):
        agent = ctx["agent"]
        if is_away(agent) or not any(s in ctx["scheduled_activity"] for s in VISITS):
            return None
        state = _state(agent)
        if state.get("message"):
            return f"社区工具柜上次的情况：{state['message']}"
        if self.slow_searches:
            search = self.slow_searches[-1]
            return f"社区工具柜的借还记录里有 {len(self.slow_searches)} 次要逐户找。这次找{search['tool']}花了 {search['seconds']} 秒。"
        return "你在社区工具柜边，可以看看别人怎样借还工具。"

    def offers(self, ctx):
        agent = ctx["agent"]
        state = _state(agent)
        if is_away(agent) or not any(s in ctx["activity"] for s in VISITS):
            return {}
        phase = state.get("phase", 0)
        if phase >= len(STEPS) or (phase == 5 and not state.get("skill")):
            return {}
        location = (agent.get("locations") or {}).get("current")
        offers = {STEPS[phase]: None}
        if phase == 0 and location:
            for peer in ctx["sim"].agents:
                posted = _state(peer).get("posted")
                if posted and posted["location"] == location and peer["id"] != agent["id"]:
                    offers[_action(peer["id"])] = posted
        return offers

    def candidates(self, ctx):
        return list(self.offers(ctx))

    def score(self, components, ctx):
        state = ctx["agent"].get("state") or {}
        openness = traits_of(ctx["agent"], "rules")["o"]
        for action in self.offers(ctx):
            components.setdefault(action, {})["cabinet_interest"] = 0.12 * openness - 0.3 * float(
                state.get("time_pressure", 0.25)
            )
        return components

    def advance(self, outcome, ctx):
        agent, action, sim = ctx["agent"], ctx["action"], ctx["sim"]
        tick = [ctx["day"], ctx["time_str"]]
        state = _state(agent)
        if state.get("last_tick") and tick <= state["last_tick"]:
            if tick == state["last_tick"] and action == state["action"]:
                return f"{outcome}｜{state['message']}"
            return None
        offers = self.offers(ctx)
        if action not in offers:
            return None
        phase = state.get("phase", 0)
        minutes = 0 if state.get("pending_action") != action else state.get("minutes", 0)
        minutes += int(ctx["step_minutes"])
        change = {}
        if minutes < 15:
            change.update(minutes=minutes, pending_action=action)
            message = f"已投入 {minutes}/15 分钟，下次到柜边可继续。"
        else:
            change.update(minutes=0, pending_action=None, phase=phase + 1)
            trials = state.get("trials", [])
            if posted := offers[action]:
                changes, message = self._copy_post(posted)
            elif phase in (0, 2):
                changes, message = self._propose(agent, sim, state, offers)
            elif phase in (1, 3):
                trial = try_version(state["proposal"], trials, self.seed)
                changes = {"trials": [*trials, trial], "proposal": None}
                feedback = trial["feedback"]
                decision = {"keep": "采纳", "unchanged": "沿用原规程", "discard": "放弃这版"}[
                    trial["verdict"]
                ]
                message = f"寻找用了 {feedback['search_seconds']} 秒，交接多花 {feedback['handling_seconds']} 秒，决定{decision}。"
            elif phase == 4:
                changes, message = self._verify(agent, ctx["day"], trials)
            else:
                location = ctx.get("location") or (agent.get("locations") or {}).get("current")
                if not location:
                    return None
                version = next(t["version"] for t in reversed(trials) if t["verdict"] == "keep")
                changes = {
                    "posted": {
                        "location": location,
                        "policy": incumbent(trials),
                        "author": agent["id"],
                        "version": version,
                    }
                }
                message = "把经自己试用的规程贴在柜边，后来的人可以照着试。"
            change.update(changes)
        change.update(last_tick=tick, action=action, message=message)
        sim.agent_ext(agent, self.id).update(change)
        sim.recorder.record(
            "creativity.cabinet",
            {
                "agent_id": agent["id"],
                "day": tick[0],
                "time": tick[1],
                "location": ctx.get("location"),
                **change,
            },
        )
        return f"{outcome}｜{message}"

    def _copy_post(self, posted):
        proposal = {
            "policy": posted["policy"],
            "learned_from": posted["author"],
            "method_plan": {
                "basis": "observation",
                "draft": "照柜边规程逐项试用",
                "author_version": posted["version"],
            },
        }
        trial = try_version(proposal, [], self.seed)
        change = {
            "trials": [trial],
            "phase": 2,
            "observed": posted,
            "novelty": novelty(posted["policy"], [], [posted["policy"]]),
        }
        message = (
            f"试用了居民{posted['author']}的规程，公开试用共用 {trial['feedback']['total_seconds']} 秒。"
        )
        return change, message

    def _propose(self, agent, sim, state, offers):
        trials = state.get("trials", [])

        def model(prompt):
            return sim.llm(prompt, task="resident_creativity", agent_id=agent["id"])

        methods = state.get("methods")
        if methods is None:
            evidence = [
                str(agent.get(key) or "") for key in ("job", "daily_life", "behavior_tendencies", "memory")
            ]
            evidence.extend(s.body for s in self.skills.list_for_agent(agent))
            if state.get("observed"):
                evidence.append(
                    "我照着工具柜张贴的规程试用过：" + json.dumps(state["observed"], ensure_ascii=False)
                )
            methods = repertoire("\n".join(evidence), model)
        proposal = submit("creativity", methods, trials, model)
        observed = [p["policy"] for p in offers.values() if p]
        if state.get("observed"):
            observed.append(state["observed"]["policy"])
        change = {
            "methods": methods,
            "proposal": proposal,
            "novelty": novelty(proposal["policy"], trials, observed),
        }
        if "invalid_submission" in proposal:
            return change, "草稿还无法执行，这轮沿用原规程。原因：" + proposal["invalid_submission"]
        plan = proposal["method_plan"]
        message = f"{plan['problem']}。我准备试试：{plan['ideas'][plan['pick'] - 1]['idea']}。"
        return change, message

    def _verify(self, agent, day, trials):
        policy = incumbent(trials)
        hidden = heldout(policy, self.seed + 1000)
        reference = heldout(ORIGINAL, self.seed + 1000)
        passed = all(v["total_seconds"] < reference[k]["total_seconds"] for k, v in hidden.items())
        change = {"verification": hidden}
        if passed:
            skill = Skill(
                skill_id="community-cabinet-procedure",
                name="社区工具柜借还规程",
                description="在借出、转借和集中归还时登记工具",
                triggers=["工具柜", "工具借还"],
                origin=self.id,
                created_day=day,
                body="适用情境：社区工具柜有纸板和名牌。操作规程：" + json.dumps(policy, ensure_ascii=False),
            )
            self.skills.save_private(agent["id"], skill)
            change["skill"] = skill.skill_id
        message = "换情境复核通过，记为私人技能。" if passed else "换情境后未能稳定省时，保留这次试用经历。"
        return change, message
