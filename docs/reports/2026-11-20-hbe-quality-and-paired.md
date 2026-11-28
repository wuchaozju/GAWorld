# HBE 分组质量门槛与配对交通验收


本批次继续已批准 v1.1 的 P1/T28。合成质量检查与配对实验已有实现；完整 P1 尚未验收，经验状态保持 empirical_pending。

## 冻结内容和适用范围

`gaworld/human_behavior/synthetic_quality_gate.json` 是 `hbe-synthetic-quality-v2` 的数值门槛。它以人工设计的合成夹具为依据：容量与资金充足、替代路线始终可达、每天个人护理 1800 秒、三餐共 5400 秒、睡眠 8–9 小时；有照护义务者在 18:00–18:30 完成 1800 秒。工作日 8:30 出发，主路线 8:45 到达，扣除午餐后工作 27900 秒；道路关闭日的预定义路线暴露者允许少工作 900 秒。等待及回退在这个可行夹具内应为零。

这些是合成机制合同，不是人类行为经验标准；没有真实性百分数。门槛在本次规模验收前冻结，不根据待验收结果修改。

- 每个完整居民日分别检查工作/照护窗口、睡眠/三餐/护理总时长、等待、活动覆盖、活动转换、单段时长、回退次数和居民自身起床锚点。
- 汇总按职业 × 照护义务 × 工作日/周末分组；同时保留逐人逐日指标和失败原因。
- 门槛定义/哈希写入初始化事务、fixture 和独立快照。doctor 校验并运行门槛正负例；evaluate 使用运行冻结版，缺失或篡改快照报配置错误。恢复、比较和配对校验将旁文件、manifest、fixture 与数据库实际使用的门槛绑定。
- 独立手工轨迹正例通过；全天 WAIT、同步作息、合法地错过工作、合法地错过照护四类负例必须被拒绝。手工正例不调用运行中的日程策略。

## 配对编排

```bash
./tools/hbe bench --suite quick --seed 21 --output output/hbe-paired-quick-new
./tools/hbe bench --suite mvp --seed 20261115 --output output/hbe-paired-mvp-new
```

quick 为每组 10 人 × 2 天；mvp 为每组 100 人 × 30 天。两组依次在独立 Python 子进程执行，保留各自墙钟、RSS、原始运行日志与产物。编排启动前冻结配置、代码指纹、质量门槛、共同来源输入哈希及唯一允许的交通关闭差异。任何其他初始状态变化或身份不匹配都会拒绝配对。

预先定义的路线暴露为 home0 的 worker；同户其他居民单独标记 household_only；其余为 unexposed。不会用事后迟到与否定义暴露。报告包含逐人及逐日的出行、票价、工作、工资、迟到、取消和义务缺席差异，按户单独计算共享账户余额，避免重复加总。干预前/中/后数据只作描述，配对差异是模型内机制响应。

冻结工程预算：quick 每组 60 秒；mvp 每组 600 秒、RSS 2 GiB；模型请求为零。实际等待也执行时间上限，超时会终止并回收子进程，保存 failed 状态，CLI 退出 5，不生成配对成功报告。Python socket 的 connect/connect_ex/sendto/sendmsg 在运行子进程内被阻断并计数；这是 Python 操作级证据，不是操作系统网络字节监测。

产物：`benchmark_manifest.json`、`gate_audit.json`、两组原始运行目录、`paired_report.json`、`paired_residents.csv`、中文 `report.md`。输出目录不覆盖已有内容。

## 测试证据

- 当前 HBE、文件锁和行预算测试：85 passed、2 subtests passed，22.35 秒；`output/hbe-implementation/p1-quality-final-tests.log`。
- 加上 OpenAPI 的前一轮相关回归：92 passed、1 skipped、975 subtests passed；`output/hbe-implementation/p1-pair-tests.log`。两组测试重叠，不相加。
- core：522 passed、1 skipped、1044 subtests passed，78.78 秒；`output/hbe-implementation/core-p1-quality.log`。跳过项是可选 openapi-spec-validator 未安装，原有绘图字体警告仍存在。
- 新模块 mypy（follow-imports=skip）：22 个源文件通过；ruff 与 lint ratchet 无新增问题。
- 独立审查发现并修复门槛快照与数据库绑定、子进程无限等待两项问题。四项针对性回归独立复跑通过。
- quick 的真实配对测试：a0001 出行增加 900 秒、票价少 100 分、工资少 500 分、新增一次迟到；家庭余额少 400 分。同住者行为差异为零，共享账户承担变化。以上为程序证据。

## 当前规模验收

首次 100×30 配对验收目录为 `output/hbe-implementation/mvp-quality-v2-20261120/`。处理组在第 26.9 天触发 600 秒上限，子进程被回收，编排退出 5；对照组未启动。保留完整失败记录、数据库和已发布检查点，不将其算作成功结果。

