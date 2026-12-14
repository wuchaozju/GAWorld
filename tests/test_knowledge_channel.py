from concurrent.futures import ThreadPoolExecutor

import pytest

from gaworld.knowledge import store


@pytest.fixture(autouse=True)
def isolated_journal(tmp_path, monkeypatch):
    from gaworld.worlds import paths

    monkeypatch.setattr(paths, "knowledge_history_path", lambda: tmp_path / "dashboard" / "history.sqlite")


def test_world_scoped_delivery_and_relevant_passage(tmp_path):
    source = {
        "title": "出行手册",
        "source": "公交局.docx",
        "text": "地铁站开放。" * 120 + "\n公交改线后请到南门乘车。",
    }
    path = tmp_path / "world-a" / "knowledge.sqlite"
    other = tmp_path / "world-b" / "knowledge.sqlite"
    with ThreadPoolExecutor(2) as pool:
        counts = list(pool.map(lambda _: store.deliver(path, [source], [7]), range(2)))
    assert sorted(counts) == [0, 1]
    assert "南门" in store.recall(path, 7, "公交改线")
    assert "公交局.docx" in store.recall(path, 7, "公交改线")
    assert not store.recall(path, 8, "公交改线")
    assert not store.recall(other, 7, "公交改线")
    assert not other.exists()


def test_city_and_all_require_the_full_current_roster(tmp_path):
    import pytest

    from gaworld.apps import knowledge_api as api

    seed = tmp_path / "agents.csv"
    seed.write_text("id,name\n1,A\n2,B\n")
    pops = {
        k: api.Population(k, k, seed, tmp_path / k / "knowledge.sqlite", tmp_path / k) for k in ["a", "b"]
    }
    material = {"title": "公交", "source": "市报", "text": "公交改线后在南门乘车。"}
    body = {"materials": [material], "mode": "all", "recipients": {"a": [1, 2]}}
    with pytest.raises(ValueError):
        api.send(body, pops)
    body.update(mode="city", recipients={"b": [1]})
    with pytest.raises(ValueError):
        api.send(body, pops)
    body.update(mode="selected", recipients={"a": [1], "foreign": [1]})
    with pytest.raises(PermissionError):
        api.send(body, pops)
    assert not pops["a"].memory.exists()
    body.update(mode="all", recipients={k: [1, 2] for k in pops})
    assert api.send(body, pops) == {"delivered": 4, "added": 4, "failed": []}
    assert api.send(body, pops)["added"] == 0
    seed.write_text(seed.read_text() + "3,C\n")
    for p in pops.values():
        assert not store.recall(p.memory, 3, "公交")


def test_sources_and_simulation_entry_points(tmp_path, monkeypatch):
    import base64
    from io import BytesIO
    from types import SimpleNamespace
    from zipfile import ZipFile

    import pytest

    from gaworld.kernel.bus import EventBus
    from gaworld.knowledge import sources
    from gaworld.memory import recall
    from gaworld.plugins import builtin_plugins

    monkeypatch.setattr(
        sources,
        "web_search",
        lambda q, cfg: ("test", [{"title": q, "url": "https://example.org", "snippet": "公交改线"}]),
    )
    result = sources.preview({"kind": "search", "query": "线路"}, {})
    assert result["materials"][0]["text"] == "公交改线"
    with pytest.raises(ValueError, match="公开"):
        sources.page("http://127.0.0.1")
    buff = BytesIO()
    with ZipFile(buff, "w") as z:
        z.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:r><w:t>公交改线，请到南门。</w:t></w:r></w:p></w:document>',
        )
    item = sources.document("路线.docx", base64.b64encode(buff.getvalue()).decode())
    ctx = SimpleNamespace(config={"memory_dir": str(tmp_path)}, bus=EventBus())
    plugin = next(p for p in builtin_plugins() if p.id == "knowledge_channel")
    plugin.setup(ctx)
    store.deliver(store.database(ctx.config), [item], [1])
    for event in ("perception.sections", "fast_forward.perception.sections"):
        assert "南门" in ctx.bus.collect(event, agent={"id": 1}, scheduled_activity="公交")[0]
        assert not ctx.bus.collect(event, agent={"id": 2})
    monkeypatch.setitem(recall.CONFIG, "memory_dir", str(tmp_path))
    monkeypatch.setattr(recall, "retrieve_relevant_memories", lambda *a, **k: [])
    assert "南门" in recall.evoke_memory({"id": 1}, "interview", "公交")["hint"]
    assert "南门" not in recall.evoke_memory({"id": 2}, "interview", "公交")["hint"]


