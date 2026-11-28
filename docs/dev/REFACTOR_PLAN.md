# GAWorld 重构方案（诊断 + 分阶段执行计划）

> **类型**：开发 ｜ **状态**：📋 计划中，待评审 ｜ **更新**：2026-11-26 ｜ [文档索引](../README.md)

> 状态：等待 review。这是诊断报告与执行计划，**尚未动代码**。
>
> **2026-10-10 进度**：搁置期间主循环继续长大（`run_simulation` 1,370 → 2,285 行，主文件 6,254 行），现加了只减不增的行数闸门
> `tests/test_line_budget.py`（上限在 `tests/line_budget.json`，超了失败，低于上限 50 行以上也失败、要求把上限调低）。
> 主循环本身的抽取顺序见 `docs/RUN_SIMULATION_EXTRACTION_PLAN.md`。阶段 1 先迁了两段与主循环无关、不读模块级配置常量、测试也不打桩的辅助函数：作图与状态历史 → `gaworld/sim/_plots.py`，
> `compare-event` / `parallel-worlds` 子命令 → `gaworld/sim/_compare.py`（主文件 6,254 → 5,679 行）。
> 下一批候选：外部信息导入（`_cli_rag_add` 等，约 270 行，需把测试对 `vector_db_add_entry` 等的打桩改到新模块）、
> 读配置常量的计划 / 日程辅助函数（要连常量一起迁，测试里 `patch.object(sim, "STATEFUL")` 一类的打桩要跟着改）。
> 第二批已迁：每步的临时改程与临时念头 → `gaworld/sim/_step.py`，相关旋钮改为调用时读配置（主文件 5,679 → 5,232 行）。
> 第三批：12 个认知阶段离开 `run_simulation` → `gaworld/sim/_stages.py`（`run_simulation` 2,280 → 1,359 行，主文件 → 4,264 行）。
>
> **2026-11-26 进度（P0）**：PHASE 3b 的 tick 循环（204 行 "megaloop"）搬到
> `gaworld/sim/runner_tick_loop.py` 的 `TickLoop`；它每天重建一次，因为 timeline、schedule 与
> 当天的信息寻求状态都是日级的，人口在日边界可能变化，提前构造会拿到过期快照。
> `run_simulation` 1,408 → 1,250 行，主文件 4,464 → 4,306 行，`tests/line_budget.json` 的上限同步下调。
> 同批加 `tests/test_architecture.py`，把三项分层契约变成 CI 门槛（内核零领域依赖 / `apps` 不被反向依赖 /
> `gaworld` 不 import CLI 入口），外加 `gaworld/sim/_*` 私有模块的内部性；存量违例记在
> `tests/architecture_baseline.json`（今天 23 + 24 + 1 条），**只许缩短**。顺带把
> `HookBus._load_callable` 下沉为 `kernel.bus.load_callable`，让内核唯一的外部依赖只剩 `logging_setup`。
>
> **2026-11-26 进度（P1 第一批）**：按「改一处消一片」搬了四组放错位置的模块，都不改逻辑：
> `apps/world_paths.py` → `worlds/paths.py`（11 处）、`sim/_fastforward.py` → `sim/longrun.py`（6 处，
> 该模块自述就是「可复用的无副作用部分」，本不该带 `_`）、`apps/games_api` 的 `load_persona` /
> `persona_block` → `persona/card.py`、`first_json_object` → `llm/parsing.py`（5 处）、
> `sim/_news.web_search` 与四个引擎抽取器 → `infosources/search.py`（4 处）。
> 旧路径一律留成 **alias 垫片**（`sys.modules[__name__] = 真模块`），因为
> `world_paths` 有 102 处引用、测试还靠 patch 模块级常量（`REPO_ROOT`）做隔离；垫片让两条路径是
> 同一个对象，打桩照旧生效，也不用改 102 个调用点。
> 分层债务 48 → 26 条（apps 反依赖 28 → 11，sim 私有 24 → 14），基线同步收窄。
> 剩下的是真需要设计的问题：`apps/research_api`、`import_api`、`runs`、`resident_dossier`、
> `game_reactions`、`visualizer`、`distributed_comm_server` 里躺着领域代码，以及 `sim/_utils` 那批
> 日期/日历辅助函数该有个公开名字。
>
> **2026-11-26 进度（P1 主体：双管线合并的第一步）**：新增 `gaworld/sim/period.py`，把「一个步长」
> 变成显式契约。诊断确认的漂移是具体的：两条管线在**同一个钩子**上给插件的键集不同 ——
> coarse 路径发 `period_days` / `coarse` / `period_end`，tick 路径一个都不发，于是每个插件都靠
> `hook_ctx.get("period_days") or 1` 猜。猜对了默认值，所以从来没人发现。
> 现在 `DayBoundary` 定义步长的起止与是否跑过 tick，`emit_day_start` / `emit_day_end` 是**唯一**的
> 发射点，两条管线交出的键集完全一致；`tests/test_period_contract.py::TestHookParity` 跑一真一粗两次
> 一天仿真来比对，并已验证把 tick 路径退回旧写法它会失败。
> 同一模块的 `settle_digest` 是「把一个周期摘要结算到一个人身上」的唯一实现（状态增量 + 抖动 +
> 社交信号 + 关系轨迹 + 新关系 + 意图 + 目标 + 记忆 + 关系衰减 + state_history），
> 原先在 `_run_fast_forward_step`（130 行）、`travel/plugin._digest` 各写一遍。
> `run_simulation` 1,250 → 1,180 行，主文件 4,306 → 4,221 行，上限同步下调。
> 仍未合并：**日记**（tick 走 LLM，coarse 走确定性兜底，这是成本取舍不是事故）、以及
> `cohort_day` 的群体增量（它按队列给每个成员加同一个位移，语义本就不同，但它通过
> `fast_forward.digest_agents` 让被实体化的个体仍走同一条结算路径）。
> 下一步：把 `sim/_utils` 那批日期辅助提成公开 API，继续削 `sim/_stages.py → apps.visualizer` 这条反依赖。
>
> **2026-11-27 进度（P2：sim 私有契约清零）**：`gaworld/sim/_*` 的外部依赖从 14 条降到 **0**，
> 那条契约从「有基线的方向」变成和内核同级的硬门禁，基线里对应的整段删掉了（`BaselineIntegrityTest`
> 只认仍然欠债的两条契约）。做法一律是「把共享的那部分搬到它该在的包，旧私有名留别名」，不把
> `_private` 改名了事：
>
> | 现在从哪 import | 搬走的东西 | 原来在哪 |
> | --- | --- | --- |
> | `core.sim_calendar` | 起始日 / 周几 / 周末 / 日上下文 / 步长解析 | `sim/_utils.py` |
> | `core.clock` | `"08:30"` ↔ 分钟、时间网格吸附（`realism.py` 里那份重复实现也删了） | `sim/_utils.py` |
> | `core.text` | 去空白 + 截断 | `sim/_utils.py`、`sim/_schedule.py` |
> | `llm.parsing` | `repair_inner_quotes` / `loads_tolerant` | `sim/_schedule.py` |
> | `memory.store` | `append_memory_record` | `sim/_diary.py` |
> | `memory.recall` | `evoke_memory` 与 6 个助手 | `sim/_memory_recall.py` |
> | `memory.ingest` | `summarize_bootstrap_web_item`（原来的双模块循环 import 也一并消失） | `sim/_rag.py` |
> | `infosources.diet` | 兴趣关键词抽取 | `sim/_news.py` |
> | `world.location` | 整个模块（住址/工作地推断、通勤、`move_agent`） | `sim/_location.py` |
> | `settings.overrides` | `coerce_positive_int_list`（`config.py` 里那份镜像实现也删了） | `sim/_utils.py` |
>
> 伴随的三处重复实现一并消掉：`_parse_step_minutes`（`config.py` 抄了一份「不 import 它」的镜像）、
> `_time_str_to_minutes`（`cognition/realism.py` 抄了一份）、`_summarize_bootstrap_web_item`
> （`memory/ingest.py` 为了避开循环 import 只能函数内 import）。四个测试的打桩位置跟着搬到新模块
> （打桩要打在**被调用方查名字的地方**，`test_memory_recall_and_review.py` 顶部那段注释说的就是这件事）。
> 债务 26 → 12（apps 反依赖 11，CLI 1）。
> 剩下的都是需要设计的：`sim/_stages.py → apps/visualizer`，以及 `apps/` 里躺着的领域代码
> （`research_api` / `import_api` / `runs` / `resident_dossier` / `game_reactions` / `distributed_comm_server`），
> 还有 `interview/local.py` 对 CLI 入口的依赖——它需要一套「按 id 重建居民」的公开 API，不是搬文件能解决的。
> **这 12 条怎么逐条拆，见 [P3 分层计划](P3_LAYERING_PLAN.md)。**

