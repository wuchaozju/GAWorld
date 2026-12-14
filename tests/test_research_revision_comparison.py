"""Revision comparisons use the same registered IDs and the evidence available at revision time."""

from copy import deepcopy
from urllib.parse import urlsplit

import pytest

from gaworld.accounts.context import USER, WORLD
from gaworld.apps import research_api as api
from gaworld.research import study as store
from tests.test_landing_browser import landing_browser as landing_browser
from tests.test_research_workspaces import protocol_data, save_study
from tests.test_research_workspaces import workspace as workspace


def scored(h, effects, verdict, ci=None):
    return {
        **h,
        "verdict": verdict,
        "measure_grade": "b",
        "direction_only": False,
        "seeds_with_data": len(effects),
        "mean_effect": sum(effects) / len(effects) if effects else None,
        "seed_ci": ci,
        "effects": [{"seed": 42 + i, "effect": e} for i, e in enumerate(effects)],
    }


def revisions():
    p = protocol_data()
    p.update(execution_mode="tick", purpose="confirmatory")
    h = p["hypotheses"][0]
    h2 = {**h, "id": "H2", "statement": "Another question"}
    p["hypotheses"].append(h2)
    runtime = {
        "actual_agent_ids": [1],
        "seed_identity": {"sha256": "sample"},
        "actual_model": "model-a",
        "actual_provider": "provider",
        "actual_city": "Test City",
    }
    comparison = {"epochs": {"42": 2}, "runtime_identities": [["tick", "provider", "model-a"]]}
    ev = {
        "hypotheses": [scored(h, [-0.1], "inconclusive"), scored(h2, [], "unmeasured")],
        "quality": {"issues": []},
        "comparability": comparison,
    }
    parent = save_study(protocol=p, evaluation=ev, runtime=runtime, stage="reported")
    result, status = api.handle_post(f"/api/research/studies/{parent.id}/revise", {})
    assert status == 200, result
    return parent, store.load_study(result["study_id"])


def finish(child):
    h, h2 = child.protocol["hypotheses"]
    child.protocol["validity"]["seeds"] = [42, 43, 44]
    child.protocol["hypotheses"] = [h2, h]
    child.runtime = {
        "actual_agent_ids": [1],
        "seed_identity": {"sha256": "sample"},
        "actual_model": "model-a",
        "actual_provider": "provider",
        "actual_city": "Test City",
    }
    child.evaluation = {
        "hypotheses": [
            scored(h2, [], "unmeasured"),
            scored(h, [-0.1, -0.09, -0.11], "supported", [-0.13, -0.07]),
        ],
        "quality": {"issues": []},
        "comparability": {
            "epochs": {"42": 2, "43": 2, "44": 2},
            "runtime_identities": [["tick", "provider", "model-a"]],
        },
    }
    child.set_stage("reported")
    store.save_study(child)


def get_comparison(study):
    detail, status = api.handle_get(f"/api/research/studies/{study.id}")
    assert status == 200
    comparison = detail["reading"].get("revision")
    assert comparison is not None
    return comparison


def test_revision_uses_frozen_evidence_matches_ids_and_exports_the_same_comparison(workspace):
    parent, child = revisions()
    finish(child)
    parent.evaluation = {}
    parent.attempt += 1
    store.save_study(parent)
    comparison = get_comparison(child)
    rows = {r["id"]: r for r in comparison["rows"]}
    h1 = rows["H1"]
    assert "1" in " ".join(h1["changes"]) and "3" in " ".join(h1["changes"])
    assert "证据不足" in h1["conclusion"] and "支持" in h1["conclusion"]
    assert h1["evidence_status"] == "improved"
    assert rows["H2"]["evidence_status"] == "insufficient"
    report, _ = api.handle_get(f"/api/research/studies/{child.id}/report")
    for field in [*h1["changes"], h1["conclusion"], h1["evidence"]]:
        assert field in report["markdown"]


@pytest.mark.parametrize("change", ["direction", "metric", "condition", "runtime", "epoch", "sample"])
def test_changed_basis_cannot_turn_a_new_verdict_into_stronger_evidence(workspace, change):
    _, child = revisions()
    finish(child)
    h = child.protocol["hypotheses"][1]
    if change == "direction":
        h["direction"] = "increase"
    elif change == "metric":
        h["measure"] = "emotion"
    elif change == "condition":
        child.protocol["conditions"][1]["events"] = [
            {"day": 2, "time": "09:00", "description": "Changed intervention"}
        ]
    elif change == "runtime":
        child.runtime["actual_model"] = "model-b"
    elif change == "sample":
        child.runtime["actual_agent_ids"] = [2]
    else:
        child.evaluation["comparability"]["epochs"] = {"42": 3, "43": 3, "44": 3}
    store.save_study(child)
    row = next(r for r in get_comparison(child)["rows"] if r["id"] == "H1")
    assert row["evidence_status"] == "different"
    assert row["changes"]


