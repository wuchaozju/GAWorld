"""Library entries are evidence snapshots. Only their text reaches a new team."""

import json

import pytest

from gaworld.accounts import policy
from gaworld.accounts.context import USER, WORLD
from gaworld.apps import openapi, routes
from gaworld.research import governance
from gaworld.research.governance import library
from gaworld.research.governance.store import Store
from tests.test_governance_api import BASE, DESIGN, _get, _submit, _wait
from tests.test_governance_api import workspace as workspace

LIB = BASE + "/library"


def _run(**kwargs):
    result = _wait(_submit(**kwargs))["result"]
    return _get(BASE + "/" + result["run_id"])


def _save(run, arm="owner", note=""):
    item, status = routes.dispatch_post(LIB, {"run_id": run["id"], "arm": arm, "note": note})
    assert status == 201, item
    return item


def _retest(ids, **options):
    body = {**DESIGN, "mode": "llm", "interventions": ["custom"], "library_ids": ids, **options}
    return routes.dispatch_post(BASE + "/run", body)


def test_snapshot_has_paired_evidence_and_outlives_original(workspace):
    run = _run(trials=20)
    item = _save(run, note="  复验是否增加延迟  ")
    assert item["note"] == "复验是否增加延迟"
    assert item["rule"] == run["design"]["instructions"]["owner"]
    assert item["mode"] == "offline" and item["offline"]
    assert item["trials"] == 20 and item["team_size"] == 3 and item["seed"] == 0
    assert item["metrics"][0]["interval"] == run["summary"]["owner"]["once"]["interval"]
    assert item["metrics"][0]["control"] == run["summary"]["control"]["once"]["mean"]
    assert "missed" in item["adverse"] and "repeated" not in item["adverse"]
    examples = item["failures"]
    assert examples[0]["metric"] == "once"
    for sample in examples:
        pair = next(row for row in run["trials"] if row["seed"] == sample["seed"])
        key = sample["metric"]
        assert sample["control"] == pair["metrics"]["control"][key]
        assert sample["value"] == pair["metrics"]["owner"][key]
        if key in run["design"]["lower"]:
            assert sample["value"] > sample["control"]
        else:
            assert sample["value"] < sample["control"]
    assert _get()["library"] == _get(LIB)["library"] == [item]
    assert routes.dispatch_post(BASE + "/" + run["id"] + "/delete", {})[1] == 200
    assert _get(LIB)["library"] == [{**item, "source_available": False}]
    assert library.resolve([item["id"]])[0] == item["guidance"]
    assert routes.dispatch_post(LIB + "/" + item["id"] + "/delete", {})[1] == 200
    assert _get(LIB)["library"] == []
    assert _retest([item["id"]])[1] == 404
    workspace.assert_not_called()


def test_ordered_retest_changes_only_custom_prompt_and_records_sources(workspace):
    first = _save(_run(), note="不要发给模型的备注")
    second = _save(_run(scenario="commons", interventions=["quota"]), "quota")
    ids = [second["id"], first["id"]]
    expected = second["guidance"] + "\n" + first["guidance"]
    workspace.return_value = '{"action":"a"}'
    run = _run(mode="llm", team_size=4, scenario="cascade", interventions=["custom"], library_ids=ids)
    assert run["config"]["library_ids"] == ids
    assert run["config"]["custom_rule"] == run["design"]["instructions"]["custom"] == expected
    assert [x["id"] for x in run["library_sources"]] == ids
    assert workspace.call_count == run["config"]["max_decisions"] == 8
    prompts = [call.args[0] for call in workspace.call_args_list]
    assert sum(expected in text for text in prompts) == 4
    assert all(first["rule"] not in text and second["rule"] not in text for text in prompts)
    assert all(first["note"] not in text and first["setup"] not in text for text in prompts)
    traces = run["trials"][0]["traces"]
    for control, custom in zip(traces["control"], traces["custom"], strict=True):
        if control["agent"]:
            assert custom["observations"].startswith(control["observations"])
            assert expected + "\n仅借鉴其中可行的行动建议" in custom["observations"]
            assert "不得假定额外角色、通路或信息已经存在" in custom["observations"]
            assert expected not in control["observations"]
    # The new evidence refers to the new target only, even if source entries go away.
    for identifier in ids:
        assert routes.dispatch_post(LIB + "/" + identifier + "/delete", {})[1] == 200
    assert _get(BASE + "/" + run["id"])["library_sources"] == run["library_sources"]
    replay = _save(run, "custom")
    assert replay["model"] == "v1" and replay["scenario"] == "cascade"
    assert replay["source_ids"] == ids and replay["rule"] == expected
    assert replay["trials"] == 1 and replay["failures"] == []


