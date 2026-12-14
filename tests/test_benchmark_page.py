"""Public snapshots and the dashboard's local benchmark, without external requests."""

import csv
import json
import shutil
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from gaworld.accounts.policy import required
from gaworld.apps import bench_api, world_paths
from tests.test_dashboard_mode import http_server
from tests.test_landing_browser import landing_browser as landing_browser

PAGE = "/site/home/benchmark/index.html"
ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("width", "language", "theme"),
    [
        (320, "en", "dark"),
        (390, "zh", "light"),
        (768, "zh", "dark"),
        (1101, "en", "light"),
        (1440, "zh", "light"),
    ],
)
def test_home_opens_public_benchmark(landing_browser, width, language, theme):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": width, "height": 840}, reduced_motion="reduce")
    page.set_default_timeout(3000)
    try:
        page.add_init_script(
            f"localStorage.setItem('gaworld-language', '{language}');"
            f"localStorage.setItem('gaworld.theme', '{theme}');"
        )
        page.goto(base)
        assert page.locator(f'#research a[href="{PAGE}"]').count() == 1
        if width <= 1100:
            page.locator("#menu-toggle").click()
        requests = []
        page.on("request", lambda request: requests.append(request.url))
        page.locator(f'#main-nav a[href="{PAGE}"]').click()
        page.locator("#rows summary").first.wait_for()
        assert urlsplit(page.url).path == PAGE
        assert all(
            url.startswith(base + "/site/") and required("GET", urlsplit(url).path) == "public"
            for url in requests
        )
        assert page.locator("html").get_attribute("lang") == ("en" if language == "en" else "zh-CN")
        assert page.locator("html").get_attribute("data-theme") == theme
        assert page.locator("time").inner_text().startswith("2026-12-13 02:23")
        assert page.locator(".legend .platform").all_text_contents() == [
            "GAWorld",
            "AgentSociety2",
            "YuLan-OneSim",
        ]
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.locator("#language span").bounding_box()["height"] < 32
        page.locator("#search").fill("gsm8k")
        row = page.locator(".comparison")
        assert row.locator(".value").all_text_contents() == ["90.0%", "84.2%", "62.5%"]
        row.locator("summary").press("Enter")
        assert "120/120" in row.locator(".breakdown").inner_text()
        page.locator("#model").select_option("qwen35-27b-local")
        assert row.locator(".value").first.inner_text() == "39.2%"
        page.locator(".brand").click()
        page.wait_for_url(base + "/")
    finally:
        page.close()


def test_benchmark_filters_valid_samples_and_downloads(landing_browser):
    browser, base = landing_browser
    page = browser.new_page(viewport={"width": 390, "height": 840}, reduced_motion="reduce")
    page.set_default_timeout(3000)
    try:
        page.goto(base + PAGE)
        page.locator("#next").click()
        assert page.locator("#rows summary").first.evaluate("el => document.activeElement === el")
        page.locator("#search").fill("NoMatchingDataset")
        assert page.locator("#empty").is_visible()
        assert page.locator("#export").is_disabled()
        page.locator('.axis button[value="human"]').click()
        assert page.locator("#search").input_value() == ""
        assert page.locator("#prev").is_disabled()
        assert page.locator("#suite").input_value() == "psych"
        page.locator("#suite").select_option("simbench")
        page.locator("#search").fill("WisdomOfCrowds")
        page.locator("#language").click()
        assert page.locator("#suite").input_value() == "simbench"
        assert "Lower is better" in page.locator("#metric").inner_text()
        assert page.locator(".value").first.inner_text() == "0.247"
        assert page.locator(".coverage").first.inner_text() == "1/114 valid"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        with page.expect_download() as download:
            page.locator("#export").click()
        with download.value.path().open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == 3
        assert {x["dataset"] for x in rows} == {"WisdomOfCrowds"}
        assert (rows[0]["valid"], rows[0]["format_failures"], rows[0]["score_0_to_1"]) == (
            "1",
            "113",
            "0.247059",
        )
        page.locator("#search").fill("OSPsychBig5")
        assert page.locator(".value").first.inner_text() == "—"
        assert page.locator(".coverage").first.inner_text() == "0/250 valid"
        page.locator('.axis button[value="functional"]').click()
        page.locator("#suite").select_option("tools")
        page.locator("#model").select_option("qwen35-27b-local")
        page.locator("#search").fill("swebench")
        assert "Withdrawn" in page.locator("#rows").inner_text()
    finally:
        page.close()


def test_benchmark_snapshot_retry(landing_browser):
    browser, base = landing_browser
    page = browser.new_page()
    page.set_default_timeout(3000)
    try:
        page.route("**/benchmark/results.json", lambda route: route.fulfill(status=503), times=1)
        page.goto(base + PAGE)
        page.locator("#error").wait_for()
        assert page.locator("#explorer").is_hidden()
        page.locator("#retry").click()
        page.locator("#rows summary").first.wait_for()
        assert page.locator("#error").is_hidden()
    finally:
        page.close()


