# GAWorld 插件作者指南

> **类型**：开发 ｜ **状态**：✅ 可用 ｜ **更新**：2026-11-16 ｜ [文档索引](../README.md)
> 中文 | [English](PLUGIN_AUTHORING.en.md)

> 适用于 K1/K2-lite 之后的内核（`gaworld/kernel/`）。
> 架构背景见 `docs/proposals/2026-07-11-microkernel-plugin-architecture.md`。

一个插件可以在**不改任何 GAWorld 源码**的前提下：订阅模拟生命周期、向 agent
的感知注入内容、改写被选中的动作、注册动作校验器与运行时干预、拥有自己的
per-agent 状态和输出目录。

## 最小插件

```python
# my_pkg/rumor.py
from gaworld.kernel import Plugin


class RumorPlugin(Plugin):
    id = "rumor"                 # 唯一标识 = 配置/存储/agent 状态命名空间
    requires = ()                # 依赖的其他插件 id（决定 setup 顺序）

    def setup(self, ctx):
        # ctx 是 SimContext：config / clock / agents / bus / controller /
        # recorder / registry / llm / rng
        ctx.bus.on("on_day_start", self.on_day_start)
        ctx.bus.on("perception.compose", self.inject_rumor)

    def teardown(self, ctx):
        pass

    def on_day_start(self, hook_ctx):          # observe：返回值被忽略
        pass

    def inject_rumor(self, hook_ctx):          # collect：返回 0..n 条贡献
        agent = hook_ctx["agent"]
        ctx = hook_ctx["sim"]                  # 每次分发都携带 SimContext
        state = ctx.agent_ext(agent, self.id)  # 本插件的 per-agent 命名空间
        if state.get("heard_rumor"):
            return ["有人跟你提起：城东要修新地铁线（真实性存疑）"]
        return None
```

## 装配方式（三选一，可叠加）

1. **配置声明**（无需安装包，路径可导入即可）：

   ```python
   CONFIG["plugins"] = [
       {"class": "my_pkg.rumor:RumorPlugin", "enabled": True},
   ]
   ```

2. **entry points**（`pip install` 后自动装配，无 allowlist）：

   ```toml
   # 你的包的 pyproject.toml
   [project.entry-points."gaworld.plugins"]
   rumor = "my_pkg.rumor:RumorPlugin"
   ```

3. **代码注册**（测试/脚本场景）：`ctx.registry.register(RumorPlugin())`。

装配失败（导入错误、非 Plugin 子类、`setup` 抛异常、依赖缺失）只会
`logger.warning` 并停用该插件，不会中断模拟——内核把插件当作信任边界。

## 三种钩子语义

| 语义 | 注册后签名 | 返回值 | 用途 |
|---|---|---|---|
| observe | `fn(ctx_dict)` | 忽略 | 旁观生命周期（统计、落盘、外部同步） |
| collect | `fn(ctx_dict)` | `None` / 单项 / 列表，内核合并 | 感知注入、候选征集 |
| filter | `fn(value, ctx_dict)` | 新值；`None` 表示保持原值 | 改写流经的数据 |

同一事件的处理器按 `priority` 降序执行（`ctx.bus.on(event, fn, priority=10)`），
同优先级按注册顺序。每个 `ctx_dict` 都含 `sim`（SimContext）。

## 当前可用事件

