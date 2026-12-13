// The dashboard keeps recent jobs in memory and dated reports on disk.
// A report predating provenance labels may be a synthetic fixture.
const tracks = ["A", "B", "C", "D"];
const gates = {
  OK: ["已验证", "Verified"],
  UNVERIFIED: ["未验证", "Unverified"],
  UNTRUSTWORTHY: ["验证失败", "Failed check"],
};

function fromCard(card) {
  if (card?.provenance?.source !== "real" || !Object.hasOwn(gates, card.trust_gate)
      || !Number.isFinite(Date.parse(card.generated))) return null;
  return {
    date: card.generated,
    gate: card.trust_gate,
    scores: tracks.map(key => {
      const track = card.tracks?.[key];
      return track?.status === "ok" && Number.isFinite(track.score) ? track.score : null;
    }),
  };
}

function fromReport(markdown) {
  if (!/^- 数据来源: `real`(?: |$)/m.test(markdown)) return null;
  const date = markdown.match(/^- generated: ([\dT:-]+)/m)?.[1];
  const gate = markdown.match(/trust gate: ([A-Z]+)/)?.[1];
  if (!Number.isFinite(Date.parse(date)) || !Object.hasOwn(gates, gate)) return null;
  const values = new Map();
  for (const match of markdown.matchAll(/^\| ([A-D]) \|[^|]*\| ([\d.]+) \| (?:PASS|FAIL) \|/gm)) {
    const score = Number(match[2]);
    if (Number.isFinite(score)) values.set(match[1], score);
  }
  return { date, gate, scores: tracks.map(key => values.get(key) ?? null) };
}

