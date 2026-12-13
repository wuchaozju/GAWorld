"""Cross-organization transfers, competition for members and institutional succession."""

import json

import pytest

from gaworld.economy.organization_accounts import organization_account_balance
from tests.test_organization_finance import total
from tests.test_organization_governance import boot, queue


def start(path, day=1, **options):
    svc = boot(path, day, ids=(1, 2, 3, 4, 5, 6), agreements={"enabled": True, "decision_days": 2, **options})
    if day == 1:
        for oid, leader, members, amount in (("care", 1, [2, 3], 1001), ("union", 4, [5], 101)):
            queue(
                svc,
                "create",
                oid,
                name=oid,
                leader_id=leader,
                member_ids=members,
                initial_balance_cents=amount,
                kind="community",
            )
    svc.process_day(day)
    return svc


def advance(svc):
    svc.finish_day(svc.day)
    svc.process_day(svc.day + 1)


def propose(svc, kind, target="union", proposer=1, **extra):
    cmd = queue(svc, "offer", agent_id=proposer, operation=kind, target_id=target, **extra)
    advance(svc)
    result = svc.store.command(cmd["command_id"])
    assert result["status"] == "applied", result
    return cmd["command_id"]


def sign(svc, contract, number, choice="accept"):
    return queue(svc, "sign", agreement_id=contract, agent_id=number, choice=choice)


def balances(svc):
    amounts = {}
    for o in svc.store.list_organizations():
        oid = o["organization_id"]
        amounts[oid] = o["balance_cents"]
        assert organization_account_balance(svc.context, oid) == o["balance_cents"]
        assert o["balance_cents"] == o["income_cents"] - o["expense_cents"]
    return amounts


def test_no_donation_before_counterparty_signs_or_twice_after_resume(tmp_path):
    svc = start(tmp_path)
    initial = total(svc.context)
    aid = propose(svc, "share", amount_cents=301)
    assert balances(svc) == {"care": 1001, "union": 101}
    assert "301" in svc.perception(svc.agents[4])
    assert not svc.handle_action(svc.agents[5], f"org:sign:care:{aid}:accept", 2, "12:00")
    assert svc.handle_action(svc.agents[4], f"org:sign:care:{aid}:accept", 2, "12:00")
    again = sign(svc, aid, 4)
    advance(svc)
    assert svc.store.command(again["command_id"])["status"] == "rejected"
    assert balances(svc) == {"care": 700, "union": 402}
    for oid in ("care", "union"):
        detail = svc.store.detail(oid)
        assert detail["agreements"][0]["status"] == "executed"
        assert detail["transactions"][-1]["receipt"]["agreement_id"] == aid
    assert total(svc.context) == pytest.approx(initial)
    svc.finish_day(3)
    svc.close()
    svc = start(tmp_path, 4)
    assert balances(svc) == {"care": 700, "union": 402}
    assert len(svc.store.rows("agreements")) == 1
    svc.close()


@pytest.mark.parametrize(
    "condition,expected",
    [
        ("decline", "rejected"),
        ("no_reply", "expired"),
        ("handover", "invalidated"),
        ("close", "invalidated"),
        ("spent", "insufficient_funds"),
        ("new_policy", "invalidated"),
    ],
)
def test_agreement_never_uses_stale_authority_or_overdraws(tmp_path, condition, expected):
    svc = start(tmp_path)
    contract = propose(svc, "share", amount_cents=901)
    if condition == "handover":
        queue(svc, "handover", leader_id=2)
        queue(svc, "handover", leader_id=1)
    if condition == "close":
        queue(svc, "close", "union")
    if condition == "new_policy":
        queue(svc, "set_governance", governance={"mode": "off"})
    if condition == "spent":
        queue(svc, "apply_aid", agent_id=2, amount_cents=200)
        advance(svc)
    if condition != "no_reply":
        sign(svc, contract, 4, "decline" if condition == "decline" else "accept")
    advance(svc)
    if condition == "no_reply":
        advance(svc)
    assert svc.store.get("agreements", contract)["status"] == expected
    assert balances(svc) == {"care": 801 if condition == "spent" else 1001, "union": 101}
    svc.close()