| 事件 | 语义 | 上下文关键键 |
|---|---|---|
| `agents.built` | observe | `agents` `config`（agent 构建后、初始快照前——做 per-agent 状态播种用这里） |
| `on_simulation_start` / `on_simulation_end` | observe | `config` `agents` `agents_by_id` `city_map` |
| `on_day_start` / `on_day_end` | observe | `day` `period_days` `coarse` `period_end` `timeline` + 同上（`period_days` 是这一步覆盖了多少个模拟日、`coarse` 表示这一步没跑日内 tick——按天/月/年快进都是。**两条管线交出的键集完全一致**，由 `gaworld/sim/period.py` 的 `emit_day_start`/`emit_day_end` 保证，`tests/test_period_contract.py` 会比对。注意 `on_day_start` 在跨天分块时拿到的是**起始日**、`on_day_end` 是**结束日**，所以按 `period_days` 判断跨度，别用两者之差） |
| `day.routine.skip` | **filter**（value=`False`） | `agent` `day`（日程生成前逐居民问一次；返回 `True` 则沿用基础日程、不调 LLM 生成当天日程。离城插件对在外的居民返回 `True`——那天的日程反正会被行程替换。可能在并发的日程生成线程里调用，处理器别写共享状态） |
| `fast_forward.digest_agents` | **filter**（value=本步要出简报的居民列表） | `day`（按天快进时每步问一次：今天谁跑快进简报。默认全部。群体模式返回当天实体化的那几个人，其余居民已由所属群体在 `on_day_start` 推进过，只记状态历史。返回新列表，别原地改） |
| `on_time_tick` | observe | `day` `time_str` |
| `env.events.reach` | **filter**（value=本 tick 的城市环境事件列表） | `agent` `day` `time_str`（逐居民问一次：这些城市事件里哪些到得了他。默认全部。结果同时用于感知、状态更新里的事件影响推断、`external_env` 记忆和好奇心检索。离城插件对在外的居民去掉 `natural` / `social` 两类——本市的天气和街面事件；经济 / 政治 / 技术照旧；`policy_events` 不走这里。返回新列表） |
| `tick.agent_order` | **filter**（value=本 tick 的居民列表） | `day` `time_str`（谁先行动；默认原样返回。场所容量插件开启时按种子逐 tick 洗牌，让「最后一个空位」是公平抽签而不是编号靠前者的特权。返回新列表，别原地改） |
| `agent.moved` | observe | `agent` `activity` `movement` `city_map` `day` `time_str`（每步移动阶段 `move_agent` 之后：居民已到达，或已在路上。房间插件在这里把人放进房间；`activity` 是这次出行用的活动） |
| `on_agent_pre_step` / `on_agent_post_step` | observe | `agent` `day` `time_str` `step`（post_step 的 `step` 含 `action`/`outcome`/`reflection` 等全步数据） |
| `perception.compose` | **collect** | `agent` `day` `time_str` `scheduled_activity` `env_context` `social_context` `env_events` `policy` `policy_desc` `news`（贡献并入环境上下文，会出现在 Env 日志行） |
| `perception.sections` | **collect** | `agent` `day` `time_str` `scheduled_activity` `social_context`（贡献渲染在感知 prompt 内部的专属段落，不污染环境上下文——技能块用这里） |
| `action.selected` | **filter**（value=动作字符串） | `agent` `activity` `day` `time_str` `location` |
| `memory.consolidate` | observe | `agent` `day`（日终逐 agent 发射，插件自管节奏门控——技能蒸馏用这里） |
| `episode.compose` | observe（可改写 episode） | `agent` `episode` `step_minutes` `day` `time_str`（episode 构建后、入库前；interests 插件在此填充成长键） |
| `env.events.compose` | **collect** | `agent` `day` `time_str` `step` `daily_logs`（事件生产者在此贡献 per-agent 环境事件，与当日/当 tick 环境流合并——life_events 插件用这里） |
| `env.events.tick` | **collect** | `day` `time_str`（tick 级环境事件贡献，供可视化帧合并等 tick 级消费者） |
| `state.effects` | observe | `agent` `step` `day` `time_str`（update_state 阶段内、社会影响之前——插件在此施加自己的状态增量） |
| `appraisal.compose` | **filter**（value=`None`） | `agent` `step` `day` `time_str` `schedule_map` `daily_logs`（认知管线的 `appraise` 阶段问一次：这件事对**这个人**有多重？返回评估结果 dict；返回 `None` 表示没人在评估。事件影响级联插件用这里） |
| `event.impact.apply` | observe | `agent` `impact` `scale` `objective_severity` `source_event` `day` `time_str`（一条事件影响要落地时发出——**拥有该领域的插件自己接**：经济接钱、家庭接照料、日程由编排插件就地改写、环境由编排插件维护） |

内置参考实现：`gaworld/policy/plugin.py`（InterventionPlugin，K3a 迁移的
第一个内置子系统——感知注入 + post_step 指标落盘 + agents.built 播种，
三种钩子用法齐全）。

## 认知管线（K2）：替换 / 插入 / 消融阶段

agent 每步认知是 13 个命名阶段的序列（`gaworld/sim/pipeline.py`）：

```
prepare → appraise → perceive → interrupts → plan → adjust_activity → move →
select_action → reflect → update_state → broadcast → memorize → record
```

顺序由配置声明，缺省即以上全序：

```python
CONFIG["pipeline"]["agent_step"] = [
    "prepare", "appraise", "perceive",
    "my_pkg.stages:deliberate",          # 插入自定义阶段（三思型 agent）
    "interrupts", "plan", "adjust_activity", "move",
    "select_action",                      # "reflect" 被省略 = 消融反思
    "update_state", "broadcast", "memorize", "record",
]
```

