# Inspect synthetic resident actions and decisions in the console
> **类型**：使用教程 ｜ **状态**：✅ 可用 ｜ **更新**：2026-11-30 ｜ [Documentation index](../README.en.md)
> [中文](HBE_RESULTS.md) | English

## Start in the console

1. From the repository root, run `python dashboard_server.py`, open the local address it prints and go to `/console`. On a shared deployment, sign in and select a world you can manage.
2. Open the replay and analytics workbench and select the behavior engine tab. Its direct route is `/console#analytics?view=hbe`.
3. Start the offline example. It runs six synthetic residents for two simulated days with needs, decisions and community activities enabled. The list shows accessible attempts in the active world, including ones waiting for admission.
4. Select a run and a resident. Read actual start and end times in the activity timeline. Use the decisions list to inspect what the resident intended, what the executor accepted and why it declined an action. Needs, requests, fallbacks and resource usage come from the selected attempt. Some results become available only when the run publishes its files.
5. Refresh to return to your selection. Stop an active attempt when needed. An eligible attempt with committed state can be recovered into a new attempt. Download links appear for available artifacts.

The replay and analysis tabs also read existing city traces. HBE downloads use account and world permissions. The console lists the jobs it manages. A standalone CLI run writes to the directory you specified.

## Reproduce a run locally

Install the repository's Python dependencies. From the repository root, run the following command to generate a three-day offline report for 12 residents. Choose a new output directory for each run.

```sh
./tools/hbe run --config configs/hbe_p3_full.yaml --output output/hbe-demo
```

Open `report.md` for the Chinese summary. The underlying files answer different questions.

| File | What it records |
| --- | --- |
| `episodes.jsonl` | The resident's actual activities and time intervals, including episodes still open at the observation boundary. |
| `decisions.jsonl`, `receipts.jsonl` | The intended action and the executor's disposition. |
| `needs.json`, `p2.json`, `p3.json` | Last recorded needs, decision routes, fallbacks and community activity, depending on enabled features. |
| `validation.json`, `performance.json` | Hard violations, synthetic quality failures, elapsed time and lifetime peak process memory. |

```sh
./tools/hbe validate --run output/hbe-demo
./tools/hbe replay --run output/hbe-demo --output output/hbe-demo-replay
```

The offline example requires no model connection. Its sleep, participation and commitment counts describe the synthetic run. Predictions about real residents require independent evidence. [Calibration and held-out evaluation](../dev/HBE_P4.md) · [Local model acceptance](../dev/HBE_P2.md) · [Community activities and recovery](../dev/HBE_P3.md)
