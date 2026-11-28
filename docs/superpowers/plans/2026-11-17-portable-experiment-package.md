# 独立可运行实验体 Implementation Plan


> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把研究工作台导出的实验包，从「必须先起 GAWorld 服务」变成「装好 gaworld 直接 `python run_experiment.py`」。

**Architecture:** 把三段与 HTTP 无关的逻辑从 `gaworld/apps/research_api.py` 和 `gaworld/apps/research_batches_api.py` 搬进 `gaworld/research/`，让网页面板与独立运行体共用同一批执行零件；实验包升到 schema 2，包内脚本缩成 20 行 shim，真实驱动在 `gaworld/research/standalone.py`。

**Tech Stack:** Python ≥ 3.11、pytest、threading.Event、hashlib/zipfile、GAWorld 并行世界引擎（子进程）

**规格：** [`docs/superpowers/specs/2026-11-17-portable-research-outputs-design.md`](../specs/2026-11-17-portable-research-outputs-design.md) §4

**前置：** 本计划是「计划 A」。计划 B（质疑 + 论文）见 `2026-11-17-research-audit-and-manuscript.md`，依赖本计划的 Task A1–A3。

---

## 文件结构

**新建**

| 文件 | 职责 |
|---|---|
| `gaworld/research/preflight.py` | 协议级跑前检查与运行兼容性。无 HTTP、无账号、无世界 |
| `gaworld/research/batch_plan.py` | 一个批次单元的协议与配置（provider × city × repeat × seed） |
| `gaworld/research/execution.py` | 「跑一个 study 到判定」的胶水。写盘、记录、进度都是调用方的事 |
| `gaworld/research/standalone.py` | 进程内独立运行体：校验包、跑格子、落盘、CLI |

**修改**

| 文件 | 改动 |
|---|---|
| `gaworld/apps/research_api.py` | `_preflight` / `_check_runtime_compatibility` / `_budget_policy` 改为委托；`_run_study` 改为调用 `execution.execute_study` |
| `gaworld/apps/research_batches_api.py` | `cell_protocol` / `cell_config` / `preflight` 改为委托 `batch_plan` |
| `gaworld/launcher.py` | 抽出 `resolve_workspace()`，`main` 改用它 |
| `gaworld/apps/world_paths.py` | `effective_config(root: str | None = None)` |
| `gaworld/research/batch_export.py` | `schema` 1 → 2；包内脚本换成 shim；删掉 `gaworld_client.py`；README 改写 |
| `gaworld/research/batch_runner.py` | 删除（逻辑移入 `gaworld/research/standalone.py`） |

**新建测试**

`tests/test_research_preflight.py`、`tests/test_research_batch_plan.py`、`tests/test_research_execution.py`、`tests/test_research_standalone.py`

---

## Task A1: 把协议级跑前检查搬出 HTTP 层

**Files:**
- Create: `gaworld/research/preflight.py`
- Modify: `gaworld/apps/research_api.py:596-611`（`_member` / `_budget_policy` / `_preflight`）、`gaworld/apps/research_api.py:1195-1211`（`_check_runtime_compatibility`）
- Test: `tests/test_research_preflight.py`

- [ ] **Step 1: 写失败的测试**

Create `tests/test_research_preflight.py`:

```python
"""The protocol-level preflight must answer the same with or without a server."""

import sys

import pytest

from gaworld.research.protocol import Protocol
from tests.test_research_batches import protocol_data


def config_for(tmp_path):
    (tmp_path / "agents.csv").write_text("agent_id,name\n1,A\n2,B\n", encoding="utf-8")
    return {
        "csv_path": str(tmp_path / "agents.csv"),
        "agent_ids": [1],
        "llm": {"providers": {"a": {"type": "openai", "model": "test-a", "api_key": "SECRET_A"}}},
    }


def test_preflight_runs_with_no_server_and_reports_a_budget(tmp_path):
    from gaworld.research import preflight as pf

    check = pf.preflight(
        Protocol.from_dict(protocol_data()),
        base_config=config_for(tmp_path),
        repo_root=str(tmp_path),
    )
    assert check["ok"], check["errors"]
    assert check["budget"]["estimated_calls"] > 0
    assert check["policy"]["call_budget"] > 0


def test_dashboard_preflight_delegates_to_the_module(tmp_path, monkeypatch):
    from gaworld.apps import research_api

    config = config_for(tmp_path)
    monkeypatch.setattr(research_api, "_base_config", lambda: config)
    monkeypatch.setattr(research_api, "_repo_root", lambda: str(tmp_path))
    through_api = research_api._preflight(Protocol.from_dict(protocol_data()))
    direct = pf.preflight(
        Protocol.from_dict(protocol_data()), base_config=config, repo_root=str(tmp_path)
    )
    assert through_api["policy"] == direct["policy"]
    assert through_api["budget"] == direct["budget"]


def test_runtime_compatibility_rejects_a_condition_that_replaces_the_population(tmp_path):
    from gaworld.research import preflight as pf

    data = protocol_data()
    data["conditions"][1]["config"] = {"agent_ids": [9]}
    with pytest.raises(ValueError):
        pf.check_runtime_compatibility(
            Protocol.from_dict(data), config_for(tmp_path), str(tmp_path)
        )
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_research_preflight.py -x -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.research.preflight'`

- [ ] **Step 3: 建 `gaworld/research/preflight.py`**

Create `gaworld/research/preflight.py`:

