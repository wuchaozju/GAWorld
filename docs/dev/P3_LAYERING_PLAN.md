# P3：把 `apps` 里的领域代码搬出去

> **类型**：开发 ｜ **状态**：🚧 实现未落地 ｜ **更新**：2026-11-28 ｜ [文档索引](../README.md)
>
> 前序：[重构方案（诊断 + P0–P2 已完成）](REFACTOR_PLAN.md) · [`run_simulation` 拆解](RUN_SIMULATION_EXTRACTION_PLAN.md) · [插件作者指南](PLUGIN_AUTHORING.md)

## 0. 执行结果（2026-11-28）

计划里的 12 条债，**10 条已清**，分层债务从 12 条降到 **2 条**。下表是落地后的事实；后面的章节保留原计划，作为「为什么这么做」的记录。

| # | 违反的文件 | 计划里的批次 | 实际落点 | 状态 |
|---|---|---|---|---|
| 1 | `forecast/judge.py` | P3-1.1 | `gaworld/llm/reply.py`（`apps/game_reactions.py` 留垫片） | ✅ |
| 2 | `forecast/residents.py` | P3-1.1 | 同上 | ✅ |
| 3 | `research/batch_execution.py` | P3-1.2 | `gaworld/research/batches_api.py` | ✅ |
| 4 | `research/batch_export.py` | P3-1.2 | 同上 | ✅ |
| 5 | `sim/_stages.py` | P3-1.3 | `gaworld/sim/step_record.py` | ✅ |
| 6 | `community/sources.py` | P3-1.4 | `gaworld/research/study_access.py::load_visible_study` | ✅ |
| 7 | `research/organization_intelligence/common.py` | P3-1.4 | `gaworld/research/base_config.py::base_config` | ✅ |
| 8 | `enterprise/pack.py` | P3-2 | `gaworld/population/import_pipeline.py` | ✅ |
| 9 | `interview/local.py` | P3-3 | `gaworld/worldrun/resident.py::reconstruct` | ✅ |
| 10 | `cluster/hub.py` | P3-4.1 | `gaworld/cluster/relay.py` | ✅ |
| 11 | `forecast/residents.py → apps.resident_dossier` | P3-5 | — | ⏸ 延后（见下） |
| 12 | `human_behavior/service.py → apps.runs` | P3-4.2 | — | ⏸ 等 HBE 落盘 |

`tests/architecture_baseline.json` 现在只剩两条，都是有意留下的：

- **`forecast/residents.py` → `gaworld.apps`**：要搬 1,687 行（`apps/resident_dossier.py` + `apps/residents.py`），收益/风险比在 P3 里最低，按 §3.5 的建议留在队尾——它一直排在最后，说明它其实不痛。
- **`human_behavior/service.py` → `gaworld.apps`**：`gaworld/human_behavior/` 整个目录还没落盘，`apps/runs.py` 也有未提交改动；两边改动搅在一起 review 就分不清是谁的。等 HBE 落盘再做 §3.4.2 那一步（给 `runs` 抽窄接口，不是搬文件）。

### 与计划的三处偏离

1. **P3-1.2 不是「整模块搬走」，是「拆成领域内核 + HTTP 外壳」。**
   计划假设 `research_batches_api` 只 import 领域模块——实际它 `_research()` 指向 `apps.research_api`。直接搬文件只是把 `research → apps` 这条边换个位置，门禁会绿、耦合一点没少。所以 `apps/research_api.py`（1,934 行）先拆成 `gaworld/research/runtime.py`（领域内核，无 HTTP）+ HTTP 外壳（只做路径解析与转发），`apps/research_batches_api.py` 同理拆成 `gaworld/research/batches_api.py` + 外壳。这正是 §2 规则 2 说的「只有一小块被需要 → 抽公开 API」在更大尺度上的应用。

2. **P3-3 的「缺一个公开概念」是真的，但缺口比计划写的大。**
   `_bootstrap_agent_external_rag`（121 行）的工人在 `gaworld/sim/_rag.py` / `_news.py` 里，而那两个是 sim 私有模块——只有 sim 内能用。于是它连同它的四个 CLI 本地依赖一起搬进了 `gaworld/sim/rag_bootstrap.py` 与 `gaworld/sim/external_info.py`；`build_agent` / `load_profile_from_md` / `init_agent_locations` 搬进 `gaworld/sim/agent_setup.py`；`gaworld/worldrun/resident.py::reconstruct` 是它们之上的公开 API。`gaworld/sim/_utils.py::_stable_json_marker` 随之发布到 `gaworld/core/text.py`。

