# HBE 分阶段调度与公平仲裁实施计划


目标：落实 v1.1 §6.1、§6.2、§6.5 中事件阶段与容量竞争的可恢复执行部分。

沿用已批准方案与当前 checkout，在本会话按 TDD 实施。保留单写入事务与默认 legacy 行为。完整午夜慢变量/学习、phase 4 消费位点与全量 Schema 不在本批完成声明内。

- [x] 在 tests/test_hbe_scheduler.py 写失败用例：同秒先完成/外生再观察，所有 phase 2 意图落盘后才 phase 3 启动；容量一席竞争与共享账户争用不超卖；紧急类别、等待起点、种子及稳定 ID 排序不依赖队列插入顺序。
- [x] 新增 gaworld/human_behavior/scheduler.py：queue_event() 按当前位点规范化同秒回插到下一 microstep、未来重置 0；EventScheduler 负责队列选择、阶段提交位点和持久化意图，保留最多 100 microstep 的诊断边界。
- [x] 修改 execution.py 的 _commit：事件消费、scheduler 位点及业务状态同一事务；启动重验证价格/位置/账户/容量，拒绝后创建合法正时长等待；等待起点跨重试保留，成功启动重置。
- [x] 修改 runtime.py 使用调度器逐事件执行，保持完成到 horizon 结算语义。配置冻结 max_microsteps_per_timestamp（1–100），manifest 记录调度机制版本。
- [x] 运行 pytest tests/test_hbe_scheduler.py -q 确认先红后绿；真实 CLI 进程在 phase 2/phase 3 提交间强杀，恢复后状态与完整事件逐项相同；微步超限留下失败诊断。
- [x] 运行全部 HBE 回归、core、ruff/mypy/lint ratchet；独立审查；实际 quick 配对并保存报告。新调度改变事件日志和竞争语义，不沿用上一版本 MVP 性能结论。

回退：恢复本批调度模块及挂接代码的前一版本；新旧运行不跨代码指纹续跑。不修改已冻结质量门槛，不迁移或删除旧产物，不提交共享 checkout 的其他改动。

验收结果：调度专项 16 项、最终 HBE/文件锁/行预算 105 项及 2 subtests、core 522 项及 1056 subtests 通过（core 跳过 1 项可选 OpenAPI validator）。mypy 23 文件、ruff/format/lint ratchet 通过。独立审查三项发现已修复复核；实际 quick 两组通过，当前代码指纹与报告一致。完整记录见 docs/reports/2026-11-20-hbe-scheduler.md。