冻结代码指纹：`69d604b7167587bc8e60b92b9e8f7b5ae794277964d0d764e60bead389e68671`。
冻结门槛哈希：`243120ed6dd6a812547f2c4cb6797b1cf35159424faf4476f03241fb959c218b`。

即使本次配对验收通过，也不能替代完整事件 phase/microstep 仲裁、全量 Schema、所有故障窗口及 P2–P5 验收。


## 性能瓶颈与保行为优化

100×1 的 cProfile 样本耗时 39.577 秒，其中 observe 累计 32.625 秒：公共路线快照反复解析、递归冻结占主要开销。优化将完整公共路线及其只读投影缓存在各执行器实例内；本连接成功提交路线变化时更新修订号，其他连接提交由 SQLite data_version 使缓存失效。策略仍获得全部路线，每次读取自身与账户新状态，canonical observation hash 保持原样。

优化后相同剖析样本为 7.493 秒。这是带剖析开销的本地样本，不直接外推到规模运行。100×1 实际产物的 state_final、完整 events、metrics 和 validation 与优化前完全一致；10×2 的参考观察实现对照也逐项一致。证据：

- `output/hbe-implementation/cache-profile-comparison.txt`
- `output/hbe-implementation/cache-equivalence-100x1.json`
- `output/hbe-implementation/profile-quality-v2-run/`
- `output/hbe-implementation/profile-quality-v2-cached-run/`

缓存相关完整回归：88 passed、2 subtests passed，17.05 秒，日志 `output/hbe-implementation/p1-quality-cache-tests.log`。独立审查未发现当前单写入/逐事务观察流程的阻断问题，额外核验提交后故障、幂等重放、路线删除/重建、旧观察不可变。

上述额外场景现已加入 `tests/test_hbe_observation_cache.py`：缓存专项 4 项通过（1.73 秒），日志 `output/hbe-implementation/cache-boundary-tests.log`。新增测试的 ruff 与格式检查通过，最终 lint ratchet 无新增问题（`output/hbe-implementation/lint-p1-quality-cache-final.log`）；专项测试与前述 88 项重叠，不相加。

重试目录：`output/hbe-implementation/mvp-quality-cached-v2-20261120/`。新代码指纹为 `7354b842c1455caf589912b79090a145dbfb3e8ea02cefb0a0f462a38736a530`；两组输入哈希、配置、门槛哈希和性能预算均与首次尝试相同。

## 当前冻结版本的规模验收结果

配对编排已完成，CLI 退出 0，benchmark_manifest.status 为 completed，paired_report.passed 为 true；机制失败与工程预算失败均为空。两组独立子进程的实测值如下：

| 项目 | 处理组 | 对照组 |
|---|---:|---:|
| 人口 × 天数 | 100 × 30 | 100 × 30 |
| 子进程墙钟（秒） | 237.9613 | 238.5545 |
| 运行内部计时（秒） | 237.8184 | 238.4057 |
| 峰值 RSS（字节） | 1193492480 | 1194934272 |
| 活动片段 | 79028 | 79028 |
| 主活动覆盖（居民秒） | 259200000 | 259200000 |
| 居民日 / 质量分组 | 3000 / 8 | 3000 / 8 |
| 硬约束违规 / 质量失败 | 0 / 0 | 0 / 0 |
| 模型请求 / Python socket 尝试 | 0 / 0 | 0 / 0 |

两组分别满足 600 秒、2 GiB 预算。墙钟上限按每个子进程计算，不是两组及配对校验的总耗时；RSS 是各独立进程的生命周期峰值。完整事件链与初始状态、门槛和输入身份校验通过后才生成配对结果。

实测处理组减对照组：路线暴露居民 a0001 出行增加 900 秒、票价减少 100 分、工作减少 900 秒、工资减少 500 分、迟到增加 900 秒及 1 次；取消出行、错过工作和错过照护均不增加。同户居民 a0000 的被测行为指标差异为零；其余 98 人被测行为指标差异也为零。household0 共享余额减少 400 分，其他 49 户余额差异为零，家庭余额只按户计数。

独立手工正例通过；全天等待、同步作息、错过工作、错过照护四类负例均被拒绝。证据保存在上述目录的 `benchmark_manifest.json`、`paired_report.json`、`paired_residents.csv`、`report.md`、`gate_audit.json`、两组 validation/performance 及 network 文件中。首次超时失败目录仍保留。

本批完成冻结分组质量门槛、规模配对编排和该固定合成场景的验收。完整 P1 尚缺全量 Schema、事件 phase/microstep 仲裁及其他故障/导出合同；P2–P5 和真实行为有效性不在本次通过范围内，empirical_status 仍为 pending。
