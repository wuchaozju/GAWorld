"""The distribution a cohort of residents is generated from.

A cohort is described the way a researcher would describe a group they want to
study — "杭州的外卖员", "在校大学生", "50 岁以上的退休工人" — and this module owns
the *shape* of what the research pass is allowed to answer:

``dimensions``
    one entry per attribute, each carrying ``shares`` (category → weight) plus
    where those shares came from: ``basis`` (``evidence`` / ``model_estimate``
    / ``missing``), a one-line ``evidence`` note, the ``sources`` that support
    it and a ``confidence``. A dimension with no evidence stays *empty*; it is
    never quietly filled with a plausible-looking number.
``state_means``
    the group's average on the nine [0,1] state variables, same labelling.
``narrative``
    group-level phrase pools (how they talk, how their day runs, what they
    worry about) that individual residents draw from.

Two rules matter more than the fields themselves:

**Nothing is invented.** A dimension the sources do not support is ``missing``
and the sampler falls back to a *declared* default (:data:`FALLBACK_SHARES`),
which the panel shows next to the empty dimension. The operator can then type
the shares in by hand — the honest alternative to a fabricated distribution.

**Shares are weights, not percentages.** Whatever scale the model answers in
(fractions, percentages, "8 out of 10"), :func:`normalize_dimension` turns it
into non-negative weights summing to 1, and drops labels that do not belong to
a controlled vocabulary rather than passing them to the sampler.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from gaworld.population.education import (
    EDUCATION_LEVELS,
    STUDENT_STATUSES,
    normalize_education,
    normalize_student_status,
)
from gaworld.population.schema import HUKOU_LABELS, STATE_VAR_KEYS

SCHEMA_VERSION = "1.0"

GENDERS: tuple[str, ...] = ("男", "女")
MARITAL_STATUSES: tuple[str, ...] = ("未婚", "已婚", "离异", "丧偶", "未知")

#: Where a number came from. ``missing`` means *no answer*, not "zero".
BASES: tuple[str, ...] = ("evidence", "model_estimate", "missing")

#: A fourth basis that is deliberately **not** in :data:`BASES`: the model is
#: never allowed to answer "operator", but the operator's own hand-typed shares
#: must survive a save/load round trip under that label. Relabelling them
#: "model_estimate" on the way back would claim the model estimated numbers a
#: human typed.
OPERATOR_BASIS = "operator"
#: Every label a stored dimension may carry.
STORED_BASES: tuple[str, ...] = (*BASES, OPERATOR_BASIS)
CONFIDENCES: tuple[str, ...] = ("high", "medium", "low")

#: Group-level phrase pools. Every key here is consumed by the sampler — a
#: pool that nothing reads would be decoration, so the set is deliberately
#: small and each one lands on a line of the resident's profile.
NARRATIVE_KEYS: tuple[str, ...] = (
    "personality",  # 性格与情绪特征
    "voice",  # appended to the personality line
    "daily_life",  # 日常生活与生活习惯
    "values",  # 价值观与公共事务态度
    "concerns",  # appended to the values line
    "social_context",  # 社交网络情况
)

#: dimension key → (kind, controlled vocabulary).
#:
#: ``band``       labels are numeric ranges ("25-34", "5000-8000元"), sampled
#:                uniformly inside.
#: ``categorical`` labels must belong to the vocabulary (aliases are mapped,
#:                anything else is dropped and reported).
#: ``free``       labels are free text (job titles, housing, working hours).
DIMENSIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "gender": ("categorical", GENDERS),
    "age": ("band", ()),
    "education": ("categorical", (*EDUCATION_LEVELS, "未知")),
    "student_status": ("categorical", STUDENT_STATUSES),
    "hukou": ("categorical", HUKOU_LABELS),
    "marital": ("categorical", MARITAL_STATUSES),
    "job": ("free", ()),
    "income_monthly": ("band", ()),
    "work_hours": ("free", ()),
    "residence": ("free", ()),
}

#: Open-ended bands ("25岁以上") are closed at these ceilings. Ages stop at 80
#: because that is what the seed loader accepts; an open income band's top is
#: 1.6× its floor, because a uniform draw up to 2.5× would put the mean of
#: "8000元以上" at 14,000 — a number no rider's payslip supports. The resolved
#: band is shown in the panel, so the operator can see and edit the assumption.
AGE_CEILING = 80
INCOME_OPEN_MULTIPLE = 1.6
INCOME_CEILING = 200000.0

#: What the sampler uses when a dimension has no evidence at all. Declared
#: here rather than inside the sampler so the panel can show the operator
#: exactly what their residents will get.
FALLBACK_SHARES: dict[str, dict[str, float]] = {
    "gender": {"男": 0.5, "女": 0.5},
    "age": {"18-34": 1.0},
    "education": {"未知": 1.0},
    "student_status": {"非在读": 1.0},
    "hukou": {"本地": 0.5, "省内": 0.25, "外省": 0.25},
    "marital": {"未知": 1.0},
}

_ALIASES: dict[str, dict[str, str]] = {
    "gender": {"男性": "男", "male": "男", "m": "男", "女性": "女", "female": "女", "f": "女"},
    "hukou": {
        "城镇": "本地",
        "农村": "本地",
        "本地户籍": "本地",
        "外地": "外省",
        "外省户籍": "外省",
        "境外": "外国",
        "外籍": "外国",
    },
    "marital": {"单身": "未婚", "未婚未育": "未婚", "已婚已育": "已婚", "离婚": "离异", "丧偶独居": "丧偶"},
}

_NUM = r"(\d+(?:\.\d+)?)\s*(k|K|千|万|w|W)?"
_RANGE_RE = re.compile(
    rf"^\s*{_NUM}\s*(?:元|岁|人)?\s*(?:[-~～–—]|至|到)\s*{_NUM}\s*(?:元|岁|人)?\s*(?:左右|之间|区间)?\s*$"
)
_BELOW_RE = re.compile(rf"^\s*{_NUM}\s*(?:元|岁|人)?\s*(?:以下|以内|不到|不足|及以下|以内)\s*$")
_ABOVE_RE = re.compile(rf"^\s*{_NUM}\s*(?:元|岁|人)?\s*(?:以上|超过|起|及以上|以上)\s*$")
_UNIT_SCALE = {"k": 1000.0, "K": 1000.0, "千": 1000.0, "万": 10000.0, "w": 10000.0, "W": 10000.0}


def _scaled(number: str, unit: str | None) -> float:
    return float(number) * _UNIT_SCALE.get(unit or "", 1.0)


def parse_band(label: str, *, ceiling: float, open_multiple: float = 0.0) -> tuple[float, float] | None:
    """``"25-34"`` → ``(25, 34)``; ``"5000元以上"`` → ``(5000, 5000·open_multiple)``.

    Returns ``None`` for anything that is not a range — a label the model wrote
    as prose ("收入中等") is not a number and must not be sampled as one.
    """
    text = str(label or "").strip().replace(",", "").replace("，", "").replace(" ", "")
    if not text:
        return None
    match = _RANGE_RE.match(text)
    if match:
        low = _scaled(match.group(1), match.group(2))
        high = _scaled(match.group(3), match.group(4))
        if high < low:
            low, high = high, low
        return (low, min(high, ceiling))
    match = _BELOW_RE.match(text)
    if match:
        return (0.0, min(_scaled(match.group(1), match.group(2)), ceiling))
    match = _ABOVE_RE.match(text)
    if match:
        low = _scaled(match.group(1), match.group(2))
        top = low * open_multiple if open_multiple > 0 else ceiling
        return (low, min(max(top, low), ceiling))
    return None


def band_ceiling(key: str) -> tuple[float, float]:
    """``(ceiling, open_multiple)`` for a band dimension."""
    if key == "age":
        return (float(AGE_CEILING), 0.0)
    return (INCOME_CEILING, INCOME_OPEN_MULTIPLE)


def _text(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value if value is not None else "")).strip()[:limit]


def _share_pairs(raw: Any) -> list[tuple[str, float]]:
    """Accept the three shapes a model writes shares in."""
    pairs: list[tuple[str, float]] = []
    if isinstance(raw, Mapping):
        for label, share in raw.items():
            pairs.append((str(label), _as_float(share)))
        return pairs
    for item in list(raw or [])[:40]:
        if isinstance(item, Mapping):
            label = item.get("label") or item.get("category") or item.get("name") or item.get("value")
            share = item.get("share")
            if share is None:
                share = item.get("weight")
            if share is None:
                share = item.get("pct", item.get("percent"))
            if label is not None:
                pairs.append((str(label), _as_float(share)))
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            pairs.append((str(item[0]), _as_float(item[1])))
    return pairs


def _as_float(value: Any) -> float:
    try:
        number = float(str(value).strip().rstrip("%"))
    except (TypeError, ValueError):
        return 0.0
    return 0.0 if number != number else number  # NaN → 0


@dataclass
class Dimension:
    """One attribute's distribution and where it came from."""

    key: str
    shares: dict[str, float] = field(default_factory=dict)
    basis: str = "missing"
    confidence: str = "low"
    evidence: str = ""
    sources: list[str] = field(default_factory=list)
    #: Labels the model offered that this dimension cannot use (wrong
    #: vocabulary, unparseable band). Kept so the panel can say what was lost.
    dropped: list[str] = field(default_factory=list)

    @property
    def usable(self) -> bool:
        return bool(self.shares) and self.basis != "missing"

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "shares": dict(self.shares),
            "basis": self.basis,
            "confidence": self.confidence,
            "evidence": self.evidence,
            "sources": list(self.sources),
            "dropped": list(self.dropped),
        }

    @classmethod
    def from_dict(cls, key: str, data: Any) -> Dimension:
        if isinstance(data, Dimension):
            return data
        return normalize_dimension(key, data if isinstance(data, Mapping) else {"shares": data})