---

## 一、关键认知

**这个项目不是"从零重构"，而是处在已经启动的 S1/S2 迁移中途。**

证据：

- `gaworld/__init__.py` 自我描述："The legacy flat layout still owns most of the codebase. The `gaworld` package is the new home for cross-cutting concerns introduced by the S1/S2 refactor."
- `docs/PROJECT_STRUCTURE.md`："GAWorld is mid-migration from a flat script layout to a package layout."
- `gaworld/` 已包含 `core/`、`apps/`、`io/`、`llm/`、`settings/`、`work/` 六个子域。
- 迁移规约已定：legacy 模块 `from gaworld import ...`，反之不行；新增代码进 `gaworld/`。
- `tests/` 下 46 个测试文件——已有安全网，允许带测试重构。

**结论**：正确策略 = **加速并完成既有迁移**，并在迁移过程中顺便修掉性能、鲁棒性、耦合三类问题。**不要另起炉灶**。

---

## 二、现状盘点

| 维度 | 数据 |
|---|---|
| Python 总规模 | ~35,400 行（排除 backup/site/pycache） |
| `gaworld/` 子包 | ~3,800 行，已模块化 |
| 根目录 legacy 文件 | 20 个 `.py`，约 19,000 行 |
| 测试 | 46 个 `test_*.py`，46k+ 行（含 fixtures） |
| 文档 | README 中英双语 / AGENTS.md / CHANGELOG.md / docs/ 9 篇 |