```python
"""Protocol-level preflight and runtime compatibility, free of HTTP.

The dashboard's preflight used to sit in ``gaworld/apps/research_api.py``,
where it reached for the request's world and the caller's account budget.
Both belong to the caller, not to the protocol, so they are arguments here.
The dashboard passes its own; an exported experiment package — which runs
with no server at all — passes the local machine's. Same checks, same
numbers, one implementation.
"""

from __future__ import annotations

import copy
from typing import Any

from gaworld.research.protocol import Protocol

__all__ = ["budget_policy", "check_runtime_compatibility", "default_agents", "preflight"]


def budget_policy(
    config: dict[str, Any],
    protocol: dict[str, Any],
    *,
    member: bool = False,
    member_limit: int | None = None,
) -> dict[str, Any]:
    """The call budget this run gets. ``member`` is the caller's business."""
    from gaworld.research.budget import resolve_budget

    return resolve_budget(config, protocol, member=member, member_limit=member_limit)


def default_agents(config: dict[str, Any], repo_root: str) -> int:
    from gaworld.research.budget import resolved_agent_ids

    return len(resolved_agent_ids(config, repo_root)) or 5


def preflight(
    protocol: Protocol,
    *,
    base_config: dict[str, Any],
    repo_root: str,
    member: bool = False,
    member_limit: int | None = None,
) -> dict[str, Any]:
    from gaworld.accounts import policy
    from gaworld.llm import credentials
    from gaworld.research import protocol as protocol_mod
    from gaworld.research.budget import budget_candidates, mode_checks

    source_config = base_config
    policy_error = ""
    try:
        budget = budget_policy(
            source_config, protocol.to_dict(), member=member, member_limit=member_limit
        )
    except ValueError as exc:
        policy_error = str(exc)
        budget = budget_policy(source_config, {}, member=member, member_limit=member_limit)
    agents = default_agents(source_config, repo_root)
    check = protocol_mod.preflight(protocol, default_agents=agents, call_budget=budget["call_budget"])
    check["budget"].update(
        http_budget=budget["http_budget"],
        maximum=budget["maximum"],
        policy_version=budget["version"],
    )
    protocol.budget = dict(check["budget"])
    if policy_error:
        check["errors"].append(policy_error)
    check["policy"] = budget
    check["modes"] = mode_checks(
        protocol, source_config, agents=agents, call_budget=budget["call_budget"]
    )
    check["candidates"] = budget_candidates(
        protocol, source_config, call_budget=budget["call_budget"], repo_root=repo_root
    )
    if member:
        # Model-generated patches are untrusted input, just like HTTP patches.
        def inspect(value: Any, path: str) -> None:
            if isinstance(value, dict) and value:
                for key, item in value.items():
                    inspect(item, f"{path}.{key}" if path else str(key))
            else:
                reason = policy.config_update_refusal(path, value)
                if reason:
                    check["errors"].append(reason)

        for condition in protocol.conditions:
            for key, value in (condition.get("config") or {}).items():
                inspect(value, str(key))
    config = copy.deepcopy(source_config)
    if protocol.sim_provider:
        routing = config.setdefault("llm", {}).setdefault("routing", {})
        routing["default"] = protocol.sim_provider
        routing["tasks"] = dict.fromkeys(routing.get("tasks") or {}, protocol.sim_provider)
    try:
        credentials.validate_launch(config)
    except ValueError as exc:
        check["errors"].append(str(exc))
    check["ok"] = not check["errors"]
    return check


def check_runtime_compatibility(
    protocol: Protocol, config: dict[str, Any], repo_root: str
) -> dict[str, Any]:
    """Reject a protocol that cannot run against this population or engine."""
    from gaworld.research.editing import validate_code_overrides
    from gaworld.research.quick import compatibility_errors, validate_sample

    for condition in protocol.conditions:
        patch = condition.get("config") or {}
        validate_code_overrides(patch)
        forbidden = set(patch) & {
            "city",
            "csv_path",
            "md_path",
            "map_path",
            "agent_ids",
            "llm",
            "long_run",
        }
        if forbidden:
            raise ValueError(
                "研究条件不能替换共享人口、模型或运行引擎：" + ", ".join(sorted(forbidden))
            )
    if protocol.mode == "daily_brief":
        errors = compatibility_errors(protocol, config)
        if errors:
            raise ValueError("；".join(errors))
    return validate_sample(protocol, config, repo_root)
```

- [ ] **Step 4: 让 `research_api` 委托给它**

In `gaworld/apps/research_api.py`, replace `_budget_policy` (line 601) with:

```python
def _member_limit() -> int | None:
    from gaworld import accounts

    store = accounts.enabled_store(_repo_root()) if _member() else None
    return store.get_setting("research_call_budget", 50_000) if store else None


def _budget_policy(config: dict[str, Any], protocol: dict[str, Any]) -> dict[str, Any]:
    from gaworld.research import preflight as pf

    return pf.budget_policy(
        config, protocol, member=_member(), member_limit=_member_limit()
    )
```

Replace `_preflight` (line 610) with:

```python
def _preflight(protocol: Any, *, base_config: dict[str, Any] | None = None) -> dict[str, Any]:
    from gaworld.research import preflight as pf

    return pf.preflight(
        protocol,
        base_config=_base_config() if base_config is None else base_config,
        repo_root=_repo_root(),
        member=_member(),
        member_limit=_member_limit(),
    )
```

Replace `_check_runtime_compatibility` (line 1195) with:

```python
def _check_runtime_compatibility(study: Any, config: dict[str, Any]) -> dict[str, Any]:
    from gaworld.research import preflight as pf
    from gaworld.research.protocol import Protocol

    return pf.check_runtime_compatibility(Protocol.from_dict(study.protocol), config, _repo_root())
```

- [ ] **Step 5: 运行测试确认通过**

Run: `pytest tests/test_research_preflight.py -x -q`
Expected: PASS (3 passed)

- [ ] **Step 6: 跑既有测试确认没改坏行为**

Run: `pytest tests/test_research_study.py tests/test_research_budget_policy.py tests/test_research_member_access.py -q`
Expected: PASS

- [ ] **Step 7: 提交**

```bash
git add gaworld/research/preflight.py gaworld/apps/research_api.py tests/test_research_preflight.py
git commit -m "refactor: move protocol preflight out of the HTTP layer"
```

---

## Task A2: 批次单元的协议与配置

**Files:**
- Create: `gaworld/research/batch_plan.py`
- Modify: `gaworld/apps/research_batches_api.py:42-114`
- Test: `tests/test_research_batch_plan.py`

- [ ] **Step 1: 写失败的测试**

Create `tests/test_research_batch_plan.py`:

```python
"""A batch cell's protocol and config are plan logic, not HTTP logic."""

import copy

import pytest

from gaworld.research import batch_plan
from gaworld.research.protocol import Protocol
from tests.test_research_batches import protocol_data


def record():
    from gaworld.research import batches

    return batches.new(protocol_data(), {"providers": ["a"], "cities": [""], "repeats": 2})


def test_cell_protocol_binds_provider_seed_and_frozen_sample():
    data = record()
    data["inputs"][""] = {
        "city": "",
        "agent_ids": [1, 2],
        "assets": {"csv_path": {"sha256": "abc"}},
        "parameters": {},
        "sample_hash": "h",
        "nonportable_hash": "n",
    }
    protocol = batch_plan.cell_protocol(data, data["cells"][0])
    assert protocol.sim_provider == "a"
    assert protocol.validity["seeds"] == [data["cells"][0]["seed"]]
    assert protocol.sample["agent_ids"] == [1, 2]
    assert protocol.sample["seed_identity"]["sha256"] == "abc"


def test_cell_config_refuses_a_model_whose_fingerprint_moved():
    data = record()
    data["inputs"][""] = {
        "city": "",
        "agent_ids": [1],
        "assets": {"csv_path": {"sha256": "abc", "path": "ignored"}},
        "parameters": {},
        "sample_hash": "h",
        "nonportable_hash": "n",
    }
    data["models"] = {"a": {"type": "openai", "model": "m"}}
    data["model_fingerprints"] = {"a": "stale"}
    base = {"llm": {"providers": {"a": {"type": "openai", "model": "m"}}}}
    with pytest.raises(ValueError):
        batch_plan.cell_config(data, data["cells"][0], base_config=base)
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_research_batch_plan.py -x -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.research.batch_plan'`

- [ ] **Step 3: 建 `gaworld/research/batch_plan.py`**

Create `gaworld/research/batch_plan.py`:

