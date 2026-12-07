# 政府模块 v2：从规则改写器到可问责的治理主体（2026-12-01）

> **类型**：提案 ｜ **状态**：🚧 实现未落地 ｜ **更新**：2026-12-01 ｜ [文档索引](../README.md)

代码：`gaworld/public_sector/`（核心）、`gaworld/public_opinion/`、`gaworld/elections/`、`gaworld/civic_services/`（三个平级插件包）
配置：`CONFIG["public_sector"]`
面板：控制台「外部系统 → 公共部门」
测试：`tests/test_public_sector.py`、`tests/test_economy_gov_flow.py`、`tests/test_public_opinion.py`、`tests/test_elections.py`、`tests/test_civic_services.py`

---

## 0. 为什么

公共部门模块现在能做四件事：选一个政府、给它一组政策旋钮、让政策改写经济规则、
在换届时换一个政府。这是**规则改写器**，不是仿真里的**行为主体**。

这个区别决定了两件事：

* **研究价值**。仓库已经是研究平台（研究工作台、平行世界、政策仿真），但公共部门
  还只是「一个能手动拧的旋钮」，**不能当可检验的自变量**。没有民意反馈和绩效指标，
  居民对政策既不表态也不改变行为，于是「福利型政府会不会降低劳动供给」这类问题
  在这里问不出来。
* **制度真实感**。政府没有机构、没有预算约束、没有可以被问责的对象。「换届」是配置
  里的一个日期翻页，没有竞选、没有失败的可能、没有政治承诺的继承。

本提案把这两件事缝成一件：**让政府成为一个有预算、有机构、能被居民问责的治理主体**。
居民的生活事实（失业、领到补贴、医保自付、灾害损失）生成对政府的态度，态度聚成民意，
民意决定谁执政，执政者的承诺进入一份可被追踪的清单，政府的每一笔支出进一份可被审计的账本。

---

## 1. 现状诊断

### 1.1 模块今天的形状

| 环节 | 现状 | 位置 |
| --- | --- | --- |
| 政府定义 | `{name, description, policies}`，6 个内置 | `gaworld/settings/public_sector.py:38` |
| 政策杠杆 | 8 根：个税起征点·税负倍数·社保倍数·医保报销区间·最低时薪 + 失业救济/养老金/基本收入 | `gaworld/public_sector/policy.py:54` |
| 作用方式 | `derive_economy(base, policies)` 每次都从 base 重算，覆写 `config["economy"]` | `gaworld/public_sector/policy.py:172` |
| 转移支付 | 日结，从政府池扣、记入居民账户（双边记账） | `gaworld/public_sector/plugin.py:238` |
| 换届 | 配置里的 `schedule`（day → government）+ 干预 `set_government` | `gaworld/public_sector/plugin.py:205` |
| 居民知情 | 每日一条简报（`announce` 开关）+ 换届时通知 | `gaworld/public_sector/plugin.py:303` |
| 产物 | 4 条 jsonl：daily / change / decree / broadcast | `gaworld/public_sector/plugin.py:290` |

### 1.2 六个洞

1. **财政单向、无上限，政府可以无限印钞。** 池子为负也不拦，照发不误；转移支付
   双边记账，货币守恒审计照样通过，但钱是凭空造的（`gaworld/public_sector/plugin.py:275`）。
2. **财政表只记了半边。** `public_sector.daily` 有支出没收入，也没有医保报销的流出
   （那笔在 `gaworld/economy/finance.py:1104` 扣池子）。面板算不出资产负债表，
   更算不出赤字率。行政成本也恒为 0，于是「全民基本收入」在模型里是纯转移。
3. **政府没有需求侧。** 居民对政府没有态度：没有支持率、没有信任、没有「这个政府
   我不信任」进 agent 状态或记忆。`announce` 只念事实，不产生反馈。
4. **政策只改规则，不改行为。** 最低时薪↑不改变求职强度，加税不改变避税行为，砍救济
   不把人推向非正规就业。经济模块里 `min_hourly_income` 本来就在跑，所以政策是**覆盖**
   而非**刺激**。
5. **换届是配置翻页。** 没有选举、没有候选人、没有连任失败的可能、没有政治承诺的继承
   福利型政府一换小政府，退休金当天蒸发（因为每次都从 base 重算）。
6. **杠杆只覆盖经济。** 住房、教育、医疗、环境、劳动法、产业、灾害响应全空 ——
   而 `work`/`family`/`world`/`env`/`health` 这些模块正好是现成的着力点。

### 1.3 三个实现缺陷（无论往哪个方向走都该先修）

* **`decree` 污染全局配置。** 它原地改了 `ctx.config` 里该政府的 `policies`
  （`gaworld/public_sector/plugin.py:133`），而 `on_simulation_end` 只把 `economy` 还原
  （`gaworld/public_sector/plugin.py:373`）。`ctx.config` 就是全局 `CONFIG` 本体
  （`generative_city_sim.py:2219`），所以一次 decree 之后进程内 CONFIG 的政策就永久变了
  经济和政策一存一亡，不对称。
