"""Birth identity, caregiving and persistent family relationships in a running world."""

from concurrent.futures import ThreadPoolExecutor

from gaworld.family.duties import duty_hint
from gaworld.family.lifecycle import family_facts
from gaworld.family.plugin import FamilyPlugin
from gaworld.health import model as health
from gaworld.health.plugin import HealthPlugin
from gaworld.kernel import build_kernel
from gaworld.population.lifecycle import ResidentRegistry


def family(tmp_path):
    sim = build_kernel(
        {
            "resident_lifecycle": {"enabled": True},
            "health": {"output_dir": str(tmp_path), "illness_daily_probability": 0},
        },
        load_entry_points=False,
    )
    parents = [
        {"id": i, "age": 31, "name": name, "gender": gender, "locations": {"home": "家"}}
        for i, name, gender in [(7, "李一", "女"), (8, "陈二", "男")]
    ]
    for parent, spouse in [parents, parents[::-1]]:
        sim.agent_ext(parent, "family").update(
            household_id="H",
            marital_status="married",
            members=[
                {
                    "key": str(spouse["id"]),
                    "name": spouse["name"],
                    "role": "spouse",
                    "kind": "agent",
                    "age": 31,
                    "gender": spouse["gender"],
                    "coresident": True,
                    "agent_id": spouse["id"],
                }
            ],
        )
    sim.set_agents(parents)
    sim.resident_registry = ResidentRegistry()
    sim.resident_registry.bind(parents)
    FamilyPlugin().setup(sim)
    HealthPlugin().setup(sim)
    return sim, parents


def deliver(sim, parent, event_id="birth-1", day=40):
    sim.bus.emit(
        "life.event.applied",
        agent=parent,
        life_event={"template_key": "childbirth", "id": event_id},
        day=day,
        daily_logs={},
    )


def test_newborn_registered_once_with_both_parents(tmp_path):
    sim, parents = family(tmp_path)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda parent: deliver(sim, parent), parents))
    deliver(sim, parents[0], day=41)
    assert len(sim.resident_registry.births) == 1
    child = sim.resident_registry.residents[9]
    assert child["resident_lifecycle"]["birth_day"] == 40
    assert (child["age"], child["locations"]["home"], child["employment"]) == (0, "家", "dependant")
    assert health.health_ext(child)["phys"] > 0
    relatives = child["ext"]["family"]["members"]
    assert sorted((m["role"], m["agent_id"]) for m in relatives) == [("father", 8), ("mother", 7)]
    for parent in parents:
        children = [m for m in parent["ext"]["family"]["members"] if m["role"] == "child"]
        assert len(children) == 1 and children[0]["agent_id"] == 9
        assert parent["relationships"]["9"]["coresident"]
        hint = duty_hint(parent["ext"]["family"], day=41, config=sim.config)
        assert "幼儿园" not in hint and child["name"] in hint
    assert sim.agents == parents  # the iteration currently in flight remains stable


def test_family_hears_birthdays_and_deaths(tmp_path):
    sim, parents = family(tmp_path)
    deliver(sim, parents[0])
    child = sim.resident_registry.residents[9]
    sim.set_agents([*parents, child])
    for age in (1, 3, 6, 18):
        child["age"] = age
        sim.bus.emit("resident.birthday", day=40 + age * 365, agent=child)
        for parent in parents:
            assert next(m for m in parent["ext"]["family"]["members"] if m["role"] == "child")["age"] == age
        if age == 6:
            assert child["job"] == "小学生"
    assert not child["family_dependant"]
    dead = parents[1]
    sim.bus.emit("resident.death", agent=dead, day=6700)
    fam = parents[0]["ext"]["family"]
    spouse = next(m for m in fam["members"] if m["role"] == "spouse")
    assert spouse["deceased_day"] == 6700 and not spouse["coresident"]
    assert fam["marital_status"] == "widowed" and not family_facts(fam)["has_partner"]
    assert "分居" not in parents[0]["family"]
    assert not any(m["coresident"] for m in child["ext"]["family"]["members"] if m["role"] == "father")


