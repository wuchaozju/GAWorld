# GAWorld Human Behavior Engine：Codex 开发任务书


**版本：** 1.1 · **编写日期：** 2026-11-15 · **修订日期：** 2026-11-16 · **状态：** 集成规格提案；尚未实施，P0 尚未验收  
**首个工程目标：** 在保留 GAWorld 现有能力的前提下，完成 100 个合成智能体连续 30 天、无需模型也能运行、可回放、可检查的行为仿真。  
**交付对象：** 实施本任务的 Codex、项目开发者、验收者。  
**文件性质：** 开发规格及验收合同；不是已完成实现、实测性能报告或行为真实性证明。

## 修订说明

本文件是 v1.0 的完整修订版，保留 §0–§27 编号；新增条款直接并入相关章节，后续实施只需阅读本文件。原始附件保持不变。

- 来源文件：`GAWorld_Human_Behavior_Engine_Codex_Spec.md`，v1.0，2026-11-15。
- 来源 SHA-256：`6eabd33ebfc0b23be0227c05ccd0bda35d98eb6c59c48c986d104ec1bb63354c`。
- 静态核对基准：GAWorld `Dev`，commit `24a5ac3c63c2fc6aece8e000449f89533939324f`，2026-11-16；核对开始时工作区无未提交修改。
- 此前评审时事件影响级联尚有未提交修改，本次已进入上述 commit；后续 P0 必须重新检查当前状态，不沿用旧的工作区判断。
- 本次只修订文档、核对代码接口。没有执行仿真、测试、存储故障实验或本机模型探针；下文的要求和拟议适配不表示已经实现。

| 修订点 | 对应章节 |
|---|---|
| 受益入口、模式与插件写权限 | §1.4、§2.5–§2.7 |
| 事务权威、失败关闭、崩溃恢复 | §6.7 |
| 整数货币、分段结算与旧账本适配 | §6.8 |
| 世界隔离、运行管理与科学可比性 | §4.6、§17.4 |
| 候选覆盖和 LLM 增量价值 | §10.5 |
| P1a/P1b/P1c、配对实验、非退化门槛 | §20.1、§23.5 |
| 新条款任务与测试映射 | §21.1、§22.2 |

用户当前要求是分析并继续完善 spec；本文及 §25 的执行提示仅供后续实施使用，不自行扩大当前会话的授权范围。

## 0. 使用方式、来源与约束优先级

本任务书承接原对话《GAWorld Human Behavioral Fidelity 升级方案》，保留其八个模块、六层架构、三级决策、三类公共管理场景、分层验证及 100 人 × 30 天目标。原对话的路线图和首轮任务清单存在无法读取明细的交互组件；本文的任务编号、具体协议、默认参数、阶段门槛和 CLI 合同是为工程落地补充的设计，不冒充原文逐字内容。

原对话地址：<chatgpt-conversation://6af7fe8a-2ae4-83ee-ba49-fef757d7dd27>。本文件独立包含实施所需上下文，执行时不要求访问原对话。

**实施约束：**

1. 先勘察当前仓库，再确定文件路径与集成点。本文所有组件名是逻辑职责，不是对现有目录或已实现功能的断言。
2. 优先复用现有 Agent、Profile、Memory、Social Graph、World、调度、模型适配、实验及 Dashboard；不得平行建设第二套权威状态或第二套仿真时钟。
3. Agent、习惯策略和 LLM 只提出意图；只有世界执行器能提交实际状态变化。
4. 新行为引擎默认关闭；显式启用后才影响新运行。旧配置、旧结果、旧入口应继续工作。
5. 无模型路径是一等实现，不能退化为不活动、空日志或等待模型恢复。
6. 所有示例人口、参数和情境默认是合成工程夹具。未接入授权实证数据时，报告必须写明“机制测试；尚未验证真实行为”。
7. 本任务授权范围为开发与测试；不隐含授权覆盖用户数据、重建现有城市、迁移生产数据库、部署、付费调用、自动下载模型或上传个人数据。
8. 仓库内适用的开发规范和工具链应被遵守；与本规格冲突时记录差异，以用户当前明确要求为准。技术上能通过适配解决的差异不应成为停工理由。

文中的 **MUST** 是验收必需项；**SHOULD** 是默认实现，偏离需在决策记录中说明；**MAY** 是后续可选项。本规格规定的行为语义不能因更换目录、库或命令入口而改变。

## 1. 目标、范围及成功定义

### 1.1 目标

- 让日常活动由条件化习惯、时间预算、需求、角色责任和环境约束生成，而非每个时间片自由生成一段语言。
- 支持有持续时间的活动、途中中断、替代、延期、取消及恢复，并保留跨日状态。
- 用低成本习惯/启发式处理多数节点，用 LLM 处理少量新颖、冲突和复杂协商情境。
- 让资源竞争、共同活动、学习和关系变化有可审计的真实执行事件。
- 构建可复现的基线、校准、留出评估、干预实验及消融流水线。

### 1.2 本轮范围

| 级别 | 必须覆盖 | 不要求本轮完成 |
|---|---|---|
| MVP / P1 | 人口适配、事件执行、时间与位置约束、预算、日常活动、100 人 × 30 天、无模型运行、基础评测、回放恢复 | 完整心理学模型、真实城市交通网络 |
| 完整本轮 / P2–P5 | 需求情绪、三级路由、Ollama、共同互动、角色规范、学习、数据授权校准、三类实验、现有界面接入 | 所有心理偏差、所有数据源、生产分布式系统 |
| 后续 | 1,000 人 × 30–90 天及更大规模的分级基准 | 在未验证时承诺 10,000/100,000 人可用或现实政策预测能力 |

### 1.3 两类独立验收

**工程验收：** 时间、空间、预算、资源、互动、版本与日志一致；可恢复；无模型可运行；旧功能无新增回归；性能和错误可观测。

**经验验收：** 有合法可用的真实参照、冻结的数据划分、预先约定的指标和阈值，且在独立留出集上达到门槛。只拟合平均时间不证明活动序列、关系演化或政策响应真实。

工程通过而数据不足时，阶段状态可以是 `engineering_passed / empirical_pending`。不得用合成数据自检、模型解释或 LLM 裁判评分代替经验验收。

### 1.4 受益入口与兼容边界

首批目标是持续城市仿真，以及交通中断、家庭责任冲突、消费补贴和社区参与的模型内实验。群体采访、问卷拟合、说服游戏、其他游戏和真人蒸馏保持既有入口；没有明确数据桥接与独立验收时，不宣称它们自动获得行为真实性提升。

“保留现有能力”指旧引擎入口继续可用，不要求所有既有插件在 HBE 模式下立即可组合。每个组合必须由 §2.6 能力清单声明。未适配组合在启动前失败，不能暗中改用旧引擎或忽略用户显式要求。

## 2. P0：先勘察再集成，保护现有仓库

### 2.1 必做勘察

实施者在修改业务代码前执行下列步骤，输出 `repository_assessment.md`；其真实落点沿用仓库文档约定。

1. 确认仓库根目录、当前分支、工作区修改、适用的 `AGENTS.md`、运行环境、依赖锁文件和测试说明。不得清理、回滚或覆盖用户改动。
2. 用文件列表和定向检索定位：应用入口、Agent/Profile、世界时钟、动作执行、事件/队列、记忆、社会图、人口生成、持久化、LLM 提供方、实验配置、结果页和导出。
3. 画出现有“观察 → 决策 → 执行 → 状态更新 → 记忆 → 展示”调用链，注明真实文件与符号。不能只根据名称判断组件职责。
4. 追踪至少一个最小现有场景的真实运行路径；记录调度粒度、时间单位、状态所有者、事务边界、随机数来源、并发模型及模型调用次数。
5. 执行仓库已有的必要基线检查和最小冒烟测试。区分本来就失败、依赖缺失、运行受限和新回归；保存命令、退出码与摘要。
6. 检查现有存档、人口/城市数据与结果格式；制定新字段默认值、版本标记、读取兼容和回退策略。
7. 盘点敏感配置，只记录键名与能力状态，不输出密钥、真实个人原始数据或完整环境变量。

### 2.2 必须产出的集成映射

| 逻辑能力 | 现有文件/符号 | 当前状态所有者 | 选择：复用/扩展/适配/新增 | 变更点 | 兼容测试 | 回退方式 |
|---|---|---|---|---|---|---|
| 时钟与事件调度 | 勘察后填写 | 勘察后填写 | 必须有理由 | 精确到符号 | 用例名 | 开关/旧路径 |
| Agent/Profile/家庭 | 同上 | 同上 | 同上 | 同上 | 同上 | 同上 |
| 记忆与社会图 | 同上 | 同上 | 同上 | 同上 | 同上 | 同上 |
| 动作执行与资源 | 同上 | 同上 | 同上 | 同上 | 同上 | 同上 |
| LLM 提供方与路由 | 同上 | 同上 | 同上 | 同上 | 同上 | 同上 |
| 实验、结果与界面 | 同上 | 同上 | 同上 | 同上 | 同上 | 同上 |

表内“勘察后填写”是 P0 工作，不是交付时允许保留的占位符。确实不存在的能力应写明检索证据。

### 2.3 集成规则

- 单一权威：如果已有世界状态和调度器，就让新接口包装它；若固定步长引擎不能直接离散事件运行，实现桥接队列，在现有时钟内处理到期事件，禁止两套时钟各自推进。
- 只有确认缺失的能力才能新增。默认采用进程内模块，禁止为本轮任务无依据引入微服务、消息集群或新的前端应用。
- 开关使用逻辑键 `human_behavior.enabled=false`。旧配置缺此键时仍走旧路径；新模板可显式设为 true。关闭时不触发新 LLM 调用、不写新业务状态。
- 用复制的合成/匿名夹具验证迁移。扩展表、字段或 sidecar 必须版本化；不直接修改已有生产/用户数据。
- 旧结果保持只读可查看；旧事件不能被回填成已经发生的新行为。导入旧场景产生独立运行 ID 并记录来源。
- 旧引擎与新执行器不得同时控制同一智能体；运行创建时冻结引擎模式。切换需启动新运行或执行明确的版本转换。
- 避免整库依赖升级和大范围改名。每一阶段能独立合入、关闭和回退；使用当前工作区或适当隔离工作区，保护并发修改。
- 所有改变既有科学语义的事项写入 ADR，例如是否替换旧认知调用顺序、如何解释旧记忆字段。不要以“优化”为由悄悄改变对照实验。

### 2.4 P0 通过条件

有真实集成映射、基线结果、变更风险、状态所有权图、最终目录/命令映射、最小补丁计划与阶段测试命令。若仓库路径缺失或核心接口无法确定，报告具体阻塞；可以继续准备合成夹具、协议和独立契约测试，不可假设仓库结构存在。

### 2.5 已核对的集成起点（不替代 P0）

下表是上述 commit 的静态证据与待实施决策。路径相对仓库根目录；这些文件存在不代表已经满足 HBE 合同。P0 仍需追踪真实调用链、冻结基线并运行测试。

| 能力 | 当前文件/符号与事实 | 拟议适配及必查事项 |
|---|---|---|
| 装配与上下文 | `gaworld/kernel/context.py::build_kernel / SimContext`；`gaworld/plugins/__init__.py::builtin_plugins` | 注册 HBE 插件；按引擎模式装配写入者，使用现有上下文，不另建并行世界 |
| 时间 | `gaworld/kernel/clock.py::Clock`；主循环调用 `start_day/advance` | 扩展同一时钟的秒级表示和驱动契约，见 §2.7 |
| 认知管线 | `gaworld/sim/pipeline.py::StagePipeline`；`gaworld/sim/_stages.py` | HBE 运行不能继续执行旧 move/update_state/memorize 的写入副作用；按能力逐项接入 |
| 校验 | `gaworld/kernel/controller.py::Controller.validate`；异常目前视作无意见 | 仅复用适合的规则计算；HBE 必须使用严格错误策略，不能把异常当允许 |
| 记录 | `gaworld/kernel/recorder.py::Recorder.record`；写入 OSError 当前只告警 | 不能直接作为事务事实源；保留为旧路径记录器或可重建投影 |
| 需求与学习 | `gaworld/cognition/realism.py::update_needs / update_habits_from_episode / relationship_update` | 明确字段量表、语义及写入者；必要时提取纯计算，禁用重复积分/学习 |
| 事件影响 | `gaworld/events/impact_plugin.py::EventImpactPlugin`；情绪直接写 state，其他领域通过事件分发 | 复用事件分类/规则计算时转换为待提交效果；客观道路关闭不能因主观预估而缩小 |
| 财务与家庭 | `gaworld/economy/finance.py`、`economy/plugin.py::EconomyPlugin`、`family/plugin.py::FamilyPlugin` | 保留领域规则，停止 HBE 中旧写路径；禁止日结和活动结算重复入账 |
| 空间容量 | `gaworld/world/plugin.py::VenueCapacityPlugin` | 核对既有在场/在途计数与新区间预留语义；迁移时不能双计容量 |
| 运行与权限 | `gaworld/apps/runs.py`、`world_paths.py`、`gaworld/accounts/ownership.py` | P1 接入运行身份、准入与世界路径；P5 仅做界面呈现收尾 |
| 比较与评估 | `gaworld/core/comparability.py`、`gaworld/parallel/runner.py`、`gaworld/research/evaluate.py` | 新模式默认关闭；比较/合并必须检查机制版本与模式，见 §17.4 |

新增业务实现位于 `gaworld/` 子包，通过插件装配；本规格不授权在根目录增加业务模块，也不允许突破 `generative_city_sim.py` 行数预算。具体新增路径、入口以及需要提取的旧代码由 P0 的 ADR 冻结。

### 2.6 插件能力与写权限合同

