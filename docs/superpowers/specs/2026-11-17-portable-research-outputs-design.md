# 可携带的研究产出（Portable Research Outputs）设计规格


**日期**：2026-11-17 · **状态**：设计已定稿，实现未落地
**入口**：[`docs/RESEARCH_WORKBENCH_TUTORIAL.md`](../../guides/RESEARCH_WORKBENCH_TUTORIAL.md)
**范围**：研究工作台的「独立可运行实验体」「自动写论文」「质疑性评审」三件事

本规格只记录**决策与取舍**。签名表、判据公式与 CLI 细节在实现计划里逐条落定。

---

## 1. 问题

研究工作台目前能读论文、出方案、编协议、跑平行世界、判假设、出报告，但研究产出**出不了门**：

- 导出的实验包**跑不动**。`batch_export.py:34` 打的 ZIP 里 `run_experiment.py` 是 `batch_runner.py:18` 的副本，而它只是个 HTTP 客户端——对方必须先在本机起 `dashboard_server`，仿真仍然发生在 GAWorld 服务里。README 写得很清楚：「**仿真计算在本机服务执行**」。
- **没有论文**。只有 `interpret.py` 的 findings / limitations / next_studies，加一份 Markdown 报告。
- **没有质疑**。`interpret` 会写「局限」，`result_checks` 有一张检查卡，但没有任何东西替审稿人挑刺——没有替代解释、没有证伪条件、没有拟人化风险、没有「换个模型结论还成立吗」。

### 1.1 差距分析（逐条核实过代码）

| # | 需求 | 现状（file:line） | 判定 |
|---|---|---|---|
| 1 | 打包成可运行代码体，在 GAWorld 外运行 | `batch_export.py:34` 导出 ZIP；`batch_runner.py:28` 连 `http://127.0.0.1:8766`；README 第 3 步要求起服务 | **半成品**：能带走，不能独立跑 |
| 2 | 多次运行检验稳健性 | `batch_compare.py:114` 出 n / mean / sd / ci95 / direction_rate / `seed_robustness` / verdict 分布 | **已有** |
| 3 | 不同区域、不同人群运行比较 | 多城市已有；跨城对比只有均值之差并显式声明「不作显著性判定」（`batch_compare.py:194`）；采样是 `random.Random(seed).sample()`（`batch_inputs.py`），**无人群子组** | **一半** |
| 4 | 自动写论文 | 仅 `interpret.py` + `report.py:105` 的 Markdown 报告 | **缺** |
| 5 | 不同模型跑同样实验比较 | 批次 `providers` 维度 + 同种子配对模型差值 + CI（`batch_compare.py:168`）+ `model_provenance.py` 指纹 | **已有** |
| 6 | 自动质疑性分析 | `interpret.py` 的 limitations；`result_checks.py:78` 的检查卡 | **缺** |

**结论：只有三件事要造**（#1 补完、#4 新建、#6 新建）。#2 / #3 / #5 的地基都在，不重写。

---

## 2. 决策

