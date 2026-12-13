<p align="center"><img src="docs/assets/github-cover-british-blue.svg" width="100%" alt="GAWorld — Generative Social Simulation" /></p>

<p align="center">
<a href="https://s2014628.github.io/gaworld-bench/world/">项目主页 / Website</a> ·
<a href="https://s2014628.github.io/gaworld-bench/">GAWorld Bench</a> ·
<a href="docs/FEATURES.md">能力目录 / Features</a> ·
<a href="README.en.md">English</a>
</p>

<p align="center">
<img src="https://img.shields.io/badge/Python-3.11%2B-142f43?style=flat-square" alt="Python 3.11+" />
<img src="https://img.shields.io/badge/Install-pip%20from%20GitHub-86534e?style=flat-square" alt="Install with pip from GitHub" />
<a href="https://github.com/wuchaozju/GAWorld/graphs/contributors"><img src="https://img.shields.io/github/contributors/wuchaozju/GAWorld?color=142f43&amp;style=flat-square" alt="GitHub contributors" /></a>
</p>

# GAWorld · 生成式社会仿真平台

**在城市环境中模拟居民行为，比较不同事件与政策的影响。**

GAWorld 是生成式多智能体社会仿真平台。人物档案、人格、家庭责任和过往经历构成居民的决策情境；城市、经济、天气和社会网络构成仿真环境，并影响行动结果。研究者可以观察轨迹、访谈居民，在平行世界中比较不同事件与政策。

文化情境是建模的起点，仿真行为是否真实需要实验验证。

## Contributors · 项目贡献者

<p align="center">
<a href="https://github.com/wuchaozju"><img src="https://avatars.githubusercontent.com/u/597007?v=4&amp;s=128" width="64" height="64" alt="wuchaozju" /></a>
<a href="https://github.com/s2014628"><img src="https://avatars.githubusercontent.com/u/71760715?v=4&amp;s=128" width="64" height="64" alt="s2014628" /></a>
<a href="https://github.com/justinmiller1104"><img src="https://avatars.githubusercontent.com/u/30886201?v=4&amp;s=128" width="64" height="64" alt="justinmiller1104" /></a>
<a href="https://github.com/G-luckily"><img src="https://avatars.githubusercontent.com/u/189572350?v=4&amp;s=128" width="64" height="64" alt="G-luckily" /></a>
<a href="https://github.com/Luciddreamzz"><img src="https://avatars.githubusercontent.com/u/102663609?v=4&amp;s=128" width="64" height="64" alt="Luciddreamzz" /></a>
</p>

<p align="center"><a href="https://github.com/wuchaozju">wuchaozju</a> · <a href="https://github.com/s2014628">s2014628</a> · <a href="https://github.com/justinmiller1104">justinmiller1104</a> · <a href="https://github.com/G-luckily">G-luckily</a> · <a href="https://github.com/Luciddreamzz">Luciddreamzz</a></p>

