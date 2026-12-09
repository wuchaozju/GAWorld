"""Turn a researched dossier into a cohort distribution.

Two model calls, for the same reason :mod:`gaworld.persona.distill` uses three:
each prompt stays small enough that a model answers it rather than summarises
it, and the panel can show real progress across two stages.

1. **结构分布** — the shares of every attribute, each with the basis
   (``evidence`` / ``model_estimate`` / ``missing``), a one-line justification
   and the URLs it came from.
2. **状态与叙事** — the group's average on the nine state variables, plus the
   phrase pools individual residents draw from.

The sourcing rule is the platform's own and is stated in both prompts: only
what the evidence supports. A dimension with no evidence is answered
``missing`` with empty shares, and the sampler then uses a declared default
that the panel shows — an invented distribution would be indistinguishable
from a researched one once it is written into a resident.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from gaworld.cohort.schema import (
    DIMENSIONS,
    NARRATIVE_KEYS,
    OPERATOR_BASIS,
    CohortProfile,
    normalize_dimension,
)
from gaworld.logging_setup import get_logger
from gaworld.persona.distill import parse_json_object
from gaworld.persona.research import Dossier
from gaworld.population.schema import STATE_VAR_KEYS

_LOG = get_logger("gaworld.cohort.distill")

#: How much evidence before the distribution is presented as more than a sketch.
CONFIDENCE_PAGES = (3, 1)  # (high, medium) — full pages read

_STRUCTURE_PROMPT = """你在为一个社会仿真系统建立**群体特征分布**。根据下面的公开检索材料，填写这个群体的结构性分布。

群体描述：{description}
群体标签：{group}
地区：{region}

检索材料：
{evidence}

硬性要求：
- **只使用材料中出现的信息**。材料没提到的维度，把 `basis` 设为 "missing"、`shares` 设为空对象 {{}}，并把它的键名写进 `unknown_fields`。
- 如果材料明显讲的是别的人群、别的行业或与该群体无关的话题（例如检索到的是平台广告页），把 `off_topic` 设为 true。
- 不要凭常识补一个看起来合理的比例。只有当材料明确支持、但没给出具体数字时，才可以给 `basis` 为 "model_estimate" 的估计值，并在 `evidence` 里写明这是估计。
- 每个维度的 `shares` 是「类别 → 权重」，权重加起来等于 1（写 0.8 / 0.2 这样的比例即可）。
- `age` 与 `income_monthly` 的类别必须是**数值区间**，写成 "18-24"、"25-34"、"5000-8000元"、"8000元以上"；不要写「青年」「中等收入」这类词。
- `job` 的类别是具体岗位名称（如「专送骑手」「众包骑手」），`work_hours` 的类别是工作时长说法（如「每天10小时以上」），`residence` 的类别是居住地或住房形态。
- `evidence` 用一句话说明这个分布的依据（40 字以内），`sources` 填支撑它的材料网址（最多 3 个）。
- `confidence` 只能是 "high" / "medium" / "low"。

只输出 JSON：
{{
  "off_topic": false,
  "group": "这个群体最恰当的短标签（12 字以内）",
  "summary": "一句话说明这个群体（60 字以内）",
  "dimensions": {{
    "gender": {{"shares": {{"男": 0.8, "女": 0.2}}, "basis": "evidence", "confidence": "high", "evidence": "…", "sources": ["…"]}},
    "age": {{"shares": {{}}, "basis": "missing", "confidence": "low", "evidence": "", "sources": []}},
    "education": {{"shares": {{}}}},
    "student_status": {{"shares": {{}}}},
    "hukou": {{"shares": {{}}}},
    "marital": {{"shares": {{}}}},
    "job": {{"shares": {{}}}},
    "income_monthly": {{"shares": {{}}}},
    "work_hours": {{"shares": {{}}}},
    "residence": {{"shares": {{}}}}
  }},
  "unknown_fields": ["材料不足、你没有填的维度名"]
}}"""

_PSYCH_PROMPT = """你在为一个社会仿真系统填写**群体层面的心理状态与日常叙事**。

群体描述：{description}
群体标签：{group}
地区：{region}

