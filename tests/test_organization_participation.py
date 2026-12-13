"""Resident voice, voluntary exit and rule reconsideration in real organization accounts."""

import json

import pytest

from gaworld.organizations.validation import validate_config
from tests.test_organization_governance import boot, queue, seed


def start(path, day=1, **options):
    svc = boot(path, day, ids=(1, 2, 3, 4, 5), participation={"enabled": True, **options})
    if day == 1:
        seed(svc)
        svc.process_day(1)
    return svc


def change(svc):
    queue(svc, "set_rule", rule="need_first", rule_params={"max_award_cents": 50})
    svc.finish_day(1)
    svc.process_day(2)


def act(svc, number, choice, version=2):
    return svc.handle_action(svc.agents[number], f"org:respond:care:{version}:{choice}", svc.day, "09:00")


def test_petition_restores_previous_parameters_only_after_a_new_vote(tmp_path):
    svc = start(tmp_path)
    change(svc)
    assert act(svc, 2, "petition")
    assert not act(svc, 2, "petition")
    queue(svc, "apply_aid", agent_id=4, amount_cents=200)
    svc.finish_day(2)
    svc.process_day(3)
    assert not svc.store.rows("proposals")
    assert "1/2" in svc.perception(svc.agents[3])
    assert "联署" not in svc.perception(svc.agents[5])
    assert act(svc, 3, "petition")
    svc.finish_day(3)
    svc.close()
    svc = start(tmp_path, 4)
    svc.process_day(4)
    (p,) = svc.store.rows("proposals")
    assert p["review_of_version"] == 2 and p["status"] == "open"
    assert p["after"] == {"rule": "equal_split", "rule_params": {}}
    assert svc.store.detail("care")["balance_cents"] == 950
    for number in (2, 3):
        queue(svc, "cast_vote", proposal_id=p["proposal_id"], agent_id=number, choice="yes")
    svc.finish_day(4)
    svc.process_day(5)
    assert svc.store.detail("care")["rule_version"] == 2
    svc.finish_day(5)
    svc.process_day(6)
    org = svc.store.detail("care")
    assert org["proposals"][0]["status"] == "executed"
    assert (org["rule_version"], org["rule"], org["rule_params"]) == (3, "equal_split", {})
    assert org["balance_cents"] == 950
    svc.finish_day(6)
    svc.close()


def test_silence_is_not_loyalty_and_exit_is_not_erased_by_rejoining(tmp_path):
    svc = start(tmp_path)
    assert act(svc, 2, "stay", 1)
    assert act(svc, 3, "complain", 1)
    assert act(svc, 4, "leave", 1)
    assert not act(svc, 1, "leave", 1)
    assert not act(svc, 5, "complain", 1)
    assert not act(svc, 3, "petition", 1)
    svc.finish_day(1)
    svc.process_day(2)
    assert not svc.agents[4]["ext"]["organizations"]["memberships"]
    assert "投诉" in svc.perception(svc.agents[1])
    queue(svc, "add_member", agent_id=4)
    queue(svc, "add_member", agent_id=5)
    svc.finish_day(2)
    svc.process_day(3)
    svc.finish_day(3)
    data = json.loads((svc.output_dir / "governance.json").read_text())
    (row,) = data["organizations"][0]["participation"]
    assert row["cohort"] == [1, 2, 3, 4]
    assert row["silent_ids"] == [1]
    assert row["voluntary_exits"] == [4]
    assert row["stayed_ids"] == [2]
    assert row["complainants"] == [3]
    assert all(r["actor"]["source"] == "resident" for r in row["responses"])
    svc.close()


