<p align="center"><img src="docs/assets/github-city.svg" width="100%" alt="GAWorld — 湖畔城市里的居民、通勤与社会关系" /></p>

<p align="center">
<a href="README.en.md">English</a> ·
<a href="#快速开始">快速开始</a> ·
<a href="site/home/media/gaworld-intro-zh-music.mp4">3 分钟视频</a> ·
<a href="https://s2014628.github.io/gaworld-bench/world/">官网</a> ·
<a href="docs/README.md">文档</a> ·
<a href="https://s2014628.github.io/gaworld-bench/">评测</a>
</p>

# GAWorld · 社会仿真

**早高峰开始限行，全城的平均压力会怎么变？哪些人的变化会被平均值掩盖？**

GAWorld 是一个生成式多智能体社会仿真平台。每位模拟居民都有自己的记忆、日程和社会关系。你可以回放一位居民的一天，采访一群人，或在平行世界里比较同一批居民对不同政策的反应。

## 快速开始

准备好 **Python 3.11+** 和 **Git**。在虚拟环境里安装 GAWorld，模拟 50 位居民的一天，**无需密钥**。

```bash
python -m pip install "git+https://github.com/wuchaozju/GAWorld.git@main"
python -m gaworld.group --size 50 --days 1 --no-llm
```

终端显示 `群体模拟完成` 和 `LLM 调用（实测）：0` 就表示试跑成功。这次[群体仿真](docs/guides/GROUP_SIMULATION_TUTORIAL.md)使用临时生成的居民，不会改变已有城市，也不会生成逐时回放。

### 打开控制台

```bash
gaworld dashboard
```

