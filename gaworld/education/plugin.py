"""Connect education to simulation time, resident perception and world-specific records."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from gaworld.core.sim_calendar import calendar_from_config
from gaworld.education import store
from gaworld.education.engine import Education
from gaworld.kernel import Plugin


class EducationPlugin(Plugin):
    id = "education"

    def setup(self, ctx):
        cfg = ctx.config.get("education") or {}
        if not cfg.get("enabled"):
            return
        self.config = cfg
        if (ctx.config.get("resident_lifecycle") or {}).get("enabled"):
            ctx.bus.on("resident.birth", self._birth, critical=True)
            ctx.bus.on("resident.death", self._death, critical=True)
        ctx.bus.on("on_simulation_start", self.capture_restored_accounts, priority=100, critical=True)
        ctx.bus.on("on_simulation_start", self.start, priority=-3, critical=True)
        ctx.bus.on("on_day_end", self.checkpoint_state, priority=-100, critical=True)
        ctx.bus.on("on_day_start", self.open_day, priority=8, critical=True)
        ctx.bus.on("on_day_end", self.close_day, priority=5, critical=True)
        ctx.bus.on("perception.sections", self.section)
        ctx.bus.on("fast_forward.perception.sections", self.section)
        ctx.controller.register_intervention("education.change", self.change)

    def capture_restored_accounts(self, hook):
        # Resident accounts already came from the checkpoint carrier. Keep them
        # across the economy startup hook, which normally reloads the flat files.
        self.restored_accounts = {}
        sim = hook["sim"]
        if sim.config.get("resume_from_checkpoint") and sim.plugin_state(self.id).get("money"):
            self.restored_accounts = {a["id"]: a["economy"] for a in hook["agents"] if a.get("economy")}

    def start(self, hook):
        cfg = hook["sim"].config
        path = Path((cfg.get("records") or {}).get("output_dir", "output/records")) / "education.sqlite"
        epoch = calendar_from_config(cfg)["start_date"] or date(2000, 1, 3)
        if cfg.get("resume_from_checkpoint"):
            saved = hook["sim"].plugin_state(self.id).get("money")
            if saved and self.restored_accounts:
                runtime = hook["extension_state"]["economy_module"]
                runtime.update(saved)
                runtime["education_projected"] = set(saved["education_projected"])
                for agent in hook["agents"]:
                    if agent["id"] in self.restored_accounts:
                        agent["economy"] = self.restored_accounts[agent["id"]]
                self.restored_accounts = {}
            snapshot = hook["sim"].plugin_state(self.id).get("snapshot")
            if snapshot:
                store.restore(path, snapshot)
            else:
                # Checkpoints made before education was active carry no school state.
                store.restore(path, {})
        self.checkpoint = bool(
            (cfg.get("checkpoint") or {}).get("enabled") or cfg.get("resume_from_checkpoint")
        )
        self.engine = Education(
            path,
            self.config,
            seed=cfg.get("random_seed", 42),
            start_date=epoch.isoformat(),
            fresh=not cfg.get("stateful", False) and not cfg.get("resume_from_checkpoint"),
        )
        self.next_day = int(hook.get("day") or 1)
        self.engine.register(hook.get("agents") or [])
        self.sync(hook)
        self.checkpoint_state(hook)

    def _birth(self, hook):
        self.engine.register([hook["agent"]], replace_roster=False)

    def _death(self, hook):
        agent = hook["agent"]
        self.engine.record_death(agent["id"], hook["day"])
        agent["school_today"] = ""
        self.sync(hook)

    def open_day(self, hook):
        day = int(hook["day"])
        self.engine.advance(day, day, prepare=True)
        self.sync(hook)
        from gaworld.education.routines import put_on_calendar

        conflicts = put_on_calendar(hook, self.by_id, self.engine.epoch, day)
        self.engine.record_conflicts(day, conflicts)

    def close_day(self, hook):
        from gaworld.education.finance import settle

        day = int(hook["day"])
        self.engine.advance(day - int(hook.get("period_days", 1)) + 1, day, coarse=bool(hook.get("coarse")))
        self.next_day = day + 1
        agents = hook.get("agents") or hook["sim"].agents
        work = hook["sim"].plugin_state("real_work").get("runtime")
        self.engine.observe_outcomes(agents, day, work=work)
        settle(self.engine.path, self.config, hook, agents)
        self.sync(hook)

    def sync(self, hook):
        agents = hook.get("agents") or hook["sim"].agents
        with store.connection(self.engine.path, readonly=True) as db:
            rows = store.students(db)
        for agent in agents:
            r = rows.get(int(agent["id"]))
            if r:
                agent.update(education=r["education"], student_status=r["student_status"])
                agent["school_today"] = ""
                if (
                    agent.get("born_in_run")
                    and agent["age"] >= 18
                    and agent.get("employment") == "student"
                    and r["status"] in ("graduated", "withdrawn")
                ):
                    agent.update(
                        job="待业", employment="unemployed", work_style="待业", daily_life="寻找工作。"
                    )
                if r["status"] == "active":
                    p = r["plan"]
                    names = {c["id"]: c.get("name", c["id"]) for c in p.get("courses", [])}
                    activities = [names[key] for key in r["schedule"]]
                    if r.get("partner"):
                        activities.append(r["partner"])
                    agent["school_today"] = f"{p['school']} · {p.get('name', r['stage'])}。" + "、".join(
                        activities
                    )
                    if r["missing"]:
                        agent["school_today"] += "；培养要求：" + "、".join(r["missing"])
        self.by_id = rows

    def checkpoint_state(self, hook):
        if self.checkpoint:
            from copy import deepcopy

            state = hook["sim"].plugin_state(self.id)
            state["snapshot"] = store.snapshot(self.engine.path)
            runtime = (hook.get("extension_state") or {}).get("economy_module", {})
            if runtime.get("enabled"):
                state["money"] = {
                    k: deepcopy(runtime[k])
                    for k in (
                        "sectors",
                        "initial_system_total",
                        "macro",
                        "sim_day_counter",
                        "sim_month_counter",
                        "gov_flow",
                    )
                    if k in runtime
                }
                state["money"]["education_projected"] = sorted(runtime.get("education_projected", ()))

    def section(self, hook):
        agent = hook.get("agent") or {}
        lines = [agent.get("school_today", "")]
        record = (agent.get("ext") or {}).get("family", {})
        for child in record.get("members", []):
            student = self.by_id.get(child.get("agent_id"))
            if (
                child.get("role") == "child"
                and student
                and not child.get("deceased")
                and student["status"] == "active"
                and student["stage"] in ("学前", "小学")
            ):
                lines.append(f"接送{child.get('name', '孩子')}到{student['plan']['school']}")
        return "；".join(filter(None, lines)) or None

    def change(self, ctx, resident_id, action, target=""):
        day = max(1, int(ctx.clock.day))
        # The kernel drains before opening a period but its clock already names
        # the final day of a month or year. Apply changes at the opening boundary.
        if ctx.clock.tick_index < 0:
            day = min(day, self.next_day)
        row = self.engine.change(resident_id, action, target=target, day=day)
        self.sync({"sim": ctx})
        return {"id": row["id"], "status": row["status"], "day": day}