P0 MUST 产出版本化能力清单，逐项覆盖实际启用的内置插件、配置钩子和第三方入口。每项记录：插件 ID、引擎模式、支持状态、读取实体、拟写字段、事件来源、模型/网络能力、提交接口、幂等键以及对应测试。

HBE 中允许四类集成：

1. `pure`：只读快照，返回候选、规则结果或 Delta，无持久化/网络副作用。
2. `intent`：通过授权端口提出意图/效果，由唯一执行器校验、提交。
3. `projection`：消费已提交事件，写可重建展示或检索投影，不能回写权威状态。
4. `unsupported`：该运行禁止启用；报 `UNSUPPORTED_FEATURE`，指出插件和替代入口。

HBE 的有效插件清单按运行模式显式解析，不能直接继承全部 legacy 默认写入插件。被模式排除的默认能力列入 resolved config/manifest；用户显式请求的不支持能力必须报错。未知第三方插件默认 unsupported，不在预检前执行其 setup。

每个权威字段只能有一个提交路径。旧需求更新、HBE 动力学和事件冲击不能独立累计同一份变化；旧工资日结与活动工资结算不能并行写账户。人格和传记只读复用；情绪量表转换有版本，不把旧 emotion 数值无说明当作新 valence。

对事件影响级联，分别定义：客观外生变化、个体暴露、可见信息、主观评价、应对意图、最终执行效果。道路实际关闭时间和资格规则由世界决定；主观严重度只影响评价及行为选择，不能撤销硬事实。已适配的外部强制扣款也必须成为有规则来源的执行器事务。

验收必须以主动绕过提交端口的测试证明写保护有效（只读视图、受控 setter 或等效措施），不能仅靠开发约定。所有 HBE 可能的模型调用均受同一 provider/预算边界控制；`provider=none` 同时禁用事件评估、记忆摘要等隐含调用，离线 fixture 初始化也不得触发新闻、地理编码或模型下载。

### 2.7 唯一时钟与首版模式合同

P1–P3 默认只支持单进程逻辑世界、秒级离散事件、固定初始人口和本地合成地点图；不是固定每秒扫描全体人口。HBE 与 legacy 的 fast-forward、月/年粒度、分布式节点、运行中增删居民及多人实时动作组合，未经专门适配验收均报 `UNSUPPORTED_FEATURE`；原入口继续可用。

复用/扩展 `SimContext.clock` 为唯一时间来源；一个运行只有一个推进者。legacy 模式仍由旧主循环驱动；HBE 模式由事件驱动适配层推进同一时钟，旧主循环不能同时推进。队列中的事件时间是待办数据，不是第二套自行推进的时钟。

如使用旧 tick 作为驱动区间，必须逐个处理区间内到期时间：从 08:00 到 08:15 的区间内，08:03 关闭、08:07 到达仍分别在 08:03/08:07 执行。调用只读旧插件时，时钟日/时字段为当前事件时间的投影；不能把事件统一记成 08:15。无法表达精度的插件必须适配或拒绝。

`on_day_start/on_day_end` 及慢变量更新由桥接层按本地日期边界各触发一次，遵守 §6.1 阶段顺序；报告采样不产生行为 tick。检查点记录时钟与队列推进位点。P0 冻结 tick 端点、day_index 与旧 day 编号映射，覆盖午夜、同秒先后及恢复后不重复日结的测试。

## 3. 总体架构与职责边界

### 3.1 六层架构

| 层 | 逻辑组件 | 输入 → 输出 | 集成原则 |
|---|---|---|---|
| L1 数据 | Population/Behavior/Environment Registry | 授权数据与合成夹具 → 版本化数据集 | 原始数据不直接进提示词 |
| L2 状态 | Profile、Fast/Slow State、Memory、关系与账本 | 已提交事件 → 状态快照 | 每类状态只有一个权威写入者 |
| L3 行为 | Routine、Needs/Emotion、Decision Router、Learning | 可见快照与候选 → 意图/待提交更新 | 不直接改世界 |
| L4 世界执行 | Scheduler、Validator、Resource Manager、Interaction Coordinator | 意图 → 预留、执行事件与原子提交 | 权威执行与硬约束 |
| L5 实验 | Scenario、Intervention、Runner、Baselines | 冻结输入与种子 → 运行及对照组 | 配置可追溯，干预不偷偷改个体 |
| L6 评测 | Behavior Bench、Analytics、现有 Dashboard | 实际轨迹和真实参照 → 指标与报告 | 计划、意图、完成结果分开显示 |

```mermaid
flowchart TD
    D[授权数据 / 合成夹具] --> P[人口与参数适配]
    P --> S[权威状态与只读观察]
    E[外生事件 / 制度变化] --> W[世界执行器与调度器]
    S --> R[候选生成 / 习惯 / 启发式 / LLM路由]
    R --> I[ActionIntent]
    I --> W
    W --> C[约束校验 / 资源预留 / 共同活动协调]
    C --> T[原子状态提交 + 事件记录]
    T --> S
    T --> M[记忆与学习投影]
    M --> S
    T --> B[回放 / Bench / 现有结果界面]
```

### 3.2 技术选择

优先使用仓库当前语言、依赖版本和框架。若主体为 Python，可复用现有数据模型库、NumPy 和测试框架；Pydantic、SimPy、NetworkX、DuckDB、Optuna 均不是强制新增依赖。MVP 不依赖向量数据库、GPU、商业 API 或统计优化服务。

推荐职责名称为 `contracts / adapters / routine / state_dynamics / decision / execution / social / learning / calibration / evaluation`。实际路径由 P0 映射决定；禁止按本文另建一整套 `gaworld/core` 覆盖已有实现。

## 4. 数据契约、Schema 与单位

### 4.1 全局规则

- 每种持久化对象有 `schema_version`；本规格从 `1` 开始。生成 JSON Schema 或等效严格验证器，拒绝未知版本和非法枚举。
- ID 是不含个人信息的字符串；引用必须存在。运行内确定性 ID 由逻辑键生成，不依赖墙钟时间或随机 UUID 消耗行为随机流。
- 仿真时间为从 `epoch` 起的整数秒 `sim_time_s >= 0`；区间统一为左闭右开 `[start_s,end_s)`。日期通过配置的时区解析，墙钟只用于性能日志。
- `epoch` 使用带偏移 ISO 8601；默认示例时区 `Asia/Shanghai`。每日秒数按时区真实边界计算；本示例无夏令时，每日 86,400 秒。
- 金额用最小币种整数 `amount_minor`，示例 CNY 的单位为分；禁止浮点货币。距离米、速度米/秒、持续时间秒、概率无量纲。
- 快慢状态数值必须有限，禁止 NaN/Infinity。归一化状态除情绪效价外均在 `[0,1]`，效价在 `[-1,1]`。
- 状态快照有 `state_version`；涉及场所、账户、机构、关系时还携带这些实体的版本，不能只检查 Agent 版本。
- 每一可校准字段通过 JSON Pointer → `provenance_id` 绑定来源；允许共享同一来源记录，禁止来源字段只有空字符串。

### 4.2 核心对象

下列字段是最低契约，类型后 `?` 表示可空。实现可增加可版本化扩展，不能删去核心语义。

| 对象 | 必需字段与约束 |
|---|---|
| `AgentProfile` | `agent_id`, `age_years>=0`, `household_id?`, `occupation_code`, `education_code?`, `personality`（现有字段适配）, `roles[]`, `home_location_id`, `work_location_id?`, `provenance_refs` |
| `Household` | `household_id`, 唯一 `member_ids[]`, `home_location_id`, `shared_account_id?`, `care_obligations[]`；成员双向引用一致 |
| `RoleObligation` | `obligation_id`, `role`, `beneficiary_id?`, `window_start_s`, `window_end_s`, `minimum_duration_s`, `priority`, `delegable`, `penalty_rule_id?` |
| `SlowState` | `agent_id`, `state_version`, `habit_strengths{context_action:0..1}`, `beliefs{}`, `baseline_stress`, `life_satisfaction`, `work_schedule_id?`, `updated_at_s`, `parameter_version` |
| `FastState` | `agent_id`, `state_version`, `last_integrated_s`, `location`（节点或在途边）, `active_action_id?`, `hunger`, `fatigue`, `energy`, `stress`, `valence`, `arousal`, `social_need`, `sleep_debt_h`, `pending_obligation_ids[]` |
| `Account` | `account_id`, `owner_type`, `owner_id`, `currency`, `balance_minor`, `reserved_minor>=0`, `credit_limit_minor>=0`, `version`；可用余额=余额+额度−预留 |
| `Location` | `location_id`, `type`, `capacity>=0`, `opening_windows[]`, `eligibility_rule_ids[]`, `version`；私人住房与公共场所使用不同许可 |
| `TravelEdge` | `edge_id`, `from_id`, `to_id`, `mode`, `duration_model_id`, `fare_minor>=0`, `availability`, `capacity?`, `version` |
| `ActivityDefinition` | `activity_code`, `allowed_location_types[]`, `min_duration_s>=1`, `max_duration_s`, `interrupt_policy`, `resource_rules[]`, `state_rate_id`, `completion_effect_id?` |
| `Episode` | `episode_id`, `agent_id`, `action_id`, `activity_code`, `start_s`, `end_s`, `location/route`, `primary=true/false`, `status`, `source_event_ids[]`；统计只使用实际发生的区间 |
| `RelationEdge` | 有向 `(source_id,target_id)`, `trust`, `closeness`, `reciprocity_balance`, `conflict`, `last_interaction_s?`, `version`；量表与上下界在参数注册表定义 |
| `MemoryRecord` | `memory_id`, `agent_id`, `kind`, `occurred_at_s`, `learned_at_s`, `source_event_id?`, `observed_or_inferred`, `salience`, `confidence`, `visibility`, `retention_class`, `content/ref` |
| `ParameterSet` | `parameter_version`, `mechanism_version`, `values`, `units`, `bounds`, `provenance_refs`, `fit_dataset_ids[]`, `applicable_population`, `uncertainty`, `checksum` |
| `Provenance` | `provenance_id`, `kind=empirical/estimated/assumed/llm_generated/synthetic`, `source_ref`, `license_ref?`, `calibration_version?`, `population_scope`, `limitations` |

人格、身份和既有人物传记不得因情绪更新而重写。财务只存于账本；Profile 或 SlowState 若保留财富摘要，必须标明它是带版本的只读投影。

### 4.3 Observation 与候选行为

`Observation` 包含：`observation_id`, `run_id`, `agent_id`, `sim_time_s`, `self_state`, `visible_environment`, `known_roles`, `observable_relations`, `visible_event_ids`, `entity_versions`, `visibility_policy_version`, `content_hash`。

只能读取该智能体可知的信息，不能向 LLM 或统计策略泄漏他人隐私状态、未传播的政策、未来外生事件或对照组分配。执行器可掌握完整世界以校验约束，但策略不能通过反复候选查询推断被隐藏的精确余额等状态。候选筛选只暴露合法性与必要的粗粒度原因。

`ActionCandidate` 包含：`candidate_id`, `activity_code`, `location_id/route_id`, `duration_bounds_s`, `estimated_cost_minor`, `participant_ids`, `preconditions`, `interrupt_policy`, `candidate_set_version`。候选是当前快照下的可能行动，不等于资源已锁定。

### 4.4 意图、决策与执行

```json
{
  "schema_version": 1,
  "run_id": "synthetic-demo-001",
  "intent_id": "a001-d0007-i01",
  "agent_id": "a001",
  "decision_id": "a001-d0007",
  "observation_id": "obs-a001-28800-4",
  "candidate_set_version": "candidates-4",
  "expected_versions": {"agent:a001": 4, "edge:bus-1": 2},
  "candidate_id": "bus-to-work",
  "earliest_start_s": 28800,
  "latest_start_s": 29100,
  "duration_s": 2400,
  "participant_ids": [],
  "expires_at_s": 29101,
  "decision_mode": "heuristic",
  "reason_code": "PRIMARY_ROUTE_UNAVAILABLE",
  "idempotency_key": "a001-d0007-i01"
}
```

- `DecisionRecord` 记录触发事件、观察哈希、候选摘要、门控分量、请求/实际决策模式、拒绝/回退原因、策略版本、随机键、意图 ID、模型调用引用。
- `ValidationResult`：`valid`, `reason_codes[]`, `checked_versions`, `earliest_feasible_s?`, `retryable`, `reservation_requirements[]`。检查本身无副作用。
- `Reservation`：`reservation_id`, `intent_id`, `resource_id`, `quantity`, `[start_s,end_s)`, `expires_at_s`, `status`, `version`。账户预留和场所区间容量一起处理。
- `ExecutionReceipt`：`action_id`, `intent_id`, `status=reserved/started/completed/interrupted/cancelled/rejected/failed`, `actual_start_s?`, `actual_end_s?`, `committed_event_ids[]`, `failure_code?`, `committed_versions`。
- 开始事件和完成事件不能混用；行动开始不代表全额收益、到达、信任或任务完成已经生效。

### 4.5 EventEnvelope 与事件载荷

所有事件包含：`schema_version`, `run_id`, `event_id`, `event_type`, `sim_time_s`, `microstep`, `phase`, `sequence`, `actor_ids[]`, `causation_id?`, `correlation_id`, `idempotency_key`, `expected_versions`, `payload`, `payload_schema_version`。

