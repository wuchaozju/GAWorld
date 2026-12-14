"""Serious games (严肃游戏): a description in, a playable game out.

The researcher writes a paragraph — "a neighbourhood committee, the property
company and three residents negotiate a garbage-sorting fee over five
rounds" — and a model compiles it into a structured game:

    description
      → design prompt → JSON spec (setting, roles with public / private
        briefs, indicators, rounds, scoring criteria, debrief questions)
      → validated into a plain dict (``normalize_spec``)
      → a session seats every role with either a resident or a human
      → per round: every seat acts at once (agents by model call, humans
        through the browser); when all actions are in, a facilitator call
        narrates the outcome and moves the indicators
      → after the last round, a debrief call scores each role per criterion
        and answers the debrief questions

As in :mod:`gaworld.research.workbench`, the model emits **JSON, not prose**,
and everything after the parse is defensive: a missing field costs an empty
line, not a failed game.

Rounds are simultaneous on purpose. A human sitting at the table cannot be
asked to wait for six model calls in a row before their turn, and agents
acting in sequence would see each other's move inside the round while the
humans would not. Everyone acts on the same history; the facilitator
resolves the round as a whole.

Fixed classroom games use the same session store and seats. Each round
opens only for its designated players. Code computes payoffs and the
debrief from recorded choices, so human tables need no model.

A resident who plays a role keeps their own persona: the prompt is their
profile first and the role brief second, so a cautious hairdresser plays
the property manager as a cautious hairdresser would. That is the point of
seating residents rather than a bare model.

Everything lives under ``output/research/serious_games/`` — designs as
``<id>.json``, sessions as ``sessions/<id>.json``. Nothing is ever written
back into a city bundle. This module owns no threads and no HTTP; the
dashboard delegate (:mod:`gaworld.apps.serious_game_api`) drives it.
"""

from __future__ import annotations

import copy
import difflib
import hashlib
import json
import math
import re
import secrets
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from gaworld.logging_setup import get_logger
from gaworld.research import game_casting, game_classics, game_negotiation, game_rules

_LOG = get_logger("gaworld.research.serious_game")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
GAMES_DIRNAME = "output/research/serious_games"

MAX_DESCRIPTION_CHARS = 8_000
MIN_ROLES, MAX_ROLES = 2, 8
MAX_ROUNDS = 10
DEFAULT_ROUNDS = 4
MAX_INDICATORS = 5
MAX_ACTION_CHARS = 600
#: Score scale used by the debrief: 1 (poor) … 5 (excellent).
SCORE_MAX = 5

SEAT_KINDS = ("agent", "human")
#: Session lifecycle. ``acting`` = the round is open; ``resolving`` and
#: ``debriefing`` = a model call is in flight; ``finished`` / ``failed`` are final.
STATUSES = ("acting", "resolving", "debriefing", "finished", "failed", "paused")

LLMFn = Callable[[str], str]


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _text(value: Any, limit: int = 1200) -> str:
    return str(value or "").strip()[:limit]


def _texts(value: Any, limit: int = 12, chars: int = 400) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [t for t in (_text(v, chars) for v in value) if t][:limit]


def _slug(value: Any, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9_]+", "_", str(value or "").strip().lower()).strip("_")
    return slug[:32] or fallback


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _num(value: Any, default: float) -> float:
    try:
        number = float(value)
        return number if math.isfinite(number) else default
    except (TypeError, ValueError, OverflowError):
        return default


def parse_json(raw: Any) -> dict[str, Any]:
    from gaworld.llm.parsing import first_json_object

    return first_json_object(raw)


def _prose(raw: str, limit: int) -> str:
    """Allow a plain-text reply but never reprint a structured reply with private fields."""
    return _text(raw, limit) if isinstance(raw, str) and "{" not in raw else ""


def _items(value: Any) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


# ---------------------------------------------------------------------------
# Design: description → spec
# ---------------------------------------------------------------------------

_SPEC_SCHEMA = """{
  "title": "游戏名",
  "summary": "一两句话：这个游戏在模拟什么",
  "learning_objectives": ["玩家玩完应该体会到/学到的东西"],
  "setting": "背景设定：时间、地点、局面、利害关系（200 字以内）",
  "roles": [
    {"id": "英文小写短标识", "name": "角色名", "public": "所有人都知道的身份与立场",
     "goal": "这个角色想达成的目标", "private": "只有该角色知道的信息、底线或约束",
     "suggested_player": "适合由怎样的人来扮演（年龄/职业/性格）"}
  ],
  "indicators": [
    {"id": "英文小写短标识", "name": "指标名", "initial": 50, "min": 0, "max": 100,
     "description": "这个数字代表什么"}
  ],
  "rounds": [
    {"title": "本轮标题", "event": "这一轮开始时发生的事", "prompt": "这一轮每个角色要做的决定",
     "options": ["可选的做法（可以为空数组，表示自由行动）"]}
  ],
  "scoring": [{"criterion": "评分维度", "description": "怎样算做得好"}],
  "debrief_questions": ["复盘时要讨论的问题"]
}"""


def design_prompt(description: str, *, rounds: int = 0, roles: int = 0) -> str:
    wants = []
    if rounds:
        wants.append(f"最多 {rounds} 轮")
    if roles:
        wants.append(f"正好 {roles} 个角色")
    shape = (
        ("；".join(wants) + "。")
        if wants
        else (f"轮数 2–{MAX_ROUNDS}（通常 {DEFAULT_ROUNDS} 轮），角色 {MIN_ROLES}–{MAX_ROLES} 个。")
    )
    return (
        "你是一位严肃游戏（serious game）设计师，擅长把社会议题做成角色扮演、多方博弈的桌面推演。\n"
        "下面是研究者对想要的游戏的描述。请把它设计成一个可以直接开玩的回合制游戏：\n"
        "- 每个角色有公开身份、自己的目标和只有自己知道的私密信息，目标之间要有真实的张力，不能有显然的最优解；\n"
        "- 每一轮所有角色同时行动，所以每轮的事件和决定要让每个角色都有事可做；\n"
        f"- 指标 0–{MAX_INDICATORS} 个，是主持人每轮根据大家的行动调整的公共数值；\n"
        "- 评分维度对应学习目标，复盘问题帮助玩家反思。\n"
        f"规模：{shape}\n"
        "参与者可能是真人，也可能是模拟城市里的居民智能体，文字要让普通人一读就懂。\n\n"
        f"【研究者的描述】\n{description}\n\n"
        "只输出一个 JSON 对象，不要任何解释，结构如下：\n"
        f"{_SPEC_SCHEMA}\n"
        '新版必须增加 "schema_version": 2 和 "game_type": "negotiation" 或 "scenario"。'
        "协商型回合只是预算，不预写危机、妥协、签约或和解的结局；第一轮事件给出初始问题即可。"
        '各角色增加 eligibility（[{"field":"job","op":"contains","value":"工程师"}]），'
        "preferences（同结构的软偏好）、required_facts（缺少证据须研究者补充的字段名）。"
        f"每项必须有 field、op、value；op 只能是 {', '.join(sorted(game_casting.OPS))}。"
        "in 的 value 必须是数组，gte/lte 用于数值上下界。没有必要条件时 eligibility 写 []，不要编造门槛。"
        "资格必须由议题必要性决定；不要把年龄当住房或业主资格，不推断未知事实。"
        '角色可增加 private_state（{"cost":{"value":10,"unit":"万元","source":"模型建议，待研究者确认"}}），'
        'private_facts（[{"id":"f1","text":"某条私有信息","disclosable":false}]），goal_public。'
        "指标增加 concept_id、definition_version、unit、direction、method；含义不同不得只换名当同一指标，"
        "不得预设公平与利润必然负相关。method 为 model_estimate 或 registered_rules。"
        '增加 negotiation: {"required_roles":["角色id"],"issues":["main"],"withdrawal_roles":["角色id"]}。'
        '可增加 rules: [{"id":"r1","actor":"角色id","intent":"accept","target":"indicator:指标id",'
        '"delta":1,"op":"add","source":"模型建议，待确认","once":true}]。'
        "私人目标、退出选项与风险可先写在private中，数值无依据时留空，不编造真实参数。"
        "学习目标和评分允许合理拒绝、延期、搁置与协商破裂，不以签约为默认优秀。"
        "\n输出要紧凑：roles 和 rounds 必须直接放在最外层对象，不要套在 game 或 spec 下。"
        "优先写全每个角色和回合，每个文本字段一两句。不要求额外机制的情景，"
        "不虚构数值收益或准入门槛：省略无依据的 private_state、rules 和资格条件，"
        "把尚待协商的岗位门槛写进回合议题，不要当作参与协商者本人的筛选条件。"
    )


