import base64

import pytest

from gaworld.apps import routes
from gaworld.city.bundle import CityBundle, city_root, new_manifest
from gaworld.city.config import apply_city
from gaworld.worlds import paths


@pytest.fixture
def installation(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "REPO_ROOT", str(tmp_path))
    for slug, code in [("港城", "cn"), ("湖城", "cn"), ("山城", "gb")]:
        manifest = new_manifest(
            slug=slug,
            name=slug,
            display_name=slug,
            place={"country_code": code, "country": code},
            scale="small",
        )
        CityBundle(city_root(tmp_path) / slug, manifest).save()
    return tmp_path


BASE = "/api/place-library"
CITY = {"kind": "city", "key": "港城"}
COUNTRY = {"kind": "country", "key": "CN"}


def post(action, scope, **values):
    return routes.dispatch_post(BASE + action, {**scope, **values})


def get(action, scope, **values):
    return routes.dispatch_get(BASE + action, {k: [v] for k, v in {**scope, **values}.items()})


def test_scoped_crud_file_and_search(installation):
    note = {"title": "潮汐", "source": "港务局通告", "text": "渡船在北码头停靠。"}
    item, code = post("/add", CITY, **note)
    assert code == 200
    assert post("/add", CITY, **note)[0]["id"] == item["id"]
    content = "前言。\n" + "一般说明。" * 100 + "\n渡船票务适用全国一卡通。"
    uploaded, code = post(
        "/add", COUNTRY, filename="交通说明.md", data=base64.b64encode(content.encode()).decode()
    )
    assert code == 200
    listed, code = get("", CITY)
    assert code == 200 and {i["id"] for i in listed["items"]} == {item["id"], uploaded["id"]}
    result, _ = get("", CITY, q="渡船")
    assert {i["kind"] for i in result["items"]} == {"city", "country"}
    assert "一卡通" in next(i["excerpt"] for i in result["items"] if i["kind"] == "country")
    detail, _ = get("/document", COUNTRY, id=uploaded["id"])
    assert detail["text"] == content
    download, code = get("/download", COUNTRY, id=uploaded["id"])
    assert code == 200 and download.content == content.encode()
    assert get("/document", CITY, id=uploaded["id"])[1] == 404
    assert post("/remove", CITY, id=uploaded["id"])[1] == 404
    assert post("/remove", COUNTRY, id=uploaded["id"])[1] == 200
    assert not get("", {"kind": "city", "key": "湖城"}, q="一卡通")[0]["items"]
    assert get("/download", COUNTRY, id=uploaded["id"])[1] == 404
    assert get("/document", CITY, id=item["id"])[0]["source"] == note["source"]


def test_scope_and_file_validation(installation):
    for bad_scope in [
        {"kind": "city", "key": "../港城"},
        {"kind": "country", "key": "missing"},
        {"kind": "invalid", "key": ""},
    ]:
        assert post("/add", bad_scope, title="t", text="test")[1] in (400, 404)
    for invalid in [
        {"filename": "损坏.docx", "data": "YWJj"},
        {"filename": "a.exe", "data": "YWJj"},
        {"title": "没有正文", "text": ""},
    ]:
        assert post("/add", CITY, **invalid)[1] == 400
    assert not get("", CITY)[0]["items"]


def test_retrieval_reaches_both_simulation_modes_and_interviews(installation, monkeypatch):
    from types import SimpleNamespace

    from gaworld.kernel.bus import EventBus
    from gaworld.knowledge.plugin import KnowledgeChannelPlugin
    from gaworld.memory import recall

    def configure(slug):
        return apply_city({"city": slug}, installation)

    config = configure("港城")
    ctx = SimpleNamespace(config=config, bus=EventBus())
    KnowledgeChannelPlugin().setup(ctx)
    post("/add", CITY, title="渡船班表", text="渡船末班船在南门。")
    country, _ = post("/add", COUNTRY, title="渡船年票", text="年票在全国通用。")
    agent = {"id": 8}
    for event in ("perception.sections", "fast_forward.perception.sections"):
        hook = (
            {"agent": agent, "scheduled_activity": "渡船"}
            if event == "perception.sections"
            else {"agent": {**agent, "job": "渡船售票员"}, "time_str": "fast_forward"}
        )
        block = "\n".join(ctx.bus.collect(event, **hook))
        assert "南门" in block and "全国通用" in block
        assert not ctx.bus.collect(event, agent=agent, scheduled_activity="滑雪")
    monkeypatch.setattr(recall, "retrieve_relevant_memories", lambda *a, **k: [])
    for slug, local, national in [("港城", True, True), ("湖城", False, True), ("山城", False, False)]:
        monkeypatch.setattr(recall, "CONFIG", configure(slug))
        hint = recall.evoke_memory(agent, "interview", "天气晴朗。" * 500, ["渡船"])["hint"]
        assert ("南门" in hint, "全国通用" in hint) == (local, national)
    post("/remove", COUNTRY, id=country["id"])
    block = "\n".join(ctx.bus.collect("perception.sections", agent=agent, scheduled_activity="渡船"))
    assert "全国通用" not in block and "南门" in block