def test_voluntary_split_then_absorption_preserves_lineage_and_balances(tmp_path):
    svc = start(tmp_path)
    initial = total(svc.context)
    split = propose(svc, "split", target="branch", proposer=2, name="支会")
    sign(svc, split, 3)
    advance(svc)
    assert svc.store.detail("branch") is None
    sign(svc, split, 1)
    advance(svc)
    assert balances(svc) == {"care": 334, "union": 101, "branch": 667}
    assert svc.store.detail("branch")["leader_id"] == 2
    assert svc.agents[2]["ext"]["organizations"]["memberships"] == ["branch"]
    assert svc.agents[1]["ext"]["organizations"]["memberships"] == ["care"]
    cmd = queue(svc, "offer", "branch", agent_id=2, operation="merge", target_id="union")
    advance(svc)
    for n in (3, 4, 5):
        queue(svc, "sign", "branch", agreement_id=cmd["command_id"], agent_id=n, choice="accept")
    advance(svc)
    assert balances(svc) == {"care": 334, "union": 768, "branch": 0}
    branch = svc.store.detail("branch")
    assert branch["status"] == "closed" and branch["successor_id"] == "union"
    assert svc.store.detail("union")["predecessor_ids"] == ["branch"]
    assert branch["parent_id"] == "care" and all(m["left_day"] for m in branch["members"])
    assert svc.agents[3]["ext"]["organizations"]["memberships"] == ["union"]
    assert total(svc.context) == pytest.approx(initial)
    svc.finish_day(6)
    report = json.loads((svc.output_dir / "governance.json").read_text())
    assert [a["operation"] for a in report["agreements"]] == ["split", "merge"]
    svc.close()


def test_dissolution_returns_assets_to_source_after_unanimous_consent(tmp_path):
    svc = start(tmp_path)
    initial = total(svc.context)
    agreement = queue(svc, "offer", agent_id=1, operation="dissolve")["command_id"]
    advance(svc)
    sign(svc, agreement, 2)
    advance(svc)
    assert svc.store.detail("care")["status"] == "open"
    sign(svc, agreement, 3)
    advance(svc)
    assert svc.store.detail("care")["status"] == "closed"
    assert balances(svc)["care"] == 0
    assert total(svc.context) == pytest.approx(initial)
    assert svc.agents[2]["ext"]["organizations"]["memberships"] == []
    cmd = queue(svc, "fund", amount_cents=100)
    advance(svc)
    assert svc.store.command(cmd["command_id"])["status"] == "rejected"
    svc.close()


def test_competing_invitations_require_personal_choice(tmp_path):
    svc = start(tmp_path)
    for oid, leader in (("care", 1), ("union", 4)):
        queue(svc, "offer", oid, agent_id=leader, operation="recruit", invitee_id=6)
    advance(svc)
    offers = svc.store.rows("agreements")
    assert len(offers) == 2 and not svc.agents[6]["ext"]["organizations"]["memberships"]
    for a in offers:
        action = f"org:sign:{a['organization_id']}:{a['agreement_id']}:" + (
            "accept" if a["organization_id"] == "union" else "decline"
        )
        assert svc.handle_action(svc.agents[6], action, 2, "10:00")
    advance(svc)
    assert svc.agents[6]["ext"]["organizations"]["memberships"] == ["union"]
    svc.close()


def test_no_forced_merge_or_stale_signature(tmp_path):
    svc = start(tmp_path)
    contract = propose(svc, "merge")
    for n in (2, 3, 4):
        sign(svc, contract, n)
    advance(svc)
    assert svc.store.detail("care")["status"] == "open"
    queue(svc, "add_member", "union", agent_id=6)
    sign(svc, contract, 5)
    advance(svc)
    assert svc.store.get("agreements", contract)["status"] == "invalidated"
    assert balances(svc) == {"care": 1001, "union": 101}
    svc.close()


def test_single_leader_cannot_give_money_to_self(tmp_path):
    svc = start(tmp_path)
    queue(svc, "add_member", "union", agent_id=1)
    queue(svc, "handover", "union", leader_id=1)
    cmd = queue(svc, "offer", agent_id=1, operation="share", target_id="union", amount_cents=900)
    advance(svc)
    assert svc.store.command(cmd["command_id"])["status"] == "rejected"
    assert balances(svc) == {"care": 1001, "union": 101}
    svc.close()


def test_existing_signed_agreement_does_not_cross_generation(tmp_path):
    svc = start(tmp_path)
    contract = propose(svc, "share", amount_cents=200)
    old = sign(svc, contract, 4)
    svc.finish_day(2)
    svc.close()
    svc = boot(tmp_path, stateful=False, agreements={"enabled": True})
    svc.process_day(1)
    assert "generation" in svc.store.command(old["command_id"])["result"]["reason"]
    assert not svc.store.rows("agreements")
    svc.close()


def test_late_branch_collision_never_claims_existing_organization(tmp_path):
    svc = start(tmp_path)
    aid = propose(svc, "split", target="branch", proposer=3, name="支会")
    sign(svc, aid, 1)
    sign(svc, aid, 2)
    queue(svc, "create", "branch", leader_id=6, name="他人组织", kind="community")
    advance(svc)
    assert svc.store.get("agreements", aid)["status"] == "invalidated"
    assert svc.store.detail("branch")["leader_id"] == 6
    assert balances(svc) == {"care": 1001, "union": 101, "branch": 0}
    svc.close()
