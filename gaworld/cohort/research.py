"""Collect what the open web says about a *group* of people.

Same shape as :mod:`gaworld.persona.research` — injected ``search_fn`` /
``fetch_fn``, a :class:`~gaworld.persona.research.Dossier` of documents, no
model calls — but the questions are demographic rather than biographical:
how many of them there are, how old they are, what they earn, how long they
work, what they worry about.

Two differences from the person pipeline are deliberate:

**Six facets, not four.** A cohort needs a *joint* picture (age against income,
education against occupation), and one query per attribute is the cheapest way
to get evidence for each. The ceiling stays low because every facet is a live
search against the same handful of hosts.

**Relevance is gated on the group's own words.** Search engines answer
"外卖员 收入" with delivery-platform landing pages and news about food safety.
A document that never mentions the group is not evidence about it, so
``keywords`` (the caller passes the group's terms) decides which hits are worth
the page-fetch budget — and, afterwards, which documents may be shown to the
model at all.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any

from gaworld.logging_setup import get_logger
from gaworld.persona.research import Document, Dossier, is_junk_url

_LOG = get_logger("gaworld.cohort.research")

#: One query per attribute, in the order they matter for a resident: who they
#: are, then what they do, then what they earn, then how they live.
SEARCH_FACETS: tuple[str, ...] = (
    "{subject} 人口特征 年龄 性别 比例 统计",
    "{subject} 学历 户籍 婚姻 状况 调查",
    "{subject} 收入 水平 分布 月收入 调查",
    "{subject} 工作时长 强度 休息 调查",
    "{subject} 压力 焦虑 满意度 心理 调查",
    "{subject} 从业人数 规模 占比 统计",
)


def _dedupe(hits: list[dict[str, Any]], seen: set[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for hit in hits:
        url = str(hit.get("url", "")).strip()
        if not url or url in seen or is_junk_url(url):
            continue
        seen.add(url)
        out.append(hit)
    return out


def _mentions(doc: Document, keywords: Sequence[str]) -> bool:
    haystack = f"{doc.title}\n{doc.text}"
    return any(word and word in haystack for word in keywords)


def _read(fetch_fn: Callable[[str], tuple[str, str]], url: str) -> tuple[str, str]:
    try:
        title, text = fetch_fn(url)
    except Exception as exc:  # one unreachable page is not fatal
        _LOG.warning("cohort research: fetch failed for %s: %s", url, exc)
        return "", ""
    return str(title or "").strip(), str(text or "").strip()


def _short_subject(description: str, group: str) -> str:
    """The group's own words, without the constraints wrapped around them.

    A description is written for the *distillation* ("杭州的外卖员，25-35 岁"),
    and every one of its clauses is a real constraint. A search query is not:
    pasting the whole sentence in produces a query no page answers, and the
    age limit silently never reaches the evidence. So the query gets the
    group's name — the operator's label when there is one, otherwise the
    description's first clause — while the full description still goes to the
    model that reads the evidence.
    """
    label = str(group or "").strip()
    if label:
        return label
    head = re.split(r"[，,。；;、/|\n]+", str(description or ""))[0].strip()
    return head or str(description or "").strip()


def research(
    description: str,
    *,
    group: str = "",
    region: str = "",
    search_fn: Callable[[str], list[dict[str, Any]]],
    fetch_fn: Callable[[str], tuple[str, str]],
    keywords: Sequence[str] | None = None,
    max_queries: int = 6,
    max_pages: int = 6,
    progress: Callable[[float, str], None] | None = None,
) -> Dossier:
    """Search for *group* (optionally scoped to *region*) and read the best hits.

    A failing search or an unreachable page is logged and skipped: a partial
    dossier still distils into a partly-empty distribution, and raising here
    would throw away the documents already collected.
    """
    description = str(description or "").strip()
    if not description:
        raise ValueError("a description of the group is required")
    head = _short_subject(description, group)
    place = str(region or "").strip()
    parts = [place] if place and place not in head else []
    parts.append(head)
    subject = " ".join(part for part in parts if part)

    def note(fraction: float, message: str) -> None:
        if progress:
            progress(fraction, message)

    dossier = Dossier(subject=description, name=subject, mode="cohort")
    seen: set[str] = set()
    pages_left = max(0, int(max_pages))

    queries = [facet.format(subject=subject) for facet in SEARCH_FACETS[: max(0, int(max_queries))]]
    for index, query in enumerate(queries):
        note(0.05 + 0.45 * (index / max(1, len(queries))), f"检索：{query}")
        try:
            hits = search_fn(query) or []
        except Exception as exc:  # one dead engine must not end the run
            _LOG.warning("cohort search failed for %r: %s", query, exc)
            continue
        dossier.queries.append(query)
        for hit in _dedupe(list(hits), seen):
            dossier.documents.append(
                Document(
                    title=str(hit.get("title", "")).strip(),
                    url=str(hit.get("url", "")).strip(),
                    text=str(hit.get("snippet") or hit.get("excerpt") or "").strip(),
                    kind="snippet",
                    query=query,
                )
            )

    # Spend the page budget on hits that name the group, and keep a stable
    # order inside each half so a rerun reads the same pages.
    candidates = [doc for doc in dossier.documents if doc.kind == "snippet" and doc.url]
    if keywords:
        candidates.sort(key=lambda doc: 0 if _mentions(doc, keywords) else 1)
    for index, doc in enumerate(candidates[:pages_left]):
        note(
            0.55 + 0.35 * (index / max(1, min(len(candidates), pages_left))),
            f"阅读：{doc.title[:24] or doc.url}",
        )
        title, text = _read(fetch_fn, doc.url)
        if not text:
            continue
        doc.kind = "page"
        doc.text = text
        if title and not doc.title:
            doc.title = title

    # A headline with no body is not evidence: it would inflate the source
    # count the panel shows and put a bare title in front of the model.
    dossier.documents = [doc for doc in dossier.documents if doc.text.strip()]
    if keywords:
        kept = [doc for doc in dossier.documents if _mentions(doc, keywords)]
        dropped = len(dossier.documents) - len(kept)
        if dropped:
            _LOG.info("cohort research: dropped %d off-topic document(s) for %r", dropped, subject)
        dossier.documents = kept

    note(0.92, f"素材 {len(dossier.documents)} 条（全文 {dossier.page_count} 篇）")
    return dossier


__all__ = ["SEARCH_FACETS", "research"]
