# 未来预测（前瞻推演）


用户已于 2026-11-20 确认方案：新增「未来预测」模块——选一个城市、一个未来的时间、一个事件，**用智能体模拟**（不是智能体讨论）预测该事件在这座城市是否会发生、以及发生的具体情况。

## 0. 一句话

给「城市 + 目标时刻 + 事件」，回答两件事：**这件事在这座城市会不会自己发生**；**如果发生了，具体是什么样**。

## 1. 硬约束（本设计的前提）

- **不是讨论**。没有智能体互相说话、没有评审、没有投票结论。每个结论由代码从仿真产物里算出来；模型只提供两样东西：城市自己产生的环境事件、每个居民对自己处境的结构化反应。
- **诚实性高于好看**。结果页顶部必须写明：这是"在这 K 个种子、这套模型、这组设定下的经验频率"，**不是校准过的概率**。所有 (c) 级指标只读方向、不作数大小（沿用 `gaworld/research/measures.py` 的 `GRADES` / `DIRECTION_ONLY`）。
- **事件库是封闭的**。不在库里 = 城市机制里长不出来 → 只能做冲击推演，页面上必须明说。

## 2. 三条证据轨

| 轨 | 做法 | 产出 | 能答"会不会发生"吗 |
|---|---|---|---|
| **机制轨** | 把城市复制成独立世界，用 GAWorld 真实管线从今天跑到目标时刻，**不注入**目标事件 | 城市自己生成的事件流 | ✅ 主结论 |
| **冲击轨** | 同种子、同居民、同跨度，另开一个世界，在目标日**注入**事件，再往后跑一段 | 每居民状态 Δ、应对记录、经济账 | ❌ 只答"具体怎么发生" |
| **居民轨** | 抽 N 位居民，各自**独立**（互不可见对方答案）推演到目标时刻 | 发生率、形式分布、脆弱群体 | ⚠️ 佐证 |

- 机制轨与冲击轨**成对**跑（同 seed、同居民、同跨度）；两者之差就是事件本身的影响。复用 `gaworld/parallel/causal.py`（逐人 ATE、bootstrap 区间、符号翻转 p、DiD、安慰剂噪声底线）。
- 三条轨的读数**并排呈现，不混算**。

## 3. 已核实的关键机制

- **城市自己会长出事件**：`EnvironmentSystem.start_day`（`gaworld/env/system.py:602`）每天一次 LLM 生成当日环境事件（天气／极端天气／宏观／政策／科技），事件字典带 `id/type/topic/name/description/severity/scope/start_time/end_time/impact_tags/anomaly/anomaly_score`，写入 `output/environment/timeline.jsonl`（`scope: day|tick|life_event`）。→ 机制轨的"会不会"= 在这份事件流上做签名匹配。
- **注入通道必须是人生事件，不是 policy_events**：月／年粒度（`LONG_RUN_ENABLED`）下 tick 循环被 `continue` 跳过（`generative_city_sim.py:3178`），`policy_events` 通道**不生效**。但人生事件通道在粗粒度下是活的：`gaworld/events/plugin.py:257 _apply_step` 的注释原话是"月/年粒度下人生事件就是事件空间"；`life_events_for_agent`（`gaworld/events/life.py:1062`）中 `agent_ids` 为空 = 全体居民都收到。
- **每居民反应有结构化记录**：`gaworld/events/impact_plugin.py` 对每个居民 × 每个事件做一次 LLM 评估（感知严重度、主要关切、应对方式、韧性、持续天数），写 `output/event_responses/*.csv`（列见 `impact_plugin.py:59 _CSV_FIELDS`）。
- **可测量的后果**：九维状态（`emotion/stress/econ_security/city_identity/policy_sensitivity/platform_dependence/risk_preference/voice_propensity/mobility_intent`）+ 生理需求（`energy/hunger/fatigue_debt/self_control/social_need/time_pressure`）+ 干预 5 项；经济账 `output/economy/daily_ledger.csv`、`output/economy/wealth_snapshot.csv`（含 `employment_status`、`econ_security`、`engel_coefficient`）、`output/economy/macro_state.json`（含 `unemployment_rate`、`phase`、`industry_conditions`）。
- **仓库里没有的东西（不得虚构）**：没有 `health` 状态变量（健康 = `impact_tags:["health"]` + `fatigue_debt`/`self_control`/`stress` + `medical_emergency` 冲击）；没有公司/雇主实体（`gaworld/work/` 是自由职业市场，不是雇佣）。

## 4. 事件库