检索材料：
{evidence}

规则：
- 只使用材料支持的判断。材料没提到的字段留空对象或空数组。
- `state` 是 9 个 [0,1] 变量的**群体平均值**，0.5 为中性。有依据的维度按材料推断；没有依据的维度不要写。
- `state_basis` 在材料明确支持时写 "evidence"，只有间接支持时写 "model_estimate"，材料没提就写 "missing"。
- `narrative` 的每个数组是 3-6 条**具体说法**（每条 40 字以内），供系统给每位居民随机抽取一条：
  `personality` 性格与情绪、`voice` 说话方式、`daily_life` 日常作息与习惯、
  `values` 价值观与公共事务态度、`concerns` 最在意的事、`social_context` 社交圈与往来。
  写这个群体里**典型的**说法，不要写统计结论，也不要写「该群体」「他们」这类第三人称统称。
- `boundaries` 写这份分布**做不到**什么（材料偏向某一年份、某地区、某平台；样本只是从业者中的受访者等），2-4 条。

只输出 JSON：
{{
  "state": {{"emotion": 0.5, "stress": 0.5, "econ_security": 0.5, "city_identity": 0.5,
             "policy_sensitivity": 0.5, "platform_dependence": 0.5, "risk_preference": 0.5,
             "voice_propensity": 0.5, "mobility_intent": 0.5}},
  "state_sd": 0.12,
  "state_basis": "evidence",
  "state_confidence": "medium",
  "state_evidence": "一句话依据（40 字以内）",
  "state_sources": ["…"],
  "narrative": {{
    "personality": [], "voice": [], "daily_life": [], "values": [], "concerns": [], "social_context": []
  }},
  "boundaries": []
}}"""


class CohortError(RuntimeError):
    """Raised when the research pass cannot support a distribution at all."""


def _text(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value if value is not None else "")).strip()[:limit]


def _ask_json(llm_fn: Callable[[str], str], prompt: str, *, attempts: int = 2) -> dict[str, Any]:
    """Ask for a JSON answer, once more if the first one does not parse.

    The model these prompts reach is whatever the router resolves to, and a
    long structured answer parses most of the time rather than every time. One
    retry turns "the distribution came back empty" from routine into rare.
    """
    for attempt in range(1, max(1, attempts) + 1):
        parsed = parse_json_object(llm_fn(prompt) or "")
        if parsed:
            return parsed
        _LOG.warning("cohort: unparseable model answer (attempt %d/%d)", attempt, attempts)
    return {}


def confidence_for(dossier: Dossier) -> str:
    high, medium = CONFIDENCE_PAGES
    if dossier.page_count >= high:
        return "high"
    if dossier.page_count >= medium:
        return "medium"
    return "low"


def _utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def distill(
    dossier: Dossier,
    *,
    description: str,
    group: str = "",
    region: str = "",
    llm_fn: Callable[[str], str],
    progress: Callable[[float, str], None] | None = None,
) -> CohortProfile:
    """Dossier → :class:`CohortProfile`.

    Raises :class:`CohortError` when there is no evidence at all: a
    distribution built from nothing would look exactly like a researched one
    once it reached a resident, so the panel has to be told instead.
    """
    if dossier.is_empty:
        raise CohortError(
            f"没有检索到关于「{group or description}」的可用材料。"
            "可以换一个更具体的说法（加上地区、年龄段或平台），或直接在面板里手工填写分布。"
        )

    def note(fraction: float, message: str) -> None:
        if progress:
            progress(fraction, message)

    evidence = dossier.brief()
    profile = CohortProfile(
        description=_text(description, 300),
        group=_text(group, 60),
        region=_text(region, 60),
        sources=dossier.sources(),
        evidence_pages=dossier.page_count,
        evidence_items=len(dossier.documents),
        confidence=confidence_for(dossier),
        built_at=_utcnow(),
    )

    note(0.15, "提取结构分布…")
    structure = _ask_json(
        llm_fn,
        _STRUCTURE_PROMPT.format(
            description=profile.description or "（未填写）",
            group=profile.group or "（由你判断）",
            region=profile.region or "（未限定）",
            evidence=evidence,
        ),
    )
    if not structure:
        raise CohortError("模型没有返回可解析的结构分布，请重试或换一个模型")
    if structure.get("off_topic") is True:
        raise CohortError(
            f"检索到的材料与「{group or description}」无关，请换一个更具体的说法（加上地区、年龄段或平台）"
        )

    profile.group = _text(structure.get("group"), 60) or profile.group or _text(description, 60)
    profile.summary = _text(structure.get("summary"), 300)
    dims_raw = structure.get("dimensions") if isinstance(structure.get("dimensions"), dict) else {}
    for key in DIMENSIONS:
        dim = normalize_dimension(key, dims_raw.get(key))
        if dim.basis == OPERATOR_BASIS:
            # "operator" means a human typed these shares. A model answer
            # claiming it is claiming something false about itself.
            dim.basis = "model_estimate" if dim.shares else "missing"
        profile.dimensions[key] = dim
    for key, value in dims_raw.items():
        if key not in DIMENSIONS and isinstance(value, dict):
            # An attribute this schema has no slot for is worth keeping as a
            # note rather than silently discarded.
            note_text = _text(value.get("evidence"), 120)
            if note_text:
                profile.boundaries.append(f"未纳入的维度 {key}：{note_text}")
    profile.unknown_fields = [_text(item, 40) for item in list(structure.get("unknown_fields") or [])[:16]]

    note(0.6, "提取状态与叙事…")
    psych = _ask_json(
        llm_fn,
        _PSYCH_PROMPT.format(
            description=profile.description or "（未填写）",
            group=profile.group or "（未填写）",
            region=profile.region or "（未限定）",
            evidence=evidence,
        ),
    )
    if psych:
        _apply_psych(profile, psych)
    else:
        _LOG.warning("cohort: no usable state/narrative answer for %r", profile.group)
        profile.state_basis = "missing"

    # A dimension the model filled while listing it as unknown is a
    # contradiction; the honest reading is that it did not know.
    for key in profile.unknown_fields:
        dim = profile.dimensions.get(key)
        if dim is not None and dim.usable and dim.basis == "model_estimate":
            dim.basis = "missing"
            dim.shares = {}
            dim.dropped.append("模型自称不确定")

    note(0.95, "整理分布…")
    return profile


def _apply_psych(profile: CohortProfile, psych: dict[str, Any]) -> None:
    basis = str(psych.get("state_basis") or "").strip()
    state_raw = psych.get("state") if isinstance(psych.get("state"), dict) else {}
    means: dict[str, float] = {}
    for key in STATE_VAR_KEYS:
        try:
            value = float(state_raw.get(key))
        except (TypeError, ValueError):
            continue
        if value == value:
            means[key] = round(max(0.0, min(1.0, value)), 3)

    if basis in ("evidence", "model_estimate") and means:
        profile.state_means = means
        profile.state_basis = basis
        confidence = str(psych.get("state_confidence") or "").strip()
        profile.state_confidence = confidence if confidence in ("high", "medium", "low") else "low"
        profile.state_evidence = _text(psych.get("state_evidence"), 240)
        profile.state_sources = [
            _text(url, 200) for url in list(psych.get("state_sources") or [])[:8] if _text(url, 200)
        ]
    else:
        profile.state_basis = "missing"

    try:
        profile.state_sd = round(max(0.0, min(0.3, float(psych.get("state_sd", 0.12)))), 3)
    except (TypeError, ValueError):
        profile.state_sd = 0.12

    narrative_raw = psych.get("narrative") if isinstance(psych.get("narrative"), dict) else {}
    for key in NARRATIVE_KEYS:
        items = [_text(item, 60) for item in list(narrative_raw.get(key) or [])[:8]]
        profile.narrative[key] = [item for item in items if item]

    profile.boundaries.extend(
        _text(item, 160) for item in list(psych.get("boundaries") or [])[:6] if _text(item, 160)
    )
    profile.boundaries = profile.boundaries[:8]


__all__ = ["CONFIDENCE_PAGES", "CohortError", "confidence_for", "distill"]