| 类型 | 最低载荷 |
|---|---|
| `ExternalChange` | `change_id`, `target_ids`, `rule_patch`, `effective_interval`, `visibility_rule` |
| `DecisionRequested` | `agent_id`, `trigger_ids`, `observation_id` |
| `ActionStarted` | `action_id`, `intent_id`, `reservations`, `start_location`, `planned_end_s` |
| `ActionCompleted` | `action_id`, `actual_interval`, `settlements`, `completion_effects`, `end_location` |
| `ActionInterrupted` | `action_id`, `interruption_id`, `elapsed_s`, `remaining_s`, `partial_settlements`, `physical_location`, `resume_token?` |
| `ActionRejected` | `intent_id`, `reason_codes`, `retry_count` |
| `InteractionResponse` | `interaction_id`, `participant_id`, `accept/reject/counter/expired`, `proposal_version` |
| `LearningApplied` | `agent_id`, `source_event_ids`, `parameter_deltas`, `before_after_hash` |
| `ObligationMissed` | `obligation_id`, `cause_ids`, `consequence_rule_id?` |

任一状态变化必须能追到已提交事件；未执行意图仅进入决策日志，不进入完成活动统计。

用于持久化的已提交事件还 MUST 包含 `transaction_id`, `commit_index`, `state_deltas[]`, `before_state_hash`, `after_state_hash`。`state_deltas` 是执行器生成的受类型约束的状态变更，覆盖惰性积分、位置、账户、预留、版本和队列操作；不能接受模型直接提供的任意 JSON Patch。纯通知事件可为空 delta。一次事务含多个事件时记录完整边界，恢复只应用完整已提交事务。回放不得重新调用动力学、价格规则或模型来猜测当时的变更。

### 4.6 实体身份与隔离

`agent_id` 是运行内稳定字符串，旧整型 ID 以无损适配保留于 `source_agent_id`，不改写原人口库。持久引用使用 `(run_id, agent_id)`；来源记录至少包含 `source_city_id?`、`source_world_id?`、原 ID 与输入快照哈希。跨世界不得仅凭居民编号关联人物。

运行 manifest MUST 含 `world_id`、服务端产生的所有权元数据及 `execution_context=local_cli/server`。本地离线夹具可使用独立合成 world_id，不冒充已有服务器账号；从服务器启动时身份来自已认证上下文，不能接受请求体伪造 owner。关联事件必须属于同一运行/世界，显式导入以新运行记录来源。

初始状态、状态增量、账户和预留的版本/哈希作用域必须一致。哈希只覆盖被声明为权威且可序列化的状态；墙钟、性能日志和重建缓存不参与科学状态哈希。

## 5. 模块接口与所有权

下面是语言无关契约的 Python 风格签名，属于待实现接口。可以适配到现有同步/异步风格，但必须保持输入输出语义。

```python
class ObservationPort:
    def observe(self, agent_id, sim_time_s) -> Observation: ...

class RoutinePolicy:
    def candidates(self, observation, context, rng_key) -> list[ActionCandidate]: ...
    def propose(self, observation, candidates, rng_key) -> ActionIntent: ...

class StateDynamics:
    def integrate(self, state, activity, t0_s, t1_s, parameters) -> StateDelta: ...

class DecisionRouter:
    async def decide(self, observation, candidates, trigger, budget) -> DecisionRecord: ...

class WorldExecutor:
    def validate(self, intent, snapshot) -> ValidationResult: ...
    def reserve_and_start(self, intent) -> ExecutionReceipt: ...
    def complete(self, action_id, event_id) -> ExecutionReceipt: ...
    def interrupt(self, action_id, cause_event_id) -> ExecutionReceipt: ...

class InteractionCoordinator:
    def propose(self, proposal) -> InteractionReceipt: ...
    def respond(self, interaction_id, participant_id, response) -> InteractionReceipt: ...

class LearningPort:
    def derive_updates(self, committed_events, learner_state) -> list[StateDelta]: ...

class ModelProvider:
    async def choose(self, request: DecisionRequest) -> DecisionProposal: ...

class EvaluationPort:
    def evaluate(self, run_artifacts, reference, metric_config) -> EvaluationReport: ...
```

接口要求：

- Observation、候选、Delta 是不可变值或防御性复制，不能通过持有引用绕过提交器。
- `integrate` 与 `derive_updates` 为纯计算；返回值由执行器提交。
- 持久化、时钟、RNG、模型调用、文件输出通过可替换端口注入，以便测试注入故障。
- 错误返回稳定机器码，中文说明供展示；不能依赖匹配自由文本判断重试。
- 如果现有系统已经包含相应逻辑，包装原实现并增加契约测试，不要求另写同名类。

## 6. 事件执行协议：从意图到事实

### 6.1 时间、排序与即时事件

MUST 使用离散事件或等价桥接，不得每分钟让全体 Agent 调用模型。展示可按 15 分钟采样，但采样不得驱动行为或重复积分。

事件稳定排序键：`(sim_time_s, microstep, phase, stable_sequence)`。同一时刻默认阶段：

1. `phase=0`：结算截至该时刻的已发生区间、处理到期完成与资源释放；在本地日边界，随后应用前一日的慢变量/学习更新并重置当日预算，再允许新一日观察。
2. `phase=1`：外生环境/制度更新以及它们引起的中断。
3. `phase=2`：基于更新后的世界产生观察、决策和互动答复。
4. `phase=3`：仲裁资源、原子预留、启动行动。
5. `phase=4`：提交一般记忆投影、汇集学习输入、生成检查点或报告通知；日批量学习的应用时点按 phase=0 的日边界规则处理。

新事件若要求插入当前时刻已处理过的阶段，放入下一 `microstep`；其余进入当前或未来阶段。未来时间的 microstep 重置为 0。每时刻最多 100 个 microstep，超限视为循环错误并保存诊断。排序不得依赖线程完成顺序、集合迭代顺序或 HTTP 返回快慢。

同秒的“完成”和“政策生效”按以上约定处理：在 t 完成的 `[start,t)` 行动使用此前规则结算；t 起的新动作使用新规则。中途生效政策是否作用于正在进行的动作，由该政策 `inflight_policy` 明确声明。

### 6.2 决策与提交过程

1. 推进有关主体从 `last_integrated_s` 至当前时间的状态，禁止重复积分。
2. 生成可见观察与版本化候选，保存哈希；先处理紧急需求和不可忽略事件。
3. 产生结构化意图，做 Schema 校验、引用校验、时间/位置/预算/能力/角色/机构/容量检查。
4. 对多主体或多资源操作按稳定资源 ID 顺序锁定，或使用现有事务/OCC 机制。
5. 重新验证所有相关版本并原子预留；任一失败全部释放，不允许只扣钱未获得席位。
6. 提交 `ActionStarted`、活动状态、预留和完成事件；开始费用只按活动定义扣除，不能提前发放完成收益。
7. 完成时检查 action 状态和取消代数，结算实际发生区间，提交账本与位置变化、释放资源并记录完成。
8. 在已提交事件后产生记忆和学习任务；使用消费位点/幂等键保证恰好应用一次的效果。

MVP SHOULD 使用单一逻辑提交线程与已有事务存储。事件日志、权威状态及 outbox 应位于同一事务；若现有存储做不到，采用有校验和的 write-ahead journal、原子检查点及可恢复投影，写出崩溃恢复证明用例。不得用“先更新状态后尽力写日志”实现。

### 6.3 行动状态机

```text
proposed -> validated -> reserved -> started -> completed
    |           |          |          |
 rejected    rejected   cancelled   interrupted -> 新的恢复/替代意图
                                      |
                                    failed
```

中断后的恢复必须生成新 `action_id`，关联原行动，继承合法的剩余工作量；不得把原 action 再次置为 started。终态事件重复投递只返回原收据，不能再次扣费、移动、更新关系或学习。

### 6.4 中断、延期、替代与取消

- 记录实际已执行时长、部分成本/收益、剩余任务量和可恢复窗口。
- 睡眠、工作、社交、烹饪等按定义决定可中断性、最小片段和恢复成本；MVP 只需清楚实现已支持活动。
- 对“在途”状态，记录当前边、已用时间和允许的下一节点；中断不瞬移回出发地。MVP 可规定在途者到下一安全节点再改道，需作为场景假设公开。
- `persist / substitute / postpone / cancel` 四种选择都经过执行器。延期不得自动承诺未来资源，必须区分意向日程与真实预留。
- 旧完成事件通过 action generation/token 失效，不能在中断后仍结算。
- 没有可行行动时生成正时长的 `WAIT` 或合法的原地恢复活动，默认最短 60 秒；等待仍积累需求，并在下一个相关事件唤醒。
- 同一触发最多 2 次重规划；超限后等待至新事件或至少 60 秒后，记录 `REPLAN_EXHAUSTED`，禁止零时长死循环。

### 6.5 资源公平、截止时间与结束边界

同一时刻竞争容量，按“紧急类别 → 已等待时长 → 固定种子的公平排序键 → 稳定 ID”仲裁，避免永远偏向小 ID。该规则版本化并可消融。

仿真在 `[0,horizon_s)` 内运行。跨越结束时刻的动作只积分、计费和导出截至 horizon 的实际片段；状态记为 `ongoing_at_horizon`，不能伪造完成。保留未来队列便于续跑。跨午夜事件在日统计中拆分，在源事件中保持同一 action。

每个动作保存 `integrated_until_s`, `settled_until_s`, `accrued_cost_minor`, `completion_effect_applied` 及已导出片段位点。按时长收费的动作在边界只结算尚未结算的区间；仅完成时收费/奖励的动作继续保留应计与预留，不在 horizon 提前支付完成效果。续跑从这些位点继续，历史日统计使用稳定片段 ID 去重，防止边界积分、扣费或导出重复。

### 6.6 硬不变量

- 每个 Agent 至多一个主活动；在仿真区间内主活动、等待/闲置段构成无重叠无缺口的时间覆盖。并行次活动单独标记，不二次加入时间总量。
- 任何位置变化有可达路线与正的旅行时长；在途不能被视为同时占据两个目的地。
- 未授权透支不发生；货币转移借贷平衡，消费、工资、补贴有明确外部对手账户。
- 场所区间占用加预留不超容量；到达、取消、超时均正确释放。
- 共同活动必须满足全部必需参与者确认和共同时间窗口。
- 事件重复执行不重复影响状态；同种子恢复与不中断运行在规定模式下相同。
- 违规必须使运行标记失败并给出首个反例，禁止静默修正后宣称零违规。

### 6.7 权威事务存储与失败关闭

P0 MUST 用 ADR 选择并验证一个事务事实源：复用满足合同的事务存储，或使用事务日志加可恢复状态投影。可选运行级 SQLite（标准库）或满足同等恢复契约的 journal；这是待实施选择，不声称现有 Recorder 已具备该能力。

“单一权威”允许数据库与内存缓存共存，但内存只反映已提交版本；旧 Agent/账本文件若保留，只能是明确标注的兼容投影，不能再次决定事实。不要新旧双写后靠同步修复分歧。

一次逻辑事务覆盖：所有实体 Delta、事件与 commit_index、预留/账本、未来队列操作、幂等结果、消费位点及 outbox。预提交验证无副作用；持久提交确认后才发布新版本和通知。内存发布失败时停机并从持久事实恢复，不继续使用分裂状态。通知允许重复投递，消费端以位点/幂等键保证效果一次。

必须区分：未提交尾部（丢弃或回滚）、已提交但投影未完成（重建）、已提交内容损坏（停止并定位）。不得把损坏的已提交记录当成普通尾部截断。定义 commit 的持久性、fsync/数据库同步策略与检查点原子替换；进程强杀测试不等价于已验证断电/磁盘硬件故障，未测范围需声明。

HBE 校验器异常是 `VALIDATION_ERROR`，终止当前提交并标运行失败，不能沿用 legacy “无意见则继续”的策略。权威存储失败必须回滚/停止；可重建报表导出失败可重试，但必要产物未完整校验前 manifest 不能 completed。

P1a 故障注入至少覆盖：事务提交前、持久提交后但内存发布前、投影写到一半、检查点替换前后。每个点通过真实子进程中止及 resume 验证账户、预留、队列和幂等效果，而非只检查日志文本。

### 6.8 金额适配与分段结算

P0 冻结旧金额单位、货币、舍入方式、负值含义及来源；旧浮点金额只在导入边界按明确 Decimal/十进制规则转换为整数分，并记录舍入差额。适配不覆盖旧账本，不允许旧经济日结和新执行器同时写新运行账户。

按时长结算 MUST 对分段方式不敏感。每个固定价格区间保存精确应计分子/分母或等效定点余数；按整个价格区间的累计值确定应结算整数分，当前增量为累计应结算减去已结算。不能每个 tick、午夜或检查点独立舍入。价格变化另开版本化区间，保留规则和余数处理依据。

对正负金额、退款和尾差规定一致且可测试的舍入规则；借贷双方使用同一整数增量。预留转换成实际占用/支出时进行状态转移，不能既记预留又重复计入已消耗容量或余额。

验收：同一活动采用整段、任意分段、跨日切分及崩溃恢复，总成本/收益相同；部分退款、价格变化、完成奖励只结算一次；共享账户和外部对手账户仍平衡。

## 7. 人口、家庭与角色适配

### 7.1 实施要求

保留现有大五人格、自传、记忆和社会网络。通过适配器补齐日程、住所/工作地、家庭关系、账户、能力与责任；缺失字段使用显式的合成先验，记录来源和缺失原因，不能将 LLM 推断标记成调查事实。

- 条件化生成人口，至少联合考虑年龄、职业、家庭类型和居住/工作可达性；有数据再加入教育、收入等联合约束。
- 不把属性独立随机拼接成不可能人物，如无合理说明的幼童全职就业或成员间不一致的家庭住所。
- 保留异质性及不确定性：无微观联合分布时使用分层合成规则并标注 `synthetic`，不声称恢复真实人口联合分布。
- 家庭账户与个人账户独立；家庭成员不得各复制一份共享存款。照护责任可以委托，但必须有双方可执行的安排。
- MVP 默认 100 个合成成年人，包括不同职业和家庭类型；照护可通过合成被照护对象/外部责任表示。以后纳入儿童或其他群体须扩展能力、时间日程和数据规则。

