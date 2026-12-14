"""Cross-context speech and corrective-feedback probes, using the production action stage."""

from __future__ import annotations

import json
from collections import defaultdict
from contextlib import ExitStack
from copy import deepcopy

import numpy as np

from gaworld.cognition.implicit_learning import SOCIAL_SCENES, SPEAK, WAIT
from gaworld.parallel.causal import bootstrap_ci
from gaworld.sim.meeting_experiment import EXPOSURES, kernel, tick, train, write_json

SCENES = {"meeting": "部门例会", "review": "项目复盘会", "community": "社区自由讨论", "lunch": "午餐闲聊"}
DOSES = (0, 1, 2, 4)
# All probes use the same day, even when probing an earlier frozen snapshot.
# This holds the RNG and elapsed time fixed across histories and doses.
PROBE_DAY = EXPOSURES + max(DOSES) + 1
RECOVERY_ARMS = {"heard": (SPEAK, 0), "continued": (SPEAK, 1), "wait": (WAIT, 0)}


def recovery_histories(interrupted, out):
    snapshots = {dose: {} for dose in DOSES}
    for arm, (action, probability) in RECOVERY_ARMS.items():
        agents = deepcopy(interrupted)
        sim = kernel(out / "retraining" / arm, probability, version=2)
        sim.bus.on("action.selected", lambda _proposal, _hook, assigned=action: assigned)
        try:
            for dose in range(max(DOSES) + 1):
                if dose:
                    for agent in agents:
                        row = tick(sim, agent, SCENES["meeting"], EXPOSURES + dose, 0)
                        state = agent["ext"]["implicit_learning"]
                        if row["_act"] != action:
                            raise RuntimeError(f"Missing assigned action in {arm} at dose {dose}")
                        expected_day = EXPOSURES if arm == "wait" else EXPOSURES + dose
                        expected_feedback = "heard" if arm == "heard" else "interrupted"
                        if state["last_tick"][0] != expected_day or state["feedback"] != expected_feedback:
                            raise RuntimeError(f"Unexpected learned history in {arm} at dose {dose}")
                if dose in snapshots:
                    snapshots[dose][arm] = deepcopy(agents)
        finally:
            sim.recorder.close()
    write_json(out / "recovery_states.json", snapshots)
    return snapshots


def probe(out, stream, name, activity, arms, seeds, *, apply_bias=True):
    """One row is one fully matched resident/seed block. Probe feedback is discarded with the copy."""
    rows = []
    for seed in range(seeds):
        with ExitStack() as stack:
            sims = {}
            for arm in arms:
                sims[arm] = kernel(out / "probes" / name / str(seed) / arm, 0.5, apply_bias, version=2)
                stack.callback(sims[arm].recorder.close)
            for copies in zip(*arms.values(), strict=True):
                agent_id = copies[0]["id"]
                observations = {}
                for (arm, sim), agent in zip(sims.items(), copies, strict=True):
                    if agent["id"] != agent_id:
                        raise ValueError("Probe arms have different resident identities")
                    result = tick(sim, deepcopy(agent), activity, PROBE_DAY, seed)
                    scores = result["_action_meta"]["scores"]
                    observations[arm] = {"action": result["_act"], "scores": scores}
                row = {
                    "cell": name,
                    "activity": activity,
                    "agent_id": agent_id,
                    "seed": seed,
                    "arms": observations,
                }
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                rows.append(row)
    return rows


def contrast(rows, treated, control):
    by_resident = defaultdict(list)
    counts = dict.fromkeys((treated, control), 0)
    started = stopped = mismatches = score_mismatches = 0
    for row in rows:
        a, b = row["arms"][treated], row["arms"][control]
        speaks, other_speaks = a["action"] == SPEAK, b["action"] == SPEAK
        counts[treated] += speaks
        counts[control] += other_speaks
        started += speaks and not other_speaks
        stopped += other_speaks and not speaks
        mismatches += a["action"] != b["action"]
        score_mismatches += a["scores"] != b["scores"]
        by_resident[row["agent_id"]].append(int(speaks) - int(other_speaks))
    effects = np.array([np.mean(deltas) for deltas in by_resident.values()])
    low, high, _ = bootstrap_ci(effects, np.random.default_rng(42))
    return {
        "treated": treated,
        "control": control,
        "pairs": len(rows),
        "speaking_counts": counts,
        "effect": float(effects.mean()),
        "resident_bootstrap_ci95": [low, high],
        "started_speaking": started,
        "stopped_speaking": stopped,
        "action_mismatches": mismatches,
        "score_mismatches": score_mismatches,
    }


