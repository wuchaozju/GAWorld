"""First launch, reviewed portraits and private day simulations."""

from uuid import uuid4

import pytest

from gaworld.sim import period
from gaworld.twin import binding, companion
from gaworld.twin.backend import TwinBackend


def service(tmp_path, model, **kwargs):
    path = tmp_path / "bindings.json"
    server = TwinBackend(tmp_path, path, model=model, city_places=[], **kwargs)
    token = server.authenticate(binding.issue_code(path=path))["token"]
    return server, token


def test_distill_three_passes_only_from_supplied_text(tmp_path):
    prompts = []
    replies = iter(
        [
            '{"name":"误识别","job":"设计师","summary":"关注社区","daily_life":"早起"}',
            '{"voice":{"sentences":"简短","phrases":["先试试"]},"values_ranked":["家人"]}',
            '{"mental_models":[{"name":"试验","gist":"先做样品"}],"heuristics":[{"rule":"关注成本"}]}',
        ]
    )

    def model(prompt):
        prompts.append(prompt)
        return next(replies)

    api, token = service(tmp_path, model)
    source = {"name": "小舟", "text": "我喜欢散步，平时做社区设计。"}
    assert api.onboarding("wrong", "distill", source)["status"] == 401
    assert api.onboarding(token, "distill", {**source, "text": "x" * 6001})["status"] == 400
    preview = api.onboarding(token, "distill", source)
    assert not preview["incomplete"]
    assert len(prompts) == 3 and all(source["text"] in prompt for prompt in prompts)
    portrait = preview["portrait"]
    assert portrait["name"] == "小舟"
    assert "先做样品" in portrait["thinking"] and "关注成本" in portrait["thinking"]
    assert "先试试" in portrait["voice"] and portrait["values"] == "家人"
    assert not (tmp_path / "personal").exists()
    assert api.agents(token)["current"] is None
    assert api.onboarding(token, "distill", source)["status"] == 503


def test_private_creation_and_day_isolation(tmp_path, monkeypatch):
    prompts = []

    def model(prompt):
        prompts.append(prompt)
        return '{"brief":"今天到了河岸","memory":"还要去散步","state_changes":{"stress":0.04}}'

    def unexpected(*args, **kwargs):
        pytest.fail("a private day may not write global memory")

    monkeypatch.setattr(period, "_append_memory_record", unexpected)
    api, token = service(tmp_path, model)
    other = api.authenticate(binding.issue_code(path=api.bindings_path))["token"]
    paired = api.authenticate(api.pair_device(token)["code"])["token"]
    payload = {"request_id": str(uuid4()), "portrait": {"name": "小舟", "thinking": "先设计试验"}}
    assert api.onboarding("invalid", "create", payload)["status"] == 401
    assert api.onboarding(token, "create", {"request_id": str(uuid4())})["status"] == 400
    key = api.onboarding(token, "create", payload)["agent_id"]
    assert key < 0 and api.onboarding(token, "create", payload)["agent_id"] == key
    assert (
        api.onboarding(token, "create", {**payload, "portrait": {"name": "新", "voice": "短句"}})["status"]
        == 409
    )
    assert api.agents(other)["agents"] == []
    assert api.bind(other, key)["status"] == 404
    assert api.agents(paired)["agents"][0]["id"] == key
    assert api.bind(paired, key)["ok"]
    assert api.shared(token, payload={"bound_agent": key, "revision": 0, "text": "喜爱徒步"}, write=True)[
        "ok"
    ]
    assert (
        api.submit(token, [{"bound_agent": key, "ts": 100.0, "report_id": "p", "note": "今天见了同学"}])[
            "accepted"
        ]
        == 1
    )
    request = {"bound_agent": key, "day": 1}
    assert api.onboarding(other, "advance", request)["status"] == 409
    assert api.onboarding(token, "advance", {**request, "bound_agent": 9})["status"] == 409
    assert api.onboarding(token, "advance", {**request, "day": 2})["status"] == 409
    first = api.onboarding(token, "advance", request)["personal_day"]
    assert first["day"] == 1 and not first["fallback"]
    assert api.onboarding(paired, "advance", request)["personal_day"] == first
    assert len(prompts) == 1
    assert all(item in prompts[0] for item in ("喜爱徒步", "今天见了同学", "先设计试验"))
    assert api.life(paired)["personal_day"] == first
    assert api.onboarding(token, "advance", {**request, "day": 2})["personal_day"]["day"] == 2
    assert "还要去散步" in prompts[1]
    assert api.onboarding(token, "advance", request)["status"] == 409
    second = api.onboarding(other, "create", payload)["agent_id"]
    assert second != key and api.life(other)["personal_day"] is None


def test_existing_resident_profile_and_model_fallback(tmp_path):
    roster = tmp_path / "residents.csv"
    roster.write_text("id,name,job,age\n3,华,教师,30\n", encoding="utf-8")
    profile = tmp_path / "residents.md"
    profile.write_text("## Profile 03｜华\n爱读书\n## Profile 04｜测试\n另一人", encoding="utf-8")
    prompts = []
    api, token = service(
        tmp_path,
        lambda prompt: prompts.append(prompt) or "bad response",
        roster_path=roster,
        profiles_path=profile,
        state_dir=tmp_path,
    )
    assert api.bind(token, 3)["ok"]
    advance = {"bound_agent": 3, "day": 1}
    day = api.onboarding(token, "advance", advance)["personal_day"]
    assert day["fallback"] and day["text"]
    assert "爱读书" in prompts[0] and "另一人" not in prompts[0]
    assert api.life(token)["personal_day"] == day
    assert not (tmp_path / "memory").exists()


def test_local_model_disallows_cloud_and_handles_bad_inputs(monkeypatch):
    monkeypatch.setenv("GAWORLD_TWIN_MODEL", "some:cloud")
    with pytest.raises(RuntimeError):
        companion.local_model("test")
    for item in (None, {}, {"name": "  "}, {"name": "x", "summary": "x" * 601}):
        with pytest.raises(ValueError):
            companion.portrait(item)