def test_member_destinations_and_interview_process_use_own_world(tmp_path, monkeypatch):
    import json

    from gaworld import worlds
    from gaworld.accounts import AccountStore
    from gaworld.accounts.context import USER, WORLD
    from gaworld.apps import knowledge_api as api
    from gaworld.interview.session import _child_env

    db = AccountStore(str(tmp_path / "accounts.sqlite"))
    db.init_schema()
    member = db.create_user("reader", "example-password-1", can_create_city=True)
    other = db.create_user("writer", "example-password-2")
    mine = db.create_world(member["id"], "我的城市")
    foreign = db.create_world(other["id"], "他人城市")
    for world in (mine, foreign):
        seed = tmp_path / worlds.seed_paths(world["id"])[0]
        seed.parent.mkdir(parents=True)
        seed.write_text("id,name\n1,test\n")
    monkeypatch.setattr(api.paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(api.accounts, "enabled_store", lambda root: db)
    user_token = USER.set(member)
    world_token = WORLD.set(mine)
    try:
        body, status = api.handle_get("/api/knowledge/targets")
        key = "world/" + mine["id"]
        assert status == 200 and [p["id"] for p in body["scopes"]] == [key]
        assert body["active"] == key
        assert (
            api.handle_post(
                "/api/knowledge/send",
                {
                    "materials": [{"title": "t", "source": "s", "text": "x"}],
                    "recipients": {"world/" + foreign["id"]: [1]},
                },
            )[1]
            == 403
        )
        cfg = json.loads(_child_env("")["GAWORLD_CONFIG_OVERRIDES"])
        assert tmp_path / store.database(cfg) == api.populations()[key].memory
    finally:
        WORLD.reset(world_token)
        USER.reset(user_token)


def test_pdf_upload_preserves_text_and_rejects_empty_scan():
    import base64
    from io import BytesIO

    import pytest
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    from gaworld.knowledge.sources import document

    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=100)
    blank = BytesIO()
    writer.write(blank)
    with pytest.raises(ValueError, match="文字"):
        document("scan.pdf", base64.b64encode(blank.getvalue()).decode())
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf (Bus stop at south gate) Tj ET")
    page[NameObject("/Contents")] = stream
    pdf = BytesIO()
    writer.write(pdf)
    assert "south gate" in document("guide.pdf", base64.b64encode(pdf.getvalue()).decode())["text"]


def test_partial_delivery_can_resume(tmp_path):
    from gaworld.apps import knowledge_api as api

    seed = tmp_path / "residents.csv"
    seed.write_text("id,name\n7,A\n")
    pops = {k: api.Population(k, k, seed, tmp_path / k / "knowledge.sqlite", tmp_path) for k in ["a", "b"]}
    blocker = tmp_path / "b"
    blocker.write_text("unavailable")
    payload = {
        "mode": "all",
        "recipients": {"a": [7], "b": [7]},
        "materials": [{"title": "公告", "source": "公告栏", "text": "明天修路。"}],
    }
    assert api.send(payload, pops) == {"delivered": 1, "added": 1, "failed": ["b"]}
    blocker.unlink()
    assert api.send(payload, pops) == {"delivered": 2, "added": 1, "failed": []}


def test_large_batch_and_retry(tmp_path):
    import pytest

    from gaworld.apps import knowledge_api as api

    seed = tmp_path / "agents.csv"
    seed.write_text("id,name\n7,A\n")
    pop = api.Population("a", "A", seed, tmp_path / "knowledge.sqlite", tmp_path)
    body = {
        "materials": [store.material(f"title {i}", "file", f"fact{i}") for i in range(100)],
        "recipients": {"a": [7]},
    }
    assert api.send(body, {"a": pop})["added"] == 1
    assert "fact42" in store.recall(pop.memory, 7, "fact42")
    assert api.send(body, {"a": pop})["added"] == 0
    body["materials"].append(store.material("overflow", "file", "excess"))
    with pytest.raises(ValueError, match="100"):
        api.send(body, {"a": pop})


