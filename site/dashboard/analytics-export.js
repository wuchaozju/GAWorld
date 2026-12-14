// Export builders for the analytics view.
//
// Everything here is pure: it takes the payloads already loaded by
// analytics.js plus the current picker selection, and returns strings (or
// bytes, for the zip) ready to be handed to a Blob. Keeping it separate from
// the renderers means the formats can be tested headlessly in node — see
// analytics-export.test.js.
(function (root, factory) {
  "use strict";

  var api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.GAWorldAnalyticsExport = api;
  }
}(typeof window !== "undefined" ? window : globalThis, function () {
  "use strict";

  function num(value, digits) {
    if (value == null || isNaN(value)) return "";
    return Number(value).toFixed(digits == null ? 4 : digits);
  }

  function label(map, key) {
    return (map && map[key]) || key;
  }

  /* The exported documents follow the interface language: the metric names in
     them already do (they come from `labels`), and leaving the surrounding
     headings in one language would produce a mixed-language report — worse
     than either consistent choice. The translator arrives through `labels`
     rather than off a global, so this file stays pure and testable in node. */
  function t(labels, key) {
    return labels && typeof labels.t === "function" ? labels.t(key) : key;
  }

  function pad(value) {
    return String(value).padStart(2, "0");
  }

  /* --------------------------------------------------------------- scope */

  // Selections apply only to resident series. The full wealth ranking and
  // aggregate statistics keep their run-wide scope.
  function selection(state) {
    var history = state.history && state.history.available ? state.history : null;
    var economy = state.economy && state.economy.available ? state.economy : null;
    var metrics = history
      ? (state.metrics || []).filter(function (key) { return history.metrics.indexOf(key) >= 0; })
      : [];
    var agents = history
      ? history.agents.filter(function (agent) {
          return (state.agents || []).indexOf(String(agent.id)) >= 0;
        })
      : [];
    var ledgers = economy ? (economy.ledger || []).filter(item => (state.agents || []).includes(String(item.id))) : [];
    return {
      metrics: metrics,
      agents: agents,
      econSeries: economy && economy.ledger?.length
        ? (state.econSeries || []).filter(function (key) { return (economy.series_keys || []).indexOf(key) >= 0; })
        : [],
      ledgers: ledgers,
    };
  }

  // Which run the export came from. The picker sits in the page chrome the
  // report strips out, so the name has to be carried into the file itself.
  function runTitle(state, labels) {
    var run = state.runInfo;
    if (!run || run.kind === "live") return t(labels, "an.current_run");
    return run.label || run.id;
  }

  function residentNames(pick) {
    // Some runs have daily ledgers but no state-history CSV.
    var names = new Map();
    pick.agents.concat(pick.ledgers).forEach(function (row) {
      var id = String(row.id);
      if (!names.has(id)) names.set(id, row.name);
    });
    return Array.from(names.values());
  }

  function scopeSummary(state, labels) {
    var pick = selection(state);
    return {
      run: runTitle(state, labels),
      metrics: pick.metrics.map(function (key) { return label(labels.metric, key); }),
      agents: residentNames(pick),
      econ_series: pick.econSeries.map(function (key) { return label(labels.econ, key); }),
    };
  }

  /* ---------------------------------------------------------------- json */

  // Raw payloads, trimmed to the current selection so the file matches what is
  // on screen. Sections without a picker (social / behavior / events) are kept
  // whole.
  function buildJson(state, labels, stamp) {
    var pick = selection(state);
    var history = null;
    if (state.history && state.history.available) {
      history = {
        available: true,
        steps: state.history.steps,
        sampled: state.history.sampled,
        metrics: pick.metrics,
        agents: pick.agents,
        series: {},
        deltas: {},
      };
      pick.metrics.forEach(function (metric) {
        history.series[metric] = {};
        history.deltas[metric] = {};
        pick.agents.forEach(function (agent) {
          var id = String(agent.id);
          history.series[metric][id] = (state.history.series[metric] || {})[id] || [];
          history.deltas[metric][id] = (state.history.deltas[metric] || {})[id] || {};
        });
      });
    }

    var economy = null;
    if (state.economy && state.economy.available) {
      economy = {
        available: true,
        series_keys: pick.econSeries,
        ledger: pick.ledgers.map(function (item) {
          var row = { id: item.id, name: item.name, days: item.days };
          pick.econSeries.forEach(function (key) { row[key] = item[key] || []; });
          return row;
        }),
        wealth: state.economy.wealth,
        conservation: state.economy.conservation,
        macro: state.economy.macro,
        macro_timeline: state.economy.macro_timeline,
        sectors: state.economy.sectors,
      };
    }

    return {
      exported_at: stamp,
      run: state.runInfo || null,
      scope: scopeSummary(state, labels),
      overview: state.overview,
      state_history: history,
      economy: economy,
      social: state.social,
      behavior: state.behavior,
      events: state.events,
      // The cross-world summary is independent of the picked run: a reader
      // who opens the exported file on a different machine should still see
      // what cities / studies / personas were available when the report was
      // generated. The payload is small, so we ship the whole thing.
      system: state.system || null,
    };
  }

  /* ----------------------------------------------------------------- csv */

  function csvCell(value) {
    var text = value == null ? "" : String(value);
    return /[",\n\r]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
  }

  function csv(header, rows) {
    return [header].concat(rows).map(function (row) {
      return row.map(csvCell).join(",");
    }).join("\r\n") + "\r\n";
  }

  // One file per figure on the page. Long format (one observation per row)
  // wherever a series is involved, so the output loads straight into
  // pandas/R without reshaping.
  function buildCsvFiles(state, labels) {
    var pick = selection(state);
    var files = [];
    var rows;

    if (state.overview) {
      var data = state.overview;
      var meta = data.sim_meta || {};
      rows = [
        [t(labels, "analytics.sampled_agents"), data.agent_count],
        [t(labels, "ax.metric_count"), data.metric_count],
        [t(labels, "an.kpi_steps"), data.step_count],
        [t(labels, "an.kpi_frames"), data.frame_count],
        [t(labels, "an.kpi_events") + " · " + t(labels, "analytics.events_per_frame"), data.event_total],
        [t(labels, "an.kpi_diary"), data.diary_count],
        [t(labels, "an.kpi_relations"), data.relationship_total],
        [t(labels, "ax.day_first"), data.day_span ? data.day_span.first : ""],
        [t(labels, "ax.day_last"), data.day_span ? data.day_span.last : ""],
        [t(labels, "ax.finished_flag"), data.finished ? "true" : "false"],
        [t(labels, "an.meta_sim_days"), meta.sim_days],
        [t(labels, "an.meta_seconds"), meta.seconds_per_day],
        [t(labels, "an.meta_time_step"), meta.time_step_minutes],
        [t(labels, "an.meta_map"), meta.map_path],
        [t(labels, "an.meta_generated"), data.generated_at],
        [t(labels, "an.meta_updated"), data.last_updated],
      ];
      (data.top_movers || []).forEach(function (item) {
        rows.push([t(labels, "ax.top_mover_prefix") + label(labels.metric, item.metric), item.mean_delta]);
      });
      files.push({ name: "overview.csv", text: csv(["item", "value"], rows) });
    }

    if (pick.metrics.length && pick.agents.length) {
      rows = [];
      var deltaRows = [];
      pick.metrics.forEach(function (metric) {
        pick.agents.forEach(function (agent) {
          var id = String(agent.id);
          ((state.history.series[metric] || {})[id] || []).forEach(function (value, index) {
            rows.push([metric, label(labels.metric, metric), agent.id, agent.name, index, num(value, 6)]);
          });
          var stats = (state.history.deltas[metric] || {})[id] || {};
          deltaRows.push([
            metric, label(labels.metric, metric), agent.id, agent.name,
            num(stats.first, 6), num(stats.last, 6), num(stats.delta, 6),
            num(stats.min, 6), num(stats.max, 6), num(stats.mean, 6),
          ]);
        });
      });
      files.push({
        name: "state_history.csv",
        text: csv(["metric", "metric_label", "agent_id", "agent_name", "step_index", "value"], rows),
      });
      files.push({
        name: "state_deltas.csv",
        text: csv(
          ["metric", "metric_label", "agent_id", "agent_name", "first", "last", "delta", "min", "max", "mean"],
          deltaRows),
      });
    }

    if (pick.ledgers.length && pick.econSeries.length) {
      rows = [];
      pick.ledgers.forEach(function (item) {
        (item.days || []).forEach(function (day, index) {
          rows.push([item.id, item.name, day].concat(pick.econSeries.map(function (key) {
            return num((item[key] || [])[index], 4);
          })));
        });
      });
      files.push({
        name: "economy_ledger.csv",
        text: csv(["agent_id", "agent_name", "day"].concat(pick.econSeries), rows),
      });
    }

    if (state.economy && (state.economy.wealth || []).length) {
      var wealthKeys = Object.keys(state.economy.wealth[0]).filter(function (key) {
        return key !== "id" && key !== "name";
      });
      files.push({
        name: "economy_wealth.csv",
        text: csv(["agent_id", "agent_name"].concat(wealthKeys), state.economy.wealth.map(function (item) {
          return [item.id, item.name].concat(wealthKeys.map(function (key) {
            return typeof item[key] === "number" ? num(item[key], 4) : item[key];
          }));
        })),
      });
    }

    if (state.social && state.social.available) {
      var byId = {};
      state.social.nodes.forEach(function (node) { byId[node.id] = node.label; });
      files.push({
        name: "social_links.csv",
        text: csv(
          ["source", "source_label", "target", "target_label", "role", "closeness", "trust", "obligation", "last_contact_day"],
          state.social.links.map(function (link) {
            return [
              link.source, byId[link.source] || "", link.target, byId[link.target] || "",
              link.role, num(link.closeness, 4), num(link.trust, 4), num(link.obligation, 4),
              link.last_contact_day,
            ];
          })),
      });
    }

    if (state.behavior && state.behavior.available) {
      var behavior = state.behavior;
      files.push({
        name: "behavior_places.csv",
        text: csv(["place", "visits"], behavior.places.map(function (item) {
          return [item.name, item.visits];
        })),
      });
      files.push({
        name: "behavior_modes.csv",
        text: csv(["mode", "trips"], behavior.modes.map(function (item) {
          return [item.mode, item.trips];
        })),
      });
      files.push({
        name: "behavior_habits.csv",
        text: csv(
          ["agent_id", "agent_name", "period", "period_label", "context", "activity", "strength", "action", "last_updated_day"],
          behavior.habits.map(function (habit) {
            return [
              habit.agent_id, habit.name, habit.period, label(labels.period, habit.period),
              habit.context, habit.activity, num(habit.strength, 4), habit.action, habit.last_updated_day,
            ];
          })),
      });
      files.push({
        name: "behavior_heatmap.csv",
        text: csv(["period", "period_label", "context", "strength"],
          (behavior.heatmap.cells || []).map(function (cell) {
            return [cell.period, label(labels.period, cell.period), cell.context, num(cell.value, 4)];
          })),
      });
      files.push({
        name: "schedule_hours.csv",
        text: csv(["hour", "count"], (behavior.schedule_hours || []).map(function (item) {
          return [item.hour, item.count];
        })),
      });
    }

    if (state.events && state.events.available) {
      rows = [];
      var policies = [];
      state.events.timeline.forEach(function (frame) {
        if (frame.policy && Object.keys(frame.policy).length) {
          policies.push([frame.day, frame.date, frame.policy.time, frame.policy.name, frame.policy.description]);
        }
        frame.events.forEach(function (event) {
          rows.push([
            frame.day, frame.date, frame.weekday, frame.day_type, event.type, event.topic,
            event.name, event.scope, num(event.severity, 3),
            (event.impact_tags || []).join("|"), event.description,
          ]);
        });
      });
      if (policies.length) files.push({
        name: "policies.csv",
        text: csv(["day", "date", "time", "name", "description"], policies),
      });
      files.push({
        name: "events.csv",
        text: csv(
          ["day", "date", "weekday", "day_type", "type", "topic", "name", "scope", "severity", "impact_tags", "description"],
          rows),
      });
    }

    /* The system panel's payload is mostly aggregates + per-subtree lists;
       a single ``system.csv`` row per item keeps it readable in a spreadsheet
       without an extra file per subsystem. */
    if (state.system) {
      var sys = state.system;
      var rows = [];
      (sys.cities || []).forEach(function (city) {
        var manifest = city.last_run_manifest || {};
        rows.push([
          "city", city.slug, city.agent_count, city.diary_count,
          city.life_events_count, city.intervention_rows,
          manifest.filename || "", manifest.outcome || "",
          manifest.llm_call_count == null ? "" : manifest.llm_call_count,
          manifest.git_commit || "",
        ]);
      });
      (sys.parallel_worlds || []).forEach(function (study) {
        rows.push([
          "parallel_worlds", study.study_id, study.name || "",
          study.worlds.length,
          (study.causal_summary || {}).robust || 0,
          (study.causal_summary || {}).suggestive || 0,
          "", "", "", "",
        ]);
      });
      (sys.interviews || []).forEach(function (it) {
        rows.push([
          "interview", it.id, it.title || "",
          it.respondent_count, it.rounds.length,
          (it.cities || []).join("|"), "", "", "", "",
        ]);
      });
      ((sys.research && sys.research.plans) || []).forEach(function (plan) {
        rows.push([
          "research_plan", plan.id, plan.title || "",
          plan.research_questions_count || 0, plan.hypotheses_count || 0,
          plan.feasibility_score == null ? "" : plan.feasibility_score,
          "", "", "", "",
        ]);
      });
      ((sys.research && sys.research.studies) || []).forEach(function (study) {
        rows.push([
          "research_study", study.id, study.title || "",
          study.conditions_count || 0, study.hypotheses_count || 0,
          study.stage || "",
          (study.seeds || []).join("|"), "", "", "",
        ]);
      });
      ((sys.research && sys.research.serious_games) || []).forEach(function (game) {
        rows.push([
          "serious_game", game.id, game.description || "",
          game.roles_count || 0, game.indicators_count || 0,
          "", "", "", "", "",
        ]);
      });
      ((sys.research && sys.research.replications) || []).forEach(function (rep) {
        rows.push([
          "replication", rep.id, rep.title || "",
          rep.conditions_count || 0, rep.items_count || 0,
          rep.design || "", rep.city || "", rep.human_n == null ? "" : rep.human_n,
          "", "",
        ]);
      });
      (sys.personas || []).forEach(function (p) {
        rows.push([
          "persona", p.slug, p.subject || "",
          p.confidence || "", p.evidence_pages || 0,
          p.evidence_items || 0, p.state_keys_count || 0,
          p.big5_filled ? "yes" : "no", "", "",
        ]);
      });
      (sys.experiments || []).forEach(function (e) {
        rows.push([
          "experiment", e.name, (e.arms || []).join("|"),
          e.total_cells || 0, e.n_rows || 0,
          e.provider || "", e.has_report ? "yes" : "no", "", "", "",
        ]);
      });
      if (sys.legco && sys.legco.members_count) {
        rows.push([
          "legco", "members", sys.legco.members_count,
          Object.keys(sys.legco.by_party || {}).length,
          Object.keys(sys.legco.by_constituency_type || {}).length,
          "", "", "", "", "",
        ]);
      }
      if (sys.info_sources) {
        rows.push([
          "info_sources", "feed", sys.info_sources.total_sources || 0,
          sys.info_sources.latest_fetch || "", "", "", "", "", "", "",
        ]);
      }
      (sys.quarantine || []).forEach(function (q) {
        rows.push([
          "quarantine", q.ts, q.records_before_files || 0,
          q.fixture_records_files || 0, "", "", "", "", "", "",
        ]);
      });
      (sys.stale_debug_runs || []).forEach(function (t) {
        rows.push(["stale_debug", t.path, t.files, "", "", "", "", "", "", ""]);
      });
      files.push({
        name: "system.csv",
        text: csv(
          ["kind", "id", "name", "n1", "n2", "n3", "extra1", "extra2", "extra3", "extra4"],
          rows),
      });
    }

    return files;
  }

  /* ------------------------------------------------------------ markdown */

  // Keep a resident name, warning or model-written observation on one line,
  // even when the original text contains Markdown table delimiters.
  function mdText(value) {
    if (value == null || value === "") return "—";
    return String(value).replace(/\s*[\r\n]+\s*/g, " ")
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/([\\|`*\[\]])/g, "\\$1");
  }

  function mdTable(header, rows, labels) {
    if (!rows.length) return t(labels, "ax.no_data") + "\n";
    return "| " + header.join(" | ") + " |\n"
      + "| " + header.map(function () { return "---"; }).join(" | ") + " |\n"
      + rows.map(function (row) {
        return "| " + row.map(mdText).join(" | ") + " |";
      }).join("\n") + "\n";
  }

  function deltaText(value, digits) {
    if (!Number.isFinite(value)) return "—";
    const rounded = Number(value.toFixed(digits));
    return (rounded > 0 ? "+" : "") + rounded.toFixed(digits);
  }

  function ledgerRows(pick, labels) {
    const rows = [];
    for (const item of pick.ledgers) {
      for (const key of pick.econSeries) {
        const values = item[key] || [];
        const days = item.days || [];
        const observed = (_, index) => Number.isFinite(days[index]) && Number.isFinite(values[index]);
        const first = days.findIndex(observed), last = days.findLastIndex(observed);
        const digits = ["econ_security", "engel_coefficient"].includes(key) ? 3 : 2;
        const comparable = first >= 0 && days[first] !== days[last];
        const range = first < 0 ? "—" : comparable ? days[first] + " → " + days[last] : days[first];
        rows.push([label(labels.econ, key), item.name, range, num(values[first], digits),
          num(values[last], digits), comparable ? deltaText(values[last] - values[first], digits) : "—"]);
      }
    }
    return rows;
  }

  function buildMarkdown(state, labels, stamp) {
    var pick = selection(state);
    var none = t(labels, "ax.none");
    const english = labels.lang === "en";
    const join = english ? ", " : "、";
    const separator = english ? " · " : "：";
    var out = [
      "# " + t(labels, "ax.report_title"), "",
      t(labels, "ax.run") + separator + mdText(runTitle(state, labels)), "",
      t(labels, "ax.exported_at") + separator + mdText(stamp), "",
    ];

    out.push("**" + t(labels, "ax.scope") + "**" + separator + [
      t(labels, "ax.scope_metrics") + " " + mdText(pick.metrics.map(k => label(labels.metric, k)).join(join) || none),
      t(labels, "ax.scope_agents") + " " + mdText(residentNames(pick).join(join) || none),
      t(labels, "ax.scope_econ") + " " + mdText(pick.econSeries.map(k => label(labels.econ, k)).join(join) || none),
    ].join(english ? " · " : "；"), "");
    if (pick.metrics.length || pick.econSeries.length) out.push("> " + t(labels, "ax.scope_note"), "");

    var data = state.overview;
    if (data) {
      var meta = data.sim_meta || {};
      out.push("## " + t(labels, "ax.h_overview"), "");
      out.push(mdTable([t(labels, "ax.col_item"), t(labels, "ax.col_value")], [
        [t(labels, "analytics.sampled_agents"), data.agent_count],
        [t(labels, "ax.metric_count"), data.metric_count],
        [t(labels, "an.kpi_steps"), data.step_count],
        [t(labels, "an.kpi_frames"), data.frame_count],
        [t(labels, "an.kpi_events") + " · " + t(labels, "analytics.events_per_frame"), data.event_total],
        [t(labels, "an.kpi_diary"), data.diary_count],
        [t(labels, "an.kpi_relations"), data.relationship_total],
        [t(labels, "ax.day_range"), data.day_span?.first == null ? "—" :
          data.day_span.first === data.day_span.last ? data.day_span.first : data.day_span.first + " → " + data.day_span.last],
        [t(labels, "ax.run_state"), t(labels, data.finished ? "results.finished" : "results.unfinished")],
        [t(labels, "an.meta_sim_days"), meta.sim_days == null ? "—" : meta.sim_days],
        [t(labels, "an.meta_map"), meta.map_path || "—"],
        [t(labels, "an.meta_generated"), data.generated_at],
        [t(labels, "an.meta_updated"), data.last_updated || "—"],
      ], labels));
      out.push("", "### " + t(labels, "analytics.top_movers"), "");
      if (data.top_movers?.length) out.push(t(labels, "analytics.mean_scope"), "");
      out.push(mdTable([t(labels, "ax.col_metric"), t(labels, "ax.col_mean_delta")], (data.top_movers || []).map(function (item) {
        return [label(labels.metric, item.metric), deltaText(item.mean_delta, 3)];
      }), labels));
    }

    if (pick.metrics.length && state.agents?.length) {
      out.push("", "## " + t(labels, "ax.h_state_delta"), "", t(labels, "ax.delta_note"), "");
      var rows = [];
      pick.metrics.forEach(function (metric) {
        pick.agents.forEach(function (agent) {
          var stats = (state.history.deltas[metric] || {})[String(agent.id)] || {};
          const count = (state.history.series[metric]?.[agent.id] || []).filter(Number.isFinite).length;
          rows.push([
            label(labels.metric, metric), agent.name,
            num(stats.first, 3), num(stats.last, 3),
            count > 1 ? deltaText(stats.delta, 3) : "—",
            num(stats.mean, 3),
          ]);
        });
      });
      out.push(mdTable([
        t(labels, "ax.col_metric"), t(labels, "ax.col_resident"),
        t(labels, "ax.col_first"), t(labels, "ax.col_last"), "Δ", t(labels, "ax.col_mean"),
      ], rows, labels));
    }

    if (state.economy && state.economy.available) {
      var macro = state.economy.macro || {};
      out.push("", "## " + t(labels, "ax.h_economy"), "");
      if (pick.econSeries.length && state.agents?.length) {
        out.push("### " + t(labels, "ax.ledger"), "", t(labels, "analytics.econ_scope"), "");
        if (!pick.metrics.length) out.push(t(labels, "ax.delta_note"), "");
        out.push(mdTable([t(labels, "ax.col_metric"), t(labels, "ax.col_resident"), t(labels, "ax.day_range"),
          t(labels, "ax.col_first"), t(labels, "ax.col_last"), "Δ"], ledgerRows(pick, labels), labels));
      }
      out.push("### " + t(labels, "ax.h_macro"), "");
      out.push(mdTable([t(labels, "ax.col_item"), t(labels, "ax.col_value")], [
        [t(labels, "an.macro_phase"), macro.phase || "—"],
        [t(labels, "an.macro_inflation"), macro.inflation_rate == null ? "—" : (macro.inflation_rate * 100).toFixed(2) + "%"],
        [t(labels, "an.macro_unemployment"), macro.unemployment_rate == null ? "—" : (macro.unemployment_rate * 100).toFixed(2) + "%"],
        [t(labels, "an.macro_cum_inflation"), num(macro.cumulative_inflation, 4) || "—"],
        [t(labels, "an.money_drift"), state.economy.conservation ? num(state.economy.conservation.drift, 6) : "—"],
      ], labels));
      out.push("", "### " + t(labels, "ax.h_wealth"), "");
      out.push(mdTable([t(labels, "ax.col_resident"), t(labels, "ax.col_assets")], state.economy.wealth.slice(0, 10).map(function (item) {
        return [item.name, num(item.balance, 2)];
      }), labels));
    }

    if (state.social && state.social.available) {
      out.push("", "## " + t(labels, "ax.h_social"), "");
      out.push(mdTable([t(labels, "ax.col_tier"), t(labels, "ax.col_count")], Object.keys(state.social.tier_counts).map(function (tier) {
        return [tier, state.social.tier_counts[tier]];
      }), labels));
      out.push("", "### " + t(labels, "ax.h_roles"), "");
      out.push(mdTable([t(labels, "ax.col_role"), t(labels, "ax.col_count")], Object.keys(state.social.role_counts).map(function (role) {
        return [role, state.social.role_counts[role]];
      }), labels));
    }

    if (state.behavior && state.behavior.available) {
      out.push("", "## " + t(labels, "ax.h_behavior"), "", "### " + t(labels, "ax.h_places"), "");
      out.push(mdTable([t(labels, "ax.col_place"), t(labels, "ax.col_visits")], state.behavior.places.slice(0, 10).map(function (item) {
        return [item.name, item.visits];
      }), labels));
      out.push("", "### " + t(labels, "ax.h_modes"), "");
      out.push(mdTable([t(labels, "ax.col_mode"), t(labels, "ax.col_trips")], state.behavior.modes.map(function (item) {
        return [item.mode, item.trips];
      }), labels));
      out.push("", "### " + t(labels, "ax.h_habits"), "");
      out.push(mdTable([
        t(labels, "ax.col_resident"), t(labels, "ax.col_period"), t(labels, "ax.col_context"),
        t(labels, "ax.col_activity"), t(labels, "ax.col_strength"),
      ],
        state.behavior.habits.slice(0, 10).map(function (habit) {
          return [
            habit.name || habit.agent_id, label(labels.period, habit.period),
            habit.context, habit.activity, num(habit.strength, 3),
          ];
        }), labels));
    }

    if (state.events && state.events.available) {
      out.push("", "## " + t(labels, "ax.h_events"), "", t(labels, "analytics.events_scope"), "");
      out.push(mdTable([t(labels, "ax.col_event_type"), t(labels, "ax.col_times")], Object.keys(state.events.type_counts).map(function (type) {
        return [type, state.events.type_counts[type]];
      }), labels));
      out.push("", "### " + t(labels, "ax.h_impacts"), "");
      out.push(mdTable([t(labels, "ax.col_tag"), t(labels, "ax.col_times")], Object.keys(state.events.impact_counts).map(function (tag) {
        return [tag, state.events.impact_counts[tag]];
      }), labels));
      var recent = [];
      state.events.timeline.slice(-30).reverse().forEach(function (frame) {
        if (frame.policy && Object.keys(frame.policy).length) {
          recent.push(["Day " + frame.day + " " + (frame.policy.time || ""), t(labels, "analytics.policy"),
            frame.policy.name || frame.policy.description, "—", "—"]);
        }
        frame.events.forEach(function (event) {
          recent.push(["Day " + frame.day, event.type, event.name, event.scope, num(event.severity, 2)]);
        });
      });
      out.push("", "### " + t(labels, "ax.h_recent"), "");
      out.push(mdTable([
        t(labels, "ax.col_day"), t(labels, "ax.col_type"), t(labels, "ax.col_event"),
        t(labels, "ax.col_scope"), t(labels, "ax.col_strength"),
      ], recent, labels));
    }

    if (state.system) {
      var sys = state.system;
      var kpis = sys.kpis || {};
      out.push("", "## " + t(labels, "ax.h_system"), "");
      out.push(mdTable(
        [t(labels, "ax.col_metric"), t(labels, "ax.col_value")],
        [
          [t(labels, "an.sys_cities"), kpis.cities_count || 0],
          [t(labels, "an.sys_pw"), kpis.parallel_worlds_studies || 0],
          [t(labels, "an.sys_personas"), kpis.personas_count || 0],
          [t(labels, "an.sys_experiments"), kpis.experiments_count || 0],
          [t(labels, "an.sys_interviews"), kpis.interview_sessions || 0],
          [t(labels, "an.sys_research"),
            (kpis.research_plans || 0) + (kpis.research_studies || 0)
              + (kpis.serious_games_count || 0) + (kpis.replication_studies || 0)],
          [t(labels, "an.sys_legco"), kpis.legco_members || 0],
          [t(labels, "an.sys_data"), (kpis.run_manifests_total || 0) + (kpis.quarantine_snapshots || 0)],
        ],
        labels,
      ));
      if ((sys.cities || []).length) {
        out.push("", "### " + t(labels, "ax.h_cities"), "");
        out.push(mdTable(
          [t(labels, "ax.col_slug"), t(labels, "ax.col_agents"),
           t(labels, "ax.col_diaries"), t(labels, "ax.col_last_run")],
          (sys.cities || []).map(function (c) {
            var m = c.last_run_manifest || {};
            return [
              c.slug, c.agent_count || 0, c.diary_count || 0,
              (m.filename || "—") + " · " + (m.outcome || "—"),
            ];
          }),
          labels,
        ));
      }
      if ((sys.parallel_worlds || []).length) {
        out.push("", "### " + t(labels, "ax.h_parallel_worlds"), "");
        out.push(mdTable(
          [t(labels, "ax.col_study"), t(labels, "ax.col_worlds"),
           t(labels, "ax.col_robust"), t(labels, "ax.col_suggestive")],
          (sys.parallel_worlds || []).map(function (s) {
            return [
              s.name || s.study_id, s.worlds.length,
              (s.causal_summary || {}).robust || 0,
              (s.causal_summary || {}).suggestive || 0,
            ];
          }),
          labels,
        ));
      }
      if ((sys.health || {}).warnings && sys.health.warnings.length) {
        out.push("", "### " + t(labels, "ax.h_warnings"), "");
        sys.health.warnings.forEach(function (w) { out.push("- " + mdText(w)); });
      }
    }

    return out.join("\n").replace(/\n{3,}/g, "\n\n") + "\n";
  }

  /* ---------------------------------------------------------------- html */

  function escapeHtml(text) {
    return String(text == null ? "" : text).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  // No scripts or online fonts. The snapshot must work on a phone and on paper,
  // including long tables that were scrollable in the interactive workbench.
  const REPORT_STYLES = `
.hero::before{display:none}
.an-report {
  width: min(1120px, calc(100% - 32px));
  display: block;
  margin: 0 auto;
  padding: 24px 0 44px;
  overflow-wrap: anywhere;
  font-variant-numeric: tabular-nums;
}
.an-report-header { padding: 22px 24px; background: var(--card); border-top: 5px solid var(--green); }
.an-report h1 { margin: 0 0 16px; font: 650 clamp(23px, 3vw, 32px)/1.3 var(--font-serif); }
.an-report-scope { display: grid; grid-template-columns: 1fr 1fr; gap: 5px 24px; font-size: 14px; }
.an-report-scope b { color: var(--muted); font-weight: 550; margin-right: 10px; }
.an-report-scope div:first-child { grid-column: 1 / -1; font-weight: 650; }
.an-report-header p { margin: 12px 0 0; font-size: 14px; }
.an-report nav { display: flex; flex-wrap: wrap; gap: 6px 20px; margin-top: 16px; border-top: 1px solid var(--line); padding-top: 12px; }
.an-report nav a { color: var(--green-deep); text-underline-offset: 4px; }
.an-report .results-analysis-note, .an-report .kicker { display: none; }
.an-report .panel { margin: 18px 0 0; border-radius: var(--radius-sm); box-shadow: none; scroll-margin-top: 12px; }
.an-report .section-head { flex-wrap: wrap; gap: 6px 16px; }
.an-report h2 { margin: 0; color: var(--green-deep); font-size: 22px; }
.an-report .an-card-head { flex-wrap: wrap; }
.an-report .an-card-head :is(h3,h4) { font-size: 16px; }
.an-report :is(.an-kpi-label,.an-event,.an-meta dt,.an-meta dd,.an-table,.an-table th,.an-legend,.an-empty,.an-event-note,.an-readings table) { font-size: 14px; }
.an-report :is(.an-kpi-hint,.an-badge,.an-event-meta) { font-size: 13px; }
.an-report :is(.an-card,.an-kpi,.an-grid,.an-two) { min-width: 0; }
.an-report :is(.an-table-wrap,.an-event-list,#anStateDelta,.an-readings) { max-height: none; }
.an-report :is(.an-table,.an-readings) th { position: static; }
.an-report .an-table td { padding-block: 9px; }
.an-report .an-table tbody tr:nth-child(even) { background: var(--surface-alt); }
.an-report .an-grid { grid-template-columns: repeat(auto-fit,minmax(min(100%,316px),1fr)); }
.an-report .an-two { grid-template-columns: repeat(auto-fit,minmax(min(100%,380px),1fr)); }
.an-report .an-graph { display: block; max-width: 840px; margin-inline: auto; }
@media (max-width: 620px) {
  .an-report { width: calc(100% - 20px); padding-top: 10px; }
  .an-report .panel, .an-report-header { padding: 14px; }
  .an-report .an-card { padding: 10px; }
  .an-report-scope { grid-template-columns: minmax(0,1fr); }
  .an-report .an-kpis { grid-template-columns: repeat(2,minmax(0,1fr)); }
  .an-report .an-event { grid-template-columns: auto 10px minmax(0,1fr); }
  .an-report .an-event-meta { grid-column: 3; white-space: normal; }
}
@media print {
  @page { margin: 14mm; }
  body { background: var(--card); }
  .an-report { width: 100%; padding: 0; }
  .an-report nav { display: none; }
  .an-report-header, .an-report .panel { border: none; padding: 0; }
  .an-report :is(h1,h2,h3,.section-head,.an-card-head) { break-after: avoid; }
  .an-report :is(.an-card,.an-event,tr,.an-kpi,svg) { break-inside: avoid; }
  .an-report :is(.an-table-wrap,.an-event-list,#cityTrend,#anStateDelta,.an-readings) { overflow: visible; }
  .an-report .an-table th { white-space: normal; }
  .an-report .an-grid, .an-report .an-two { grid-template-columns: repeat(2,minmax(0,1fr)); }
  .an-report .an-swatch { print-color-adjust: exact; }
}
`;

  function reportContents(bodyHtml, labels) {
    // Derive destinations from the included panels. A run with no social
    // snapshot must not get a link to a missing relationship graph.
    const sections = {
      anTopicOverview: "analytics.overview", anTopicCity: "cityobs.title",
      anTopicHistory: "analytics.topic_history", anTopicEconomy: "analytics.economy",
      anTopicSocial: "analytics.topic_social", anTopicBehavior: "analytics.topic_behavior",
      anTopicEvents: "analytics.topic_events",
    };
    const links = [];
    for (const [, id] of bodyHtml.matchAll(/<section\b[^>]*\bid="(anTopic[A-Za-z]+)"/g)) {
      if (sections[id]) links.push('<a href="#' + id + '">' + escapeHtml(t(labels, sections[id])) + "</a>");
    }
    return links.length > 1 ? "<nav>" + links.join("") + "</nav>" : "";
  }

  function buildHtmlReport(state, labels, stamp, bodyHtml, css) {
    const scope = scopeSummary(state, labels);
    const none = t(labels, "ax.none");
    const join = labels.lang === "en" ? ", " : "、";
    const lines = [[t(labels, "ax.run"), scope.run]];
    const generated = state.overview?.generated_at || state.runInfo?.generated_at;
    if (generated) lines.push([t(labels, "an.meta_generated"), generated]);
    lines.push([t(labels, "ax.exported_at"), stamp]);
    if (scope.metrics.length || scope.econ_series.length) {
      lines.push([t(labels, "ax.col_resident"), scope.agents.join(join) || none]);
      if (scope.metrics.length) lines.push([t(labels, "ax.state_metrics"), scope.metrics.join(join)]);
      if (scope.econ_series.length) lines.push([t(labels, "ax.econ_metrics"), scope.econ_series.join(join)]);
    }
    const title = escapeHtml(t(labels, "ax.report_title"));
    const scopeRows = lines.map(function (pair) {
      return "<div><b>" + escapeHtml(pair[0]) + "</b>" + escapeHtml(pair[1]) + "</div>";
    }).join("");
    const note = scope.metrics.length || scope.econ_series.length
      ? "<p>" + escapeHtml(t(labels, "ax.scope_note")) + "</p>" : "";
    return `<!doctype html>
<html lang="${escapeHtml(labels.lang || "zh-CN")}">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>${title} · ${escapeHtml(stamp)}</title>
<style>
${css}
${REPORT_STYLES}
</style>
</head>
<body>
<main class="shell an-report">
<header class="an-report-header">
  <h1>${title}</h1>
  <div class="an-report-scope">${scopeRows}</div>
  ${note}
  ${reportContents(bodyHtml, labels)}
</header>
<div id="resultsAnalysis">${bodyHtml}</div>
</main>
</body>
</html>
`;
  }

  /* ----------------------------------------------------------------- zip */

  var CRC_TABLE = (function () {
    var table = new Int32Array(256), i, k, c;
    for (i = 0; i < 256; i++) {
      c = i;
      for (k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      table[i] = c;
    }
    return table;
  }());

  function crc32(bytes) {
    var c = -1;
    for (var i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
    return (c ^ -1) >>> 0;
  }

  // Store-only (method 0) zip writer. The payload is a handful of small CSVs,
  // so skipping deflate costs nothing and keeps this dependency-free.
  function zipStore(files, date) {
    var encoder = new TextEncoder();
    var when = date || new Date();
    var dosTime = (when.getHours() << 11) | (when.getMinutes() << 5) | (when.getSeconds() >> 1);
    var dosDate = ((when.getFullYear() - 1980) << 9) | ((when.getMonth() + 1) << 5) | when.getDate();

    var entries = files.map(function (file) {
      var name = encoder.encode(file.name);
      // A BOM keeps Excel from mangling the Chinese column values.
      var data = encoder.encode("﻿" + file.text);
      return { name: name, data: data, crc: crc32(data) };
    });

    var localSize = entries.reduce(function (sum, e) { return sum + 30 + e.name.length + e.data.length; }, 0);
    var centralSize = entries.reduce(function (sum, e) { return sum + 46 + e.name.length; }, 0);
    var out = new Uint8Array(localSize + centralSize + 22);
    var view = new DataView(out.buffer);
    var offset = 0;

    entries.forEach(function (entry) {
      entry.offset = offset;
      view.setUint32(offset, 0x04034b50, true);
      view.setUint16(offset + 4, 20, true);
      view.setUint16(offset + 6, 0x0800, true); // UTF-8 filenames
      view.setUint16(offset + 8, 0, true);      // stored
      view.setUint16(offset + 10, dosTime, true);
      view.setUint16(offset + 12, dosDate, true);
      view.setUint32(offset + 14, entry.crc, true);
      view.setUint32(offset + 18, entry.data.length, true);
      view.setUint32(offset + 22, entry.data.length, true);
      view.setUint16(offset + 26, entry.name.length, true);
      view.setUint16(offset + 28, 0, true);
      out.set(entry.name, offset + 30);
      out.set(entry.data, offset + 30 + entry.name.length);
      offset += 30 + entry.name.length + entry.data.length;
    });

    var centralStart = offset;
    entries.forEach(function (entry) {
      view.setUint32(offset, 0x02014b50, true);
      view.setUint16(offset + 4, 20, true);
      view.setUint16(offset + 6, 20, true);
      view.setUint16(offset + 8, 0x0800, true);
      view.setUint16(offset + 10, 0, true);
      view.setUint16(offset + 12, dosTime, true);
      view.setUint16(offset + 14, dosDate, true);
      view.setUint32(offset + 16, entry.crc, true);
      view.setUint32(offset + 20, entry.data.length, true);
      view.setUint32(offset + 24, entry.data.length, true);
      view.setUint16(offset + 28, entry.name.length, true);
      view.setUint16(offset + 30, 0, true);
      view.setUint16(offset + 32, 0, true);
      view.setUint16(offset + 34, 0, true);
      view.setUint16(offset + 36, 0, true);
      view.setUint32(offset + 38, 0, true);
      view.setUint32(offset + 42, entry.offset, true);
      out.set(entry.name, offset + 46);
      offset += 46 + entry.name.length;
    });

    view.setUint32(offset, 0x06054b50, true);
    view.setUint16(offset + 8, entries.length, true);
    view.setUint16(offset + 10, entries.length, true);
    view.setUint32(offset + 12, offset - centralStart, true);
    view.setUint32(offset + 16, centralStart, true);
    return out;
  }

  function timestamp(date) {
    var when = date || new Date();
    return when.getFullYear() + "-" + pad(when.getMonth() + 1) + "-" + pad(when.getDate())
      + " " + pad(when.getHours()) + ":" + pad(when.getMinutes()) + ":" + pad(when.getSeconds());
  }

  function fileStamp(date) {
    var when = date || new Date();
    return String(when.getFullYear()) + pad(when.getMonth() + 1) + pad(when.getDate())
      + "-" + pad(when.getHours()) + pad(when.getMinutes());
  }

  return {
    selection: selection,
    scopeSummary: scopeSummary,
    buildJson: buildJson,
    buildCsvFiles: buildCsvFiles,
    buildMarkdown: buildMarkdown,
    buildHtmlReport: buildHtmlReport,
    zipStore: zipStore,
    timestamp: timestamp,
    fileStamp: fileStamp,
  };
}));
