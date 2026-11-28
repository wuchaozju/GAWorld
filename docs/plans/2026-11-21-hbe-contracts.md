# HBE 当前执行对象的严格契约续批


沿用已批准 v1.1 §4/T02，按 TDD 在当前 checkout 实施；保留 legacy 与其他未提交改动。

- [x] 在 tests/test_hbe_schemas.py 先写失败用例：缺字段、额外字段、布尔伪整数、非法枚举、负区间、错误队列阶段/意图、坏引用均拒绝；失败事务不留下实体或事件。
- [x] gaworld/human_behavior/schemas.py 为当前 agent/account/location/edge/action/episode/decision/queue 与已使用 meta 对象建立严格验证器；允许明确列出的可选字段，拒绝未实现对象，不补造未实现心理/社会行为。
- [x] contracts.py 接入验证器，ActionIntent.from_record 将非法记录统一转为 HBEError，检查 route/reason/版本引用；scheduler.py 使用该入口。
- [x] storage.py 在完整事务状态上验证引用，支持同事务前向引用及原子删除，拒绝悬空引用；replay 使用相同规则。字段验证不改变有效产物。
- [x] 跑 HBE 全部回归、类型/风格检查；真实 quick 配对和进程恢复测试；独立审查。
- [x] 文档登记当前契约版本、兼容边界与证据。完整 spec 的 Profile/Household/Provenance/Observation/EventEnvelope 等尚未逐项适配，不宣称全量 T02 或 P1 完成。

回退：恢复本批代码，保留各代码指纹的原目录，不迁移、覆盖或删除历史数据；不开模型/网络、不提交共享 checkout。

验收完成：156 项相关回归、core522 通过，独立审查两项漏洞已修复复核；quick 两组通过且合法夹具完整事件/状态/指标/验证与上一调度版本逐字节相同。详见 docs/reports/2026-11-21-hbe-contracts.md。完整 T02/P1 仍保持未完成。
