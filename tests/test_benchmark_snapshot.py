"""Check the public GAWorld Bench snapshot without fetching live results.

Use archives[].data.rows from the three summary files listed in batches.
Map score_completed, n_scored and format_failures by profile then platform.
Tools use mean_reward_completed and n_quarantined. SimBench uses
mean_total_variation_valid_only and population uses valid_only_wasserstein_normalized.
Planned counts are n_planned_sample (n_planned for tools).
"""

import json
import re
from datetime import datetime
from pathlib import Path

SNAPSHOT = Path(__file__).resolve().parents[1] / "site/home/benchmark/results.json"


def test_benchmark_snapshot_sources_and_axes():
    data = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert data["source"] == "https://gaworld-bench.zczltfe.chatgpt.site/api/results"
    assert datetime.fromisoformat(data["capturedAt"]).tzinfo is not None
    assert {k: v["source"] for k, v in data["batches"].items()} == {
        "A38": "runs/native_expansion_a38/summary.json",
        "A39": "runs/agentbench_a39/calibrated_v2/summary.json",
        "A40": "runs/human_extension_a40/summary.json",
    }
    assert all(re.fullmatch("[a-f0-9]{64}", batch["sha256"]) for batch in data["batches"].values())
    assert data["models"] == ["glm53-coding-low", "glm53-flash-coding-low", "qwen35-27b-local"]
    assert data["platforms"] == ["GAWorld", "AgentSociety2", "YuLan-OneSim"]


def test_benchmark_snapshot_comparisons():
    groups = json.loads(SNAPSHOT.read_text(encoding="utf-8"))["groups"]
    # Counts in the captured summaries, in order of comparisons, planned, scored and excluded/failed.
    expected = {
        "task": (32, 180000, 144295, 8789),
        "tools": (6, 13572, 2762, 4),
        "memory": (3, 13500, 13425, 526),
        "psych": (75, 27000, 23425, 865),
        "s2": (195, 90000, 33133, 9665),
        "simbench": (25, 121590, 33114, 10752),
        "population": (72, 67392, 33135, 2363),
    }
    assert groups.keys() == expected.keys()
    for kind, rows in groups.items():
        assert len({(row["name"], row.get("variant")) for row in rows}) == len(rows)
        planned = scored = failures = 0
        for row in rows:
            assert row["planned"] > 0
            if kind == "task":
                assert row["total"] >= row["planned"]
            assert len(row["results"]) == 3
            for model in row["results"]:
                assert len(model) == 3
                for score, count, failed in model:
                    assert 0 <= count <= row["planned"]
                    assert 0 <= failed <= (row["planned"] - count if kind == "tools" else count)
                    if count == 0 or (kind in {"simbench", "population"} and count == failed):
                        assert score is None
                    else:
                        assert 0 <= score <= 1
                    planned += row["planned"]
                    scored += count
                    failures += failed
        assert (len(rows), planned, scored, failures) == expected[kind]
