# 仓库与 HBE 一轮测试（2026-11-22）


本轮不推进任何功能，只做验证：跑全仓测试套件，跑一遍 HBE 离线执行基础
（doctor → run → validate → evaluate → replay → compare）与配对交通轮，
并把每一个失败定性到"环境假失败 / 在途改动 / TDD 红灯"三类。

**一句话结论：主干绿。17 个失败全部来自工作区里尚未提交的在途改动，没有一个是本轮引入的回归；
但 core 套件对其中 12 个完全失明，这一项需要处理。**

## 运行环境与冻结条件

| 项 | 值 |
|---|---|
| HEAD | `cea680aaf08f66eff7951694f0e129b48e6096b3`（`forecast: fix the model picker, which rendered [object Object]`） |
| Python | 3.12.9 |
| 机器 | Darwin 25.5.0 / arm64 |
| 轮次开始时脏文件 | 71（含 26 个未跟踪的 HBE 测试文件） |
| 轮次结束时脏文件 | 80 —— **其他工作流在同一批文件上并行改动**，本轮数字对应开始时的状态 |
| 证据日志 | `output/hbe-implementation/round-20261122-{env,core,hbe,full,hbe-offline}.{txt,log}` |

> **沙箱约束（影响本轮结论，必须先说）**：DSH 的 workspace-write 沙箱禁止执行 `/bin/ps`。
> `gaworld/kernel/proclive.py` 的 `process_command()` 在没有 `/proc` 的系统上靠 `ps` 回退，
> 于是返回 `None` → `is_simulator_process()` 认不出模拟器进程 → 与进程识别有关的断言假红。
> 下文所有套件结果均在**沙箱外**重跑；沙箱内的差异单列在 §1.1。

---

## 一、全仓测试套件

| 套件 | 结果 | 耗时 | 退出码 | 日志 |
|---|---|---|---|---|
| `pytest --suite core` | **522 passed, 1 skipped**, 1056 subtests | 78.90s | 0 | `round-20261122-core.log` |
| `pytest tests/test_hbe_*.py` | 5 failed, 175 passed | 67.98s | 1 | `round-20261122-hbe.log` |
| `pytest --suite full` | 17 failed, 5749 passed, 13 skipped, 1337 subtests | 609.51s | 1 | `round-20261122-full.log` |

跳过项是可选的 `openapi-spec-validator` 未安装；绘图 CJK 字体告警仍在，属既有情况。

### 1.1 沙箱造成的假失败（1 项，沙箱外消失）

```
tests/test_worlds.py::ForeignSimulatorTest::test_a_foreign_simulator_blocks_a_second_start_and_can_be_stopped
```

沙箱内失败（`AssertionError: None != 60146`），沙箱外通过。已用 HEAD 的干净 worktree 对照复跑：
**同一失败在 HEAD 就存在**，是既有问题，不是本轮或近 6 天的改动引入的。
根因见上文"沙箱约束"。

> **可复用的结论**：在本机的受限环境里跑测试，任何依赖 `ps` 的断言都会假红；
> `tests/test_proclive.py` 同理。排查失败前先确认是不是这一类。

### 1.2 在途改动造成的失败（12 项，单一根因）

```
tests/test_llm_output_truncation.py::TestChunking            （5 项）
tests/test_daily_routine_context.py::TestGenerateDailyRoutinePromptComposition （2 项 + 2 项 SUBFAILED）
tests/test_goals_prompt_injection.py::TestMainSimGoalsWiring （2 项）
tests/test_interest_daily_routine_prompt.py::TestInterestDailyRoutinePrompt （1 项）
```

**根因只有一个**：工作区里未提交的 `gaworld/sim/_action.py`（3 处调用）与
`gaworld/sim/_cognition.py`（1 处调用）给 `call_llm(...)` 加了新参数 `on_failure="empty"`：

```diff
-    response = _llm_providers.call_llm(prompt, task="actions", agent_id=agent["id"])
+    response = _llm_providers.call_llm(
+        prompt, task="actions", agent_id=agent["id"], on_failure="empty"
+    )
```

测试里的 fake 没有同步这个关键字，于是：

