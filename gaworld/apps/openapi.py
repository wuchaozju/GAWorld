"""OpenAPI 3.1 description of the dashboard API, served at ``GET /api/openapi.json``.

Scope: every route the dashboard (default port 8766) answers under ``/api/`` —
the programmatic surface (interventions, the record stream, benchmarks, …) and
the console panels' own routes alike. The separate Twin, relay and external
environment servers are described in docs/reference/API_REFERENCE.md only.

Kept as Python rather than a JSON file so shared shapes are written once. Each
operation gets, derived here rather than written by hand:

* ``operationId`` — ``<method>_<path segments>``, e.g. ``get_agents_agent_id_state``;
  ``gaworld.client`` calls any operation by it;
* path parameters from the ``{name}`` segments of the template;
* ``x-gaworld-access`` — the level ``gaworld.accounts.policy`` asks for once
  accounts are on, and ``x-gaworld-quota`` on requests that spend model calls.

The document is also the dashboard's method table: a path it lists under other
methods only is answered ``405`` with an ``Allow`` header (:func:`allowed_methods`).
``tests/test_openapi.py`` checks both directions — every listed route is
routed, and every route literal in the server code and the console is listed —
so it cannot silently drift from the server.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from gaworld.accounts import policy
from gaworld.media.schema import TOPICS

ERROR = {"$ref": "#/components/schemas/Error"}
JOB = {"$ref": "#/components/schemas/Job"}
JOB_STARTED = {"$ref": "#/components/schemas/JobStarted"}

STR: dict[str, Any] = {"type": "string"}
INT: dict[str, Any] = {"type": "integer"}
NUM: dict[str, Any] = {"type": "number"}
BOOL: dict[str, Any] = {"type": "boolean"}
OBJ: dict[str, Any] = {"type": "object"}
INT_LIST: dict[str, Any] = {"type": "array", "items": INT}
STR_LIST: dict[str, Any] = {"type": "array", "items": STR}


def _d(schema: dict[str, Any], description: str) -> dict[str, Any]:
    return {**schema, "description": description}


def _arr(items: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "items": items}


def _obj(required: tuple[str, ...] = (), /, **props: dict[str, Any]) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": props}
    if required:
        schema["required"] = list(required)
    return schema


BACKGROUND_INDICATOR = _obj(
    ("metric", "unit", "baseline", "rules"),
    metric=STR,
    unit=STR,
    baseline=INT,
    rules=_arr(
        _obj(
            ("start", "end", "district", "group", "change"),
            start=INT,
            end=INT,
            district=INT,
            group=STR,
            change=INT,
        )
    ),
)


def _json(schema: dict[str, Any] | None = None, description: str = "OK") -> dict[str, Any]:
    return {
        "description": description,
        "content": {"application/json": {"schema": schema or {"type": "object"}}},
    }


def _err(description: str) -> dict[str, Any]:
    return _json(ERROR, description)


def _q(name: str, description: str, schema: dict | None = None, required: bool = False) -> dict:
    return {
        "name": name,
        "in": "query",
        "required": required,
        "description": description,
        "schema": schema or {"type": "string"},
    }


def _op(
    tag: str,
    summary: str,
    *,
    query: tuple | list = (),
    body: dict | None = None,
    ok: dict | None = None,
    status: str = "200",
    errors: dict[str, str] | None = None,
    description: str = "",
    response: dict | None = None,
    form: bool = False,
) -> dict[str, Any]:
    """One operation. ``ok`` is the success body's schema; ``response`` replaces
    the whole success response (non-JSON bodies); ``errors`` maps status → text."""
    op: dict[str, Any] = {"tags": [tag], "summary": summary}
    if description:
        op["description"] = description
    if query:
        op["parameters"] = list(query)
    if body is not None:
        media = "application/x-www-form-urlencoded" if form else "application/json"
        op["requestBody"] = {"required": bool(body.get("required")), "content": {media: {"schema": body}}}
    op["responses"] = {status: response or _json(ok)}
    for code, text in (errors or {}).items():
        op["responses"][code] = _err(text)
    return op


def _started(tag: str, summary: str, body: dict, **kw: Any) -> dict[str, Any]:
    """A request that opens a background job: ``202`` + ``{job_id}``."""
    errors = {"400": "Invalid request", **kw.pop("errors", {})}
    return _op(tag, summary, body=body, ok=JOB_STARTED, status="202", errors=errors, **kw)


def _job(tag: str) -> dict[str, Any]:
    return {"get": _op(tag, "Poll a background job", ok=JOB, errors={"404": "Unknown job"})}


CITY_Q = _q("city", "City slug or name (omitted: the running world)")
AGENT_ID_Q = _q("agent_id", "Resident id", INT)

INTERVENTION_REQUEST = _obj(
    ("id", "name", "status"),
    id=STR,
    name=STR,
    kwargs=OBJ,
    queued_at=NUM,
    status={"type": "string", "enum": ["pending", "applied", "failed"]},
    applied_at=_obj(day=INT, time=STR),
    result={},
    error=STR,
)

ORGANIZATION_COMMAND = _obj(
    ("command_id", "type", "organization_id", "status"),
    command_id=STR,
    type=STR,
    organization_id=STR,
    payload=OBJ,
    actor=OBJ,
    created_at=STR,
    status={"type": "string", "enum": ["pending", "applied", "rejected"]},
    result={"type": ["object", "null"]},
)


def _organizations() -> dict[str, Any]:
    from gaworld.organizations.institutions import COMMANDS, command_fields

    def command(command_type: str, required: tuple[str, ...], **properties: dict[str, Any]) -> dict[str, Any]:
        return {
            **_obj(
                ("type", "organization_id", *required),
                type={"const": command_type},
                organization_id=STR,
                command_id=STR,
                **properties,
            ),
            "additionalProperties": False,
        }

    cents = {"type": "integer", "minimum": 0, "description": "Money in integer cents; no overdraft"}
    source = {"type": "string", "enum": ["government", "firms"]}
    governance = {
        **_obj(
            mode={"type": "string", "enum": ["off", "leader", "member_vote"]},
            threshold={
                "type": "string",
                "enum": ["quorum_majority", "electorate_majority", "simple_majority"],
            },
            voting_days={"type": "integer", "minimum": 1, "maximum": 365},
        ),
        "additionalProperties": False,
    }
    submitted = {
        "oneOf": [
            command(
                "create",
                ("name", "kind", "leader_id"),
                name=STR,
                kind={"type": "string", "enum": ["community", "company"]},
                goal=STR,
                leader_id=INT,
                member_ids=INT_LIST,
                initial_balance_cents=cents,
                funding_source=source,
                rule=STR,
                rule_params=OBJ,
                decision_interval=INT,
                seed=INT,
                governance=governance,
            ),
            command("add_member", ("agent_id",), agent_id=INT, role=STR, reason=STR),
            command("remove_member", ("agent_id",), agent_id=INT, reason=STR),
            command("handover", ("leader_id",), leader_id=INT),
            command("fund", ("amount_cents",), amount_cents=cents, source=source),
            command(
                "apply_aid",
                ("agent_id", "amount_cents"),
                agent_id=INT,
                amount_cents=cents,
                reason=STR,
                request_id=STR,
            ),
            command(
                "publish_job",
                ("occupation", "vacancies", "monthly_salary_cents"),
                job_id=STR,
                occupation=STR,
                vacancies=INT,
                monthly_salary_cents=cents,
                min_income_skill=NUM,
                location=STR,
            ),
            command(
                "apply_job", ("agent_id", "job_id"), agent_id=INT, job_id=STR, reason=STR, request_id=STR
            ),
            command("set_rule", ("rule",), rule=STR, rule_params=OBJ),
            *[
                command(verb, ("agent_id", *fields), agent_id=INT, reason=STR, **fields)
                for verb, fields in (
                    (
                        "buy",
                        {
                            "price_cents": {**cents, "minimum": 1},
                            "quantity": {"type": "integer", "minimum": 1},
                        },
                    ),
                    ("set_price", {"price_cents": {**cents, "minimum": 1}}),
                    ("produce", {"quantity": {"type": "integer", "minimum": 1}}),
                    ("invest", {"quantity": {"type": "integer", "minimum": 1}}),
                )
            ],
            *[
                command(verb, tuple(command_fields(verb)), reason=STR, **command_fields(verb))
                for verb in COMMANDS
            ],
            command("set_governance", ("governance",), governance=governance),
            *[
                command(
                    "offer",
                    ("agent_id", "operation", *fields),
                    agent_id=INT,
                    operation={"const": operation},
                    reason=STR,
                    **fields,
                )
                for operation, fields in (
                    ("share", {"target_id": STR, "amount_cents": {**cents, "minimum": 1}}),
                    ("recruit", {"invitee_id": INT}),
                    ("split", {"target_id": STR, "name": STR}),
                    ("merge", {"target_id": STR}),
                    ("dissolve", {}),
                )
            ],
            command(
                "sign",
                ("agent_id", "agreement_id", "choice"),
                agent_id=INT,
                agreement_id=STR,
                choice={"type": "string", "enum": ["accept", "decline"]},
                reason=STR,
            ),
            command(
                "found",
                ("agent_id", "name", "goal", "mode", "rule"),
                agent_id=INT,
                name=STR,
                goal=STR,
                mode={"type": "string", "enum": ["leader", "member_vote"]},
                rule={"type": "string", "enum": ["equal_split", "need_first"]},
                reason=STR,
            ),
            command(
                "charter",
                ("agent_id", "choice"),
                agent_id=INT,
                choice={"type": "string", "enum": ["join", "withdraw", "decline"]},
                reason=STR,
            ),
            command(
                "respond",
                ("agent_id", "rule_version", "choice"),
                agent_id=INT,
                rule_version={"type": "integer", "minimum": 1},
                choice={"type": "string", "enum": ["stay", "complain", "petition", "leave"]},
                reason=STR,
            ),
            command(
                "propose_rule",
                ("agent_id", "rule"),
                agent_id=INT,
                proposal_id=STR,
                rule=STR,
                rule_params={**_obj(max_award_cents=cents), "additionalProperties": False},
                title=STR,
                reason=STR,
            ),
            command(
                "cast_vote",
                ("agent_id", "proposal_id", "choice"),
                agent_id=INT,
                proposal_id=STR,
                choice={"type": "string", "enum": ["yes", "no", "abstain"]},
                reason=STR,
            ),
            command(
                "leader_decide",
                ("agent_id", "proposal_id", "choice"),
                agent_id=INT,
                proposal_id=STR,
                choice={"type": "string", "enum": ["yes", "no"]},
                reason=STR,
            ),
            {
                **command("update_profile", (), name=STR, goal=STR),
                "anyOf": [{"required": ["name"]}, {"required": ["goal"]}],
            },
            command("close", (), reason=STR),
        ]
    }
    return {
        "/api/organizations/exports/metrics": {
            "get": _op(
                "organizations",
                "Download a completed organization metrics JSON archive",
                query=(
                    _q(
                        "generation_id",
                        "Generation; omitted = current. Legacy history requires an explicit day",
                        STR,
                    ),
                    _q(
                        "day",
                        "Completed day; omitted = that generation's last completed day",
                        {"type": "integer", "minimum": 1, "maximum": 1000000000},
                    ),
                ),
                ok=_obj(
                    ("filename", "content_type", "content", "sha256", "generation_id", "day", "scope"),
                    filename=STR,
                    content_type=STR,
                    content=STR,
                    sha256=STR,
                    generation_id=STR,
                    day=INT,
                    scope=STR,
                ),
                errors={
                    "400": "Invalid or unsupported query",
                    "404": "No completed archive",
                    "409": "Corrupt metadata or archive",
                },
                description="Read-only in the active world. Save content as the provided filename; the envelope is not a metrics file. "
                "The content preserves original UTF-8 bytes and SHA-256. Reads only generation/day archives, never a stale latest file.",
            )
        },
        "/api/organizations": {
            "get": _op(
                "organizations",
                "Persisted organizations in the active world",
                query=(_q("generation_id", "Prior generation; omitted = current", STR),),
                ok=_obj(
                    organizations=_arr(OBJ),
                    enabled=BOOL,
                    governance_enabled=BOOL,
                    participation_enabled=BOOL,
                    founding_enabled=BOOL,
                    agreements_enabled=BOOL,
                    business_enabled=BOOL,
                    institution_commands=OBJ,
                    launch_issue=STR,
                    cities=_arr(OBJ),
                    reports=_arr(OBJ),
                    command_day=INT,
                    charters=_arr(OBJ),
                    can_write=BOOL,
                    execution=STR,
                    meta=OBJ,
                ),
            )
        },
        "/api/organizations/{organization_id}": {
            "get": _op(
                "organizations",
                "Account, members, jobs, applications and rule versions",
                query=(_q("generation_id", "Prior generation; omitted = current", STR),),
                errors={"404": "Unknown organization"},
            )
        },
        "/api/organizations/{organization_id}/history": {
            "get": _op(
                "organizations",
                "Applied decisions and transactions, newest first",
                query=(
                    _q("limit", "Maximum rows, 1–1000 (default 100)", INT),
                    _q("generation_id", "Prior generation; omitted = current", STR),
                ),
                ok=_obj(history=_arr(OBJ)),
                errors={"400": "Invalid limit", "404": "Unknown organization"},
            )
        },
        "/api/organizations/commands": {
            "get": _op(
                "organizations",
                "Pending, applied and rejected commands",
                ok=_obj(commands=_arr(ORGANIZATION_COMMAND)),
            ),
            "post": _op(
                "organizations",
                "Queue a validated organization command",
                body=submitted,
                ok=ORGANIZATION_COMMAND,
                status="202",
                errors={"400": "Invalid command", "403": "World owner required"},
                description="202 records submission only. The world's simulator applies the command at its next "
                "day boundary with organizations enabled; poll by command_id. Client paths and "
                "world overrides are rejected; the active world comes from its cookie. Governance is opt-in: "
                "proposals freeze eligible members, votes resolve at the closing boundary, and approved rules "
                "execute no earlier than the following day. agent_id is an owner/admin proxy submission, not resident authentication.",
            ),
        },
        "/api/organizations/commands/{command_id}": {
            "get": _op(
                "organizations",
                "Poll a command's actual execution status",
                ok=ORGANIZATION_COMMAND,
                errors={"404": "Unknown organization command"},
            )
        },
    }


BENCH_JOB = _obj(
    id=STR,
    kind={"type": "string", "enum": ["bench", "rubric"]},
    status={"type": "string", "enum": ["running", "done", "failed"]},
    command=STR,
    started_at=NUM,
    finished_at={"type": ["number", "null"]},
    returncode={"type": ["integer", "null"]},
    scorecard={"type": ["object", "null"], "description": "This job's own scorecard, kept after later runs"},
    log_tail=STR,
)

AGENT_FIELDS = {
    "name": STR,
    "gender": STR,
    "age": INT,
    "hukou": STR,
    "residence": STR,
    "job": STR,
    "personality": STR,
    "daily_life": STR,
    "values": STR,
    "education_income": STR,
    "education": STR,
    "student_status": STR,
    "social_network": STR,
    "state": _d(OBJ, "Initial nine-dimension state"),
}


# -- core: meta, accounts, worlds, cluster, play ------------------------------------


def _core() -> dict[str, Any]:
    cluster_run = _q("run_id", "Current distributed run ID from the heartbeat")
    stale_run = {"409": "This run was replaced or the node is not in its allocation"}
    node_info = _obj(
        world=OBJ,
        node=OBJ,
        agent_ids=INT_LIST,
        running=BOOL,
        run_id=STR,
        generation=_d(STR, "Stable node storage generation until the next world reset"),
        finishing_run_id=_d(STR, "A live node on the last tick may finish this run after a clean hub exit"),
        sync_timeout_seconds=NUM,
        shared_environment=BOOL,
        shared_timeline=BOOL,
    )
    allocation = {"oneOf": [INT_LIST, _d(STR, "Comma-separated IDs or ranges, e.g. 1-5,8")]}
    assignment = _d(
        {"type": "string", "enum": ["manual", "auto"]},
        "Manual IDs by default. For auto, omit IDs and connect before launch to share the remaining residents.",
    )
    return {
        "/api/health": {
            "get": _op(
                "meta",
                "Public readiness without user data",
                errors={"503": "Accounts unavailable"},
                ok=_obj(ok=BOOL, service=STR, accounts=BOOL, accounts_required=BOOL),
            ),
            "head": _op("meta", "Readiness headers only", errors={"503": "Accounts unavailable"}),
        },
        "/api/openapi.json": {"get": _op("meta", "This document")},
        # accounts (gaworld/apps/accounts_api.py)
        "/api/auth/tokens": {
            "get": _op(
                "auth",
                "List own API token metadata (session only)",
                ok=_obj(tokens=_arr(OBJ), scopes=STR_LIST),
            ),
            "post": _op(
                "auth",
                "Create a world-bound personal token; secret returned only once",
                status="201",
                body=_obj(
                    ("name", "world_id", "scopes", "password"),
                    name=STR,
                    world_id=STR,
                    scopes={
                        "type": "array",
                        "items": {"type": "string", "enum": ["parallel:read", "parallel:run"]},
                    },
                    expires_days={"type": "integer", "minimum": 1, "maximum": 365, "default": 30},
                    password={"type": "string", "format": "password", "writeOnly": True},
                ),
                ok=_obj(token=STR, record=OBJ),
            ),
        },
        "/api/auth/tokens/revoke": {
            "post": _op(
                "auth",
                "Revoke an own API token (session only)",
                body=_obj(("id",), id=STR),
                ok=_obj(revoked=BOOL),
            ),
        },
        "/api/auth/me": {
            "get": _op(
                "auth",
                "Who is signed in",
                ok=_obj(mode={"type": "string", "enum": ["single", "accounts"]}, user=OBJ),
                description="`mode: single` when the account database does not exist (no sign-in at all).",
            )
        },
        "/api/auth/users": {"get": _op("auth", "All accounts (admin)", ok=_obj(users=_arr(OBJ)))},
        "/api/auth/invites": {
            "get": _op("auth", "Invite codes (admin)", ok=_obj(invites=_arr(OBJ))),
            "post": _op(
                "auth",
                "Create invite codes (admin)",
                body=_obj(
                    count=_d(INT, "How many (default 1)"),
                    label=_d(STR, "Class / group label"),
                    expires_days=_d(NUM, "Default 14"),
                    can_create_city=BOOL,
                ),
                ok=_obj(codes=STR_LIST),
            ),
        },
        "/api/auth/invites/{invite_id}/revoke": {
            "post": _op("auth", "Revoke an invite (admin)", ok=_obj(revoked=BOOL))
        },
        "/api/auth/audit": {"get": _op("auth", "Audit log (admin)", ok=_obj(audit=_arr(OBJ)))},
        "/api/auth/usage": {
            "get": _op(
                "auth",
                "Model calls per user, today and in total (admin)",
                ok=_obj(users=_arr(OBJ), quota=INT),
            )
        },
        "/api/auth/login": {
            "post": _op(
                "auth",
                "Sign in; sets the `gaworld_session` cookie",
                body=_obj(("nickname", "password"), nickname=STR, password=STR),
                ok=_obj(user=OBJ),
                errors={"401": "Wrong nickname or password"},
            )
        },
        "/api/auth/register": {
            "post": _op(
                "auth",
                "Register by invitation or configured open email verification",
                body=_obj(
                    ("nickname", "password"),
                    code=STR,
                    nickname=STR,
                    password=STR,
                    email=STR,
                    display_name=STR,
                ),
                ok=_obj(user=OBJ),
            )
        },
        "/api/auth/reset": {
            "post": _op(
                "auth",
                "Set a new password with a reset code; sets the session cookie",
                body=_obj(("code", "password"), code=STR, password=STR),
                ok=_obj(user=OBJ),
            )
        },
        "/api/auth/logout": {"post": _op("auth", "Sign out; clears the session cookie", ok=_obj(ok=BOOL))},
        "/api/auth/password": {
            "post": _op(
                "auth",
                "Change one's own password (signs every other session out)",
                body=_obj(("old", "new"), old=STR, new=STR),
                ok=_obj(user=OBJ),
            )
        },
        "/api/auth/users/{user_id}/reset": {
            "post": _op("auth", "Issue a password reset code (admin)", ok=_obj(code=STR))
        },
        "/api/auth/users/{user_id}/city": {
            "post": _op(
                "auth", "Allow / forbid creating cities (admin)", body=_obj(allow=BOOL), ok=_obj(user=OBJ)
            )
        },
        # worlds (gaworld/apps/worlds_api.py)
        "/api/worlds": {
            "get": _op(
                "worlds",
                "Worlds this user may see, and the active one",
                ok=_obj(mode=STR, current=OBJ, worlds=_arr(OBJ), default_writable=BOOL),
                description="The active world is the `gaworld_world` cookie; every other route reads and "
                'writes that world\'s files. `{"mode": "single"}` without accounts.',
            )
        },
        "/api/worlds/create": {
            "post": _op(
                "worlds",
                "Create a world from a city's residents; makes it the active world",
                body=_obj(name=STR, city=_d(STR, "City slug (empty: the default city)")),
                ok=_obj(world=OBJ),
            )
        },
        "/api/worlds/select": {
            "post": _op(
                "worlds",
                "Switch the active world (sets the `gaworld_world` cookie)",
                body=_obj(id=_d(STR, "World id; empty for the shared default world")),
                ok=_obj(ok=BOOL, id=STR),
                errors={"404": "No such world, or not visible to this user"},
            )
        },
        "/api/worlds/settings": {
            "get": _op("worlds", "Run limits (admin)", ok=_obj(limits=OBJ)),
            "post": _op(
                "worlds",
                "Change run limits (admin)",
                body=_obj(
                    max_concurrent_runs=INT,
                    max_runs_per_user=INT,
                    daily_llm_calls_per_user=_d(INT, "0 = no quota"),
                ),
                ok=_obj(limits=OBJ),
            ),
        },
        "/api/worlds/broadcast": {
            "post": _op(
                "worlds",
                "Give every resident of the chosen worlds the same life event (admin)",
                body=_obj(
                    ("title",),
                    title=STR,
                    description=STR,
                    severity=NUM,
                    world_ids=_d(STR_LIST, '`""` is the shared default world'),
                ),
            )
        },
        "/api/worlds/{world_id}/trail": {"get": _op("worlds", "A world's play / run trail")},
        "/api/worlds/{world_id}/visibility": {
            "post": _op(
                "worlds",
                "Change who may see a world (owner)",
                body=_obj(
                    ("visibility",), visibility={"type": "string", "enum": ["private", "class", "open"]}
                ),
                ok=_obj(world=OBJ),
            )
        },
        "/api/worlds/{world_id}/stop": {
            "post": _op("worlds", "Stop a world's simulation (owner)", ok=_obj(world=OBJ))
        },
        "/api/worlds/{world_id}/delete": {
            "post": _op("worlds", "Delete a stopped world (owner)", ok=_obj(ok=BOOL))
        },
        # distributed worlds (gaworld/apps/cluster_api.py)
        "/api/cluster": {
            "get": _op(
                "cluster",
                "The active world's nodes and their residents (owner)",
                ok=_obj(
                    world=OBJ,
                    running=BOOL,
                    run_id=STR,
                    hub=OBJ,
                    nodes=_arr(OBJ),
                    unserved_agent_ids=INT_LIST,
                    sync_timeout_seconds=NUM,
                ),
            )
        },
        "/api/cluster/nodes": {
            "post": _op(
                "cluster",
                "Add a node; returns its token once",
                body=_obj(("name",), name=STR, agent_ids=allocation, allocation=assignment),
                ok=_obj(node=OBJ, token=STR, applies=STR),
            )
        },
        "/api/cluster/nodes/{node_id}/agents": {
            "post": _op(
                "cluster",
                "Reassign a node's residents (next run)",
                body=_obj(agent_ids=allocation, allocation=assignment),
            )
        },
        "/api/cluster/nodes/{node_id}/delete": {
            "post": _op("cluster", "Remove a node", ok=_obj(removed=STR))
        },
        "/api/cluster/node": {"get": _node_op("Who this node is (node token)", ok=node_info)},
        "/api/cluster/node/heartbeat": {
            "post": _node_op(
                "Node heartbeat",
                body=_obj(state=STR, run_id=STR, error=STR, log_tail=STR, shared_timeline=BOOL),
                ok=node_info,
            )
        },
        "/api/cluster/node/bundle": {
            "get": _node_op(
                "The world's files as a zip",
                query=[cluster_run],
                errors=stale_run,
                response={"description": "Zip archive", "content": {"application/zip": {"schema": STR}}},
            )
        },
        "/api/cluster/node/interventions": {
            "get": _node_op(
                "Take this node's queued interventions",
                query=[cluster_run, _q("ack", "Last locally queued sequence in this run, initially 0", INT)],
                ok=_obj(items=_arr(OBJ)),
                errors=stale_run,
                description="With ack and run_id, unacknowledged items are redelivered. Omitting ack consumes on read.",
            )
        },
        "/api/cluster/node/records": {
            "post": _node_op(
                "Upload Recorder rows",
                body=_obj(run_id=STR, batch_id=STR, tables=_d(OBJ, "table name → rows")),
                ok=_obj(written=INT, duplicate=BOOL),
                errors={**stale_run, "413": "Body exceeds 1 MiB"},
                description="Retry the same batch_id with its original run_id until acknowledged.",
            )
        },
        "/api/cluster/node/sync": {
            "post": _node_op("Tick barrier", body=_obj(run_id=STR, day=INT, time=STR))
        },
        "/api/cluster/node/clock": {
            "post": _node_op(
                "Report the local starting day and get the hub's restored day",
                body=_obj(("run_id", "day"), run_id=STR, day=INT),
                ok=_obj(go=BOOL, waiting_for=_arr(STR), day=INT),
                errors=stale_run,
            )
        },
        "/api/cluster/node/timeline": {
            "post": _node_op(
                "Merge the participating nodes' daily schedules",
                body=_obj(
                    ("run_id", "day", "times"),
                    run_id=STR,
                    day=INT,
                    times=_arr(STR),
                    finalize=_d(BOOL, "On timeout, freeze contributions received so far"),
                ),
                ok=_obj(go=BOOL, waiting_for=_arr(STR), times=_arr(STR), late=BOOL),
                errors=stale_run,
            )
        },
        "/api/cluster/node/environment": {
            "post": _node_op(
                "Publish (hub only) or fetch the shared environment for a period",
                body=_obj(("run_id", "day"), run_id=STR, day=INT, span=INT, snapshot=OBJ),
                ok=_obj(ready=BOOL, snapshot=OBJ),
                errors=stale_run,
            )
        },
        "/api/cluster/relay/register": {
            "post": _node_op(
                "Relay: register this node's residents",
                body=_obj(agents=_arr(OBJ), run_id=STR),
                errors=stale_run,
            )
        },
        "/api/cluster/relay/directory": {
            "get": _node_op("Relay: who is where", query=[cluster_run], errors=stale_run)
        },
        "/api/cluster/relay/message/send": {
            "post": _node_op("Relay: send a message", body=_obj(message=OBJ, run_id=STR), errors=stale_run)
        },
        "/api/cluster/relay/message/poll": {
            "post": _node_op(
                "Relay: poll messages",
                body=_obj(recipient_ids=INT_LIST, since=OBJ, limit=INT, run_id=STR, directory_version=INT),
                ok=_obj(messages=_arr(OBJ), next_since=OBJ, directory=_arr(OBJ), directory_version=INT),
                errors=stale_run,
            )
        },
        # multiplayer (gaworld/apps/play_api.py)
        "/api/play": {"get": _op("play", "Residents of the active world, who plays whom, my lease")},
        "/api/play/claim": {
            "post": _op(
                "play",
                "Claim (or renew the two-minute lease on) a resident",
                body=_obj(("agent_id",), agent_id=INT),
                errors={"409": "Someone else plays this resident"},
            )
        },
        "/api/play/release": {"post": _op("play", "Let go of the claimed resident")},
        "/api/play/act": {
            "post": _op("play", "Make the claimed resident do something", body=_obj(("text",), text=STR))
        },
        "/api/play/say": {
            "post": _op(
                "play",
                "Make the claimed resident say something to someone",
                body=_obj(("target_id", "text"), target_id=INT, text=STR),
            )
        },
    }


def _node_op(summary: str, **kw: Any) -> dict[str, Any]:
    op = _op("cluster-node", summary, **kw)
    op["security"] = [{"node": []}]
    return op


# -- the simulation: config, residents, runs, records -------------------------------


def _simulation() -> dict[str, Any]:
    agent_404 = {"404": "Agent not found"}
    return {
        "/api/config": {
            "get": _op("config", "Effective configuration summary"),
            "post": _op(
                "config", "Patch the configuration (written to the world's dashboard_config.json)", body=OBJ
            ),
        },
        "/api/agents": {
            "get": _op("agents", "All residents of the active world", ok=_obj(agents=_arr(OBJ), scope=OBJ)),
            "post": _op("agents", "Create a resident", body=_obj(("name",), **AGENT_FIELDS)),
        },
        "/api/agents/{agent_id}/avatar": {
            "get": _op(
                "agents",
                "Generated avatar",
                errors=agent_404,
                response={"description": "SVG", "content": {"image/svg+xml": {"schema": STR}}},
            )
        },
        "/api/agents/{agent_id}/profile": {
            "get": _op(
                "agents", "Profile Markdown and its parsed fields", errors={"404": "Profile not found"}
            ),
            "post": _op("agents", "Replace the profile Markdown", body=_obj(("text",), text=STR)),
        },
        "/api/agents/{agent_id}/state": {
            "get": _op("agents", "Nine-dimension state", errors=agent_404),
            "post": _op("agents", "Write state, identity and education", body=_obj(**AGENT_FIELDS)),
        },
        "/api/agents/{agent_id}/big5": {
            "get": _op("agents", "Big Five traits", errors=agent_404),
            "post": _op(
                "agents",
                "Write the Big Five",
                body=_obj(("values",), values=_d(OBJ, "openness … neuroticism, each 0–1")),
                errors={"400": "Bad values"},
            ),
        },
        "/api/job-board": {
            "get": _op(
                "agents",
                "List your commissions in the active world",
                ok=_obj(jobs=_arr(OBJ), can_post=BOOL, scope=STR),
            ),
            "post": _started(
                "agents",
                "Publish a task for residents to consider and deliver",
                _obj(
                    ("title", "brief", "reward"),
                    title=STR,
                    source_url=STR,
                    brief=STR,
                    scope=STR,
                    skills=STR_LIST,
                    criteria=STR,
                    format={"type": "string", "enum": ["md", "txt", "csv", "json", "py"]},
                    reward={"type": "integer", "minimum": 1, "maximum": 1000000},
                ),
                errors={"409": "Active world changed", "429": "Workers busy"},
            ),
        },
        "/api/job-board/import": {
            "post": _op(
                "agents",
                "Preview tasks on a public page without calling a model or publishing",
                body=_obj(("url",), url=STR, scope=STR),
                ok=_obj(source_url=STR, title=STR, tasks=_arr(OBJ), text=STR, truncated=BOOL),
                errors={
                    "400": "Unreadable page",
                    "409": "Active world changed",
                    "429": "Import busy",
                    "502": "Import failed",
                },
            ),
        },
        "/api/job-board/extract": {
            "post": _op(
                "agents",
                "Extract quoted tasks from a reviewed page preview with one model call",
                body=_obj(("source_url", "text"), source_url=STR, text=STR, scope=STR),
                ok=_obj(tasks=_arr(OBJ)),
                errors={
                    "400": "Invalid input or response",
                    "409": "Active world changed",
                    "429": "Import busy",
                    "502": "Extraction failed",
                },
            ),
        },
        "/api/job-board/{job_id}": {
            "get": _op("agents", "Read resident decisions, latest delivery and version history", ok=OBJ),
        },
        "/api/job-board/{job_id}/download": {
            "get": _op(
                "agents",
                "Download a delivery as a file",
                query=[_q("version", "Delivery version, latest by default", INT)],
                response={
                    "description": "Delivery",
                    "content": {
                        "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
                    },
                },
            ),
        },
        "/api/job-board/{job_id}/accept": {
            "post": _op(
                "agents",
                "Approve this version and pay the resident once in simulated currency",
                body=_obj(("version",), version=INT, scope=STR),
                ok=OBJ,
                errors={"404": "Unknown job", "409": "State or version changed"},
            ),
        },
        "/api/job-board/{job_id}/revise": {
            "post": _started(
                "agents",
                "Request a revised file from the same resident",
                _obj(("version", "feedback"), version=INT, feedback=STR, scope=STR),
                errors={"404": "Unknown job", "409": "State or version changed", "429": "Workers busy"},
            ),
        },
        "/api/job-board/{job_id}/retry": {
            "post": _started(
                "agents",
                "Retry an unclaimed or interrupted job",
                _obj(scope=STR),
                errors={"404": "Unknown job", "409": "State changed", "429": "Workers busy"},
            ),
        },
        "/api/resident-projects": {
            "get": _op(
                "agents",
                "List the resident's recent assigned projects",
                query=[_q("agent_id", "Resident id", INT, required=True)],
                ok=_obj(jobs=_arr(OBJ)),
            ),
            "post": _started(
                "agents",
                "Assign a project with a frozen Python unittest suite",
                _obj(
                    ("agent_id", "brief", "tests"),
                    agent_id=INT,
                    brief=STR,
                    files={"type": "object", "additionalProperties": STR},
                    tests={"type": "object", "additionalProperties": STR},
                ),
                errors={"404": "Unknown resident", "429": "Workers busy"},
            ),
        },
        "/api/resident-projects/{job_id}": {
            "get": _op("agents", "Read project status and per-attempt test output", ok=OBJ),
        },
        "/api/resident-projects/{job_id}/download": {
            "get": _op(
                "agents",
                "Download project, frozen tests and report",
                response={
                    "description": "ZIP archive",
                    "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
                },
            ),
        },
        "/api/agents/{agent_id}/detail": {
            "get": _op("agents", "Everything about one resident", errors=agent_404)
        },
        "/api/agents/{agent_id}/autobiography": {
            "get": _op(
                "agents",
                "Autobiography written from the resident's memories (one model call)",
                errors={"400": "Invalid agent id", "502": "The model call failed"},
            ),
            "post": _op(
                "agents",
                "Enqueue an autobiography job; returns {job_id} immediately",
                body=_obj(provider=_d(STR, "Optional LLM provider override")),
                errors={"400": "Invalid agent id", "409": "An autobiography is already running"},
            ),
        },
        "/api/agents/{agent_id}/autobiography/download": {
            "get": _op(
                "agents",
                "Download the saved autobiography as a Markdown attachment",
                response={"description": "Markdown", "content": {"text/markdown": {"schema": STR}}},
                errors={"404": "尚未生成自传"},
            )
        },
        "/api/agents/{agent_id}/life-prediction": {
            "get": _op(
                "agents",
                "Latest life prediction on disk (the resident's narrated future)",
                errors={"400": "Invalid agent id", "404": "尚未生成人生预测"},
            ),
            "post": _op(
                "agents",
                "Enqueue a life-prediction job; returns {job_id} immediately",
                body=_obj(
                    direction=_d(STR, "Optional 人生大致走向 — the arc the life takes"),
                    randomness=_d(INT, "人生随机性, 0–100 (default 50)"),
                    turbulence=_d(INT, "时代动荡性, 0–100 (default 50)"),
                ),
                errors={"400": "Invalid agent id", "409": "A life prediction is already running"},
            ),
        },
        "/api/agents/{agent_id}/life-prediction/jobs/{job_id}": {
            "get": _op("agents", "Poll a life-prediction job", ok=JOB, errors={"404": "Unknown job"})
        },
        "/api/agents/{agent_id}/life-prediction/download": {
            "get": _op(
                "agents",
                "Download the saved life prediction as a Markdown attachment",
                response={"description": "Markdown", "content": {"text/markdown": {"schema": STR}}},
                errors={"404": "尚未生成人生预测"},
            )
        },
        "/api/agents/{agent_id}/memory": {
            "get": _op("agents", "Memories, summary and tag counts"),
            "post": _op("agents", "Append a memory", body=_obj(("text",), text=STR, kind=STR)),
        },
        "/api/agents/{agent_id}/goals": {
            "get": _op("agents", "Goal tree"),
            "post": _op("agents", "Replace the goal tree", body=OBJ, errors={"400": "Invalid goals"}),
        },
        "/api/agents/{agent_id}/relationships": {
            "post": _op("agents", "Write social ties", body=_obj(relations=_arr(OBJ), removed=INT_LIST))
        },
        "/api/agents/{agent_id}/finance": {"post": _op("agents", "Write accounts", body=_obj(accounts=OBJ))},
        "/api/skills/residents/{agent_id}": {
            "get": _op(
                "agents",
                "Resident skill contents, revisions and work history",
                description="Private versions are oldest first. Library availability does not imply use. "
                "Work rows use submission time and the skill IDs recorded in the final result.",
                ok=_obj(
                    agent_id=INT,
                    scope=OBJ,
                    private_skills=_arr(OBJ),
                    skills=_arr(OBJ),
                    work=_arr(OBJ),
                    work_unavailable=BOOL,
                ),
                errors=agent_404,
            )
        },
        "/api/skills": {"get": _op("agents", "Skill library", ok=_obj(skills=_arr(OBJ)))},
        "/api/relationships/friends": {
            "post": _op(
                "agents",
                "Make a group of residents mutual friends",
                body=_obj(("agent_ids",), agent_ids=INT_LIST),
            )
        },
        "/api/interview": {
            "post": _op(
                "agents",
                "Interview one resident (runs `generative_city_sim.py interview`)",
                body=_obj(
                    ("agent_id", "questions"),
                    agent_id=INT,
                    questions={"oneOf": [STR, STR_LIST]},
                    context=STR,
                    timeout=_d(INT, "Seconds, default 300"),
                    scope=_obj(world=STR, city=STR),
                    history=_arr(_obj(question=STR, answer=STR)),
                    follow_up=_obj(question=STR, answer=STR),
                ),
                ok=_obj(returncode=INT, stdout=STR, stderr=STR, answers=_arr(_obj(question=STR, answer=STR))),
            )
        },
        # Isolated synthetic HBE workers share the normal run admission limits.
        "/api/hbe/runs": {
            "get": _op(
                "run", "List owned HBE attempts in the active world", ok=_obj(runs=_arr(OBJ), can_manage=BOOL)
            )
        },
        "/api/hbe/view": {
            "get": _op(
                "run",
                "Read committed activities and decisions for an owned HBE resident",
                query=[
                    _q("id", "Attempt id", required=True),
                    _q("agent", "Resident id; defaults to first"),
                    _q("page", "Zero-based page, 32 rows per table", INT),
                ],
                errors={"400": "Invalid view parameters", "404": "Attempt or resident not found"},
            )
        },
        "/api/hbe/run": {
            "get": _op(
                "run",
                "Read an owned HBE attempt",
                query=[_q("id", "Attempt id", required=True)],
                errors={"404": "Run not found"},
            )
        },
        "/api/hbe/download": {
            "get": _op(
                "run",
                "Download an owned HBE artifact",
                query=[
                    _q("id", "Attempt id", required=True),
                    _q(
                        "artifact",
                        "manifest, metrics, validation, performance, report, mobile_compute, episodes or decisions",
                        required=True,
                    ),
                ],
                response={
                    "description": "Artifact",
                    "content": {"application/octet-stream": {"schema": STR}},
                },
                errors={"404": "Run or artifact not found"},
            )
        },
        "/api/hbe/start": {
            "post": _op(
                "run",
                "Start or queue an offline synthetic HBE experiment",
                status="202",
                body=_obj(
                    config=OBJ, disruption=BOOL, mobile=_obj(("mode", "agents"), mode=STR, agents=STR_LIST)
                ),
                description="Optional mobile mode (shadow or trusted) runs baseline synthetic routines for up to 128 residents. Dashboard limits are 1000 agents, 365 days and 30000 agent-days.",
                errors={
                    "400": "Invalid or unsupported configuration",
                    "403": "World owner required",
                    "409": "World is busy",
                },
            )
        },
        "/api/hbe/mobile/release": {
            "post": _op(
                "run",
                "Release this device's unsubmitted leases",
                body=_obj(("id", "token"), id=STR, token=STR),
            )
        },
        "/api/hbe/mobile/leave": {
            "post": _op(
                "run", "Release this device authorization", body=_obj(("id", "token"), id=STR, token=STR)
            )
        },
        "/api/hbe/mobile/resume": {
            "post": _op(
                "run",
                "Read device receipts and execution totals",
                body=_obj(("id", "token"), id=STR, token=STR, tasks=_arr(OBJ)),
            )
        },
        "/api/hbe/mobile/results": {
            "post": _op(
                "run",
                "Return computed proposals with lease and revision",
                body=_obj(("id", "token", "answers"), id=STR, token=STR, answers=_arr(OBJ)),
            )
        },
        "/api/hbe/mobile/claim": {
            "post": _op(
                "run",
                "Lease a batch of routine decisions",
                body=_obj(("id", "token", "version"), id=STR, token=STR, version=STR),
            )
        },
        "/api/hbe/mobile/devices": {
            "post": _op("run", "List device authorizations for an owned attempt", body=_obj(("id",), id=STR))
        },
        "/api/hbe/mobile/revoke": {
            "post": _op(
                "run", "Revoke a device or invitation", body=_obj(("id", "device"), id=STR, device=STR)
            )
        },
        "/api/hbe/mobile/exchange": {
            "post": _op(
                "run",
                "Exchange a one-use invitation for an attempt-scoped credential",
                body=_obj(("id", "code"), id=STR, code=STR, retry_key=STR),
            )
        },
        "/api/hbe/mobile/invite": {
            "post": _op(
                "run",
                "Create a ten-minute resident-scoped device invitation",
                body=_obj(("id", "agents"), id=STR, agents=STR_LIST),
            )
        },
        "/api/hbe/resume": {
            "post": _op(
                "run",
                "Recover an owned HBE run into a new attempt",
                status="202",
                body=_obj(("id",), id=STR),
                errors={"404": "Run not found", "409": "World is busy or no state exists"},
            )
        },
        "/api/hbe/stop": {
            "post": _op(
                "run",
                "Cancel a queued HBE attempt or request a committed-boundary stop",
                body=_obj(("id",), id=STR),
                errors={"404": "Run not found", "409": "Worker is starting"},
            )
        },
        # runs
        "/api/run/status": {
            "get": _op(
                "run",
                "Run state, queue position, incremental log and recent simulation recaps",
                query=[
                    _q("log_offset", "Return log lines after this byte offset", INT),
                    _q("recap_after", "Only return recaps newer than this simulation ID"),
                    _q("recap_only", "Omit the log and return only simulation identity and recaps", BOOL),
                ],
                ok=_obj(
                    simulation_id={"type": ["string", "null"]},
                    recap_scope=STR,
                    recaps=_d(_arr(OBJ), "Up to eight recent results in this world, oldest first"),
                ),
            )
        },
        "/api/run/log/export": {
            "get": _op(
                "run",
                "The run log as a Markdown download",
                response={"description": "Markdown", "content": {"text/markdown": {"schema": STR}}},
            )
        },
        "/api/run/start": {
            "post": _op(
                "run",
                "Start (or queue) a simulation in the active world",
                body=_obj(
                    config=_d(OBJ, "Config patch saved first"), reset=_d(BOOL, "Reset before starting")
                ),
                errors={"409": "A simulation is already running or queued"},
            )
        },
        "/api/run/stop": {"post": _op("run", "Stop the simulation")},
        "/api/run/schedule": {
            "post": _op(
                "run",
                "Start a simulation later",
                body=_obj(("at",), at=_d(STR, "ISO time or HH:MM"), config=OBJ, reset=BOOL),
            )
        },
        "/api/run/schedule/cancel": {"post": _op("run", "Cancel the scheduled start")},
        "/api/analytics/runs": {
            "get": _op("analytics", "Runs that can be analysed", ok=_obj(runs=_arr(OBJ)))
        },
        "/api/analytics/system": {"get": _op("analytics", "Cross-world system summary", ok=OBJ)},
        "/api/analytics/{section}": {
            "get": _op(
                "analytics",
                "One analytics section of a run",
                query=[_q("run", "Run id from /api/analytics/runs (omitted: the current run)")],
                errors={"404": "Unknown run or section"},
            )
        },
        "/api/trace/meta": {"get": _op("trace", "Latest trace: output directory, residents, frames")},
        "/api/trace/data": {"get": _op("trace", "Latest trace frames")},
        "/api/replay/runs": {"get": _op("trace", "Archived runs", ok=_obj(runs=_arr(OBJ)))},
        # life events
        "/api/life-events": {
            "get": _op(
                "life-events",
                "Life event templates and history in the active world",
                ok=_obj(templates=_arr(OBJ), events=_arr(OBJ), severity_state_amplify=NUM),
            ),
            "post": _op(
                "life-events",
                "Queue a life event",
                body=_obj(
                    title=STR,
                    description=STR,
                    severity=NUM,
                    agent_id=INT,
                    agent_ids=_d(INT_LIST, "Target resident IDs. An empty list targets all residents."),
                    resident_scope=OBJ,
                    schedule_mode={"type": "string", "enum": ["immediate", "scheduled"]},
                    day=INT,
                    time=STR,
                    state_effects=OBJ,
                    impact_tags=STR_LIST,
                    template_key=STR,
                    candidate_key=_d(STR, "Key from /api/life-events/candidates. Requires one resident."),
                    new_job=STR,
                ),
                ok=_obj(("event", "events"), event=OBJ, events=_arr(OBJ)),
                errors={"400": "Invalid target, scope, schedule, severity or candidate"},
            ),
        },
        "/api/life-events/cancel": {
            "post": _op(
                "life-events",
                "Cancel one pending life event in the active world and keep its history",
                body=_obj(("id",), id=STR, resident_scope=OBJ),
                ok=_obj(("event", "events"), event=OBJ, events=_arr(OBJ)),
                errors={
                    "400": "Invalid event ID or resident scope",
                    "404": "Event not found in the active world",
                    "409": "Event ID is ambiguous or the event is no longer pending",
                },
            )
        },
        "/api/life-events/candidates": {
            "get": _op(
                "life-events",
                "Life events that fit one resident's situation",
                query=[_q("agent_id", "Resident id", INT, required=True), _q("limit", "Max candidates", INT)],
                errors={"400": "agent_id is required", "404": "Agent not found"},
            )
        },
        # todo board
        "/api/todos": {
            "get": _op("todos", "The todo board"),
            "post": _op("todos", "Replace every item", body=_obj(("items",), items=_arr(OBJ))),
        },
        "/api/todos/create": {"post": _op("todos", "Add an item", body=OBJ)},
        "/api/todos/update": {"post": _op("todos", "Change an item", body=_obj(("id",), id=STR))},
        "/api/todos/clear": {"post": _op("todos", "Remove every item")},
        "/api/todos/create-form": {
            "post": _op(
                "todos",
                "Add an item from an HTML form; redirects to /board",
                body=OBJ,
                form=True,
                status="303",
                response={"description": "Redirect to /board"},
            )
        },
        "/api/fos-export": {
            "post": _op(
                "trace",
                "Write a Frame-of-Science prompt from a run's output (one model call)",
                body=_obj(output_dir=STR, hint=STR, english=BOOL),
            )
        },
        # collaboration (gaworld/collaboration)
        "/api/collaboration/sessions": {
            "get": _op(
                "collaboration",
                "Discussion / cooperation sessions",
                query=[_q("kind", "discussion | cooperation"), _q("status", "Filter by status")],
            ),
            "post": _op(
                "collaboration",
                "Start a session",
                body=_obj(
                    ("kind", "agent_ids"),
                    kind={"type": "string", "enum": ["discussion", "cooperation"]},
                    agent_ids=INT_LIST,
                    topic=_d(STR, "discussion"),
                    max_rounds=_d(INT, "discussion, default 6"),
                    task=_d(STR, "cooperation"),
                    leader_id=_d(INT, "cooperation"),
                    role_overrides=_d(OBJ, "cooperation: agent id → role"),
                    organization_method_id=_d(STR, "Owned organization method ID"),
                    organization_method_version=_d(INT, "Immutable organization version"),
                ),
            ),
        },
        "/api/collaboration/sessions/{session_id}": {"get": _op("collaboration", "One session")},
        "/api/collaboration/sessions/{session_id}/events": {
            "get": _op(
                "collaboration",
                "Session events after a sequence number",
                query=[_q("after", "Sequence number", INT)],
            )
        },
        **{
            f"/api/collaboration/sessions/{{session_id}}/{action}": {
                "post": _op("collaboration", f"{action.capitalize()} a session")
            }
            for action in ("pause", "resume", "cancel")
        },
        # crowdsourcing (gaworld/crowdsourcing)
        "/api/crowdsourcing/strategies": {
            "get": _op(
                "crowdsourcing",
                "Coordination mechanisms a crowd can run under, with limits and defaults",
            )
        },
        "/api/crowdsourcing/sessions": {
            "get": _op(
                "crowdsourcing",
                "Crowdsourcing sessions",
                query=[_q("status", "Filter by status")],
            ),
            "post": _op(
                "crowdsourcing",
                "Start a crowd session",
                body=_obj(
                    ("task", "agent_ids"),
                    task=STR,
                    agent_ids=INT_LIST,
                    criteria=_d(STR, "Optional rubric for the judge"),
                    strategy={
                        "type": "string",
                        "enum": ["market", "vote", "elite", "debate"],
                        "description": (
                            "market = market-based bidding (arXiv:2610.22322), "
                            "vote = crowd voting, elite = tournament, debate = critique"
                        ),
                    },
                    rounds=_d(INT, "Rounds to run"),
                    participants_per_round=_d(INT, "How many residents act per round"),
                    prune=_d(
                        OBJ,
                        "Cross-round filtering: {enabled, keep, explore_ratio}",
                    ),
                ),
            ),
        },
        "/api/crowdsourcing/sessions/{session_id}": {"get": _op("crowdsourcing", "One crowd session")},
        "/api/crowdsourcing/sessions/{session_id}/events": {
            "get": _op(
                "crowdsourcing",
                "Session events after a sequence number",
                query=[_q("after", "Sequence number", INT)],
            )
        },
        "/api/crowdsourcing/sessions/{session_id}/rounds": {
            "get": _op(
                "crowdsourcing",
                "Full per-round trajectory: bids, attempts, scores, survivors",
            )
        },
        **{
            f"/api/crowdsourcing/sessions/{{session_id}}/{action}": {
                "post": _op("crowdsourcing", f"{action.capitalize()} a crowd session")
            }
            for action in ("pause", "resume", "cancel")
        },
        # kernel (gaworld/apps/kernel_api.py)
        "/api/interventions": {
            "get": _op(
                "kernel",
                "List interventions available to the running simulation",
                query=[_q("name", "Filter pending and applied requests by intervention name")],
                ok=_obj(
                    running=BOOL,
                    can_write=BOOL,
                    registered=STR_LIST,
                    pending=_arr(INTERVENTION_REQUEST),
                    applied=_arr(INTERVENTION_REQUEST),
                ),
            )
        },
        "/api/interventions/{key}": {
            "get": _op(
                "kernel",
                "Poll one queued request",
                ok=INTERVENTION_REQUEST,
                errors={"404": "Unknown request id"},
            ),
            "post": {
                "tags": ["kernel"],
                "summary": "Queue an intervention for the running simulation",
                "description": "`key` is the intervention name; the JSON body is its keyword arguments. "
                "Applied at the next simulation tick through `controller.intervene` and audited "
                "to the `controller.intervention` record table. Built-ins: `set_agent_state` "
                "(agent_id, key, value), `update_config` (path, value), `remove_agent` "
                "(agent_id), `inject_life_event`, `inject_info_item` (source_id, title, "
                "excerpt?, url?); plugins may register more — see `GET /api/interventions`.",
                "requestBody": {"required": False, "content": {"application/json": {"schema": OBJ}}},
                "responses": {
                    "202": _json(INTERVENTION_REQUEST, "Queued"),
                    "404": _json(
                        {"allOf": [ERROR, _obj(registered=STR_LIST)]},
                        "Name not registered by the running simulation",
                    ),
                    "409": _err("No simulation is running"),
                },
            },
        },
        "/api/events/stream": {
            "get": _op(
                "kernel",
                "Server-Sent Events feed of Recorder rows",
                description="Every row appended to `output/records/<table>.jsonl` after the connection "
                "opens is sent as one event whose `event:` is the table name and `data:` "
                "the row JSON. Common tables: `agent.step`, `controller.intervention`, "
                "`controller.intervention_failed`, `infosources.injected`, "
                "`infosources.read`, `traffic.tick`. Keep-alive comment every 15 s.",
                query=[_q("tables", "Comma-separated table names to include (default: all)")],
                response={"description": "Event stream", "content": {"text/event-stream": {"schema": STR}}},
            )
        },
    }


# -- data panels: information, economy, family, homes, settings, external systems ---


def _panels() -> dict[str, Any]:
    feed_entry = _obj(
        id=INT, author_id=INT, day=INT, time_str={"type": ["string", "null"]}, name=STR, body=STR
    )
    feed_comment = _obj(**feed_entry["properties"], reply_to={"anyOf": [feed_entry, {"type": "null"}]})
    return {
        "/api/resident-feed/posts": {
            "get": _op(
                "resident-feed",
                "Active world's resident posts, newest first",
                errors={"400": "Invalid cursor or limit", "409": "Active world changed"},
                query=[
                    _q("before", "Exclusive post cursor", INT),
                    _q("limit", "Page size, 1–100", INT),
                    _q("scope", "Expected active feed, from an earlier page"),
                ],
                ok=_obj(
                    scope=STR,
                    posts=_arr(OBJ),
                    next_before={"type": ["integer", "null"]},
                    enabled=BOOL,
                    can_configure=BOOL,
                ),
            )
        },
        "/api/resident-feed/thread": {
            "get": _op(
                "resident-feed",
                "One post and its comments, oldest first",
                query=[
                    _q("id", "Post ID", INT, required=True),
                    _q("after", "Exclusive comment cursor", INT),
                    _q("scope", "Expected active feed"),
                    _q("limit", "Page size, 1–100", INT),
                ],
                ok=_obj(post=OBJ, replies=_arr(feed_comment), next_after={"type": ["integer", "null"]}),
                errors={
                    "400": "Invalid ID, cursor or limit",
                    "404": "Post not found in this world",
                    "409": "Active world changed",
                },
            )
        },
        "/api/infosources/sources": {"get": _op("infosources", "Source registry with cache counts")},
        "/api/infosources/feed": {
            "get": _op(
                "infosources",
                "Cached items",
                query=[
                    _q("source_id", "Only this source"),
                    _q("limit", "Max items", {"type": "integer", "default": 20}),
                ],
            )
        },
        "/api/infosources/diets": {
            "get": _op(
                "infosources",
                "Residents' media diets",
                query=[_q("agent_id", "Only this resident")],
                errors={"404": "No diet for that resident"},
            )
        },
        "/api/infosources/reads": {
            "get": _op(
                "infosources",
                "Feed reads (`infosources.read`), newest first",
                query=[
                    _q("url", "Item URL, e.g. gaworld://injected/1"),
                    _q("source_id", "Source"),
                    _q("agent_id", "Resident"),
                    _q("limit", "Max rows", {"type": "integer", "default": 100}),
                ],
            )
        },
        "/api/background/draft": {
            "post": _op(
                "agents",
                "Generate an editable multi-indicator proposal without running a scenario",
                body=_obj(("description", "provider"), description=STR, provider=STR, size=INT, seed=INT),
            ),
        },
        "/api/background/scenarios": {
            "get": _op("agents", "List visible background scenarios and interview providers"),
            "post": _op(
                "agents",
                "Run a bus scenario or an additive daily indicator experiment",
                status="201",
                body=_obj(
                    size=INT,
                    seed=INT,
                    kind={"type": "string", "enum": ["bus", "event"]},
                    day=INT,
                    event=_obj(
                        ("title",),
                        title=STR,
                        indicators=_arr(BACKGROUND_INDICATOR),
                        **BACKGROUND_INDICATOR["properties"],
                    ),
                    closure_line=INT,
                    closure_start=INT,
                    closure_end=INT,
                    paired=BOOL,
                ),
            ),
        },
        "/api/background/view": {
            "get": _op(
                "agents",
                "Read district impacts and individual commute or custom indicator history",
                query=[
                    _q("scenario", "Scenario ID or active", required=True),
                    _q("district", "Home district", INT),
                    _q("indicator", "Zero-based event indicator index", INT),
                    _q("offset", "Resident page offset", INT),
                    _q("resident", "Selected resident number", INT),
                ],
            ),
        },
        "/api/background/advance": {
            "post": _op(
                "agents",
                "Advance a console scenario to the given absolute day",
                body=_obj(("scenario", "day"), scenario=STR, day=INT),
            ),
        },
        "/api/background/interview": {
            "post": _op(
                "agents",
                "Interview a resident and save their commute decision or their matched bus or indicator scenario answers",
                body=_obj(
                    ("scenario", "day", "resident", "provider", "request_id"),
                    scenario=STR,
                    day=INT,
                    resident=INT,
                    provider=STR,
                    request_id=STR,
                    question=STR,
                ),
            ),
        },
        "/api/resident-lifecycle": {
            "get": _op(
                "agents",
                "Read the living and archived residents of the active world",
                query=[_q("id", "Resident id for family and healthcare history", {"type": "integer"})],
            ),
        },
        "/api/education/schools": {
            "get": _op(
                "education",
                "School places and graduation cohorts in the active world",
                query=[
                    _q("cohort", "Filter the cohort metrics by intake day", {"type": "integer"}),
                    _q(
                        "view",
                        "University programs or a configuration preview before the first run",
                        {**STR, "enum": ["university"]},
                    ),
                    _q("program", "University program ID to include its student and applicant roster"),
                ],
            )
        },
        "/api/education/resident": {
            "get": _op(
                "education",
                "Enrollment, course evidence, graduation and tuition in the active world",
                query=[_q("id", "Resident id", {"type": "integer"}, required=True)],
            )
        },
        "/api/media/outlets": {"get": _op("media", "The city's media, with what each has carried")},
        "/api/media/messages": {
            "get": _op(
                "media",
                "Published messages and settled reach (null until reported), newest first",
                query=[
                    _q("outlet_id", "Only this outlet"),
                    _q("day", "Only this sim day"),
                    _q("limit", "Max messages", {"type": "integer", "default": 50}),
                ],
            )
        },
        "/api/media/reads": {
            "get": _op(
                "media",
                "Who read what (`media.read`), newest first",
                query=[
                    _q("message_id", "One message"),
                    _q("outlet_id", "One outlet"),
                    _q(
                        "published_day",
                        "Identify an airing with outlet_id and message_id. Ambiguous legacy reads are omitted.",
                        {"type": "integer", "minimum": 0},
                    ),
                    _q("agent_id", "One resident"),
                    _q("limit", "Max rows", {"type": "integer", "default": 100}),
                ],
            )
        },
        "/api/media/stats": {
            "get": _op(
                "media",
                "Daily reach: how many residents each message reached",
                query=[_q("day", "One sim day")],
                errors={"404": "No stats for that day"},
            )
        },
        "/api/media/publish": {
            "post": _op(
                "media",
                "Publish a message through the running simulation",
                status="202",
                body=_obj(
                    ("title",),
                    outlet=STR,
                    title={**STR, "minLength": 1, "maxLength": 160},
                    body={**STR, "maxLength": 4000},
                    topic={**STR, "enum": list(TOPICS)},
                    tone={**NUM, "minimum": -1, "maximum": 1},
                    importance={**NUM, "minimum": 0, "maximum": 1},
                    broadcast=BOOL,
                ),
                errors={
                    "400": "Invalid message fields",
                    "404": "Unknown outlet",
                    "409": "No simulation is running or publishing is disabled",
                },
                description="Queued as the `media.publish` intervention and applied at the "
                "simulation's next tick. `broadcast: true` makes it a city-wide notice "
                "that every resident sees; `tone` (-1…1) and `importance` (0…1) decide "
                "how hard it lands on the readers who do see it.",
            )
        },
        "/api/bench/run": {
            "post": _op(
                "bench",
                "Start a benchmark job (one at a time)",
                status="202",
                ok=BENCH_JOB,
                description="Options mirror the CLIs `benchmark/gaworld_bench.py` (kind=bench), "
                "`benchmark/rubric_bench.py` (kind=rubric) and `benchmark/rubric_calibrate.py` "
                "(kind=calibration: `judge`, `set`, `judges` — the judge ensemble scores a "
                "calibration set). Unknown options are rejected; path options must stay inside "
                "the repository.",
                body=_obj(
                    ("kind",),
                    kind={"type": "string", "enum": ["bench", "rubric", "calibration"]},
                    track={"type": "string", "enum": ["A", "B", "C", "D"]},
                    all=BOOL,
                    synthetic=BOOL,
                    output_dir=STR,
                    games_dir=_d(STR, "Tracks B and D: archived playground games (default output/games)"),
                    comparisons_root=STR,
                    run=BOOL,
                    days=INT,
                    seed=INT,
                    seeds=_d(STR, "Comma list, e.g. 1,2,3"),
                    resume=BOOL,
                    fast=BOOL,
                    llm_provider=STR,
                    synthetic_mode=STR,
                    judges=STR,
                    samples_per_judge=INT,
                    min_days=INT,
                    ablate=STR,
                    dim=STR,
                    judge=BOOL,
                    set=STR,
                ),
                errors={"400": "Invalid option", "409": "Another job is running"},
            )
        },
        "/api/bench/jobs": {"get": _op("bench", "Recent jobs", ok=_obj(jobs=_arr(BENCH_JOB)))},
        "/api/bench/jobs/{job_id}": {
            "get": _op("bench", "One job", ok=BENCH_JOB, errors={"404": "Unknown job"})
        },
        "/api/bench/scorecard": {"get": _op("bench", "Latest scorecards of both harnesses")},
        "/api/bench/reports": {"get": _op("bench", "Archived report names, newest first")},
        "/api/bench/reports/{name}": {
            "get": _op("bench", "One archived report (Markdown)", errors={"404": "Unknown report"})
        },
        "/api/bench/calibration": {
            "get": _op("bench", "Track R human calibration sets, newest first (tasks, annotators, gate)")
        },
        "/api/bench/calibration/build": {
            "post": _op(
                "bench",
                "Draw a calibration set from a run (stratified over R1–R4, a third corrupted, blind)",
                status="201",
                body=_obj(
                    output_dir=_d(STR, "Default: the active world's run root"),
                    n=_d(INT, "Tasks, 5–100 (default 30)"),
                    seed=INT,
                ),
                errors={"400": "No rubric item has data in that run"},
            )
        },
        "/api/bench/calibration/{set_id}": {
            "get": _op(
                "bench",
                "A set as annotators see it, with only this annotator's labels",
                query=[_q("annotator", "Annotator name")],
                errors={"404": "Unknown set"},
            )
        },
        "/api/bench/calibration/{set_id}/label": {
            "post": _op(
                "bench",
                "Save one label: 0 / 1 / 2, or null for「无法判断」",
                body=_obj(
                    ("annotator", "task_id"),
                    annotator=STR,
                    task_id=STR,
                    score=_d({"type": ["integer", "null"]}, "0, 1, 2 or null"),
                    note=STR,
                ),
                errors={"400": "Bad score or task", "404": "Unknown set"},
            )
        },
        "/api/bench/calibration/{set_id}/analyze": {
            "post": _op(
                "bench",
                "Human–human α, human–judge ρ / QWK and the gate; writes analysis.json",
                errors={"404": "Unknown set"},
            )
        },
        "/api/economy/overview": {
            "get": _op("economy", "Macro state, sector pools, conservation audit, wealth, city ledger")
        },
        "/api/economy/loans": {
            "get": _op("economy", "Agent-to-agent loans, bank debt, two-sided ledger check")
        },
        "/api/economy/ledger": {
            "get": _op(
                "economy",
                "One resident's ledger series",
                query=[_q("agent_id", "Resident id", INT, required=True), _q("limit", "Last N rows", INT)],
                errors={"400": "Bad parameters", "404": "No ledger"},
            )
        },
        "/api/family": {"get": _op("family", "Households overview (alias of /api/family/overview)")},
        "/api/family/overview": {"get": _op("family", "Households, ties and duties")},
        "/api/family/preview": {
            "get": _op("family", "What the generator would build for one resident", query=[AGENT_ID_Q])
        },
        "/api/family/override": {
            "get": _op("family", "Same as /api/family/preview", query=[AGENT_ID_Q]),
            "post": _op(
                "family",
                "Pin (or clear) one resident's family",
                body=_obj(("agent_id",), agent_id=INT, override=OBJ, clear=BOOL),
            ),
        },
        "/api/family/agent": {
            "get": _op(
                "family",
                "One resident's family record (latest run)",
                query=[_q("agent_id", "Resident id", INT, required=True)],
                errors={"404": "No family record"},
            )
        },
        "/api/home": {"get": _op("home", "Residents with a home design")},
        "/api/home/{agent_id}": {
            "get": _op(
                "home",
                "One resident's home design and latest observations",
                query=[_q("tail", "Observations to return", INT)],
                errors={"404": "No home design yet"},
                description=(
                    'The design the run wrote (``source="run"``), or the flat the '
                    "resident would have, rebuilt from the roster when the run never "
                    'touched them (``source="preview"``).'
                ),
            )
        },
        "/api/moltbook/agent": {
            "get": _op(
                "moltbook",
                "One resident's Moltbook account and activity",
                query=[_q("id", "Resident id", INT, required=True)],
            )
        },
        "/api/moltbook/toggle": {
            "post": _op(
                "moltbook",
                "Turn Moltbook on / off for a resident",
                body=_obj(("agent_id",), agent_id=INT, enabled=BOOL, name=STR),
            )
        },
        "/api/moltbook/refresh": {
            "post": _op(
                "moltbook",
                "Fetch a resident's latest Moltbook activity",
                body=_obj(("agent_id",), agent_id=INT),
            )
        },
        "/api/settings/overview": {
            "get": _op("settings", "Every setting, its default, its override (secrets masked)")
        },
        "/api/settings/save": {"post": _op("settings", "Save overrides", body=_obj(config=OBJ))},
        "/api/settings/reset": {
            "post": _op(
                "settings", "Drop some overrides", body=_obj(("paths",), paths=_d(STR_LIST, "Dotted keys"))
            )
        },
        "/api/settings/reset-all": {"post": _op("settings", "Drop every override")},
        "/api/settings/llm/provider": {
            "post": _op(
                "settings",
                "Add or replace a model provider",
                body=_obj(("name", "type"), name=STR, type=STR, config=OBJ),
            )
        },
        "/api/settings/llm/test": {
            "post": _op(
                "settings",
                "One real generation against a saved provider or a draft",
                body=_obj(name=STR, config=_d(OBJ, "Draft provider, tested before saving")),
            )
        },
        "/api/settings/llm/credential": {
            "post": _op(
                "settings",
                "Write-only personal credential scoped to the signed-in account; never returned",
                body=_obj(
                    ("name",),
                    name=STR,
                    action=_d(STR, "save or delete"),
                    api_key={"type": "string", "format": "password", "writeOnly": True},
                ),
            )
        },
        "/api/settings/llm/routing": {
            "post": _op(
                "settings",
                "Select registered model backends in the active owned world",
                body=_obj(("routing",), routing=OBJ),
                errors={"400": "Invalid routing or unknown model", "403": "Select an owned world"},
            )
        },
        "/api/external-systems/overview": {
            "get": _op("external-systems", "Economy, environment and services")
        },
        "/api/external-systems/health": {"get": _op("external-systems", "Reachability of external services")},
        "/api/external-systems/interventions": {
            "get": _op("external-systems", "Scheduled economy interventions"),
            "post": _op(
                "external-systems",
                "Schedule an economy intervention",
                body=_obj(("day",), day=INT, macro=OBJ, sector_delta=OBJ, note=STR),
            ),
        },
        "/api/external-systems/interventions/cancel": {
            "post": _op("external-systems", "Cancel scheduled interventions", body=_obj(id=STR, all=BOOL))
        },
        "/api/external-systems/config": {
            "post": _op("external-systems", "Save external-systems settings", body=_obj(config=OBJ))
        },
        "/api/external-systems/public/governments": {
            "post": _op(
                "external-systems",
                "Add a government, copying another one's policies",
                body=_obj(("id", "name"), id=STR, name=STR, base=STR, description=STR),
                errors={"400": "Invalid id, duplicate id or unknown base"},
            )
        },
        "/api/external-systems/public/governments/delete": {
            "post": _op(
                "external-systems",
                "Remove a government added in the panel",
                body=_obj(("id",), id=STR),
                errors={"400": "Built-in, in use or unknown"},
            )
        },
        "/api/external-systems/public/switch": {
            "post": _op(
                "external-systems",
                "Change the running simulation's government at its next tick",
                body=_obj(("government",), government=STR, note=STR),
                status="202",
                errors={"400": "Unknown government", "409": "No run, or the run has the public sector off"},
            )
        },
        "/api/external-systems/public/decree": {
            "post": _op(
                "external-systems",
                "Promulgate a policy into the running simulation",
                description=(
                    "The lever is set on the government in office and the economy is re-derived "
                    "from the run's base, so the decree changes the rules residents live under "
                    "at the next tick. `value` is a number, or a [lower, upper] pair for "
                    "medical_reimbursement; omit it to put the lever back to neutral."
                ),
                body=_obj(
                    ("lever",),
                    lever=STR,
                    value={"oneOf": [{"type": "number"}, _arr(NUM)]},
                    note=STR,
                    broadcast=BOOL,
                ),
                status="202",
                errors={
                    "400": "Unknown lever or unusable value",
                    "409": "No run, or the run has the public sector off",
                },
            )
        },
        "/api/external-systems/public/broadcast": {
            "post": _op(
                "external-systems",
                "Broadcast a government announcement to every resident",
                description="Every resident reads the announcement once, at their next perception.",
                body=_obj(("message",), message=STR, note=STR),
                status="202",
                errors={"400": "Empty announcement", "409": "No run, or the run has the public sector off"},
            )
        },
        "/api/external-systems/public/fiscal": {
            "get": _op(
                "external-systems",
                "The government's daily books: revenue, outlay, debt and the deficit rule",
            )
        },
        "/api/external-systems/public/metrics": {
            "get": _op(
                "external-systems",
                "The day's performance numbers: unemployment, gini, median income",
            )
        },
        "/api/external-systems/public/commitments": {
            "get": _op(
                "external-systems",
                "The promises in force, and the ones broken",
            )
        },
        "/api/external-systems/public/opinion": {
            "get": _op(
                "external-systems",
                "The day's opinion: support, trust, and the top grievances",
            )
        },
        "/api/external-systems/public/elections": {
            "get": _op(
                "external-systems",
                "Every election held in this world, and who won",
            )
        },
    }


# -- cities and populations -----------------------------------------------------------


def _cities() -> dict[str, Any]:
    scope = [
        _q("kind", "city or country", required=True),
        _q("key", "City slug (empty for default) or country ID"),
    ]
    doc_query = [*scope, _q("id", "Document ID in its owning scope", required=True)]
    city_required = _q("city", "City slug or name", required=True)
    return {
        "/api/place-library": {
            "get": _op(
                "city",
                "Browse place references or search their passages",
                query=[*scope, _q("q", "Search terms")],
            )
        },
        "/api/place-library/document": {"get": _op("city", "Read a place reference", query=doc_query)},
        "/api/place-library/download": {
            "get": _op("city", "Download the uploaded original", query=doc_query)
        },
        "/api/place-library/add": {
            "post": _op(
                "city",
                "Add a note or base64 encoded document",
                body=_obj(
                    ("kind", "key"),
                    kind=STR,
                    key=STR,
                    title=STR,
                    source=STR,
                    text=STR,
                    filename=STR,
                    data=STR,
                ),
            )
        },
        "/api/place-library/remove": {
            "post": _op(
                "city",
                "Remove a reference from its owning library",
                body=_obj(("kind", "key", "id"), kind=STR, key=STR, id=STR),
            )
        },
        "/api/countries": {
            "get": _op("city", "Countries, seed populations and latest city settlements in scope"),
            "post": _op("city", "Create a country", body=_obj(("name",), name=STR, code=STR)),
        },
        "/api/countries/assign": {
            "post": _op(
                "city",
                "Set city affiliation; null restores geographic affiliation",
                body=_obj(("city", "country"), city=STR, country={"type": ["string", "null"]}),
            ),
        },
        "/api/countries/policy": {
            "post": _op(
                "city",
                "Publish a daily national transfer minimum; null withdraws it",
                body=_obj(
                    ("country", "lever", "daily"),
                    country=STR,
                    lever=STR,
                    daily={"type": ["number", "null"], "minimum": 0, "maximum": 10000},
                ),
            ),
        },
        "/api/city": {"get": _op("city", "Cities and the selected one (alias of /api/city/overview)")},
        "/api/city/overview": {
            "get": _op(
                "city",
                "Cities and the selected one",
                ok=_obj(
                    selected=STR,
                    cities=_arr(_obj(slug=STR, name=STR, population=INT, can_populate=BOOL)),
                    population_import=BOOL,
                    max_population_per_request=INT,
                    scales=STR_LIST,
                    presets=STR_LIST,
                ),
            )
        },
        "/api/city/catalogue": {"get": _op("city", "Presets and scales for creating a city")},
        "/api/city/detail": {
            "get": _op("city", "One city bundle", query=[CITY_Q], errors={"404": "Unknown city"})
        },
        "/api/city/agents": {
            "get": _op(
                "city",
                "A city's residents, read straight from its bundle",
                query=[
                    CITY_Q,
                    _q("q", "Search text"),
                    _q("limit", "Page size", INT),
                    _q("offset", "Page offset", INT),
                ],
            )
        },
        "/api/city/agent": {
            "get": _op(
                "city",
                "One resident of a city (read-only)",
                query=[CITY_Q, _q("id", "Resident id", INT, required=True)],
            ),
            "post": _op(
                "city",
                "Add one resident to a city",
                body=_obj(
                    ("city",),
                    city=STR,
                    name=STR,
                    age=INT,
                    gender=STR,
                    job=STR,
                    hukou=STR,
                    education=STR,
                    student_status=STR,
                    income=STR,
                    residence=STR,
                ),
            ),
        },
        "/api/city/map": {"get": _op("city", "A city's road network", query=[city_required])},
        "/api/city/knowledge": {
            "get": _op("city", "A city's knowledge base", query=[city_required]),
            "post": _op("city", "Rebuild the knowledge base", body=_obj(("city",), city=STR, offline=BOOL)),
        },
        "/api/city/region": {
            "get": _op("city", "A city's regional dossier", query=[city_required]),
            "post": _op("city", "Rebuild the regional dossier", body=_obj(("city",), city=STR, offline=BOOL)),
        },
        "/api/city/culture": {
            "get": _op("city", "A city's culture dossier", query=[city_required]),
            "post": _op("city", "Rebuild the culture dossier", body=_obj(("city",), city=STR, offline=BOOL)),
        },
        "/api/city/news": {
            "get": _op("city", "A city's cached news", query=[city_required]),
            "post": _op(
                "city", "Refresh the news", body=_obj(("city",), city=STR, force=BOOL, ttl_hours=NUM)
            ),
        },
        "/api/city/create": {
            "post": _op(
                "city",
                "Create a city from a place name",
                body=_obj(
                    ("name",),
                    name=STR,
                    description=STR,
                    slug=STR,
                    size=INT,
                    seed=INT,
                    scale=STR,
                    preset=STR,
                    offline=_d(BOOL, "No network: procedural map"),
                    force=_d(BOOL, "Overwrite (admin)"),
                ),
            )
        },
        "/api/city/population": {
            "post": _op(
                "city",
                "Generate residents or append a completed population job once to a city",
                body=_obj(
                    ("city",),
                    city=STR,
                    size=INT,
                    seed=INT,
                    replace=BOOL,
                    preset=STR,
                    population_job_id=_d(
                        STR,
                        "Append only. Use the destination slug and omit generation settings. "
                        "IDs and household addresses are reassigned. The same sample can only be "
                        "appended once per city until the roster is explicitly replaced.",
                    ),
                ),
                ok=_obj(
                    city=OBJ,
                    population=_obj(
                        added=INT,
                        total=INT,
                        population_job_id=STR,
                        duplicate=BOOL,
                        rehomed=INT,
                    ),
                ),
                errors={"400": "Invalid request or sample", "403": "Access denied", "404": "Unknown city"},
            )
        },
        "/api/city/migrate": {
            "post": _op(
                "city",
                "Move a resident from one city to another",
                body=_obj(("agent_id", "city"), agent_id=INT, city=STR, from_city=STR, rehome=BOOL),
            )
        },
        "/api/city/select": {
            "post": _op("city", "Make a city the running world (or clear)", body=_obj(city=STR, clear=BOOL))
        },
        "/api/city/delete": {"post": _op("city", "Delete a city bundle", body=_obj(("city",), city=STR))},
        "/api/population/schema": {"get": _op("population", "Population spec schema")},
        "/api/population/jobs/{job_id}": _job("population"),
        "/api/population/recover": {
            "get": _op(
                "population",
                "Recover the same scoped submission",
                query=[_q("request_id", "Original submission identifier", STR)],
            )
        },
        "/api/population/export": {
            "get": _op(
                "population",
                "Export a completed population in this world, defaulting to the last generated sample",
                query=[
                    _q("format", "csv | md | json", {"type": "string", "default": "csv"}),
                    _q("population_job_id", "Exact completed population job ID in this scope"),
                ],
            )
        },
        "/api/population/last": {
            "get": _op("population", "Size of the current user's last population in this world")
        },
        "/api/population/preview": {
            "post": _op("population", "Marginals a spec would produce", body=_obj(spec=OBJ))
        },
        "/api/population/students/preview": {
            "post": _op(
                "population",
                "Preview fictional students for the active world without writes",
                body=_obj(count=INT, seed=INT, student_status=STR),
            ),
        },
        "/api/population/students/append": {
            "post": _op(
                "population",
                "Append the reviewed student sample; reject stale previews",
                body=_obj(("preview_token",), count=INT, seed=INT, student_status=STR, preview_token=STR),
            ),
        },
        "/api/population/generate": {
            "post": _started(
                "population",
                "Generate a population in the active owned world",
                _obj(
                    spec=OBJ,
                    write=_d(BOOL, "Also write files in this world's population directory"),
                    out_dir=STR,
                ),
            )
        },
        "/api/population/group-run": {
            "post": _started(
                "population",
                "Run a population in group mode",
                _obj(
                    source=_d(STR, "last | spec"),
                    spec=OBJ,
                    days=INT,
                    seed=INT,
                    materialization_budget=INT,
                    audit_fraction=NUM,
                    network_coupling=NUM,
                    use_llm=BOOL,
                    provider=STR,
                    cohort_axes=STR_LIST,
                    focal_ids=INT_LIST,
                ),
            )
        },
        "/api/population/validate": {
            "post": _started(
                "population",
                "Validate group mode against agents",
                _obj(spec=OBJ, days=INT, seed=INT, materialization_budget=INT, network_coupling=NUM),
            )
        },
        "/api/import/schema": {"get": _op("import", "Canonical fields, synonyms and formats")},
        "/api/import/jobs/{job_id}": _job("import"),
        "/api/import/preview": {"post": _op("import", "Map and preview an upload", body=_import_body())},
        "/api/import/run": {
            "post": _started(
                "import",
                "Import residents into a city",
                _import_body(city=STR, seed=INT, salt=STR, city_root=STR),
            )
        },
    }


def _import_body(**extra: dict[str, Any]) -> dict[str, Any]:
    return _obj(
        format={"type": "string", "enum": ["csv", "xlsx", "jsonl"]},
        rows=_arr(OBJ),
        headers=STR_LIST,
        file_text=STR,
        file_encoding=_d(STR, "`base64` for binary files"),
        filename=STR,
        content_type=STR,
        mapping=_d(OBJ, "column → canonical field"),
        anonymise=BOOL,
        expand_to=INT,
        **extra,
    )


# -- interviews, research, personas ---------------------------------------------------


def _knowledge_channel() -> dict[str, Any]:
    from gaworld.knowledge.store import MAX_ITEMS

    material = _obj(("title", "source", "text"), title=STR, source=STR, text=STR)
    receipt = _obj(("delivered", "added", "failed"), delivered=INT, added=INT, failed=STR_LIST)
    send = _op(
        "knowledge",
        "Deliver reviewed material to a fixed resident roster",
        body=_obj(
            ("materials", "recipients"),
            mode={"enum": ["selected", "city", "all"]},
            materials={**_arr(material), "minItems": 1, "maxItems": MAX_ITEMS},
            recipients={"type": "object", "additionalProperties": INT_LIST},
        ),
        ok=receipt,
        errors={"400": "Invalid or stale roster", "403": "Unmanageable population"},
    )
    send["responses"]["207"] = _json(receipt, "Some destinations failed; retry the same delivery")
    population = _obj(id=STR, label=STR, agents=_arr(_obj(id=INT, name=STR)))
    return {
        "/api/knowledge/history": {
            "get": _op(
                "knowledge",
                "Delivery receipts for currently manageable populations, newest first",
                query=[_q("before", "Return batches older than this receipt ID", INT)],
                ok=_obj(items=_arr(OBJ), next_before={"type": ["integer", "null"]}),
            )
        },
        "/api/knowledge/legacy": {
            "get": _op(
                "knowledge",
                "Sources and recipients retained from before receipt tracking",
                ok=_obj(items=_arr(OBJ)),
            )
        },
        "/api/knowledge/targets": {
            "get": _op(
                "knowledge",
                "Manageable populations and their residents",
                ok=_obj(active=STR, scopes=_arr(population), max_materials=INT),
            )
        },
        "/api/knowledge/preview": {
            "post": _op(
                "knowledge",
                "Preview search excerpts, an uploaded file or a public URL",
                body=_obj(
                    ("kind",),
                    kind={"enum": ["search", "file", "url"]},
                    query=STR,
                    url=STR,
                    name=STR,
                    data=STR,
                ),
                ok=_obj(("materials",), materials=_arr(material), engine=STR),
            )
        },
        "/api/knowledge/send": {"post": send},
    }


def _studies() -> dict[str, Any]:
    from gaworld.research.game_templates import TEMPLATE_IDS

    planning_errors = {
        "409": "This request_id was already used with different inputs",
        "503": "The job could not be saved and no worker started",
    }
    study_actions = {
        "update": ("Change a study's protocol (before approval)", OBJ, "200"),
        "revise": (
            "Copy a study into an editable draft, optionally following up a scored hypothesis",
            _obj(
                request_id=STR,
                follow_up=_obj(
                    ("kind", "hypothesis_id"),
                    kind={"enum": ["repeat", "design"]},
                    hypothesis_id=STR,
                    repetitions=INT,
                    changes=_obj(
                        statement=STR, measure=STR, treatment=STR, control=STR, direction=STR, aggregation=STR
                    ),
                ),
            ),
            "200",
        ),
        "approve": ("Approve the protocol (optionally run)", _obj(run=BOOL, force=BOOL), "200"),
        "run": ("Run an approved study", None, "202"),
        "pause": ("Pause the running study", None, "200"),
        "resume": ("Resume a paused study", None, "200"),
        "stop": ("Stop the running study", None, "200"),
        "reset": ("Back to the protocol stage (optionally run again)", _obj(run=BOOL), "200"),
        "delete": ("Delete a study", None, "200"),
        "quick": (
            "Create a separately reviewed exploratory daily-brief study",
            _obj(use_current_sample=BOOL),
            "200",
        ),
        "check-provider": (
            "Inspect providers; optionally perform one bounded generation test",
            _obj(provider=STR, probe=BOOL),
            "200",
        ),
    }
    interview_spec = _obj(
        title=STR,
        questions=_arr(OBJ),
        respondents=_d(OBJ, "Who to ask: cities, filters, sample"),
        context=STR,
        provider=STR,
        concurrency=INT,
        session_id=_d(STR, "Follow-up round of this session"),
    )
    return {
        "/api/interview/roster": {
            "get": _op(
                "interview",
                "Who can be interviewed, by city and axis",
                query=[_q("cities", "Comma-separated city slugs"), _q("axes", "Comma-separated axes")],
            )
        },
        "/api/interview/sessions": {"get": _op("interview", "Interview sessions")},
        "/api/interview/sessions/{session_id}": {
            "get": _op("interview", "One session", errors={"404": "Unknown session"})
        },
        "/api/interview/sessions/{session_id}/export": {"get": _op("interview", "A session as Markdown")},
        "/api/interview/jobs": {"get": _op("interview", "Recover the caller's active interview jobs")},
        "/api/interview/jobs/{job_id}": _job("interview"),
        "/api/interview/plan": {
            "post": _op("interview", "Check a round and say who will be asked", body=interview_spec)
        },
        "/api/interview/run": {"post": _started("interview", "Run a round", interview_spec)},
        "/api/interview/delete": {
            "post": _op("interview", "Delete a session", body=_obj(("session_id",), session_id=STR))
        },
        "/api/collaboration/files/{session_id}/artifacts/{filename}": {
            "get": _op("collaboration", "Download a registered artifact from the current owned workspace")
        },
        "/api/collaboration/organization-methods": {
            "get": _op(
                "collaboration",
                "Owned organization method versions",
                query=(_q("include", "Also return the basic organization methods (builtin)"),),
            ),
            "post": _op("collaboration", "Save an untested organization method", body=OBJ, status="201"),
        },
        "/api/collaboration/organization-methods/{method_id}": {
            "get": _op("collaboration", "Read owned method"),
            "post": _op("collaboration", "Create a new immutable method version", body=OBJ, status="201"),
        },
        "/api/research/organization-intelligence/comparisons": {
            "get": _op("research", "Owned organization comparisons"),
            "post": _op("research", "Save comparison settings without model calls", body=OBJ, status="201"),
        },
        "/api/research/organization-intelligence/comparisons/context": {
            "get": _op("research", "Models, current-world residents and supported baselines")
        },
        "/api/research/organization-intelligence/comparisons/summary": {
            "get": _op("research", "Every comparison of this world with its verdict and measured cost")
        },
        **{
            f"/api/research/organization-intelligence/comparisons/{action}": {
                "post": _op("research", summary, body=OBJ)
            }
            for action, summary in (
                ("analyze", "Extract sourced organization rules"),
                ("benchmark", "Validate or generate benchmark data"),
                ("plan", "Estimate cells, calls and the earliest finish without model calls"),
            )
        },
        "/api/research/organization-intelligence/comparisons/{study_id}": {
            "get": _op("research", "Comparison status and paired results")
        },
        **{
            f"/api/research/organization-intelligence/comparisons/{{study_id}}/{action}": {
                "get": _op("research", summary)
            }
            for action, summary in (
                ("results", "Paired question scores"),
                ("export", "Markdown report"),
                ("protocol", "Frozen settings"),
                ("audit", "Owned complete call audit"),
                ("csv", "Per-question scores as CSV"),
            )
        },
        **{
            f"/api/research/organization-intelligence/comparisons/{{study_id}}/{action}": {
                "post": _op(
                    "research",
                    summary,
                    body=OBJ,
                    status="201"
                    if action in {"save-method", "recover", "duplicate"}
                    else "202"
                    if action in {"run", "resume"}
                    else "200",
                )
            }
            for action, summary in (
                ("run", "Start comparison"),
                ("resume", "Resume same comparison"),
                ("pause", "Pause between requests"),
                ("stop", "Terminate comparison"),
                ("recover", "Verify cached responses and save a linked recovery without model calls"),
                ("duplicate", "Copy the frozen settings into a new comparison"),
                ("delete", "Delete this comparison and its evidence"),
                ("save-method", "Save tested method to cooperation library"),
            )
        },
        "/api/research/team-handover": {
            "get": _op("research", "Handover runtime identity and owned zero-provider studies"),
            "post": _op(
                "research",
                "Freeze a zero-provider team handover study",
                body=_obj(("expected_build",), expected_build=STR, seed=INT, seeds=INT),
                status="201",
                errors={"409": "Runtime build handshake mismatch"},
            ),
        },
        "/api/research/team-handover/{study_id}": {
            "get": _op("research", "Durable episode counts, frozen protocol and worker identity")
        },
        **{
            f"/api/research/team-handover/{{study_id}}/{action}": {"get": _op("research", summary)}
            for action, summary in (
                ("protocol", "Download the frozen protocol and build identity"),
                ("results", "Read validated complete cells and raw episode results"),
                ("export", "Export the organization mechanism study report"),
            )
        },
        "/api/research/team-handover/{study_id}/run": {
            "post": _op(
                "research",
                "Start or resume the same frozen zero-provider study",
                body=_obj(("expected_build",), expected_build=STR),
                status="202",
                errors={"409": "Frozen build handshake mismatch"},
            )
        },
        "/api/research/team-handover/{study_id}/pause": {
            "post": _op("research", "Pause after atomic episode commit and retain the task graph", body=OBJ)
        },
        "/api/research/organization-intelligence": {
            "get": _op("research", "The old organization intelligence records and the models they used"),
        },
        "/api/research/organization-intelligence/{study_id}": {
            "get": _op("research", "Frozen protocol, objective results and live telemetry")
        },
        "/api/research/organization-intelligence/{study_id}/run": {
            "post": _op("research", "Start a frozen study once with its pinned model", body=OBJ, status="202")
        },
        "/api/research/organization-intelligence/{study_id}/stop": {
            "post": _op("research", "Stop at the next model request boundary", body=OBJ)
        },
        "/api/research/organization-intelligence/{study_id}/recover": {
            "post": _op(
                "research",
                "Freeze a linked recovery draft with verified cached responses; no model calls",
                body=OBJ,
                status="201",
            )
        },
        "/api/research/organization-intelligence/{study_id}/logs": {
            "get": _op("research", "Read owned study audit log", query=[_q("offset", "Byte offset", INT)])
        },
        "/api/research/organization-intelligence/{study_id}/export": {
            "get": _op("research", "Export the study report as Markdown")
        },
        "/api/research/batches": {
            "get": _op("research", "Owned experiment batches"),
            "post": _op(
                "research",
                "Freeze a model/city/repetition matrix without running models",
                status="201",
                body=_obj(
                    ("study_id", "providers", "cities"),
                    study_id=STR,
                    providers=STR_LIST,
                    cities=STR_LIST,
                    repeats=INT,
                    seed=INT,
                    seed_strategy={"type": "string", "enum": ["vary", "fixed"]},
                    sample_size=INT,
                ),
            ),
        },
        "/api/research/batches/context": {
            "get": _op("research", "Available models, cities and batch limits")
        },
        "/api/research/batches/import": {
            "post": _op("research", "Import a portable experiment without running it", status="201", body=OBJ)
        },
        "/api/research/batches/{batch_id}": {
            "get": _op("research", "Batch progress and run-level comparison", errors={"404": "Unknown batch"})
        },
        "/api/research/batches/{batch_id}/report": {"get": _op("research", "Batch report as Markdown")},
        "/api/research/batches/{batch_id}/export": {
            "get": _op("research", "Portable Python experiment ZIP as base64 JSON")
        },
        **{
            f"/api/research/batches/{{batch_id}}/{action}": {
                "post": _op(
                    "research",
                    summary,
                    body=body,
                    status=status,
                    errors={"404": "Unknown batch", "400": "Invalid batch", "409": "Batch capacity reached"},
                )
            }
            for action, summary, body, status in (
                (
                    "run",
                    "Approve and run pending cells; retain every previous attempt",
                    _obj(retry_failed=BOOL),
                    "202",
                ),
                ("pause", "Pause batch and active child", OBJ, "200"),
                ("resume", "Resume batch and active child", OBJ, "200"),
                ("stop", "Stop batch and preserve completed results", OBJ, "200"),
                ("compare", "Compare a selected subset of cells", _obj(cells=STR_LIST), "200"),
            )
        },
        # The critique and the manuscript: batch paths.
        "/api/research/batches/{batch_id}/audit": {
            "get": _op("research", "One batch's critique", errors={"404": "Unknown batch"}),
            "post": _op(
                "research",
                "Run the batch critique (background job)",
                status="202",
                errors={"404": "Unknown batch", "400": "No scored results available"},
            ),
        },
        "/api/research/batches/{batch_id}/manuscript": {
            "get": _op("research", "One batch's manuscript", errors={"404": "Unknown batch"}),
            "post": _op(
                "research",
                "Write the batch manuscript (background job)",
                status="202",
                errors={"404": "Unknown batch", "400": "No scored results available"},
            ),
        },
        "/api/research/batches/{batch_id}/submission": {
            "get": _op(
                "research",
                "One batch's submission draft; refused when the critique says do not publish",
                errors={
                    "404": "Unknown batch",
                    "400": "Review blocked submission or the document versions differ",
                },
            )
        },
        "/api/research/context": {
            "get": _op(
                "research",
                "What the workbench can build on (features, cities)",
                query=[
                    _q("request_id", "Recover this scoped planning submission, including its terminal result")
                ],
            )
        },
        "/api/research/plans": {"get": _op("research", "Saved plans")},
        "/api/research/plans/{plan_id}": {"get": _op("research", "One plan", errors={"404": "Unknown plan"})},
        "/api/research/plans/{plan_id}/export": {"get": _op("research", "A plan as Markdown")},
        "/api/research/plans/{plan_id}/update": {
            "post": _op(
                "research",
                "Edit an owned plan and retain its previous version",
                body=_obj(("plan",), plan=OBJ),
            )
        },
        "/api/research/jobs/{job_id}": _job("research"),
        "/api/research/digest": {
            "post": _started(
                "research",
                "Read a paper into an editable digest",
                _obj(
                    ("text",),
                    text=STR,
                    title=STR,
                    language=STR,
                    provider=STR,
                    request_id=_d(STR, "Optional idempotency key, 8–80 letters/digits/underscores/hyphens"),
                ),
                errors=planning_errors,
            )
        },
        "/api/research/analyze": {
            "post": _started(
                "research",
                "Plan a study for an idea or a paper",
                _obj(
                    ("text",),
                    text=STR,
                    title=STR,
                    kind={"type": "string", "enum": ["idea", "paper"]},
                    digest=_d(OBJ, "Edited digest from /digest"),
                    request_id=_d(
                        STR, "Optional scoped idempotency key for refresh and lost-response recovery"
                    ),
                    language=STR,
                    provider=STR,
                ),
                errors=planning_errors,
            )
        },
        "/api/research/extract": {
            "post": _op(
                "research",
                "Text out of an uploaded paper",
                body=_obj(("data",), data=_d(STR, "Base64 file contents"), name=STR),
            )
        },
        "/api/research/delete": {
            "post": _op("research", "Delete a plan", body=_obj(("plan_id",), plan_id=STR))
        },
        "/api/research/studies": {
            "get": _op("research", "Studies in the caller's workspace"),
            "post": _started(
                "research",
                "Compile a plan's design into a pre-registered study",
                _obj(
                    ("plan_id",),
                    plan_id=STR,
                    design_index=INT,
                    autopilot=BOOL,
                    provider=STR,
                    request_id=_d(
                        STR, "Optional scoped idempotency key for refresh and lost-response recovery"
                    ),
                ),
                errors=planning_errors,
            ),
        },
        "/api/research/studies/{study_id}": {
            "get": _op("research", "One study", errors={"404": "Unknown study"})
        },
        "/api/research/studies/{study_id}/report": {"get": _op("research", "A study's report as Markdown")},
        "/api/research/studies/{study_id}/logs": {
            "get": _op(
                "research",
                "Incremental logs for one owned study attempt",
                query=[
                    _q("seed", "Seed; omit for stage events"),
                    _q("world", "Condition id"),
                    _q("kind", "events, run, reset or survey"),
                    _q("offset", "Byte cursor"),
                    _q("file_id", "File identity from previous response"),
                ],
                errors={"404": "Unknown study", "400": "Invalid source or cursor"},
            )
        },
        **{
            f"/api/research/studies/{{study_id}}/{action}": {
                "post": _op(
                    "research",
                    summary,
                    body=body,
                    status=status,
                    errors={"404": "Unknown study", "409": "Study concurrency limit reached"},
                )
            }
            for action, (summary, body, status) in study_actions.items()
        },
        # The critique and the manuscript: study paths.
        "/api/research/studies/{study_id}/audit": {
            "get": _op("research", "One study's critique", errors={"404": "Unknown study"}),
            "post": _op(
                "research",
                "Run the critique (background job)",
                status="202",
                errors={"404": "Unknown study", "400": "No scored results available"},
            ),
        },
        "/api/research/studies/{study_id}/manuscript": {
            "get": _op(
                "research",
                "Read the saved study draft and its submission status",
                ok=_obj(
                    study_id=STR,
                    markdown=STR,
                    verdict=STR,
                    warnings=OBJ,
                    submission_ready=BOOL,
                    submission_blocked_reason=STR,
                ),
                errors={"404": "Unknown study or no current draft", "400": "Invalid draft"},
            ),
            "post": _op(
                "research",
                "Review a study and draft its paper, or resume tracking an identical running job",
                status="202",
                errors={
                    "404": "Unknown study",
                    "400": "No scored results available",
                    "409": "Study still running",
                },
            ),
        },
        "/api/research/studies/{study_id}/submission": {
            "get": _op(
                "research",
                "One study's submission draft; refused when the critique says do not publish",
                errors={
                    "404": "Unknown study",
                    "400": "Review blocked submission or the document versions differ",
                },
            )
        },
        "/api/research/audit/context": {
            "get": _op("research", "Reviewer models and what a critique would cost")
        },
        "/api/research/games": {"get": _op("serious-games", "Designed games and sessions")},
        "/api/research/games/jobs/{job_id}": _job("serious-games"),
        "/api/research/games/design": {
            "post": _started(
                "serious-games",
                "Design a game from a description or copy a teaching case without a model call",
                {
                    **_obj(
                        description=STR,
                        roles=INT,
                        rounds=INT,
                        provider=STR,
                        template_id={**STR, "enum": list(TEMPLATE_IDS)},
                    ),
                    "anyOf": [{"required": ["description"]}, {"required": ["template_id"]}],
                },
            )
        },
        "/api/research/games/sessions": {
            "post": _op(
                "serious-games",
                "Open a session of a game",
                body=_obj(
                    ("game_id",),
                    game_id=STR,
                    seats=_arr(OBJ),
                    seed=INT,
                    casting_mode=STR,
                    assumptions=OBJ,
                    step_mode=BOOL,
                    preview_hash=STR,
                    city=STR,
                    provider=STR,
                ),
            )
        },
        "/api/research/games/sessions/{session_id}": {
            "get": _op(
                "serious-games",
                "A session, as the host or one seat sees it",
                query=[_q("seat", "Seat token (omitted: host view)")],
                errors={"404": "Unknown session"},
            )
        },
        "/api/research/games/sessions/{session_id}/export": {
            "get": _op("serious-games", "A session as Markdown")
        },
        "/api/research/games/sessions/{session_id}/act": {
            "post": _op(
                "serious-games",
                "A human seat's move. Classic games require an active seat and an exact choice",
                body=_obj(("seat",), seat=STR, action=STR, choice=STR, decision=OBJ, round_index=INT),
            )
        },
        "/api/research/games/sessions/{session_id}/resolve": {
            "post": _op(
                "serious-games", "Resolve the round now (fills missing moves)", body=_obj(round_index=INT)
            )
        },
        "/api/research/games/sessions/{session_id}/delete": {
            "post": _op("serious-games", "Delete a session")
        },
        "/api/research/games/{game_id}": {
            "get": _op("serious-games", "One game design", errors={"404": "Unknown game"})
        },
        "/api/research/games/{game_id}/preview": {
            "post": _op(
                "serious-games",
                "Preview eligible unique residents",
                body=_obj((), seats=_arr(OBJ), city=STR, seed=INT, casting_mode=STR, assumptions=OBJ),
            )
        },
        "/api/research/games/sessions/{session_id}/intervene": {
            "post": _op(
                "serious-games",
                "Queue a host intervention or external role",
                body=_obj(
                    ("id", "text"),
                    id=STR,
                    text=STR,
                    round_index=INT,
                    visibility={**STR, "description": "public or role:<role_id>"},
                    indicator_changes=OBJ,
                    role=OBJ,
                    seat=OBJ,
                    required_roles=_arr(STR),
                    assumptions=OBJ,
                ),
            )
        },
        **{
            f"/api/research/games/sessions/{{session_id}}/{action}": {
                "post": _op(
                    "serious-games",
                    summary,
                    body=_obj(round_index=INT, extra_rounds=INT, retry_stage=STR)
                    if action == "resume"
                    else _obj(round_index=INT),
                )
            }
            for action, summary in {
                "pause": "Pause at next round boundary",
                "resume": "Continue from boundary or retry the failed model stage",
                "finish": "End observation and debrief",
            }.items()
        },
        "/api/research/games/{game_id}/update": {
            "post": _op("serious-games", "Edit a non-classic game design", body=_obj(("spec",), spec=OBJ))
        },
        "/api/research/games/{game_id}/delete": {"post": _op("serious-games", "Delete a game design")},
        "/api/research/policy": {"get": _op("policy-sim", "Policy simulation runs and sample limits")},
        "/api/research/policy/jobs/{job_id}": _job("policy-sim"),
        "/api/research/policy/housing-renewal": {
            "post": _op(
                "policy-sim",
                "Compare paired rental renewals in two synthetic neighborhoods",
                body=_obj(seed=INT, vacancies=INT, rent_increase=INT, subsidy=INT),
                errors={"400": "Invalid housing scenario parameters"},
            ),
        },
        "/api/research/policy/economic-test": {
            "post": _op(
                "policy-sim",
                "Compare up to eight economic policy values over 30 days on the same roster",
                description=(
                    "The first option remains at the top level. options lists all candidates. "
                    "recommended_value is the affordable choice with the greatest increase in "
                    "disposable income, or null when none improves on the current rule."
                ),
                body=_obj(
                    ("lever", "value", "budget"),
                    city=STR,
                    lever=STR,
                    value={**NUM, "minimum": 0, "multipleOf": 0.01},
                    alternatives=_d(
                        {
                            **_arr({**NUM, "minimum": 0, "multipleOf": 0.01}),
                            "maxItems": 7,
                            "uniqueItems": True,
                        },
                        "Additional values distinct from the primary value, in tie-break order",
                    ),
                    budget=_d(NUM, "Maximum additional net spending for the included residents"),
                ),
                errors={"400": "Invalid policy parameters or no usable residents"},
            )
        },
        "/api/research/policy/run": {
            "post": _started(
                "policy-sim",
                "Simulate, score and revise a policy",
                _obj(
                    ("policy",),
                    policy={**STR, "minLength": 1, "maxLength": 4000},
                    candidate=_d({**STR, "maxLength": 4000}, "Optional second version"),
                    goal=_d({**STR, "maxLength": 600}, "Advisory goals for the revision only"),
                    weights=_d(
                        _obj(
                            ("support", "wellbeing", "finance", "compliance"),
                            support={**NUM, "minimum": 0},
                            wellbeing={**NUM, "minimum": 0},
                            finance={**NUM, "minimum": 0},
                            compliance={**NUM, "minimum": 0},
                        ),
                        "Relative weights with positive sum. Default shares are 35%, 30%, 15%, 20%.",
                    ),
                    max_hurt_rate=_d(
                        {"type": ["number", "null"], "minimum": 0, "maximum": 1},
                        "Maximum fraction with negative wellbeing in the matched sample, null for no cap",
                    ),
                    city=STR,
                    city_name=STR,
                    sample_size={**INT, "minimum": 3, "maximum": 30, "default": 12},
                    seed={**INT, "minimum": 0, "maximum": 2147483647},
                    verify=_d({**BOOL, "default": True}, "Evaluate the revision on the same residents"),
                    provider=STR,
                ),
            )
        },
        "/api/research/policy/{run_id}": {
            "get": _op(
                "policy-sim",
                "Resident answers, per-version summaries and matched policy comparisons",
                description=(
                    "comparison reports complete cases across versions, group summaries, deltas from A "
                    "and eligibility. best is empty unless at least two versions were tested, three "
                    "residents gave complete responses and an eligible version remains."
                ),
                errors={"404": "Unknown policy run"},
            )
        },
        "/api/research/policy/{run_id}/export": {"get": _op("policy-sim", "A run as Markdown")},
        "/api/research/policy/{run_id}/delete": {"post": _op("policy-sim", "Delete a run")},
        "/api/research/governance": {
            "get": _op(
                "research",
                "Governance scenarios, selectable models and this workspace's runs and rules",
                ok=_obj(
                    scenarios=_arr(OBJ),
                    providers=_arr(OBJ),
                    runs=_arr(OBJ),
                    max_calls=INT,
                    library=_arr(OBJ),
                    max_library_ids=INT,
                ),
            )
        },
        "/api/research/governance/library": {
            "get": _op(
                "research",
                "List saved governance rules and the evidence available when each was saved",
                ok=_obj(library=_arr(OBJ), max_library_ids=INT),
            ),
            "post": _op(
                "research",
                "Save a tested intervention from a completed run",
                description="The evidence snapshot survives deletion of the source run. Only a saved "
                "intervention is allowed. The server reads the rule, conditions and outcomes from the run.",
                body=_obj(("run_id", "arm"), run_id=STR, arm=STR, note={**STR, "maxLength": 200}),
                status="201",
                errors={"400": "Invalid intervention or note", "404": "Unknown source run"},
            ),
        },
        "/api/research/governance/library/{rule_id}/delete": {
            "post": _op(
                "research",
                "Remove a saved rule without altering its source run or previously submitted comparisons",
                ok=_obj(deleted=BOOL, id=STR),
                errors={"404": "Unknown rule"},
            )
        },
        "/api/research/governance/jobs/{job_id}": _job("research"),
        "/api/research/governance/jobs/{job_id}/stop": {
            "post": _op(
                "research",
                "Stop an owned comparison after the current decision and discard partial results",
                description="Poll the same job until its status is failed with stop_requested true.",
                status="202",
                ok=_obj(stop_requested=BOOL),
                errors={"404": "Unknown job", "409": "Job already finished"},
            )
        },
        "/api/research/governance/run": {
            "post": _started(
                "research",
                "Compare governance interventions with the same team's control trials",
                _obj(
                    ("scenario", "interventions"),
                    scenario=_d(STR, "Scenario id from the governance catalogue"),
                    interventions={**STR_LIST, "minItems": 1, "uniqueItems": True},
                    mode={**STR, "enum": ["offline", "llm"], "default": "offline"},
                    team_size={**INT, "minimum": 3, "maximum": 12, "default": 6},
                    trials=_d(
                        {**INT, "minimum": 1, "maximum": 100}, "Defaults to 10 offline or 1 in LLM mode"
                    ),
                    seed={**INT, "minimum": 0, "maximum": 2147483647, "default": 42},
                    provider=_d(STR, "Optional configured provider, pinned for all LLM decisions"),
                    custom_rule=_d(
                        {**STR, "maxLength": 400},
                        "Text for the custom intervention when library_ids is omitted",
                    ),
                    library_ids=_d(
                        {**STR_LIST, "maxItems": 4, "uniqueItems": True},
                        "Ordered rules to test together in the LLM custom arm. Omit custom_rule. Send "
                        "transfer guidance for built-in mechanisms or original text for custom rules. "
                        "The target control environment stays unchanged.",
                    ),
                ),
                description="Each run includes the control. Offline runs make no model calls. "
                "LLM runs admit at most 240 model decisions. A completed job returns result.run_id.",
                errors={"404": "Unknown saved rule", "429": "Quota reached"},
            )
        },
        "/api/research/governance/{run_id}": {
            "get": _op(
                "research", "Paired governance results and action traces", errors={"404": "Unknown run"}
            )
        },
        "/api/research/governance/{run_id}/delete": {
            "post": _op("research", "Delete an owned governance run", errors={"404": "Unknown run"})
        },
        "/api/research/forecast": {
            "get": _op("forecast", "The event bank, the horizons, the limits and the runs")
        },
        "/api/research/forecast/jobs/{job_id}": _job("forecast"),
        "/api/research/forecast/run": {
            "post": _started(
                "forecast",
                "Predict a future event in a city by simulation",
                _obj(
                    ("city", "event"),
                    city=STR,
                    event=STR,
                    horizon=STR,
                    custom_event=_d(OBJ, "A custom event, when the event is not in the bank"),
                    seeds=INT,
                    residents=INT,
                    provider=STR,
                ),
            )
        },
        "/api/research/forecast/{run_id}": {
            "get": _op("forecast", "One run", errors={"404": "Unknown forecast run"})
        },
        "/api/research/forecast/{run_id}/export": {"get": _op("forecast", "A run as Markdown")},
        "/api/research/forecast/{run_id}/delete": {"post": _op("forecast", "Delete a run")},
        "/api/research/replication": {
            "get": _op(
                "replication",
                "Fidelity runs, sample limits, the generation parameters and the configured models",
            )
        },
        "/api/research/replication/jobs/{job_id}": _job("replication"),
        "/api/research/replication/extract": {
            "post": _started(
                "replication",
                "Read a paper into a study spec with its human results",
                _obj(
                    ("text",),
                    text=_d(STR, "Paper text"),
                    title=STR,
                    provider=STR,
                    generation=_d(OBJ, "Per-stage temperature and max tokens"),
                ),
            )
        },
        "/api/research/replication/check": {
            "post": _op(
                "replication",
                "Validate a spec and count eligible residents when city is supplied",
                body=_obj(("spec",), spec=OBJ, city=STR),
            )
        },
        "/api/research/replication/run": {
            "post": _started(
                "replication",
                "Run the study on residents and compare with the humans",
                _obj(
                    ("spec",),
                    spec=OBJ,
                    city=STR,
                    city_name=STR,
                    sample_size=INT,
                    seed=INT,
                    design=_d(STR, "`between` or `paired`"),
                    provider=STR,
                    interpret=_d(BOOL, "Read the deviations with one model call afterwards (default true)"),
                    language=STR,
                    generation=_d(OBJ, "Per-stage temperature and max tokens"),
                ),
            )
        },
        "/api/research/replication/{run_id}": {
            "get": _op("replication", "One run", errors={"404": "Unknown replication run"})
        },
        "/api/research/replication/{run_id}/export": {"get": _op("replication", "A run as Markdown")},
        "/api/research/replication/{run_id}/bundle": {
            "get": _op("replication", "The whole run as a ZIP data package")
        },
        "/api/research/replication/{run_id}/interpret": {
            "post": _started(
                "replication",
                "A model's reading of where the agents deviate",
                _obj(
                    (),
                    provider=STR,
                    language=_d(STR, "`zh-CN` or `en`"),
                    generation=_d(OBJ, "Per-stage temperature and max tokens"),
                ),
            )
        },
        "/api/research/replication/{run_id}/delete": {"post": _op("replication", "Delete a run")},
        "/api/persona/list": {"get": _op("persona", "Distilled portraits")},
        "/api/persona/jobs/{job_id}": _job("persona"),
        "/api/persona/detail/{slug}": {
            "get": _op("persona", "One portrait", errors={"404": "Unknown persona"})
        },
        "/api/persona/distill": {
            "post": _started(
                "persona",
                "Research and distill a real person",
                _obj(("subject",), subject=_d(STR, "Name or URL"), provider=STR),
            )
        },
        "/api/persona/deploy": {
            "post": _op(
                "persona",
                "Create a resident from a portrait",
                body=_obj(("slug",), slug=STR, identity=_d(OBJ, "Field overrides"), state=OBJ),
            )
        },
        "/api/persona/install-skill": {
            "post": _op(
                "persona", "Install the portrait as a skill", body=_obj(("slug",), slug=STR, overwrite=BOOL)
            )
        },
        "/api/persona/delete": {"post": _op("persona", "Delete a portrait", body=_obj(("slug",), slug=STR))},
        "/api/persona-generate": {
            "post": _started(
                "persona",
                "Author or enrich residents with an LLM (structural facts locked)",
                _obj(
                    ("scope",),
                    scope=_d(STR, "`fast` (templated, zero LLM calls) | `selected` | `focal_n` | `all`"),
                    seed=_d(OBJ, "Structural seed for a new resident: name/gender/age/hukou/residence/job/…"),
                    ids=_d(INT_LIST, "Resident ids for `selected`"),
                    n=_d(INT, "How many residents for `focal_n`"),
                    provider=_d(STR, "Explicit provider (beats task routing)"),
                ),
            )
        },
        "/api/persona-generate/jobs/{job_id}": _job("persona"),
        **_knowledge_channel(),
        "/api/cohort/list": {"get": _op("cohort", "Researched group distributions")},
        "/api/cohort/jobs/{job_id}": _job("cohort"),
        "/api/cohort/detail/{cohort_id}": {
            "get": _op("cohort", "One cohort distribution with its sources", errors={"404": "Unknown cohort"})
        },
        "/api/cohort/research": {
            "post": _started(
                "cohort",
                "Research a described group's characteristics and distil a labelled distribution",
                _obj(
                    ("description",),
                    description=_d(STR, "The group, as a researcher would describe it"),
                    group=_d(STR, "Short label for the group (also gates search relevance)"),
                    region=_d(STR, "Where the group is"),
                    keywords=_d(STR_LIST, "Terms a genuine source must contain"),
                    provider=_d(STR, "Explicit provider (beats task routing)"),
                ),
            )
        },
        "/api/cohort/preview": {
            "post": _op(
                "cohort",
                "Who would be created — same seed and sampler, nothing written",
                body=_obj(
                    ("cohort_id",),
                    cohort_id=STR,
                    size=_d(INT, "How many (at most 10)"),
                    seed=INT,
                    distribution=_d(OBJ, "Edited shares, same shape as the stored cohort"),
                ),
            )
        },
        "/api/cohort/generate": {
            "post": _started(
                "cohort",
                "Create residents in the active world from a cohort distribution",
                _obj(
                    ("cohort_id",),
                    cohort_id=STR,
                    size=_d(INT, "How many residents"),
                    seed=INT,
                    enrich=_d(BOOL, "Write each narrative with one model call (structural facts locked)"),
                    distribution=_d(OBJ, "Edited shares, same shape as the stored cohort"),
                    provider=_d(STR, "Explicit provider (beats task routing)"),
                ),
            )
        },
        "/api/cohort/save": {
            "post": _op(
                "cohort",
                "Save edited shares without creating anybody",
                body=_obj(("cohort_id",), cohort_id=STR, distribution=OBJ),
            )
        },
        "/api/cohort/delete": {
            "post": _op("cohort", "Delete a cohort archive", body=_obj(("cohort_id",), cohort_id=STR))
        },
    }


# -- parallel worlds ------------------------------------------------------------------


def _parallel() -> dict[str, Any]:
    experiment = _obj(
        ("worlds",),
        worlds=_d(_arr(OBJ), "2–8 worlds: id, label, role, events, config, dose"),
        execution_mode=_d(
            STR, "tick, lean_tick, daily_brief, or civic_window (paired counter-only experiment)"
        ),
        baseline_id=STR,
        note=STR,
        seeds=_d(INT_LIST, "One grouped experiment per seed"),
        reset=BOOL,
    )
    root_q = _q("root", "Experiment root from /experiments", required=True)
    baseline_q = _q("baseline", "Baseline world (default: the spec's)")
    return {
        "/api/analysis/compare": {
            "post": _op(
                "analysis",
                "Run the Parallel-Worlds analysis over a supplied manifest (no simulation)",
                body=_obj(("manifest",), manifest=OBJ),
                ok=_obj(
                    ("report", "artifacts_dir"),
                    report=OBJ,
                    artifacts_dir=_d(STR, "output/comparisons/<comparison-id>"),
                ),
                errors={"400": "Invalid manifest, path outside the repository, or missing state history"},
            )
        },
        "/api/parallel-worlds/overview": {"get": _op("parallel-worlds", "Current experiment and its worlds")},
        "/api/parallel-worlds/experiments": {"get": _op("parallel-worlds", "Finished experiments")},
        "/api/parallel-worlds/experiment": {
            "get": _op(
                "parallel-worlds",
                "Counterfactual estimates of one experiment",
                query=[root_q, baseline_q],
                errors={"400": "root is required", "404": "Unknown experiment"},
            )
        },
        "/api/parallel-worlds/heterogeneity": {
            "get": _op(
                "parallel-worlds",
                "Effect by resident subgroup",
                query=[
                    root_q,
                    _q("world", "Treated world", required=True),
                    _q("metric", "Metric", required=True),
                    baseline_q,
                ],
                errors={"400": "Missing parameters", "404": "Unknown experiment"},
            )
        },
        "/api/parallel-worlds/interpretation": {
            "get": _op("parallel-worlds", "Saved model reading of an experiment", query=[root_q, baseline_q])
        },
        "/api/parallel-worlds/job": {
            "get": _op(
                "parallel-worlds", "The experiment job, or null", query=[_q("id", "Job id")], ok=_obj(job=JOB)
            )
        },
        "/api/parallel-worlds/preview": {
            "post": _op("parallel-worlds", "Check a spec and describe each world", body=experiment)
        },
        "/api/parallel-worlds/sweep": {
            "post": _op(
                "parallel-worlds",
                "Expand a one-parameter sweep into worlds (runs nothing)",
                body=_obj(
                    ("path", "values"),
                    path=_d(STR, "Dotted numeric config path, e.g. economy.shocks.layoff_base_prob"),
                    values=_d(
                        _arr({"type": "number"}), "Values to try; the configured value is the baseline"
                    ),
                    placebo=_d(BOOL, "Add an exact copy of the baseline as the noise floor"),
                    events=_d(_arr(OBJ), "Events copied into every world"),
                ),
                errors={"400": "Unknown or non-numeric path, reserved key, or bad values"},
            )
        },
        "/api/parallel-worlds/start": {
            "post": _op(
                "parallel-worlds",
                "Run an experiment",
                body=experiment,
                status="202",
                errors={"400": "Invalid spec", "409": "An experiment is already running"},
            )
        },
        "/api/parallel-worlds/stop": {"post": _op("parallel-worlds", "Stop the running experiment")},
        "/api/parallel-worlds/interpret": {
            "post": _op(
                "parallel-worlds",
                "One model call reading the estimates",
                body=_obj(("root",), root=STR, baseline=STR, provider=STR, language=STR),
            )
        },
    }


# -- playground ---------------------------------------------------------------------


def _games() -> dict[str, Any]:
    city_agents = {"city": STR, "agent_ids": INT_LIST}
    runs = {
        "disaster": (
            "Live through a disaster stage by stage",
            _obj(("agent_ids",), **city_agents, disaster_id=STR, custom=OBJ, stages=INT),
        ),
        "warzone": (
            "Split a shrinking shared stockpile day by day",
            _obj(("agent_ids",), **city_agents, scenario_id=STR, custom=OBJ, days=INT),
        ),
        "rumor": (
            "Spread a rumor over the roster's network",
            _obj(("agent_ids",), **city_agents, rumor_id=STR, custom=OBJ, seeds=INT_LIST, rounds=INT),
        ),
        "referendum": (
            "Private vote, campaign, public vote",
            _obj(("agent_ids",), **city_agents, motion_id=STR, custom=OBJ, campaign=STR),
        ),
        "duel": (
            "Two teams, one task, opposed methods, a blind judge",
            _obj(
                ("team_a", "team_b"),
                city=STR,
                team_a=INT_LIST,
                team_b=INT_LIST,
                task_id=STR,
                custom=OBJ,
                rounds=INT,
            ),
        ),
        "novel": (
            "Write a novel with residents as the cast",
            _obj(
                ("agent_ids",),
                **city_agents,
                style_id=STR,
                style_custom=STR,
                target_words=INT,
                chunks_per_chapter=INT,
                outline=OBJ,
                title_hint=STR,
            ),
        ),
        "jury": (
            "Deliberate a case to a verdict",
            _obj(("agent_ids",), **city_agents, case_id=STR, custom=OBJ, rounds=INT, question_key=STR),
        ),
        "commentary": (
            "Residents comment on a piece of news",
            _obj(("agent_ids",), **city_agents, url=STR, title=STR, body=STR),
        ),
        "timeslip": (
            "Send residents into a Chinese dynasty, see them play it scene by scene",
            _obj(("agent_ids",), **city_agents, dynasty_id=STR, custom=OBJ, stages=INT),
        ),
        "serial": (
            "Write a multi-episode drama as shot cards (video-model ready)",
            _obj(
                ("agent_ids",),
                **city_agents,
                theme_id=STR,
                theme_custom=OBJ,
                style_id=STR,
                style_custom=OBJ,
                episodes=INT,
                shots_per_episode=INT,
                seconds_per_episode=INT,
                title_hint=STR,
                user_brief=STR,
            ),
        ),
    }
    paths: dict[str, Any] = {
        "/api/games/agents": {"get": _op("games", "Residents to pick from", query=[CITY_Q])},
        "/api/games/persuasion/sessions": {"get": _op("games", "Persuasion sessions (in memory, last 50)")},
        "/api/games/persuasion/sessions/{session_id}": {
            "get": _op("games", "One persuasion session", errors={"404": "Unknown session"})
        },
        "/api/games/persuasion/start": {
            "post": _op(
                "games",
                "Ask a resident a question; open a session",
                body=_obj(("agent_id", "question"), city=STR, agent_id=INT, question=STR, max_turns=INT),
            )
        },
        "/api/games/persuasion/say": {
            "post": _op(
                "games",
                "One persuasion turn (settles after the last)",
                body=_obj(("session_id", "message"), session_id=STR, message=STR),
                errors={"404": "Unknown session"},
            )
        },
        "/api/games/persuasion/settle": {
            "post": _op(
                "games",
                "Ask again and let a judge decide whether the position moved",
                body=_obj(("session_id",), session_id=STR),
                errors={"404": "Unknown session"},
            )
        },
        "/api/games/roommate/catalogue": {
            "get": _op("games", "Roommate mode: limits, room layout, activities")
        },
        "/api/games/roommate/sessions": {"get": _op("games", "Roommate sessions (in memory, last 30)")},
        "/api/games/roommate/sessions/{session_id}": {
            "get": _op(
                "games",
                "One roommate session: residents, events, relationships",
                errors={"404": "Unknown session"},
            )
        },
        "/api/games/roommate/start": {
            "post": _op(
                "games",
                "Open a roommate session (no model calls)",
                body=_obj(
                    ("city", "agent_ids"),
                    city=STR,
                    agent_ids=INT_LIST,
                    vibe=STR,
                    start_hour={**INT, "minimum": 0, "maximum": 23, "default": 8},
                    tick_minutes=INT,
                    max_hours=INT,
                ),
            )
        },
        "/api/games/roommate/tick": {
            "post": _op(
                "games",
                "Advance the simulation by N ticks (model calls only on interactions)",
                body=_obj(("session_id",), session_id=STR, steps=INT),
                errors={"404": "Unknown session"},
            )
        },
        "/api/games/roommate/end": {
            "post": _op(
                "games",
                "Mark a roommate session finished and stop the simulation",
                body=_obj(("session_id",), session_id=STR),
                errors={"404": "Unknown session"},
            )
        },
        "/api/games/roommate/sessions/{session_id}/direct": {
            "post": _op(
                "games",
                "Player override: send one resident to a room doing an activity",
                body=_obj(("agent_id", "activity"), agent_id=INT, activity=STR, room=STR, note=STR),
                errors={"404": "Unknown session", "400": "Bad agent_id / activity / room"},
            )
        },
        "/api/games/whois/catalogue": {"get": _op("games", "Who's Human: topics and seat limits")},
        "/api/games/whois/rooms": {
            "get": _op("games", "Who's Human rooms the caller hosts (in memory)"),
            "post": _op(
                "games",
                "Open a room: residents and people at random numbers (no model calls until it opens)",
                body=_obj(
                    city=STR,
                    agents=INT,
                    humans=INT,
                    agent_ids=INT_LIST,
                    rounds=INT,
                    topic_id=STR,
                    custom=_obj(("text",), title=STR, text=STR),
                ),
            ),
        },
        "/api/games/whois/rooms/{room_id}": {
            "get": _op(
                "games",
                "One room as a player (`seat`) or the host sees it; players never see who wrote or voted",
                query=[_q("seat", "A seat link's token; omitted = host view")],
                errors={"404": "Unknown room"},
            )
        },
        "/api/games/whois/rooms/{room_id}/say": {
            "post": _op(
                "games",
                "A person's message for the open round",
                body=_obj(("seat", "text"), seat=STR, text=STR),
                errors={"404": "Unknown room"},
            )
        },
        "/api/games/whois/rooms/{room_id}/vote": {
            "post": _op(
                "games",
                "A person's verdict on every other number: human or resident",
                body=_obj(("seat", "verdicts"), seat=STR, verdicts={"type": "object"}, reason=STR),
                errors={"404": "Unknown room"},
            )
        },
        "/api/games/whois/rooms/{room_id}/next": {
            "post": _op(
                "games",
                "Host: close the round without the people who have not written",
                errors={"404": "Unknown room"},
            )
        },
        "/api/games/whois/rooms/{room_id}/reveal": {
            "post": _op("games", "Host: reveal with the ballots that are in", errors={"404": "Unknown room"})
        },
        "/api/games/rumor/graph": {
            "get": _op(
                "games",
                "The network a rumor would travel (no model calls)",
                query=[CITY_Q, _q("agent_ids", "Comma-separated ids")],
            )
        },
        "/api/games/warzone/catalogue": {"get": _op("games", "Warzone scenarios: built-in + custom")},
        "/api/games/warzone/runs": {"get": _op("games", "Warzone runs still in memory (newest first)")},
        "/api/games/warzone/jobs/{job_id}": {
            "get": _op(
                "games",
                "One warzone job (progress while running, result when done)",
                errors={"404": "Unknown job"},
            )
        },
        "/api/games/warzone/run": {
            "post": _op(
                "games",
                "Open a warzone round: agents × days × 2 + 1 LLM calls, runs as a background job",
                body=_obj(
                    ("agent_ids",), city=STR, agent_ids=INT_LIST, scenario_id=STR, custom=OBJ, days=INT
                ),
                errors={"400": "Empty roster / unknown scenario / bad days"},
            )
        },
        "/api/games/novel/agents": {"get": _op("games", "Residents to cast", query=[CITY_Q])},
        "/api/games/novel/regenerate": {
            "post": _op(
                "games",
                "Rewrite chapters of a finished novel with a new premise; cast/style/city/word count carry over.",
                body=_obj(
                    source_job_id=_d(STR, "Job id of the finished novel to regenerate"),
                    premise=_d(STR, "New story premise (one or two sentences)"),
                    outline=_d(STR, "Optional: replace the source outline"),
                    title_hint=_d(STR, "Optional: replace the title"),
                    style_id=_d(STR, "Optional: override the source style"),
                    style_custom=OBJ,
                    target_words=INT,
                    city=STR,
                ),
                errors={"400": "Missing source_job_id or empty premise"},
            )
        },
        "/api/games/serial/agents": {"get": _op("games", "Residents to cast in the serial", query=[CITY_Q])},
        "/api/games/timeslip/agents": {
            "get": _op("games", "Residents to drop into a dynasty", query=[CITY_Q])
        },
        "/api/games/guess/catalogue": {"get": _op("games", "Dilemmas")},
        "/api/games/guess/scoreboard": {"get": _op("games", "Guessing score")},
        "/api/games/guess/rounds/{round_id}": {
            "get": _op("games", "One round", errors={"404": "Unknown round"})
        },
        "/api/games/guess/deal": {
            "post": _op(
                "games",
                "Deal a resident and a dilemma (no model calls)",
                body=_obj(
                    city=STR, agent_id=_d(INT, "Omitted: random"), dilemma_id=_d(STR, "Omitted: random")
                ),
            )
        },
        "/api/games/guess/answer": {
            "post": _op(
                "games",
                "Guess; the resident answers",
                body=_obj(("round_id", "guess"), round_id=STR, guess=STR),
                errors={"404": "Unknown round"},
            )
        },
        "/api/games/guess/again": {
            "post": _op(
                "games",
                "Ask the same dilemma again (persona stability)",
                body=_obj(("round_id",), round_id=STR),
                errors={"404": "Unknown round"},
            )
        },
    }
    for game, (summary, body) in runs.items():
        paths[f"/api/games/{game}/catalogue"] = {"get": _op("games", f"{game}: presets and limits")}
        paths[f"/api/games/{game}/runs"] = {"get": _op("games", f"{game}: finished rounds")}
        paths[f"/api/games/{game}/jobs/{{job_id}}"] = _job("games")
        paths[f"/api/games/{game}/run"] = {"post": _started("games", f"{game}: {summary}", body)}
    paths["/api/arena/tasks"] = {"get": _op("arena", "Task bank")}
    paths["/api/arena/agents"] = {
        "get": _op("arena", "Contestants of a city", query=[_q("city", "City", required=True)])
    }
    paths["/api/arena/jobs/{job_id}"] = _job("arena")
    paths["/api/arena/generate"] = {
        "post": _op(
            "arena", "Generate tasks with a model", body=_obj(n=INT, categories=STR_LIST, difficulty=STR)
        )
    }
    paths["/api/arena/run"] = {
        "post": _started(
            "arena",
            "Run a round",
            _obj(
                ("city", "agent_ids"), city=STR, agent_ids=INT_LIST, task_ids=STR_LIST, custom_tasks=_arr(OBJ)
            ),
        )
    }
    paths["/api/arena/retain"] = {
        "post": _op(
            "arena",
            "Keep the top k, eliminate the rest",
            body=_obj(("city",), city=STR, leaderboard=_arr(OBJ), k=INT),
        )
    }
    paths["/api/arena/refill"] = {
        "post": _op(
            "arena",
            "Bring in new residents",
            body=_obj(("city",), city=STR, from_city=STR, n=INT, city_root=STR, import_payload=OBJ),
        )
    }
    paths["/api/arena/state"] = {
        "post": _op("arena", "Who is eliminated in a city", body=_obj(("city",), city=STR))
    }
    return paths


TAGS = (
    "meta",
    "auth",
    "worlds",
    "cluster",
    "cluster-node",
    "play",
    "config",
    "agents",
    "run",
    "analytics",
    "trace",
    "life-events",
    "todos",
    "collaboration",
    "crowdsourcing",
    "kernel",
    "infosources",
    "resident-feed",
    "media",
    "education",
    "bench",
    "economy",
    "family",
    "home",
    "moltbook",
    "settings",
    "external-systems",
    "city",
    "population",
    "import",
    "interview",
    "research",
    "serious-games",
    "policy-sim",
    "forecast",
    "replication",
    "persona",
    "parallel-worlds",
    "games",
    "arena",
    "analysis",
)

_PARAM = re.compile(r"\{([^}]+)\}")


def operation_id(method: str, template: str) -> str:
    """``("get", "/api/agents/{agent_id}/state")`` → ``get_agents_agent_id_state``."""
    words = [
        re.sub(r"[^0-9a-zA-Z]+", "_", part.strip("{}"))
        for part in template[len("/api/") :].split("/")
        if part
    ]
    return "_".join([method, *words])


def _sample(template: str) -> str:
    return _PARAM.sub("1", template)


def _finish(paths: dict[str, Any]) -> dict[str, Any]:
    """Add what every operation has: path parameters, id, access level, error shape."""
    for template, item in paths.items():
        names = _PARAM.findall(template)
        for method, op in item.items():
            declared = {p["name"] for p in op.get("parameters", []) if p.get("in") == "path"}
            path_params = [
                {"name": name, "in": "path", "required": True, "schema": STR}
                for name in names
                if name not in declared
            ]
            if path_params:
                op["parameters"] = path_params + op.get("parameters", [])
            op["operationId"] = operation_id(method, template)
            if op["tags"] != ["cluster-node"]:
                op["x-gaworld-access"] = policy.required(method.upper(), _sample(template))
                from gaworld.accounts.api_token_guard import scope_for

                scope = scope_for(method.upper(), _sample(template))
                if scope:
                    op["x-gaworld-token-scope"] = scope
            if method == "post" and policy.quota_gated(_sample(template)):
                op["x-gaworld-quota"] = True
            op["responses"].setdefault("default", _err("Error"))
    return paths


DESCRIPTION = """\
Every route of the GAWorld dashboard (default port 8766). Conventions:

