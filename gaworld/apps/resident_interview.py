"""Single-resident Studio interviews run against the requesting world's simulator."""

import json
import os
import subprocess
import sys

from gaworld.apps import residents, runs
from gaworld.apps import world_paths as paths


def resident_scope():
    world = paths.current_world() or {}
    return {"world": str(world.get("id") or ""), "city": str(paths.effective_config().get("city") or "")}


def _exchange(turn):
    if not isinstance(turn, dict) or not all(isinstance(turn.get(k), str) for k in ("question", "answer")):
        raise ValueError("Invalid interview turn")
    return {"question": turn["question"][:2000], "answer": turn["answer"][:2000]}


def _depth_context(payload, agent_id):
    history = payload.get("history", [])
    if not isinstance(history, list):
        raise ValueError("Invalid interview history")
    profile = residents.agent_profile(agent_id) or {}
    if payload["scope"] != resident_scope():
        raise ValueError("采访的世界或城市已切换，请重新载入居民。")
    context = {
        "已保存的居民档案": str(profile.get("text") or "")[:6000],
        "采访背景": str(payload.get("context") or "")[:4000],
        "最近的问答": [_exchange(turn) for turn in history[-6:]],
    }
    if payload.get("follow_up") is not None:
        context["本次追问针对的问答"] = _exchange(payload["follow_up"])
    encoded = json.dumps(context, ensure_ascii=False)
    # A long conversation must fit in a single CLI argument on Linux as well
    # as macOS. Retain the selected answer even if older history is dropped.
    while len(encoded.encode("utf-8")) > 96_000 and context["最近的问答"]:
        context["最近的问答"].pop(0)
        encoded = json.dumps(context, ensure_ascii=False)
    return encoded


def _answers(stdout):
    # The CLI prints a final JSON array after any startup messages.
    _, marker, tail = stdout.rpartition("\n[")
    try:
        rows = json.loads("[" + tail if marker else stdout)
    except ValueError:
        return []
    if not isinstance(rows, list):
        return []
    return [
        row
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("answer"), str) and row["answer"].strip()
    ]


def interview_agent(payload):
    agent_id = int(payload.get("agent_id"))
    questions = payload.get("questions") or []
    if isinstance(questions, str):
        questions = [questions]
    questions = [str(item).strip() for item in questions if str(item).strip()]
    if not questions:
        raise ValueError("At least one question is required")
    script = os.path.join(paths.REPO_ROOT, "generative_city_sim.py")
    command = [sys.executable, script, "interview", "--agent-id", str(agent_id)]
    for question in questions:
        command.append(f"--question={question}")
    # An interview reads world files, but must never replace a live hub's run,
    # token, relay, or outstanding player actions.
    env = runs.simulation_env(cluster_overrides={})
    context = payload.get("context")
    if "scope" in payload:
        context = _depth_context(payload, agent_id)
        # Pin the validated city while the child starts, even if another tab
        # changes the running city after this request has been accepted.
        overrides = json.loads(env.get("GAWORLD_CONFIG_OVERRIDES") or "{}")
        overrides["city"] = payload["scope"]["city"]
        env["GAWORLD_CONFIG_OVERRIDES"] = json.dumps(overrides, ensure_ascii=False)
    if context:
        command.append(f"--context={context}")
    try:
        result = subprocess.run(
            command,
            cwd=paths.REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=int(payload.get("timeout", 300)),
        )
    except subprocess.TimeoutExpired:
        raise ValueError("采访等待超时，请稍后重试。") from None
    return {
        "answers": _answers(result.stdout) if result.returncode == 0 else [],
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }
