"""Public media: the outlets a city has, and the messages they publish.

The information-source layer (:mod:`gaworld.infosources`) models what a
resident reads from *outside* the city — RSS feeds, hot lists, trade sites. It
says nothing about what the city itself says to itself. That gap was real:
a resident in a simulated city could read Hacker News but never the evening
news, never the local paper, never a broadcast that reaches everybody at once.

This module owns the two data types that layer needs:

``Outlet``
    A standing medium in the city — 电视台 / 报纸 / 广播 / 网络媒体. It has a
    *reach* (how far one of its messages can travel), a *credibility* (how much
    a resident believes it), and a *style* (what its daily broadcast looks
    like). Outlets are configuration, not code: :mod:`gaworld.media.outlets`
    loads them from ``CONFIG["media"]["outlets"]`` over the packaged defaults.

``Message``
    One published item: a headline, a bulletin, a broadcast. It carries the
    two things that decide what a reader does with it — ``tone`` (-1 负面 …
    +1 正面) and ``importance`` (0…1) — plus the topic it belongs to, so a
    resident who cares about 政策 reacts to a policy bulletin and shrugs at a
    sports headline.

Both are frozen: a published message is history, and the files that record it
(:func:`to_dict`) are the copy anybody reads later.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: The four kinds of standing medium a city has.
OUTLET_KINDS: tuple[str, ...] = ("tv", "newspaper", "radio", "online")

KIND_LABELS_ZH: dict[str, str] = {
    "tv": "电视台",
    "newspaper": "报纸",
    "radio": "广播",
    "online": "网络媒体",
}

#: Topic buckets a message can belong to. They are deliberately coarse: the
#: point is which *state* a message moves, not a fine taxonomy of news.
TOPICS: tuple[str, ...] = ("社会", "经济", "政策", "民生", "天气", "文化", "健康", "科技", "其他")

#: Topics that a resident's ``policy_sensitivity`` governs: a policy bulletin
#: lands much harder on someone who watches policy closely.
POLICY_TOPICS: frozenset[str] = frozenset({"政策"})

#: Topics that speak to the city's own life and therefore to ``city_identity``.
LOCAL_TOPICS: frozenset[str] = frozenset({"社会", "民生", "文化"})


def _clip(value: Any, low: float, high: float, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return float(default)
    if num != num:  # NaN
        return float(default)
    return max(float(low), min(float(high), num))


@dataclass(frozen=True)
class Outlet:
    """One standing medium in the city.

    ``reach``
        The ceiling on how many residents one of its messages can reach
        (0…1). A city's evening news reaches most of the city; a local
        bulletin on a community noticeboard does not.
    ``credibility``
        How much a resident believes what this outlet says (0…1). It scales
        the *reaction*, not the reach: a rumour on a low-credibility outlet
        still spreads, it just moves people less.
    ``auto_digest``
        Whether this outlet puts out a daily digest of city affairs
        (:mod:`gaworld.media.digest`). A trade newsletter would not; the
        evening news does.
    """

    id: str
    name: str
    kind: str
    reach: float = 0.6
    credibility: float = 0.6
    summary: str = ""
    auto_digest: bool = True
    enabled: bool = True

    @property
    def kind_label(self) -> str:
        return KIND_LABELS_ZH.get(self.kind, self.kind)

    @classmethod
    def from_dict(cls, raw: Any) -> Outlet:
        if not isinstance(raw, dict):
            raise ValueError("outlet entry must be an object")
        outlet_id = str(raw.get("id", "")).strip()
        name = str(raw.get("name", "") or outlet_id).strip()
        kind = str(raw.get("kind", "")).strip().lower()
        if not outlet_id:
            raise ValueError("outlet needs an id")
        if kind not in OUTLET_KINDS:
            raise ValueError(f"outlet {outlet_id!r}: kind must be one of {OUTLET_KINDS}")
        return cls(
            id=outlet_id,
            name=name,
            kind=kind,
            reach=_clip(raw.get("reach", 0.6), 0.0, 1.0, 0.6),
            credibility=_clip(raw.get("credibility", 0.6), 0.0, 1.0, 0.6),
            summary=str(raw.get("summary", "") or ""),
            auto_digest=bool(raw.get("auto_digest", True)),
            enabled=bool(raw.get("enabled", True)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "kind_label": self.kind_label,
            "reach": self.reach,
            "credibility": self.credibility,
            "summary": self.summary,
            "auto_digest": self.auto_digest,
            "enabled": self.enabled,
        }


class UnknownOutlet(ValueError):
    """A publication targeted an outlet absent from this world."""


class DisabledOutlet(ValueError):
    """Publication is unavailable on a retired outlet."""


def publication(
    outlets: dict[str, Outlet],
    *,
    title: str = "",
    outlet: str = "",
    body: str = "",
    topic: str = "社会",
    tone: float = 0.0,
    importance: float = 0.5,
    broadcast: bool = False,
) -> dict[str, Any]:
    """Validate the same manual publication before enqueue and at application."""
    if not isinstance(title, str) or not title.strip() or len(title) > 160:
        raise ValueError("title must contain 1 to 160 characters")
    if not isinstance(body, str) or len(body) > 4000:
        raise ValueError("body must contain at most 4000 characters")
    if topic not in TOPICS:
        raise ValueError("unknown media topic")
    if type(tone) not in (int, float) or not -1 <= tone <= 1:
        raise ValueError("tone must be a number between -1 and 1")
    if type(importance) not in (int, float) or not 0 <= importance <= 1:
        raise ValueError("importance must be a number between 0 and 1")
    if not isinstance(broadcast, bool):
        raise ValueError("broadcast must be a boolean")
    if not isinstance(outlet, str):
        raise ValueError("outlet must be a string")
    key = outlet.strip() or next((o.id for o in outlets.values() if o.enabled), "")
    if not key:
        raise DisabledOutlet("no media outlet is enabled")
    if key not in outlets:
        raise UnknownOutlet(f"unknown outlet {key!r}")
    if not outlets[key].enabled:
        raise DisabledOutlet(f"outlet {key!r} is disabled")
    return {
        "outlet": key,
        "title": title.strip(),
        "body": body.strip(),
        "topic": topic,
        "tone": float(tone),
        "importance": float(importance),
        "broadcast": broadcast,
    }


@dataclass(frozen=True)
class Message:
    """One published item.

    ``tone``
        -1 (very negative) … +1 (very positive). Drives which state moves:
        negative news raises ``stress``, positive news lifts ``emotion``.
    ``importance``
        0…1. Scales both the attention it draws and the size of the effect.
    ``broadcast``
        A message marked as a city-wide broadcast reaches every resident
        regardless of their habits — the "全市紧急通知" case. It still lands
        differently on different people; only the *reach* is uniform.
    """

    id: str
    outlet_id: str
    title: str
    body: str = ""
    topic: str = "社会"
    tone: float = 0.0
    importance: float = 0.5
    day: int = 0
    time_str: str = ""
    source: str = "manual"
    broadcast: bool = False
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> str:
        """Dedupe key: the id when there is one, else the headline."""
        return self.id or f"title:{self.title}"

    def text(self, *, max_chars: int = 240) -> str:
        body = f"{self.title}：{self.body}" if self.body else self.title
        return body[: max(0, int(max_chars))]

    def to_dict(self) -> dict[str, Any]:
        out = {
            "id": self.id,
            "outlet_id": self.outlet_id,
            "title": self.title,
            "body": self.body,
            "topic": self.topic,
            "tone": round(float(self.tone), 4),
            "importance": round(float(self.importance), 4),
            "day": self.day,
            "time_str": self.time_str,
            "source": self.source,
            "broadcast": bool(self.broadcast),
        }
        if self.meta:
            out["meta"] = dict(self.meta)
        return out

    @classmethod
    def from_dict(cls, raw: Any) -> Message | None:
        if not isinstance(raw, dict):
            return None
        title = str(raw.get("title", "")).strip()
        outlet_id = str(raw.get("outlet_id", "")).strip()
        if not title or not outlet_id:
            return None
        meta = raw.get("meta")
        try:
            day = int(raw.get("day", 0) or 0)
        except (TypeError, ValueError):
            day = 0
        return cls(
            id=str(raw.get("id", "") or f"{outlet_id}-{day}-{abs(hash(title)) % 100000}"),
            outlet_id=outlet_id,
            title=title,
            body=str(raw.get("body", "") or ""),
            topic=str(raw.get("topic", "社会") or "其他"),
            tone=_clip(raw.get("tone", 0.0), -1.0, 1.0, 0.0),
            importance=_clip(raw.get("importance", 0.5), 0.0, 1.0, 0.5),
            day=day,
            time_str=str(raw.get("time_str", "") or ""),
            source=str(raw.get("source", "manual") or "manual"),
            broadcast=bool(raw.get("broadcast", False)),
            meta=dict(meta) if isinstance(meta, dict) else {},
        )


__all__ = [
    "KIND_LABELS_ZH",
    "LOCAL_TOPICS",
    "OUTLET_KINDS",
    "POLICY_TOPICS",
    "TOPICS",
    "DisabledOutlet",
    "Message",
    "Outlet",
    "UnknownOutlet",
    "publication",
]