* JSON in, JSON out (UTF-8). Errors are `{"error": "..."}` with 400 (bad input), 401 (not signed in),
  403 (not allowed), 404 (unknown thing or route), 405 (known route, other method; `Allow` lists the
  methods), 409 (busy / conflicting state), 413 (body too large), 429 (daily model quota used up),
  500 (server fault).
* Long work starts a background job: `202` + `{"job_id"}`; poll the operation's `jobs/{job_id}` route
  until `status` is no longer `running` (`done` → `result`; `failed` / `error` → `error`).
* Authentication applies only when the server has `GAWORLD_DASHBOARD_TOKEN` set (send it as a Bearer
  token) or an account database (sign in with `POST /api/auth/login`, then send the `gaworld_session`
  cookie). `x-gaworld-access` is the level an account needs; `x-gaworld-quota` marks requests refused
  once a member's daily model quota is used up.
* Personal API tokens are created with a signed-in account at `POST /api/auth/tokens` (current
  password required). Send `Authorization: Bearer gaw_pat_...`. They are bound to one owned world,
  expire, and support only `x-gaworld-token-scope` routes plus `/api/auth/me` and `/api/openapi.json`.
  They cannot manage accounts or tokens, inherit admin powers, or select another world via cookies.
  Revoking a token or changing/resetting the account password prevents subsequent authentication.
