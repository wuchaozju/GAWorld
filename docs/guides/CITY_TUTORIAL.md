# 城市教程（Cities）

> **类型**：教程 ｜ **状态**：✅ 可用 ｜ **更新**：2026-12-08 ｜ [文档索引](../README.md)
> 中文 | [English](CITY_TUTORIAL.en.md)

> 给一个地名，造一座能跑仿真的城。
>
> 面板：控制台「城市」页签｜引擎：`gaworld/city/`｜后端：`gaworld/apps/city_api.py`
> CLI：`python -m gaworld.city create "绍兴柯桥"`

---

## 目录

- [0. 这是什么，什么时候该用](#0-这是什么什么时候该用)
- [1. 五分钟跑通](#1-五分钟跑通)
- [2. 造城这条流水线](#2-造城这条流水线)
- [3. 往城里加智能体的三条路](#3-往城里加智能体的三条路)
- [3.5 城市知识库：让城市影响居民](#35-城市知识库让城市影响居民)
- [3.6 居民的地方特征：locale.json](#36-居民的地方特征localejson)
- [3.7 这个地方本身：region.json](#37-这个地方本身regionjson)
- [3.8 这里的文化：culture.json](#38-这里的文化culturejson)
- [4. 切换当前城市](#4-切换当前城市)
- [5. 城市包的目录结构](#5-城市包的目录结构)
- [6. 面板导览](#6-面板导览)
- [7. CLI 速查](#7-cli-速查)
- [8. API 速查](#8-api-速查)
- [9. 设计取舍](#9-设计取舍)
- [10. 常见问题](#10-常见问题)

---

## 0. 这是什么，什么时候该用

在这个功能之前，GAWorld 只有一座城：`data/citymap.md` 加 `data/hangzhou_*` 那套人口，
全局单值。想换个地方，得手改配置里的三条路径，且改完就回不去了。
`scripts/generate_citymap.py` 能生成地图，但它**忽略你给的地名**（从固定词池随机取名），
而且只会就地覆盖那一个文件。

这个功能把「一座城市」变成了**一等公民**：

| | 旧的 `generate_citymap.py` | `gaworld.city` |
|---|---|---|
| 用真实地名 | ❌ 只读描述里的规模词，名字随机 | ✅ 地名就是城市名 |
| 真实地理 | ❌ | ✅ Nominatim 地理编码 + Overpass 真实 OSM 路网/POI/地铁/河流 |
| 多城市共存 | ❌ 覆盖同一个文件 | ✅ `data/cities/<slug>/` 各自独立 |
| 带环境 | ❌ 只有地图 | ✅ 按纬度定气候、按规模定社会事件、自动写 background 提示词 |
| 带人口 | ❌ | ✅ 复用 `gaworld.population`，住所落在该城真实存在的行政区上 |
| 切换 | 手改 config | `use <city>` 一条命令 |

什么时候用哪个：只想随手换张地图、不在乎它对应哪里 → 旧脚本够用。
想让仿真发生在某个具体的地方、或者需要同时维护多座城市做对比 → 用这个。

---

## 1. 五分钟跑通

```bash
# 联网：地理编码 + 抓真实 OSM 路网，顺便生成 200 名居民
python -m gaworld.city create "绍兴柯桥" --size 200

# 让仿真用这座城
python -m gaworld.city use 绍兴柯桥

# 照常跑
python generative_city_sim.py run --sim-days 7
```

没有网络：

```bash
python -m gaworld.city create "柳溪村" --offline --scale tiny --size 100
```

`--offline` 跳过一切联网查询，完全按地名确定性地程序化生成：
同一个地名永远得到同一座城，适合写测试和复现实验。

想要一座本来就不存在的城，给它一段描述或一张草图：

```bash
python -m gaworld.city create "翡翠屿" \
    --description "热带火山岛上的小城，靠渔业和潜水旅游为生，北边是火山，港口在西南角"

python -m gaworld.city create "翡翠屿" --image ~/sketches/island.png
```

这和 `--offline` 是两回事：`--offline` 只是不联网，城的样子仍然由地名的哈希决定，
描述里的火山和渔港不会出现在图上。`--description` / `--image` 走的是另一条流水线（见 2.5）。

---

## 2. 造城这条流水线

每一层都能降级，因为「没有网络」和「这个村子 OSM 上没有」都必须仍然给你一座能跑的城：

```
地名
 ├─ 地理编码（Nominatim）───────失败──→ 合成地点记录（offline_place）
 ├─ 真实地图（Overpass / OSM）──失败──→ 只用程序化地图
 ├─ 程序化地图  ← 始终生成
 ├─ 地区档案（搜索 + LLM）──────失败──→ 空档案（退回纬度带 + 通用模板）
 ├─ 文化档案（按当地语言检索）─失败──→ 空档案（退回通用礼数与家庭结构）
 ├─ 环境配置
 └─ city.json 清单
```

虚构城市没有可查的地理，所以换一条：Nominatim 和 Overpass 为真实地方做的事，
这里由一次大模型调用来做。

```
描述 / 草图
 ├─ imagine（LLM 出 JSON 设计）──失败──→ 报错，不静默退回程序化
 ├─ 渲染成同一份 citymap.md
 ├─ 气候与产业来自同一次调用
 └─ city.json 清单（place.source = imagined）
```

### 2.1 地理编码决定了「这是多大的地方」

Nominatim 返回的 `addresstype`（`village` / `town` / `city` / `province`…）映射成五档规模，
查不到就退回按 `population` 标签猜，再查不到就是 `medium`。规模同时决定了：

- 程序化地图的枢纽数量、以及**有没有地铁**（`tiny`/`small` 没有）
- 环境里社会事件的措辞（村里是「集市开集」，大城市才有「地铁运营延误」）
- bbox 的上限（见下）

`--scale` 可以覆盖这个判断。

### 2.2 bbox 会按规模收敛

行政区的官方 bbox 常常比你想要的「一座城」大得多。柯桥区的原始 bbox 跨 66 km，
抓下来会把隔壁诸暨的枫桥镇、店口镇一并拉进来，居民通勤 70 km。
所以 bbox 按规模收敛到 `2 × SCALE_BBOX_HALF_DEG`，柯桥区收到 28.9 km，
抓到的全是兰亭街道、漓渚镇、福全街道这些真正属于柯桥的地方。

### 2.3 程序化地图始终会生成

即使真实地图抓成功了，`citymap.md` 也一定会写。两个原因：
它是**兜底**（`map.geojson` 被删掉后城市仍然能跑），
也是给 LLM 看的提示词上下文。

程序化地图的枢纽名保持英文结构名（`Central Block`、`Riverside Park`），
因为 `infer_category` 是按英文关键词给未声明分类的节点归类的，
已提交的 `data/citymap.md` 也是这个约定。只有城市本身和河流带真实地名。

### 2.4 环境按纬度和规模推导

气候取自 `|lat|`（热带 / 亚热带 / 温带 / 大陆性 / 极地），
决定自然事件池，同一套代码，三亚出「台风外围环流」，诺里尔斯克出「暴风雪预警」。

**这里有个容易忽略但很要紧的点**：`background` 提示词也会被改写。
默认的 background 写着「中国·杭州」，不换掉的话，
新城市里的智能体会一边住在柯桥、一边以为自己在杭州。

纬度是件粗仪器：它分不出沿海城市和三百公里外的山城，
两者都落在「亚热带」这一档。城市有**地区档案**（见 §3.7）时，
档案里的灾害与季节节律会整段替换这条纬度带的事件池：
山里的城市不该播报台风。

### 2.4.1 造城时的联网开销

建城会问网络九个问题（产业三条、地区六条），并行发出，
不是一趟一趟地等。九条全部失败（没网）时，两个探针先跑、确认搜不到就整体放弃，
不会让每条查询各自等满超时。

### 2.5 虚构城市：描述 / 草图 → 城

`--description` 或 `--image`（面板上是「新建城市」顶部的虚拟城市切换）
让大模型来做 Nominatim 和 Overpass 为真实地方做的那份工作。

模型输出的是 JSON，不是 `citymap.md`。直接让它写指令格式，
换来的失败模式是「解析出半座城，而且没人发现」；出 JSON 则每个字段都能校验、能兜底。
校验层刻意写得很宽容，模型编了个不存在的分类、把坐标写到 0–1 之外、
或者忘了连某个城区的路，代价应该是城市朴素一点，而不是创建失败：

| 模型的毛病 | 处理 |
|---|---|
| 分类不在词表里 | 落到 `mixed` |
| 坐标越界 | 夹到 0–1 |
| 城区重名 | 丢掉后一个（否则会在地图层合并成一个节点，把地点一起带走） |
| 某个城区没连路 | 挂一条 collector 上去，不可达的城区意味着在那上班的人回不了家 |
| 地铁只有两站 | 当作没有地铁 |
| 一个城区都没有 | 报错。这时候静默退回程序化，会给你一座忽略了描述、却看起来像照做了的城 |

坐标约定写死在提示词里：x=0 最西、x=1 最东；y=0 最南、y=1 最北。
地图层的 `+y` 也是北，所以两边不需要翻转，描述里「北边是火山」，火山就在图的上方。

中文地名要显式声明分类。 `infer_category` 认的是英文关键词，
所以「鱼市」「社区卫生站」全都会归到 `mixed`，连带拿错营业时间和人流密度。
因此每个小地点都额外写一行 `@node: 鱼市 | kind=place | category=commerce`：
只带分类、不带坐标，位置仍然交给地图层的街区排布算法。

气候和产业来自同一次调用：描述里的「热带火山岛」变成 `climate=tropical`，
再换算成一个代表纬度喂给环境层，于是这座城真的会下台风；
「靠渔业和潜水旅游为生」变成 `knowledge.json` 里的产业，
`source` 标成 `imagined` 而不是 `web`：下游任何一处都能分清哪些是查来的、哪些是编的。
虚构城市不会去联网搜产业：搜一个不存在的地方，最好的结果是什么都搜不到，
最坏的结果是搜到一个同名的真实地方。

> 两个前提。草图需要多模态模型；路由到的模型不支持图片输入时会直接报错，
> 不会假装看过图。在「配置」面板给 provider 加 `"vision": true`，或把 `city_design`
> 路由到多模态后端。另外城市设计的输出有几千 token，这一处调用会自己申请
> `max_tokens=8000`，provider 默认的 512 会把 JSON 从中间截断。

---

## 3. 往城里加智能体的三条路

三者都写成仿真器原生可读的 `agents.csv` + `profiles.md`，不需要任何转换层。

### 3.1 批量合成居民

```bash
python -m gaworld.city add-agents 绍兴柯桥 --size 200
```

复用 `gaworld.population` 的完整管线（IPF 采样、家庭、工作单位、社交图），
但把 `geography.district_weights` 换成这座城市真实存在的行政区，
所以居民的住所写出来是「兰亭街道·自住房」而不是「余杭·商品房」。

居民叫什么、住什么、算哪里人，跟着这座城的 `locale.json` 走（见 3.6），
所以美国的城市生成 `Jessica Smith，本市户籍，居住于 Oak Ridge·独栋住宅`，
东莞生成 `陈家俊，外省户籍，居住于 新安·工厂宿舍`。

`--preset` 现在可以**不给**：不给就用这座城调研出来的人口结构
（东莞的外来人口占比 0.62，美国郊区 0.14）。给了就以你给的为准：
显式选了 `aging_community` 就是要老龄社区，不该被调研结果覆盖。

默认追加；`--replace` 才是替换。注意追加的一批有自己的家庭和社交图，
不会和先前那批织在一起，要整座城互相连通，就一次生成完。

> `size` 会被 `normalize_spec` 收敛到 20–5000（IPF 需要足够样本才稳定）。
> 要了 5 个人会得到 20 个，CLI 和面板都会把这件事说出来，不会闷声改掉。

小传里的「社交网络情况」写的是这个人自己的位置，不是户的类型。
「与配偶及子女同住」只会出现在户里那位配偶身上；孩子写「与父母同住」，
单亲家庭的孩子写「与单亲家长同住」，老人写「与子女及孙辈同住」。
户的类型（核心家庭 / 三代同堂 / 合租）决定的是这一户长什么样，
不是户里每个人都住成什么样，早期版本把类型直接盖在每个成员头上，
于是一个十四岁的学生写着「与配偶及子女同住」。

体检现成的城市包：

```bash
python scripts/audit_profiles.py            # 全部城市；有矛盾时退出码为 1
```

### 3.2 追加单个 agent

```bash
python -m gaworld.city add-agent 绍兴柯桥 --name 林素 --age 34 --job "社区医生"
```

不给 `--residence` 就从该城行政区里随机挑一个。

### 3.3 把已有 agent 迁进来

```bash
python -m gaworld.city migrate 绍兴柯桥 --agent-id 31                # 从默认语料
python -m gaworld.city migrate 绍兴柯桥 --agent-id 5 --from-city 柳溪村  # 从另一座城
```

保留状态变量和人物小传，但重新分配住所，否则档案会继续自称住在原来的城市。
`--keep-residence` 可以关掉重新分配。

> 住所重写用的是 `parse_profile` 同款正则，不是字面替换：
> 手写语料写的是「居住西湖区。」，生成语料写的是「居住于余杭·商品房。」，
> 字面替换两种都匹配不上。

### 3.4 住所只是叙事，落点是运行时算的

agent 具体住哪个节点、在哪上班，是 `gaworld/world/location.py` 的
`assign_agent_locations` 在仿真启动时从地图节点里挑的。
CSV 里的 `residence` 列只进人物小传（「居住于X」），
所以迁城时真正要跟着变的只有「它提到的行政区名」。

---

## 3.5 城市知识库：让城市影响居民

地图决定居民在哪，知识库决定这里是个什么样的地方，什么产业、在发展什么、缺什么人。
没有它，柯桥和鹤岗的居民除了地名不同，活得一模一样。

### 3.5.1 产业名是自由文本，不绑定六分类

`JOB_INDUSTRY_MAP` 只有 tech/finance/medical/education/service/trade 六类，没有旅游业。
知识库里存的是**当地真实叫法**（「纺织业」「跨境电商」「全域旅游」），
只有在需要落到经济模块时才由 `industry_mix()` 映射到最近的一类。

这是刻意的：一座城的性格恰恰活在六分类抹掉的那些区别里：
把旅游业和物流、零售一起压成 `service`，就把我们特意去查来的东西丢掉了。
提示词通道和技能通道用的都是真名。

### 3.5.2 来源分三层，越往下越保守

```
联网搜索 + LLM 结构化 ──失败──▶ OSM 地图统计 ──太稀疏──▶ 空画像（什么都不声称）
```

**LLM 被明确禁止用常识补全**：提示词里写着「不要凭常识补充或推测；搜索结果没提到的就不要写」。
对真实城市，一句自信的「柯桥以旅游业为主」会被下游四个通道全部当成事实，
比空画像坏得多。

地图兜底也有门槛。 OSM 节点数量衡量的是标注密度，不是就业。
绍兴的地图包里只有 55 个住宅区 + 22 所学校，直接按比例算会得出「教育业 100%」：
这是把标注密度伪装成经济结论。所以要求至少 2 个不同产业类别、6 个节点，
不够就返回空画像，四个通道全部保持静默，仿真回到没有这个功能时的行为。

### 3.5.3 四条影响通道

| 通道 | 作用点 | 效果 |
|---|---|---|
| **提示词** | `background` → 认知/日程/目标 | 居民知道自己住在什么样的城市 |
| **技能成长** | `derive_growth_profile` + `evolve_growth_profile` | 旅游城市的居民更可能去学导游、酒店管理 |
| **就业收入** | `economy.macro.industry_conditions` | 本地主导且增长的行业收入系数更高 |
| **城市级 RAG** | 每位居民的 `external_info` | 城市事实可被检索，与个人外部信息一起参与排序 |

**技能通道有个必须记住的细节**：`profile_signature` 是成长画像的缓存键。
加入城市影响后城市签名必须并进这个键，否则同一个居民在纺织城和旅游城
会共用一份缓存，第二座城的影响永远不会出现。

就业通道没有改经济模块一行代码：`industry_conditions` 本来就从配置读，
城市包只是提供了一个配置覆盖。

职业动机和社交传染是分开的两条路径：因为政府推旅游而去学导游，
是一次职业决策（`kind=skill`、`category=职业`、`career_link=True`），
不是从朋友那里染上的爱好。默认采纳概率是社交传染的一半
（`adopt_chance × opportunity_factor`），城市经济是按月推着人走的，不会一夜换岗。

### 3.5.4 运行时新闻：两个时钟

仿真 365 天可能一下午就跑完。「每个仿真日拉一次今天的新闻」等于在新闻根本没变的
同一个真实下午里发 365 次搜索。所以：

- 抓取按真实时间门控（`city_news.ttl_hours`，默认 6 小时）：跑多快都只抓一次
- 投喂按仿真时间轮转，每个仿真日取缓存里不同的一小片，长跑不会天天同一条头条

实测：365 个仿真日在同一个 TTL 窗口内 = **2 次搜索**（两条查询各一次）。
网络断了也不会每个仿真日重试，时间戳照常更新，窗口照常推进。

```bash
python -m gaworld.city knowledge 绍兴柯桥               # 看
python -m gaworld.city knowledge 绍兴柯桥 --rebuild     # 联网重建
python -m gaworld.city knowledge 绍兴柯桥 --rebuild --offline  # 只用地图估算
python -m gaworld.city news 绍兴柯桥 --refresh          # 过期才抓
python -m gaworld.city news 绍兴柯桥 --force            # 强制抓
```

面板上在「城市地图」下方，三个按钮对应同样的三件事。

---

## 3.6 居民的地方特征：`locale.json`

知识库回答「这地方是干什么的」，locale 回答「住在这儿的人叫什么」。

在这之前，人口合成器把中国的一套写死了：全国通用的百家姓、户籍四档
本地/省内/外省/外国、商品房/老小区这套居住形态。于是拿 `us_suburb` 模板建的
美国城市，统计上像美国，人却是中国的，「王伟，28，本地户籍，住 西古山·商品房」。

建城时会额外发一次 LLM 调研，产出 `locale.json`：

| 字段 | 管什么 | 中国内地 | 美国郊区 |
|---|---|---|---|
| `surnames` / `given_*` | 姓名池 | 王李张刘陈…… | Smith / Johnson…… |
| `given_mode` | 名字怎么拼 | `compose`（姓 + 1~2 字） | `whole`（完整的名） |
| `residency` | 户籍四档 | 本地 / 省内 / 外省 / 外国 | 本市 / 本州 / 外州 / 外国 |
| `residence_suffixes` | 居住形态 | 商品房 / 老小区 / 合租 | 独栋住宅 / 联排住宅 / 出租公寓 |
| `suggested_overrides` | 人口结构建议 |，| 中位年龄 39、外来占比 0.14 |

姓氏是按城市查的，不是按国家。广东该以陈黄梁林罗为主，
而不是照搬全国百家姓；东莞这种制造业城市的外来人口占比要到 0.6 以上。

```bash
python -m gaworld.city locale 东莞长安              # 看这座城现在用的是什么
python -m gaworld.city locale 东莞长安 --rebuild    # 重新调研（建城前就有的城用这个补上）
```

### 3.6.1 只本地化名字，不本地化档案

人物小传、职衔仍然是中文，这是刻意的：

- `gaworld/sim/agents_loader.py` 的 `parse_profile` 用
  `**基础信息**：…NN岁，…户籍，居住…` 这个形状的正则读档案；
- `gaworld/economy/finance.py` 靠**中文关键词**（运营 / 销售 / 工程师）
  反推行业和收入区间。

把职衔换成英文，这两条契约当场就断，而且是静默地断：行业会全部落到兜底分类。
所以 `residency` 哪怕在美国城市也还是中文词（本市/本州/外州），只是语义对了。

### 3.6.2 调研失败就退回内地默认值，并且说出来

locale 调研和知识库一样是 best-effort，从不阻断建城。失败、离线建城、
虚构城市这三种情况都退回内地默认池，也就是这个功能存在之前的行为：
并在 `city.json` 的 history 里记一条 `locale.default`。
所以一座美国城市如果满屏 `王伟`，是查得到原因的，不是玄学。

## 3.7 这个地方本身：`region.json`

知识库回答「这地方是干什么的」，locale 回答「住这儿的人叫什么」，
地区档案回答「这个地方长什么样、当地人怎么过日子」。

没有它的时候，城市只剩「纬度带 + 规模」这一层：杭州和临安都是亚热带，
都被写成「梅雨持续，空气潮湿」；而临安真正的样子是山地丘陵、苕溪穿城、
三月到六月梅雨集中。这些差别只有在天气事件和居民的日常里才看得出来。

建城时额外做一次调研（六个搜索 + 一次模型调用），产出 `region.json`：

| 字段 | 管什么 | 落到哪儿 |
|---|---|---|
| `terrain` / `water` | 地形与水系 | 背景提示词、事件生成上下文 |
| `climate` / `hazards` / `seasons` | 气候、灾害、季节节律 | **替换**纬度带的事件池 |
| `culture` / `dialect` | 民风与方言 | 背景提示词、居民档案的价值观那一句 |
| `diet` / `commuting` | 饮食与出行 | 居民档案的日常生活那一句 |
| `livelihood` | 当地人靠什么谋生 | 背景提示词、居民 RAG |
| `festivals` / `landmarks` / `services` | 节庆、地标、公共服务 | 背景提示词、事件生成上下文 |
| `habits` | 居民日常小事（短句） | 逐个写进居民档案 |
| `suggested_overrides` | 人口结构建议 | 人口采样参数（仅当没指定 `--preset`） |

三处落地：

1. **环境**：档案里的灾害与节律整段替换纬度带事件池；
   事件生成的上下文里带上地形与水系：山洪和内涝不是一个东西。
2. **城市背景**：档案的段落接在 `background` 后面，
   而 `background` 是每一步认知都看得到的那句话。
3. **居民**：档案里的习惯、饮食、出行写进每个人档案里「日常生活与生活习惯」那一句，
   按 id 确定性地分配，同一个城，每次生成的是同一批居民。
   人口结构建议（年龄结构、外来占比、收入）也来自这里。

```bash
python -m gaworld.city region 杭州临安            # 看这座城现在用的是什么
python -m gaworld.city region 杭州临安 --rebuild  # 重新调研，并同步刷新事件池
```

### 3.7.1 没证据就不写

档案只写调研搜到的：搜索没提到的字段留空，模型不许凭常识补。
搜不到就整份留空，退回「纬度带 + 通用模板」的行为，
并在 history 里记一条 `region.empty`。

这不是保守，是因为下游全都把这些字段当事实用：
一条编出来的「本地酸雨率 100%」会变成每天播报的天气事件，
还会写进每位居民的检索记忆。

### 3.7.2 本地产业决定居民干什么活，但不把其它行业清零

城市画像里查到的产业会折算成经济模块的六个分类，混进人口采样的行业分布：
旅游城的居民更可能在服务业，本地 mix 拿走 65% 权重，另外 35% 留给通用分布：
不然一个只查到两个产业的镇子会没有学校、没有医生。
只有联网调研出来的画像算数：按地图估算的画像会把认不出的分类全折进
`servie`，那等于凭一个粗映射编出一整个产业的分布。

## 3.8 这里的文化：`culture.json`

知识库说「这地方干什么」，locale 说「住这儿的人叫什么」，地区档案说
「这个地方长什么样」，文化档案说剩下那一件：这里的人怎么相处。

它是结构化的，因为这些不是背景知识而是约束：

| 字段 | 管什么 | 落到哪儿 |
|---|---|---|
| `family_structure` | 同住结构与代际关系 | **户结构采样**（三代同堂 vs 核心家庭）、背景提示词 |
| `religion` | 信仰与宗教生活 | 背景提示词 |
| `etiquette` | 见面礼、称呼、拜访与禁忌 | 居民档案的价值观那一句 |
| `work_culture` | 工时观、职场等级、加班文化 | 居民档案的日常生活那一句（只给上班的人） |
| `public_norms` | 排队、公共空间、垃圾分类 | 背景提示词 |
| `gender_generation` / `time_money` | 性别与代际期待、守时与金钱观 | 居民档案的价值观那一句 |
| `ethnicity` | 民族／移民构成与语言 | 背景提示词 |
| `rituals` | 日常仪式（能直接进档案的短句） | 逐个写进居民档案 |
| `holidays` | 节日与假期（可播报的事件） | **进事件池** |
| `identity` | 本地认同（侨乡、老工业、移民城市） | 背景提示词、价值观那一句 |
| `suggested_overrides` | 家庭结构建议 | 户均人口、独居／三代同堂／合租比例 |

### 3.8.1 检索语言跟着国家走

这是这一层最容易做错、也最要命的一处细节。

原来的检索模板写死中文，于是「东京」搜出来的是中文旅游博主写的东京，
「柏林」是中文攻略里的柏林，都是二手转述，丢掉的是本地人真正的日常。
所以调研**按国家选检索语言**：中国用中文、日本用日语、德国用德语、
法国用法语……国家查不到就退回英语（覆盖面最广的二手语种）。

输出仍然是中文（仿真内部语言），但**专有名词保留原文并加中文注释**：
Gion Matsuri（祇园祭）、Holi（洒红节）。

### 3.8.2 中国的不同区域要分开写

同一层档案对中国的城市，必须区分区域：华南的宗族与侨乡、华北的单位大院、
西南的宗族村寨、东北的年节与酒桌、沿海的海洋生计、西北的干旱与集市。
提示词里明确写了「不要把中国的样子套到外国城市上，也不要反过来」。

### 3.8.3 三处落地

1. **户结构**：家庭结构建议会改户均人口与三代同堂／独居／合租比例：
   这是文化事实先于人口统计事实的地方。
2. **居民档案**：礼数与本地认同写进「价值观与公共事务态度」，
   日常仪式与职场规矩写进「日常生活与生活习惯」。
   职场规矩只给上班的人，学生和退休的人不适用。
3. **背景与事件**：文化段落接在 `background` 后面（每一步认知都看得到），
   本地节日进事件池，这座城过自己的节，不是过「学校放假」。

```bash
python -m gaworld.city culture 杭州临安            # 看这座城现在用的是什么
python -m gaworld.city culture 杭州临安 --rebuild  # 重新调研，并同步刷新事件池
```

---

## 4. 切换当前城市

三个入口，写的是同一个开关（`dashboard_config.json` 的 `"city"`）：

```bash
python -m gaworld.city use 绍兴柯桥      # CLI
python -m gaworld.city use --clear 绍兴柯桥   # 恢复默认世界
```

- **控制台「城市」页签** → 选中城市后点「用这座城市运行」
- **控制台主面板的「城市」下拉**（运行控件第一项）→ 直接选好再点「运行仿真」

下拉里每项显示 `城市名 · N 人 · 真实地图/程序化`。没有居民的城市是禁选的：
它跑不起来，与其让你选完再被服务端拒绝，不如一开始就不给选。

### Agent IDs 是按城市各自编号的

这是最容易踩的一脚：编号在每座城市都从 1 开始。
配置里留着 `agent_ids: [37]` 再切到一座只有 30 人的城，
`build_agent` 会对空结果取 `.iloc[0]`，几分钟后在运行日志里抛一个光秃秃的
pandas `IndexError`，那时你早就不看了。

所以运行前会**先拦下来**：

```
城市「梅湾村」只有 30 位居民，但 Agent IDs 里有 [37]。请改成 1–30 之间的编号。
```

下拉旁边的 Agent IDs 输入框也会跟着把 placeholder 改成当前城市的实际范围（`1-30`）。

选中后，这些配置项整体指向该城市包：

| 配置项 | 来自 |
|---|---|
| `map_mode` / `map_path` / `real_map_path` | 城市包（有 `map.geojson` 才是 `real`） |
| `csv_path` / `md_path` | 城市包（有人口才写入） |
| `environment` / `external_environment` | `environment.json` |
| `background` | `environment.json` |
| `memory_dir` / `log_dir` / 另外 13 个运行期目录 | 该城市的**运行根目录**（见下） |

**优先级**：`dashboard_config.json` → 全局 `data/environment_config.json` → 城市包 → `GAWORLD_CONFIG_OVERRIDES`。

城市排在全局环境文件之后是刻意的：那个文件是默认值，不是针对某座城的意图。
否则一座大陆性气候的城市会继承全局文件里的亚热带事件。
而 `GAWORLD_CONFIG_OVERRIDES` 仍然最后生效，保留了逃生舱。

> 配置里写了一座已被删除的城市不会让仿真起不来：解析失败就退回默认世界。

### 每座城市有自己的运行根目录

选中城市后，整棵运行树从 `output/` 挪到 `output/cities/<slug>/`：

```
output/cities/<slug>/
├── memory/          记忆、sim_state.json（世界时钟）、向量库、目标、关系、经济状态
├── logs/            每个 agent 的运行日志
├── diaries/         日记
├── state/           状态曲线 CSV      ├── economy/       经济账本
├── visualization/   轨迹 trace        ├── network/       社交网络图
├── environment/     环境事件时间线    ├── life_events/   生活事件
├── intervention/ ├── work/ ├── collaboration/ ├── twin/ ├── imported_agents/
```

这件事是必须的，不是整理癖：记忆和日志只按 agent id 命名，`sim_state.json`
里也只有一个世界时钟。共用一棵树意味着 A 城的 1 号和 B 城的 1 号是同一份
`agent_1.json`、同一本日历，换城市不是换世界，是让新居民继承上一座城的人生。

几点需要知道的：

- **没选城市时一切照旧**，还是 `output/memory`、`output/logs`。旧数据不动。
- 目录名与默认 `output/` 树**逐项对齐**：Analytics 是把 `state/`、`economy/`
  拼到运行根目录上读的，回放页是靠 glob `output/*/visualization` 找 trace 的。
- 运行根目录放在 `output/` 而不是城市包里，因为城市包是这座城的*定义*，
  应当能直接拷给别人，不该捎带某个人二十年的记忆。
- 删城市会连带删掉它的运行目录。否则重建一座同名的城，
  新居民会直接继承被删那座城的记忆和世界时钟。
- 映射表在 `gaworld/city/config.py` 的 `RUN_PATHS`。

> 相关：从没跑过的 agent 从开局日期起算，而不是接着别的 agent 的天数跑
> （`sim_state.json` 里按 agent 记录的 `agent_last_day`）。

---

### 4.1 按真实街道出行

在模拟控制台的「运行方式」勾选 **真实路线**，或运行 `python generative_city_sim.py run --real-routes`。默认杭州地图已附带路网。该选项适用于逐时模拟，长时段快进会跳过日内出行。

每趟行程按交通方式使用可通行的街段。步行、骑行和机动车遵守各自的通行方向与道路限制。系统用一小段直线近似从地点到街道入口的距离，接入范围为 250 米，按照包含两端接入段的全程距离估算耗时。模型原先选择公交或地铁时，有车者改为开车，其余人改乘出租车。若找不到通路，居民留在原地，记录显示 `unreachable`。道路级别的通行规则已纳入，转向限制、公交班次、轨道运营以及实时路况未建模。启用仿真动态拥堵时，各路段的模型负荷会影响后续行程用时。

在「回放与分析」播放或拖动时间轴，居民的位置和经过的拐点取自本次运行保存的路线。运行时和复看轨迹时均无需调用在线导航服务。

其他真实城市可从覆盖当地的 OpenStreetMap 区域提取文件准备路网。在准备数据的 Python 环境中安装 `osmium`，然后运行下例。生成的 `map.streets.json.gz` 与 `map.geojson` 放在一起，复制城市到其他机器时请带上两份文件。

```bash
python -m pip install osmium
python -m gaworld.city.prepare_streets data/cities/绍兴/map.geojson /path/to/zhejiang.osm.pbf
```

杭州随附路网截取自 Geofabrik 的 `zhejiang-261202.osm.pbf`，以地图地点边界向四周各扩展 0.02 度。数据 © OpenStreetMap contributors，采用 ODbL 1.0。[区域下载](https://download.geofabrik.de/asia/china/zhejiang.html) · [数据许可](https://www.openstreetmap.org/copyright)

## 5. 城市包的目录结构

```
data/cities/<slug>/
├── city.json                 清单：地名、坐标、bbox、规模、地图模式、人口数、操作history
├── citymap.md                程序化地图（始终存在：兜底 + 提示词上下文）
├── map.geojson               真实 OSM 地图（抓取成功才有）
├── environment.json          环境事件 + background
├── knowledge.json            城市画像（产业、发展重点、紧缺岗位、来源链接）
├── locale.json               居民的姓名池、居住形态、户籍分档、人口结构建议
├── region.json               地区档案：地形、气候灾害、民风方言、饮食出行、日常习惯
├── culture.json              文化档案：家庭结构、信仰礼数、职场规矩、公共规矩、节日与认同
├── news.json                 本地新闻缓存（按真实时间刷新）
├── agents.csv                人口状态（utf-8-sig，仿真器契约）
├── profiles.md               人物小传
└── population_manifest.json  人口生成的可复现记录
```

注册表是目录扫描，不是索引文件，索引会在有人手工拷贝或删除文件夹时悄悄和现实脱节。
清单坏掉的目录会被跳过，不会让整个注册表不可用。

### `city.json` 里的投影锚点

真实地图包的 `meta.origin` 记着这座城自己的投影锚点：

```json
{"lat": 30.084796, "lng": 120.490807, "lat_per_km": 0.009009009, "lng_per_km": 0.010381686}
```

地图层的内置常量是按杭州（约 30°N）标定的，一个经度约 96 km。
换到别的纬度，经度度数会随 `cos(lat)` 收缩，巴黎（48.86°N）用杭州常量算东西向距离会偏大 31%。
带锚点后误差归零。没有 `meta.origin` 的包（比如已提交的 `data/hangzhou_real.geojson`）行为完全不变。

---

## 6. 面板导览

控制台「城市」页签 → `http://127.0.0.1:8766/site/dashboard/city.html`

**左栏**：新建城市表单（地名 / 规模 / 初始人口 / 人口模板 / 随机种子 / 离线开关），
下面是城市列表，每项显示地图来源（真实 / 程序化）、规模、智能体数，
当前运行中的那座带「运行中」标记。

**左栏中部**（选中城市后出现）：城市地图预览。滚轮缩放、拖拽平移、双击复位。
用的是控制台地图面板和仿真回放同一个渲染器（`site/dashboard/citymap-view.js`），
所以这里看到的和它跑起来时是同一张图。下方一行标注地图来源、地点数、道路数、河流、地铁。

预览永远显示这座城实际会用的那张图，有真实 OSM 包就是真实图，没有就是程序化图，
不会出现"预览一张、跑另一张"。地图在服务端按 `(路径, mtime)` 缓存，
重新生成城市会自动失效。

地图下面还有三张卡片：**城市知识库**（这座城做什么）、地区档案
（这个地方本身：地形、气候灾害、民风方言、饮食出行、居民的日常习惯）与
**文化档案**（这里的人怎么相处：家庭结构、礼数、职场规矩、节日与认同）。
三张都有「联网重建」按钮：重建知识库只换画像，重建地区档案会连着刷新
城市的天气事件池，档案里的灾害与节律会整段替换纬度带的那一套；
重建文化档案会刷新本地节日进入事件池的那一段。

**左栏下部**（选中城市后出现）：城市居民。这座城的人口，直接从城市包里读，
所以不必先切成当前城市就能看。支持按姓名 / 职业 / 住所 / 编号搜索，每行的「在工作台查看」
带着 `?city=<slug>&agent=<id>` 跳进 Agent Studio，编号必须跟着城市一起走，
理由见 [Agent IDs 是按城市各自编号的](#agent-ids-是按城市各自编号的)。

**右栏**（选中城市后出现）：详情（坐标、地图来源、来源、行政区）、
「用这座城市运行」/「删除城市」、以及三个加 agent 的表单。

### 在 Agent Studio 里切换城市

工作台左上角的「选择城市」就是「设为当前城市」：选中哪座城，它就成为当前城市
（等价于 `POST /api/city/select` 或 CLI 的 `python -m gaworld.city use <city>`），
随即进入编辑模式，不用重启面板服务，服务端每次请求都按当前配置重新解析
`csv_path` / `md_path` / 大五人格表。

工作台始终只编辑当前城市，因为：

- 编号在每座城市各自从 1 开始；
- 记忆、社交与财务（`output/cities/<slug>/memory/`）、大五人格（城市包里的
  `agents_big5.csv`）都按编号存放，跟着当前城市走；
- 同时编辑两座城，就会把 A 城 3 号的改动写到 B 城 3 号名下。

从城市面板「在工作台查看」跳进来（`?city=<slug>&agent=<id>`）时只是只读浏览，
不会改动当前城市；面板上的「设为当前城市」按钮一按就切过去并进入编辑。
新发起的仿真也会用这座城市。

> 地图放在宽的左栏而不是详情面板旁边：380px 的侧栏里一座 174 个地点的城糊成一团。

联网创建要 20–60 秒（取决于 Overpass 镜像状态），表单期间会禁用并显示进度文案。

---

### 给居民发送知识

打开 **Agent Studio → 知识通道**。输入关键词，勾选要发送的搜索摘要。要导入整篇网页，选择「网页链接」。也可以上传 TXT、Markdown、含文字的 PDF 或 DOCX。单次可发送 100 份资料。搜索默认请求最多 20 条摘要，实际条数取决于搜索源。可以连续搜索、多选文件或每行粘贴一个链接，预览成功的资料会合并进同一清单，相同资料自动去重。单份文件上限 5 MiB，提取正文上限 8 万字。

预览正文和出处，选择「指定居民」「整座城市或世界」或「所有可管理的智能体」。指定居民时可以跨城市勾选。核对各地人数后点击「发送知识」。接收名单在投递时确定，后来加入的居民需要另行发送。回执列出送达人数及其中收到新资料的人数。跨城投递遇到部分失败时可重试，已经送达的相同资料会自动去重。

页面下方的「投递历史」按发送时间倒序排列。展开一条记录可查看资料标题和来源、各地的接收名单、新增接收人数和失败状态。重试会单独留痕。刷新页面或重启控制台后仍可查询。旧版资料可在「查看早期已投递资料」中按城市与来源查看接收居民编号。

每座城市和每个世界分别在自己的记忆目录保存 `knowledge.sqlite`，重置记忆会清除已投递的资料。普通仿真和快进仿真会把检索到的一段原文与出处提供给居民，采访使用问题检索。没有匹配词时会显示最近投递的一份资料的开头。回执表示资料已可查阅，居民是否引用它取决于之后的情境。

## 7. CLI 速查

```bash
python -m gaworld.city create <地名> [--slug S] [--scale tiny|small|medium|large|metro]
                                     [--offline] [--force] [--seed N]
                                     [--size N] [--preset P]
                                     [--description "…"] [--image 草图.png]
python -m gaworld.city list [--json]
python -m gaworld.city show <city>
python -m gaworld.city add-agents <city> --size N [--preset P] [--seed N] [--replace]
python -m gaworld.city add-agent  <city> --name N --age A [--gender] [--job]
                                         [--hukou] [--education] [--income] [--residence]
python -m gaworld.city migrate <city> --agent-id N [--from-city C | --from-csv F --from-md F]
                                      [--keep-residence]
python -m gaworld.city knowledge <city> [--rebuild] [--offline]
python -m gaworld.city locale    <city> [--rebuild]
python -m gaworld.city region    <city> [--rebuild] [--offline]
python -m gaworld.city culture   <city> [--rebuild] [--offline]
python -m gaworld.city news <city> [--refresh] [--force] [--ttl-hours H]
python -m gaworld.city use <city> [--clear]
python -m gaworld.city delete <city> --yes
```

---

## 8. API 速查

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/api/city` | 城市列表 + 当前选中 + 可选规模/模板 |
| GET | `/api/city/detail?city=<slug>` | 单座城市详情（含行政区、history、解析出的路径） |
| GET | `/api/city/catalogue` | 可选城市列表（含**默认世界**，带人数），给城市/居民选择器用 |
| GET | `/api/city/agents?city=<slug>&q=&limit=&offset=` | 该城居民列表（读城市包，不经过运行配置）；`city` 省略 = 默认世界 |
| GET | `/api/city/agent?city=<slug>&id=<n>` | 单个居民：身份 + 九个状态变量 + profile 原文 |
| GET | `/api/city/map?city=<slug>` | 地图渲染数据（tile_map + 节点 + 路网 + 河流 + 地铁），按 mtime 缓存 |
| GET | `/api/city/knowledge?city=<slug>` | 城市画像 + 四条通道各自的实际产出 |
| POST | `/api/city/knowledge` | `{city, offline?}` 重建画像 |
| GET | `/api/city/region?city=<slug>` | 地区档案 + 它驱动的四条通道 |
| POST | `/api/city/region` | `{city, offline?}` 重建地区档案并刷新事件池 |
| GET | `/api/city/culture?city=<slug>` | 文化档案 + 它驱动的四条通道 |
| POST | `/api/city/culture` | `{city, offline?}` 重建文化档案并刷新事件池 |
| GET | `/api/city/news?city=<slug>` | 新闻缓存 |
| POST | `/api/city/news` | `{city, force?, ttl_hours?}` 刷新新闻 |
| GET | `/api/config` | 含 `city`（当前）与 `cities`（可选列表，带人数与地图模式） |
| POST | `/api/run/start` | `config.city` 指定这次运行在哪座城；未知 slug 或 Agent IDs 越界返回 400 |
| POST | `/api/city/create` | `{name, scale?, offline?, force?, seed?, size?, preset?}`；给了 `description` 或 `image`（data URL）就走虚构路线 |
| POST | `/api/city/population` | `{city, size, preset?, seed?, replace?}` |
| POST | `/api/city/agent` | `{city, name, age, gender?, job?, ...}` |
| POST | `/api/city/migrate` | `{city, agent_id, from_city?, rehome?}` |
| POST | `/api/city/select` | `{city}` 或 `{clear: true}` |
| POST | `/api/city/delete` | `{city}` |

Python：

```python
from gaworld.city import create_city, add_population, add_agent, migrate_agent, resolve_city

city = create_city("绍兴柯桥", size=None, offline=False)
add_population(city, size=200, preset="cn_county_town", seed=42)
add_agent(city, name="林素", age=34, job="社区医生")
```

---

## 9. 设计取舍

为什么非 ASCII 地名的 slug 保留原字符。没有不引依赖就能做的音译，
退回哈希会让 `data/cities/` 变成一堆乱码目录名。`绍兴柯桥` 直接当目录名，人能读。

为什么抓取有 deadline。 `urlopen` 的 timeout 是每次 socket 操作的，
一个慢速返回的镜像能远远跑过它。公共 Overpass 镜像经常一个个地被墙或过载，
逐个分类重新轮询死镜像会让一次建城拖到几十分钟。
所以：粘住已知可用的镜像 + 整体 wall-clock 预算，超了就降级到程序化地图：
「造城」是交互操作，等 20 分钟比拿一张生成的地图更糟。

为什么真实地图没河就是没河。地图层原先在 OSM 包里找不到河流时会退回示例的钱塘江，
于是绍兴（OSM 包里 0 条河）被画上 2794 个水面 tile（占 16%）和 15 座凭空的桥：
水面挡路、桥影响路网判定，提示词还告诉 LLM 这座城有条它从来没有的河。
现在真实地图的"没找到"就是"没有"；虚拟地图保留默认（那本来就是编的）。

为什么用 `@` 指令的地图不再继承默认地铁。地图层原本在没有 `@metro` 时回退到
示例线路，于是一个村庄会凭空长出地铁，进而污染 `choose_transport_mode` 和票价。
现在：用了 `@` 指令的地图就是在明确声明自己的交通，没写就是真没有；
完全没有 `@` 指令的旧地图仍然吃默认值（两个已提交地图行为逐字节不变）。

---

## 10. 常见问题

**Q：建城卡了很久。**
A：多半是 Overpass 镜像不通。日志里会打 `overpass error via <url>`。
整体有 240 秒预算，超了会自动降级成程序化地图。急的话直接 `--offline`。

**Q：抓到的节点太少。**
A：少于 8 个就判定为「太稀疏，撑不起一张真实地图」并降级。
小村庄这是正常的，`--offline` 的程序化地图反而更像个能住人的地方。

**Q：一次建城被 Ctrl-C 打断了，再建说已存在。**
A：不会。没有 `city.json` 的目录会被当作上次中断的残骸直接覆盖，
不需要 `--force`。只有完整的城市才要 `--force`。

**Q：改了城市但仿真还是老地图。**
A：`use` 是写配置，下次运行生效。已经在跑的进程不会中途换地图。

**Q：能把城市包提交进版本库吗？**
A：可以，它就是一堆文本文件。`data/cities/` 没有进 `.gitignore`，
自己决定要不要跟踪：人口多的城市 `profiles.md` 会比较大。

---

## 相关文档

- [地图模式](../design/MAP_MODES.md) — virtual / real 两种地图的底层差异与包格式
- [功能特性总览](../FEATURES.md)
- [参数化人口合成](../../gaworld/population/__main__.py) — `python -m gaworld.population --help`
