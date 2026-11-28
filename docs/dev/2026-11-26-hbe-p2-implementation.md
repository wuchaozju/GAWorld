# HBE P2 实施与验收计划
> **类型**：实施计划 ｜ **状态**：✅ 可用 ｜ **更新**：2026-11-27 ｜ [文档索引](../README.md)

依据已批准的 [v1.1 规格](../proposals/2026-11-16-human-behavior-engine-spec-v1.1.md) §9–11、T12–T14/T27，用户已明确要求继续 P2。原规格和 P1 冻结产物保留。所有业务实现位于 gaworld/human_behavior，通过已有 HumanBehaviorPlugin/WorldExecutor/EventScheduler 接入；不启用 P3 的共同互动或学习。

## 设计与实施顺序

- [x] T12：新增 dynamics.py，解析积分 dx/dt=b-k(x-baseline)，统一秒→小时；疲劳为主变量，energy=1-fatigue 派生；饥饿、压力、效价、唤醒、社会需求使用版本化合成参数。完成效果只在 ActionCompleted 获得一次，长期压力只在日边界更新。生理阈值采用解析穿越时间加 300 秒持续条件，enter/exit 滞回；活动变化重新预测，不以机器墙钟推进仿真。
- [x] T12 持久接入：physiology 实体及其积分游标、紧急状态、参数快照严格校验；在执行器事务中积分旧活动到当前时刻，再应用已感知事件/完成效果，调度下一次需求检查。真实提交前后故障和恢复验证。关闭 needs 时不新增实体、事件或观察字段。
- [x] T13：新增 routing.py，先紧急可行规则、其次 habit/heuristic，五维特征计算及配置权重阈值、冷却、预算控制 LLM。保存期望/实际模式、特征、理由、候选与请求引用；所有选择重新经过执行器，无法执行则合法正时长等待。未启用任何未独立验证的心理偏差。
- [x] T14：新增 model.py / model_transport.py，支持 none、ollama、existing，精确候选 JSON Schema；预算先持久预留再发请求，失败同样消费。每决策最多两次总请求，兼容重试/修复共用额度；单请求及决策总时限、熔断次日单探针、每主体每日与运行总额度。none 不创建客户端或读取商业密钥。保持既有账号额度和用量计数。
- [x] T14：按模型 digest、推理参数、模板/Schema、观察/候选、身份/可见性/人格上下文建立独立缓存；缓存仍重验约束。记录允许的结构化响应，提供严格 recorded-response 重演，缺失记录失败，禁止回连模型。启动时验证本地模型 tag/digest/version；不自动拉取或换模型。
- [x] T27：独立人工定义候选答案集合与负例，冻结覆盖率、无效/隐私泄漏、完成/义务/费用/延误/重复改程指标；离线选择比较与完整运行比较分别记录。真实模型不可用时价值评估 blocked，不声称增益，不默认启用模型。
- [x] 配置与命令：configs/hbe_p2_none.yaml / hbe_p2_ollama.yaml；doctor --probe-model、实际 ollama suite（5 人×2 天、600 秒总限、至少一次真实合法提交）。P2 状态/路由/请求预算导出，API 下载白名单与身份权限沿用既有路径。
- [x] 回归与验收：T12/T13/T14/T27 专项、全 HBE、core、lint/type/docs；P1 关闭新增开关时与保留 10×2 基线逐事件/状态一致；P2 none 100×30、重放和恢复；模型探针与真实模型/增量结果单独列出。

## 关键实现合同

动力学交易顺序：`integrate(previous_activity,last_s,now) → event_shock/completion → clamp → hysteresis → predict(next_crossing) → atomic commit`。自状态变化不重复积分；已取消/完成 action 的旧事件不能重复发放完成效果。紧急事件在 phase 1，以 phase 2 规则选择和 phase 3 执行接续，途中的物理移动保持到安全节点。

模型预算：`reserve(request_id,agent,day,remaining) → bounded transport → persist(result/error) → validate(candidate,versions) → commit intent`。恢复遇到已预留但未记录结果的调用不得盲目重发或退回额度；记录不确定结果并回退。模型文本只有 candidate_id、duration_s、reason_code，不能改变资源、账户或执行任意代码。服务端请求路径不接受未授权跨世界身份。

P2 需要单独报告动态状态与门控有效性。P1 冻结 gate 仍保留用于 P1，对动态机制不以改写旧门槛冒充 P1 同分布结果；新的合成检查先冻结独立正负例。经验有效性一直保持 pending。

## 证据和命令

证据目录 `output/hbe-implementation/p2-20261126/`。已保存原 P1 10×2 对照 `p1-reference/`，本机初始服务检查 `initial-model-availability.json` 显示两个只读请求超时。真实模型测试总请求上限先设 20（含探针/修复），模型固定 gemma3n:e4b；不可用则记录 blocked，继续离线实现。