```python
"""One cell of an experiment matrix: the protocol it runs and the config it runs on.

A cell is one (provider x city x repeat x seed) combination. Everything a
cell needs is decided here, so the dashboard and an exported experiment
package build the same cell from the same record.
"""

from __future__ import annotations

import copy
from typing import Any

from gaworld.research import batch_inputs
from gaworld.research.protocol import DEFAULT_CALL_BUDGET, Protocol

__all__ = ["cell_config", "cell_protocol", "preflight"]


def cell_protocol(record: dict[str, Any], cell: dict[str, Any]) -> Protocol:
    """The protocol for one cell: its provider, its seed and its frozen sample."""
    data = copy.deepcopy(record["protocol"])
    entry = record["inputs"][cell["city"]]
    data["sim_provider"] = cell["provider"]
    data.setdefault("validity", {})["seeds"] = [cell["seed"]]
    data["sample"] = {
        "city": entry["city"],
        "agent_ids": entry["agent_ids"],
        "seed_identity": {"city": entry["city"], "sha256": entry["assets"]["csv_path"]["sha256"]},
    }
    return Protocol.from_dict(data)


def cell_config(
    record: dict[str, Any], cell: dict[str, Any], *, base_config: dict[str, Any]
) -> dict[str, Any]:
    """The engine config for one cell, with the frozen inputs applied.

    The model is checked against the fingerprint the batch was frozen with:
    a model that moved since the export is refused, never silently used.
    """
    config = batch_inputs.materialize(base_config, record["inputs"][cell["city"]])
    provider = (config.get("llm", {}).get("providers") or {}).get(cell["provider"])
    if (
        not provider
        or batch_inputs.public_model(provider) != record["models"][cell["provider"]]
        or batch_inputs.model_fingerprint(provider) != record["model_fingerprints"][cell["provider"]]
    ):
        raise ValueError("模型配置已变化或本机缺少对应模型，请恢复配置或创建新批次")
    return config


def preflight(
    record: dict[str, Any],
    *,
    base_config: dict[str, Any],
    repo_root: str,
    preflight_fn: Any = None,
) -> dict[str, Any]:
    """Everything that must hold before the batch may run.

    *preflight_fn* is the protocol-level check, asked of the layer that
    knows the caller's quota: the dashboard passes the one that applies the
    member's own call budget; an exported package runs with no server and
    has no member budget to apply, so it takes the default.
    """
    from gaworld.core.comparability import CURRENT_EPOCH
    from gaworld.research import preflight as pf
    from gaworld.research.provider_check import inspect_provider

    def check_protocol(protocol: Protocol, config: dict[str, Any]) -> dict[str, Any]:
        if preflight_fn is not None:
            return preflight_fn(protocol, config)
        return pf.preflight(protocol, base_config=config, repo_root=repo_root)

    errors, warnings, checks = [], [], []
    provider_checks = {}
    total = 0
    if record["epoch"] != CURRENT_EPOCH:
        errors.append("实验包的代码可比性版本与本机不同，请使用对应版本的 GAWorld")
    for provider in record["matrix"]["providers"]:
        result = inspect_provider(base_config, provider, local=True)
        provider_checks[provider] = result
        if result["status"] in {"unconfigured", "missing_key", "connection_failed", "model_missing"}:
            errors.append(f"模型 {provider}: {result['status']}")
    if any((base_config.get(key) or {}).get("enabled") for key in ("news", "city_news", "real_work")):
        warnings.append("外部新闻、网络及真实工作数据可能随时间变化；冻结配置不能保证外部数据完全复现。")
    for cell in record["cells"]:
        try:
            config = cell_config(record, cell, base_config=base_config)
            protocol = cell_protocol(record, cell)
            pf.check_runtime_compatibility(protocol, config, repo_root)
            check = check_protocol(protocol, config)
            total += check["budget"]["estimated_calls"]
            errors.extend(f"{cell['id']}: {error}" for error in check["errors"])
            warnings.extend(check["warnings"])
            checks.append({"cell_id": cell["id"], **check})
        except (ValueError, OSError) as exc:
            errors.append(f"{cell['id']}: {exc}")
    limit = int((base_config.get("research_workbench") or {}).get("batch_call_budget", DEFAULT_CALL_BUDGET))
    if total > limit:
        errors.append(f"批次估算调用量 {total:,} 超过上限 {limit:,}，请减少重复次数、样本或天数")
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": list(dict.fromkeys(warnings)),
        "estimated_calls": total,
        "limit": limit,
        "tasks": len(record["cells"]),
        "worlds": len(record["cells"]) * len(record["protocol"]["conditions"]),
        "checks": checks,
        "provider_checks": provider_checks,
    }
```

- [ ] **Step 4: 让 `research_batches_api` 委托给它**

In `gaworld/apps/research_batches_api.py`, replace `cell_protocol` (line 42) with:

```python
def cell_protocol(record: dict[str, Any], cell: dict[str, Any]) -> Protocol:
    from gaworld.research import batch_plan

    return batch_plan.cell_protocol(record, cell)
```

Replace `cell_config` (line 55) with:

```python
def cell_config(record: dict[str, Any], cell: dict[str, Any]) -> dict[str, Any]:
    from gaworld.research import batch_plan

    return batch_plan.cell_config(record, cell, base_config=_research()._base_config())
```

Replace `preflight` (line 67) with:

```python
def preflight(record: dict[str, Any]) -> dict[str, Any]:
    from gaworld.research import batch_plan

    return batch_plan.preflight(
        record,
        base_config=_research()._base_config(),
        repo_root=_research()._repo_root(),
        # The protocol-level check is asked of the layer that keeps the
        # caller's own quota, so the dashboard's member budget still applies.
        preflight_fn=lambda protocol, config: _research()._preflight(
            protocol, base_config=config
        ),
    )
```

**Do not let `gaworld/research/batch_plan.py` import `gaworld/apps/research_api.py`.** The library layer must not reach back into the HTTP layer — that is the whole point of this task. A member's call quota belongs to the request, so it arrives as the injected `preflight_fn` above. `tests/test_research_batch_api.py` stubs `research_api._preflight`, so injecting it is also what keeps that test's call estimate at 40 rather than 100.

Delete the now-unused `from gaworld.research.protocol import DEFAULT_CALL_BUDGET, Protocol` import's `DEFAULT_CALL_BUDGET` (keep `Protocol`, which the delegate's annotation still uses).

- [ ] **Step 5: 运行测试确认通过**

Run: `pytest tests/test_research_batch_plan.py -x -q`
Expected: PASS (2 passed)

- [ ] **Step 6: 跑既有批次测试**

Run: `pytest tests/test_research_batch_api.py tests/test_research_batch_execution.py -q`
Expected: PASS — 现有的 `api.cell_config(batch, cell)` 调用形状保持不变

- [ ] **Step 7: 提交**

```bash
git add gaworld/research/batch_plan.py gaworld/apps/research_batches_api.py tests/test_research_batch_plan.py
git commit -m "refactor: move batch cell planning out of the HTTP layer"
```

---

## Task A3: 「跑一个 study 到判定」的胶水

**Files:**
- Create: `gaworld/research/execution.py`
- Modify: `gaworld/apps/research_api.py:1317-1400`（`_run_study`）
- Test: `tests/test_research_execution.py`