def _canonical_label(key: str, label: str) -> str | None:
    kind, vocab = DIMENSIONS.get(key, ("free", ()))
    text = _text(label, 40)
    if not text:
        return None
    if kind == "free":
        return text
    if kind == "band":
        ceiling, open_multiple = band_ceiling(key)
        return text if parse_band(text, ceiling=ceiling, open_multiple=open_multiple) else None
    alias = _ALIASES.get(key, {}).get(text, text)
    if key == "education":
        alias = normalize_education(alias)
    elif key == "student_status":
        alias = normalize_student_status(alias)
    return alias if alias in vocab else None


def normalize_dimension(key: str, raw: Any) -> Dimension:
    """Loose model/panel input → a :class:`Dimension` with weights summing to 1."""
    data = raw if isinstance(raw, Mapping) else {}
    basis = str(data.get("basis") or "").strip()
    if basis not in STORED_BASES:
        # Shares without a stated basis are the model's own estimate, not
        # evidence. Calling them "evidence" would overstate what was found.
        basis = "model_estimate" if _share_pairs(data.get("shares")) else "missing"
    confidence = str(data.get("confidence") or "").strip()
    if confidence not in CONFIDENCES:
        confidence = "low"

    weights: dict[str, float] = {}
    dropped: list[str] = []
    for label, share in _share_pairs(data.get("shares")):
        if share <= 0:
            continue
        canonical = _canonical_label(key, label)
        if canonical is None:
            dropped.append(_text(label, 40))
            continue
        weights[canonical] = weights.get(canonical, 0.0) + share

    total = sum(weights.values())
    if total > 1.5:  # answered in percent
        weights = {label: weight / 100.0 for label, weight in weights.items()}
        total = sum(weights.values())
    shares = {label: round(weight / total, 4) for label, weight in weights.items()} if total > 0 else {}
    if not shares:
        basis = "missing"

    sources = [_text(url, 200) for url in list(data.get("sources") or [])[:8] if _text(url, 200)]
    return Dimension(
        key=key,
        shares=shares,
        basis=basis,
        confidence=confidence,
        evidence=_text(data.get("evidence"), 240),
        sources=sources,
        dropped=dropped[:12],
    )


