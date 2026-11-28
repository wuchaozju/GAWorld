# HBE P1 离线引擎使用说明
> **类型**：开发与使用 ｜ **状态**：✅ 可用 ｜ **更新**：2026-11-26 ｜ [文档索引](../README.md)

HBE 是默认旧引擎之外的可选无模型执行路径。它运行合成成年人、家庭账户、活动、通勤中断和实际时间片段。完整 P1 工程验收已通过，具体命令、版本和结果以 [2026-11-24 验收记录](../archive/2026-11-24-hbe-p1-acceptance.md) 为准。单次运行的 `completed` 不代表 P2–P5 或真人行为验证通过；经验状态始终为 `pending`。

## 跑一个无模型实验

在仓库根目录执行，使用新的输出目录名；已有目录会拒绝覆盖。

```bash
./tools/hbe doctor --config configs/hbe_mvp.yaml --provider none
./tools/hbe run --agents 10 --days 2 --seed 20261115 --output output/hbe-quick-new
./tools/hbe validate --run output/hbe-quick-new
./tools/hbe evaluate --run output/hbe-quick-new
./tools/hbe replay --run output/hbe-quick-new --output output/hbe-replay-new
./tools/hbe compare --left output/hbe-quick-new --right output/hbe-replay-new --mode exact
```

`doctor` 检查配置与冻结质量门槛的正负例，不代替规模性能、完整恢复或经验验收。`replay` 从提交事件重建只读状态和事件投影，不重新运行策略或模型，也不生成可继续运行的数据库；继续运行应使用 `resume`。

生成冻结的 100 人 × 30 天输入并运行：

```bash
./tools/hbe fixtures build --scenario commute_disruption --agents 100 --seed 20261115 --out output/hbe-fixture-new
./tools/hbe run --config configs/hbe_mvp.yaml --fixture-dir output/hbe-fixture-new --provider none --agents 100 --days 30 --seed 20261115 --output output/hbe-mvp-new
```

JSON 和 YAML 都支持；YAML 需要 PyYAML。配置优先级为默认值、文件、白名单环境变量、CLI 显式参数。白名单仅有 `GAWORLD_HBE_AGENTS`、`GAWORLD_HBE_DAYS`、`GAWORLD_HBE_SEED`。解析后配置保存为 `config.resolved.json` 和 `config.resolved.yaml`；后者使用合法 YAML 的 JSON 写法。未知键、重复键、错误类型、非有限值和未实现开关会拒绝。指定夹具时人数、天数和种子必须一致。

## 配对基准与测试

```bash
./tools/hbe benchmark --profile quick --output output/hbe-paired-quick-new
./tools/hbe test --suite mvp --output output/hbe-paired-mvp-new
./tools/hbe test --suite contract
./tools/hbe test --suite unit
./tools/hbe test --suite integration
./tools/hbe test --suite fault
./tools/hbe test --suite legacy
```

`bench --suite quick|mvp` 是基准入口的兼容写法。quick 每组 10×2、60 秒上限；MVP 每组 100×30、600 秒上限，RSS 都不得超过 2 GiB。各组独立子进程，模型调用和 Python socket 操作被阻断并计数。

处理组关闭一条主通勤边，对照组只移除该干预；输入、配置、参数和质量门槛共同冻结。输出 `paired_report.json`、`paired_residents.csv`、中文报告和每组性能。门槛检查职业、家庭义务、日类型、活动覆盖、等待和义务完成；故意全 WAIT 的轨迹即使没有物理违规，也不能通过质量验收。

`run --control` 可独立生成无干预运行；冻结夹具不能用这个参数事后改写干预。`compare --mode exact` 比较兼容版本下的状态与规范化事件，仅排除运行身份及其哈希链后果。`metrics` 比较指标是否相等，不自动给出因果解释。

跨引擎必须使用 `compare --mode declared --declaration FILE`，声明 `hbe-legacy-operations-v1` 适配器、左右引擎与配置哈希。该适配器仅比较请求数、墙钟、人数和天数；没有共同来源或共同语义的字段为 `not_evaluated`，禁止合并成同分布重复样本。声明的预注册时间未经独立认证。

## 输入与来源