- [ ] **Step 1: 写失败的测试**

Create `tests/test_research_execution.py`:

```python
"""Running a study to a verdict must not need a server."""

import pytest

from gaworld.research import execution
from gaworld.research.protocol import Protocol
from tests.test_research_batches import protocol_data


def test_execute_study_runs_the_protocol_and_judges_it(monkeypatch):
    seen = {}

    def seed_runner(spec, seed, report):
        seen["seed"] = seed
        return {"root": "output/x", "id": "x", "status": "done", "world_status": {}, "report": {}}

    monkeypatch.setattr(execution, "run_protocol", lambda protocol, **kw: [seed_runner(None, 42, None)])
    result = execution.execute_study(
        Protocol.from_dict(protocol_data()),
        seed_runner=seed_runner,
        active={},
    )
    assert "runs" in result and "evaluation" in result
    assert seen["seed"] == 42


def test_execute_study_passes_the_caller_stop_and_pause(monkeypatch):
    import threading

    stop = threading.Event()
    pause = threading.Event()
    captured = {}

    def fake_run(protocol, **kwargs):
        captured["stop"] = kwargs.get("stop")
        captured["pause"] = kwargs.get("pause")
        return []

    monkeypatch.setattr(execution, "run_protocol", fake_run)
    execution.execute_study(
        Protocol.from_dict(protocol_data()),
        seed_runner=lambda *a, **k: {},
        active={"stop": stop, "pause": pause},
    )
    assert captured["stop"] is stop
    assert captured["pause"] is pause
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_research_execution.py -x -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.research.execution'`

- [ ] **Step 3: 建 `gaworld/research/execution.py`**

Create `gaworld/research/execution.py`:

```python
"""Run one study to a verdict. No server, no record, no progress bar.

The dashboard's ``_run_study`` used to hold the whole sequence: build the
seed runner, run the protocol, judge the hypotheses. All of that is
server-independent. What the server owns is the *record* (the study file,
its stage, who may read it) and the *job* (progress, stop, pause) — so
those stay behind and the sequence moved here.

An exported experiment package calls the same function with its own paths
and gets the same numbers.
"""

from __future__ import annotations

from typing import Any

from gaworld.research.backends import run_protocol
from gaworld.research.evaluate import evaluate
from gaworld.research.protocol import Protocol

__all__ = ["execute_study"]

#: "not given" — distinct from None, which is a real answer here.
_UNSET: Any = object()


def execute_study(
    protocol: Protocol,
    *,
    seed_runner: Any,
    active: dict[str, Any],
    survey: Any = None,
    report: Any = None,
    name: str = "",
    stop: Any = _UNSET,
    pause: Any = _UNSET,
) -> dict[str, Any]:
    """Run every seed of *protocol* and judge the hypotheses.

    *seed_runner* is injected the way the dashboard already injects it, so
    a test can hand in a fake and an exported package can hand in the real
    one. *active* is the caller's handle: it carries the stop and pause
    events, and the runner writes its live handle back into it so the
    caller can stop a run in flight.

    *stop* and *pause* default to the ones on *active*. They are separate
    arguments because the dashboard resolves a stop event of its own when
    the study is not registered as active, and that event must reach the
    runner — not the one that happens to be on the dict.

    Returns ``{"runs": [...], "evaluation": {...}}``. Nothing is written to
    disk here — the record is the caller's.
    """
    runs = run_protocol(
        protocol,
        run_seed=seed_runner,
        run_survey=survey,
        report=report,
        stop=active.get("stop") if stop is _UNSET else stop,
        pause=active.get("pause") if pause is _UNSET else pause,
        name=name or protocol.title,
    )
    return {"runs": runs, "evaluation": evaluate(protocol, runs)}
```

- [ ] **Step 4: 让 `_run_study` 调用它**

In `gaworld/apps/research_api.py`, inside `_run_study` (line 1317), replace the block that runs the protocol (currently around lines 1350-1360) with:

```python
    try:
        from gaworld.research import execution

        result = execution.execute_study(
            protocol,
            seed_runner=_seed_runner(study),
            active=active,
            survey=_survey_runner(study) if protocol.kind == "composite" else None,
            report=lambda p, m: report(p * 0.85, m),
            name=study.title,
            stop=stop,
            pause=pause,
        )
        study.runs = backends.slim_runs(result["runs"])
        checkpoint()
        report(0.86, "正在判定假设…")
        study.evaluation = result["evaluation"]
        checkpoint()
```

Leave the rest of `_run_study` (the `has_comparable_data` check, the stage transitions, the interpretation, the report rendering) exactly as it is.

**Two things must not change.** `_seed_runner` stays a module-level function in `research_api.py` — many tests monkeypatch `research_api._seed_runner` (`tests/test_research_study.py`, `tests/test_research_batch_execution.py`, `tests/test_research_member_access.py`), so it must keep its name and its place. And `active["on_prepared"]` keeps working without being forwarded: `_seed_runner` captures the very same `active` dict out of `_ACTIVE_STUDIES`, so the hook still fires.

`stop` and `pause` are passed explicitly because `_run_study` resolves `stop = active.get("stop") or threading.Event()` — a study that is not registered as active gets an event of its own, and that event is what must reach the runner.

- [ ] **Step 5: 运行测试确认通过**

Run: `pytest tests/test_research_execution.py -x -q`
Expected: PASS (2 passed)

- [ ] **Step 6: 跑既有研究测试**

Run: `pytest tests/test_research_study.py tests/test_research_batch_execution.py tests/test_research_member_access.py tests/test_research_composite.py -q`
Expected: PASS — `_seed_runner` 仍是注入点，既有测试的 `monkeypatch.setattr(research_api, "_seed_runner", ...)` 继续有效

- [ ] **Step 7: 提交**

```bash
git add gaworld/research/execution.py gaworld/apps/research_api.py tests/test_research_execution.py
git commit -m "refactor: share the study execution seam between server and package"
```

---

## Task A4: 工作区解析与配置根

**Files:**
- Modify: `gaworld/launcher.py:64-100`（`main`）
- Modify: `gaworld/apps/world_paths.py:170-205`（`effective_config`）
- Test: `tests/test_research_workspace.py`

- [ ] **Step 1: 写失败的测试**

Create `tests/test_research_workspace.py`:

```python
"""The workspace is where the engine lives; the config root follows it."""

import json
import os

import pytest


def test_resolve_workspace_prefers_the_environment_variable(tmp_path, monkeypatch):
    from gaworld import launcher

    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "generative_city_sim.py").write_text("print('hi')\n", encoding="utf-8")
    monkeypatch.setenv("GAWORLD_WORKSPACE", str(workspace))
    assert launcher.resolve_workspace() == workspace.resolve()


def test_resolve_workspace_rejects_a_directory_without_the_engine(tmp_path, monkeypatch):
    from gaworld import launcher

    monkeypatch.setenv("GAWORLD_WORKSPACE", str(tmp_path))
    with pytest.raises(ValueError):
        launcher.resolve_workspace()


def test_effective_config_can_be_rooted_elsewhere(tmp_path, monkeypatch):
    from gaworld.apps import world_paths

    (tmp_path / "dashboard_config.json").write_text(
        json.dumps({"background": "rooted here"}), encoding="utf-8"
    )
    config = world_paths.effective_config(root=str(tmp_path))
    assert config["background"] == "rooted here"


def test_effective_config_without_a_root_is_unchanged():
    from gaworld.apps import world_paths

    assert world_paths.effective_config() == world_paths.effective_config(root=None)
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_research_workspace.py -x -q`
Expected: FAIL — `AttributeError: module 'gaworld.launcher' has no attribute 'resolve_workspace'`