| # | 决策 | 备选 | 理由 |
|---|---|---|---|
| D1 | 范围 = #1 + #4 + #6 | 六项全做 | #2/#5 已实现，#3 的人口子组属于**批次采样**问题，与本轮三件事不同源；混做会让一次改动跨越两个语义层 |
| D2 | 目标环境 = **有 gaworld，但不跑服务** | 自包含 wheel / 容器镜像 | 用户已定。自包含要 vendor 引擎（几十 MB）且版本漂移难管；容器镜像要求对方有 docker |
| D3 | 打包形态 = **薄壳 + 库内逻辑**：ZIP 里的 `run_experiment.py` 缩成 20 行 shim，真实逻辑在 `gaworld/research/standalone.py` | ZIP 自含实现 / HTTP 可选回退 | ZIP 自含 ⇒ 两份代码必然分叉（今天的 `gaworld_client.py` 副本就是漂移源）；HTTP 回退 ⇒ 双路径双倍测试面，且导出包本来就没有浏览器与多用户，HTTP 对它零价值 |
| D4 | 包内**删掉** `gaworld_client.py`，**不再需要任何 HTTP** | 保留作回退 | 同 D3；保留会让「能不能脱离服务跑」这个问题永远答不清楚 |
| D5 | 执行缝抽成 `gaworld/research/execution.py`，HTTP 委托与独立运行**共用** | 独立运行另写一套 | `batch_execution.py:194` 现在回调 `research_api._launch_run`（HTTP 模块）。不抽缝就得复制一遍审批指纹与跑前检查逻辑，两处必然分叉 |
| D6 | 工作区解析复用 `launcher.py` 的现有逻辑，抽成 `launcher.resolve_workspace()` | 独立运行自己写一套 | `launcher.main` (`launcher.py:64`) 已经实现了完整解析：`GAWORLD_WORKSPACE` → cwd 标记 → 源码检出 → 自动解包 `runtime.zip` |
| D7 | `world_paths.effective_config()` 加**可选** `root` 参数（向后兼容） | 新写一个 config 解析器 | `world_paths.py:170` 是唯一的服务器耦合点——它硬锚在模块常量 `REPO_ROOT` 上，其余层（默认值 / dashboard_config / env override / city bundle）本来就是可重建的 |
| D8 | 包格式 `schema` 1 → **2**，旧包明确拒绝；**不升 Epoch** | 升 Epoch | 仿真默认行为不变 → 历史 run 的可比性不受影响 → 按 AGENTS.md 不需要新 Epoch。包格式是另一个独立轴，用 `schema` 表达；错误信息要区分「包格式过旧」与「代码可比性版本不符」 |
| D9 | 质疑 = **两层**：代码确定性检查（给严重度） + 模型批注（只能在检查条目上写） | 纯模型 / 纯代码 | 沿用仓库既有哲学（`interpret.py` 开篇「代码判定、模型解释」）；纯模型会产出「样本量不足」这类无依据的批评，纯代码抓不到设计层面的缺陷 |
| D10 | **质疑本身要被审计**：锚点解析不了 → 不计入判定；与代码事实矛盾 → 剔除；模型报得比代码更严重 → 按代码封顶降级 | 模型说了算 | 「质疑」也会幻觉。仓库已有同类机制（`interpret.check_claims` 标 `grounded` / `cites_size`） |
| D11 | **发表判定由代码算**（fatal≥1 → 不建议发表；major≥1 → 需大修；minor≥1 → 可发表有次要问题） | 模型自己评 | 模型不能给自己发通行证。全假设 inconclusive 时判定不得高于「需大修」 |
| D12 | 审稿人模型**单独配置**（`research_workbench.audit_provider`），默认回落该研究的 provider；用了哪个模型必须写进论文方法节与 `model_provenance` | 固定跟主分析同一个模型 | 同模型自我批评独立性弱；且论文说不清是谁质疑了它，方法节就缺一块 |
| D13 | 论文：**数字只进代码生成的表格**，模型只写散文；散文里的数字只能用显式 token `{{H1.mean}}`，由代码解析校验 | 模型写全文事后校对 / 全代码模板 | 数字不可能漂；沿用 `check_claims` 的既有思路 |
| D14 | 导出闸门：`verdict = not_publishable` 时**不允许导出投稿稿**，但论文本身照常生成、界面可见 | 直接不生成论文 | 藏起来比摊开更糟——研究者需要看见「这篇被自己的评审毙了」 |
| D15 | 审稿人模型调用失败 → **降级**为纯代码检查，标 `audit_degraded: true`，论文照出 | 审计失败则论文不出 | 与 `interpret` 失败只少一节的做法一致（`research_api.py:1377`） |
| D16 | 每次运行产出**三件套**：`report.md`（事实）/ `audit.md`（质疑）/ `manuscript.md`（论文） | 只有报告 | 三件套是本设计的统一产物；独立运行体与网页面板产出同一套 |
| D17 | 新代码全在 `gaworld/` 内；研究工具走 `gaworld/research/` **模块**模式，不走插件 | 写成 `gaworld.kernel.Plugin` | 插件规则针对**仿真生命周期**子系统（hook on_day_start 等）。研究工具不 hook 仿真生命周期，`workbench.py` / `evaluate.py` / `interpret.py` 全是普通模块 |
| D18 | **批次级论文为主**，单格论文作为附录 | 每个 cell 一篇 | 多模型 / 多城 / 重复的真正研究问题在**比较**上；单格论文是批次论文的附录素材 |

