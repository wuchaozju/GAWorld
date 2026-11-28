# HBE 执行对象严格契约验收


日期：2026-11-21。实现版本：`hbe-execution-contracts-v1`，记录于 manifest.execution_contract_version。对应 v1.1 §4/T02 的当前执行层续批，完整 T02 与 P1 尚未完成。

## 本批实现

新增 `gaworld/human_behavior/schemas.py`，为当前实际写入的 agent、account、location、edge、action、episode、decision、queue 与五类 meta（time/simulation/rules/quality_gate/scheduler）建立严格验证器。必需字段、允许的可选字段、未知字段、版本、布尔与整数、正区间、枚举、身份键及关键跨字段约束均在写入前检查。初始对象允许省略 schema_version/version，由现有存储路径补入 1；显式版本不能用布尔值伪装整数。

当前执行切片的主要约束：

- 账户余额为整数分，额度和预留非负，余额与额度足以覆盖预留。
- 场所容量合法、占用者和预订者无重复、无同时在场与在途、营业窗口有序且无重叠；路线时长为正整数、票价为非负整数、开放状态必须是布尔值。
- 行动开始/结束/结算位点一致，已结算金额不超过预留总额，终态与剩余时长一致；活动片段必须是正的实际区间。
- 队列类型与 phase 一致，待启动意图的紧急类别、等待起点、观察哈希和公平规则版本合法。microstep 字段允许非负整数，由调度器按运行配置处理上限及失败诊断。
- `ActionIntent.from_record()` 将缺字段、未知字段及非法嵌套值统一转为 HBEError；非旅行意图不能携带路线，内部队列不能作为 expected_versions 的目标。
- 尚未实现的 memory/relation/obligation/interaction 对象明确报 SCHEMA_UNSUPPORTED，不能用空字典伪装成功。

事务先在 SQLite 事务内应用完整变更，再检查变更对象的引用目标；所有检查通过后才提交。引用可以指向同一事务新建的对象，因此不受实体 ID 写入排序影响。删除非队列对象时检查剩余引用；原子迁移引用后删除可通过，悬空引用使整笔事务回滚。队列消费不做全库反查，所有当前 Schema 均禁止把内部队列作为实体引用。回放每个完整事务后使用相同引用验证，并验证同一套对象形状。

存在性校验不替代所有业务一致性：完整 Household 双向关系、来源注册与许可、Profile/Observation/EventEnvelope 等 spec 对象适配仍待补齐。本批保留现有切片的字段命名，不宣称它们已覆盖规格表中全部字段。

## 发现与修复

初始 30 个新用例中 29 个失败，验证了原校验缺口。接入后首轮 135 项相关回归中仅一项失败：旧缓存测试删除了一条仍被未来外生道路事件引用的边。新校验正确拒绝该删除；缓存测试改用无外生事件的夹具，并另保留“被引用边不可删除”的反例。

独立审查发现两项漏洞，均先复现失败，再修复复核：

1. 待启动意图可引用 queue:* 的版本，而频繁队列消费跳过反向扫描；现明确禁止此类内部版本目标。
2. max_wait_fraction=10**400 是合法 JSON 整数，但旧 math.isfinite 调用会触发 OverflowError；现先验证区间，再进行有限性检查，返回稳定 CONFIG_INVALID。

## 验证证据

- 最终 HBE、文件锁与行预算回归：156 passed、2 subtests passed，35.88 秒；`output/hbe-implementation/schemas-hbe-verified.log`。
- core：522 passed、1 skipped、1056 subtests passed，78.24 秒；可选 OpenAPI validator 未安装导致跳过，原有字体警告保留；`output/hbe-implementation/schemas-core.log`。
- 独立审查最终重跑 Schema/intent 契约组合：54 项通过，无剩余范围内发现。
- mypy follow-imports=skip：24 个源文件通过；ruff、定点格式检查与 lint ratchet 无新增问题。lint 环境为 ruff 0.16.7，与历史 baseline 的 0.17.0 不同，ratchet 未强制比较全库 totals。
- 所有既有实际子进程崩溃、检查点、回放、phase 2/phase 3 恢复和服务权限测试纳入上述相关回归。

实际 quick 配对：`output/hbe-implementation/quick-contracts-v1-20261121/`，每组 10 人 × 2 天，退出 0、passed=true。处理组墙钟 1.5966 秒、对照组 1.5960 秒；两组峰值 RSS 均为 44744704 字节。硬约束、冻结质量门槛、配对差异和工程预算均通过，模型请求和 Python socket 尝试均为零。

当前代码指纹：`91447439ebb1ac1664a7c16193643b2e7e3c15d34c5f335f88eb9654b2deac80`。运行完成后已核对它仍与工作区代码一致。

与上一调度版本相同种子 quick 逐字节比较，两组 state_final.json、events.jsonl、metrics.json、validation.json 全部相同。证据：新运行目录的 `previous_valid_fixture_equivalence.json`。该结果只说明合法合成夹具在本批校验改造前后保持一致，不代表所有输入或现实人群等价，也不绕过 CLI 对跨代码指纹比较/恢复的限制。

## 兼容性与下一步

新增校验不迁移、覆盖旧产物。历史不合法对象可能被拒绝；HBE 续跑仍要求相同代码指纹，不能将旧运行自动升级。legacy 默认路径与默认配置不变，未增加默认 comparability epoch。

本版本只重新完成 quick，100×30 仍需当前指纹验收。完整午夜与 phase 4、完整 spec 数据对象及来源适配、剩余故障/导出合同尚未齐，真实行为有效性保持 pending。回退使用本批之前的代码及其原运行目录，保留全部失败与验收证据。
