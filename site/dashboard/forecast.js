/* 未来预测. The controls describe the next run. All result labels and
 * calculations belong to the saved run, including when the form changes. */
(function () {
  "use strict";

  const $ = id => document.getElementById(id);
  const t = key => window.__("forecast." + key);
  const fmt = (key, params) => window.__f("forecast." + key, params);
  const root = "/api/research/forecast";
  const state = {overview: null, run: null, busy: false, settings: ""};
  const fields = ".fc-setup select, .fc-setup input, .fc-setup textarea";

  // Surface event-specific limitations without the event bank's implementation terms.
  const limitations = {
    cold_wave: "limit_weather", rainstorm_flood: "limit_weather", heat_wave: "limit_health",
    air_quality: "limit_health", industry_slowdown: "limit_industry", employment_policy: "limit_policy",
    earthquake: "limit_damage", outbreak: "limit_outbreak", war: "limit_war",
    factory_accident: "limit_region", mass_layoff: "limit_layoff",
  };

  function esc(value) {
    return String(value ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function pct(value) {
    return value == null ? "—" : Math.round(value * 100) + "%";
  }

  function num(value) {
    return value == null ? "—" : Number(value).toFixed(3);
  }

  async function api(path, body) {
    let response;
    try {
      response = await fetch(root + path, body ? {
        method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
      } : {method: "GET"});
    } catch (error) {
      throw new Error(fmt("no_backend", {error: error.message}));
    }
    const data = await response.json().catch(() => null);
    if (!response.ok || !data) throw new Error(data?.error || "HTTP " + response.status);
    return data;
  }

  function option(value, label) {
    return '<option value="' + esc(value) + '">' + esc(label) + '</option>';
  }

  function renderBank() {
    const select = $("fcEvent");
    const chosen = select.value;
    const events = state.overview.events || [];
    select.innerHTML = ["endogenous", "exogenous"].map(origin => {
      const list = events.filter(event => event.origin === origin);
      if (!list.length) return "";
      return '<optgroup label="' + esc(t(origin)) + '">' +
        list.map(event => option(event.id, event.name)).join("") + '</optgroup>';
    }).join("") + option("custom", t("custom"));
    if (chosen === "custom" || events.some(item => item.id === chosen)) select.value = chosen;
  }

  function fillForm(overview) {
    const limits = overview.limits || {};
    $("fcCity").innerHTML = (overview.cities || []).map(city =>
      option(city.slug ?? city.id, city.name || city.slug || city.id)).join("");
    $("fcHorizon").innerHTML = overview.horizons.map(h => option(h.key, h.label)).join("");
    $("fcSeeds").innerHTML = (limits.seeds || []).map(n => option(n, n)).join("");
    $("fcSample").innerHTML = (limits.residents || []).map(n => option(n, n)).join("");
    $("fcSeeds").value = String(limits.default_seeds || 3);
    $("fcSample").value = String(limits.default_residents || 12);
    $("fcProvider").innerHTML = option("", window.__("sim.default_model")) +
      (overview.providers || []).map(p => option(p.name || p.id,
        [p.name || p.id, p.model].filter(Boolean).join(" · ") + (p.is_default ? " ★" : ""))).join("");
    // Keep the first listed provider on a fresh form. A saved run can also use configured routing.
    const first = overview.providers?.[0];
    if (first) $("fcProvider").value = first.name || first.id || "";
    renderBank();
  }

  function buildPayload() {
    const payload = {
      city: $("fcCity").value, horizon: $("fcHorizon").value, event: $("fcEvent").value,
      seeds: Number($("fcSeeds").value), residents: Number($("fcSample").value),
      provider: $("fcProvider").value,
    };
    if (payload.event === "custom") {
      const origin = $("fcCustomOrigin").value;
      payload.event = "";
      payload.custom_event = {
        name: $("fcCustomName").value.trim(), description: $("fcCustomDescription").value.trim(), origin,
        keywords: origin === "endogenous" ? $("fcCustomKeywords").value.split(/[,，、\s]+/).filter(Boolean) : [],
      };
    }
    return payload;
  }

  function renderPlan() {
    if (!state.overview) return;
    const payload = buildPayload();
    const horizon = state.overview.horizons.find(h => h.key === payload.horizon) || state.overview.horizons[0];
    const custom = payload.custom_event;
    const event = custom || state.overview.events.find(e => e.id === payload.event);
    $("fcCustomWrap").hidden = !custom;
    $("fcKeywordField").hidden = custom?.origin !== "endogenous";
    $("fcChanged").hidden = !state.run || state.settings === JSON.stringify(payload);
    if (!horizon || !event) return;

    const external = event.origin === "exogenous";
    const duration = fmt(horizon.unit === "day" ? "days" : "months", {n: horizon.after_steps});
    const plan = {day: horizon.event_day, event: event.name || t("event_fallback"), seeds: payload.seeds, duration};
    const scope = external ? t("exogenous_note") : fmt("watch_note", plan);
    const compare = fmt(external ? "compare_external" : "compare_note", plan);
    const limit = limitations[event.id];
    $("fcEventNote").innerHTML =
      '<div class="fc-plan"><strong>' + esc(t(external ? "scope" : "watch")) + '</strong><span>' +
      esc(scope) + '</span><strong>' + esc(t("what_if")) + '</strong><span>' + esc(compare) + '</span></div>' +
      (event.summary ? '<p class="fc-note">' + esc(event.name) + ' · ' + esc(event.summary) +
        (limit ? " " + esc(t(limit)) : "") + '</p>' : "");

    const {seeds, residents, provider} = payload;
    const model = provider || window.__("sim.default_model");
    $("fcSettingsSummary").textContent = fmt("settings_summary", {seeds, residents, model});
    // Same as scenario.estimate_calls: briefs, environment, appraisals, judgement and interviews.
    const worlds = seeds * 2;
    const calls = worlds * horizon.total_steps * (residents + 1) + seeds * residents + worlds + residents;
    $("fcEstimate").innerHTML = esc(fmt("run_count", {worlds})) + " · <strong>" +
      esc(fmt("estimate", {calls})) + "</strong>";
  }

  function syncForm(run) {
    const event = run.event || {};
    if (run.city != null) $("fcCity").value = run.city;
    if (run.horizon && state.overview.horizons.some(h => h.key === run.horizon)) $("fcHorizon").value = run.horizon;
    if (event.id?.startsWith("custom_")) {
      $("fcEvent").value = "custom";
      $("fcCustomName").value = event.name || "";
      $("fcCustomDescription").value = event.summary === event.name ? "" : event.summary || "";
      $("fcCustomOrigin").value = event.origin;
      $("fcCustomKeywords").value = (event.signature?.keywords || []).join(", ");
    } else if (event.id) {
      $("fcEvent").value = event.id;
    }
    if (run.seeds) $("fcSeeds").value = String(run.seeds);
    if (run.residents) $("fcSample").value = String(run.residents);
    if (run.scenario?.provider != null) $("fcProvider").value = run.scenario.provider;
    state.settings = JSON.stringify(buildPayload());
    renderPlan();
  }

  function renderVerdict(run) {
    const title = [run.city_name || run.city, run.event?.name, run.horizon_label].filter(Boolean).join(" · ");
    const meta = [run.scenario?.start_date && fmt("start_date", {date: run.scenario.start_date}),
      fmt("simulation_count", {seeds: run.seeds}),
      run.created_at && fmt("completed", {date: run.created_at})].filter(Boolean);
    $("fcVerdict").innerHTML = '<h2><span>' + esc(t("results")) + '</span>' + esc(title) +
      '</h2><p class="fc-note">' + esc(meta.join(" · ")) + '</p>';
  }

  function renderMethod(run) {
    // A scenario-only event has no matching rule. A stored zero is not evidence of rarity.
    const external = run.event?.origin === "exogenous";
    const summary = $("fcMethodTitle");
    const key = external ? "score_method" : "method";
    summary.dataset.i18n = "forecast." + key;
    summary.textContent = t(key);
    if (external) {
      $("fcMatchRule").textContent = "";
      $("fcAgreement").textContent = "";
      $("fcBands").innerHTML = "";
      return;
    }
    const keywords = run.event?.signature?.keywords || [];
    $("fcMatchRule").textContent = t("match_rule") + (keywords.length
      ? " " + fmt("keywords", {words: keywords.join("、")}) : "");
    const agreement = run.verdict?.key === "insufficient" ? "" :
      run.agreement === "divergent" ? t("agree_diff") :
      run.agreement === "consistent" ? t(run.mechanism?.frequency >= 0.5 ? "agree_high" : "agree_low") : "";
    $("fcAgreement").textContent = agreement;
    // Bounds are inclusive on the low end. Use the server's thresholds, not rounded percentages.
    const bands = (state.overview.bands || []).filter(band => band.lower != null);
    $("fcBands").innerHTML = bands.map((band, index) => {
      const here = band.key === run.verdict?.key;
      const params = {low: pct(band.lower), high: pct(bands[index - 1]?.lower)};
      const range = fmt(!index ? "band_min" : band.lower === 0 ? "band_max" : "band_range", params);
      return '<li class="fc-band' + (here ? " is-current" : "") + '"><span>' + esc(range) +
        '</span> ' + esc(t("band_" + band.key)) + (here ? ' · ' + esc(t("band_now")) : "") + '</li>';
    }).join("");
  }

  function recordList(worlds, key, label) {
    const count = (worlds || []).reduce((n, w) => n + (w[key]?.length || 0), 0);
    if (!count) return "";
    const items = worlds.flatMap(world => (world[key] || []).map(record => {
      const group = /^s(\d+)-/.exec(world.world_id || "");
      const meta = fmt("record_meta", {day: record.day, severity: record.severity ?? "—"});
      return '<li><strong>' + esc(record.name) + '</strong><span class="fc-note">' +
        esc((group ? fmt("group", {n: group[1]}) + " · " : "") + meta) + '</span>' +
        (record.description ? '<p>' + esc(record.description) + '</p>' : "") + '</li>';
    })).join("");
    return '<details class="fc-more"><summary>' + esc(fmt(label, {n: count})) +
      '</summary><ul class="fc-list">' + items + '</ul></details>';
  }

  function renderTracks(run) {
    const m = run.mechanism || {};
    const resident = run.resident || {};
    const external = run.event?.origin === "exogenous";
    let html = "";
    if (external) {
      html = '<section><h3>' + esc(t("scope")) + '</h3><p>' + esc(t("exogenous_note")) + '</p></section>';
    } else {
      const missing = (m.quiet_worlds ?? run.seeds) - (m.ok_worlds || 0);
      html += '<section><h3>' + esc(t("frequency")) + '</h3>';
      if (m.ok_worlds) {
        html += '<p class="fc-big">' + esc(fmt("hits", {hits: m.hits, ok: m.ok_worlds})) + '</p>';
      }
      const insufficient = !m.ok_worlds || m.frequency == null || run.verdict?.key === "insufficient";
      html += '<p>' + esc(insufficient ? t("insufficient") : fmt("frequency_note", {rate: pct(m.frequency)})) + '</p>';
      if (missing > 0) html += '<p class="fc-warn">' + esc(fmt("incomplete_note", {missing})) + '</p>';
      html += recordList(m.hit_events, "matches", "hits_list");
      if (m.suspects) {
        html += recordList(m.suspect_events, "suspects", "suspects") ||
          '<p>' + esc(fmt("suspects", {n: m.suspects})) + '</p>';
      }
      html += '</section>';
    }
    html += '<section><h3>' + esc(t("resident")) + '</h3>';
    if (resident.n) {
      // Older records may keep the total but omit part or all of the individual answers.
      const totals = run.rehearsal || resident;
      const answers = resident.answers || [];
      const counts = ["yes", "partial", "no"].map(key =>
        totals[key] ?? answers.filter(a => a.occurs === key).length);
      const [yes, partial, no] = counts;
      if (yes + partial + no === resident.n) {
        html += '<p class="fc-big">' + esc(fmt("resident_counts", {yes, n: resident.n})) + '</p>' +
          '<p>' + esc(fmt("resident_parts", {partial, no})) + '</p>';
      } else {
        html += '<p class="fc-big">' + esc(fmt("resident_n", {n: resident.n})) + '</p>';
      }
      if (resident.rate != null) {
        html += '<p class="fc-note">' + esc(fmt("score", {rate: pct(resident.rate)})) + '</p>';
      }
    } else {
      html += '<p>' + esc(t("no_residents")) + '</p>';
    }
    if (resident.invalid) {
      html += '<p class="fc-warn">' + esc(fmt("resident_invalid_note", {bad: resident.invalid})) + '</p>';
    }
    $("fcTracks").innerHTML = html + '</section>';
  }

  function renderResidents(run) {
    const resident = run.resident || {};
    const answers = resident.answers || [];
    const labels = resident.labels || {};
    let html = "";
    for (const key of ["responses", "forms"]) {
      const items = Object.entries(resident[key] || {});
      if (items.length) {
        html += '<h4>' + esc(t(key)) + '</h4><p>' + items.map(([name, n]) =>
          esc(key === "responses" ? labels.response?.[name] || name : name) + " (" + esc(n) + ")"
        ).join(" · ") + '</p>';
      }
    }
    if (answers.length) {
      html += '<ul class="fc-list">' + answers.map(answer => {
        const who = answer.agent_name || "#" + answer.agent_id;
        const says = labels.occurs?.[answer.occurs] || answer.occurs || t("invalid_answer");
        return '<li><strong>' + esc(who) + '</strong><span class="fc-note">' + esc(says) +
          '</span><p>' + esc(answer.one_line) + '</p></li>';
      }).join("") + '</ul>';
    }
    $("fcResidentTrack").innerHTML = html ? '<details class="fc-more"><summary>' +
      esc(fmt("answers_title", {n: answers.length || resident.n})) + '</summary>' + html + '</details>' : "";
  }

  function signed(value) {
    if (value == null) return "—";
    const rounded = num(value);
    if (value && Number(rounded) === 0) return value > 0 ? "< 0.001" : "> −0.001";
    return (value > 0 ? "+" : "") + rounded;
  }

  function gap(value) {
    if (value == null) return "—";
    if (value === 0) return t("same_points");
    if (Math.abs(value) < 0.001) return t("tiny_gap");
    return fmt(value > 0 ? "higher_points" : "lower_points", {value: num(Math.abs(value))});
  }

  function direction(row) {
    if (row.ci_low == null || row.ci_high == null) return t("no_interval");
    if (row.ci_low === 0 && row.ci_high === 0) return t("no_gap");
    if (row.ci_low <= 0 && row.ci_high >= 0) return t("unclear");
    return t(row.ci_low > 0 ? "higher" : "lower");
  }

  function renderImpact(run) {
    const effects = run.impact?.effects || [];
    if (!effects.length) {
      $("fcImpact").innerHTML = '<p>' + esc(t("no_effects")) + '</p>';
      return;
    }
    // Keep the headline measures in their original units. No ranking across different scales.
    const highlights = effects.filter(row => ["emotion", "stress", "econ_security"].includes(row.metric));
    const shown = highlights.length ? highlights : effects.slice(0, 3);
    let html = '<div class="fc-measures">' + shown.map(row =>
      '<div><strong>' + esc(row.metric_label || row.metric) + '</strong><b>' + esc(gap(row.mean)) +
      '</b><span class="fc-note">' + esc(direction(row)) + '</span></div>'
    ).join("") + '</div>';
    if (effects.some(row => row.balanced === false)) {
      html += '<p class="fc-note fc-warn">' + esc(t("unbalanced_note")) + '</p>';
    }
    const columns = ["metric", "change", "ci", "pre_gap", "did", "seed_groups", "replication", "n"];
    const headers = columns.map(key => '<th scope="col">' + esc(t(key)) + '</th>').join("");
    const rows = effects.map(row => {
      const ci = row.ci_low == null || row.ci_high == null ? "—" :
        "[" + num(row.ci_low) + ", " + num(row.ci_high) + "]";
      const cells = [signed(row.mean), ci, signed(row.pre_gap), signed(row.did), row.seeds ?? "—",
        row.verdict ? t("repl_" + row.verdict) : "—", row.n ?? "—"];
      return '<tr><th scope="row">' + esc(row.metric_label || row.metric) + '</th>' +
        cells.map(cell => '<td>' + esc(cell) + '</td>').join("") + '</tr>';
    }).join("");
    $("fcImpact").innerHTML = html + '<details class="fc-more"><summary>' +
      esc(fmt("details", {n: effects.length})) + '</summary><p class="fc-note">' + esc(t("cols_note")) +
      '</p><p class="fc-note">' + esc(t("ci_note")) + '</p><div class="rw-table-scroll" tabindex="0">' +
      '<table class="rw-table"><thead><tr>' + headers + '</tr></thead><tbody>' + rows +
      '</tbody></table></div></details>';
  }

  function showResults(run) {
    renderVerdict(run);
    renderMethod(run);
    renderTracks(run);
    renderImpact(run);
    renderResidents(run);
    $("fcResults").hidden = false;
  }

  function openRun(run) {
    state.run = run;
    syncForm(run);
    showResults(run);
    window.GAWorldResearchLinks.update({fc: run.id});
  }

  function progress(text, error = false) {
    $("fcProgress").textContent = text;
    $("fcProgress").classList.toggle("is-error", error);
  }

  async function start() {
    if (!state.overview || state.busy) return;
    const payload = buildPayload();
    const custom = payload.custom_event;
    if (custom && (!custom.name || (custom.origin === "endogenous" && !custom.keywords.length))) {
      progress(t(custom.name ? "keywords_needed" : "name_needed"), true);
      $(custom.name ? "fcCustomKeywords" : "fcCustomName").focus();
      return;
    }
    state.busy = true;
    const release = window.setButtonBusy($("fcStart"), "forecast.running");
    const controls = document.querySelectorAll(fields);
    controls.forEach(field => { field.disabled = true; });
    try {
      progress(t("starting"));
      const job = await api("/run", payload);
      for (;;) {
        const record = await api("/jobs/" + encodeURIComponent(job.job_id));
        if (record.status === "done") {
          openRun(await api("/" + encodeURIComponent(record.result.run_id)));
          progress("");
          break;
        }
        if (record.status === "failed" || record.status === "error") throw new Error(record.error || t("failed"));
        progress(record.message || t("running"));
        await new Promise(resolve => setTimeout(resolve, 1500));
      }
    } catch (error) {
      progress(error.message, true);
    } finally {
      state.busy = false;
      controls.forEach(field => { field.disabled = false; });
      release();
    }
  }

  async function load() {
    const overview = await api("");
    // Locale changes on other workbench tabs can arrive after a failed load.
    if (!Array.isArray(overview?.horizons) || !Array.isArray(overview?.events)) {
      throw new Error(t("load_failed"));
    }
    state.overview = overview;
    fillForm(overview);
    renderPlan();
    const id = new URLSearchParams(window.location.search).get("fc") || overview.runs?.[0]?.id;
    if (id) {
      try {
        const saved = overview.runs?.find(run => run.id === id);
        openRun(saved?.mechanism ? saved : await api("/" + encodeURIComponent(id)));
      } catch {
        progress(t("load_failed"), true);
      }
    }
    $("fcStart").disabled = false;
  }

  function boot() {
    $("fcStart").addEventListener("click", start);
    document.querySelectorAll(fields).forEach(field => {
      field.addEventListener(field.tagName === "SELECT" ? "change" : "input", () => {
        progress("");
        renderPlan();
      });
    });
    document.addEventListener("locale-changed", () => {
      if (!state.overview) return;
      renderBank();
      $("fcProvider").options[0].text = window.__("sim.default_model");
      renderPlan();
      if (state.run) showResults(state.run);
    });
    load().catch(error => progress(error.message, true));
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else setTimeout(boot, 0);
})();