---

## 3. 架构总览

```
                      ┌──────────── 研究工作台（网页面板）────────────┐
                      │  方案 → 协议 → 批次 → 运行 → 比较            │
                      └───────────────────┬──────────────────────────┘
                                          │ 同一批执行零件
                      ┌───────────────────▼──────────────────────────┐
   新增 research/     │ execution.py   ← 跑一个 study 的胶水（无 HTTP） │
                      │ audit.py       ← 质疑性评审（代码检查 + 模型） │
                      │ manuscript.py  ← 论文生成（数字归代码）       │
                      │ standalone.py  ← 进程内独立运行体             │
                      │ batch_plan.py  ← 批次单元协议/配置            │
                      └───────────────────┬──────────────────────────┘
                                          │
                      ┌───────────────────▼──────────────────────────┐
             既有 research/            │ backends.run_protocol            │
                                      │ backends.default_seed_runner      │
                                      │ evaluate.evaluate                 │
                                      │ report.render_study_markdown      │
                                      │ parallel.runner → 子进程跑世界    │
                                      └──────────────────────────────────┘
```

**一条铁律贯穿全部三件事**：代码判定、模型解释。模型**不得**新增结论、数字或严重度；它只能在代码算出的结构上写散文与批注。

---

## 4. 子项目一：独立可运行实验体

### 4.1 硬约束（已核实）

- `parallel/runner.py:564` 是 `subprocess([python, repo_root/generative_city_sim.py, "run"], cwd=repo_root)`。**脚本必须在 `repo_root` 下**，因此独立运行的 `repo_root` 必须是一个完整 GAWorld 工作区。
- pip 安装的 gaworld 里脚本在 `launcher.initialize_workspace()` (`launcher.py:24`) 从 `gaworld/_assets/runtime.zip` 解出的工作区中（含 `generative_city_sim.py` / `data/` / `site/` / `scripts/`）。
- `batch_inputs.materialize()` (`batch_inputs.py:308`) **产出的 config 已经是引擎可用的**——今天就经 `research_batches_api.py:56` → `batch_execution.py:194` 喂给引擎。
- `batch_inputs.materialize` 要求 `nonportable_hash(base_config) == entry["nonportable_hash"]`：本机的插件 / 服务配置必须与来源一致。**HTTP 流程有完全相同的约束**，不是新限制。
- HTTP 层在单用户模式下可退化：`USER` 默认 `None` → `ownership.visible` 恒真；无账号库 → 配额 no-op；`gaworld/apps/runs.py` 的准入闸门不在研究路径上。

### 4.2 模块划分

| 文件 | 职责 | 依赖 |
|---|---|---|
| `gaworld/research/execution.py`（新） | 「跑一个 study」的胶水：组 `active` 字典 → `run_protocol` → `evaluate` → 返回 `{runs, evaluation}`。**不含**审批、阶段迁移、记录写盘 | `backends` / `evaluate` / `protocol` |
| `gaworld/research/batch_plan.py`（新） | `cell_protocol()` / `cell_config()` / `preflight()`，从 `gaworld/apps/research_batches_api.py:42/55/67` **移入** | `batch_inputs` / `protocol` |
| `gaworld/research/standalone.py`（新） | 包校验、工作区解析、逐 cell 执行、落盘、CLI | 上面两个 + `audit` + `manuscript` |
| `gaworld/launcher.py`（改） | 抽出 `resolve_workspace() -> Path`，`main` 改用它 | — |
| `gaworld/apps/world_paths.py`（改） | `effective_config(root: str | None = None)`；`root` 缺省时行为不变 | — |
| `gaworld/research/batch_export.py`（改） | `schema` → 2；ZIP 内容换成新 shim；删 `gaworld_client.py`；manifest 带上审稿人模型配置 | `batch_plan` |
| `gaworld/apps/research_batches_api.py`（改） | `cell_protocol` / `cell_config` / `preflight` 改为委托 `batch_plan`，保持 API 形状不变 | `batch_plan` |
| `gaworld/research/batch_execution.py`（改） | `run()` (`batch_execution.py:194`) 不再回调 `research_api._launch_run`，改调 `execution.execute_study` | `execution` |