- [ ] **Step 3: 在 `launcher.py` 抽出 `resolve_workspace()`**

In `gaworld/launcher.py`, add before `main`:

```python
def resolve_workspace() -> Path:
    """Where the engine lives: the script the worlds are forked with.

    The order is the same as the launcher's: an explicit environment
    variable, the current directory if it is a workspace, a source
    checkout, and finally a freshly unpacked runtime bundle.
    """
    selected = os.environ.get("GAWORLD_WORKSPACE", "").strip()
    if selected:
        root = Path(selected).expanduser().resolve()
        if not (root / "generative_city_sim.py").is_file():
            raise ValueError("GAWORLD_WORKSPACE must point to an initialized workspace.")
        return root
    source_root = Path(__file__).resolve().parents[1]
    if (Path.cwd() / MARKER).is_file():
        return Path.cwd().resolve()
    if (source_root / "pyproject.toml").is_file() and (source_root / "site/dashboard/index.html").is_file():
        return source_root
    return initialize_workspace(Path.home() / ".local/share/gaworld/workspaces/default")
```

Then replace the resolution block in `main` (from `source_root = Path(__file__).resolve().parents[1]` down to the `except` that returns 2) with:

```python
    try:
        root = resolve_workspace()
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 2
```

Keep the `env["PYTHONPATH"]` and `subprocess.call` lines that follow unchanged.

- [ ] **Step 4: 给 `effective_config` 加 `root` 参数**

In `gaworld/apps/world_paths.py`, replace `effective_config` (line 170) with:

```python
def effective_config(root: str | None = None) -> dict[str, Any]:
    """The configuration a fresh process would load, as of right now.

    Deliberately *not* ``deepcopy(CONFIG)``. ``CONFIG`` is assembled once at
    import and ``settings/overrides.py`` already merges the override files
    into it, so it is a snapshot that goes stale the moment the dashboard
    writes one. Reading it back told a user who had just reset a key that
    it still held its old value — the exact "the edit looks like it worked"
    failure the 配置 panel exists to prevent — because the reset emptied the
    override file while the stale copy kept the overridden value.

    So rebuild from the Python defaults and re-apply the layers in the order
    ``overrides.apply_runtime_overrides`` uses (env last, twice, so it beats
    the environment file). The dashboard layer comes from
    ``dashboard_config()`` rather than the loader's relative path, keeping
    the module path constants the single lever over where it reads.

    *root* moves where the machine-local files are read from: the dashboard
    passes nothing and gets its own repository, an exported experiment
    package passes the workspace it resolved.
    """
    from gaworld.city.config import apply_city
    from gaworld.settings.defaults import build_default_config
    from gaworld.settings.overrides import load_env_override, load_environment_config

    base = root or REPO_ROOT
    cfg = build_default_config()
    env_override = load_env_override()
    world = current_world()
    deep_update(cfg, dashboard_config(base))
    if world:
        deep_update(cfg, worlds.read_config(REPO_ROOT, world["id"]))
    deep_update(cfg, env_override)
    deep_update(cfg, load_environment_config(cfg.get("environment_config_path")))
    apply_city(cfg, root=base)
    if world:
        # Last but the environment: a world's paths beat the city's run root.
        deep_update(cfg, worlds.overrides(world["id"]))
    deep_update(cfg, env_override)
    return cfg
```

And change `dashboard_config()` (line 166) to take an optional root:

```python
def dashboard_config(root: str | None = None) -> dict[str, Any]:
    path = os.path.join(root or REPO_ROOT, "dashboard_config.json")
    return read_json_file(path, {})
```

- [ ] **Step 5: 运行测试确认通过**

Run: `pytest tests/test_research_workspace.py -x -q`
Expected: PASS (4 passed)

- [ ] **Step 6: 跑既有测试**

Run: `pytest tests/ -q -k "world_paths or dashboard or launcher"`
Expected: PASS

- [ ] **Step 7: 提交**

```bash
git add gaworld/launcher.py gaworld/apps/world_paths.py tests/test_research_workspace.py
git commit -m "feat: resolve the engine workspace and root the config at it"
```

---

## Task A5: 进程内独立运行体

**Files:**
- Create: `gaworld/research/standalone.py`
- Test: `tests/test_research_standalone.py`

- [ ] **Step 1: 写失败的测试**

Create `tests/test_research_standalone.py`:

```python
"""The exported package runs in this process, with no server anywhere."""

import hashlib
import json
from pathlib import Path

import pytest

from gaworld.research import standalone


def write_package(directory: Path, *, schema: int = 2, epoch: int | None = None) -> Path:
    from gaworld.core.comparability import CURRENT_EPOCH
    from gaworld.research import batches
    from tests.test_research_batches import protocol_data

    directory.mkdir(parents=True, exist_ok=True)
    record = batches.new(protocol_data(), {"providers": ["a"], "cities": [""], "repeats": 1})
    csv = b"agent_id,name\n1,A\n2,B\n"
    (directory / "agents.csv").write_bytes(csv)
    manifest = {
        "schema": schema,
        "epoch": CURRENT_EPOCH if epoch is None else epoch,
        "title": record["title"],
        "protocol": record["protocol"],
        "protocol_hash": record["protocol_hash"],
        "matrix": record["matrix"],
        "models": {"a": {"type": "openai", "model": "m"}},
        "model_fingerprints": {"a": "f"},
        "sample_size": 1,
        "inputs": {
            "": {
                "city": "",
                "agent_ids": [1],
                "parameters": {},
                "sample_hash": "s",
                "nonportable_hash": "n",
                "assets": {
                    "csv_path": {
                        "name": "agents.csv",
                        "sha256": hashlib.sha256(csv).hexdigest(),
                    }
                },
            }
        },
    }
    manifest["integrity"] = batches.digest(manifest)
    (directory / "experiment.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return directory


def test_load_package_checks_the_schema_and_the_integrity(tmp_path):
    good = write_package(tmp_path / "good")
    manifest, files = standalone.load_package(good)
    assert manifest["matrix"]["providers"] == ["a"]
    assert files["agents.csv"].startswith(b"agent_id")

    old = write_package(tmp_path / "old", schema=1)
    with pytest.raises(ValueError, match="schema"):
        standalone.load_package(old)

    tampered = write_package(tmp_path / "tampered")
    payload = json.loads((tampered / "experiment.json").read_text(encoding="utf-8"))
    payload["title"] = "changed"
    (tampered / "experiment.json").write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError):
        standalone.load_package(tampered)


def test_load_package_rejects_an_epoch_that_does_not_match(tmp_path):
    from gaworld.core.comparability import CURRENT_EPOCH

    package = write_package(tmp_path / "old", epoch=CURRENT_EPOCH + 1)
    with pytest.raises(ValueError, match="版本"):
        standalone.load_package(package)


def test_load_package_rejects_a_frozen_input_that_was_changed(tmp_path):
    package = write_package(tmp_path / "pkg")
    (package / "agents.csv").write_bytes(b"agent_id,name\n1,TAMPERED\n")
    with pytest.raises(ValueError, match="被修改"):
        standalone.load_package(package)


def test_load_package_refuses_an_input_that_points_outside_the_package(tmp_path):
    package = write_package(tmp_path / "pkg")
    payload = json.loads((package / "experiment.json").read_text(encoding="utf-8"))
    payload["inputs"][""]["assets"]["csv_path"]["name"] = "../escape.csv"
    payload.pop("integrity")
    payload["integrity"] = __import__("gaworld.research.batches", fromlist=["digest"]).digest(payload)
    (package / "experiment.json").write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="越界"):
        standalone.load_package(package)
```

