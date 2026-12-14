# GAWorld 文档

:::{container} guide-cover

![翻开的书页上有一座城市](../dashboard/docs-city.svg)

**先让 50 位居民过一天**

用一条命令试跑，无需模型密钥。再创建教学城市，跟踪三位居民的行动，读懂第一份运行记录。

[开始第一次仿真 →](quickstart.md)　[安装指南](installation.md)

:::

<form class="guide-finder" action="search.html" method="get" role="search" aria-label="查找文档">
  <label for="guide-query">查找文档</label>
  <input id="guide-query" type="search" name="q" placeholder="试试建城、访谈、压力…" required autocomplete="off" maxlength="100">
  <button type="submit">搜索全文</button>
</form>

:::{container} guide-routes

- [创建城市](cities.md) 核对地图和人口
- [采访居民](interviews.md) 提问、追问并导出答卷
- [分析结果](results.md) 用示例数据查看压力变化
- [对照实验](parallel-worlds.md) 比较不同通告的影响

:::

## 三分钟了解 GAWorld

GAWorld 用模拟居民研究城市中的行为变化。视频从建立城市开始，演示如何运行仿真、采访居民、设计实验和回看结果。

<figure class="intro-video">
  <video controls playsinline preload="none" poster="_static/media/gaworld-introduction-zh.jpg" aria-label="GAWorld 平台介绍视频，中文旁白与字幕">
    <source src="_static/media/gaworld-introduction-zh.mp4" type="video/mp4">
    您的浏览器不支持在线播放，请使用下方链接下载视频。
  </video>
  <figcaption>3 分 9 秒 · 1080p · 中文合成旁白 · 画面内含中文字幕</figcaption>
</figure>

<a href="_static/media/gaworld-introduction-zh.mp4" download>下载视频（MP4，约 11 MB）</a> · <a href="_static/media/gaworld-introduction-zh.srt" download>下载字幕（SRT）</a>

多人章节使用实际入口和功能示意图，录制时未启用多人账号。其余章节为系统实拍。

## 从一次仿真开始

在装有 Python 3.11 或更高版本和 Git 的电脑上，先按[安装指南](installation.md)激活虚拟环境。以下命令会安装 GAWorld，创建一个新工作区并启动控制台。已有工作区时，进入该目录并运行最后一行即可。

```bash
python -m pip install "git+https://github.com/wuchaozju/GAWorld.git@main"
gaworld init ./my-world
cd my-world
gaworld dashboard
```

打开终端显示的地址，默认是[本地控制台](http://127.0.0.1:8766/console)。按[第一次仿真](quickstart.md)核对运行输出。若只想练习读图，可跳到[回放与分析](results.md)，下载合成教学数据。

## 按任务找指南

### 入门指南

先检查安装，再跟踪一名居民的一天。运行前确认当前世界，避免把练习数据写进已有实验。

[安装](installation.md) · [第一次仿真](quickstart.md) · [核心概念](concepts.md)

### 用户指南

要比较补贴通告发布前后居民压力的变化，可从[教学案例](cases/index.md)开始。先看[研究工作台](research.md)如何确定对照组和指标，再看[提示词](prompts/index.md)中居民能读到哪些信息。模拟差异只描述所设情境，现实政策效果还需用独立数据验证。

- **准备仿真**：[模型配置](models.md) · [城市与地图](cities.md) · [居民与 Agent Studio](residents.md) · [技能与真实工作](skills-work.md)
- **运行与观察**：[仿真运行](simulation.md) · [回放与分析](results.md) · [访谈与群体采访](interviews.md)
- **开展研究**：[研究工作台](research.md) · [平行世界](parallel-worlds.md) · [政策推演与严肃游戏](policy-games.md)
- **管理与运行工具**：[团队部署](deployment.md) · [命令行](cli.md)

### 开发者指南

了解代码组织与运行架构，编写插件，通过 Python 或 HTTP 接入 GAWorld，并参与项目开发。

[代码结构](code-structure.md) · [系统架构](architecture.md) · [编写插件](plugins.md) · [接口集成](integration.md) · [API 参考](api/index.md) · [开发与贡献](development.md)

## 城市、居民与世界

**城市**保存地图、环境和初始人口。**居民**具有身份、人格、状态、记忆与社会关系。**世界**保存一组居民副本、运行配置和输出；一次**运行**按选定时间尺度推进居民行动。

在同一套城市与居民基础上，你可以跟踪一次日常仿真，也可以建立多个实验条件，比较事件或配置改变后的轨迹。概念之间的关系见 [工作区、城市与世界](concepts.md)。

```{toctree}
:hidden:
:maxdepth: 1
:caption: 入门指南

installation
quickstart
concepts
```

```{toctree}
:hidden:
:maxdepth: 1
:caption: 用户指南

models
cities
residents
skills-work
simulation
results
interviews
research
parallel-worlds
policy-games
deployment
cli
```

```{toctree}
:hidden:
:maxdepth: 1
:caption: 提示词

prompts/index
prompts/simulation
prompts/interviews
prompts/research
prompts/editing
```

```{toctree}
:hidden:
:maxdepth: 1
:caption: 案例分析

cases/index
cases/simulation-records
cases/classics
cases/demand
```

```{toctree}
:hidden:
:maxdepth: 1
:caption: 开发者指南

code-structure
architecture
plugins
integration
api/index
development
```

## 项目链接

- <a href="../index.html">GAWorld 项目主页</a>
- [GitHub 仓库](https://github.com/wuchaozju/GAWorld)
- [问题反馈](https://github.com/wuchaozju/GAWorld/issues)
- [贡献者](https://github.com/wuchaozju/GAWorld/graphs/contributors)
- <a href="read.doc" download>下载 Word 汇编</a>