3. **测试的打桩目标跟着模块搬。**
   §7 的「垫片让旧路径永久存活」风险是真的：`tests/test_bootstrap_external_rag.py` 原来 `patch.object(sim, "_llm_bootstrap_external_items", ...)`，搬走之后这个 patch 不再生效（裸名查找在 `rag_bootstrap` 的全局里解析）。该测试改为 patch 新模块。同理，14 个研究测试的 patch 目标从 `research_api` 改到 `gaworld.research.runtime`——状态跟着代码走，不跟着旧路径走。

### 验收

```bash
python -m pytest tests/test_architecture.py tests/test_line_budget.py -q   # 8 passed
python scripts/lint_ratchet.py                                            # ✓ nothing got worse
```

`generative_city_sim.py` 从 4,221 行降到 **4,004 行**（`tests/line_budget.json` 的上限同步下调），`run_simulation` 的 1,180 行没动。lint 总量 1,040 → 930。

---

## 0.1 一句话（计划原文）

分层债务只剩 12 条，全是同一件事的不同变体：**领域代码住在 `gaworld/apps/` 里，或者住在门禁不许它去的地方**。P0–P2 已经证明「整模块搬走 + 旧路径留别名垫片」能带着上百个调用点搬家而不动调用方；这批继续用这个手法，只在**被需要的东西只是模块里的一小块**时才去抽公开 API。

这份计划把这 12 条按「能不能只靠搬文件解决」分成五批，逐条给出做法、验收与风险。**不要按"消掉多少条"排序，要按"这批能不能独立回滚"排序。**

---

## 1. 起点快照（2026-11-27）

| 项 | 数 |
|---|---|
| 分层债务 | **12 条**，分布在 11 个文件（`apps` 反依赖 11，CLI 1） |
| 绝对门禁（无基线） | 内核零领域依赖 · `gaworld/sim/_*` 不出 sim |
| 带基线的契约 | `apps` 不被反向依赖 · `gaworld/` 不 import CLI 入口 |
| `gaworld/apps/` | 42,681 行 |
| `generative_city_sim.py` | 4,221 行，`run_simulation` 1,180 行（上限只减不增） |
| 包级直接双向循环 | 12 对，其中 **6 对含 `apps`**（`cluster`/`community`/`forecast`/`human_behavior`/`research`/`sim`） |

### 12 条清单

| # | 违反的文件 | 被 import 的东西 | 性质 | 批次 |
|---|---|---|---|---|
| 1 | `forecast/judge.py:21` | `apps.game_reactions.reply_object` | 整模块放错 | P3-1 |
| 2 | `forecast/residents.py:20` | 同上 | 整模块放错 | P3-1 |
| 3 | `research/batch_execution.py:16` | `apps.research_batches_api` | 整模块放错 | P3-1 |
| 4 | `research/batch_export.py:100` | 同上 | 整模块放错 | P3-1 |
| 5 | `sim/_stages.py:40` | `apps.visualizer.build_agent_step_payload` | 单个函数放错 | P3-1 |
| 6 | `community/sources.py:64` | `apps.research_api._load_study` | 借一个函数 | P3-1 |
| 7 | `research/organization_intelligence/common.py:18` | `apps.research_api._base_config` | 借一个函数 | P3-1 |
| 8 | `enterprise/pack.py:41` | `apps.import_api` 的 7 个符号（含 4 个私有） | 借一整段管线 | P3-2 |
| 9 | `interview/local.py:72` | `generative_city_sim`（12 个名字） | 缺公开 API | P3-3 |
| 10 | `cluster/hub.py:18` | `apps.distributed_comm_server.DistributedRelayBackend` | 模块内切不干净 | P3-4 |
| 11 | `human_behavior/service.py:16` | `apps.runs` 的模块全局变量 | 层没定 | P3-4 |
| 12 | `forecast/residents.py:248` | `apps.resident_dossier`（→`apps.residents`） | 整包放错，但体量大 | P3-5 |

---

## 2. 三条判别规则