**The run itself is not tested here.** A hand-built manifest cannot survive
`batch_inputs.materialize`: it refuses a `nonportable_hash` that does not
match the running machine's config, and it wants a real frozen `csv_path`
asset. Building a package that survives it needs the *real* exporter and the
*real* config, so the run and the `--check-only` check are tested in Task A7,
where the package comes out of `batch_export.export_zip`.

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_research_standalone.py -x -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'gaworld.research.standalone'`

- [ ] **Step 3: 建 `gaworld/research/standalone.py`**

Create `gaworld/research/standalone.py`:

```python
"""Run an exported experiment package with no GAWorld server in sight.

A package is a frozen protocol, a frozen population and a matrix of
(provider x city x repeat x seed). The dashboard runs it over HTTP; this
runs it in this process, so the package works on a machine that has GAWorld
installed and no server running.

The engine is still forked per world — two worlds in one interpreter would
share the module-level config — so what this module provides is the
*driver*: it resolves the workspace, rebuilds the config, freezes nothing
(the package is already frozen), runs one cell at a time and writes the
results down.

Nothing here talks to a server, and nothing here writes into a city bundle.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
import threading
from pathlib import Path
from typing import Any

from gaworld.core.comparability import CURRENT_EPOCH
from gaworld.research import batch_compare, batches
from gaworld.research.batch_plan import cell_config, cell_protocol
from gaworld.research.execution import execute_study

__all__ = ["check_package", "load_package", "main", "run_package"]

#: The package format this build understands. Version 1 packages drove a
#: local dashboard over HTTP; version 2 runs in-process.
SCHEMA = 2


def load_package(directory: Path) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Read a package and prove it is the one it claims to be.

    Returns ``(manifest, assets)`` where *assets* maps a file name to its
    bytes. Every check that fails raises ``ValueError`` with a message that
    says what to do about it.
    """
    directory = Path(directory)
    manifest_path = directory / "experiment.json"
    if not manifest_path.is_file():
        raise ValueError(f"没有找到实验包：{manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("实验包 manifest 必须是对象")
    if manifest.get("schema") != SCHEMA:
        raise ValueError(
            f"实验包格式为 schema {manifest.get('schema')}，本机只支持 schema {SCHEMA}；请重新导出"
        )
    if manifest.get("epoch") != CURRENT_EPOCH:
        raise ValueError("实验包的代码可比性版本与本机不一致，请使用对应版本的 GAWorld")
    integrity = manifest.pop("integrity", None)
    if integrity != batches.digest(manifest):
        raise ValueError("实验包 manifest 校验失败")
    assets: dict[str, bytes] = {}
    for city, entry in (manifest.get("inputs") or {}).items():
        for key, asset in (entry.get("assets") or {}).items():
            name = asset.get("name") or ""
            path = (directory / name).resolve()
            if not path.is_relative_to(directory.resolve()):
                raise ValueError(f"实验包输入越界：{name}")
            if not path.is_file():
                raise ValueError(f"实验包缺少输入文件：{name}")
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != asset.get("sha256"):
                raise ValueError(f"实验包输入被修改：{name}")
            assets[name] = data
    return manifest, assets


def _write_inputs(directory: Path, manifest: dict[str, Any], assets: dict[str, bytes]) -> None:
    """Put the frozen inputs where the engine will look for them."""
    for index, entry in enumerate((manifest.get("inputs") or {}).values()):
        for key, asset in (entry.get("assets") or {}).items():
            name = asset.get("name") or ""
            suffix = Path(name).suffix
            target = directory / "inputs" / str(index) / (key.replace(".", "-") + suffix)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(assets[name])
            asset["path"] = str(target)


def _record_from(manifest: dict[str, Any]) -> dict[str, Any]:
    record = batches.new(manifest["protocol"], manifest["matrix"])
    record.update(
        epoch=manifest["epoch"],
        models=manifest["models"],
        model_fingerprints=manifest["model_fingerprints"],
        sample_size=manifest.get("sample_size", 0),
        imported=True,
    )
    record["inputs"] = copy.deepcopy(manifest.get("inputs") or {})
    return record


def run_package(
    directory: Path,
    *,
    output: Path,
    repo_root: str,
    base_config: dict[str, Any] | None = None,
    only: list[str] | None = None,
    report: Any = None,
) -> dict[str, Any]:
    """Run every cell of the package and write the results down.

    *base_config* is the machine's config; without one it is rebuilt from
    the workspace. *only* restricts the run to the named cell ids.
    """
    directory = Path(directory)
    manifest, assets = load_package(directory)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    _write_inputs(output, manifest, assets)
    record = _record_from(manifest)
    if base_config is None:
        from gaworld.apps.world_paths import effective_config

        base_config = effective_config(root=repo_root)
    cells = [
        cell
        for cell in record["cells"]
        if only is None or cell["id"] in only
    ]
    for cell in cells:
        cell["status"] = "pending"
    stop = threading.Event()
    for cell in cells:
        if stop.is_set():
            cell["status"] = "cancelled"
            continue
        try:
            config = cell_config(record, cell, base_config=base_config)
            protocol = cell_protocol(record, cell)
            active = {
                "actual_provider": cell["provider"],
                "ledger": "",
                "frozen_batch": True,
                "base_config": config,
                "stop": stop,
                "pause": threading.Event(),
            }
            from gaworld.research.backends import default_seed_runner

            seed_runner = default_seed_runner(
                repo_root=repo_root,
                base_config=config,
                experiment_prefix=f"package_{cell['id']}",
                active=active,
            )
            result = execute_study(
                protocol,
                seed_runner=seed_runner,
                active=active,
                name=record["title"],
            )
            cell["status"] = "done"
            cell["result"] = result["evaluation"]
            cell["runs"] = result["runs"]
            (output / f"{cell['id']}.json").write_text(
                json.dumps(result["evaluation"], ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception as exc:  # one failed cell must not lose the others
            cell["status"] = "failed"
            cell["error"] = str(exc)
    record["status"] = (
        "done"
        if all(cell["status"] == "done" for cell in record["cells"])
        else "partial"
        if any(cell["status"] == "done" for cell in record["cells"])
        else "failed"
    )
    comparison = batch_compare.compare(record)
    (output / "batch.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output / "report.md").write_text(
        batch_compare.markdown(record, comparison), encoding="utf-8"
    )
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", help="实验包目录（含 experiment.json）")
    parser.add_argument("--output", type=Path, default=Path("results"))
    parser.add_argument("--workspace", help="含 generative_city_sim.py 的工作区")
    parser.add_argument("--only", nargs="*", help="只跑这些格子 id")
    parser.add_argument(
        "--check-only", action="store_true", help="只检查，不调用任何模型"
    )
    args = parser.parse_args(argv)
    from gaworld.launcher import resolve_workspace

    try:
        workspace = Path(args.workspace).resolve() if args.workspace else resolve_workspace()
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.check_only:
        return check_package(Path(args.package), repo_root=str(workspace))
    record = run_package(
        Path(args.package),
        output=args.output,
        repo_root=str(workspace),
        only=args.only,
    )
    print(record["status"])
    return 0 if record["status"] == "done" else 2


def check_package(
    directory: Path, *, repo_root: str, base_config: dict[str, Any] | None = None
) -> int:
    """Everything the run would refuse, without calling a model.

    This is the check a researcher runs on a new machine *before* paying for
    a single token: the package is intact, the models are configured, the
    population is present and the budget is known.

    *base_config* is the machine's config; without one it is rebuilt from
    the workspace.
    """
    from gaworld.research import batch_plan

    directory = Path(directory)
    manifest, assets = load_package(directory)
    record = _record_from(manifest)
    if base_config is None:
        from gaworld.apps.world_paths import effective_config

        base_config = effective_config(root=repo_root)
    result = batch_plan.preflight(record, base_config=base_config, repo_root=repo_root)
    for error in result["errors"]:
        print(f"✗ {error}", file=sys.stderr)
    for warning in result["warnings"]:
        print(f"! {warning}", file=sys.stderr)
    print(
        f"{result['tasks']} 个任务 · {result['worlds']} 个世界 · 预计 {result['estimated_calls']:,} 次模型调用"
    )
    if not result["ok"]:
        return 2
    print("检查通过。去掉 --check-only 即可运行。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_research_standalone.py -x -q`
Expected: PASS (5 passed)

- [ ] **Step 5: 提交**

```bash
git add gaworld/research/standalone.py tests/test_research_standalone.py
git commit -m "feat: run an exported experiment package in-process"
```

---

## Task A6: 实验包升到 schema 2

**Files:**
- Modify: `gaworld/research/batch_export.py:34-86`（`export_zip`）、`gaworld/research/batch_export.py:89-192`（`import_bundle`）、`gaworld/research/batch_export.py:195-211`（`README`）
- Delete: `gaworld/research/batch_runner.py`
- Modify: `tests/test_research_batch_export.py`

- [ ] **Step 1: 改测试**

In `tests/test_research_batch_export.py`, replace `test_export_has_runnable_python_and_no_credentials` with:

```python
def test_export_has_runnable_python_and_no_credentials(env):
    _, source, _ = env
    batch = create(source)
    archive, payload = unpack(batch)
    script = archive.read("run_experiment.py").decode()
    compile(script, "run_experiment.py", "exec")
    assert "gaworld.research.standalone" in script
    assert "GAWorldClient" not in script
    assert "gaworld_client.py" not in archive.namelist()
    assert {"README.md", "experiment.json", "run_experiment.py"} <= set(archive.namelist())
    assert "SECRET_A" not in str(payload) and "SECRET_B" not in str(payload)
    assert "/Users/" not in json.dumps(payload["bundle"])
    imported = batch_export.import_bundle(payload)
    assert imported["id"] != batch["id"]
    assert imported["protocol_hash"] == batch["protocol_hash"]
    assert imported["status"] == "draft"
    assert imported["inputs"][""]["sample_hash"] == batch["inputs"][""]["sample_hash"]
```

Replace `test_generated_script_runs_full_experiment_over_local_http` with:

```python
def test_import_refuses_a_schema_one_package(env):
    _, source, _ = env
    _, payload = unpack(create(source))
    payload["bundle"]["schema"] = 1
    with pytest.raises(ValueError, match="schema"):
        batch_export.import_bundle(payload)
```

(The old HTTP round-trip test is dropped: the package no longer speaks HTTP. The in-process round trip is covered by Task A7.)

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_research_batch_export.py -x -q`
Expected: FAIL — the script still contains `GAWorldClient`

- [ ] **Step 3: 换掉包内脚本**

In `gaworld/research/batch_export.py`, replace the two `archive.writestr` calls for `run_experiment.py` and `gaworld_client.py` (lines 73-78) with:

```python
        archive.writestr("run_experiment.py", RUNNER)
```

And add near the top of the module, after the `SUFFIX` dict:

```python
#: The package ships a shim, not a copy of the driver: the real logic lives in
#: ``gaworld.research.standalone`` so a package and the installed library can
#: never drift apart.
RUNNER = '''#!/usr/bin/env python3
"""Run this GAWorld experiment package. No dashboard server required."""

import sys
from pathlib import Path

from gaworld.research.standalone import main

if __name__ == "__main__":
    raise SystemExit(main([str(Path(__file__).resolve().parent), *sys.argv[1:]]))
'''
```

- [ ] **Step 4: 升 schema 并区分两种拒绝**

In `gaworld/research/batch_export.py`, in `export_zip`, change `manifest.update(schema=1, inputs={})` to:

```python
    manifest.update(schema=2, inputs={})
```

In `import_bundle`, replace the version check:

```python
    if manifest.get("schema") != 1 or manifest.get("epoch") != CURRENT_EPOCH:
        raise ValueError("实验包格式或代码可比性版本与本机不一致")
```

with:

```python
    if manifest.get("schema") != 2:
        raise ValueError(
            f"实验包格式为 schema {manifest.get('schema')}，本机只支持 schema 2；请重新导出"
        )
    if manifest.get("epoch") != CURRENT_EPOCH:
        raise ValueError("实验包的代码可比性版本与本机不一致，请使用对应版本的 GAWorld")
```

- [ ] **Step 5: 改写 README**

Replace the `README` constant in `gaworld/research/batch_export.py` with:

```python
README = """# GAWorld 实验包

这个包可以在**不启动 GAWorld 服务**的机器上运行。仿真在本机执行。

## 需要什么

1. 装好与来源相同版本的 GAWorld 及 requirements.txt 中的依赖。
2. 在本机配置 experiment.json 所列模型（相同 provider 名、模型和公开生成参数）；密钥只在本机设置。
3. 一个含 `generative_city_sim.py` 的工作区。装成 pip 包时用 `gaworld init <目录>` 准备；
   源码检出直接用仓库根目录；也可用 `GAWORLD_WORKSPACE` 指向已有的工作区。

## 怎么跑

```bash
python run_experiment.py                 # 跑完整批次
python run_experiment.py --check-only    # 只检查，不调用模型
python run_experiment.py --only m0-c0-r1 # 只跑指定格子
```

结果写在 `results/` 下：`batch.json`、`report.md`、每个格子的 JSON 与报告。
Ctrl-C 会请求停止并保留已完成的结果。

## 边界

- 包内没有模型密钥。
- 缺少模型或可比性版本不匹配会明确阻止运行，不会静默换模型。
- 本机代码、依赖与默认配置应与来源保持一致；冻结配置不一致时不能启动。
- 固定种子不能保证外部模型完全确定；重复运行只能描述输出波动，不构成跨种子稳健性证据。
- 仍启用外部新闻、网络或真实工作时，外部数据无法由配置快照保证完全复现。
- 完整性哈希不提供来源认证；只运行自己认可的实验协议。
- 这些是仿真稳健性分析，不能直接证明现实效力。
"""
```

- [ ] **Step 6: 删掉 `gaworld/research/batch_runner.py`**

```bash
git rm gaworld/research/batch_runner.py
```

- [ ] **Step 7: 运行测试确认通过**

Run: `pytest tests/test_research_batch_export.py -x -q`
Expected: PASS

- [ ] **Step 8: 提交**

```bash
git add gaworld/research/batch_export.py tests/test_research_batch_export.py
git rm gaworld/research/batch_runner.py
git commit -m "feat: ship experiment packages as schema 2, runnable without a server"
```

---

## Task A7: 端到端——导出 → 脱离服务跑通 → 产物齐全

**Files:**
- Create: `tests/test_research_standalone_e2e.py`

- [ ] **Step 1: 写测试**

Create `tests/test_research_standalone_e2e.py`:

```python
"""The whole round trip: export a package, run it with no server, read it back."""

import base64
import io
import json
import zipfile

import pytest

from gaworld.research import batch_export, standalone
from tests.test_research_batch_api import create
from tests.test_research_batch_api import env as batch_env

env = batch_env


def test_package_runs_in_process_and_produces_a_report(env, tmp_path, monkeypatch):
    root, source, _ = env
    exported = batch_export.export_zip(create(source))
    archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(exported["data"])))
    package = root / "package"
    archive.extractall(package)

    from gaworld.apps import research_api
    from gaworld.research import backends

    def fake_runner(spec, seed, report):
        return {
            "root": f"output/parallel_worlds/{spec.name}",
            "id": spec.name,
            "status": "done",
            # ``spec.worlds`` holds WorldSpec dataclasses, which are
            # unhashable — the status map is keyed by world id.
            "world_status": {world.id: "done" for world in spec.worlds},
            "report": {},
        }

    monkeypatch.setattr(backends, "default_seed_runner", lambda **kwargs: fake_runner)
    output = root / "results"
    record = standalone.run_package(
        package,
        output=output,
        repo_root=str(root),
        base_config=research_api._base_config(),
    )
    assert record["status"] == "done", record["cells"]
    assert (output / "batch.json").is_file()
    assert (output / "report.md").is_file()
    report = (output / "report.md").read_text(encoding="utf-8")
    assert "批次比较" in report


def test_check_only_reads_the_package_without_calling_a_model(env, tmp_path):
    """The check a researcher runs before paying for a single token."""
    root, source, config = env
    exported = batch_export.export_zip(create(source))
    archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(exported["data"])))
    package = root / "package"
    archive.extractall(package)

    from gaworld.apps import research_api

    assert standalone.check_package(
        package,
        repo_root=str(root),
        base_config=research_api._base_config(),
    ) == 0
