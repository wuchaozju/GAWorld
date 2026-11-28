# HBE P0 仓库评估与集成决策


日期：2026-11-16。基准：Dev / 24a5ac3c63c2fc6aece8e000449f89533939324f。
开始时只有已批准的 v1.1 提案未跟踪；不覆盖用户资料、城市或既有运行。
Python 3.12.9，ruff 0.16.7。依赖采用 requirements.txt 范围约束，没有主项目锁文件；冻结运行环境版本另写 manifest，不升级依赖。

## 基线证据

原始日志位于 output/hbe-implementation/p0/（不提交生成产物）。

| 命令 | 退出码 | 结果 |
|---|---:|---|
| python -m pytest --suite core -q | 0 | 522 passed, 1 skipped, 1006 subtests；79.47 秒 |
| python -m pytest tests/test_line_budget.py tests/test_kernel.py tests/test_sim_pipeline.py -q | 0 | 31 passed, 2 subtests；0.28 秒 |
| python scripts/lint_ratchet.py | 0 | 无变更 Python；969 findings，438 unformatted；ruff 版本不同，总量未强制 |

跳过项为缺 openapi-spec-validator；96 warnings 主要为旧绘图字体等，不能归为新回归。核心套件实际运行了 mock LLM 的 tests/test_e2e_smoke.py::TestRunSimulationSmoke::test_run_one_day_two_agents，临时复制输入，未运行付费模型。

## 实际调用链与状态所有权

`generative_city_sim.run_simulation` → validate_runtime_config → build_kernel → builtin_plugins → build_agent/set_agents → registry.setup_all → 日循环 clock.start_day → 时间线 clock.advance → StagePipeline.run_step。
管线：prepare/appraise/perceive/interrupts/plan/adjust_activity/move/select_action/reflect/update_state/broadcast/memorize/record。
`_stage_update_state` 与领域钩子直接修改 Agent 字典；`_stage_memorize` 调用关系/习惯及记忆函数。模型调用数随事件、配置和日程变化，现有 smoke 检查调用类别，没有固定总数；不虚构精确调用数。
旧调度按日、HH:MM 时间线推进，默认无固定 tick 分钟。全局 random/NumPy 在入口设种子；core.runner.parallel_map 默认串行，显式并发时不保证全局随机流顺序。旧 Agent、经济插件和独立记忆文件分别写状态，没有覆盖全部领域的共同事务。

| 能力 | 实际文件/符号 | 适配与兼容/回退 |
|---|---|---|
| 时钟 | kernel/clock.py::Clock | 增加秒级方法，旧 advance/snapshot 不变；新模式用唯一上下文时钟 |
| 插件 | kernel/registry.py::Plugin；kernel/context.py::build_kernel | HBE 插件在受限装配中安装；未知钩子/插件预检拒绝，旧装配保持原样 |
| Agent/Profile | core/agent.py::Agent；sim/_stages.py | 保留来源 ID、身份与字段；新运行适配为只读观察，原 CSV 不改 |
| 动作 | kernel/controller.py::Controller.validate | 旧异常为无意见，不复用于 HBE 提交；纯规则按适配合同复用 |
| 空间 | world/plugin.py::VenueCapacityPlugin | 既有即时/在途容量与新区间预留语义不同；首版合成图独立输入，不双写旧地图 |
| 经济 | economy/finance.py；economy/plugin.py | 旧浮点金额仅导入时转换；新执行器整数账本是此运行唯一来源，旧日结不启用 |
| 事件 | events/impact_plugin.py；events/appraisal.py | 旧直接写情绪不能加载；适配只复用规则计算，客观变化不被主观评价缩小 |
| 需求/学习 | cognition/realism.py::update_needs/update_habits_from_episode/relationship_update | 禁止与新动力学同时写；稳定人格和历史输入只读保留 |
| 记忆/社会图 | memory/store.py、experience.py；social/network.py | 已执行事件派生投影；首版不冒充已实现旧检索同步 |
| 记录 | kernel/recorder.py::Recorder | 旧记录写失败只告警，保留旧路径；新事务日志导出供它的读者适配 |
| LLM | llm/providers.py::call_llm | P1 不调用、不创建网络客户端；P2 预算/usage 适配；无模型禁止隐含摘要调用 |
| 运行权限 | apps/runs.py；apps/world_paths.py；accounts/ownership.py | P1b 接入服务层准入和世界权限；P1a 只合成隔离目录，未接入不得开放服务器启动 |
| 实验/结果 | parallel/runner.py；research/evaluate.py；core/comparability.py | 模式/机制/指标版本比较门控，默认关闭不自动加 Epoch |

## ADR-01：模式、插件和文件边界

新增业务归 gaworld/human_behavior/，使用 kernel.Plugin、build_kernel、Clock；不创建第二套独立运行时内核。HBE 的权威状态属于该运行的事务库；SimContext 中只持有同一执行器和只读投影。旧人口/城市/存档只读。运行创建时冻结模式；禁止旧钩子并行写入。入口用薄路由，不在根入口内联业务逻辑。
默认 human_behavior 缺失/关闭走旧代码；若运行入口尚未适配完成，明确拒绝 enabled，而不是偷偷运行 legacy。未实现模块 true 报 UNSUPPORTED_FEATURE。首版不支持分布式、fast-forward、多人实时动作和第三方插件。

## ADR-02：事务和恢复

采用 Python 标准库 SQLite，单逻辑提交者，BEGIN IMMEDIATE、foreign keys、synchronous FULL。版本化实体、增量事件、任务队列、幂等记录在同一提交。数据库为唯一持久事实源；只读实体缓存来自提交结果。回放只应用已存 Delta，不重新运行策略。输出 JSONL 是可重建投影。
存储失败回滚、停止；校验异常拒绝提交。恢复在原谱系锁下创建恢复目录，沿用逻辑 run_id；数据库 backup 创建一致检查点。进程强杀验证不宣称断电硬件故障已验证。

## ADR-03：时钟、金额、随机流

时钟复用 kernel.Clock，秒数按固定 epoch + timezone 转为旧 day/time 字段，旧 snapshot 字段不改。事件按 (time,microstep,phase,sequence) 排序。所有随机选择使用用途/主体/逻辑键派生种子，不依赖线程顺序或全局 random。
金额整数分，按累计精确应计值取整后减已结算，不对每个片段独立舍入；退款对称处理。家庭共享账户仅一条实体。未完成活动不提前发完成奖励。

## 状态和适用限制

P0 静态映射与必要基线完成；后续每个能力仍按 v1.1 独立验收。未读取/打印密钥或原始个人数据。未验证真实模型、真实数据、服务器集成、100×30 性能或 HBE 恢复。P1 先执行 docs/plans/2026-11-16-hbe-implementation.md；每阶段更新实际证据，不能凭此评估称 P1 完成。