这批和 P2 的区别在**被需要的东西是不是"整个模块"**。判断错就会做出"门禁绿了但耦合没动"的假修复。

1. **整模块属于另一个概念 → 搬 + 垫片。**
   `apps/game_reactions.py` 里没有一个函数跟 HTTP 有关，它的每一个字节都属于 `gaworld/llm/`。这种情况用 `sys.modules[__name__] = _real` 垫片，调用方一行不用改，`mock.patch.object` 的语义也保持不变。

2. **只有一小块被需要 → 抽公开 API，不是搬模块。**
   `community/sources.py` 只要"按 id 取一个我有权看的 study"，不需要 `research_api` 里的其它 1900 行。这时候正确动作是把这个判定提成领域函数，两处共用一个实现——**不是**把整个 `research_api` 搬出 `apps`。

3. **两个模块互相需要 → 先定层，再搬。**
   `human_behavior/service.py` 直接读写 `runs` 的 `_RUNS_LOCK` / `RUN_QUEUE`。这不是 import 方向问题，是"两个服务共用一份全局状态"。搬文件只会把锁带到新位置，要抽的是窄接口。

> **反例警告**：把 `interview/local.py` 改成 `from gaworld.sim import resident`，然后 `resident` 内部 `import generative_city_sim`——门禁是绿的，耦合一点没少。门禁测的是 import 边，不是语义。每条修完都要问一句：**这条边为什么存在，现在还在吗？**

---

## 3. 五批任务

### P3-1 纯搬运：2 个模块 + 3 个函数（零语义变更）

一次 PR 做完，风险最低，把 11 条里的 7 条打掉。

#### 3.1.1 `apps/game_reactions.py` → `gaworld/llm/reply.py`（消 2 条）

- **现状**：103 行，`reply_object` / `scale_integer` / `boolean_answer`。职责是"从模型回复里取出第一个完整对象，做受限的字面量修复，再把数值钳到区间"——没有一个字符与 HTTP 有关。
- **做法**：`git mv` 到 `gaworld/llm/reply.py`；`apps/game_reactions.py` 留垫片；`apps/` 内 4 个调用点（`disaster_api` / `rumor_api` / `disaster_context` / `game_measurements`）改为直接 import 新路径（`apps → llm` 方向合法，不必走旧名）。
- **为什么是 `llm/`**：它和 `llm/parsing.py` 是同一族的两个层级——`parsing` 修 JSON 语法错误（`repair_inner_quotes` / `loads_tolerant` / `first_json_object`），`reply` 修模型写的"类 Python 字面量"并做区间钳制。放一起，下次有人要解析模型输出时只找一个包。
- **验收**：`pytest tests/test_disaster_api.py tests/test_rumor_api.py tests/test_forecast_sim.py tests/test_forecast_residents.py`。

#### 3.1.2 `apps/research_batches_api.py` → `gaworld/research/batches_api.py`（消 2 条）

- **现状**：375 行，只 import 领域模块（`research.*` / `city.*` / `core.comparability`），无框架依赖。被 `apps/routes.py` 按**模块名字符串**派发（`Route("research_batches_api", "/api/research/batches", bare=True)`）。
- **做法**：`git mv` + `apps/` 下留垫片——路由按名字 `import gaworld.apps.research_batches_api` 仍会拿到同一个模块对象，所以 `routes.py` 不用改。`research/batch_execution.py:16`、`research/batch_export.py:100` 两处**函数内 import** 提到模块顶部。
- **顺带清注释**：这两处的懒加载 import 是为了绕开循环，循环没了，注释要一起删——否则下一个人会照着过时的注释继续加懒加载。
- **验收**：`pytest tests/test_research_batch_api.py tests/test_research_batch_execution.py tests/test_research_audit_api.py`，另跑一次 `/api/research/batches` 的路由发现断言（`test_research_batch_api.py:109` 已经在测这个）。

#### 3.1.3 `apps/visualizer.build_agent_step_payload` → `gaworld/sim/step_record.py`（消 1 条）