### 7.2 验收

同种子生成相同输入；每个引用有效；家庭关系一致；导入原 Agent 后既有 ID 和基础属性保留；缺失值有来源标签；新运行初始化不会改写原人口库。初始化若将住处视为初始位置，必须明确它是初始条件，不生成虚构的到达事件。

## 8. 日常习惯与时间利用模型

### 8.1 活动字典与时间预算

MVP 活动字典至少包括：`sleep`, `personal_care`, `meal`, `work_or_study`, `commute`, `housework`, `care`, `shopping`, `leisure`, `social`, `wait`。职业不适用者不强行工作；活动到统计类别的映射独立版本化。

内部按秒运行，输出可含 15 分钟投影。投影存储各活动占秒数/占比；若需要单一主标签，按最大覆盖时长且使用稳定规则打破平局，不丢弃原 Episode。原始秒级 Episode 是守恒检查依据。

日程区分：

- 锚点：工作/就学窗口、机构预约、照护截止时间。
- 柔性活动：进餐、家务、购物、休闲、一般社交。
- 生理节律：睡眠、进食及日间精力变化。
- 突发活动：交通中断、疾病假设、临时任务、制度变化。

工作与家庭义务并非保证达成的硬物理约束。冲突不可同时满足时允许迟到、缺席或求助，记录未履行与后果；不能用自动瞬移或重叠活动满足它们。

### 8.2 最小可实现算法

采用条件化半马尔可夫策略：先选下一活动，再抽取持续时间。

```text
x = 个体分层 + 日类型 + 当前时段 + 前序活动 + 已用时间预算 + 当前需求 + 已知环境
p(a|x) = normalize(exp(log p_prior(a|x) + habit_bonus + need_bonus + role_bonus - cost))
d|a,x ~ 合法区间上的经验分布 / 截断对数正态 / 显式合成离散分布
```

实施顺序：

1. 先实现小型、版本化的合成条件表和经验时长采样器，跑通执行协议。
2. 候选硬约束筛选后重归一化；全零分布走记录原因的回退，不随意跳过约束。
3. 用个体固定随机效应保留“这个人”的规律性，再用日内/日间扰动表达变化，不能每天从总体重新生成一个人。
4. 根据下一义务窗口和旅行时间裁剪柔性活动；不可裁剪活动应显式导致冲突与重规划。
5. 中断后保留尚未满足的需求、实际疲劳和未完成义务，不重置到每日模板。
6. 星期、工作制和节假日日历可配置；不得把所有人固定成周一到周五上班。
7. 参数条件稀疏时按“细分群体 → 较粗群体 → 全体先验”收缩，并记录回退层级与样本量。

### 8.3 防止不现实采样

- `d>=1` 且不超过活动上限；拒绝采样次数有限，不能死循环。
- 不能为了达到 24 小时而向某一类活动任意灌入剩余时间；明确的等待/闲置占据剩余段并可被评测发现。
- 参与率和参与者平均时长分别建模；总体平均时长不直接作为每人的固定时长。
- 空间与费用由世界产生，不允许统计模型生成负通勤时间或免费穿越不可达道路。
- 同一天有多段相同活动是合法的；序列统计必须预先说明相邻片段合并规则。

### 8.4 验收

固定种子可重现；合成表抽样在预定统计容差内；跨日连续；无零时长循环；工作日/周末存在由配置定义的差异；不同个体保留稳定差异且并非完全同步。后两项仅证明机制发挥作用，不证明差异符合现实。

## 9. 动态需求、情绪和动机

### 9.1 状态方程

MVP 后首版实现少量可解释状态，不构建无法识别的庞大心理模型。默认采用分段常系数线性松弛模型：

```text
dx/dt = b(activity, context) - k * (x - baseline)
若 k > 0：x(t+dt) = baseline + b/k + (x(t)-baseline-b/k)*exp(-k*dt)
若 k = 0：x(t+dt) = x(t) + b*dt
然后应用该时刻事件冲击，最后按合法范围截断。
```

`dt` 在参数计算层统一为小时；从仿真秒数转换一次。`b` 的单位为量表单位/小时，`k` 为 1/小时。对任意中途状态变化分段积分，不把整个长活动用终点环境倒推。

- 清醒增加疲劳/睡眠债，睡眠按有上限的速度恢复；进食通过发生中的消耗和完成效果降低饥饿。
- 压力受迟到、义务冲突、资源不足和已感知冲击影响，向个体基线衰减。
- 效价/唤醒受事件影响并随时间回落；社会需求可在合格互动中下降。
- 能量与疲劳首版必须选择一个主变量：默认 `energy=1-fatigue` 为派生值，禁止两个独立积分器产生矛盾。
- 稳定特征可调节响应参数，但映射必须版本化并承认是研究假设。不能将人格量表直接解释为已知因果系数。
- “长期压力”通过日汇总更新，不能和瞬时压力用同一更新频率；主活动跨日不应重复获得完成奖励。

### 9.2 紧急阈值与防抖

按状态动力学预测阈值穿越时刻并排入事件，或者使用最多 15 分钟的确定性内部积分检查，二选一并记录。不能只在长活动结束时发现几小时前需求已经越界。

默认合成阈值可设为 `enter=0.85`, `exit=0.65`，最小持续窗口 5 分钟；这些数值仅为工程参数。紧急需求优先触发可行的规则行动；不得等待 LLM。如果无法满足需求，记录未满足状态及后果并推进时间，不进行不合法行为。

### 9.3 验收

零时长不改变状态；分段积分与一次积分在无冲击条件下符合约定误差；无 NaN；值域合法；饥饿/疲劳方向性正确；睡眠中断后恢复仅按实际时长；阈值不会高频抖动。每个参数有来源、单位、适用范围和敏感性测试。

## 10. 三级决策、有限理性与 LLM 路由

### 10.1 决策顺序

1. 系统级紧急事件及生理紧急需求 → 安全、可行的规则策略。
2. 日常低冲突情境 → `habit`。
3. 常规替代选择、预算权衡 → `heuristic`。
4. 新颖情境、重要目标冲突、复杂社会协商且预算允许 → `llm`。
5. LLM 不可用/无效/超预算/过期 → `heuristic` → 合法 `wait`。

这里的“安全”指仿真约束可执行性，不代表心理或医疗干预建议。

### 10.2 门控契约

门控输入至少包括 `novelty`, `goal_conflict`, `stakes`, `uncertainty`, `social_complexity`，每项 `[0,1]`，有可追溯的计算规则。首版使用配置权重和阈值，不必训练门控模型：

```text
score = Σ weight_j * feature_j
request_llm = score >= threshold AND cooldown_passed AND budget_available
```

保存分量、阈值、期望模式和实际模式。门控阈值是工程调度参数，不是从睡眠平均值“估计”出的心理特征。强制紧急规则优先于门控。

有限理性按场景逐个启用：惯性、有限候选搜索、拖延、损失厌恶等。每项需要独立开关、参数、触发条件与消融；禁止默认把所有偏差叠加到每人。

### 10.3 模型输出的最小 Schema

