
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
// 文档面板：把仓库里的 Markdown 文档直接读出来渲染。
//
// 文档就是 docs/ 下那些 .md 文件本身，dashboard_server 已经把仓库根目录当静态
// 目录服务了，所以这里直接 fetch 原文，不需要新的 API，也不会出现「网页上的教程
// 和仓库里的教程各说各话」。
//
// 清单是手写的：docs/ 里混着重构计划、审计记录这类只对维护者有意义的文件，
// 全列出来只会淹没真正要看的教程。新增文档时在 DOCS 里加一行即可。
(function () {
  "use strict";

  /* i18n-exempt-start: this catalogue is metadata *about* the repository's
     Chinese documents. Titles carry an `en` twin and summaries an `en_summary`
     (both rendered by locale); the Chinese originals, the group identities and
     the search tags stay as written, because they name and match real
     Chinese-language files. */
  var DOCS = [
    {
      id: "cohort",
      path: "/docs/guides/COHORT_TUTORIAL.md",
      title: "按群体生成",
      en: "Generate from a group",
      group: "功能与玩法",
      summary: "一句话描述一个群体（职业、年龄段、地区），检索出带依据的特征分布，复核后按分布批量生成居民并追加进当前世界。",
      en_summary: "Describe a group in one line, research a distribution with its basis attached, then generate a batch of residents from it.",
      tags: ["按群体生成", "群体", "分布", "外卖员", "大学生", "cohort", "批量", "检索"],
    },
    {
      id: "cohort-en",
      path: "/docs/guides/COHORT_TUTORIAL.en.md",
      title: "Generate from a group",
      en: "Generate from a group",
      group: "功能与玩法",
      summary: "英文版：按群体生成。一句话描述一个群体，检索出带依据的特征分布，复核后按分布批量生成居民。",
      en_summary: "Describe a group in one line, research a distribution with its basis attached, then generate a batch of residents from it.",
      tags: ["english", "en", "cohort", "group", "按群体生成", "群体", "分布", "外卖员", "大学生"],
    },
    {
      id: "api-reference-en",
      path: "/docs/reference/API_REFERENCE.en.md",
      title: "API Reference",
      en: "API Reference",
      group: "开发与扩展",
      summary: "英文版：API Reference。Dashboard / Twin / Agent Relay / External Environment 全部 HTTP 端点、所有 CLI 子命令，以及把 GAWorld 嵌入自己脚本的 Python 入口。",
      en_summary: "Every HTTP endpoint on Dashboard / Twin / Agent Relay / External Environment, every CLI subcommand, and the Python entry points for embedding GAWorld in your own script.",
      tags: ["english", "en", "api", "http", "cli", "python", "embed", "嵌入", "接口"],
    },
    {
      id: "playground-en",
      path: "/docs/guides/PLAYGROUND_TUTORIAL.en.md",
      title: "Playground",
      en: "Playground",
      group: "专题教程",
      summary: "英文版：Playground。和居民玩一局：斗兽场按 benchmark 排座次并留存 Top-K，说服游戏在限定轮数内劝他改口，复问时答案真的变了才算赢。",
      en_summary: "Play a round against the residents: the Arena ranks them on a benchmark and keeps the top K, while Persuasion gives you a turn limit to change one resident's mind — only a real change on the re-ask counts as a win.",
      tags: ["english", "en", "playground", "arena", "persuasion", "game", "游戏场", "斗兽场", "说服", "对局"],
    },
    {
      id: "research-workbench-en",
      path: "/docs/guides/RESEARCH_WORKBENCH_TUTORIAL.en.md",
      title: "Research Workbench",
      en: "Research Workbench",
      group: "专题教程",
      summary: "英文版：Research Workbench。把研究想法或一篇论文变成能在 GAWorld 里执行的实验方案，编译成预注册协议，按种子跑平行世界，由代码判定每条假设。",
      en_summary: "Turn a research idea or a paper into an experiment GAWorld can run, compile it into a pre-registered protocol, run parallel worlds across seeds and let code judge each hypothesis.",
      tags: ["english", "en", "research", "研究工作台", "预注册", "论文", "hypothesis", "经济政策检验", "economic policy", "AI 社会科学家"],
    },
    {
      id: "city-en",
      path: "/docs/guides/CITY_TUTORIAL.en.md",
      title: "Cities",
      en: "Cities",
      group: "功能与玩法",
      summary: "英文版：Cities。给一个地名造一座城：配置城市地图、环境和居民，切换城市，准备离线路网并开启真实路线回放，也可以按国家管理城市并核对补贴。",
      en_summary: "Build a city, switch between residents and environments, prepare offline streets for real-route simulation and replay, and manage national transfer standards across cities.",
      tags: ["english", "en", "city", "城市", "地名", "osm", "造城", "迁入", "知识通道", "knowledge channel", "国家治理", "national transfer standards", "资料库", "RAG", "place library"],
    },
    {
      id: "tutorial-en",
      path: "/docs/guides/TUTORIAL.en.md",
      title: "Tutorial",
      en: "Tutorial",
      group: "快速上手",
      summary: "英文版：Tutorial。10 分钟跑通第一次仿真（前 3 节），往后是长时段快进与月/年尺度长跑、对照实验、群体模拟、外部系统、分析导出。",
      en_summary: "Get a first simulation running in ten minutes, then fast-forward and month/year-scale runs, controlled experiments, population simulation, external systems, analytics export.",
      tags: ["english", "en", "quickstart", "run", "ollama", "openai", "第一次", "手册", "快进", "fast-forward", "月", "年", "长跑", "对照", "analytics"],
    },
    {
      id: "parallel-worlds-en",
      path: "/docs/guides/PARALLEL_WORLDS_TUTORIAL.en.md",
      title: "Parallel Worlds",
      en: "Parallel Worlds",
      group: "专题教程",
      summary: "英文版：Parallel Worlds。同一批人换一件事：多分支反事实实验怎么设计、怎么读分叉图、为什么先跑安慰剂，以及效应估计、异质性与跨种子重复（研究工作台页签）。",
      en_summary: "Same people, one different event: designing multi-branch counterfactuals, reading the fork diagram, why to run a placebo first, and effect estimates, heterogeneity and seed replication (a research-workbench tab).",
      tags: ["english", "en", "parallel", "counterfactual", "平行世界", "对照", "反事实", "办公工具", "technology", "政务窗口", "civic window", "causal", "ATE", "因果推断"],
    },
    {
      id: "plugin-authoring-en",
      path: "/docs/dev/PLUGIN_AUTHORING.en.md",
      title: "Plugin Authoring",
      en: "Plugin Authoring",
      group: "开发与扩展",
      summary: "英文版：Plugin Authoring。写一个插件挂进微内核：钩子、注册、生命周期和最小示例。",
      en_summary: "Writing a plugin against the microkernel: hooks, registration, lifecycle, and a minimal example.",
      tags: ["english", "en", "plugin", "插件", "kernel", "扩展"],
    },
    {
      id: "external-systems-en",
      path: "/docs/guides/EXTERNAL_SYSTEMS_TUTORIAL.en.md",
      title: "External Systems",
      en: "External Systems",
      group: "专题教程",
      summary: "英文版：External Systems。接入外部平台/服务，让仿真和外面的系统互相影响。",
      en_summary: "Wiring in outside platforms and services so the simulation and the real systems affect each other.",
      tags: ["english", "en", "external", "外部系统", "接入"],
    },
    {
      id: "group-interview-en",
      path: "/docs/guides/GROUP_INTERVIEW_TUTORIAL.en.md",
      title: "Group Interview",
      en: "Group Interview",
      group: "专题教程",
      summary: "英文版：Group Interview。跨城市问一群智能体同一套问题：选择题/是非题会被统计，可附图片和网址，能连续追问，最后导出完整文档。",
      en_summary: "Ask one question set to many agents across cities: choice and yes-no answers are tallied, images and URLs can be attached, follow-up rounds keep continuity, and the whole thing exports as one document.",
      tags: ["english", "en", "interview", "survey", "采访", "访谈", "问卷", "统计", "多模态", "群体"],
    },
    {
      id: "group-simulation-en",
      path: "/docs/guides/GROUP_SIMULATION_TUTORIAL.en.md",
      title: "Group Simulation",
      en: "Group Simulation",
      group: "专题教程",
      summary: "英文版：Group Simulation。从个体扩到人群：人口构成、群体智能体、规模化跑法。",
      en_summary: "Scaling from individuals to a population: demographics, group agents, running at size.",
      tags: ["english", "en", "group", "population", "人口", "群体"],
    },
    {
      id: "docs-index",
      path: "/docs/README.md",
      title: "文档索引",
      en: "Docs Index",
      group: "快速上手",
      summary: "全部文档的唯一入口：按「我要做什么」找教程、设计、参考与历史归档。",
      en_summary: "The one entry point to every document: find the tutorial, design, reference or archive you need by what you want to do.",
      tags: ["索引", "目录", "index", "navigation"],
    },
    {
      id: "docs-index-en",
      path: "/docs/README.en.md",
      title: "Docs Index",
      en: "Docs Index",
      group: "快速上手",
      summary: "英文版：Docs Index。全部文档的唯一入口：按「我要做什么」找教程、设计、参考与历史归档。",
      en_summary: "The one entry point to every document: find the tutorial, design, reference or archive you need by what you want to do.",
      tags: ["english", "en", "索引", "目录", "index", "navigation"],
    },
    {
      id: "tutorial",
      path: "/docs/guides/TUTORIAL.md",
      title: "完整教程",
      en: "Tutorial",
      group: "快速上手",
      summary: "10 分钟跑通第一次仿真（前 3 节），往后是长时段快进与月/年尺度长跑、对照实验、群体模拟、外部系统、分析导出。",
      en_summary: "Get a first simulation running in ten minutes, then fast-forward and month/year-scale runs, controlled experiments, population simulation, external systems, analytics export.",
      tags: ["quickstart", "run", "ollama", "openai", "第一次", "手册", "快进", "fast-forward", "月", "年", "长跑", "对照", "analytics"],
    },
    {
      id: "readme",
      path: "/README.zh-CN.md",
      title: "项目简介",
      en: "README",
      group: "快速上手",
      summary: "GAWorld 是什么、能做什么实验、目录怎么组织。",
      en_summary: "What GAWorld is, what you can experiment on, how the tree is laid out.",
      tags: ["readme", "overview", "简介"],
    },
    {
      id: "features",
      path: "/docs/FEATURES.md",
      title: "功能特性总览",
      en: "Features",
      group: "功能与玩法",
      summary: "记忆、社交、经济、干预、地图……每个子系统一条，先扫这份再决定看哪篇。",
      en_summary: "Memory, social, economy, interventions, maps — one line per subsystem; skim this to decide what to read next.",
      tags: ["features", "功能", "总览"],
    },
    {
      id: "city",
      path: "/docs/guides/CITY_TUTORIAL.md",
      title: "城市教程",
      en: "Cities",
      group: "功能与玩法",
      summary: "给一个地名造一座城：配置城市地图、环境和居民，切换城市，准备离线路网并开启真实路线回放，也可以按国家管理城市并核对补贴。",
      en_summary: "Build a city, switch between residents and environments, prepare offline streets for real-route simulation and replay, and manage national transfer standards across cities.",
      tags: ["city", "城市", "地名", "osm", "造城", "迁入", "知识通道", "knowledge channel", "国家治理", "national transfer standards", "资料库", "RAG", "place library"],
    },
    {
      id: "map-modes",
      path: "/docs/design/MAP_MODES.md",
      title: "地图模式",
      en: "Map Modes",
      group: "功能与玩法",
      summary: "虚拟地图和真实城市地图的区别、各自需要什么数据。",
      en_summary: "How virtual and real city maps differ, and what data each one needs.",
      tags: ["map", "citymap", "地图", "虚拟", "真实"],
    },
    {
      id: "skill-system",
      path: "/docs/design/SKILL_SYSTEM.md",
      title: "Skill 系统",
      en: "Skill System",
      group: "功能与玩法",
      summary: "智能体的技能怎么定义、怎么练、怎么影响行为。",
      en_summary: "How agent skills are defined, practised, and how they shape behaviour.",
      tags: ["skill", "技能", "成长"],
    },
    {
      id: "public-media",
      path: "/docs/design/PUBLIC_MEDIA_DESIGN.md",
      title: "公共媒体",
      en: "Public Media",
      group: "功能与玩法",
      summary: "城市自己的新闻业：电视台、报纸、广播、网络媒体每天播报城市要闻，消息可以全员可见，可见性由媒体、居民与消息共同决定。",
      en_summary: "The city's own press: television, newspaper, radio and online outlets broadcast the day's city news, a message can reach everybody, and visibility is decided by the outlet, the resident and the message together.",
      tags: ["media", "媒体", "电视", "报纸", "广播", "新闻", "news", "outlet", "reach", "触达"],
    },
    {
      id: "real-work",
      path: "/docs/guides/REAL_WORK_USAGE.md",
      title: "真实工作执行",
      en: "Real Work",
      group: "功能与玩法",
      summary: "让智能体真的去执行工作任务（而不只是描述），怎么开、怎么看结果。",
      en_summary: "Having agents actually perform work rather than describe it — how to enable it and read the results.",
      tags: ["real work", "工作", "执行"],
    },
    {
      id: "group-simulation",
      path: "/docs/guides/GROUP_SIMULATION_TUTORIAL.md",
      title: "群体模拟教程",
      en: "Group Simulation",
      group: "专题教程",
      summary: "从个体扩到人群：人口构成、群体智能体、规模化跑法。",
      en_summary: "Scaling from individuals to a population: demographics, group agents, running at size.",
      tags: ["group", "population", "人口", "群体"],
    },
    {
      id: "group-interview",
      path: "/docs/guides/GROUP_INTERVIEW_TUTORIAL.md",
      title: "群体采访教程",
      en: "Group Interview",
      group: "专题教程",
      summary: "跨城市问一群智能体同一套问题：选择题/是非题会被统计，可附图片和网址，能连续追问，最后导出完整文档。",
      en_summary: "Ask one question set to many agents across cities: choice and yes-no answers are tallied, images and URLs can be attached, follow-up rounds keep continuity, and the whole thing exports as one document.",
      tags: ["interview", "survey", "采访", "访谈", "问卷", "统计", "多模态", "群体"],
    },
    {
      id: "social-network",
      path: "/docs/guides/SOCIAL_NETWORK_TUTORIAL.md",
      title: "社交网络教程",
      en: "Social Network",
      group: "专题教程",
      summary: "关系怎么建立和演化、社交网络图怎么导出和解读。",
      en_summary: "How relationships form and evolve, and how to export and read the social graph.",
      tags: ["social", "network", "关系", "社交"],
    },
    {
      id: "external-systems",
      path: "/docs/guides/EXTERNAL_SYSTEMS_TUTORIAL.md",
      title: "外部系统教程",
      en: "External Systems",
      group: "专题教程",
      summary: "接入外部平台/服务，让仿真和外面的系统互相影响。",
      en_summary: "Wiring in outside platforms and services so the simulation and the real systems affect each other.",
      tags: ["external", "外部系统", "接入"],
    },
    {
      id: "parallel-worlds",
      path: "/docs/guides/PARALLEL_WORLDS_TUTORIAL.md",
      title: "平行世界教程",
      en: "Parallel Worlds",
      group: "专题教程",
      summary: "同一批人换一件事：多分支反事实实验怎么设计、怎么读分叉图、为什么先跑安慰剂，以及效应估计、异质性与跨种子重复（研究工作台页签）。",
      en_summary: "Same people, one different event: designing multi-branch counterfactuals, reading the fork diagram, why to run a placebo first, and effect estimates, heterogeneity and seed replication (a research-workbench tab).",
      tags: ["parallel", "counterfactual", "平行世界", "对照", "反事实", "办公工具", "technology", "政务窗口", "civic window", "causal", "ATE", "因果推断"],
    },
    {
      id: "playground",
      path: "/docs/guides/PLAYGROUND_TUTORIAL.md",
      title: "游戏场教程",
      en: "Playground",
      group: "专题教程",
      summary: "和居民玩一局：斗兽场按 benchmark 排座次并留存 Top-K，说服游戏在限定轮数内劝他改口，复问时答案真的变了才算赢。",
      en_summary: "Play a round against the residents: the Arena ranks them on a benchmark and keeps the top K, while Persuasion gives you a turn limit to change one resident's mind — only a real change on the re-ask counts as a win.",
      tags: ["playground", "arena", "persuasion", "game", "游戏场", "斗兽场", "说服", "对局"],
    },
    {
      id: "research-workbench",
      path: "/docs/guides/RESEARCH_WORKBENCH_TUTORIAL.md",
      title: "研究工作台教程",
      en: "Research Workbench",
      group: "专题教程",
      summary: "把研究想法或一篇论文变成能在 GAWorld 里执行的实验方案，编译成预注册协议，按种子跑平行世界，由代码判定每条假设。",
      en_summary: "Turn a research idea or a paper into an experiment GAWorld can run, compile it into a pre-registered protocol, run parallel worlds across seeds and let code judge each hypothesis.",
      tags: ["research", "研究工作台", "预注册", "论文", "hypothesis", "经济政策检验", "economic policy", "AI 社会科学家"],
    },
    {
      id: "organization-intelligence",
      path: "/docs/guides/ORGANIZATION_INTELLIGENCE_TUTORIAL.md",
      title: "组织智能教程",
      en: "Organization Intelligence",
      group: "专题教程",
      summary: "冻结救援任务、人口与模型，对照组织档案保留、移除和全员更替，按请求审计并导出结果。",
      en_summary: "Freeze the rescue task, population and model, compare archive retention, removal and member turnover, and audit and export results.",
      tags: ["organization intelligence", "组织智能", "研究", "救援"],
    },
    {
      id: "organizations",
      path: "/docs/guides/ORGANIZATIONS_TUTORIAL.md",
      title: "持久组织教程",
      en: "Organizations",
      group: "专题教程",
      summary: "社区资助与企业招聘：稳定身份、负责人、版本化规则、有限账户与执行历史，默认关闭；规则对照报告与指标导出。",
      en_summary: "Community grants and company hiring: stable identities, leads, versioned rules, finite accounts and an execution history (off by default), plus rule-comparison reports and metric exports.",
      tags: ["organizations", "组织", "社区", "企业", "招聘", "资助"],
    },
    {
      id: "classic-experiments",
      path: "/docs/guides/CLASSIC_EXPERIMENTS.md",
      title: "经典实验库",
      en: "Classic Experiments",
      group: "专题教程",
      summary: "居民当被试：框架、锚定、独裁者 / 最后通牒、信任、公共品六个范式，每人答两个条件按人配对，只读方向，人类结果并排对照。",
      en_summary: "Residents as subjects: six textbook paradigms (framing, anchoring, dictator / ultimatum, trust, public goods), each resident answering both conditions, scored on the paired direction with human results alongside.",
      tags: ["experiment", "replication", "经典实验", "框架效应", "锚定", "博弈", "被试"],
    },
    {
      id: "openclaw",
      path: "/docs/integrations/OPENCLAW_INTEGRATION.md",
      title: "OpenClaw 接入",
      en: "OpenClaw",
      group: "专题教程",
      summary: "把 OpenClaw Agent 接进 GAWorld 社会模拟的使用说明。",
      en_summary: "Connecting an OpenClaw Agent to the GAWorld social simulation.",
      tags: ["openclaw", "integration", "接入"],
    },
    {
      id: "fos",
      path: "/docs/integrations/FOS_Integration.md",
      title: "FOS 集成指南",
      en: "FOS Integration",
      group: "专题教程",
      summary: "GAWorld 与 FOS 的数据交换与导出流程（英文）。",
      en_summary: "Data exchange and export between GAWorld and FOS.",
      tags: ["fos", "export", "integration"],
    },
    {
      id: "plugin-authoring",
      path: "/docs/dev/PLUGIN_AUTHORING.md",
      title: "插件作者指南",
      en: "Plugin Authoring",
      group: "开发与扩展",
      summary: "写一个插件挂进微内核：钩子、注册、生命周期和最小示例。",
      en_summary: "Writing a plugin against the microkernel: hooks, registration, lifecycle, and a minimal example.",
      tags: ["plugin", "插件", "kernel", "扩展"],
    },
    {
      id: "project-structure",
      path: "/docs/reference/PROJECT_STRUCTURE.md",
      title: "项目结构",
      en: "Project Structure",
      group: "开发与扩展",
      summary: "各个包各管什么、代码该往哪放。",
      en_summary: "What each package owns and where new code belongs.",
      tags: ["structure", "目录", "架构"],
    },
    {
      id: "contributing",
      path: "/AGENTS.md",
      title: "仓库约定",
      en: "Repository Guidelines",
      group: "开发与扩展",
      summary: "目录组织、命名、测试和提交约定：动手改代码前先看这份。",
      en_summary: "Layout, naming, testing and commit conventions — read this before changing code.",
      tags: ["contributing", "约定", "测试", "commit"],
    },
    {
      id: "test-cases",
      path: "/docs/dev/TEST_CASES.md",
      title: "测试用例设计",
      en: "Test Cases",
      group: "开发与扩展",
      summary: "两套测试：全功能详细测试（逐项功能的步骤、预期与对应 pytest）和约 30 秒的核心测试，以及怎么跑、当前基线和覆盖缺口。",
      en_summary: "Two suites: a detailed full-feature suite (steps, expected results and the matching pytest for every feature) and a ~30-second core suite, plus how to run them, the current baseline and coverage gaps.",
      tags: ["test", "pytest", "测试", "用例", "core", "suite"],
    },
    {
      id: "prose-quality",
      path: "/docs/dev/PROSE_QUALITY.md",
      title: "可读性工具",
      en: "Prose Quality",
      group: "开发与扩展",
      summary: "给文档和界面文案打分、去 AI 味、防止越改越像机器写的：一套脚本加一道 CI 门禁。",
      en_summary: "Score the docs and the interface copy, strip the machine-written habits, and keep them from coming back: three scripts and one CI gate.",
      tags: ["文档", "可读性", "去AI味", "CI", "writing", "readability"],
    },
    {
      id: "changelog",
      path: "/CHANGELOG.md",
      title: "更新日志",
      en: "Changelog",
      group: "开发与扩展",
      summary: "版本之间改了什么。",
      en_summary: "What changed between versions.",
      tags: ["changelog", "版本", "更新"],
    },
    {
      id: "hbe-p2",
      path: "/docs/dev/HBE_P2.md",
      title: "行为引擎：需求与模型选择",
      en: "Behavior Engine: Needs and Model Choices",
      group: "开发与扩展",
      summary: "需求动力学、规则优先选择、请求预算、恢复与响应重演；分别说明程序验收和真实模型证据。",
      en_summary: "Needs dynamics, rule-first choices, request budgets, recovery and recorded responses; separates program checks from real-model evidence.",
      tags: ["HBE", "行为", "需求", "模型", "恢复"],
    },
    {
      id: "hbe-results-en",
      path: "/docs/guides/HBE_RESULTS.en.md",
      title: "行为引擎结果指南（英文）",
      en: "Behavior Engine Results Guide (English)",
      group: "专题教程",
      summary: "从控制台或命令行运行离线示例并核对结果。",
      en_summary: "Start an offline run in the console or CLI and inspect its evidence.",
      tags: ["HBE", "English", "replay"],
    },
    {
      id: "hbe-results",
      path: "/docs/guides/HBE_RESULTS.md",
      title: "在控制台查看合成居民的行动与决策",
      en: "Inspect Synthetic Resident Actions and Decisions",
      group: "专题教程",
      summary: "启动离线示例，选择居民，对照意图、实际活动和执行结果。",
      en_summary: "Run the offline example, select a resident and compare decisions with the resulting activities.",
      tags: ["HBE", "行为", "回放", "决策", "replay"],
    },
    {
      id: "hbe-p4",
      path: "/docs/dev/HBE_P4.md",
      title: "行为引擎的时间日记校准与基准比较",
      en: "Behavior Engine Diary Calibration and Benchmarks",
      group: "开发与扩展",
      summary: "复现时间日记的家庭分组、参数校准、独立留出评估和五种子对照。",
      en_summary: "Reproduce household splits, parameter fitting, held-out evaluation and the five-seed comparison.",
      tags: ["HBE", "校准", "calibration", "benchmark", "时间日记"],
    },
    {
      id: "group-agent-design",
      path: "/docs/design/GROUP_AGENT_DESIGN.md",
      title: "Group Agent 设计",
      en: "Group Agent Design",
      group: "设计文档",
      summary: "群体智能体的建模思路与分阶段实施计划。",
      en_summary: "The modelling approach for group agents and the phased implementation plan.",
      tags: ["design", "group", "设计"],
    },
    {
      id: "school-system",
      path: "/docs/guides/SCHOOL_SYSTEM.md",
      title: "运行学校与大学",
      en: "Running Schools and Universities",
      group: "使用教程",
      summary: "配置校历、招生与带教名额，追踪学生到毕业和就业。",
      en_summary: "Configure intake and placement seats, then follow a cohort through graduation.",
      tags: ["教育", "大学", "学校", "education"],
    },
    {
      id: "school-system-en",
      path: "/docs/guides/SCHOOL_SYSTEM.en.md",
      title: "运行学校与大学（英文）",
      en: "Running Schools and Universities (English)",
      group: "使用教程",
      summary: "英文版学校与大学教程。",
      en_summary: "English edition of the school simulation tutorial.",
      tags: ["education", "school", "university"],
    },
    {
      id: "family-design",
      path: "/docs/design/FAMILY_DESIGN.md",
      title: "家庭系统设计",
      en: "Family / Household Design",
      group: "设计文档",
      summary: "婚姻状态怎么抽样、家庭怎么影响日程与账目、以及为什么这样接钩子。",
      en_summary: "How marital status is sampled, how households shape schedules and budgets, and why the hooks are wired this way.",
      tags: ["design", "family", "household", "家庭", "设计"],
    },
    {
      id: "social-network-design",
      path: "/docs/design/SOCIAL_NETWORK_DESIGN.md",
      title: "社交网络设计",
      en: "Social Network Design",
      group: "设计文档",
      summary: "关系模型、影响传播和存储结构的实施设计。",
      en_summary: "Implementation design for the relationship model, influence propagation and storage.",
      tags: ["design", "social", "设计"],
    },
    {
      id: "real-work-design",
      path: "/docs/design/REAL_WORK_DESIGN.md",
      title: "真实工作执行设计",
      en: "Real Work Design",
      group: "设计文档",
      summary: "工作任务如何被分解、执行和评估的实施设计。",
      en_summary: "Implementation design for how work is decomposed, executed and assessed.",
      tags: ["design", "real work", "设计"],
    },
    {
      id: "big-five-design",
      path: "/docs/proposals/2026-08-20-big-five-personality.md",
      title: "大五人格设计",
      en: "Big Five Personality Design",
      group: "设计文档",
      summary: "五维人格怎么从性格段落离线标定并冻结、规则/提示词/日记三条通道各改变什么、以及为什么运行期不漂移。",
      en_summary: "How the five dimensions are calibrated offline from the personality prose and frozen, what each of the rule/prompt/diary channels changes, and why nothing drifts at run time.",
      tags: ["design", "personality", "big five", "ocean", "人格", "设计"],
    },
    {
      id: "health-design",
      path: "/docs/proposals/2026-11-22-agent-health-model.md",
      title: "健康设计",
      en: "Health Design",
      group: "设计文档",
      summary: "身体与心理两条健康轴怎么随年龄、慢性病、压力与人生事件变化，又怎么反过来安排就医、买药、体检与请假。",
      en_summary: "How the two health axes move with age, chronic conditions, stress and life events, and how they in turn schedule clinic visits, medication, checkups and sick leave.",
      tags: ["design", "health", "健康", "设计"],
    },
    {
      id: "moral-design",
      path: "/docs/proposals/2026-11-22-agent-dark-side.md",
      title: "道德取向设计（阴暗面）",
      en: "Moral Character Design",
      group: "设计文档",
      summary: "怎么让居民具备人性阴暗面：黑暗三角与共同体导向作为独立人格轴，两项利他/利己权衡分量、道德信用的许可与自我调节效应、曝光后声誉沿社交图传播（目击者与传闻各扣一份信任），以及为什么动作库必须先变宽。",
      en_summary: "How residents get a dark side: the Dark Triad and communal orientation as axes orthogonal to Big Five, two prosocial/exploitative trade-off terms, moral credit and its licensing and self-regulatory effects, the reputation a caught act costs as the news travels the social graph (witnesses and hearsay each costing trust), and why the action repertoire has to be widened first.",
      tags: ["design", "moral", "dark side", "道德", "设计"],
    },
    {
      id: "resident-lifecycle-design",
      path: "/docs/design/RESIDENT_LIFECYCLE.md",
      title: "居民生命周期设计",
      en: "Resident Lifecycle Design",
      group: "设计文档",
      summary: "启用出生登记，按居民 ID 查看成长、健康与离世记录。",
      en_summary: "Enable birth registration and follow a resident’s age, health and death record by ID.",
      tags: ["design", "lifecycle", "family", "出生", "健康"],
    },
    {
      id: "city-legal-design",
      path: "/docs/design/LEGAL_SYSTEM.md",
      title: "城市法律系统设计",
      en: "City Legal System Design",
      group: "设计文档",
      summary: "待评审方案。跟随一笔欠薪从工资通知、协商、申请、复核到实际到账，并比较维权入口对求助和窗口排队的影响。",
      en_summary: "Proposed design for wage claims, review and repayment, with an experiment on how access to filing affects help-seeking and queues.",
      tags: ["design", "legal", "wages", "法律", "欠薪", "维权"],
    },
    {
      id: "public-sector-v2-design",
      path: "/docs/proposals/2026-12-01-public-sector-v2.md",
      title: "政府模块 v2 设计",
      en: "Government Module v2 Design",
      group: "设计文档",
      summary: "把公共部门从「改写经济规则的旋钮」升级成「有预算、有机构、能被居民问责的治理主体」：处室执行度带来的政策打折、承诺继承与违约、预算账本与赤字策略、居民支持度与信任的双轨产生、内生选举，以及复用地图 POI 的公共服务实体。",
      en_summary: "Turning the public sector from a knob that rewrites economic rules into a governing actor with a budget, institutions and accountability: ministry capacity discounting policies, inherited commitments and breaches, a fiscal ledger with deficit policy, residents' support and trust produced two ways, endogenous elections, and public-service entities that reuse the map's POIs.",
      tags: ["design", "government", "public sector", "fiscal", "election", "政府", "设计"],
    },
    {
      id: "api-reference",
      path: "/docs/reference/API_REFERENCE.md",
      title: "API 参考",
      en: "API Reference",
      group: "开发与扩展",
      summary: "Dashboard / Twin / Agent Relay / External Environment 全部 HTTP 端点、所有 CLI 子命令，以及把 GAWorld 嵌入自己脚本的 Python 入口。",
      en_summary: "Every HTTP endpoint on Dashboard / Twin / Agent Relay / External Environment, every CLI subcommand, and the Python entry points for embedding GAWorld in your own script.",
      tags: ["api", "http", "cli", "python", "embed", "嵌入", "接口"],
    },
  ];
  /* i18n-exempt-end */

  /* i18n-exempt-start: the group name doubles as the grouping identity in
     `doc.group`, so it has to stay a literal on both sides of this map;
     groupLabel() is what turns it into display text. */
  var GROUPS = ["快速上手", "功能与玩法", "专题教程", "开发与扩展", "设计文档"];
  var GROUP_KEYS = {
    "快速上手": "docs.group_quickstart",
    "功能与玩法": "docs.group_features",
    "专题教程": "docs.group_topics",
    "开发与扩展": "docs.group_dev",
    "设计文档": "docs.group_design",
  };
  /* i18n-exempt-end */

  function groupLabel(group) {
    var key = GROUP_KEYS[group];
    return key ? __(key) : group;
  }

  /* Summaries live beside the entry they describe, matching the title/en pair
     the catalogue already uses, rather than being scattered into the locale
     files — they are metadata about a document, not interface chrome. */
  function summaryOf(doc) {
    var english = typeof getLocale === "function" && getLocale() === "en";
    return (english && doc.en_summary) || doc.summary;
  }

  var byId = {};
  var byPath = {};
  DOCS.forEach(function (doc) {
    byId[doc.id] = doc;
    byPath[doc.path] = doc;
  });

  var sideEl = document.getElementById("docSide");
  var articleEl = document.getElementById("docArticle");
  var tocEl = document.getElementById("docToc");
  var metaEl = document.getElementById("docTopMeta");
  var searchEl = document.getElementById("docSearch");
  var hintEl = document.getElementById("docSearchHint");

  var cache = {};        // id -> Markdown 原文
  var current = null;    // 当前文档
  var headings = [];     // 当前文档的大纲
  var query = "";
  var fullTextReady = false;
  var fullTextLoading = false;

  // ------------------------------------------------------------ 链接改写

  function joinPath(basePath, href) {
    if (href.charAt(0) === "/") return href;
    var parts = basePath.split("/");
    parts.pop();
    href.split("/").forEach(function (segment) {
      if (!segment || segment === ".") return;
      if (segment === "..") parts.pop();
      else parts.push(segment);
    });
    return parts.join("/");
  }

  // 文档之间互相引用得留在面板里；指向仓库其它文件的相对链接则交给静态服务，
  // 这样 `gaworld/kernel/bus.py` 这种引用点开就能看到源码。
  function makeResolver(doc) {
    return function (href) {
      if (!href) return href;
      if (/^(https?:|mailto:)/i.test(href)) return href;
      if (href.charAt(0) === "#") return "#" + doc.id + "/" + href.slice(1);

      var hash = "";
      var hashAt = href.indexOf("#");
      if (hashAt >= 0) {
        hash = href.slice(hashAt + 1);
        href = href.slice(0, hashAt);
      }
      var abs = joinPath(doc.path, href);
      var target = byPath[abs];
      if (target) return "#" + target.id + (hash ? "/" + hash : "");
      return abs + (hash ? "#" + hash : "");
    };
  }

  // ------------------------------------------------------------ 搜索

  // highlight / escapeHtml / tokensOf / snippetOf 都是无副作用的纯函数，
  // 写在 highlight.js 里：浏览器走 globalThis.GAWorldHighlight，Node 测试走
  // require()。这里只保留 wrap，用一致 API 接管三处调用。
  var H = (typeof window !== "undefined" && window.GAWorldHighlight) || {};
  function highlight(text, needle, opts) { return H.highlight(text, needle, opts); }
  function snippetOf(text, needle) { return H.snippetOf(text, needle); }

  /* Replace every <mark class="doc-mark"> in the article body with its text
     content, leaving the surrounding text nodes intact. Cheap (no Markdown
     re-parse) and safe even when marks sit inside headings or list items. */
  function clearMarks() {
    var body = articleEl.querySelector(".doc-body");
    if (!body) return;
    var marks = body.querySelectorAll("mark.doc-mark");
    Array.prototype.forEach.call(marks, function (mark) {
      var parent = mark.parentNode;
      if (!parent) return;
      // Splice the mark back out as a plain text node; multiple sibling marks
      // become one text node each, preserving the original whitespace.
      while (mark.firstChild) {
        parent.insertBefore(mark.firstChild, mark);
      }
      parent.removeChild(mark);
    });
  }

  /* Walk the rendered article body and mark every occurrence of any token in
     `query` with <mark class="doc-mark">. Done in place over text nodes so we
     don't re-parse Markdown (which would lose anchors and strip markup).
     Returns the slug (id attribute) of the first block-level element that
     contains at least one mark, so the caller can scroll the user there.

     Code blocks and inline code are excluded: a hit inside `\`fast-forward\``
     would just decorate a token the reader has mentally marked as "literal",
     and dark-background code on the dark background wouldn't carry the green
     highlight cleanly anyway. */
  function highlightArticle() {
    // Strip any marks left over from a previous search before drawing new ones;
    // otherwise a sequence of searches would leave <mark> inside <mark> and
    // double-count hits when the user widens their query.
    clearMarks();
    var tokens = H.tokensOf(query).filter(function (t) { return t.length >= 2; });
    if (!tokens.length) return "";
    var pattern = tokens
      .map(function (t) { return t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); })
      .join("|");
    var re = new RegExp("(" + pattern + ")", "gi");
    var body = articleEl.querySelector(".doc-body");
    if (!body) return "";

    var firstHitId = "";
    var walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT, {
      acceptNode: function (node) {
        // Skip empty text, whitespace-only text, and any text inside <code> /
        // <pre> / <script> — those are literal contexts.
        if (!node.nodeValue || !/\S/.test(node.nodeValue)) {
          return NodeFilter.FILTER_REJECT;
        }
        var p = node.parentNode;
        while (p && p !== body) {
          var tag = p.nodeName;
          if (tag === "CODE" || tag === "PRE" || tag === "SCRIPT" || tag === "STYLE") {
            return NodeFilter.FILTER_REJECT;
          }
          p = p.parentNode;
        }
        return NodeFilter.FILTER_ACCEPT;
      },
    });

    var textNodeList = [];
    var n;
    while ((n = walker.nextNode())) textNodeList.push(n);

    textNodeList.forEach(function (textNode) {
      var value = textNode.nodeValue;
      if (!re.test(value)) {
        re.lastIndex = 0;
        return;
      }
      re.lastIndex = 0;
      var container = document.createDocumentFragment();
      var lastIndex = 0;
      var match;
      while ((match = re.exec(value)) !== null) {
        var before = value.slice(lastIndex, match.index);
        if (before) container.appendChild(document.createTextNode(before));
        var mark = document.createElement("mark");
        mark.className = "doc-mark";
        mark.textContent = match[0];
        container.appendChild(mark);
        lastIndex = match.index + match[0].length;
        if (!firstHitId) {
          // Walk up to the closest block-level ancestor that has an id, so the
          // scroll target lines up with a heading rather than the middle of a
          // paragraph (which has no id of its own).
          var block = textNode.parentNode;
          while (block && block !== body) {
            if (block.id) { break; }
            block = block.parentNode;
          }
          if (block && block.id) firstHitId = block.id;
        }
      }
      var tail = value.slice(lastIndex);
      if (tail) container.appendChild(document.createTextNode(tail));
      textNode.parentNode.replaceChild(container, textNode);
    });

    return firstHitId;
  }

  function matchDoc(doc, needle) {
    var haystack = [doc.title, doc.en, doc.summary, doc.en_summary || "", doc.group, doc.tags.join(" ")]
      .join(" ")
      .toLowerCase();
    if (haystack.indexOf(needle) >= 0) return { doc: doc, snippet: "" };
    var text = cache[doc.id];
    if (text && text.toLowerCase().indexOf(needle) >= 0) {
      return { doc: doc, snippet: snippetOf(text, needle) };
    }
    return null;
  }

  function visibleDocs() {
    if (!query) return DOCS.map(function (doc) { return { doc: doc, snippet: "" }; });
    var needle = query.toLowerCase();
    var hits = [];
    DOCS.forEach(function (doc) {
      var hit = matchDoc(doc, needle);
      if (hit) hits.push(hit);
    });
    return hits;
  }

  // 正文搜索需要全部原文，但开面板时没必要都拉下来：第一次真正搜索时再补齐。
  function ensureFullText() {
    if (fullTextReady || fullTextLoading) return;
    fullTextLoading = true;
    Promise.all(DOCS.map(function (doc) {
      return fetchDoc(doc).catch(function () { return ""; });
    })).then(function () {
      fullTextReady = true;
      fullTextLoading = false;
      renderSide();
    });
  }

  // ------------------------------------------------------------ 读取

  function fetchDoc(doc) {
    if (cache[doc.id] != null) return Promise.resolve(cache[doc.id]);
    return fetch(doc.path).then(function (response) {
      if (!response.ok) throw new Error(doc.path + " → HTTP " + response.status);
      return response.text();
    }).then(function (text) {
      cache[doc.id] = text;
      return text;
    });
  }

  // ------------------------------------------------------------ 渲染

  function renderMeta() {
    metaEl.innerHTML = gwHTML("");
    var chip = document.createElement("span");
    chip.className = "doc-chip";
    chip.innerHTML = gwHTML(__f("docs.count", { count: DOCS.length }));
    metaEl.appendChild(chip);
    var source = document.createElement("span");
    source.className = "doc-chip";
    source.textContent = __("docs.source_chip");
    metaEl.appendChild(source);
  }

  function renderSide() {
    var hits = visibleDocs();
    var shown = {};
    hits.forEach(function (hit) { shown[hit.doc.id] = hit.snippet; });

    sideEl.innerHTML = gwHTML("");
    GROUPS.forEach(function (group) {
      var docs = DOCS.filter(function (doc) {
        return doc.group === group && Object.prototype.hasOwnProperty.call(shown, doc.id);
      });
      if (!docs.length) return;

      var section = document.createElement("div");
      section.className = "doc-group";
      var title = document.createElement("h2");
      title.textContent = groupLabel(group);
      section.appendChild(title);

      docs.forEach(function (doc) {
        var item = document.createElement("a");
        item.className = "doc-item" + (current && current.id === doc.id ? " is-active" : "");
        item.href = gwURL("#" + doc.id);
        // Highlight query matches in the title and English subtitle too; users
        // typing a Chinese keyword get the Chinese title highlighted, an English
        // keyword the subtitle. textContent is built from already-trusted DOCS
        // metadata, but we run the strings through escapeHtml() so the
        // highlight machinery's escaping is the only path into innerHTML.
        item.innerHTML = gwHTML("<strong>" + highlight(doc.title, query)
          + "</strong><em>" + highlight(doc.en, query) + "</em>");
        var note = document.createElement("span");
        note.className = "doc-item-note";
        // Prefer the matched snippet from the body when one was captured; fall
        // back to the static summary otherwise. Both are run through
        // highlight() so a keyword in the summary also shows up.
        var noteText = shown[doc.id] || summaryOf(doc);
        note.innerHTML = gwHTML(highlight(noteText, query));
        item.appendChild(note);
        section.appendChild(item);
      });
      sideEl.appendChild(section);
    });

    if (!hits.length) {
      var empty = document.createElement("p");
      empty.className = "doc-empty";
      empty.textContent = __(fullTextReady ? "docs.no_match" : "docs.searching");
      sideEl.appendChild(empty);
    }

    if (!query) {
      hintEl.textContent = "";
    } else if (!fullTextReady) {
      hintEl.textContent = __("docs.loading_bodies");
    } else {
      hintEl.textContent = __f("docs.match_count", { count: hits.length });
    }
  }

  function renderToc() {
    tocEl.innerHTML = gwHTML("");
    var items = headings.filter(function (item) {
      return item.level >= 2 && item.level <= 3;
    });
    if (!items.length) return;

    var title = document.createElement("h2");
    title.textContent = __("docs.outline");
    tocEl.appendChild(title);
    items.forEach(function (item) {
      var link = document.createElement("a");
      link.className = "doc-tocitem level-" + item.level;
      link.href = gwURL("#" + current.id + "/" + item.slug);
      link.textContent = item.text;
      link.dataset.slug = item.slug;
      tocEl.appendChild(link);
    });
  }

  function markTocActive() {
    var links = tocEl.querySelectorAll(".doc-tocitem");
    if (!links.length) return;
    var activeSlug = "";
    for (var i = 0; i < headings.length; i++) {
      var node = document.getElementById(headings[i].slug);
      if (node && node.getBoundingClientRect().top <= 90) activeSlug = headings[i].slug;
    }
    Array.prototype.forEach.call(links, function (link) {
      link.classList.toggle("is-active", link.dataset.slug === activeSlug);
    });
  }

  function scrollToSlug(slug) {
    if (!slug) {
      window.scrollTo(0, 0);
      return;
    }
    var node = document.getElementById(slug);
    if (node) node.scrollIntoView({ block: "start" });
    markTocActive();
  }

  function renderDoc(doc, slug) {
    current = doc;
    document.title = __f("docs.doc_title", { title: doc.title });
    articleEl.innerHTML = gwHTML('<p class="doc-loading">' + __f("docs.loading_doc", { path: doc.path }) + "</p>");
    renderSide();

    fetchDoc(doc).then(function (text) {
      if (current !== doc) return; // 用户已经切走了
      var result = window.GAWorldMarkdown.render(text, { resolveLink: makeResolver(doc) });
      headings = result.headings;
      articleEl.innerHTML =
        gwHTML('<header class="doc-head">'
        + '<p class="doc-kicker">' + groupLabel(doc.group) + " · " + doc.en + "</p>"
        + "<h1>" + doc.title + "</h1>"
        + '<p class="doc-source">' + __("docs.source_file") + ' <a href="' + doc.path + '" target="_blank" rel="noopener">'
        + doc.path + "</a></p>"
        + "</header>"
        + '<div class="doc-body">' + result.html + "</div>");
      var firstHitId = highlightArticle();
      renderToc();
      // A direct #id/anchor in the URL wins over a search hit, but if the user
      // opened this document via search we jump to the first matching block so
      // they can see where the term appeared. After that, the scroll listener
      // keeps the active section in the TOC.
      scrollToSlug(slug || firstHitId);
    }).catch(function (error) {
      if (current !== doc) return;
      headings = [];
      renderToc();
      articleEl.innerHTML =
        gwHTML('<p class="doc-error">'
        + __f("docs.read_failed", { path: doc.path, error: error.message })
        + "</p>");
    });
  }

  // ------------------------------------------------------------ 路由

  function route() {
    var raw = (location.hash || "").replace(/^#/, "");
    // 中文锚点在 location.hash 里是百分号编码的，不解码就对不上标题的 id。
    try {
      raw = decodeURIComponent(raw);
    } catch (error) {
      /* 非法转义序列：按原样用 */
    }
    var slash = raw.indexOf("/");
    var id = slash >= 0 ? raw.slice(0, slash) : raw;
    var slug = slash >= 0 ? raw.slice(slash + 1) : "";
    var doc = byId[id] || DOCS[0];

    if (current && current.id === doc.id) {
      scrollToSlug(slug); // 同一篇里跳锚点，不重新渲染
      return;
    }
    renderDoc(doc, slug);
  }

  searchEl.addEventListener("input", function () {
    query = searchEl.value.trim();
    if (query.length >= 2) ensureFullText();
    renderSide();
  });

  window.addEventListener("hashchange", route);
  window.addEventListener("scroll", markTocActive, { passive: true });

  /* Redraw on a language switch: the chrome, the group headings and the
     summaries all come from JS, and the first paint can land before the locale
     file does. route() re-renders the open document too, so its kicker and
     source line follow. */
  document.addEventListener("locale-changed", function () {
    renderMeta();
    // route() short-circuits when the same document is already open, so clear
    // `current` to make it redraw the article, its kicker and the sidebar.
    current = null;
    route();
  });

  renderMeta();
  route();
}());