### 体量最大的几个文件（按行数）

| 文件 | 行数 | 性质 | 状态 |
|---|---:|---|---|
| `generative_city_sim.py` | **8,044** | 8 个逻辑段拼成的过程式巨石（0 个 class，223 个顶层函数） | 待拆分 |
| `economy_module.py` | 1,662 | 个人财务 / 税收 / 宏观周期 | 已模块化，可直接迁入 `gaworld/economy/` |
| `dynamic_behavior.py` | 1,174 | 中断引擎 / 自发性 / 社交链 / 事件响应 | 已模块化，迁入 `gaworld/behavior/` |
| `city_map_system.py` | 1,105 | 地图 / 路径 / 交通成本 / 类目匹配 | 迁入 `gaworld/world/` |
| `social_network.py` | 913 | 关系网络构建与演化 | 迁入 `gaworld/social/` |
| `environment.py` | 692 | 外部环境事件接入 | 迁入 `gaworld/env/`（与现 `gaworld/io/` 区分） |
| `memory_store.py` | 661 | 长期记忆 / 向量索引持久化 | 迁入 `gaworld/memory/` |
| `human_realism.py` | 590 | 意图 / 习惯 / 记忆整合 | 迁入 `gaworld/cognition/` |

### `generative_city_sim.py` 内部结构（已有段落 banner）