感谢大家的代码、审阅和反馈。以下账号来自 GitHub 的公开贡献记录，未额外标注个人项目角色。
[查看全部贡献者](https://github.com/wuchaozju/GAWorld/graphs/contributors) · [协作流程](CONTRIBUTING.md) · [提交问题](https://github.com/wuchaozju/GAWorld/issues)

## 一条 pip 命令安装

需要 **Python 3.11+** 与 **Git**。推荐在虚拟环境中安装：

```bash
python -m pip install "git+https://github.com/wuchaozju/GAWorld.git@main"
```

打开本地控制台：

```bash
gaworld dashboard
```

浏览器访问 **http://127.0.0.1:8766**。首次运行会准备独立、可写的默认工作区 `~/.local/share/gaworld/workspaces/default`，包含网页、默认城市与运行代码。已有工作区和居民数据不会被覆盖。

想自己选择目录：

```bash
gaworld init ./my-world
cd my-world
gaworld dashboard
```

在控制台的 **配置 → 模型** 中选择服务商，填写自己的模型接口与 API Key，并测试连通性，再启动仿真。模型调用可能产生服务商费用；安装和浏览控制台不需要共享密钥。

当前通过 GitHub 分发，尚未发布 PyPI 包，因此安装命令使用项目地址。已初始化的工作区保留原版本；升级安装包后可用新目录初始化新版本，并单独迁移自己的数据。

## 平台功能

| 模块 | 功能 | 文档 |
| --- | --- | --- |
| **居民与记忆** | 居民画像、大五人格、情景记忆、长期目标与家庭责任 | [Agent Studio 与完整指南](docs/guides/PROJECT_GUIDE.zh-CN.md) |
| **城市环境** | 从地名创建城市，连接空间、通勤、天气、工作与经济系统 | [城市教程](docs/guides/CITY_TUTORIAL.md) |
| **人群与参与** | 创建人群、访谈居民、开展社会游戏、共享与分布式参与 | [群体访谈](docs/guides/GROUP_INTERVIEW_TUTORIAL.md) · [游戏场](docs/guides/PLAYGROUND_TUTORIAL.md) |
| **对照实验** | 平行世界、政策与事件干预、配对结果和不确定性分析 | [研究工作台](docs/guides/RESEARCH_WORKBENCH_TUTORIAL.md) · [平行世界](docs/guides/PARALLEL_WORLDS_TUTORIAL.md) |

## GAWorld Bench · 功能效度与人类效度

- **功能效度**：任务是否完成？记忆、工具与平台机制是否发挥作用？
- **人类效度**：回答和行为是否接近匹配的真实人类参照？

[查看评测主页与评分方法](https://s2014628.github.io/gaworld-bench/)。两条轴分别报告，不混合成一个总分。当前 A35/A37 原生问答每项使用一个 agent；其成绩不能直接证明完整多 agent 协作或长期城市仿真效度。历史 FOS 机制与多角色实验保留独立协议和分母。

## 开发与扩展

```bash
git clone https://github.com/wuchaozju/GAWorld.git
cd GAWorld
python -m pip install -e ".[dev]"
python -m pytest --suite core
```

新子系统通过微内核插件接入。[插件开发](docs/dev/PLUGIN_AUTHORING.md) · [团队协作](CONTRIBUTING.md) · [部署指南](docs/ops/SERVER_DEPLOYMENT.md)

## 在平行世界中比较问法

已配置的仓库可以直接运行[本地示例](examples/interview_variants/spec.json)。示例使用两名虚构居民和两组手写记录，预览仅重建输入，不请求模型。

```sh
python -m gaworld.interview --variants examples/interview_variants/spec.json --out preview
python -m gaworld.interview --variants examples/interview_variants/spec.json --verify preview/results.json
```

用浏览器打开[问法对照页](site/dashboard/variants.html)，载入 `preview/results.json`。预览中没有模型答文。每个分支的每位居民按第一题检索一次记忆，各轮按轮换次序提问。可以按居民导出结果。核验命令会重建输入并检查所附摘要，不能认证提供商身份或判断回答真伪。

新研究需选新的输出目录，将 `branches` 指向包含记忆和状态历史的各分支。路径相对于配置文件。使用内置城市时填写 `city` 标识并省略 `city_path`。仅在要复用已归档的第一道单选题答案时指定 `previous_choice`。生成新回答时，将示例的提供商改为已配置的模型服务别名，并加上 `--live`。这会将重建的提示发送给模型服务，可能产生费用。示例共安排 16 次作答。请使用合成输入，配置文件中不写入访问凭据，分享前检查导出内容。

## 文档与使用边界

**[文档索引](docs/README.md)**（[English](docs/README.en.md)）— 全部文档的唯一入口，按「你要做什么」找教程、设计、参考与历史归档。

[中文完整使用指南](docs/guides/PROJECT_GUIDE.zh-CN.md) · [English guide](docs/guides/PROJECT_GUIDE.en.md) · [完整能力目录](docs/FEATURES.md)

专题教程：[经典实验](docs/guides/CLASSIC_EXPERIMENTS.md) · [群体仿真](docs/guides/GROUP_SIMULATION_TUTORIAL.md) · [家庭系统](docs/design/FAMILY_DESIGN.md) · [持久组织](docs/guides/ORGANIZATIONS_TUTORIAL.md) · [组织智能](docs/guides/ORGANIZATION_INTELLIGENCE_TUTORIAL.md) · [外部系统接入](docs/guides/EXTERNAL_SYSTEMS_TUTORIAL.md) · [人类相似度基准](docs/guides/HUMANLIKE_BENCH_TUTORIAL.md)

English editions of the core tutorials: [Tutorial](docs/guides/TUTORIAL.en.md) · [Cities](docs/guides/CITY_TUTORIAL.en.md) · [Parallel Worlds](docs/guides/PARALLEL_WORLDS_TUTORIAL.en.md) · [Research Workbench](docs/guides/RESEARCH_WORKBENCH_TUTORIAL.en.md) · [Playground](docs/guides/PLAYGROUND_TUTORIAL.en.md) · [Group Simulation](docs/guides/GROUP_SIMULATION_TUTORIAL.en.md) · [Group Interview](docs/guides/GROUP_INTERVIEW_TUTORIAL.en.md) · [External Systems](docs/guides/EXTERNAL_SYSTEMS_TUTORIAL.en.md) · [API Reference](docs/reference/API_REFERENCE.en.md) · [Plugin Authoring](docs/dev/PLUGIN_AUTHORING.en.md) · [健康设计](docs/proposals/2026-11-22-agent-health-model.md) · [道德取向设计](docs/proposals/2026-11-22-agent-dark-side.md)

原有命令、配置项、模型接入和实验说明保留在完整指南中。仿真输出是模型与配置共同产生的研究材料，不应直接当作真实人群的预测。仓库现有包元数据标为 `Proprietary`；本次未更改授权条款。
