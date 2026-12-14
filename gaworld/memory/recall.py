"""Decision-time memory recall: what a resident is reminded of right now.

``evoke_memory`` is called before planning, before acting, and before an
interview answers a question. It asks the vector store for the memories that
match this moment, renders the top few as a hint line, and — outside
interviews — lets a strong recollection nudge emotion and stress.

This lived in ``gaworld/sim/_memory_recall.py`` as one of three concerns in a
780-line module (recall, periodic memory review, and the decision-context
bundle). Recall is a memory concern, not a simulation one, and
``gaworld/interview`` needs it without importing a sim private module, so the
recall half moved here. The sim module keeps the other two and re-exports the
names below under their old private spelling.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from gaworld.core.text import compact_text
from gaworld.memory.store import _format_memory_hint, retrieve_relevant_memories
from gaworld.settings import CONFIG

__all__ = [
    "NEGATIVE_RECALL_HINTS",
    "POSITIVE_RECALL_HINTS",
    "RECALL_STAGE_ENTRY_TYPES",
    "RECALL_STAGE_HINTS",
    "apply_recall_effect",
    "clip01",
    "evoke_memory",
    "format_recollection",
    "infer_recall_valence",
    "join_query_parts",
    "memory_recall_top_k",
    "recall_config",
]

#: Entry types worth surfacing at each stage, best first. The order is the
#: point: an interview wants the resident's own summaries before raw logs.
RECALL_STAGE_ENTRY_TYPES = {
    "planning": ["meta_memory", "memory", "episode", "reflection", "plan", "action", "log"],
    "action": ["episode", "reflection", "meta_memory", "memory", "action", "plan", "log"],
    "reflection": ["reflection", "episode", "meta_memory", "memory", "action", "plan", "log"],
    "interview": ["meta_memory", "memory", "episode", "reflection", "action", "plan", "log"],
}

#: Query words appended per stage, so retrieval is biased toward the kind of
#: memory the caller is about to write with.
RECALL_STAGE_HINTS = {
    "planning": ["计划", "打算", "安排", "经验", "教训"],
    "action": ["行动", "选择", "做法", "后果"],
    "reflection": ["反思", "感受", "经验", "情绪"],
    "interview": ["访谈", "经历", "回忆", "看法"],
}

POSITIVE_RECALL_HINTS = (
    "顺利",
    "满意",
    "开心",
    "支持",
    "完成",
    "收获",
    "稳定",
    "放松",
    "认可",
)
NEGATIVE_RECALL_HINTS = (
    "失败",
    "挫败",
    "焦虑",
    "压力",
    "冲突",
    "不满",
    "拖延",
    "后悔",
    "疲惫",
    "孤独",
)


def recall_config() -> dict[str, Any]:
    """The ``human_realism.memory.recall`` block, read at call time.

    A module-load snapshot would break under the test fixtures that replace
    ``CONFIG["human_realism"]`` wholesale.
    """
    realism = CONFIG.get("human_realism", {}) or {}
    if not bool(realism.get("enabled", False)):
        return {}
    return (realism.get("memory", {}) or {}).get("recall", {}) or {}


def clip01(value: Any) -> float:
    return float(np.clip(float(value), 0.0, 1.0))


def join_query_parts(*parts: Any) -> str:
    """Flatten strings and string sequences into one space-joined query."""
    chunks: list[str] = []
    for part in parts:
        if part is None:
            continue
        if isinstance(part, (list, tuple, set)):
            chunks.extend(str(x).strip() for x in part if str(x).strip())
        else:
            text = str(part).strip()
            if text:
                chunks.append(text)
    return " ".join(chunks)


def memory_recall_top_k(agent: dict[str, Any], stage: str) -> int:
    """How many memories to pull — more when the resident is off-balance.

    Every state dimension is measured as distance from its neutral midpoint, so
    a resident who is unusually hungry, stressed or hurried gets one extra slot:
    a bad moment is exactly when a past experience is most likely to change the
    decision, and it is the cheap way to make recall feel situational.
    """
    recall_cfg = recall_config()
    base = max(1, int(recall_cfg.get("base_top_k", 2)))
    stage_top = max(base, int(recall_cfg.get(f"{stage}_top_k", base)))
    max_top = max(stage_top, int(recall_cfg.get("max_top_k", 5)))
    state = agent.get("state", {}) if isinstance(agent, dict) else {}
    stress = abs(float(state.get("stress", 0.5)) - 0.5)
    emotion = abs(float(state.get("emotion", 0.5)) - 0.5)
    hunger = abs(float(state.get("hunger", 0.5)) - 0.5)
    social_need = abs(float(state.get("social_need", 0.5)) - 0.5)
    fatigue = abs(float(state.get("fatigue_debt", 0.2)) - 0.5)
    self_control = abs(float(state.get("self_control", 0.6)) - 0.5)
    time_pressure = abs(float(state.get("time_pressure", 0.25)) - 0.5)
    bonus = 0
    if max(stress, emotion, hunger, social_need, fatigue, self_control, time_pressure) >= 0.22:
        bonus += 1
    if stage == "interview":
        bonus += 1
    return max(1, min(stage_top + bonus, max_top))


def infer_recall_valence(hits: list[Any]) -> float:
    """Roughly how good the recalled memories feel, in ``[-1, 1]``.

    Counting words rather than calling a model: this only has to decide whether
    a nudge is positive or negative, and it runs on every planning step.
    """
    if not hits:
        return 0.0
    score = 0.0
    for item in hits[:3]:
        text = str(item.get("text", "") if isinstance(item, dict) else item)
        score += sum(1 for hint in POSITIVE_RECALL_HINTS if hint in text)
        score -= sum(1 for hint in NEGATIVE_RECALL_HINTS if hint in text)
    return float(np.clip(score / 4.0, -1.0, 1.0))


def apply_recall_effect(
    agent: dict[str, Any],
    valence: float,
    stage: str,
    top_score: float = 0.0,
) -> dict[str, float]:
    """Nudge emotion and stress after a memory surfaces; return the deltas.

    Deliberately small and asymmetric (stress eases 0.7x as fast as mood rises)
    and skipped during interviews, which are retrospective and must not rewrite
    the state the run recorded. A stronger match scales the nudge, so a vivid
    memory moves the resident more than a faint one.
    """
    if not isinstance(agent, dict) or abs(float(valence)) < 0.01 or stage == "interview":
        return {}
    state = agent.setdefault("state", {})
    if "emotion" not in state or "stress" not in state:
        return {}
    scale = float(recall_config().get("effect_scale", 0.015))
    strength = scale * (1.0 + min(max(float(top_score), 0.0), 1.0))
    emotion_delta = strength * float(valence)
    stress_delta = -0.7 * strength * float(valence)
    state["emotion"] = clip01(float(state.get("emotion", 0.5)) + emotion_delta)
    state["stress"] = clip01(float(state.get("stress", 0.5)) + stress_delta)
    return {
        "emotion": round(emotion_delta, 4),
        "stress": round(stress_delta, 4),
    }


def format_recollection(stage: str, hits: list[Any]) -> str:
    """One sentence naming the top two memories, in the stage's own voice."""
    if not hits:
        return ""
    prefix = {
        "planning": "这让你想起",
        "action": "你临时想起",
        "reflection": "你又联想到",
        "interview": "这些问题让你回忆起",
    }.get(stage, "你想起")
    type_label = {
        "episode": "一段经历",
        "reflection": "之前的反思",
        "meta_memory": "更高层的总结",
        "memory": "过去的记忆",
        "action": "某次做法",
        "plan": "先前的打算",
        "log": "一个生活片段",
    }
    items: list[str] = []
    for hit in hits[:2]:
        if isinstance(hit, dict):
            label = type_label.get(str(hit.get("type", "")), "一个片段")
            text = compact_text(hit.get("text", ""), max_chars=60)
        else:
            label = "一个片段"
            text = compact_text(hit, max_chars=60)
        if text:
            items.append(f"{label}：{text}")
    if not items:
        return ""
    return f"{prefix}{'；'.join(items)}"


