# HBE P2：需求动力学与受限模型选择
> **类型**：开发与验收说明 ｜ **状态**：✅ 可用 ｜ **更新**：2026-11-27 ｜ [文档索引](../README.md)

P2 在已有事务执行器和事件调度器上增加需求动力学、规则优先门控与受限模型选择。默认配置仍关闭需求动力学和决策门控，模型提供方仍为 `none`。[原规格](../proposals/2026-11-16-human-behavior-engine-spec-v1.1.md) 保留，[P1 验收](../archive/2026-11-24-hbe-p1-acceptance.md) 的历史结论不由 P2 覆盖。

## 本机最终验收（2026-11-27）

同一种子 20261115、100 人 × 30 天、模型关闭。独立连续命令从启动到退出共 501.43 秒，引擎阶段 500.80 秒，进程峰值 RSS 1.37 GiB。600 秒和 2 GiB 的性能验收通过。模型请求 0 次，硬约束违规 0 条，冻结质量检查通过。

代码指纹前 12 位为 `53425504b90d`。全程 240,209 条规范化事件与先前连续参考逐条一致，最终状态 SHA-256 为 `da35ae86d6aafd17b56e3a50f88911c96d883374e18b0fd9eb305bbb46400a32`。P1 关闭开关后的 1,469 条事件也与原基线一致。在当前代码的 5 人 × 2 天故障试验中，进程在第 500 步退出，恢复后的 711 条规范化事件及最终状态与连续参考完全一致。

完整验收数据在 `output/hbe-implementation/p2-local-gemma4/acceptance.json`。

## 本机使用

```bash
# 无模型：开启需求动力学和规则门控
./tools/hbe run --config configs/hbe_p2_none.yaml --agents 10 --days 3 --output output/hbe-p2-demo

# 独立候选夹具；不会请求模型
./tools/hbe evaluate-candidates --output output/hbe-candidate-review

# 显式检查本机固定模型；探针最多两次生成请求
./tools/hbe doctor --provider ollama --probe-model --output output/hbe-model-probe

# 真实接入冒烟：5 人×2 天，含探针最多20次请求，总墙钟600秒
./tools/hbe test --suite ollama --output output/hbe-model-smoke

# 也可显式指定已安装、经研究者批准的本机标签
./tools/hbe test --suite ollama --model gemma4:e4b --output output/hbe-gemma4-smoke

# 模型运行必须显式开启；不会安装、下载或切换模型
./tools/hbe run --config configs/hbe_p2_ollama.yaml --output output/hbe-model-run

# 仅使用已保存响应重新执行；缺失或被改写的记录报错，不联网补齐
./tools/hbe reexecute --run output/hbe-model-run --output output/hbe-recorded-run
```

`resume` 接续同一运行，保留原账号、世界和预算；`replay` 只重放已提交事件；`reexecute` 从冻结初始输入重新调度，重用记录中的响应与失败类型。三者不能混称。真实模型的再次生成不保证位级确定性；响应重演才用于逐事件比较。

`provider=existing` 按明确配置的模型名查找既有提供方，必须恰好匹配一个条目。适配器复用其请求格式和解析，同时限制为每个预算预留最多一次实际 HTTP 提交，关闭隐式认证重试和重定向，显式传入温度、输出上限及支持的种子。已有服务未提供权重 digest 时，身份记为 `configured:<hash>`，同时标注 `existing-provider-unverified-weights`，不冒充已核验权重。

## 动力学与决策边界

- 疲劳、饥饿、压力、效价、唤醒、社会需求按版本化合成参数解析积分；外部时钟单位是秒，方程单位是小时。`energy=1-fatigue` 为派生值。
- 执行器先积分旧活动的实际经过时间，再应用事件冲击或完成效果，与动作、账本、队列在同一事务提交。长期压力只在日边界汇总一次。普通“社交”活动标签不提供 P3 合格互动收益。
- 生理紧急阈值采用解析穿越预测、300秒持续条件和进入/退出滞回。途中保留物理位置，到安全节点后重新选择；不能因饥饿直接跳回家。
- 门控记录五个特征、权重、阈值、冷却、预算与实际模式。紧急需求先走可执行规则；日常沿用习惯，替代方案用规则比较。`none` 的模型预算为零，因此不会把正常规则选择误记为模型失败。
- 模型只能返回候选 ID、候选范围内的时长和有限理由码。不会生成钱、关系值、任意地点、工具调用或可执行代码。候选检查、响应验证和真正执行均保留世界约束。

所有数值都是合成工程假设，不是人格因果系数、医疗模型或人类行为校准结果。候选夹具只覆盖列出的五类情境，不代表现实活动空间的完备性。

## 请求、恢复与隐私

请求预算在网络发送前持久预留；无效输出、超时和兼容重试都消费预算。每决策至多两次总请求，每主体每日和全运行另有额度。连续失败后熔断，次日最多一次恢复探针。单请求在独立子进程中受墙钟上限约束，超时终止并回收进程。

崩溃发生在预算预留之后、响应记录之前时，恢复将结果记为不确定并回到规则策略，不盲目重发、不退回额度。已经记录的有效响应即使消费了最后一个请求额度，恢复也会先取回该响应，不能被新请求门控挡住。

缓存按主体隔离，键包括实际模型身份、Schema/提示模板版本、推理选项、完整可见观察及版本和候选集合。缓存命中仍检查候选和当前世界约束。提示只发送必要自状态、可用资金、可见事件与候选；不保存原始提示或模型内部推理。结构化选择及错误类别属于可审计事件证据。

