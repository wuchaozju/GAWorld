"""Shared command contract for opt-in organization mechanisms."""

from __future__ import annotations

# The order also defines the resident action's colon-separated arguments.
COMMANDS = {
    "project": {"kind": ("room", "care"), "cost_cents": "number"},
    "discuss": {"project_id": "id", "choice": ("support", "oppose")},
    "allocate": {"project_id": "id"},
    "relocate": {"destination": "id"},
    "move_company": {"destination": "id"},
    "city_policy": {"capacity": "number", "company_cents": "cents", "resident_cents": "cents"},
    "assign_staff": {"staff_id": "number"},
    "request_grant": {},
    "process_grant": {"case_id": "id", "choice": ("pay", "deny", "defer")},
    "union": {"choice": ("join", "leave")},
    "demand": {"raise_percent": "number"},
    "negotiate": {"bargain_id": "id", "choice": ("accept", "reject", "counter")},
    "ratify": {"bargain_id": "id", "choice": ("yes", "no")},
    "commons": {"kind": ("room",)},
    "contribute": {"project_id": "id", "choice": ("pay", "labor")},
    "raise_issue": {"rule": ("need_first", "equal_split", "lottery", "skill_first")},
    "endorse": {"issue_id": "id"},
    "reply_issue": {"issue_id": "id", "choice": ("consider", "oppose")},
    "opinion": {"round_id": "number", "position": ("yes", "no"), "expect": ("yes", "no", "unknown")},
    "express": {"round_id": "number", "choice": ("yes", "no", "silent")},
    "reconsider": {"round_id": "number", "choice": ("yes", "no", "silent")},
    "publish_result": {},
    "learn": {"report_id": "id", "choice": ("copy", "adapt", "decline")},
    "stand": {"term": "number", "rule": ("need_first", "equal_split", "lottery", "skill_first")},
    "elect": {"term": "number", "candidate_id": "number"},
    "recall": {"term": "number", "rule": ("need_first", "equal_split", "lottery", "skill_first")},
    "confidence": {"term": "number", "choice": ("remove", "retain")},
    "organize": {"rule": ("need_first", "equal_split", "lottery", "skill_first"), "choice": ("yes", "no")},
    "invite": {"faction_id": "id", "invitee_id": "number"},
    "align": {"faction_id": "id", "choice": ("join", "decline", "leave")},
    "practice": {"choice": ("tidy", "mess")},
    "imitate": {"event_id": "id"},
    "praise": {"event_id": "id"},
    "remind": {"event_id": "id"},
}
TABLES = (
    "projects",
    "budgets",
    "moves",
    "mandates",
    "grants",
    "unions",
    "bargains",
    "collective",
    "issues",
    "exposures",
    "opinions",
    "reports",
    "learning",
    "terms",
    "factions",
    "practices",
    "norms_daily",
)


def mechanism_types():
    """Resolution order is shared by the simulator and dashboard contract."""
    from gaworld.organizations.agenda import Agenda
    from gaworld.organizations.budget import Budget
    from gaworld.organizations.collective import Collective
    from gaworld.organizations.delivery import Delivery
    from gaworld.organizations.diffusion import Diffusion
    from gaworld.organizations.elections import Elections
    from gaworld.organizations.factions import Factions
    from gaworld.organizations.labor import Labor
    from gaworld.organizations.migration import Migration
    from gaworld.organizations.norms import Norms
    from gaworld.organizations.opinions import Opinions

    return (
        Budget,
        Migration,
        Delivery,
        Labor,
        Collective,
        Agenda,
        Opinions,
        Norms,
        Factions,
        Elections,
        Diffusion,
    )


