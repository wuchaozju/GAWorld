# GAWorld Plugin Author Guide

> **Type**: Development | **Status**: ✅ Available | **Updated**: 2026-11-16 | [Document Index](../README.en.md)
> English | [中文](PLUGIN_AUTHORING.en.md)

> For kernels after K1/K2-lite (`gaworld/kernel/`).
> For architectural background, see `docs/proposals/2026-07-11-microkernel-plugin-architecture.md`.

A plugin can **without modifying any GAWorld source code**: subscribe to the simulation lifecycle, inject content into agent perception, rewrite selected actions, register action validators and runtime interventions, and have its own per-agent state and output directory.

## Minimal Plugin

```python
# my_pkg/rumor.py
from gaworld.kernel import Plugin


class RumorPlugin(Plugin):
    id = "rumor"                 # Unique identifier = namespace for configuration/storage/agent state
    requires = ()                # IDs of other plugins depended on (determines setup order)

    def setup(self, ctx):
        # ctx is SimContext: config / clock / agents / bus / controller /
        # recorder / registry / llm / rng
        ctx.bus.on("on_day_start", self.on_day_start)
        ctx.bus.on("perception.compose", self.inject_rumor)

    def teardown(self, ctx):
        pass

    def on_day_start(self, hook_ctx):          # observe: the return value is ignored
        pass

    def inject_rumor(self, hook_ctx):          # collect: returns 0..n contributions
        agent = hook_ctx["agent"]
        ctx = hook_ctx["sim"]                  # Every dispatch carries SimContext
        state = ctx.agent_ext(agent, self.id)  # Per-agent namespace for this plugin
        if state.get("heard_rumor"):
            return ["有人跟你提起：城东要修新地铁线（真实性存疑）"]
        return None
```

## Assembly Methods (choose one; they can be combined)

1. **Configuration Declaration** (no installation package required; only the path must be importable):

   ```python
   CONFIG["plugins"] = [
       {"class": "my_pkg.rumor:RumorPlugin", "enabled": True},
   ]
   ```

2. **entry points** (automatically assembled after `pip install`; no allowlist):

   ```toml
   # 你的包的 pyproject.toml
   [project.entry-points."gaworld.plugins"]
   rumor = "my_pkg.rumor:RumorPlugin"
   ```

3. **Code Registration** (testing/scripting scenarios): `ctx.registry.register(RumorPlugin())`.

Assembly failure (import error, not a Plugin subclass, an exception thrown by `setup`, or missing dependencies) will only `logger.warning` and disable the plugin; it will not interrupt the simulation—the kernel treats plugins as a trust boundary.

## Semantics of the Three Hooks

| Semantics | Post-Registration Signature | Return Value | Purpose |
|---|---|---|---|
| observe | `fn(ctx_dict)` | Ignored | Observe the lifecycle (statistics, persistence, external synchronization) |
| collect | `fn(ctx_dict)` | `None` / single item / list, merged by the kernel | Perception injection, candidate solicitation |
| filter | `fn(value, ctx_dict)` | New value; `None` means retain the original value | Rewrite data passing through |

Handlers for the same event execute in descending `priority` order (`ctx.bus.on(event, fn, priority=10)`), with equal priority determined by registration order. Each `ctx_dict` contains `sim` (SimContext).

## Currently Available Events

