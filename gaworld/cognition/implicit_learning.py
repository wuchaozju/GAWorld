"""Learn speech preferences from observed audience feedback and generalize over shared scene cues."""

from __future__ import annotations

import random
from typing import NamedTuple

from gaworld.kernel import Plugin

# Exact labels keep planning a meeting or talking about one over lunch out of the cue.
MEETINGS = frozenset({"例会", "部门例会", "工作例会", "团队例会", "项目例会", "周例会", "晨会", "组会"})
SPEAK, WAIT, PRIVATE = "主动发言", "先听别人说", "稍后私下交流"
OPTIONS = (SPEAK, WAIT, PRIVATE)
RESPONSES = {"interrupted": "打断了发言。", "heard": "听完发言并作了回应。"}
LEARNING_RATE = 0.25
MAX_OFFSET = 0.55


class SpeechScene(NamedTuple):
    cues: tuple[str, str, str]
    listener: str


MEETING = SpeechScene(("workplace", "public_floor", "moderated"), "主持人")
REVIEW = SpeechScene(("workplace", "public_floor", "free_turns"), "同事")
COMMUNITY = SpeechScene(("neighborhood", "public_floor", "free_turns"), "在场的居民")
LUNCH = SpeechScene(("leisure", "small_table", "casual_turns"), "同桌的人")
SOCIAL_SCENES = {
    **dict.fromkeys(MEETINGS, MEETING),
    **dict.fromkeys(("项目复盘会", "团队复盘会"), REVIEW),
    **dict.fromkeys(("社区自由讨论", "邻里自由讨论"), COMMUNITY),
    **dict.fromkeys(("午餐闲聊", "午间闲聊"), LUNCH),
}


def learning_config(config):
    version = config.get("version", 1)
    if type(version) is not int or version not in (1, 2):
        raise ValueError("implicit_learning.version must be 1 or 2")
    return version, interruption_probability(config)


def cue_values(state):
    # Old checkpoints hold only the meeting association. All three meeting
    # cues were exposed equally, so the migration reproduces its exact score.
    if "cue_values" in state:
        return state["cue_values"]
    return dict.fromkeys(MEETING.cues, state.get("association", 0.0))


def prediction(weights, scene):
    return sum(weights.get(cue, 0.0) for cue in scene.cues) / len(scene.cues)


def interruption_probability(config):
    value = config.get("interruption_probability", 0.5)
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not 0 <= value <= 1:
        raise ValueError("implicit_learning.interruption_probability must be a number between 0 and 1")
    return value


class ImplicitLearningPlugin(Plugin):
    id = "implicit_learning"

    def setup(self, ctx):
        config = ctx.config.get(self.id) or {}
        if not config.get("enabled"):
            return
        self.version, self.probability = learning_config(config)
        self.seed = ctx.config.get("random_seed", 42)
        self.apply_bias = config.get("apply_bias", True)
        ctx.bus.on("action.candidates", self.candidates)
        ctx.bus.on("action.score_components", self.score)
        ctx.bus.on("action.outcome", self.respond, priority=-100, critical=True)

    def scene(self, activity):
        if self.version == 1:
            return MEETING if activity in MEETINGS else None
        return SOCIAL_SCENES.get(activity)

    def candidates(self, hook):
        if self.scene(hook["activity"]):
            return OPTIONS

    def score(self, components, hook):
        scene = self.scene(hook["activity"])
        if self.apply_bias and scene:
            state = hook["agent"].get("ext", {}).get(self.id, {})
            association = (
                prediction(cue_values(state), scene) if self.version == 2 else state.get("association", 0.0)
            )
            offset = MAX_OFFSET * association
            if offset:
                for action, delta in ((SPEAK, offset), (WAIT, -offset / 2), (PRIVATE, -offset / 2)):
                    components.setdefault(action, {})["implicit_association"] = delta
        return components

    def respond(self, outcome, hook):
        scene = self.scene(hook["activity"])
        if scene is None:
            return None
        agent, sim = hook["agent"], hook["sim"]
        state = agent.get("ext", {}).get(self.id, {})
        day, time = hook["day"], hook["time_str"]
        tick = [day, time]
        previous = state.get("last_tick")
        if previous and tick <= previous:
            same_scene = state.get("last_cues", list(MEETING.cues)) == list(scene.cues)
            if tick == previous and same_scene and hook["action"] == SPEAK:
                return self.with_response(outcome, scene, state["feedback"])
            return None
        event_id = f"{agent['id']}/{day}/{time}"
        row = {
            "agent_id": agent["id"],
            "day": day,
            "time": time,
            "activity": hook["activity"],
            "action": hook["action"],
            "event_id": event_id,
            "previous_feedback": state.get("event_id"),
        }
        if self.version == 2:
            row.update(version=2, cues=list(scene.cues), association=prediction(cue_values(state), scene))
        sim.recorder.record("implicit_learning.choices", {**row, "scores": hook.get("action_scores", {})})
        if hook["action"] != SPEAK:
            return None
        draw = random.Random(f"{self.seed}|chair|{event_id}").random()
        feedback = "interrupted" if draw < self.probability else "heard"
        target = -1 if feedback == "interrupted" else 1
        record = sim.agent_ext(agent, self.id)
        if self.version == 2 or "cue_values" in state:
            weights = dict(cue_values(state))
            before = prediction(weights, scene)
            for cue in scene.cues:
                old = weights.get(cue, 0.0)
                weights[cue] = old + LEARNING_RATE * (target - old)
            after = prediction(weights, scene)
            record.update(
                cue_values=weights, last_cues=list(scene.cues), association=prediction(weights, MEETING)
            )
        else:
            before = state.get("association", 0.0)
            after = before + LEARNING_RATE * (target - before)
            record["association"] = after
        record.update(last_tick=tick, feedback=feedback, event_id=event_id)
        sim.recorder.record(
            "implicit_learning.feedback", {**row, "feedback": feedback, "before": before, "after": after}
        )
        return self.with_response(outcome, scene, feedback)

    @staticmethod
    def with_response(outcome, scene, feedback):
        return f"{outcome}｜{scene.listener}{RESPONSES[feedback]}"