```
TypeError: TestChunking._run.<locals>.fake() got an unexpected keyword argument 'on_failure'
TypeError: TestGenerateDailyRoutinePromptComposition._capture_prompt_for_agent.<locals>.fake_llm() got an unexpected keyword argument 'on_failure'
```

隔离复现（不依赖测试顺序）：12 failed, 21 passed。这是**在途改动的红灯**，不是回归。

> ### ⚠️ 这一项值得单独处理：core 套件对它完全失明
>
> `gaworld/sim/_action.py` 与 `gaworld/sim/_cognition.py` 是**主干仿真路径**。
> 但 `tests/suites/core.txt` 只收了 `test_llm_output_truncation.py` 的
> `TestTruncation` 与 `TestRepairIsIdentityOnValidJson` 两类，**没收 `TestChunking`**；
> 那三个 prompt 组装文件也都不在 core 里。
> 结果是：**这次契约变更把 12 项测试弄红，core 套件照样 522 全绿。**
> core 通过 ≠ 主干完好。

### 1.3 HBE 的 TDD 红灯（5 项）

两个失败文件都是**未跟踪的新文件**，`gaworld/human_behavior/execution.py` 本身也未提交。

**（a）2 项：功能未落地**

```
tests/test_hbe_recovery_choices.py::test_postpone_resume_uses_remaining_work_and_new_action
tests/test_hbe_recovery_choices.py::test_persist_cancel_substitute_and_transit_rules
→ ModuleNotFoundError: No module named 'gaworld.human_behavior.recovery'
```

`executor.recover()` 的调用点已在 `gaworld/human_behavior/execution.py:262` 写好
（`from .recovery import recover`），模块本身尚未落地。纯"先行测试，功能未实现"。

**（b）3 项：契约漂移（实现与测试对观测的形状理解不一致）**

```
tests/test_hbe_observation_cache.py::test_reuses_public_graph_without_hiding_or_changing_any_route
tests/test_hbe_observation_cache.py::test_graph_invalidation_covers_rollback_commit_and_external_commit
tests/test_hbe_observation_cache.py::test_committed_fault_replay_and_route_recreation_preserve_cache_coherence
```

三项**全部停在同一处** `assert ... == reference_observe(...)`（行 43 / 68 / 95）。差异是：

| | 键 |
|---|---|
| 实现多出 7 个 | `content_hash`、`entity_versions`、`known_roles`、`observable_relations`、`run_id`、`visibility_policy_version`、`visible_event_ids` |
| 共有 6 个 | `agent_id`、`observation_id`、`own_account`、`routes`、`self`、`sim_time_s` —— **值完全一致** |

**缓存语义本身是对的**，失败只是因为形状断言排在前面：

- `first["routes"] is second["routes"]` ✓（行 41 通过）
- `calls.count("edge:") == 1` ✓（行 42 通过，公共路线只快照一次）
- 回滚后缓存保持同一对象 ✓（行 65 通过）

因为行 43 先失败，行 69–74（提交失效、外部提交失效）与行 96–100（路由重建后的缓存一致性）**没有被执行到**。

> 这需要**一个人拍板**：以实现为准（把 7 个键补进 `reference_observe`），
> 还是以测试为准（裁掉实现多出的键）。两边都留着就是当前的 3 个红灯。
> 本轮不代做这个决定——它属于 HBE 工作流的所有者。

---

## 二、HBE 离线执行基础：一轮

命令与完整输出：`output/hbe-implementation/round-20261122-hbe-offline.log`。

| 步骤 | 结果 |
|---|---|
| `doctor --provider none` | `valid: true`、`status: ready`；质量门槛审计通过（手工正例过；`all_wait` / `missed_care` / `missed_work` / `synchronized` 四类负例全部被正确拒绝） |
| `run --agents 10 --days 2 --seed 20261115` | `status: completed`；`run_id 0ccbd0ba…`；`world_id synthetic-b2f54eeb…`；494 个 episode；**模型请求 0**；`comparability_epoch 14`；RNG = MT19937 seeded by SHA256 purpose/agent/time keys |
| `validate --run` | `valid: true`、`quality_passed: true`、`violations: []`、`quality_failures: []`；`reference_status: synthetic_pipeline_test`；`empirical_status: pending` |
| `evaluate --run` | 四个分组（职业 × 照护义务 × 工作日/周末）全部 `failed_agent_days: 0`、`wait_seconds: 0`、`fallback_decisions: 0` |
| `replay --run` | `status: replayed` |
| `compare --mode exact` | `valid: true`、`compatible: true` → **同 seed 重放与原运行完全一致，确定性成立** |