def test_knowledge_search_requests_more_results_without_changing_news(monkeypatch):
    from gaworld.knowledge import sources

    def search(query, config):
        assert config["max_results"] == config["x_mcp"]["max_results"] == 20
        return "test", [{"title": query, "url": str(i), "snippet": str(i)} for i in range(20)]

    settings = {"news": {"info_seek": {"max_results": 4, "x_mcp": {"max_results": 5}}}}
    monkeypatch.setattr(sources, "web_search", search)
    assert len(sources.preview({"kind": "search", "query": "bus"}, settings)["materials"]) == 20
    assert settings["news"]["info_seek"] == {"max_results": 4, "x_mcp": {"max_results": 5}}


def test_delivery_history_groups_scopes_and_preserves_legacy(tmp_path, monkeypatch):
    from gaworld.apps import knowledge_api as api

    seed = tmp_path / "agents.csv"
    seed.write_text("id,name\n1,A\n2,B\n")
    pops = {k: api.Population(k, k, seed, tmp_path / k / "knowledge.sqlite", tmp_path) for k in ["a", "b"]}
    monkeypatch.setattr(api.paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(api, "populations", lambda: pops)
    item = store.material("早报", "公告栏", "公交改线")
    store.deliver(pops["a"].memory, [item], [1])
    body = {"mode": "all", "materials": [item], "recipients": {"a": [1, 2], "b": [1, 2]}}
    blocker = tmp_path / "b"
    blocker.touch()
    api.send(body, pops)
    blocker.unlink()
    api.send(body, pops)
    api.send(body, pops)
    seed.write_text("id,name\n1,changed\n")
    history, status = api.handle_get("/api/knowledge/history", {})
    assert status == 200 and len(history["items"]) == 3
    latest, retry, partial = history["items"]
    assert latest["materials"] == [{"title": "早报", "source": "公告栏"}]
    assert latest["time"] and latest["mode"] == "all"
    assert [s["added"] for s in latest["targets"]] == [0, 0]
    assert [s["added"] for s in retry["targets"]] == [0, 2]
    assert [s["status"] for s in partial["targets"]] == ["delivered", "failed"]
    assert partial["targets"][0]["residents"] == [[1, "A"], [2, "B"]]
    earlier, _ = api.handle_get("/api/knowledge/history", {"before": [str(retry["id"])]})
    assert [r["id"] for r in earlier["items"]] == [partial["id"]]
    legacy, status = api.handle_get("/api/knowledge/legacy", {})
    assert status == 200
    assert [(r["scope"], r["title"], r["count"]) for r in legacy["items"]] == [("a", "早报", 1)]
    monkeypatch.setattr(api, "populations", lambda: {"b": pops["b"]})
    visible, _ = api.handle_get("/api/knowledge/history", {})
    assert all([t["scope"] for t in r["targets"]] == ["b"] for r in visible["items"])
    assert api.handle_get("/api/knowledge/legacy", {})[0]["items"] == []


def test_history_cursor_and_concurrent_receipts(tmp_path, monkeypatch):
    from gaworld.apps import knowledge_api as api
    from gaworld.knowledge import history

    seed = tmp_path / "seed.csv"
    seed.write_text("id,name\n1,A\n")
    pop = api.Population("a", "A", seed, tmp_path / "knowledge.sqlite", tmp_path)
    available = {"a": pop}
    monkeypatch.setattr(api, "populations", lambda: available)
    monkeypatch.setattr(history, "PAGE_SIZE", 2)
    payload = {"recipients": {"a": [1]}, "materials": [store.material("source", "file", "passage")]}
    with ThreadPoolExecutor(3) as pool:
        replies = list(pool.map(lambda _: api.send(payload, available), range(3)))
    assert sorted(r["added"] for r in replies) == [0, 0, 1]
    first, _ = api.handle_get("/api/knowledge/history", {})
    assert len(first["items"]) == 2
    cursor = first["next_before"]
    more, _ = api.handle_get("/api/knowledge/history", {"before": [str(cursor)]})
    assert more["next_before"] is None
    receipts = first["items"] + more["items"]
    assert [r["id"] for r in receipts] == [3, 2, 1]
    assert sorted(r["targets"][0]["added"] for r in receipts) == [0, 0, 1]
    assert api.handle_get("/api/knowledge/history", {"before": ["bad"]})[1] == 400
