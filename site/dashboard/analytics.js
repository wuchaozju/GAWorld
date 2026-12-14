
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
// Analytics view: renders the artifacts of a finished (or running) simulation
// as SVG. No chart library — every figure below is a string of SVG built from
// the /api/analytics/* payloads, so the page works fully offline.
//
// Any past run can be analysed, not just the current one: /api/analytics/runs
// lists the live run, the archives the visualizer keeps under
// <visualization>/runs/ and the scenario (compare-event) runs, each tagged with
// the sections its artifacts can fill. The selection rides in ?run= so a run is
// linkable.
(function () {
  "use strict";

  var PALETTE = [
    "#0b7a5e", "#3e6474", "#d6a81e", "#c03a45", "#7b5ea7",
    "#17936c", "#b3703a", "#4a7fb5", "#8a9a3f", "#a4478b",
  ];

  /* The seeded state variables, finance rows and time bands get a translated
     label; anything else the simulator emits falls back to its raw key.
     These are the machine keys, not the text — the text comes from the locale
     at call time, because a module-level literal would freeze whatever language
     was current when this file was evaluated. */
  var METRIC_KEYS = [
    "emotion", "stress", "econ_security", "city_identity", "policy_sensitivity",
    "platform_dependence", "risk_preference", "voice_propensity", "mobility_intent",
    "energy", "fatigue_debt", "hunger", "social_need", "self_control",
    "time_pressure", "stance_score", "toxicity_score", "misinformation_risk",
    "cross_viewpoint_exposure", "intervention_reward", "metric",
    "phys_health", "mental_health", "chronic_burden",
  ];
  var ECON_KEYS = [
    "balance", "income", "expense", "checking", "savings", "investment",
    "debt", "econ_security", "engel_coefficient",
  ];
  var PERIOD_KEYS = ["morning", "noon", "afternoon", "evening", "night"];

  /* `key` doubles as an identifier elsewhere, so an unknown one is shown raw
     rather than replaced by a missing-key name. */
  function lookup(known, prefix, key) {
    return known.indexOf(key) >= 0 ? __(prefix + String(key).replace(/-/g, "_")) : key;
  }
  function econLabel(key) { return lookup(ECON_KEYS, "an.econ_", key); }
  function periodLabel(key) { return lookup(PERIOD_KEYS, "an.period_", key); }

  /* The exporter takes plain maps, so build them from the current locale each
     time rather than handing it a table frozen at load. */
  function labelTables() {
    function table(keys, prefix) {
      var out = {};
      keys.forEach(function (key) { out[key] = __(prefix + key.replace(/-/g, "_")); });
      return out;
    }
    return {
      metric: table(METRIC_KEYS, "an.metric_"),
      econ: table(ECON_KEYS, "an.econ_"),
      period: table(PERIOD_KEYS, "an.period_"),
      // The exporter is pure and reaches for no globals, so the translator and
      // the language tag for the HTML report travel with the labels.
      t: __,
      lang: typeof getLocale === "function" ? getLocale() : "zh-CN",
    };
  }

  var EVENT_COLORS = {
    natural: "#3c5a68", technology: "#7b5ea7", policy: "#0e7a58",
    economy: "#d6a81e", social: "#c04545", health: "#b3703a",
  };

  var state = {
    overview: null, history: null, economy: null,
    social: null, behavior: null, events: null,
    system: null,      // whole-system cross-world summary
    metrics: [],        // selected state metrics
    agents: [],         // selected agent ids (strings)
    topic: "overview",
    econSeries: ["balance", "income", "expense"],
    runs: [],           // every analysable run, newest first
    runId: "",          // "" = the current run
    runInfo: null,      // the selected entry of state.runs
    runRoster: [],      // identities recorded by the selected trace, not today's city
  };

  var exporter = window.GAWorldAnalyticsExport;
  var managed = document.body.hasAttribute("data-results-workbench");
  var loadRequest = 0;

  function $(id) { return document.getElementById(id); }

  function esc(text) {
    return String(text == null ? "" : text).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  function metricLabel(key) { return lookup(METRIC_KEYS, "an.metric_", key); }
  function color(index) { return PALETTE[index % PALETTE.length]; }
  function num(value, digits) {
    if (value == null || isNaN(value)) return "—";
    return Number(value).toFixed(digits == null ? 2 : digits);
  }
  function compact(value) {
    if (value == null || isNaN(value)) return "—";
    var abs = Math.abs(value);
    if (typeof getLocale === "function" && getLocale() === "en") {
      if (abs >= 1e9) return (value / 1e9).toFixed(2) + "B";
      if (abs >= 1e6) return (value / 1e6).toFixed(2) + "M";
      if (abs >= 1e4) return (value / 1e3).toFixed(2) + "k";
    }
    if (abs >= 1e8) return (value / 1e8).toFixed(2) + __("an.unit_yi");
    if (abs >= 1e4) return (value / 1e4).toFixed(2) + __("an.unit_wan");
    return Number(value).toFixed(abs >= 100 ? 0 : 2);
  }

  async function api(path, params) {
    var query = params ? "?" + new URLSearchParams(params).toString() : "";
    var res = await fetch(path + query, { headers: { Accept: "application/json" } });
    if (!res.ok) throw new Error(path + " → HTTP " + res.status);
    return res.json();
  }

  // Every section of one page load reads the same run.
  function section(name) {
    return api("/api/analytics/" + name, state.runId ? { run: state.runId } : null);
  }

  function note(message) {
    return '<p class="an-empty">' + esc(message) + "</p>";
  }

  function reading(id, headline, scope) {
    $(id).innerHTML = gwHTML(headline ? '<strong>' + esc(headline) + '</strong><p>' + esc(scope) + '</p>' : "");
  }

  function signed(value, digits = 3) {
    if (!Number.isFinite(value)) return "—";
    var shown = num(value, digits);
    if (value && Number(shown) === 0) return (value > 0 ? "+" : "") + value.toExponential(1);
    return (value > 0 ? "+" : "") + displayNumber(value, digits);
  }

  function displayNumber(value, digits) {
    return num(value, digits).replace(/\B(?=(\d{3})+\.)/g, ",");
  }

  function stateChange(metric, ids) {
    var deltas = state.history?.deltas?.[metric] || {};
    var selected = ids || Object.keys(deltas);
    var rows = selected.map(id => deltas[id]).filter(row =>
      Number.isFinite(row?.first) && Number.isFinite(row.last) && Number.isFinite(row.delta));
    if (!rows.length) return null;
    var mean = key => rows.reduce((sum, row) => sum + row[key], 0) / rows.length;
    return {metric: metricLabel(metric), count: rows.length, first: mean("first"), last: mean("last"),
      delta: mean("delta"), paired: selected.some(id => state.history.series?.[metric]?.[id]?.length > 1)};
  }

  function describeChange(row, digits = 3) {
    return __f(row.count === 1 ? "analytics.individual_change" : "analytics.mean_change",
      {metric: row.metric, count: row.count, first: displayNumber(row.first, digits),
        last: displayNumber(row.last, digits), delta: signed(row.delta, digits)});
  }

  function strokePattern(id) {
    var i = state.agents.indexOf(String(id));
    return ["none", "8 4", "2 3", "9 3 2 3"][Math.max(0, i) % 4];
  }

  function lineKey(id) {
    return '<svg aria-hidden="true" width="26" height="10"><path d="M0 5H26" stroke-width="3" stroke="' +
      agentColor(id) + '" stroke-dasharray="' + strokePattern(id) + '"/></svg>';
  }

  function endpoints(item) {
    var start = item.points.findIndex(Number.isFinite);
    if (start < 0) return null;
    var end = item.points.findLastIndex(Number.isFinite);
    var paired = end > start && (!item.days || item.days[end] > item.days[start]);
    var first = item.points[start], last = item.points[end];
    return {first, last, delta: paired ? last - first : null, start, end};
  }

  // A numeric key remains usable without hover, colour vision or JavaScript
  // in the offline report. History uses original statistics, not thinned data.
  function readings(series, digits) {
    var rows = series.map(function (item) {
      var point = endpoints(item);
      var stat = item.stat || point;
      var tag = index => item.days ? '<small>' + esc(__f("results.day", {day: item.days[index]})) + '</small>' : "";
      return '<tr><th scope="row">' + lineKey(item.id) + esc(item.label) + '</th>' +
        (!point ? '<td colspan="3">' + esc(__("analytics.unavailable")) + '</td>' :
          '<td>' + displayNumber(stat.first, digits) + tag(point.start) + '</td>' +
          (point.delta == null ? '<td colspan="2">' + esc(__(point.end === point.start ? "analytics.single_sample" : "analytics.single_day")) + '</td>' :
            '<td>' + displayNumber(stat.last, digits) + tag(point.end) + '</td><td>' + esc(signed(stat.delta, digits)) + '</td>')) +
        '</tr>';
    });
    return '<div class="an-readings"><table><thead><tr>' +
      ["analytics.pick_agent", "analytics.first_value", "analytics.last_value", "analytics.change_value"]
        .map(key => '<th scope="col">' + esc(__(key)) + '</th>').join("") +
      '</tr></thead><tbody>' + rows.join("") + '</tbody></table></div>';
  }

  /* ------------------------------------------------------------ primitives */

  // Multi-series line chart. Each series is {label, color, points:[y|null]};
  // Ledgers have actual simulation days. The state API only provides points
  // in sample order, so do not align those with the replay or infer dates.
  function lineChart(series, opts) {
    opts = opts || {};
    var W = 320, H = 150, padL = 34, padR = 8, padT = 10, padB = 20;
    var live = series.filter(function (s) { return s.points && s.points.length; });
    if (!live.length) return note(__("an.no_data"));

    var min = Infinity, max = -Infinity;
    live.forEach(function (s) {
      s.points.forEach(function (v) {
        if (Number.isFinite(v)) { min = Math.min(min, v); max = Math.max(max, v); }
      });
    });
    if (!Number.isFinite(min)) return note(__("an.no_data"));
    var lo = opts.yMin != null ? Math.min(min, opts.yMin) : min;
    var hi = opts.yMax != null ? Math.max(max, opts.yMax) : max;
    if (hi - lo < 1e-9) { hi = lo + Math.max(1e-6, Math.abs(lo) * 0.1 || 1); }

    var maxLen = Math.max.apply(null, live.map(function (s) { return s.points.length; }));
    var x = function (i, days) {
      if (days && opts.days) {
        var first = opts.days[0], span = opts.days.at(-1) - first;
        return padL + (span ? (days[i] - first) / span : 0.5) * (W - padL - padR);
      }
      var t = maxLen > 1 ? i / (maxLen - 1) : 0;
      return padL + t * (W - padL - padR);
    };
    var y = function (v) {
      return padT + (1 - (v - lo) / (hi - lo)) * (H - padT - padB);
    };

    var grid = "", i;
    for (i = 0; i <= 4; i++) {
      var value = lo + ((hi - lo) * i) / 4;
      var gy = y(value).toFixed(1);
      grid += '<line x1="' + padL + '" y1="' + gy + '" x2="' + (W - padR) + '" y2="' + gy +
        '" stroke="var(--line)" stroke-width="1"/>' +
        '<text x="' + (padL - 4) + '" y="' + (Number(gy) + 3).toFixed(1) +
        '" font-size="8" fill="var(--faint)" text-anchor="end">' + esc(compact(value)) + "</text>";
    }
    // Zero baseline stands out when a series crosses it (deltas, net income).
    if (lo < 0 && hi > 0) {
      grid += '<line x1="' + padL + '" y1="' + y(0).toFixed(1) + '" x2="' + (W - padR) +
        '" y2="' + y(0).toFixed(1) + '" stroke="var(--line-strong)" stroke-width="1" stroke-dasharray="3 3"/>';
    }

    var paths = live.map(function (s, index) {
      var segments = [], dots = [], open = false;
      s.points.forEach(function (v, idx) {
        if (v == null || isNaN(v)) { open = false; return; }
        var px = x(idx, s.days).toFixed(1), py = y(v).toFixed(1);
        if (!open && s.points[idx + 1] == null) {
          dots.push('<circle cx="' + px + '" cy="' + py + '" r="2.4" fill="' + s.color + '"/>');
        }
        segments.push((open ? "L" : "M") + px + " " + py);
        open = true;
      });
      if (!segments.length) return "";
      return '<g><title>' + esc(s.label) + '</title><path d="' + segments.join(" ") + '" fill="none" stroke="' +
        (s.color || color(index)) + '" stroke-width="2.2" stroke-dasharray="' + strokePattern(s.id) +
        '" stroke-linejoin="round"/>' + dots.join("") + "</g>";
    }).join("");

    var xAxis = "";
    if (opts.days || opts.xLabels) {
      var labels = opts.days || opts.xLabels;
      var ticks = opts.days ? [0, labels.length - 1] : [0, Math.floor(labels.length / 2), labels.length - 1];
      new Set(ticks).forEach(function (idx) {
        if (idx < 0 || idx >= labels.length) return;
        var anchor = labels.length === 1 ? "middle" : idx === 0 ? "start" : idx === labels.length - 1 ? "end" : "middle";
        xAxis += '<text x="' + x(idx, opts.days).toFixed(1) + '" y="' + (H - 5) +
          '" font-size="8" fill="var(--faint)" text-anchor="' + anchor + '">' +
          esc(opts.days ? __f("results.day", {day: labels[idx]}) : labels[idx]) + "</text>";
      });
    } else {
      xAxis = '<text x="' + (W - padR) + '" y="' + (H - 5) +
        '" font-size="8" fill="var(--faint)" text-anchor="end">' +
        esc(__f("analytics.samples", { count: maxLen })) + "</text>";
    }

    return '<svg class="an-chart" viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="' +
      esc(opts.label || live[0].label) + '">' +
      grid + paths + xAxis + "</svg>";
  }

  // Text stays at reading size when a narrow plot or long label wraps.
  function barChart(items, opts = {}) {
    if (!items.length) return note(__("an.no_data"));
    var lo = Math.min(0, ...items.map(item => item.value));
    var hi = Math.max(0, ...items.map(item => item.value));
    var span = hi - lo || 1, origin = -100 * lo / span;
    return '<ul class="an-bars" style="--zero:' + origin + '%">' + items.map(function (item) {
      var pos = 100 * item.value / span;
      var fill = item.color || (opts.diverging && pos < 0 ? "var(--amber)" : "var(--steel)");
      return '<li><span>' + esc(item.label) + '</span><i aria-hidden="true"><b style="left:' +
        (origin + Math.min(0, pos)) + '%;width:' + Math.abs(pos) + '%;background:' + esc(fill) + '"></b></i>' +
        '<strong>' + esc(item.display || num(item.value, 3)) + '</strong></li>';
    }).join("") + '</ul>';
  }

  function radarChart(axes, entries) {
    if (!axes.length || !entries.length) return note(__("an.no_data"));
    var cx = 110, cy = 110, R = 74, n = axes.length;
    var angle = function (i) { return (-90 + (i * 360) / n) * (Math.PI / 180); };
    var point = function (i, r) { return [cx + Math.cos(angle(i)) * r, cy + Math.sin(angle(i)) * r]; };

    var rings = [0.25, 0.5, 0.75, 1].map(function (f) {
      var pts = axes.map(function (_, i) {
        return point(i, R * f).map(function (v) { return v.toFixed(1); }).join(",");
      }).join(" ");
      return '<polygon points="' + pts + '" fill="none" stroke="var(--line)" stroke-width="1"/>';
    }).join("");

    var labels = axes.map(function (key, i) {
      var p = point(i, R + 16);
      return '<text x="' + p[0].toFixed(1) + '" y="' + (p[1] + 3).toFixed(1) +
        '" font-size="10" fill="var(--ink)" text-anchor="middle">' + (i + 1) + "</text>";
    }).join("");

    var shapes = entries.map(function (entry, index) {
      var stroke = entry.color || color(index);
      var pts = axes.map(function (key, i) {
        var v = Math.max(0, Math.min(1, Number(entry.values[key]) || 0));
        return point(i, R * v).map(function (c) { return c.toFixed(1); }).join(",");
      }).join(" ");
      return '<polygon points="' + pts + '" fill="' + stroke + '" fill-opacity="0.13" stroke="' +
        stroke + '" stroke-width="2" stroke-dasharray="' + strokePattern(entry.label) + '"/>';
    }).join("");

    return '<svg class="an-chart is-compact" viewBox="0 0 220 220" role="img" aria-label="' +
      esc(__("analytics.final_profile")) + '">' + rings + shapes + labels + "</svg>" +
      '<ol class="an-radar-key">' + axes.map(key => '<li>' + esc(metricLabel(key)) + '</li>').join("") + '</ol>';
  }

  function heatmap(rows, cols, lookup, labelFor) {
    if (!rows.length || !cols.length) return note(__("an.no_data"));
    var max = Math.max(...rows.flatMap(row => cols.map(col => lookup(row, col) || 0))) || 1;
    var header = cols.map(col => '<th scope="col">' + esc(col) + '</th>').join("");
    var body = rows.map(function (row) {
      var cells = cols.map(function (col) {
        var value = lookup(row, col) || 0;
        var weight = Math.round(5 + 30 * value / max);
        return '<td style="--intensity:' + weight + '%">' + num(value, 3) + '</td>';
      }).join("");
      return '<tr><th scope="row">' + esc(labelFor(row)) + '</th>' + cells + '</tr>';
    }).join("");
    return '<table class="an-heat"><thead><tr><th>' + esc(__("an.th_period")) + '</th>' +
      header + '</tr></thead><tbody>' + body + '</tbody></table>';
  }

  /* -------------------------------------------------------------- sections */

  function topicStats() {
    if (!state.overview) return {};
    var periods = (state.overview.city_indicators || []).length;
    return {
      overview: __f("results.frames", {count: state.overview.frame_count || 0}),
      city: periods && __f("analytics.periods", {count: periods}),
      history: state.history.available && __f("an.people_count", {count: state.history.agents.length}),
      economy: state.economy.available && (state.economy.ledger.length
        ? __f("an.people_count", {count: state.economy.ledger.length}) : __("analytics.snapshot")),
      social: state.social.available && __f("analytics.ties", {count: state.social.links.length}),
      behavior: state.behavior.available && __f("analytics.visits", {
        count: state.behavior.places.length,
      }),
      events: state.events.available && __f("results.frames", {count: state.events.timeline.length}),
    };
  }

  function selectTopic(topic) {
    var stats = topicStats();
    if (Object.hasOwn(stats, topic) && stats[topic]) state.topic = topic;
    else state.topic = topic === "history" && topicResidents("economy").length ? "economy" : "overview";
    $("anTopics").hidden = !state.overview;
    document.querySelectorAll("[data-an-topic]").forEach(function (button) {
      var key = button.dataset.anTopic;
      button.disabled = !stats[key];
      button.querySelector("small").textContent = stats[key] || __("analytics.unavailable");
      button.setAttribute("aria-pressed", String(key === state.topic));
    });
    document.querySelectorAll("[data-an-panel]").forEach(function (panel) {
      panel.hidden = !state.overview || panel.dataset.anPanel !== state.topic;
    });
    var note = $("anRunNote");
    note.hidden = !state.overview || state.topic === topic;
    note.textContent = note.hidden ? "" : __("analytics.missing_topic");
    $("anResidents").hidden = !state.overview || !topicResidents(state.topic).length;
    if (!$("anResidents").hidden) renderResidents();
    if (state.topic === "social") ensureSocial();
    queueFit();
    return state.topic;
  }

  function renderOverview() {
    var data = state.overview;
    if (!data) return;
    window.GAWorldCityIndicators?.render(data.city_indicators || []);
    var span = data.day_span ? __f("results.day_range", data.day_span) : __("analytics.undated");
    var lead = data.top_movers?.[0];
    var main = lead && stateChange(lead.metric);
    var range = __f("analytics.recorded", {range: span, frames: data.frame_count ?? "—"});
    var finding = !main ? __("analytics.no_deltas") : !main.paired ? __("analytics.no_pairs")
      : lead.mean_delta === 0 ? __("analytics.flat_means") : describeChange({...main, delta: lead.mean_delta}, 4);
    reading("anOverviewReading", range + " " + finding, main ? __("analytics.mean_scope") : __("analytics.coverage"));
    var cards = [
      { label: __("analytics.sampled_agents"), value: data.agent_count,
        hint: __f("an.kpi_metrics_hint", { count: data.metric_count }) },
      { label: __("an.kpi_steps"), value: data.step_count, hint: __("analytics.longest_series") },
      { label: __("an.kpi_frames"), value: data.frame_count,
        hint: __(data.finished ? "an.kpi_finished" : "results.unfinished") },
      { label: __("an.kpi_events"), value: data.event_total, hint: __("analytics.events_per_frame") },
      { label: __("an.kpi_diary"), value: data.diary_count, hint: __("an.kpi_diary_hint") },
      { label: __("an.kpi_relations"), value: data.relationship_total, hint: __("an.kpi_relations_hint") },
    ];
    $("anOverview").innerHTML = gwHTML(cards.map(function (card) {
      return '<article class="an-kpi"><span class="an-kpi-label">' + esc(card.label) +
        '</span><strong class="an-kpi-value">' + esc(card.value == null ? "—" : card.value) +
        '</strong><span class="an-kpi-hint">' + esc(card.hint) + "</span></article>";
    }).join(""));

    var movers = (data.top_movers || []).map(function (item) {
      return { label: metricLabel(item.metric), value: item.mean_delta, display: signed(item.mean_delta, 4) };
    });
    $("anMovers").innerHTML = gwHTML(movers.length
      ? barChart(movers, { diverging: true })
      : note(__("analytics.no_deltas")));

    var meta = data.sim_meta || {};
    $("anRunMeta").innerHTML = gwHTML([
      [__("analytics.planned_days"), meta.sim_days],
      [__("an.meta_seconds"), meta.seconds_per_day],
      [__("analytics.step_minutes"), meta.time_step_minutes == null ? __("an.meta_default") : meta.time_step_minutes],
      [__("an.meta_map"), meta.map_path],
      [__("an.meta_generated"), data.generated_at],
      [__("an.meta_updated"), data.last_updated],
    ].map(function (pair) {
      return '<div><dt>' + esc(pair[0]) + "</dt><dd>" + esc(pair[1] == null || pair[1] === "" ? "—" : pair[1]) + "</dd></div>";
    }).join(""));
  }

  function topicResidents(topic) {
    if (topic === "history" && state.history?.available) return state.history.agents;
    if (topic === "economy" && state.economy?.available) return state.economy.ledger || [];
    return [];
  }

  function defaultAgents() {
    var options = topicResidents(state.topic);
    if (!options.length) options = topicResidents("history");
    if (!options.length) options = topicResidents("economy");
    return options.slice(0, 4).map(function (agent) { return String(agent.id); });
  }

  function agentColor(agentId) {
    var i = Math.max(0, state.agents.indexOf(String(agentId)));
    return i < PALETTE.length ? "var(--series-" + i + ", " + color(i) + ")" : "hsl(" + Math.round((i * 137.5) % 360) + ", 56%, 45%)";
  }

  function updateAgentCount(matches) {
    if (matches == null) matches = $("anAgentPicker").querySelectorAll("[data-agent]").length;
    $("anAgentCount").textContent = __f("analytics.agent_count", {matches: matches, count: state.agents.length});
    $("anAgentClear").disabled = !state.agents.length;
  }

  function renderResidents() {
    var query = ($("anAgentSearch").value || "").trim().toLowerCase();
    var matches = topicResidents(state.topic).filter(function (agent) {
      return query.startsWith("#") ? String(agent.id) === query.slice(1)
        : (agent.name + " " + agent.id).toLowerCase().includes(query);
    });
    updateAgentCount(matches.length);
    $("anAgentPicker").innerHTML = gwHTML(matches.length ? matches.map(function (agent) {
      var on = state.agents.includes(String(agent.id));
      return '<button type="button" class="an-chip' + (on ? " is-on" : "") + '" aria-pressed="' + on +
        '" data-agent="' + esc(agent.id) + '">' + esc(agent.name) + ' <small>#' + esc(agent.id) + "</small></button>";
    }).join("") : note(__("analytics.no_match")));
  }

  function renderLegend(id, topic) {
    var agents = new Map(topicResidents(topic).map(function (agent) { return [String(agent.id), agent.name]; }));
    $(id).innerHTML = gwHTML(state.agents.map(function (agentId) {
      var present = agents.has(agentId);
      var name = agents.get(agentId) || state.runRoster.find(item => String(item.id) === agentId)?.name || "";
      return '<span>' + (present ? lineKey(agentId) : "") +
        esc(name) + ' #' + esc(agentId) + (present ? "" : " · " + esc(__("analytics.unavailable"))) + "</span>";
    }).join(""));
  }

  function renderStateControls() {
    var data = state.history;
    if (!data || !data.available) {
      // Switching to a run without state artifacts must not leave the previous
      // run's chips behind.
      $("anMetricPicker").innerHTML = gwHTML("");
      return;
    }
    $("anMetricPicker").innerHTML = gwHTML(data.metrics.map(function (key) {
      var on = state.metrics.indexOf(key) >= 0;
      return '<button type="button" class="an-chip' + (on ? " is-on" : "") +
        '" aria-pressed="' + on + '" data-metric="' + esc(key) + '">' + esc(metricLabel(key)) + "</button>";
    }).join(""));
  }

  function renderStateCharts() {
    var data = state.history;
    $("anStateReading").innerHTML = "";
    renderLegend("anStateLegend", "history");
    if (!data || !data.available) {
      $("anStateGrid").innerHTML = gwHTML(note(__("an.empty_history")));
      $("anStateDelta").innerHTML = gwHTML("");
      $("anStateRadar").innerHTML = gwHTML("");
      return;
    }
    var hasData = data.agents.some(agent => state.agents.includes(String(agent.id)));
    $("anStateSummary").hidden = !state.metrics.length || !hasData;
    if ($("anStateSummary").hidden) {
      var reason = !state.metrics.length || !state.agents.length ? "an.pick_metric_agent" : "analytics.no_matching_history";
      $("anStateGrid").innerHTML = gwHTML(note(__(reason)));
      $("anStateDelta").innerHTML = gwHTML("");
      $("anStateRadar").innerHTML = gwHTML("");
      return;
    }

    var names = new Map(data.agents.map(agent => [String(agent.id), agent.name]));
    var changes = state.metrics.map(metric => stateChange(metric, state.agents)).filter(Boolean);
    var lead = changes.filter(row => row.paired).sort((a,b) => Math.abs(b.delta) - Math.abs(a.delta))[0];
    reading("anStateReading", lead ? describeChange(lead) : __(changes.length ? "analytics.no_pairs" : "analytics.no_deltas"),
      [__("analytics.state_scope"), __("analytics.mean_scope"), data.sampled ? __("analytics.sample_note") : ""].join(" ").trim());
    $("anStateGrid").innerHTML = gwHTML(state.metrics.map(function (metric) {
      var perAgent = data.series[metric] || {};
      var deltas = data.deltas[metric] || {};
      var series = state.agents.map(function (agentId) {
        return { id: agentId, label: names.get(agentId) || "#" + agentId, color: agentColor(agentId),
          points: perAgent[agentId] || [], stat: deltas[agentId] };
      });
      var change = stateChange(metric, state.agents);
      var badge = change?.paired ? "Δ " + signed(change.delta) + " · " + __f("an.people_count", {count: change.count})
        : __(change ? "analytics.no_pairs" : "analytics.unavailable");
      return '<article class="an-card"><header class="an-card-head"><h3>' + esc(metricLabel(metric)) +
        '</h3><span class="an-badge">' + esc(badge) + "</span></header>" +
        lineChart(series, { yMin: 0, yMax: 1, label: metricLabel(metric) }) + (change ? readings(series, 3) : "") + "</article>";
    }).join(""));

    // Start → end movement, one bar per metric per selected agent.
    var bars = [];
    state.metrics.forEach(function (metric) {
      state.agents.forEach(function (agentId) {
        var stats = (data.deltas[metric] || {})[agentId];
        if (!stats || stats.delta == null || !(data.series[metric]?.[agentId]?.length > 1)) return;
        var name = names.get(agentId) || agentId;
        bars.push({
          label: metricLabel(metric) + (state.agents.length > 1 ? " · " + name : ""),
          value: stats.delta,
          display: signed(stats.delta),
        });
      });
    });
    $("anStateDelta").innerHTML = gwHTML(bars.length
      ? barChart(bars, { diverging: true })
      : note(__("an.no_change_data")));

    var axes = state.metrics.slice(0, 9);
    var entries = state.agents.map(function (agentId) {
      var values = {};
      axes.forEach(function (metric) {
        var stats = (data.deltas[metric] || {})[agentId];
        values[metric] = stats?.last;
      });
      return { label: agentId, color: agentColor(agentId), values: values };
    }).filter(entry => axes.every(key => Number.isFinite(entry.values[key])));
    $("anStateRadar").innerHTML = gwHTML(axes.length < 3 ? note(__("analytics.radar_min")) :
      radarChart(axes, entries) + (entries.length < state.agents.length ? note(__("analytics.radar_missing")) : ""));
  }

  function renderEconomy() {
    var data = state.economy;
    var picker = $("anEconSeriesPicker");
    $("anEconControls").hidden = !topicResidents("economy").length;
    picker.innerHTML = "";
    $("anEconLegend").innerHTML = "";
    $("anEconReading").innerHTML = "";
    if (!data || !data.available) {
      $("anEconGrid").innerHTML = gwHTML(note(__("an.empty_economy")));
      $("anEconWealth").innerHTML = gwHTML("");
      $("anEconMacro").innerHTML = gwHTML("");
      return;
    }

    if (data.ledger.length) renderLegend("anEconLegend", "economy");
    var ledgers = data.ledger.filter(item => state.agents.includes(String(item.id)));
    var days = [...new Set(ledgers.flatMap(item => item.days))].sort((a,b) => a - b);

    if (data.ledger.length) picker.innerHTML = gwHTML(data.series_keys.map(function (key) {
      var on = state.econSeries.indexOf(key) >= 0;
      return '<button type="button" class="an-chip' + (on ? " is-on" : "") +
        '" aria-pressed="' + on + '" data-econ="' + esc(key) + '">' + esc(econLabel(key)) + "</button>";
    }).join(""));

    var empty = !data.ledger.length ? "analytics.no_ledger" :
      !state.agents.length || !state.econSeries.length ? "an.pick_metric_agent" :
      !ledgers.length ? "analytics.no_matching_ledger" : "";
    var lead, observed = false;
    $("anEconGrid").innerHTML = gwHTML(empty ? note(__(empty)) : state.econSeries.map(function (key) {
      var series = ledgers.map(function (item) {
        return { id: item.id, label: item.name, color: agentColor(item.id), days: item.days, points: item[key] || [] };
      });
      var bounded = key === "engel_coefficient" || key === "econ_security";
      var points = series.map(endpoints).filter(Boolean);
      if (points.length) observed = true;
      var pairs = points.filter(row => row.delta != null);
      if (pairs.length && !lead) {
        var mean = field => pairs.reduce((sum, row) => sum + row[field], 0) / pairs.length;
        lead = describeChange({metric: econLabel(key), count: pairs.length, first: mean("first"),
          last: mean("last"), delta: mean("delta")}, bounded ? 3 : 2);
      }
      return '<article class="an-card"><header class="an-card-head"><h3>' + esc(econLabel(key)) +
        '</h3><span class="an-badge">' + esc(__(bounded ? "analytics.unit_ratio" : "analytics.unit_money")) + '</span></header>' +
        lineChart(series, { days: days, label: econLabel(key), ...(bounded ? {yMin: 0, yMax: 1} : {}) }) +
        (points.length ? readings(series, bounded ? 3 : 2) : "") + "</article>";
    }).join(""));
    if (!empty && observed) reading("anEconReading", lead || __("analytics.no_pairs"), __("analytics.econ_scope"));

    var wealth = data.wealth.slice(0, 12).map(function (item) {
      return { label: item.name, value: item.balance, display: compact(item.balance) };
    });
    $("anEconWealth").innerHTML = gwHTML(barChart(wealth));

    var macro = data.macro || {};
    var chips = [
      [__("an.macro_phase"), macro.phase || "—"],
      [__("an.macro_progress"), macro.phase_day_counter == null ? "—" : macro.phase_day_counter + " / " + macro.phase_duration],
      [__("an.macro_inflation"), macro.inflation_rate == null ? "—" : (macro.inflation_rate * 100).toFixed(2) + "%"],
      [__("an.macro_unemployment"), macro.unemployment_rate == null ? "—" : (macro.unemployment_rate * 100).toFixed(2) + "%"],
      [__("an.macro_cum_inflation"), macro.cumulative_inflation == null ? "—" : macro.cumulative_inflation.toFixed(4)],
    ];
    if (data.conservation) {
      chips.push([__("an.money_drift"), num(data.conservation.drift, 4)]);
      chips.push([__("an.money_total"), compact(data.conservation.system_total)]);
    }
    $("anEconMacro").innerHTML = gwHTML(chips.map(function (pair) {
      return '<div><dt>' + esc(pair[0]) + "</dt><dd>" + esc(pair[1]) + "</dd></div>";
    }).join(""));
  }

  // Deterministic spring layout: agents seeded on a circle, ghost ties pushed
  // outward from their owner, then relaxed. No RNG, so the graph is stable
  // across reloads.
  function layoutGraph(nodes, links, width, height) {
    var positions = {}, agents = nodes.filter(function (n) { return n.kind === "agent"; });
    var cx = width / 2, cy = height / 2;
    nodes.forEach(function (node, index) {
      var ring = node.kind === "agent" ? Math.min(width, height) * 0.18 : Math.min(width, height) * 0.38;
      var total = node.kind === "agent" ? Math.max(agents.length, 1) : nodes.length;
      var theta = (index * 2 * Math.PI) / total;
      positions[node.id] = { x: cx + Math.cos(theta) * ring, y: cy + Math.sin(theta) * ring };
    });

    var index = {};
    nodes.forEach(function (node) { index[node.id] = node; });
    for (var step = 0; step < 220; step++) {
      var force = {};
      nodes.forEach(function (node) { force[node.id] = { x: 0, y: 0 }; });
      // Repulsion between every pair — node counts here are in the hundreds
      // at most, so O(n^2) is cheap enough.
      for (var i = 0; i < nodes.length; i++) {
        for (var j = i + 1; j < nodes.length; j++) {
          var a = positions[nodes[i].id], b = positions[nodes[j].id];
          var dx = a.x - b.x, dy = a.y - b.y;
          var dist = Math.sqrt(dx * dx + dy * dy) || 0.01;
          var push = 900 / (dist * dist);
          force[nodes[i].id].x += (dx / dist) * push;
          force[nodes[i].id].y += (dy / dist) * push;
          force[nodes[j].id].x -= (dx / dist) * push;
          force[nodes[j].id].y -= (dy / dist) * push;
        }
      }
      links.forEach(function (link) {
        var a = positions[link.source], b = positions[link.target];
        if (!a || !b) return;
        var dx = b.x - a.x, dy = b.y - a.y;
        var dist = Math.sqrt(dx * dx + dy * dy) || 0.01;
        // Closer ties sit nearer: rest length shrinks with closeness.
        var rest = 130 - 70 * (link.closeness || 0);
        var pull = (dist - rest) * 0.02;
        a.x += (dx / dist) * pull; a.y += (dy / dist) * pull;
        b.x -= (dx / dist) * pull; b.y -= (dy / dist) * pull;
      });
      nodes.forEach(function (node) {
        var p = positions[node.id];
        p.x += Math.max(-6, Math.min(6, force[node.id].x));
        p.y += Math.max(-6, Math.min(6, force[node.id].y));
        // Gentle pull to center keeps disconnected components on canvas.
        p.x += (cx - p.x) * 0.004;
        p.y += (cy - p.y) * 0.004;
        p.x = Math.max(24, Math.min(width - 24, p.x));
        p.y = Math.max(20, Math.min(height - 20, p.y));
      });
    }
    return positions;
  }

  // The force layout visits every pair of residents. Keep it off the
  // initial overview path unless the graph or an HTML report is requested.
  function ensureSocial() {
    if (!state.social?.available || $("anSocialGraph").innerHTML) return;
    var data = state.social;
    var W = 640, H = 420;
    var positions = layoutGraph(data.nodes, data.links, W, H);

    var edges = data.links.map(function (link) {
      var a = positions[link.source], b = positions[link.target];
      if (!a || !b) return "";
      var trust = link.trust || 0;
      return '<line x1="' + a.x.toFixed(1) + '" y1="' + a.y.toFixed(1) + '" x2="' + b.x.toFixed(1) +
        '" y2="' + b.y.toFixed(1) + '" stroke="' + (trust >= 0.6 ? "#0e7a58" : trust >= 0.35 ? "#8aa79a" : "#c9b7a0") +
        '" stroke-width="' + (0.6 + 3 * (link.closeness || 0)).toFixed(2) +
        '" stroke-opacity="0.6"><title>' +
        esc(__f("an.edge_tooltip", {
          role: link.role, closeness: num(link.closeness, 2), trust: num(trust, 2),
        })) +
        "</title></line>";
    }).join("");

    var dots = data.nodes.map(function (node, index) {
      var p = positions[node.id];
      if (!p) return "";
      var isAgent = node.kind === "agent";
      var r = isAgent ? 9 : 5;
      return '<circle cx="' + p.x.toFixed(1) + '" cy="' + p.y.toFixed(1) + '" r="' + r +
        '" fill="' + (isAgent ? color(index) : "#c8d6cb") +
        '" stroke="var(--surface)" stroke-width="1.5"><title>' +
        esc(node.label + (node.role ? " · " + node.role : "")) + "</title></circle>" +
        (isAgent
          ? '<text x="' + p.x.toFixed(1) + '" y="' + (p.y - 13).toFixed(1) +
            '" font-size="9.5" fill="var(--ink)" text-anchor="middle">' + esc(node.label) + "</text>"
          : '<text x="' + p.x.toFixed(1) + '" y="' + (p.y + 13).toFixed(1) +
            '" font-size="7.5" fill="var(--muted)" text-anchor="middle">' + esc(node.label) + "</text>");
    }).join("");

    $("anSocialGraph").innerHTML =
      gwHTML('<svg class="an-graph" viewBox="0 0 ' + W + " " + H + '" role="img">' + edges + dots + "</svg>");

    var TIERS = ["inner", "close", "acquaintance", "weak", "unknown"];
    $("anSocialTiers").innerHTML = gwHTML(barChart(
      Object.keys(data.tier_counts).map(function (tier) {
        return { label: lookup(TIERS, "an.tier_", tier), value: data.tier_counts[tier], display: String(data.tier_counts[tier]) };
      })));
    $("anSocialRoles").innerHTML = gwHTML(barChart(
      Object.keys(data.role_counts).map(function (role) {
        return { label: role, value: data.role_counts[role], display: String(data.role_counts[role]) };
      })));
  }

  function renderBehavior() {
    var data = state.behavior;
    if (!data || !data.available) {
      $("anPlaces").innerHTML = gwHTML(note(__("an.empty_behavior")));
      $("anModes").innerHTML = gwHTML("");
      $("anHeatmap").innerHTML = gwHTML("");
      $("anHours").innerHTML = gwHTML("");
      $("anHabits").innerHTML = gwHTML("");
      return;
    }

    $("anPlaces").innerHTML = gwHTML(barChart(
      data.places.slice(0, 14).map(function (item) {
        return { label: item.name, value: item.visits, display: String(item.visits) };
      })));

    $("anModes").innerHTML = gwHTML(barChart(
      data.modes.map(function (item) {
        return { label: item.mode, value: item.trips, display: String(item.trips) };
      })));

    var cells = {};
    (data.heatmap.cells || []).forEach(function (cell) {
      cells[cell.period + "||" + cell.context] = cell.value;
    });
    $("anHeatmap").innerHTML = gwHTML(heatmap(
      data.heatmap.periods, data.heatmap.contexts,
      function (period, context) { return cells[period + "||" + context]; },
      periodLabel));

    var hours = data.schedule_hours || [];
    $("anHours").innerHTML = gwHTML(hours.some(function (h) { return h.count > 0; })
      ? lineChart([{ label: __("an.series_schedule"), color: "#0e7a58", points: hours.map(function (h) { return h.count; }) }],
          { yMin: 0, xLabels: hours.map(function (h) { return __f("an.hour_suffix", { hour: h.hour }); }) })
      : note(__("an.no_schedule")));

    $("anHabits").innerHTML = gwHTML(data.habits.length
      ? '<table class="an-table"><thead><tr>' +
        ["an.th_resident", "an.th_period", "an.th_context", "an.th_activity", "an.th_strength"]
          .map(function (key) { return "<th>" + esc(__(key)) + "</th>"; }).join("") +
        "</tr></thead><tbody>" +
        data.habits.map(function (habit) {
          return "<tr><td>" + esc(habit.name || habit.agent_id) + "</td><td>" +
            esc(periodLabel(habit.period)) + "</td><td>" + esc(habit.context) +
            '</td><td class="an-cell-wide">' + esc(habit.activity) + "</td><td>" +
            num(habit.strength, 3) + "</td></tr>";
        }).join("") + "</tbody></table>"
      : note(__("an.no_habits")));
  }

  function eventRows(timeline, interactive) {
    return timeline.slice(-30).reverse().map(function (frame, offset) {
      var position = timeline.length - 1 - offset;
      var day = frame.day == null ? "—" : __f("results.day", {day: frame.day});
      var locate = interactive && window.GAWorldReplay?.canLocate(frame);
      function row(event, policy) {
        var dot = policy ? "var(--steel)" : (EVENT_COLORS[event.type] || "var(--muted)");
        var meta = policy ? [__("analytics.policy"), event.time].filter(Boolean).join(" · ")
          : (event.scope || "") + __f("an.severity_suffix", {value: num(event.severity, 2)});
        var name = esc(event.name) || esc(policy ? __("analytics.policy") : event.topic || event.type);
        var open = locate ? '<button type="button"' : '<div';
        return open + ' class="an-event"' + (interactive ? ' data-an-event="' + position + '"' : '') + '>' +
          '<span class="an-event-day">' + esc(day) + '</span><span class="an-event-dot" style="background:' +
          esc(dot) + '"></span><span class="an-event-name">' + name +
          (policy && event.description ? " · " + esc(event.description) : "") + '</span>' +
          '<span class="an-event-meta">' + esc(meta) + '</span>' +
          (locate ? '<span class="an-event-action">' + esc(__("analytics.locate_event")) + ' →</span></button>' : '</div>');
      }
      var policyRow = Object.keys(frame.policy || {}).length ? row(frame.policy, true) : "";
      return policyRow + frame.events.map(event => row(event, false)).join("");
    }).join("");
  }

  function renderEvents() {
    var data = state.events;
    if (!data || !data.available) {
      $("anEventTimeline").innerHTML = gwHTML(note(__("an.empty_events")));
      $("anEventTypes").innerHTML = gwHTML("");
      $("anEventImpacts").innerHTML = gwHTML("");
      return;
    }

    var days = data.timeline.map(function (item) { return item.day; }).filter(function (d) { return d != null; });
    var minDay = days.length ? Math.min.apply(null, days) : 0;
    var maxDay = days.length ? Math.max.apply(null, days) : 1;
    // Lane labels are event type names ("technology", "economic", …), so the
    // left gutter has to clear the widest of them.
    var W = 640, H = 150, padR = 16, padT = 24, padB = 26;
    var padL = Math.max(40, Object.keys(data.type_counts).reduce(function (max, type) {
      return Math.max(max, type.length);
    }, 0) * 4.6 + 20);
    // Inset the first dot past the lane label — a Day-1 event drawn exactly on
    // padL would otherwise overlap the longest type name.
    var x0 = padL + 9;
    var xFor = function (day) {
      var t = maxDay > minDay ? (day - minDay) / (maxDay - minDay) : 0.5;
      return x0 + t * (W - x0 - padR);
    };

    var types = Object.keys(data.type_counts);
    var laneY = {};
    types.forEach(function (type, index) {
      laneY[type] = padT + (index * (H - padT - padB)) / Math.max(types.length - 1, 1);
    });

    var lanes = types.map(function (type) {
      return '<line x1="' + padL + '" y1="' + laneY[type].toFixed(1) + '" x2="' + (W - padR) +
        '" y2="' + laneY[type].toFixed(1) + '" stroke="var(--line)" stroke-width="1"/>' +
        '<text x="' + (padL - 4) + '" y="' + (laneY[type] + 3).toFixed(1) +
        '" font-size="8" fill="var(--faint)" text-anchor="end">' + esc(type) + "</text>";
    }).join("");

    var dots = data.timeline.map(function (frame) {
      return frame.events.map(function (event) {
        var y = laneY[event.type];
        if (y == null || frame.day == null) return "";
        return '<circle cx="' + xFor(frame.day).toFixed(1) + '" cy="' + y.toFixed(1) +
          '" r="' + (2.5 + 5 * (event.severity || 0)).toFixed(1) + '" fill="' +
          (EVENT_COLORS[event.type] || "var(--muted)") + '" fill-opacity="0.65"><title>' +
          esc("Day " + frame.day + " · " + event.name + __f("an.severity_paren", { value: num(event.severity, 2) })) +
          "</title></circle>";
      }).join("");
    }).join("");

    var axis = '<text x="' + padL + '" y="' + (H - 6) + '" font-size="8" fill="var(--faint)">' + esc(__f("results.day", {day: minDay})) +
      '</text><text x="' + (W - padR) + '" y="' + (H - 6) +
      '" font-size="8" fill="var(--faint)" text-anchor="end">' + esc(__f("results.day", {day: maxDay})) + "</text>";

    $("anEventTimeline").innerHTML =
      gwHTML((dots ? '<svg class="an-chart is-wide" viewBox="0 0 ' + W + " " + H + '" role="img">' +
      lanes + dots + axis + "</svg>" : "") +
      '<div class="an-event-list">' + eventRows(data.timeline, managed) + "</div>");

    $("anEventTypes").innerHTML = gwHTML(barChart(types.map(function (type) {
      return { label: type, value: data.type_counts[type], display: String(data.type_counts[type]), color: EVENT_COLORS[type] };
    })));

    $("anEventImpacts").innerHTML = gwHTML(barChart(Object.keys(data.impact_counts).map(function (tag) {
      return { label: tag, value: data.impact_counts[tag], display: String(data.impact_counts[tag]) };
    })));
  }

  /* ----------------------------------------------------------------- export */

  function showRunStatus() {
    var status = $("anStatus");
    if (!state.overview) return;
    status.textContent = __(state.overview.finished ? "results.finished" : "results.unfinished");
    status.className = "an-status" + (state.overview.finished ? " is-ok" : " is-busy");
  }

  function download(filename, blob) {
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = gwURL(url);
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
  }

  // Snapshot of the rendered page with the interactive chrome removed. Every
  // figure is already inline SVG, so this alone is the whole report body.
  function reportBody() {
    ensureSocial();
    var clone = document.querySelector("main.shell").cloneNode(true);
    // Export the statistics, including sections hidden by the workbench tabs.
    var analysis = clone.querySelector("#resultsAnalysis");
    if (analysis) {
      analysis.hidden = false;
      var stats = topicStats();
      analysis.querySelectorAll("[data-an-panel]").forEach(function (panel) {
        if (stats[panel.dataset.anPanel]) panel.hidden = false;
        else panel.remove();
      });
      analysis.querySelectorAll(".an-pickers, .help-tip, #anStatus, #anTopics, #anRunNote").forEach(node => node.remove());
      analysis.querySelectorAll(".an-event-list").forEach(function (list) {
        list.innerHTML = gwHTML(eventRows(state.events.timeline, false));
      });
      // Preserve the day behind the exported values, without offline controls.
      analysis.querySelectorAll("select").forEach(function (select) {
        select.replaceWith($(select.id).selectedOptions[0]?.textContent || "—");
      });
      return analysis.innerHTML;
    }
    Array.prototype.forEach.call(
      clone.querySelectorAll(".hero-status, .an-pickers, .help-tip, .an-export"),
      function (node) { node.remove(); });
    return clone.innerHTML;
  }

  // Inline the page's own stylesheets so the report renders identically with
  // no server behind it.
  async function reportCss() {
    var hrefs = Array.prototype.map.call(
      document.querySelectorAll('link[rel="stylesheet"]'),
      function (link) { return link.getAttribute("href"); });
    // styles.css imports these tokens, which a downloaded file cannot fetch.
    if (hrefs.indexOf("/site/tokens.css") < 0) hrefs.unshift("/site/tokens.css");
    var sheets = await Promise.all(hrefs.map(function (href) {
      return fetch(href).then(function (res) { return res.ok ? res.text() : ""; })
        .catch(function () { return ""; });
    }));
    return sheets.join("\n").replace(/@import\s+url\([^)]*\)\s*;/g, "");
  }

  async function runExport(kind) {
    if (!state.overview) throw new Error(__("results.export_wait"));
    var request = loadRequest;
    var now = new Date();
    var base = "gaworld-analytics-" + exporter.fileStamp(now);
    var stamp = exporter.timestamp(now);
    if (kind === "json") {
      download(base + ".json", new Blob(
        [JSON.stringify(exporter.buildJson(state, labelTables(), stamp), null, 2)],
        { type: "application/json" }));
    } else if (kind === "md") {
      download(base + ".md", new Blob(
        [exporter.buildMarkdown(state, labelTables(), stamp)],
        { type: "text/markdown;charset=utf-8" }));
    } else if (kind === "csv") {
      var files = exporter.buildCsvFiles(state, labelTables());
      if (!files.length) throw new Error(__("an.nothing_to_export"));
      download(base + "-csv.zip", new Blob(
        [exporter.zipStore(files, now)], { type: "application/zip" }));
    } else {
      var css = await reportCss();
      if (request !== loadRequest) throw new Error(__("results.export_wait"));
      download(base + ".html", new Blob(
        [exporter.buildHtmlReport(state, labelTables(), stamp, reportBody(), css)],
        { type: "text/html;charset=utf-8" }));
    }
  }

  /* ------------------------------------------------------- system panel */

  /* Whole-system summary: KPI strip + health flags + drill-down cards.

     Each card is a collapsible <details>; the user expands the ones they
     care about, and the page stays a glance even when the system panel
     counts in the dozens. Numbers come from the cross-world ``/api/analytics/system``
     payload, which degrades to zeros for any subtree that does not exist.
  */
  function renderSystemPanel() {
    var data = state.system;
    if ($("anSystemPanel")) $("anSystemPanel").hidden = !data;
    var kpisEl = $("anSystemKpis");
    var healthEl = $("anSystemHealth");
    var gridEl = $("anSystemGrid");
    if (!kpisEl || !healthEl || !gridEl) return;
    if (!data) { kpisEl.innerHTML = gwHTML(""); healthEl.innerHTML = gwHTML(""); gridEl.innerHTML = gwHTML(""); return; }

    var kpis = data.kpis || {};
    var cards = [
      { label: __("an.sys_cities"), value: kpis.cities_count || 0,
        hint: __f("an.sys_cities_hint", {
          agents: kpis.cities_total_agents || 0,
          diaries: kpis.cities_total_diaries || 0,
        }) },
      { label: __("an.sys_pw"), value: kpis.parallel_worlds_studies || 0,
        hint: __f("an.sys_pw_hint", {
          worlds: kpis.parallel_worlds_total_worlds || 0,
          robust: kpis.parallel_worlds_causal_robust || 0,
        }) },
      { label: __("an.sys_personas"), value: kpis.personas_count || 0, hint: __("an.sys_personas_hint") },
      { label: __("an.sys_experiments"), value: kpis.experiments_count || 0,
        hint: __f("an.sys_experiments_hint", {
          cells: kpis.experiments_total_cells || 0,
          rows: kpis.experiments_total_rows || 0,
        }) },
      { label: __("an.sys_interviews"), value: kpis.interview_sessions || 0,
        hint: __f("an.sys_interviews_hint", { respondents: kpis.interview_total_respondents || 0 }) },
      { label: __("an.sys_research"), value: (kpis.research_plans || 0) + (kpis.research_studies || 0) + (kpis.serious_games_count || 0) + (kpis.replication_studies || 0),
        hint: __f("an.sys_research_hint", {
          plans: kpis.research_plans || 0,
          studies: kpis.research_studies || 0,
          games: kpis.serious_games_count || 0,
          replications: kpis.replication_studies || 0,
        }) },
      { label: __("an.sys_legco"), value: kpis.legco_members || 0, hint: __("an.sys_legco_hint") },
      { label: __("an.sys_data"), value: (kpis.run_manifests_total || 0) + (kpis.quarantine_snapshots || 0),
        hint: __f("an.sys_data_hint", {
          manifests: kpis.run_manifests_total || 0,
          quarantine: kpis.quarantine_snapshots || 0,
        }) },
    ];
    kpisEl.innerHTML = gwHTML(cards.map(function (card) {
      return '<article class="an-kpi"><span class="an-kpi-label">' + esc(card.label) +
        '</span><strong class="an-kpi-value">' + esc(card.value) +
        '</strong><span class="an-kpi-hint">' + esc(card.hint) + "</span></article>";
    }).join(""));

    var warnings = (data.health && data.health.warnings) || [];
    healthEl.innerHTML = gwHTML(warnings.length
      ? '<div class="an-system-warnings">' + warnings.map(function (w) {
          return '<span class="an-badge is-down">' + esc(w) + '</span>';
        }).join(" ") + "</div>"
      : '<span class="an-badge">' + esc(__("an.sys_health_ok")) + "</span>");

    gridEl.innerHTML = gwHTML([
      systemCard("an.sys_card_cities", data.cities, function (city) {
        var lines = [
          __f("an.sys_city_agents", { count: city.agent_count || 0 }),
          __f("an.sys_city_diaries", { count: city.diary_count || 0 }),
          __f("an.sys_city_life", { count: city.life_events_count || 0 }),
          __f("an.sys_city_intervention", { count: city.intervention_rows || 0 }),
        ];
        var manifest = city.last_run_manifest;
        if (manifest) {
          lines.push(__f("an.sys_city_manifest", {
            name: manifest.filename || "—",
            outcome: manifest.outcome || "—",
            calls: manifest.llm_call_count == null ? "—" : manifest.llm_call_count,
          }));
        } else {
          lines.push(__("an.sys_city_no_manifest"));
        }
        return lines.join(" · ");
      }),
      systemCard("an.sys_card_pw", data.parallel_worlds, function (study) {
        var worlds = (study.worlds || []).length;
        var causal = study.causal_summary || {};
        return __f("an.sys_pw_line", {
          name: study.name || study.study_id,
          worlds: worlds,
          robust: causal.robust || 0,
          suggestive: causal.suggestive || 0,
        });
      }),
      systemCard("an.sys_card_interviews", data.interviews, function (it) {
        return __f("an.sys_interview_line", {
          title: it.title || it.id,
          rounds: (it.rounds || []).length,
          respondents: it.respondent_count || 0,
          cities: (it.cities || []).join(", "),
        });
      }),
      systemCard("an.sys_card_research", [
        { label: __("an.sys_research_plans"), items: (data.research && data.research.plans) || [] },
        { label: __("an.sys_research_studies"), items: (data.research && data.research.studies) || [] },
        { label: __("an.sys_research_games"), items: (data.research && data.research.serious_games) || [] },
        { label: __("an.sys_research_replications"), items: (data.research && data.research.replications) || [] },
      ], function (group) {
        return group.items.length + " " + esc(__("an.sys_items"));
      }, true),
      systemCard("an.sys_card_personas", data.personas, function (p) {
        return [
          p.subject || p.slug,
          __f("an.sys_persona_confidence", { value: p.confidence || "—" }),
          __f("an.sys_persona_evidence", { pages: p.evidence_pages || 0, items: p.evidence_items || 0 }),
        ].join(" · ");
      }),
      systemCard("an.sys_card_experiments", data.experiments, function (e) {
        return __f("an.sys_experiment_line", {
          arms: (e.arms || []).length,
          cells: e.total_cells || 0,
          rows: e.n_rows || 0,
          provider: e.provider || "—",
        });
      }),
      systemCard("an.sys_card_legco", data.legco ? [data.legco] : [], function (legco) {
        return __f("an.sys_legco_line", {
          members: legco.members_count || 0,
          parties: Object.keys(legco.by_party || {}).length,
          constituencies: Object.keys(legco.by_constituency_type || {}).length,
        });
      }),
      systemCard("an.sys_card_info", data.info_sources ? [data.info_sources] : [], function (info) {
        return __f("an.sys_info_line", {
          total: info.total_sources || 0,
          latest: info.latest_fetch || "—",
        });
      }),
      systemCard("an.sys_card_debug", data.stale_debug_runs || [], function (t) {
        return t.path + " (" + t.files + " files)";
      }),
    ].join(""));
  }

  function systemCard(labelKey, items, render, multi) {
    if (!items || !items.length) return "";
    var items_html = items.map(function (item) {
      return '<li>' + esc(render(item)) + "</li>";
    }).join("");
    var badge = '<span class="an-badge">' + esc(items.length) + "</span>";
    var heading = multi ? items[0].label : labelKey;
    return '<details class="an-system-card"><summary>' + esc(__(heading)) +
      badge + "</summary><ul>" + items_html + "</ul></details>";
  }

  function bindExport() {
    var menu = $("anExport");
    var panel = menu.querySelector(".an-export-menu");

    // The dropdown escapes the hero's overflow clipping by being fixed, which
    // means its position has to be pinned to the summary on every open.
    menu.addEventListener("toggle", function () {
      if (!menu.open) return;
      var rect = menu.querySelector("summary").getBoundingClientRect();
      panel.style.top = rect.bottom + 6 + "px";
      panel.style.left = Math.max(8, rect.right - panel.offsetWidth) + "px";
    });
    window.addEventListener("scroll", function () { menu.open = false; }, true);

    menu.addEventListener("click", async function (event) {
      var button = event.target.closest("[data-export]");
      if (!button) return;
      menu.open = false;
      var status = $("anStatus");
      try {
        await runExport(button.dataset.export);
        status.textContent = __("an.export_done");
        status.className = "an-status is-ok";
        // The chip belongs to the run, so hand it back after the notice.
        setTimeout(showRunStatus, 2500);
      } catch (error) {
        status.textContent = __f("an.export_failed", { error: error.message });
        status.className = "an-status is-error";
      }
    });
    // Clicking anywhere else closes the dropdown, matching native menu feel.
    document.addEventListener("click", function (event) {
      if (menu.open && !menu.contains(event.target)) menu.open = false;
    });
  }

  /* -------------------------------------------------------------- run list */

  function formatStamp(iso) {
    var date = new Date(iso);
    if (isNaN(date.getTime())) return iso || "";
    var pad = function (n) { return String(n).padStart(2, "0"); };
    return date.getFullYear() + "-" + pad(date.getMonth() + 1) + "-" + pad(date.getDate()) +
      " " + pad(date.getHours()) + ":" + pad(date.getMinutes());
  }

  function runLabel(run) {
    var parts = [run.kind === "live" ? __("an.current_run") : (run.label || run.id)];
    if (run.agent_count) parts.push(__f("an.people_count", { count: run.agent_count }));
    if (run.sim_days) parts.push(__f("an.days_count", { count: run.sim_days }));
    if (run.last_updated) parts.push(formatStamp(run.last_updated));
    return parts.join(" · ");
  }

  function renderRunOptions() {
    var select = $("anRunSelect");
    select.innerHTML = gwHTML("");
    [["live", __("an.current_run")], ["archive", __("an.runs_history")], ["scenario", __("an.runs_scenario")]]
      .forEach(function (pair) {
        var runs = state.runs.filter(function (run) { return run.kind === pair[0]; });
        if (!runs.length) return;
        var group = document.createElement("optgroup");
        group.label = pair[1];
        runs.forEach(function (run) {
          var option = document.createElement("option");
          option.value = run.id;
          option.textContent = runLabel(run);
          group.appendChild(option);
        });
        select.appendChild(group);
      });
    select.value = state.runId;
  }

  function selectRun(runId) {
    var match = state.runs.filter(function (run) { return run.id === runId; })[0];
    state.runInfo = match || null;
    state.runId = match ? match.id : "";
    // Metric / agent picks belong to the run they were made in.
    state.metrics = [];
    state.agents = [];
    var url = new URL(window.location.href);
    if (state.runId) url.searchParams.set("run", state.runId);
    else url.searchParams.delete("run");
    window.history.replaceState(null, "", gwURL(url));
  }

  async function loadRuns() {
    var payload = await api("/api/analytics/runs");
    state.runs = Array.isArray(payload.runs) ? payload.runs : [];
    var wanted = state.runId || new URLSearchParams(window.location.search).get("run") || "";
    var match = state.runs.filter(function (run) { return run.id === wanted; })[0];
    // A run that vanished from disk (or an unknown ?run=) falls back to the
    // live one rather than failing every section with a 404.
    state.runInfo = match || state.runs[0] || null;
    state.runId = state.runInfo ? state.runInfo.id : "";
    renderRunOptions();
  }

  /* ----------------------------------------------------------------- wiring */

  function pickDefaults() {
    var data = state.history;
    if (!state.agents.length) state.agents = defaultAgents();
    if (!data || !data.available) return;
    if (!state.metrics.length) {
      // Rank by how much each metric moved so the first screenful shows the
      // signal, but still fill up to six charts when few metrics changed.
      state.metrics = data.metrics.slice().sort(function (a, b) {
        return Math.abs(meanDelta(b)) - Math.abs(meanDelta(a));
      }).slice(0, 6);
    }
  }

  function meanDelta(metric) {
    var deltas = (state.history.deltas || {})[metric] || {};
    var values = Object.values(deltas).map(item => item.delta).filter(Number.isFinite);
    if (!values.length) return 0;
    return values.reduce(function (a, b) { return a + b; }, 0) / values.length;
  }

  function toggle(list, value) {
    var index = list.indexOf(value);
    if (index >= 0) list.splice(index, 1);
    else list.push(value);
    return list;
  }

  function bindPickers() {
    $("anEventTimeline").addEventListener("click", function (event) {
      var button = event.target.closest("button[data-an-event]");
      if (!button || !managed) return;
      var frame = state.events?.timeline[Number(button.dataset.anEvent)];
      if (frame && window.GAWorldReplay?.canLocate(frame)) window.GAWorldReplay.locate(frame);
    });
    $("anTopics").addEventListener("click", function (event) {
      var button = event.target.closest("[data-an-topic]");
      if (button && !button.disabled) selectTopic(button.dataset.anTopic);
    });
    $("anAgentSearch").addEventListener("input", function () {
      renderResidents();
      $("anAgentPicker").scrollTop = 0;
    });
    $("anAgentClear").addEventListener("click", function () {
      state.agents = [];
      renderResidents(); renderStateCharts(); renderEconomy();
    });
    $("anAgentReset").addEventListener("click", function () {
      $("anAgentSearch").value = "";
      $("anAgentPicker").scrollTop = 0;
      state.agents = defaultAgents();
      renderResidents(); renderStateCharts(); renderEconomy();
    });
    $("anMetricPicker").addEventListener("click", function (event) {
      var button = event.target.closest("[data-metric]");
      if (!button) return;
      toggle(state.metrics, button.dataset.metric);
      button.setAttribute("aria-pressed", String(button.classList.toggle("is-on")));
      renderStateCharts();
    });
    $("anAgentPicker").addEventListener("click", function (event) {
      var button = event.target.closest("[data-agent]");
      if (!button) return;
      toggle(state.agents, button.dataset.agent);
      button.setAttribute("aria-pressed", String(button.classList.toggle("is-on")));
      updateAgentCount();
      renderStateCharts();
      renderEconomy();
    });
    $("anEconSeriesPicker").addEventListener("click", function (event) {
      var button = event.target.closest("[data-econ]");
      if (!button) return;
      toggle(state.econSeries, button.dataset.econ);
      renderEconomy();
    });
    if (managed) return; // The workbench owns the run and refresh controls.
    $("anRefreshBtn").addEventListener("click", function () {
      if (typeof setButtonBusy === "function") {
        var release = setButtonBusy($("anRefreshBtn"), "analytics.refresh", "刷新中…");
        return Promise.resolve(load()).then(release, release);
      }
      return load();
    });
    $("anRunSelect").addEventListener("change", function (event) {
      selectRun(event.target.value);
      load();
    });
  }

  // The same live path may be reused for a different recording while the
  // replay is open. Check both the listing and the trace-backed responses.
  function checkRecording(expected, actual) {
    if (expected && actual && expected !== actual) throw new Error(__("analytics.changed_run"));
  }

  async function load(generatedAt) {
    var request = ++loadRequest;
    var status = $("anStatus");
    status.textContent = __("an.loading");
    status.className = "an-status is-busy";
    try {
      if (!managed) await loadRuns();
      if (request !== loadRequest) return false;
      var account = await api("/api/auth/me");
      if (request !== loadRequest) return false;
      var canReadSystem = account.mode === "single" || (account.user && account.user.role === "admin");
      var results = await Promise.all([
        section("overview"),
        section("state-history"),
        section("economy"),
        section("social"),
        section("behavior"),
        section("events"),
        // ``system`` is independent of the run picker — it always describes the
        // current world plus the cross-world tree.
        canReadSystem ? api("/api/analytics/system") : Promise.resolve(null),
      ]);
      if (request !== loadRequest) return false;
      checkRecording(generatedAt, results[0].generated_at);
      checkRecording(generatedAt, results[5]?.meta?.generated_at);
      state.overview = results[0];
      state.history = results[1];
      state.economy = results[2];
      state.social = results[3];
      state.behavior = results[4];
      state.events = results[5];
      state.system = results[6];
      if (managed) ["history", "economy", "social", "behavior"].forEach(function (key) {
        state[key] = window.GAWorldResultsCore.labelAnalytics(key, state[key], state.runRoster);
      });
      // Drop selections that no longer exist in the new payload.
      state.metrics = state.metrics.filter(function (m) { return state.history.metrics.indexOf(m) >= 0; });
      pickDefaults();

      renderOverview();
      renderStateControls();
      renderStateCharts();
      renderEconomy();
      $("anSocialGraph").innerHTML = "";
      renderBehavior();
      renderEvents();
      renderSystemPanel();
      selectTopic(state.topic);

      showRunStatus();
      document.querySelectorAll("[data-export]").forEach(function (button) { button.disabled = false; });
      if ($("exportState")) $("exportState").hidden = true;
      return true;
    } catch (error) {
      if (request !== loadRequest) return false;
      status.textContent = __f("an.load_failed", { error: error.message });
      status.className = "an-status is-error";
      if ($("exportState")) { $("exportState").hidden = false; $("exportState").textContent = status.textContent; }
      return false;
    }
  }

  /* Every label, KPI, table header and empty state here is drawn from JS, and
     the metric dictionaries resolve per call — so a language switch just needs
     the renderers run again over the payloads already in `state`. No refetch:
     the data is language-independent. */
  document.addEventListener("locale-changed", function () {
    if (!state.overview) return;
    if (!managed) renderRunOptions();
    renderOverview();
    renderStateControls();
    renderStateCharts();
    renderEconomy();
    $("anSocialGraph").innerHTML = "";
    renderBehavior();
    renderEvents();
    renderSystemPanel();
    showRunStatus();
    selectTopic(state.topic);
  });

  /* Charts are drawn in fixed viewBox units (320 wide) and stretched to their
     card, so a 650px card doubled every label and a narrow one shrank it. Once
     they are in the page, counter-scale the text to a steady ~1.3× its drawn size; strokes keep their
     pixel width through vector-effect in analytics.css. A chart in a hidden
     section measures 0 and is refitted when a later render or resize runs. */
  var TEXT_SCALE = 1.5;
  function fitCharts() {
    Array.prototype.forEach.call(document.querySelectorAll("svg.an-chart"), function (svg) {
      var box = svg.viewBox && svg.viewBox.baseVal;
      var width = svg.getBoundingClientRect().width;
      if (!box || !box.width || !width) return;
      // Both ways: a 240px small multiple shrank 8-unit labels to 6px.
      var factor = Math.max(0.4, Math.min(1.8, TEXT_SCALE / (width / box.width)));
      Array.prototype.forEach.call(svg.querySelectorAll("text[font-size]"), function (text) {
        var base = text.getAttribute("data-fs") || text.getAttribute("font-size");
        text.setAttribute("data-fs", base);
        text.setAttribute("font-size", (Number(base) * factor).toFixed(2));
      });
    });
  }
  var fitQueued = false;
  function queueFit() {
    if (fitQueued) return;
    fitQueued = true;
    requestAnimationFrame(function () { fitQueued = false; fitCharts(); });
  }
  new MutationObserver(queueFit).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("resize", queueFit);

  bindPickers();
  bindExport();
  function clear() {
    loadRequest++;
    window.GAWorldCityIndicators?.render([]);
    ["overview", "history", "economy", "social", "behavior", "events"].forEach(function (key) { state[key] = null; });
    state.runId = ""; state.runInfo = null; state.runRoster = [];
    state.metrics = []; state.agents = []; state.econSeries = ["balance", "income", "expense"];
    $("anAgentSearch").value = "";
    $("anAgentPicker").scrollTop = 0;
    $("anTopics").hidden = $("anResidents").hidden = true;
    document.querySelectorAll("[data-an-panel]").forEach(function (panel) { panel.hidden = true; });
    ["anOverviewReading", "anStateReading", "anEconReading", "anOverview", "anMovers", "anRunMeta", "anMetricPicker", "anAgentPicker", "anStateGrid",
      "anStateDelta", "anStateRadar", "anStateLegend", "anEconLegend", "anEconSeriesPicker", "anEconGrid", "anEconWealth", "anEconMacro",
      "anSocialGraph", "anSocialTiers", "anSocialRoles", "anPlaces", "anModes", "anHeatmap", "anHours",
      "anHabits", "anEventTimeline", "anEventTypes", "anEventImpacts"].forEach(function (id) { if ($(id)) $(id).innerHTML = ""; });
    $("anStatus").textContent = __("results.analysis_pending");
    $("anStatus").className = "an-status";
    $("anRunNote").hidden = true;
    document.querySelectorAll("[data-export]").forEach(function (button) { button.disabled = true; });
    if ($("exportState")) { $("exportState").hidden = false; $("exportState").textContent = __("results.export_wait"); }
  }
  window.GAWorldAnalytics = {
    clear: clear,
    selectTopic: selectTopic,
    // The workbench exposes load() for the no-runs case: the overview KPIs
    // describe the current world even when nothing is selectable.
    load: load,
    loadRun: async function (id, agentId, residents, generatedAt) {
      clear();
      state.runId = id;
      state.runRoster = residents || [];
      // Metadata does not own selection; only the workbench may select a run.
      var request = loadRequest;
      try {
        var payload = await api("/api/analytics/runs");
        if (request !== loadRequest) return false;
        state.runs = payload.runs || [];
        state.runInfo = state.runs.find(function (run) { return run.id === id; }) || null;
        if (!state.runInfo) throw new Error(__("results.run_unavailable"));
        checkRecording(generatedAt, state.runInfo.generated_at);
        state.agents = agentId == null ? [] : [String(agentId)];
        return await load(generatedAt || state.runInfo.generated_at);
      } catch (error) {
        if (request !== loadRequest) return false;
        $("anStatus").textContent = __f("an.load_failed", {error:error.message});
        $("anStatus").className = "an-status is-error";
        if ($("exportState")) $("exportState").textContent = $("anStatus").textContent;
        return false;
      }
    },
    focus: function (agentId) {
      if (!state.history) return;
      state.agents = agentId == null ? defaultAgents() : [String(agentId)];
      $("anAgentSearch").value = "";
      $("anAgentPicker").scrollTop = 0;
      if (!$("anResidents").hidden) renderResidents();
      renderStateCharts(); renderEconomy();
    },
  };
  if (!managed) load();
})();
