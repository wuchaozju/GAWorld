"""Offline, conservative extraction of explicit assignments from a public page."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from html.parser import HTMLParser
from typing import Any

from gaworld.io.web_scrape import strip_html
from gaworld.work.job_board import FORMATS

_TEXT_LIMIT = 30_000
_TASK_LIMIT = 20
_HTML = {"text/html", "application/xhtml+xml"}
_BLOCK = {
    "article",
    "main",
    "section",
    "header",
    "p",
    "div",
    "li",
    "tr",
    "td",
    "th",
    "br",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "dt",
    "dd",
    "pre",
}
_SKIP = {"nav", "footer", "aside", "button", "form", "style", "template", "svg", "noscript", "iframe"}
_VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}
_CARD = re.compile(
    r"(?:^|\s|[-_])(?:task|job|bounty|gig|issue|project|vacancy)"
    r"(?:[-_](?:list[-_])?(?:card|item|row|posting|post|listing|detail|entry))?(?=\s|$)",
    re.I,
)
_DETAIL = re.compile(r"\b(?:job|task|bounty|issue|project)[-_](?:detail|description)s?\b")
_LIST_CONTAINER = re.compile(
    r"(?:^|\s)(?:jobs|tasks|bounties|issues|list-(?:recent-)?jobs|(?:job|task|bounty|issue)s?[-_]list)(?=\s|$)"
)
_FILTER = re.compile(
    r"(?:^|[\s_-])(?:nav|navbar|filters?|pagination|categories|facets?|ads?|advertisement|sponsored)(?=[\s_-]|$)"
)
_FILTER_LINK = re.compile(r"^(?:[?#]|.*/(?:jobs|tasks)/(?:type|category|location|search|page)(?:/|$))")
_LIST = re.compile(
    r"^(?:任务(?:列表|清单|大厅|广场)|项目列表|悬赏列表|jobs?|tasks?|bounties|open issues|to-?do|job board)\s*[:：]?$",
    re.I,
)
_PREFIX = re.compile(
    r"^(?:任务|委托|悬赏|task|job|bounty)\s*(?:[一二三四五六七八九十\d]+\s*)?[:：.、-]\s*", re.I
)
_BULLET = re.compile(r"^(?:[-*+]\s+|\d+[.、)]\s*)")
_LABELS = {
    "criteria": r"验收(?:要求|标准|条件)|acceptance criteria|criteria",
    "skills": r"(?:所需|相关)?技能(?:要求)?|skills?|tags?",
    "reward": r"报酬|酬劳|预算|赏金|佣金|薪资|reward|budget|salary|price|payment",
    "format": r"(?:交付|文件|输出)格式|(?:file )?format",
}
_FORMATS = {"markdown": "md", "python": "py", "text": "txt", "纯文本": "txt"}


def _lines(text: str) -> str:
    return "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())


def _plain(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(str(v) for v in value if isinstance(v, str))
    if not isinstance(value, str):
        return ""
    return _lines(
        "\n".join(strip_html(line) for line in re.split(r"(?i)\n|</?(?:p|li|br|div)\b[^>]*>", value))
    )


def _reward(value: Any) -> str:
    if isinstance(value, dict):
        amount = value.get("value", value)
        if isinstance(amount, dict):
            amount = amount.get("value") or "–".join(
                str(amount[k]) for k in ("minValue", "maxValue") if k in amount
            )
        return f"{amount} {value.get('currency', '')}".strip() if amount else ""
    if type(value) in (float, int):
        return str(value)
    return _plain(value)


def _task(item: dict[str, Any]) -> dict[str, Any]:
    title = _plain(item.get("title") or item.get("name"))
    brief = _plain(item.get("brief") or item.get("description") or item.get("body"))
    fields = dict(item)
    for key, label in _LABELS.items():
        match = re.search(rf"(?im)^(?:{label})[ \t]*[:：][ \t]*(.+)$", brief)
        if match:
            fields[key] = match[1].strip()
    skills = re.split(r"[,，、;；\n]", _plain(fields.get("skills") or fields.get("tags")))
    fmt = _plain(fields.get("format") or fields.get("fileFormat")).lower().lstrip(".")
    fmt = _FORMATS.get(fmt, fmt)
    return {
        "title": title,
        "brief": brief,
        "skills": list(dict.fromkeys(s.strip() for s in skills if s.strip())),
        "criteria": _plain(fields.get("criteria") or fields.get("acceptanceCriteria")),
        "format": fmt if fmt in FORMATS else "",
        "reward_text": _reward(fields.get("reward", fields.get("budget", fields.get("baseSalary")))),
        "url": next((item[k] for k in ("html_url", "url") if isinstance(item.get(k), str) and item[k]), ""),
    }


def _structured(data: Any, *, explicit: bool = False, depth: int = 0) -> Iterator[dict[str, Any]]:
    """Only descend through known containers. Never treat arbitrary script data as jobs."""
    if depth > 10:
        return
    if isinstance(data, list):
        for child in data:
            yield from _structured(child, explicit=explicit, depth=depth + 1)
    elif isinstance(data, dict):
        kind = data.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        posting = "JobPosting" in kinds or "Task" in kinds
        supplied = any(k in data for k in ("description", "brief", "skills", "body", "reward", "budget"))
        linked = bool(data.get("url") or data.get("html_url"))
        todo = data.get("todo") or (data.get("title") if "completed" in data else None)
        if data.get("completed") is not True and data.get("state") != "closed":
            if explicit and isinstance(todo, str) and not supplied:
                yield _task({**data, "title": todo, "brief": todo})
            elif (posting or (explicit and not kind and (supplied or linked))) and (
                data.get("title") or data.get("name")
            ):
                yield _task(data)
        for key in (
            "@graph",
            "itemListElement",
            "item",
            "jobs",
            "tasks",
            "issues",
            "projects",
            "todos",
            "data",
        ):
            if key in data:
                yield from _structured(
                    data[key],
                    explicit=key in {"jobs", "tasks", "issues", "projects", "todos"}
                    or (key == "data" and explicit),
                    depth=depth + 1,
                )


def _load(raw: str) -> Any:
    try:
        return json.loads(raw)
    except (ValueError, RecursionError):
        return None


class _Page(HTMLParser):
    """Track visible lines plus the boundaries and fields of listing cards."""

    def __init__(self) -> None:
        super().__init__()
        self.title = ""
        self.parts: list[str] = []
        self.postings: list[dict[str, Any]] = []
        self.cards: list[dict[str, Any]] = []
        self.stack: list[tuple[str, str, int]] = []
        self.hidden = 0
        self.card: dict[str, str] | None = None
        self.listing = False
        self.list_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"li", "tr", "td", "th", "p"} and self.stack and self.stack[-1][0] == tag:
            self.handle_endtag(tag)  # HTML permits omitted closing tags here.
        a = dict(attrs)
        css = " ".join(a.get(k) or "" for k in ("class", "id", "itemprop")).lower()
        role = ""
        if (
            self.hidden
            or tag in _SKIP
            or "hidden" in a
            or a.get("aria-hidden") == "true"
            or a.get("role") in {"menuitem", "navigation"}
            or "listing-new" in css.split()
            or _FILTER.search(css)
        ):
            role = "hidden"
        elif tag == "script":
            role = "ld" if (a.get("type") or "").lower().split(";")[0] == "application/ld+json" else "hidden"
        elif tag in {"html", "body"}:
            # A page-wide class such as single-job includes site navigation and banners.
            pass
        elif tag == "title":
            role = "title"
        else:
            if tag in _BLOCK:
                self.parts.append("\n")
            if (
                self.card is None
                and tag in {"ul", "ol", "section", "div", "table"}
                and _LIST_CONTAINER.search(css)
            ):
                self.list_depth += 1
                role = "group"
            marked = _CARD.search(css) or "JobPosting" in (a.get("itemtype") or "")
            if (
                not role
                and self.card is None
                and tag not in _VOID
                and (marked or tag in {"article", "li", "tr"})
            ):
                role = "marked" if marked else "card"
                self.card = {}
            if self.card is not None:
                if tag == "h1":
                    self.card["headline"] = "true"
                if _DETAIL.search(css) and (role == "marked" or self.card.get("headline")):
                    self.card["detail"] = "true"
                if tag == "th":
                    self.card["header"] = "true"
                if tag == "a" and a.get("href") and not self.card.get("url"):
                    self.card["url"] = a["href"] or ""
                    role = role or "link_title"
                if not role:
                    if tag in {"h1", "h2", "h3", "h4"} or re.search(r"\btitle\b", css):
                        role = "heading"
                    else:
                        for key, label in _LABELS.items():
                            if re.search(rf"\b(?:{label})\b", css):
                                role = key
                                self.parts.append("\n")
                                break
        if tag not in _VOID:
            self.stack.append((tag, role, len(self.parts)))
            if role == "hidden":
                self.hidden += 1

    def handle_data(self, data: str) -> None:
        if self.hidden:
            return
        role = self.stack[-1][1] if self.stack else ""
        if role == "ld":
            for row in _structured(_load(data)):
                if len(self.postings) > _TASK_LIMIT:
                    break
                if row["title"] and row not in self.postings:
                    self.postings.append(row)
        elif role == "title":
            self.title += data
        else:
            self.parts.append(re.sub(r"\s+", " ", data))

    def handle_endtag(self, tag: str) -> None:
        if not self.stack or tag != self.stack[-1][0]:
            return
        _, role, start = self.stack.pop()
        if role == "hidden":
            self.hidden -= 1
            return
        if role == "group":
            self.list_depth -= 1
            self.parts.append("\n")
            return
        if role or tag in {"h1", "h2"}:
            body = _lines("".join(self.parts[start:]))
            if tag == "h1":
                self.title = self.title or body
            if tag in {"h1", "h2"} and self.card is None:
                self.listing = bool(_LIST.fullmatch(body))
            if self.card is not None:
                if role in {"card", "marked"}:
                    first, _, rest = body.partition("\n")
                    name = self.card.get("heading") or first
                    detail = self.card.get("detail") and not self.list_depth
                    link = self.card.get("link_title")
                    if detail:
                        # Location, company or contact links aren't the source of the assignment.
                        self.card.pop("url", None)
                        name = name.partition("\n")[0]
                    elif link and link in name:
                        name = link
                    if (
                        self.card.get("header")
                        or _FILTER_LINK.match(self.card.get("url", ""))
                        or not name
                        or _LIST.fullmatch(name)
                        or len(self.cards) > _TASK_LIMIT
                    ):
                        self.card = None
                        self.parts.append("\n")
                        return
                    row = _task(
                        {
                            **self.card,
                            "title": _PREFIX.sub("", name),
                            "brief": rest if name == first else body,
                        }
                    )
                    relevant = (
                        role == "marked"
                        or detail
                        or self.listing
                        or (self.list_depth and (rest or link or self.card.get("heading")))
                        or _PREFIX.match(name)
                        or row["reward_text"]
                        or row["criteria"]
                    )
                    if relevant and row not in self.cards:
                        self.cards.append(row)
                    self.card = None
                elif role and body:
                    self.card.setdefault(role, body)
        if tag in _BLOCK or role in _LABELS:
            self.parts.append("\n")


def _explicit_lines(text: str) -> Iterator[dict[str, Any]]:
    """A labelled task, a checklist or bullets under a task-list heading."""
    listing = False
    current: dict[str, str] = {}
    for line in text.splitlines():
        line = line.lstrip("# ").strip()
        if _LIST.fullmatch(line):
            listing = True
            continue
        name = _BULLET.sub("", line)
        if name.lower().startswith("[x] "):
            if current:
                yield _task(current)
                current = {}
            continue
        if _PREFIX.match(name) or name.startswith("[ ] ") or (listing and name != line):
            if current:
                yield _task(current)
            current = {"title": _PREFIX.sub("", name.removeprefix("[ ] ")), "brief": ""}
        elif current:
            current["brief"] += "\n" + line
    if current:
        yield _task(current)
    elif not listing:
        # A detail page can use just a heading and a labelled brief, without a card.
        first, _, rest = text.partition("\n")
        detail = _task({"title": first.lstrip("# "), "brief": rest})
        if detail["criteria"] or (detail["reward_text"] and (detail["skills"] or detail["format"])):
            yield detail


def parse_page(raw: str, kind: str) -> dict[str, Any]:
    """Extract candidates without fetching links, executing scripts or pricing the work."""
    raw = raw.replace("\0", "").lstrip("\ufeff")
    kind = kind.partition(";")[0].strip().lower()
    title = ""
    rows: Iterator[dict[str, Any]]
    if kind in _HTML:
        parser = _Page()
        parser.feed(raw)
        parser.close()
        text = _lines("".join(parser.parts))
        title = _lines(parser.title)
        rows = iter(parser.postings or parser.cards or _explicit_lines(text[:_TEXT_LIMIT]))
    elif kind == "application/json":
        data = _load(raw)
        text = raw.strip()
        rows = _structured(data, explicit=True)
    else:
        text = _lines(raw)
        rows = _explicit_lines(text[:_TEXT_LIMIT])
    truncated = len(text) > _TEXT_LIMIT
    tasks: list[dict[str, Any]] = []
    seen = set()
    for row in rows:
        key = (row["title"], row["brief"], row["url"])
        if not row["title"] or key in seen:
            continue
        if len(tasks) == _TASK_LIMIT:
            truncated = True
            break
        if len(row["brief"]) > 16000 or len(row["title"]) > 100 or len(row["criteria"]) > 2000:
            truncated = True
        tasks.append(row)
        seen.add(key)
    return {"title": title, "text": text[:_TEXT_LIMIT], "tasks": tasks, "truncated": truncated}
