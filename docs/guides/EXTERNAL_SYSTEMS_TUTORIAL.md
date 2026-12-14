# 外部系统教程（External Systems）
> **类型**：教程 ｜ **状态**：✅ 可用 ｜ **更新**：2026-12-13 ｜ [文档索引](../README.md)
> 中文 | [English](EXTERNAL_SYSTEMS_TUTORIAL.en.md)

> 查看模拟城市的资金流动、环境事件和对外服务，安排换届并核对政府政策的执行情况。
>
> 面板：控制台「外部系统」页签｜后端：`gaworld/apps/external_systems_api.py`
> 相关：[经济系统改进讨论纪要](../proposals/2026-07-04-currency-system-panel.md)

---

## 目录

- [0. 这是什么，什么时候该用](#0-这是什么什么时候该用)
- [1. 五分钟跑通](#1-五分钟跑通)
- [2. 货币系统面板](#2-货币系统面板)
- [3. 外部环境面板](#3-外部环境面板)
- [4. 对外服务面板](#4-对外服务面板)
- [5. 两种"改"：配置 vs 运行时干预](#5-两种改配置-vs-运行时干预)
- [6. 一个完整实验：财政刺激](#6-一个完整实验财政刺激)
- [7. API 速查](#7-api-速查)
- [8. 参数速查](#8-参数速查)
- [9. 常见问题](#9-常见问题)
- [10. 政府与政策（原公共部门）](#10-公共部门面板)

---

## 0. 这是什么，什么时候该用

GAWorld 的大部分界面都对着 **agent**：这个居民是谁、他记得什么、他和谁是朋友。
但一次社会实验里真正被你操纵的，往往不是某个居民，而是他们所处的世界：
通胀到了几个点、政府池有没有钱、今天下不下雨、外部信息从哪来。

这些东西一直存在于 GAWorld 里，只是以前只能读 CSV、只能手改 JSON：

| 你想做的事 | 以前 | 现在 |
|---|---|---|
| 看这轮跑完钱去哪了 | `less output/economy/conservation_audit.csv` | 面板上一张守恒曲线 |
| 把个税起征点从 5000 改成 6000 | 手编 `dashboard_config.json` | 表单里改一个数字 |
| 让第 20 天开始进入经济衰退 | 改不了 | 排一条干预，到点自动生效 |
| 确认外部环境服务通不通 | `curl .../health` | 点一下「探测一次」 |

### 四个子系统

| 面板 | 管的是 | 底层 |
|---|---|---|
| **货币系统** | 宏观周期、通胀、失业、企业/政府/银行三个部门池、货币守恒、财富分布 | `gaworld/economy/finance.py`、`CONFIG["economy"]` |
| **外部环境** | 每天生成的自然 / 经济 / 政策 / 科技事件，天气池，政策冲击排期 | `gaworld/env/system.py`、`CONFIG["external_environment"]` |
| **对外服务** | 外部环境服务、分布式中继、外部信息注入、新闻源、LLM 路由 | `CONFIG` 里对应的连接配置 |
| **政府与政策** | 选择开局政府、安排换届、调整税费与补贴，查看财政、民意和选举记录 | `gaworld/public_sector/`、`CONFIG["public_sector"]`（见 [§10](#10-公共部门面板)） |

### 什么时候用它

| 场景 | 用外部系统面板？ |
|---|---|
| 想知道这轮仿真的钱守不守恒、财富分布长什么样 | ✅ 观察区就是为此 |
| 做税制 / 社保 / 消费结构的对照实验 | ✅ 改配置，下次运行生效 |
| 想在仿真跑到一半时制造一次衰退或财政刺激 | ✅ 用干预队列 |
| 想改某个居民的存款或压力 | ❌ 用 Agent Studio，或 `Controller.intervene` |
| 想做严格可复现的对照实验 | ⚠️ 用**配置**做两组，不要用干预队列（见 [§5](#5-两种改配置-vs-运行时干预)） |

---

## 1. 五分钟跑通

```bash
python generative_city_sim.py dashboard --port 8766
# 浏览器打开 http://127.0.0.1:8766/console，切到「外部系统」页签
```

页面有四个页签，分别是「货币系统」「外部环境」「对外服务」和「政府与政策」。
要安排下一轮换届，可以在控制台快捷搜索中输入「政府」，按[第 10 节](#10-公共部门面板)操作。

可用 `/console#external?tab=services` 或 `/site/dashboard/external.html?tab=services` 直接打开对外服务。
四个页签对应的 `tab` 值依次为 `currency`、`environment`、`services` 和 `public`。

启用多用户账号后，普通成员只读。管理员保存配置、新建或删除政府时，操作范围是当前世界。
请先核对控制台里选中的世界。下文的命令行示例使用默认世界。

第一次打开如果观察区大面积显示「跑一次仿真后再看」，那是正常的：观察区读的是
`output/` 下上一次运行的产物，还没跑过就没有东西可读。先跑一次：

```bash
python generative_city_sim.py run --sim-days 5
```

跑完后点页面顶部「刷新观测」。切换页签和刷新观测都会保留各面板的草稿。
**保存配置只提交当前面板的改动。** 关闭或重新加载整个页面会丢失未保存的草稿。

### 不用记这些名词

面板上几乎每个指标、每个旋钮旁边都有一个灰色的 ?，鼠标移上去就会显示一句白话说明：
说的是这个数字意味着什么、改了会发生什么，不是复述标题。例如：

| 你看到的 | 移上去会说 |
|---|---|
| 守恒漂移 | 系统货币总量与调整后基准相差多少。最近最多 120 条审计记录的差额绝对值都小于 0.01 才通过。 |
| 失业率 | 「一个宏观景气指标。它并不会真的让谁丢工作，真正决定裁员的是各阶段的『裁员概率』。想精确地让**某个人**失业，用人生事件里的「失业」模板。」 |
| 月起征点 | 「月收入低于这个数不交税。中国现行 5000 元。调高 = 给所有人减税。」 |
| 企业池 ± | 「填的是『加减多少钱』，不是『改成多少钱』。填 50000 就是往这个池子里打 5 万……」 |

事件的严重度条、类型徽章、服务状态那一列虽然没有 ?，但鼠标移上去（光标会变成问号）
同样有说明。键盘用户用 Tab 也能聚焦到这些提示。

所以下面各节可以当参考手册用，日常使用不需要先读完它。

---

## 2. 货币系统面板

### 2.1 观察区怎么读

顶部八块指标：

| 指标 | 含义 | 怎么算不正常 |
|---|---|---|
| 周期阶段 | 扩张 / 顶峰 / 收缩 / 谷底，四阶段轮转 | — |
| 通胀率（年化） | `macro.inflation_rate`，被钳在 0.1%–15% | — |
| 失业率 | `macro.unemployment_rate`，被钳在 2%–20%。**注意它是一个被更新的数字，不会真的让谁失业**：随机裁员概率来自 `phase_effects.layoff_risk`；要指名道姓地让某人失业或换工作，走人生事件的「失业」/「换工作」模板（会改写 `agent["job"]` 本身，见 [FEATURES](../FEATURES.md)） | — |
| 累计物价指数 | 从 1.0 起按日通胀累乘。**默认只是显示用**：账本里没有任何东西读它（2026-10-03 之前的文档说它作用在支出侧，那不是代码的行为）。打开 `economy.macro.inflation` 后支出和房租才乘以它，通胀率也改由居民决定 | 开启后，工资跟涨比例 < 1 时它会持续侵蚀实际收入 |
| 系统总货币 | agent 全部账户 + 三个部门池 | — |
| 守恒漂移 | 最近最多 120 行 `system_total − initial_system_total` 的最大绝对值 | 达到 0.01 即需检查。无记录时不作判定 |
| 基尼系数 | 按流动资产（活期+储蓄+投资）算 | 少于 2 人或总额为 0 时显示 `—` |
| 负债 agent | 有未偿债务的人数 / 总人数 | — |

下面是部门池余额。三个池是所有资金流动的对手方：企业池发工资、收消费；
政府池收税、付医保报销；银行池结算投资盈亏、放贷。池子允许为负：
企业池为负就是家庭部门净储蓄的镜像，不是错误。

两张曲线分别显示系统总货币和全体日收支。向部门池注资或抽资会改变系统总货币。

在**干预队列**中，按 ID 找到待生效的干预即可逐条撤销。清空全部待生效项需要确认。
已执行的干预会列出生效日和实际变动，无法通过清空队列撤回。

### 2.2 编辑区：干预运行中的货币系统

在干预表单中只填写要修改的字段。

- **周期阶段**：直接把 `macro.phase` 设过去。
- **通胀率 / 失业率**：绝对值，不是增量。超出钳制区间会被截到边界。
- 企业池 / 政府池 / 银行池：填的是**增减量**（正数注入、负数抽离），不是目标余额。
- **生效日**留空时在下一个日边界执行。填正整数 N 时，在第 N 天及以后的第一个日边界执行。
- **备注**：只是给你自己看的，会记进 `interventions.json`。

注资会同步抬高守恒基准（`initial_system_total`），所以每日审计不会把你有意的注资
误报成漏钱；注入的累计额单独记在 `sectors.json` 的 `intervention_injected_total` 里。

### 2.3 编辑区：配置

下半部分是完整的 `CONFIG["economy"]` 树，约 120 个旋钮：个税表、社保费率、
恩格尔曲线、消费预算模板与收入弹性、投资组合与市场共同因子、信贷、宏观周期与各阶段效应、
冲击概率、支付路由、熟人借贷、部门池初始余额。

1. 按字段名或路径搜索，例如「月起征点」或 `economy.tax.monthly_exemption`。
2. 输入新值。税率表等列表用 JSON 编辑，格式错误时会阻止保存。
3. 选择「只看改动」核对当前面板，再保存。检查保存提示中是否有被丢弃的键。

> 税率表最后一档的上限显示为 `"Infinity"`（带引号的字符串）。这是刻意的：
> `float("inf")` 在 JSON 里是裸 `Infinity`，浏览器会拒绝整个响应。写回时会还原成
> 数值无穷，直接编辑这个字符串是安全的。

**仿真配置在下一次运行生效。** 默认世界写入 `dashboard_config.json`，
独立世界写入 `output/worlds/<id>/config.json`。独立世界的改动只影响该世界。

---

## 3. 外部环境面板

### 3.1 观察区

环境生成器每天抛出四类事件（自然 / 经济 / 政策 / 科技），进入每个 agent 的当日情境。
面板读 `output/environment/timeline.jsonl`：

- 顶部：最新一天、已生成天数、日内 tick 记录数、平均严重度、各类事件计数；
- 下面按天倒序列出最近 8 天，每天一句摘要 + 若干事件，每个事件带类型徽章、
  **严重度条**（≥0.6 转红）和**影响标签**（`mobility` / `stress` / `employment` …）。

可按类型筛选最近 8 天的事件，也可以只显示严重度不低于 0.6 的事件。两项筛选可以叠加，顶部统计仍覆盖全部记录。

严重度不是装饰：它进入 `routine_change` 的日程改变判定（按
`max(0, severity − severity_pivot)` 加权），高严重度事件会显著提高 agent 当天改计划的概率。

### 3.2 编辑区

此处有四组配置。

- **`external_environment`**：生成器主体。`generator.mode` 选 `llm` 还是规则；
  `generator.description` 是喂给 LLM 的城市背景；各类事件的日概率
  （`natural.daily_weather_chance`、`economic.macro_event_chance`、
  `political.daily_policy_chance`、`technology.daily_tech_chance`）；
  天气状态与权重；日内突发概率。
- **`environment`**：旧版环境事件，保留兼容。
- **`policy_events`**：排定的政策冲击，一个 JSON 数组，每项形如
  `{"day": 2, "time": "10:00", "name": "...", "description": "..."}`。
  这是把一次政策事件精确投放到某天某时的方式，效果由 LLM 从描述里推断。
- **`work_technology`** 控制工作场所新技术的投放日、适用行业和采用概率。

改完下次运行生效。要在当前这轮里加事件，用人生事件（`life_events`）或
`Controller.intervene("inject_life_event", ...)`。

---

## 4. 对外服务面板

### 4.1 连通性探测

点「探测一次」后，服务器向已启用且地址有效的服务发送 `GET /health`。
探测使用当前世界**已保存的地址**。改了地址请先保存，再手动探测。刷新观测不会发起探测。

| 状态 | 含义 |
|---|---|
| 通（`ok`） | 收到 HTTP 2xx 响应 |
| 异常（`error`） | 收到非 2xx 响应，请检查状态码 |
| 不通（`down`） | 连接失败或超时 |
| 地址无效（`invalid`） | 请检查配置的服务地址，未发请求 |
| 未启用（`disabled`） | 配置里 `enabled: false`，未发请求 |

两个目标：
- **外部环境服务**（`external_environment_service.base_url`），把环境生成挪到独立进程；
  用 `python -m gaworld.apps.external_environment_server` 起。
- **分布式中继**（`distributed.relay.base_url`），多机通信，见
  [完整教程第 11 节](TUTORIAL.md#11-分布式-relay多机通信)。

### 4.2 LLM 路由与外部信息源

模型清单只读，provider 配置里带密钥，面板不展示也不允许编辑。可编辑的是
**路由**：`llm.routing.default`（默认模型）和 `llm.routing.tasks`（按任务覆盖，
例如把 `schedule` 单独指到一个便宜的本地模型）。

新闻缓存显示条目数与文件是否存在。可编辑的服务配置还包括
`external_rag`（外部信息注入的召回条数、冷启动、运行中持续吸收）、
`news`（源清单、缓存策略、主动检索 `info_seek`）、`environment_server`、`distributed`。

> 改了服务端配置（`environment_server`、`distributed.server`）之后，服务进程要自己重启——
> 它们不是仿真的一部分，不会因为你保存了配置就重新加载。

---

## 5. 两种"改"：配置 vs 运行时干预

下表以货币系统为例。政府换届、政令和公告使用单独的内核干预队列，生效时间见[第 10 节](#10-公共部门面板)。

|  | 配置 | 干预队列 |
|---|---|---|
| 写到哪 | 当前世界的配置文件（见 §2.3） | 当前世界经济输出目录的 `interventions.json` |
| 什么时候生效 | **下一次**运行 | 指定日或其后的第一个日边界，留空则在下一个日边界 |
| 影响范围 | 整轮仿真的初始条件与规则 | 一次性地把宏观状态设过去 / 把钱打进池子 |
| 可复现 | ✅ 同 seed 同配置 = 同结果 | ⚠️ 取决于你什么时候点的按钮 |
| 适合 | 对照实验 | 探索、演示、临时制造冲击 |

### 5.1 为什么不是直接改 `macro_state.json`

因为那个文件是 run 的产物，不是输入。仿真在 `on_simulation_start` 里用
`_init_macro_state(cfg)` 从配置重建宏观状态，全程不回读这个文件：
改它会看起来生效、实际什么都没发生。

而且 Dashboard 是把仿真当子进程启动的，经济运行时状态活在那个进程的
`context["extension_state"]` 里，网页碰不到。所以真正能用的通道只有一个：
一个文件队列，由跑着的仿真在日边界主动来取。这与已有的人生事件队列是同一个套路。

### 5.2 生效顺序

在 `on_day_start` 里，干预排在**周期推进之后**：

```
_advance_macro_cycle(...)      # 先按周期规则漂移
_consume_interventions(...)    # 再把你设的值盖上去
```

这样你设的值不会刚写进去就被周期漂移乘掉，面板上显示的就是它。但要知道两点：当天的物价累积已经在
周期推进里做完了，所以你设的通胀率从次日起才参与累积；而且只有打开 `economy.macro.inflation`
时物价才进账本：默认它只是一个数字。内生驱动（demand / phillips）下，次日的通胀率由居民重新算出，
会覆盖你设的值；要直接改物价，改 `cumulative_inflation`。

### 5.3 守恒怎么保持诚实

给部门池注资或抽资时，系统总货币和审计基准 `initial_system_total` 同额变动，
因此操作本身不会增加守恒漂移。可在 `sectors.json` 的 `intervention_injected_total` 查看累计净注资。

### 5.4 三个坑

- **仿真没在跑时排的干预不会丢**。下次运行时，经济模块会按生效日处理待办项。
- `reset` 不清 `output/economy/`（它清的是 memory / logs / environment / visualization
  等目录），所以队列会跨 reset 存活。
- 干预不进对照实验。要做 A/B，请用配置：跑两轮，第二轮改
  `economy.macro.initial_inflation_rate` 之类的初始条件，或者用
  `compare-event` 做事件对照。

---

## 6. 一个完整实验：财政刺激

问题：在收缩期给政府池注入 5 万元，会不会通过消费回流改变财富分布？

```bash
# 1) 基线：跑 20 天，记下结果
python generative_city_sim.py run --sim-days 20
cp -r output/economy /tmp/econ_baseline
```

打开「货币系统」，记下基尼系数、部门池余额和守恒审计结果。

```bash
# 2) 重跑，跑起来之后在面板上排两条干预
python generative_city_sim.py run --sim-days 20
```

在干预表单中填写第一条干预。

| 字段 | 值 | 意思 |
|---|---|---|
| 周期阶段 | 收缩 contraction | 第 5 天起进入衰退 |
| 生效日 | 5 | |
| 备注 | 衰退开始 | |

点「加入干预队列」。再排第二条：

| 字段 | 值 |
|---|---|
| 政府池 ± | `50000` |
| 生效日 | `8` |
| 备注 | 财政刺激 |

跑完之后：

```bash
# 3) 对比
python - <<'PY'
import csv
for tag, path in (("baseline", "/tmp/econ_baseline"), ("stimulus", "output/economy")):
    rows = list(csv.DictReader(open(f"{path}/wealth_snapshot.csv")))
    bal = sorted(float(r["balance"]) for r in rows)
    print(tag, "n=", len(bal), "total=", round(sum(bal), 2), "median=", bal[len(bal)//2])
PY
```

面板上要看的三件事：

1. 检查守恒审计是否通过，即最近最多 120 行的最大绝对漂移小于 0.01。
2. `intervention_injected_total` = 50000，部门池表格下方多一行「其中：人为注入累计」；
3. **干预队列的"已执行"** 显示两条，各自落在第 5 天和第 8 天。

> 提醒：这不是一个严格的对照实验，两轮的干预是你手点的，时点无法复现。要发表级的
> 对照，把刺激写成配置（例如提高 `economy.sectors.initial_government_balance`）
> 或走 `compare-event`。

---

## 7. API 速查

面板做的每件事都有对应的 HTTP 接口，可以直接调（`dashboard_server.py` 转发到
`gaworld/apps/external_systems_api.py`）。

```bash
BASE=http://127.0.0.1:8766

# 全量观测（四个子系统的 config + runtime）
curl -s $BASE/api/external-systems/overview | python -m json.tool | head -40

# 连通性探测
curl -s $BASE/api/external-systems/health

# 看干预队列
curl -s $BASE/api/external-systems/interventions

# 改配置（只接受白名单子树，其余键会被丢弃并在 dropped 里回报）
curl -s -X POST $BASE/api/external-systems/config \
  -H 'Content-Type: application/json' \
  -d '{"config": {"economy": {"tax": {"monthly_exemption": 6000}}}}'

# 排一条干预
curl -s -X POST $BASE/api/external-systems/interventions \
  -H 'Content-Type: application/json' \
  -d '{"macro": {"phase": "contraction", "inflation_rate": 0.09},
       "sector_delta": {"government": 50000},
       "day": 8, "note": "财政刺激"}'

# 撤销单条待生效干预，替换为队列中的实际 id
curl -s -X POST $BASE/api/external-systems/interventions/cancel \
  -H 'Content-Type: application/json' -d '{"id": "iv-12345678"}'

# 清空全部待生效干预，直接调用 API 会立即执行
curl -s -X POST $BASE/api/external-systems/interventions/cancel \
  -H 'Content-Type: application/json' -d '{"all": true}'
```

**可编辑的配置子树**（其它一律拒绝）：

| 面板 | 子树 |
|---|---|
| 货币系统 | `economy` |
| 外部环境 | `external_environment`、`environment`、`policy_events`、`work_technology` |
| 对外服务 | `external_environment_service`、`environment_server`、`external_rag`、`news`、`distributed`、`llm.routing` |
| 政府与政策 | `public_sector` |

补丁会**按现有配置的类型强制成形**：`"0.09"` → `0.09`，`"false"` → `False`，
不认识的键直接丢弃并在响应的 `dropped` 里列出。所以打错一个键名不会静默地在配置里
种下一个仿真永远不会读的字段。

---

## 8. 参数速查

### 干预可设的字段

```json
{
  "day": 8,                    // 留空 = 下一个日边界
  "note": "财政刺激",
  "macro": {
    "phase": "contraction",           // expansion | peak | contraction | trough
    "phase_day_counter": 0,
    "phase_duration": 90,
    "inflation_rate": 0.09,           // 钳制 0.001–0.15
    "unemployment_rate": 0.12,        // 钳制 0.02–0.20
    "cumulative_inflation": 1.05,
    "industry_conditions": {"tech": 0.8}   // 每项钳制 0.5–1.5
  },
  "sector_delta": {"firms": 0, "government": 50000, "bank": 0}   // 增减量
}
```

### 常改的配置项

| 键 | 作用 |
|---|---|
| `economy.tax.monthly_exemption` / `.brackets` | 起征点 / 税率表 |
| `economy.social_insurance.*_rate` | 五险一金个人缴费率 |
| `economy.macro.initial_inflation_rate` / `.initial_unemployment_rate` | 宏观初值 |
| `economy.macro.phase_effects.<阶段>.layoff_risk` | 各阶段每人每月的裁员概率（真正让人失业的是这个） |
| `economy.sectors.initial_*_balance` | 三个部门池的初始余额 |
| `economy.credit.credit_limit_months` / `.annual_interest_rate` | 授信额度 / 年息 |
| `economy.routing.merchant_labor_share` | 消费经企业池转付给服务业 agent 的比例 |
| `external_environment.generator.mode` | `llm`（有文采、要花钱）或规则 |
| `external_environment.*.daily_*_chance` | 四类事件的日概率 |
| `policy_events` | 排定的政策冲击 |
| `llm.routing.default` / `.tasks` | 默认模型 / 按任务覆盖 |

### 相关文件

```
output/economy/
├── macro_state.json          最后一天的宏观状态（产物，仿真不回读）
├── sectors.json              部门池 + 守恒基准 + 人为注入累计
├── conservation_audit.csv    每日守恒审计（面板读取最近最多 120 行）
├── daily_ledger.csv          每人每天的收支与余额
├── wealth_snapshot.csv       结束时的财富快照（基尼从这里算）
└── interventions.json        ← 干预队列（pending / applied）

output/environment/timeline.jsonl   每天的环境事件
dashboard_config.json               默认世界的配置覆盖
output/worlds/<id>/config.json      独立世界的配置覆盖
```

---

## 9. 常见问题

**面板显示「无法加载」怎么办？**
先看浏览器控制台。历史上这里出过一次：`economy.tax.brackets` 最后一档是
`float("inf")`，`json.dumps` 输出裸 `Infinity`，浏览器 `JSON.parse` 会拒绝整个
响应：后端一切正常、页面全白。现在这类值以字符串 `"Infinity"` 传输。如果你在配置里
新加了非有限数值，注意同样的坑。

**观察区一直是空的。**
观察区读的是 `output/` 下上次运行的产物。没跑过就没有；跑完点「刷新观测」。
另外 `economy.enabled` 关掉的话不会产出任何经济文件。

**保存后提示「被丢弃的键」。**
说明那些键在当前生效配置里不存在。多半是拼错，或者你在用一个已经改名的旧字段。
面板只允许你改已经存在的键，这是有意的，避免种下永远不被读取的死配置。

**排的干预一直不执行。**
三种可能：仿真没在跑（会等到下次开跑）；生效日还没到；或者 `economy.enabled` 是
`false`，经济模块整个关掉时 `on_day_start` 会提前返回，不消费队列。

**守恒审计未通过。**
在 `conservation_audit.csv` 中查找 `drift` 绝对值达到 0.01 的记录。
核对当天的部门池变动和审计基准。若仍无法解释差额，报告问题时请附上该文件。

**怎样理解同名配置？**
查看字段路径和旁边的 ?。例如 `economy.social_insurance.unemployment_rate` 是个人失业保险缴费比例，
`economy.macro.initial_unemployment_rate` 是模拟开局时的宏观失业率。

**我想改某个居民的钱，不是整个系统。**
用 Agent Studio 的财务面板，或 `POST /api/agents/{id}/finance`，
或 `sim.controller.intervene("set_agent_state", ...)`。

**改了 `environment_server` 的端口，服务还在老端口上。**
配置保存不会重启服务进程。自己重启
`python -m gaworld.apps.external_environment_server`。

---

## 10. 公共部门面板

在控制台打开 **外部系统 → 政府与政策**（原「公共部门」），也可以在快捷搜索中输入「政府」或直接访问 `/console#external?tab=public`。

**试一次第 3 天换届。** 下面的操作适用于一轮至少 5 天、按天推进的仿真。

1. 在「下次运行」勾选「开启公共部门」，选择「现行体制」作为开局政府。
2. 点击「添加换届」，填第 `3` 天，选择「福利型政府」，可备注「提高退休保障」。天数必须为正整数，每天只能安排一次。预览会自动按日期排序，可删除不需要的安排。
3. 在「政府档案」查看或修改「福利型政府」的养老金日标准。想保留原方案时，先用「新建政府」复制档案，再把换届目标改成副本。
4. 核对计划预览，点击「保存下次运行」。如需核对实际付款，请开启经济结算，再启动仿真。
5. 回到本页刷新观测。先在换届记录中找到第 3 天，再对照政策目标、实际生效值和养老金支出。若该城没有符合条件且已登记的退休居民，养老金支出可能为零。

**国家最低标准。** 计划预览对失业救济、养老金和基本收入分别取当地标准与国家下限中的较高值。例如，国家规定养老金每天至少 100 元，当地填 80 元，预览按 100 元计算。国家标准在启动时确定，本轮换届和政令都要遵守。即使未勾选本地开关，有生效的国家标准也会自动启用公共部门。标准的发布与撤回见[国家归属与治理](CITY_TUTORIAL.md#国家归属与治理)。

### 10.1 政府档案中的政策

每个政府在 `CONFIG["public_sector"]["governments"]` 中有独立的名称、施政说明和政策。

| 政策 | 改的是 | 中性值 |
|---|---|---|
| `income_tax_exemption` | 个税起征点 → `economy.tax.monthly_exemption` | `null`（沿用经济设置） |
| `income_tax_rate_scale` | 所有税率档 × 倍数（速算扣除同步缩放，税额正好 × 倍数） | `1.0` |
| `social_insurance_rate_scale` | 养老 / 医疗 / 失业个人缴费率 × 倍数（公积金不动） | `1.0` |
| `medical_reimbursement` | 突发医疗的报销比例区间 `[下限, 上限]` | `null` |
| `min_hourly_wage` | 最低时薪 → `economy.min_hourly_income` | `null` |
| `unemployment_benefit_daily` | 每位失业居民每天从政府池领的钱 | `0` |
| `pension_daily` | 每位退休居民每天领的养老金 | `0` |
| `basic_income_daily` | 基本收入日标准，无就业或退休条件 | `0` |

六个内置档案分别为现行体制、福利型、小政府、发展型、紧缩型和基本收入试点。现行体制的默认值沿用经济设置，仍受国家下限约束。

在政府对比表中点击政府名称即可更换开局选择。编辑档案时，清空数值会恢复该项的中性值。医保报销上下限需要一起填写或一起清空。

管理员只能删除当前世界新建且未被选用或排入换届计划的政府。内置政府和从默认配置继承的政府都不能在独立世界里删除。

转移支付从政府池转入居民账户。实付金额还取决于领取资格、登记、承诺和财政状况。政府池余额为负表示政府负债，单期收支可查财政记录。开启 `announce` 后，居民每天第一次感知时会读到施政简报。关闭简报仍会执行政策。

### 10.2 何时换届

| 操作 | 生效时间 |
|---|---|
| 保存开局政府 | 下次运行开始时 |
| 在下次运行的计划中添加换届 | 指定模拟日开始时。快进跨过指定日时，在到期后的第一个周期开始时执行 |
| 运行中点击「立即换届」 | 仿真在下一个时间步处理队列中的 `public_sector.set_government` 请求 |

换届后，系统根据开局经济设置和新政府的政策重新计算经济规则。个税、社保、医保和最低时薪可能随执行进度逐步调整。每日补贴根据领取资格和登记结果结算。

### 10.3 如何核对模拟记录

「下次运行」用于编辑计划。运行记录展示当前世界最近一轮有政府记录的仿真。修改计划不会改写已发生的换届或付款。转移支付合计覆盖最近 120 条结算记录，长时间仿真请注意统计范围。

如果旧记录没有运行编号，页面会提示这些记录可能跨轮。缺少政策快照时，简报会参考现有政府档案和已记录的政令。结算表中缺失的目标显示为「—」。

| 想核对的事 | 查看内容 |
|---|---|
| 谁在执政，哪天换届 | 核对换届记录中的模拟日、政府和变更来源。指定日期换届与居民投票选举是两种独立机制 |
| 政策落实到什么程度 | 对照同一次结算的目标值和实际生效值。差距可能来自政策执行延迟或推进速度 |
| 政府花了多少钱 | 查看财政收入、支出、负债和政府池余额。每项补贴分别列出最近一次结算的领取人数、发放额和整个统计区间的累计金额 |
| 模拟居民如何评价政府 | 开启民意模块后，查看支持度、信任度及主要意见 |
| 选举结果和承诺 | 查看各候选政府票数和当选结果。系统按加权票数决定胜者。承诺事件显示何时作出承诺、继承承诺或违约 |
| 本轮有哪些干预 | 核对已执行的政令、变更前后的数值和公告送达人数 |

民意和选举是可选模块。要在任期届满时投票，需同时启用选举模块并将 `elections_mode` 设为 `scheduled`。没有相应记录时，不能把空白当作零票或零支持率。所有结果只描述本轮模拟居民。

### 10.4 运行中换届、颁布政策和发布公告

只有正在运行且已启用公共部门的仿真可以接收这些操作。请求进入队列后，仿真在下一个时间步处理。刷新记录即可核对执行结果。

- **立即换届** 会更换本轮的执政政府。要让下一轮也从这个政府开始，另行保存开局政府。
- **颁布政策** 会调整本轮在任政府的一项政策。例如，将最低时薪改为 18 元后，可在政令记录中查看 `min_hourly_income` 的变化。财政冻结期间，仿真可能拒绝新政令。
- **政府公告** 在居民下一次感知时送达，每人读取一次。也可以在颁布政策时一并广播。关闭每日简报不会关闭主动发送的公告。

颁布政策时，请填写该项允许范围内的有限数值。医保报销需同时填写下限和上限，例如 0.7 和 0.95，
且满足 `0 ≤ 下限 ≤ 上限 ≤ 1`。留空（医保两项都留空）会恢复该项的中性值，见 §10.1。

### 10.5 API

调用 `GET /api/external-systems/overview`，在 `public.config.public_sector` 中查看开局配置，在 `public.runtime` 中查看运行编号 `run` 和同一轮的记录。单独读取 `/api/external-systems/public/` 下的 `fiscal`、`metrics`、`opinion`、`elections` 或 `commitments` 时，返回的历史记录可能跨轮，合并前按 `run` 筛选。

```bash
BASE=http://127.0.0.1:8766

# 新建政府（从 welfare 复制政策）
curl -s -X POST $BASE/api/external-systems/public/governments \
  -H 'Content-Type: application/json' \
  -d '{"id": "green_city", "name": "绿色政府", "base": "welfare"}'

# 删除面板里新建的政府（内置的不能删）
curl -s -X POST $BASE/api/external-systems/public/governments/delete \
  -H 'Content-Type: application/json' -d '{"id": "green_city"}'

# 下次运行以现行体制开局，第 3 天换为福利型政府（替换整个换届计划）
curl -s -X POST $BASE/api/external-systems/config \
  -H 'Content-Type: application/json' \
  -d '{"config": {"public_sector": {"enabled": true, "government": "baseline",
        "schedule": [{"day": 3, "government": "welfare", "note": "提高退休保障"}]}}}'

# 给正在跑的仿真立即换届（202；没有运行或运行没开公共部门时 409）
curl -s -X POST $BASE/api/external-systems/public/switch \
  -H 'Content-Type: application/json' -d '{"government": "austerity", "note": "选举"}'

# 给正在跑的仿真颁布一条政策（202；值在入队前就校好，写错的项名返回 400）
curl -s -X POST $BASE/api/external-systems/public/decree \
  -H 'Content-Type: application/json' \
  -d '{"lever": "min_hourly_wage", "value": 18, "note": "上调最低工资", "broadcast": true}'

# 给全体居民发一条公告（202）
curl -s -X POST $BASE/api/external-systems/public/broadcast \
  -H 'Content-Type: application/json' -d '{"message": "明日起最低时薪上调到 18 元。"}'
```

---

## 从仿真结果看城市变化

打开「回放与分析 → 专题分析 → 城市指标」，选择运行和观测日。观察面板只读取结果。逐日仿真在日末结算，月、年快进按经济结算跨度记录；快进期间没有逐次出行样本。旧回放可以按居民当日最后一帧重算幸福感，交通分数需要全体已记录行程都有畅通耗时基准。

| 指标 | 计算口径 |
| --- | --- |
| 交通畅通指数 | 全部出行的畅通分钟合计 ÷ 模拟行程分钟合计 × 100，行程开始时计一次。在途多帧不会重复计数。 |
| 居民幸福指数 | 对每位居民以 50 ×（情绪 + 1 − 压力）计分，再取平均。低于 40 分的占比单列。 |
| 经济发展指数 | 劳动力就业率、人均每日实际可支配收入和实际消费等权。三项首次都有正值的观测日为 100。仅在物价指数进入账本时用它折算。 |
| 住房负担率 | 先按家庭累计实付租金和可支配收入，再取租金占比的中位数。仅覆盖有家庭标识及租约的家庭，收入非正的户数单列。 |
| 社区互助率 | 一次结算中向熟人借款并收到钱的人数 ÷ 发起借款的人数，部分到账也算获助。没有求助时显示记录状态。 |
| 收入差距 | 按有经济账本的居民的可支配收入排序，计算最低 40% 的收入份额。小城市按比例计入边界居民。 |
| 社会公平性（公共服务地区差距） | 对就医、上学、政务办事分别比较有需求的居住区，以同项服务最高与最低 30 分钟可达率之差计算，显示三项中最大的差距，单位为百分点。每人每天每类服务计一次，至少两个已知居住区有同类需求才计算。展开各区人数可以区分各区普遍可达与各区普遍难以到达。 |
| 社会公平性（收入群体） | 对当日有结算记录的居民按本期累计个人可支配收入排序，取第 ⌈人数 × 40%⌉ 位居民的收入为分界，等于或低于分界的居民均归入低收入组。按服务分别显示两组当天的可达人数、需求人数和 30 分钟可达率。差距取其他组可达率减去低收入组可达率，单位为百分点。收入未知者单列，任一组无该项需求时不计算差距。 |

经济、住房和收入份额从本次运行首个结算期起按最多 30 个连续模拟日累计。面板标明窗口起始日，每周趋势列出该周最后一次经济观测。原始城市汇总也写入当前世界记录目录的 `city.indicators.jsonl`，用 `run_id` 区分运行。

在「公共服务与灾后恢复」中可查看明确就医、上学或办证活动中，模拟路线在 30 分钟内可达对应设施的居民比例。选择情景中已知的灾害发生日，可分别查看通勤耗时、就业率和压力恢复所需的天数。以灾前连续七天为基线，通勤与压力回落到基线最高值以内、就业回升到基线最低值以上即算恢复。第 0 天表示发生日该项仍在阈值内。缺日、尚未恢复和没有需求分别显示。

## 相关文档

- [完整教程](TUTORIAL.md)（[§5.2 经济仿真](TUTORIAL.md#52-经济仿真) ·
  [§12.3 外部系统观测台](TUTORIAL.md#123-外部系统观测台)）
- [经济/货币系统改进讨论纪要](../proposals/2026-07-04-currency-system-panel.md)：
  部门池、守恒、信贷、共同市场因子这些设计的来龙去脉
- [群体模拟教程](./GROUP_SIMULATION_TUTORIAL.md) · [项目结构](../reference/PROJECT_STRUCTURE.md)
- [平行世界教程](./PARALLEL_WORLDS_TUTORIAL.md)（要做严格可复现的对照实验时用它，而不是干预队列）
- 测试：`tests/test_dashboard_external_systems.py`、`tests/test_public_sector.py`、`site/dashboard/external.test.js`
