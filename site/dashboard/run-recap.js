/* One dialog per console, even while the simulation pane is hidden. The
 * standalone dashboard uses the identical renderer and polling contract. */
(() => {
  "use strict";
  try {
    if (window !== window.parent && window.parent.GAWorldRecap) {
      window.GAWorldRecap = window.parent.GAWorldRecap;
      return;
    }
  } catch (_) { /* The embedding origin does not host the console. */ }

  const shell = !!document.querySelector(".console-bar");
  const frame = () => document.querySelector('iframe[title="dashboard"]');
  const dashboard = () => shell ? frame()?.contentDocument : document;
  const dialog = document.createElement("dialog");
  dialog.id = "runRecapDialog";
  dialog.setAttribute("aria-labelledby", "runRecapTitle");
  dialog.innerHTML = `
    <header>
      <svg viewBox="0 0 36 36" aria-hidden="true"><circle cx="18" cy="18" r="16"/><path/></svg>
      <div><h2 id="runRecapTitle"></h2><p id="runRecapWhen"></p></div>
      <button type="button" id="closeRunRecap" autofocus>×</button>
    </header>
    <div class="recap-scroll" tabindex="0"></div>
    <footer>
      <button type="button" id="recapLog"></button>
      <div>
        <button type="button" id="recapReplay"></button>
        <button type="button" id="recapDone"></button>
      </div>
    </footer>`;
  document.body.appendChild(dialog);
  const find = selector => dialog.querySelector(selector);
  const body = find(".recap-scroll");
  const append = (parent, tag, text, cls) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    parent.appendChild(node);
    return node;
  };
  const pending = [];
  const seen = new Set();
  let latest, current, simulationId, scope, expected, activeCity, cities = [];
  let openLog = false;

  function duration(seconds) {
    if (!Number.isFinite(seconds)) return "—";
    if (seconds < 1) return __("recap.under_second");
    const s = Math.round(seconds);
    return [s >= 3600 && __f("recap.hours", { n: Math.floor(s / 3600) }),
      s >= 60 && __f("recap.minutes", { n: Math.floor(s / 60) % 60 }),
      s < 3600 && __f("recap.seconds", { n: s % 60 })].filter(Boolean).join(" ");
  }

  function renderSummary(run) {
    const data = run.summary;
    const measured = !!data;
    const stats = append(body, "dl", null, "recap-stats");
    for (const [label, value] of [
      [measured ? "recap.residents" : "recap.planned_residents", measured ? data.residents : run.requested_residents],
      [measured ? "recap.days" : "recap.planned_days", measured ? data.days : run.requested_days],
      ["recap.events", data?.events_total], ["recap.elapsed", duration(run.elapsed_seconds)],
    ]) {
      const cell = append(stats, "div");
      append(cell, "dt", __(label));
      append(cell, "dd", value ?? "—");
    }
    if (run.outcome === "failed") {
      append(body, "p", __f("recap.error", { code: run.returncode }), "recap-warning");
    }
    if (!measured) {
      append(body, "p", __("recap.missing"), "recap-hint");
      return;
    }
    if (!data.complete) append(body, "p", __("recap.partial"), "recap-hint");
    if (run.distributed) append(body, "p", __("recap.hub"), "recap-hint");
    if (data.days) {
      const period = data.days === 1 ? __f("recap.day", { day: data.first_day })
        : __f("recap.span", { first: data.first_day, last: data.last_day });
      const breakdown = __f("recap.breakdown", {
        period, life: data.life_count, env: data.environment_count,
      });
      append(body, "p", breakdown, "recap-line");
    }

    const changes = (data.changes || []).filter(row => Number.isFinite(row.before) && Number.isFinite(row.after));
    if (changes.length) {
      const group = append(body, "div", null, "recap-changes");
      append(group, "b", __("recap.averages"));
      for (const row of changes) {
        const labels = { emotion: "recap.emotion", mood: "recap.emotion", stress: "recap.stress", energy: "recap.energy" };
        const name = labels[row.key] ? __(labels[row.key]) : row.key;
        append(group, "span", name + " " + row.before.toFixed(2) + " → " + row.after.toFixed(2));
      }
    }
    if (data.activities?.length) {
      const line = append(body, "div", null, "recap-activities");
      append(line, "b", __("recap.activities"));
      for (const item of data.activities) append(line, "span", item.name + " × " + item.count);
    }

    const heading = append(body, "h3", __("recap.highlights"));
    const events = data.events || [];
    if (data.events_total > events.length) {
      append(heading, "small", __f("recap.selection", { shown: events.length, total: data.events_total }));
    }
    if (!events.length) {
      append(body, "p", __("recap.none"), "recap-hint");
      return;
    }
    const list = append(body, "ol", null, "recap-events");
    for (const event of events) {
      const row = append(list, "li");
      const label = append(row, "div", null, "recap-date");
      append(label, "span", __f("recap.day", { day: event.day }));
      append(label, "small", __(event.kind === "life" ? "recap.life" : "recap.environment"), event.kind === "life" ? "life" : "");
      const block = append(row, "div");
      append(block, "strong", event.title);
      const people = event.people || [];
      if (people.length || event.affected > 0) {
        const names = people.join(getLocale() === "en" ? ", " : "、");
        const text = event.affected > people.length
          ? __f("recap.affected", { names, n: event.affected }) : names;
        append(block, "span", text);
      }
      if (event.detail && event.detail !== event.title) append(block, "p", event.detail);
    }
  }

  function refreshLinks() {
    // Both links lead to the current simulator's files, never an older run.
    const linked = current?.id === simulationId;
    find("#recapLog").hidden = !linked;
    const sameCity = activeCity == null || activeCity === (current?.city || "");
    find("#recapReplay").hidden = !linked || !sameCity || current?.outcome !== "completed" || !current?.summary?.days;
  }

  function render() {
    const run = current;
    const outcome = run.outcome;
    dialog.dataset.outcome = outcome;
    find("header path").setAttribute("d", outcome === "completed" ? "m10 18 5 5 11-11"
      : outcome === "stopped" ? "M13 13h10v10H13z" : "M18 10v10m0 5v1");
    find("#runRecapTitle").textContent = __(outcome === "completed" ? "recap.completed"
      : outcome === "stopped" ? "recap.stopped" : "recap.failed");
    const city = cities.find(item => item.slug === run.city);
    const mode = run.summary && __(run.summary.coarse ? "sim.fast_mode" : "sim.tick_mode");
    find("#runRecapWhen").textContent = [
      city?.display_name || city?.name || run.city || __("recap.default"), mode, run.ended_at,
    ].filter(Boolean).join(" · ");
    find("#closeRunRecap").setAttribute("aria-label", __("world.close"));
    find("#recapDone").textContent = __("recap.done");
    find("#recapLog").textContent = __("sim.view_run_log");
    find("#recapReplay").textContent = __("nav.analytics") + " ↗";
    refreshLinks();
    body.replaceChildren();
    renderSummary(run);
  }

  function showNext() {
    if (dialog.open || !pending.length) return;
    current = pending.shift();
    render();
    dialog.showModal();
    body.scrollTop = 0;
  }

  function remember(key, value) {
    try {
      if (value) sessionStorage.setItem(key, value);
      else sessionStorage.removeItem(key);
    } catch (_) { /* Session storage can be disabled. */ }
  }
  function recall(key) {
    try { return sessionStorage.getItem(key); } catch (_) { return null; }
  }

  function observe(status, config) {
    if (!Array.isArray(status.recaps)) return;
    if (config) {
      cities = config.cities || [];
      activeCity = config.city || "";
    }
    const nextScope = status.recap_scope || "default";
    const initial = nextScope !== scope;
    if (initial) {
      scope = nextScope;
      seen.clear();
      pending.length = 0;
      latest = null;
      if (dialog.open) dialog.close();
    }
    simulationId = status.simulation_id;
    const key = "gaworld.recap." + scope;
    const records = status.recaps;
    // First load is a baseline. A launch followed by a reload, including a
    // Studio handoff, still gets its result even if it finished immediately.
    const previous = initial && recall(key);
    const from = initial ? records.findIndex(run => run.id === previous) : -1;
    const awaited = expected || recall(key + ".live");
    for (const [index, run] of records.entries()) {
      if (!run.id || seen.has(run.id)) continue;
      seen.add(run.id);
      latest = run;
      if (!initial || run.id === awaited || (from >= 0 && index > from)) pending.push(run);
      if (run.id === expected) expected = null;
    }
    if (latest) remember(key, latest.id);
    remember(key + ".live", !seen.has(simulationId) && simulationId);
    const button = dashboard()?.getElementById("lastRunRecap");
    if (button) button.hidden = !latest;
    if (dialog.open) refreshLinks();
    showNext();
    if (openLog && dashboard()?.getElementById("showRunLog") && !frame()?.hidden) {
      openLog = false;
      dashboard().getElementById("showRunLog").click();
    }
  }

  window.GAWorldRecap = {
    observe,
    expect(id) { if (id) expected = id; },
    cursor() { return latest ? "recap_after=" + encodeURIComponent(latest.id) : ""; },
    reopen() {
      if (latest && !dialog.open) {
        pending.push(latest);
        showNext();
      }
    },
  };

  find("#recapLog").addEventListener("click", () => {
    dialog.close();
    if (shell && (!frame() || frame().hidden)) {
      openLog = true;
      window.GAWorldConsole.open("dashboard");
      if (frame()) window.addEventListener("hashchange", () => {
        const button = dashboard()?.getElementById("showRunLog");
        if (button && openLog) { openLog = false; button.click(); }
      }, { once: true });
    } else dashboard()?.getElementById("showRunLog")?.click();
  });
  find("#recapReplay").addEventListener("click", () => {
    dialog.close();
    if (shell) window.GAWorldConsole.open("analytics");
    else location.assign(gwURL("/console#analytics"));
  });
  for (const id of ["#closeRunRecap", "#recapDone"]) find(id).addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", showNext);
  document.addEventListener("locale-changed", () => { if (dialog.open) render(); });

  // Before the dashboard is first opened, the shell can still observe a
  // scheduled run. Once mounted, its existing status poll is the only reader.
  if (shell) {
    let polling = false;
    let supported = true;
    async function poll() {
      if (!supported || frame() || polling) return;
      polling = true;
      try {
        const params = ["recap_only=1", window.GAWorldRecap.cursor()].filter(Boolean).join("&");
        const response = await fetch("/api/run/status?" + params, { cache: "no-store" });
        if (response.ok) {
          const result = await response.json();
          // An older server ignores recap_only and sends the entire run log.
          supported = Array.isArray(result.recaps);
          if (!frame()) observe(result);
        }
      } catch (_) { /* Retry on the next poll. */ }
      finally { polling = false; }
    }
    window.addEventListener("load", poll, { once: true });
    window.setInterval(poll, 2500);
  }
})();
