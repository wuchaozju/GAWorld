"""HealthPlugin —— 把健康接进仿真（生理 / 心理双维度 + 慢性病）。

这个插件做五件事：

1. **``agents.built``** —— 给每位居民定下健康起点（年龄基线 + 慢性病）。
2. **``state.effects`` / ``life.step``** —— 人生事件落到健康上：生病扣身体，
   丧亲扣精神，慢性病确诊写进病史。事件自带 ``state_effects`` 的以它为准。
3. **``on_day_start``** —— 健康随时间走：向会漂移的目标松弛、老病拖累、
   偶发急症起止；同时安排今天该做什么医疗动作：**看病、买药、体检、请假**，
   并把医疗支出记到居民的钱上（经济系统守恒闭环照旧）。
4. **``perception.compose``** —— 一句中文健康描述进居民自己的感知。
5. **``on_day_end``** —— 留痕：写进当天的日志、居民日志与 ``output/health/``。

分工说明：事件的**一次性**后果（改期、误工、挂号费）仍走既有的事件影响级联
（``gaworld/events/cascade.py``）；本模块负责**状态**（会随时间与事件变化的
健康本身）和**日常照护**（没人-events 也会生的小病、慢病管理、体检）。
两者用"这一天是否已由事件处理过"来避免重复收费。

配置：``CONFIG["health"]``。
设计：``docs/proposals/2026-11-22-agent-health-model.md``。
"""

from __future__ import annotations

import csv
import os
import random
from typing import Any

from gaworld.health import model as impl
from gaworld.kernel import Plugin
from gaworld.logging_setup import get_logger

_LOG = get_logger("gaworld.health.plugin")

#: 这些活动里出现的工作项，会被"就医"或"请假休息"替掉。
_WORK_ACTIVITY_KEYS = ("工作", "上班", "值班", "开会", "通勤", "加班", "项目")
#: 吃饭睡觉这类不动的活动不受影响。
_PROTECTED_ACTIVITY_KEYS = ("吃饭", "早饭", "午饭", "晚饭", "休息", "午睡", "睡")

_CSV_FIELDS = [
    "day",
    "agent_id",
    "agent_name",
    "phys_health",
    "mental_health",
    "chronic_burden",
    "chronic",
    "sick",
    "sick_label",
]


def _time_to_minutes(value: Any) -> int | None:
    text = str(value or "")
    if len(text) < 5 or text[2] != ":":
        return None
    try:
        return int(text[:2]) * 60 + int(text[3:5])
    except (TypeError, ValueError):
        return None


def _is_work(activity: str) -> bool:
    return any(key in activity for key in _WORK_ACTIVITY_KEYS)


def _is_protected(activity: str) -> bool:
    return any(key in activity for key in _PROTECTED_ACTIVITY_KEYS)