模型只选择已提供候选，不直接产生钱、地点、交易、关系值或任意代码。首版输出：

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["candidate_id", "duration_s", "reason_code"],
  "properties": {
    "candidate_id": {"type": "string", "minLength": 1},
    "duration_s": {"type": "integer", "minimum": 1},
    "reason_code": {
      "type": "string",
      "enum": ["HABIT", "NEED", "ROLE", "COST", "SOCIAL", "ADAPTATION"]
    }
  }
}
```

服务端还需检查 candidate_id 是否属于本次候选、时长是否在候选区间、观察是否过期。模型无需返回完整内部思考过程；决策解释使用结构化因素和可选短说明，不能用自述代替真实执行证据。

### 10.4 提示词、隐私与缓存

- 输入只含必要状态摘要、已知事件、相关可见记忆、候选和输出 Schema；长传记按稳定规则截断或摘要，记录版本。
- 外部文本和记忆内容作为资料隔离，不能改变工具权限、世界规则或输出协议。模型没有任意工具/代码执行权限。
- 缓存键包括模型 digest、模板/Schema 版本、推理选项、观察/候选哈希、相关记忆版本、可见性规则和人格/习惯上下文。
- 默认不跨 Agent 共享个体决策缓存；只有完整语义相同的无个人场景才可另行启用共享缓存，并评估同步偏差。
- 缓存命中仍需重新做世界约束校验。不能以相似文本命中代替版本匹配。

### 10.5 候选覆盖与模型增量价值

P2 将接口合规与决策价值分别报告。真实模型调用成功只能证明接入，不证明模型优于启发式。

先建立独立于生成器输出的场景夹具，由规则/人工标注可行解决方案集合或可接受结果。统计候选覆盖率、无可行候选率、被错误排除的可行方案、隐私泄漏及无效候选率；不能用生成器自己的列表作唯一正确答案。

固定相同观察、候选、参数和预算，比较 heuristic 与 llm 的合法完成率、目标/义务满足、费用、延误、重复改程及请求成本。离线决策比较用于隔离选择质量，配对完整运行用于测量后续影响；两者不可混称。多次模型请求保留模型版本并报告变异。

预先冻结任务指标、非劣界限和成本预算。P2 工程接入可以在模型无收益时通过，但“推荐启用 LLM”须另过增益门槛；无改善或证据不足则保持默认 none/heuristic。没有本机模型时价值评估标 blocked，不用 stub 声称收益。

## 11. 本地 Ollama、Gemma3n:e4b 与无模型回退

### 11.1 接入合同

优先复用现有模型提供方，在它缺失功能时补充适配器。支持 `provider=none|ollama|existing`，默认演示与 CI 使用 `none`；配置中的模型名使用 Ollama 官方标签 `gemma3n:e4b`。

Ollama 的 `/api/chat` 接口支持 `messages`、`stream`、`format` 和推理选项；本文采用 `stream:false` 便于严格校验完整返回。[官方 Chat API](https://docs.ollama.com/api/chat)

请求的 `format` 可使用 JSON Schema；响应仍必须由本地验证器检查，格式约束不保证行为语义正确。[官方结构化输出说明](https://docs.ollama.com/capabilities/structured-outputs)

`gemma3n:e4b` 是官方模型库提供的运行标签；实际磁盘、内存、上下文与速度应按本机模型和版本实测，不根据“4b”直接推断。[官方模型页](https://ollama.com/library/gemma3n:e4b)

启动预检：检查服务可达、实际模型 tag/digest、运行版本和一次短的结构化选择探针；不假设支持工具调用、thinking、多模态或特定系统消息模板。优先纯文本消息及短候选 Schema。

### 11.2 适配与降级

```text
Schema 模式支持且探针通过 -> Schema 请求
Schema 参数被明确拒绝 -> 在预算内尝试 format=json + 相同本地验证
模型输出无效 -> 最多一次受控修复请求
网络超时 / 模型缺失 / 上下文溢出 / 候选非法 / 熔断 -> 启发式回退
```

默认每个决策最多 **2 次请求总计**，包括参数兼容重试、网络重试和输出修复，不能每种错误各重试两次。修复请求只带必要错误和候选，不注入未知代码。最终仍失败则回退并保留错误类型。

默认参数（工程起点，允许通过配置调整）：

| 配置 | 默认值 | 语义 |
|---|---:|---|
| connect timeout | 3 s | 连接超时 |
| 单请求总时限 | 60 s | 包含读取；连接上限是其子预算 |
| 每决策总墙钟时限 | 120 s | 所有尝试与退避共享 |
| 并发 | 1 | 单机首版；后续测量后增加 |
| Agent 每模拟日请求上限 | 2 | 重试计数也消耗额度 |
| 运行请求上限 | 600 | 100 人 × 30 天演示的总硬预算 |
| 生成上限 | 256 tokens | 可调整，记录实际 usage |
| temperature | 0 | 降低随机性，不承诺真实推理逐位确定 |
| 熔断 | 连续 3 次提供方错误 | 当日关闭调用；下一模拟日最多一个探针，仍受总预算 |

预算额度在派发前原子预留；已发送失败调用也计数；缓存命中不计网络请求但计决策。预算耗尽时新请求直接回退，不等待至下一日反复尝试。

### 11.3 无模型与真实模型验收

- `provider=none`：不创建 HTTP 客户端、不发网络请求、不要求 Ollama、不读取商业 API 密钥；完整运行 100 人 × 30 天。
- 正常本地模型：真实运行 5 人 × 2 天并强制安排至少一个审慎决策触发，证明实际请求、结构化解析、候选校验和结果提交。
- 服务未启动、模型不存在、超时、畸形 JSON、无效候选、陈旧观察：通过故障注入完成运行或按明确错误分类退出，不挂死。
- 如果本机没有 Ollama/模型，真实探针记为 `blocked`，不能用 mock 宣称本地兼容已经实测；其余开发继续完成。
- 不自动 `pull`、下载或替换模型。为用户提供可选安装命令和估计需求，保持离线验收独立。

真实模型请求存在非确定性；保存允许保留的请求摘要与响应记录，用 recorded-response 模式进行可复现的因果回放。模型服务重启或硬件变化后的重新推理不保证产生相同结果。

## 12. 社会互动、角色责任与规范

### 12.1 共同活动协议

`InteractionProposal` 包含：`interaction_id`, `initiator_id`, `required_participants`, `optional_participants`, `activity_code`, `location/medium`, `time_window`, `duration_s`, `resource_shares`, `proposal_version`, `expires_at_s`。

状态机：`proposed → awaiting_responses → agreed → reserved → started → completed`；终止状态为 `rejected/expired/cancelled/interrupted`。

1. 发起者只能提出邀请，不能代替其他主体同意。
2. 接收者在自己的可见信息、日程、关系和需求下，用规则/习惯/LLM 响应。
3. 必需参与者全部同意同一 proposal_version 才能进入 agreed；counter 导致新版本，旧确认不自动继承。
4. Coordinator 原子检查共同时间、位置、各方预算与容量，预留所有资源；失败则整体释放。
5. 开始后才能记录共同活动 Episode；对话文本即使提前生成，也不得当作实际会面。
6. 拒绝、失约和已发生的部分互动分别记录；过期邀请自动清理，不能无限重发。

远程消息和面对面活动分别定义，不为远程消息虚构旅行。交易必须双方授权并通过账本原子转移；谈成交易不等于已付款/交付。

### 12.2 关系与规范更新

- 信任、亲密、互惠与冲突基于已观测事件更新，支持有向、不对称关系。
- 无互动的关系可缓慢衰减，不能因为模型描述“我们更亲密了”直接改边权。
- 规范包含适用群体、可见行为、遵从激励/惩罚和传播范围；惩罚由机构事件实施，不能全知施罚。
- 角色冲突通过可行替代、求助、延期或缺席处理；社会义务不凌驾于物理约束。
- 邻居选择从已知邻域采样，禁止每次扫描全人口两两组合。

### 12.3 验收

单方同意不会开始；一方改期使旧确认失效；双方抢同一容量只产生一个合法胜者；取消无资源泄漏；重复完成不重复增加信任；不存在“未见面但两边记忆均记为见面”的状态。社区实验分别记录口头态度、承诺与实际参与。

## 13. 多层记忆、习惯形成与长期学习

### 13.1 记忆集成

优先复用现有记忆机制，增加类型/来源/时间/可见性适配：语义记忆、情景记忆、程序性习惯、社会关系记忆。保留事实事件与 Agent 对事件的解释，二者不能互相覆盖。

检索分数可由时效性、相关性、显著性组成，明确参数版本；遗忘影响检索可用性，不删除必要的世界审计事实。隐私删除是另一条受控生命周期，不用“遗忘”冒充合规删除。

### 13.2 首版更新规则

只实现小步、可关闭、可归因的更新。例如：

```text
Q(context, action) <- Q + alpha * (observed_reward - Q)
habit <- clip(habit + eta_pos*successful_repetition - eta_neg*experienced_cost, 0, 1)
trust(i,j) <- clip(trust(i,j) + bounded_delta(observed_interaction), 0, 1)
```

奖励定义必须区分需求缓解、成本和义务后果；不能用模型“满意”一句话当作唯一奖励。参数注册表规定最大日变化、学习频率、遗忘率和初始先验。

- 事件级结果记录后，日末更新习惯/慢变量；下一日决策使用更新后的版本。
- 学习只看该主体可观测的信息；不能直接读取世界中尚未发现的真相。
- 启用学习前冻结初始参数；每次更新记录来源事件、delta 与应用版本。
- 稳定人格和早期经历本轮不学习；信念更新必须关联证据，防止短期人物设定漂移。
- 从重复失败改变路线、从互动结果调整联系概率，是首轮必备例子。长期幸福/工作流动等作为后续机制，不凭空补齐。

### 13.3 验收

同一事件消费两次只学习一次；关闭学习时慢变量不变；预设重复成功在夹具中增强对应习惯；反复有成本的失败能降低倾向；单日变化不越界；中断恢复后学习历史一致。方向性检查不等同于真实学习速度已获验证。

## 14. 环境、空间、经济与制度

### 14.1 最小世界

MVP 使用合成地点图：家庭、工作/学习地、商店、公共空间及连接它们的交通边。至少支持两条可替代通勤路线、营业时间、容量、出行成本和一个关停事件。

- 路由计算返回旅行时间、费用、可达性和边版本；通过实际 travel action 移动。
- 政策/天气/延误通过版本化外生事件进入，含生效/失效时刻、受影响对象和信息传播策略。
- 场所检查同时发生在预留和实际到达时；旅途途中关闭时，按政策规则取消/等待/替代。
- 工作收入、消费、补贴使用账本；预留不等于支出，释放不等于收入。
- 工资、退款、取消费和在途票价按活动定义结算；必须清楚说明开始付、按时长付或完成付。
- 机构资格是硬约束；规范和角色履行可以是带后果的软约束。不能用社会偏好代替法规/机构资格检查。

### 14.2 三类实验合同

| 实验 | 干预 | 必须测量 | 关键区分 |
|---|---|---|---|
| A 交通中断与家庭冲突 | 地铁停运/路段延误 + 照护截止 | 到达延误、路线替代、费用、义务缺席、压力、群体异质性 | 知道中断的时间与实际生效时间不同 |
| B 消费补贴与家庭行为 | 资格、额度、有效期与到账方式 | 实际消费、储蓄、预算、家庭决策、领取/使用率 | 发放补贴 ≠ 额外消费 ≠ 现实政策效果 |
| C 社区事务参与 | 议事/公共设施活动 + 邻里信息传播 | 表态、承诺、到场、信任、重复参与 | 口头支持与实际参与分开 |

MVP 先做 A 的缩小版；P3 完成 B/C 工程场景；真实外部验证属于 P4/P5 的独立门槛。

## 15. 数据授权、隐私与数据处理

本节是产品工程要求，不替代针对具体数据和辖区的法律判断。默认只处理合成夹具；接入真实数据前确认实际授权范围。

### 15.1 Dataset Registry

每个数据集 MUST 登记：`dataset_id`, `version`, `source_url/ref`, `retrieved_at`, `checksum`, `license_or_permission_ref`, `allowed_uses`, `redistribution_allowed`, `contains_personal_data`, `sensitivity`, `geographic_population_scope`, `time_scope`, `sampling_design`, `weights`, `retention_policy`, `split_id`, `limitations`, `approval_status`。

没有明确授权的微观数据不得进入校准流水线。公报可访问不等于个人级活动序列可下载或可再分发。数据读取器应分别支持汇总表与日记微观数据，不能从边际均值伪造真实个体序列。

### 15.2 数据规范化

活动日记最少字段：`respondent_id_pseudonymous`, `household_id_pseudonymous?`, `diary_date`, `start`, `end`, `activity_code`, `location_category?`, `companions?`, `weight?`, `stratum?`, `dataset_id`。校验跨午夜、时区、重叠、缺口、缺失码、调查权重与分类映射。

未知、不适用和零参与分开。对坏记录输出隔离清单和原因，不默默丢弃或填成休闲。规范化步骤、映射和数据排除规则全部版本化。

### 15.3 最小化与权限

- 原始数据存受控位置，不提交仓库；提交可再分发的合成/匿名夹具和访问说明。
- 不向模型发送真实姓名、联系方式、精确地址或不必要的可识别轨迹。化名化不等于匿名化。
- 模型默认本地，禁止故障时自动切到云端；任何远程提供方必须显式配置并符合授权用途。
- 日志默认保留结构化原因、哈希和合成 ID；原始提示词/响应仅在许可、访问控制和保留期限明确时保存。
- 缓存、导出、备份和调试文件沿用相同权限；小样本分组发布门槛在数据策略中配置，避免输出可识别稀有轨迹。
- 删除请求应追踪原数据及衍生缓存/提示词/导出；删除后注明相应回放材料不可再用。隐私要求优先于永久保存完全复现材料。
- 运行报告注明合成主体不可被描述为现实个人的精确数字复制。

### 15.4 验收

未授权数据被拒绝；敏感字段不进入默认日志/提示词；私有数据不被报告复制；合成导出可独立运行；删除流程有受控测试；数据集划分与校验和可追溯。

## 16. 校准、验证与 GAWorld Behavior Bench

### 16.1 参数分层与识别边界

| 参数类 | 例子 | 可支持的数据 | 禁止做法 |
|---|---|---|---|
| 经验统计 | 活动参与率、时长、转换 | 合法时间日记/汇总统计 | 用总体均值直接固定每个人 |
| 行为机制 | 学习率、关系衰减、冲突反应 | 纵向数据、行为实验、可识别的观测 | 用单日睡眠均值识别学习速度 |
| 系统工程 | 路由阈值、并发、队列和预算 | 性能与质量实验 | 将省调用参数写成心理学事实 |

没有相应数据时机制参数标 `assumed`，做敏感性分析；不能以优化器输出小数位数当作科学精度。

### 16.2 划分与校准流程

1. 注册数据与处理规则，按研究问题做个体/家庭/时间/地区分组划分，防止同一人的不同日记同时进入训练和测试。
2. 冻结 train/calibration、validation、test 的 ID 清单与哈希；实际比例由数据量和外部验证目标决定。
3. 在 calibration 拟合经验分布，在 validation 选择超参数/机制/权重；test 只用于冻结后的最终评估。
4. P1 MVP 用合成已知分布验证抽样与统计指标，结果标 `synthetic_pipeline_test`；参数搜索/优化管道属于 P4/T20，以合成数据先做工程验收，不扩入 P1。
5. 首轮真实校准限制在少量可识别参数，先实现有预算的随机搜索；再视需要加入贝叶斯优化，不能一开始引入高成本推断框架。
6. 每个 trial 保存参数、种子、数据版本、训练/验证损失、时间和失败原因；损坏运行不可作为低损失样本。
7. 输出单项指标和分组误差；如采用加权损失，事前冻结权重并报告敏感性，不创造无依据的统一“真实性百分数”。

### 16.3 指标与实现约定

| 维度 | 最低指标 | 计算/边界要求 |
|---|---|---|
| 活动 | 每日参与率、全体/参与者均时、时间占比 | 权重与分母明确，主次活动分开 |
| 时长 | 分位数、分布距离 | Wasserstein 距离报告分钟单位；另报缺失/删失 |
| 序列 | 转换矩阵差、活动链长度、可选序列距离 | 固定分类、平滑、片段合并与跨日规则 |
| 个体差异 | 年龄/职业/家庭等分组误差与个体内变化 | 样本量与区间；小组不强行显著性结论 |
| 规律 | 日间稳定性、周末差异、睡眠/通勤时段 | 使用固定时区和日类型 |
| 社会 | 成功互动率、拒绝率、互惠、关系变化 | 意图、确认、实际完成三种计数 |
| 约束 | 时间/空间/预算/容量/授权违规 | 所有已执行行为的硬违规应为 0 |
| 干预 | 处理组−对照组变化、异质性 | 模型内效应与真实参照误差分别报告 |
| 成本 | 每 Agent 日耗时、请求数、回退率、内存峰值 | 区分冷启动、推理、执行、导出 |

没有参照的维度输出 `not_evaluated` 和原因，不能写 0 误差。无样本分母不能当作 0 参与率。最后一天未完成片段在时长分布中标记右删失，不作为完整短活动混入。

### 16.4 基线与消融

- `B0`：P0 冻结的现有 GAWorld 行为与输入快照，保持旧语义。
- `S0`：简单条件频率/固定日程统计基线。
- `A0`：不用 LLM 的传统规则/随机效用 ABM 基线。
- `B1`：增加经验习惯；`B2` 增加需求情绪；`B3` 增加环境/角色约束；`B4` 增加混合决策；`B5` 增加社会规范互动；`B6` 增加长期学习。

上述 B1–B6 是科研对照配置，不强制与工程阶段顺序一致。新引擎从第一天就保留物理安全约束；若研究“移除约束”的旧基线，它必须在隔离的旧路径运行，违规作为比较指标，不能关闭新执行器的事务/时间完整性。

如现有 B0 不能输出 Episode，用适配器导出可比指标并标注不可比部分。不得悄悄将 B0 改成新引擎再声称是原系统。缺失可比数据时报告限制。

每组默认 5 个预注册种子作为工程/探索起点，正式研究重复次数根据功效/稳定性分析确定。输入人口与外生事件相同，随机流按用途分区；模块开启造成事件数量变化时不要求所有随机抽样位置强行一一对应。

增量结果之后，对关键模块做预注册的单模块移除和必要的交互消融。B6 优于 B0 不意味着每个模块都有效。

### 16.5 统计与发布门槛

按家庭/个体聚类和种子层次报告不确定区间；不能把高度相关的每分钟记录当独立样本扩大显著性。有复杂调查设计时采用相应权重和方差方法，方法不支持时明确限制。

`evaluation_gate.yaml` 至少包含：主指标、方向、最小有效改善幅度、非劣界限、参考数据、分组、区间方法、种子及冻结哈希。数值门槛应在基线评估后、查看最终留出结果前确定。

完整经验验收要求关键留出指标达到冻结门槛，且至少一个有真实参照的干预场景通过预定外部验证。无数据时如实交付 `empirical_pending`，不编造验证成功。仿真内随机干预只支持模型内因果解释。

## 17. CLI、配置与输出合同

### 17.1 命令入口适配

下列 `hbe` 是本任务要求交付的**逻辑命令合同，目前不声称仓库已有**。优先映射为现有 CLI 的子命令。为让本文命令在实施后可执行，MUST 交付仓库根目录相对路径 `tools/hbe` 的轻量启动器或兼容链接，转发到实际入口；若该路径已有文件，不覆盖，选择 `tools/gaworld-hbe` 并在最终任务书/README 中统一替换所有命令。

启动器按仓库既有环境管理方式运行，不自动安装依赖、不强制新建环境、不下载模型。以下命令均从仓库根目录执行，`./tools/hbe` 表示最终确认的启动器。

| 子命令 | 目的与必需选项 |
|---|---|
| `doctor` | 解析配置、检查数据/版本；`--provider none/ollama`，可选 `--probe-model` |
| `fixtures build` | 生成可再分发合成输入；`--scenario`, `--agents`, `--seed`, `--out` |
| `run` | `--config`, `--fixture-dir`, `--provider`, `--agents`, `--days`, `--seed`, `--output` |
| `validate` | `--run`；独立重算不变量，输出首个反例与总数 |
| `evaluate` | `--run`；可选 `--reference`, `--gate`；缺实证参照明确标记 |
| `replay` | `--run`, `--output`；从事件日志重建，不调用模型 |
| `resume` | `--run`, `--output`；从最新有效检查点恢复原配置目标时长 |
| `compare` | `--left`, `--right`, `--mode exact/metrics`；exact 比较规范化状态/事件而非墙钟元数据 |
| `benchmark` | `--profile`, `--output`；测量分阶段耗时及峰值资源 |
| `calibrate` | `--dataset`, `--split`, `--search-config`, `--output`；必须校验授权 |
| `experiment` | `--matrix`, `--output`；冻结输入、种子与版本，运行多组 |
| `test` | `--suite contract/unit/integration/fault/mvp/legacy/ollama`；调用真实测试框架，不能只打印成功 |

配置优先级：内置默认 < 配置文件 < 白名单环境变量 < CLI 显式参数。解析后输出 `config.resolved.yaml`；未知配置键报错。CLI 覆盖参与配置哈希，不允许读取隐藏的个人全局设置改变科学参数。

退出码：`0` 本次命令达到声明目标；`2` 配置/Schema 错误；`3` 数据或必要依赖不可用；`4` 不变量/事务/存储致命失败；`5` 预先声明的评估门槛未通过；`130` 用户中断且尝试保存检查点。可恢复模型回退不自动使仿真退出，但运行标 `completed_with_fallback`；明确的 Ollama 探针验收失败必须非零退出，不能伪装成真实模型通过。

### 17.2 默认配置示例

以下为 P1 必须交付且验证的 `hbe_mvp.yaml` 逻辑内容，路径按 P0 绑定。默认值是工程起点，均应写入解析后配置；参数模型细节放在版本化参数文件而非散落代码。

```yaml
schema_version: 1
human_behavior:
  enabled: true
  engine_version: hbe-v1
