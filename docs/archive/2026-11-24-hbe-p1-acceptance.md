# HBE P1 实施与验收记录（2026-11-24）
> **类型**：工程验收记录 ｜ **状态**：🗄 归档 ｜ **更新**：2026-11-26 ｜ [文档索引](../README.md)

本记录对应用户要求的完整 P1，依据 [v1.1 规格](../proposals/2026-11-16-human-behavior-engine-spec-v1.1.md)。上一轮因重复编码完整路网触发性能预算；本轮复用路网规范字节与版本映射，并用未缓存参考实现核对观察、状态和事件。本轮完整 P1 工程验收通过。P2–P5 与真人经验验证不在本次完成声明范围内。

规模运行完成于 2026-11-24；2026-11-26 复核代码、服务接入和依赖快照未改变，补做功能注册、行数预算和文档集成检查。

## 版本与证据位置

- 当前冻结代码：`d918396dfa8e441821132e1963c3b8ba45f08ed4909d0f8609cf3ae8b56024ce`。
- 当前证据：`output/hbe-implementation/p1-final-20261124/`，含对应源码快照 `frozen-source.tar.gz`、服务接入快照 `integration-source.tar.gz`，其 SHA256 记录在 `frozen-version.json`。
- 早期执行与中断证据：`output/hbe-implementation/p1-final-20261122/`。早期处理组 575.57 秒、1,346,912,256 字节 RSS；对照进程停止于第 18 天，退出码未知，**这轮配对不通过验收**。后续候选权限修复改变代码指纹，不能沿用早期运行数字。
- 历史大文件采用 gzip 无损归档，归档清单记录原路径、压缩路径、原始 SHA256 与体积；每份文件均校验了解压字节哈希。恢复用 `gzip -dk <文件.gz>`。未删除原始证据内容。

## 本次实现

所有正式逻辑在 `gaworld/human_behavior/`，通过既有插件装配、秒级时钟、运行管理与所有权体系接入；默认旧引擎不变。

1. Profile、家庭、照护义务、参数和来源合同；只读 CSV 适配保留原 ID 和原始人格/记忆字段，缺失值明确标识。金额用 Decimal 转整数分，负债和共享账户不复制。
2. 可见观察、只读候选、版本检查与纯校验；未知住宅不进入候选，不能查看未来事件或他人账户。决策、拒绝、重试和执行通过持久事件 ID 关联。
3. 五阶段队列与同秒 microstep；午夜先结算、重置预算，再生成新观察；phase 4 日投影记录消费位点。需求、学习、模型仍关闭。
4. 坚持、替代、延期、取消和恢复；延期不提前占资源，等待有实际时长，恢复创建新 action 并继承剩余工作，取消等待清理关联延期任务。每次触发最多重规划两次。
5. 整数累计结算、完成奖励、部分退款、幂等与固定执行费率；执行中改价不追溯改写已开始行动。历史审计检查实际付款主体、对手账户、路线、位置、费率、预留、容量和时间片段。
6. 原子事件、决策、账本、收据、预留、15 分钟轨迹和输入合同导出；到期未完成的行动标为 `ongoing_at_horizon`。回放清单只列出已物化文件。
7. JSON/YAML、冻结夹具、真实测试套件与配对基准 CLI；预启动拒绝未适配插件。跨引擎声明比较只适配请求数、墙钟和运行规模，未知语义标为 `not_evaluated`，不允许样本池化。

## 已完成的基础检查

- 冻结版本 HBE 回归：207 passed，55.49 秒。
- 实际 `./tools/hbe test --suite legacy`：522 passed、1 skipped、1058 subtests passed；跳过原因为未安装 `openapi-spec-validator`。
- quick 两组通过；缓存修改前后权威状态、活动片段、账本、指标及规范化事件完全相同。
- Ruff 检查、63 份文件格式检查、38 份 HBE 源文件类型检查通过；lint ratchet 未发现新增问题。
- 独立缓存审查无具体发现，另跑 5 项缓存合同测试通过。
- 功能注册、行数预算和文档集成检查：13 passed、94 subtests passed。
- 文档链接检查：0 断链；完整输出见 `doc-links.log`。

## 本地规模验收结果

| 独立过程 | 子进程墙钟（秒） | RSS 峰值（GiB） |
| --- | ---: | ---: |
| treatment | 375.77 | 1.245 |
| control | 487.88 | 1.247 |
| repeat | 491.03 | 1.254 |
| resume | 423.22 | 1.262 |

各运行均满足 600 秒、2 GiB 上限，模型调用和 Python socket 尝试次数均为 0。处理组和对照组分别覆盖 100 人 × 30 天，硬约束违规为 0，冻结非退化门槛通过。