async function api(path, init) {
  const response = await fetch("/api/" + path, { cache: "no-store", signal: AbortSignal.timeout(20000), ...init });
  if (response.status === 409 && path === "bench/run") {
    const { job } = await response.json();
    if (job?.id) return { ...job, busy: true };
  }
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

export function setupLocalRuns(t) {
  const el = id => document.getElementById(id);
  const button = el("rerun"), panel = el("run-panel"), history = el("history");
  const scores = el("scores"), status = el("run-status"), simulate = el("simulate");
  const messages = {
    loading: ["正在读取本地记录…", "Loading local records…"],
    running: ["正在重新评分，完成后自动刷新。", "Scoring saved runs. Results will refresh automatically."],
    simulating: ["正在运行 C 项对照仿真，完成后自动刷新。", "Running paired simulations for C. Results will refresh automatically."],
    noComparison: ["C 项仿真没有可评分的结果，请检查模型配置。其他分数已刷新。", "No usable C result. Check the model configuration. Other scores have been refreshed."],
    incomplete: ["已刷新分数。C 项只完成了部分因果检验。", "Scores updated. Only some causal tests in C could be evaluated."],
    busy: ["已有评测在运行，完成后会自动刷新。", "A benchmark is already running. Waiting for it to finish."],
    failed: ["本次评测失败，保留上次结果。", "This run failed. Previous scores are still available."],
    done: ["评测完成，已刷新分数。", "Benchmark complete. Scores updated."],
    missing: ["评测完成，但现有数据不足以评分。", "Run complete. Not enough data for a score."],
    empty: ["还没有可确认来源的本地分数。", "No local scores with a confirmed source yet."],
    history: ["本地历史分数 · 最新在前", "Local score history · newest first"],
    unavailable: ["暂时无法连接评测服务，请刷新分数后再试。", "Could not reach the benchmark service. Refresh scores and try again."],
    login: ["登录后可以查看历史分数。重新运行需要管理员权限。", "Sign in to view scores. Only administrators can start a run."],
    denied: ["重新运行需要管理员权限。可点「刷新分数」查看历史。", "Only administrators can start a run. Choose Refresh scores to see history."],
    partial: ["部分历史报告无法读取，已保留可用的分数。", "Some reports could not be read. Available scores are shown."],
    skipped: ["这批报告没有其他可确认来源的分数。", "No additional scores with a confirmed source in this batch."],
    joined: ["已有任务结束，已刷新历史分数。", "The existing job finished. Score history refreshed."],
  };
  let state = "loading", rows = [], remaining = [], pending = false;

  function draw(next = state) {
    state = next;
    status.textContent = t(...messages[state]);
    el("bench-login").hidden = state !== "login";
    status.classList.toggle("warning", ["failed", "unavailable", "denied", "partial", "noComparison", "incomplete"].includes(state));
    const headers = [...scores.querySelectorAll("thead th")].map(th => th.textContent);
    const body = scores.tBodies[0];
    body.replaceChildren();
    for (const row of rows) {
      const tr = body.insertRow();
      const fields = [row.date.replace("T", " "),
        ...row.scores.map(v => v == null ? "—" : v.toFixed(4).replace(/0+$/, "").replace(/\.$/, ".0")),
        t(...gates[row.gate])];
      fields.forEach((value, i) => {
        const cell = tr.insertCell();
        cell.dataset.label = headers[i];
        cell.textContent = value;
      });
    }
    scores.hidden = el("score-note").hidden = !rows.length;
    el("older").hidden = !remaining.length;
  }

  function showPanel(open) {
    panel.hidden = !open;
    history.setAttribute("aria-expanded", String(open));
    try { sessionStorage.setItem("gaworld.bench.open", open ? "1" : "0"); } catch {}
  }

  function showMode() {
    el("saved-note").hidden = button.querySelector("span").hidden = simulate.checked;
    el("live-note").hidden = button.querySelector("span:last-child").hidden = !simulate.checked;
  }

  function addRows(items) {
    for (const item of items) {
      if (item && !rows.some(row => row.date === item.date)) rows.push(item);
    }
    rows.sort((a, b) => b.date.localeCompare(a.date));
  }

  async function readOlder() {
    const names = remaining.slice(0, 6);
    const replies = await Promise.allSettled(names.map(async name =>
      fromReport((await api("bench/reports/" + encodeURIComponent(name))).markdown)));
    remaining = remaining.slice(names.length);
    addRows(replies.map(reply => reply.value));
    return replies.every(reply => reply.status === "fulfilled");
  }

  async function waitForJob(job) {
    draw(job.busy ? "busy" : job.command?.split(" ").includes("--run") ? "simulating" : "running");
    let delay = 1100;
    while (job.status === "running") {
      await new Promise(resolve => setTimeout(resolve, delay));
      job = await api("bench/jobs/" + encodeURIComponent(job.id));
      delay = Math.min(delay * 1.5, 10000);
    }
    return job;
  }

  async function update(action) {
    if (pending) return;
    pending = true;
    showPanel(true);
    panel.setAttribute("aria-busy", "true");
    simulate.disabled = button.disabled = el("refresh-local").disabled = el("older").disabled = true;
    const live = action === "run" && simulate.checked;
    draw(live ? "simulating" : action === "run" ? "running" : "loading");
    try {
      const me = await api("auth/me");
      if (me.mode !== "single" && !me.user) {
        rows = [];
        remaining = [];
        return draw("login");
      }
      if (action === "run" && me.mode !== "single" && me.user.role !== "admin") return draw("denied");
      if (action === "older") {
        const count = rows.length;
        const ok = await readOlder();
        return draw(!ok ? "partial" : rows.length === count ? "skipped" : "history");
      }
      let result, joined = false;
      if (action === "run") {
        // Model-backed simulations require an explicit opt-in for each launch.
        const payload = { kind: "bench", all: true };
        if (live) Object.assign(payload, { run: true, days: 3, seed: 42 });
        const job = await api("bench/run", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        joined = job.busy;
        result = await waitForJob(job);
      }
      // History can be temporarily unavailable even if scoring succeeded.
      let complete = true;
      async function optional(path) {
        try {
          return await api(path);
        } catch (error) {
          if (["401", "403"].includes(error.message)) throw error;
          complete = false;
          return null;
        }
      }
      const { jobs = [] } = await optional("bench/jobs") || {};
      const active = jobs.find(job => job.status === "running" && job.kind === "bench");
      if (!result && active) result = await waitForJob(active);
      const card = result?.kind === "bench" && result.status === "done" ? fromCard(result.scorecard) : null;
      const [latest, listing] = await Promise.all([optional("bench/scorecard"), optional("bench/reports")]);
      const finished = jobs.filter(job => job.kind === "bench" && job.status === "done");
      if (complete) rows = [];
      addRows([card, fromCard(latest?.bench?.scorecard), ...finished.map(job => fromCard(job.scorecard))]);
      remaining = (listing?.reports || []).filter(name => /^report_\d{8}T\d{6}\.md$/.test(name));
      draw();
      const reportsOk = await readOlder();
      if (result?.status === "failed") return draw("failed");
      if (!complete || !reportsOk) return draw(rows.length ? "partial" : "unavailable");
      if (joined) return draw("joined");
      if (card && result.scorecard.provenance.inputs?.live_run) {
        const comparison = result.scorecard.tracks?.C;
        if (comparison?.status !== "ok" || comparison.coverage === 0) return draw("noComparison");
        if (comparison.coverage < 1) return draw("incomplete");
      }
      if (card) return draw(card.scores.some(v => v !== null) ? "done" : "missing");
      draw(rows.length ? "history" : "empty");
    } catch (error) {
      if (["401", "403"].includes(error.message)) {
        rows = [];
        remaining = [];
        draw(error.message === "401" ? "login" : "denied");
      } else {
        draw("unavailable");
      }
    } finally {
      pending = false;
      panel.setAttribute("aria-busy", "false");
      if (live) {
        simulate.checked = false;
        showMode();
      }
      simulate.disabled = button.disabled = el("refresh-local").disabled = el("older").disabled = false;
    }
  }

  simulate.addEventListener("change", showMode);
  showMode();
  button.addEventListener("click", () => update("run"));
  el("refresh-local").addEventListener("click", () => update("refresh"));
  el("older").addEventListener("click", () => update("older"));
  history.addEventListener("click", () => {
    if (panel.hidden && !pending) update("refresh");
    else showPanel(panel.hidden);
  });
  el("local-bench").hidden = false;
  try { if (sessionStorage.getItem("gaworld.bench.open") === "1") update("refresh"); } catch {}
  return () => draw();
}