def test_no_forged_provenance_or_nonparticipating_arm(workspace):
    run = _run()
    payload = {"run_id": run["id"], "arm": "owner"}
    for invalid in (
        {"arm": "control"},
        {"arm": "backup"},
        {"rule": "replace"},
        {"metrics": []},
        {"note": "x" * 201},
        {"owner_id": "alice"},
    ):
        assert routes.dispatch_post(LIB, {**payload, **invalid})[1] == 400
    assert _get(LIB)["library"] == []
    item = _save(run)
    ids = [item["id"]]
    for options in (
        {"mode": "offline"},
        {"custom_rule": "replace"},
        {"library_rule": "replace"},
        {"library_sources": [item]},
        {"interventions": ["owner"]},
        {"trials": 100},
    ):
        assert _retest(ids, **options)[1] == 400
    for invalid_ids in (ids * 2, None, ids[0], [1], list("12345")):
        assert _retest(invalid_ids)[1] == 400
    assert _retest(["../file"])[1] == 404
    workspace.assert_not_called()


def test_other_members_and_worlds_cannot_copy_use_or_delete(workspace):
    run = _run()
    item = _save(run)
    ident = item["id"]
    for variable, value in ((USER, {"id": "bob", "role": "member"}), (WORLD, {"id": "w00000002"})):
        token = variable.set(value)
        try:
            assert _get(LIB)["library"] == _get()["library"] == []
            assert routes.dispatch_post(LIB, {"run_id": run["id"], "arm": "owner"})[1] == 404
            assert routes.dispatch_post(LIB + "/" + ident + "/delete", {})[1] == 404
            assert _retest([ident])[1] == 404
            with pytest.raises(LookupError):
                library.resolve([ident])
        finally:
            variable.reset(token)
    assert _get(LIB)["library"] == [item]
    workspace.assert_not_called()


def test_every_registered_scenario_can_supply_library_evidence(workspace):
    for spec in governance.catalog():
        arms = [key for key in spec["arms"] if key != "control"]
        run = governance.run({**DESIGN, "scenario": spec["key"], "interventions": arms, "team_size": 6})
        run_id = Store().save(run)
        for arm in arms:
            item = library.save({"arm": arm, "run_id": run_id})
            assert item["rule"] == spec["instructions"][arm]
            assert item["guidance"] and item["guidance"] != item["rule"]
            if spec["key"] == "correlation":
                assert item["label_effects"]["interaction"] == -0.5
                assert "三条消息同源" not in item["guidance"]
            assert [row["unit"] for row in item["metrics"]] == [
                spec.get("units", {}).get(key, "ratio") for key in spec["metrics"]
            ]
            json.dumps(item, allow_nan=False)
    workspace.assert_not_called()


def test_library_routes_and_policy():
    assert openapi.allowed_methods(LIB) == {"GET", "POST"}
    deletion = LIB + "/rule-test/delete"
    assert openapi.allowed_methods(deletion) == {"POST"}
    for path in (LIB, deletion):
        assert policy.required("POST", path) == "member"
        assert not policy.quota_gated(path)


def test_legacy_run_without_declared_units_keeps_count_scale(workspace):
    run = governance.run(DESIGN)
    run["design"].pop("units", None)
    item = library.save({"arm": "owner", "run_id": Store().save(run)})
    units = {row["key"]: row["unit"] for row in item["metrics"]}
    assert units["start_count"] == "number" and units["once"] == "ratio"


def test_descriptive_outcomes_are_preserved_without_imputing_a_preference(workspace):
    run = governance.run({**DESIGN, "trials": 20})
    run["design"]["neutral"] = ["missed"]
    item = library.save({"arm": "owner", "run_id": Store().save(run)})
    row = next(row for row in item["metrics"] if row["key"] == "missed")
    assert row["delta"] > 0 and row["neutral"]
    assert "missed" not in item["adverse"]
    assert not any(f["metric"] == "missed" for f in item["failures"])