@pytest.mark.parametrize("invalid", ["outsider", "leader", "stale", "duplicate", "late", "newcomer"])
def test_recheck_queued_choices_at_boundary(tmp_path, invalid):
    svc = start(tmp_path, petition_days=1)
    change(svc)
    choice = "petition"
    number = 2
    if invalid == "late":
        svc.finish_day(2)
        svc.process_day(3)
    if invalid == "duplicate":
        assert act(svc, 2, "petition")
    if invalid == "newcomer":
        queue(svc, "add_member", agent_id=5)
    if invalid in ("newcomer", "outsider"):
        number = 5
    if invalid == "leader":
        number, choice = 1, "leave"
    if invalid == "stale":
        queue(svc, "set_rule", rule="equal_split")
    cmd = queue(svc, "respond", agent_id=number, rule_version=2, choice=choice)
    svc.finish_day(svc.day)
    svc.process_day(svc.day + 1)
    assert svc.store.command(cmd["command_id"])["status"] == "rejected"
    assert not svc.store.rows("proposals")
    svc.close()


def test_no_vote_from_departed_signer_and_no_duplicate_petition(tmp_path):
    svc = start(tmp_path, petition_days=2)
    change(svc)
    assert act(svc, 2, "petition")
    queue(svc, "remove_member", agent_id=2)
    assert act(svc, 3, "petition")
    svc.finish_day(2)
    svc.process_day(3)
    assert not svc.store.rows("proposals")
    assert act(svc, 4, "petition")
    svc.finish_day(3)
    svc.process_day(4)
    (p,) = svc.store.rows("proposals")
    assert p["electorate"] == [1, 3, 4]
    assert not act(svc, 1, "petition")
    svc.finish_day(4)
    svc.process_day(5)
    svc.finish_day(5)
    svc.process_day(6)
    assert len(svc.store.rows("proposals")) == 1
    assert svc.store.rows("proposals")[0]["status"] == "expired"
    svc.close()


def test_resigning_employee_frees_job_but_keeps_wage_claim(tmp_path):
    svc = boot(tmp_path, participation={"enabled": True})
    seed(svc, kind="company")
    queue(svc, "publish_job", job_id="j", occupation="设计师", vacancies=1, monthly_salary_cents=300000)
    queue(svc, "apply_job", agent_id=2, job_id="j")
    svc.process_day(1)
    assert svc.pay_wage(svc.agents[2], 15, svc.context, "work") == 10
    assert act(svc, 2, "leave", 1)
    svc.finish_day(1)
    svc.process_day(2)
    org = svc.store.detail("care")
    assert org["jobs"][0]["occupied"] == 0
    assert org["arrears_cents"] == 500
    assert svc.agents[2]["ext"]["organizations"]["employer_id"] is None
    queue(svc, "fund", amount_cents=500)
    svc.finish_day(2)
    svc.process_day(3)
    assert svc.store.detail("care")["arrears_cents"] == 0
    svc.close()


def test_disabled_and_cross_generation_reject_pending_responses(tmp_path):
    svc = start(tmp_path)
    assert act(svc, 2, "leave", 1)
    svc.finish_day(1)
    svc.close()
    svc = boot(tmp_path, stateful=False, participation={"enabled": True})
    seed(svc)
    svc.process_day(1)
    cmd = next(c for c in svc.store.commands() if c["type"] == "respond")
    assert cmd["status"] == "rejected" and "generation" in cmd["result"]["reason"]
    svc.finish_day(1)
    svc.close()
    svc = boot(tmp_path, day=2)
    assert not act(svc, 2, "leave", 1)
    cmd = queue(svc, "respond", agent_id=2, rule_version=1, choice="leave")
    svc.process_day(2)
    assert svc.store.command(cmd["command_id"])["status"] == "rejected"
    assert svc.store.get("members", "care:2")["left_day"] is None
    svc.close()


@pytest.mark.parametrize("settings", [{"enabled": 1}, {"petition_days": 0}, {"petition_percent": 101}])
def test_invalid_participation_config(settings):
    with pytest.raises(ValueError, match="participation"):
        validate_config(
            {
                "organizations": {
                    "enabled": True,
                    "governance": {"enabled": True},
                    "participation": {"enabled": True, **settings},
                }
            }
        )
