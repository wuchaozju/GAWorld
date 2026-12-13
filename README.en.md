<p align="center"><img src="docs/assets/github-city.svg" width="100%" alt="GAWorld — Residents and their morning commute in a lakeside city" /></p>

<p align="center">
<a href="README.md">中文</a> ·
<a href="#quick-start">Quick start</a> ·
<a href="site/home/media/gaworld-intro-zh-music.mp4">Video (3 min, ZH)</a> ·
<a href="https://s2014628.github.io/gaworld-bench/world/">Website</a> ·
<a href="docs/README.en.md">Docs</a> ·
<a href="https://s2014628.github.io/gaworld-bench/">Bench</a>
</p>

# GAWorld · Social Simulation

**How would rush-hour restrictions affect stress across a city? Whose experience might the average hide?**

GAWorld simulates city life with generative agents. Each resident has memories, a daily schedule and a network of relationships. Replay a resident’s day, interview a group, or try different policies in parallel worlds and compare outcomes for the same people.

## Quick start

You need **Python 3.11+** and **Git**. In a virtual environment, install GAWorld and simulate one day for 50 residents **without an API key**.

```bash
python -m pip install "git+https://github.com/wuchaozju/GAWorld.git@main"
python -m gaworld.group --size 50 --days 1 --no-llm
```

Look for `群体模拟完成` (simulation complete) and `LLM 调用（实测）：0` (zero model calls). This [group simulation](docs/guides/GROUP_SIMULATION_TUTORIAL.en.md) uses a temporary population. It leaves your city’s residents untouched and produces no hourly replay.

### Open the console

```bash
gaworld dashboard
```