* **负池无约束。** 池子为负仍照发钱（见 1.2 第 1 条）。
* **快进模式下居民根本看不到政府。** `perception.compose` 只在 tick 管线发
  （`gaworld/sim/_stages.py:319`）；快进/长周期管线走的是 `fast_forward.perception.sections`
  （`generative_city_sim.py:2641`）。而公共部门只订阅了 `perception.compose`。
  **后果：`--fast-forward` 跑的长周期仿真里，居民永远收不到施政简报和公告。**

---

## 2. 目标与非目标

### 目标

1. 财政要能对账：收入、支出、行政成本、赤字、债务、利息全部记账，赤字有策略。
2. 政策打折：政策不再瞬间生效，处室有能力值，居民承受的是**生效值**而非**公告值**。
3. 承诺继承：换届时未兑现的承诺按资格条件保底，违约需要显式动作并被记录。
4. 民意：居民持有对现任政府的支持度与对制度的信任，双轨（LLM / 确定性）产生。
5. 选举：内生选举可开关，默认仍是外生（配置 / 干预驱动），两种模式产出同一套记录。
6. 公共服务：学校 / 医院 / 诊所 / 政务窗口成为有质量、容量、覆盖范围的实体，
   居民到达时结算服务获取，且服务预算走同一本账。
7. 绩效指标：失业率、基尼、贫困率等每日可查，政策效果有被归因的落点。

### 非目标（明确不做）

* 多层级政府（市 / 区 / 街道）。
* 官员作为仿真角色、寻租与腐败。
* 政治竞选广告与舆论操纵。
* 公共服务实体化到有员工和班表。

这些会把设计从「一个可检验的治理主体」变成「一个国家模型」，且与仓库其他模块的
耦合面极大，留到有明确研究问题时再说。

---

## 3. 架构：核心 + 三个平级插件包

**预算留在核心**，不单独成插件，因为账本和「每天改写经济规则」是同一件事，
拆开会让核心和预算插件互相读对方的状态。

```
gaworld/public_sector/          # 核心：public_sector.enabled 控制
├── policy.py         现有：杠杆目录、derive_economy、validate_config
├── state.py          新：政府状态的唯一读写出口
├── offices.py        新：处室与执行度（政策打折模型）
├── commitments.py    新：承诺继承与违约
├── ledger.py         新：预算账本、赤字策略、绩效指标
├── plugin.py         现有，瘦身：改写经济规则、支付转移支付、记录、感知简报、干预
gaworld/public_opinion/         # 民意：public_sector.modules.opinion 控制
gaworld/elections/              # 选举：public_sector.modules.elections 控制
gaworld/civic_services/         # 公共服务实体：public_sector.modules.services 控制
```

跨插件只走 `ctx.plugin_state("public_sector")`内核文档原话是「其他插件可以读，
但不得 import 拥有者的内部」（`gaworld/kernel/context.py:40`），这正好是政府状态对外的
合法出口。

包名避开了仓库里已有的「对外服务」（`site/dashboard/external.js` 的 `services` 页签是
连通性 / LLM 路由 / 外部信息源），公共服务包因此叫 `civic_services`。

---

## 4. 核心数据模型

### 4.1 政府档案（扩展）

```python
"welfare": {
    "name": "福利型政府",
    "description": "…",
    "policies":   { …现有 8 根杠杆… },
    "offices":    {"tax": 0.9, "social": 0.85, "medical": 0.8, "welfare": 0.95},
    "commitments":[],
    "term_days": 365,
}
```

`offices` 可选，缺省的处室 `capacity` 取 1.0（见 4.3）。`commitments` 见 4.4。

### 4.2 政府状态接口（`state.py`）

核心插件持有唯一一份政府状态，其它插件通过它读写：

| 读 | 写 |
| --- | --- |
| `current(ctx)` → `{id, name, since_day, term_days}` | `set_government(ctx, gid, source)` |
| `effective_policies(ctx)` → **实际生效值**（已打折） | `target_policies(ctx)` → 公告值 |
| `commitments(ctx)` | `add_commitment(ctx, …)` / `breach_commitment(ctx, …)` |
| `ledger(ctx)` → 今日 / 累计账本 | `record_ledger_row(ctx, row)` |
| `office_capacity(ctx, lever)` | — |

**关键区分：`effective`（居民实际承受的）≠ `target`（公告的）。** 这个差就是
「宣布 20、实到 16」，是制度真实感的核心可研究量。

### 4.3 处室与执行度（`offices.py`）

**两个数，不混用：**