def test_public_history_refresh_deduplicates_and_preserves_selection(landing_browser):
    browser, base = landing_browser
    # Project one dataset across all models and platforms without using the external service.
    template = json.loads((ROOT / "site/home/benchmark/results.json").read_text(encoding="utf-8"))
    sample = template["groups"]["task"][0]
    template["groups"] = {"task": [sample]}
    published = "2026-12-13T15:26:35.000Z"
    cells = [
        {
            "kind": "task",
            "dataset": sample["name"],
            "profile": model,
            "platform": platform,
            "n_planned_sample": sample["planned"],
            "n_source": sample["total"],
            "n_scored": 100,
            "format_failures": 0,
            "score_completed": 0.5,
        }
        for model in template["models"]
        for platform in template["platforms"]
    ]
    feed = {
        "transport": {"receivedAt": published},
        "archives": [
            {**batch, "data": {"rows": cells if key == "A38" else []}}
            for key, batch in template["batches"].items()
        ],
    }
    page = browser.new_page()
    page.set_default_timeout(4000)
    try:
        page.route("**/benchmark/results.json", lambda route: route.fulfill(json=template))
        page.route(
            template["source"],
            lambda route: route.fulfill(json=feed, headers={"Access-Control-Allow-Origin": "*"}),
        )
        page.goto(base + PAGE)
        page.locator("#search").fill("2wiki")
        page.locator("#model").select_option("qwen35-27b-local")
        picker = page.locator("#snapshots")
        score = page.locator(".value").first
        assert score.inner_text() == "72.7%"
        picker.select_option(index=1)
        assert "2026-11-02" in picker.locator("option:checked").inner_text()
        assert score.inner_text() == "—"
        for _ in range(2):
            page.locator("#refresh-board").click()
            page.locator("#refresh-board:enabled").wait_for()
            assert picker.input_value() == published
            assert picker.locator("option").count() == 3
            assert score.inner_text() == "50.0%"
            assert page.locator("#search").input_value() == "2wiki"
            assert page.locator("#model").input_value() == "qwen35-27b-local"
        page.reload()
        assert score.inner_text() == "50.0%"
        picker.select_option(index=1)
        # A partial publication should never overwrite an earlier, complete score.
        cells.pop()
        page.locator("#refresh-board").click()
        page.locator("#refresh-board:enabled").wait_for()
        assert "保留" in page.locator("#board-status").inner_text()
        assert picker.input_value() == template["capturedAt"]
        assert score.inner_text() == "74.9%"
        with page.expect_download() as download:
            page.locator("#download-snapshot").click()
        assert json.loads(download.value.path().read_text(encoding="utf-8")) == template
    finally:
        page.close()


def test_local_access_and_concurrent_run_failure(landing_browser):
    browser, base = landing_browser
    page = browser.new_page()
    page.set_default_timeout(5000)
    job = {"kind": "bench", "id": "existing", "status": "running"}
    responses = {
        "auth/me": {"mode": "accounts", "user": {"role": "member"}},
        "bench/run": {"job": job},
        "bench/jobs/existing": {**job, "status": "failed"},
        "bench/jobs": {"jobs": []},
        "bench/scorecard": {"bench": None},
        "bench/reports": {"reports": ["report_20261002T231757.md", "report_20261002T231745.md"]},
    }
    report = "- generated: 2026-10-02T23:17:57\n- **trust gate: UNVERIFIED**\n| A | Macro | 0.4 | FAIL |"
    responses["bench/reports/report_20261002T231757.md"] = {
        "markdown": "- 数据来源: `real` · git `abc`\n" + report
    }
    responses["bench/reports/report_20261002T231745.md"] = {
        "markdown": report.replace("23:17:57", "23:17:45")
    }
    requests = []

    def reply(route):
        path = urlsplit(route.request.url).path.removeprefix("/api/")
        requests.append(path)
        route.fulfill(status=409 if path == "bench/run" else 200, json=responses[path])

    try:
        page.route("**/api/**", reply)
        page.goto(base + PAGE)
        page.locator("#rerun").click()
        page.locator('#run-panel[aria-busy="false"]').wait_for()
        assert "管理员权限" in page.locator("#run-status").inner_text()
        assert requests == ["auth/me"]
        page.locator("#refresh-local").click()
        page.locator('#run-panel[aria-busy="false"]').wait_for()
        assert page.locator("#scores tbody tr td:nth-child(2)").all_text_contents() == ["0.4"]
        assert "bench/run" not in requests
        responses["auth/me"] = {"mode": "accounts", "user": {"role": "admin"}}
        page.locator("#rerun").click()
        page.get_by_text("已有评测在运行", exact=False).wait_for()
        assert page.locator("#rerun").is_disabled()
        page.locator('#run-panel[aria-busy="false"]').wait_for()
        assert requests.count("bench/run") == 1
        assert "失败" in page.locator("#run-status").inner_text()
        assert page.locator("#rerun").is_enabled()
        assert page.locator("#scores tbody tr td:nth-child(2)").all_text_contents() == ["0.4"]
    finally:
        page.close()