使用 `python -m pytest tests/test_hbe_dynamics.py -q`、`tests/test_hbe_routing.py`、`tests/test_hbe_model.py`、`tests/test_hbe_p2.py` 和 `tests/test_hbe_model_evaluation.py` 验证对应工作包。每项先记录失败，再实现并复测；最终执行 `python -m pytest tests/test_hbe_*.py -q`、`./tools/hbe test --suite legacy`、`python scripts/lint_ratchet.py`、`python scripts/check_doc_links.py`。仅格式化实际修改文件。

Ollama 接口核对：[Chat API](https://docs.ollama.com/api/chat)、[结构化输出](https://docs.ollama.com/capabilities/structured-outputs)，2026-11-26。配置 Schema 只约束语法，本地仍验证候选、时长与观察版本。

## 当前工程证据（2026-11-26）

已实现动力学、规则门控、模型预算/缓存/熔断、严格响应重演、候选独立夹具，以及 CLI 和既有下载白名单接入。小规模需求运行、恢复、响应重演及候选负例已通过；完整工程验收正在执行，不将此进度记录视为 P2 完成证明。

审查发现并修复：需求检查同键重排被误删、新需求事件缺少因果来源、畸形紧急状态抛出非合同异常、最后一次请求额度耗尽后恢复无法取回已记录响应、既有提供方字典读取错误与隐藏认证重试。相关失败重现和回归测试保存在任务证据目录。

首次真实 Ollama 冒烟结果位于 `output/hbe-implementation/p2-20261126/ollama-smoke/result.json`，状态 blocked，未取得模型身份，模型请求为0。没有安装、拉取或更换模型；真实接入与收益不能标为通过。

使用方法和证据解释见 [P2 说明](HBE_P2.md)。

## 2026-11-27 复核

首轮 100 人×30 天无模型运行完成，预算记录为 0 次请求，峰值 RSS 为 1,304,641,536 字节，耗时 862.06 秒。600 秒时间门槛未通过。原始大文件已无损归档，逐文件哈希在运行目录的 `archive.json`。关闭 P2 的 10 人×2 天回归与改动前 P1 参考的 1,469 条规范化事件和最终状态一致。

批量候选验证开始复用同一批次的实体读取，每个候选仍从独立副本执行原有约束检查。存储层复用实体序列化结果，支持在 macOS 上持有 SQLite 写锁、确认 WAL 内容已写回并核对数据版本后创建写时复制检查点。其他文件系统沿用 SQLite 备份机制。崩溃恢复、过期观察和状态隔离均有回归用例。

模型决策现在持久保存请求之间耗尽时限的次数位置，响应重演读取该位置。仪表盘子进程从受信任务描述取得所有者和世界，模型子进程继承账号上下文。账号额度阻止请求时，报告区分已预留预算和实际网络计数。本机 11 月 27 日对固定的 `gemma3n:e4b` 检查仍返回 blocked，生成请求为 0。

## 可复核结果

2026-11-27 的连续运行耗时 848.98 秒，峰值 RSS 为 1,289,781,248 字节，模型请求为 0。硬约束和冻结质量门槛通过，600 秒预算未通过。该版本从第 28 天的检查点推进 100 步后由子进程以 77 退出，恢复到终点后，全部 240,209 条规范化事件和最终状态与连续运行逐一吻合。

同一观察的候选检查曾因深拷贝较逐项读取变慢。缩小复制范围后，100 次候选检查的中位耗时从逐项读取的 0.0874 秒降到 0.0322 秒。三天对照的 2,171 条规范化事件及最终状态相同。全规模验收文件位于 `output/hbe-implementation/p2-20261126/`。


上一轮代码（指纹前 12 位 `60ccbf040de2`）的 100 人×30 天运行于第 225,498 次提交处中断。正式 `resume` 入口核验代码、依赖、输入和检查点后完成剩余运行，模型请求为 0，硬违规为 0。与上一版连续参考逐条比较，240,209 条规范化事件和最终状态全部相同，状态文件 SHA-256 为 `da35ae86d6aafd17b56e3a50f88911c96d883374e18b0fd9eb305bbb46400a32`。本次分段运行没有连续总耗时。完整机器记录为 `output/hbe-implementation/p2-20261126/final-acceptance.json`。P2 的 600 秒性能门槛仍未通过，真实模型及增量收益仍为 blocked。

本机启动 Ollama 后，经用户确认选用 `gemma4:e4b`。本轮完成 T27 的五个独立场景及一组完整配对运行。10 个模型动作成功提交，单种子配对未观察到完成数、费用或迟到改善。实际请求、无效选择和匹配条件见 [P2 说明](HBE_P2.md)。

## 本次工程验收

同一种子 20261115、100 人 × 30 天、模型关闭。独立连续命令从启动到退出共 501.43 秒，引擎阶段 500.80 秒，进程峰值 RSS 1.37 GiB。600 秒和 2 GiB 的性能验收通过。模型请求 0 次，硬约束违规 0 条，冻结质量检查通过。

完整验收数据在 `output/hbe-implementation/p2-local-gemma4/acceptance.json`。 单种子真实模型比较的结果见 [P2 说明](HBE_P2.md)。