## 产物与证据解释

除 P1 原有产物外，启用 P2 时增加：

| 文件 | 内容 |
| --- | --- |
| `needs.json` | 最终生理状态、积分游标、滞回及日汇总状态 |
| `p2.json` | 路由模式、门控审计、请求预算、模型身份与证据边界 |
| `model_requests.json` | 每次预留及完成/不确定状态 |
| `model_responses.json` | 开启 `record_responses` 后导出的结构化响应，用于严格重新执行 |
| `model_preflight.json` | 模型 tag/digest/version 检查，失败原因单独列出 |

仪表盘已有 HBE API 使用原有所有权过滤和下载白名单，增加上述需求与请求报告；没有增加新的控制台页面。原始提示不会出现在这些产物中。

候选评估使用人工列出的可行解集合，不用生成器自己的输出当唯一答案。离线选择评估与配对完整运行分别报告。配对比较命令为：

```bash
./tools/hbe compare-model --heuristic-run output/heuristic --model-run output/model --output output/model-comparison
```

比较要求相同世界输入、种子、需求/门控/习惯规则与代码版本，报告完成、中断、通勤、义务缺失、费用、迟到、重规划及请求数。单个配对没有足够的变异估计，不会自动推荐启用 LLM。

原定 `gemma3n:e4b` 在本机缺少权重。2026-11-27 经用户确认，另用本机 `gemma4:e4b` 完成真实接入验收。Ollama 版本为 0.40.18，权重 digest 为 `a3d2b95350da03ff9b1943a753bb6617c49a3ee462b632a758518ec817743986`。

在 256 个输出 token 的上限下，首轮两个探针都未返回合法选择。Ollama 请求显式传入 `think: false` 后，探针首次通过。5 人 × 2 天正式运行中，10 个模型动作成功提交。含探针共 11 次请求，耗时 33.71 秒。冻结响应的 731 条规范化事件及最终状态重演一致，重演联网次数为 0。

五个独立场景中，规则满足目标 5 次，模型满足 2 次。模型有 4 个合法选择，主通勤路线关闭场景的两次返回均未通过校验。配对完整运行中，两组各完成 228 个动作，通勤 16 次，费用均为 18,100 最小货币单位，累计迟到均为 900 秒，工作和照护义务缺失均为 0。本次共使用 19 次生成请求（首轮 2、通过的探针及运行 11、独立场景 6），上限为 20。单个种子的结果未达到启用模型的增益门槛。机器记录为 `output/hbe-implementation/p2-local-gemma4/model-acceptance.json`。实施进度见 [P2 计划](2026-11-26-hbe-p2-implementation.md)。

## 回退与开发验证

移除 P2 配置或将 `needs.enabled`、`decision.enabled` 设为 `false`，并将 `llm.provider` 设为 `none`，即可新建原 P1 模式运行。已有 P2 运行不能通过改配置伪装成 P1 恢复；恢复继续核对代码、输入、配置和模型身份。

```bash
python -m pytest tests/test_hbe_dynamics.py tests/test_hbe_routing.py tests/test_hbe_model.py tests/test_hbe_model_transport.py tests/test_hbe_model_evaluation.py tests/test_hbe_p2.py -q
python -m pytest tests/test_hbe_*.py tests/test_architecture.py tests/test_line_budget.py -q
python -m pytest --suite core -q
python scripts/lint_ratchet.py
python scripts/check_doc_links.py
```

## 早期验收记录

2026-11-27 的 100 人×30 天连续运行使用种子 20261115。运行耗时 848.98 秒，峰值 RSS 约 1.20 GiB，模型请求为 0。资金、位置、活动时间覆盖和冻结质量门槛通过。600 秒预算仍未达到。该版本从第 28 天检查点启动的独立故障试验保留了全部 240,209 条规范化事件与最终状态。

候选覆盖的五个场景共有 46 个预期选项，全部匹配。关闭 P2 后，10 人×2 天的 1,469 条事件及最终状态与修改前的 P1 参考一致。固定模型的本机探针未取得服务版本或权重标识，生成请求数为 0。

本机验收文件在 `output/hbe-implementation/p2-20261126/`。该目录中 `nov27-sqlite-archive/index.json` 记录已归档的数据库及检查点的路径和 SHA-256。可用下列命令将其中一个恢复到新的目标文件，脚本会校验每块内容和完整文件。

```bash
PYTHONPATH=. python output/hbe-implementation/p2-20261126/archive_sqlite_chunks.py nov27-scale/state.sqlite /tmp/hbe-restored.sqlite
```


上一轮代码（指纹前 12 位 `60ccbf040de2`）的 100 人×30 天运行于第 225,498 次提交处中断。正式 `resume` 入口核验代码、依赖、输入和检查点后完成剩余运行，模型请求为 0，硬违规为 0。与上一版连续参考逐条比较，240,209 条规范化事件和最终状态全部相同，状态文件 SHA-256 为 `da35ae86d6aafd17b56e3a50f88911c96d883374e18b0fd9eb305bbb46400a32`。本次分段运行没有连续总耗时。完整机器记录为 `output/hbe-implementation/p2-20261126/final-acceptance.json`。P2 的 600 秒性能门槛仍未通过，当时的真实模型探针未通过。