def normalize_spec(data: dict[str, Any]) -> dict[str, Any]:
    """Validate a model's (or a user's) spec into the shape the game runs on.

    Raises ``ValueError`` only when the game would be unplayable — fewer than
    two roles or no rounds. Everything else is trimmed, clamped or defaulted.
    """
    if not isinstance(data, dict):
        raise ValueError("游戏设计不是一个 JSON 对象")

    roles: list[dict[str, Any]] = []
    seen: set[str] = set()
    raw_roles = data.get("roles") or []
    if isinstance(raw_roles, dict):  # {"role_id": {...}} — seen from some models
        raw_roles = [{"id": key, **value} for key, value in raw_roles.items() if isinstance(value, dict)]
    for index, raw in enumerate(raw_roles if isinstance(raw_roles, list) else []):
        name = (
            _text(raw.get("name") or raw.get("title") or raw.get("role"), 40) if isinstance(raw, dict) else ""
        )
        if not name:
            continue
        role_id = _slug(raw.get("id"), f"r{index + 1}")
        while role_id in seen:
            role_id = f"{role_id}_{index + 1}"
        seen.add(role_id)
        roles.append(
            {
                "id": role_id,
                "name": name,
                "public": _text(raw.get("public"), 400),
                "goal": _text(raw.get("goal"), 400),
                "private": _text(raw.get("private"), 600),
                "suggested_player": _text(raw.get("suggested_player"), 200),
            }
        )
    roles = roles[:MAX_ROLES]
    if len(roles) < MIN_ROLES:
        raise ValueError(f"游戏至少要有 {MIN_ROLES} 个角色")

    indicators: list[dict[str, Any]] = []
    for index, raw in enumerate(data.get("indicators") or []):
        if not isinstance(raw, dict) or not _text(raw.get("name")):
            continue
        low = _num(raw.get("min"), 0.0)
        high = _num(raw.get("max"), 100.0)
        if high <= low:
            low, high = 0.0, 100.0
        initial = min(high, max(low, _num(raw.get("initial"), (low + high) / 2)))
        indicators.append(
            {
                "id": _slug(raw.get("id"), f"i{index + 1}"),
                "name": _text(raw.get("name"), 30),
                "initial": initial,
                "min": low,
                "max": high,
                "description": _text(raw.get("description"), 200),
            }
        )
    indicators = indicators[:MAX_INDICATORS]

    rounds: list[dict[str, Any]] = []
    for index, raw in enumerate(data.get("rounds") or []):
        if not isinstance(raw, dict):
            continue
        event = _text(raw.get("event"), 800)
        prompt = _text(raw.get("prompt"), 400)
        if not event and not prompt:
            continue
        rounds.append(
            {
                "title": _text(raw.get("title"), 40) or f"第 {index + 1} 轮",
                "event": event,
                "prompt": prompt or "你这一轮怎么做？",
                "options": _texts(raw.get("options"), limit=11 if data.get("classic_id") else 6, chars=120),
            }
        )
    rounds = rounds[:MAX_ROUNDS]
    if not rounds:
        raise ValueError("游戏至少要有一轮")

    scoring = []
    for raw in data.get("scoring") or []:
        if isinstance(raw, dict) and _text(raw.get("criterion")):
            scoring.append(
                {
                    "criterion": _text(raw.get("criterion"), 40),
                    "description": _text(raw.get("description"), 200),
                }
            )
        elif isinstance(raw, str) and raw.strip():
            scoring.append({"criterion": _text(raw, 40), "description": ""})
    if not scoring:
        scoring = [{"criterion": "达成目标", "description": "离自己角色的目标有多近"}]

    result: dict[str, Any] = {
        "title": _text(data.get("title"), 80) or "未命名的严肃游戏",
        "summary": _text(data.get("summary"), 400),
        "learning_objectives": _texts(data.get("learning_objectives"), limit=8),
        "setting": _text(data.get("setting"), 1500),
        "roles": roles,
        "indicators": indicators,
        "rounds": rounds,
        "scoring": scoring[:6],
        "debrief_questions": _texts(data.get("debrief_questions"), limit=8),
    }
    version = int(data.get("schema_version", 1))
    if version not in (1, 2):
        raise ValueError("不支持的游戏设计版本")
    result["schema_version"] = version
    if version == 2:
        result["mechanism_version"] = "negotiation-2.0"
        result["game_type"] = str(data.get("game_type", "negotiation"))
        if result["game_type"] not in {"negotiation", "scenario"}:
            raise ValueError("游戏类型无效")
        valid_raw = [
            r
            for r in raw_roles
            if isinstance(r, dict) and _text(r.get("name") or r.get("title") or r.get("role"))
        ]
        raw_by_id = {r["id"]: raw for r, raw in zip(roles, valid_raw, strict=False)}
        for role in roles:
            raw = raw_by_id[role["id"]]
            for key in ("eligibility", "preferences"):
                role[key] = game_casting.validate_conditions(raw.get(key, []), path=f"{role['id']}.{key}")
            role["required_facts"] = _texts(raw.get("required_facts", []), chars=60)
            role["private_state"] = game_rules.private_state(raw.get("private_state", {}))
            role["goal_public"] = raw.get("goal_public") is True
            facts = raw.get("private_facts", [])
            if not isinstance(facts, list) or len(facts) > 20:
                raise ValueError("私密事实须为最多20项的列表")
            role["private_facts"] = []
            for fact in facts:
                if not isinstance(fact, dict) or not fact.get("id") or not fact.get("text"):
                    raise ValueError("私密事实需要id与内容")
                fact_id = _text(fact["id"], 40)
                if not fact_id or fact_id in {f["id"] for f in role["private_facts"]}:
                    raise ValueError("私密事实id为空或重复")
                role["private_facts"].append(
                    {
                        "id": fact_id,
                        "text": _text(fact["text"], 600),
                        "disclosable": fact.get("disclosable") is True,
                    }
                )
        ids = [i["id"] for i in indicators]
        if len(set(ids)) != len(ids):
            raise ValueError("指标id重复")
        raw_indicators = [
            i for i in data.get("indicators", []) if isinstance(i, dict) and _text(i.get("name"))
        ]
        for ind, raw in zip(indicators, raw_indicators, strict=False):
            for key, default in (
                ("concept_id", ""),
                ("definition_version", ""),
                ("unit", "points"),
                ("method", "model_estimate"),
                ("direction", "contextual"),
            ):
                ind[key] = _text(raw.get(key, default), 200)
            for key in ("initial", "min", "max"):
                game_rules.finite(raw.get(key, ind[key]))
        result["negotiation"] = game_negotiation.normalize_policy(data.get("negotiation", {}), roles)
        result["rules"] = game_rules.normalize_rules(data.get("rules", []), roles, indicators)
    if "classic_id" in data:
        result["classic_id"] = str(data["classic_id"])
        game_classics.validate_spec(result)
        result["mechanism_version"] = "classic-1.0"
        result["scoring"] = []
        for index, rnd in enumerate(rounds):
            rnd["active_roles"] = game_classics.active_roles(result, index)
        if matrix := game_classics.payoff_matrix(result["classic_id"]):
            result["payoff_matrix"] = matrix
    return result