### 4.3 包格式（schema 2）

```
experiment.json      # 协议 + 冻结输入 + 矩阵 + 模型配置 + 审稿人模型配置
run_experiment.py    # 20 行 shim → gaworld.research.standalone
inputs/<n>/*         # 冻结的城市输入（居民 CSV / 档案 / 地图 / 人格 / 家庭）
README.md            # 改写：不再要求起服务
```

- **`experiment.json` 新增**：`audit_provider`（审稿人 provider 名）、`audit_model`（公开生成参数）、`audit_model_fingerprint`（同 `model_fingerprints` 的算法）。
- **`schema: 1` 的包**：明确拒绝，报「实验包格式已升级到 schema 2，请重新导出」——**不静默接受**，因为执行路径变了。
- 完整性校验沿用 `batches.digest(manifest)` + 每个资产的 sha256（`batch_export.py:69`）。
- **无凭据**：manifest 只带公开生成参数（`batch_inputs.public_model`），密钥只在本机环境。

### 4.4 运行流程

```
读 experiment.json
  → 校验 schema==2 / epoch==CURRENT_EPOCH / integrity / 每个资产 sha256
  → resolve_workspace()                     # D6
  → effective_config(root=workspace)        # D7
  → 对每个城市：materialize(base_config, entry)
  → 离线跑前检查：provider 存在 + 密钥就绪 + 预算估算（不调模型）
  → 逐 cell（provider × city × repeat × seed）：
        cell_protocol → execute_study → evaluate → capture
  → batch_compare（组级统计 + 跨模型/跨城对比）
  → audit（质疑）
  → manuscript（论文）
  → 落盘 results/<batch>/
```

- **逐 cell 顺序执行**，与 `batch_execution.run` (`batch_execution.py:147`) 一致：一个 cell 本身就是 `max_parallel` 个世界，再并行会同时压垮机器和 provider。
- **中断即保留**：Ctrl-C / SIGINT 请求停止，已完成的 cell 结果保留，未跑的标 `interrupted`，可凭同一包续跑。
- **不静默换模型**：本机缺模型或指纹不符 → 明确阻止启动。

### 4.5 落盘

```
results/<batch-id>/
  batch.json          # 批次记录（含每个 cell 的 status / result / error）
  report.md           # 批次比较报告（batch_compare.markdown）
  audit.md            # 质疑性评审
  audit.json
  manuscript.md       # 论文
  manuscript.json     # 结构化章节，供二次渲染
  <cell-id>.json      # 单格研究记录
  <cell-id>.md        # 单格报告
```

### 4.6 边界（写进 README 与论文方法节）

- 不承诺外部新闻 / 真实工作数据可复现（`research_batches_api.py:81` 今天就在警告）。
- 固定种子不保证外部模型完全确定；重复运行只能描述输出波动，不构成跨种子稳健性证据。
- 完整性哈希**不是来源认证**——只运行自己认可的协议。
- 独立运行产出的是**仿真稳健性**证据，不能直接当作现实效力证据。

---

## 5. 子项目二：质疑性评审（`gaworld/research/audit.py`）

### 5.1 两层结构

**第一层 · 代码确定性检查**。每条检查给出 `severity ∈ {fatal, major, minor}` 与 `status ∈ {detected, insufficient, stable}`，判据全部是可复算的量。

