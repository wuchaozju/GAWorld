var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
/* 按群体生成 — 用一句描述（职业、年龄、地区……）换一批居民。
 *
 * 面板分三步，步骤之间刻意不自动前进：
 *
 * - 检索只写归档（<世界>/cohorts/<id>/），不碰仿真用的种子文件。分布里每个维度
 *   都带着「依据」标签：有证据 / 模型估计 / 操作者填写 / 无证据，来源链接不折叠。
 *   一个看起来笃定的分布可能只来自两条搜索摘要，这件事必须一眼可见。
 * - 复核之后才谈生成。操作者可以改任何占比；改了就是「操作者填写」，不再冒充
 *   证据，也不冒充模型的估计。
 * - 生成会真的往当前世界追加居民，所以先给「预览」：同一个种子、同一套抽样，
 *   不写盘。预览里看到的人就是按下生成后会出现的人。
 *
 * 与工作台之间只有一个接口：生成完成后派发 `cohort:generated` 事件，
 * studio.js 据此重载居民列表。
 */
(function () {
  "use strict";

  var POLL_MS = 1500;

  var DIM_LABELS = {
    gender: "性别", age: "年龄", education: "学历", student_status: "在读阶段",
    hukou: "户籍", marital: "婚姻状况", job: "岗位", income_monthly: "月收入",
    work_hours: "工作时长", residence: "居住地",
  };
  var STATE_LABELS = {
    emotion: "情绪", stress: "压力", econ_security: "经济安全感", city_identity: "城市认同",
    policy_sensitivity: "政策敏感度", platform_dependence: "平台依赖", risk_preference: "风险偏好",
    voice_propensity: "发声倾向", mobility_intent: "流动意愿",
  };
  var NARRATIVE_LABELS = {
    personality: "性格与情绪", voice: "说话方式", daily_life: "日常作息",
    values: "价值观", concerns: "最在意的事", social_context: "社交圈",
  };
  var BASIS_CHIP = {
    evidence: ["ok", "有证据"],
    model_estimate: ["warn", "模型估计"],
    operator: ["warn", "操作者填写"],
    missing: ["bad", "无证据"],
  };

  var state = {
    open: false,
    stage: "form", // form | review | done
    job: null,
    poll: null,
    cohort: null,
    archive: [],
    schema: null,
    draft: null, // only the fields the operator touched
    preview: null,
    result: null,
    size: 20,
    seed: 42,
    enrich: false,
    busy: false,
    message: "",
    tone: "",
  };

  function t(key, fallback) {
    if (typeof window.__ !== "function") return fallback;
    var value = window.__("coh." + key);
    return value && value !== "coh." + key ? value : fallback;
  }

  function esc(text) {
    return String(text == null ? "" : text)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  async function api(path, options) {
    var res = await fetch(path, Object.assign(
      { cache: "no-store", headers: { "Content-Type": "application/json" } },
      options || {}
    ));
    var payload = await res.json().catch(function () { return {}; });
    /* Only the HTTP status decides, never `payload.error`: a job record
     * legitimately carries an `error` field and arrives with 200. */
    if (!res.ok) throw new Error(errorText(payload) || ("HTTP " + res.status));
    return payload;
  }

  function errorText(payload) {
    var raw = (payload || {}).error;
    if (!raw) return "";
    if (typeof raw === "string") return raw;
    return String(raw.detail || raw.type || JSON.stringify(raw));
  }

  function say(message, tone) {
    state.message = message || "";
    state.tone = tone || "";
    paintMessage();
  }

  function emptyDraft() {
    return { dimensions: {}, state_means: {}, narrative: {} };
  }

  function setCohort(cohort, schema) {
    state.cohort = cohort;
    state.schema = schema || state.schema;
    state.draft = emptyDraft();
    state.preview = null;
    state.result = null;
    state.stage = "review";
  }

  // ------------------------------------------------------------------ modal

  function open() {
    if (state.open) return;
    state.open = true;
    state.stage = "form";
    state.cohort = null;
    state.draft = emptyDraft();
    state.preview = null;
    state.result = null;
    var box = document.createElement("div");
    box.className = "pd-modal";
    box.id = "cohModal";
    box.addEventListener("click", onBoxClick);
    box.addEventListener("input", onInput);
    box.addEventListener("change", onChange);
    document.body.appendChild(box);
    document.addEventListener("keydown", onKey);
    render();
    loadArchive();
  }

  function close() {
    stopPolling();
    state.open = false;
    state.job = null;
    document.removeEventListener("keydown", onKey);
    var box = document.getElementById("cohModal");
    if (box) box.remove();
  }

  function onKey(ev) { if (ev.key === "Escape") close(); }

  function render() {
    var box = document.getElementById("cohModal");
    if (!box) return;
    var body = state.stage === "review" ? reviewBody()
      : state.stage === "done" ? doneBody()
      : formBody();
    box.innerHTML = gwHTML(
      '<div class="pd-box coh-box" role="dialog" aria-modal="true" aria-label="' + esc(t("title", "按群体生成")) + '">' +
        '<div class="pd-head-bar">' +
          "<h3>" + esc(t("title", "按群体生成")) + "</h3>" +
          '<button type="button" class="mini-btn" id="cohClose" aria-label="' + esc(t("close", "关闭")) + '">✕</button>' +
        "</div>" +
        '<p class="pd-note">' + esc(t("note",
          "用一句话描述一个群体（职业、年龄段、地区……），系统会检索公开资料、读取正文，" +
          "把这个群体的特征分布整理成可复核的表格，再按分布批量生成居民。" +
          "每个维度都标着依据：无证据的维度不会编，会明确留空并告诉你将用什么默认值。")) + "</p>" +
        '<div id="cohProgress"></div>' +
        '<p id="cohMsg" class="pd-msg"></p>' +
        '<div class="pd-body">' +
          '<div class="pd-result">' + body + "</div>" +
          '<aside class="pd-side"><h4>' + esc(t("archive", "已检索的群体")) + "</h4>" + archiveList() + "</aside>" +
        "</div>" +
      "</div>");
    paintProgress();
    paintMessage();
    bind();
  }

  function paintProgress() {
    var slot = document.getElementById("cohProgress");
    if (!slot) return;
    if (!state.job) { slot.innerHTML = ""; return; }
    var pct = Math.round(Math.max(0, Math.min(1, state.job.progress || 0)) * 100);
    var failed = state.job.status === "error";
    slot.innerHTML = gwHTML(
      '<div class="pd-progress ' + (failed ? "bad" : "") + '">' +
        '<div class="pd-bar"><span style="width:' + pct + '%"></span></div>' +
        "<span>" + esc(state.job.message || "") + "</span></div>");
  }

  function paintMessage() {
    var slot = document.getElementById("cohMsg");
    if (!slot) return;
    slot.className = "pd-msg " + esc(state.tone || "");
    slot.textContent = state.message || "";
  }

  // ------------------------------------------------------------------ form

  function formBody() {
    return (
      '<div class="pd-form coh-form">' +
        '<label class="coh-field"><span>' + esc(t("desc", "群体描述")) + "</span>" +
          '<input id="cohDesc" type="text" placeholder="' + esc(t("desc_ph", "如：杭州的外卖员 / 18-22 岁的在校大学生")) + '"></label>' +
        '<label class="coh-field"><span>' + esc(t("group", "群体标签（可选）")) + "</span>" +
          '<input id="cohGroup" type="text" placeholder="' + esc(t("group_ph", "如：外卖员")) + '"></label>' +
        '<label class="coh-field"><span>' + esc(t("region", "地区（可选）")) + "</span>" +
          '<input id="cohRegion" type="text" placeholder="' + esc(t("region_ph", "如：杭州")) + '"></label>' +
        '<button type="button" class="button primary" id="cohStart">' + esc(t("start", "检索分布")) + "</button>" +
      "</div>" +
      '<p class="pd-empty">' + esc(t("empty", "检索完成后，分布会显示在这里供你复核。")) + "</p>"
    );
  }

  // ------------------------------------------------------------------ review

  function dimensionOf(key) {
    return (state.cohort.dimensions || {})[key] || { key: key, shares: {}, basis: "missing" };
  }

  function sharesOf(key) {
    var draft = state.draft.dimensions[key];
    if (draft && draft.shares) return draft.shares;
    return dimensionOf(key).shares || {};
  }

  function basisOf(key) {
    var draft = state.draft.dimensions[key];
    var stored = dimensionOf(key).basis || "missing";
    if (draft && draft.shares && Object.keys(draft.shares).length) {
      // A touched dimension is the operator's, whatever the stored label says.
      return "operator";
    }
    return stored;
  }

  function chip(basis) {
    var spec = BASIS_CHIP[basis] || BASIS_CHIP.missing;
    return '<span class="pd-chip ' + spec[0] + '">' + esc(t("basis_" + basis, spec[1])) + "</span>";
  }

  function shareRows(key) {
    var kind = ((state.schema || {}).dimensions || {})[key] || {};
    var rows = "";
    var shares = sharesOf(key);
    Object.keys(shares).forEach(function (label) {
      var pct = Math.round((Number(shares[label]) || 0) * 1000) / 10;
      rows += "<tr>" +
        '<td><input class="coh-label" data-key="' + esc(key) + '" data-label="' + esc(label) + '" value="' +
          esc(label) + '"' + (kind.kind === "categorical" ? " readonly" : "") + "></td>" +
        '<td><input class="coh-share" type="number" min="0" max="100" step="1" data-key="' + esc(key) +
          '" data-label="' + esc(label) + '" value="' + esc(pct) + '"></td>' +
        '<td><button type="button" class="mini-btn coh-del" data-key="' + esc(key) + '" data-label="' +
          esc(label) + '" aria-label="' + esc(t("remove", "删除")) + '">✕</button></td>' +
        "</tr>";
    });
    return rows;
  }

  function addControl(key) {
    var meta = ((state.schema || {}).dimensions || {})[key] || {};
    if (meta.kind === "categorical" && (meta.vocabulary || []).length) {
      var taken = sharesOf(key);
      var options = (meta.vocabulary || []).filter(function (label) { return !(label in taken); });
      if (!options.length) return "";
      return '<div class="coh-add"><select class="coh-new-label" data-key="' + esc(key) + '">' +
        options.map(function (label) { return '<option value="' + esc(label) + '">' + esc(label) + "</option>"; }).join("") +
        '</select><button type="button" class="mini-btn coh-add-btn" data-key="' + esc(key) + '">＋</button></div>';
    }
    return '<div class="coh-add"><input class="coh-new-label" data-key="' + esc(key) + '" placeholder="' +
      esc(t("new_label", "新增类别，如 25-34 或 5000-8000元")) +
      '"><button type="button" class="mini-btn coh-add-btn" data-key="' + esc(key) + '">＋</button></div>';
  }

  function dimensionCard(key) {
    var dim = dimensionOf(key);
    var basis = basisOf(key);
    var fallback = ((state.schema || {}).fallbacks || {})[key];
    var sources = (dim.sources || []).map(function (url) {
      return '<li><a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + esc(url) + "</a></li>";
    }).join("");
    var fallbackNote = (!Object.keys(sharesOf(key)).length && fallback)
      ? '<p class="pd-warn">' + esc(t("fallback", "无证据，将使用默认值：")) +
        esc(Object.keys(fallback).map(function (label) {
          return label + " " + Math.round(fallback[label] * 100) + "%";
        }).join(" / ")) + "</p>"
      : "";
    var dropped = (dim.dropped || []).length
      ? '<p class="pd-evi">' + esc(t("dropped", "未采用的标签：")) + esc(dim.dropped.join("、")) + "</p>"
      : "";
    return (
      '<div class="pd-card coh-dim" data-key="' + esc(key) + '">' +
        '<div class="coh-dim-head"><h4>' + esc(DIM_LABELS[key] || key) +
          ' <span class="coh-key">' + esc(key) + "</span></h4>" + chip(basis) + "</div>" +
        (dim.evidence ? '<p class="pd-evi">' + esc(dim.evidence) + "</p>" : "") +
        (sources ? '<ul class="pd-sources coh-sources">' + sources + "</ul>" : "") +
        '<table class="pd-table coh-shares"><thead><tr><th>' + esc(t("category", "类别")) + "</th><th>" +
          esc(t("share", "占比 %")) + "</th><th></th></tr></thead><tbody>" + shareRows(key) + "</tbody></table>" +
        addControl(key) + fallbackNote + dropped +
      "</div>"
    );
  }

  function stateCard() {
    var means = state.draft.state_means;
    var stored = (state.cohort.state_means || {});
    var touched = Object.keys(means).length > 0;
    var rows = Object.keys(STATE_LABELS).map(function (key) {
      var value = touched && key in means ? means[key] : stored[key];
      return "<tr><td>" + esc(STATE_LABELS[key]) + ' <span class="coh-key">' + esc(key) + "</span></td>" +
        '<td><input class="coh-mean" type="number" min="0" max="1" step="0.01" data-key="' + esc(key) + '" value="' +
        esc(value == null ? "" : value) + '" placeholder="' + esc(t("neutral", "0.5 中性")) + '"></td></tr>';
    }).join("");
    return (
      '<div class="pd-card coh-state">' +
        '<div class="coh-dim-head"><h4>' + esc(t("state", "状态变量均值（0-1）")) + "</h4>" +
          chip(touched ? "operator" : (state.cohort.state_basis || "missing")) + "</div>" +
        (state.cohort.state_evidence ? '<p class="pd-evi">' + esc(state.cohort.state_evidence) + "</p>" : "") +
        '<table class="pd-table"><tbody>' + rows + "</tbody></table>" +
        '<p class="pd-evi">' + esc(t("state_sd", "个体离散度（标准差）：")) +
          '<input class="coh-sd" type="number" min="0" max="0.3" step="0.01" value="' +
          esc(state.cohort.state_sd == null ? 0.12 : state.cohort.state_sd) + '"></p>' +
      "</div>"
    );
  }

  function narrativeCard() {
    var pools = state.cohort.narrative || {};
    var blocks = Object.keys(NARRATIVE_LABELS).map(function (key) {
      var lines = (state.draft.narrative[key] || pools[key] || []).join("\n");
      return '<label class="coh-field"><span>' + esc(NARRATIVE_LABELS[key]) + "</span>" +
        '<textarea class="coh-pool" data-key="' + esc(key) + '" rows="3" placeholder="' +
        esc(t("pool_ph", "每行一条，具体说法；留空则由系统按属性套用模板")) + '">' + esc(lines) + "</textarea></label>";
    }).join("");
    return '<div class="pd-card coh-narrative"><h4>' + esc(t("narrative", "群体叙事池（每位居民各抽一条）")) +
      "</h4>" + blocks + "</div>";
  }

  function reviewBody() {
    var c = state.cohort;
    var sources = (c.sources || []).slice(0, 12).map(function (item) {
      return '<li><a href="' + esc(item.url) + '" target="_blank" rel="noopener noreferrer">' +
        esc(item.title || item.url) + "</a></li>";
    }).join("");
    var missing = (c.unknown_fields || []).length
      ? '<p class="pd-warn">' + esc(t("unknown", "模型自称没有依据的维度：")) + esc(c.unknown_fields.join("、")) + "</p>"
      : "";
    var boundaries = (c.boundaries || []).length
      ? '<div class="pd-card"><h4>' + esc(t("boundaries", "这份分布的边界")) + "</h4><ul>" +
        c.boundaries.map(function (line) { return "<li>" + esc(line) + "</li>"; }).join("") + "</ul></div>"
      : "";
    var dims = Object.keys(DIM_LABELS).map(dimensionCard).join("");
    return (
      '<div class="pd-card coh-head">' +
        "<h3>" + esc(c.group || t("untitled", "（未命名群体）")) + "</h3>" +
        '<p class="pd-basics">' + esc(c.description || "") +
          (c.region ? " · " + esc(c.region) : "") +
          " · " + esc(t("evidence", "全文")) + " " + esc(c.evidence_pages || 0) +
          " · " + esc(t("items", "素材")) + " " + esc(c.evidence_items || 0) +
          " · " + esc(t("confidence", "证据强度")) + " " + esc(c.confidence || "low") + "</p>" +
        (c.summary ? "<p>" + esc(c.summary) + "</p>" : "") +
        (sources ? '<h4>' + esc(t("sources", "来源")) + '</h4><ul class="pd-sources coh-sources">' + sources + "</ul>" : "") +
        missing +
      "</div>" +
      boundaries + dims + stateCard() + narrativeCard() +
      previewBlock() +
      '<div class="pd-actions coh-actions">' +
        '<label class="coh-inline">' + esc(t("size", "人数")) +
          '<input id="cohSize" type="number" min="1" max="200" value="' + esc(state.size) + '"></label>' +
        '<label class="coh-inline">' + esc(t("seed", "随机种子")) +
          '<input id="cohSeed" type="number" value="' + esc(state.seed) + '"></label>' +
        '<label class="coh-inline"><input id="cohEnrich" type="checkbox"' + (state.enrich ? " checked" : "") + ">" +
          esc(t("enrich", "用模型逐人撰写叙事（每人一次调用）")) + "</label>" +
        '<button type="button" class="button" id="cohPreview">' + esc(t("preview", "预览")) + "</button>" +
        '<button type="button" class="button" id="cohSave">' + esc(t("save", "保存修改")) + "</button>" +
        '<button type="button" class="button primary" id="cohGenerate">' + esc(t("generate", "生成到当前世界")) + "</button>" +
        '<button type="button" class="button" id="cohBack">' + esc(t("back", "重新检索")) + "</button>" +
      "</div>"
    );
  }

  function previewBlock() {
    if (!state.preview) return "";
    var rows = (state.preview.residents || []).map(function (r) {
      return "<tr><td>" + esc(r.name) + "</td><td>" + esc(r.gender) + "</td><td>" + esc(r.age) + "</td><td>" +
        esc(r.hukou) + "</td><td>" + esc(r.residence) + "</td><td>" + esc(r.education) + " / " +
        esc(r.student_status) + "</td><td>" + esc(r.job) + "</td><td>" + esc(r.monthly_income || "—") +
        "</td><td>" + esc((r.notes || []).join("；")) + "</td></tr>";
    }).join("");
    var summary = state.preview.summary || {};
    var fallbacks = (summary.fallbacks || []).length
      ? '<p class="pd-warn">' + esc(t("used_fallbacks", "无证据、用了默认值的维度：")) +
        esc(summary.fallbacks.map(function (k) { return DIM_LABELS[k] || k; }).join("、")) + "</p>"
      : "";
    return (
      '<div class="pd-card coh-preview"><h4>' + esc(t("preview_title", "预览（不写盘）")) + "</h4>" +
        fallbacks +
        '<table class="pd-table coh-preview-table"><thead><tr><th>' +
        [t("name", "姓名"), t("gender", "性别"), t("age", "年龄"), t("hukou", "户籍"), t("residence", "居住地"),
         t("edu", "学历/在读"), t("job", "岗位"), t("income", "月收入"), t("notes", "修正")].map(esc).join("</th><th>") +
        "</th></tr></thead><tbody>" + rows + "</tbody></table></div>"
    );
  }

  function doneBody() {
    var r = state.result || {};
    var created = (r.created || []).map(function (row) {
      return "<li>#" + esc(row.id) + " " + esc(row.name) + (row.notes && row.notes.length
        ? ' <span class="pd-evi">' + esc(row.notes.join("；")) + "</span>" : "") + "</li>";
    }).join("");
    var failed = (r.failed || []).map(function (row) {
      return "<li>" + esc(t("row", "第")) + " " + esc((row.index || 0) + 1) + " " + esc(t("row_failed", "位失败：")) +
        esc(row.error) + "</li>";
    }).join("");
    var enrichFailed = (r.enrich_failed || []).map(function (row) {
      return "<li>#" + esc(row.id) + "：" + esc(row.error) + "</li>";
    }).join("");
    return (
      '<div class="pd-card">' +
        "<h3>" + esc(t("done_title", "已生成")) + " " + esc((r.created || []).length) + " " + esc(t("people", "位居民")) + "</h3>" +
        (created ? "<ul>" + created + "</ul>" : "") +
        (failed ? '<h4>' + esc(t("failed", "未创建")) + "</h4><ul>" + failed + "</ul>" : "") +
        (enrichFailed ? '<h4>' + esc(t("enrich_failed", "叙事未写入")) + "</h4><ul>" + enrichFailed + "</ul>" : "") +
        '<div class="pd-actions">' +
          '<button type="button" class="button" id="cohAgain">' + esc(t("again", "回到分布")) + "</button>" +
          '<button type="button" class="button" id="cohBack">' + esc(t("back", "重新检索")) + "</button>" +
        "</div>" +
      "</div>"
    );
  }

  function archiveList() {
    if (!state.archive.length) {
      return '<p class="pd-empty">' + esc(t("archive_empty", "还没有检索过群体。")) + "</p>";
    }
    return '<ul class="pd-archive">' + state.archive.map(function (row) {
      return '<li><button type="button" class="pd-open coh-open" data-id="' + esc(row.id) + '">' +
        esc(row.group || row.description || row.id) + "</button>" +
        '<span class="pd-evi">' + esc(t("generated", "已生成")) + " " + esc(row.generated || 0) + "</span></li>";
    }).join("") + "</ul>";
  }

  // ------------------------------------------------------------------ events

  function bind() {
    var byId = function (id, fn) {
      var el = document.getElementById(id);
      if (el) el.addEventListener("click", fn);
    };
    byId("cohClose", close);
    byId("cohStart", startResearch);
    byId("cohPreview", preview);
    byId("cohSave", save);
    byId("cohGenerate", generate);
    byId("cohBack", function () { state.stage = "form"; state.cohort = null; state.preview = null; render(); });
    byId("cohAgain", function () { state.stage = "review"; state.result = null; render(); });
    var desc = document.getElementById("cohDesc");
    if (desc) desc.addEventListener("keydown", function (ev) { if (ev.key === "Enter") startResearch(); });
  }

  /* Delegated once on the modal itself: `render()` replaces the inner markup on
   * every state change, so listeners bound per render would stack up and fire
   * one action N times after N renders. */
  function onBoxClick(ev) {
    if (ev.target === ev.currentTarget) { close(); return; }
    var open = ev.target.closest(".coh-open");
    if (open) { openCohort(open.dataset.id); return; }
    var del = ev.target.closest(".coh-del");
    if (del) { removeShare(del.dataset.key, del.dataset.label); return; }
    var add = ev.target.closest(".coh-add-btn");
    if (add) { addShare(add.dataset.key); }
  }

  function onInput(ev) {
    var el = ev.target;
    if (!el || !el.classList) return;
    if (el.classList.contains("coh-share")) {
      setShare(el.dataset.key, el.dataset.label, Number(el.value) / 100);
    } else if (el.classList.contains("coh-mean")) {
      var key = el.dataset.key;
      var raw = el.value === "" ? null : Number(el.value);
      if (raw == null || isNaN(raw)) { delete state.draft.state_means[key]; } else {
        state.draft.state_means[key] = Math.max(0, Math.min(1, raw));
      }
    } else if (el.classList.contains("coh-sd")) {
      var sd = Number(el.value);
      if (!isNaN(sd)) state.draft.state_sd = Math.max(0, Math.min(0.3, sd));
    } else if (el.classList.contains("coh-pool")) {
      state.draft.narrative[el.dataset.key] = el.value.split("\n")
        .map(function (line) { return line.trim(); }).filter(Boolean);
    } else if (el.id === "cohSize") {
      state.size = Math.max(1, Math.min(200, Number(el.value) || 1));
    } else if (el.id === "cohSeed") {
      state.seed = Number(el.value) || 0;
    } else if (el.id === "cohEnrich") {
      state.enrich = !!el.checked;
    }
  }

  /* Renaming a category rebuilds the table, so it waits for `change` (blur).
   * Doing it on `input` would rebuild the DOM on every keystroke and the
   * operator could never finish typing a label. */
  function onChange(ev) {
    var el = ev.target;
    if (el && el.classList && el.classList.contains("coh-label")) {
      renameShare(el.dataset.key, el.dataset.label || "", el.value);
    }
  }

  function draftShares(key) {
    if (!state.draft.dimensions[key]) {
      state.draft.dimensions[key] = { shares: Object.assign({}, dimensionOf(key).shares || {}) };
    }
    return state.draft.dimensions[key].shares;
  }

  function setShare(key, label, value) {
    var shares = draftShares(key);
    shares[label] = isNaN(value) ? 0 : Math.max(0, value);
  }

  function renameShare(key, oldLabel, newLabel) {
    var shares = draftShares(key);
    var label = (newLabel || "").trim();
    if (!label || label === oldLabel) return;
    shares[label] = shares[oldLabel];
    delete shares[oldLabel];
    render();
  }

  function removeShare(key, label) {
    var shares = draftShares(key);
    delete shares[label];
    render();
  }

  function addShare(key) {
    var box = document.getElementById("cohModal");
    var input = box && box.querySelector('.coh-new-label[data-key="' + key + '"]');
    var label = input ? (input.value || "").trim() : "";
    if (!label) return;
    var shares = draftShares(key);
    if (label in shares) return;
    shares[label] = 0;
    render();
  }

  function payload(extra) {
    var body = Object.assign({ cohort_id: state.cohort.id, size: state.size, seed: state.seed }, extra || {});
    var distribution = {};
    if (Object.keys(state.draft.dimensions).length) distribution.dimensions = state.draft.dimensions;
    if (Object.keys(state.draft.state_means).length) distribution.state_means = state.draft.state_means;
    if (state.draft.state_sd != null) distribution.state_sd = state.draft.state_sd;
    if (Object.keys(state.draft.narrative).length) distribution.narrative = state.draft.narrative;
    if (Object.keys(distribution).length) body.distribution = distribution;
    return body;
  }

  // ------------------------------------------------------------------ actions

  async function loadArchive() {
    try {
      var res = await api("/api/cohort/list");
      state.archive = res.cohorts || [];
      state.schema = res.schema || state.schema;
      if (state.stage === "form") render();
    } catch (err) {
      say(t("archive_failed", "读取群体列表失败：") + err.message, "err");
    }
  }

  async function startResearch() {
    var description = (document.getElementById("cohDesc") || {}).value || "";
    var group = (document.getElementById("cohGroup") || {}).value || "";
    var region = (document.getElementById("cohRegion") || {}).value || "";
    description = description.trim();
    if (!description) { say(t("need_desc", "请先描述这个群体。"), "err"); return; }
    try {
      state.cohort = null;
      state.stage = "form";
      render();
      var res = await api("/api/cohort/research", {
        method: "POST",
        body: JSON.stringify({ description: description, group: group.trim(), region: region.trim() }),
      });
      state.job = { id: res.job_id, status: "running", progress: 0, message: t("queued", "启动中…") };
      say("", "");
      paintProgress();
      startPolling(res.job_id);
    } catch (err) {
      say(t("start_failed", "启动失败：") + err.message, "err");
    }
  }

  function startPolling(jobId) {
    stopPolling();
    state.poll = setInterval(async function () {
      try {
        var job = await api("/api/cohort/jobs/" + encodeURIComponent(jobId));
        state.job = job;
        if (job.status === "running") { paintProgress(); return; }
        stopPolling();
        if (job.status === "error") {
          paintProgress();
          say(t("job_failed", "失败：") + (job.message || ""), "err");
          return;
        }
        var result = job.result || {};
        if (result.cohort) {
          setCohort(result.cohort, result.schema);
          say(t("researched", "检索完成，请复核每个维度的依据，再决定是否生成。"), "ok");
          loadArchive();
        } else if (result.created) {
          state.result = result;
          state.stage = "done";
          state.preview = null;
          say(t("generated_ok", "已写入当前世界。"), "ok");
          document.dispatchEvent(new CustomEvent("cohort:generated", { detail: result }));
          loadArchive();
        }
        state.job = null;
        render();
      } catch (err) {
        stopPolling();
        say(t("poll_failed", "读取进度失败：") + err.message, "err");
      }
    }, POLL_MS);
  }

  function stopPolling() {
    if (state.poll) { clearInterval(state.poll); state.poll = null; }
  }

  async function openCohort(id) {
    try {
      var res = await api("/api/cohort/detail/" + encodeURIComponent(id));
      setCohort(res.cohort, res.schema);
      state.job = null;
      say("", "");
      render();
    } catch (err) {
      say(t("open_failed", "打开群体失败：") + err.message, "err");
    }
  }

  async function preview() {
    if (!state.cohort || state.busy) return;
    state.busy = true;
    try {
      state.preview = await api("/api/cohort/preview", {
        method: "POST",
        body: JSON.stringify(payload({ size: Math.min(state.size, 10) })),
      });
      say(t("previewed", "以下是按当前分布会生成的居民（未写盘）。"), "ok");
      render();
    } catch (err) {
      say(t("preview_failed", "预览失败：") + err.message, "err");
    } finally {
      state.busy = false;
    }
  }

  async function save() {
    if (!state.cohort || state.busy) return;
    state.busy = true;
    try {
      var res = await api("/api/cohort/save", { method: "POST", body: JSON.stringify(payload()) });
      setCohort(res.cohort, state.schema);
      say(t("saved", "修改已保存。"), "ok");
      render();
    } catch (err) {
      say(t("save_failed", "保存失败：") + err.message, "err");
    } finally {
      state.busy = false;
    }
  }

  async function generate() {
    if (!state.cohort || state.busy) return;
    state.busy = true;
    try {
      var res = await api("/api/cohort/generate", {
        method: "POST",
        body: JSON.stringify(payload({ enrich: state.enrich })),
      });
      state.job = { id: res.job_id, status: "running", progress: 0, message: t("queued", "启动中…") };
      say("", "");
      paintProgress();
      startPolling(res.job_id);
    } catch (err) {
      say(t("generate_failed", "启动生成失败：") + err.message, "err");
    } finally {
      state.busy = false;
    }
  }

  // ------------------------------------------------------------------ wire up

  function init() {
    var btn = document.getElementById("cohortBtn");
    if (btn) btn.addEventListener("click", open);
  }

  document.addEventListener("DOMContentLoaded", init);

  window.CohortPanel = { open: open, close: close };
}());
