
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
// 灾害模式 (Disaster Mode) — front-end controller.
//
// One run is one background job on the server (`/api/games/disaster/*`):
//
//   POST run          → {job_id}; the round is agents × stages LLM calls, far
//                       too long for a request/response, so it polls.
//   GET  jobs/<id>    → progress while running, the whole run once done.
//   GET  runs         → finished runs still in memory (sidebar history).
//
// The board is rendered from the finished run only: a stage is meaningless
// until every resident in it has answered, and a half-filled histogram would
// read as a result rather than as a work in progress. The progress bar is
// what moves during the round.

(function () {
  "use strict";

  const $ = (sel, root) => (root || document).querySelector(sel);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
  // Same contract as city-agents.js: an unresolved key means i18n has not
  // loaded yet (the catalogue fetch can win that race), so fall back to the
  // inline text rather than rendering "vote.custom_option" at the user.
  const t = (key, fallback) => {
    const value = typeof __ === "function" ? __(key) : "";
    return !value || value === key ? fallback : value;
  };

  const CUSTOM = "__custom__";

  // `city` is null until the picker loads: "" is a real city (the default
  // world), so it cannot double as "nothing selected".
  const state = {
    city: null,
    agents: [],
    picked: new Set(),
    disasters: [],
    run: null,
    jobId: null,
    // Release function returned by setButtonBusy() while the run
    // button is busy. pollJob/stopPolling read this to re-enable
    // the button when the job ends; null when at rest.
    runRelease: null,
    jobTimer: null,
  };

  const exporter = GAWorldGameExport.attach(() => state.run && {
    game: "disaster",
    label: (state.run.disaster || {}).name,
    markdown: GAWorldGameExport.disaster(state.run),
  });

  async function init() {
    $("#dRunBtn").addEventListener("click", startRun);
    $("#dPickRandom").addEventListener("click", pickRandom);
    $("#dPickNone").addEventListener("click", () => { state.picked.clear(); renderAgents(); });
    $("#dCity").addEventListener("change", () => {
      state.city = $("#dCity").value;
      state.picked.clear();
      loadAgents();
    });
    $("#dDisaster").addEventListener("change", renderDisasterHint);
    await Promise.all([loadCities().then(loadAgents), loadCatalogue()]);
    setStatus(t("disaster.idle", "还没开始"));
    loadHistory();
  }

  // -- pickers ------------------------------------------------------------
  async function loadCities() {
    const sel = $("#dCity");
    try {
      const resp = await fetch("/api/city/catalogue");
      const data = await resp.json();
      const cities = data.cities || [];
      sel.innerHTML = gwHTML(cities
        .map((c) => `<option value="${esc(c.slug)}">${esc(c.display_name || c.name || c.slug)}</option>`)
        .join(""));
      const preferred = data.selected != null ? data.selected : (cities[0] && cities[0].slug);
      if (preferred != null) sel.value = preferred;
      state.city = sel.value;
    } catch (err) {
      sel.innerHTML = gwHTML(`<option value="">${esc(String(err))}</option>`);
      state.city = "";
    }
  }

  async function loadCatalogue() {
    const sel = $("#dDisaster");
    try {
      const resp = await fetch("/api/games/disaster/catalogue");
      const data = await resp.json();
      state.disasters = data.disasters || [];
      state.maxAgents = data.max_agents || 12;
      sel.innerHTML = gwHTML(state.disasters
        .map((d) => `<option value="${esc(d.id)}">${esc(d.emoji + " " + d.name)}</option>`)
        .join("") + `<option value="${CUSTOM}">✍️ ${esc(t("disaster.custom_option", "自定义灾难…"))}</option>`);
      $("#dStageCount").max = data.max_stages || 3;
      $("#dStageCount").value = data.default_stages || 2;
      renderDisasterHint();
    } catch (err) {
      sel.innerHTML = gwHTML(`<option value="">${esc(String(err))}</option>`);
    }
  }

  function renderDisasterHint() {
    const id = $("#dDisaster").value;
    const custom = id === CUSTOM;
    $("#dCustomBlock").hidden = !custom;
    const found = state.disasters.find((d) => d.id === id);
    $("#dDisasterHint").textContent = custom
      ? t("disaster.custom_hint", "自己写：一行一幕，最多 3 幕。")
      : (found ? found.stages.map((s, i) => `第${i + 1}幕 · ${s.slice(0, 26)}…`).join("\n") : "");
  }

  async function loadAgents() {
    const list = $("#dAgents");
    if (state.city === null) return;
    list.innerHTML = gwHTML(`<li class="disaster-empty">${esc(t("disaster.loading", "加载中…"))}</li>`);
    try {
      const resp = await fetch("/api/games/agents?city=" + encodeURIComponent(state.city));
      const data = await resp.json();
      state.agents = data.agents || [];
      renderAgents();
    } catch (err) {
      list.innerHTML = gwHTML(`<li class="disaster-empty is-error">${esc(String(err))}</li>`);
    }
  }

  function renderAgents() {
    const list = $("#dAgents");
    if (!state.agents.length) {
      list.innerHTML = gwHTML(`<li class="disaster-empty">${esc(t("disaster.no_agents", "这座城市暂无居民"))}</li>`);
      $("#dPicked").textContent = "0";
      return;
    }
    list.innerHTML = gwHTML(state.agents
      .map((a) => {
        const meta = [a.age ? a.age + "岁" : "", a.gender || "", a.job || ""].filter(Boolean).join(" · ");
        const on = state.picked.has(a.id) ? " checked" : "";
        return `<li><label>
          <input type="checkbox" value="${a.id}"${on} />
          <span class="who">#${a.id} ${esc(a.name)}</span>
          <span class="meta">${esc(meta)}</span>
        </label></li>`;
      })
      .join(""));
    Array.from(list.querySelectorAll("input[type=checkbox]")).forEach((box) => {
      box.addEventListener("change", () => {
        const id = parseInt(box.value, 10);
        if (box.checked) state.picked.add(id);
        else state.picked.delete(id);
        if (state.picked.size > (state.maxAgents || 12)) {
          state.picked.delete(id);
          box.checked = false;
          setStatus(t("disaster.too_many", "最多 12 人"), true);
        }
        $("#dPicked").textContent = String(state.picked.size);
      });
    });
    $("#dPicked").textContent = String(state.picked.size);
  }

  function pickRandom() {
    const pool = state.agents.slice();
    for (let i = pool.length - 1; i > 0; i -= 1) {
      const j = Math.floor(Math.random() * (i + 1));
      [pool[i], pool[j]] = [pool[j], pool[i]];
    }
    state.picked = new Set(pool.slice(0, 6).map((a) => a.id));
    renderAgents();
  }

  // -- the run ------------------------------------------------------------
  async function startRun() {
    if (!state.picked.size) return setStatus(t("disaster.need_agents", "先选几个居民"), true);
    const id = $("#dDisaster").value;
    const body = {
      city: state.city,
      agent_ids: Array.from(state.picked),
      disaster_id: id === CUSTOM ? "" : id,
      stages: Math.max(1, parseInt($("#dStageCount").value, 10) || 2),
    };
    if (id === CUSTOM) {
      body.custom = {
        name: $("#dCustomName").value.trim(),
        stages: $("#dCustomStages").value,
      };
    }

    state.runRelease = setButtonBusy($("#dRunBtn"), "disaster.running", "推演中…");
    // Drop the previous round's board so the right column never carries
    // stale results into a freshly-started run (only the new run should
    // repaint it).
    state.run = null;
    $("#dResult").hidden = true;
    $("#dIdle").hidden = false;
    $("#dSummaryBox").hidden = true;
    $("#dSummary").textContent = "";
    $("#dOverall").innerHTML = gwHTML("");
    $("#dTimeline").innerHTML = gwHTML("");
    $("#dTitle").textContent = t("disaster.section_board", "推演");
    exporter.sync();
    setProgress(0);
    setStatus(t("disaster.running", "推演中…"));
    try {
      const resp = await fetch("/api/games/disaster/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.error || "HTTP " + resp.status);
      state.jobId = data.job_id;
      pollJob();
    } catch (err) {
      setStatus(String(err.message || err), true);
      if (state.runRelease) { state.runRelease(); state.runRelease = null; }
    }
  }

  function pollJob() {
    if (!state.jobId) return;
    clearInterval(state.jobTimer);
    state.jobTimer = setInterval(async () => {
      try {
        const resp = await fetch("/api/games/disaster/jobs/" + encodeURIComponent(state.jobId));
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        const rec = await resp.json();
        setProgress(Math.round((rec.progress || 0) * 100));
        if (rec.status === "running") {
          setStatus(rec.message || t("disaster.running", "推演中…"));
          return;
        }
        stopPolling();
        if (rec.status === "done") {
          state.run = rec.result;
          render();
          setStatus(t("disaster.done", "推演完成"));
          loadHistory();
        } else {
          setStatus(rec.error || "failed", true);
        }
      } catch (err) {
        stopPolling();
        setStatus(String(err.message || err), true);
      }
    }, 900);
  }

  function stopPolling() {
    clearInterval(state.jobTimer);
    state.jobTimer = null;
    if (state.runRelease) { state.runRelease(); state.runRelease = null; }
  }

  // -- rendering ----------------------------------------------------------
  function render() {
    const run = state.run;
    $("#dIdle").hidden = !!run;
    $("#dResult").hidden = !run;
    exporter.sync();
    if (!run) return;

    const d = run.disaster || {};
    $("#dTitle").textContent = `${d.emoji || ""} ${d.name || ""} · ${(run.agents || []).length} 人 · ${(run.stages || []).length} 幕`;

    $("#dSummaryBox").hidden = !run.summary;
    $("#dSummary").textContent = run.summary || "";

    const overall = (run.stats || {}).overall || {};
    $("#dOverall").innerHTML = gwHTML([
      metric(t("disaster.m_panic", "平均恐慌程度"), overall.avg_panic, "/ 5"),
      metric(t("disaster.m_help", "家庭外互助率"), rate(overall.help_rate), ""),
      metric(t("disaster.m_reactions", "反应人次"), overall.n, ""),
      metric(t("disaster.valid_panic", "有效恐慌评分"), overall.panic_n, ""),
      metric(t("disaster.help_fraction", "选择帮助的人次 / 有效回答数"), overall.help_n == null ? "—" : `${overall.helpers}/${overall.help_n}`, ""),
      metric(t("disaster.invalid", "无法读取的回答"), overall.invalid_n, ""),
      metric(t("disaster.m_top", "最多的选择"), topAction(overall.actions), ""),
    ].join(""));

    $("#dMethod").innerHTML = gwHTML(methodBlock(run));
    const stages = (run.stats || {}).per_stage || [];
    $("#dTimeline").innerHTML = gwHTML(stages.map((stage, index) => stageBlock(run, stage, index)).join(""));
  }

  function metric(label, value, suffix) {
    return `<div class="disaster-metric">
      <span class="label">${esc(label)}</span>
      <b>${esc(value == null ? "—" : value)}</b><span class="suffix">${esc(suffix)}</span>
    </div>`;
  }

  function topAction(actions) {
    const ranked = Object.entries(actions || {}).sort((a, b) => b[1] - a[1]);
    return ranked.length ? `${ranked[0][0]} ×${ranked[0][1]}` : "—";
  }

  function stageBlock(run, stage, index) {
    const total = stage.action_n || stage.n || 1;
    const bars = Object.entries(stage.actions || {})
      .sort((a, b) => b[1] - a[1])
      .map(([action, n]) => `<div class="disaster-bar">
        <span class="bar-label">${esc(action)}</span>
        <span class="bar-track"><i style="width:${Math.round((n / total) * 100)}%"></i></span>
        <span class="bar-n">${n}</span>
      </div>`)
      .join("");

    const cards = (run.agents || [])
      .map((person) => {
        const r = (person.reactions || [])[index];
        if (!r) return "";
        return `<article class="disaster-card">
          <header>
            <span class="name">#${person.agent_id} ${esc(person.name)}</span>
            <span class="tag">${esc(r.valid_action === false ? t("disaster.unparsed", "未解析") : r.action)}</span>
          </header>
          <p class="detail">${esc(r.detail || (r.parse_status === "invalid" ? t("disaster.invalid_reply", "系统无法读出这条回答，统计时已跳过。") : ""))}</p>
          ${(r.secondary_actions || []).length ? `<p class="detail">${esc(t("disaster.secondary", "同时还会"))}：${esc(r.secondary_actions.join("、"))}</p>` : ""}
          ${r.raw ? `<details><summary>${esc(t("disaster.diagnostics", "查看模型原始回答"))} · ${esc(t("disaster." + r.parse_status, r.parse_status))}</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(r.raw)}</pre></details>` : ""}
          ${(r.observations || []).length ? `<details><summary>${esc(t("disaster.observations", "上一幕收到的熟人消息"))} (${r.observations.length})</summary>${r.observations.map(e => `<p>#${e.from} ${esc(e.name)} · ${esc(e.label)} · ${esc(t("disaster.source_" + e.source, e.source))} · ${esc(t("disaster.channel_" + e.channel, e.channel))}：${esc(e.say || e.detail)}</p>`).join("")}</details>` : ""}
          ${r.say ? `<p class="say">「${esc(r.say)}」</p>` : ""}
          <footer>
            <span class="panic" title="${esc(t("disaster.panic", "恐慌值"))}">${r.panic == null ? "—" : "●".repeat(r.panic) + "○".repeat(5 - r.panic)}</span>
            ${r.help == null ? `<span>${esc(t("disaster.help_missing", "互助回答缺失"))}</span>` : ""}
            ${r.help ? `<span class="help">${esc(t("disaster.helping", "🤝 顾得上别人"))}</span>` : ""}
          </footer>
        </article>`;
      })
      .join("");

    return `<section class="disaster-stage">
      <header class="stage-head">
        <h4>${esc(t("disaster.stage", "第"))}${index + 1}${esc(t("disaster.stage_suffix", "幕"))}</h4>
        <span class="stage-meta">${esc(t("disaster.m_panic", "平均恐慌程度"))} ${stage.avg_panic == null ? "—" : stage.avg_panic} · ${esc(t("disaster.m_help", "家庭外互助率"))} ${rate(stage.help_rate)}</span>
      </header>
      <p class="disaster-hint">${esc(qualityLine(stage))}</p>
      <p class="stage-text">${esc(stage.text || (run.stages || [])[index] || "")}</p>
      <div class="disaster-bars">${bars}</div>
      <div class="disaster-cards">${cards}</div>
    </section>`;
  }

  function rate(value) { return value == null ? "—" : Math.round(value * 100) + "%"; }

  function qualityLine(stats) {
    if (stats.help_n == null) return t("disaster.legacy", "旧版结果未记录有效分母，可能含默认补值。");
    return `${t("disaster.help_fraction", "选择帮助的人次 / 有效回答数")} ${stats.helpers}/${stats.help_n} · ${t("disaster.valid_panic", "有效恐慌评分")} ${stats.panic_n} · ${t("disaster.invalid", "无法读取的回答")} ${stats.invalid_n || 0} · ${t("disaster.partial", "信息不全的回答")} ${stats.partial_n || 0} · ${t("disaster.repaired", "修复格式后可用")} ${stats.repaired_n || 0}`;
  }

  function methodBlock(run) {
    const definitions = run.metric_definitions || {};
    const context = run.context || {};
    const basis = Object.values(context.basis || {}).map(v => Array.isArray(v) ? v.join("、") : v).join("；");
    const edges = run.edges || [];
    return `<details open><summary>${esc(t("disaster.methods", "指标怎么算，情境和居民关系从哪里来"))}</summary>
      ${Object.entries(definitions).map(([k,v]) => `<p>${esc(t("disaster.definition_" + k, v))}</p>`).join("")}
      ${!run.metric_definitions ? `<p>${esc(t("disaster.legacy", "旧版结果未记录有效分母，可能含默认补值。"))}</p>` : ""}
      <p>${esc(t("disaster.scenario_note", "系统参考当地资料编写模拟情境。资料不足时使用通用情境，自定义剧本按原文推演。请勿将模拟内容当作灾情通报。"))} ${esc(basis || context.note || "")}</p>
      <p>${esc(t("disaster.region_source", "地域资料来源"))}：${esc(context.source || "—")}</p>
      ${(context.sources || []).map(source => `<p>${esc(typeof source === "string" ? source : [source.title, source.url].filter(Boolean).join(" · "))}</p>`).join("")}
      <p>${esc(t("disaster.network_note", "居民只能收到有联系的人在上一幕发出的消息。断网会中断远程联络。模拟假设住在同一地址的人可以当面接触，部分关系由档案推测。"))}</p>
      <ul>${edges.map(e => `<li>#${e.a} ↔ #${e.b} · ${esc(e.label)} · ${esc(t("disaster.source_" + e.source, e.source))} · ${esc(t("disaster.channel_" + e.channel, e.channel))}</li>`).join("")}</ul>
      <p>${esc(t("disaster.blocked", "因通信中断未送达的消息"))}：${(run.blocked_transmissions || []).length}</p>
      ${(run.blocked_transmissions || []).map(e => `<p>#${e.from} → #${e.to} · ${esc(t("disaster.stage", "第"))}${e.stage + 1}${esc(t("disaster.stage_suffix", "幕"))}</p>`).join("")}
    </details>`;
  }

  function setStatus(message, isError) {
    const el = $("#dStatus");
    el.className = "disaster-status" + (isError ? " is-error" : "");
    el.textContent = message;
  }

  function setProgress(pct) {
    $("#dBar").style.width = pct + "%";
    $("#dPct").textContent = pct + "%";
  }

  async function loadHistory() {
    const ul = $("#dHistory");
    try {
      const resp = await fetch("/api/games/disaster/runs");
      const data = await resp.json();
      const runs = data.runs || [];
      if (!runs.length) {
        ul.innerHTML = gwHTML(`<li class="disaster-empty">${esc(t("disaster.no_history", "还没有推演"))}</li>`);
        return;
      }
      ul.innerHTML = gwHTML(runs
        .map((r) => `<li>
          <button type="button" data-job="${esc(r.job_id)}">
            <span class="who">${esc((r.emoji || "") + " " + (r.disaster || ""))}</span>
            <span class="meta">${r.agents} ${esc(t("disaster.people", "人"))} · ${r.stages} ${esc(t("disaster.stage_suffix", "幕"))} · ${esc(t("disaster.m_panic", "平均恐慌程度"))} ${r.avg_panic}</span>
          </button>
        </li>`)
        .join(""));
      Array.from(ul.querySelectorAll("button[data-job]")).forEach((btn) => {
        btn.addEventListener("click", () => openRun(btn.getAttribute("data-job")));
      });
    } catch (err) {
      ul.innerHTML = gwHTML(`<li class="disaster-empty is-error">${esc(String(err))}</li>`);
    }
  }

  async function openRun(jobId) {
    try {
      const resp = await fetch("/api/games/disaster/jobs/" + encodeURIComponent(jobId));
      const rec = await resp.json();
      if (!resp.ok) throw new Error(rec.error || "HTTP " + resp.status);
      state.run = rec.result;
      render();
      setStatus(t("disaster.viewing", "回看已完成的推演"));
    } catch (err) {
      setStatus(String(err.message || err), true);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