def test_local_rerun_refresh_and_archived_scores(landing_browser, tmp_path, monkeypatch):
    """Exercise two real dashboard jobs, keeping CLI writes out of benchmark/results."""
    browser, _ = landing_browser
    shutil.copytree(
        ROOT / "benchmark", tmp_path / "benchmark", ignore=shutil.ignore_patterns("results", "__pycache__")
    )
    (tmp_path / "gaworld").symlink_to(ROOT / "gaworld", target_is_directory=True)
    shutil.copytree(ROOT / "site/home/benchmark", tmp_path / "site/home/benchmark")
    for asset in (
        "theme.js",
        "home/style.css",
        "brand.css",
        "city-lab.css",
        "auth/brand/gaworld-symbol-a.png",
    ):
        target = tmp_path / "site" / asset
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "site" / asset, target)
    monkeypatch.setattr(world_paths, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(world_paths, "run_root", lambda: str(tmp_path / "output"))
    monkeypatch.setattr(bench_api, "_JOBS", {})
    monkeypatch.setenv("GAWORLD_ACCOUNTS_DB", str(tmp_path / "accounts.sqlite"))
    monkeypatch.delenv("GAWORLD_DASHBOARD_TOKEN", raising=False)
    monkeypatch.delenv("GAWORLD_MULTI_USER", raising=False)
    wealth = tmp_path / "output/economy/wealth_snapshot.csv"
    wealth.parent.mkdir(parents=True)
    page = browser.new_page(viewport={"width": 320, "height": 800})
    page.set_default_timeout(12000)
    runs = []
    page.on("request", lambda req: runs.append(req.post_data_json) if req.method == "POST" else None)
    ready = page.locator('#run-panel[aria-busy="false"]')
    scores = page.locator("#scores tbody tr td:nth-child(2)")
    try:
        with http_server() as port:
            page.goto(f"http://127.0.0.1:{port}{PAGE}")
            for sample, expected in (("0.288,0.35", ["1.0"]), ("0.9,0.99", ["0.0", "1.0"])):
                wealth.write_text(f"engel_coefficient,savings_rate\n{sample}\n", encoding="utf-8")
                page.locator("#rerun").click()
                ready.wait_for()
                assert "评测完成，已刷新分数" in page.locator("#run-status").inner_text()
                assert scores.all_text_contents() == expected
            assert len(list((tmp_path / "benchmark/results/reports").glob("report_*.md"))) == 2
            # Simulate a restarted server. The first run now exists only in the report archive.
            bench_api._JOBS.clear()
            page.reload()
            ready.wait_for()
            assert scores.all_text_contents() == ["0.0", "1.0"]
            page.locator("#language").click()
            page.locator("#refresh-local").click()
            ready.wait_for()
            assert "Unverified" in page.locator("#scores").inner_text()
            assert scores.all_text_contents() == ["0.0", "1.0"]
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert runs == [{"kind": "bench", "all": True}] * 2

            # Keep the real benchmark CLI, replacing the model-backed simulator only.
            (tmp_path / "generative_city_sim.py").write_text(
                """import sys
from pathlib import Path

assert sys.argv[1] == "compare-event"
assert sys.argv[sys.argv.index("--sim-days") + 1] == "3"
assert sys.argv[sys.argv.index("--seed") + 1] == "42"
out = Path("output/comparisons") / sys.argv[sys.argv.index("--event-name") + 1]
out.mkdir(parents=True)
metrics = "metric,delta_final\\nmobility_intent,0.01\\necon_security,0.01\\nstress,0.01\\n"
(out / "comparison_metrics.csv").write_text(metrics, encoding="utf-8")
""",
                encoding="utf-8",
            )
            page.locator("#simulate").check()
            assert "costs" in page.locator("#live-note").inner_text()
            page.locator("#rerun").click()
            ready.wait_for()
            assert not page.locator("#simulate").is_checked()
            assert runs[-1] == {"kind": "bench", "all": True, "run": True, "days": 3, "seed": 42}
            assert len(list((tmp_path / "output/comparisons").iterdir())) == 4
            assert page.locator("#scores tbody tr").first.locator("td").nth(3).inner_text() != "—"
    finally:
        page.close()