**内生**（城市自己能长出来 → 可答"会不会发生"）：寒潮、暴雨与内涝、高温热浪、空气质量恶化、消费走弱、制造业景气回落、就业促进政策出台、平台用工合规检查启动、居民通胀预期上升。

**外生**（长不出来 → 只能做冲击推演）：地震、疫情、战争、工厂事故、大规模裁员。

> 「大规模裁员」虽是外生触发，但 `gaworld/economy/finance.py:961 _active_event_layoff` 命中"裁员"关键词后会真的扣收入 → 有确定性后果，值得单列。
> 事件库到"行业景气回落"这一级为止，**不写**"某厂倒闭"（没有公司实体）。

每个事件带四样东西：

1. **可观测签名** `signature`：`{type, topic, keywords[], min_severity}`——用于在事件流上匹配。
2. **冲击描述** `shock_text`：注入人生事件时写进 `description` 的一段话。
3. **受控形式词表** `forms`：居民推演时可选的具体形式（如"本地行业停摆""物价上涨""学校停课""医院挤兑""工地停工"）。
4. **机制地位说明** `honest_note`：一句话讲清这个事件在 GAWorld 机制里能到什么程度（可自发产生／需注入／无确定性后果）。

**自定义事件**：用户写名称 + 描述 + 选内生/外生 + 可选签名关键词。默认按**外生**处理（保守）。内生自定义事件必须给出签名词，否则按外生降级并提示。

### 4.1 签名怎么匹配

在事件流的 `scope: day` 条目（`output/environment/timeline.jsonl`）上逐条判定：

- **命中**：事件 `severity >= signature.min_severity`，**且**（`type`/`topic` 等于签名指定的域/主题，**或** `name`/`description` 含有签名的任一关键词）。
- **疑似**：`severity >= min_severity` 但只满足模糊条件（描述与关键词语义相近但无字面命中）→ 由一次模型调用判断，判"是"记疑似，**不计入命中数**，但在报告里单列。
- **未命中**：其余。

`scope: tick` 的条目**不参与**判定（日内小波动不是一座城市级事件的发生）。命中时记录：事件名、类型、主题、严重度、发生的仿真天。

同一世界里命中多条 → 取最早的一条作为"发生时刻"，全部命中列表也留在报告里。

### 4.2 事件库每个条目的字段

```python
{
  "id": "cold_wave",
  "name": "寒潮",
  "origin": "endogenous",        # endogenous | exogenous
  "summary": "…",
  "signature": {"type": "natural", "topic": "extreme",
                "keywords": ["寒潮", "强降温", "气温骤降", "冷空气"],
                "min_severity": 0.6},
  "shock_text": "…",             # 注入人生事件时写进 description 的一段话
  "forms": ["气温骤降", "供暖压力", "路面结冰", "呼吸道不适"],
  "state_effects": {"stress": 0.05, "energy": -0.04},   # 可选；为空则交给影响级联判断
  "impacts": [],                 # 可选：事件自己的客观影响池
  "honest_note": "极端天气由环境生成器按城市气候带产出，GAWorld 里没有传播机制。",
}
```

## 5. 判定口径（代码说了算）

三个读数并排：

1. **机制频率** = 命中目标事件的种子数 / K → **主结论**
2. **居民预期** P̂_居民 = 居民自报"会发生"的比例（公式见下） → 佐证
3. **冲击后果** = 事件注入后各指标的 Δ 中位数与分组 → 具体情况

**判定带**（针对小样本调过文案，不写百分数以外的精度）：

| 机制频率 | 判定 |
|---|---|
| ≥ 0.8 | 几乎必然发生 |
| 0.5 – 0.8 | 更可能发生 |
| 0.2 – 0.5 | 存在风险 |
| < 0.2（且基线世界全部跑成功） | 在本次设定下不太可能 |
| 跑成功的基线世界 < K/2 | 证据不足 |

**P̂_居民 的确切算法**（置信度不参与加权，避免双重计入）：

```
P̂_居民 = (自报"会发生"的人数 + 0.5 × 自报"部分发生"的人数) / 有效回答人数
```

有效回答 = `occurs` 字段解析成功的人；解析失败的人不进分母，分母写明。平均置信度单独报告，不并入上式。

**机制频率只数基线世界**：冲击世界里目标事件是被人为注入的，命中是必然的，不参与频率计算。频率 = 在**基线世界**的前 `span_steps` 步里检测到目标事件的种子数 / K。

**一致性标记**：机制频率与 P̂_居民 同在 0.5 的**同侧** →「两轨一致」；分处两侧 →「两轨分歧」（机制说不会 / 居民说会）——显式标出，不藏。

