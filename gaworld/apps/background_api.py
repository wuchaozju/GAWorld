"""Console background experiments scoped to the active world and their creator."""

from __future__ import annotations

import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from gaworld.accounts import ownership
from gaworld.background.drafting import DraftError, draft_event
from gaworld.background.events import Event, EventWorld
from gaworld.background.interview import StaleInterview, interview
from gaworld.background.paired import PairedWorld
from gaworld.background.population import DISTRICTS, Scenario
from gaworld.background.readout import district_view
from gaworld.background.store import World
from gaworld.interview.schema import Question, Respondent
from gaworld.llm import providers
from gaworld.worlds import paths as world_paths

SCENARIOS = "/api/background/scenarios"
VIEW = "/api/background/view"
ADVANCE = "/api/background/advance"
INTERVIEW = "/api/background/interview"
DRAFT = "/api/background/draft"


def _integer(value: object, low: int, high: int) -> int:
    if type(value) is int or (
        isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) < 12
    ):
        number = int(str(value))
        if low <= number <= high:
            return number
    raise ValueError(f"请输入 {low} 至 {high} 的整数。")


def _root() -> Path:
    return Path(world_paths.memory_base_dir()) / "background_scenarios"


def _active() -> World | None:
    world = World(Path(world_paths.memory_base_dir()) / "background_population")
    if ownership.visible(world_paths.current_world() or {}) and world.path.is_file():
        return world
    return None


def _manifest(directory: Path) -> dict:
    return world_paths.read_json_file(str(directory / "scenario.json"), {})


def _world(sid: str) -> World | PairedWorld | EventWorld:
    if sid == "active":
        active = _active()
        if active:
            return active
    elif isinstance(sid, str) and re.fullmatch("[a-f0-9]{32}", sid):
        path = _root() / sid
        meta = _manifest(path)
        if meta and ownership.visible(meta):
            if meta.get("kind") == "event":
                return EventWorld(path, Event.parse(meta["event"]))
            return PairedWorld(path) if meta.get("paired") else World(path)
    raise FileNotFoundError("找不到这个场景。")


def _list() -> dict:
    rows = [_manifest(p.parent) for p in _root().glob("*/scenario.json")]
    visible = sorted(ownership.owned(r for r in rows if r), key=lambda r: r["created"], reverse=True)
    active = _active()
    if active:
        visible.insert(0, {"id": "active"})
    choices = [{"name": p["name"], "model": p["model"]} for p in providers.available_providers()]
    return {"scenarios": visible, "providers": choices}


def handle_get(path: str, query: dict) -> tuple[dict, int]:
    if path == SCENARIOS:
        return _list(), 200
    if path != VIEW:
        return {"error": "Unknown endpoint"}, 404
    params = {k: v[0] for k, v in query.items() if v}
    try:
        world = _world(params.get("scenario", ""))
        district = _integer(params["district"], 1, DISTRICTS) if "district" in params else None
        number = _integer(params["resident"], 1, 2**31 - 1) if "resident" in params else None
        offset = _integer(params.get("offset", 0), 0, 2**31 - 1)
        if isinstance(world, EventWorld):
            indicator = _integer(params.get("indicator", 0), 0, 5)
            return world.view(district, offset, number, indicator), 200
        if isinstance(world, PairedWorld):
            return world.view(district, offset, number), 200
        with world.read() as pop:
            return district_view(pop, district, offset, number), 200
    except FileNotFoundError:
        return {"error": "找不到这个场景。"}, 404
    except ValueError as exc:
        return {"error": str(exc)}, 400