保持终端运行，打开 [本地控制台](http://127.0.0.1:8766/console)。浏览界面无需密钥。要让模型生成居民的行动和回答，进入 **配置 → 语言模型**，选择服务商，按需填写接口和密钥，再点 **测试连通性**。云服务商可能会对测试和仿真收费。

默认工作区位于 `~/.local/share/gaworld/workspaces/default`。升级安装包后，已有工作区仍使用原版本。要用新版本另开实验，可用 `gaworld init ./my-world` 初始化空目录，进入该目录后再启动控制台。

## 第一个对照实验

打开[研究工作台 → 平行世界](http://127.0.0.1:8766/site/dashboard/research.html?tab=worlds)，选择 **交通限行强度**。三个世界使用同一批居民、同一个模型和相同的随机种子。

| 世界 | 第 2 天 07:00 的事件设定 |
| --- | --- |
| 基准世界 | 不发布限行消息 |
| 轻度限行 | 早晚高峰实行单双号限行，通勤时间小幅增加 |
| 重度限行 | 主干道全面管制，通勤时间显著增加，部分人无法到岗 |

1. **运行两天。** 首次尝试可勾选「快速模式」，再点「运行平行世界」。快速模式会简化决策过程，仍可能调用模型。
2. **比较平均压力。** 在「走向对比」里选「压力」。先看第 1 天的曲线是否重合，再看限行消息发布后的差距。
3. **回到个人。** 在「谁被改变了」里切换轻度和重度限行，看哪些居民与基准世界的差距最大。表格会标出每个人变化最大的指标。

**通勤变慢是实验预设。** 这次实验能展示模拟居民收到消息后的反应。要判断现实中的政策效果，还需要用独立数据验证。

[平行世界教程](docs/guides/PARALLEL_WORLDS_TUTORIAL.md)介绍如何加入安慰剂对照、更换随机种子并解读置信区间。

## 探索控制台

| 智能体工作台 · 居民档案 | 平行世界 · 租金补贴示例 |
| --- | --- |
| ![智能体工作台中的身份、状态和居民档案](docs/handbook/images/05-agent-studio.jpg) | ![研究工作台里不同租金补贴方案的分叉图](docs/handbook/images/22-parallel-worlds.jpg) |

| 想做什么 | 从哪里开始 |
| --- | --- |
| 为居民安排住所、工作和家庭 | [建城](docs/guides/CITY_TUTORIAL.md) · [家庭](docs/design/FAMILY_DESIGN.md) · [居民档案](docs/guides/PROJECT_GUIDE.zh-CN.md) |
| 比较居民的回答和互动 | [群体采访](docs/guides/GROUP_INTERVIEW_TUTORIAL.md) · [游戏场](docs/guides/PLAYGROUND_TUTORIAL.md) |
| 观察组织如何决策和协作 | [持久组织](docs/guides/ORGANIZATIONS_TUTORIAL.md) · [组织智能](docs/guides/ORGANIZATION_INTELLIGENCE_TUTORIAL.md) |
| 把论文转成可重复的实验 | [研究工作台](docs/guides/RESEARCH_WORKBENCH_TUTORIAL.md) · [经典实验](docs/guides/CLASSIC_EXPERIMENTS.md) |

**更多文档**　[完整教程](docs/guides/TUTORIAL.md) · [文档索引](docs/README.md) · [功能目录](docs/FEATURES.md) · [健康模型设计](docs/proposals/2026-11-22-agent-health-model.md) · [道德取向设计](docs/proposals/2026-11-22-agent-dark-side.md)

**Dev 分支**　[按群体生成居民](https://github.com/wuchaozju/GAWorld/blob/Dev/docs/guides/COHORT_TUTORIAL.md) · [居民生命周期](https://github.com/wuchaozju/GAWorld/blob/Dev/docs/design/RESIDENT_LIFECYCLE.md) · [学校与大学](https://github.com/wuchaozju/GAWorld/blob/Dev/docs/guides/SCHOOL_SYSTEM.md) · [公共媒体](https://github.com/wuchaozju/GAWorld/blob/Dev/docs/design/PUBLIC_MEDIA_DESIGN.md)

## 评测能说明什么

[GAWorld Bench](https://s2014628.github.io/gaworld-bench/) 分开报告两项评测。**功能效度**检查记忆、工具等机制能否完成任务。**人类效度**比较模拟居民与条件相近的真人在回答和行为上的差异。

A35 和 A37 原生问答每题只用一个智能体，成绩不能证明多人协作或长期城市仿真的可信度。FOS 的机制实验和多角色实验各有独立的评测方法和样本计数规则。

[人类相似度评测设计](docs/guides/HUMANLIKE_BENCH_TUTORIAL.md) · [系统论文草稿（英文 PDF）](paper/arxiv_gaworld_system_v2/main.pdf)

## 开发与贡献

```bash
git clone https://github.com/wuchaozju/GAWorld.git
cd GAWorld
python -m pip install -e ".[dev]"
python -m pytest --suite core
```

要扩展仿真引擎，请从[插件开发](docs/dev/PLUGIN_AUTHORING.md)开始。要连接其他软件，可查阅 [HTTP API](docs/reference/API_REFERENCE.md) 和[外部系统接入教程](docs/guides/EXTERNAL_SYSTEMS_TUTORIAL.md)。

[贡献指南](CONTRIBUTING.md) · [提交问题](https://github.com/wuchaozju/GAWorld/issues) · [部署指南](docs/ops/SERVER_DEPLOYMENT.md) · [软件包授权声明](pyproject.toml)（`Proprietary`）

### 贡献者

<p align="center">
<a href="https://github.com/wuchaozju"><img src="https://avatars.githubusercontent.com/u/597007?v=4&amp;s=128" width="48" height="48" alt="wuchaozju" /></a>
<a href="https://github.com/s2014628"><img src="https://avatars.githubusercontent.com/u/71760715?v=4&amp;s=128" width="48" height="48" alt="s2014628" /></a>
<a href="https://github.com/justinmiller1104"><img src="https://avatars.githubusercontent.com/u/30886201?v=4&amp;s=128" width="48" height="48" alt="justinmiller1104" /></a>
<a href="https://github.com/G-luckily"><img src="https://avatars.githubusercontent.com/u/189572350?v=4&amp;s=128" width="48" height="48" alt="G-luckily" /></a>
<a href="https://github.com/Luciddreamzz"><img src="https://avatars.githubusercontent.com/u/102663609?v=4&amp;s=128" width="48" height="48" alt="Luciddreamzz" /></a>
</p>

<p align="center"><a href="https://github.com/wuchaozju">wuchaozju</a> · <a href="https://github.com/s2014628">s2014628</a> · <a href="https://github.com/justinmiller1104">justinmiller1104</a> · <a href="https://github.com/G-luckily">G-luckily</a> · <a href="https://github.com/Luciddreamzz">Luciddreamzz</a></p>

感谢每一位提交代码、审阅改动、完善文档和反馈问题的[项目贡献者](https://github.com/wuchaozju/GAWorld/graphs/contributors)。