```
L  35  Utils（时间网格、清洗、JSON 解析、随机种子等）
L 251  Params（CONFIG 解包、AGENT_IDS 等模块级常量）
L 1450  Policy 事件加载
L 1596  Profile 解析（CSV + Markdown）
L 1918  社交网络构建
L 1951  Map & Location（位置推断 / 通勤记忆 / 移动）
L 2475  Schedule & Action（日程生成 / 动作选择 / 短暂念头）
L 5144  Policy effect inference
L 5176  Cognition（社会语境 / 推理）
L 5398  Social influence（情绪扩散）
L 5418  State update
L 5546  Long-term memory（每日摘要、压缩、回顾）
L 5668  Main loop（run_simulation —— 单函数 1,370 行，含 13 个 `for agent in agents`）
L 7114  Entry（CLI argparse + dispatch）
```

`run_simulation()` 1,370 行是单文件最大问题——已经把现成的段落标好了，但没切。

---

## 三、问题清单（按严重度）

### P0 — 必须打掉

1. **`generative_city_sim.py` 体量失控**
   单文件 8k 行、单函数 1.37k 行，IDE 卡顿、code review 困难、合并冲突高发、新成员上手难度高。
   *根因*：13 个 `for agent in agents` 循环全堆在 `run_simulation()` 内，相位职责（perception / planning / action / reflection / memory）没有结构分离。

2. **根目录 9 个 legacy 大模块尚未迁入 `gaworld/`**
   迁移规约已定，但 60% 的代码量还在根目录。新代码引用路径混乱（`from config import` vs `from gaworld.settings import`）。

### P1 — 应该打掉

3. **性能：13 个独立 `for agent in agents` 通道**
   每个 tick 对 agent 列表扫 13 遍，缓存不亲和、并发机会被切碎。其中至少 4 个可合并；2 个含 LLM 调用应该用现有 `parallel_map` 包装。

4. **鲁棒性：`except Exception:` 26 处**
   不算多但都聚集在 LLM/HTTP/IO 边界（worker.py 4 处、generative_city_sim.py 3 处、llm_providers.py 2 处、社交网络 2 处）。这些位置应该换成**针对性异常类型 + 结构化重试**，并把吞掉的错误以 `logger.warning` 留痕。

5. **模块级可变状态 37 处**
   主要是 `CONFIG` 解包到模块级常量（`AGENT_IDS = ...` `MAP_PATH = ...`）。测试时无法注入、影响重入。需要收敛到一个 `SimContext` 对象里按需读。

### P2 — 顺手收掉

6. **`call_llm` 在循环里散落 25 次（generative_city_sim 内部）**
   有些可以批处理 / 并行；有些受 schedule 顺序约束不能动。需要逐个判定。

7. **`gaworld/llm/__init__.py` 是空的**，但 `llm_providers.py` 在根目录——预备好的迁移位置没填。

8. **文档落后于代码现状**
   `PROJECT_STRUCTURE.md` 没列出 `dynamic_behavior` 等近期新增；`README.md` "Project Structure" 段列的是 legacy 路径，没体现 `gaworld/` 子包。

---

## 四、目标架构