共 **14 条**。每条检查给出 `severity ∈ {fatal, major, minor}` 与 `status ∈ {detected, insufficient, stable, not_applicable}`，判据全部是可复算的量。

| id | 检查 | 严重度 | 触发条件 | 数据来源 |
|---|---|---|---|---|
| A01 | 稳健性证据不足 | major | 有效种子数 < 2，或某格有效运行数 < 5 | 假设行 `seeds_with_data`；批次 `groups[].n` |
| A02 | 结论不挂假设 | major | 解读中存在 `grounded: false` 的 finding | `interpret.check_claims` 的 `grounded` |
| A03 | 方向性指标被当大小引用 | major | 解读中存在 `cites_size: true` 的 finding | `interpret.check_claims` 的 `cites_size` |
| A04 | 区间跨零却断言有效应 | major | 假设的 `seed_ci` 跨 0 且解读断言了效应 | 假设行 `seed_ci`；批次 `groups[].ci95` |
| A05 | 结论依赖模型选择 | major | 同一假设在不同 provider 下 verdict 不一致 | `batch_compare` 的 `groups` 按 provider 分组 |
| A06 | 跨种子方向不稳 | major | 方向一致率 < 0.8 | 假设行 `effects[].effect` 对 `direction`（`increase` / `decrease`） |
| A07 | 跨城差异无区间 | minor | 存在无 CI 的 city contrast | `batch_compare.contrasts` 中 `kind == "city"` |
| A08 | 存在失败或缺失运行 | major | 批次里有 failed / interrupted / stopped cell | 批次 `cells[].status` |
| A09 | 模型调用失败率过高 | major | `request_failure_rate` > 0.1 | `batch_compare.runtime_metrics` |
| A10 | **可比性版本混合** | **fatal** | `evaluation["comparability"]["mixed"]` 或 `mixed_runtime` | `evaluate` 返回的 `comparability` |
| A11 | **非传输配置指纹不符** | **fatal** | `nonportable_hash` 与来源不一致（跑的就不是同一个系统） | `batch_inputs.nonportable_hash` |
| A12 | 外部效度未声明 | minor | 城市数 = 1 且协议的 `notes` 未声明「结论限于所测城市」这类适用范围 | 批次 `matrix.cities`；协议 `notes` |
| A13 | 把仿真结论说成真人行为 | major | 散文出现真人语境断言（`人们会` / `真人` / `现实中人们`）且同句无仿真限定词（`居民` / `仿真` / `代理人` / `模拟`） | 论文散文 |
| A14 | 指标与处理同源 | major | 被测指标出现在处理条件的 `config` 补丁里（处理直接参数化了被测量 → 循环论证） | `protocol.conditions[].config` vs `hypothesis.measure` |

**层级适用**：

- A01 / A04 / A06 在**研究级**（单个 study）与**批次级**都跑，判据分别取假设行与 `batch_compare` 的组。
- A05 / A07 / A08 / A09 / A12 只在**批次级**有对象；研究级标 `not_applicable`。
- A02 / A03 依赖解读。解读缺失（模型调用失败）时标 `not_applicable`，**不标 detected**——没有解读不等于解读有问题。
- A13 / A14 走规则与关键词，**不新增模型调用**。

**第二层 · 模型批注**。审稿人模型收到：协议摘要（设计 / 假设 / 条件）、判定表、第一层检查卡、批次比较、已有解读。输出契约：

```json
{"objections": [
  {"anchor": {"kind": "check", "id": "A05"},
   "severity": "fatal|major|minor",
   "objection": "…",
   "why_it_matters": "…",
   "improvement": "…具体可做的事…"}
 ],
 "not_checked": ["…代码的 14 条规则没有覆盖、但审稿人自认为没查的方面…"]}
```