```

- [ ] **Step 2: 运行测试**

Run: `pytest tests/test_research_standalone_e2e.py -x -q`
Expected: 若失败，按报错补齐 `standalone.run_package` 与 fixture 的接口差异；**不要**改断言来绕过。

- [ ] **Step 3: 提交**

```bash
git add tests/test_research_standalone_e2e.py
git commit -m "test: export a package and run it with no server"
```

---

## Task A8: 文档

**Files:**
- Modify: `docs/RESEARCH_WORKBENCH_TUTORIAL.md`（第 3–49 行，「多模型、多城市与重复实验批次」与「在研究者本机运行导出的实验」两节）

- [ ] **Step 1: 改写本机运行一节**

Replace the section `### 在研究者本机运行导出的实验` with:

```markdown
### 在研究者本机运行导出的实验

解压 **下载 Python 实验包** 得到 `run_experiment.py`、`experiment.json`、`inputs/` 和 `README.md`。

**本机不需要启动 GAWorld 服务**——仿真在本机直接跑。

```bash
pip install gaworld                 # 与来源相同版本
gaworld init ./gaworld-workspace    # 准备含 generative_city_sim.py 的工作区
export GAWORLD_WORKSPACE=./gaworld-workspace

python run_experiment.py --check-only    # 只检查，不调用模型
python run_experiment.py                 # 跑完整批次
python run_experiment.py --only m0-c0-r1 # 只跑一个格子
```

本机须配置同名 provider 及相同模型/公开生成参数；密钥只在本机设置。
可用 `--workspace` 直接指定工作区，或用 `GAWORLD_WORKSPACE` 环境变量。

结果写入 `results/`：`batch.json`、`report.md` 以及每个格子的 JSON 与报告。
Ctrl-C 请求停止并保留结果；已完成的格子不会因为后面的失败而丢失。

包内没有模型密钥。缺少模型或可比性版本不匹配会明确阻止运行；本机代码、依赖与默认配置也应与来源保持一致。
安全的仿真参数随包保存；不传输的服务或插件配置通过指纹检查，配置不符时不能启动。
仍启用外部新闻、网络或真实工作时，跑前检查会说明这些外部数据无法由配置快照保证完全复现。

完整性哈希不提供来源认证；只运行自己认可的实验协议。

> 实验包格式为 schema 2。schema 1 的包通过 HTTP 连接本机服务运行，已不再支持，请重新导出。
```

- [ ] **Step 2: 跑一遍教程里的命令**

Run: `python -c "import gaworld.research.standalone"` — 无输出即通过。

- [ ] **Step 3: 提交**

```bash
git add docs/RESEARCH_WORKBENCH_TUTORIAL.md
git commit -m "docs: the exported package no longer needs a local server"
```

---

## 完成判据

- [ ] `pytest tests/ -q` 全绿
- [ ] `python scripts/lint_ratchet.py` 无新增问题
- [ ] `ruff format --check gaworld/research/preflight.py gaworld/research/batch_plan.py gaworld/research/execution.py gaworld/research/standalone.py gaworld/apps/research_api.py gaworld/apps/research_batches_api.py gaworld/launcher.py gaworld/apps/world_paths.py` 通过
- [ ] 一个导出的包在**没有服务**的机器上跑出 `batch.json` 与 `report.md`
- [ ] 网页面板跑一条批次，产出的 `evaluation` 与改造前逐字段相同