冻结门槛哈希：`243120ed6dd6a812547f2c4cb6797b1cf35159424faf4476f03241fb959c218b`（两轮一致）。
门槛参考自述：`Analytical synthetic fixture contract; not human observations` —— **合成契约，不是真人观测**。

## 三、HBE 配对交通轮

`./tools/hbe bench --suite quick --seed 20261115` → `valid: true`。
两组使用同一人口、种子、参数与门槛，仅处理组关闭指定道路。

| 预先定义的分组 | 人数 | 出行差异（秒） | 票价差异（分） | 工资差异（分） | 新增迟到次数 |
|---|---:|---:|---:|---:|---:|
| household_only \| home\|care=1 | 1 | 0 | 0 | 0 | 0 |
| **route_exposed** \| worker\|care=0 | 1 | **900** | **−100** | **−500** | **1** |
| unexposed \| home\|care=0 | 1 | 0 | 0 | 0 | 0 |
| unexposed \| worker\|care=0 | 4 | 0 | 0 | 0 | 0 |
| unexposed \| worker\|care=1 | 3 | 0 | 0 | 0 | 0 |

**差异逐项落在预注册区间内**（`paired_delta_ranges.route_exposed` 写的是
`travel_s [900,900]`、`fare_minor [-100,-100]`、`wage_minor [-500,-500]`、`late_count [1,1]`），
未暴露组全 0——**预注册纪律在这一轮是有效的**。

工程预算：treatment 独立子进程墙钟 2.27s / 内部 1.84s / RSS 峰值 48 349 184 B；
control 2.23s / 1.82s / 49 446 912 B；两臂模型请求均为 0。
Python socket 的 `connect/connect_ex/sendto/sendmsg` 在运行子进程内被阻断并计数。

---

## 四、本轮不证明什么

- **不证明 HBE 的 P1 全量验收通过。** 完整 Schema、事件 phase/microstep 仲裁、
  所有故障窗口仍未完成；本轮只覆盖已实现的那部分机制。
- **不证明任何真人有效性。** `empirical_status` 仍是 `pending`，
  门槛参考仍是分析式合成契约。**这轮跑的全是机制检查，不是"像不像真人"。**
- **不证明仿真行为像真人。** 本轮没有做任何 Track H 的签名评分；
  拟人性基准的实现仍未落地（见 `docs/HUMANLIKE_BENCH_TUTORIAL.md` §2.5）。
- **不证明工作区当前状态可发布。** 轮次期间脏文件从 71 涨到 80，
  其他工作流在同一批文件上并行改动；本文数字对应开始时的 HEAD 与工作区状态。
- **core 套件全绿不等于主干完好。** §1.2 的 12 个失败正是 core 看不见的那些。

## 五、给下一轮的建议

1. **先把在途改动收尾**：给测试 fake 补 `on_failure` 形参（或 `**kwargs`）。
   这是几分钟的事，不该让 12 个红灯留在工作区里过夜。
2. **补 core 套件的盲区**：把 `TestChunking` 与三个 prompt 组装文件纳入
   `tests/suites/core.txt`。`_action.py` / `_cognition.py` 是主干，契约变了 core 必须看得见。
3. **裁定 observation 的形状**：实现多出的 7 个键是服务契约的一部分，
   参考实现应当跟上；否则测试永远红。需要一个人拍板，不要两边都留着。
4. **注意本机沙箱**：依赖 `ps` 的断言在受限环境里会假红，排查时先排除这一类。
5. **拟人性基准并入 HBE P4**：HBE 的质量门槛已经具备锚点清单的全部结构要素，
   缺的只有"真人出处"。见 `docs/HUMANLIKE_BENCH_TUTORIAL.md` §2.5 与
   `docs/superpowers/specs/2026-11-15-humanlike-benchmark-design.md` D12/D13。