- 每条 objection **必须**带锚点：锚到某个 check id，或锚到某个具体数字（如 `H1.mean`）。
- `improvement` 必须是可执行的动作（「改用 X 指标重跑」），不是「需要更谨慎」。
- `not_checked` 是**必填**的诚实性字段：模型必须自陈盲区。规则能兜住「有依据的批评」，兜不住「模型没想到的缺陷」——只能靠模型自己把盲区说出来。缺 `not_checked` 的回答按 `not_checked: ["（模型未说明盲区）"]` 处理，并在审计卡上标注。

### 5.2 代码审计质疑（D10）

模型给的每条 objection 过三道闸：

1. **锚点解析**：解析不到 → 保留展示，标 `grounded: false`，**不计入判定**。
2. **事实核对**：与代码算出的事实矛盾 → 标 `contradicted` 并剔除（例：模型说「样本量不足」，代码算到 n=200 → 剔除）。
3. **严重度封顶**：模型不能把代码评为 `minor` 的条目报成 `fatal`。代码为每个锚点定一个**上限**；模型报的严重度取 `min(模型值, 上限)`。

> 这一层是「质疑也要被质疑」。没有它，「质疑性分析」会退化成第二个幻觉源。

### 5.3 发表判定（D11）

```
fatal ≥ 1  → not_publishable   （不建议发表）
major ≥ 1  → major_revision    （需大修）
minor ≥ 1  → publishable_with_minor
否则       → publishable
```

**硬闸**：全部假设的 verdict 为 `inconclusive` / `unmeasured` 时，判定**不得高于 `major_revision`**。

判定是**研究级**属性，不是模型的一句话。它写进报告、审计、论文的局限节与结论节。

### 5.4 审稿人模型（D12）

- 配置：`research_workbench.audit_provider`（provider 名）。缺省回落该研究的 provider。
- 冻结参数随 `experiment.json` 走（`audit_model` + `audit_model_fingerprint`），保证独立运行时用的是**同一个**审稿人模型。
- 使用的 provider / model / 指纹记入 `model_provenance`，并写进论文方法节：「质疑由模型 X 完成」。
- **审稿人模型失败 → 降级**（D15）：只剩第一层代码检查，`audit_degraded: true`，论文照出，局限节说明「本次未做模型级质疑」。

### 5.5 落盘

- 研究级：`output/research/studies/<id>/audit.json` + `audit.md`
- 批次级：`output/research/batches/<id>/audit.json` + `audit.md`

---

## 6. 子项目三：论文生成（`gaworld/research/manuscript.py`）

### 6.1 章节结构

| 章节 | 来源 | 数字来源 |
|---|---|---|
| 标题 / 关键词 | 协议标题 + 假设关键词 | — |
| 摘要 | **模型**（数字只准用 `{{slot}}` token） | token 解析 |
| 1 引言 | **模型** | 不得出现裸数字 |
| 2 方法 | **代码**（设计 / 样本 / 模型 / 城市 / 种子 / 判定规则 / 可比性版本 / 审稿人模型） | 代码 |
| 3 结果 | **代码**（逐假设表 + 跨模型表 + 跨城表） | 代码 |
| 4 讨论 | **模型**（只能引用假设 id 与方向） | 不得出现裸数字 |
| 5 局限 | **代码**（从审计卡生成） | 代码 |
| 6 结论 | **代码**（从 verdict 生成） | 代码 |
| 附录 A 预注册协议 | 代码（协议原文 + 指纹） | — |
| 附录 B 质疑性评审 | 代码（审计卡 + 模型批注） | — |

### 6.2 数字绑定机制（D13）

代码先建一张**槽位表**：

```
H1.verdict, H1.mean, H1.seed_ci, H1.seeds_with_data, H1.direction,
H1.direction_only, H1.effect[seed42],
batch.groups[provider][hypothesis].ci95, batch.groups[provider][hypothesis].direction_rate,
batch.contrasts[..].difference, batch.contrasts[..].ci95, …
```

槽位名直接取 `evaluate` 与 `batch_compare` 的字段名（`seed_ci` / `seeds_with_data` / `direction_only` / `direction_rate`），不另造一套口径——槽位表就是这两份结构的扁平视图。

