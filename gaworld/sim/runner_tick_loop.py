"""The tick loop: one iteration of the stepped day.

PHASE 3b of :func:`generative_city_sim.run_simulation` used to live inline as a
204-line ``for time_index, time_str in enumerate(timeline)`` block — the
"megaloop" the refactor plan kept deferring. It is lifted here unchanged so the
orchestrator reads as day setup → ticks → day consolidation instead of one
1,400-line function.

What a tick does, in order:

1. advance the kernel clock and drain remote interventions;
2. refresh the environment and append its events to the tick timeline;
3. emit ``on_time_tick`` (map refresh, traffic, venue capacity ride this);
4. poll the distributed inbox;
5. for each agent in the plugin-filtered order: log the day's routine, run
   scheduled and curiosity-driven information seeking, push external events
   into the vector store, then run the cognition pipeline and emit
   ``on_agent_post_step``;
6. record a visualiser frame;
7. sleep, when ``simulate_realtime`` is on.

**On the constructor's size.** The loop genuinely touches 38 pieces of state,
and that count is the finding, not the design: the P0 architecture work is to
shrink it, not to hide it behind a bag object. The constructor therefore lists
them in three labelled groups — run-stable collaborators, helpers still owned
by the CLI entry point, and the day's own state — so the coupling is legible.
A ``TickLoop`` is built per day (after PHASE 3a has produced ``timeline``,
``schedule_map`` and the day's information-seeking state) and run once, so
nothing can go stale when the population changes at a day boundary.

Deliberately not done here: the *settlement* of a compressed step. The coarse
day/month/year path (:mod:`gaworld.sim.longrun`) still exists, but the two
pipelines now share one definition of a step boundary and one way to settle a
digest — see :mod:`gaworld.sim.period`, which this loop's caller uses for its
``on_day_start`` / ``on_day_end`` emissions.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from gaworld.behavior.activities import is_sleep_activity
from gaworld.core.clock import time_str_to_minutes
from gaworld.kernel import remote as kernel_remote
from gaworld.memory.store import append_agent_log, vector_db_add_entry
from gaworld.population.lifecycle import needs_caregiver
from gaworld.sim._curiosity import (
    assemble_curiosity_context,
    propose_contextual_keywords,
)
from gaworld.sim._news import info_seek_and_store
from gaworld.sim._plots import append_jsonl
from gaworld.sim._schedule import get_activity_for_time
from gaworld.sim._utils import _format_external_env_event
from gaworld.sim.resident_roster import care_tick


class TickLoop:
    """Runs one day's intra-day tick timeline.

    Built once per day, right after PHASE 3a has produced ``timeline``,
    ``schedule_map`` and the day's information-seeking state.
    """

    def __init__(
        self,
        *,
        # --- run-stable collaborators -------------------------------------
        sim_ctx: Any,
        config: Any,
        agents: list,
        agents_by_id: dict,
        city_map: Any,
        city_map_text: Any,
        actions: dict,
        distributed_client: Any,
        env_system: Any,
        env_timeline_path: Any,
        extension_state: dict,
        llm_budget_by_agent: dict,
        news_cache: Any,
        news_sources: Any,
        policy_events: list,
        info_seek_config: dict,
        simulate_realtime: bool,
        stage_scope: Any,
        state_history: Any,
        step_pipeline: Any,
        visualizer: Any,
        # --- helpers still owned by the CLI entry point --------------------
        # Injected rather than imported: they live in generative_city_sim.py,
        # and importing them from here would make gaworld.* depend on the CLI.
        city_news_block: Callable[..., str],
        timeline_step_minutes: Callable[..., int],
        maybe_curiosity_seek: Callable[..., Any],
        # --- today's state (rebuilt every day by PHASE 3a) -----------------
        day: int,
        day_context: dict,
        day_desc: str,
        background_text: str,
        city_context: Any,
        schedule_map: dict,
        timeline: list,
        sleep_step: float,
        daily_logs: dict,
        info_schedule: dict,
        curiosity_budget: dict,
        daily_info_seen: dict,
        daily_query_seen: dict,
        preferred_sites_map: dict,
        daily_routine_texts: dict,
        daily_wake_times: dict,
        daily_routine_logged: dict,
    ) -> None:
        self.sim_ctx = sim_ctx
        self.config = config
        self.agents = agents
        self.agents_by_id = agents_by_id
        self.city_map = city_map
        self.city_map_text = city_map_text
        self.actions = actions
        self.distributed_client = distributed_client
        self.env_system = env_system
        self.env_timeline_path = env_timeline_path
        self.extension_state = extension_state
        self.llm_budget_by_agent = llm_budget_by_agent
        self.news_cache = news_cache
        self.news_sources = news_sources
        self.policy_events = policy_events
        self.info_seek_config = info_seek_config
        self.simulate_realtime = simulate_realtime
        self.stage_scope = stage_scope
        self.state_history = state_history
        self.step_pipeline = step_pipeline
        self.visualizer = visualizer
        self.city_news_block = city_news_block
        self.timeline_step_minutes = timeline_step_minutes
        self.maybe_curiosity_seek = maybe_curiosity_seek

        self.day = day
        self.day_context = day_context
        self.day_desc = day_desc
        self.background_text = background_text
        self.city_context = city_context
        self.schedule_map = schedule_map
        self.timeline = timeline
        self.sleep_step = sleep_step
        self.daily_logs = daily_logs
        self.info_schedule = info_schedule
        self.curiosity_budget = curiosity_budget
        self.daily_info_seen = daily_info_seen
        self.daily_query_seen = daily_query_seen
        self.preferred_sites_map = preferred_sites_map
        self.daily_routine_texts = daily_routine_texts
        self.daily_wake_times = daily_wake_times
        self.daily_routine_logged = daily_routine_logged

    def run_day(self) -> None:
        """Execute every tick of the day, in timeline order."""
        sim_ctx = self.sim_ctx
        hook_bus = sim_ctx.bus
        day = self.day
        agents = self.agents
        daily_logs = self.daily_logs

        for time_index, time_str in enumerate(self.timeline):
            sim_ctx.clock.advance(time_str, time_index)
            kernel_remote.drain(sim_ctx)
            step_minutes = self.timeline_step_minutes(self.timeline, time_index)
            policy = next(
                (p for p in self.policy_events if p["day"] == day and p["time"] == time_str),
                None,
            )
            self.env_system.tick(day, time_str, agents)
            env_events = self.env_system.get_events()
            env_context = self.env_system.get_context_text()
            # K3g: the per-tick map state refresh (sim time + occupancy)
            # rides on_time_tick (gaworld/world/plugin.py).
            frame_steps = []
            if env_events:
                append_jsonl(
                    self.env_timeline_path,
                    {
                        "scope": "tick",
                        "day": int(day),
                        "date": self.day_context.get("sim_date", ""),
                        "time": str(time_str),
                        "events": env_events,
                    },
                )
            if self.background_text:
                # Local headlines rotate per sim-day (the cache itself refreshes
                # on real time), so a long run keeps meeting new stories.
                _news_block = self.city_news_block(self.city_context, day)
                _bg = f"{self.background_text} {_news_block}".strip() if _news_block else self.background_text
                env_context = f"背景：{_bg} 当前环境事件：{env_context}"
            hook_bus.emit(
                "on_time_tick",
                day=day,
                time_str=time_str,
                config=self.config,
                agents=agents,
                agents_by_id=self.agents_by_id,
                city_map=self.city_map,
                city_map_text=self.city_map_text,
                schedule_map=self.schedule_map,
                actions=self.actions,
                daily_logs=daily_logs,
                env_events=env_events,
                env_context=env_context,
                policy=policy,
                day_context=self.day_context,
                env_timeline_path=self.env_timeline_path,
                extension_state=self.extension_state,
            )

            distributed_inbox = {}
            if self.distributed_client.enabled:
                distributed_inbox = self.distributed_client.poll_messages(
                    local_agent_ids=[a["id"] for a in agents],
                    day=day,
                    time_str=time_str,
                )

            # Kernel extension point: who acts first in this tick. Unchanged
            # unless a plugin reorders it (venue capacity shuffles it per tick
            # so the last free seat is a fair, seeded draw).
            tick_agents = hook_bus.filter("tick.agent_order", agents, day=day, time_str=time_str)
            # Snapshot sleep for everyone before the first social encounter.
            # Otherwise a person could be woken by a neighbour acting first.
            activities = {
                a["id"]: get_activity_for_time(self.schedule_map.get(a["id"]), time_str) for a in agents
            }
            for resident in agents:
                resident["_sleeping"] = is_sleep_activity(activities[resident["id"]])
            for agent in tick_agents:
                agent_id = agent["id"]
                if needs_caregiver(agent):
                    frame = care_tick(
                        sim_ctx,
                        agent,
                        self.schedule_map[agent_id],
                        time_str,
                        day,
                        daily_logs,
                        self.state_history[agent_id],
                    )
                    if self.visualizer is not None:
                        frame_steps.append(frame)
                    continue
                # Kernel extension point: which of this tick's city events reach
                # this agent (someone out of town does not feel the city's
                # weather). Default: all of them.
                agent_tick_events = hook_bus.filter(
                    "env.events.reach",
                    list(env_events or []),
                    agent=agent,
                    day=day,
                    time_str=time_str,
                )
                if (
                    not self.daily_routine_logged.get(agent_id)
                    and self.daily_wake_times.get(agent_id) == time_str
                ):
                    header = (
                        f"\n[TodayRoutine Day {day} {self.day_desc}] "
                        f"{agent.get('name', agent_id)} @ {time_str}\n"
                    )
                    routine_text = self.daily_routine_texts.get(agent_id, "")
                    print(header + routine_text)
                    daily_logs[agent_id] += header + routine_text + "\n"
                    append_agent_log(agent, header + routine_text + "\n")
                    self.daily_routine_logged[agent_id] = True
                if not agent["_sleeping"] and time_str in self.info_schedule.get(agent_id, set()):
                    scheduled_keywords = None
                    if self.info_seek_config.get("contextual_keywords", True):
                        _ctx = assemble_curiosity_context(
                            agent,
                            scheduled_activity=activities[agent_id],
                            recent_events=[_format_external_env_event(ev) for ev in agent_tick_events],
                            day=day,
                            time_str=time_str,
                        )
                        scheduled_keywords = (
                            propose_contextual_keywords(agent, _ctx, config=self.info_seek_config) or None
                        )
                    _, info_log, result_url, query = info_seek_and_store(
                        agent,
                        day=day,
                        time_str=time_str,
                        news_cache=self.news_cache,
                        news_sources=self.news_sources,
                        preferred_sites=self.preferred_sites_map.get(agent_id, []),
                        seen_urls=self.daily_info_seen[agent_id],
                        used_queries=self.daily_query_seen[agent_id],
                        keywords=scheduled_keywords,
                        config=self.info_seek_config,
                    )
                    if query:
                        self.daily_query_seen[agent_id].add(query)
                    if result_url:
                        self.daily_info_seen[agent_id].add(result_url)
                    if info_log:
                        print(info_log)
                        daily_logs[agent_id] += info_log
                        append_agent_log(agent, info_log)
                if not agent["_sleeping"]:
                    self.maybe_curiosity_seek(
                        agent,
                        day=day,
                        time_str=time_str,
                        scheduled_activity=activities[agent_id],
                        recent_events=[_format_external_env_event(ev) for ev in agent_tick_events],
                        news_cache=self.news_cache,
                        news_sources=self.news_sources,
                        preferred_sites=self.preferred_sites_map.get(agent_id, []),
                        seen_urls=self.daily_info_seen[agent_id],
                        used_queries=self.daily_query_seen[agent_id],
                        curiosity_budget=self.curiosity_budget,
                        config=self.info_seek_config,
                        daily_logs=daily_logs,
                    )
                if agent_tick_events:
                    for ev in agent_tick_events:
                        vector_db_add_entry(
                            agent_id,
                            "external_env",
                            f"[ExternalEnvironment Day {day} {time_str}] {_format_external_env_event(ev)}",
                            sim_day=day,
                            sim_time=time_str,
                        )
                # K2: the former ~770-line inline step body now runs as the
                # configurable cognition pipeline (see gaworld/sim/pipeline.py).
                step_ctx = {"_tick_env_events": agent_tick_events}
                # The generic clock estimates the last tick from the previous
                # gap. For a sparse day, an explicit bedtime instead lasts to
                # the next day's first tick (which may itself still be asleep).
                if time_index == len(self.timeline) - 1 and agent["_sleeping"]:
                    now = time_str_to_minutes(time_str)
                    first = time_str_to_minutes(self.timeline[0])
                    if now is not None and first is not None and first < now and now >= 18 * 60:
                        step_ctx["_overnight_minutes"] = 1440 - now + first
                self.stage_scope.set(
                    agents=agents,
                    agents_by_id=self.agents_by_id,
                    city_map=self.city_map,
                    city_map_text=self.city_map_text,
                    actions=self.actions,
                    hook_bus=hook_bus,
                    extension_state=self.extension_state,
                    distributed_client=self.distributed_client,
                    llm_budget_by_agent=self.llm_budget_by_agent,
                    state_history=self.state_history,
                    visualizer=self.visualizer,
                    news_cache=self.news_cache,
                    day=day,
                    schedule_map=self.schedule_map,
                    daily_logs=daily_logs,
                    time_str=time_str,
                    step_minutes=step_minutes,
                    policy=policy,
                    env_events=env_events,
                    env_context=env_context,
                    distributed_inbox=distributed_inbox,
                    frame_steps=frame_steps,
                )
                self.step_pipeline.run_step(agent, step_ctx, sim_ctx)
                hook_bus.emit(
                    "on_agent_post_step",
                    day=day,
                    time_str=time_str,
                    config=self.config,
                    agent=agent,
                    agents=agents,
                    agents_by_id=self.agents_by_id,
                    city_map=self.city_map,
                    city_map_text=self.city_map_text,
                    schedule_map=self.schedule_map,
                    actions=self.actions,
                    daily_logs=daily_logs,
                    env_events=step_ctx.get("_env_events", []),
                    env_context=step_ctx.get("_env_context", env_context),
                    policy=policy,
                    step=step_ctx,
                    extension_state=self.extension_state,
                )

            for resident in agents:
                resident.pop("_sleeping", None)
            if self.visualizer is not None:
                self.visualizer.record_frame(
                    day=day,
                    time_str=time_str,
                    day_context=self.day_context,
                    env_context=env_context,
                    env_events=list(env_events or [])
                    + hook_bus.collect("env.events.tick", day=day, time_str=time_str),
                    agent_steps=frame_steps,
                    policy=policy or {},
                )

            if self.simulate_realtime and self.sleep_step > 0:
                time.sleep(self.sleep_step)