def design_game(
    description: str,
    llm_fn: LLMFn,
    *,
    rounds: int = 0,
    roles: int = 0,
    provider: str = "",
) -> dict[str, Any]:
    """One model call: description → a saved game design."""
    description = _text(description, MAX_DESCRIPTION_CHARS)
    if not description:
        raise ValueError("先写一段游戏描述")
    rounds = max(0, min(MAX_ROUNDS, int(rounds or 0)))
    roles = 0 if not roles else max(MIN_ROLES, min(MAX_ROLES, int(roles)))
    prompt = design_prompt(description, rounds=rounds, roles=roles)
    spec: dict[str, Any] | None = None
    problem = ""
    # One retry: a long JSON answer goes wrong now and then (cut short, a
    # section renamed), and a second sample usually does not.
    for _attempt in range(2):
        raw = llm_fn(
            prompt
            if not problem
            else f"{prompt}\n\n上一次的输出不能用：{problem}。请简短、完整地重新输出最外层设计。"
        )
        # A complete nested role card is not a design if the outer JSON was truncated.
        try:
            payload, _ = json.JSONDecoder().raw_decode(raw[raw.index("{") :])
        except (ValueError, AttributeError):
            problem = "没有返回完整的顶层 JSON 设计（请缩短各字段并闭合整个对象）"
            continue
        if "roles" not in payload and "rounds" not in payload:
            wrapped = [payload[k] for k in ("game", "spec") if isinstance(payload.get(k), dict)]
            if len(wrapped) == 1 and {"roles", "rounds"} <= wrapped[0].keys():
                payload = wrapped[0]
        if "roles" not in payload:
            problem = "顶层缺少 roles 角色列表"
            continue
        if "classic_id" in payload:
            problem = "经典博弈只可从固定模板创建，请省略 classic_id"
            continue
        try:
            spec = normalize_spec({**payload, "schema_version": 2})
            break
        except ValueError as exc:
            problem = str(exc)
    if spec is None:
        raise ValueError(f"模型两次都没给出能玩的设计（{problem}），换个模型或再试一次")
    game = {
        "id": _new_id("sg"),
        "description": description,
        "provider": provider,
        "created_at": time.time(),
        "spec": spec,
    }
    save_game(game)
    return game


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------


def _new_id(prefix: str) -> str:
    return f"{prefix}-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"


