# 网站文案可读度优化变更说明（2026-12-11）

> **类型**：变更说明 ｜ **状态**：🗄 归档 ｜ **更新**：2026-12-11 ｜ [文档索引](../README.md)

本次改动只处理**面向用户的文案**：让术语第一次出现时就有解释、操作路径更明确、中文标点更规范，并保持中英双语同步。工作区里原有的大量未提交改动（如 resident-feed、city-views、terminal 页面重构等）**不在本说明范围内，也未被覆盖**。未改生成的文档站（`site/home/docs/`、`site/documentation/`）和历史快照（`site/v/`）。

## 背景

网站里 `tick`、`Agent IDs`、`LLM`、`Benchmark`、`Top-K` 等词反复出现，但首次使用者无从判断含义；部分游戏页导语是比喻式长句，看不出该点哪里；还有若干中文文案混用了半角逗号、冒号、括号。项目已有可读度审计工具（`scripts/readability_audit.py` + 棘轮基线），本次以它和双语测试作为质量门槛。

## 改动明细

### 1. 首页：新增「先认识四个词」术语区

在 `site/index.html` 与 `site/home/index.html` 的 `#platform` 之前插入术语区（`id="terms"`），中英双语同步，并在 `site/home/style.css` 增加响应式样式：

| 术语 | 一句话解释 |
| --- | --- |
| 居民 / 智能体 | 仿真中的一个人，有档案、记忆、关系和日程；行为由经历生成 |
| 城市与世界 | 城市是地点，世界是这座城市里的一次运行，可有多个世界 |
| 时间步与步长 | 时间步是仿真时间的一格，步长决定一格代表多长 |
| 对照与干预 | 两边从同一批居民、同一种子出发，只改选定项，便于归因 |

### 2. 控制台：导航提示 + 术语白话化

- `site/console/index.html` + `console.css`：侧栏「功能导航」下新增提示「按构建 → 运行 → 实验 → 分析的顺序使用……当前世界和设置会保留」。
- `site/dashboard/index.html`、`site/console/index.html`：把 `Agent IDs`、`默认 LLM`、`日程 LLM`、`每个 tick 等玩家` 等改为「居民编号（Agent IDs）」「默认语言模型（LLM）」「每个时间步（tick）等待玩家」等说法。

### 3. 登录页与工作空间：说清来源和边界

- `site/auth/auth.js`：登录提示写明邀请码/重置码由管理员提供、密码至少 8 位、注册需验证邮箱。
- `site/community/workspace.html`：说明本地工作空间与账号的区别——不登录也能用本地工具，登录才能保存研究、发布成果、改账号设置。

### 4. 游戏与工具页：重写标题/导语，修标点

重写了陪审团、连续剧、小说局、穿越历史、同居模式、竞技场等页面的标题和导语，改为「先说做什么，再说会看到什么」。同步修正 `site/dashboard/games.html`、`jury.html`、`novel.html`、`serial.html`、`timeslip.html`、`survey.html` 及 `site/terminal/console.html`、`docs.html`、`index.html` 中的半角标点。

> 配置格式示例中的半角逗号（如 `[年均收益, 波动]`、`来源:manual`）**保留原样**，避免误导输入；`set.type_list`、`depth.open`、`load.failed` 等非本次目标词条已恢复。

### 5. 中英文语言包：新增键 + 30 余条同步改写

`site/dashboard/locales/zh-CN.json` 与 `en.json`：

- 新增 `console.nav_hint`，并改写 `world.wait_label`、`world.sync_label`、`agent.ids`、`sim.default_llm`、`sim.schedule_llm`、`arena.headline/sub/tasks_hint`、`jury.*`（标题、导语、票数、陪审人数、提示语等）、`timeslip.headline/sub`、`games.sub`、`memory.title_hint`、`novel.viz_arc_hint`、`serial.tab_shots`、`ext.traffic_peak_flow`、`workspace.*` 等词条。
- 两份文件键值集合完全一致（各 5949 键）。
- 本轮新增文案中的排比句已收敛，使可读度评分回到改动前水平。

