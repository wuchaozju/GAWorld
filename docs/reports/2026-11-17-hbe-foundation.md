# HBE 执行基础阶段记录（2026-11-17）


依据：docs/proposals/2026-11-16-human-behavior-engine-spec-v1.1.md。
本报告记录当前工程进展，**不是整份提案的完成声明，也不是 P1 验收通过声明**。

## 已落地

代码在 gaworld/human_behavior/；复用 kernel.Clock 和 Plugin，新增秒级时钟方法与可选非阻塞文件锁；旧接口默认行为保留。tools/hbe 是薄启动器，示例配置为 configs/hbe_offline_foundation.json。

SQLite 为当前离线运行的唯一持久事实源。金额使用整数分，预留和执行事件与未来完成队列一起提交。策略只能收到不可变观察；动作开始、实际区间、完成与中断分开处理。运行恢复验证代码/配置/输入、数据库初始化来源和回放状态，并获取排他谱系锁。

## 测试证据

证据目录 output/hbe-implementation/，生成结果不提交。

| 命令/证据 | 退出码 | 结果 |
|---|---:|---|
| P0 `python -m pytest --suite core -q` / p0/core-baseline.log | 0 | 522 passed, 1 skipped, 1006 subtests；79.47 s |
| 改动后 core / core-after.log | 0 | 522 passed, 1 skipped, 1006 subtests；65.61 s |
| HBE 六个测试文件 + kernel/filelock/line budget / foundation-tests.log | 0 | 60 passed, 2 subtests；3.04 s |

OpenAPI 跳过为既有缺 openapi-spec-validator；旧绘图字体警告未改。新增测试经历对应 red 日志后实现并转 green，不用 stub 替代 SQLite 或崩溃恢复。

复现并修复：

1. horizon 的完成事件被跳过，导致完成奖励和预留未结算。
2. 合法动作 ID 与另一居民的决策队列键碰撞。
3. 嵌套未知配置和错误类型被忽略。
4. 原回滚日志模式下只读监控导致 database is locked；采用 WAL 与有界 busy timeout，并保留真实读事务回归测试。
5. 恢复配置变更和错配数据库未被拒绝；现在核对输入指纹与数据库初始状态。
6. 活动写入者期间恢复阻塞等待；现在非阻塞拒绝。
7. completed 清单先于必要报告/性能文件落盘；现调整为最后发布。

## 阶段状态

| 范围 | 状态 | 说明 |
|---|---|---|
| P0 基线和静态集成评估 | 有证据 | 见 2026-11-16-hbe-repository-assessment.md；具体适配继续受阶段测试约束 |
| P1a 执行/事务/真实进程恢复基础 | 已有实现，验收未齐 | 当前已有测试不能代替全量 Schema、全部故障窗口及兼容合同 |
| P1b/P1c | 进行中 | 离线 quick 已运行；服务层权限、完整仲裁与正式配对/gate 尚缺 |
| P2/P3 | 未实现 | 配置显式拒绝启用 |
| P4 真实数据 | empirical_pending | 未接入授权真人数据 |
| P5 界面与完整交付 | 未实现 | 无部署，无自动服务重启 |

首次百人运行 mvp-first 因读写冲突失败，保留失败产物；不将其作为性能成功证据。后续运行结果在完成后追加，不以预估或正在运行代替通过。

## 百人三十天实际结果

命令：`./tools/hbe run --config configs/hbe_offline_foundation.json --output output/hbe-implementation/mvp-wal`，退出码 0。

- 100 人 × 30 天；79,028 个实际 Episode。
- 总主活动时间 259,200,000 秒（100 × 30 × 86,400），逐人无缺口/重叠。
- 耗时 487.48 秒（约 8 分 7 秒）；进程 RSS 峰值 1,169,735,680 字节（约 1.09 GiB）。
- 当前独立检查器：硬违规 0、基础质量检查通过、事件回放等于最终实体状态；货币总量 1,000,005,000,000 分守恒。
- 模型请求 0；经验状态 empirical_pending。无网络路径另有 socket.connect 禁用测试，性能报告没有把未测网络流量冒充测量值。
- 此运行采用启动时的代码指纹；后续数据库输入绑定修复和类型标注有单独测试证据，不声称已对最终文件指纹重跑全部规模实验。

结果：output/hbe-implementation/mvp-wal/{manifest.json,validation.json,metrics.json,performance.json,events.jsonl,episodes.jsonl,state_final.json,report.md}。

这次结果满足 v1.1 设定的单次离线人数/天数和初始时间/内存预算；**不等于完整 T11/P1c 通过**。尚缺的合同在使用说明和上方阶段表中列明。

## 最后检查与补充证据

- `python -m mypy gaworld/human_behavior --follow-imports=skip`：退出 0，12 个新源文件无问题。此命令不代表整个仓库 mypy 通过。
- `python scripts/lint_ratchet.py`：退出 0；无新增 lint 问题。当前 ruff 0.16.7 与基线记录版本不同，总量未强制，详情见 lint-current.log。
- 配对 quick 测试：实际完成的主路线/替代路线不同；受影响家庭少 15 分钟工资、节省 100 分票价，净差 -400 分，与夹具结算规则一致。此为模型内机制断言，不是现实效应。
- 全 WAIT 负例：时间覆盖和金额仍合法，但质量 gate 拒绝，避免“物理没违规”被误写成正常行为。
- 独立代码审查复核错配数据库修复通过，失败恢复不创建目标目录。

## 需求编号进度（非验收通过清单）

| 需求 | 当前进度 |
|---|---|
| T00–T01 | 已记录基线/调用链和 ADR；后续精确能力映射随实现更新 |
| T02–T04 | 部分实现：基本单位/只读观察/合成人口；全量 Schema 和旧人口适配未完成 |
| T05–T10 | 部分实现：事务/执行/恢复/基本 CLI；完整协议和导出合同未完成 |
| T11 | 已有 100×30 运行证据；完整 P1 验收未完成 |
| T12–T23 | 尚未完整实现；真实模型/真实数据不记通过 |
| T24–T26 | 部分实现：时钟/插件隔离、金额与恢复；服务准入/权限仍缺 |
| T27 | 未实现模型增益评估 |
| T28 | 已有 quick 配对与 all-WAIT 负例；完整冻结门槛和规模对照未完成 |


## 后续版本说明

本报告保留离线基础批次的历史状态和性能证据。后续服务入口、运行权限/准入、比较门控与 v2 事件完整性已在 `2026-11-17-hbe-service-integration.md` 单独记录；上文“服务权限仍缺”等描述仅对应本报告原批次。完整 P1 仍未宣告通过。