| 数字 | 含义 | 默认 |
| --- | --- | --- |
| `options.execution_rate` | 规则类杠杆**每日推进的比例**（数值打折的速度） | 0.25 |
| `offices.<name>.capacity` | 处室能力 | 1.0 |

每根杠杆归属一个处室：

| 处室 | 管辖的杠杆 | `capacity` 的作用方式 |
| --- | --- | --- |
| `tax` | `income_tax_exemption`、`income_tax_rate_scale` | 推进速度的乘子 |
| `social` | `social_insurance_rate_scale` | 推进速度的乘子 |
| `medical` | `medical_reimbursement` | 推进速度的乘子 |
| `labor` | `min_hourly_wage` | 推进速度的乘子 |
| `welfare` | `unemployment_benefit_daily`、`pension_daily`、`basic_income_daily` | **登记率**（见下） |

**规则类杠杆：数值打折。**

```
delay_days 之后开始推进；此后每日：
    v ← v + (target − v) × execution_rate × capacity(lever 的处室)
```

默认 `delay_days = 1`、`execution_rate = 0.25`、`capacity = 1.0` → 约 8 天到 90%。
打折后的值通过 `derive_economy` 传给经济模块，也就是说，**打折后的值才是真正写进
`config["economy"]` 的值**，居民被最低时薪 16 而不是 20 约束。

**转移支付：登记率。** 直接拨款没有「打折后的数值」，但有「发不出去的人」。
`welfare` 处的 `capacity` 直接就是**登记率**：每个居民在登记时按它抽样一次，决定他是否
被登记为受益人，**一次定终身，不逐日重抽**。未登记者拿不到转移支付。

选这个语义而不是逐日随机，是因为它稳定、可解释，而且制造了一个真实的不平等：
**没被登记的多半是非正规就业者**，他们被系统性排除在福利之外 → 产生 `grievance` →
压低对政府的支持度 → 「政策覆盖面」于是成为一个可研究的结果变量。
只付实际发了的部分，两边照旧记账。

### 4.4 承诺继承与违约（`commitments.py`）

```python
{"lever": "pension_daily", "floor": 120.0, "eligible": "age>=60", "since": 30,
 "note": "承诺 65 岁以上不低于 120 元/天"}
```

* **换届时**：新政府该杠杆的值被 `max(新值, floor)` 夹住，但**只对满足 `eligible`
  的居民**生效（已退休的保住，新退休的按新政策）。这正是现实中养老金承诺的形态。
* **`eligible` 的文法**：`eligible` 是一段受限谓词字符串，只支持两种形式 ——
  `all`（全体）或 `age>=N`（年龄不低于 N）。写别的形式一律拒绝启动，
  不用正则去猜。
* **违约**：把值压到 floor 以下需要**显式动作** `public_sector.breach_commitment(id, reason)`，
  记违约事件 → 民意惩罚、面板高亮。默认不违约。

### 4.5 预算账本与赤字策略（`ledger.py`）

```
每日：inflow（税收 + 社保 + 其他流入）
      outlay（转移支付 + 医保报销 + 行政成本 + 债务利息）
      net = inflow − outlay
      debt = max(0, −政府池余额)
```

`deficit_policy` 三选一：

* `debt`（默认）， 允许举债，按日息计息；
* `austerity`赤字 / 年化收入超 `deficit_limit`（默认 0.30）时，**自动按比例削减
  可调支出**（转移支付类），并记 `public_sector.fiscal` 行；
* `freeze`超阈值时冻结新政策颁布。

**年化收入**的定义写死，避免「赤字率」有两种算法：近 30 个自然日的 `inflow` 之和
× (365 / 30)。运行不足 30 天时按已有的天数折算。

行政成本：`admin_cost_rate`（占支出比，默认 2%）。今天行政成本恒为 0，
「全民基本收入」在模型里是纯转移，这不对。

### 4.6 base / target / effective 三层语义

| 层 | 含义 | 存在哪 |
| --- | --- | --- |
| base | 运行起点的经济配置 | `state["base_economy"]`（运行开始时快照） |
| target | 政策公告的值 | 政府档案的 `policies` |
| effective | 打折后的实际生效值 | `state["effective_policies"]`，每日推进 |

`derive_economy(base, policies)` 的**签名不变**，它仍然接收「一份 policies」，
只是核心插件传给它的**不再是政府档案里的 target，而是 effective**。打折这一步留在
插件层，函数本身不必知道处室这回事。

只有 effective 写进 `config["economy"]`。换届时 effective 重新从 base 起算，
**不继承上一任的折扣进度**，政策换人就重置，这符合现实。

---

## 5. 民意（`gaworld/public_opinion/`）

### 5.1 态度数据（存 `ctx.agent_ext(agent, "public_opinion")`）

