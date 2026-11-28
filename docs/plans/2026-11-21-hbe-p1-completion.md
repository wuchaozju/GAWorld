# HBE 完整 P1 实施与验收计划
> **类型**：实施计划 ｜ **状态**：✅ 可用 ｜ **更新**：2026-11-26 ｜ [文档索引](../README.md)


用户明确要求将 P1 做完整；不以另一局部续批替代。基准：docs/proposals/2026-11-16-human-behavior-engine-spec-v1.1.md，P1a/P1b/P1c、T02–T11、T24–T26、T28。原规格与历史失败证据保持不变。

- [x] 逐项审核 P1 要求，形成 requirement_id / command / input_version / exit_code / evidence / limitation 验收矩阵，未通过不得算 pass。
- [x] 日边界：到期完成/资源释放 → 跨日活动累计结算 → 日计数重置 → 新日观察；phase 4 日投影有事务消费位点，disabled 学习明确无更新。测试午夜并发、边界恢复、零重复结算。
- [x] 输出：原子生成完整事件、决策、片段、账本、15 分钟采样、状态、报告、性能与路径映射；生成中断后恢复重建。事件 envelope/运行元数据与能力版本齐全。
- [x] 数据：P1 profile/household/role obligation/parameter/provenance 的适配、字段来源与严格 Schema；现有居民 ID/人格/记忆保留，Decimal 导入资金且源文件不改写。合成输入覆盖成人职业/退休/家庭差异。
- [x] 执行：许可/义务、预留与拒绝/等待/替代/延期/取消/恢复语义，候选/触发链与版本化日程参数。审计全过程的物理、预算、角色/资源不变量。
- [x] CLI：fixtures build、fixture-dir、YAML 配置及解析后副本、test suite、benchmark profile、实际基准矩阵；未实现模块/命令明确拒绝。
- [x] 故障：真实运行提交前/持久提交后/投影中途/检查点替换前后强杀，resume 与不中断运行的账户、预留、队列、事件完全一致；损坏日志失败关闭。
- [x] 当前代码冻结后独立 quick、100×30 两组、同种子重复/回放/恢复验收；原预算不放宽，性能失败先诊断修复。
- [x] 权限/隔离/旧模式核心回归、独立审查及全部具体发现修复；最终命令、文档与验收矩阵核对。

默认无模型、无网络。按单个运行计算 600 秒 / 2 GiB MVP 预算。磁盘空间先核验，不删除其他任务产物；规模重复可用独立临时目录并保留完整校验摘要。所有不属于 P1 的功能保持 unsupported/empirical_pending，不能以禁用接口冒充已完成实现。

2026-11-24：207 项 HBE 回归通过；CLI legacy 核心回归 522 passed、1 skipped；完整 P1c 验收通过，详见 [本轮验收记录](../archive/2026-11-24-hbe-p1-acceptance.md)。
