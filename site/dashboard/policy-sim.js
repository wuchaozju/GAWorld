/* Policy experiments share a city catalogue. Only resident responses create
   background jobs and saved records. A viewed record never replaces a draft. */
(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const t = key => window.__("policy." + key);
  const r = key => window.__("research.ps_" + key);
  const fmt = (key, params) => window.__f("policy." + key, params);
  const amount = n => n.toLocaleString(window.getLocale() || "zh-CN", {maximumFractionDigits: 2});
  const apiRoot = "/api/research/policy";
  const state = {mode: "responses", runs: [], run: null, busy: false, generation: 0, dirty: false};
  const weights = Array.from(document.querySelectorAll("[data-ps-weight]"));
  const modes = Array.from(document.querySelectorAll("[data-policy-mode]"));

  const request = window.GAResearchRuntime.createRequest({timeoutMs: 30000});
  function api(path, body) {
    return request(body ? "POST" : "GET", path, body);
  }

  function updateLink() {
    const responses = state.mode === "responses";
    window.GAWorldResearchLinks.update({
      policy_mode: responses ? null : state.mode,
      policy_job: state.jobId || null,
      run: responses ? state.run?.id || null : null,
    });
  }

  function chooseMode(mode) {
    state.mode = mode;
    for (const button of modes) {
      const active = button.dataset.policyMode === mode;
      button.setAttribute("aria-pressed", String(active));
      $(button.getAttribute("aria-controls")).hidden = !active;
    }
    updateLink();
  }

  function status(text = "", error = false) {
    $("psProgress").textContent = text;
    $("psProgress").classList.toggle("is-error", error);
  }

  function defaults() {
    $("psProvider").options[0].text = window.__("research.route_by_config");
    for (const id of ["psCity", "epCity"]) $(id).options[0].text = window.__("research.sg_default_world");
  }

  async function catalogue() {
    for (const id of ["psProvider", "psCity", "epCity"]) $(id).add(new Option("", ""));
    defaults();
    await Promise.all([
      api("/api/research/context").then(data => {
        for (const p of data.providers || []) {
          $("psProvider").add(new Option(p.name + (p.model ? " · " + p.model : "") + (p.is_default ? " ★" : ""), p.name));
        }
      }),
      api("/api/city/catalogue").then(data => {
        for (const id of ["psCity", "epCity"]) {
          const select = $(id);
          for (const c of data.cities || []) {
            if (c.slug) select.add(new Option(c.display_name || c.name || c.slug, c.slug));
          }
          if (data.selected && !select.dataset.changed && Array.from(select.options).some(o => o.value === data.selected)) {
            select.value = data.selected;
          }
        }
      }),
    ].map(pending => pending.catch(() => status(t("catalogue_error"), true))));
  }

  function estimate() {
    const n = $("psSample").valueAsNumber;
    const versions = 1 + Number(Boolean($("psCandidate").value.trim())) + Number($("psVerify").checked);
    const ok = $("psSample").validity.valid;
    $("psCallCount").textContent = ok ? n * versions + 1 : "—";
    $("psFormula").textContent = ok ? fmt("formula", {n, versions}) : t("size_hint");
    const total = weights.reduce((sum, el) => sum + el.valueAsNumber, 0);
    const valid = total > 0 && Number.isFinite(total) && weights.every(el => el.valueAsNumber >= 0);
    const summary = valid ? weights.map(el => t(el.dataset.psWeight) + " " + amount(el.valueAsNumber / total * 100) + "%") : [t("weight_error")];
    if ($("psLimit").value) summary.push(t("cap") + " " + $("psLimit").value + "%");
    $("psRuleSummary").textContent = summary.join(" · ");
    weights[0].setCustomValidity(valid ? "" : t("weight_error"));
  }

  function resetRules() {
    weights.forEach(el => { el.value = el.defaultValue; });
    $("psLimit").value = "";
    estimate();
  }

  function setTexts(policy, candidate, goal) {
    $("psPolicy").value = policy;
    $("psCandidate").value = candidate;
    $("psGoal").value = goal;
    state.dirty = false;
    status();
    estimate();
    $("psPolicy").focus();
  }

  function example(key) {
    if (state.dirty && !window.confirm(t("replace"))) return;
    setTexts(t(key + "_a"), t(key + "_b"), t(key + "_goal"));
  }

  function reuse(revision) {
    const run = state.run;
    if (state.dirty && !window.confirm(t("replace"))) return;
    const text = key => run.policies.find(p => p.key === key)?.text || "";
    let missing = false;
    for (const [id, value] of [["psCity", run.city], ["psProvider", run.provider]]) {
      const field = $(id);
      field.value = value || "";
      if (field.selectedIndex < 0) {
        field.value = "";
        missing = true;
      }
      field.dataset.changed = "1";
    }
    $("psSample").value = Math.max(3, run.sample_size ?? run.residents.length);
    $("psSeed").value = run.seed ?? "";
    $("psVerify").checked = revision || run.verify;
    for (const el of weights) {
      const fraction = run.weights?.[el.dataset.psWeight];
      el.value = fraction == null ? el.defaultValue : +(fraction * 100).toPrecision(14);
    }
    $("psLimit").value = run.max_hurt_rate == null ? "" : +(run.max_hurt_rate * 100).toPrecision(14);
    $("psRules").open = run.max_hurt_rate != null || weights.some(el => el.value !== el.defaultValue);
    showDraft();
    setTexts(revision ? run.recommendation.revised_policy : text("A"), revision ? "" : text("B"), run.goal || "");
    status(missing ? t("missing_setting") : t("reused"), missing);
  }

  function setBusy(busy) {
    state.busy = busy;
    if (!busy) $("psForm").classList.remove("is-resuming");
    $("psProgressBar").hidden = !busy;
    for (const el of $("psForm").elements) el.disabled = busy;
    for (const button of $("psRuns").querySelectorAll("button")) button.disabled = busy;
    $("psForm").setAttribute("aria-busy", String(busy));
  }

  // Only the opaque job ID belongs in a link. Reloading follows the same
  // job via GET and does not persist an unpublished policy in browser storage.
  function failJob(err) {
    state.jobId = null;
    updateLink();
    setBusy(false);
    status(err.status === 404 ? t("job_missing") :
      err.code === "timeout" ? window.__("research.request_timeout") : err.message, true);
  }

  const tracker = window.GAResearchRuntime.createJobTracker({
    api: request,
    jobsPath: "/api/research/policy/jobs/",
    isHidden: () => document.hidden,
    onUpdate(job) {
      if (job.reconnecting) return status(t("retry"));
      $("psProgressBar").value = job.progress || 0;
      status(Math.round((job.progress || 0) * 100) + "% · " + (job.message || ""));
    },
    async onDone(job) {
      state.jobId = null;
      state.dirty = false;
      status(r("done"));
      if (!job.result?.run_id) return failJob(new Error(r("failed")));
      await openRun(job.result.run_id);
      updateLink();
      setBusy(false);
      refreshRuns().catch(historyError);
    },
    onError: failJob,
  });

  function followJob(id) {
    state.jobId = id;
    updateLink();
    tracker.watch(id, "policy").catch(failJob);
  }

  async function start(event) {
    event.preventDefault();
    if (state.busy) return;
    const policy = $("psPolicy").value.trim();
    if (!policy) {
      $("psPolicy").focus();
      status(r("need_policy"), true);
      return;
    }
    $("psCity").dataset.changed = "1";
    const payload = {
      policy, candidate: $("psCandidate").value.trim(), goal: $("psGoal").value.trim(),
      city: $("psCity").value, city_name: $("psCity").value ? $("psCity").selectedOptions[0].text : "",
      sample_size: $("psSample").valueAsNumber, verify: $("psVerify").checked, provider: $("psProvider").value,
      weights: Object.fromEntries(weights.map(el => [el.dataset.psWeight, el.valueAsNumber])),
    };
    if ($("psSeed").value) payload.seed = $("psSeed").valueAsNumber;
    if ($("psLimit").value) payload.max_hurt_rate = $("psLimit").valueAsNumber / 100;
    ++state.generation;
    setBusy(true);
    $("psProgressBar").value = 0;
    status(r("running"));
    try {
      if (!state.scoringVersion) await refreshRuns();
      if (!(state.scoringVersion >= 2)) throw new Error(t("outdated"));
      const {job_id} = await api(apiRoot + "/run", payload);
      if (!job_id) throw new Error(r("failed"));
      followJob(job_id);
    } catch (err) {
      failJob(err);
    }
  }

  function historyError(err) {
    $("psHistoryError").textContent = err.message;
  }

  async function refreshRuns() {
    const data = await api(apiRoot);
    state.runs = data.runs || [];
    state.scoringVersion = data.scoring_version;
    renderRuns();
  }

  function renderRuns() {
    const host = $("psRuns");
    const query = $("psSearch").value.trim().toLowerCase();
    $("psSearch").hidden = state.runs.length < 2 && !query;
    host.replaceChildren();
    for (const run of state.runs) {
      const city = run.city_name || window.__("research.sg_default_world");
      if (query && ![city, run.title, run.id].join(" ").toLowerCase().includes(query)) continue;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "rw-history-item";
      button.dataset.run = run.id;
      button.classList.toggle("is-active", state.run?.id === run.id);
      button.disabled = state.busy;
      const title = document.createElement("span");
      title.className = "rw-hist-title";
      title.textContent = run.title;
      const meta = document.createElement("span");
      meta.className = "rw-hist-meta";
      const stamp = run.created_at ? new Date(run.created_at * 1000).toLocaleDateString(window.getLocale() || "zh-CN") : "";
      const best = run.best && state.scoringVersion >= 2 ? r("best") + " " + run.best + " " + run.best_score : "";
      meta.textContent = [stamp, city, window.__f("research.ps_run_meta", {
        n: run.residents, versions: run.versions.length,
      }), best].filter(Boolean).join(" · ");
      button.append(title, meta);
      host.append(button);
    }
    if (!host.childElementCount) {
      const empty = document.createElement("p");
      empty.className = "rw-hint";
      empty.textContent = query ? t("no_match") : r("no_runs");
      host.append(empty);
    }
  }

  function showDraft() {
    ++state.generation;
    state.run = null;
    $("psResult").hidden = $("psDraft").hidden = true;
    $("psResult").replaceChildren();
    $("psForm").hidden = false;
    $("psHistoryError").textContent = "";
    renderRuns();
    updateLink();
    $("psPolicy").focus();
  }

  async function openRun(id) {
    const generation = ++state.generation;
    $("psHistoryError").textContent = "";
    try {
      const run = await api(apiRoot + "/" + encodeURIComponent(id));
      if (generation !== state.generation) return;
      window.GAWorldPolicyReport($("psResult"), run);
      state.run = run;
      $("psForm").hidden = true;
      $("psResult").hidden = $("psDraft").hidden = false;
      renderRuns();
      updateLink();
      if (!$("rwPanePolicy").hidden && state.mode === "responses") {
        $("psResult").focus({preventScroll: true});
        $("psResult").scrollIntoView({block: "nearest"});
      }
    } catch (err) {
      if (generation === state.generation) historyError(err);
    }
  }

  async function exportRun() {
    const data = await api(apiRoot + "/" + encodeURIComponent(state.run.id) + "/export");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([data.markdown], {type: "text/markdown;charset=utf-8"}));
    link.download = data.filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  async function deleteRun() {
    if (!window.confirm(r("confirm_delete"))) return;
    const id = state.run.id;
    await api(apiRoot + "/" + encodeURIComponent(id) + "/delete", {});
    if (state.run?.id === id) showDraft();
    await refreshRuns();
  }

  // Financial and housing comparisons do not spend model calls.
  let economicResult = null;
  let economicIndex = 0;
  let housingResult = null;

  function renderEconomicResult() {
    const host = $("epReport");
    host.replaceChildren();
    host.hidden = !economicResult;
    if (!economicResult) return;
    const result = economicResult;
    const options = result.options || [result];
    const selected = options[economicIndex];
    const label = key => window.__("econtest." + key);
    function line(text, cls) {
      const p = document.createElement("p");
      p.textContent = text;
      if (cls) p.className = cls;
      host.append(p);
      return p;
    }
    function table(headers, rows) {
      const wrap = document.createElement("div");
      wrap.className = "rw-table-scroll";
      const tbl = document.createElement("table");
      tbl.className = "rw-table";
      const tr = tbl.createTHead().insertRow();
      for (const title of headers) {
        const th = document.createElement("th");
        th.scope = "col";
        th.textContent = title;
        tr.append(th);
      }
      const body = tbl.createTBody();
      for (const values of rows) {
        const row = body.insertRow();
        for (const text of values) row.insertCell().textContent = text;
      }
      wrap.append(tbl);
      host.append(wrap);
      return body;
    }
    line(window.__f("econtest.coverage", {city: Array.from($("epCity").options).find(o => o.value === result.city)?.text || result.city,
      n: result.included, excluded: result.excluded}), "rw-hint");
    if (result.options) {
      const winner = result.recommended_value;
      const msg = winner == null ? fmt("keep", {value: amount(result.baseline_value)}) :
        fmt("pick", {value: amount(winner), change: amount(options.find(o => o.value === winner).delta.disposable)});
      line(msg, "ps-notice").id = "epDecision";
      if (options.length > 1) {
        line(t("choose_value"), "rw-hint");
        const body = table([label("value"), t("income_delta"), t("cost_delta"), t("gains"), t("losses"), t("budget")],
          options.map(o => ["", amount(o.delta.disposable), amount(o.delta.net_cost), o.gained, o.lost,
            o.within_budget ? t("within") : t("exceeded")]));
        options.forEach((o, i) => {
          const row = body.rows[i];
          const button = document.createElement("button");
          button.type = "button";
          button.className = "btn ghost tiny";
          button.dataset.epIndex = i;
          button.setAttribute("aria-pressed", String(i === economicIndex));
          button.textContent = amount(o.value);
          row.cells[0].append(button);
          if (o.value === winner) row.cells[0].append(" · " + r("best"));
          if (!o.within_budget) row.cells[5].className = "rw-warn";
          if (i === economicIndex) row.className = "ps-best-row";
        });
      }
    }
    line(window.__f("econtest.settings", {lever: label(result.lever), control: amount(result.baseline_value),
      candidate: amount(selected.value)}), "ps-selected");
    line(window.__f(selected.within_budget ? "econtest.within" : "econtest.over", {
      cost: amount(selected.delta.net_cost), budget: amount(result.budget),
    }), selected.within_budget ? "" : "rw-warn");
    table(["metric", "control", "candidate", "delta"].map(label),
      ["disposable", "tax", "transfers", "net_cost"].map(key =>
        [label(key), amount(result.control[key]), amount(selected.candidate[key]), amount(selected.delta[key])]));
    line(window.__f("econtest.distribution", {gained: selected.gained, unchanged: selected.unchanged, lost: selected.lost}));
    table(["group", "n", "mean"].map(label), selected.groups.map(g =>
      [window.__("econtest." + g.status, g.status), g.n, amount(g.mean_change)]));
  }

  function economicInput() {
    $("epCity").dataset.changed = "1";
    const raw = $("epOptions").value.trim();
    const extras = raw ? raw.split(/[,，、;；]/).map(v => v.trim()) : [];
    const value = $("epValue").valueAsNumber;
    const alternatives = extras.map(Number);
    if (extras.length > 7 || extras.some(v => !/^(?:\d+(?:\.\d{1,2})?|\.\d{1,2})$/.test(v)) ||
        new Set([value, ...alternatives]).size !== extras.length + 1) throw new Error(t("extras_error"));
    return {city: $("epCity").value, lever: $("epLever").value, value,
      budget: $("epBudget").valueAsNumber, alternatives};
  }
  function renderHousing() {
    $("housingResult").hidden = !housingResult;
    if (!housingResult) return;
    const {control, candidate} = housingResult;
    const format = amount;
    function rows(id, values) {
      const body = $(id);
      body.replaceChildren();
      for (const cells of values) {
        const row = body.insertRow();
        for (const text of cells) row.insertCell().textContent = text;
      }
    }
    const metrics = ["move_rate_pct", "mean_after_rent", "mean_after_move", "mean_commute", "subsidies_paid"];
    $("housingChange").textContent = fmt("housing_delta", {
      before: control.moved, after: candidate.moved, cost: amount(candidate.subsidies_paid),
    });
    rows("housingSummary", metrics.map(key => {
      const delta = candidate[key] - control[key];
      const diff = (delta > 0 ? "+" : "") + format(delta);
      return [window.__("housing." + key), format(control[key]), format(candidate[key]),
        key === "move_rate_pct" ? fmt("points", {value: diff}) : diff];
    }));
    const describe = row => window.__f("housing.outcome", {
      home: window.__(row.home === "Central Block" ? "housing.center" : "housing.west"),
      rent: format(row.rent_paid), moving: format(row.moving_cost), commute: format(row.commute_minutes / row.workers),
    });
    const byFamily = new Map(candidate.households.map(row => [row.household, row]));
    rows("housingFamilies", control.households.map(row => [row.household, describe(row), describe(byFamily.get(row.household))]));
  }

  function pairedExperiment(form, progress, path, read, render) {
    form.addEventListener("input", () => {
      render(null);
      progress.textContent = "";
    });
    form.addEventListener("submit", async event => {
      event.preventDefault();
      render(null);
      progress.classList.remove("is-error");
      progress.textContent = window.__("econtest.working");
      const controls = Array.from(form.elements);
      try {
        const payload = read();
        controls.forEach(el => { el.disabled = true; });
        const result = await api(path, payload);
        if (payload.alternatives?.length && !result.options) throw new Error(t("outdated"));
        render(result);
        progress.textContent = r("done");
      } catch (err) {
        progress.classList.add("is-error");
        progress.textContent = err.message;
      } finally {
        controls.forEach(el => { el.disabled = false; });
      }
    });
  }

  function init() {
    const query = new URLSearchParams(window.location.search);
    if (!$("rwPanePolicy") || query.get("seat")) return;
    const ready = catalogue();
    for (const button of modes) button.addEventListener("click", () => chooseMode(button.dataset.policyMode));
    const mode = query.get("policy_mode");
    if (!query.get("run") && modes.some(button => button.dataset.policyMode === mode)) chooseMode(mode);
    for (const id of ["psCity", "epCity"]) $(id).addEventListener("change", () => { $(id).dataset.changed = "1"; });
    for (const button of document.querySelectorAll("[data-ps-example]")) {
      button.addEventListener("click", () => example(button.dataset.psExample));
    }
    $("psForm").addEventListener("input", () => {
      state.dirty = true;
      status();
      estimate();
    });
    $("psForm").addEventListener("invalid", event => {
      if ($("psRules").contains(event.target)) $("psRules").open = true;
    }, true);
    $("psForm").addEventListener("submit", start);
    $("psResetRules").addEventListener("click", resetRules);
    $("psSearch").addEventListener("input", renderRuns);
    $("psDraft").addEventListener("click", showDraft);
    $("psRuns").addEventListener("click", event => {
      const item = event.target.closest("[data-run]");
      if (item && !state.busy) openRun(item.dataset.run);
    });
    $("psResult").addEventListener("click", async event => {
      const id = event.target.closest("button")?.id;
      if (id === "psBack") showDraft();
      if (id === "psExport") exportRun().catch(historyError);
      if (id === "psDelete") deleteRun().catch(historyError);
      if (id === "psReuse" || id === "psIterate") {
        const run = state.run;
        await ready;
        if (state.run === run) reuse(id === "psIterate");
      }
    });

    pairedExperiment($("epForm"), $("epProgress"), "/api/research/policy/economic-test", economicInput, data => {
      economicResult = data;
      economicIndex = data?.recommended_value == null ? 0 :
        Math.max(0, data.options.findIndex(o => o.value === data.recommended_value));
      renderEconomicResult();
    });
    $("epReport").addEventListener("click", event => {
      const button = event.target.closest("[data-ep-index]");
      if (!button) return;
      economicIndex = Number(button.dataset.epIndex);
      renderEconomicResult();
      $("epReport").querySelector('[data-ep-index="' + economicIndex + '"]').focus({preventScroll: true});
    });
    $("epLever").addEventListener("change", () => {
      const key = $("epLever").value;
      $("epValue").value = ({income_tax_exemption: 6000, income_tax_rate_scale: 0.9})[key] ?? 10;
      $("epOptions").value = "";
      optionHint();
    });
    function optionHint() {
      const key = $("epLever").value;
      $("epOptions").placeholder = ({income_tax_exemption: "5500, 6500, 7000",
        income_tax_rate_scale: "0.8, 1, 1.2"})[key] || t("extras_hint");
    }
    pairedExperiment($("housingForm"), $("housingStatus"), "/api/research/policy/housing-renewal",
      () => Object.fromEntries(Array.from($("housingForm").querySelectorAll("input"), el => [el.name, el.valueAsNumber])),
      data => { housingResult = data; renderHousing(); });
    document.addEventListener("locale-changed", () => {
      defaults();
      estimate();
      optionHint();
      renderHousing();
      renderEconomicResult();
      renderRuns();
      if (state.run) window.GAWorldPolicyReport($("psResult"), state.run);
    });
    estimate();
    refreshRuns().catch(historyError);
    if (query.get("run")) openRun(query.get("run"));
    else if (/^policy-[a-z0-9_-]+$/i.test(query.get("policy_job") || "")) {
      setBusy(true);
      $("psForm").classList.add("is-resuming");
      status(r("running"));
      followJob(query.get("policy_job"));
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