模型散文里写 `{{H1.mean}}` 这样的**显式 token**。代码解析后：

- token 解析不到 → 该句回落到代码模板；摘要整体回落到代码模板。
- 散文中出现**未经 token 的裸数字** → 标 `unbound_number`，写入 `manuscript.json` 的 `warnings`，并在局限节列出。

**Results / Method / Limitations / Conclusion 四节完全由代码生成**，模型不碰——这四节是数字与判定所在，交给模型就是交给幻觉。

### 6.3 导出闸门（D14）

- `verdict = not_publishable` → **不允许导出投稿稿**（下载接口返回明确说明）。
- 论文本身照常生成、界面可见、附录 B 完整——研究者需要看见自己的研究被自己的评审毙掉。
- `major_revision` → 允许导出，但在文首加一条醒目的评审提示。

### 6.4 落盘

- 研究级：`output/research/studies/<id>/manuscript.md` + `manuscript.json`
- 批次级：`output/research/batches/<id>/manuscript.md` + `manuscript.json`（D18：批次级为主，单格作附录素材）

---

## 7. HTTP 接口

新增路由**全部**要进 `gaworld/apps/openapi.py`（`tests/test_openapi.py` 会卡），每个新模块在 `gaworld/apps/routes.py` 只占一行。

| 路由 | 方法 | 作用 |
|---|---|---|
| `/api/research/studies/{id}/audit` | GET | 读取审计结果（不存在则 404） |
| `/api/research/studies/{id}/audit` | POST | 运行审计（后台任务） |
| `/api/research/studies/{id}/manuscript` | GET | 读取论文 |
| `/api/research/studies/{id}/manuscript` | POST | 生成论文（后台任务） |
| `/api/research/studies/{id}/submission` | GET | 导出投稿稿（受 D14 闸门约束） |
| `/api/research/batches/{id}/audit` | GET / POST | 批次级审计 |
| `/api/research/batches/{id}/manuscript` | GET / POST | 批次级论文 |
| `/api/research/batches/{id}/submission` | GET | 导出批次投稿稿 |
| `/api/research/audit/context` | GET | 可选审稿人 provider 列表 + 预算预估 |

---

## 8. 前端

`site/dashboard/research.html` 新增一个 tab：**「论文与评审」**（`data-tab="manuscript"`）。

- 沿用现有 masthead + tab strip 规则（AGENTS.md：一个页面的多个视图只留一个 masthead，切换器贴在 band 底部）。
- 面板内容：审计卡（每条检查一行，状态 + 依据 + 严重度）→ 模型批注列表（含 `grounded: false` / `contradicted` 的标记）→ 发表判定徽标 → 论文预览（Markdown 渲染）→ 导出按钮（按 D14 禁用/启用）。
- 页面自带浅色底的面板必须用 token 并给出暗色值（`site/tokens.css`）。
- i18n：`site/dashboard/locales/{zh-CN,en}.json` 补 key；带占位符的 key 一律用 `__f`。

---

## 9. 硬约束

- **新代码只进 `gaworld/`**（AGENTS.md）。不新增根目录模块。`generative_city_sim.py` 与 `run_simulation` 的行数预算不碰。
- **研究工具走模块模式，不走插件**（D17）——不 hook 仿真生命周期。
- **不升 Epoch**（D8）——仿真默认行为不变。包格式用 `schema` 表达。
- **一切有出处**：每个数字、每条批评、每条严重度都能回指到代码算出的结构。
- **模型调用要计数**：`gaworld.accounts.usage` 的软配额在审计与论文两次调用上同样生效。
- **成本预估要出现在跑前检查里**：审计 ≈ 1 次调用，论文 ≈ 1 次调用，量级远小于仿真本身，但要走 `gaworld/research/budget.py`。
- **测试**：`tests/test_research_{standalone,audit,manuscript}.py`，全部 mock LLM、不碰网络。审计与论文的测试必须覆盖「模型给错严重度」「模型给矛盾事实」「token 解析不到」三条降级路径。