class HealthPlugin(Plugin):
    id = "health"

    def setup(self, ctx):
        self._cfg = impl.health_config(getattr(ctx, "config", None))
        self._enabled = bool(self._cfg.get("enabled", True))
        self._output_dir = str(self._cfg.get("output_dir", "") or "").strip() or str(self.output_dir(ctx))
        if not self._enabled:
            _LOG.info("health plugin disabled by config")
            return

        self._lifecycle = bool((ctx.config.get("resident_lifecycle") or {}).get("enabled"))
        if self._lifecycle:
            ctx.bus.on("resident.birth", self._birth, priority=20, critical=True)
        ctx.bus.on("agents.built", self._seed_health)
        # 事件 → 健康：tick 路径走 state.effects，快进路径走 life.step。
        ctx.bus.on("state.effects", self._state_effects)
        ctx.bus.on("life.step", self._fastforward, priority=-1)
        ctx.bus.on("on_day_start", self._day_start)
        ctx.bus.on("perception.compose", self._perception, priority=35)
        # priority=-10: 记账必须落在经济的日结**之后**。日结会把当天的
        # ``daily_expense`` 与分类账清零重记，早上记的医疗支出会被冲掉
        # （家庭插件的育儿开销也是这么绕开的，见 gaworld/family/plugin.py）。
        ctx.bus.on("on_day_end", self._day_end, priority=-10)

    # -- 1. 基线 -------------------------------------------------------------

    def _birth(self, hook):
        agent, day = hook["agent"], int(hook["day"])
        self._seed_health({"config": hook["sim"].config, "agents": [agent]})
        store = impl.health_ext(agent)
        store.update(last_checkup_day=day, last_medication_day=day)

    def _capture_health(self, agent, day, events, actions):
        if self._lifecycle:
            from gaworld.population.lifecycle_report import capture_health

            capture_health(agent, day, events, actions)

    def _seed_health(self, hook_ctx):
        """给每位居民定下健康起点。

        采样用的随机数按"全局种子 + 居民编号"派生，所以同一次运行里居民之间
        的先后顺序不会影响谁拿到什么慢性病。
        """
        config = hook_ctx.get("config") or {}
        seed = config.get("random_seed", 42)
        agents = hook_ctx.get("agents") or []
        for agent in agents:
            try:
                agent_id = int(agent.get("id", 0) or 0)
            except (TypeError, ValueError):
                agent_id = 0
            rng = random.Random(f"health:{seed}:{agent_id}")
            impl.initial_health(agent, rng, self._cfg)

    # -- 2. 事件 → 健康 -----------------------------------------------------

    def _state_effects(self, hook_ctx):
        """tick 路径：这一 tick 落到居民身上的事件对健康的影响。"""
        agent = hook_ctx.get("agent")
        step = hook_ctx.get("step") or {}
        day = hook_ctx.get("day")
        if not isinstance(agent, dict):
            return
        for event in step.get("life_events") or []:
            self._apply_event(agent, event, day)

    def _fastforward(self, hook_ctx):
        """快进路径：这一步消费掉的事件同样要落到健康上。

        快进不跑日内循环，也就不会触发 ``state.effects``，所以这里补上；
        ``life_events`` 插件已经在优先级 0 发布了它消费掉的事件。

        只补事件，**不**推进时间：时间的推进统一在 ``on_day_start`` 里按分块
        跨度做，两处都做会把健康改两遍。
        """
        sim = hook_ctx.get("sim")
        day = hook_ctx.get("day")
        if sim is None:
            return
        step_events = sim.plugin_state("life_events").get("step_events") or {}
        for agent in hook_ctx.get("agents") or []:
            events = step_events.get(int(agent.get("id", 0) or 0)) or []
            for event in events:
                self._apply_event(agent, event, day)

    def _apply_event(self, agent: dict, event: Any, day: Any) -> None:
        """把一件事件落到健康上，并处理"慢性病确诊"与"事件引发的急症"。"""
        if not isinstance(event, dict):
            return
        deltas = impl.event_health_deltas(event, self._cfg)
        applied = impl.apply_deltas(agent, deltas)
        template_key = str(event.get("template_key", "") or "")

        if template_key == "chronic_condition":
            # 确诊：写进病史，并按年龄给一个说得过去的病。
            store = impl.health_ext(agent)
            chronic = store.get("chronic") or []
            if not chronic:
                candidate = self._pick_chronic(agent)
                if candidate:
                    impl.add_chronic(agent, candidate, day)
                    self._capture_health(
                        agent,
                        day,
                        [
                            {
                                "kind": "chronic_onset",
                                "label": impl.CHRONIC_CATALOG[candidate]["label"],
                            }
                        ],
                        [],
                    )
                    self._note(
                        agent,
                        day,
                        f"确诊了{impl.CHRONIC_CATALOG[candidate]['label']}，以后要长期管理。",
                    )

        if template_key == "illness":
            # 事件引发的病：治疗与挂号费走事件级联，这里只负责病程。
            store = impl.health_ext(agent)
            if not store.get("sick"):
                try:
                    severity = float(event.get("severity", 0.6) or 0.6)
                except (TypeError, ValueError):
                    severity = 0.6
                store["sick"] = {
                    "label": "生病",
                    "severity": round(max(0.2, min(0.9, severity)), 3),
                    "started_day": day,
                    "source": "event",
                }
                # 这一天已经有事件的级联处理过挂号与改期，不再重复收费。
                self._capture_health(agent, day, [{"kind": "illness_start", **store["sick"]}], [])
                store["skip_care_day"] = day
                impl.sync_detail(agent)

        if applied:
            self._note(
                agent,
                day,
                f"健康变化：身体 {impl.status(agent)['phys']:.2f}、精神 {impl.status(agent)['mental']:.2f}。",
            )

    def _pick_chronic(self, agent: dict) -> str:
        """按年龄挑一个说得过去的慢性病（确诊事件用）。"""
        age = impl.age_of(agent)
        options = [key for key, spec in impl.CHRONIC_CATALOG.items() if age >= int(spec.get("min_age", 0))]
        if not options:
            return ""
        rng = random.Random(f"chronic:{agent.get('id')}:{age}")
        return rng.choice(options)

    # -- 3. 时间 + 医疗行为 --------------------------------------------------

    def _day_start(self, hook_ctx):
        """新的一天：健康往前走一步，今天的医疗动作定下来。

        这里只做**决定**（看病 / 买药 / 体检 / 请假）与日程改写；钱留到日结
        之后再记（见 ``_day_end``），否则会被日结的清零重记冲掉。
        """
        sim = hook_ctx.get("sim")
        day = hook_ctx.get("day")
        span = max(1, int(hook_ctx.get("period_days") or 1))
        coarse = bool(hook_ctx.get("coarse", False))
        schedule_map = hook_ctx.get("schedule_map") or {}
        agents = hook_ctx.get("agents") or []
        seed = sim.config.get("random_seed", 42) if sim is not None else 42

        for agent in agents:
            rng = random.Random(f"health:{seed}:{agent.get('id')}:{day}")
            changes = impl.daily_update(agent, day, self._cfg, rng, span_days=span)
            store = impl.health_ext(agent)
            before_care = store.get("sick")
            actions = impl.care_plan(agent, day, self._cfg, rng, span_days=span)
            if before_care and not store.get("sick"):
                changes["events"].append({"kind": "illness_end", "label": before_care["label"]})
            if self._lifecycle and agent.get("born_in_run") and agent.get("family_dependant"):
                from gaworld.family.residents import caregiver

                adult = caregiver(agent, sim.agents_by_id)
                if adult is not None:
                    for action in actions:
                        action["caregiver_id"] = adult["id"]
                    if before_care or any(a["kind"] == "clinic" for a in actions):
                        name = agent.get("name", "孩子")
                        duty = (
                            f"陪{name}就医"
                            if any(a["kind"] == "clinic" for a in actions)
                            else f"在家照料{name}"
                        )
                        adult["family_today"] = "；".join(filter(None, (adult.get("family_today"), duty)))
                        if not coarse and adult["id"] in schedule_map:
                            schedule = dict(schedule_map[adult["id"]])
                            schedule["09:00"] = duty
                            schedule_map[adult["id"]] = sorted(schedule.items())
            self._capture_health(agent, day, changes["events"], actions)
            store["pending_care"] = actions
            if not actions:
                continue
            self._plan_actions(agent, actions, day, schedule_map, coarse)

    def _plan_actions(
        self,
        agent: dict,
        actions: list[dict[str, Any]],
        day: Any,
        schedule_map: Any,
        coarse: bool,
    ) -> None:
        """今天的医疗动作：改日程、留痕迹（记账留到日结之后）。"""
        agent_id = agent.get("id")
        kinds = {str(a.get("kind", "")) for a in actions}
        # 改期时优先"就医"：生病的人去的是医院，不是"在家躺着"（躺着是请假）。
        if "clinic" in kinds:
            replacement = "就医"
        elif "sick_leave" in kinds:
            replacement = "请假休息"
        else:
            replacement = ""
        for action in actions:
            cost = float(action.get("cost", 0.0) or 0.0)
            label = str(action.get("label", ""))
            self._note(agent, day, f"去做了「{label}」" + (f"，花了 {cost:.0f} 元。" if cost > 0 else "。"))

        if replacement and not coarse and isinstance(schedule_map, dict):
            current = schedule_map.get(agent_id)
            if current:
                schedule_map[agent_id] = self._rewrite_schedule(current, replacement)

    def _charge(self, sim: Any, agent: dict, amount: float, kind: str) -> None:
        """医疗支出走经济的守恒闭环：钱离开账户，进入企业池。"""
        try:
            from gaworld.economy.finance import charge_external_expense
        except Exception as exc:  # 经济模块缺席不该拖垮仿真
            _LOG.warning("medical expense could not be booked: %s", exc)
            return
        context = None
        if sim is not None:
            context = {
                "config": getattr(sim, "config", {}),
                "day": None,
                "agents": [agent],
            }
        try:
            charge_external_expense(agent, "healthcare", amount, context)
        except Exception as exc:  # 记账失败不该拖垮仿真
            _LOG.warning("medical expense booking failed: %s", exc)

    def _rewrite_schedule(self, schedule: Any, replacement: str) -> list[tuple[str, str]]:
        """把今天的上班项换成"就医"或"请假休息"。

        吃饭、睡觉这类活动不动 —— 人生病了也得吃饭。
        """
        items: list[tuple[str, str]] = []
        for slot in schedule or []:
            if isinstance(slot, (list, tuple)) and len(slot) >= 2:
                items.append((str(slot[0]), str(slot[1])))
            elif isinstance(slot, dict):
                items.append((str(slot.get("time", "")), str(slot.get("activity", ""))))
        out: list[tuple[str, str]] = []
        for slot_time, activity in items:
            if _is_protected(activity) or not _is_work(activity):
                out.append((slot_time, activity))
            else:
                out.append((slot_time, replacement))
        out.sort(key=lambda kv: _time_to_minutes(kv[0]) or 0)
        return out

    # -- 4. 感知 -------------------------------------------------------------

    def _perception(self, hook_ctx):
        """居民自己知道的身体状况。"""
        agent = hook_ctx.get("agent")
        if not isinstance(agent, dict):
            return None
        store = impl.health_ext(agent)
        if not store:
            return None
        info = impl.status(agent)
        if info["phys"] >= 0.8 and info["mental"] >= 0.75 and not info["chronic"] and not info["sick"]:
            return None  # 一切正常，不必在感知里占一行
        return impl.format_context(agent)

    # -- 5. 留痕 -------------------------------------------------------------

    def _day_end(self, hook_ctx):
        """一天的结束：记账、写日志，落一份可分析的 CSV。

        记账放在这里（而不是早上）是因为经济的日结会把当天的
        ``daily_expense`` 与分类账清零重记——早上记的医疗支出会被冲掉。
        这个钩子的优先级是 -10，正是在日结之后。
        """
        sim = hook_ctx.get("sim")
        day = hook_ctx.get("day")
        daily_logs = hook_ctx.get("daily_logs")
        agents = hook_ctx.get("agents") or []
        rows = []
        for agent in agents:
            store = impl.health_ext(agent)
            if not store:
                continue
            for action in store.get("pending_care") or []:
                cost = float(action.get("cost", 0.0) or 0.0)
                if cost > 0:
                    if self._lifecycle:
                        from gaworld.economy.finance import charge_external_expense

                        payer = sim.agents_by_id.get(action.get("caregiver_id"), agent)
                        charge_external_expense(payer, "healthcare", cost, hook_ctx)
                    else:
                        self._charge(sim, agent, cost, str(action.get("kind", "")))
            store["pending_care"] = []
            info = impl.status(agent)
            if daily_logs is not None:
                try:
                    daily_logs[agent["id"]] += f"[Health Day {day}] {impl.format_context(agent)}\n"
                except (KeyError, TypeError):
                    pass
            rows.append(
                {
                    "day": day,
                    "agent_id": agent.get("id"),
                    "agent_name": agent.get("name", ""),
                    "phys_health": round(info["phys"], 4),
                    "mental_health": round(info["mental"], 4),
                    "chronic_burden": round(info["chronic_burden"], 4),
                    "chronic": "|".join(info["chronic"]),
                    "sick": int(info["sick"]),
                    "sick_label": info["sick_label"],
                }
            )
        if rows:
            self._write_csv(rows)

    def _note(self, agent: dict, day: Any, text: str) -> None:
        """一句健康相关的话，写进居民自己的日志。"""
        try:
            from gaworld.memory.store import append_agent_log
        except Exception:  # 记忆模块缺席不该拖垮仿真
            return
        line = f"[Health Day {day}] {agent.get('name', agent.get('id', 'agent'))}: {text}"
        try:
            append_agent_log(agent, line)
        except Exception as exc:  # 日志失败不该拖垮仿真
            _LOG.warning("health log write failed: %s", exc)

    def _write_csv(self, rows: list[dict[str, Any]]) -> None:
        """追加一天的健康记录（研究用）。"""
        path = os.path.join(self._output_dir, "health_daily.csv")
        try:
            os.makedirs(self._output_dir, exist_ok=True)
            new_file = not os.path.exists(path)
            with open(path, "a", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=_CSV_FIELDS)
                if new_file:
                    writer.writeheader()
                writer.writerows(rows)
        except OSError as exc:
            _LOG.warning("health csv append failed: %s", exc)


__all__ = ["HealthPlugin"]