- **现状**：`apps/visualizer.py:347`。它把一步仿真的十几个字段压成一个可序列化记录，是**生产者**的记录格式，却住在消费者（可视化面板）里，于是 `sim/_stages.py:1194` 反向依赖。
- **做法**：函数整体搬进 `gaworld/sim/step_record.py`；`visualizer` 从新模块 import，这样 `gaworld.apps.visualizer.build_agent_step_payload` 仍是可访问属性，`tests/test_simulation_visualizer.py`、`tests/test_rooms.py:424` 按旧路径取不用改。
- **判据**：这条边存在的原因是"记录格式定义在渲染层"，不是"sim 需要渲染"。搬完要能回答：sim 现在只依赖自己定义的记录。

#### 3.1.4 `apps/research_api` 的两个领域函数（消 2 条）

两处都是"HTTP 模块里顺手放了个领域函数"，但需要的东西不同，别硬凑一个目标模块：

| 函数 | 现状问题 | 新家 |
|---|---|---|
| `_load_study`（`research_api.py:582`） | 混了「读 study + `ownership.visible` + `workspaces.visible` + 当前 world 匹配 + `StudyNotFound`」四件事，`community/sources.py` 为了取正文不得不 import 一个 HTTP 模块 | `gaworld/research/study_access.py::load_visible_study(study_id)` |
| `_base_config`（被 `organization_intelligence/common.py:141,163` 用） | "研究跑起来的基线配置"是领域概念，却挂在 API 模块上 | `gaworld/research/base_config.py::base_config()` |

- **做法**：两处都提成公开函数，`research_api` 里的原函数退化成一行转发（保留原异常类型与调用契约）。
- **注意**：`ownership.visible` 读 `accounts.context.USER` 这个 contextvar，必须在调用时读，不能把结果缓存到模块级；`_base_config` 返回的是可变 dict，`org_intel` 已经在 `deepcopy` 后才改，这个习惯要保留。
- **验收**：`pytest tests/test_community_api.py tests/test_research_study.py tests/test_organization_comparison_api.py`。

**P3-1 收尾**：`tests/architecture_baseline.json` 的 `domain_importing_http_layer` 从 11 条删到 4 条（剩 `enterprise/pack`、`cluster/hub`、`human_behavior/service`、`forecast/residents→dossier`）。架构测试的"基线只能缩短"规则会强制你这么删——修好了不删反而失败。

---

### P3-2 import 管线（消 1 条，但最脏的一条）

`gaworld/enterprise/pack.py:41` 从 `apps.import_api` 一次拿走 7 个符号：

```python
from gaworld.apps.import_api import (
    _FAKE_CITY_POOL, _FAKE_NAME_POOL, _hash_to_index,
    _normalise_hukou, normalise_rows, parse_upload, suggest_mapping,
)
```

一个领域包（企业包生成）伸手进 HTTP 模块的**私有**函数和假数据池——这是 11 条里唯一一条同时越过"层"和"私有性"两道线的。

- **做法**：把「上传文件 → 解析成行 → 归一化 → 建议列映射」这一段提到 `gaworld/population/import_pipeline.py`（含 4 个私有辅助与两个假数据池）。`apps/import_api.py` 变成纯端点：解析请求、调管线、包响应；`enterprise/pack.py` 改 import 管线。
- **边界**：只搬纯函数。`import_api` 里与路由注册、请求对象、线程锁交织的部分留在原地——它们确实是 HTTP 的事。
- **验收**：`pytest tests/test_import_api.py tests/test_enterprise_pack.py tests/test_population_permissions.py`，再跑一次批量导入的端到端（`tests/test_import_api.py` 里有上传 → 映射 → 落盘的全链路用例）。
- **风险**：`import_api` 的归一化逻辑有隐式约定（列名大小写、身份证/手机号脱敏顺序在 `pack.py` 的 `DROPPED_FIELDS` 里也有一份）。搬的时候把这两处的字段清单对照一遍，别让"哪些字段会被丢掉"出现第二个真相。

---

### P3-3 居民重建 API（消 1 条，唯一一条 CLI 依赖）

`interview/local.py:72` 的 `import generative_city_sim as sim` 用到了 12 个名字：

```
CSV_PATH  MAP_PATH  CONFIG  load_city_map  load_news_sources  load_news_cache
build_agent  load_agent_memory  seed_vector_db_from_memory  load_agent_goals
_bootstrap_agent_external_rag  _goals_hint
```

一半是 CLI 的模块级常量，所以这不是搬模块能解决的：**缺的是一个公开概念**——"按 id 把一个居民从落盘产物里重建出来"。