simulation:
  epoch: "2026-11-16T00:00:00+08:00"
  timezone: Asia/Shanghai
  agents: 100
  days: 30
  seed: 20261115
  clock_resolution_s: 1
  report_interval_s: 900
  max_microsteps_per_timestamp: 100
  max_events: 2000000
  checkpoint_every_events: 10000
  checkpoint_at_day_boundary: true
  determinism: strict
data:
  mode: synthetic
  dataset_id: hbe-synthetic-v1
  parameter_version: hbe-synthetic-params-v1
  allow_private_prompt_data: false
routine:
  model: conditional_semi_markov
  min_wait_s: 60
  max_replans_per_trigger: 2
needs:
  enabled: false
  integration_method: piecewise_analytic
  threshold_enter: 0.85
  threshold_exit: 0.65
social:
  enabled: false
  max_invitations_per_agent_day: 3
learning:
  enabled: false
  cadence: daily
llm:
  provider: none
  base_url: http://localhost:11434
  model: gemma3n:e4b
  temperature: 0
  num_predict: 256
  connect_timeout_s: 3
  request_timeout_s: 60
  decision_timeout_s: 120
  max_attempts_total: 2
  max_concurrency: 1
  max_requests_per_agent_day: 2
  max_requests_per_run: 600
  circuit_failures: 3
  strict_required: false
  cache_scope: agent
  record_responses: false
output:
  root: artifacts/hbe
  episode_format: jsonl
  write_15min_projection: true
  include_raw_prompts: false
evaluation:
  invariants: strict
  empirical_status: pending
  synthetic_quality_gate: configs/hbe_synthetic_gate.yaml
```

MVP 关闭尚未实现的 P2/P3 模块；支持状态字段和接口占位不等于模块已实现。未实现模块被设为 true 时必须报 `UNSUPPORTED_FEATURE`，不能静默忽略。P2/P3 交付各自的完整示例配置，显式启用相应模块。

### 17.3 输出目录

每个 run 使用独立目录，已存在目录默认拒绝覆盖。建议产物：

```text
<run-dir>/
  manifest.json                # 版本、输入哈希、模式、状态、能力与限制
  config.resolved.yaml         # 不含密钥的完整配置
  input_manifest.json         # 人口/世界/参数/外生事件/授权引用与哈希
  events.jsonl                # 已提交世界事件，或指向权威存储的可导出视图
  decisions.jsonl             # 意图、门控、拒绝、回退；不冒充已执行行动
  episodes.jsonl              # 实际活动片段；大规模可用 Parquet
  ledger.jsonl                # 财务分录与预留生命周期
  state_final.json            # 最后有效状态与版本
  trajectory_15min.csv        # 可选分桶投影，不作为事实源
  metrics.json                # 机器可读指标及 evaluated/pending 状态
  validation.json             # 不变量、兼容性与反例
  performance.json            # 请求、队列、耗时、内存、缓存、回退
  report.md                   # 中文解释、比较、限制
  checkpoints/               # 清单、校验和、状态、队列、消费位点
  model_records/             # 仅许可保存时产生
```

可以复用现有存储，不要求重复持久化整套数据；必须提供上述逻辑导出和 manifest 中的真实路径映射。导出使用临时文件再原子改名；manifest 只有所有必要产物通过校验后才标 completed。

`manifest` 至少记录：运行 ID、创建墙钟时间、代码 commit 或代码/未提交差异指纹、依赖锁哈希、Schema/机制版本、配置哈希、输入数据版本、种子/RNG 算法、模型 tag/digest/服务版本/选项、机器信息、运行模式、请求/回退计数、最终状态、经验验证状态。未提交差异指纹只计算需要的代码，不打包密钥或私人数据。

### 17.4 运行管理、权限与比较资格（P1）

P1 的每个运行先绑定世界与身份，再解析输出路径和启动。服务器任务复用 `gaworld/apps/runs.py` 的准入/队列语义、`world_paths` 的世界路径与 `ownership.stamp/visible/owned/spawn` 的上下文传递；CLI 合成沙箱沿用项目已有 CLI 准入规则，不要求创建服务器账号，也不能借本地模式绕过既有世界的运行锁。

P0 通过 ADR 明确 CLI 与服务器子进程的准入令牌传递/运行识别，避免重复占额度或绕过额度。P1 先完成服务层集成和测试，P5 才增加页面；不必为证明权限先做新前端。新 API 如需增加，必须通过 routes/openapi 登记。启动、停止、恢复、查看、导出都校验所属世界；不信任用户提交的绝对输出路径。

停止/失败/恢复同步运行状态，恢复不得产生两个同时写入者。模型调用同时遵守运行预算和既有用户用量统计，provider none 无网络调用；本地模型不能因绕开现有适配器而漏计请求。

manifest 增加 `engine_mode`、`mechanism_version`、`metric_schema_version`、`capability_manifest_hash`、`comparability_epoch`、来源和代码内容指纹。恢复要求版本兼容；比较工具区分：

- **重复运行/合并重复样本**：科学配置、引擎模式、机制版本及指标语义必须相容，否则拒绝合并。
- **预注册跨引擎/消融比较**：允许明确声明的机制差异，仅使用已适配的可比指标；不可把它们当同分布重复样本池化。

配置差异不能仅写入 manifest 而不参与门控。默认关闭的新引擎不自动提升全局 Epoch；若适配修改改变 legacy 默认行为，则按 `gaworld/core/comparability.py` 追加 Epoch。未提交代码及相关新文件纳入内容指纹；禁止把密钥、私有数据或整个个人环境打包作为基线。

## 18. 性能、确定性、回放与恢复

### 18.1 性能预算

首先记录 P0 机器与 B0 基线，P1 冻结测量方法。下列是**待验证的初始工程预算**，不是已经测得的能力：

| 档位 | 场景 | 初始预算/门槛 |
|---|---|---|
| quick | 10 人 × 2 天，none | 60 秒内；不访问网络 |
| MVP | 100 人 × 30 天，none | 10 分钟内、进程 RSS 峰值 2 GiB 内、无模型请求 |
| local-model smoke | 5 人 × 2 天，ollama | 10 分钟总体时限，至少一次真实合法决策；每次请求受 §11 限制 |
| scale | 1,000 人 × 30 天 | P1/P3 后按相同机器测定；报告扩展曲线，不预先承诺 |

上述内存预算不包含单独的 Ollama 服务；报告必须同时列出仿真进程和模型进程用量。若环境无法达到预算，先剖析并给出瓶颈与替代预算的理由；不得通过减少人数/天数、跳过状态更新、关闭约束或漏记事件达标。门槛调整必须在正式验收前留痕，不能测试后改数字宣称通过。

避免 O(N²) 社交扫描；仅唤醒受影响主体。事件堆目标 O(log E)，空间与关系查询使用索引；长历史流式输出，内存保留受限工作集。缓存及向量化只优化计算，不改变个体异质性和提交顺序。

模型工作量估算 `人数 × 天数 × 决策节点/人日 × 路由比例` 仅是预估；实际请求还包含重试且受硬预算限制。需分别报告决策数、请求数、成功数、修复数、回退数与缓存命中数。

### 18.2 随机流和确定性层次

随机来源统一注入，不使用未设种子的全局 random。推荐按 `(master_seed, agent_id, purpose, logical_event_key)` 派生子流，purpose 包括人口、习惯、时长、路线、互动、学习和外生事件。使用稳定哈希算法与固定编码，不使用语言进程内随机化 hash。

| 模式 | 可保证的内容 |
|---|---|
| none / deterministic stub | 相同代码、依赖、配置、输入和种子下，规范化事件及最终状态一致 |
| recorded-response resimulation | 复用完全匹配请求键的已录响应，重新决策/执行结果一致；缺记录即报错，不能回连模型 |
| event replay | 不重新调用策略或 LLM，按已提交事件重建状态并验证哈希 |
| fresh live LLM | 输入可追溯；记录结果差异，不承诺重新推理逐位一致 |

规范化比较排除墙钟耗时、目录绝对路径和运行随机标签，保留所有影响科学语义的字段。浮点计算在固定运行环境做精确比较，跨平台采用事先规定的误差并输出差异，不混称“完全一致”。

异步 LLM 可以并行请求，但结果按逻辑序列提交；strict 模式默认在决策屏障等待有界完成/回退，墙钟延迟不推进仿真时间。若以后模拟“人思考花时间”，应作为显式可校准的仿真 duration，不能把机器响应延迟当作人的认知时长。

### 18.3 检查点与恢复

检查点包括：世界/Agent/关系/账本状态、活动与预留、仿真时钟、未来事件队列、排序计数、RNG 状态或派生计数、消费位点、已处理幂等键、慢变量更新位点、请求预算/熔断/缓存引用、配置与版本哈希。

- 在提交边界生成检查点；默认不在有未完成外部请求的中间点制作可直接复现的检查点。
- 如果进程在 LLM 请求期间崩溃，已收到但未提交的响应优先读取持久记录；结果未知时记录 `MODEL_OUTCOME_UNKNOWN`，恢复策略应回退或按允许预算重试并声明非确定性。
- `resume` 校验版本/配置/输入，不兼容则拒绝；不可偷偷换模型或加载新版参数。续跑改变目标 horizon 是新的派生运行配置，记录 parent_run_id。
- `resume --run SOURCE --output DEST` 默认要求 DEST 不存在且不同于 SOURCE；保留原逻辑 run_id、世界/所有权、事件 ID 和目标 horizon，新建 recovery_attempt_id 并记录来源检查点/commit_index。原目录保持只读；恢复目录物化或受控引用已验证的输入、提交日志及检查点，导出必须可独立定位全部事实。恢复完成后由运行管理原子更新当前产物位置，旧地址仍能查到历史状态。
- 恢复前按世界与逻辑运行谱系获取排他执行资格，确认原进程已停止；跨目录也不能启动同一逻辑运行的两个写入者。恢复失败释放资格、保留最后有效状态。若要从同一检查点另起反事实分支，必须创建不同 run_id 的派生实验，而不是第二次并行 resume。
- 交易已提交但文件投影未写完时，可从权威日志重建；日志损坏须定位首个损坏偏移，不跳过后宣称完整恢复。
- SIGINT 尝试在安全边界保存并标 interrupted；强杀恢复用最近有效检查点和日志重放。
- 关闭新引擎不等于能用旧引擎接着执行新运行；回滚保留旧入口，同时将新运行只读保存或使用对应版本恢复。

## 19. 错误处理与可观测性

| 错误码 | 分类 | 必须行为 |
|---|---|---|
| `CONFIG_INVALID/SCHEMA_UNSUPPORTED` | 启动阻塞 | 指出字段、值、允许范围；不创建伪成功运行 |
| `DATA_UNAUTHORIZED/DATA_INVALID` | 数据阻塞 | 拒绝数据或隔离坏记录；不自动改用未说明的来源 |
| `INTENT_INVALID` | 可恢复 | 记录拒绝，受限重规划，最终合法等待 |
| `STALE_OBSERVATION/RESERVATION_CONFLICT` | 可恢复 | 释放本次全部预留，刷新观察后受限重试 |
| `NO_FEASIBLE_ACTION` | 可恢复 | 明确等待/原地恢复并安排下次唤醒 |
| `LLM_UNAVAILABLE/TIMEOUT/OUTPUT_INVALID` | 可恢复 | 预算内尝试，回退、熔断和计数 |
| `INTERACTION_EXPIRED` | 可恢复 | 取消提议、释放资源、按规则记录失约而非完成 |
| `INVARIANT_VIOLATION` | 致命 | 停止提交、保存最小反例与最后有效检查点 |
| `STORAGE_FULL/COMMIT_FAILED` | 致命 | 回滚当前事务，停止，不丢日志继续跑 |
| `EVENT_LOOP_LIMIT` | 致命 | 保存因果链，禁止无限等待/零时长循环 |
| `BUDGET_EXHAUSTED` | 模型可降级/运行资源可停止 | 模型预算转启发式；总事件/墙钟硬上限则受控停止并标 incomplete |

结构化日志至少含 run/event/action/agent 关联 ID、仿真时间、墙钟耗时、错误码、重试次数与代码位置；默认脱敏。健康面板显示仿真进度、最后提交、队列长度、调用/回退、违规数与保存状态。

不能把异常吞掉返回空成功对象；不能无限重试；不能在事务失败时只修补某一个 Agent。故障恢复要测试实际状态与账本，而不仅检查日志出现“已回退”。

## 20. 分阶段里程碑、依赖与每阶段交付

采用六个工程阶段 P0–P5。原方案的六个月属于条件性规划，不作为工期保证；P0 后按实际代码、数据授权和设备性能估算。每阶段先有可运行验收，再扩展范围。

```text
P0 勘察与基线
  -> P1 无模型 MVP（100人×30天）
  -> P2 动态状态 + 路由 + Ollama
  -> P3 社会互动 + 学习 + 场景B/C
  -> P4 授权数据校准 + 留出验证 + 消融
  -> P5 现有界面集成收尾 + 性能/恢复/交付
