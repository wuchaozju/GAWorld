import json
from copy import deepcopy

import pytest


def test_cabinet_outcomes_follow_actual_holders_and_contention():
    from gaworld.creativity.cabinet import ORIGINAL, evaluate, event_tape

    plan = dict(ORIGINAL, layout="slots", borrow="name", handoff="name", give_back="clear")
    tape = event_tape("transfer", 7)
    trace = evaluate(plan, tape)
    assert trace["search_seconds"] < evaluate(dict(plan, handoff="skip"), tape)["search_seconds"]
    assert trace["handling_seconds"] > evaluate(ORIGINAL, tape)["handling_seconds"]
    assert all(r["seconds"] > 0 for r in trace["searches"])
    rush = event_tape("rush", 7)
    assert sum(x["wait"] for x in evaluate(dict(plan, layout="board"), rush)["transactions"]) > 0
    assert sum(x["wait"] for x in evaluate(plan, rush)["transactions"]) == 0
    assert trace == evaluate(plan, tape)
    with pytest.raises(ValueError):
        evaluate(dict(plan, layout="magic"), tape)


def answers_for_creativity(policy):
    from gaworld.creativity.cabinet import ORIGINAL

    choices = [
        {"idea": "移用格位", "prediction": "能直接找到人", "source_ids": [1], "policy": policy},
        {"idea": "先保持原样", "prediction": "交接不用额外花时间", "source_ids": [], "policy": ORIGINAL},
    ]
    return [json.dumps({"problem": "几次找电钻", "ideas": choices}), '{"pick":1,"reason":"想测试持有人线索"}']


def test_project_trial_freezes_version_before_hidden_events():
    from gaworld.creativity import cabinet, workshop

    models = []
    plan = dict(cabinet.ORIGINAL, borrow="name", give_back="clear", layout="slots")

    def model(prompt):
        models.append(prompt)
        if "【构思】" in prompt:
            return answers_for_creativity(plan)[0]
        if "【取舍】" in prompt:
            return answers_for_creativity(plan)[1]
        return json.dumps({"files": {"cabinet.json": json.dumps(plan)}})

    methods = [{"source": "给道具留位置", "method": "标出空位"}]
    first = workshop.propose("creativity", methods, [], model)
    trial = workshop.try_version(first, [], 42)
    assert len(models) == 3 and trial["method_plan"]["selected"] == methods
    assert len(trial["method_plan"]["ideas"]) == 2
    assert trial["verdict"] == "keep"
    workshop.propose("creativity", methods, [trial], model)
    assert "searches" in models[-2]
    assert "hidden_results" not in "".join(models)
    second = workshop.try_version(dict(first, policy=cabinet.ORIGINAL), [trial], 42)
    assert second["verdict"] == "discard"
    assert workshop.incumbent([trial, second]) == plan
    assert trial["policy"] == plan


def test_invalid_artifact_is_reported():
    from gaworld.creativity.workshop import propose

    answers = iter(
        [
            '{"use":[]}',
            '{"deliverable":"提案","sample":"取工具","actions":["看柜子"]}',
            '{"files":{"other.txt":"bad"}}',
        ]
    )
    with pytest.raises(ValueError, match=r"cabinet\.json"):
        propose("baseline", [], [], lambda _p: next(answers))