* With browser sessions, routes read and write the active world, chosen by `POST /api/worlds/select`
  (the `gaworld_world` cookie).
* `gaworld.client.GAWorldClient` calls any operation by its `operationId`.
"""


def spec() -> dict[str, Any]:
    from gaworld.apps.community_openapi import paths as community_paths

    paths: dict[str, Any] = community_paths()
    for group in (_core, _simulation, _panels, _cities, _studies, _parallel, _games, _organizations):
        paths.update(group())
    return {
        "openapi": "3.1.0",
        "info": {"title": "GAWorld Dashboard API", "version": "1.0", "description": DESCRIPTION},
        "servers": [{"url": "http://127.0.0.1:8766"}],
        "security": [{}, {"bearer": []}, {"cookie": []}, {"session": []}],
        "tags": [{"name": name} for name in TAGS],
        "paths": _finish(paths),
        "components": {
            "schemas": {
                "Error": _obj(("error",), error=STR),
                "JobStarted": _obj(("job_id",), job_id=STR),
                "Job": _obj(
                    ("id", "status"),
                    id=STR,
                    kind=STR,
                    status=_d(STR, "running, then done / failed / error / stopped"),
                    progress=_d(NUM, "0–1"),
                    message=STR,
                    started_at=NUM,
                    finished_at={"type": ["number", "null"]},
                    result={},
                    error={"type": ["string", "null"]},
                ),
            },
            "securitySchemes": {
                "bearer": {
                    "type": "http",
                    "scheme": "bearer",
                    "description": "A scoped personal API token (gaw_pat_...), or the separately managed operator token GAWORLD_DASHBOARD_TOKEN",
                },
                "cookie": {
                    "type": "apiKey",
                    "in": "cookie",
                    "name": "gaworld_token",
                    "description": "Set by opening /?token=<token> once in a browser",
                },
                "session": {
                    "type": "apiKey",
                    "in": "cookie",
                    "name": "gaworld_session",
                    "description": "Set by POST /api/auth/login when accounts are on",
                },
                "node": {
                    "type": "http",
                    "scheme": "bearer",
                    "description": "A distributed-world node token, <world>.<node>.<secret>",
                },
            },
        },
    }


@lru_cache(maxsize=1)
def _templates() -> tuple[tuple[re.Pattern[str], frozenset[str]], ...]:
    out = []
    for template, item in spec()["paths"].items():
        segments = ("[^/]+" if _PARAM.fullmatch(seg) else re.escape(seg) for seg in template.split("/"))
        pattern = re.compile("^" + "/".join(segments) + "$")
        out.append((pattern, frozenset(method.upper() for method in item)))
    return tuple(out)


def allowed_methods(path: str) -> frozenset[str]:
    """Methods the document lists for a concrete path; empty when it lists none."""
    path = path.rstrip("/") or path
    found: set[str] = set()
    for pattern, methods in _templates():
        if pattern.match(path):
            found |= methods
    return frozenset(found)