- **目标 API**：
  ```python
  from gaworld.worldrun.resident import reconstruct

  agent = reconstruct(agent_id, city=None, memory_dir=None)
  ```
  `city` / `memory_dir` 是可选覆盖；默认从 `gaworld.settings.CONFIG` 与 `gaworld.worlds.paths` 读，不走模块级常量。
- **拆法**：
  1. `build_agent`（`generative_city_sim.py:872`，47 行）搬进 `gaworld/worldrun/resident.py`；它依赖的 `parse_profile`、`load_profile_from_md`、`init_agent_locations` 都已在可 import 的位置，只需搬本体。
  2. `_bootstrap_agent_external_rag`（CLI:1440）同样搬，改名 `bootstrap_external_rag`。
  3. `_goals_hint`（CLI:1602）归 `gaworld/goals.py` 的 `format_hint(agent)`——它跟 `load_agent_goals` 是同一件事的两头。
  4. `interview/local.py` 的 `_sim()` 整个方法消失，改成 `from gaworld.worldrun.resident import reconstruct`。
- **为什么放 `worldrun/`**：那个包已经是"启动、跟踪、重建 run 相关状态"的家（`run.py::launch_subprocess`、`manifest.py`、`history.py`）。居民重建属于同一层。
- **验收**：
  - `pytest tests/test_interview_local_persona.py tests/test_interview_end_to_end.py tests/test_interview_api.py`
  - **门禁自检**：`python -c "import gaworld.worldrun.resident, sys; assert 'generative_city_sim' not in sys.modules"`——只 import 新模块不得拉起 CLI。
  - `tests/line_budget.json` 的 `generative_city_sim.py` 上限同步下调（`build_agent` 47 行 + `bootstrap` 121 行 + `_goals_hint` 5 行，合计约 175 行；低于上限 50 行以上测试就会要求你改）。

---

### P3-4 层要先定：两个「服务 ↔ 领域」反向依赖

这一批是唯一需要**先讨论再动手**的，建议单独 PR，不和前面混。

#### 3.4.1 `cluster/hub.py` ← `apps/distributed_comm_server.DistributedRelayBackend`（消 1 条）

- **事实**：945 行的 `distributed_comm_server.py` 里，`DistributedRelayBackend`（115–756 行）是纯内存 + 落盘的消息/目录状态机，**不含任何 HTTP**；从 757 行的 `DistributedRelayRequestHandler(BaseHTTPRequestHandler)` 开始才是网络层。hub 只需要前者，却只能 import 整个文件。
- **做法**：按类边界切文件——`gaworld/cluster/relay.py` 收 backend 与它的序列化辅助；`apps/distributed_comm_server.py` 只留 server/handler，反过来 import `cluster.relay`。
- **验收**：`pytest tests/test_cluster.py tests/test_distributed_comm.py tests/test_relay_persistence.py`。切完 `apps ↔ cluster` 这对循环应消失（可用 §5 的脚本复查）。

#### 3.4.2 `human_behavior/service.py` ← `gaworld.apps.runs`（消 1 条）

- **事实**：不是 import 一个函数，而是直接读写 `runs` 的模块全局：`_RUNS_LOCK`、`RUN_QUEUE`、`run_state()`、`queue_position()`、`start_managed()`、`foreign_simulator_pid()`、`RunConflict`。它在**别人的锁里改别人的队列**。
- **做法**：给 `runs` 抽一个窄接口（`admit()` / `snapshot()` / `cancel()` / `start_managed()`），`_RUNS_LOCK` 与 `RUN_QUEUE` 收成私有；外部只通过接口说话后，`runs` 才能整体搬去 `gaworld/worldrun/runs.py`（注意它和现有的 `worldrun/run.py::launch_subprocess` 职责重叠，合并时想清楚谁是"排队/准入"、谁是"进程启动"）。
- **先决条件（重要）**：`gaworld/human_behavior/` 目前**整个目录未提交**，`gaworld/apps/runs.py` 也有未提交改动。这批必须等 HBE 落盘后再动，否则两边改动会搅在一起，review 也分不清是谁的。

---

### P3-5 `resident_dossier` / `residents`（消 1 条，改动面最大）