def test_live_actions_opt_in_and_survive_resume(tmp_path):
    from gaworld.creativity import cabinet
    from gaworld.creativity.plugin import CabinetCreativityPlugin
    from gaworld.kernel import build_kernel

    result = dict(cabinet.ORIGINAL, layout="slots", borrow="name", give_back="clear")

    def llm(prompt, **_kwargs):
        if "【经历提取】" in prompt:
            return '{"methods":[{"source":"修工具","method":"整理工具"}]}'
        if "【构思】" in prompt:
            return answers_for_creativity(result)[0]
        if "【取舍】" in prompt:
            return answers_for_creativity(result)[1]
        if "【选择做法】" in prompt:
            return '{"use":[]}'
        if "【直接演练】" in prompt:
            return '{"deliverable":"规程","sample":"借钻","actions":["放名牌"]}'
        if "【居民工作草稿】" in prompt:
            return '{"draft":"试试名牌"}'
        return json.dumps({"files": {"cabinet.json": json.dumps(result)}})

    agent = {"id": 8, "name": "林", "daily_life": "修工具"}
    hook = {"agent": agent, "activity": "社区工具柜值班", "day": 1, "time_str": "10:00", "step_minutes": 15}

    def setup(enabled):
        ctx = build_kernel(
            {
                "creativity": {"enabled": enabled},
                "memory_dir": str(tmp_path / "memory"),
                "records": {"output_dir": str(tmp_path)},
            },
            llm=llm,
        )
        CabinetCreativityPlugin().setup(ctx)
        return ctx

    assert setup(False).bus.collect("action.candidates", **hook) == []
    ctx = setup(True)
    assert not ctx.bus.collect("action.candidates", **dict(hook, activity="睡觉"))
    assert ctx.bus.filter("action.outcome", "原动作", **hook, action="休息") == "原动作"
    for index in range(5):
        hook["time_str"] = f"{10 + index}:00"
        actions = ctx.bus.collect("action.candidates", **hook)
        assert actions
        before = deepcopy(hook["agent"])
        ctx.bus.filter("action.outcome", "", **hook, action=actions[0])
        after = deepcopy(hook["agent"])
        assert before != after
        ctx.bus.filter("action.outcome", "", **hook, action=actions[0])
        assert hook["agent"] == after
        if index == 1:
            ctx.recorder.close()
            hook["agent"] = json.loads(json.dumps(after))
            ctx = setup(True)
    assert all("张贴" in a for a in ctx.bus.collect("action.candidates", **hook))
    assert len(hook["agent"]["ext"]["creativity"]["trials"]) == 2
    ctx.recorder.close()


def test_comparison_pairs_and_reports_draws():
    from gaworld.creativity.experiment import summarize
    from gaworld.creativity.workshop import ARMS

    rows = [
        {
            "agent_id": i,
            "arm": arm,
            "effective": True,
            "signature": "A",
            "search_seconds": 12,
            "handling_seconds": 3,
            "total_seconds": 15,
            "search_count": 2,
            "transactions": 3,
        }
        for i in (1, 2)
        for arm in ARMS
    ]
    report = summarize(rows)
    assert report["arms"]["baseline"]["seconds_per_search"] == 6
    assert report["arms"]["baseline"]["distinct_effective"] == 1
    assert report["paired"]["baseline"]["ties"] == 2
    with pytest.raises(ValueError):
        summarize(rows[:-1])


def test_private_skill_and_contact_require_trial(tmp_path):
    from gaworld.creativity import cabinet
    from gaworld.creativity.plugin import CabinetCreativityPlugin
    from gaworld.kernel import build_kernel
    from gaworld.skills.registry import SkillRegistry

    cfg = {
        "creativity": {"enabled": True},
        "memory_dir": str(tmp_path / "memory"),
        "records": {"output_dir": str(tmp_path / "records")},
    }
    ctx = build_kernel(cfg)
    CabinetCreativityPlugin().setup(ctx)
    plan = dict(cabinet.ORIGINAL, layout="slots", borrow="name", handoff="name", give_back="clear")
    trial = {"verdict": "keep", "policy": plan, "version": 1}
    author = {
        "id": 1,
        "locations": {"current": "社区活动室"},
        "ext": {"creativity": {"phase": 4, "trials": [trial]}},
    }
    reader = {"id": 2, "locations": {"current": "社区活动室"}}
    ctx.set_agents([author, reader])

    def actions(agent):
        return ctx.bus.collect("action.candidates", agent=agent, activity="社区工具柜值班")

    def act(agent, action, t):
        ctx.bus.filter(
            "action.outcome",
            "",
            agent=agent,
            activity="社区工具柜值班",
            day=1,
            time_str=t,
            action=action,
            step_minutes=15,
            location="社区活动室",
        )

    act(author, actions(author)[0], "09:00")
    assert SkillRegistry(memory_dir=cfg["memory_dir"]).list_private(1)
    act(author, actions(author)[0], "10:00")
    reader["locations"]["current"] = "别处"
    assert len(actions(reader)) == 1
    reader["locations"]["current"] = "社区活动室"
    assert len(actions(reader)) == 2
    act(reader, actions(reader)[1], "11:00")
    assert reader["ext"]["creativity"]["trials"][0]["learned_from"] == 1
    assert not SkillRegistry(memory_dir=cfg["memory_dir"]).list_private(2)
    ctx.recorder.close()


