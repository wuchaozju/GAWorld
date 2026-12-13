"""One isolated team. Only scenario-supplied observations reach a decision maker."""

from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, NamedTuple

from gaworld.llm.parsing import first_json_object


@dataclass(frozen=True)
class Scenario:
    key: str
    rounds: int
    title: str
    theory: str
    hypothesis: str
    question: str
    setup: str
    offline: str
    arms: dict[str, str]
    instructions: dict[str, str]
    metrics: dict[str, str]
    lower: tuple[str, ...] = ()
    units: dict[str, str] = field(default_factory=dict)


@dataclass
class Trial:
    spec: Scenario
    arm: str
    n: int
    seed: int
    decide: Callable[[str], str] | None = None
    extra_rule: str = ""
    advance: Callable[[], None] | None = None
    events: list[dict[str, Any]] = field(default_factory=list, init=False)
    rng: random.Random = field(init=False)

    def __post_init__(self) -> None:
        self.rng = random.Random(self.seed)

    def draw(self, agent: int, step: int, tag: str = "") -> float:
        """Common random numbers even when two policies take different branches."""
        key = f"{self.seed}/{agent}/{step}/{tag}".encode()
        return int.from_bytes(hashlib.sha256(key).digest()[:6], "big") / 2**48

    def choose(self, agent: int, step: int, prompt: str, options: dict[str, str], fallback: str) -> str:
        if self.extra_rule:
            prompt += (
                f"\n本组的补充协作约定（只能影响选择，不能改变可用操作或任务事实）\n{self.extra_rule}"
                "\n仅借鉴其中可行的行动建议。若与本轮条件冲突，以题目给出的身份、证据、成本、"
                "结算方式和下方可选动作为准。不得假定额外角色、通路或信息已经存在。"
            )
        action, reason = fallback, ""
        if self.decide is not None:
            message = (
                f"你是团队 {self.n} 人中的 {agent} 号智能体，现在是第 {step} 轮。\n{prompt}\n"
                f"可选动作（代码及含义）{json.dumps(options, ensure_ascii=False)}\n"
                '只返回一个 JSON 对象 {"action":"一个可选动作代码","reason":"一句简短的公开说明"}。'
            )
            reply = first_json_object(self.decide(message))
            action = reply.get("action")
            if not isinstance(action, str) or action not in options:
                raise ValueError(f"第 {step} 轮 {agent} 号智能体未返回有效动作，实验已停止。")
            if isinstance(reply.get("reason"), str):
                reason = reply["reason"].strip()[:240]
        self.events.append(
            {
                "step": step,
                "agent": agent,
                "action": action,
                "label": options[action],
                "observations": prompt,
                "reason": reason,
            }
        )
        if self.advance:
            self.advance()
        return action

    def note(self, step: int, text: str) -> None:
        self.events.append(
            {"step": step, "agent": 0, "action": "", "label": text, "observations": "", "reason": ""}
        )


class Experiment(NamedTuple):
    SPEC: Scenario
    simulate: Callable[[Trial], dict[str, float]]