**疑似命中**：判定规则见 §4.1。疑似不计入命中数，但在报告里单列，页面上显示"另有 N 条疑似"。

## 6. 仿真怎么跑

### 6.0 时间轴

设两个参数：

- `span_steps` = 从今天到**目标时刻**的步数（**检测窗口**）
- `after_steps` = 目标之后的观察步数（默认 2），用于看后果

**基线世界与冲击世界都跑 `span_steps + after_steps` 步**（同一步数才谈得上配对比较）。
机制轨的检测**只看基线世界的前 `span_steps` 步**；冲击轨的 Δ 在全部步上算，并单独给出目标之后的窗口。

### 6.1 目标时间预设与粒度

| 预设 | 跨度 | 粒度 | `span_steps` | `after_steps` |
|---|---|---|---|---|
| 1 周 | 7 天 | 日 | 7 | 2 |
| 1 个月 | 30 天 | 月 | 1 | 2 |
| 3 个月 | 90 天 | 月 | 3 | 2 |
| 6 个月 | 180 天 | 月 | 6 | 2 |
| 12 个月 | 365 天 | 月 | 12 | 2 |
| 自定义 | ≤ 365 天 | ≤ 14 天用日，否则用月 | 同跨度 | 2 |

**粒度规则：跨度 ≤ 14 天用日粒度，否则用月粒度。** 理由有二：粗粒度下人生事件通道是活的（`policy_events` 不是）；而且日粒度在长跨度上会炸调用量（30 天 × 12 人 × 2 世界 × 3 种子 ≈ 2160 次）。

### 6.2 世界与注入

- **世界隔离**：复用 `gaworld/parallel/spec.py::world_overrides`（`run_root_overrides` 把 memory/log/state/vector db/visualization/life_events 全部重定向到世界目录）。基线世界与冲击世界除注入事件外**逐项相同**（同 seed、同 agent_ids、同总步数、同 execution_mode）。
- **注入**：跑之前把冲击事件写进冲击世界自己的 `life_events/events.json`（`life_events.event_dir` 在 `RUN_PATHS` 内，由 `run_root_overrides` 重定向）。事件字段：`agent_ids: []`（全体）、`day: 目标日`、`time: "23:59"`、`schedule_mode: "scheduled"`、`severity`、`impact_tags`、`scope: "city"`、`title/description`。
  - `day` 用**世界内的仿真天**（世界从 Day 1 起算），目标日 = `span_steps` 对应的那一天。
  - `time: "23:59"` 让事件在目标日结束时空降，快进模式下 `_apply_step` 正是按 `drain_due_life_events(day, "23:59")` 取的。
- **启动**：用 `gaworld/parallel/runner.py` 的子进程路径（真实 LLM 仿真必须是独立进程：模块级 CONFIG 与向量库句柄会串）。失败的世界不影响兄弟世界。
- **每居民反应**：`gaworld/events/impact_plugin.py::_fastforward` 在粗粒度下对每人×每事件做一次 LLM 评估 → `output/event_responses/`。

### 6.3 需要的一处小改动（既有代码的小修）

`gaworld/events/life.py::normalize_life_event` 把 `"scope": "agent"` 硬编码。全城冲击需要 `scope: "city"`（`impact_plugin.py:441` 读 `event.get("scope")` 决定条件是共享还是个人）。改动：让 payload 可以带 `scope`，取值限 `{"agent","city"}`，默认仍为 `"agent"`。**不改变任何既有调用方的行为。**

### 6.4 对齐规则

- 粗粒度下 `state/agent_state_history.csv` 的 `step` 是**步序号**不是仿真天 → 全部分析按步序号对齐，报告中标注"月粒度，每步 = 1 个月"。
- 基线与冲击的配对单位是 **agent_id**（同一居民在两个世界里同一 seed）。
- 任何产物缺失（世界崩了、CSV 没写出来）→ 该项标"数据缺失"，不按 0 计入。

## 7. 居民轨（独立推演）

- 从同一城市抽 N 位居民（默认 12；按 `gaworld/research/policy_sim.py::sample_residents` 的做法：成人优先、种子固定、按 id 排序）。人口来源 `gaworld.interview.roster.load_population(city)`。
- **档案来源与完整度**（跨城市可用，报告里必须标）：
  - 基础层（任何城市都有）：`gaworld.apps.games_api.py::load_persona(city, id)` + `persona_block(card)`（身份、年龄、性别、户籍、职业、档案正文）。
  - 完整层（**仅当所选城市就是当前运行世界**）：额外并入 `gaworld/apps/resident_dossier.py::gather` + `format` 的大五、九维状态、财务、关系、目标、记忆、人生事件。
  - 报告写明本次是"完整档案"还是"基础档案"，不让读者以为每条回答背后都有同样的信息量。