def test_one_caregiver_accompanies_child_and_pays_once(tmp_path):
    sim, parents = family(tmp_path)
    deliver(sim, parents[0])
    child = sim.resident_registry.residents[9]
    agents = [*parents, child]
    sim.set_agents(agents)
    for parent in parents:
        health.initial_health(parent)
        health.health_ext(parent)["chronic"] = []
        parent["economy"] = {
            "daily_expense_by_category": {},
            "daily_expense": 0,
            "lifetime_expense": 0,
            "accounts": {"checking": 1000.0},
        }
    store = health.health_ext(child)
    sim.bus.emit("state.effects", agent=child, day=40, step={"life_events": [{"template_key": "illness"}]})
    assert store["sick"]
    schedule = {p["id"]: [("09:00", "上班工作")] for p in parents}
    sectors = {"firms": 0.0}
    hook = {
        "agents": agents,
        "day": 41,
        "schedule_map": schedule,
        "extension_state": {"economy_module": {"sectors": sectors}},
    }
    sim.bus.emit("on_day_start", **hook)
    assert "陪" in str(schedule[7])
    assert "陪" not in str(schedule[8])
    clinic = next(a for a in store["pending_care"] if a["kind"] == "clinic")
    sim.bus.emit("on_day_end", **hook)
    sim.bus.emit("on_day_end", **hook)
    assert parents[0]["economy"]["accounts"]["checking"] == 1000.0 - clinic["cost"]
    assert parents[1]["economy"]["accounts"]["checking"] == 1000.0
    assert sectors["firms"] == clinic["cost"]
    sim.bus.emit("on_day_start", **dict(hook, day=42))
    assert not store["sick"]
    history = child["resident_lifecycle"]["health_history"]
    assert [e["kind"] for e in history] == ["illness_start", "clinic", "illness_end"]


def test_child_admission_follows_birth_day_and_death_frees_place(tmp_path):
    from gaworld.education import store
    from gaworld.education.plugin import EducationPlugin
    from gaworld.settings.education import education_settings

    sim, parents = family(tmp_path)
    sim.config["records"] = {"output_dir": str(tmp_path)}
    sim.config["education"] = dict(education_settings()["education"], enabled=True)
    plugin = EducationPlugin()
    plugin.setup(sim)
    plugin.start({"sim": sim, "agents": parents})
    deliver(sim, parents[0], day=1)
    child = sim.resident_registry.residents[9]
    sim.set_agents([*parents, child])
    plugin.engine.advance(1, 365 * 3)
    with store.connection(plugin.engine.path, readonly=True) as db:
        assert store.students(db)[9]["status"] == "unassigned"
    plugin.engine.advance(365 * 3 + 1, 365 * 4)
    with store.connection(plugin.engine.path, readonly=True) as db:
        row = store.students(db)[9]
        assert (row["stage"], row["status"], row["payer"]) == ("学前", "active", 7)
    sim.bus.emit("resident.death", agent=child, day=365 * 4)
    with store.connection(plugin.engine.path, readonly=True) as db:
        row = store.students(db)[9]
        assert (row["status"], row["in_run"], row["schedule"]) == ("deceased", False, [])


def test_new_adult_opens_empty_account_and_only_earns_after_hire(tmp_path, monkeypatch):
    from gaworld.economy import finance

    monkeypatch.chdir(tmp_path)
    sim, parents = family(tmp_path)
    deliver(sim, parents[0])
    child = sim.resident_registry.residents[9]
    sim.config["economy"] = {"enabled": True, "output_dir": str(tmp_path / "economy")}
    hook = {
        "sim": sim,
        "config": sim.config,
        "agents": [child],
        "extension_state": {},
        "day": 1,
        "coarse": True,
        "daily_logs": {9: ""},
    }
    finance.on_simulation_start(hook)
    assert "economy" not in child
    child["age"] = 18
    sim.bus.emit("resident.birthday", agent=child, day=1)
    finance.on_day_start(hook)
    assert child["economy"]["initial_assets"]["total"] == 0
    finance.on_day_end(hook)
    assert child["economy"]["lifetime_income"] == 0
    child.update(job="教师", employment="employed")
    hook["day"] = 2
    finance.on_day_start(hook)
    finance.on_day_end(hook)
    assert child["economy"]["lifetime_income"] > 0


def test_checkpoint_restores_live_household_references(tmp_path):
    from copy import deepcopy

    from gaworld.family.assign import FamilyAssignment
    from gaworld.family.schema import Household

    sim, parents = family(tmp_path)
    records = {a["id"]: a["ext"]["family"] for a in parents}
    assignment = FamilyAssignment([Household("H", "couple", [7, 8])], deepcopy(records))
    sim.plugin_state("family").update(assignment=assignment, by_agent=assignment.by_agent)
    sim.config["resume_from_checkpoint"] = "prior:day_0090"
    sim.bus.emit("on_simulation_start", agents=parents, day=91)
    for parent in parents:
        assert assignment.by_agent[parent["id"]] is parent["ext"]["family"]