def identical(result):
    return result["action_mismatches"] == result["score_mismatches"] == 0


def run(out, agents, hashes, seeds):
    protocol = {
        "protocol": "social-v2",
        "residents": len(agents),
        "input_sha256": hashes,
        "paired_seeds": list(range(seeds)),
        "initial_exposures": EXPOSURES,
        "probe_day": PROBE_DAY,
        "recovery_doses": list(DOSES),
        "recovery_assignment": RECOVERY_ARMS,
        "cues": {scene: SOCIAL_SCENES[activity].cues for scene, activity in SCENES.items()},
        "criteria": [
            "transfer: negative upper resident-bootstrap CI for each shared-cue scenario, ordered speech effects",
            "controls: identical actions and scores at lunch and with learned weights disabled",
            "recovery: identical arms before corrective feedback; positive lower CI versus waiting and continued interruption at dose 4",
            "recovery transfer: positive lower CI at project review after dose 4; equal final scores and choices with weights disabled",
        ],
    }
    write_json(out / "protocol.json", protocol)
    trained = train(agents, out, version=2)
    trajectories = recovery_histories(trained["interrupted"], out)
    transfer, transfer_vs_neutral, recovery = {}, {}, {}
    with (out / "decisions.jsonl").open("w", encoding="utf-8") as stream:
        for scene, activity in SCENES.items():
            rows = probe(out, stream, f"transfer/{scene}", activity, {**trained, "neutral": agents}, seeds)
            transfer[scene] = contrast(rows, "interrupted", "heard")
            transfer_vs_neutral[scene] = {arm: contrast(rows, arm, "neutral") for arm in trained}
        rows = probe(out, stream, "transfer/review_off", SCENES["review"], trained, seeds, apply_bias=False)
        transfer["review_off"] = contrast(rows, "interrupted", "heard")
        for dose, arms in trajectories.items():
            recovery[dose] = {}
            for scene in ("meeting", "review"):
                rows = probe(
                    out, stream, f"recovery/{dose}/{scene}", SCENES[scene], {**arms, "neutral": agents}, seeds
                )
                recovery[dose][scene] = {
                    f"heard_vs_{arm}": contrast(rows, "heard", arm)
                    for arm in ("wait", "continued", "neutral")
                }
        rows = probe(
            out, stream, "recovery/4/meeting_off", SCENES["meeting"], trajectories[4], seeds, apply_bias=False
        )
        recovery_off = {arm: contrast(rows, "heard", arm) for arm in ("wait", "continued")}
    checks = {
        "transfer": all(
            transfer[s]["resident_bootstrap_ci95"][1] < 0 for s in ("meeting", "review", "community")
        ),
        "gradient": transfer["meeting"]["effect"]
        < transfer["review"]["effect"]
        < transfer["community"]["effect"]
        < 0,
        "lunch_control": identical(transfer["lunch"]),
        "transfer_ablation": identical(transfer["review_off"]),
        "common_recovery_origin": all(
            identical(recovery[0][s][f"heard_vs_{arm}"])
            for s in ("meeting", "review")
            for arm in ("wait", "continued")
        ),
        "recovery": all(
            recovery[4]["meeting"][f"heard_vs_{arm}"]["resident_bootstrap_ci95"][0] > 0
            for arm in ("wait", "continued")
        ),
        "recovery_transfer": recovery[4]["review"]["heard_vs_wait"]["resident_bootstrap_ci95"][0] > 0,
        "recovery_ablation": all(identical(result) for result in recovery_off.values()),
    }
    return {
        **protocol,
        "transfer": transfer,
        "transfer_vs_neutral": transfer_vs_neutral,
        "recovery": recovery,
        "recovery_ablation": recovery_off,
        "checks": checks,
        "passed": all(checks.values()),
    }