- 每位居民另加：城市地域/文化资料（`gaworld/apps/disaster_context.py::load_context`）+ 事件描述 + 目标时刻 + 跨度（还剩多久）。
- **互不可见**：任何居民的提示词里不含其他居民的回答，也不含仿真轨的结果。
- 一次调用返回固定 JSON：

```json
{
  "occurs": "yes|no|partial",
  "confidence": 0,
  "onset": "already|within_month|within_half_year|never",
  "form": "<受控词表>",
  "severity": 0,
  "who_hit": ["self","family","colleague","neighbour","employer","none"],
  "duration": "days|weeks|months|long",
  "response": "prepare|hoard|seek_care|stay_home|relocate|job_hunt|seek_help|wait",
  "first_sign": "我最先注意到的征兆",
  "one_line": "一句话"
}
```

- **不写回记忆**（沿用 `gaworld/apps/life_prediction_api.py` 的原则：预测是假设，居民读成事实就会被演出来）。
- 解析失败不丢整轮：缺失字段保持缺失，不填中性值（沿用 `gaworld/apps/game_reactions.py` 的 `reply_object` / `scale_integer` / `boolean_answer`）。

## 8. 预算与限额

- 跑之前算：**预估调用量** = K × 2 世界 × (span_steps + after_steps) × 居民数 + K × 2 × (span_steps + after_steps) 次环境生成调用 + N（居民轨）+ 冲击世界每居民每事件一次评估（K × 居民数）。
- 页面先显示预估量与预估耗时；超上限就明说并让用户改参数（沿用 `site/dashboard/research-admission.js` 的 `estimated_calls` 做法）。
- **硬上限**（写进代码，超了直接 400）：

| 参数 | 取值 | 默认 |
|---|---|---|
| `seeds` K | 3 / 5 / 8 | **3** |
| `residents` N | 6 / 12 / 18 / 24 | 12 |
| 跨度 | ≤ 365 天 | 3 个月 |
| 单次运行世界进程数 | ≤ 16（K × 2） | 6 |

- **K 默认 3，页面可调**（用户已确认）。K=3 时频率只能取 0 / ⅓ / ⅔ / 1，判定带文案写成"3 个种子里有 2 个长出了这个事件"这种形式，不写"66%"。
- 目标时刻必须在**未来**（相对仿真起点），过去 → 400。

## 9. 落盘

`output/forecast/<run_id>/`：

- `run.json` — 规格、判定、三轨汇总、世界清单、产物路径、机制版本号
- `report.md` — 可下载的完整报告（口径、数据质量、边界声明、判定依据）
- `rehearsal.json` — 居民轨的逐人原始回答与解析状态
- `worlds/<seed>-baseline/`、`worlds/<seed>-shock/` — 各自完整仿真产物
- `estimate.json` — 平行世界因果估计（ATE、CI、p、q、DiD、安慰剂底线）

**不写回任何城市包**（与 `gaworld/research/policy_sim.py` 同规矩）。

## 10. 接口

