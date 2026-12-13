
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
(function () {
  "use strict";
  var base = "/api/research/organization-intelligence";
  var state = { record: null, studies: [], timer: null, offset: 0, log: "", busy: false, loading: false };
  var labels = { draft: "设置已保存，尚未开始", running: "正在运行", stopping: "正在停止", stopped: "已停止", completed: "已完成", failed: "未完成，已有回答已保存", interrupted: "已中断", rate_limited: "等待配额恢复，已有回答已保存" };
  function $(id) { return document.getElementById(id); }
  function esc(value) { return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) { return {"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[c]; }); }
  function seconds(value) { return value == null ? "待估计" : Math.round(value) + " 秒"; }
  async function api(path, body) {
    var response = await fetch(base + path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    var data = await response.json();
    if (!response.ok) throw new Error(data.error || "HTTP " + response.status);
    return data;
  }
  function fail(error) { $("oiError").textContent = error.message || String(error); }
  function download(name, text, type) {
    var url = URL.createObjectURL(new Blob([text], { type: type || "text/plain;charset=utf-8" }));
    var a = document.createElement("a"); a.href = gwURL(url); a.download = name; a.click();
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }
  function results(record) {
    var analysis = record.analysis;
    if (!analysis || !analysis.complete) { $("oiResults").textContent = "等各组都完成后再比较成绩。当前的部分结果不用于判断组织收益。"; return; }
    var html = '<p class="oi-note">' + esc(analysis.inference) + '</p><table><thead><tr><th>要比较的情况</th><th>平均成绩差</th></tr></thead><tbody>';
    analysis.contrasts.forEach(function (c) { html += "<tr><td>" + esc(c.label) + "</td><td>" + (c.mean > 0 ? "+" : "") + Number(c.mean).toFixed(3) + "</td></tr>"; });
    $("oiResults").innerHTML = gwHTML(html + "</tbody></table>");
  }
  function render(record) {
    state.record = record;
    state.studies = state.studies.map(function (r) { return r.id === record.id ? record : r; });
    renderList();
    var p = record.protocol, t = record.telemetry || {}, live = ["running", "stopping"].includes(record.status);
    var proxyLost = record.status === "failed" && /^ProxyError:/.test(record.error || "");
    $("oiStudy").hidden = false;
    $("oiStatus").textContent = proxyLost ? "代理连接中断 · 断点已保存" : labels[record.display_status || record.status] || record.status;
    $("oiIdentity").textContent = record.id + " · " + p.model.name + " / " + p.model.model + " · " + p.repeats + " 组 · " + (p.city || "当前世界");
    $("oiProgress").value = record.progress || 0;
    var current = record.current;
    $("oiMetrics").textContent = "已收到的回答 " + record.calls_completed + " / " + p.budget.requests + " · 已开始请求 " + (record.calls_started || 0) +
      "\n网络请求 " + (t.http_attempts || 0) + " · 请求失败 " + (t.http_failures || 0) + " · 改用备用模型 " + (t.requests_fell_back || 0) +
      "\n实际运行 " + seconds(record.elapsed_seconds || 0) + " · 总耗时 " + seconds(record.wall_seconds || 0) + " · 暂停 " + seconds(record.paused_seconds || 0) + " · 预计剩余 " + (live ? seconds(record.remaining_seconds) : "—") +
      "\n输入 " + (record.input_chars || 0) + " 字符 · 输出 " + (record.output_chars || 0) + " 字符（非 token 用量）" +
      (current ? "\n当前：第 " + (current.block + 1) + " 组 · " + (p.arms[current.arm] || (current.arm === "organized" ? "组织协作" : current.arm)) + " · " + ({train: "训练", test: "测试", archive: "归纳档案"}[current.phase] || current.phase) : "") +
      (p.runtime_policy ? "\n有效回答 " + (record.valid_responses || 0) + " · 沿用已有回答 " + (record.replayed_responses || 0) + " · 本地修复回答格式 " + (record.format_repairs || 0) : "") +
      (record.waiting_for_slot ? "\n等待下一请求时段（计入等待时间）" : "");
    var info = record.rate_limit, provenance = p.recovery;
    $("oiNotice").textContent = info ? info.message + " 最早可重试：" + new Date(info.retry_at * 1000).toLocaleString() + "。" + info.hint :
      (proxyLost ? "请求经代理连接模型服务时中断。请检查代理服务和网络连接。恢复稳定后，点击「准备接着运行」保存断点设置，再点击「开始大模型实验」。会继续使用已完成的回答，具体错误保留在下方。" :
      (record.error ? "实验未能完成。已保存本次记录和收到的回答，具体错误见下方。" :
      (provenance ? "恢复来源 " + provenance.source_id + "；将复用 " + provenance.responses + " 份已校验回答，启动后只请求后续步骤。这是原研究的延续。" : "")));
    $("oiDiagnosticDetails").hidden = !record.error;
    $("oiDiagnostic").textContent = record.error || "";
    $("oiRecover").hidden = !record.can_recover;
    $("oiRecover").disabled = state.busy;
    $("oiRun").hidden = record.status !== "draft";
    $("oiRun").disabled = state.busy;
    $("oiStop").hidden = !live;
    $("oiStop").disabled = state.busy || record.status === "stopping";
    $("oiProtocol").textContent = JSON.stringify(p, null, 2);
    results(record);
    clearTimeout(state.timer);
    if (live) state.timer = setTimeout(function () { open(record.id, false).catch(fail); }, 2000);
  }
  async function logs() {
    if (!state.record || !$("oiLogDetails").open) return;
    var identifier = state.record.id;
    var data = await api("/" + identifier + "/logs?offset=" + state.offset);
    if (!state.record || identifier !== state.record.id) return;
    state.offset = data.next_offset || state.offset;
    state.log = (state.log + (data.text || "")).slice(-60000);
    $("oiLogs").textContent = state.log || "尚未发起请求。";
  }
  async function open(identifier, updateUrl) {
    if (state.loading) return;
    state.loading = true;
    try {
      var record = await api("/" + identifier);
      if (!state.record || state.record.id !== identifier) { state.offset = 0; state.log = ""; $("oiLogs").textContent = ""; }
      render(record);
      if (updateUrl) {
        if (globalThis.GAWorldResearchLinks) globalThis.GAWorldResearchLinks.update({oi: identifier});
        else {
          var url = new URL(location.href);
          url.searchParams.set("oi", identifier);
          url.searchParams.set("tab", "organization-intelligence");
          history.replaceState(null, "", gwURL(url));
        }
      }
      await logs();
    } finally { state.loading = false; }
  }
  async function refresh() {
    var data = await api("");
    state.studies = data.studies;
    renderList();
  }
  function renderList() {
    $("oiStudies").innerHTML = gwHTML(state.studies.length ? state.studies.map(function (r) { return '<button type="button" class="oi-record" data-oi="' + esc(r.id) + '" aria-current="' + Boolean(state.record && state.record.id === r.id) + '">' + esc(labels[r.display_status || r.status] || r.status) + " · " + (r.calls_completed || 0) + " 次响应<br>" + esc(r.id) + '</button>'; }).join("") : '<p class="oi-note">还没有记录，先保存实验设置。</p>');
  }
  async function action(fn) {
    if (state.busy) return;
    state.busy = true; $("oiError").textContent = "";
    if (state.record) render(state.record);
    try { await fn(); await refresh(); } catch (error) { fail(error); }
    finally { state.busy = false; if (state.record) render(state.record); }
  }
  function init() {
    if (!$("oiStudies")) return;
    $("oiRun").addEventListener("click", function () { action(async function () { await api("/" + state.record.id + "/run", {}); await open(state.record.id, false); }); });
    $("oiStop").addEventListener("click", function () { action(async function () { var id = state.record.id; await api("/" + id + "/stop", {}); await open(id, false); }); });
    $("oiRecover").addEventListener("click", function () { action(async function () { var recovered = await api("/" + state.record.id + "/recover", {}); await open(recovered.id, true); }); });
    $("oiExport").addEventListener("click", function () { action(async function () { var data = await api("/" + state.record.id + "/export"); download(data.filename, data.markdown); }); });
    $("oiProtocolDownload").addEventListener("click", function () { if (state.record) download(state.record.id + "-protocol.json", JSON.stringify(state.record.protocol, null, 2), "application/json"); });
    $("oiAuditDownload").addEventListener("click", function () { action(async function () {
      var identifier = state.record.id, offset = 0, size = null, chunks = [];
      do {
        var chunk = await api("/" + identifier + "/logs?offset=" + offset);
        if (size === null) size = chunk.size || 0;
        chunks.push(chunk.text || "");
        if (chunk.next_offset <= offset) break;
        offset = chunk.next_offset;
      } while (offset < size);
      download(identifier + "-events.jsonl", chunks.join(""), "application/x-ndjson");
    }); });
    $("oiStudies").addEventListener("click", function (event) { var button = event.target.closest("[data-oi]"); if (button) open(button.dataset.oi, true).catch(fail); });
    $("oiLogDetails").addEventListener("toggle", function () { logs().catch(fail); });
    refresh().then(function () { var identifier = new URLSearchParams(location.search).get("oi"); if (identifier) return open(identifier, false); }).catch(fail);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
}());