```python
{"support": 0.5,      # 对现任政府的支持度
 "trust": 0.5,        # 对制度的信任（与支持度分离）
 "grievance": "",     # 最具体的一件不满
 "reason": "",        # 一句话理由（LLM 模式产出）
 "updated_day": 12}
```

**支持度与信任分离**是关键：换届后支持度重置（对新政府没有既有态度），但信任是长期
沉淀的，这让「反复换届、民众不信任」成为一个可观察的状态。

### 5.2 更新时机

每日一次，在居民当天**首次感知**时（`perception.compose`，排在核心 `_brief` 之后）。
「首次」沿用现有的 `ext["brief_day"] == day` 判据，同一天的后续感知不再重复更新。
**两条管线都要接**（见 8.2），否则长周期跑出来支持度全是默认值。

### 5.3 输入事实（确定性部分）

事实是**从居民身上真的发生的事里读出来的**，每一条都能说清来源：

| 事实 | 什么时候成立 | 权重 |
| --- | --- | --- |
| `unemployment_benefit_paid` / `pension_paid` / `basic_income_paid` | 这次结算里真的领到了 | +0.05 / +0.03 / +0.04 |
| `unemployment_benefit_missed` / `pension_missed` | **在花名册上，却没拿到** | −0.08 / −0.06 |
| `not_registered` | 符合资格，但**没被登记进花名册** —— 最尖锐的一件不满 | −0.07 |
| `benefit_cut` | 新政府把这项待遇**砍了**（比上一任少） | −0.09 |
| `disaster_loss` | 这个月过得差（经济安全感 < 0.35） | −0.10 |
| `service_unmet` | 公共服务没让他满意（公共服务阶段接入） | −0.04 |

「在册却没拿到」与「没被登记」是**两件事**：前者是政府失信，后者是政府压根没把他算进去。
第一笔结算之前谁都不在册，所以那之前没有事实 —— 居民还没被政府对不起过。

设计里原列的「政策变更、失业持续天数、税负变化、医保自付比例」没有进第一版实现：
它们要么还没有可靠的数据来源，要么与已有的事实重复。要接的话是加事实，不是改语义。

### 5.4 两种模式

* **LLM（默认）**：把上述事实 + 人设（价值观 / 性格）+ 现行政策摘要喂给模型 →
  「用一句中文说明你对现任政府的看法，并给出 0–100 的支持度」→ 正则抽数，容错走
  `gaworld/llm/parsing.py`。每天每人多一次调用（相对每天已有约 48 次，增量约 2%）。
  模型故障 → `on_failure="empty"` → 自动回落确定性模式。
* **确定性**：`support' = clamp(support + Σ受益项 − Σ受损项)`，再向 0.5 缓慢回归
  （遗忘 `×0.98`）。既是降级路径，也是可复现的对照模式。

### 5.5 聚合与记忆

* 每日记录平均支持度、按收入分位 / 年龄段 / 职业分组的支持度、净支持度、直方图 →
  `public_sector.opinion` 行。
* 态度显著变化时写一条记忆（「失业两个月没领到救济，对市政府有点失望」）→ 进
  `gaworld/memory/store.py`，于是态度在后续决策里**看得见**。

---

## 6. 选举（`gaworld/elections/`）

### 6.1 模式

两个开关各管一件事：`modules.elections` 决定这个插件包是否装配；
`options.elections_mode` 决定选举怎么发生： `off`（默认）/ `scheduled`
（每 `term_days` 自动）/ `event`（干预 `public_sector.hold_election` 触发）。
`modules.elections` 为假时 `elections_mode` 不起作用。

### 6.2 候选人与纲领

**每个政府档案就是一个纲领**。候选人在「现职政府 + 其他已配置政府」之间产生 ——
已有的 6 个内置档案天然构成多党。新增可选字段 `ideology` 标签，用于竞选时匹配居民
档案里已有的 `values` 字段。

### 6.3 投票（私投 → 公开）

照搬 referendum 游戏里那个正确的做法：**先私下问，再公开票数**。每居民一票，
权重 = `support × 参政倾向`（年龄、收入、政治关注度）。选举日一次性 N 次调用，
成本可接受。

投票解析下沉到 **`gaworld/core/ballot.py`**，签名按「选项集」参数化：

```python
def parse_ballot(raw: str, options: list[str]) -> dict:
    """→ {"choice": <options 之一或 "other">, "strength": 0–100, "say": "…"}"""

def tally_ballots(votes: list[dict], options: list[str]) -> dict:
    """→ 各选项票数、平均强度、弃权/其他计数"""
```

`gaworld/apps/referendum_api.py` 反过来依赖它，不新增架构违例
（`gaworld/apps` 是最外层，域内包不得反向依赖，见 `tests/test_architecture.py`），
也不留两套实现。referendum 现有的 `parse_vote` / `tally` 保留原公开签名与行为
（`stance` 取 `支持`/`反对`/`弃权`/`其他`），内部映射到通用的 `choice` 语义，
现有测试不受影响。

