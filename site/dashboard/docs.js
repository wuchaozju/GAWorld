
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
// 文档面板：把仓库里的 Markdown 文档直接读出来渲染。
//
// 文档就是 docs/ 下那些 .md 文件本身，dashboard_server 已经提供这些静态
// 文件，所以这里直接 fetch 原文，不需要新的 API，也不会出现「网页上的教程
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
      summary: "英文版：Playground。18 款游戏的规则和计分。无需模型就能玩同桌计划、夜市掌柜和信任合伙人。",
      en_summary: "Rules and scoring for 18 games. Play Table for Six, Night Market or Trust Partners without a model.",
      tags: ["english", "en", "playground", "arena", "persuasion", "game", "游戏场", "斗兽场", "说服", "对局", "即开即玩", "同桌计划", "夜市掌柜", "信任合伙人"],
    },
    {
      id: "research-workbench-en",
      path: "/docs/guides/RESEARCH_WORKBENCH_TUTORIAL.en.md",
      title: "Research Workbench",
      en: "Research Workbench",
      group: "专题教程",
      summary: "英文版。把想法或论文转成预注册协议，按种子运行平行世界，查看假设判定。研究完成后可生成论文粗稿、查看评审并下载 Markdown。",
      en_summary: "Turn an idea or paper into a preregistered study, run parallel worlds across seeds and check hypothesis verdicts. Generate a paper draft, read the review and download Markdown.",
      tags: ["english", "en", "research", "研究工作台", "预注册", "论文", "hypothesis", "经济政策检验", "economic policy", "AI 社会科学家", "组织智能与治理", "多智能体治理", "multi-agent governance", "information cascades", "free riding", "rule library", "groupthink", "Goodhart", "transactive memory", "correlation neglect"],
    },
    {
      id: "organization-intelligence-en",
      path: "/docs/guides/ORGANIZATION_INTELLIGENCE_TUTORIAL.en.md",
      title: "Organizational Intelligence and Governance",
      en: "Organizational Intelligence and Governance",
      group: "专题教程",
      summary: "英文版。检验协作制度，比较模拟居民团队，保存组织方式并用于合作任务。",
      en_summary: "Test a rule, compare resident teams and save the reviewed method for Cooperation.",
      tags: ["english", "en", "organizational intelligence", "organization intelligence", "multi-agent governance", "rule library", "cooperation", "organization comparison", "team handover"],
    },
    {
      id: "city-en",
      path: "/docs/guides/CITY_TUTORIAL.en.md",
      title: "Cities",
      en: "Cities",
      group: "功能与玩法",
      summary: "英文版：Cities。从地名或草图建城，设计人口结构，核对样本并追加居民。还可设置真实路线回放、管理城市归属和核对补贴。",
      en_summary: "Build a city, design a population, review and add residents, prepare real routes for replay and manage national benefits.",
      tags: ["english", "en", "city", "城市", "地名", "城市与人口", "人口与群体", "population", "osm", "造城", "迁入", "知识通道", "knowledge channel", "国家治理", "national transfer standards", "资料库", "RAG", "place library"],
    },
    {
      id: "tutorial-en",
      path: "/docs/guides/TUTORIAL.en.md",
      title: "Tutorial",
      en: "Tutorial",
      group: "快速上手",
      summary: "英文版：Tutorial。先用 50 位居民试跑一天，无需密钥。再配置模型，查看个人行动、快进和结果文件。",
      en_summary: "Try a day with 50 residents without an API key. Then configure a model and inspect individual actions, fast-forward runs and output files.",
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
      summary: "英文版。查看货币、环境与服务，安排政府换届，核对政策执行、财政与民意。",
      en_summary: "Monitor money, the environment and services. Schedule government changes and review policy implementation, finances and public opinion.",
      tags: ["english", "en", "external", "外部系统", "接入", "政府与政策", "公共部门", "换届", "选举", "government", "public sector", "elections"],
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
      summary: "英文版：Group Simulation。设置人口构成与模拟天数，运行无需模型的群体示例。",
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
      summary: "先用 50 位居民试跑一天，无需密钥。再配置模型，查看个人行动、快进和结果文件。",
      en_summary: "Try a day with 50 residents without an API key. Then configure a model and inspect individual actions, fast-forward runs and output files.",
      tags: ["quickstart", "run", "ollama", "openai", "第一次", "手册", "快进", "fast-forward", "月", "年", "长跑", "对照", "analytics", "--no-llm", "免密钥", "试跑", "安装", "快速上手"],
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
      summary: "从地名或草图建城，设计人口结构，核对样本并追加居民。还可设置真实路线回放、管理城市归属和核对补贴。",
      en_summary: "Build a city, design a population, review and add residents, prepare real routes for replay and manage national benefits.",
      tags: ["city", "城市", "地名", "城市与人口", "人口与群体", "population", "osm", "造城", "迁入", "知识通道", "knowledge channel", "国家治理", "national transfer standards", "资料库", "RAG", "place library"],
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
      summary: "从组织页编写电视新闻、查看收视记录，了解城市要闻如何通过不同媒体触达居民。",
      en_summary: "Publish news from Organizations, check viewing records and see how local media reach residents.",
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
      summary: "设置人口构成与模拟天数，运行无需模型的群体示例。",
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
      summary: "查看货币、环境与服务，安排政府换届，核对政策执行、财政与民意。",
      en_summary: "Monitor money, the environment and services. Schedule government changes and review policy implementation, finances and public opinion.",
      tags: ["external", "外部系统", "接入", "政府与政策", "公共部门", "换届", "选举", "government", "public sector", "elections"],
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
      summary: "18 款游戏的规则和计分。无需模型就能玩同桌计划、夜市掌柜和信任合伙人。",
      en_summary: "Rules and scoring for 18 games. Play Table for Six, Night Market or Trust Partners without a model.",
      tags: ["playground", "arena", "persuasion", "game", "游戏场", "斗兽场", "说服", "对局", "即开即玩", "同桌计划", "夜市掌柜", "信任合伙人"],
    },
    {
      id: "research-workbench",
      path: "/docs/guides/RESEARCH_WORKBENCH_TUTORIAL.md",
      title: "研究工作台教程",
      en: "Research Workbench",
      group: "专题教程",
      summary: "把想法或论文转成预注册协议，按种子运行平行世界，查看假设判定。研究完成后可生成论文粗稿、查看评审并下载 Markdown。",
      en_summary: "Turn an idea or paper into a preregistered study, run parallel worlds across seeds and check hypothesis verdicts. Generate a paper draft, read the review and download Markdown.",
      tags: ["research", "研究工作台", "预注册", "论文", "hypothesis", "经济政策检验", "economic policy", "AI 社会科学家", "组织智能与治理", "多智能体治理", "multi-agent governance", "协调失灵", "公地悲剧", "规则膨胀", "信息级联", "搭便车", "制度库", "相关性忽视", "交互记忆", "古德哈特", "群体迷思"],
    },
    {
      id: "organization-intelligence",
      path: "/docs/guides/ORGANIZATION_INTELLIGENCE_TUTORIAL.md",
      title: "组织智能与治理教程",
      en: "Organizational Intelligence and Governance",
      group: "专题教程",
      summary: "从制度实验、论文或草稿设计组织，用同一批模拟居民比较规则和代价，再把选定的做法用于合作任务。",
      en_summary: "Start from a rule experiment, paper or draft. Compare methods and costs with the same residents, then reuse a method in Cooperation.",
      tags: ["组织智能", "多智能体治理", "制度实验", "制度库", "规则文本", "组织对照", "合作任务", "团队换人", "救援", "organization intelligence", "organizational intelligence", "multi-agent governance", "rule library"],
    },
    {
      id: "organizations",
      path: "/docs/guides/ORGANIZATIONS_TUTORIAL.md",
      title: "持久组织教程",
      en: "Organizations",
      group: "专题教程",
      summary: "在组织页管理社区与企业、办理大学学籍、发布电视新闻并查看处理结果。",
      en_summary: "Manage communities and businesses, review university enrollment and broadcast TV news from Organizations.",
      tags: ["organizations", "组织", "社区", "企业", "招聘", "资助", "大学", "电视台", "university", "TV"],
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
      group: "专题教程",
      summary: "从组织页办理大学学籍，配置校历和培养名额，追踪各届学生的毕业与就业情况。",
      en_summary: "Use the registrar in Organizations and track cohorts through graduation and employment.",
      tags: ["教育", "大学", "学校", "education"],
    },
    {
      id: "school-system-en",
      path: "/docs/guides/SCHOOL_SYSTEM.en.md",
      title: "运行学校与大学（英文）",
      en: "Running Schools and Universities (English)",
      group: "专题教程",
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
    {
      id: "project-guide",
      path: "/docs/guides/PROJECT_GUIDE.zh-CN.md",
      title: "使用指南",
      en: "Project guide",
      group: "快速上手",
      summary: "按步骤了解居民、环境、运行方式和分析结果。",
      en_summary: "Explore residents, environments, runs and analysis.",
      tags: ["使用指南", "项目", "guide"],
    },
    {
      id: "project-guide-en",
      path: "/docs/guides/PROJECT_GUIDE.en.md",
      title: "Project guide",
      en: "Project guide",
      group: "快速上手",
      summary: "使用指南的英文版。",
      en_summary: "Explore residents, environments, runs and analysis.",
      tags: ["guide", "overview"],
    },
    {
      id: "models",
      path: "/docs/reference/MODEL_PROVIDERS.md",
      title: "模型与 API 密钥",
      en: "Models and API keys",
      group: "快速上手",
      summary: "选择模型、设置个人密钥，了解管理员配置的作用。",
      en_summary: "Choose a model and configure a personal API key.",
      tags: ["模型", "provider", "API key", "设置", "LLM"],
    },
    {
      id: "bulk-import",
      path: "/docs/guides/BULK_IMPORT_TUTORIAL.md",
      title: "批量导入居民",
      en: "Import residents",
      group: "功能与玩法",
      summary: "映射表格列名、检查重复记录，把居民导入城市。",
      en_summary: "Map columns and check records before importing residents.",
      tags: ["导入", "csv", "批量", "import"],
    },
    {
      id: "persona",
      path: "/docs/guides/PERSONA_DISTILL_TUTORIAL.md",
      title: "真人蒸馏",
      en: "Persona distillation",
      group: "功能与玩法",
      summary: "从公开资料整理人物画像，核对来源后创建模拟居民。",
      en_summary: "Review a sourced portrait before creating a resident.",
      tags: ["蒸馏", "画像", "persona", "人物", "studio"],
    },
    {
      id: "games-overview",
      path: "/docs/guides/GAMES_OVERVIEW.md",
      title: "游戏场一览",
      en: "Games overview",
      group: "专题教程",
      summary: "按研究问题选择游戏，查看各自的流程和结果。",
      en_summary: "Choose a game by question, flow and outputs.",
      tags: ["游戏", "game", "玩法"],
    },
    {
      id: "deployment",
      path: "/docs/ops/SERVER_DEPLOYMENT.md",
      title: "服务器部署",
      en: "Server deployment",
      group: "开发与扩展",
      summary: "部署控制台，管理账号、邀请码与访问权限。",
      en_summary: "Deploy the console and manage accounts, invitations and access.",
      tags: ["部署", "accounts", "服务器", "邀请码", "权限"],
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

  // Editions keep their original deep links. The shelf shows one entry per topic.
  const byId = new Map(DOCS.map(doc => [doc.id, doc]));
  const byPath = new Map(DOCS.map(doc => [doc.path, doc]));
  const topics = DOCS.filter(doc => !doc.id.endsWith("-en"));
  const english = () => getLocale() === "en";
  const baseId = doc => doc.id.replace(/-en$/, "");
  const edition = id => (english() && byId.get(id + "-en")) || byId.get(id);
  const titleOf = doc => english() ? doc.en : doc.title;
  const summaryOf = doc => english() ? doc.en_summary : doc.summary;
  const H = window.GAWorldHighlight;
  const escape = H.escapeHtml;
  const el = id => document.getElementById(id);
  const side = el("docSide");
  const toc = el("docToc");
  const main = el("docMain");
  const article = el("docArticle");
  const search = el("docSearch");
  const results = el("docResults");
  const popup = el("docPopup");
  const outline = el("docOutline");
  const menu = el("docMenu");
  const cache = new Map();
  const pending = new Map();
  let current = null;
  let outlineLinks = [];
  let activeLink = null;
  let revision = 0;

  const paths = {
    home: "M3 10 12 3l9 7v10H15v-7H9v7H3Z",
    book: "M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5Q17 3 12 6v14",
    layers: "m12 3 10 5-10 5L2 8Zm-10 9 10 5 10-5M2 16l10 5 10-5",
    city: "M2 21h20M4 21V8h6v13m0-16 9-2v18M7 12v1m0 3v1m7-9h1m-1 4h1m-1 4h1",
    people: "M2 20v-1a6 6 0 0 1 6-6h1a6 6 0 0 1 6 6v1M5 7a3.5 3.5 0 1 0 7 0 3.5 3.5 0 0 0-7 0Zm11-3a3.5 3.5 0 0 1 0 7m1 3q5 1 5 6",
    chat: "M5 17 2 20V6q0-2 2-2h12q2 0 2 2v7q0 2-2 2H7ZM7 8h6m-6 3h4m0 8h8l3 2V9",
    fork: "M4 5a2 2 0 1 0 4 0 2 2 0 1 0-4 0M6 7v10m-2 2a2 2 0 1 0 4 0 2 2 0 1 0-4 0M16 5a2 2 0 1 0 4 0 2 2 0 1 0-4 0M18 7c0 8-12 2-12 10",
    lab: "M8 3h8m-6 0v7L4 19q-1 2 2 2h12q3 0 2-2l-6-9V3M7 15q2-2 5 0t5 0",
    play: "M7 6h10c4 0 5 9 5 12q-1 5-7-1H9q-6 6-7 1C2 15 3 6 7 6ZM6 12h4m-2-2v4m7-1h.3m2-2h.3",
    code: "m7 7-5 5 5 5M17 7l5 5-5 5M14 4l-4 16",
    plan: "M3 3h7v7H3zM14 14h7v7h-7zM14 6h6v4M10 18H5v-4",
    terminal: "M3 4h18v16H3Zm4 5 3 3-3 3m6 0h4",
    help: "M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0Zm7-3a3 3 0 1 1 5 2q-2 1-2 3m0 3v.2",
    file: "M5 3h10l4 4v14H5ZM9 11h6m-6 4h6",
    arrow: "m9 5 7 7-7 7",
    up: "M5 19 19 5M6 5h13v13",
    copy: "M8 9q0-1 1-1h11q1 0 1 1v11q0 1-1 1H9q-1 0-1-1ZM3 15V4q0-1 1-1h11",
    link: "M10 14l4-4m-4-1 4-4a4 4 0 1 1 6 6l-4 4m-2 0-4 4a4 4 0 0 1-6-6l4-4",
  };

  function icon(name) {
    return '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="' + paths[name] + '"/></svg>';
  }

  const guides = [
    ["city", "city"], ["cohort", "people"], ["group-interview", "chat"],
    ["parallel-worlds", "fork"], ["research-workbench", "lab"], ["playground", "play"],
  ];

  function renderHome() {
    const tutorial = "#" + edition("tutorial").id;
    el("docStart").href = tutorial;
    el("docIndex").href = "#" + edition("docs-index").id;
    el("docGuides").innerHTML = gwHTML(guides.map(([id, type]) =>
      `<a href="#${edition(id).id}" class="doc-guide">
        <span class="doc-symbol symbol-${type}">${icon(type)}</span>${icon("up")}
        <h3>${__("docs.guide." + type)}</h3><p>${__("docs.hint." + type)}</p>
      </a>`
    ).join(""));
    /* i18n-exempt-start: anchors from the two tutorial source files */
    const reference = [
      ["terminal", __("docs.commands"), tutorial + (english() ? "/17-command-quick-reference" : "/17-命令速查表")],
      ["code", __("docs.api"), "#" + edition("api-reference").id],
      ["plan", __("docs.plugins"), "#" + edition("plugin-authoring").id],
      ["help", __("docs.faq"), tutorial + (english() ? "/16-frequently-asked-questions" : "/16-常见问题")],
    ];
    /* i18n-exempt-end */
    el("docReference").innerHTML = gwHTML(reference.map(([name, label, href]) =>
      `<a href="${href}">${icon(name)}${label}${icon("arrow")}</a>`
    ).join(""));
  }

  function renderSide() {
    const groupIcons = ["book", "layers", "lab", "code", "plan"];
    const open = new Set(Array.from(side.querySelectorAll("details[open]"), node => node.dataset.group));
    if (!side.childElementCount) GROUPS.slice(0, 2).forEach(group => open.add(group));
    const active = current ? baseId(current) : "home";
    const item = (id, label, prefix = "", summary = "") => {
      const selected = active === id ? ' aria-current="page"' : "";
      const target = id === "home" ? id : edition(id).id;
      const untranslated = english() && id !== "home" && id !== "fos" && id === target;
      const badge = untranslated ? '<small class="doc-lang-note">ZH</small>' : "";
      return `<a class="doc-item" href="#${target}"${selected} title="${escape(summary || label)}">${prefix}${escape(label)}${badge}</a>`;
    };
    side.innerHTML = gwHTML(item("home", __("docs.home"), icon("home")) +
      GROUPS.map((group, i) => {
        const entries = topics.filter(doc => doc.group === group);
        const expanded = open.has(group) || entries.some(doc => doc.id === active);
        return `<details class="doc-group" data-group="${group}"${expanded ? " open" : ""}>
          <summary>${icon(groupIcons[i])}${groupLabel(group)}${icon("arrow")}</summary>
          <div>${entries.map(doc => item(doc.id, titleOf(doc), "", summaryOf(doc))).join("")}</div>
        </details>`;
      }).join(""));
    const selected = side.querySelector('[aria-current="page"]');
    if (selected) reveal(side, selected);
  }

  function reveal(container, item) {
    const rect = item.getBoundingClientRect();
    const box = container.getBoundingClientRect();
    if (rect.top < box.top || rect.bottom > box.bottom) {
      container.scrollTop += rect.top - box.top - box.height / 3;
    }
  }

  // Only the curated shelf is indexed. Other Markdown files reached through
  // the index can still be read, linked and revisited in the same reader.
  function linkedDoc(path) {
    if (byPath.has(path)) return byPath.get(path);
    if (!/^\/docs\/(?:[\p{L}\p{N}_-]+\/)*[\p{L}\p{N}_. -]+\.md$/u.test(path)) return null;
    const title = path.split("/").pop();
    return { id: "file=" + encodeURIComponent(path.slice(6)), path, title, en: title };
  }

  function resolveLink(doc, href) {
    if (/^(https?:|mailto:)/i.test(href)) return href;
    const url = new URL(href, location.origin + doc.path);
    const path = decode(url.pathname);
    const target = /^\/docs\/?$/.test(path) ? edition("docs-index") : linkedDoc(path);
    if (target) return "#" + target.id + (url.hash ? "/" + url.hash.slice(1) : "");
    // The dashboard does not serve project source or deployment files. Link to
    // Dev, which carries the code referenced by the developer guides.
    const repo = "https://github.com/wuchaozju/GAWorld/";
    if (/^\/(?:textbook|deployment\/twin)\/?$/.test(path)) {
      return repo + "tree/Dev" + url.pathname + url.hash;
    }
    if (/^\/(?:README(?:\.en)?\.md|CONTRIBUTING\.md|textbook\/README\.md)$/.test(path)
      || /^\/(?:benchmark|deployment|gaworld|scripts|tests)\/[\w./-]+\.(?:md|py|txt|conf)$/.test(path)) {
      return repo + "blob/Dev" + url.pathname + url.hash;
    }
    return url.pathname + url.search + url.hash;
  }

  function decode(value) {
    try { return decodeURIComponent(value); } catch (_) { return value; }
  }

  function fetchDoc(doc) {
    if (cache.has(doc.id)) return Promise.resolve(cache.get(doc.id));
    if (!pending.has(doc.id)) {
      pending.set(doc.id, fetch(doc.path).then(response => {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.text();
      }).then(text => {
        cache.set(doc.id, text);
        return text;
      }).finally(() => pending.delete(doc.id)));
    }
    return pending.get(doc.id);
  }

  // Search the catalogue immediately. Fetch bodies only after a query, in a
  // bounded queue shared with the reader. Failed requests remain retryable.
  let loading = false;
  let indexTimer;
  let selected = -1;
  let hits = [];
  let marks = [];
  let markIndex = -1;

  async function indexDocs() {
    if (loading) return;
    const queue = DOCS.filter(doc => !cache.has(doc.id));
    if (!queue.length) return;
    loading = true;
    async function worker() {
      while (queue.length) {
        await fetchDoc(queue.shift()).catch(() => {});
      }
    }
    await Promise.all(Array.from({length: 5}, worker));
    loading = false;
    if (!popup.hidden) showResults();
  }

  function searchDocs(query) {
    const tokens = H.tokensOf(query);
    const best = new Map();
    DOCS.forEach(doc => {
      const topic = byId.get(baseId(doc));
      const titles = [topic.title, topic.en].join(" ").toLowerCase();
      const metadata = [titles, topic.group, groupLabel(topic.group), topic.summary, topic.en_summary,
        topic.tags.join(" "), doc.tags.join(" "), doc.path.split("/").pop()].join(" ").toLowerCase();
      const text = cache.get(doc.id) || "";
      const lower = text.toLowerCase();
      if (!tokens.every(t => metadata.includes(t) || lower.includes(t))) return;
      const score = tokens.reduce((n, t) =>
        n + (titles.includes(t) ? 6 : metadata.includes(t) ? 3 : 0) + (lower.includes(t) ? 1 : 0), 0);
      const previous = best.get(topic.id);
      if (!previous || previous.score < score || (previous.score === score && doc === edition(topic.id))) {
        best.set(topic.id, { doc, topic, score, text });
      }
    });
    return Array.from(best.values()).sort((a, b) => b.score - a.score);
  }

  function selectResult(index) {
    if (!hits.length) return;
    if (selected !== -1) results.children[selected].setAttribute("aria-selected", "false");
    selected = (index + hits.length) % hits.length;
    const option = results.children[selected];
    option.setAttribute("aria-selected", "true");
    search.setAttribute("aria-activedescendant", option.id);
    reveal(results, option);
  }

  function showResults() {
    const query = search.value.trim();
    if (!query) return closeSearch();
    const previous = hits[selected]?.doc.id;
    hits = searchDocs(query);
    const missing = DOCS.filter(doc => !cache.has(doc.id)).length;
    el("docSearchHint").textContent = missing && (loading || indexTimer)
      ? __("docs.loading_bodies")
      : (hits.length ? __f("docs.match_count", {count: hits.length}) : __("docs.no_match"))
        + (missing ? " " + __f("docs.partial", {count: missing}) : "");
    results.innerHTML = gwHTML(hits.map(({doc, topic, text}, i) => {
      const snippet = H.snippetOf(text, query);
      const note = snippet ? window.GAWorldMarkdown.plainText(snippet)
        .replace(/^\s*(?:#+|>|\|)\s*|\s*\|\s*$/g, "") : summaryOf(topic);
      const other = doc !== edition(topic.id) ? (doc.id.endsWith("-en") ? "EN" : "ZH") : "";
      return `<a role="option" id="docResult${i}" aria-selected="false" tabindex="-1" href="#${doc.id}">
        <strong>${H.highlight(titleOf(topic), query)}</strong><small>${groupLabel(topic.group)} ${other}</small>
        <span>${H.highlight(note, query)}</span></a>`;
    }).join(""));
    popup.hidden = false;
    search.setAttribute("aria-expanded", "true");
    search.removeAttribute("aria-activedescendant");
    selected = -1;
    if (previous) selectResult(Math.max(0, hits.findIndex(hit => hit.doc.id === previous)));
  }

  function closeSearch() {
    clearTimeout(indexTimer);
    indexTimer = null;
    popup.hidden = true;
    search.setAttribute("aria-expanded", "false");
    search.removeAttribute("aria-activedescendant");
    selected = -1;
  }

  function startSearch() {
    clearTimeout(indexTimer);
    if (search.value.trim()) {
      indexTimer = setTimeout(() => {
        indexTimer = null;
        indexDocs();
      }, 180);
    }
    showResults();
  }

  function clearMatches() {
    marks.forEach(mark => mark.replaceWith(mark.textContent));
    if (marks.length) article.normalize();
    marks = [];
    markIndex = -1;
    el("docMatches").hidden = true;
  }

  function stepMatch(delta) {
    if (!marks.length) return;
    marks[markIndex]?.classList.remove("is-current");
    markIndex = (markIndex + marks.length + delta) % marks.length;
    const mark = marks[markIndex];
    mark.classList.add("is-current");
    mark.scrollIntoView({block: "center", inline: "nearest"});
    el("docPosition").textContent = (markIndex + 1) + "/" + marks.length;
  }

  function highlightArticle(query) {
    clearMatches();
    if (!query) return;
    const body = article.querySelector(".doc-body");
    if (!body) return;
    const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
    const nodes = [];
    const tokens = H.tokensOf(query);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (node.parentElement.closest("button")) continue;
      const lower = node.data.toLowerCase();
      if (tokens.some(t => lower.includes(t))) nodes.push(node);
    }
    for (const node of nodes) {
      const fragment = document.createElement("template");
      fragment.innerHTML = gwHTML(H.highlight(node.data, query));
      node.replaceWith(fragment.content);
    }
    marks = Array.from(body.querySelectorAll("mark.doc-mark"));
    if (marks.length) {
      el("docMatches").hidden = false;
      stepMatch(1);
    }
  }

  search.addEventListener("input", () => {
    clearMatches();
    startSearch();
  });
  search.addEventListener("focus", () => {
    setDrawer(null);
    startSearch();
  });
  search.addEventListener("keydown", event => {
    if (event.isComposing || popup.hidden || !hits.length) return;
    if (event.key === "Enter") {
      event.preventDefault();
      results.children[Math.max(0, selected)].click();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const down = event.key === "ArrowDown";
      selectResult(selected < 0 ? (down ? 0 : hits.length - 1) : selected + (down ? 1 : -1));
    }
  });
  el("docPrev").onclick = () => stepMatch(-1);
  el("docNext").onclick = () => stepMatch(1);
  document.addEventListener("pointerdown", event => {
    if (!el("docFinder").contains(event.target)) closeSearch();
  });
  document.addEventListener("focusin", event => {
    if (!el("docFinder").contains(event.target)) closeSearch();
  });

  // Reader. Keep headings from the source so copied anchors also work after
  // reloading or switching between an embedded and a standalone view.
  function renderOutline(headings) {
    const items = headings.filter(h => h.level === 2 || h.level === 3);
    toc.hidden = outline.hidden = !items.length;
    toc.innerHTML = gwHTML(`<h2>${__("docs.outline")}</h2><div>` + items.map(h =>
      `<a class="doc-tocitem level-${h.level}" href="#${current.id}/${h.slug}">${escape(h.text)}</a>`
    ).join("") + `</div><a class="doc-top" href="#${current.id}">↑ ${__("docs.top")}</a>`);
    outlineLinks = Array.from(toc.querySelectorAll(".doc-tocitem"), (link, i) =>
      ({link, heading: el(items[i].slug)}));
    activeLink = null;
    toc.querySelector("div").scrollTop = 0;
  }

  function trackReading() {
    const distance = document.documentElement.scrollHeight - window.innerHeight;
    const progress = current && distance > 0 ? Math.min(1, window.scrollY / distance) : 0;
    el("docProgress").style.transform = "scaleX(" + progress + ")";
    if (!outlineLinks.length) return;
    const threshold = el("docProgress").getBoundingClientRect().bottom + 34;
    let active = null;
    for (const entry of outlineLinks) {
      if (entry.heading.getBoundingClientRect().top > threshold && progress < 0.999) break;
      active = entry.link;
    }
    if (active === activeLink) return;
    activeLink?.removeAttribute("aria-current");
    activeLink = active;
    if (active) {
      active.setAttribute("aria-current", "location");
      reveal(active.parentElement, active);
    }
  }

  function goToSection(slug) {
    const target = slug && el(slug);
    if (target && article.contains(target)) target.scrollIntoView({block: "start"});
    else window.scrollTo(0, 0);
    trackReading();
  }

  let noticeTimer;
  function notify(text) {
    clearTimeout(noticeTimer);
    el("docNotice").textContent = text;
    noticeTimer = setTimeout(() => { el("docNotice").textContent = ""; }, 2500);
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      notify(__("docs.copied"));
    } catch (_) {
      // Local HTTP deployments may not have the async clipboard API.
      const field = document.createElement("textarea");
      const focus = document.activeElement;
      field.className = "doc-clipboard";
      field.value = text;
      document.body.append(field);
      field.select();
      try {
        if (!document.execCommand("copy")) throw new Error();
        notify(__("docs.copied"));
      } catch (_) {
        notify(__("docs.copy_error"));
      } finally {
        field.remove();
        focus?.focus({preventScroll: true});
      }
    }
  }

  function renderArticle(doc, text) {
    const result = window.GAWorldMarkdown.render(text, {resolveLink: href => resolveLink(doc, href)});
    const heading = result.headings.find(h => h.level === 1);
    const topic = byId.get(baseId(doc)) || doc;
    const title = heading?.text || titleOf(topic);
    document.title = __f("docs.doc_title", {title});
    const twin = byId.get(doc === topic ? doc.id + "-en" : topic.id);
    const language = doc.path.endsWith(".en.md") || doc.id === "fos" ? "en" : "zh-CN";
    article.innerHTML = gwHTML(`<header class="doc-head">
      <a href="#home">${icon("home")}${__("docs.home")}</a>
      <span class="doc-crumb">${icon("arrow")}${doc.group ? groupLabel(doc.group) : __("docs.all")}</span>
      <div>
        ${twin ? `<a href="#${twin.id}" class="doc-twin">${language === "en" ? __("docs.chinese") : "English"}</a>` : ""}
        <a class="doc-source" href="${escape(doc.path)}" target="_blank" rel="noopener">${icon("file")}${__("docs.source_file")}</a>
        <button type="button" id="docCopyLink">${icon("link")}${__("docs.copy_link")}</button>
      </div></header>
      <div class="doc-body" lang="${language}">${heading ? "" : "<h1>" + escape(title) + "</h1>"}${result.html}</div>`);
    const body = article.querySelector(".doc-body");
    const metadata = body.querySelector(":scope > h1 + blockquote");
    if (metadata?.querySelector("strong") && /\d{4}-\d{2}-\d{2}/.test(metadata.textContent)) {
      metadata.classList.add("doc-meta");
      // The toolbar already links to the other edition. Keep the status,
      // date, and index, without repeating that switch inside the metadata.
      const p = metadata.querySelector("p");
      const br = p?.querySelector("br");
      if (br && twin && br.nextSibling?.textContent.length < 15 && p.lastElementChild?.hash === "#" + twin.id) {
        while (br.nextSibling) br.nextSibling.remove();
        br.remove();
      }
    }
    body.querySelectorAll("h2[id], h3[id]").forEach(heading => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "doc-copy-section";
      button.title = __("docs.copy_section");
      button.setAttribute("aria-label", button.title + " · " + heading.textContent);
      button.innerHTML = gwHTML(icon("link"));
      heading.append(button);
    });
    body.querySelectorAll("pre.md-code").forEach(pre => {
      const block = document.createElement("div");
      block.className = "doc-code";
      const lang = pre.querySelector("code").className.replace(/^lang-/, "");
      block.innerHTML = gwHTML(`<div><span>${escape(lang)}</span><button type="button" class="doc-copy-code">
        ${icon("copy")}${__("docs.copy_code")}</button></div>`);
      pre.replaceWith(block);
      block.append(pre);
    });
    renderOutline(result.headings);
  }

  article.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button) return;
    if (button.matches(".doc-copy-code")) copyText(button.closest(".doc-code").querySelector("code").textContent);
    if (button.id === "docCopyLink" || button.matches(".doc-copy-section")) {
      const url = new URL(location.href);
      url.hash = current.id + (button.id === "docCopyLink" ? "" : "/" + button.parentElement.id);
      copyText(url.href);
    }
    if (button.id === "docRetry") route(true);
  });

  let drawer = null;
  function setDrawer(panel) {
    if (panel) closeSearch();
    drawer = panel;
    el("docShade").hidden = !panel;
    document.body.classList.toggle("has-drawer", !!panel);
    for (const [element, button] of [[side, menu], [toc, outline]]) {
      element.classList.toggle("is-open", element === panel);
      button.setAttribute("aria-expanded", String(element === panel));
    }
    if (panel) {
      const item = panel.querySelector("[aria-current]") || panel.querySelector("a");
      item?.focus({preventScroll: true});
      if (item) reveal(panel === toc ? item.parentElement : panel, item);
    }
  }
  menu.onclick = () => setDrawer(drawer === side ? null : side);
  outline.onclick = () => setDrawer(drawer === toc ? null : toc);
  el("docShade").onclick = () => setDrawer(null);
  window.addEventListener("resize", () => {
    if (drawer && !(drawer === toc ? outline : menu).offsetWidth) setDrawer(null);
    trackReading();
  });
  document.addEventListener("keydown", event => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
    if (event.key === "/" && event.target !== search) {
      event.preventDefault();
      search.focus();
      search.select();
    } else if (event.key === "Escape") {
      event.preventDefault();
      if (drawer) {
        const trigger = drawer === toc ? outline : menu;
        setDrawer(null);
        trigger.focus();
      } else {
        search.value = "";
        search.blur();
        closeSearch();
        clearMatches();
      }
    }
  });

  let selectedQuery = "";
  async function route(force = false) {
    const [id, rawSlug] = location.hash.slice(1).split("/");
    const slug = decode(rawSlug || "");
    const doc = id.startsWith("file=") ? linkedDoc("/docs/" + decode(id.slice(5))) : byId.get(id);
    const query = selectedQuery;
    selectedQuery = "";
    setDrawer(null);
    closeSearch();
    if (!force && doc && current?.id === doc.id && article.querySelector(".doc-body")) {
      if (query) highlightArticle(query);
      if (!query || !marks.length) goToSection(slug);
      return;
    }
    const ticket = ++revision;
    current = doc || null;
    outlineLinks = [];
    toc.hidden = outline.hidden = true;
    clearMatches();
    search.value = query;
    el("docHome").hidden = !!doc;
    article.hidden = !doc;
    main.classList.toggle("is-reading", !!doc);
    renderSide();
    window.scrollTo(0, 0);
    trackReading();
    if (!doc) {
      article.removeAttribute("aria-busy");
      document.title = __("docs.page_title");
      article.replaceChildren();
      return;
    }
    article.textContent = __("docs.loading");
    article.setAttribute("aria-busy", "true");
    try {
      const text = await fetchDoc(doc);
      if (ticket !== revision) return;
      renderArticle(doc, text);
      if (query && search.value === query) highlightArticle(query);
      if (slug || !marks.length) goToSection(slug);
    } catch (error) {
      if (ticket !== revision) return;
      article.innerHTML = gwHTML(`<p class="doc-error">${escape(__f("docs.read_failed", {path: doc.path, error: error.message}))}</p>
        <button id="docRetry" type="button">${__("docs.retry")}</button>`);
    } finally {
      if (ticket === revision) article.removeAttribute("aria-busy");
    }
  }

  document.addEventListener("click", event => {
    const link = event.target.closest('a[href^="#"]');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    if (results.contains(link)) selectedQuery = search.value.trim();
    main.focus({preventScroll: true});
    if (link.hash === location.hash) {
      event.preventDefault();
      route();
    }
  });
  window.addEventListener("hashchange", () => route());
  window.addEventListener("scroll", trackReading, {passive: true});
  el("docLang").onclick = () => setLocale(english() ? "zh-CN" : "en");

  let initialized = false;
  function localize() {
    if (initialized && current && byId.has(current.id)) {
      const next = edition(baseId(current));
      if (next !== current) history.replaceState(null, "", "#" + next.id);
    }
    initialized = true;
    renderHome();
    route(true);
  }
  document.addEventListener("locale-changed", localize);
  if (getLocale()) localize();
}());