@dataclass
class CohortProfile:
    """A researched group, ready to be sampled into residents."""

    id: str = ""
    description: str = ""  # what the operator typed
    group: str = ""  # the short label the research pass settled on
    region: str = ""
    summary: str = ""

    dimensions: dict[str, Dimension] = field(default_factory=dict)
    state_means: dict[str, float] = field(default_factory=dict)
    state_sd: float = 0.12
    state_basis: str = "missing"
    state_confidence: str = "low"
    state_evidence: str = ""
    state_sources: list[str] = field(default_factory=list)
    narrative: dict[str, list[str]] = field(default_factory=dict)

    boundaries: list[str] = field(default_factory=list)
    sources: list[dict[str, str]] = field(default_factory=list)
    unknown_fields: list[str] = field(default_factory=list)
    evidence_pages: int = 0
    evidence_items: int = 0
    confidence: str = "low"
    built_at: str = ""
    schema_version: str = SCHEMA_VERSION
    #: Residents this cohort has already produced, so the panel can say
    #: "已生成 20 位" instead of inviting a silent second batch.
    agent_ids: list[int] = field(default_factory=list)

    # -- derived ------------------------------------------------------------

    def dimension(self, key: str) -> Dimension:
        found = self.dimensions.get(key)
        if found is None:
            found = Dimension(key=key)
            self.dimensions[key] = found
        return found

    def missing_dimensions(self) -> list[str]:
        return [key for key in DIMENSIONS if not self.dimension(key).usable]

    def fallback_dimensions(self) -> list[str]:
        """Dimensions with no evidence *and* a declared default to fall back on."""
        return [key for key in self.missing_dimensions() if key in FALLBACK_SHARES]

    # -- serialisation ------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "description": self.description,
            "group": self.group,
            "region": self.region,
            "summary": self.summary,
            "dimensions": {key: dim.to_dict() for key, dim in self.dimensions.items()},
            "state_means": dict(self.state_means),
            "state_sd": self.state_sd,
            "state_basis": self.state_basis,
            "state_confidence": self.state_confidence,
            "state_evidence": self.state_evidence,
            "state_sources": list(self.state_sources),
            "narrative": {key: list(values) for key, values in self.narrative.items()},
            "boundaries": list(self.boundaries),
            "sources": [dict(item) for item in self.sources],
            "unknown_fields": list(self.unknown_fields),
            "evidence_pages": self.evidence_pages,
            "evidence_items": self.evidence_items,
            "confidence": self.confidence,
            "built_at": self.built_at,
            "schema_version": self.schema_version,
            "agent_ids": list(self.agent_ids),
        }

    @classmethod
    def from_dict(cls, data: Any) -> CohortProfile:
        raw = dict(data or {}) if isinstance(data, Mapping) else {}
        dimensions_raw = raw.get("dimensions") if isinstance(raw.get("dimensions"), Mapping) else {}
        dimensions = {key: Dimension.from_dict(key, value) for key, value in dimensions_raw.items()}
        for key in DIMENSIONS:
            dimensions.setdefault(key, Dimension(key=key))

        means_raw = raw.get("state_means") if isinstance(raw.get("state_means"), Mapping) else {}
        state_means: dict[str, float] = {}
        for key in STATE_VAR_KEYS:
            try:
                value = float(means_raw.get(key))
            except (TypeError, ValueError):
                continue
            if value == value:  # not NaN
                state_means[key] = round(max(0.0, min(1.0, value)), 3)

        narrative_raw = raw.get("narrative") if isinstance(raw.get("narrative"), Mapping) else {}
        narrative = {
            key: [_text(item, 60) for item in list(narrative_raw.get(key) or [])[:8] if _text(item, 60)]
            for key in NARRATIVE_KEYS
        }

        try:
            state_sd = float(raw.get("state_sd", 0.12))
        except (TypeError, ValueError):
            state_sd = 0.12

        return cls(
            id=_text(raw.get("id"), 60),
            description=_text(raw.get("description"), 300),
            group=_text(raw.get("group"), 60),
            region=_text(raw.get("region"), 60),
            summary=_text(raw.get("summary"), 300),
            dimensions=dimensions,
            state_means=state_means,
            state_sd=round(max(0.0, min(0.3, state_sd)), 3),
            state_basis=str(raw.get("state_basis") or "missing")
            if raw.get("state_basis") in STORED_BASES
            else "missing",
            state_confidence=str(raw.get("state_confidence") or "low")
            if raw.get("state_confidence") in CONFIDENCES
            else "low",
            state_evidence=_text(raw.get("state_evidence"), 240),
            state_sources=[
                _text(url, 200) for url in list(raw.get("state_sources") or [])[:8] if _text(url, 200)
            ],
            narrative=narrative,
            boundaries=[
                _text(item, 160) for item in list(raw.get("boundaries") or [])[:6] if _text(item, 160)
            ],
            sources=[
                {
                    "title": _text(item.get("title"), 120),
                    "url": _text(item.get("url"), 200),
                    "kind": _text(item.get("kind"), 16) or "snippet",
                }
                for item in list(raw.get("sources") or [])[:20]
                if isinstance(item, Mapping) and _text(item.get("url"), 200)
            ],
            unknown_fields=[_text(item, 40) for item in list(raw.get("unknown_fields") or [])[:16]],
            evidence_pages=int(raw.get("evidence_pages") or 0),
            evidence_items=int(raw.get("evidence_items") or 0),
            confidence=str(raw.get("confidence") or "low") if raw.get("confidence") in CONFIDENCES else "low",
            built_at=_text(raw.get("built_at"), 40),
            agent_ids=[
                int(value) for value in list(raw.get("agent_ids") or []) if str(value).strip().isdigit()
            ],
        )

    def apply_overrides(self, patch: Any) -> CohortProfile:
        """Merge operator edits (same shape as :meth:`to_dict`) into a copy.

        Only the fields an operator can actually edit in the panel are taken:
        the shares/basis of each dimension, the state means and spread, and the
        narrative pools. Provenance (sources, evidence, timestamps) is never
        overwritten by a client — an edit is the operator's claim, and the
        research record has to stay readable next to it.
        """
        data = patch if isinstance(patch, Mapping) else {}
        merged = CohortProfile.from_dict(self.to_dict())
        dims = data.get("dimensions") if isinstance(data.get("dimensions"), Mapping) else {}
        for key, value in dims.items():
            if key not in DIMENSIONS or not isinstance(value, Mapping):
                continue
            current = merged.dimension(key)
            edited = normalize_dimension(key, {**current.to_dict(), **value})
            # An operator's own numbers are a human decision, not evidence —
            # and not the model's estimate either. The label follows the
            # *change*, so a panel that echoes the stored basis back cannot
            # leave hand-typed shares labelled "evidence".
            if edited.shares != current.shares:
                edited.basis = OPERATOR_BASIS if edited.shares else "missing"
            merged.dimensions[key] = edited
        means = data.get("state_means") if isinstance(data.get("state_means"), Mapping) else None
        if means is not None:
            rebuilt = CohortProfile.from_dict({**merged.to_dict(), "state_means": means})
            if rebuilt.state_means != merged.state_means:
                merged.state_means = rebuilt.state_means
                merged.state_basis = OPERATOR_BASIS if rebuilt.state_means else "missing"
        if "state_sd" in data:
            try:
                merged.state_sd = round(max(0.0, min(0.3, float(data["state_sd"]))), 3)
            except (TypeError, ValueError):
                pass
        pools = data.get("narrative") if isinstance(data.get("narrative"), Mapping) else {}
        for key in NARRATIVE_KEYS:
            if key in pools:
                merged.narrative[key] = [
                    _text(item, 60) for item in list(pools.get(key) or [])[:8] if _text(item, 60)
                ]
        return merged


__all__ = [
    "AGE_CEILING",
    "BASES",
    "CONFIDENCES",
    "DIMENSIONS",
    "FALLBACK_SHARES",
    "GENDERS",
    "MARITAL_STATUSES",
    "NARRATIVE_KEYS",
    "OPERATOR_BASIS",
    "SCHEMA_VERSION",
    "STORED_BASES",
    "CohortProfile",
    "Dimension",
    "band_ceiling",
    "normalize_dimension",
    "parse_band",
]