### 6.4 结果与承诺

* 相对多数胜出，平票则现职续任 → `set_government(ctx, winner, source="election")`。
* **新政府上台时把竞选承诺转成核心的 `commitments`**，于是「兑现承诺」可追踪、
  「违背承诺」可被民意惩罚（衔接 4.4）。
* 连任不是特例：就是现任又赢了一次。统计 `incumbent_win_rate` / `avg_tenure` /
  `avg_broken_promises`。

### 6.5 记录

`public_sector.election` 行：候选人、票数、投票率、支持度快照、结果、承诺清单。

---

## 7. 公共服务（`gaworld/civic_services/`）

### 7.1 载体

直接复用地图里已有的 POI：`education` / `medical` / `clinic` / `government` 分类。
「学习 / 上课 / 看病 / 体检」本来就解析到这些 POI（`gaworld/world/city_map.py:1628`），
公务 / 警察 / 消防职业也指向 government POI（`gaworld/world/city_map.py:1667`）：
**地点这一半已经存在**，缺的只是服务属性。

### 7.2 每个 POI 挂一份服务档案

```python
{"id": "node_id", "kind": "school|hospital|clinic|office",
 "owner": "government|private",     # 公办 / 民办
 "quality": 0.0–1.0,                # 服务质量（政府投入决定）
 "slots": 120,                      # 日容量（注意：与处室的 capacity 不是一回事）
 "coverage": "district_a", "fee": 0.0}
```

### 7.3 政府怎么配置

新增 `CONFIG["public_sector"]["civic_services"]` 段（不塞进 `LEVERS`它不是一根
改写经济规则的杠杆，而是一笔要进预算账本的日常支出）：
`education_budget_daily` / `health_budget_daily` / `security_budget_daily` ——
按片区人口把预算摊到片区内的 POI，提升其 `quality`；民办 POI 政府只定最低服务标准，
不投钱。

### 7.4 服务获取结算（挂 `agent.moved`）

**达标线**：`quality ≥ 0.5` 视为服务达标；低于达标线的，效果按 `quality / 0.5` 线性打折，
并产生一条 `grievance`。

* **学校**：学生到达 education POI → 达标则获得教育服务，加速
  `gaworld/skills/` 的技能获得；不达标则效果打折并产生 `grievance`。
* **医院 / 诊所**：到达 medical POI → 治疗效果乘以 quality，接
  `gaworld/health/model.py` 的恢复速度。
* **窗口办事**：到达 government POI → 办事耗时与服务质量相关。

### 7.5 可达性是关键

好学校但太远，通勤长，净收益可能为负：交通由 `gaworld/world/location.py` 算。
于是「学校布局」成为一个真实的政策问题，而不只是把 quality 调高。

### 7.6 公共服务与财政的关系

公共服务**要花钱**，所以必须从 4.5 的预算账本出账。公共服务预算超支 → 赤字 → 触发赤字
策略 → 影响转移支付。这是整个设计里最漂亮的一环：**公共服务把制度真实感接回了财政约束**。

---

## 8. 可观测性

### 8.1 记录格式（全部向后兼容）

现有 4 条流的字段语义不动，只加不改：

| 流 | 变化 |
| --- | --- |
| `public_sector.daily` | **加** `revenue` / `outlay` / `net` / `debt` / `interest` / `admin_cost` / `registered` / `unregistered` / `effective_policies` / `target_policies`；原有字段全留 |
| `public_sector.fiscal` | 新增：每日财政全表 + 各原因金额拆解 + 赤字率 |
| `public_sector.metrics` | 新增：每日绩效（失业率 / 基尼 / 贫困率 / 中位收入 / 医保自付比 / 税负 / 转移支付占比） |
| `public_sector.opinion` | 新增：每日民意（平均支持度 / 信任 / 净支持度 / 直方图 / 分组 / top3 怨气） |
| `public_sector.election` | 新增：每次选举（候选人 / 票数 / 投票率 / 结果 / 承诺清单） |
| `public_sector.commitment` | 新增：承诺的设立、兑现、违约事件 |
| `public_sector.service` | 新增：每日公共服务（各 POI 的 quality / 服务量 / 预算） |
| `public_sector.deficit` | 新增：赤字事件（池子转负、举债上限、紧缩触发、冻结） |

### 8.2 两条管线都要接

公共部门当前只订阅 `perception.compose`，快进 / 长周期管线走的是
`fast_forward.perception.sections`。修法照抄 `organizations` 插件的写法
（`gaworld/organizations/plugin.py:35`）：**同时订阅 `perception.sections` 与
`fast_forward.perception.sections`**，简报、公告与民意更新在两条管线里都到达居民。

### 8.3 经济模块的改动：政府池收口

