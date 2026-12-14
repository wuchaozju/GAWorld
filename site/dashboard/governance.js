/* Independent teams share a task seed. Always display a result from its saved design. */
(() => {
  "use strict";
  const $ = id => document.getElementById("gov" + id);
  const pane = document.getElementById("rwPaneGovernance");
  const workspace = window.GAOrganizationWorkspace;
  const links = window.GAWorldResearchLinks;
  const request = window.GAResearchRuntime.createRequest({});
  const api = (path = "", body) => request(body ? "POST" : "GET", "/api/research/governance" + path, body);
  const t = key => window.__("gov." + key);
  const fmt = (key, values) => window.__f("gov." + key, values);
  const isLLM = () => $("Mode").value === "llm";
  const chosen = () => Array.from($("Arms").querySelectorAll("input:checked:not([disabled])"), el => el.value);
  let catalog, design, result, busy = false, jobId = "";
  const node = (tag, text, cls) => {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  };
  function describe(spec, field, key) {
    if (key === "custom") return field === "arms" ? t("custom") : spec.instructions.custom;
    const path = field + (key ? "." + key : "");
    const saved = key ? spec[field][key] : spec[field];
    return document.documentElement.lang.startsWith("en") ?
      window.__(`gov.${spec.key}.${path}`, saved) : saved;
  }
  const title = (spec, arm) => describe(spec, "arms", arm);
  const measurement = (spec, key) => describe(spec, "metrics", key);
  const scenarios = key => catalog.scenarios.find(s => s.key === key);
  const library = window.createGovernanceLibrary({
    $, t, fmt, api, node, perform, openRun, transfer, prepare, repeat, estimate, valueText, interaction,
  });
  function useLab() {
    $("Library").open = false;
    workspace.open("governance");
  }
  function transfer(items, note, append = false) {
    const detail = {items, append};
    const event = new CustomEvent("governance-material", {detail, cancelable:true});
    note.replaceChildren();
    if (!document.dispatchEvent(event)) {
      $("Library").open = false;
      return;
    }
    if (!detail.canAppend) {
      note.textContent = detail.error || t("locked");
      return;
    }
    const add = node("button", t("append"), "btn ghost");
    add.type = "button";
    add.onclick = () => transfer(items, note, true);
    const keep = node("button", t("pending"), "btn ghost");
    keep.type = "button";
    keep.onclick = () => note.replaceChildren();
    note.append(t("occupied") + " ", add, " ", keep);
  }
  function explain(spec, llm) {
    const hypothesis = spec.hypothesis ? describe(spec, "hypothesis") : t(spec.key + ".hypothesis");
    $("Hypothesis").textContent = fmt("hypothesis", {hypothesis});
    $("Policy").textContent = llm ? t("llmPolicy") : describe(spec, "offline");
    const source = scenarios(spec.key)?.source;
    if (source) $("Source").href = source;
  }
  function status(message = "", error = false) {
    $("Status").textContent = message;
    $("Status").classList.toggle("gov-error", error);
    if (error && !pane.hidden) $("Status").scrollIntoView({block:"nearest"});
  }
  function providerList(selected) {
    const list = catalog.providers || [];
    $("Provider").replaceChildren(new Option(t("defaultModel"), ""),
      ...list.map(p => new Option([p.name, p.model].filter(Boolean).join(" · "), p.name)));
    if (selected && !list.some(p => p.name === selected)) {
      $("Provider").add(new Option(fmt("unavailable", {name: selected}), selected));
    }
    $("Provider").value = selected || "";
  }
  function pick(spec) {
    status();
    const reuse = isLLM() && library.ids().length && chosen().includes("custom");
    drawDesign(spec, reuse ? ["custom"] : undefined);
    links.update({gov_scenario: spec === catalog.scenarios[0] ? null : spec.key});
    $("Scenarios").querySelector('[aria-pressed="true"]').focus();
  }
  function find() {
    const phrase = $("Find").value.trim().toLowerCase();
    $("Matches").hidden = !phrase;
    if (!phrase) return;
    const matches = catalog.scenarios.filter(s => [s.key.replaceAll("_", " "), s.title, s.theory,
      s.question, ...Object.values(s.arms), describe(s,"title"), describe(s,"theory"), describe(s,"question"),
      ...Object.keys(s.arms).map(arm => title(s, arm))].some(v => v.toLowerCase().includes(phrase)));
    $("Matches").replaceChildren(...matches.map(s => {
      const button = node("button", describe(s,"title") + " · " + describe(s,"question"));
      button.type = "button";
      button.onclick = () => pick(s);
      return button;
    }));
    if (!matches.length) $("Matches").append(node("p", t("noMatch"), "rw-hint"));
  }
  $("Find").oninput = find;
  $("Find").onkeydown = e => {
    if (e.key === "Enter" && !e.isComposing) {
      e.preventDefault();
      if (!$("Matches").hidden) $("Matches").querySelector("button")?.click();
    }
  };
  $("Family").onchange = () => pick(catalog.scenarios.find(s => s.family === $("Family").value));
  function picker(spec) {
    const families = [...new Set(catalog.scenarios.map(s => s.family || "collective"))];
    $("Family").replaceChildren(...families.map(k => new Option(t("family_" + k), k)));
    $("Family").value = spec.family || "collective";
    $("Find").value = "";
    $("FindLabel").textContent = fmt("findLabel", {n:catalog.scenarios.length});
    find();
    const options = catalog.scenarios.filter(s => s.family === spec.family).map(s => {
      const button = node("button", describe(s, "title"));
      button.type = "button";
      button.dataset.scenario = s.key;
      button.setAttribute("aria-pressed", String(s.key === spec.key));
      button.onclick = () => { if (design.key !== s.key) pick(s); };
      return button;
    });
    $("Scenarios").replaceChildren(...options);
  }
  function drawDesign(spec, selection) {
    design = spec;
    picker(spec);
    $("Theory").textContent = describe(spec, "theory");
    $("Question").textContent = describe(spec, "question");
    $("Setup").textContent = describe(spec, "setup");
    $("Outcome").textContent = fmt("primary", {metric: measurement(spec, Object.keys(spec.metrics)[0])});
    const arms = Object.keys(spec.arms);
    if (isLLM()) arms.push("custom");
    $("Arms").replaceChildren(...arms.map(key => {
      const item = node("label");
      const input = node("input");
      input.type = "checkbox";
      input.value = key;
      input.checked = key === "control" || (selection ? selection.includes(key) : key !== "custom");
      input.disabled = key === "control";
      item.append(input, node("strong", title(spec, key)),
        node("span", key === "custom" ? t("customChoice") : describe(spec, "instructions", key)));
      return item;
    }));
    $("ProviderField").hidden = !isLLM();
    $("Limit").textContent = t(isLLM() ? "modelLimit" : "offlineLimit");
    explain(spec, isLLM());
    estimate();
  }
  function estimate() {
    if (!design) return;
    const arms = chosen();
    const groups = arms.length + 1;
    const custom = arms.includes("custom");
    const bundled = custom && library.ids().length > 0;
    const bundleIssue = library.showBundle(custom);
    $("CustomField").hidden = !custom || bundled;
    $("Custom").required = custom && !bundled;
    const calls = isLLM() ? groups * design.rounds * Number($("Size").value) * Number($("Trials").value) : 0;
    const limit = catalog.max_calls;
    const problem = !arms.length ? "noArms" : calls > limit ? "overBudget" :
      bundleIssue || (custom && !bundled && !$("Custom").value.trim() ? "noRule" : "");
    $("Estimate").textContent = fmt(problem || "estimate", {groups, rounds: design.rounds, calls, limit});
    $("Estimate").classList.toggle("gov-error", !!problem);
    $("Run").disabled = !!problem;
  }
  function edit(next = false) {
    const c = result.config;
    $("Mode").value = c.mode;
    $("Size").value = c.team_size;
    $("Trials").value = c.trials;
    $("Seed").value = next ? (c.seed + c.trials) % 2147483648 : c.seed;
    library.restore(c.library_ids);
    $("Custom").value = c.library_ids?.length ? "" : c.custom_rule;
    providerList(c.provider);
    drawDesign(scenarios(c.scenario), c.interventions);
    result = null;
    $("Result").hidden = true;
    $("Form").hidden = false;
    links.update({gov: null, gov_scenario: design === catalog.scenarios[0] ? null : design.key});
    status(next ? t("readyNext") : "");
    historyList();
    $("Form").scrollIntoView({block: "nearest"});
    $("Scenarios").querySelector('[aria-pressed="true"]').focus();
  }
  function prepare() {
    useLab();
    const spec = result ? scenarios(result.config.scenario) : design;
    if (result) {
      $("Size").value = result.config.team_size;
      $("Seed").value = (result.config.seed + result.config.trials) % 2147483648;
      providerList(result.config.provider);
      result = null;
    }
    $("Result").hidden = true;
    $("Form").hidden = false;
    $("Mode").value = "llm";
    $("Trials").value = 1;
    drawDesign(spec, ["custom"]);
    links.update({gov:null, gov_scenario:spec === catalog.scenarios[0] ? null : spec.key});
    historyList();
    status(t("configured"));
    $("Family").focus();
  }
  function repeat(entry) {
    useLab();
    result = null;
    $("Result").hidden = true;
    $("Form").hidden = false;
    $("Mode").value = entry.mode;
    $("Size").value = entry.team_size;
    $("Trials").value = entry.trials;
    $("Seed").value = (entry.seed + entry.trials) % 2147483648;
    providerList(entry.provider);
    drawDesign(scenarios(entry.scenario), [entry.arm]);
    links.update({gov:null, gov_scenario:design.key});
    historyList();
    status(t("repeatReady"));
    $("Scenarios").querySelector('[aria-pressed="true"]').focus();
  }
  function unit(key) {
    return result.design.units?.[key] || (key.endsWith("_count") ? "number" : "ratio");
  }
  function format(key, x, delta = false) {
    return valueText(unit(key), x, delta);
  }
  function valueText(unit, x, delta = false) {
    const count = unit === "number";
    const value = Number((count ? x : 100 * x).toFixed(count ? 2 : 1));
    return (delta && value > 0 ? "+" : "") + value + (count ? "" : delta ? t("pp") : "%");
  }
  function interaction(effects) {
    if (!effects?.metric) return t("allFour");
    const diff = x => valueText("ratio", x, true);
    return fmt("interaction", {
      copied:diff(effects.copied), independent:diff(effects.independent), diff:diff(effects.interaction),
    }) + (effects.interval ? " " + fmt("interval", {range:effects.interval.map(diff).join(" … ")}) : "");
  }
  function chart() {
    const {design: spec, summary} = result;
    const key = $("Measure").value;
    const values = Object.values(summary).map(r => r[key].mean);
    const low = Math.min(0, ...values);
    const high = Math.max(unit(key) === "number" ? 0 : 1, ...values);
    const scale = high - low || 1;
    $("Chart").replaceChildren(...Object.entries(summary).map(([arm, stats]) => {
      const row = node("div", undefined, "gov-row");
      const stat = stats[key];
      const track = node("div", undefined, "gov-track");
      const fill = node("div");
      fill.style.width = Math.abs(stat.mean) / scale * 100 + "%";
      fill.style.marginLeft = (Math.min(0,stat.mean) - low) / scale * 100 + "%";
      if (low < 0) {
        track.classList.add("gov-signed");
        track.style.setProperty("--zero", -low / scale * 100 + "%");
      }
      track.append(fill);
      row.append(node("strong", title(spec, arm)), track, node("b", format(key, stat.mean)));
      const change = node("span");
      change.textContent = arm === "control" ? t("control") : format(key, stat.delta, true);
      row.append(change);
      if (stat.interval) {
        row.append(node("small", fmt("interval", {range: stat.interval.map(x => format(key, x, true)).join(" … ")})));
      }
      return row;
    }));
    $("Uncertainty").textContent = t(summary[result.config.interventions[0]][key].interval ? "ci" : "few");
  }
  function table() {
    const {design: spec, summary} = result;
    const matrix = node("table", undefined, "rw-table");
    const header = matrix.createTHead().insertRow();
    header.append(node("th", t("means")));
    for (const arm of Object.keys(summary)) header.append(node("th", title(spec, arm)));
    const tbody = matrix.createTBody();
    for (const key of Object.keys(spec.metrics)) {
      const row = tbody.insertRow();
      row.append(node("th", measurement(spec, key)));
      for (const stats of Object.values(summary)) row.insertCell().textContent = format(key, stats[key].mean);
    }
    $("Table").replaceChildren(matrix);
  }
  function trace() {
    const {design: spec, trials} = result;
    const trial = trials[$("Pair").value];
    const treatment = $("Treatment").value;
    const key = $("Measure").value;
    const primary = Object.keys(spec.metrics)[0];
    const stat = result.summary[treatment][primary];
    $("Reading").textContent = fmt("reading", {
      arm: title(spec, treatment), metric: measurement(spec, primary),
      delta: format(primary, stat.delta, true), better: stat.better, worse: stat.worse,
      tied: trials.length - stat.better - stat.worse,
    }) + " " + t(spec.key + ".check");
    const noteKey = result.id + "/" + treatment;
    if ($("Note").dataset.key !== noteKey) {
      $("Note").dataset.key = noteKey;
      $("Note").value = "";
      $("SaveNote").replaceChildren();
    }
    const saved = trials.filter(row => row.traces.control).length;
    $("TraceHint").textContent = fmt("traces", {saved, total: trials.length});
    $("Trace").replaceChildren(...["control", treatment].map(arm => {
      const column = node("section");
      column.append(node("strong", title(spec, arm) + " · " + format(key, trial.metrics[arm][key])),
        node("p", describe(spec, "instructions", arm), "rw-hint"));
      let turn;
      for (const event of trial.traces[arm] || []) {
        if (!event.agent) {
          column.append(node("p", event.label, "gov-note"));
          turn = null;
        } else {
          if (!turn || turn.dataset.step !== String(event.step)) {
            turn = node("details");
            turn.dataset.step = String(event.step);
            turn.append(node("summary", fmt("round", {step: event.step})));
            column.append(turn);
          }
          const entry = node("details");
          entry.append(node("summary", "#" + event.agent + " · " + event.label), node("p", event.observations));
          if (event.reason) entry.append(node("p", event.reason, "gov-reason"));
          turn.append(entry);
        }
      }
      return column;
    }));
    $("TransferNote").textContent = "";
  }
  function showRun(run, refresh = false) {
    result = run;
    const {config: c, design: spec} = run;
    const selections = ["Measure", "Treatment", "Pair"].map(id => $(id).value);
    $("Form").hidden = true;
    $("Result").hidden = false;
    const model = c.mode === "llm" ? run.model?.model || t("unversioned") : "";
    $("RunMeta").textContent = [describe(spec, "title"), t(c.mode), c.provider, model,
      fmt("meta", {size: c.team_size, trials: c.trials, seed: c.seed, decisions: run.decisions})].filter(Boolean).join(" · ");
    $("ResultTitle").textContent = describe(spec, "question");
    $("Caveat").textContent = t(c.mode === "llm" ? "modelResult" : "offlineLimit");
    library.origins(run.library_sources);
    $("Interaction").hidden = spec.key !== "correlation";
    if (spec.key === "correlation") {
      $("Interaction").textContent = interaction(run.label_effects);
    }
    explain(spec, c.mode === "llm");
    $("Measure").replaceChildren(...Object.keys(spec.metrics).map(k => new Option(measurement(spec, k), k)));
    $("Treatment").replaceChildren(...c.interventions.map(a => new Option(title(spec, a), a)));
    $("Pair").replaceChildren(...run.trials.map((row, i) => new Option(String(row.seed), i)));
    if (refresh) ["Measure", "Treatment", "Pair"].forEach((id, i) => $(id).value = selections[i]);
    chart();
    table();
    trace();
    if (!refresh) {
      links.update({gov: run.id, gov_job: null, gov_scenario:null});
      if (!pane.hidden) {
        $("Result").focus({preventScroll: true});
        $("Result").scrollIntoView({block: "start"});
      }
    }
  }
  function historyList() {
    const list = (catalog.runs || []).map(row => {
      const spec = scenarios(row.scenario);
      const button = node("button", undefined, "rw-history-item");
      button.type = "button";
      button.disabled = busy || !!jobId;
      button.classList.toggle("is-active", row.id === result?.id);
      button.append(node("span", (spec ? describe(spec, "title") : row.scenario) + " · " + t(row.mode), "rw-hist-title"),
        node("span", new Date(row.created_at * 1000).toLocaleString() + " · " +
          fmt("historyMeta", {size: row.team_size, trials: row.trials, seed: row.seed}), "rw-hist-meta"));
      button.onclick = () => perform(() => openRun(row.id));
      return button;
    });
    $("History").replaceChildren(...(list.length ? list : [node("p", t("empty"), "rw-hint")]));
    document.dispatchEvent(new CustomEvent("governance-history", {
      detail: (catalog.runs || []).map(run => run.id),
    }));
  }
  async function openRun(id, arm) {
    const run = await api("/" + encodeURIComponent(id));
    if (arm) useLab();
    showRun(run);
    if (arm) { $("Treatment").value = arm; trace(); }
    status();
  }
  async function perform(task) {
    if (busy) return;
    busy = true;
    status();
    $("Retry").hidden = true;
    $("Design").disabled = true;
    const locked = ["Edit", "Next", "Delete", "SaveRule", "Collection", "Treatment", "Note"];
    for (const id of locked) $(id).disabled = true;
    if (catalog) historyList();
    try {
      await task();
    } catch (error) {
      status(error.status === 405 ? t("serverMismatch") : error.message, true);
      $("Retry").hidden = !!catalog && !jobId;
    } finally {
      busy = false;
      $("Design").disabled = !!jobId;
      $("Design").hidden = !!jobId;
      $("Running").hidden = !jobId;
      for (const id of locked) $(id).disabled = !!jobId;
      if (catalog) historyList();
    }
  }
  async function follow(id) {
    jobId = id;
    links.update({gov_job: id, gov: null, gov_scenario:null});
    $("Progress").value = 0;
    $("Design").hidden = true;
    $("Running").hidden = false;
    $("Stop").disabled = false;
    while (jobId === id) {
      let job;
      try {
        job = await api("/jobs/" + encodeURIComponent(id));
      } catch (e) {
        if (e.status === 404) {
          jobId = "";
          links.update({gov_job: null});
        }
        throw e;
      }
      if (job.status !== "running") {
        jobId = "";
        links.update({gov_job: null});
        if (job.status !== "done") throw new Error(job.stop_requested ? t("stopped") : job.error || t("failed"));
        await openRun(job.result.run_id);
        catalog = await api();
        library.load(catalog);
        return;
      }
      $("Progress").value = job.progress;
      $("Stop").disabled = !!job.stop_requested;
      status(job.stop_requested ? t("stopping") : job.message);
      await new Promise(resolve => setTimeout(resolve, 1000));
    }
  }
  function activate() {
    if (workspace.root.hidden || catalog) return;
    perform(async () => {
      status(t("loading"));
      const data = await api();
      if (!data.scenarios?.length) throw new Error(t("unreachable"));
      catalog = data;
      library.load(data);
      providerList();
      const query = new URLSearchParams(location.search);
      drawDesign(scenarios(query.get("gov_scenario")) || data.scenarios[0]);
      $("Form").hidden = false;
      status();
      if (query.get("gov_job")) await follow(query.get("gov_job"));
      else if (query.get("gov")) await openRun(query.get("gov"));
    });
  }
  $("Form").oninput = estimate;
  $("Mode").onchange = () => {
    $("Trials").value = isLLM() ? 1 : 10;
    drawDesign(design, chosen());
  };
  $("Form").onsubmit = event => {
    event.preventDefault();
    if ($("Run").disabled || jobId) return;
    const payload = {
      scenario: design.key, interventions: chosen(), mode: $("Mode").value, provider: $("Provider").value,
      team_size: Number($("Size").value), trials: Number($("Trials").value), seed: Number($("Seed").value),
    };
    if (payload.interventions.includes("custom")) {
      if (library.ids().length) payload.library_ids = library.ids();
      else payload.custom_rule = $("Custom").value;
    }
    perform(async () => {
      status(t("starting"));
      const job = await api("/run", payload);
      await follow(job.job_id);
    });
  };
  $("Stop").onclick = async () => {
    const current = jobId;
    $("Stop").disabled = true;
    try {
      await api("/jobs/" + encodeURIComponent(current) + "/stop", {});
      if (current === jobId) status(t("stopping"));
    } catch (e) {
      if (current === jobId) { status(e.message, true); $("Stop").disabled = false; }
    }
  };
  $("Retry").onclick = () => jobId ? perform(() => follow(jobId)) : activate();
  $("Edit").onclick = () => edit();
  $("Next").onclick = () => edit(true);
  $("Measure").onchange = () => { chart(); trace(); };
  $("Treatment").onchange = $("Pair").onchange = trace;
  $("Delete").onclick = () => {
    if (!window.confirm(t("confirm"))) return;
    perform(async () => {
      await api("/" + encodeURIComponent(result.id) + "/delete", {});
      catalog.runs = catalog.runs.filter(row => row.id !== result.id);
      library.sourceRemoved(result.id);
      edit();
    });
  };
  $("Export").onclick = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], {type: "application/json"}));
    const link = node("a");
    link.download = result.id + ".json";
    link.href = url;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  };
  $("SaveRule").onclick = () => perform(() => library.save(result.id, $("Treatment").value, $("Note").value));
  $("Transfer").onclick = () => {
    const arm = $("Treatment").value;
    const spec = result.design;
    transfer([{
      scenario_title: describe(spec, "title"), title: title(spec, arm), run_id:result.id,
      mode:result.config.mode, arm, team_size:result.config.team_size,
      question:describe(spec, "question"), rule:spec.instructions[arm],
      guidance:spec.guidance?.[arm] || scenarios(spec.key)?.guidance?.[arm],
    }], $("TransferNote"));
  };
  document.addEventListener("locale-changed", () => {
    if (!catalog) return;
    library.draw();
    if (result) showRun(result, true);
    else { providerList($("Provider").value); drawDesign(design, chosen()); }
    historyList();
  });
  new MutationObserver(activate).observe(workspace.root, {attributes:true, attributeFilter:["hidden"]});
  activate();
})();