| Event | Semantics | Context Key |
|---|---|---|
| `agents.built` | observe | `agents` `config` (after agent construction and before the initial snapshot—use this to seed per-agent state) |
| `on_simulation_start` / `on_simulation_end` | observe | `config` `agents` `agents_by_id` `city_map` |
| `on_day_start` / `on_day_end` | observe | `day` and the above |
| `day.routine.skip` | **filter** (value=`False`) | `agent` `day` (query each resident once before schedule generation; if `True` is returned, use the base schedule without calling the LLM to generate that day's schedule. The out-of-town plugin returns `True` for residents who are away—their schedule will be replaced by their itinerary anyway. This may be called in concurrent schedule-generation threads, so handlers must not write shared state) |
| `fast_forward.digest_agents` | **filter** (value=list of residents to receive the current step's briefing) | `day` (queried once per step when fast-forwarding by day: who receives today's fast-forward briefing. All residents by default. In group mode, return the people instantiated that day; the remaining residents have already been advanced by their groups at `on_day_start`, so only record state history. Return a new list; do not modify it in place) |
| `on_time_tick` | observe | `day` `time_str` |
| `env.events.reach` | **filter** (value=list of city environment events for the current tick) | `agent` `day` `time_str` (query each resident once: which of these city events reached them. All events by default. The results are also used for perception, event-impact inference in state updates, `external_env` memory, and curiosity retrieval. The out-of-town plugin removes the two categories `natural` / `social` for residents who are away—local weather and street events; economic / political / technical events remain unchanged; `policy_events` does not pass through here. Return a new list) |
| `tick.agent_order` | **filter** (value=list of residents for the current tick) | `day` `time_str` (who acts first; returned unchanged by default. When the venue-capacity plugin is enabled, shuffle by seed on each tick so that the "last open slot" is a fair lottery rather than a privilege for those with lower IDs. Return a new list; do not modify it in place) |
| `agent.moved` | observe | `agent` `activity` `movement` `city_map` `day` `time_str` (after the movement phase `move_agent` of each step: the resident has arrived or is on the way. The room plugin places people in rooms here; `activity` is the activity used for this trip) |
| `on_agent_pre_step` / `on_agent_post_step` | observe | `agent` `day` `time_str` `step`（post_step’s `step` contains full-step data such as `action`/`outcome`/`reflection`） |
| `perception.compose` | **collect** | `agent` `day` `time_str` `scheduled_activity` `env_context` `social_context` `env_events` `policy` `policy_desc` `news`（contributions are merged into the environment context and appear in Env log lines） |
| `perception.sections` | **collect** | `agent` `day` `time_str` `scheduled_activity` `social_context`（contributions are rendered in a dedicated section inside the perception prompt without polluting the environment context—used by the skills block） |
| `action.selected` | **filter**（value=action string） | `agent` `activity` `day` `time_str` `location` |
| `memory.consolidate` | observe | `agent` `day`（emitted per agent at the end of the day, with plugins managing their own pacing gates—used by skill distillation） |
| `episode.compose` | observe（can rewrite episode） | `agent` `episode` `step_minutes` `day` `time_str`（after episode construction and before storage；the interests plugin fills in the growth key here） |
| `env.events.compose` | **collect** | `agent` `day` `time_str` `step` `daily_logs`（event producers contribute per-agent environment events here, merged with the daily/per-tick environment stream—used by the life_events plugin） |
| `env.events.tick` | **collect** | `day` `time_str`（contributions of tick-level environment events for tick-level consumers such as visualization frame merging） |
| `state.effects` | observe | `agent` `step` `day` `time_str`（within the update_state stage, before social impact—plugins apply their own state increments here） |
| `appraisal.compose` | **filter**（value=`None`） | `agent` `step` `day` `time_str` `schedule_map` `daily_logs`（asked once during the `appraise` stage of the cognition pipeline: How significant is this event to **this person**? Return an assessment result dict；returning `None` means no one is evaluating. Used by the event impact cascade plugin） |
| `event.impact.apply` | observe | `agent` `impact` `scale` `objective_severity` `source_event` `day` `time_str`（emitted when an event impact is to be applied—**the plugin owning that domain handles it itself**: the economy handles money, the family handles care, the schedule is rewritten in place by the orchestration plugin, and the environment is maintained by the orchestration plugin） |

Built-in reference implementation: `gaworld/policy/plugin.py`（InterventionPlugin, the first built-in subsystem in the K3a migration—perception injection + post_step metric persistence + agents.built seeding, covering all three hook usage patterns）.

## Cognition pipeline (K2): replace / insert / ablate stages

An agent’s cognition at each step is a sequence of 13 named stages (`gaworld/sim/pipeline.py`):

```
prepare → appraise → perceive → interrupts → plan → adjust_activity → move →
select_action → reflect → update_state → broadcast → memorize → record
```

The order is declared in the configuration; the default is the full sequence above:

```python
CONFIG["pipeline"]["agent_step"] = [
    "prepare", "appraise", "perceive",
    "my_pkg.stages:deliberate",          # Insert a custom stage (three-thinking agent)
    "interrupts", "plan", "adjust_activity", "move",
    "select_action",                      # "reflect" is omitted = ablate reflection
    "update_state", "broadcast", "memorize", "record",
]
```

The `appraise` stage asks once, “How significant is this event to this person?” (`appraisal.compose` filter), and the result goes into `step["_appraisal"]`, with the current activity recalculated when an event rewrites that day’s schedule.

Custom stage signature `fn(agent, step, ctx)`: `step` is the current-step data bus (dict—hook-visible keys retain their old names, while working keys between stages begin with an underscore, such as `_perception` / `_plan_text` / `_act`), and `ctx` is SimContext. Stage errors **will propagate** (a stage is part of the control flow and is distinct from an observer's trust boundary).

Note: `prepare` (where the pre-step hook is emitted) and `record` (where logging/final step keys are written) are structural stages; the ablation target should be the intermediate cognitive stages. Downstream stages tolerate missing values using defaults (for example, after removing `reflect`, `reflection` is an empty string). Reference tests: `tests/test_pipeline_ablation.py`.

**Step-wise skipping**: The stages listed in `step["_skip_stages"]` are skipped only during this step (they are read once before each stage executes, so a plugin can set them in `on_agent_pre_step`—emitted by `prepare`). The setter is responsible for supplying the working keys that the skipped stage would have produced and that downstream stages will read (such as `_act` and `_effective_activity`). The out-of-town plugin uses this to make residents who are away skip the stepwise LLM calls for perception / planning / action selection / reflection.

The subsequent K stages will add events such as `interrupt.candidates`, `schedule.compose`, and `plan.prompt` (see the event catalog in Section 5.7 of the design document).

## State and data ownership

- **Per-agent state**: `ctx.agent_ext(agent, self.id)` → the dict under `agent["ext"]["<id>"]`, which exists for the lifetime of the agent. Do not insert bare keys at the top level of the agent dict.
- **Simulation-level shared state**: `ctx.plugin_state(self.id)`. Other plugins can access it read-only through the same call, but importing your internal module is prohibited (declare dependencies with `requires`).
- **Output files**: `self.output_dir(ctx)` → `output/<id>/`, with a custom format (Database-per-Plugin).
- **Unified event stream**: `ctx.recorder.record("<id>.<table>", {...})` → `output/records/<id>.<table>.jsonl`, automatically including `_day`/`_time` for cross-plugin timeline alignment and auditing.

## Action validation and runtime intervention (Controller)

```python
from gaworld.kernel import Verdict

def setup(self, ctx):
    ctx.controller.register_validator(self.check_curfew, priority=5)
    ctx.controller.register_intervention("rumor.plant", self.plant)

def check_curfew(self, request, ctx):
    # request: ActionRequest(agent_id, name, params, raw_text)
    if request.name == "move" and ctx.clock.time_str >= "23:00":
        return Verdict.deny("宵禁时段不能外出")
    return None            # None = No objection; hand it over to the next validator

def plant(self, ctx, agent_id=None, text=""):
    ctx.agent_ext(ctx.agents_by_id[agent_id], self.id)["heard_rumor"] = text
```

`deny` writes to `output/records/action.denied.jsonl`, and the reason appears in that agent's **next-tick perception** as "The previous action was blocked: …" (From K4 onward, move actions have passed the validation chain; built-in validators: `location_exists` enabled by default, `venue_open` disabled by default, configured via `CONFIG["controller"]["validators"]`). Every `intervene` invocation is automatically audited into the `controller.intervention` table.

**Out-of-the-box standard interventions** (K5, `gaworld/kernel/interventions.py`):

| Name | Parameters | Semantics |
|---|---|---|
| `set_agent_state` | `agent_id` `key` `value` | Immediately write to the agent state variable |
| `update_config` | `path` (dot path) `value` | Immediately write to the running CONFIG |
| `remove_agent` | `agent_id` | Queue for effect at the next day boundary (including social-neighbor cleanup) |
| `inject_life_event` | `event` dict or keyword arguments | Enqueue a life event (LifeEventsPlugin registration) |

`add_agent` (runtime agent creation) has not yet been implemented—the seed ingestion path design is required; see the proposal follow-up item.

## Runnable reference implementation

`tests/test_kernel_plugin_e2e.py::ProbePlugin` is a complete example continuously validated by CI: it is assembled via `CONFIG["plugins"]`, injects perception into the LLM prompt, and observes every selected action through the action filter. It is the fastest starting point when writing a new plugin.