```
gaworld/
├── __init__.py
├── settings/         # 已有：CONFIG 装配
├── config.py         # 已有：typed config 适配
├── env_loader.py     # 已有
├── logging_setup.py  # 已有
├── core/             # 已有：Agent dataclass、parallel_map
│   ├── agent.py
│   ├── runner.py
│   └── context.py    # 【新】SimContext（替代模块级常量）
├── io/               # 已有：http_guard、web_scrape
├── llm/              # 已有但空 → 迁入 llm_providers.py 内容
│   ├── providers.py
│   └── router.py
├── memory/           # 【新】← memory_store.py
├── world/            # 【新】← city_map_system.py
├── env/              # 【新】← environment.py（外部环境对接）
├── social/           # 【新】← social_network.py
├── economy/          # 【新】← economy_module.py
├── behavior/         # 【新】← dynamic_behavior.py
├── cognition/        # 【新】← human_realism.py + 部分认知函数
├── interests.py      # 已有
├── work/             # 已有
├── apps/             # 已有
└── sim/              # 【新核心】← 拆分 generative_city_sim.py
    ├── pipeline.py        # 主循环 = 多阶段管线
    ├── phases/
    │   ├── perception.py
    │   ├── planning.py
    │   ├── action.py
    │   ├── reflection.py
    │   └── memory_phase.py
    ├── agents_loader.py   # build_agent / profile 解析
    ├── schedule.py        # 日程生成 / 适配
    ├── policy.py          # Policy 事件
    └── cli.py             # argparse 入口
```

根目录的 `generative_city_sim.py` 保留为**薄壳 CLI**（< 50 行，调用 `gaworld.sim.cli:main`），其他 legacy 根模块全部变成 1 行 `from gaworld.<x> import *` 兼容 shim，逐步在下一个版本里删除。

---

## 五、分阶段执行计划

每个阶段都有**明确的可验证成功标准**——测试全过 + 静态指标达标。每阶段独立可 review、独立可回滚。

### 阶段 0：基线快照（半小时）

- 跑全量 `pytest tests/`，记录通过数 / 时长 / 覆盖率
- 跑 `ruff check .` 记 baseline
- 用 `cProfile` 跑一次 `--days 2 --agents 3` 短模拟，存基线 profile
- **成功标准**：报告里有 3 个数字——测试 N pass / lint M warnings / sim T 秒

### 阶段 1：拆 `generative_city_sim.py` 巨石 — 不改语义

按现有 banner 把 11 段抽到 `gaworld/sim/` 各文件。每段一次 commit。原文件 `import *` 回来以保兼容。

- 阶段 1a: utils + time_grid → `gaworld/sim/_utils.py`
- 阶段 1b: profile 加载 → `gaworld/sim/agents_loader.py`
- 阶段 1c: schedule → `gaworld/sim/schedule.py`
- 阶段 1d: policy 事件 → `gaworld/sim/policy.py`
- 阶段 1e: action choice → `gaworld/sim/action.py`
- 阶段 1f: cognition + social_influence + state_update → `gaworld/sim/cognition.py`
- 阶段 1g: long-term memory ops → `gaworld/sim/memory_ops.py`
- 阶段 1h: `run_simulation` 拆成 `Pipeline.run()` + 5 个 phase → `gaworld/sim/pipeline.py` + `gaworld/sim/phases/`
- 阶段 1i: CLI 入口 → `gaworld/sim/cli.py`

**成功标准（每个子阶段）**：`pytest tests/` 全部通过、跑 `--days 1` 与基线输出 byte-equal（或 diff 在已知非确定性范围内）。

### 阶段 2：迁 legacy 大模块进 `gaworld/`

每个模块一次 commit。物理位置移动 + 根目录留 `from gaworld.<x> import *` 兼容 shim。

- 2a: `memory_store.py` → `gaworld/memory/`
- 2b: `city_map_system.py` → `gaworld/world/`
- 2c: `environment.py` → `gaworld/env/`
- 2d: `social_network.py` → `gaworld/social/`
- 2e: `economy_module.py` → `gaworld/economy/`
- 2f: `dynamic_behavior.py` → `gaworld/behavior/`
- 2g: `human_realism.py` → `gaworld/cognition/`
- 2h: `llm_providers.py` → `gaworld/llm/providers.py`（`gaworld/llm/__init__.py` 已就位）

**成功标准**：所有测试通过 + 根目录只剩 `generative_city_sim.py`（薄壳）、`config.py`（shim）、几个一次性脚本。

