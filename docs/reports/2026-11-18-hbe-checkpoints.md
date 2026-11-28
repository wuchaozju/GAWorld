# HBE 自动检查点与恢复校验


本批次落实 P1 的自动备份、已提交内容校验及恢复证据。完整 P1 尚未验收，真实行为验证仍为 empirical_pending。

## 当前行为

- `simulation.checkpoint_every_events` 默认为 10000。`checkpoint_at_day_boundary` 默认为 true，在跨入下一本地日期后的首个已提交事件处备份；没有为午夜插入新的行为事件。另在正常结束和有序停止时备份。
- `checkpoints/index.json` 原子发布最近两份 SQLite 备份。每份包含全部实体、活动、预留、未来事件队列和幂等提交历史；索引记录流式 SHA-256、commit_index、event/state hash、仿真时刻、run/world/owner 及代码/配置/输入指纹。
- 备份文件和索引分别经 fsync 后替换，POSIX 另同步父目录。仅在新索引发布后清理超出保留数量的旧备份；崩溃可能留下未发布临时文件或孤立备份，它们不会被选中。
- 恢复前检查实体内容哈希、权威 state_root、完整事件哈希链及回放结果，并核对最新已发布检查点确实是源提交日志的一个前缀。随后复制完整事务数据库，因此检查点之后已经提交的事件仍然保留。
- 恢复来源 commit_index 与 source_checkpoint 写入新 manifest。已发布检查点损坏报 CORRUPT_CHECKPOINT；已提交状态或日志损坏报 CORRUPT_LOG。不会以回退旧备份的方式隐藏已提交内容的损坏。
- 服务端的备份间隔至少 1000 个事件；CLI 允许较小的正整数，便于故障注入。原有服务端人口/天数/人日限制继续适用。
- 服务模块解除对离线 runtime/resource 的导入依赖，普通服务启动不因引入 HBE 路由而提前加载平台专用性能统计模块。该隔离有独立子进程测试；不代表 HBE 已完成所有操作系统验收。

## 测试与产物

`python -m pytest tests/test_hbe_*.py tests/test_kernel_filelock.py tests/test_line_budget.py -q`：**72 passed、2 subtests passed**，13.26 秒；日志 `output/hbe-implementation/p1-checkpoint-tests.log`。

11 个检查点测试覆盖：自动调度、保留数量、恢复身份及来源、损坏备份/索引/state_root/entity hash、日期开关，以及四个真实子进程强杀窗口：备份替换前后、索引发布前后。故障发生在第二次备份，因而既有已发布检查点，也有后续已提交事务；恢复结果与连续运行的完整状态和事件逐条相等。

独立审查复跑检查点测试 11 passed，并额外验证同一来源连续恢复两次成功，检查点文件 checksum 不变。未发现阻断问题。

保留的一组真实 CLI 产物：

- 原运行：`output/hbe-implementation/checkpoint-quick-v2/`
- 回放：`output/hbe-implementation/checkpoint-replay-v2/`
- 恢复：`output/hbe-implementation/checkpoint-resume-v2/`
- 命令日志：`output/hbe-implementation/checkpoint-cli-smoke.log`

10 人 × 2 天、478 个 Episode；硬违规 0，基础质量检查通过；run/replay/compare/resume/compare 五条命令均退出 0。原运行与回放、恢复分别通过 exact 比较。该次运行记录耗时 1.15 秒、进程 RSS 峰值 42,172,416 字节、模型请求 0；这是小规模合成测试，不外推到 100×30 性能验收。

当前新模块 mypy（follow-imports=skip）16 个源文件通过；ruff 检查通过。服务集成批次的 core 522 passed 及真实 HTTP 证据见 `2026-11-17-hbe-service-integration.md`，本报告不把两个重叠测试集合相加。

## 验收边界

强杀测试证明的是进程中断恢复；没有模拟断电、磁盘控制器故障或文件系统硬件损坏。恢复以完整事务数据库为权威，尚无“丢失权威数据库后只凭检查点及外部日志重建”的接口。精确午夜 hook/所有 phase 仲裁、投影写到一半的全部故障窗口、冻结的分组质量 gate、正式规模配对实验以及完整 Schema 仍待补齐。

v1 数据库仍不自动迁移。历史 100×30 成绩不作为本批次代码指纹的性能证据。P2–P5 的未实现部分继续保持明确标记。
