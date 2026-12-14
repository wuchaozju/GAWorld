"""Both real simulator time paths execute controlled organization actions."""

import copy
import json
import re
import shutil
from pathlib import Path

import pytest

from gaworld.organizations.store import OrganizationStore
from tests.fixtures.mock_llm import install


@pytest.mark.parametrize("fast_forward", [False, True])
@pytest.mark.parametrize("scenario", ["aid", "governance", "charter", "business", "society"])
def test_resident_application_executes_in_real_simulation(tmp_path, monkeypatch, fast_forward, scenario):
    import generative_city_sim as sim
    from gaworld.sim import _stages

    repo = Path(__file__).resolve().parents[1]
    shutil.copytree(repo / "data", tmp_path / "data")
    monkeypatch.chdir(tmp_path)
    config = copy.deepcopy(sim.CONFIG)
    charter = scenario == "charter"
    governance = scenario != "aid"
    business = scenario == "business"
    society = scenario == "society"
    ids = [4, 5, 6, 7] if society else ([4, 5] if business or charter else [4])
    days = 4 if governance else 2
    config.update(agent_ids=ids, sim_days=days, stateful=False, simulate_realtime=False, seconds_per_day=1)
    for section in (
        "news",
        "intervention",
        "distributed",
        "cluster",
        "visualization",
        "life_events",
        "infosources",
        "moltbook",
        "real_work",
        "travel",
    ):
        config[section] = {**config.get(section, {}), "enabled": False}
    config["news"]["info_seek"] = {"enabled": False}
    config["external_rag"] = {"bootstrap": {"enabled": False}}
    config["organizations"] = {
        "enabled": True,
        "output_dir": "output/organizations",
        "governance": {"enabled": governance},
        "seeds": [
            {
                "organization_id": "care",
                "name": "测试互助会",
                "kind": "community",
                "leader_id": 4,
                "initial_balance_cents": 30000,
                "rule": "equal_split",
                "rule_params": {"max_award_cents": 15000},
            }
        ],
    }
    if charter:
        config["organizations"].update(
            seeds=[], founding={"enabled": True, "minimum_members": 2}, participation={"enabled": True}
        )
    if business:
        config["organizations"].update(
            business={"enabled": True},
            governance={"enabled": False},
            seeds=[
                {
                    "organization_id": "shop",
                    "leader_id": 4,
                    "kind": "company",
                    "name": "商店",
                    "initial_balance_cents": 2000,
                }
            ],
        )
    if society:
        from gaworld.settings.organizations import organizations_settings

        options = organizations_settings()["organizations"]
        for section in options.values():
            if isinstance(section, dict) and "enabled" in section:
                section["enabled"] = True
        options.update(
            enabled=True,
            seeds=[
                {
                    "organization_id": "shop",
                    "kind": "company",
                    "leader_id": 4,
                    "name": "商店",
                    "initial_balance_cents": 10000,
                },
                {
                    "organization_id": "care",
                    "kind": "community",
                    "leader_id": 5,
                    "member_ids": [4, 6, 7],
                    "name": "照护会",
                    "initial_balance_cents": 10000,
                },
            ],
        )
        config["organizations"] = options
    config["long_run"] = {**config.get("long_run", {}), "enabled": fast_forward, "unit": "day"}
    monkeypatch.setattr(sim, "CONFIG", config)
    for name, value in {
        "AGENT_IDS": ids,
        "SIM_DAYS": days,
        "STATEFUL": False,
        "SIMULATE_REALTIME": False,
        "SECONDS_PER_DAY": 1,
        "NEWS_ENABLED": False,
        "INTERVENTION_ENABLED": False,
        "HUMAN_REALISM_ENABLED": False,
        "VISUALIZATION_ENABLED": False,
        "LIFE_EVENTS_ENABLED": False,
        "LONG_RUN_ENABLED": fast_forward,
    }.items():
        monkeypatch.setattr(sim, name, value, raising=False)
    original_choose = sim.choose_action

    def selected(actions, number):
        if society:
            targets = {
                4: ["org:produce:shop:1"],
                5: ["org:project:care:room:7500"],
                6: ["org:practice:care:tidy"],
                7: ["org:buy:shop:150", "org:practice:care:tidy"],
            }
            return next((t for t in targets[int(number)] if t in actions), "")
        if business:
            target = "org:produce:shop:1" if int(number) == 4 else "org:buy:shop:150"
            return target if target in actions else ""
        if not charter:
            return actions[0] if actions else ""
        targets = (
            ["org:found:club-4-1:care:need_first:member_vote"]
            if int(number) == 4
            else ["org:charter:club-4-1:join", "org:respond:club-4-1:1:leave"]
        )
        return next((a for a in targets if a in actions), "")

    def choose(agent, activity, actions, **kwargs):
        provider = kwargs.get("candidate_provider")
        choices = provider(agent, activity) if provider else []
        if governance:
            choices = [a for a in choices if a.startswith("org:")]
        if choices or charter:
            return selected(choices, agent["id"]) or "休息", {
                "decision_driver": "test-controlled-choice",
                "scores": {},
            }
        return original_choose(agent, activity, actions, **kwargs)

    monkeypatch.setattr(_stages, "choose_action", choose)  # the select_action stage looks it up here
    with install() as mock:
        if fast_forward:

            def day_response(prompt, _agent_id):
                match = re.search(r"【可执行动作】\n(\[[^\n]+\])", prompt)
                actions = json.loads(match.group(1)) if match else []
                return json.dumps(
                    {
                        "brief": "参与组织行动",
                        "memory": "组织行动",
                        "selected_action": selected(actions, _agent_id),
                        "state_changes": {},
                    }
                )

            if governance:
                mock.set_handler("fast_forward_day", day_response)
            else:
                mock.set_response(
                    "fast_forward_day",
                    json.dumps(
                        {
                            "brief": "申请资助",
                            "memory": "提出申请",
                            "selected_action": "org:apply_aid:care:15000",
                            "state_changes": {},
                        }
                    ),
                )
        sim.run_simulation()
        if fast_forward:
            assert len([call for call in mock.calls if call["task"] == "fast_forward_day"]) == days * len(ids)
    store = OrganizationStore(tmp_path / config.get("memory_dir", "output/memory") / "organizations.sqlite")
    try:
        if charter:
            org = store.detail("club-4-1")
            assert org["created_day"] == 3
            assert org["participation"][0]["voluntary_exits"] == [5]
            assert store.get("members", "club-4-1:5")["left_day"] == 4
            assert store.get_meta("last_processed_day") == days
            return
        if society:
            from gaworld.organizations.institutions import COMMANDS

            org = store.detail("care")
            assert len(store.rows("spillover")) == 4
            assert org["terms"] and org["mandates"] and org["opinions"][0]["phase"] == "complete"
            assert org["norms_daily"][-1]["tidy"] >= 1
            assert org["budgets"][0]["phase"] == "delivery"
            assert org["projects"][0]["status"] == "unfunded"
            assert store.detail("shop")["business"]["inventory"] >= 0
            assert sum(r["orders"] for r in store.rows("business_daily")) >= 1
            assert set(COMMANDS) >= {"practice", "project", "demand", "assign_staff"}
            assert not store.get_meta("recovery_required")
            return
        if business:
            org = store.detail("shop")
            assert sum(r["orders"] for r in org["business_daily"]) >= 1
            assert sum(r["profit_cents"] for r in org["business_daily"]) == 50 * sum(
                r["sold"] for r in org["business_daily"]
            )
            assert all(t["agent_id"] == 5 for t in org["transactions"] if t["purpose"] == "sale")
            return
        org = store.detail("care")
        assert org["applications"][0]["source"]["source"] == "resident"
        assert org["applications"][0]["paid_cents"] == 15000
        if governance:
            p = org["proposals"][0]
            assert p["status"] == "executed" and p["execution_day"] == 4
            assert org["rule"] == "need_first" and org["rule_version"] == 2
            assert org["ballots"][0]["choice"] == "yes"
            assert org["ballots"][0]["actor"]["source"] == "resident"
            assert p["resolved_day"] == 3 and p["opened_day"] == 2
        else:
            assert org["balance_cents"] == 15000
        assert store.get_meta("last_processed_day") == days
    finally:
        store.close()
