# HBE 分阶段调度与公平仲裁验收


日期：2026-11-20。对应 v1.1 §6.1、§6.2、§6.5 的事件执行部分。完整 P1 仍未完成。

## 本批实现

旧驱动在 phase 2 生成意图后立即启动行动，同秒居民竞争资源时受到决策遍历顺序影响。新驱动将观察和意图持久化为 phase 2 的 `IntentProposed`，再在 phase 3 选择意图、重验并启动。同一 timestamp/microstep 的全部 phase 2 意图在任一 phase 3 启动前落盘；phase 0 完成/释放与 phase 1 道路更新先于新观察。正式代码位于 `gaworld/human_behavior/scheduler.py`，通过现有执行器与运行驱动集成。

调度位点 `meta:scheduler`、当前队列项消费、业务状态变化在同一事务中提交，位点同时进入事件 payload。恢复从数据库读取待启动意图及最后提交位点，不重新生成已提交意图。启动记录保留原 phase 2 的 observation_hash；启动失败转为等待时记录实际回退观察。

同秒回插到较早 phase 的新事件进入下一个 microstep；同 phase 或更晚 phase 保留当前 microstep；未来时间从 microstep 0 开始。配置 `simulation.max_microsteps_per_timestamp` 默认 100，接受 1–100，计数范围是 0 到上限减 1。超过边界报 `MICROSTEP_LIMIT`，保留未消费队列与上一个已提交位点，在运行目录写入 `scheduler_failure.json`。它目前是本地运行诊断文件，尚未增加服务端下载别名。

仲裁规则版本为 `hbe-fairness-v1`：紧急类别（0 紧急、1 普通、2 低）→ 等待起点（更早者优先）→ 固定种子、当前秒和居民 ID 的哈希键 → 居民 ID → 队列 ID。ActionIntent 默认 urgency=1；当前 Routine 全部使用普通类别，不推断未实现的需求紧急程度。合法回退 WAIT 保留等待起点，成功启动非回退行动后清空。身份与容量、预算、路线、地点等仍由执行器在启动时重验；共享账户不会按多个旧观察重复花费。

SQLite 的 `queue_arbitration` 部分索引直接选取下一位，避免每个启动都读取剩余整批意图。独立复核的 EXPLAIN QUERY PLAN 确认使用该索引且不做临时排序。这是查询路径证据，不是大规模吞吐结论。

## 修复的边界问题

- 重复完成通知返回原收据后，也必须消费此次队列投递，否则可能持续占据队首。新增 `DuplicateEventIgnored` 原子推进位点并删除该投递，账户与活动片段不重复结算。
- 同一队列 ID/值多次重新入队时，消费键加入提交前的权威 head index，区分投递世代；在单写入模型下，提交前崩溃重试仍从相同 head 开始。
- 已在关闭场所中的居民可以原地等待；WAIT 仍受活动地点与不瞬移约束，但不要求营业窗口覆盖等待区间。关闭场所内的消费/工作并未因此放行。

以上均先复现失败，再修复并保留回归。独立审查发现的关闭场所等待、整批仲裁读取、重复投递消费键三项问题已全部复核关闭。

## 验证证据

- 调度专项 16 项通过（1.27 秒），`output/hbe-implementation/scheduler-tests-final.log`。包括最后一席竞争、队列反向插入、紧急/等待/种子排序、共享账户、同秒完成与外生更新、microstep 循环边界、重复完成通知、关闭场所等待。
- 两处真实 CLI 子进程在已提交 phase 2 / phase 3 边界以退出码 77 强杀；恢复与不中断参考的最终全状态、完整事件逐项一致。该证据包含待启动意图恢复，不是仅比较输出日志文本。
- 最终 HBE、文件锁、行预算回归：105 passed、2 subtests passed（30.04 秒），已包含重复投递修复；日志 `output/hbe-implementation/scheduler-hbe-final.log`。
- core：522 passed、1 skipped、1056 subtests passed（77.32 秒）；可选 OpenAPI validator 未安装导致跳过，原有字体警告保留。日志 `output/hbe-implementation/scheduler-core.log`。
- mypy follow-imports=skip：23 个源文件通过；ruff 与 lint ratchet 无新增问题。

实际 quick 配对输出：`output/hbe-implementation/quick-scheduler-v1-20261120/`。每组 10 人 × 2 天，编排退出 0，passed=true；处理组 1.4795 秒、RSS 42745856 字节，对照组 1.4361 秒、RSS 42139648 字节，各 477 个活动片段。硬约束、冻结分组质量门槛、配对差异与工程预算检查通过；两组零模型请求、零 Python socket 尝试。网络记录仍是 Python 操作级证据，非操作系统字节监测。

冻结代码指纹：`74f7733920745bc6a7ddfa0510d1100d9e023942fde4f91d6b7d154cfd349264`。

## 兼容性与剩余范围

本批明确改变 HBE 的事件日志与资源竞争顺序，不称为行为保持优化。legacy 默认插件与执行路径不变，HBE 默认关闭，不新增默认运行 comparability epoch。运行 manifest 增加 scheduler_version / fairness_version；旧代码指纹的产物保留，不支持跨代码版本直接恢复。

上一版本 100×30 配对已通过，但不能作为此指纹的规模验收结果；本批只重新完成 quick。完整午夜结算后的慢变量/学习更新与每日预算重置、phase 4 投影消费位点、全量 Schema/来源适配、其他故障窗口及导出合同仍未齐。现有跨日检查点仍是新日期首个提交处的备份，不能称为完整午夜阶段仲裁。真实行为有效性保持 pending。

回退时使用本批之前的代码与其原有运行目录；新旧运行不互相覆盖，不删除失败记录，不自动迁移状态。
