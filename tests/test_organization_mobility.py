"""Parent-child links, assets, education and employment at actual lifecycle boundaries."""

import json

from tests.test_organization_finance import total
from tests.test_organization_governance import boot


def test_generation_links_and_deceased_parent(tmp_path):
    svc = boot(tmp_path, mobility={"enabled": True, "bequests": True})
    parent, child, peer, other = svc.agents.values()
    parent.update(age=65, education="中学", social_neighbors=[3])
    parent.setdefault("ext", {})["family"] = {"members": [{"kind": "agent", "role": "child", "agent_id": 2}]}
    child.update(education="大学", employment="employed", age=30, social_neighbors=[3])
    child.setdefault("ext", {})["family"] = {"members": [{"kind": "agent", "role": "father", "agent_id": 1}]}
    peer.update(employment="employed")
    other.setdefault("ext", {})["family"] = {
        "members": [{"kind": "agent", "role": "mother", "agent_id": 999}]
    }
    svc.process_day(1)
    cash = child["economy"]["accounts"]["checking"]
    amount = parent["economy"]["accounts"]["checking"]
    before = total(svc.context)
    svc.end_memberships(parent, 1)
    svc.end_memberships(parent, 1)
    svc.finish_day(1)
    assert total(svc.context) == before
    assert child["economy"]["accounts"]["checking"] == round(cash + amount, 2)
    report = json.loads((svc.output_dir / "mobility.json").read_text())
    assert len(report["bequests"]) == 1
    assert report["linked_children"] == 1 and report["missing_parent_ids"] == [999]
    assert sum(map(sum, report["asset_matrix"])) == 1
    link = report["pairs"][0]
    assert link["parent_education"] == "中学" and link["child_education"] == "大学"
    assert link["shared_employed_contacts"] == [3]
    assert link["received_cents"] == round(amount * 100)
    assert link["parent_assets_cents"] >= round(amount * 100)
    svc.close()


def test_unobserved_families_and_minors_excluded(tmp_path):
    svc = boot(tmp_path, mobility={"enabled": True})
    parent, child, *_ = svc.agents.values()
    parent.setdefault("ext", {})["family"] = {"members": [{"kind": "agent", "role": "child", "agent_id": 2}]}
    child.update(age=10, family_dependant=True)
    svc.process_day(1)
    svc.finish_day(1)
    report = json.loads((svc.output_dir / "mobility.json").read_text())
    assert report["linked_children"] == 1 and report["censored_child_ids"] == [2]
    assert sum(map(sum, report["asset_matrix"])) == 0
    assert report["bequests"] == []
    svc.close()