def new_session(
    game: dict[str, Any],
    seats: list[dict[str, Any]],
    *,
    city: str = "",
    provider: str = "",
    persona_fn: Callable[[str, int | None], dict[str, Any]] | None = None,
    seed: int = 0,
    casting_mode: str = "matched",
    assumptions: dict[str, Any] | None = None,
    step_mode: bool = False,
    population: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Seat every role and open round one. No model call.

    *seats* is ``[{"role_id", "kind": "agent"|"human", "agent_id"?, "player_name"?}]``;
    a role missing from it is seated with a random resident. *persona_fn*
    resolves ``(city, agent_id or None)`` to a persona card and is injected
    so tests need no city bundle.
    """
    spec = copy.deepcopy(game["spec"])
    if spec.get("classic_id"):
        game_classics.validate_spec(spec)
    by_role = {str(s.get("role_id") or ""): s for s in seats if isinstance(s, dict)}
    matches = {}
    if spec.get("schema_version", 1) >= 2 and persona_fn is None:
        agent_roles = [r for r in spec["roles"] if by_role.get(r["id"], {}).get("kind", "agent") == "agent"]
        if agent_roles:
            if population is None:
                from gaworld.interview.roster import recruitment_population

                population = recruitment_population(city)
            selected = {
                rid: int(s["agent_id"])
                for rid, s in by_role.items()
                if s.get("kind", "agent") == "agent" and s.get("agent_id") not in (None, "")
            }
            matches = {
                m["role_id"]: m
                for m in game_casting.match_roles(
                    agent_roles,
                    population,
                    seed=seed,
                    selected=selected,
                    mode=casting_mode,
                    assumptions=assumptions,
                )
            }
    taken: set[int] = set()
    seated: list[dict[str, Any]] = []
    for role in spec["roles"]:
        wanted = by_role.get(role["id"], {})
        kind = str(wanted.get("kind") or "agent")
        if kind not in SEAT_KINDS:
            raise ValueError(f"座位类型只能是 agent 或 human：{kind}")
        seat: dict[str, Any] = {"role_id": role["id"], "kind": kind, "token": secrets.token_urlsafe(9)}
        if kind == "human":
            seat["player_name"] = _text(wanted.get("player_name"), 30) or f"玩家·{role['name']}"
        else:
            raw_agent = wanted.get("agent_id")
            agent_id = int(raw_agent) if raw_agent not in (None, "") else None
            match = matches.get(role["id"])
            if match:
                agent_id = match["agent_id"]
                seat["casting"] = match
            if persona_fn is None:
                persona = resident_persona(city, agent_id, taken=taken)
            else:
                persona = persona_fn(city, agent_id)
            if persona.get("agent_id") is not None:
                if int(persona["agent_id"]) in taken and (persona_fn is None or agent_id is not None):
                    raise ValueError("同一居民不能重复入座")
                taken.add(int(persona["agent_id"]))
            seat["persona"] = persona
            seat["player_name"] = str(persona.get("name") or role["name"])
        seated.append(seat)

    session = {
        "id": _new_id("sgs"),
        "game_id": game["id"],
        "title": spec["title"],
        "city": str(city or ""),
        "provider": str(provider or ""),
        "spec": spec,
        "seats": seated,
        "indicators": {ind["id"]: ind["initial"] for ind in spec["indicators"]},
        "round_index": 0,
        "actions": {},
        "rounds": [],
        "debrief": None,
        "status": "acting",
        "error": "",
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    if spec.get("schema_version", 1) >= 2:
        session.update(
            schema_version=2,
            mechanism_version=spec["mechanism_version"],
            seed=int(seed),
            casting_mode=casting_mode,
            assumptions=copy.deepcopy(assumptions or {}),
            step_mode=bool(step_mode),
            pause_requested=False,
            proposals={},
            outcome={"kind": "ongoing", "agreements": [], "unresolved_issues": []},
            private_state={r["id"]: copy.deepcopy(r["private_state"]) for r in spec["roles"]},
            disclosed_facts={},
            intervention_queue=[],
            interventions=[],
            applied_rules=[],
        )
        session["frozen_input"] = copy.deepcopy(
            {
                "spec": spec,
                "seats": [{k: v for k, v in seat.items() if k != "token"} for seat in seated],
                "seed": seed,
                "city": city,
                "casting_mode": casting_mode,
                "assumptions": assumptions or {},
            }
        )
        session["input_hash"] = hashlib.sha256(
            json.dumps(session["frozen_input"], sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
    return session


def resident_persona(city: str, agent_id: int | None, *, taken: set[int]) -> dict[str, Any]:
    """A resident's persona card; ``agent_id=None`` picks one not yet seated."""
    import random

    from gaworld.interview.roster import load_population
    from gaworld.persona.card import load_persona

    if agent_id is None:
        people = [p for p in load_population(city) if int(p["id"]) not in taken]
        if not people:
            raise ValueError(f"城市 {city or '默认世界'} 里没有可用的居民")
        agent_id = int(random.choice(people)["id"])
    return load_persona(city, int(agent_id))


def role_of(session: dict[str, Any], role_id: str) -> dict[str, Any]:
    for role in session["spec"]["roles"]:
        if role["id"] == role_id:
            return role
    raise KeyError(role_id)


def seat_by_token(session: dict[str, Any], token: str) -> dict[str, Any] | None:
    for seat in session["seats"]:
        if token and seat["token"] == token:
            return seat
    return None


def current_round(session: dict[str, Any]) -> dict[str, Any] | None:
    rounds = session["spec"]["rounds"]
    index = session["round_index"]
    if not 0 <= index < len(rounds):
        return None
    if session["spec"].get("classic_id"):
        rnd = {**rounds[index], "options": game_classics.round_options(session)}
        if index and len(rnd["active_roles"]) == 1:
            # Responders must see the actual offer on their decision card.
            rnd["event"] = session["rounds"][index - 1]["narration"]
        return rnd
    if session.get("schema_version") == 2 and session["spec"].get("game_type") == "negotiation":
        return {
            "title": f"第 {index + 1} 轮 · 议题协商",
            "event": rounds[0]["event"] if index == 0 else "根据已经公开的行动和提案继续协商。",
            "prompt": "回应未解决问题或提出具体条件；也可维持立场、拒绝、延期、搁置或退出。",
            "options": [],
        }
    return rounds[index]


def pending_seats(session: dict[str, Any], kind: str | None = None) -> list[dict[str, Any]]:
    """Seats that have not acted in the open round."""
    if session["status"] != "acting":
        return []
    spec = session.get("spec", {})
    active = game_classics.active_roles(spec, session["round_index"]) if spec.get("classic_id") else None
    return [
        seat
        for seat in session["seats"]
        if (active is None or seat["role_id"] in active)
        and seat["role_id"] not in session["actions"]
        and (kind is None or seat["kind"] == kind)
    ]


def record_action(
    session: dict[str, Any],
    role_id: str,
    action: str,
    *,
    choice: str = "",
    thought: str = "",
    decision: dict[str, Any] | None = None,
    skipped: bool = False,
) -> None:
    if session["status"] != "acting":
        raise ValueError("这一轮已经结束，等下一轮开始")
    if role_id in session["actions"]:
        raise ValueError("这一轮你已经行动过了")
    role_of(session, role_id)
    if role_id not in {seat["role_id"] for seat in session["seats"]}:
        raise ValueError("角色尚未入座")
    clean_decision = None
    if session["spec"].get("classic_id"):
        rnd = current_round(session) or {}
        if role_id not in rnd.get("active_roles", []):
            raise ValueError("本轮无需该角色行动")
        if not skipped and choice not in rnd["options"]:
            raise ValueError("请从本轮选项中选择一项")
        # No side messages or free-form promises in a fixed-choice game.
        action = "（本轮未行动）" if skipped else ""
        choice = "" if skipped else choice
        thought = ""
    elif not skipped and session.get("schema_version") == 2:
        clean_decision = game_negotiation.decision(decision, session, role_id)
    action = _text(action, MAX_ACTION_CHARS)
    if not action and not choice:
        raise ValueError("写下你这一轮的行动")
    session["actions"][role_id] = {
        "action": action,
        "choice": _text(choice, 120),
        "thought": _text(thought, 300),
        "at": time.time(),
    }
    if skipped:
        session["actions"][role_id]["skipped"] = True
    if clean_decision is not None:
        session["actions"][role_id]["decision"] = clean_decision
        previous = [r["actions"][role_id]["action"] for r in session["rounds"] if role_id in r["actions"]][
            -2:
        ]
        session["actions"][role_id]["repeated_action"] = any(
            difflib.SequenceMatcher(None, old, action).ratio() >= 0.92 for old in previous
        )
    session["updated_at"] = time.time()


# ---------------------------------------------------------------------------
# Prompts for play
# ---------------------------------------------------------------------------


def _indicator_sources(spec: dict[str, Any]) -> dict[str, str]:
    targets = {rule["target"] for rule in spec.get("rules", [])}
    return {
        ind["id"]: (
            "registered_rules"
            if ind.get("method") == "registered_rules" or f"indicator:{ind['id']}" in targets
            else "model_estimate"
        )
        for ind in spec["indicators"]
    }


def _indicator_lines(session: dict[str, Any]) -> str:
    rows = []
    sources = _indicator_sources(session["spec"])
    for ind in session["spec"]["indicators"]:
        value = session["indicators"].get(ind["id"], ind["initial"])
        rows.append(
            f"- {ind['name']}（{ind['id']}，{sources[ind['id']]}）：{value:g} {ind.get('unit', '')}"
            f"（{ind['min']:g}–{ind['max']:g}）{ind['description']}"
        )
    return "\n".join(rows) or "（本游戏没有公共指标）"


def _choice_counts(session: dict[str, Any]) -> dict[str, int]:
    """Count exact recorded choices. A non-response or free text is not a vote."""
    options = (current_round(session) or {}).get("options", [])
    choices = [move.get("choice") for move in session["actions"].values()]
    return {option: choices.count(option) for option in options}


def _move_text(move: dict[str, Any]) -> str:
    return (f"【{move['choice']}】" if move.get("choice") else "") + move["action"]


def _moves(session: dict[str, Any], actions: dict[str, Any]) -> str:
    """Share only public action fields, never the model's raw response or private notes."""
    lines = []
    for role in session["spec"]["roles"]:
        move = actions.get(role["id"])
        if move:
            text = f"- {role['name']}（role_id={role['id']}）：{_move_text(move)}"
            if move.get("decision"):
                text += " · " + json.dumps(move["decision"], ensure_ascii=False)
            lines.append(text)
    return "\n".join(lines)


def _round_title(record: dict[str, Any]) -> str:
    number = f"第{record['index'] + 1}轮"
    title = record["title"]
    return title if title.replace(" ", "").startswith(number) else f"{number} · {title}"


def _history(session: dict[str, Any], *, limit: int = 6) -> str:
    if not session["rounds"]:
        return "（这是第一轮，之前还没有发生什么）"
    blocks = []
    for record in session["rounds"][-limit:]:
        moves = _moves(session, record["actions"])
        blocks.append(f"【{_round_title(record)}】{record['event']}\n{moves}")
        if record.get("choice_counts"):
            blocks.append("选项计数：" + json.dumps(record["choice_counts"], ensure_ascii=False))
        if record.get("decision_errors"):
            blocks.append("未生效的决定：" + json.dumps(record["decision_errors"], ensure_ascii=False))
        blocks.append("结果：" + record["narration"])
        if record.get("indicator_changes"):
            blocks.append("指标变化：" + json.dumps(record["indicator_changes"], ensure_ascii=False))
    return "\n".join(blocks)


def _roster(session: dict[str, Any]) -> str:
    return "\n".join(
        f"- {r['name']}（role_id={r['id']}）：{r['public']}"
        + (f"；目标：{r['goal']}" if r.get("goal_public") else "")
        for r in session["spec"]["roles"]
    )


def _public_context(session: dict[str, Any], *, resolving: bool = False) -> str:
    """Only public evidence may enter the two calls whose output is shared by all seats."""
    if session.get("schema_version") != 2:
        return ""
    result = game_negotiation.preview(session) if resolving else session
    events = [
        {"round": e["applied_round"] + 1, "text": e["text"], "indicator_changes": e["indicator_changes"]}
        for e in session["interventions"]
        if e["visibility"] == "public"
    ]
    facts = [
        {"round": f["round"] + 1, "role_id": f["role_id"], "text": f["text"]}
        for f in result["disclosed_facts"].values()
    ]
    lines = [
        "【已生效的公共干预】" + json.dumps(events, ensure_ascii=False),
        "【已披露事实】" + json.dumps(facts, ensure_ascii=False),
        "只根据公开行动与证据叙述。不得代替角色决策，不得虚构私人收益。",
        "registered_rules 由登记规则计算，model_estimate 是模型估计。指标没有预设的负相关，未受影响的指标保持不变。",
    ]
    if session["spec"]["game_type"] == "negotiation":
        lines.extend(
            [
                "【协商规则】" + json.dumps(session["spec"]["negotiation"], ensure_ascii=False),
                "【提案及签署】" + json.dumps(result["proposals"], ensure_ascii=False),
                "【未生效的决定】" + json.dumps(result.get("decision_errors", []), ensure_ascii=False),
                "【代码判定的协商结果】" + json.dumps(result["outcome"], ensure_ascii=False),
                "以代码判定为准，不得改判。合理拒绝、延期或退出也可能体现良好决策，不以签约率评价优劣。",
            ]
        )
    else:
        lines.append("这是按情景推进的游戏，请根据实际完成的回合和学习目标评价行动。")
    return "\n".join(lines) + "\n"


def _decision_context(session: dict[str, Any], seat: dict[str, Any]) -> str:
    if session.get("schema_version") != 2:
        return ""
    from gaworld.research.game_interventions import visible

    rid = seat["role_id"]
    role = role_of(session, rid)
    previous = [r["actions"][rid]["action"] for r in session["rounds"] if rid in r["actions"]][-3:]
    events = visible(session["interventions"], rid)
    lines = [
        f"【决策要求】你的 role_id={rid}。回应具体对象和问题，避免重复肢体描写。人格口吻不改变角色职责。",
        "不要擅自公开私密卡。仅可主动披露 disclosable 为 true 的事实，选择披露时列出相应 id 和理由。",
        "【你近期的发言】" + json.dumps(previous, ensure_ascii=False),
        "【仅你的收益、风险与事实】"
        + json.dumps(
            {"state": session["private_state"][rid], "facts": role["private_facts"]}, ensure_ascii=False
        ),
        "【已披露事实】" + json.dumps(session["disclosed_facts"], ensure_ascii=False),
        "【你可见的干预】"
        + json.dumps(
            [{k: v for k, v in e.items() if k not in {"seat", "role"}} for e in events], ensure_ascii=False
        ),
    ]
    if session["spec"]["game_type"] == "negotiation":
        lines.extend(
            [
                "允许维持立场、拒绝、延期、搁置或退出。不要因最后一轮而迎合和解。",
                "【上轮未生效的决定】" + json.dumps(session.get("decision_errors", []), ensure_ascii=False),
                "【当前提案及签署】" + json.dumps(session["proposals"], ensure_ascii=False),
            ]
        )
    return "\n".join(lines)


def _decision_schema(session: dict[str, Any]) -> str:
    if session["spec"]["game_type"] != "negotiation":
        return '\n可在同一 JSON 中增加 "decision": {"target_role_id":"回应对象id，可空", "disclose_fact_ids":[]}。'
    policy = session["spec"]["negotiation"]
    return (
        '\n在同一JSON中增加 "decision": {"intent": "propose|accept|reject|ask|respond|maintain|defer|shelve|withdraw", '
        '"target_role_id": "回应对象id，可空", "proposal_id": "提案id", "proposal_version": 1, '
        '"issue": "议题id", "terms": "具体条款", "disclose_fact_ids": []}。'
        "提案需唯一id（1至40个英文字母、数字、下划线或连字符）、issue和terms；只可修改自己的提案。"
        "接受或拒绝需已公开提案的当前版本，修改条款会清除旧签署。"
        f"必需签署方为{json.dumps(policy['required_roles'])}，每方都要明确 accept 同一版本，"
        "包括属于必需签署方的提案人本人。仅提案、口头同意或保持立场不会新增签署。"
        f"可退出角色为{json.dumps(policy['withdrawal_roles'])}。"
        f"登记议题为{json.dumps(policy['issues'], ensure_ascii=False)}，各议题都达成才算全部解决。"
        "没有登记议题时使用 main。"
    )


def agent_prompt(session: dict[str, Any], seat: dict[str, Any]) -> str:
    from gaworld.persona.card import persona_block

    spec = session["spec"]
    role = role_of(session, seat["role_id"])
    rnd = current_round(session) or {}
    options = rnd.get("options") or []
    if spec.get("classic_id"):
        return (
            f"{persona_block(seat.get('persona') or {})}\n"
            f"你是「{spec['title']}」中的{role['name']}。{role['public']}\n"
            f"{spec['setting']}\n{role['goal']}\n"
            f"【累计收益】\n{_indicator_lines(session)}\n"
            f"【已结束的轮次】\n{_history(session)}\n"
            f"【{rnd['title']}】{rnd['event']}\n{rnd['prompt']}\n"
            f"可选项为 {json.dumps(options, ensure_ascii=False)}。根据你自己的判断，只选一项。"
            '只输出 JSON 对象 {"choice":"在此原样填写所选项"}。'
        )
    option_text = (
        "可选的做法（choice 原样填写一个完整选项，留空不计票，在行动里补充理由）：\n"
        + "\n".join(f"- {o}" for o in options)
        + "\n"
        if options
        else ""
    )
    return (
        f"{persona_block(seat.get('persona') or {})}\n\n"
        f"你现在在参加一个叫「{spec['title']}」的情景推演，你扮演的角色是【{role['name']}】。"
        "用你自己的性格、经历和说话方式来演这个角色——你会怎么做就怎么做，不要演成教科书里的标准答案。\n\n"
        f"{_decision_context(session, seat)}\n"
        f"【背景】{spec['setting']}\n\n"
        f"【在场的角色】\n{_roster(session)}\n\n"
        f"【你的角色】{role['public']}\n【你的目标】{role['goal']}\n"
        f"【只有你知道的】{role['private'] or '无'}\n\n"
        f"【当前局面】\n{_indicator_lines(session)}\n\n"
        f"【之前发生的事】\n{_history(session)}\n\n"
        f"【{rnd.get('title', '')}】{rnd.get('event', '')}\n{rnd.get('prompt', '')}\n{option_text}\n"
        "所有角色这一轮同时行动，你看不到别人这轮怎么做。用第一人称写你的行动或发言，具体、不超过 120 字。\n"
        "只输出一个 JSON 对象：\n"
        '{"choice": "选了哪个做法（没有选项就留空）", "action": "你做了什么、说了什么", '
        '"thought": "一句心里话，不会公开"}'
        + (_decision_schema(session) if session.get("schema_version") == 2 else "")
    )


def parse_agent_action(raw: str, options: list[str], *, exact_choice: bool = False) -> dict[str, Any]:
    payload = parse_json(raw)
    action = _text(payload["action"], MAX_ACTION_CHARS) if isinstance(payload.get("action"), str) else ""
    choice = payload["choice"].strip() if isinstance(payload.get("choice"), str) else ""
    thought = _text(payload.get("thought"), 300) if payload else ""
    if options and choice and choice not in options:
        if exact_choice:
            # Never turn a partial label or a negation into a vote for that option.
            action = _text(f"{action} {choice}", MAX_ACTION_CHARS)
            choice = ""
        else:
            choice = next((o for o in options if choice in o or o in choice), choice)
    choice = choice[:120]
    if not action and not choice:
        action = _prose(raw, MAX_ACTION_CHARS) or "（没有行动）"
    result: dict[str, Any] = {"action": action, "choice": choice, "thought": thought}
    if isinstance(payload.get("decision"), dict):
        result["decision"] = payload["decision"]
    return result


def resolve_prompt(session: dict[str, Any]) -> str:
    spec = session["spec"]
    rnd = current_round(session) or {}
    moves = _moves(session, session["actions"])
    if counts := _choice_counts(session):
        moves += "\n【选项计数】" + json.dumps(counts, ensure_ascii=False) + "，未选项的发言不计票。"
    sources = _indicator_sources(spec)
    ind_schema = ", ".join(
        f'"{key}": 变化量' for key, source in sources.items() if source == "model_estimate"
    )
    role_schema = ", ".join(f'"{r["id"]}": "对该角色的影响"' for r in spec["roles"])
    return (
        f"你是情景推演「{spec['title']}」的主持人，要公正、具体地裁定这一轮的结果。\n\n"
        f"【背景】{spec['setting']}\n\n"
        f"【角色】\n{_roster(session)}\n\n"
        f"【当前指标】\n{_indicator_lines(session)}\n\n"
        f"【之前的回合】\n{_history(session)}\n\n"
        f"【本轮：{rnd.get('title', '')}】{rnd.get('event', '')}\n{rnd.get('prompt', '')}\n"
        f"【本轮各角色的行动】（同时发生）\n{moves}\n\n"
        + _public_context(session, resolving=True)
        + "根据这些行动的合理后果裁定：发生了什么、各方得失、指标怎么变（变化量为正数或负数，"
        "不要让指标越界；行动没有触及的指标保持 0）。叙述 150 字以内，像新闻简报一样具体。\n"
        "只输出一个 JSON 对象：\n"
        f'{{"narration": "本轮结果", "indicator_changes": {{{ind_schema}}}, "role_outcomes": {{{role_schema}}}}}'
    )


def apply_resolution(session: dict[str, Any], raw: str) -> dict[str, Any]:
    """Close the round using the fixed payoff rules or the facilitator's ruling."""
    spec = session["spec"]
    rnd = current_round(session) or {"title": ""}
    before_values = dict(session["indicators"])
    sources = _indicator_sources(spec)
    rule_audit = []
    result = None
    end_early = False
    if spec.get("classic_id"):
        if session["status"] not in {"acting", "resolving"} or set(session["actions"]) != set(
            rnd.get("active_roles", [])
        ):
            raise ValueError("本轮行动尚不完整，无法结算")
        result = game_classics.settle(session)
        payload = {"narration": result["narration"]}
        # With no first move there is nothing to respond to. In simultaneous
        # games an invalid round does not cancel the remaining rounds.
        end_early = result.get("terminal", False) or (
            not result["valid"]
            and session["round_index"] == 0
            and spec["classic_id"] in {"ultimatum", "trust"}
        )
        if end_early or session["round_index"] + 1 == len(spec["rounds"]):
            incomplete = not result["valid"] or any(
                not r["classic_result"]["valid"] for r in session["rounds"]
            )
            session["outcome"]["kind"] = "partial" if incomplete else "completed"
    else:
        payload = parse_json(raw)
    if result is None and session.get("schema_version") == 2:
        game_negotiation.settle(session)
        # Stale signatures and colliding proposals do not trigger registered payoffs.
        invalid = {error["role_id"] for error in session["decision_errors"]}
        valid = {rid: move for rid, move in session["actions"].items() if rid not in invalid}
        rule_audit = game_rules.apply_rules({**session, "actions": valid})
    changes: dict[str, float] = {}
    raw_changes = _dict(payload.get("indicator_changes"))
    for ind in spec["indicators"]:
        delta = _num(raw_changes.get(ind["id"]), 0.0)
        before = before_values.get(ind["id"], ind["initial"])
        if result is not None:
            delta = result["payoffs"][ind["id"]]
        elif sources[ind["id"]] == "registered_rules":
            delta = session["indicators"][ind["id"]] - before
        after = min(ind["max"], max(ind["min"], before + delta))
        changes[ind["id"]] = round(after - before, 2)
        session["indicators"][ind["id"]] = round(after, 2)
    outcomes_raw = _dict(payload.get("role_outcomes"))
    record = {
        "index": session["round_index"],
        "title": rnd["title"],
        "event": rnd.get("event", ""),
        "actions": dict(session["actions"]),
        "narration": _text(payload.get("narration"), 1200) or _prose(raw, 600) or "（主持人没有给出裁定）",
        "indicator_changes": changes,
        "indicators_after": dict(session["indicators"]),
        "role_outcomes": {r["id"]: _text(outcomes_raw.get(r["id"]), 300) for r in spec["roles"]},
    }
    if counts := _choice_counts(session):
        record["choice_counts"] = counts
    if result is not None:
        record["classic_result"] = result
    if session.get("schema_version") == 2:
        record["rule_audit"] = rule_audit
        record["decision_errors"] = copy.deepcopy(session.get("decision_errors", []))
        record["outcome"] = copy.deepcopy(session["outcome"])
        record["proposals"] = copy.deepcopy(session["proposals"])
        record["indicator_sources"] = sources
    session["rounds"].append(record)
    session["actions"] = {}
    session["round_index"] += 1
    session["status"] = "acting" if session["round_index"] < len(spec["rounds"]) else "debriefing"
    if session.get("schema_version") == 2:
        kind = session["outcome"]["kind"]
        if end_early or kind in {"agreement", "breakdown", "shelved"}:
            session["status"] = "debriefing"
        elif kind == "deferred":
            session["status"] = "paused"
        elif session["status"] == "acting":
            if session["step_mode"] or session["pause_requested"]:
                session["status"] = "paused"
            else:
                from gaworld.research.game_interventions import apply_queued

                apply_queued(session)
    session["updated_at"] = time.time()
    return record


def debrief_prompt(session: dict[str, Any]) -> str:
    spec = session["spec"]
    seats = {s["role_id"]: s for s in session["seats"]}
    players = "\n".join(
        f"- {r['name']}（role_id={r['id']}，{'真人' if seats[r['id']]['kind'] == 'human' else '居民'}·"
        f"{seats[r['id']]['player_name']}）" + (f"：目标是{r['goal']}" if r.get("goal_public") else "")
        for r in spec["roles"]
    )
    criteria = "\n".join(f"- {c['criterion']}：{c['description']}" for c in spec["scoring"])
    score_schema = ", ".join(f'"{c["criterion"]}": 1到{SCORE_MAX}的整数' for c in spec["scoring"])
    return (
        f"情景推演「{spec['title']}」结束了，你是复盘引导师。\n\n"
        f"【背景】{spec['setting']}\n\n【学习目标】\n"
        + "\n".join(f"- {o}" for o in spec["learning_objectives"])
        + f"\n\n【参与者】\n{players}\n\n【全部回合】\n{_history(session, limit=len(session['rounds']))}\n\n"
        f"【最终指标】\n{_indicator_lines(session)}\n\n【评分维度】\n{criteria}\n\n"
        + _public_context(session)
        + "请按参与者的 role_id 每人只列一行，按维度打分并引用具体轮次和公开行动说明依据。"
        "证据不足的维度填写 null，不能用最低分代替。\n"
        "逐条评估学习目标是否达成，回答复盘问题，最后给出研究者可以带走的洞见。\n"
        "复盘问题：\n" + "\n".join(f"- {q}" for q in spec["debrief_questions"]) + "\n\n"
        "只输出一个 JSON 对象：\n"
        '{"summary": "整局一段话总结", '
        f'"scores": [{{"role_id": "角色id", "scores": {{{score_schema}}}, "comment": "依据"}}], '
        '"objectives": [{"objective": "学习目标", "met": "yes|partly|no", "evidence": "依据"}], '
        '"answers": [{"question": "复盘问题", "answer": "回答"}], '
        '"insights": ["洞见"]}'
    )


def _score(value: Any) -> int | None:
    number = _num(value, math.nan)
    if isinstance(value, bool) or not math.isfinite(number):
        return None
    return min(SCORE_MAX, max(1, round(number)))


def apply_debrief(session: dict[str, Any], raw: str) -> dict[str, Any]:
    if session["spec"].get("classic_id"):
        debrief = {
            "scores": [],
            "insights": [],
            "answers": [],
            "objectives": [],
            **game_classics.debrief(session),
        }
    else:
        debrief = _model_debrief(session, raw)
    session["debrief"] = debrief
    session["status"] = "finished"
    session["updated_at"] = time.time()
    return debrief


def _model_debrief(session: dict[str, Any], raw: str) -> dict[str, Any]:
    payload = parse_json(raw)
    spec = session["spec"]
    criteria = [c["criterion"] for c in spec["scoring"]]
    rows: dict[str, dict[str, Any]] = {}
    for item in _items(payload.get("scores")):
        if isinstance(item.get("role_id"), str):
            rows.setdefault(item["role_id"], item)
    scores = []
    for role in spec["roles"]:
        row = rows.get(role["id"], {})
        raw_scores = _dict(row.get("scores"))
        values = {c: _score(raw_scores.get(c)) for c in criteria}
        present = [v for v in values.values() if v is not None]
        scores.append(
            {
                "role_id": role["id"],
                "scores": values,
                "total": sum(present) if len(present) == len(criteria) else None,
                "comment": _text(row.get("comment"), 400),
            }
        )
    objectives = [
        {
            "objective": _text(o.get("objective"), 200),
            "met": o.get("met") if o.get("met") in ("yes", "partly", "no") else "partly",
            "evidence": _text(o.get("evidence"), 400),
        }
        for o in _items(payload.get("objectives"))
        if _text(o.get("objective"))
    ]
    answers = [
        {"question": _text(a.get("question"), 200), "answer": _text(a.get("answer"), 800)}
        for a in _items(payload.get("answers"))
        if _text(a.get("answer"))
    ]
    return {
        "summary": _text(payload.get("summary"), 1500) or _prose(raw, 800),
        "scores": scores,
        "objectives": objectives,
        "answers": answers,
        "insights": _texts(payload.get("insights"), limit=8, chars=400),
    }


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------


def public_view(session: dict[str, Any], *, seat_token: str = "", host: bool = False) -> dict[str, Any]:
    """The session as one viewer may see it.

    Every viewer sees the public side: the setting, the public role cards,
    the closed rounds, the indicators, who still has to act. A seat token adds
    that seat's private brief; the host (the researcher's own panel) sees all
    private briefs, the agents' unspoken thoughts and the seat tokens it needs
    to hand out join links. Only the host sees all moves in the open round.
    Players see one another's moves after the round closes.
    """
    spec = session["spec"]
    me = seat_by_token(session, seat_token)
    pending = {s["role_id"] for s in pending_seats(session)}
    roles = []
    for role in spec["roles"]:
        card = {k: role[k] for k in ("id", "name", "public", "suggested_player")}
        if host or (me and me["role_id"] == role["id"]):
            card["goal"] = role["goal"]
            card["private"] = role["private"]
            if session.get("schema_version") == 2:
                card["private_state"] = copy.deepcopy(session["private_state"][role["id"]])
                card["private_facts"] = copy.deepcopy(role["private_facts"])
        elif role.get("goal_public"):
            card["goal"] = role["goal"]
        roles.append(card)
    seats = []
    for seat in session["seats"]:
        entry: dict[str, Any] = {
            "role_id": seat["role_id"],
            "kind": seat["kind"],
            "player_name": seat["player_name"],
            "acted": seat["role_id"] not in pending,
        }
        persona = seat.get("persona") or {}
        if persona:
            entry["agent"] = {k: persona.get(k) for k in ("agent_id", "name", "age", "gender", "job")}
        if host:
            entry["token"] = seat["token"]
            if "casting" in seat:
                entry["casting"] = copy.deepcopy(seat["casting"])
        seats.append(entry)
    rounds = []
    for record in session["rounds"]:
        record_view = dict(record)
        record_view["actions"] = {
            rid: (move if host else {k: v for k, v in move.items() if k not in {"thought", "diagnostics"}})
            for rid, move in record["actions"].items()
        }
        if session.get("schema_version") == 2 and not host:
            record_view["role_outcomes"] = {
                rid: text
                for rid, text in record.get("role_outcomes", {}).items()
                if me and rid == me["role_id"]
            }
            record_view["rule_audit"] = [
                a
                for a in record.get("rule_audit", [])
                if a["target"].startswith("indicator:") and not a.get("from")
            ]
        rounds.append(record_view)
    view: dict[str, Any] = {
        "id": session["id"],
        "game_id": session["game_id"],
        "title": session["title"],
        "city": session["city"],
        "status": session["status"],
        "error": session.get("error", ""),
        "summary": spec["summary"],
        "setting": spec["setting"],
        "learning_objectives": spec["learning_objectives"],
        "scoring": spec["scoring"],
        "indicator_defs": spec["indicators"],
        "indicators": dict(session["indicators"]),
        "roles": roles,
        "seats": seats,
        "round_index": session["round_index"],
        "round_count": len(spec["rounds"]),
        "current_round": current_round(session) if session["status"] == "acting" else None,
        "rounds": rounds,
        "debrief": session["debrief"],
        "created_at": session["created_at"],
        "updated_at": session["updated_at"],
        "host": host,
    }
    if session.get("schema_version") == 2:
        from gaworld.research.game_interventions import visible

        rid = me["role_id"] if me else ""
        sources = _indicator_sources(spec)
        view.update(
            schema_version=2,
            indicator_defs=[{**ind, "method": sources[ind["id"]]} for ind in spec["indicators"]],
            game_type=spec["game_type"],
            mechanism_version=session["mechanism_version"],
            casting_mode=session["casting_mode"],
            seed=session["seed"],
            input_hash=session["input_hash"],
            proposals=copy.deepcopy(session["proposals"]),
            outcome=copy.deepcopy(session["outcome"]),
            disclosed_facts=copy.deepcopy(session["disclosed_facts"]),
            interventions=visible(session["interventions"], rid, host=host),
            step_mode=session["step_mode"],
            pause_requested=session["pause_requested"],
            negotiation=copy.deepcopy(spec["negotiation"]),
        )
        # Roles/seats inside intervention records contain new-seat secrets. Never return them wholesale.
        for event in view["interventions"]:
            event.pop("seat", None)
            event.pop("role", None)
        if host:
            view["intervention_queue"] = [
                {k: v for k, v in e.items() if k not in {"seat", "role"}}
                for e in session["intervention_queue"]
            ]
    if me is not None:
        view["me"] = {
            "role_id": me["role_id"],
            "player_name": me["player_name"],
            "kind": me["kind"],
            "acted": me["role_id"] not in pending,
            "my_action": session["actions"].get(me["role_id"]),
        }
    if host:
        view["open_actions"] = dict(session["actions"])
    if spec.get("classic_id"):
        view["classic_id"] = spec["classic_id"]
        if "payoff_matrix" in spec:
            view["payoff_matrix"] = copy.deepcopy(spec["payoff_matrix"])
        active = (view["current_round"] or {}).get("active_roles", [])
        for entry in seats:
            entry["active"] = entry["role_id"] in active
            entry["acted"] = entry["role_id"] in session["actions"]
        if me:
            view["me"]["active"] = me["role_id"] in active
            view["me"]["acted"] = me["role_id"] in session["actions"]
    return view


def _decision_note(record: dict[str, Any], role_id: str, names: dict[str, str]) -> str:
    decision = record["actions"][role_id].get("decision")
    if not decision:
        return ""
    labels = {
        "maintain": "维持立场",
        "ask": "提问",
        "respond": "回应",
        "propose": "提出方案",
        "accept": "接受",
        "reject": "拒绝",
        "defer": "提议延期",
        "shelve": "提议搁置",
        "withdraw": "退出协商",
    }
    target = names.get(decision.get("target_role_id", ""))
    label = labels.get(decision["intent"], "")
    if target:
        label += f" · 对象为{target}"
    if pid := decision.get("proposal_id"):
        version = decision.get("proposal_version") or record.get("proposals", {}).get(pid, {}).get("version")
        label += f" {pid}" + (f" v{version}" if version else "")
        if "terms" in decision:
            label += f"（{decision['issue']}）{decision['terms']}"
        if any(e["role_id"] == role_id for e in record.get("decision_errors", [])):
            label += "（未生效）"
    return "  " + label


def export_markdown(session: dict[str, Any]) -> str:
    spec = session["spec"]
    names = {r["id"]: r["name"] for r in spec["roles"]}
    seats = {s["role_id"]: s for s in session["seats"]}
    out = [f"# {spec['title']}", "", spec["summary"], "", "## 背景", "", spec["setting"], ""]
    if spec["learning_objectives"]:
        out += ["## 学习目标", ""] + [f"- {o}" for o in spec["learning_objectives"]] + [""]
    out += ["## 角色与参与者", "", "| 角色 | 参与者 | 公开身份 | 目标 |", "|---|---|---|---|"]
    for role in spec["roles"]:
        seat = seats.get(role["id"], {})
        who = ("真人 · " if seat.get("kind") == "human" else "居民 · ") + str(seat.get("player_name", ""))
        out.append(f"| {role['name']} | {who} | {role['public']} | {role['goal']} |")
    out.append("")
    if session.get("schema_version") == 2:
        sources = _indicator_sources(spec)
        out += [
            "## 冻结实验配置",
            "",
            f"机制：{session['mechanism_version']}；身份安排：{session['casting_mode']}；随机起点（种子）：{session['seed']}",
            f"输入摘要：{session['input_hash']}",
            "",
            "### 指标字典",
            "",
        ]
        for ind in spec["indicators"]:
            out.append(
                f"- {ind['name']}（{ind['concept_id']} / {ind['definition_version']}）：{ind['description']}；单位：{ind['unit']}；方法：{sources[ind['id']]}；方向：{ind['direction']}"
            )
        out += [
            "",
            "### 私人收益与风险（主持导出）",
            "",
            "```json",
            json.dumps(session["private_state"], ensure_ascii=False, indent=2),
            "```",
            "",
        ]
    ind_names = {i["id"]: i["name"] for i in spec["indicators"]}
    negotiating = spec.get("game_type") == "negotiation"
    for record in session["rounds"]:
        out += [f"## {_round_title(record)}", "", f"> {record['event']}", ""]
        for event in session.get("interventions", []):
            if event["visibility"] == "public" and event["applied_round"] == record["index"]:
                out.append(f"- 公共干预：{event['text']}")
        for role_id, move in record["actions"].items():
            note = _decision_note(record, role_id, names) if negotiating else ""
            out.append(f"- **{names.get(role_id, role_id)}**：{_move_text(move)}{note}")
        if counts := record.get("choice_counts"):
            out.append("- 选项计数：" + "，".join(f"{option} {n} 票" for option, n in counts.items()))
        for fact in session.get("disclosed_facts", {}).values():
            if fact["round"] == record["index"]:
                out.append(f"- {names[fact['role_id']]} 公开了信息：{fact['text']}")
        for error in record.get("decision_errors", []):
            out.append(f"- 未生效的决定（{names[error['role_id']]}）：{error['reason']}")
        out += ["", f"**结果**：{record['narration']}", ""]
        if result := record.get("classic_result"):
            out += [
                "| 角色 | 本轮收益 | 累计收益 |",
                "|---|---:|---:|",
                *[
                    f"| {names[rid]} | {points:g} | {record['indicators_after'][rid]:g} |"
                    for rid, points in result["payoffs"].items()
                ],
                "",
            ]
            continue
        moved = []
        for key, change in record["indicator_changes"].items():
            if change:
                registered = record.get("indicator_sources", {}).get(key) == "registered_rules"
                method = "登记规则" if registered else "模型估计"
                moved.append(f"{ind_names.get(key, key)} {change:+g}（{method}）")
        if moved:
            out += ["指标变化：" + "，".join(moved), ""]
    appendix: list[str] = []
    if session.get("schema_version") == 2:
        if negotiating:
            outcome = session["outcome"]
            labels = {
                "ongoing": "协商中",
                "agreement": "达成协议",
                "partial": "部分达成",
                "breakdown": "协商破裂",
                "shelved": "搁置",
                "deferred": "延期",
                "host_ended": "主持提前结束",
                "unresolved": "达到轮数上限，仍未解决",
            }
            out += ["## 协商结局（代码判定）", "", labels.get(outcome["kind"], outcome["kind"]), ""]
            for pid in outcome["agreements"]:
                proposal = session["proposals"][pid]
                signed = "、".join(names[rid] for rid in proposal["accepted_by"])
                out.append(f"- {pid} v{proposal['version']}（{signed} 已接受）：{proposal['terms']}")
            if outcome["unresolved_issues"]:
                out.append("- 待处理议题：" + "、".join(outcome["unresolved_issues"]))
            out.append("")
        else:
            out += [
                "## 情景推演进度",
                "",
                f"已完成 {len(session['rounds'])} / {len(spec['rounds'])} 轮。",
                "",
            ]
        appendix = [
            "## 规则、干预与完整冻结快照（主持导出）",
            "",
            "```json",
            json.dumps(
                {
                    "spec": spec,
                    "frozen_input": session.get("frozen_input"),
                    "budget_amendments": session.get("budget_amendments", []),
                    "seed": session["seed"],
                    "seats": [{k: v for k, v in seat.items() if k != "token"} for seat in session["seats"]],
                    "interventions": [
                        {k: v for k, v in e.items() if k != "seat"} for e in session["interventions"]
                    ],
                    "proposals": session["proposals"],
                    "disclosed_facts": session["disclosed_facts"],
                    "outcome": session["outcome"],
                    "round_evidence": [
                        {
                            "index": r["index"],
                            "decisions": {rid: move.get("decision") for rid, move in r["actions"].items()},
                            "choice_counts": r.get("choice_counts", {}),
                            **(
                                {
                                    "choices": {rid: move["choice"] for rid, move in r["actions"].items()},
                                    "classic_result": r["classic_result"],
                                    "indicators_after": r["indicators_after"],
                                }
                                if "classic_result" in r
                                else {}
                            ),
                            "decision_errors": r.get("decision_errors", []),
                            "indicator_sources": r.get("indicator_sources", {}),
                            "outcome": r.get("outcome"),
                        }
                        for r in session["rounds"]
                    ],
                    "audit": [r.get("rule_audit", []) for r in session["rounds"]],
                },
                ensure_ascii=False,
                indent=2,
            ),
            "```",
            "",
        ]
    debrief = session.get("debrief")
    if debrief:
        out += ["## 复盘", "", debrief["summary"], ""]
        if debrief.get("questions"):
            out += ["### 讨论问题", ""] + [f"- {q}" for q in debrief["questions"]] + [""]
        if debrief["scores"]:
            criteria = [c["criterion"] for c in spec["scoring"]]
            out += [
                f"模型按 1–{SCORE_MAX} 分评价公开行动。— 表示没有有效评分，缺项时不计算总分。",
                "",
                "| 角色 | " + " | ".join(criteria) + " | 总分 | 依据 |",
                "|---" * (len(criteria) + 3) + "|",
            ]
            for row in debrief["scores"]:
                cells = " | ".join(str(row["scores"].get(c) or "—") for c in criteria)
                total = row.get("total") or "—"
                out.append(
                    f"| {names.get(row['role_id'], row['role_id'])} | {cells} | {total} | {row['comment']} |"
                )
            out.append("")
        if debrief["objectives"]:
            mark = {"yes": "✅", "partly": "◐", "no": "✗"}
            out += (
                ["### 学习目标"]
                + [f"- {mark[o['met']]} {o['objective']}：{o['evidence']}" for o in debrief["objectives"]]
                + [""]
            )
        for item in debrief["answers"]:
            out += [f"### {item['question']}", "", item["answer"], ""]
        if debrief["insights"]:
            out += ["### 洞见"] + [f"- {i}" for i in debrief["insights"]] + [""]
    return "\n".join(out + appendix)


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------


def games_root() -> Path:
    from gaworld.worlds import paths as world_paths

    if world_paths.current_world():
        return Path(world_paths.world_file("research", "serious_games"))
    return Path(world_paths.REPO_ROOT) / GAMES_DIRNAME


def _safe_id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(value or "")):
        raise KeyError(value)
    return str(value)


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _read(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def save_game(game: dict[str, Any]) -> None:
    _write(games_root() / f"{_safe_id(game['id'])}.json", game)


def load_game(game_id: str) -> dict[str, Any] | None:
    try:
        return _read(games_root() / f"{_safe_id(game_id)}.json")
    except KeyError:
        return None


def delete_game(game_id: str) -> bool:
    try:
        path = games_root() / f"{_safe_id(game_id)}.json"
    except KeyError:
        return False
    if not path.exists():
        return False
    path.unlink()
    return True


def list_games() -> list[dict[str, Any]]:
    root = games_root()
    rows = []
    for path in root.glob("*.json") if root.exists() else []:
        data = _read(path)
        if not data or not data.get("id"):
            continue
        spec = data.get("spec") or {}
        rows.append(
            {
                "id": data["id"],
                "title": spec.get("title", ""),
                "summary": spec.get("summary", ""),
                "roles": len(spec.get("roles") or []),
                "rounds": len(spec.get("rounds") or []),
                "created_at": data.get("created_at") or 0,
                "owner_id": data.get("owner_id"),
            }
        )
    rows.sort(key=lambda r: -r["created_at"])
    return rows


def save_session(session: dict[str, Any]) -> None:
    _write(games_root() / "sessions" / f"{_safe_id(session['id'])}.json", session)


def load_session(session_id: str) -> dict[str, Any] | None:
    try:
        return _read(games_root() / "sessions" / f"{_safe_id(session_id)}.json")
    except KeyError:
        return None


def delete_session(session_id: str) -> bool:
    try:
        path = games_root() / "sessions" / f"{_safe_id(session_id)}.json"
    except KeyError:
        return False
    if not path.exists():
        return False
    path.unlink()
    return True


def list_sessions() -> list[dict[str, Any]]:
    root = games_root() / "sessions"
    rows = []
    for path in root.glob("*.json") if root.exists() else []:
        data = _read(path)
        if not data or not data.get("id"):
            continue
        rows.append(
            {
                "id": data["id"],
                "game_id": data.get("game_id", ""),
                "title": data.get("title", ""),
                "status": data.get("status", ""),
                "round_index": data.get("round_index", 0),
                "round_count": len((data.get("spec") or {}).get("rounds") or []),
                "humans": sum(1 for s in data.get("seats") or [] if s.get("kind") == "human"),
                "agents": sum(1 for s in data.get("seats") or [] if s.get("kind") == "agent"),
                "created_at": data.get("created_at") or 0,
                "owner_id": data.get("owner_id"),
            }
        )
    rows.sort(key=lambda r: -r["created_at"])
    return rows


__all__ = [
    "DEFAULT_ROUNDS",
    "MAX_ROLES",
    "MAX_ROUNDS",
    "MIN_ROLES",
    "SEAT_KINDS",
    "STATUSES",
    "agent_prompt",
    "apply_debrief",
    "apply_resolution",
    "current_round",
    "debrief_prompt",
    "delete_game",
    "delete_session",
    "design_game",
    "design_prompt",
    "export_markdown",
    "games_root",
    "list_games",
    "list_sessions",
    "load_game",
    "load_session",
    "new_session",
    "normalize_spec",
    "parse_agent_action",
    "pending_seats",
    "public_view",
    "record_action",
    "resident_persona",
    "resolve_prompt",
    "role_of",
    "save_game",
    "save_session",
    "seat_by_token",
]
