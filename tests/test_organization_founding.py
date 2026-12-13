"""End-to-end charter formation from an empty roster of organizations."""

import json

import pytest

from gaworld.organizations.schemas import OrganizationValidationError, validate_command
from gaworld.organizations.validation import validate_config
from tests.test_organization_finance import total
from tests.test_organization_governance import boot, queue


def start(path, day=1, **options):
    svc = boot(path, day, founding={"enabled": True, **options})
    svc.process_day(day)
    return svc


def launch(svc):
    choices = svc.candidates(svc.agents[1], "")
    action = "org:found:club-1-1:care:need_first:member_vote"
    assert action in choices
    assert not svc.handle_action(svc.agents[2], action, 1, "08:00")
    assert svc.handle_action(svc.agents[1], action, 1, "08:00")
    assert not svc.handle_action(svc.agents[1], action, 1, "09:00")
    svc.finish_day(1)
    svc.process_day(2)
    assert svc.store.detail("club-1-1") is None
    assert "照护" in svc.perception(svc.agents[3])


def respond(svc, number, choice="join"):
    action = "org:charter:club-1-1:" + choice
    return svc.handle_action(svc.agents[number], action, svc.day, "10:00")


def test_formed_by_consent_without_a_seed_or_unearned_funding(tmp_path):
    svc = start(tmp_path)
    balance = total(svc.context)
    launch(svc)
    assert not respond(svc, 1)
    assert respond(svc, 2)
    assert not respond(svc, 2)
    assert respond(svc, 3, "decline")
    svc.finish_day(2)
    svc.close()
    svc = start(tmp_path, 3, minimum_members=2)
    assert not svc.store.list_organizations()
    assert "2/3" in svc.perception(svc.agents[4])
    assert not respond(svc, 3)
    assert respond(svc, 4)
    svc.finish_day(3)
    svc.process_day(4)
    (org,) = svc.store.list_organizations()
    assert org["rule"] == "need_first" and org["governance"]["mode"] == "member_vote"
    assert org["created_by"]["source"] == "resident_charter"
    assert org["leader_id"] == 1 and org["balance_cents"] == 0
    assert {m["agent_id"] for m in svc.store.detail("club-1-1")["members"]} == {1, 2, 4}
    assert svc.agents[4]["ext"]["organizations"]["memberships"] == ["club-1-1"]
    assert total(svc.context) == pytest.approx(balance)
    assert not respond(svc, 2, "withdraw")
    assert "org:propose_rule:club-1-1:equal_split" in svc.candidates(svc.agents[4], "")
    svc.finish_day(4)
    report = json.loads((svc.output_dir / "governance.json").read_text())
    (charter,) = report["charters"]
    assert charter["status"] == "formed" and charter["resolved_day"] == 4
    assert charter["signers"] == [1, 2, 4]
    assert all(r["actor"]["source"] == "resident" for r in charter["history"])
    svc.close()


@pytest.mark.parametrize("reason", ["cancelled", "expired", "disabled", "founder_absent"])
def test_failed_charter_never_opens_account(tmp_path, reason):
    svc = start(tmp_path, recruitment_days=2)
    launch(svc)
    assert respond(svc, 2)
    svc.finish_day(2)
    svc.process_day(3)
    assert respond(svc, 3)
    if reason == "cancelled":
        assert respond(svc, 1, "withdraw")
    if reason == "expired":
        assert respond(svc, 2, "withdraw")
    svc.finish_day(3)
    svc.close()
    svc = boot(
        tmp_path,
        4,
        ids=(2, 3, 4) if reason == "founder_absent" else (1, 2, 3, 4),
        founding={"enabled": reason != "disabled"},
    )
    svc.process_day(4)
    assert svc.store.get("charters", "club-1-1")["status"] == reason
    assert not svc.store.list_organizations() and not svc.store.rows("members")
    assert not svc.store.rows("transactions")
    svc.close()


def test_no_double_sign_or_control_of_another_founder(tmp_path):
    svc = start(tmp_path)
    launch(svc)
    assert respond(svc, 2)
    repeated = queue(svc, "charter", "club-1-1", agent_id=2, choice="join")
    duplicate = queue(
        svc, "found", "other", agent_id=1, name="二号会", goal="互助", rule="equal_split", mode="leader"
    )
    reserved = queue(svc, "create", "club-1-1", leader_id=4, kind="community", name="占名")
    svc.finish_day(2)
    svc.process_day(3)
    for command in (repeated, duplicate, reserved):
        assert svc.store.command(command["command_id"])["status"] == "rejected"
    assert svc.store.get("charters", "club-1-1")["signers"] == [1, 2]
    svc.close()


@pytest.mark.parametrize(
    "fields",
    [
        {"initial_balance_cents": 100},
        {"member_ids": [2, 3]},
        {"mode": "off"},
        {"rule": "lottery"},
        {"name": " "},
        {"goal": "  "},
        {"mode": []},
    ],
)
def test_charter_cannot_assign_money_or_involuntary_members(fields):
    with pytest.raises(OrganizationValidationError):
        validate_command(
            {
                "type": "found",
                "organization_id": "care",
                "name": "互助会",
                "goal": "互助",
                "agent_id": 1,
                "mode": "leader",
                "rule": "equal_split",
                **fields,
            }
        )


@pytest.mark.parametrize("values", [{"minimum_members": 1}, {"recruitment_days": 0}, {"enabled": "yes"}])
def test_founding_config_bounds(values):
    with pytest.raises(ValueError, match="founding"):
        validate_config(
            {
                "organizations": {
                    "enabled": True,
                    "governance": {"enabled": True},
                    "founding": {"enabled": True, **values},
                }
            }
        )