```

数据授权和数据字典整理可从 P0 开始；基础指标、CLI、错误处理和恢复能力从 P1 开始，不能全部推到末期。P4 外部数据缺失不能阻断 P5 的独立工程交付，但经验验收保持 pending。

| 阶段 | 前置 | 核心交付 | 必须通过的关卡 |
|---|---|---|---|
| P0 | 仓库可访问 | assessment、集成图、基线、ADR、任务/路径/命令映射 | 原入口可运行或已记录原有阻塞；无臆造结构 |
| P1 | P0 | Schema、执行器适配、合成世界、Routine、CLI、基础 Bench、检查点 | 100×30 none 完整运行；零硬违规；回放/恢复一致；旧功能无新增回归 |
| P2 | P1 | 需求情绪、门控、启发式、Ollama、预算/熔断、状态/路由报告 | 动力学与门控测试；故障回退；本机真实模型探针通过或明确 blocked |
| P3 | P2 | 互动协调、关系/角色、长期学习、B/C 场景 | 双方确认、原子交易、幂等学习、无幽灵互动、消融开关有效 |
| P4 | P1 指标基础、P3 完整机制 | 数据注册/授权、校准器、划分、基线矩阵、统计报告 | 无泄漏；管道可复现；经验门槛独立判定，不伪造通过 |
| P5 | P1–P3 工程完成，P4 状态明确 | 现有 Dashboard 接入、性能剖析、兼容/故障全验收、用户运行指南 | 一条命令演示、全部工程门槛、旧结果可读、每项未验证限制清楚 |

每阶段都提交：代码差异、相关测试及 fixture、真实命令与退出码、示例运行产物、机制/Schema 变更、配置说明、兼容性结果、未解决问题、下一阶段依赖、回退步骤。不得只交设计说明或截图。

### 20.1 P1 的三个交付关卡

| 子阶段 | 范围 | 放行条件 |
|---|---|---|
| P1a | 1 人持续活动、账本、时钟桥接、提交日志与恢复 | 单写入者；完成/中断幂等；§6.7 的进程故障恢复；整数分段结算；旧模式未新增回归 |
| P1b | 10 人 × 2 天，共享账户、容量、交通关闭和权限 | 无超卖/双花/瞬移；不支持插件拒绝；世界隔离；无模型零网络；quick 预算 |
| P1c | 100 人 × 30 天，配对交通实验、非退化指标和报告 | §23 全部条件；每次运行独立满足 MVP 预算；规范化重复/回放/恢复一致 |

P1a 先冻结存储与执行合同，不能先扩展社会互动掩盖恢复缺口。P1c 性能预算按单个运行计算，处理组与对照组分别测量；不把两组总耗时误报为单次耗时。

P4 的 T19–T21 管道可用合成授权夹具做工程验收，真实数据与外部干预验证独立判定。缺真实数据不阻断 P5 工程交付；T23 需要对应管道工程证据与明确 empirical_pending，不要求伪造实证通过。

## 21. 逐模块工作包及验收清单

任务按编号追踪，实际文件路径由 P0 填入任务记录。每项完成要关联测试名和产物，不接受只有“已完成”标记。

| ID | 阶段 / 依赖 | 具体任务 | 可判定的验收标准 |
|---|---|---|---|
| T00 | P0 | 仓库与运行链勘察 | §2 表填实，基线有退出码、真实路径与原有失败分类 |
| T01 | P0/T00 | 集成 ADR、开关与旧行为保护方案 | 唯一状态所有者、时钟桥接方案、开关关闭对照测试定义完成 |
| T02 | P1/T01 | Schema、单位、版本、来源注册 | 合法夹具通过；缺字段、负时长、未知版本、坏引用被拒绝 |
| T03 | P1/T02 | 人口/家庭适配与合成输入 | 100 主体一致、旧 ID 保留、共享账户不复制、同种子相同 |
| T04 | P1/T02 | 世界观察、环境和活动字典 | 不泄漏未来/隐藏状态；存在可达替代路径及营业时间约束 |
| T05 | P1/T02,T04 | 调度、事务、幂等、动作状态机 | 同时刻稳定排序；重复完成只结算一次；存储失败原子回滚 |
| T06 | P1/T05 | 时间/空间/预算/容量验证 | 每类正例与反例覆盖；竞争最后一个席位不超卖 |
| T07 | P1/T03,T04,T06 | 条件日常习惯与时长 | 全天覆盖无重叠，跨日状态持续，抽样与夹具分布一致 |
| T08 | P1/T05,T07 | 中断与替代/延期/取消/恢复 | 中断不瞬移、剩余工作正确、旧完成事件失效、无死循环 |
| T09 | P1/T05 | 日志、检查点、回放与恢复 | 模拟中止后 resume 与不中断运行规范化结果相同 |
| T10 | P1/T07,T09 | CLI、配置、导出、基础指标 | §22 MVP 命令真实运行，所有 manifest/validation 文件存在且一致 |
| T11 | P1/T10 | 首个交通中断垂直切片 | §23 全部步骤通过，100×30 在预算内完成或明确未通过性能门槛 |
| T12 | P2/T07 | 需求/情绪动力学 | 分段一致、范围合法、紧急阈值唤醒、无重复积分 |
| T13 | P2/T12 | 三级门控与启发式 | habit/heuristic/llm/fallback 均有可控触发；记录决策理由与预算 |
| T14 | P2/T13 | Ollama 适配、Schema、缓存、预算 | 正常/非法/超时/缺模型测试；无模型时零网络；真实探针单独报告 |
| T15 | P3/T05,T13 | 共同互动协调 | 未全员确认不开工；冲突/过期释放全部资源；重复响应幂等 |
| T16 | P3/T15 | 角色、规范、关系变化 | 不全知施罚；软义务可失败并记后果；关系仅因有效事件变化 |
| T17 | P3/T09,T16 | 多层记忆与长期学习 | 来源明确；事件去重；可冻结/关闭；慢变量变化有上限 |
| T18 | P3/T16,T17 | 补贴与社区场景 | 财务平衡；态度/承诺/行动分离；共同参与真实发生 |
| T19 | P4/T02 | 数据注册、授权、清洗、划分 | 授权拒绝、坏记录隔离、家庭/个体分组无泄漏、权重不丢失 |
| T20 | P4/T10,T19 | 校准搜索与参数产物 | trial 可复现；不读取 test 选参；有预算和失败诊断 |
| T21 | P4/T18,T20 | B0/S0/A0、增量与消融 Bench | 公平输入、重复种子、分项误差/区间；未评估项不伪造 0 |
| T22 | P5/T10,T18 | 现有界面与导出适配 | 能看主活动、状态、意图/事实、回退和限制；旧结果可读 |
| T23 | P5/T09,T14,T21 | 性能、故障、完整回归与交付 | 运行预算、恢复、隐私、开关关闭和已有核心流程检查完成 |

P1–P5 任一关键任务不能用空实现、恒定成功返回值、仅模拟打印或单独 UI 替代。`not_implemented`、`blocked`、`empirical_pending` 应显式显示。

### 21.1 v1.1 新增工作包（与 T00–T23 一并验收）

| ID | 阶段/依赖 | 工作 | 必需证据 |
|---|---|---|---|
| T24 | P0/T00；P1a 实现 | 插件能力/字段写权限及唯一时钟 ADR | §2.6 清单、禁写测试、08:03/08:07 事件精度测试、旧模式不变 |
| T25 | P0/T01；P1a 实现 | 权威存储与金额适配 ADR | §6.7 故障矩阵及 §6.8 分段结算结果 |
| T26 | P1b/T09,T24 | 运行身份、准入、世界隔离及比较门控 | 跨世界拒绝、同 ID 不串数据、恢复单写入、跨模式合并拒绝 |
| T27 | P2/T13,T14 | 候选覆盖与 LLM 增量评估 | 独立夹具、heuristic 对照、质量/成本分项；模型无收益可如实通过接入验收 |
| T28 | P1c/T07,T09,T10 | 配对交通实验与非退化门槛 | 冻结 gate/哈希、处理与对照报告、故意全 WAIT 的负例被拒绝 |

T11 的 P1 完成声明同时依赖 T24–T26、T28；T23 汇总全部工程证据，并分别列出 T27 真实模型与 P4 真实数据状态。以上均是计划工作包，本规格修订不将任何实现项标为 pass。

## 22. 可运行测试策略与验收命令

### 22.1 测试层次

| 层次 | 用例要求 | 执行频率 |
|---|---|---|
| 契约 | Schema、单位、枚举、版本、可见性、迁移适配 | 每次相关修改 |
| 单元 | 时长采样、积分、阈值、门控、预算、学习、关系 delta | 每次相关修改 |
| 属性/不变量 | 任意合法事件序列下的时间/账本/容量/幂等 | CI 固定种子集；失败种子保存 |
| 集成 | 出行→工作→消费→睡眠、外生中断、共同互动 | 每阶段 |
| 故障 | 网络、模型、存储、进程中断、重复/乱序事件、失效预留 | P1 起逐步扩展 |
| 旧系统回归 | 旧配置、旧结果、原模型路由、原界面核心流程 | 每阶段必要范围 |
| 分布/科研 | 合成已知分布、独立真实留出、消融与干预 | P4；与工程单元测试分离 |
| 性能 | quick、MVP、scale 及热点剖析 | P1/P3/P5，性能变更后 |

抽样检验预先固定种子、样本量和容差，用理论采样误差或已知夹具确定；避免每次随机一次、偶尔失败的测试。对精确约束使用精确断言；对科学拟合不能只断言“指标文件存在”。

### 22.2 必备测试名/等价职责

实际测试名可沿用仓库风格，但最终验收映射应覆盖：

```text
test_feature_off_preserves_legacy_path
test_schema_rejects_invalid_units_and_versions
test_observation_hides_future_and_private_state
test_primary_episodes_cover_horizon_without_overlap
test_cross_midnight_and_horizon_censoring
test_capacity_race_reserves_once
test_shared_account_never_double_spends
test_duplicate_completion_is_idempotent
test_interrupted_action_invalidates_old_completion
test_travel_interruption_preserves_physical_location
test_zero_time_event_cycle_is_bounded
test_partial_storage_failure_rolls_back
test_resume_matches_uninterrupted_run
test_event_replay_matches_final_state
test_none_provider_never_uses_network
test_state_integration_is_partition_consistent
test_need_threshold_interrupts_long_activity
test_llm_timeout_invalid_json_and_stale_choice_fallback
test_request_retry_and_global_budget_are_bounded
test_invitation_requires_all_required_participants
test_cancelled_interaction_releases_all_reservations
test_learning_consumes_each_event_once
test_dataset_permission_and_group_split
test_missing_reference_is_not_reported_as_zero_error
test_legacy_result_remains_readable
test_hbe_plugin_write_bypass_is_rejected
test_hbe_unsupported_mode_fails_before_setup
test_tick_bridge_preserves_subtick_event_times
test_day_boundary_hooks_apply_once_after_resume
test_validator_exception_fails_closed_in_hbe
test_commit_crash_windows_recover_consistently
test_money_settlement_is_partition_invariant
test_none_blocks_indirect_model_and_network_calls
test_cross_world_ids_and_exports_are_isolated
test_resume_cannot_create_second_writer
test_incompatible_engines_cannot_pool_replicates
test_declared_cross_engine_comparison_uses_comparable_metrics
test_candidate_coverage_uses_independent_expected_solutions
test_paired_disruption_control_has_frozen_inputs
test_all_wait_degenerate_fixture_fails_quality_gate
```

### 22.3 实施后必须能执行的离线 MVP 验收

路径中的 `configs/hbe_mvp.yaml` 是交付映射的示例，P0 后替换为真实文件；下面的启动器/配置/测试套件必须由实现提供。本文件本身不含已经实现的 CLI。

```bash
./tools/hbe doctor --config configs/hbe_mvp.yaml --provider none
./tools/hbe test --suite contract
./tools/hbe test --suite unit
./tools/hbe test --suite integration
./tools/hbe test --suite fault
./tools/hbe fixtures build --scenario commute_disruption --agents 100 --seed 20261115 --out artifacts/hbe-fixture
./tools/hbe run --config configs/hbe_mvp.yaml --fixture-dir artifacts/hbe-fixture --provider none --agents 100 --days 30 --seed 20261115 --output artifacts/hbe-mvp-a
./tools/hbe validate --run artifacts/hbe-mvp-a
./tools/hbe evaluate --run artifacts/hbe-mvp-a
./tools/hbe replay --run artifacts/hbe-mvp-a --output artifacts/hbe-mvp-replay
./tools/hbe compare --left artifacts/hbe-mvp-a --right artifacts/hbe-mvp-replay --mode exact
./tools/hbe run --config configs/hbe_mvp.yaml --fixture-dir artifacts/hbe-fixture --provider none --agents 100 --days 30 --seed 20261115 --output artifacts/hbe-mvp-b
./tools/hbe compare --left artifacts/hbe-mvp-a --right artifacts/hbe-mvp-b --mode exact
./tools/hbe test --suite legacy
./tools/hbe test --suite mvp
```

`mvp` suite 必须完整编排 §23.5 的处理/对照运行及非退化正负例验证，并输出各运行目录和报告路径；不能仅复用上面同干预的 a/b 重复运行充当对照。`doctor` 校验 synthetic_quality_gate 文件，运行创建时将其内容与哈希冻结到输入快照；`evaluate` 默认读取该快照，缺失门槛报配置错误、未达门槛退出 5，不能因未传 `--gate` 跳过合成质量验收。

`evaluate` 不带真实参照时只完成内部机制/合成夹具评测，返回的 empirical status 必须是 pending；退出 0 仅表示这个有限目标完成。测试运行目录已存在时使用新目录，不要求用户先删除旧结果。

故障测试套件 MUST 启动子进程，在确定性事件数处注入终止，再使用真实 `resume` 命令恢复；对比不中断运行，并验证没有双扣费/双学习。不要只序列化对象再反序列化就称作崩溃恢复测试。

### 22.4 本地模型验收

```bash
./tools/hbe doctor --config configs/hbe_p2_ollama.yaml --provider ollama --probe-model
./tools/hbe test --suite ollama
```

`ollama` suite 必须标为显式 opt-in 的真实服务测试，内部运行 5 人 × 2 天，验证服务版本/model digest、至少一次合格请求和实际 action 提交。CI 另用 stub 测试 API 契约和错误分支；stub 通过不得替代该套件。

### 22.5 验收报告格式

每项记录 `requirement_id`, `test_or_command`, `input_versions`, `exit_code`, `status=pass/fail/blocked/not_applicable`, `evidence_path`, `limitations`。工程结果、真实模型结果、真实数据验证结果分别汇总，不能将 blocked 算 pass。

## 23. 首个 MVP 垂直切片：习惯通勤遇到中断

### 23.1 范围与故事

用 100 个合成成年人和小型地点图连续模拟 30 天。包含不同作息的上班族、居家活动者及退休者；至少一部分主体有定时家庭责任。平日按不同习惯起床、进餐、通勤、工作、家务、休闲和睡眠。

P1c 的 30 天 MVP 在第 3 个模拟日（day_index=2）07:30–10:00 关闭一条通勤边。P1b 的 10 人 × 2 天 quick fixture 使用独立版本，将关闭提前至第 1 个模拟日（day_index=0）同一时段，保证两天内实际覆盖中断；仅此测试配置调整，不改 P1c 的事件日期。夹具明确设置两种处理：未出发者不能进入关闭边；已在途者按边规则到下一可停节点。受影响者在成本与时间限制下坚持等待、替代、延期或取消。首版全部由规则与概率策略完成，不要求 LLM。

### 23.2 最小输入

- 固定种子、100 人/家庭的合成人口文件及合法初始位置。
- 至少住宅、工作地、商店、公共空间四类地点，路线存在不同费用/时长的替代。
- 条件活动表与合法时长分布，至少两种日类型和多种个体作息。
- 初始账户、消费与工资规则、场所容量和营业时间。
- 交通关闭事件及可见性规则；最小 MVP 可使用即时公共通知，但必须写明该假设。

### 23.3 实现顺序

1. 让一个主体完成 `home → travel → work → travel → home → sleep`，有实际 Episode 与账本，并先通过 P1a 的提交/崩溃恢复关卡。
2. 加入营业时间/容量/预算失败，让一个不合法意图被拒绝并合法等待。
3. 注入道路关闭，验证重新观察、替代选择、实际移动及迟到/义务后果。
4. 扩展到多主体争用同一资源，确认原子预留和公平仲裁。
5. 做 10 人 × 2 天快速测试，再做 100 人 × 30 天；不是每扩展一步都引入新机制。
6. 在多人/长周期规模重复验证恢复、回放和重复运行一致；从实际 Episode 生成报告，完成 §23.5 配对实验。

### 23.4 必需输出与通过条件

- 至少一条完整因果链：关闭事件 → 可见观察 → 候选/决策 → 约束校验 → 实际行动 → 时间/财务结果。
- 100 人 × 30 天主活动时间精确覆盖，硬约束违规为 0；跨日睡眠不重置、不重复结算。
- 未受影响者不被强制改道；受影响者的变化有触发链，无凭空瞬移或负预算。
- 输出交通中断前后出行时长、迟到/取消次数、费用和不同合成人群差异。此处是预设机制的响应测试，不预设所有人都变慢，也不声称符合真实人群。
- `provider=none` 的网络请求数为 0；无 Ollama 和无网络环境仍完成。
- 同种子重复、event replay、检查点恢复通过对应对比；性能结果明确记录。
- 原系统开关关闭时原入口和核心回归检查保持通过或仅存在已记录的原有失败。
- 文档中所有步骤能够由新开发者在清楚的依赖条件下运行，不需要读取开发者个人目录。

MVP 完成后再启用需求、LLM、互动与学习；不得先做复杂 Dashboard 或大规模模型实验而延迟这个闭环。

### 23.5 配对对照与非退化验收

P1c MUST 运行相同人口、初始状态、参数、用途分区种子和目标时长的两组：处理组启用交通关闭，对照组移除该外生事件。使用共同来源输入的两个派生 fixture，manifest 显式记录唯一允许的干预差异及各自哈希；不要求事件数量变化后所有随机抽样位置一致。

按居民配对报告实际出行时长、费用、迟到/取消和义务缺席差异，同时保留各组原始统计。群体异质性按预先定义的暴露条件分组，不用事后“发生迟到”定义处理暴露。处理前后差异仅作描述，配对差异才作为该模型内的干预估计；不能声称现实因果效应。

P0/P1b 冻结 `synthetic_quality_gate`：每个人群/日类型的等待占比上限、最低活动覆盖、可行基线中的义务完成下限、重复拒绝上限、活动转换/时长允许偏差，以及干预下允许变化的范围。门槛来自独立合成 fixture 设计与抽样误差，不是现实人群标准；不能从待验收的 P1c 输出倒推门槛。

冻结文件包含具体数值、分母、适用群体、活动定义和哈希；本规格阶段不凭空指定统一百分数。缺失或无数值的 gate 必须使 P1c 验收失败，不能只生成报告即称通过。质量门槛失败不等同于物理硬不变量违规，两者分别输出。

质量 gate 必须包含负例：全天 WAIT、所有人同一作息、合法但持续错过可行工作/照护窗口。正例是独立构造的符合夹具预期的轨迹。若全 WAIT 仍通过，门槛本身不合格。交通关闭可以合理增加等待/缺席，不强制每人全部完成义务。

## 24. Dashboard、用户体验与交付边界

进入 P5 的前置条件是 P1 已通过运行管理、权限与比较资格验收（§17.4）；这不是当前完成状态声明。P5 接入现有结果页面，沿用路由与样式。首版展示：运行状态/进度、个体实际活动时间线、当前需求状态、计划与实际差异、被拒绝原因、模型路由/回退、资源统计、验证状态及下载入口。

- 意图与完成行为视觉上明确区分，不能用聊天内容自动填充完成时间线。
- 报告默认中文可读，必要机器字段保留英文；不要求用户理解事务、事件队列或模型 Schema 才能使用。
- “无模型运行”“有模型回退”“尚未实证验证”以简明标签显示；不给出无依据的“拟人度 95%”。
- 复用既有暂停/继续/失败恢复能力，保证刷新后能找回运行状态。
- 如果现有前端无法安全接入，先完成可下载静态报告与现有结果入口链接；记录限制，不另起独立平台掩盖未集成。

## 25. 可直接交给 Codex 的执行指令

下面的指令供后续实施会话使用。当前文件的交付不表示已经开始修改 GAWorld 仓库。

```text
仅在用户明确要求实施时使用以下提示：
请实施 docs/proposals/2026-11-16-human-behavior-engine-spec-v1.1.md。