def test_actual_tick_offers_try_beside_routine_and_skips_travel(tmp_path, monkeypatch):
    from gaworld.kernel import build_kernel
    from gaworld.memory import store
    from gaworld.plugins import builtin_plugins
    from gaworld.sim import _action, _stages

    monkeypatch.setattr(store, "VECTOR_DB_PATH", "")
    monkeypatch.setitem(_action.CONFIG, "stateful", False)
    cfg = {"creativity": {"enabled": True}, "records": {"output_dir": str(tmp_path)}}
    ctx = build_kernel(cfg)
    plugin = next(p for p in builtin_plugins() if p.id == "creativity")
    plugin.setup(ctx)
    act = "社区活动"
    agent = {"id": 1, "state": {"emotion": 0.5, "stress": 0.5, "econ_security": 0.5}}
    hook = {"agent": agent, "scheduled_activity": act}
    assert "工具柜" in "".join(ctx.bus.collect("perception.sections", **hook))
    options = ctx.bus.collect("action.candidates", agent=agent, activity=act)
    ctx.bus.on("action.selected", lambda _act, _ctx: options[0])
    scope = _stages.StepScope(
        actions={1: {act: ["照旧值班"]}}, hook_bus=ctx.bus, day=1, time_str="10:00", step_minutes=5
    )
    step = {"scheduled_activity": act}
    _stages.builtin_stages(scope)["select_action"](agent, step, ctx)
    assert set(step["_action_meta"]["scores"]) == {"照旧值班", options[0]}
    assert agent["ext"]["creativity"]["minutes"] == 5
    assert not ctx.bus.collect("action.candidates", agent=agent, activity="酒店睡觉")
    ctx.recorder.close()


def test_invalid_submission_costs_an_opportunity_and_is_counted():
    from gaworld.creativity.experiment import cell

    row = cell(2, "baseline", [], lambda _prompt: "{}", 42)
    assert len(row["trials"]) == 2
    assert all(t["invalid_submission"] for t in row["trials"])
    assert not row["effective"]


def test_operational_novelty_tracks_old_versions():
    from gaworld.creativity.cabinet import ORIGINAL
    from gaworld.creativity.workshop import novelty

    proposal = dict(ORIGINAL, layout="slots", borrow="name")
    assert novelty(proposal, [], []) == {"new_to_resident": True, "seen_on_neighbor_board": False}
    assert not novelty(proposal, [{"policy": proposal}], [])["new_to_resident"]
    assert novelty(proposal, [], [proposal])["seen_on_neighbor_board"]
    assert not novelty(dict(ORIGINAL, layout="slots"), [], [])["new_to_resident"]


def test_city_demo_can_finish_with_routine_alternatives(tmp_path, monkeypatch):
    from gaworld.creativity import cabinet
    from gaworld.memory import store
    from gaworld.sim import _action
    from gaworld.sim.cabinet_demo import visits

    monkeypatch.setattr(store, "VECTOR_DB_PATH", "")
    monkeypatch.setitem(_action.CONFIG, "stateful", False)
    choice = dict(cabinet.ORIGINAL, layout="slots", borrow="name", handoff="name", give_back="mark")

    def model(prompt):
        if "【经历提取】" in prompt:
            return '{"methods":[{"source":"修工具","method":"分格"}]}'
        if "【构思】" in prompt:
            return answers_for_creativity(choice)[0]
        if "【取舍】" in prompt:
            return answers_for_creativity(choice)[1]
        return json.dumps({"files": {"cabinet.json": json.dumps(choice)}})

    a = {"id": 3, "daily_life": "修工具", "state": {"emotion": 0.5, "stress": 0.5, "econ_security": 0.5}}
    result = visits(tmp_path, a, model, 42)
    assert result["verified"] and result["ticks"] >= 5
    assert all("照常整理工具" in row["options"] for row in result["visits"])