收入和支出必须能分开，否则「赤字率」是猜的。改法是在 `gaworld/economy/finance.py`
加一个收口函数：

```python
def move_government_pool(context, delta: float, reason: str) -> float:
    """Move money in or out of the government pool, and book the flow."""
```

池子余额照旧变，同时记 `runtime["gov_flow"][day] = {"in":…, "out":…, "by_reason": {…}}`。
所有碰池子的路径改走它，税收、社保、医保报销、彩票、奖金税、仪表盘注资，以及公共
部门的转移支付和行政成本。

**算术完全不变**，只是多记账；`conservation_audit.csv` 的列不动
（`gaworld/economy/finance.py:3322`）→ 默认运行的既有产物不变。

### 8.4 面板（`site/dashboard/external.js` 的 public 页签）

| 区块 | 内容 |
| --- | --- |
| 现任政府 | 名字、描述、任期第几天，**新增「公告 vs 实际生效」双列**，每根杠杆显示打折差距 |
| 财政 | 收入 / 支出 / 债务三条曲线 + 赤字阈值线 + 今日按原因拆解 |
| 绩效 | 失业率 / 基尼 / 贫困率 / 中位收入 |
| 民意 | 支持度曲线 + 分组条形 + 「最不满的三件事」 |
| 选举 | 历史结果表 + 连任率 + 平均任期 |
| 公共服务 | 按片区的 quality 热力 + 今日服务量 |
| 承诺 | 承诺清单 + 兑现 / 违约状态 |

遵守仪表盘规矩：token 化（`site/tokens.css`，深色模式有值）、i18n 用 `__()` / `__f()`
且带占位符的键不能走 `__()`、多视图页共用一个 masthead。

### 8.5 API 与干预

新干预（都走 `gaworld/kernel/interventions.py` 队列，下一个 tick 由仿真执行）：

```
public_sector.hold_election(note)              # 立即选举
public_sector.breach_commitment(lever, reason) # 显式违约（民意惩罚）
public_sector.set_service_budget(kind, amount) # 公共服务预算
```

新路由（`/api/external-systems/public/*`）：`fiscal` / `metrics` / `opinion` /
`elections` / `commitments` / `services` 六个 GET + `election` / `breach` /
`service-budget` 三个 POST。

**每个新路由必须登记进 `gaworld/apps/openapi.py`**，否则 `tests/test_openapi.py` 直接失败。

---

## 9. 配置

```python
"public_sector": {
    "enabled": False, "government": "baseline", "announce": True, "schedule": [],
    "modules": {"opinion": False, "elections": False, "services": False},
    "options": {
        "deficit_policy": "debt", "deficit_limit": 0.30,
        "admin_cost_rate": 0.02, "execution_rate": 0.25, "execution_delay_days": 1,
        "opinion_source": "llm",          # llm | deterministic
        "elections_mode": "off",          # off | scheduled | event
    },
    "civic_services": {                  # 仅 modules.services 打开时生效
        "education_budget_daily": 0.0,
        "health_budget_daily": 0.0,
        "security_budget_daily": 0.0,
    },
    "governments": { … },
}
```

`gaworld/settings/config_docs.py` 需要同步登记每个新键（中英两套文案），
`site/dashboard/docs.js` 的面板清单也要加。

---

## 10. 测试

| 文件 | 覆盖 |
| --- | --- |
| `tests/test_public_sector.py`（扩） | 执行度推进曲线、登记率抽样一次定终身、承诺继承 / 违约、赤字三策略、**decree 不污染全局 CONFIG（回归）**、快进模式下居民能读到简报、池子收口后守恒审计仍通过 |
| `tests/test_economy_gov_flow.py`（新） | 收口记账、收入 / 支出拆分准确、守恒不破 |
| `tests/test_public_opinion.py`（新） | LLM 解析容错、确定性推导、**双轨对同一事实给出一致结论**、模型故障回落、聚合正确 |
| `tests/test_elections.py`（新） | 选票解析、计票、承诺转化、连任 |
| `tests/test_civic_services.py`（新） | 预算→quality 分配、到达结算、对 skills / health 的影响 |

既有 `tests/test_public_sector.py` / `test_dashboard_external_systems.py` /
`test_architecture.py` / `test_openapi.py` 全绿。

---

## 11. 分期与验收

| 期 | 内容 | 验收 |
| --- | --- | --- |
| **0 修洞** | decree 不污染全局 CONFIG；**政府池为负时停止发放转移支付**（没钱不发，记一条 `public_sector.deficit` 事件；完整的举债 / 紧缩策略留到第 1 期）；快进模式补上简报与公告 | 三个回归测试红转绿；`tests/test_public_sector.py` 仍绿 |
| **1 核心 + 财政** | 政府池收口；处室执行度与登记率；承诺继承与违约；预算账本与赤字策略；绩效指标 | 赤字策略三态各有测试；`public_sector.fiscal` 与 `.metrics` 有内容 |
| **2 民意** | 态度存储（support / trust 分离）；LLM + 确定性双轨；聚合；态度写进记忆 | 双轨一致性测试；模型故障回落测试 |
| **3 选举** | 私投→公开投票；计票；承诺转化；连任统计 | 选举端到端测试；`public_sector.election` 有内容 |
| **4 公共服务** | POI 服务属性；按片区分配预算；到达结算；接入 skills / health | 服务质量→技能 / 健康的链路测试 |