```bash
./tools/hbe fixtures import --csv /path/to/agents.csv --days 30 --seed 20261115 --out output/hbe-import-new
```

导入只读 CSV，识别 `id/agent_id`、年龄、`employment/occupation`、教育、人格和资金字段。原行整体保留在 `legacy_snapshot`，包括已有记忆字段；源文件不写回。缺失年龄、教育、人格等不会被标成观测事实。原职业字符串保留，执行角色映射为 worker/home/retired；无明确在职证据时不强行安排工作。成人以外的人群拒绝导入。

提供 `household_id` 时共用账户；同户冲突余额被拒绝，不能把家庭资金按人数重复入账。没有家庭字段时按独立家庭处理。金额用 Decimal 按 ROUND_HALF_UP 转为整数分，记录舍入差；初始负债通过相等信用限额保留，不制造可支配正资金。初始合成住处是输入假设，不伪造到达事件。

## 执行合同

- 唯一持久事实源是运行级 SQLite WAL/FULL。实体、事件、队列、预留、账本和消费位点原子提交；发布失败不继续使用分裂状态。
- 时钟按整数秒推进。同秒先完成/释放，午夜结算与计数重置，再执行外生变化、观察、资源仲裁和 phase 4 投影；反向阶段进入下一 microstep，最多 100。
- 观察不可变，只含自身及公开信息；不暴露未来干预、他人账户。候选不等于已获得资源；启动时重新检查角色、住宅许可、路线、营业时间、资金和容量。
- 工作、照护可以迟到或缺席，质量报告记录未履行；不会瞬移或重叠行动来强行满足义务。
- 11 个活动标签均能实际执行。`social` 是 P1 活动标签，不等于已实现 P3 共同互动。
- 坚持、替代、延期、取消经过执行器；延期只记录意向并实际等待，恢复使用新 action ID 和剩余工作量。取消等待会清理关联延期任务。每触发最多重规划两次，最终回到正时长合法等待。
- 活动成本按累计已发生区间结算，避免分段舍入差。执行费率在开始时锁定；之后改价适用于新行动。完成奖励只在实际完成时发放；部分退款有独立幂等请求，不会重复退付。

## 输出与恢复

运行目录包含 manifest、冻结输入/配置/能力/依赖、事件、决策、Episode、账本、收据、当前预留、15 分钟轨迹、最终状态、验证、指标、性能与报告。Profile、家庭、义务、参数和来源另有 JSON 导出。`ongoing_at_horizon` 表示只观察到终点，不冒充完成；15 分钟投影来自实际 Episode，不驱动仿真。

```bash
./tools/hbe resume --run output/hbe-interrupted --output output/hbe-recovered-new
```

恢复保留逻辑 run_id、世界和所有权，另记 recovery_attempt_id。代码、依赖、配置、输入、数据库身份和日志不兼容时拒绝；原写入者仍在运行时立即报 `RUN_BUSY`。检查点按事件数、精确午夜 phase 4、结束和有序停止生成，保留最近两份。恢复校验检查点前缀与已提交尾部，原目录保持只读。

当前 SQLite 与事件 envelope 为 v3；历史旧格式不自动迁移。若离线验收产物进行了无损归档，先按同目录 `archive.json` 指引 `gzip -dk` 恢复原路径，再运行需要数据库或原始投影的命令。原始哈希记录在归档清单中。

已测试真实子进程提交前/后、导出中途、检查点替换及索引发布前/后的强杀恢复；这不等于设备断电或存储硬件故障测试。

## 服务与范围

`/api/hbe/start`、`/runs`、`/run`、`/stop`、`/resume`、`/download` 复用现有登录、世界选择、队列和额度。写入要求世界所有者或管理员；公开世界中的私有运行仍只对创建者与管理员可读。后台子进程继承服务端身份，恢复保持单写入者。下载新增账本、收据、预留和轨迹时也执行相同权限检查。

目前没有新增 HBE Dashboard 视图，也没有启用需求情绪、LLM/Ollama、关系互动、学习或真实数据校准。它们属于后续阶段，开关显式拒绝，不会返回空成功结果。研究结论仅限本地确定性合成机制证据。
