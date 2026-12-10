# GAWorld 文档索引

> **这是 GAWorld 全部文档的唯一入口。** 按「你要做什么」找文档，不要按文件名猜。
>
> 中文 | [English](README.en.md) ｜ [中文完整使用指南](guides/PROJECT_GUIDE.zh-CN.md) ｜ [English guide](guides/PROJECT_GUIDE.en.md)
>
> 目录约定：`guides/` 教程 · `design/` 设计与架构 · `reference/` 参考手册 · `research/` 研究方法 ·
> `dev/` 开发与测试 · `ops/` 部署运维 · `integrations/` 外部集成 · `archive/` 历史归档。
>
> **语言**：本仓库当前有十三篇英文文档，本索引的[英文版](README.en.md)、
> [`README.en.md`](../README.en.md)、[完整使用指南（英文）](guides/PROJECT_GUIDE.en.md)，
> 以及十篇核心教程的英文孪生版（完整教程 / 城市 / 平行世界 / 研究工作台 /
> 游戏场 / 群体模拟 / 群体采访 / 外部系统 / API 参考 / 插件开发），中文版与英文版并排放在同一目录。
> 其余文档为中文；英文指南的 “Additional Docs” 段会逐条标注哪些是 `(in Chinese; …)`，
> 仪表盘的文档面板也用英文标题与摘要标注每一条。

---

## 状态图例

| 标记 | 含义 | 能不能照着做 |
| --- | --- | --- |
| ✅ | **可用** — 已实现并可运行 | 能，照做即可 |
| 🚧 | **设计已定稿，实现未落地** — 文档描述的是确定方案，代码还没写 | 读方案，别照着调 |
| 📋 | **计划中 / 待评审** — 诊断、拆解或实施计划，尚未动代码 | 只作背景参考 |
| 🗄 | **归档** — 一次性记录（合并报告、审计快照、周报） | 只查历史，内容可能已过时 |

---

## 按你要做的事找

### 我第一次来，想跑起来

| 步骤 | 文档 | 说明 |
| --- | --- | --- |
| 1 | [完整教程](guides/TUTORIAL.md) | 装依赖、配 LLM、跑通第一次仿真（前 3 节就是快速上手） |
| 2 | [功能特性总览](FEATURES.md) | 这个系统到底能做什么，109 个功能点逐条列出 |
| 3 | [功能地图（HTML）](FEATURE_MAP.html) | 上面的可视化版本，按「使用者 × 能力子轴」重组，可折叠三层索引 |
| 4 | [中文使用指南](guides/PROJECT_GUIDE.zh-CN.md) / [English](guides/PROJECT_GUIDE.en.md) | 长文版完整指南 |

### 我要做研究

| 我想做的事 | 文档 |
| --- | --- |
| 把一篇论文变成可复跑的实验 | [研究工作台](guides/RESEARCH_WORKBENCH_TUTORIAL.md) |
| 同一批人换一件事，看历史怎么分叉 | [平行世界](guides/PARALLEL_WORLDS_TUTORIAL.md) |
| 拿居民当被试做经典实验 | [经典实验库](guides/CLASSIC_EXPERIMENTS.md) |
| 跨城市采样同一群人做群体实验 | [群体采访](guides/GROUP_INTERVIEW_TUTORIAL.md) · [群体模拟](guides/GROUP_SIMULATION_TUTORIAL.md) |
| 造几百人的城市但不想烧 LLM 成本 | [群体模拟](guides/GROUP_SIMULATION_TUTORIAL.md)（零 LLM 成本路径） |
| 检验居民像不像真人 | [人类相似度基准](guides/HUMANLIKE_BENCH_TUTORIAL.md) 🚧 |
| 普通账号怎么用研究工作台 | [研究工作台权限](guides/RESEARCH_MEMBER_ACCESS.md) |
| 需求估计的提示词实验 | [需求估计实验](research/DEMAND_EXPERIMENT.md) |
| 验证发言倾向的跨场景迁移与恢复 | [居民内隐学习配对实验](research/IMPLICIT_LEARNING.md) |
| 看居民怎样提出、试用和改进一项做法 | [居民创造力 · 社区工具柜三组对照](research/RESIDENT_CREATIVITY.md) |

### 我要接入一个子系统