def _create(payload: dict) -> dict:
    size = _integer(payload.get("size", 50000), 1, 1_000_000)
    seed = _integer(payload.get("seed", 42), 0, 2**31 - 1)
    kind = payload.get("kind", "bus")
    if kind not in ("bus", "event"):
        raise ValueError("未知场景类型。")
    event = Event.parse(payload.get("event", {})) if kind == "event" else None
    paired = payload.get("paired", event is not None)
    if not isinstance(paired, bool):
        raise ValueError("请选择有效的运行模式。")
    details: dict = {}
    if event:
        if not paired:
            raise ValueError("自定义事件使用同一批居民进行基线对照。")
        config = Scenario(size=size, seed=seed, closure_line=0)
        day = _integer(
            payload.get("day", max(rule.end for i in event.indicators for rule in i.rules)), 1, 730
        )
        definition = event.definition()
        if len(event.indicators) == 1:
            # Existing catalogue clients read these fields directly for single-indicator scenarios.
            definition.update(definition["indicators"][0])
        details = {"kind": "event", "event": definition}
    else:
        config = Scenario(
            size=size,
            seed=seed,
            closure_line=_integer(payload.get("closure_line", 1), 0, 8),
            closure_start=_integer(payload.get("closure_start", 8), 1, 365),
            closure_end=_integer(payload.get("closure_end", 12), 1, 365),
        )
        if paired and not config.closure_line:
            raise ValueError("对照模式需要选择一条停运线路。")
        day = config.closure_end
        details = {"line": config.closure_line, "start": config.closure_start, "end": config.closure_end}
    sid = uuid4().hex
    path = _root() / sid
    path.mkdir(parents=True)
    try:
        if event:
            World(path).advance(0, config)
            EventWorld(path, event).advance(day)
        elif paired:
            PairedWorld(path).advance(day, config)
        else:
            World(path).advance(config.closure_end, config)
        meta = {
            "id": sid,
            "created": datetime.now(UTC).isoformat(),
            "size": config.size,
            **details,
            "paired": paired,
            **ownership.stamp(),
        }
        world_paths.atomic_write_json(str(path / "scenario.json"), meta)
    except Exception:
        shutil.rmtree(path)
        raise
    return meta


def _provider(value: object) -> str:
    if not isinstance(value, str) or value not in [p["name"] for p in providers.available_providers()]:
        raise ValueError("请选择已配置的模型。")
    return value


def handle_post(path: str, payload: dict) -> tuple[dict, int]:
    if path not in {SCENARIOS, ADVANCE, INTERVIEW, DRAFT}:
        return {"error": "Unknown endpoint"}, 404
    if not isinstance(payload, dict):
        return {"error": "Expected a JSON object"}, 400
    try:
        if path == DRAFT:
            return draft_event(
                payload.get("description", ""),
                _provider(payload.get("provider")),
                _integer(payload.get("size", 50000), 1, 1_000_000),
                _integer(payload.get("seed", 42), 0, 2**31 - 1),
                call=providers.call_llm,
            ), 200
        if path == SCENARIOS:
            return _create(payload), 201
        sid = payload.get("scenario", "")
        world = _world(sid)
        if path == ADVANCE:
            if sid == "active":
                return {"error": "此世界由城市仿真时钟推进。"}, 409
            day = _integer(payload.get("day"), 1, 730)
            if isinstance(world, (PairedWorld, EventWorld)):
                return {"day": world.advance(day)}, 200
            world.advance(day)
            return {"day": day}, 200
        number = _integer(payload.get("resident"), 1, 2**31 - 1)
        day = _integer(payload.get("day"), 0, 2**31 - 1)
        token = payload.get("request_id")
        if not isinstance(token, str) or not re.fullmatch("[a-f0-9]{32}", token):
            raise ValueError("Invalid interview request ID")
        provider = _provider(payload.get("provider"))
        question = payload.get("question", "")
        if not isinstance(question, str) or len(question) > 2000:
            raise ValueError("采访问题最长 2000 字。")

        def ask(respondent: Respondent, item: Question, prompt: str, images: list[dict[str, str]]) -> str:
            return providers.call_llm(
                prompt,
                task="interview",
                provider=provider,
                allow_fallback=False,
                temperature=0,
                # Use the configured model budget, including any reasoning tokens.
                seed=42,
            )

        if isinstance(world, (PairedWorld, EventWorld)):
            record = world.interview(
                number,
                ask=ask,
                source=provider,
                expected_day=day,
                question=question.strip()
                or (
                    "这几天你的记录有什么变化？"
                    if isinstance(world, EventWorld)
                    else "最近几天你是怎么上班的？请结合日期说说你的经历。"
                ),
                request_id=token,
            )
            return {"record": record}, 200
        record = interview(
            world,
            number,
            ask=ask,
            source=provider,
            question=question.strip(),
            expected_day=day,
            request_id=token,
            affected_only=True,
        )
        return {"record": record}, 200
    except DraftError as exc:
        return {"error": str(exc)}, 502
    except StaleInterview as exc:
        return {"error": str(exc)}, 409
    except FileNotFoundError:
        return {"error": "找不到这个场景。"}, 404
    except ValueError as exc:
        if str(exc).startswith("interview incomplete:"):
            return {"error": "模型未完成本轮采访。请检查模型服务，或换一个模型后重试。"}, 502
        return {"error": str(exc)}, 400