def test_pending_added_removed_and_unavailable_parent(workspace):
    parent, child = revisions()
    h1, h2 = child.protocol["hypotheses"]
    child.protocol["hypotheses"] = [h1, {**h2, "id": "H3", "statement": "New observation"}]
    store.save_study(child)
    rows = {r["id"]: r for r in get_comparison(child)["rows"]}
    assert {k: v["evidence_status"] for k, v in rows.items()} == {
        "H1": "pending",
        "H2": "removed",
        "H3": "added",
    }
    parent.owner_id = "different-user"
    store.save_study(parent)
    comparison = get_comparison(child)
    assert not comparison["rows"] and comparison["notice"]
    assert "Another question" not in str(comparison)
    assert "revision_baseline" not in api.handle_get(f"/api/research/studies/{child.id}")[0]
    report, status = api.handle_get(f"/api/research/studies/{child.id}/report")
    assert status == 200 and comparison["notice"] in report["markdown"]
    assert "Another question" not in report["markdown"]


@pytest.mark.parametrize(("interval", "status"), [([-0.3, 0.1], "mixed"), ([-0.11, -0.09], "improved")])
def test_more_runs_do_not_override_a_wider_interval(workspace, interval, status):
    _, source = revisions()
    finish(source)
    result, _ = api.handle_post(f"/api/research/studies/{source.id}/revise", {})
    child = store.load_study(result["study_id"])
    child.evaluation = deepcopy(source.evaluation)
    child.runtime = deepcopy(source.runtime)
    child.protocol["validity"]["seeds"].append(45)
    h1 = child.evaluation["hypotheses"][1]
    h1["effects"].append({"seed": 45, "effect": -0.1})
    h1.update(seeds_with_data=4, seed_ci=interval)
    child.set_stage("evaluated")
    store.save_study(child)
    row = next(r for r in get_comparison(child)["rows"] if r["id"] == "H1")
    assert row["evidence_status"] == status
    assert "3 → 4" in row["evidence"] and "区间宽度" in row["evidence"]
    assert "判定相同" in row["conclusion"]


def test_older_revisions_use_visible_parent_and_mark_unknown_provenance(workspace):
    parent, child = revisions()
    finish(child)
    child.revision_baseline = {}
    child.language = "en"
    child.runtime.pop("seed_identity")
    store.save_study(child)
    comparison = get_comparison(child)
    assert "current saved source" in comparison["notice"]
    assert next(r for r in comparison["rows"] if r["id"] == "H1")["evidence_status"] == "unknown"
    store.delete_study(parent.id)
    assert not get_comparison(child)["rows"]


def test_ordinary_studies_do_not_show_a_revision_panel(workspace):
    record = save_study()
    detail, _ = api.handle_get(f"/api/research/studies/{record.id}")
    assert not detail["reading"].get("revision")


@pytest.mark.parametrize(("width", "variant"), [(390, "dashboard"), (1440, "terminal")])
def test_reader_can_compare_and_export_the_same_hypothesis(landing_browser, workspace, width, variant):
    _, child = revisions()
    finish(child)
    browser, base = landing_browser
    user, world = USER.get(), WORLD.get()
    path = f"/api/research/studies/{child.id}"
    page = browser.new_page(viewport={"width": width, "height": 900}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))

    def respond(route):
        requested = urlsplit(route.request.url).path
        if requested not in {path, path + "/report"}:
            return route.fulfill(json={})
        assert route.request.method == "GET"
        u, w = USER.set(user), WORLD.set(world)
        try:
            payload, status = api.handle_get(requested)
        finally:
            WORLD.reset(w)
            USER.reset(u)
        return route.fulfill(json=payload, status=status)

    try:
        page.route("**/api/**", respond)
        page.goto(f"{base}/site/{variant}/research.html?study_id={child.id}")
        panel = page.get_by_role("region", name="与来源研究对比")
        card = panel.locator("article").filter(has=page.get_by_role("heading", name="H1 · lower stress"))
        card.wait_for(timeout=5000)
        assert panel.locator("article").count() == 2
        assert "1 → 3" in card.inner_text()
        assert "证据不足" in card.inner_text() and "支持" in card.inner_text()
        card.locator("summary").focus()
        page.keyboard.press("Enter")
        assert card.get_by_role("columnheader", name="修订前").is_visible()
        assert card.get_by_role("cell", name="3 / 3").first.is_visible()
        assert card.evaluate(
            "el => el.scrollWidth <= el.clientWidth && el.getBoundingClientRect().right <= innerWidth"
        )
        with page.expect_download() as event:
            page.locator("#rwDownloadStudy").click()
        report = event.value.path().read_text(encoding="utf-8")
        for line in card.locator("dd").all_inner_texts():
            assert line in report
        assert not errors
    finally:
        page.close()


def test_extra_repeats_with_less_consistent_direction_cannot_be_called_stronger(workspace):
    _, source = revisions()
    finish(source)
    old = source.evaluation["hypotheses"][1]
    old.update(measure_grade="c", direction_only=True)
    store.save_study(source)
    receipt, _ = api.handle_post(f"/api/research/studies/{source.id}/revise", {})
    child = store.load_study(receipt["study_id"])
    child.evaluation = deepcopy(source.evaluation)
    child.runtime = deepcopy(source.runtime)
    child.protocol["validity"]["seeds"].append(45)
    new = child.evaluation["hypotheses"][1]
    new["effects"].append({"seed": 45, "effect": 0.2})
    new.update(seeds_with_data=4, seed_ci=[-0.3, 0.1], verdict="inconclusive")
    child.set_stage("reported")
    store.save_study(child)
    row = next(r for r in get_comparison(child)["rows"] if r["id"] == "H1")
    assert row["evidence_status"] == "mixed"
    assert "包含 0" in row["evidence"]
    assert "区间宽度" not in row["evidence"] and "-0.3" not in str(row["metrics"])
