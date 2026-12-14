"""The city's standing media: the packaged outlets and how to configure them.

Four outlets ship with GAWorld, one per kind in
:data:`gaworld.media.schema.OUTLET_KINDS`:

======================  =========  =========  ==================================
媒体                    形态        触达上限    定位
======================  =========  =========  ==================================
城市电视台              电视台      0.95       本地时政与民生新闻，傍晚播出
城市日报                报纸        0.85       每日头版，深度报道
城市交通广播            广播        0.65       通勤路上的短消息
本地生活网              网络媒体    0.80       论坛与短视频热帖，真假混杂
======================  =========  =========  ==================================

**The reach numbers are modelling guesses** (mechanism class (c) in this
repository's terms): they set *how wide* each medium can spread one message,
not the shape of any mechanism. No result may rest on their absolute level;
they are configuration and can be replaced from ``CONFIG["media"]["outlets"]``
without touching code. What they encode is the ordinary ordering — the evening
news reaches more people than the paper, the paper more than a local forum,
and radio sits between them because it only reaches people who are in a car
or a shop.

A configuration entry replaces a packaged outlet by ``id``; an entry with a
new ``id`` adds one. ``enabled: false`` retires an outlet without deleting its
history.
"""

from __future__ import annotations

from typing import Any

from gaworld.media.schema import Outlet

#: The packaged outlets. ``reach`` / ``credibility`` are 0…1.
DEFAULT_OUTLETS: tuple[Outlet, ...] = (
    Outlet(
        id="city_tv",
        name="城市电视台",
        kind="tv",
        reach=0.95,
        credibility=0.72,
        summary="本地时政与民生新闻，傍晚播出《城市新闻联播》",
    ),
    Outlet(
        id="city_daily",
        name="城市日报",
        kind="newspaper",
        reach=0.85,
        credibility=0.68,
        summary="每日头版与社会版，深度报道为主",
    ),
    Outlet(
        id="traffic_radio",
        name="城市交通广播",
        kind="radio",
        reach=0.65,
        credibility=0.55,
        summary="通勤与路况，偶尔插播生活资讯",
    ),
    Outlet(
        id="local_net",
        name="本地生活网",
        kind="online",
        reach=0.80,
        credibility=0.45,
        summary="本地论坛与短视频热帖，消息快而杂",
    ),
)

DEFAULT_OUTLETS_BY_ID: dict[str, Outlet] = {o.id: o for o in DEFAULT_OUTLETS}


def load_outlets(config: Any = None) -> list[Outlet]:
    """The outlets a run starts with: the packaged four, plus configuration.

    ``config`` is the ``CONFIG["media"]["outlets"]`` block — a list of outlet
    dicts. An entry whose ``id`` matches a packaged outlet replaces it; a new
    ``id`` adds one. A malformed entry is logged and skipped, so one typo
    cannot take the city's press off the air.
    """
    from gaworld.logging_setup import get_logger

    _LOG = get_logger("gaworld.media.outlets")

    outlets: dict[str, Outlet] = dict(DEFAULT_OUTLETS_BY_ID)
    raw = config if isinstance(config, list) else []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            outlet = Outlet.from_dict(entry)
        except ValueError as exc:
            _LOG.warning("media outlet skipped: %s", exc)
            continue
        outlets[outlet.id] = outlet
    return list(outlets.values())


def by_id(outlets: list[Outlet]) -> dict[str, Outlet]:
    return {outlet.id: outlet for outlet in outlets}


__all__ = ["DEFAULT_OUTLETS", "DEFAULT_OUTLETS_BY_ID", "by_id", "load_outlets"]