- **现状**：`forecast/residents.py:248` → `apps/resident_dossier.py`（296 行）→ `apps/residents.agent_detail` / `agent_big5`（1,391 行）。`agent_detail` 是聚合器（state + profile + memory + home 拼一起），抽不出单个函数，所以"只搬需要的那两个函数"这条路不存在。
- **选项**：
  - **A（推荐，可延后）**：新包 `gaworld/residents/`，`residents.py` → `store.py`、`resident_dossier.py` → `dossier.py`，`apps/` 下留两个垫片。**28 个 import 方（多数在 `apps/` 内）一行不用改**——这正是 P2 里 `world_paths` 用过的办法（102 个调用点零改动）。
  - **B**：不做，基线里留这 1 条，但要在基线注释里写清"为什么留着"。
- **建议**：先做 P3-1 ~ P3-4，把这 1 条留到最后单独评估。1,687 行搬家在 P3 里收益/风险比最低；如果它一直排在队尾，就说明它其实不痛。

---

## 4. 顺序与依赖

```
P3-1（7 条，零语义变更）
  └─→ P3-2（1 条，最脏，独立 PR）
        └─→ P3-3（1 条，需要新 API，影响行预算）
              └─→ P3-4（2 条，需要先定层，等 HBE 落盘）
                    └─→ P3-5（1 条，可选，改动面最大）
```

为什么这个顺序：

1. **P3-1 先做**，因为它不改变任何行为，一次 PR 就能把债务从 11 降到 4，后面每批都在更小的噪声上做。
2. **P3-2 紧跟**，因为它最脏、最容易被人当成"反正有基线"继续加东西。
3. **P3-3 排第三**，因为它会动 `generative_city_sim.py` 的行预算——先让它落定，避免和别批的预算调整互相冲突。
4. **P3-4 必须等**，理由见 3.4.2 的先决条件。
5. **P3-5 最后**，因为它的收益最低，且不影响别的批次。

---

## 5. 每批的固定验收套路

不管是哪批，交付前都跑这五条（前三条是门禁，后两条是这次改动的针对性检查）：

```bash
# 1. 架构契约：新增违例 / 已修未删 都会失败
python -m pytest tests/test_architecture.py -q

# 2. 行预算（动到 generative_city_sim.py 才需要）
python -m pytest tests/test_line_budget.py -q

# 3. lint 只减不增
python scripts/lint_ratchet.py

# 4. 定向回归：每个任务里列出的测试文件
python -m pytest <该批列的测试文件> -q --basetemp=tmp/p<N>

# 5. 文档链接（改了文档才需要）
python scripts/check_doc_links.py
```

**门禁有效性自检**（一次就够，别每批都做）：往 `gaworld/travel/` 临时塞一行 `from gaworld.apps import visualizer`，架构测试必须失败并点名；删掉后恢复。P2 已经验证过这个手法，P3 如果不再信任门禁，就再验一次。

**复查循环依赖**（P3-1 与 P3-4 之后各跑一次）：

```python
# 包级直接双向循环：统计 gaworld 子包之间 a→b 且 b→a 的对数
import ast, os, collections
edges = collections.defaultdict(set)
for dirpath, dirnames, filenames in os.walk("gaworld"):
    dirnames[:] = [d for d in dirnames if d != "__pycache__"]
    for name in filenames:
        if not name.endswith(".py"):
            continue
        rel = os.path.relpath(os.path.join(dirpath, name), "gaworld")
        pkg = "root" if os.sep not in rel else rel.split(os.sep)[0]
        tree = ast.parse(open(os.path.join(dirpath, name), encoding="utf-8").read())
        for node in ast.walk(tree):
            mods = (
                [a.name for a in node.names] if isinstance(node, ast.Import)
                else [node.module] if isinstance(node, ast.ImportFrom) and node.module and node.level == 0
                else []
            )
            for m in mods:
                if m.startswith("gaworld.") and m.split(".")[1] != pkg:
                    edges[pkg].add(m.split(".")[1])
snap = {k: set(v) for k, v in edges.items()}
pairs = sorted({tuple(sorted((a, b))) for a in snap for b in snap[a] if a in snap.get(b, ()) and a < b})
print(len(pairs), pairs)
```

今天的输出是 12 对，其中 6 对含 `apps`。预期变化：

