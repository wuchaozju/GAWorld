
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
// 猜人局 (Read the Room) — front-end controller.
//
//   POST /api/games/guess/deal   → a resident, a dilemma and their file.
//        Free: no model is touched until a guess is committed.
//   POST /api/games/guess/answer → {round_id, guess} → what they actually
//        picked, why, and whether you had them right.
//   POST /api/games/guess/again  → one more sample from the same resident,
//        same dilemma — the consistency check.
//   GET  /api/games/guess/scoreboard → accuracy, streak, stability.
//
// No polling. Only answering and asking again use the model.

(function () {
  "use strict";

  const $ = (sel, root) => (root || document).querySelector(sel);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
  // Same subset as studio.js / app.js renderMarkdown: profile_md is Markdown
  // (## headers, **bold**, - lists, `code`), so the player has to read the
  // profile rendered, not as escaped plain text. Keep this in sync with the
  // other two renderers when the subset grows.
  function renderMarkdown(md) {
    const inline = (t) => esc(t)
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*([^*]+)\*/g, "$1<em>$2</em>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");
    const lines = String(md == null ? "" : md).replace(/\r\n?/g, "\n").split("\n");
    let html = "";
    let inList = false;
    const closeList = () => { if (inList) { html += "</ul>"; inList = false; } };
    for (const ln of lines) {
      const h = ln.match(/^(#{1,4})\s+(.*)$/);
      const li = ln.match(/^\s*[-*]\s+(.*)$/);
      if (h) {
        closeList();
        const lvl = Math.min(h[1].length + 1, 5);
        html += `<h${lvl}>${inline(h[2])}</h${lvl}>`;
      } else if (li) {
        if (!inList) { html += "<ul>"; inList = true; }
        html += `<li>${inline(li[1])}</li>`;
      } else if (ln.trim() === "") {
        closeList();
      } else {
        closeList();
        html += `<p>${inline(ln)}</p>`;
      }
    }
    closeList();
    return html;
  }
  // Same contract as city-agents.js: an unresolved key means i18n has not
  // loaded yet (the catalogue fetch can win that race), so fall back to the
  // inline text rather than rendering "vote.custom_option" at the user.
  const t = (key, fallback) => {
    const value = typeof __ === "function" ? __(key) : "";
    return !value || value === key ? fallback : value;
  };

  const state = { round: null, board: null, busy: false, maxSamples: 3, scoreRequest: 0 };

  const exporter = GAWorldGameExport.attach(() => state.round && state.round.settled && {
    game: "guess",
    label: (state.round.agent || {}).name,
    markdown: GAWorldGameExport.guess(state.round, state.board),
  });

  function init() {
    $("#gDealBtn").addEventListener("click", () => deal());
    $("#gNextBtn").addEventListener("click", () => deal());
    $("#gAgainBtn").addEventListener("click", askAgain);
    $("#gCity").addEventListener("change", () => deal());
    // The terminal variant also uses this controller, with random draws only.
    $("#gTopic")?.addEventListener("change", () => deal());
    $("#gSameBtn")?.addEventListener("click", () => deal(state.round.dilemma.id));
    document.addEventListener("locale-changed", () => {
      if (state.round) render();
      if (state.board) renderScore(state.board);
    });
    state.catalogue = loadCatalogue();
    loadScore();
    deal();
  }

  async function loadCities() {
    const sel = $("#gCity");
    const resp = await fetch("/api/city/catalogue");
    if (!resp.ok) throw new Error("HTTP " + resp.status);
    const data = await resp.json();
    const cities = data.cities || [];
    if (!cities.length) throw new Error(t("guess.empty", "暂无可选城市，请添加居民后重新发牌。"));
    sel.replaceChildren(...cities.map((city) => new Option(city.display_name || city.name || city.slug, city.slug)));
    if (cities.some((city) => city.slug === data.selected)) sel.value = data.selected;
  }

  async function loadCatalogue() {
    try {
      const resp = await fetch("/api/games/guess/catalogue");
      if (!resp.ok) return;
      const data = await resp.json();
      state.maxSamples = data.max_samples || 3;
      const topics = $("#gTopic");
      if (topics) {
        for (const topic of data.dilemmas || []) topics.add(new Option(topic.title, topic.id));
      }
    } catch (_) {
      // Random deals still work without the catalogue. The server enforces the cap.
    }
  }

  async function post(url, body) {
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await resp.json().catch(() => null);
    if (!resp.ok || !data?.id) throw new Error(data?.error || "HTTP " + resp.status);
    return data;
  }

  // -- the game -----------------------------------------------------------
  async function deal(topic = $("#gTopic")?.value) {
    if (state.busy) return;
    const wasPlaying = !!state.round;
    state.round = null;
    exporter.sync();
    $(".guess-grid").hidden = true;
    setBusy(true, "guess.dealing", "正在发牌…", $("#gDealBtn"));
    try {
      if (!$("#gCity").options.length) await Promise.all([loadCities(), state.catalogue]);
      const body = { city: $("#gCity").value };
      if (topic) body.dilemma_id = topic;
      state.round = await post("/api/games/guess/deal", body);
      render();
      setStatus("guess.your_move", "读档案，猜居民会怎么选");
      if (wasPlaying) $("#gFile").focus();
    } catch (err) {
      setStatus(null, String(err.message || err));
    } finally {
      setBusy(false);
    }
  }

  async function guess(button) {
    if (!state.round || state.round.settled || state.busy) return;
    setBusy(true, "guess.asking", "正在询问居民…");
    // Keep the selected option and its key visible while the model replies.
    button.classList.add("is-busy");
    button.setAttribute("aria-busy", "true");
    try {
      state.round = await post("/api/games/guess/answer", {
        round_id: state.round.id,
        guess: button.dataset.key,
      });
      render();
      if (!state.round.choice) setStatus("guess.missing", "有未识别的回答");
      else if (state.round.correct) setStatus("guess.hit", "猜中了");
      else setStatus("guess.miss", "没猜中");
      $("#gReveal").focus();
      loadScore();
    } catch (err) {
      setStatus(null, String(err.message || err));
    } finally {
      button.classList.remove("is-busy");
      button.removeAttribute("aria-busy");
      setBusy(false);
    }
  }

  async function askAgain() {
    if (!state.round?.settled || state.busy || exhausted()) return;
    setBusy(true, "guess.asking_again", "再问一次…", $("#gAgainBtn"));
    try {
      state.round = await post("/api/games/guess/again", { round_id: state.round.id });
      render();
      setStatus("guess.sampled", "又问了一次");
      $("#gReveal").focus();
      loadScore();
    } catch (err) {
      setStatus(null, String(err.message || err));
    } finally {
      setBusy(false);
    }
  }

  // -- rendering ----------------------------------------------------------
  function render() {
    const round = state.round;
    exporter.sync();
    if (!round) return;
    $(".guess-grid").hidden = false;
    const agent = round.agent || {};
    const meta = [agent.age ? agent.age + t("guess.age", "岁") : "", agent.gender || "", agent.job || "", agent.residence || ""]
      .filter(Boolean)
      .join(" · ");

    $("#gFile").innerHTML = gwHTML(`
      <h3>#${esc(agent.agent_id)} ${esc(agent.name)}</h3>
      <p class="meta">${esc(meta)}</p>
      <div class="file-body md-body">${agent.file ? renderMarkdown(agent.file) : `<p class="muted-line">${esc(t("guess.no_file", "暂无详细档案，可根据身份信息猜测。"))}</p>`}</div>
    `);

    $("#gDilemma").textContent = round.dilemma.text;

    const settled = round.settled;
    $("#gOptions").innerHTML = gwHTML((round.dilemma.options || [])
      .map((o) => {
        const classes = ["guess-option"];
        if (settled && o.key === round.choice) classes.push("is-theirs");
        if (settled && o.key === round.guess) classes.push("is-yours");
        return `<button type="button" class="${classes.join(" ")}" data-key="${esc(o.key)}" ${settled || state.busy ? "disabled" : ""}>
          <b>${esc(o.key)}</b> <span class="guess-choice">${esc(o.text)}</span>
          ${settled && o.key === round.guess ? `<span class="pill">${esc(t("guess.you_said", "你猜"))}</span>` : ""}
          ${settled && o.key === round.choice ? `<span class="pill is-theirs">${esc(t("guess.they_said", "居民选"))}</span>` : ""}
        </button>`;
      })
      .join(""));
    Array.from($("#gOptions").querySelectorAll("button[data-key]")).forEach((btn) => {
      btn.addEventListener("click", () => guess(btn));
    });

    const reveal = $("#gReveal");
    reveal.hidden = !settled;
    $("#gAfter").hidden = !settled;
    if (settled) {
      const samples = round.samples || [];
      const spread = new Set(samples.map((s) => s.choice));
      const verdict = !round.choice ? t("guess.missing", "有未识别的回答")
        : round.correct ? t("guess.win", "🎯 猜中了") : t("guess.lose", "🙈 没猜中");
      const consistency = samples.some((s) => !s.choice) ? t("guess.missing", "有未识别的回答")
        : spread.size === 1 ? t("guess.stable", "这几次选择相同") : t("guess.unstable", "这几次选择有变化");
      reveal.className = "guess-reveal " + (round.correct ? "is-hit" : "is-miss");
      const why = (round.why || "").trim();
      reveal.innerHTML = gwHTML(`
        <h3>${esc(verdict)}</h3>
        <p><strong>${esc(t("guess.why_tag", "首次回答的理由"))}</strong> ${esc(why || t("guess.no_reason", "未给出理由"))}</p>
        ${samples.length > 1
          ? `<p class="samples"><b>${esc(t("guess.samples", "历次选择"))}</b>
             ${samples.map((s) => esc(s.choice || "?")).join(" / ")} · ${esc(consistency)}</p>`
          : ""}
      `);
      // With a fixed topic, "next" would be identical to redrawing a resident.
      $("#gNextBtn").hidden = !!$("#gTopic")?.value;
      $("#gSameBtn")?.classList.toggle("primary", $("#gNextBtn").hidden);
    }
  }

  function exhausted() {
    const samples = (state.round && state.round.samples) || [];
    return samples.length >= state.maxSamples;
  }

  function setStatus(key, fallback) {
    const el = $("#gStatus");
    el.classList.toggle("is-error", !key);
    if (key) el.dataset.i18n = key;
    else delete el.dataset.i18n;
    el.textContent = key ? t(key, fallback) : fallback;
  }

  function setBusy(busy, key, fallback, trigger) {
    state.busy = busy;
    if (busy) {
      setStatus(key, fallback);
      if (trigger && typeof setButtonBusy === "function") {
        state.release = setButtonBusy(trigger, key, fallback);
      }
    } else {
      state.release?.();
      state.release = null;
    }
    $("#gCity").disabled = busy || !$("#gCity").options.length;
    const topics = $("#gTopic");
    if (topics) topics.disabled = busy || topics.options.length === 1;
    $("#gDealBtn").disabled = busy;
    $("#gNextBtn").disabled = busy;
    if ($("#gSameBtn")) $("#gSameBtn").disabled = busy;
    $("#gAgainBtn").disabled = busy || !state.round?.settled || exhausted();
    $("#gOptions").querySelectorAll("button").forEach((btn) => {
      btn.disabled = busy || !state.round || state.round.settled;
    });
  }

  async function loadScore() {
    const request = ++state.scoreRequest;
    try {
      const resp = await fetch("/api/games/guess/scoreboard");
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const board = await resp.json();
      if (request !== state.scoreRequest) return;
      state.board = board;
      renderScore(board);
    } catch (err) {
      if (request !== state.scoreRequest) return;
      state.board = null;
      $("#gScore").innerHTML = gwHTML(`<p class="disaster-empty is-error">${esc(String(err))}</p>`);
    }
  }

  function renderScore(board) {
    $("#gScore").innerHTML = gwHTML([
      metric(t("guess.m_accuracy", "命中率"), board.played ? Math.round(board.accuracy * 100) + "%" : "—",
        board.played ? `${board.correct}/${board.played}` : ""),
      metric(t("guess.m_streak", "连胜"), board.streak, `${t("guess.m_best", "最佳")} ${board.best_streak}`),
      metric(t("guess.m_stable", "复问一致"), board.resampled ? `${board.stable}/${board.resampled}` : "—",
        board.resampled ? t("guess.m_stable_suffix", "局") : ""),
    ].join(""));

    const ul = $("#gHistory");
    if (!board.history.length) {
      ul.innerHTML = gwHTML(`<li class="disaster-empty">${esc(t("guess.no_history", "还没玩过"))}</li>`);
      return;
    }
    ul.innerHTML = gwHTML(board.history
      .map((h) => `<li class="${h.correct ? "is-hit" : "is-miss"}">
        <span class="mark">${h.correct ? "✅" : "❌"}</span>
        <span class="who">${esc(h.name)}</span>
        <span class="meta">${esc(h.dilemma)} · ${esc(t("guess.you_said", "你猜"))} ${esc(h.guess)} · ${esc(t("guess.they_said", "居民选"))} ${esc(h.choice || "?")}</span>
      </li>`)
      .join(""));
  }

  function metric(label, value, suffix) {
    return `<div class="disaster-metric">
      <span class="label">${esc(label)}</span>
      <b>${esc(value == null ? "—" : value)}</b><span class="suffix">${esc(suffix || "")}</span>
    </div>`;
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