def test_edit_rights_follow_place_ownership(installation, monkeypatch):
    from types import SimpleNamespace

    from gaworld import accounts
    from gaworld.accounts import context, policy

    monkeypatch.setattr(accounts, "enabled_store", lambda root: SimpleNamespace(city_owner=lambda slug: 7))
    for action in ("/add", "/remove"):
        assert policy.required("POST", BASE + action) == "member"
    for user, city_allowed, country_allowed in [
        (None, False, False),
        ({"id": 8, "role": "member", "can_create_city": True}, False, False),
        ({"id": 7, "role": "member", "can_create_city": False}, False, False),
        ({"id": 7, "role": "member", "can_create_city": True}, True, False),
        ({"id": 9, "role": "admin"}, True, True),
    ]:
        token = context.USER.set(user)
        try:
            for scope, allowed in ((CITY, city_allowed), (COUNTRY, country_allowed)):
                assert get("", scope)[0]["can_manage"] is allowed
                assert post("/add", scope, title="公示", text="公开时间")[1] == (200 if allowed else 403)
                assert post("/remove", scope, id="absent")[1] == (404 if allowed else 403)
        finally:
            context.USER.reset(token)


def test_reassignment_changes_city_library(installation):
    from gaworld.country import registry

    post("/add", COUNTRY, title="冬季交通", text="交通桥通行时间。")
    post("/add", CITY, title="渡船", text="本市码头。")
    registry.assign(installation, CITY["key"], "GB")
    assert [i["title"] for i in get("", CITY)[0]["items"]] == ["渡船"]
    assert get("", CITY)[0]["parent"]["key"] == "GB"
    assert not get("", {"kind": "country", "key": "GB"})[0]["items"]


def test_frozen_inputs_contain_searchable_text_and_exclude_originals(installation, monkeypatch):
    import io
    import json
    import zipfile
    from pathlib import Path

    from gaworld.cluster import bundle
    from gaworld.knowledge import place_library
    from gaworld.research import batch_inputs, batches

    directory = city_root(installation) / CITY["key"]
    seed = directory / "agents.csv"
    seed.write_text("id,name\n1,test\n")
    profiles = directory / "profiles.md"
    profiles.write_text("test")
    config = apply_city({"city": CITY["key"]}, installation)
    config.update(csv_path=str(seed), md_path=str(profiles))
    note, _ = post("/add", CITY, title="公交", text="公交到西门。")
    post("/add", COUNTRY, filename="公交.md", data=base64.b64encode("公交使用年票。".encode()).decode())
    data = bundle.build({}, str(seed), str(profiles), str(directory), place_library=config["place_library"])
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert not any(".sqlite" in name for name in archive.namelist())
        assert list(json.loads(archive.read("library/country_path.json"))[0]) == ["title", "source", "text"]
    package = bundle.extract(data, str(installation / "node"))
    monkeypatch.setattr(batches, "directory", lambda key: installation / "batch" / key)
    entry = batch_inputs.snapshot(config, "run", CITY["key"], 0, str(installation))
    frozen = batch_inputs.materialize(config, entry)
    post("/remove", CITY, id=note["id"])
    for snapshot in (frozen, package):
        snippet = place_library.context(snapshot, "公交")
        assert "西门" in snippet and "年票" in snippet
    assert Path(entry["assets"]["place_library.country_path"]["path"]).suffix == ".json"
    assert "西门" not in place_library.context(config, "公交")


def test_group_interviews_retrieve_for_each_question(installation, monkeypatch):
    from gaworld.interview.local import CityInterviewer
    from gaworld.interview.schema import Question, Respondent
    from gaworld.llm import providers

    config = apply_city({"city": CITY["key"]}, installation)
    post("/add", COUNTRY, title="铁路年票", text="年票在全国通用。")
    interviewer = CityInterviewer()
    monkeypatch.setattr(interviewer, "_config", lambda: config)
    monkeypatch.setattr(providers, "call_llm", lambda prompt, **kwargs: prompt)
    for kind, ref in (("agent", "1"), ("cohort", "group-1")):
        respondent = Respondent(kind=kind, city=CITY["key"], ref=ref, label="港城")
        assert "全国通用" in interviewer.ask(respondent, Question(id="q1", text="年票"), "answer")
        assert interviewer.ask(respondent, Question(id="q2", text="园艺"), "answer") == "answer"