`appraise` 阶段问一次「这件事对这个人有多重」（`appraisal.compose` 过滤器），
结果进 `step["_appraisal"]`，并在事件改写了当天日程时重算当前活动。

自定义阶段签名 `fn(agent, step, ctx)`：`step` 是本步数据总线（dict——
hook 可见键沿用旧名，阶段间工作键以下划线开头，如 `_perception` /
`_plan_text` / `_act`），`ctx` 是 SimContext。阶段错误**会传播**
（阶段是控制流本体，不同于 observer 的信任边界）。

注意：`prepare`（pre-step 钩子在此发射）与 `record`（日志/最终
step 键在此写入）是结构性阶段，消融目标应是中间的认知阶段。
消融后下游阶段以默认值容错（如去掉 `reflect` 后 `reflection` 为空串）。
参考测试：`tests/test_pipeline_ablation.py`。

**按步跳过**：`step["_skip_stages"]` 里列出的阶段只在这一步被跳过（每个阶段执行前读一次，
所以插件可以在 `on_agent_pre_step`——由 `prepare` 发射——里设置）。设置者要负责补上被跳过
阶段本该产出、后续阶段会读的工作键（如 `_act`、`_effective_activity`）。离城插件用它让在外
的居民跳过感知 / 计划 / 选动作 / 反思这些逐步的 LLM 调用。

后续 K 阶段将新增 `interrupt.candidates`、`schedule.compose`、`plan.prompt`
等事件（见设计文档第 5.7 节事件目录）。

## 状态与数据所有权

- **per-agent 状态**：`ctx.agent_ext(agent, self.id)` → `agent["ext"]["<id>"]`
  下的 dict，随 agent 生命周期存在。不要往 agent dict 顶层塞裸键。
- **模拟级共享状态**：`ctx.plugin_state(self.id)`。其他插件可用同一调用只读
  访问，但禁止 import 你的内部模块（用 `requires` 声明依赖）。
- **输出文件**：`self.output_dir(ctx)` → `output/<id>/`，格式自定
  （Database-per-Plugin）。
- **统一事件流**：`ctx.recorder.record("<id>.<table>", {...})` →
  `output/records/<id>.<table>.jsonl`，自动附带 `_day`/`_time`，用于跨插件
  时间线对齐与审计。

## 动作校验与运行时干预（Controller）

```python
from gaworld.kernel import Verdict

def setup(self, ctx):
    ctx.controller.register_validator(self.check_curfew, priority=5)
    ctx.controller.register_intervention("rumor.plant", self.plant)

def check_curfew(self, request, ctx):
    # request: ActionRequest(agent_id, name, params, raw_text)
    if request.name == "move" and ctx.clock.time_str >= "23:00":
        return Verdict.deny("宵禁时段不能外出")
    return None            # None = 无意见，交给下一个校验器

def plant(self, ctx, agent_id=None, text=""):
    ctx.agent_ext(ctx.agents_by_id[agent_id], self.id)["heard_rumor"] = text
```

`deny` 会写入 `output/records/action.denied.jsonl`，且理由会在该 agent
**下一 tick 的感知**中以"刚才的行动受阻：…"出现（K4 起 move 动作已过
校验链；内置校验器：`location_exists` 默认开、`venue_open` 默认关，
经 `CONFIG["controller"]["validators"]` 调整）。每次 `intervene` 调用
都自动审计到 `controller.intervention` 表。

**开箱即用的标准干预**（K5，`gaworld/kernel/interventions.py`）：

| 名称 | 参数 | 语义 |
|---|---|---|
| `set_agent_state` | `agent_id` `key` `value` | 立即写入 agent 状态变量 |
| `update_config` | `path`（点号路径）`value` | 立即写入运行中 CONFIG |
| `remove_agent` | `agent_id` | 排队，下个日边界生效（含社交邻居清洗） |
| `inject_life_event` | `event` dict 或散参 | 入队人生事件（LifeEventsPlugin 注册） |

`add_agent`（运行时造人）尚未实现——需要种子摄取路径设计，见提案跟进项。

## 可运行的参考实现

`tests/test_kernel_plugin_e2e.py::ProbePlugin` 是一个被 CI 持续验证的完整
示例：经 `CONFIG["plugins"]` 装配、感知注入到达 LLM prompt、动作过滤器
观察每个被选动作。写新插件时从它抄起最快。