---

## 12. 风险

1. 公共服务最容易失控，POI 品质 × 预算 × 可达性 × skills / health 四层耦合。
   建议它最后做，且**先只做学校**，验证链路再扩到医院。
2. **民意会改变居民行为**（态度进记忆后进入决策）→ 可能影响既有 baseline 研究。
   但公共部门默认关，不影响既有实验；开启后需在实验记录里注明。
3. **选举日的 LLM 调用集中爆发**（N 次 / 次选举）→ 快进路径需要跳过或降采样。
4. **三层语义要分清**（见 4.6）， base / target / effective 混用会让「政策生效值」
   和「公告值」在面板上对不上。
5. **经济模块收口要覆盖全路径**，仪表盘的货币注资干预也碰池子，漏掉一处就会
   让当日流量对不上。

---

## 13. 判定记录

| 判定 | 结论 | 依据 |
| --- | --- | --- |
| Epoch | **不需要追加** | 公共部门默认关，新 `modules.*` 开关默认关；经济模块的改动只加记账、不改算术、不改 `conservation_audit.csv` 的列；`gaworld/core/ballot.py` 的抽取是行为保持的重构。默认配置的产出不变 → 既有运行仍可比。**若后续决定把政府流量直接加进 `conservation_audit.csv` 的列，则必须追加 Epoch。** |
| 架构 | 合规 | 域内包不得 import `gaworld/apps`（`tests/test_architecture.py` 硬门禁），因此投票解析下沉到 `gaworld/core/ballot.py`，由 apps 反过来依赖；跨插件状态只走 `ctx.plugin_state`。 |
| 插件粒度 | 三个平级包 | 预算与核心同体（账本即「每天改写经济规则」），故不单独成插件；民意 / 选举 / 公共服务各自独立可开关，是三个子系统。 |
| 命名 | `civic_services` | 仓库里 `services` 已被「对外服务」占用（`site/dashboard/external.js` 的 `services` 页签）。 |

---

## 14. 实施中的修正（第 0、1 期落地时改定的语义）

设计写到纸上是一回事，跑起来是另一回事。以下六条是实施中由测试逼出来的修正 ——
**每一处都改了模型的行为，所以记在这里，而不是悄悄改掉。**

| # | 原设计 | 改成 | 为什么 |
| --- | --- | --- | --- |
| 1 | 政府池为负时停止发放转移支付 | 政府照发，但窟窿记在账上，赤字政策接管 | 守卫会让债务永远无法累积，于是赤字刹车永远不触发。而且从经济意义看，开支进入负池就是举债：那个负值是它的负债，居民手里的钱是真的，守恒也成立。欠债不还债，只是不再假装没有。 |
| 2 | 行政成本与利息从池子扣掉 | 行政成本流向企业池，利息流向银行池 | 只扣不付，钱凭空蒸发，货币守恒审计会红（测试当场抓到 4.02 元的缺口）。 |
| 3 | 所有政策一律打折 | 法令立即生效，纲领慢慢落地 | 一道明确的法令是给处室的命令，照办；政府的纲领是一套要落地的方案。两者混成一条会让「法令即刻见效」这个面板功能失效。 |
| 4 | 执行曲线的起点取自运行的基础经济配置 | 缺项回落到经济系统自己的默认值 | 运行的 base 配置常常是残缺的（没有 `tax` 段），直接取会得到 0，把起征点从 5000 抹成 0。 |
| 5 | 紧缩系数按 `max(0.5, min(1.0, need))` 夹取 | 欠得太深时砍到上限（0.5），而不是不动 | 原公式在窟窿远大于可调支出时会算出 `need > 1`，夹取后变成 1.0 —— 意思变成「一点都不砍」，与刹车的前提相反。 |
| 6 | 年化收入按窗口天数缩放 | 10 天各 100 元 → 36500（不是 3650） | 原设计里的示例数字漏了一个 10 倍；实现是对的，是示例错了。 |

另外两处不是语义而是实现细节，但同样值得记：

* **转移支付的登记率**（§4.3）在设计里只有语义没有实现，第 1 期补上：每届政府重新登记
  花名册，抽签一次定终身，`capacity=0` 就一个人都领不到。
* **承诺的兜底要分两种**：规则类杠杆（税率、最低时薪）兜的是**全局下限**；转移支付兜的是
  **按人的下限** —— 承诺说的是「这些人」，别人不归它管。