事件回放、独立重复运行、真实崩溃退出 77 后的 CLI resume 均与处理组参考完全一致：240209 条规范化事件，最终状态 SHA256 与规范化事件 SHA256 分别相等。比较只排除运行 ID 及其哈希链后果，不排除业务字段。

机器：Darwin 25.5.0 / arm64 / Python 3.12.9；以上是本机离线合成基准，不是生产负载或模型延迟评估。

逐命令、退出码、输入版本、证据和限制见 `output/hbe-implementation/p1-final-20261124/acceptance.json`；规模对比详见同目录 `scale-verification.json` 和 `mvp/paired_report.json`。通过比较的重复/重放/恢复临时目录已清理，保留哈希、清单、校验、性能和日志；参考处理组保留原始数据库、事件及产物，归档文件可按 archive.json 恢复。

## 验收矩阵

| 要求 | 验证入口 / 证据 | 状态 |
| --- | --- | --- |
| T02 Schema、单位、版本、来源 | `test_hbe_contracts.py`、`test_hbe_schemas.py`、`test_hbe_population_contracts.py`、`test_hbe_event_envelope.py` | 程序测试通过；见 all-tests.log |
| T03 人口与家庭 | `test_hbe_population_contracts.py`、`test_hbe_review_regressions.py` | 程序测试通过；见 all-tests.log |
| T04 观察与环境 | `test_hbe_observations.py`、`test_hbe_observation_cache.py` | 程序测试通过；见 all-tests.log |
| T05 调度、事务、状态机 | `test_hbe_scheduler.py`、`test_hbe_storage.py`、`test_hbe_boundaries.py` | 程序测试通过；见 all-tests.log |
| T06 硬约束 | `test_hbe_execution.py`、`test_hbe_history_audit.py`、竞争席位/共享账户测试 | 程序测试通过；见 all-tests.log |
| T07 日程与时长 | 6000 次独立分布抽样、11 活动实际执行、质量正负例、规模运行逐人覆盖 | 通过；见规模结果 |
| T08 中断与恢复选择 | `test_hbe_recovery_choices.py`，同秒取消与等待中断回归 | 程序测试通过；见 all-tests.log |
| T09 故障、回放、恢复 | 真实子进程提交前后、导出中途、检查点替换/索引前后强杀；规模重复/回放/恢复 | 通过；见规模结果 |
| T10 CLI 与完整产物 | `test_hbe_cli.py`、`test_hbe_cli_contract.py`、规格 CLI 实际执行 | 程序测试通过；见 all-tests.log |
| T11 / T28 配对与非退化 | quick、100×30 treatment/control、冻结 gate 和全 WAIT 负例 | 通过；见规模结果 |
| T24 插件能力与时钟 | `test_hbe_capabilities.py`、秒级/午夜合同、core | 程序测试通过；见 all-tests.log |
| T25 权威存储与金额 | 故障矩阵、分段/退款/改价测试、历史审计 | 程序测试通过；见 all-tests.log |
| T26 世界隔离与比较 | HTTP/所有权/双写入拒绝、跨模式拒绝池化、声明指标适配 | 程序测试通过；见 all-tests.log |

独立审查发现并修复了家庭反向引用、缺失值来源、混合 run 回放、错误付款账户、账本删除遗漏、参数声明不一致、载荷错误码、同秒取消顺序、残留延期和重试换人等问题。已补对应失败复现与通过测试；审查不代替规模验收。

## 限制

- 这是合成工程机制验收，`empirical_status=pending`；不代表真人拟合、现实因果效应或政策有效性。
- `social` 在 P1 中是可执行活动标签，不代表 P3 共同互动、关系或学习机制。
- 现有 CSV 的原始字段被保留，职业被映射为有限执行角色；来源本身未经独立核实，不补造缺失事实。
- Python socket 和 `call_llm` 防护不是操作系统网络字节监测；真实模型未调用。
- 源码快照与依赖版本可定位本次实现，但依赖清单不是逐 wheel 哈希的完整供应链锁文件。
- 核心回归通过 522 项；既有 OpenAPI validator 依赖缺失导致一项跳过，绘图字体警告未改。规模数字见本记录。


## 2026-11-26 存储归档补记

P2 大规模验证前，将本任务 `output/hbe-implementation/p1-final-20261124/mvp/treatment/` 中7个大文件无损压缩为同名 `.gz`，共3,980,593,703字节原始数据。每个文件均先比较原始 SHA-256 与完整解压后 SHA-256，一致后才移除原始副本；映射和哈希在该目录 `archive.json`，执行结果在 `output/hbe-implementation/p2-20261126/archive-p1-evidence.log`。原验收结论、冻结源代码、清单和小型报告未改写。需要原路径时，可在有足够空间的情况下使用 `gzip -dk <file>.gz` 恢复，并按归档清单再次校验。