### 阶段 3：性能优化（基于阶段 0 的 profile，按数据决策）

- 3a: 合并可合并的 `for agent in agents` 通道（先用 profile 验证收益）
- 3b: `parallel_map` 包装两处含 LLM 的循环
- 3c: profile 高频字符串清洗函数（`_clean_env_context` / `_clean_reflection`），如显著则预编译正则 / LRU 缓存
- 3d: 复用 networkx 子图 / 距离查询的缓存

**成功标准**：相同输入下，模拟单步时间相对基线 **下降 ≥ 20%**，且测试输出不变。

### 阶段 4：鲁棒性收紧

- 4a: 把 26 处 `except Exception:` 替换成针对性异常（`requests.HTTPError`、`json.JSONDecodeError`、`KeyError`、`TimeoutError` ……）
- 4b: 在 LLM/HTTP 边界加 `tenacity` 风格指数退避重试（项目已有 `http_guard.py`，复用它）
- 4c: 模块级常量收敛到 `gaworld/core/context.SimContext`，老接口保留为属性代理
- 4d: 默认日志级别下，所有静默吞掉的 except 至少 `logger.warning` 一行

**成功标准**：`ruff` 的 `B902/B904` 类警告为 0；测试新增至少 3 个故障注入用例（断网 / LLM 超时 / JSON 损坏）全过。

### 阶段 5：文档刷新

- 5a: 更新 `README.md` 与 `README.zh-CN.md` 的 Project Structure 段
- 5b: 重写 `docs/PROJECT_STRUCTURE.md`，反映迁移完成后的最终布局
- 5c: 在 `CHANGELOG.md` 追加 `## [Unreleased] — 2026-05 — S3 完成迁移` 章节，列出移动 map（每个旧路径 → 新路径）
- 5d: 更新 `AGENTS.md` 的「New cross-cutting code lives under gaworld/」（提到迁移基本完成）
- 5e: 在 `gaworld/sim/pipeline.py` 顶端写一段架构说明 docstring

**成功标准**：两份 README 关于结构的描述与实际文件树一致；任何被外部引用的 import 路径都在文档里有交叉引用。

---

## 六、风险与缓解

| 风险 | 缓解 |
|---|---|
| 外部脚本 / 实验 import 旧路径 | 根目录留 shim（`from gaworld.<x> import *`）一个版本，CHANGELOG 标 deprecation |
| 8k 行文件 git rename 检测失败 | 每个子阶段单独 commit，commit message 写明物理移动 |
| 测试虽多但未必覆盖所有路径 | 每阶段都跑全量；性能阶段加 `--days 1 --agents 3` 端到端冒烟比对 |
| 时间预算 | 一次对话肯定做不完；每个子阶段独立可交付、可中断、可继续 |

---

## 七、Review 要点（请你定）

1. **阶段顺序对吗？** 我的判断：先拆巨石（1）、再迁 legacy（2），是因为巨石内部模块对 legacy 有 ~80 处依赖，先拆出去再换"被依赖端"的位置更安全。如果你更看重早收性能，3 可以提前到 2 之前。
2. **`gaworld/sim/` 子结构 OK 吗？** 你想要 `phases/` 这种细粒度，还是 `pipeline.py` 一个文件即可？
3. **`gaworld/` 下还要拆出 `world/`、`env/`、`cognition/`、`memory/` 等吗？** 还是合成 `gaworld/domain/` 一个总命名空间？
4. **兼容 shim 保留几个版本？** 默认我留 1 个 minor 版本，CHANGELOG 标 deprecation，下个版本删。
5. **跑测试需要外部 LLM 吗？** 我看到 `tests/fixtures/mock_llm.py`——是否所有路径都被 mock 覆盖？阶段 0 我会确认。

---

## 八、下一步

确认 / 调整方案后，我从**阶段 0：基线快照**开始，每完成一个子阶段汇报一次。