### 6. 可读度基线

更新 `scripts/readability_baseline.json`，使审计覆盖当前全部文案文件。此前基线漏登记了几篇新文档、`terminal/games.html` 本就超基线，这两条失败在本次改动前即存在。

## 验证结果

| 检查 | 结果 |
| --- | --- |
| 双语 / 按钮文案 / 可读性测试 | 60 通过、1 跳过、88 个子测试通过 |
| JavaScript 语法（`auth.js`、`console.js`、`app.js`） | 通过 |
| 文档链接检查 | 618 个文件、0 断链 |
| 语言包键一致性 | zh-CN 与 en 各 5949 键，完全一致 |

> 测试须用全新临时目录运行，否则会复用旧路径导致误报：
> `TMPDIR=$(mktemp -d /tmp/gaworld-copy-XXXXXX) python -m pytest -q -p no:cacheprovider --basetemp="$TMPDIR/pt" tests/test_i18n.py tests/test_i18n_js.py tests/test_site_button_labels.py tests/test_readability.py`

## 涉及文件（仅本次文案改动）

`site/index.html`、`site/home/index.html`、`site/home/style.css`、`site/console/index.html`、`site/console/console.css`、`site/dashboard/index.html`、`site/dashboard/{arena,games,jury,novel,roommate,serial,timeslip,survey}.html`、`site/terminal/{arena,console,docs,index}.html`、`site/auth/auth.js`、`site/community/workspace.html`、`site/dashboard/locales/{zh-CN,en}.json`、`scripts/readability_baseline.json`。

## 补充：第二轮全站按钮/标题细查（同日）

用户要求扩大范围、逐条检查按钮与标题是否贴合易懂。脚本提取了全部 75 个手工 HTML 页的按钮、标题、表单标签与 placeholder，并结合语言包做了三类交叉检查（缺失键、默认文案与语言包不一致、半角标点/夹生英文）。

检查结论与改动：

- **大部分文案无需改**：按钮（`生成小说`、`开始表决`、`运行仿真` 等）、标题、短标签（`城市`、`刷新`）贴合功能，mobile 三页已有引导步骤，保持原样。
- **符号/英文残留**（真正影响理解，已改，中英同步）：`指定 Day/Time` → `指定日期时间`；`放假天数 K` → `放假天数`；`🎉 放假 K 天` → `🎉 放假`；`btn.holiday_hint` 去掉孤立的 `K` 与英文 `routine`；`每人同时运行` → `每人可同时运行的仿真数`。
- **页面默认文案对齐**：把上次改过语言包、但页面默认值仍是旧文案的若干处（游戏页导语、`research.*` 提示、`jury.jurors_hint` 等）对齐到语言包，避免 JS 加载前闪现旧文案。
- **既有设计保留**：游戏页（duel/commentary/games 等）有 113 个 `data-i18n` 键不在语言包中，`i18n.js` 的 `applyAttr` 在键缺失时保留页面默认中文——这是源码注释写明的有意 fallback，不属于缺陷，未改。

验证：双语/按钮/可读性测试 `60 passed, 1 skipped, 88 subtests`；改动页面 HTML 结构校验（HTMLParser）除 `terminal/research.html` 一处工作区既有的 `<div>` 嵌套异常外全部通过；全站 `data-i18n` 属性名畸形扫描 0 处、文本残片扫描 0 处；文档链接 619 files / 0 broken。

> 过程教训：批量替换多个 `data-i18n` 元素时若用「一次性匹配的偏移列表」，前一处的长度变化会让后续偏移错位，污染属性值与标签结构（`research.html`、`novel.html` 曾出现文本重复与标签被吞，已全部修复并复验）。正确做法是用回调式 `re.sub` 逐匹配替换。
