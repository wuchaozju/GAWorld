"""One accountable promise for each evening's washing-up in a roommate session."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_EVENING = r"(?:今晚|今天晚上|今天晚饭后|晚饭后|吃完晚饭后?)"
_ASSENT = r"(?:好(?:的|啊|呀|嘞)?|行|没问题|可以)"
_WASH = r"(?:洗碗|刷碗|把碗洗了)"
_OFFER = re.compile(
    rf"(?:{_ASSENT}[，,！!。 ]*)?(?:你做饭[，,])?(?:{_EVENING}[，, ]*)?"
    rf"(?:我(?:今晚|晚饭后)?(?:来|会|负责){_WASH}|(?:的?碗|晚饭的碗)我来洗)"
    r"(?:[，,](?:你去休息吧|你先休息|你歇着吧))?[吧啦]?[。！!]*"
)
_REQUEST = re.compile(
    rf"(?:{_EVENING}[，, ]*)?你(?:能不能|能|可以)?(?:来|负责)?{_WASH}(?:好吗|吗|行吗|好不好)?[？?]"
)
_ACCEPT = re.compile(rf"{_ASSENT}(?:[，, ]*我来)?[。！!]*")


@dataclass
class DishPromise:
    owner_id: int
    promised_at: int
    evidence: str
    request: str = ""
    status: str = "pending"
    remaining: int = 15
    started_at: int | None = None

    def minutes_left(self, now: int) -> int:
        elapsed = now - self.started_at if self.started_at is not None else 0
        return max(0, self.remaining - elapsed)

    def snapshot(self, now: int) -> dict[str, Any]:
        return {
            "owner_id": self.owner_id,
            "promised_at": self.promised_at,
            "evidence": self.evidence,
            "request": self.request,
            "status": self.status,
            "remaining": self.minutes_left(now),
        }

    def stop_washing(self, now: int) -> None:
        self.remaining = self.minutes_left(now)
        self.started_at = None
        self.status = "paused" if self.remaining else "done"


STATUS_LABELS = {"pending": "待洗", "washing": "正在洗碗", "paused": "暂停，尚未洗完", "done": "已经洗完"}


def record_promise(
    promises: dict[int, DishPromise], lines: list[dict[str, str]], speakers: dict[str, int], clock: int
) -> None:
    """Use attributed speech. A short assent needs the other speaker's immediately preceding request."""
    day, minute = divmod(clock, 1440)
    if day in promises:
        return
    previous = None
    for line in lines:
        who, words = line["who"], line["text"].strip()
        request = ""
        if previous and previous["who"] != who and _REQUEST.fullmatch(previous["text"].strip()):
            request = previous["text"]
        # An unqualified offer refers to dinner only in the evening.
        tonight = minute >= 18 * 60 or re.search(_EVENING, words + request)
        if (
            who in speakers
            and tonight
            and (_OFFER.fullmatch(words) or (request and _ACCEPT.fullmatch(words)))
        ):
            promises[day] = DishPromise(speakers[who], clock, words, request)
            return
        previous = line