| 子系统 | 文档 | 类型 |
| --- | --- | --- |
| 管理国家、分配城市并核对各城补贴 | [国家归属与治理](guides/CITY_TUTORIAL.md#国家归属与治理) | 教程 |
| 管理城市与国家的资料，供居民检索 | [城市与国家资料库](guides/CITY_TUTORIAL.md#城市与国家资料库) | 教程 |
| 城市与地图 | [城市教程](guides/CITY_TUTORIAL.md) · [地图模式](design/MAP_MODES.md) | 教程 / 设计 |
| 给指定居民、一座城或所有可管理居民发送知识 | [城市教程 · 知识通道](guides/CITY_TUTORIAL.md#给居民发送知识) | 教程 |
| 家庭与户 | [家庭系统设计](design/FAMILY_DESIGN.md) | 设计 |
| 社交网络 | [社交网络教程](guides/SOCIAL_NETWORK_TUTORIAL.md) · [设计](design/SOCIAL_NETWORK_DESIGN.md) | 教程 / 设计 |
| 技能系统 | [Skill 系统](design/SKILL_SYSTEM.md) | 设计 + 使用 |
| 了解居民怎样处理欠薪 | [城市法律系统设计](design/LEGAL_SYSTEM.md) | 📋 计划中 |
| 公共媒体（电视 / 报纸 / 广播） | [公共媒体设计](design/PUBLIC_MEDIA_DESIGN.md) | 设计 |
| 真实工作任务 | [使用说明](guides/REAL_WORK_USAGE.md) · [设计](design/REAL_WORK_DESIGN.md) | 教程 / 设计 |
| 持久组织与组织智能 | [持久组织](guides/ORGANIZATIONS_TUTORIAL.md) · [组织智能](guides/ORGANIZATION_INTELLIGENCE_TUTORIAL.md) | 教程 |
| 外部系统（货币 / 环境 / 对外服务） | [外部系统](guides/EXTERNAL_SYSTEMS_TUTORIAL.md) | 教程 |
| 运行学校、招生并核对大学毕业情况 | [学校与大学教程](guides/SCHOOL_SYSTEM.md) · [English](guides/SCHOOL_SYSTEM.en.md) | 教程 |
| 自建背景居民事件，比较教育、补助或公交停运影响并采访居民 | [背景居民场景编辑器](design/BACKGROUND_POPULATION.md) | ✅ 可用 |
| 追踪居民从出生到离世 | [居民生命周期设计与操作](design/RESIDENT_LIFECYCLE.md) | ✅ 可用 |
| 了解居民怎样上学、升大学和毕业 | [城市教育系统设计](design/EDUCATION_SYSTEM.md) | ✅ 可用 |
| 人口与教育背景 | [教育背景与大学生样本](guides/POPULATION_EDUCATION_TUTORIAL.md) | 教程 |
| 真人蒸馏成居民 | [真人蒸馏](guides/PERSONA_DISTILL_TUTORIAL.md) | 教程 |
| 按一句描述批量生成一群居民 | [按群体生成](guides/COHORT_TUTORIAL.md) · [English](guides/COHORT_TUTORIAL.en.md) | 教程 |
| 批量导入居民 | [批量导入](guides/BULK_IMPORT_TUTORIAL.md) · [企业数据打包](guides/ENTERPRISE_PACK_TUTORIAL.md) | 教程 |

### 我想玩 / 参与

| 我想做的事 | 文档 |
| --- | --- |
| 和城里的智能体玩一局 | [游戏场](guides/PLAYGROUND_TUTORIAL.md)（14 个游戏） |
| 先看游戏场有什么 | [游戏场总览](guides/GAMES_OVERVIEW.md) |
| 跑 benchmark 给居民排座次 | [斗兽场](guides/ARENA_TUTORIAL.md) |
| 分享我的工作空间 | [研究社区](guides/COMMUNITY.md) |

### 我要改代码

| 我想做的事 | 文档 |
| --- | --- |
| 加一个新子系统 | [插件作者指南](dev/PLUGIN_AUTHORING.md) ✅ |
| 看代码怎么组织 | [项目结构](reference/PROJECT_STRUCTURE.md) |
| 实现并验收居民生命周期 | [出生、死亡与跨期结算的实施计划](dev/2026-12-04-resident-lifecycle.md) |
| 实现并验收城市教育系统 | [从基础教育到大学的实施计划](dev/2026-12-03-education-implementation.md) |
| 写测试 / 知道该测什么 | [测试用例设计](dev/TEST_CASES.md) |
| 让文档和界面文案别那么像机器写的 | [可读性工具](dev/PROSE_QUALITY.md) |
| 手机端数字孪生 | [手机数字孪生](dev/TWIN_MOBILE.md) |
| 让手机分担居民计算并与服务器同步 | [手机参与居民计算设计](design/MOBILE_AGENT_COMPUTE.md) |
| 运行与验证 HBE 无模型实验 | [HBE P1 使用说明](dev/HBE_OFFLINE_FOUNDATION.md) ✅ · [验收记录](archive/2026-11-24-hbe-p1-acceptance.md) 🗄 |
| 使用 HBE 需求动力学与受限模型选择 | [HBE P2 使用与验收](dev/HBE_P2.md) ✅ · [实施计划](dev/2026-11-26-hbe-p2-implementation.md) |
| 运行 HBE 家庭补贴与社区参与对照实验 | [P3 使用与验收](dev/HBE_P3.md) ✅ |
| 复现 HBE 时间日记校准和五种子对照 | [P4 使用与验收](dev/HBE_P4.md) ✅ |
| 在控制台对照居民意图与实际活动 | [行为引擎结果指南](guides/HBE_RESULTS.md) ✅ |
| 物理环境感知改造的差距清单与实现记录 | [现状分析](design/physical_env_perception_analysis.md) · [变更说明](dev/physical_env_perception_changelog.md) |
| 主循环重构（诊断 + 分阶段计划） | [重构方案](dev/REFACTOR_PLAN.md) 📋 |
| `run_simulation` 拆解计划 | [拆解计划](dev/RUN_SIMULATION_EXTRACTION_PLAN.md) 📋 |
| 分层债务怎么继续还（P3） | [P3 分层计划](dev/P3_LAYERING_PLAN.md) 🚧 |

### 我要部署或运维

| 我想做的事 | 文档 |
| --- | --- |
| 部署到自己的服务器 | [服务器部署](ops/SERVER_DEPLOYMENT.md) ✅ |
| 接外部 API 令牌 | [API 令牌接入](integrations/API_TOKEN_INTEGRATION.md) ✅ |
| 换成自己的模型与 Key | [模型与个人 API Key](reference/MODEL_PROVIDERS.md) ✅ |
| 分布式多机 relay | [Distributed Social Mode](integrations/DISTRIBUTED_SOCIAL_MODE.md) ✅ |
| 查 HTTP 接口 | [API 参考](reference/API_REFERENCE.md) |
| 断点续跑的状态存储布局 | [Checkpoints](reference/CHECKPOINTS.md) |

### 我要接外部系统进来

| 系统 | 文档 |
| --- | --- |
| FOS AI Scientist | [FOS 集成](integrations/FOS_Integration.md) ✅ |
| OpenClaw Agent | [OpenClaw 集成](integrations/OPENCLAW_INTEGRATION.md) ✅ |

---

## 目录结构

| 目录 | 放什么 | 篇数 |
| --- | --- | --- |
| [`guides/`](guides) | 使用教程：读者要动手操作时看这里 | 25 |
| [`design/`](design) | 子系统设计与架构：想知道「为什么这么做」看这里 | 11 |
| [`reference/`](reference) | 参考手册：接口、配置、代码结构 | 4 |
| [`research/`](research) | 研究方法与实验设计 | 3 |
| [`dev/`](dev) | 开发、测试与实施计划 | 12 |
| [`ops/`](ops) | 部署与运维 | 1 |
| [`integrations/`](integrations) | 与外部系统的对接 | 4 |
| [`archive/`](archive) | 历史归档：一次性记录，不保证时效 | 14 |

### 根目录的三份「机器读」文档

这三份**不放进分类目录**，因为它们被代码和脚本按固定路径读取：

| 文件 | 谁在读 | 能不能手改 |
| --- | --- | --- |
| [`FEATURES.md`](FEATURES.md) | `gaworld/research/workbench.py` 的 `CATALOGUE_PATH`，研究工作台每次分析都重读 | 能：改完跑 `pytest tests/test_feature_registry.py` |
| [`features.toml`](features.toml) | 功能注册表，`scripts/build_feature_map.py` 据此生成下面那份 | 能：改完跑 `python scripts/build_feature_map.py` |
| [`FEATURE_MAP.html`](FEATURE_MAP.html) | 上面那份的生成产物 | **不能**：改了会被测试判为过期 |

### 另外几组自带体系的文档

| 目录 | 是什么 | 从哪进 |
| --- | --- | --- |
| [`handbook/`](handbook) | GAWorld 教学手册（27 章教材） | `handbook/handbook.md` |
| [`textbook/`](../textbook) | 配套教材（独立工作区，有自己的 MANIFEST / STATUS） | `textbook/README.md` |
| [`proposals/`](proposals) | 提案：每个子系统开工前的设计论证 | 按日期命名 |
| [`reports/`](reports) | 验证报告：提案落地后的实测结论 | 按日期命名 |
| [`plans/`](plans) · [`superpowers/`](superpowers) | 实施计划与规格 | 按日期命名 |

---

## 文档状态一览

### `guides/` — 教程

| 文档 | 一句话 | 状态 | 更新 |
| --- | --- | --- | --- |
| [TUTORIAL.md](guides/TUTORIAL.md) | 完整教程：装依赖 → 配 LLM → 跑通仿真 → 理解核心概念 | ✅ | 2026-10-05 |
| [PROJECT_GUIDE.zh-CN.md](guides/PROJECT_GUIDE.zh-CN.md) | 中文完整使用指南 | ✅ | 2026-10-13 |
| [PROJECT_GUIDE.en.md](guides/PROJECT_GUIDE.en.md) | English full guide | ✅ | 2026-10-13 |
| [CITY_TUTORIAL.md](guides/CITY_TUTORIAL.md) | 从地名建城，为通勤和回放准备真实街道路网 | ✅ | 2026-12-04 |
| [RESEARCH_WORKBENCH_TUTORIAL.md](guides/RESEARCH_WORKBENCH_TUTORIAL.md) | 论文 → 预注册方案 → 并行世界 → 代码打分，经济政策对照检验 | ✅ | 2026-12-02 |
| [PARALLEL_WORLDS_TUTORIAL.md](guides/PARALLEL_WORLDS_TUTORIAL.md) | 反事实推断：ATE、bootstrap CI、安慰剂对照、办公工具上线、政务窗口延时与居民配对记录 | ✅ | 2026-12-08 |
| [PLAYGROUND_TUTORIAL.md](guides/PLAYGROUND_TUTORIAL.md) | 游戏场：14 个游戏的跑通、算法与 API | ✅ | 2026-11-11 |
| [GAMES_OVERVIEW.md](guides/GAMES_OVERVIEW.md) | 游戏场目录：按玩法家族与研究问题反查 | ✅ | 2026-10-17 |
| [EXTERNAL_SYSTEMS_TUTORIAL.md](guides/EXTERNAL_SYSTEMS_TUTORIAL.md) | 货币系统、外部环境、对外服务：观察并直接改 | ✅ | 2026-10-17 |
| [CLASSIC_EXPERIMENTS.md](guides/CLASSIC_EXPERIMENTS.md) | 经典实验库：居民当被试 | ✅ | 2026-10-05 |
| [GROUP_SIMULATION_TUTORIAL.md](guides/GROUP_SIMULATION_TUTORIAL.md) | 参数化造城 → 群体模拟 → 验证近似边界（零 LLM 成本） | ✅ | 2026-10-10 |
| [GROUP_INTERVIEW_TUTORIAL.md](guides/GROUP_INTERVIEW_TUTORIAL.md) | 跨城市采一群居民问同一套问题并聚合 | ✅ | 2026-09-26 |
| [ORGANIZATION_INTELLIGENCE_TUTORIAL.md](guides/ORGANIZATION_INTELLIGENCE_TUTORIAL.md) | 比较组织方式并用于合作任务 | ✅ | 2026-11-09 |
| [ORGANIZATIONS_TUTORIAL.md](guides/ORGANIZATIONS_TUTORIAL.md) | 持久组织：社区资助与企业招聘 | ✅ | 2026-10-05 |
| [PERSONA_DISTILL_TUTORIAL.md](guides/PERSONA_DISTILL_TUTORIAL.md) | 姓名或网址 → 带证据的画像 → 落地为居民 | ✅ | 2026-10-22 |
| [COHORT_TUTORIAL.md](guides/COHORT_TUTORIAL.md) | 一句话描述群体 → 检索带依据的分布 → 复核后批量建人 | ✅ | 2026-12-05 |
| [COHORT_TUTORIAL.en.md](guides/COHORT_TUTORIAL.en.md) | 按群体生成（英文版） | ✅ | 2026-12-05 |
| [SOCIAL_NETWORK_TUTORIAL.md](guides/SOCIAL_NETWORK_TUTORIAL.md) | 场外熟人网络：家庭、伴侣、朋友、同学、工作关系 | ✅ | 2026-09-26 |
| [ENTERPRISE_PACK_TUTORIAL.md](guides/ENTERPRISE_PACK_TUTORIAL.md) | 企业用户数据匿名化 → 多智能体包（zip 下载） | ✅ | 2026-10-02 |
| [BULK_IMPORT_TUTORIAL.md](guides/BULK_IMPORT_TUTORIAL.md) | 把外部用户表批量变成城市居民 | ✅ | 2026-09-26 |
| [ARENA_TUTORIAL.md](guides/ARENA_TUTORIAL.md) | 跑 benchmark 给居民排座次、Top-K 淘汰 | ✅ | 2026-09-26 |
| [COMMUNITY.md](guides/COMMUNITY.md) | 公开研究社区与个人工作空间 | ✅ | 2026-10-24 |
| [RESEARCH_MEMBER_ACCESS.md](guides/RESEARCH_MEMBER_ACCESS.md) | 普通账号使用研究工作台的权限 | ✅ | 2026-10-15 |
| [POPULATION_EDUCATION_TUTORIAL.md](guides/POPULATION_EDUCATION_TUTORIAL.md) | 教育背景、大学生样本与实验入选条件 | ✅ | 2026-11-11 |
| [REAL_WORK_USAGE.md](guides/REAL_WORK_USAGE.md) | 真实工作任务：开哪个开关、产物在哪 | ✅ | 2026-05-25 |
| [HUMANLIKE_BENCH_TUTORIAL.md](guides/HUMANLIKE_BENCH_TUTORIAL.md) | 人类相似度基准：测「居民像不像真人」 | 🚧 | 2026-11-22 |

### `design/` — 设计与架构

| 文档 | 一句话 | 状态 | 更新 |
| --- | --- | --- | --- |
| [EDUCATION_SYSTEM.md](design/EDUCATION_SYSTEM.md) | 学籍、大学招生与培养、实习及毕业结算 | ✅ | 2026-12-03 |
| [LEGAL_SYSTEM.md](design/LEGAL_SYSTEM.md) | 居民维权、欠薪案件办理与到账核对 | 📋 | 2026-12-03 |
| [PUBLIC_MEDIA_DESIGN.md](design/PUBLIC_MEDIA_DESIGN.md) | 公共媒体层：电视台、报纸、广播与全城可见的消息 | ✅ | 2026-12-02 |
| [MOBILE_AGENT_COMPUTE.md](design/MOBILE_AGENT_COMPUTE.md) | 手机分担居民决策、与服务器同步及掉线接手 | ✅ | 2026-11-28 |
| [FAMILY_DESIGN.md](design/FAMILY_DESIGN.md) | 家庭与户子系统：户结构、关系、义务、经济 | ✅ | 2026-10-05 |
| [GROUP_AGENT_DESIGN.md](design/GROUP_AGENT_DESIGN.md) | 群体模拟：cohort 层与社交图的零均值耦合 | ✅ | 2026-10-05 |
| [SOCIAL_NETWORK_DESIGN.md](design/SOCIAL_NETWORK_DESIGN.md) | 社交网络扩展的实施方案 | ✅ | 2026-09-26 |
| [SKILL_SYSTEM.md](design/SKILL_SYSTEM.md) | 可复用可重排版的小技能：全局库 + 居民自提炼 | ✅ | 2026-10-17 |
| [MAP_MODES.md](design/MAP_MODES.md) | 虚拟地图 vs 真实地图两种模式 | ✅ | 2026-09-15 |
| [physical_env_perception_analysis.md](design/physical_env_perception_analysis.md) | 物理环境感知的现状分析与差距清单 | ✅ | 2026-06-04 |
| [REAL_WORK_DESIGN.md](design/REAL_WORK_DESIGN.md) | 真实工作任务的实施设计 | ✅ | 2026-05-12 |

### `reference/` — 参考手册

| 文档 | 一句话 | 状态 | 更新 |
| --- | --- | --- | --- |
| [API_REFERENCE.md](reference/API_REFERENCE.md) | 全部 HTTP 接口的请求 / 响应约定 | ✅ | 2026-11-09 |
| [MODEL_PROVIDERS.md](reference/MODEL_PROVIDERS.md) | 模型选择与个人 API Key | ✅ | 2026-10-09 |
| [PROJECT_STRUCTURE.md](reference/PROJECT_STRUCTURE.md) | 代码目录结构与内核 / 插件边界 | ✅ | 2026-10-10 |
| [CHECKPOINTS.md](reference/CHECKPOINTS.md) | 日边界检查点的存储布局 | ✅ | 2026-10-14 |

### `research/` · `dev/` · `ops/` · `integrations/`

| 文档 | 一句话 | 状态 | 更新 |
| --- | --- | --- | --- |
| [research/DEMAND_EXPERIMENT.md](research/DEMAND_EXPERIMENT.md) | 需求估计提示词实验 | ✅ | 2026-09-15 |
| [research/IMPLICIT_LEARNING.md](research/IMPLICIT_LEARNING.md) | 社交发言、情境迁移与正向反馈恢复 | ✅ | 2026-12-04 |
| [research/RESIDENT_CREATIVITY.md](research/RESIDENT_CREATIVITY.md) | 工具柜试作、版本选择与三组配对对照 | ✅ | 2026-12-10 |
| [dev/PLUGIN_AUTHORING.md](dev/PLUGIN_AUTHORING.md) | 写一个 `gaworld.kernel.Plugin` 子类 | ✅ | 2026-11-16 |
| [dev/TEST_CASES.md](dev/TEST_CASES.md) | 测试用例设计：核心套件与全量套件的分工 | ✅ | 2026-10-17 |
| [dev/PROSE_QUALITY.md](dev/PROSE_QUALITY.md) | 文档与界面文案的可读性工具：打分、去味与棘轮 | ✅ | 2026-11-29 |
| [dev/TWIN_MOBILE.md](dev/TWIN_MOBILE.md) | 手机端数字孪生：真实位置驱动自己的智能体 | ✅ | 2026-09-17 |
| [dev/HBE_OFFLINE_FOUNDATION.md](dev/HBE_OFFLINE_FOUNDATION.md) | HBE P1 无模型执行、恢复与验收 | ✅ | 2026-11-26 |
| [dev/HBE_P2.md](dev/HBE_P2.md) | P2 动力学、门控、模型预算与证据边界 | ✅ | 2026-11-26 |
| [dev/HBE_P3.md](dev/HBE_P3.md) | 多人协商、辖区规范、补贴申领与学习的配对验收 | ✅ | 2026-11-28 |
| [dev/HBE_P4.md](dev/HBE_P4.md) | 时间日记准入、留出评估与五种子基准比较 | ✅ | 2026-11-30 |
| [guides/HBE_RESULTS.md](guides/HBE_RESULTS.md) | HBE 控制台结果与离线复现 | ✅ | 2026-11-30 |
| [dev/2026-11-26-hbe-p2-implementation.md](dev/2026-11-26-hbe-p2-implementation.md) | P2 实施与验收进度 | 🚧 | 2026-11-26 |
| [dev/physical_env_perception_changelog.md](dev/physical_env_perception_changelog.md) | 物理环境感知 P0–P4 + 持久化的实现记录 | ✅ | 2026-06-04 |
| [dev/REFACTOR_PLAN.md](dev/REFACTOR_PLAN.md) | 主循环重构的诊断与分阶段执行计划 | 📋 | 2026-10-10 |
| [dev/RUN_SIMULATION_EXTRACTION_PLAN.md](dev/RUN_SIMULATION_EXTRACTION_PLAN.md) | `run_simulation` 拆解计划 | 📋 | 2026-10-10 |
| [dev/P3_LAYERING_PLAN.md](dev/P3_LAYERING_PLAN.md) | 分层债务清零：把 `apps` 里的领域代码搬出去（12 条分五批） | 🚧 | 2026-11-28 |
| [ops/SERVER_DEPLOYMENT.md](ops/SERVER_DEPLOYMENT.md) | 服务器部署与自动部署 CLI | ✅ | 2026-11-04 |
| [integrations/API_TOKEN_INTEGRATION.md](integrations/API_TOKEN_INTEGRATION.md) | 外部 API 令牌接入 | ✅ | 2026-11-16 |
| [integrations/FOS_Integration.md](integrations/FOS_Integration.md) | FOS AI Scientist 接入 | ✅ | 2026-11-02 |
| [integrations/OPENCLAW_INTEGRATION.md](integrations/OPENCLAW_INTEGRATION.md) | OpenClaw Agent 接入 | ✅ | 2026-05-12 |
| [integrations/DISTRIBUTED_SOCIAL_MODE.md](integrations/DISTRIBUTED_SOCIAL_MODE.md) | 分布式多机 relay | ✅ | 2026-05-23 |

### `archive/` — 历史归档

一次性记录，不保证时效。保留是为了追溯决策，不作为当前依据。

| 文档 | 是什么 | 归档日期 |
| --- | --- | --- |
| [DEV_MAIN_MERGE_REVIEW_2026-10-07.md](archive/DEV_MAIN_MERGE_REVIEW_2026-10-07.md) | Dev → main 合并审查与发布说明 | 2026-10-07 |
| [MERGE_LATEST_DEV_REPORT_2026-09-04.md](archive/MERGE_LATEST_DEV_REPORT_2026-09-04.md) | Dev 合并报告 | 2026-09-04 |
| [PUBLIC_DEPLOYMENT_HANDOFF_2026-09-17.md](archive/PUBLIC_DEPLOYMENT_HANDOFF_2026-09-17.md) | 公网接入与验收交接 | 2026-09-17 |
| [TWIN_DEPLOYMENT_2026-09-16.md](archive/TWIN_DEPLOYMENT_2026-09-16.md) | 手机数字孪生部署与测试记录 | 2026-09-17 |
| [WEEKLY_REPORT_2026-09-06.md](archive/WEEKLY_REPORT_2026-09-06.md) | 项目周报 | 2026-09-17 |
| [PHASE4_AUDIT.md](archive/PHASE4_AUDIT.md) | Phase 4 健壮性审计 | 2026-05-24 |
| [REFACTOR_BASELINE.md](archive/REFACTOR_BASELINE.md) | 重构阶段 0 基线快照 | 2026-05-24 |
| [EXPERIMENTS_REPORT.md](archive/EXPERIMENTS_REPORT.md) | 仿真实验报告（2026-06-06 那一轮） | 2026-06-13 |
| [ideas.md](archive/ideas.md) | 研究方向头脑风暴 | 2026-05-16 |
| [TUTORIAL_v1.md](archive/TUTORIAL_v1.md) | 教程 v1（已被 [TUTORIAL.md](guides/TUTORIAL.md) 取代并并入） | 2026-09-26 |
| [session-notes/](archive/session-notes) | 四份根目录规划残留与会话笔记：个人发展与兴趣系统的一组 findings / progress / plan，以及一份本地运行记录 | 2026-07-04 |

---

## 维护约定

1. **新文档进分类目录**，不要平铺在 `docs/` 根。根目录只留 `FEATURES.md` / `features.toml` / `FEATURE_MAP.html` 这三份机器读文件。
2. **一次性记录（合并报告、审计快照、周报、交接单）写进 `archive/`**，并在文档里写清日期。
3. **状态写在文档开头**：在标题下第一行加一行 `> 类型 ｜ 状态 ｜ 更新日期`，状态用本索引的四个标记之一。
4. **改功能目录要同步跑测试**：`pytest tests/test_feature_registry.py`。
5. **改了本索引里的路径**，记得同步更新 `../README.md` 里的文档入口区。
6. **移动文档时**，用 `git mv` 并同步修正引用（md 内的相对链接、代码里的 `docs/...` 字符串）；改完跑一遍 `python scripts/check_doc_links.py` 查断链。
7. **本索引有英文孪生** `docs/README.en.md`。新增、移动或废止文档时，两边都要改。