---

## 10. 风险

| 风险 | 缓解 | 残余风险 |
|---|---|---|
| 独立运行与网页运行结果不一致 | 两条路径共用 `execution.py` / `batch_plan.py`；同一份包分别用两条路径跑同一 cell，比对 `evaluation` 摘要的**测试** | 引擎本身的子进程差异（路径、env）仍可能影响结果，靠 epoch + 指纹暴露 |
| 审计模型与仿真模型同源导致盲区 | D12 允许指定独立审稿人模型；`audit_model_fingerprint` 记入方法节 | 用户不指定时仍同源；方法节会写明这一点 |
| 质疑被当成权威 | 判定由代码算（D11）；模型严重度被封顶（D10）；意见全部带锚点 | 仍然依赖模型发现「代码没想到的缺陷」——这一类无法用规则兜底，只能靠 `not_checked` 字段显式列出模型的盲区 |
| 论文被当成真人研究 | 方法节固定声明这是代理人仿真；结果节固定带 `rc.SCOPE` 适用范围；A13 检查拦截「说成真人行为」 | 无法根除，只能靠限定语与检查双重兜底 |
| 包格式升级打断旧包 | schema 明确拒绝 + 可读错误信息 | 旧包需重新导出 |

---

## 11. 落地顺序

| 阶段 | 内容 | 完成判据 |
|---|---|---|
| **P0** | `execution.py` + `batch_plan.py` 抽出；`research_api` / `research_batches_api` 改为委托，行为不变 | 现有测试全绿；网页跑一条批次的 `evaluation` 与改造前逐字段相同 |
| **P1** | `launcher.resolve_workspace()` + `effective_config(root=)`；`standalone.py` 最小可跑（只跑数字，不出论文） | 一个 schema 2 包能在本机脱离服务跑完，产出 `batch.json` + `report.md` |
| **P2** | `batch_export` 升 schema 2，ZIP 换 shim、删 client | 导出包解压后 `python run_experiment.py` 在无服务机器上跑通 |
| **P3** | `audit.py` 第一层（14 条确定性检查）+ 第二层（模型批注）+ 代码审计质疑 + 发表判定 | 单元测试覆盖三条降级路径；网页可读审计卡 |
| **P4** | `manuscript.py`：代码章节 + 模型散文 + token 绑定 + 导出闸门 | 论文里的每个数字都能回指槽位；裸数字被标记 |
| **P5** | 网页「论文与评审」tab；开放 API 路由 + openapi 文档 | `tests/test_openapi.py` 绿；i18n 齐全 |
| **P6** | 文档：`docs/RESEARCH_WORKBENCH_TUTORIAL.md` 增补三节 | 教程能独立走通「导出 → 本机跑 → 出论文与评审」 |

**P0–P2 是子项目一；P3–P4 是子项目二、三；P5–P6 是接线。** P3 可与 P1/P2 并行（审计只依赖 `evaluate` 与 `batch_compare` 的输出）。

**实施计划拆成两份**（避免一份计划跨越两个语义层）：

- **计划 A · 独立可运行实验体**：P0 → P1 → P2。终点是一个 schema 2 的包能在无服务机器上跑出 `batch.json` + `report.md`。
- **计划 B · 研究产出（质疑 + 论文）**：P3 → P4 → P5 → P6。终点是网页与独立运行都能产出 `audit.md` + `manuscript.md`。

两份计划共享 P0 抽出的 `execution.py` / `batch_plan.py`，所以**先做计划 A 的 P0**。

---

## 12. 待用户确认

1. **审稿人模型未指定时**：默认回落该研究的 provider（本文档采用），还是强制显式指定、缺省即拒绝出审计？
2. **批次级论文 vs 单格论文**：本文档采用批次级为主（D18）。是否也要提供「只导出某一个 cell 的独立论文」？
3. **投稿稿闸门**：本文档采用「论文照出、导出受阻」（D14）。是否希望改为「判定为需大修时也允许导出，但强制文首带提示」？
