"""Work commitments end at death while completed receipts remain in the resident history."""

from dataclasses import replace

from gaworld.kernel import build_kernel
from gaworld.work.plugin import RealWorkPlugin
from gaworld.work.queue import WorkQueue
from gaworld.work.runtime import RealWorkRuntime
from gaworld.work.schemas import WorkResult
from tests.test_real_work_queue import _sample_brief
from tests.test_real_work_router import _seed_path


def world(tmp_path):
    config = {
        "resident_lifecycle": {"enabled": True},
        "real_work": {
            "enabled": True,
            "queue_path": str(tmp_path / "queue"),
            "capabilities_cache": str(tmp_path / "caps"),
            "artifacts_dir": str(tmp_path),
            "market": {
                "enabled": True,
                "store_path": str(tmp_path / "market"),
                "seed_path": _seed_path(str(tmp_path)),
            },
        },
    }
    sim = build_kernel(
        config,
        load_entry_points=False,
        llm=lambda _: '{"deliverables":["poster_svg"], "job_label":"ui_designer"}',
    )
    plugin = RealWorkPlugin()
    plugin.setup(sim)
    run = RealWorkRuntime.create(config, [], llm_fn=sim.llm)
    sim.plugin_state("real_work")["runtime"] = run
    return sim, run


def test_death_releases_work_and_rejects_late_result(tmp_path):
    sim, run = world(tmp_path)
    agent = {"id": 10, "resident_lifecycle": {"death_day": 4}, "state": {}, "memory": []}
    run.market.replenish_from_seed(posted_sim_day=1)
    job = run.market.all_jobs()[0]
    run.market.take(job.job_id, 10, sim_time="09:00", sim_day=1, max_taken_per_agent_per_day=2)
    run.market.link_task(job.job_id, "claimed")
    claimed = replace(_sample_brief("claimed", 10), market_job_id=job.job_id)
    run.queue.submit(claimed)
    run.queue.claim_next()
    for tid in ("pending", "earned"):
        run.queue.submit(_sample_brief(tid, 10))
    run.queue.record_result(WorkResult(task_id="earned", agent_id=10, status="ok", summary="已交付"))
    sim.bus.emit("resident.death", agent=agent, day=4)
    run.queue.record_result(WorkResult(task_id="claimed", agent_id=10, status="ok", summary="迟到的回复"))
    assert run.market.all_jobs()[0].status == "open"
    assert agent["memory"] and len(agent["memory"]) == 1
    for queue in (run.queue, WorkQueue(run.queue.path)):
        assert queue.status_of("pending") == queue.status_of("claimed") == "cancelled"
        assert queue.status_of("earned") == "done"
        assert queue.claim_next() is None
    sim.bus.emit("resident.death", agent=agent, day=4)
    assert len(agent["memory"]) == 1


def test_work_capabilities_begin_with_adult_employment(tmp_path):
    sim, run = world(tmp_path)
    agent = {
        "id": 10,
        "age": 6,
        "job": "小学生",
        "employment": "student",
        "family_dependant": True,
        "born_in_run": True,
        "resident_lifecycle": {"birth_day": 1},
    }
    hook = {"agent": agent, "activity": "上课", "action": "做海报", "day": 1, "time_str": "10:00"}
    sim.bus.filter("action.outcome", "学习", **hook)
    assert 10 not in run.capabilities and run.queue.pending_count() == 0
    agent.update(age=18, family_dependant=False, employment="employed", job="设计师")
    hook["activity"] = "工作"
    sim.bus.filter("action.outcome", "工作", **hook)
    assert run.capabilities[10].deliverables == ["poster_svg"]
    assert run.queue.pending_count() == 1