def available_commands(config):
    if not config.get("enabled"):
        return {}
    governance = (config.get("governance") or {}).get("enabled")
    commands = {}
    for cls in mechanism_types():
        options = config.get(cls.name) or {}
        if not options.get("enabled") or (cls.requires_governance and not governance):
            continue
        for verb in cls.verbs:
            if verb in ("learn", "imitate", "praise", "remind") and not options.get("observe", True):
                continue
            if verb in ("praise", "remind") and not options.get("feedback", True):
                continue
            commands[verb] = {"fields": command_fields(verb), "requires_governance": cls.requires_governance}
            if "event_id" in COMMANDS[verb]:
                commands[verb]["window_days"] = options.get("window_days", 3)
    return commands


def command_fields(verb):
    """Publish the same closed field list to API clients and the queue."""
    specs = {
        "id": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,80}$"},
        "cents": {"type": "integer", "minimum": 0, "maximum": 10**9},
        "number": {"type": "integer", "minimum": 1, "maximum": 10**9},
    }
    return {
        name: {"type": "string", "enum": list(kind)} if isinstance(kind, tuple) else specs[kind]
        for name, kind in (
            COMMANDS[verb] if verb == "city_policy" else {"agent_id": "number", **COMMANDS[verb]}
        ).items()
    }


def validate_fields(payload):
    from gaworld.organizations.schemas import OrganizationValidationError, identifier, positive_int

    for key, kind in COMMANDS[payload["type"]].items():
        if kind == "id":
            identifier(payload[key])
        elif kind == "cents":
            if type(payload[key]) is not int or not 0 <= payload[key] <= 10**9:
                raise OrganizationValidationError("invalid allowance amount")
        elif kind == "number":
            positive_int(payload[key], key)
        elif payload[key] not in kind:
            raise OrganizationValidationError(f"invalid {key}")


def action_fields(verb, value):
    if not COMMANDS[verb]:
        return {}
    return {
        name: int(v) if kind == "number" else v
        for (name, kind), v in zip(COMMANDS[verb].items(), value.split(":"), strict=True)
    }


class Institution:
    requires_governance = True

    def __init__(self, service):
        self.service = service
        self.store = service.store
        self.options = service.options.get(self.name, {})
        self.enabled = bool(
            self.options.get("enabled") and (not self.requires_governance or service.governance.enabled)
        )

    def members(self, oid):
        return sorted(m["agent_id"] for m in self.store.rows("members", oid) if m["left_day"] is None)

    def organizations(self, number=None):
        if self.enabled:
            for org in self.store.list_organizations():
                if org["status"] != "open" or (
                    self.requires_governance and (org.get("governance") or {}).get("mode", "off") == "off"
                ):
                    continue
                if number is None or number in self.members(org["organization_id"]):
                    yield org

    def apply(self, command, day):
        from gaworld.organizations.schemas import OrganizationValidationError

        if not self.enabled or command.get("target_generation_id") not in (None, self.service.generation_id):
            raise OrganizationValidationError(f"{self.name} disabled or generation changed")
        p = command["payload"]
        oid = p["organization_id"]
        self.service._person(p["agent_id"])
        org = next((o for o in self.organizations(p["agent_id"]) if o["organization_id"] == oid), None)
        if not org:
            raise OrganizationValidationError("requires membership in an eligible organization")
        with self.store.atomic():
            return self.decide(org, p, command, day)

    def save(self, table, key, row, event=None):
        result = self.store.put(table, key, row)
        self.store.add_history(row["organization_id"], event or table, row)
        self.service._event(event or table, row)
        return result

    def pending(self, number, oid):
        return [
            c["payload"]
            for c in self.store.commands()
            if c["status"] == "pending"
            and c["payload"].get("agent_id") == number
            and c["organization_id"] == oid
            and c.get("target_generation_id") in (None, self.service.generation_id)
        ]

    def candidates(self, number):
        return [f"org:{action}" for org in self.organizations(number) for action in self.choices(org, number)]

    def perception(self, number):
        return "\n".join(filter(None, (self.describe(org, number) for org in self.organizations(number))))

    def resolve(self, day):
        for org in self.organizations():
            self.settle(org, day)

    def export(self, day):
        return {
            "day": day,
            "generation_id": self.service.generation_id,
            **{table: self.store.rows(table) for table in self.tables},
        }