Keep the terminal running and open the [local console](http://127.0.0.1:8766/console). You can explore the interface without a key. To generate actions and interview responses, open **Settings → Language models**, configure a provider and select **Test connection**. Cloud providers may charge for both the test and the simulation.

The default workspace lives at `~/.local/share/gaworld/workspaces/default`. For a separate workspace, run `gaworld init ./my-world` with an empty destination, then start the dashboard from that directory. Existing workspaces keep their runtime version when you upgrade the package.

## Your first experiment

Open [Research Workbench → Parallel Worlds](http://127.0.0.1:8766/site/dashboard/research.html?tab=worlds) and choose **交通限行强度** (traffic restriction intensity). All three worlds share the same residents, model and random seed.

| World | Scenario at 7 a.m. on day 2 |
| --- | --- |
| Baseline | No traffic announcement |
| Mild restrictions | Odd and even plates alternate at rush hour. Commutes take slightly longer. |
| Strict restrictions | Major roads face strict controls. Commutes take much longer and some residents cannot get to work. |

1. **Run two days.** For a first pass, select **Fast mode**, then **Run parallel worlds**. Fast mode simplifies residents’ decisions and may still make model calls.
2. **Compare average stress.** In **Trajectory Comparison**, choose stress (`压力`). Check whether the lines already differ on day 1, then follow the gap after the announcement.
3. **Check individual outcomes.** In **Who Changed**, switch between the two restrictions. Find the residents who differ most from their baseline. The table shows each resident’s largest change, which may be in stress, mood or another measure.

**Longer commutes are a scenario assumption.** The experiment explores how simulated residents respond to the announcement. Estimating real policy effects requires independent evidence.

The [Parallel Worlds guide](docs/guides/PARALLEL_WORLDS_TUTORIAL.en.md) explains how to add a placebo, repeat the study with different seeds and read confidence intervals.

## Explore the console

| Agent Studio · Resident profile | Parallel Worlds · Rent subsidy example |
| --- | --- |
| ![Resident profile and state in Agent Studio, Chinese interface](docs/handbook/images/05-agent-studio.jpg) | ![Comparing rent subsidy scenarios in the research workbench, Chinese interface](docs/handbook/images/22-parallel-worlds.jpg) |

| What would you like to do? | Guides |
| --- | --- |
| Build a city and assign homes and jobs | [Cities](docs/guides/CITY_TUTORIAL.en.md) · [Resident profiles](docs/guides/PROJECT_GUIDE.en.md) |
| Interview residents or watch them interact | [Group interviews](docs/guides/GROUP_INTERVIEW_TUTORIAL.en.md) · [Playground](docs/guides/PLAYGROUND_TUTORIAL.en.md) |
| Study group decisions | [Organizations](docs/guides/ORGANIZATIONS_TUTORIAL.md) · [Collective intelligence](docs/guides/ORGANIZATION_INTELLIGENCE_TUTORIAL.md) (Chinese) |
| Turn a paper into a repeatable experiment | [Research Workbench](docs/guides/RESEARCH_WORKBENCH_TUTORIAL.en.md) · [Classic experiments](docs/guides/CLASSIC_EXPERIMENTS.md) (Chinese) |

**More resources**  [Tutorial](docs/guides/TUTORIAL.en.md) · [Documentation index](docs/README.en.md) · [Feature catalog (Chinese)](docs/FEATURES.md) · [Generate residents from a group (Dev)](https://github.com/wuchaozju/GAWorld/blob/Dev/docs/guides/COHORT_TUTORIAL.en.md)

## What the benchmark measures

[GAWorld Bench](https://s2014628.github.io/gaworld-bench/) reports two measures separately. **Functional validity** asks whether mechanisms such as memory and tool use work on a task. **Human validity** compares simulated responses and behavior with matched human data.

A35 and A37 use one agent per native Q&A item. Those scores cannot establish how well the system models collaboration or long-term city dynamics. The FOS mechanism and multi-role experiments each use their own protocols and counting rules.

[Human similarity benchmark design (Chinese)](docs/guides/HUMANLIKE_BENCH_TUTORIAL.md) · [System paper draft (PDF)](paper/arxiv_gaworld_system_v2/main.pdf)

## Development

```bash
git clone https://github.com/wuchaozju/GAWorld.git
cd GAWorld
python -m pip install -e ".[dev]"
python -m pytest --suite core
```

Add new subsystems through [kernel plugins](docs/dev/PLUGIN_AUTHORING.en.md). Use the [HTTP API](docs/reference/API_REFERENCE.en.md) or [external system integrations](docs/guides/EXTERNAL_SYSTEMS_TUTORIAL.en.md) to connect other software.

[Contributing](CONTRIBUTING.md) · [Report an issue](https://github.com/wuchaozju/GAWorld/issues) · [Deployment (Chinese)](docs/ops/SERVER_DEPLOYMENT.md) · [Package license metadata](pyproject.toml) (`Proprietary`)

### Contributors

<p align="center">
<a href="https://github.com/wuchaozju"><img src="https://avatars.githubusercontent.com/u/597007?v=4&amp;s=128" width="48" height="48" alt="wuchaozju" /></a>
<a href="https://github.com/s2014628"><img src="https://avatars.githubusercontent.com/u/71760715?v=4&amp;s=128" width="48" height="48" alt="s2014628" /></a>
<a href="https://github.com/justinmiller1104"><img src="https://avatars.githubusercontent.com/u/30886201?v=4&amp;s=128" width="48" height="48" alt="justinmiller1104" /></a>
<a href="https://github.com/G-luckily"><img src="https://avatars.githubusercontent.com/u/189572350?v=4&amp;s=128" width="48" height="48" alt="G-luckily" /></a>
<a href="https://github.com/Luciddreamzz"><img src="https://avatars.githubusercontent.com/u/102663609?v=4&amp;s=128" width="48" height="48" alt="Luciddreamzz" /></a>
</p>

<p align="center"><a href="https://github.com/wuchaozju">wuchaozju</a> · <a href="https://github.com/s2014628">s2014628</a> · <a href="https://github.com/justinmiller1104">justinmiller1104</a> · <a href="https://github.com/G-luckily">G-luckily</a> · <a href="https://github.com/Luciddreamzz">Luciddreamzz</a></p>

Thank you to [everyone who contributes](https://github.com/wuchaozju/GAWorld/graphs/contributors) code, reviews, documentation and bug reports.
