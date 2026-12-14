
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
/* Research batches: model × city × independent run, using ordinary studies. */
(function (root) {
  "use strict";
  function esc(value) {
    return String(value == null ? "" : value).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }
  function t(key, fallback) {
    if (!root || typeof root.__ !== "function") return fallback;
    var found = root.__("research.batch_" + key);
    return found && found !== "research.batch_" + key ? found : fallback;
  }
  function counts(models, cities, repeats, conditions) { return { runs: models * cities * repeats, worlds: models * cities * repeats * conditions }; }
  function selection(previous, checked, current) {
    var old = new Set(previous);
    return Array.from(current).filter(function (id) { return !old.has(id) || checked.has(id); });
  }
  function num(value) { return value == null ? "—" : Number(value).toLocaleString(undefined, { maximumFractionDigits: 4 }); }
  function table(headers, rows) {
    return '<div class="rw-table-scroll"><table class="rw-table"><thead><tr>' + headers.map(function (h) { return "<th>" + esc(h) + "</th>"; }).join("") +
      "</tr></thead><tbody>" + rows.map(function (row) { return "<tr>" + row.map(function (v) { return "<td>" + esc(v) + "</td>"; }).join("") + "</tr>"; }).join("") + "</tbody></table></div>";
  }
  function comparisonHTML(data) {
    var c = data.counts || {};
    var html = '<div class="rb-summary">' + [
      [t("planned", "计划运行"), c.planned], [t("selected", "已选"), c.selected], [t("done", "已完成"), c.done],
      [t("failed", "失败 / 中断"), c.failed], [t("pending", "待完成"), c.pending],
    ].map(function (item) { return '<div><span>' + esc(item[0]) + "</span><strong>" + esc(item[1] == null ? 0 : item[1]) + "</strong></div>"; }).join("") + "</div>";
    if (root && root.GAWorldResultChecks) html += root.GAWorldResultChecks.render(data.result_checks);
    html += table([t("model", "模型"), t("city", "城市"), t("hypothesis", "假设"), t("version", "模式 / 版本"),
      t("valid", "有效运行"), t("effect", "平均差值"), t("sd", "标准差"), "95% CI", t("direction", "方向一致率")],
    (data.groups || []).map(function (g) { return [g.provider + " / " + g.model, g.city || t("current", "当前世界"), g.hypothesis,
      (g.mode || "") + " / " + num(g.epoch), g.n + " · " + g.unique_seeds + " " + t("seeds", "随机起点"), num(g.mean), num(g.sd),
      g.ci95 ? g.ci95.map(num).join(" ~ ") : "—", Math.round(100 * g.direction_rate) + "%"]; }));
    if (!(data.groups || []).length) html += '<p class="rw-hint">' + esc(t("no_results", "还没有可以纳入统计的完整运行。")) + "</p>";
    if ((data.contrasts || []).length) html += "<h4>" + esc(t("contrasts", "模型 / 城市差异（右侧减左侧）")) + "</h4>" + table(
      [t("dimension", "维度"), t("left", "左侧"), t("right", "右侧"), t("context", "比较范围"), t("hypothesis", "假设"), t("difference", "差值之差"), "95% CI"],
      data.contrasts.map(function (c) { return [c.kind, c.left, c.right, c.city || c.provider || "", c.hypothesis, num(c.difference), c.ci95 ? c.ci95.map(num).join(" ~ ") : "—"]; }));
    if (root && root.GAWorldResultChecks) (data.contrasts || []).forEach(function(c){html += root.GAWorldResultChecks.render(c.result_checks);});
    if ((data.runtime_metrics || []).length) html += "<h4>" + esc(t("reliability", "运行可靠性与实测请求")) + "</h4>" + table(
      [t("model", "模型"), t("city", "城市"), t("planned", "计划运行"), t("task_failure", "任务失败率"), t("requests", "实测请求"), t("request_failure", "请求失败率")],
      data.runtime_metrics.map(function (m) { return [m.provider, m.city || t("current", "当前世界"), m.planned,
        Math.round(100 * m.task_failure_rate) + "%", num(m.requests), m.request_failure_rate == null ? "—" : Math.round(100 * m.request_failure_rate) + "%"]; }));
    html += '<p class="rw-hint rb-note">' + esc(data.note || "") + "</p>";
    if ((data.issues || []).length) html += "<details><summary>" + esc(t("issues", "排除与缺失")) + " (" + data.issues.length + ")</summary><ul>" +
      data.issues.map(function (i) { return "<li>" + esc(i.cell_id + ": " + i.reason) + "</li>"; }).join("") + "</ul></details>";
    return html;
  }
  var exports = { counts: counts, selection: selection, comparisonHTML: comparisonHTML };
  if (typeof module !== "undefined") module.exports = exports;
  if (!root || !root.document) return;
  var document = root.document, prefix = "/api/research/batches";
  var source = null, context = null, current = null, selected = new Set(), known = [], request = 0, busy = false;
  var historyItems = null, contextFailed = false;
  function $(id) { return document.getElementById(id); }
  function api(method, path, body) {
    return fetch(path, { method: method, credentials: "same-origin", headers: { "Content-Type": "application/json" },
      body: method === "POST" ? JSON.stringify(body || {}) : undefined }).then(function (response) {
      return response.json().then(function (data) { if (!response.ok) throw new Error(data.error || response.statusText); return data; });
    });
  }
  function error(err) { $("rwBatchError").textContent = err ? err.message : ""; }
  function checked(name) { return Array.from(document.querySelectorAll('input[name="' + name + '"]:checked')).map(function (el) { return el.value; }); }
  function button(id, text, disabled, ghost) { return '<button type="button" class="btn tiny' + (ghost ? " ghost" : "") + '" id="' + id + '"' + (disabled || busy ? " disabled" : "") + ">" + esc(text) + "</button>"; }
  function preview() {
    if (!source || !$("rbRepeats")) return;
    var c = counts(checked("rbModel").length, checked("rbCity").length, Number($("rbRepeats").value), (source.protocol.conditions || []).length);
    var invalid = ["rbRepeats", "rbSample", "rbSeed"].some(function (id) { return !$(id).validity.valid; });
    var over = context.max_cells && c.runs > context.max_cells;
    $("rbCreate").disabled = busy || !c.runs || invalid || !!over;
    var hint = !c.runs ? t("choose_matrix", "请至少选择一个模型和一个城市。") :
      invalid ? t("invalid_numbers", "请检查重复次数、种子和居民数。") :
      over ? t("max_runs", "单批运行上限") + " " + context.max_cells : "";
    $("rbValidation").textContent = hint;
    $("rbPreview").textContent = c.runs + " " + t("runs", "次完整实验") + " · " + c.worlds + " " + t("worlds", "条件世界");
  }
  function renderForm() {
    var host = $("rwBatchForm");
    if (contextFailed) { host.textContent = t("form_error", "暂时无法读取模型和城市列表。"); return; }
    if (!context || !source) { host.innerHTML = gwHTML('<p class="rw-hint">' + esc(t("choose_study", "先打开一份研究协议，即可创建多模型、多城市和重复运行批次。")) + "</p>"); return; }
    var providers = (context.providers || []).filter(function (p) { return p.name; });
    host.innerHTML = gwHTML('<p class="rw-hint">' + esc(t("source", "来源研究") + ": " + source.title) + '</p><div class="rb-grid"><fieldset><legend>' + esc(t("models", "居民仿真模型（可多选）")) + '</legend><div class="rb-choices">' +
      providers.map(function (p, i) { return '<label><input type="checkbox" name="rbModel" value="' + esc(p.name) + '"' + ((source.protocol.sim_provider ? source.protocol.sim_provider === p.name : i === 0) ? " checked" : "") + ' /> <span>' + esc(p.label || p.name) + "</span></label>"; }).join("") +
      '</div></fieldset><fieldset><legend>' + esc(t("cities", "城市（可多选）")) + '</legend><div class="rb-choices"><label><input type="checkbox" name="rbCity" value="" checked /> <span>' + esc(t("current", "当前世界")) + "</span></label>" +
      (context.cities || []).map(function (c) { return '<label><input type="checkbox" name="rbCity" value="' + esc(c.slug) + '" /> <span>' + esc(c.display_name || c.name || c.slug) + "</span></label>"; }).join("") + '</div></fieldset></div><div class="rb-knobs">' +
      '<label class="rw-field"><span>' + esc(t("repeat", "重复")) + '</span><input id="rbRepeats" type="number" required min="1" max="' + esc(context.max_repeats || 100) + '" value="3" /></label>' +
      '<label class="rw-field"><span>' + esc(t("seed", "随机起点")) + '</span><input id="rbSeed" type="number" max="2147483548" required min="0" value="42" /></label>' +
      '<label class="rw-field"><span>' + esc(t("strategy", "随机起点策略")) + '</span><select id="rbStrategy"><option value="vary">' + esc(t("vary", "更换随机起点，检查结果是否稳定")) + '</option><option value="fixed">' + esc(t("fixed", "固定随机起点，观察模型回答的波动")) + '</option></select></label>' +
      '<label class="rw-field"><span>' + esc(t("sample", "每城居民数（0 = 全体）")) + '</span><input id="rbSample" type="number" required min="0" value="' + esc(((source.protocol.sample || {}).agent_ids || []).length) + '" /></label></div>' +
      '<div class="rw-row"><strong id="rbPreview" role="status"></strong>' + button("rbCreate", t("create", "生成批次与预算"), !providers.length, false) + '</div><p class="rw-warn" id="rbValidation" role="status"></p><p class="rw-hint">' + esc(t("create_hint", "创建批次时会确定城市和人口，此步骤不调用模型。批次中的每次实验都包含协议指定的全部对照组和实验组。")) + "</p>");
    host.querySelectorAll("input,select").forEach(function (el) { el.addEventListener("input", preview); });
    $("rbCreate").addEventListener("click", function () {
      if (busy) return;
      busy = true; this.disabled = true; error(null);
      var active = root.GAWorldResearchFlow.beginSelection();
      api("POST", prefix, { study_id: source.id, providers: checked("rbModel"), cities: checked("rbCity"),
        repeats: Number($("rbRepeats").value), seed: Number($("rbSeed").value), seed_strategy: $("rbStrategy").value,
        sample_size: Number($("rbSample").value) }).then(function (batch) { if (active()) return openBatch(batch.id, active); })
        .then(history).catch(error).finally(function () { busy = false; preview(); renderViewer(); });
    });
    preview();
  }
  function saveFile(filename, data, mime) {
    var url = URL.createObjectURL(new Blob([data], { type: mime })), link = document.createElement("a");
    link.href = gwURL(url); link.download = filename; document.body.appendChild(link); link.click(); link.remove(); setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }
  function download(kind) {
    if (!current) return;
    if (kind === "json") { saveFile(current.id + ".json", JSON.stringify(current, null, 2), "application/json"); return; }
    api("GET", prefix + "/" + current.id + "/" + kind).then(function (data) {
      if (kind === "export") { var raw = atob(data.data), bytes = new Uint8Array(raw.length); for (var i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i); saveFile(data.filename, bytes, data.mime); }
      else saveFile(data.filename, data.markdown, "text/markdown;charset=utf-8");
    }).catch(error);
  }
  function action(name, payload) {
    if (busy || !current) return;
    busy = true; error(null); renderViewer();
    var id = current.id;
    api("POST", prefix + "/" + id + "/" + name, payload || {}).then(function () {
      if (root.GAWorldResearchFlow.isBatch(id)) return openBatch(id);
    })
      .then(history).catch(error).finally(function () { busy = false; renderViewer(); });
  }
  function renderViewer() {
    var host = $("rwBatchViewer");
    if (!current) { host.innerHTML = gwHTML(""); return; }
    var live = ["running", "paused", "stopping"].includes(current.status), c = current.preflight || {}, timing = current.timing || {};
    var pending = current.cells.some(function (c) { return ["pending", "cancelled", "queued"].includes(c.status); });
    var failed = current.cells.some(function (c) { return ["failed", "interrupted", "stopped"].includes(c.status); });
    var active = document.activeElement, focused = host.contains(active) ? (active.id || active.getAttribute("data-cell")) : null;
    var oldScroll = host.querySelector(".rb-tasks"), scrollLeft = oldScroll ? oldScroll.scrollLeft : 0;
    host.innerHTML = gwHTML('<div class="rb-batch-head"><div><span class="rw-badge">' + esc(root.GAWorldResearchHistory.statusLabel(current.status)) + '</span><h4>' + esc(current.title) + '</h4><p class="rw-hint">' + esc(current.id) + '</p></div><div class="rw-actions">' +
      (live ? button("rbPause", current.status === "paused" ? t("resume", "继续") : t("pause", "暂停"), current.status === "stopping", true) + button("rbStop", t("stop", "停止"), current.status === "stopping", true) :
        button("rbRun", current.status === "draft" ? t("approve", "批准并运行批次") : t("continue", "继续剩余任务"), !c.ok || !pending, false) + (failed ? button("rbRetry", t("retry", "重试失败任务"), !c.ok, true) : "")) +
      button("rbPython", t("python", "下载 Python 实验包"), false, true) + button("rbReport", t("report", "下载报告"), false, true) + button("rbJSON", "JSON", false, true) + '</div></div>' +
      '<p class="rw-hint">' + esc(t("budget", "预计调用") + ": " + num(c.estimated_calls) + " / " + num(c.limit) + " · " + t("worlds", "条件世界") + ": " + num(c.worlds)) + '</p>' +
      (c.errors || []).map(function (e) { return '<p class="rw-warn">' + esc(e) + "</p>"; }).join("") +
      (c.warnings || []).map(function (e) { return '<p class="rw-hint rw-warn">' + esc(e) + "</p>"; }).join("") +
      ((current.protocol.execution_mode === "daily_brief" || current.protocol.purpose === "exploratory") ? '<p class="rw-hint rw-warn">' + esc(t("exploratory", "多次结果一致说明本次模拟较稳定。要验证假设或推断现实效果，还需要独立证据。")) + "</p>" : "") +
      '<progress class="rb-progress" max="1" value="' + Number(current.progress || 0) + '"></progress><p class="rw-hint">' +
      esc(t("progress", "进度") + ": " + Math.round(100 * (current.progress || 0)) + "% · " + t("active_time", "运行秒数") + ": " + num(timing.elapsed_seconds) + " · " + t("eta", "预计剩余秒数") + ": " + num(timing.remaining_seconds)) + '</p>' +
      '<div class="rb-tasks rw-table-scroll"><table class="rw-table"><thead><tr><th><input id="rbSelectAll" type="checkbox" aria-label="' + esc(t("select_all", "选择全部运行")) + '"' + (selected.size === current.cells.length ? " checked" : "") + ' /></th>' +
      [t("model", "模型"), t("city", "城市"), t("repeat", "重复"), t("seed", "随机起点"), t("status", "状态 / 实测调用"), t("record", "运行记录")].map(function (h) { return "<th>" + esc(h) + "</th>"; }).join("") + "</tr></thead><tbody>" +
      current.cells.map(function (cell) { var stats = (cell.result || {}).telemetry || (cell.run_status || {}).telemetry || {}; return '<tr><td><input type="checkbox" data-cell="' + esc(cell.id) + '" aria-label="' + esc(cell.id) + '"' + (selected.has(cell.id) ? " checked" : "") + ' /></td><td>' + esc(cell.provider) + '</td><td>' + esc(cell.city || t("current", "当前世界")) + '</td><td>' + cell.repeat + '</td><td>' + cell.seed + '</td><td title="' + esc(cell.error || "") + '">' + esc(cell.status) + " · " + num(stats.requests) + '</td><td>' +
        (cell.study_id ? '<button class="btn tiny ghost" data-study="' + esc(cell.study_id) + '">' + esc(t("logs", "查看结果与日志")) + "</button>" : "—") + "</td></tr>"; }).join("") + '</tbody></table></div><h4>' + esc(t("comparison", "所选运行的比较")) + '</h4><div id="rbComparison">' + comparisonHTML(current.comparison || {}) + "</div>");
    var bind = function (id, fn) { if ($(id)) $(id).addEventListener("click", fn); };
    bind("rbRun", function () { action("run"); }); bind("rbRetry", function () { action("run", { retry_failed: true }); });
    bind("rbPause", function () { action(current.status === "paused" ? "resume" : "pause"); }); bind("rbStop", function () { action("stop"); });
    bind("rbPython", function () { download("export"); }); bind("rbReport", function () { download("report"); }); bind("rbJSON", function () { download("json"); });
    host.querySelectorAll("[data-study]").forEach(function (el) { el.addEventListener("click", function () { document.dispatchEvent(new CustomEvent("research-open-study", { detail: el.getAttribute("data-study") })); }); });
    host.querySelectorAll("[data-cell]").forEach(function (el) { el.addEventListener("change", function () { if (el.checked) selected.add(el.getAttribute("data-cell")); else selected.delete(el.getAttribute("data-cell")); updateComparison(); }); });
    $("rbSelectAll").indeterminate = selected.size > 0 && selected.size < current.cells.length;
    $("rbSelectAll").addEventListener("change", function () { selected = new Set(this.checked ? current.cells.map(function (c) { return c.id; }) : []); renderViewer(); updateComparison(); });
    host.querySelector(".rb-tasks").scrollLeft = scrollLeft;
    if (focused) { var target = $(focused) || host.querySelector('[data-cell="' + focused + '"]'); if (target) target.focus({ preventScroll: true }); }
  }
  function updateComparison() {
    if (!current) return Promise.resolve();
    if ($("rbSelectAll")) {
      $("rbSelectAll").checked = selected.size === current.cells.length;
      $("rbSelectAll").indeterminate = selected.size > 0 && selected.size < current.cells.length;
    }
    var id = current.id, ids = Array.from(selected), signature = ids.join(",");
    return api("POST", prefix + "/" + id + "/compare", { cells: ids }).then(function (data) {
      if (current && current.id === id && Array.from(selected).join(",") === signature) { current.comparison = data; $("rbComparison").innerHTML = gwHTML(comparisonHTML(data)); }
    }).catch(error);
  }
  function openBatch(id, active) {
    // Background polls must not cancel a history selection on a slow connection.
    var token = active ? ++request : request;
    return api("GET", prefix + "/" + encodeURIComponent(id)).then(function (data) {
      if (token !== request || (active ? !active() : !root.GAWorldResearchFlow.isBatch(id))) return;
      if (!data || data.id !== id || !Array.isArray(data.cells)) throw new Error(t("missing", "无法读取实验批次。"));
      if (!current || current.id !== id) { known = []; selected.clear(); }
      var ids = data.cells.map(function (c) { return c.id; });
      selected = new Set(selection(known, selected, new Set(ids))); known = ids; current = data;
      error(null);
      renderViewer();
      if (active) {
        $("rwBatchForm").hidden = true;
        root.GAWorldResearchFlow.openBatch(id, data.source_study_id);
      }
      if (selected.size !== ids.length) return updateComparison();
    });
  }
  function chooseBatch(id) {
    var active = root.GAWorldResearchFlow.beginSelection();
    return openBatch(id, active).catch(function (err) {
      if (active()) root.GAWorldResearchFlow.error(err);
    });
  }
  function history() {
    var group = $("rwBatches").closest("[data-history-group]");
    return api("GET", prefix).then(function (data) {
      delete group.dataset.failed;
      historyItems = data.batches || [];
      renderBatchHistory();
    }).catch(function () {
      group.dataset.failed = "true";
      root.GAWorldResearchHistory.feedback();
    });
  }
  function renderBatchHistory() {
    if (!historyItems) return;
    var host = $("rwBatches"), finder = root.GAWorldResearchHistory;
    var items = finder.filter(host, historyItems, function (batch) { return batch.status; });
    host.innerHTML = gwHTML(items.map(function (b) {
      var matrix = b.matrix;
      var active = root.GAWorldResearchFlow.isBatch(b.id);
      return '<button type="button" class="rb-history' + (active ? ' is-active' : '') + '" data-batch="' + esc(b.id) + '"><strong>' + esc(b.title || b.id) + '</strong>' +
        (b.title ? '<span class="rw-hist-id">' + esc(b.id) + '</span>' : '') +
        '<span>' + esc(finder.statusLabel(b.status) + " · " + matrix.providers.length + " × " + matrix.cities.length + " × " + matrix.repeats) + "</span></button>";
    }).join("") || '<p class="rw-hint">' + esc(t("empty", "还没有实验批次。")) + "</p>");
    host.querySelectorAll("[data-batch]").forEach(function (el) {
      el.addEventListener("click", function () { chooseBatch(el.dataset.batch); });
    });
  }
  function init() {
    if (!$("rwBatchPanel")) return;
    document.addEventListener("research-study-selected", function (event) { var changed = !source || !event.detail || source.id !== event.detail.id; source = event.detail; if (changed) renderForm(); });
    document.addEventListener("research-batch-open", function () {
      root.GAWorldResearchFlow.beginSelection();
      ++request;
      current = null;
      error(null);
      renderViewer();
      $("rwBatchForm").hidden = false;
      root.GAWorldResearchFlow.openBatch("", source && source.id);
    });
    document.addEventListener("research-history-filter", renderBatchHistory);
    document.addEventListener("locale-changed", function () {
      var fields = Array.from($("rwBatchForm").querySelectorAll("input,select"));
      renderForm();
      var next = $("rwBatchForm").querySelectorAll("input,select");
      fields.forEach(function (field, i) {
        if (!next[i]) return;
        if (field.type === "checkbox") next[i].checked = field.checked;
        else next[i].value = field.value;
      });
      preview();
      renderViewer();
      renderBatchHistory();
    });
    api("GET", prefix + "/context").then(function (data) { context = data; renderForm(); }).catch(function () { contextFailed = true; renderForm(); });
    history();
    var query = new URLSearchParams(location.search);
    if (query.get("batch_id") && !query.has("study_id") && !query.has("plan_id")) chooseBatch(query.get("batch_id"));
    setInterval(function () { if (document.hidden || busy) return; if (current && root.GAWorldResearchFlow.isBatch(current.id) && ["running", "paused", "stopping"].includes(current.status)) openBatch(current.id).catch(error); }, 2000);
    setInterval(function () { if (!document.hidden && !busy) history().catch(error); }, 15000);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})(typeof window === "undefined" ? null : window);