def test_archived_bank_account_in_stock_but_earns_no_more(tmp_path, monkeypatch):
    from copy import deepcopy

    from gaworld.economy import finance

    monkeypatch.chdir(tmp_path)
    sim, parents = family(tmp_path)
    sim.config["economy"] = {"enabled": True, "output_dir": str(tmp_path / "economy")}
    hook = {
        "sim": sim,
        "config": sim.config,
        "agents": parents,
        "extension_state": {},
        "day": 1,
        "coarse": True,
        "daily_logs": {7: "", 8: ""},
    }
    finance.on_simulation_start(hook)
    finance.on_day_start(hook)
    finance.on_day_end(hook)
    deceased = parents[1]
    estate = deepcopy(deceased["economy"])
    hook.update(day=2, agents=[parents[0]])
    finance.on_day_start(hook)
    finance.on_day_end(hook)
    assert estate == deceased["economy"]
    runtime = hook["extension_state"]["economy_module"]
    assert abs(runtime["audit_rows"][-1]["drift"]) < 0.05


def test_flat_continuation_rebuilds_household_with_newborn(tmp_path):
    sim, parents = family(tmp_path)
    deliver(sim, parents[0])
    child = sim.resident_registry.residents[9]
    sim.set_agents([*parents, child])
    sim.bus.emit("on_simulation_start", agents=sim.agents, day=41, resident_roster_restored=True)
    assignment = sim.plugin_state("family")["assignment"]
    assert assignment.household_for(9).agent_ids == [7, 8, 9]
    assert assignment.by_agent[9] is child["ext"]["family"]


def test_partial_period_earns_only_until_day_of_death(tmp_path, monkeypatch):
    from gaworld.economy import finance
    from gaworld.sim.longrun import plan_horizon
    from gaworld.sim.resident_roster import settlement_steps

    receipts = []
    for unit in ("day", "month", "year"):
        root = tmp_path / unit
        root.mkdir()
        monkeypatch.chdir(root)
        sim, parents = family(root)
        worker = parents[0]
        worker.update(job="教师", employment="employed", resident_lifecycle={"death_day": 4})
        sim.resident_registry.bind([worker])
        sim.config.update(random_seed=112, economy={"enabled": True, "output_dir": str(root / "economy")})
        hook = {
            "sim": sim,
            "config": sim.config,
            "agents": [worker],
            "extension_state": {},
            "day": 1,
            "coarse": True,
            "daily_logs": {7: ""},
        }
        finance.on_simulation_start(hook)
        for interval, _report in settlement_steps(plan_horizon(1, 365, unit), dynamic=True):
            day = interval.start_day
            hook.update(agents=sim.resident_registry.active(day), day=day, period_days=interval.days)
            finance.on_day_start(hook)
            finance.on_day_end(hook)
        rows = hook["extension_state"]["economy_module"]["day_rows"]
        assert [r["day"] for r in rows] == [1, 2, 3, 4]
        receipts.append(worker["economy"]["lifetime_income"])
    assert receipts[0] > 0 and receipts[0] == receipts[1] == receipts[2]


def test_sick_infant_gets_care_without_taking_leave_from_work(tmp_path):
    sim, parents = family(tmp_path)
    deliver(sim, parents[0])
    child = sim.resident_registry.residents[9]
    health.health_ext(child)["sick"] = {"label": "感冒", "severity": 0.9}
    care = health.care_plan(child, 41)
    assert [action["kind"] for action in care] == ["clinic"]
    assert health.health_ext(child)["absent_days"] == 0


def test_household_events_address_adults_and_never_infants(tmp_path, monkeypatch):
    from gaworld.events import life
    from gaworld.family import events
    from gaworld.family.assign import FamilyAssignment
    from gaworld.family.schema import Household

    sim, parents = family(tmp_path)
    deliver(sim, parents[0])
    child = sim.resident_registry.residents[9]
    sim.set_agents([*parents, child])
    records = {a["id"]: a["ext"]["family"] for a in sim.agents}
    sim.plugin_state("family")["assignment"] = FamilyAssignment(
        [Household("H", "nuclear", [7, 8, 9])], records
    )
    monkeypatch.setattr(
        events, "sample_family_event", lambda *args, **kwargs: {"template_key": "family_parent_call"}
    )
    queued = []
    monkeypatch.setattr(life, "add_life_event", lambda event, *args, **kwargs: queued.append(event))
    sim.bus.emit("on_day_start", day=41, agents_by_id=sim.agents_by_id, agents=[])
    assert [e["agent_ids"] for e in queued] == [[7, 8]]
    sim.bus.emit("on_day_start", day=42, agents_by_id={9: child}, agents=[])
    assert len(queued) == 1