### 落地后的行为速查

```
居民承受的值（effective）  =  纲领：按 execution_rate × 处室能力逐日爬升
                            法令：立即
转移支付                    =  数额按全额发放，但只有「在花名册上」的人拿得到
财政                        =  税收与社保进池，转移支付与医保报销出池
                              行政成本 2% 流向企业池，欠款利息流向银行池
                              池子为负 = 欠款，赤字率 = 欠款 / 年化收入
                              超警戒线 → austerity 削减可调支出 / freeze 拒绝新政策
面板                        = 公告值 与 实际生效值 并排，差距标「尚未落地」
```

---

## 15. 实施中的修正（第 2 期，民意模块落地时改定的语义）

民意模块是**读**公共部门的记录的，不是自己另算一套 —— 于是它一落地就撞上了公共部门
的两个既有约定。记在这里。

| # | 原设计 | 改成 | 为什么 |
| --- | --- | --- | --- |
| 1 | 居民每天第一次感知时刷新态度 | 不变，但简报读支付记录，不再 `pop` 掉它 | 简报在 `perception.compose` 的优先级 5，民意更新在 3 —— 简报先跑。简报把「上次领到」消费掉之后，民意永远读到空，于是每个人都成了「没领到」。单元测试没抓到，因为夹具把 `announce` 设成了关；真实默认值是开的。 |
| 2 | 「没领到补贴」是一个事实 | 拆成两个：在册却没拿到（政府失信）与没被登记进花名册（政府没算上他） | 后者更尖锐，而且它来自第 1 期的登记率机制。混成一条就看不出福利覆盖面的问题。 |
| 3 | 政策变更算一个事实 | 改成待遇被砍（`benefit_cut`）：新政府给这项待遇的钱比上一任少 | 「政策变更」太笼统，居民感受到的是「我的养老金没了」。要算清这个差额，公共部门必须在换届时记住上一任发了多少（`previous_transfers`）。 |
| 4 | 第一天就有态度 | 第一天没有事实，态度停在 0.5 | 第一笔结算之前谁都不在花名册上，所以谁都没有被政府对不起过。硬说他们「没领到」是冤枉。 |

于是「支持度」与「信任」的分工也定下来了：

```
支持度   对**现任政府**的评价。换届就重置 —— 没人对没一起生活过的政府有意见。
信任     对**制度**的评价。换届不清零 —— 不信任的习惯活得比政府长。
```

第一版的单元测试全绿却全错：夹具 `announce: False`，简报根本没跑，于是那条
「简报把记录吃掉」的路径从未被走过。**端到端跑一次才发现** —— 这也是为什么每个阶段
都要真跑一遍，而不是只看测试。

---

## 16. 实施中的修正（第 3 期，选举模块落地时改定的语义）

| # | 原设计 | 改成 | 为什么 |
| --- | --- | --- | --- |
| 1 | 选票解析下沉到 `gaworld/core/ballot.py`，公投改用它 | 共享模块只管**机械部分**（JSON 提取、强度夹取、计数），**词汇归领域**：领域可以传自己的映射函数 | 公投的「不支持」包含「支持」—— 朴素的子串匹配会把一张反对票读成支持票。否定与同义词是领域的知识，不是通用的知识。 |
| 2 | 投票权重 = 参政倾向 × 支持度 | 权重只是**参政倾向** | 乘上支持度会让「不喜欢执政者的人」投得轻 —— 反而帮执政者赢。方向由态度决定，权重只决定这一票有多重。 |
| 3 | 没有模型时的回退随便挑一个挑战者 | 挑**给这位居民钱最多的**那个 | 否则回退是任意的，居民的处境不参与决定。 |
| 4 | 给模型候选人的键名 | 模型的答案**名字或键名都算**（「小政府」与「minimal」是同一张票） | 模型照着人话回答，不照着键名回答。 |
| 5 | 当选就换人 | 平票**没有当选者**，执政者留任；连任的执政者**也要兑现承诺** | 平票不该由代码替居民决定；连任者重复许诺，承诺还是承诺。 |

还有两件小事，写下来免得以后有人重新踩：

* 选票的字段名，公投叫 `stance`、选举叫 `choice` —— 共享解析器两个都认。
* 兜底桶的名字也不一样：公投的「其他」是中文，共享模块的 `other` 是英文，
  所以公投在计数后做一次翻译。

### 选举里的三种「权重」

```
方向    居民对现任政府的支持度 → 高于一半投执政者，低于一半投挑战者
强度    模型说「把握 80 分」→ 80；没有模型时由支持度推
轻重    参政倾向（年龄、收入）→ 这一票在计票里占多少
```

三者分开之后，「支持度低」不会让居民投得轻 —— 那会让执政者靠不popularity赢。
