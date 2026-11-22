/* 研究工作台 · 未来预测 — 选城市 + 目标时刻 + 事件 → 用仿真（不是讨论）预测这件事会不会发生、会怎么发生。
 *
 * GET  /api/research/forecast           事件库、时间跨度、限额、历史运行
 * POST /api/research/forecast/run       开一个后台任务，返回 job_id
 * GET  /api/research/forecast/jobs/<id> 轮询任务
 * GET  /api/research/forecast/<run_id>  读一次运行
 *
 * 三条证据轨并排呈现：机制轨（城市自己会不会长出来）、冲击轨（注入之后会怎样）、
 * 居民轨（他们自己怎么说）。数字由后端从仿真产物里算出来，页面只负责摆出来。
 * Tab 切换由 serious-game.js 统一管理。
 */
(function () {
  "use strict";

  var JOB_POLL_MS = 1500;

  /* The forecast's own keys carry their own prefix ("forecast.…"), so this
     helper looks them up verbatim — a missing key shows up in the page as the
     key itself, and the panel test fails on it. */
  function t(key, fallback) {
    if (typeof window === "undefined" || typeof window.__ !== "function") return fallback;
    var value = window.__(key);
    return value && value !== key ? value : fallback;
  }

  function tf(key, fallback, params) {
    var text = t(key, fallback);
    Object.keys(params || {}).forEach(function (name) {
      text = text.split("{" + name + "}").join(String(params[name]));
    });
    return text;
  }

  function $(id) {
    return document.getElementById(id);
  }

  function esc(text) {
    return String(text == null ? "" : text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function pct(value) {
    if (value === null || value === undefined) return "—";
    return Math.round(Number(value) * 100) + "%";
  }

  function num(value, digits) {
    if (value === null || value === undefined) return "—";
    return Number(value).toFixed(digits === undefined ? 3 : digits);
  }

  function api(method, path, body) {
    return fetch(path, {
      method: method,
      headers: { "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    })
      .then(function (res) {
        return res
          .json()
          .catch(function () {
            throw new Error("HTTP " + res.status);
          })
          .then(function (data) {
            if (!res.ok) throw new Error((data && data.error) || "HTTP " + res.status);
            return data;
          });
      })
      .catch(function (err) {
        if (err instanceof TypeError) {
          throw new Error(tf("forecast.no_backend", "连不上后端：{error}", { error: err.message }));
        }
        throw err;
      });
  }

  var state = { overview: null, run: null, busy: false, jobTimer: null };

  function queryParam(name) {
    if (typeof window === "undefined" || !window.location) return "";
    try {
      return new URLSearchParams(window.location.search || "").get(name) || "";
    } catch (err) {
      return "";
    }
  }

  function setUrl(runId) {
    if (typeof window === "undefined" || !window.history || !window.location) return;
    var query = new URLSearchParams(window.location.search || "");
    if (runId) query.set("fc", runId);
    else query.delete("fc");
    var text = query.toString();
    window.history.replaceState(null, "", window.location.pathname + (text ? "?" + text : ""));
  }

  function selectedHorizon() {
    var overview = state.overview;
    if (!overview) return null;
    var wanted = $("fcHorizon") ? $("fcHorizon").value : "";
    for (var i = 0; i < overview.horizons.length; i++) {
      if (overview.horizons[i].key === wanted) return overview.horizons[i];
    }
    return overview.horizons[0] || null;
  }

  /* The same formula the server uses (gaworld/forecast/scenario.py):
   * one brief per resident per step per world, one environment generation
   * per step per world, one appraisal per resident per shocked world, one
   * near-miss judgement per world, and one rehearsal call per resident. */
  function estimateCalls() {
    var horizon = selectedHorizon();
    if (!horizon) return null;
    var seeds = Number(($("fcSeeds") || {}).value || 3);
    var residents = Number(($("fcSample") || {}).value || 12);
    var worlds = seeds * 2;
    var briefs = worlds * horizon.total_steps * residents;
    var environment = worlds * horizon.total_steps;
    var appraisal = seeds * residents;
    var judgement = worlds;
    var rehearsal = residents;
    return {
      worlds: worlds,
      steps: horizon.total_steps,
      briefs: briefs,
      total: briefs + environment + appraisal + judgement + rehearsal,
    };
  }

  function renderEstimate() {
    var box = $("fcEstimate");
    if (!box) return;
    var estimate = estimateCalls();
    if (!estimate) {
      box.textContent = "";
      return;
    }
    box.innerHTML =
      "<p>" +
      esc(tf("forecast.estimate", "预计约 {calls} 次模型调用（{worlds} 个世界 × {steps} 步 × {residents} 位居民）。开跑前请确认。",
        { calls: estimate.total, worlds: estimate.worlds, steps: estimate.steps, residents: Number(($("fcSample") || {}).value || 12) })) +
      "</p>";
  }

  function renderBank() {
    var select = $("fcEvent");
    if (!select) return;
    var overview = state.overview;
    var chosen = select.value;
    var endogenous = (overview.events || []).filter(function (item) { return item.origin === "endogenous"; });
    var exogenous = (overview.events || []).filter(function (item) { return item.origin === "exogenous"; });
    var html = "<option value=\"custom\">" + esc(t("forecast.custom", "自定义事件…")) + "</option>";
    html += "<optgroup label=\"" + esc(t("forecast.endogenous", "内生（城市可能自己长出来）")) + "\">";
    endogenous.forEach(function (item) {
      html += "<option value=\"" + esc(item.id) + "\">" + esc(item.name) + "</option>";
    });
    html += "</optgroup><optgroup label=\"" + esc(t("forecast.exogenous", "外生（只能注入）")) + "\">";
    exogenous.forEach(function (item) {
      html += "<option value=\"" + esc(item.id) + "\">" + esc(item.name) + "</option>";
    });
    html += "</optgroup>";
    select.innerHTML = html;
    if (chosen) select.value = chosen;
    renderEventNote();
  }

  function renderEventNote() {
    var box = $("fcEventNote");
    if (!box) return;
    var select = $("fcEvent");
    var id = select ? select.value : "";
    var custom = $("fcCustomWrap");
    if (custom) custom.hidden = id !== "custom";
    var overview = state.overview;
    var found = null;
    (overview.events || []).forEach(function (item) {
      if (item.id === id) found = item;
    });
    if (!found) {
      box.innerHTML = "";
      return;
    }
    box.innerHTML =
      "<p class=\"fc-note\">" + esc(found.summary) + "</p>" +
      "<p class=\"fc-note fc-note-dim\">" + esc(found.honest_note) + "</p>";
  }

  function renderVerdict(run) {
    var box = $("fcVerdict");
    if (!box) return;
    if (!run) {
      box.innerHTML = "";
      return;
    }
    box.innerHTML =
      "<h3>" + esc((run.verdict || {}).label || "—") + "</h3>" +
      "<p class=\"fc-disclaimer\">" +
      esc(tf("forecast.disclaimer", "这是在 {seeds} 组种子、这套模型、这组设定下的经验频率，不是校准过的概率。",
        { seeds: run.seeds || 0 })) +
      "</p>";
  }

  function renderTracks(run) {
    var box = $("fcTracks");
    if (!box) return;
    if (!run) {
      box.innerHTML = "";
      return;
    }
    var mechanism = run.mechanism || {};
    var resident = run.resident || {};
    var exogenous = (run.event || {}).origin === "exogenous";
    /* The agreement is about the two tracks, so it sits with them — one band
       across both columns, above them. */
    var agreement = run.agreement || "unknown";
    var agreementLabel = agreement === "consistent"
      ? t("forecast.agree_same", "两轨一致")
      : agreement === "divergent"
        ? t("forecast.agree_diff", "两轨分歧")
        : t("forecast.agree_unknown", "无法比较");
    var suspectHtml = "";
    if (mechanism.suspects) {
      suspectHtml = "<p class=\"fc-note\">" + esc(tf("forecast.suspects", "另有 {n} 条疑似，不计入命中数。", { n: mechanism.suspects })) + "</p>";
      (mechanism.suspect_events || []).forEach(function (item) {
        (item.suspects || []).forEach(function (suspect) {
          suspectHtml += "<p class=\"fc-note fc-note-dim\">" + esc(suspect.name || "") +
            "（第 " + esc(suspect.day || 0) + " 天，严重度 " + esc(num(suspect.severity)) + "）</p>";
        });
      });
    }
    box.innerHTML =
      "<p class=\"fc-agreement\">" + esc(agreementLabel) + "</p>" +
      "<article class=\"fc-track\"><h4>" + esc(t("forecast.track_mechanism", "机制轨 · 城市自己会长出来吗")) + "</h4>" +
      "<p class=\"fc-big\">" + esc(pct(mechanism.frequency)) + "</p>" +
      "<p>" + esc(tf("forecast.hits", "{hits}/{ok} 个不注入的世界自己长出了这个事件。",
        { hits: mechanism.hits || 0, ok: mechanism.ok_worlds || 0 })) + "</p>" +
      (exogenous
        ? "<p class=\"fc-note fc-note-dim\">" + esc(t("forecast.exogenous_note", "这是外生事件，城市机制里长不出来，只能做冲击推演。")) + "</p>"
        : "") +
      suspectHtml +
      "</article>" +
      "<article class=\"fc-track\"><h4>" + esc(t("forecast.track_resident", "居民轨 · 他们自己怎么说")) + "</h4>" +
      "<p class=\"fc-big\">" + esc(pct(resident.rate)) + "</p>" +
      "<p>" + esc(tf("forecast.resident_n", "{n} 位有效回答，{bad} 位无效。",
        { n: resident.n || 0, bad: resident.invalid || 0 })) + "</p>" +
      "</article>";
  }

  function renderImpact(run) {
    var box = $("fcImpact");
    if (!box) return;
    if (!run) {
      box.innerHTML = "";
      return;
    }
    var effects = (run.impact || {}).effects || [];
    if (!effects.length) {
      box.innerHTML = "<p>" + esc(t("forecast.no_effects", "没有可比较的状态读数（世界可能没有跑完）。")) + "</p>";
      return;
    }
    var replication = {
      replicated: t("forecast.repl_replicated", "各组同向，且区间不含 0"),
      consistent: t("forecast.repl_consistent", "各组同向"),
      mixed: t("forecast.repl_mixed", "各组方向不一"),
      single: t("forecast.repl_single", "只有一组")
    };
    var html = "<table class=\"rw-table\"><thead><tr><th>" + esc(t("forecast.metric", "指标")) +
      "</th><th>" + esc(t("forecast.change", "平均变化")) + "</th><th>95% CI</th><th>" +
      esc(t("forecast.pre_gap", "事件前差")) + "</th><th>" + esc(t("forecast.did", "DiD")) + "</th><th>" +
      esc(t("forecast.seed_groups", "组数")) + "</th><th>" + esc(t("forecast.replication", "复现")) + "</th><th>" +
      esc(t("forecast.n", "人数")) + "</th></tr></thead><tbody>";
    var unbalanced = false;
    effects.forEach(function (row) {
      if (row.balanced === false) unbalanced = true;
      html += "<tr><td>" + esc(row.metric_label || row.metric) + "</td><td>" + esc(num(row.mean)) + "</td><td>[" +
        esc(num(row.ci_low)) + ", " + esc(num(row.ci_high)) + "]</td><td>" +
        esc(num(row.pre_gap)) + "</td><td>" + esc(num(row.did)) + "</td><td>" +
        esc(row.seeds || 1) + "</td><td>" + esc(replication[row.verdict] || "—") + "</td><td>" +
        esc(row.n || 0) + "</td></tr>";
    });
    box.innerHTML = html + "</tbody></table>";
    if (unbalanced) {
      box.innerHTML += "<p class=\"fc-note\">" +
        esc(t("forecast.unbalanced_note", "两个世界在事件之前就已经不一样，DiD 才是更该看的那一列。")) +
        "</p>";
    }
  }

  function renderResidents(run) {
    var box = $("fcResidentTrack");
    if (!box) return;
    if (!run) {
      box.innerHTML = "";
      return;
    }
    var resident = run.resident || {};
    var forms = resident.forms || {};
    var responses = resident.responses || {};
    var words = (resident.labels || {}).response || {};
    var html = "";
    if (Object.keys(forms).length) {
      html += "<p>" + esc(t("forecast.forms", "具体形式：")) + esc(
        Object.keys(forms).map(function (name) { return name + "（" + forms[name] + "）"; }).join("、")) + "</p>";
    }
    if (Object.keys(responses).length) {
      html += "<p>" + esc(t("forecast.responses", "应对方式：")) + esc(
        Object.keys(responses).map(function (name) {
          return (words[name] || name) + "（" + responses[name] + "）";
        }).join("、")) + "</p>";
    }
    box.innerHTML = html || "<p>" + esc(t("forecast.no_residents", "没有可读的居民回答。")) + "</p>";
  }

  function renderRun(run) {
    state.run = run;
    renderVerdict(run);
    renderTracks(run);
    renderImpact(run);
    renderResidents(run);
    setUrl(run ? run.id : "");
  }

  function setProgress(text, mode) {
    var el = $("fcProgress");
    if (!el) return;
    el.textContent = text || "";
    el.classList.toggle("is-error", mode === "error");
  }

  function buildPayload() {
    var eventId = $("fcEvent") ? $("fcEvent").value : "";
    var payload = {
      city: $("fcCity") ? $("fcCity").value : "",
      horizon: $("fcHorizon") ? $("fcHorizon").value : "1w",
      seeds: Number(($("fcSeeds") || {}).value || 3),
      residents: Number(($("fcSample") || {}).value || 12),
      provider: $("fcProvider") ? $("fcProvider").value : "",
    };
    if (eventId === "custom") {
      payload.event = "";
      payload.custom_event = {
        name: $("fcCustomName") ? $("fcCustomName").value : "",
        description: $("fcCustomDescription") ? $("fcCustomDescription").value : "",
        origin: $("fcCustomOrigin") ? $("fcCustomOrigin").value : "exogenous",
        keywords: ($("fcCustomKeywords") ? $("fcCustomKeywords").value : "")
          .split(/[,，\s]+/)
          .filter(Boolean),
      };
    } else {
      payload.event = eventId;
    }
    return payload;
  }

  function pollJob(jobId) {
    api("GET", "/api/research/forecast/jobs/" + jobId)
      .then(function (record) {
        if (record.status === "done") {
          setProgress("");
          state.busy = false;
          var runId = (record.result || {}).run_id;
          return api("GET", "/api/research/forecast/" + runId).then(renderRun);
        }
        if (record.status === "failed" || record.status === "error") {
          setProgress(record.error || t("forecast.failed", "运行失败"), "error");
          state.busy = false;
          return null;
        }
        setProgress(record.message || t("forecast.running", "正在预测…"));
        state.jobTimer = setTimeout(function () { pollJob(jobId); }, JOB_POLL_MS);
        return null;
      })
      .catch(function (err) {
        setProgress(err.message, "error");
        state.busy = false;
      });
  }

  function start() {
    if (state.busy) return;
    state.busy = true;
    setProgress(t("forecast.starting", "正在提交…"));
    api("POST", "/api/research/forecast/run", buildPayload())
      .then(function (data) {
        setProgress(t("forecast.running", "正在预测…"));
        pollJob(data.job_id);
      })
      .catch(function (err) {
        setProgress(err.message, "error");
        state.busy = false;
      });
  }

  function fillOptions(el, items, valueOf, labelOf) {
    if (!el) return;
    el.innerHTML = items.map(function (item) {
      return "<option value=\"" + esc(valueOf(item)) + "\">" + esc(labelOf(item)) + "</option>";
    }).join("");
  }

  function load() {
    api("GET", "/api/research/forecast")
      .then(function (overview) {
        state.overview = overview;
        var limits = overview.limits || {};
        fillOptions($("fcCity"), overview.cities || [],
          function (item) { return item.slug === undefined ? item.id : item.slug; },
          function (item) { return item.name || item.slug || item.id; });
        fillOptions($("fcHorizon"), overview.horizons || [], function (item) { return item.key; },
          function (item) { return item.label; });
        fillOptions($("fcSeeds"), limits.seeds || [], function (item) { return item; },
          function (item) { return item; });
        fillOptions($("fcSample"), limits.residents || [], function (item) { return item; },
          function (item) { return item; });
        /* The registry hands back {name, type, model, is_default}, the
         * same shape every other panel's model picker reads. */
        fillOptions($("fcProvider"), overview.providers || [],
          function (item) { return item.name || item.id || ""; },
          function (item) {
            var label = item.name || item.id || "";
            if (item.model) label += " · " + item.model;
            if (item.is_default) label += " ★";
            return label;
          });
        if ($("fcSeeds")) $("fcSeeds").value = String(limits.default_seeds || 3);
        if ($("fcSample")) $("fcSample").value = String(limits.default_residents || 12);
        renderBank();
        renderEstimate();
        var wanted = queryParam("fc");
        if (!wanted && (overview.runs || []).length) {
          /* No run named in the URL: open the newest one, so the tab shows
             something the moment it is switched to. */
          wanted = overview.runs[0].id;
        }
        if (wanted) {
          return api("GET", "/api/research/forecast/" + wanted).then(renderRun).catch(function () { return null; });
        }
        return null;
      })
      .catch(function (err) {
        setProgress(err.message, "error");
      });
  }

  function boot() {
    var startButton = $("fcStart");
    if (startButton) startButton.addEventListener("click", start);
    var eventSelect = $("fcEvent");
    if (eventSelect) eventSelect.addEventListener("change", renderEventNote);
    ["fcHorizon", "fcSeeds", "fcSample"].forEach(function (id) {
      var el = $(id);
      if (el) el.addEventListener("change", renderEstimate);
    });
    load();
  }

  if (document.readyState === "complete" || document.readyState === "interactive") {
    setTimeout(boot, 0);
  } else {
    document.addEventListener("DOMContentLoaded", boot);
  }
})();
