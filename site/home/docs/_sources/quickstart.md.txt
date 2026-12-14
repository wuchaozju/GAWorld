# 第一次仿真

先用一行命令验证安装，再在控制台观察 3 位居民的一天。两次练习使用不同的居民，只有后者会改变教学城市中居民的状态和记忆。

完成[安装](installation.md)后，激活安装 GAWorld 的 Python 环境，在终端试跑一次。**这一步无需密钥**。

```bash
python -m gaworld.group --size 50 --days 1 --no-llm
```

看到 `群体模拟完成`、`50 人`、`1 天` 和 `LLM 调用（实测）：0` 即可。这次试跑按群体推进 50 位临时居民，保留 `--no-llm` 才会跳过模型调用。要查看居民的逐时行动和压力记录，继续下面的控制台练习。

## 前置条件

- **本地用户**在工作区或源码根目录运行 `gaworld dashboard`，打开 [本地控制台](http://127.0.0.1:8766/console)。保持终端运行。已启动控制台的读者可直接继续。
- **团队用户**按 {ref}`个人密钥配置 <team-model>` 登录，选择自己的练习世界，直接从第 2 步开始。使用该世界已有的城市和居民编号。

本地用户按 {ref}`本地模型配置 <local-model>` 接入模型。新设环境变量后，从同一终端重新启动控制台。进入 **配置 → 语言模型**，在选定后端旁点 **测试连通性**，看到「通了」和响应时间后再继续。测试和正式仿真都会发送模型请求，云服务可能收费。

## 1. 创建教学城市

本例需要恰好 8 位居民，后面的[研究工作台](research.md)和[平行世界](parallel-worlds.md)也会用到他们。批量生成人口的下限为 20 人，因此这里先离线建城，再逐人加入 8 位虚构居民。

在同一个工作区新建 `tutorial_city.py`，复制下面的代码。若已有这座教学城市，直接跳到第 2 步。要另建一座，先在代码中更换城市名。

```python
from gaworld.city.agents import add_agent
from gaworld.city.create import create_city

city = create_city("教程小城", offline=True, scale="tiny")
residents = [
    ("林宁", 28, "女", "教师"), ("陈浩", 35, "男", "司机"),
    ("吴云", 43, "女", "店员"), ("李文", 51, "男", "厨师"),
    ("许乐", 26, "男", "会计"), ("周燕", 37, "女", "护士"),
    ("王松", 46, "男", "电工"), ("赵晓", 32, "女", "设计师"),
]
for name, age, gender, job in residents:
    add_agent(city, name=name, age=age, gender=gender, job=job)
```

在另一个终端进入该工作区，激活同一 Python 环境。运行脚本，核对城市列表中「教程小城」一行的 `AGENTS` 为 `8`。

```bash
python tutorial_city.py
python -m gaworld.city list
```

城市保存在 `data/cities/<slug>/`，列表的 `SLUG` 列对应目录名。刷新控制台，选择刚创建的城市。

## 2. 设置一次运行

在「控制台」的 **运行配置** 中填写下表。团队世界的城市若已固定，保留该城市并从名册选择 3 人。

| 控件 | 本例设置 | 目的 |
| --- | --- | --- |
| 城市 | 教程小城 | 使用刚创建的 8 人名册 |
| 参与居民 | 选「指定编号」，填 `1,2,3` | 只运行前 3 位居民 |
| 仿真天数与步长单位 | `1` 天 | 观察一个仿真日 |
| 长时段快进 | 关闭 | 保留日内行动轨迹 |
| 默认模型 | 刚测试成功的后端 | 生成行动等内容 |
| 高级参数 → 日程模型 | 同一个后端 | 生成当天日程 |
| 高级参数 → 实时等待 | 关闭 | 按计算速度推进 |

核对已选人数为 3，点 **保存配置**，再点 **运行仿真**。若按钮不可用，先查看运行配置下方的提示，确认编号都在当前城市的名册里。

```{raw} html
<figure class="annotated-shot">
<a class="shot-crop simulation-crop" href="_static/screenshots/simulation.png" aria-label="打开完整仿真控制台截图">
<img src="_static/screenshots/simulation.png" alt="仿真控制台的参数与运行按钮，编号对应下方操作说明">
<span class="shot-pin" style="left:2%;top:12%">1</span><span class="shot-pin" style="left:22%;top:12%">2</span><span class="shot-pin" style="left:67%;top:12%">3</span><span class="shot-pin" style="left:29%;top:74%">4</span>
</a><figcaption>图中依次标出城市、居民与时长、模型、保存与运行。当前版本的日程模型在「高级参数」中。点击查看完整截图。</figcaption>
</figure>
```

## 3. 确认运行正在推进

展开 **运行输出**，查看仿真日和居民行动。看到 `模拟完成` 后，等待任务正常退出。在回放中选择本次运行，拖动时间轴，查看 1 号居民在不同时间的行动。实际耗时取决于模型响应、居民人数和日内时间点。

- **模型报错**时，分别检查默认模型和日程模型。在[模型配置](models.md)中重新测试连接，核对密钥和模型名称。
- **只有简报，没有日内轨迹**时，检查是否开启了快进。若日志提示「确定性占位」，说明对应简报没有可用的模型输出。先检查模型配置，再决定是否重跑。
- **没有看到本次结果**时，在回放和分析页核对城市、世界和运行时间。文首的群体试跑不会生成控制台的逐时轨迹。

## 4. 读取一个结果

在本地工作区运行以下 Python 代码，查看刚才保存的配置所指向的状态文件。

```python
from pathlib import Path
from gaworld.settings import build_config

config = build_config()
state_path = Path(config["state_output_dir"]) / "agent_state_history.csv"
print(state_path.resolve())
print("状态文件已生成：", state_path.is_file())
```

文件存在后，把打印出的路径交给 {ref}`结果分析脚本 <read-one-result>`。检查 CSV 是否包含 `agent_id`、`step`、`metric` 和 `value` 四列。若能筛出 1 号居民的 `stress` 记录，并生成 `stress-agent-1.svg`，就完成了这次练习。数值会随模型和配置变化。

团队用户请在服务器的分析页选择当前世界的运行。文件由有访问权限的成员从对应世界目录读取，居民编号也要换成本次实际参加的人。

## 再运行一次会怎样

开启 `stateful` 时，普通运行会接续已有居民的记忆、状态和仿真日期。要保留独立实验，可以创建新世界或使用[平行世界对照](parallel-worlds.md)。相关概念见[城市、世界与运行](concepts.md)。

```{warning}
「定时与重置」中的 **重置并运行** 会先清除当前运行目录里的记忆、日志、状态等数据，再开始新一轮仿真。请先备份需要保留的结果。
```

## 下一步

- [回放、分析与导出](results.md) 帮你核对状态字段并绘制曲线。
- [技能与真实工作](skills-work.md) 介绍如何把技能交给居民使用。
- [研究工作台](research.md) 用这 8 位居民设计一项实验。
- [平行世界与对照实验](parallel-worlds.md) 比较同一批居民在不同条件下的变化。