| 节点 | 双向循环对 | 说明 |
|---|---|---|
| 今天 | 12 | 6 对含 `apps` |
| P3-1 后 | 9 | `apps↔community`、`apps↔research`、`apps↔sim` 消失（三者的 `→apps` 边各只有 1–3 处，全在 P3-1 范围内） |
| P3-4 后 | 7 | `apps↔cluster`、`apps↔human_behavior` 消失 |
| P3-5 后 | 6 | `apps↔forecast` 消失（`forecast/residents` 还有一条指向 `resident_dossier`，所以要等到最后一批） |

**目标是让循环对从"说不清的 12 对"变成"能一条条说清为什么还在的少数几对"，不是清零。**

---

## 6. 明确不做

写下来是为了以后不要重复讨论：

| 事项 | 为什么不做 |
|---|---|
| 合并 tick 与 coarse 的**日记** | tick 走 LLM `generate_daily_diary`，coarse 走确定性 `_fallback_daily_diary`。这是成本取舍，不是漂移。硬合并等于给每个 tick 加一次 LLM 调用。 |
| 合并 `cohort_day` 的群体增量 | 它按队列给每个成员加同一位移，语义与个体结算不同；被实体化的个体已经通过 `fast_forward.digest_agents` 走同一条结算路径。 |
| 把 12 对循环全部消掉 | 有些是真实的双向概念（`memory ↔ world` 的"记忆里的地点"）。目标是可解释，不是形式上的 DAG。 |
| 清理 ruff 存量（上限 1,040 条，当前 937） | `scripts/lint_ratchet.py` 管的是"不许变多"。存量清理是另一条线，掺进来会让 review 无法判断哪条是本次引入的。 |
| 动 `gaworld/human_behavior/` 与 `apps/runs.py` | 工作区未提交 / HBE 进行中。等落盘。 |

---

## 7. 风险与回滚

| 风险 | 触发点 | 应对 |
|---|---|---|
| 垫片让"旧路径"永久存活 | 搬完忘了改调用方 | 垫片文件头写明"新代码请 import 新路径"，并且**只对跨包旧路径留垫片**，包内调用一律改新路径 |
| `sys.modules` 别名打桩失效 | 测试 patch 的是"被调用方查名字的地方" | 搬完先 `grep -rn "patch.*<旧模块>.<符号>" tests/`，逐个核对该模块是否真的查这个名字（P2 两次栽在这） |
| 路由按名字派发找不到模块 | 搬 `research_batches_api` | 垫片保证 `gaworld.apps.<name>` 仍可 import；改完跑一次路由发现断言 |
| 新模块引入新循环 | 抽 API 时把实现留在原处 | 抽完检查新模块的 import：它只能依赖更内层（`core` / `settings` / `llm` / `memory`），不能反向 import 回 `apps` |
| 行预算漂移 | P3-3 搬走 CLI 代码 | 同一 PR 里下调 `tests/line_budget.json` 上限 |

回滚单位是**批次**，不是条目：每批一个 PR，垫片只在批次内引入，撤销整个 PR 即可恢复。不做"半个批次已合入"的中间态。

---

## 8. 附录

### 8.1 当前基线原文

`tests/architecture_baseline.json` 就是"还剩什么"的唯一真相，本文档的 §1 表格是它的可读版。两者不一致时以 JSON 为准，并修本文档。

### 8.2 加一条新契约的流程

1. 在 `tests/test_architecture.py` 写纯 AST 扫描（不引第三方 import 检查器，CI 只装 `requirements-dev.txt`）。
2. 在 `BaselineIntegrityTest.test_every_contract_in_the_baseline_is_known` 的 `expected` 集合里登记契约名，否则拼错一个名字就等于静默关掉一道门禁。
3. 存量违例写进 `tests/architecture_baseline.json`，注释里写清"这条为什么合法"。

### 8.3 相关文档

- [重构方案](REFACTOR_PLAN.md)：诊断、P0–P2 的完整记录与数据
- [`run_simulation` 拆解计划](RUN_SIMULATION_EXTRACTION_PLAN.md)：主循环内部还有哪些段落可拆
- [插件作者指南](PLUGIN_AUTHORING.md)：事件键集与起止日的陷阱（`emit_day_start` / `settle_digest` 的用法）
- [`AGENTS.md`](../../AGENTS.md)：分层规则的权威表述