def evoke_memory(
    agent: dict[str, Any],
    stage: str,
    *parts: Any,
    entry_types: list[str] | None = None,
    context_labels: list[str] | None = None,
    include_place_library: bool = True,
) -> dict[str, Any]:
    """Retrieve and render the memories this moment should surface.

    Returns the query (for logging), the raw hits, the hint line to paste into a
    prompt, the spoken-style recollection, and any state effect applied. All of
    it is present even when nothing matched — callers read ``hint`` directly and
    a missing key would turn an empty recall into a ``KeyError``.
    """
    query = join_query_parts(RECALL_STAGE_HINTS.get(stage, []), context_labels or [], parts)
    hits = retrieve_relevant_memories(
        agent,
        query,
        max_items=memory_recall_top_k(agent, stage),
        entry_types=entry_types or RECALL_STAGE_ENTRY_TYPES.get(stage),
    )
    recall_cfg = recall_config()
    hint = _format_memory_hint(hits, max_chars=max(120, int(recall_cfg.get("hint_chars", 240))))
    if stage == "interview":
        from gaworld.knowledge import place_library
        from gaworld.knowledge.store import database, recall

        knowledge = recall(database(CONFIG), int(agent["id"]), query)
        # Interview callers pass the questions last. A long briefing must not crowd them out.
        questions = join_query_parts(parts[-1]) if parts else ""
        evidence = place_library.context(CONFIG, questions) if include_place_library else ""
        hint = "\n".join(filter(None, (hint, knowledge, evidence)))
    top_score = float(hits[0].get("score", 0.0)) if hits and isinstance(hits[0], dict) else 0.0
    min_score = float(recall_cfg.get("surface_min_score", 0.08))
    recollection = ""
    valence = 0.0
    effect: dict[str, float] = {}
    if hits and (stage == "interview" or top_score >= min_score):
        recollection = format_recollection(stage, hits)
        valence = infer_recall_valence(hits)
        effect = apply_recall_effect(agent, valence, stage, top_score=top_score)
    return {
        "query": query,
        "hits": hits,
        "hint": hint,
        "recollection": recollection,
        "valence": valence,
        "effect": effect,
        "top_score": top_score,
    }