先确认当前 GAWorld 仓库根目录，读取适用的开发规范，检查分支和未提交修改。
不要假设本文的逻辑组件或示例目录在仓库中已经存在，不要覆盖用户修改。

先完成 P0：定位真实入口、Agent/Profile、时钟与调度、执行器、记忆、社交网络、
人口、持久化、LLM、实验与结果界面，运行现有基线，产出真实路径/符号集成映射、
状态所有权图、命令映射和阶段计划。

沿用现有架构和工具链；对已有能力适配扩展，只有确认缺失才新增。
新引擎默认关闭，旧配置与旧结果可用；同一主体不能被新旧两套执行器同时控制。
不要建立第二套权威世界状态、时钟或记忆系统。

按 P0→P1a→P1b→P1c→P2→P3→P4→P5 推进。
P0 冻结插件写权限、时钟桥接、事务存储和金额适配 ADR；
P1 接入世界身份、运行准入、比较门控，不推迟到界面阶段。
首版不支持的旧插件/模式明确报错，不静默跳过或启动双写入者。
先完成 P1 的无模型垂直切片：
100 个合成主体、30 天、条件习惯、实际持续活动、交通中断、约束与账本、日志、
回放、恢复和基础评测。不要先把时间花在复杂界面或大规模 LLM 实验上。

Agent 和 LLM 仅能提出意图；所有变化经过世界执行器校验和原子提交。
执行事件与自然语言说明分离，计划不能当作已发生事实。

优先补充本规格要求的关键契约、不变量和故障测试，再实现对应行为；
使用现有测试框架。每项任务记录真实修改文件、命令、退出码与验收证据。
发现失败时区分原有问题与新回归，不能删测试或弱化约束来通过。

默认不用模型、联网数据或商业 API。Ollama 使用可配置的 gemma3n:e4b，
提供探针、严格结构化校验、请求预算、超时、熔断和启发式回退。
不自动下载模型，不把 mock 通过称为本地模型已通过。

每阶段交付可运行代码、配置、合成夹具、测试、示例产物、兼容/回退说明和限制。
Routine、需要/情绪、互动、学习和评测必须有独立验收，不交空壳。
数据不具备授权或真实参照不足时，继续独立的工程工作，
将经验验证标记为 pending，不编造数据或声称已能预测真实社会。

常规可逆实现选择依据勘察和本规格自行处理并记录，不要为每个目录或库选择反复询问。
只在仓库无法定位、授权数据缺失、真正不可兼容的设计决策或破坏性操作时
提出具体阻塞与可选方案。不得默认部署、覆盖已有城市/人口、迁移生产数据或付费调用。

结束时按需求编号列出 pass/fail/blocked，提供可直接运行的验证命令和结果路径。
未完成项目必须明确，不能用计划代替已交付成果。
```

## 26. 最终交付检查表

- [ ] 已按真实仓库结构适配，集成映射没有占位符，未覆盖用户修改。
- [ ] 旧行为入口、配置、存档、结果和关键界面可用；新开关关闭无新增行为。
- [ ] Schema、单位、版本、来源、观察权限、接口与实际实现一致。
- [ ] 世界执行协议、中断、资源事务、幂等及硬不变量通过。
- [ ] 100 人 × 30 天无模型 MVP 可独立运行，事件与活动覆盖完整。
- [ ] 动态需求、路由、社会互动、关系学习逐项通过，不依赖叙述证明。
- [ ] Ollama 探针与真实运行状态明确；无模型回退和故障注入通过。
- [ ] 数据授权、划分、校准、基线、消融、区间和经验验收状态可审计。
- [ ] 回放、恢复、重复运行、版本拒绝和隐私生命周期通过。
- [ ] 性能预算实测，资源与调用报告完整，未擅自降低场景规模。
- [ ] CLI、配置、运行指南、阶段报告和示例输出可交给下一位开发者使用。
- [ ] 所有“通过”有命令和证据；所有未验证、阻塞或延期项明确记录。
- [ ] 插件能力清单、唯一时钟、失败关闭及崩溃窗口恢复有对应证据。
- [ ] 整数金额分段/跨日/恢复结算一致，旧账本没有双写。
- [ ] P1 世界隔离、准入、恢复单写入与跨引擎比较门控通过。
- [ ] 交通配对实验与独立冻结的非退化 gate 通过；全 WAIT 负例被拒绝。
- [ ] 候选覆盖、LLM 接入合规和增量收益分别报告，不把接入成功当作收益。

## 27. 外部技术参考与维护

仅将官方接口资料用于兼容设计；本任务书中的数值预算、机制方程、阶段与验收阈值属于工程设计，不是这些参考资料证明的科学结论。

- [Ollama Chat API](https://docs.ollama.com/api/chat)：请求/返回接口。
- [Ollama Structured Outputs](https://docs.ollama.com/capabilities/structured-outputs)：结构化输出配置及本地验证方式。
- [Ollama gemma3n:e4b 模型页](https://ollama.com/library/gemma3n:e4b)：本地模型标签与运行入口。

以上接口资料核对日期为 2026-11-15；实施者仍需通过本机版本和探针确认。原对话提及的调查数据与研究性能数字不直接转为本项目验收事实；数据接入时重新核查具体版本、可用字段、授权和适用人群。