挂在研究工作台下（域 `/api/research/forecast/`）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/research/forecast` | 运行列表 + 事件库 + 限额 + 默认值 |
| POST | `/api/research/forecast/run` | 起后台任务，返回 202 `{job_id}` |
| GET | `/api/research/forecast/jobs/{job_id}` | 轮询任务 |
| GET | `/api/research/forecast/{run_id}` | 一次运行的完整结果 |
| GET | `/api/research/forecast/{run_id}/export` | Markdown 报告 |
| POST | `/api/research/forecast/{run_id}/delete` | 删除一次运行 |

**接线**（照 `gaworld/apps/policy_sim_api.py`）：
- `gaworld/apps/research_api.py` 加 `_is_forecast_path()` + `handle_get`/`handle_post` 各四行分支（分支必须在通用 `try:` 之前）
- `gaworld/apps/openapi.py` 的 `_studies()` 加路径项 + `TAGS` 加 `"future-forecast"`
- `gaworld/accounts/policy.py` 加 `QUOTA_GATED_EXACT`（run 路由）、`MEMBER_WRITES_PREFIX`、删除路由的属主前缀
- `routes.py` **不用改**（`/api/research/` 已被 `research_api` 接管）

## 11. 前端

研究工作台新页签「未来预测」（`research.html?tab=forecast`）：

- 照 `site/dashboard/policy-sim.js` 的骨架写 `site/dashboard/forecast.js`：`t/tf/$/esc/api` 助手、`state`、`setUrl`（`?forecast=`）、`setProgress`（`#fcProgress`）、`start/pollJob/openRun/render/renderRuns`、`init` 守卫 `if (!$("rwPaneForecast")) return;`、`locale-changed` 监听、`DOMContentLoaded` 引导。
- `site/dashboard/serious-game.js`：把 `"forecast"` 加进 `?tab=` 白名单（约 931 行），并把 `?forecast=` 加进 `setUrl({...})` 映射（约 112 行）。
- `site/dashboard/research.html`：加 `<button class="rw-tab" id="rwTabForecast" data-tab="forecast" aria-controls="rwPaneForecast" data-i18n="research.tab_forecast">`、`<section class="studio-main rw-main" id="rwPaneForecast" …>`、`<script src="/site/dashboard/forecast.js">`。
  - 页签位置：放在「平行世界 · 反事实推断」之后、「论文与评审」之前。
  - **masthead 只留一份**：默认 headline"把研究想法变成可执行的仿真方案"对本页签不合适 → 加第三份 headline 副本（`research.fc-intro`），用与组织智能同一手法切换：`.studio-shell:has(#rwTabForecast[aria-selected="true"]) .rw-default-intro { display: none; }` + `.studio-shell:has(#rwTabForecast[aria-selected="true"]) .rw-forecast-intro { display: block; }`。**不新增第二个 `<header>`。**
- CSS：`fc-` 前缀新文件 `site/dashboard/forecast.css`，只用 `site/tokens.css` 的裸 token（不写死色值）。
- i18n：`site/dashboard/locales/zh-CN.json` 与 `en.json` **追加同样的键、同样顺序**（`tests/test_i18n.py` 会查）；键名 `research.fc_*` 与 `research.tab_forecast`。
- 结果页三块并排：① 判定（机制频率 + 判定带 + 两轨一致性）② 具体情况（Δ 分组 + 应对方式 + 经济账）③ 居民轨（形式直方图 + 脆弱群体 + 代表性原话）。顶部固定一条边界声明。

## 12. 代码位置

```
gaworld/forecast/
  __init__.py
  events.py      # 事件库 + 签名 + 形式词表
  signature.py   # 在事件流上匹配签名；命中/疑似/未命中
  scenario.py    # 规格化与校验（城市/目标时刻/事件/种子/样本/跨度）
  simulation.py  # 建世界树、注入人生事件、跑仿真、读产物
  residents.py   # 居民独立推演
  verdict.py     # 判定带、两轨一致性、汇总
  report.py      # Markdown 导出
gaworld/apps/forecast_api.py   # HTTP delegate
site/dashboard/forecast.js / forecast.css
tests/test_forecast.py
```

新代码只进 `gaworld/` 包；不改 `generative_city_sim.py` 的行数预算。

## 13. 错误处理

- 城市不存在 / 无居民 → 400，报人话
- 事件不在库且不是自定义 → 400
- 目标时刻在过去 → 400
- 某世界跑崩 → 该世界标"失败"，其配对项标"数据缺失"；不因为一个世界失败就整轮报废
- 跑成功的基线世界少于 K/2 → 判定"证据不足"，**不**当成"不会发生"
- 跑成功的基线世界全部成功但零命中 → 判定"在本次设定下不太可能"（不是"不会发生"）
- 模型调用失败 → 该居民该字段缺失，不计入分母；分母写明

## 14. 测试

- `tests/test_forecast.py`：签名匹配（命中/疑似/未命中）、规格校验（拒绝非法城市/过去时刻/非法种子数）、判定带边界、两轨一致性标记、居民回答解析容错、注入事件的字段正确性（`agent_ids: []` / `day` / `scope: "city"`）、产物缺失时的降级。全部 mock LLM，不打网络。
- `site/dashboard/forecast.test.js`：node 内置 runner，测渲染与 URL 状态。
- 回归：`pytest tests/test_openapi.py tests/test_i18n.py tests/test_i18n_js.py`、`node --test site/dashboard/research*.test.js`、`python scripts/lint_ratchet.py`。
- 核心套件 `pytest --suite core` 必须保持绿。

## 15. 明确不做（v1）

- 不做概率校准（没有真实数据可校准，不假装有）
- 不做事件库之外的"任意事件预测"（自定义事件默认走冲击推演）
- 不做多城市对比预测
- 不做预测结果写回记忆或城市包
- 不做 CLI 命令（v2 再议）
