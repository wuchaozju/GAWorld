
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
/* 群体采访 — 跨城市问一群智能体同一个问题。
 *
 * 三步：选受访者 → 出题 → 看结果（然后可以追问，或下载采访报告（.md））。
 *
 * 几个刻意的设计：
 *
 * - 受访者名单、城市、群体划分维度、可用模型全部来自 `GET /api/interview/roster`，
 *   这里不再抄第二份。一次请求拿齐，首屏不用等两个来回。
 * - 图表和原话阅读器在 survey-charts.js 和 survey-results.js 里，支持离线使用。
 * - 浏览器按有效题数预估提问次数，/run 在分派任务前执行服务端校验。
 * - 追问（第二轮）复用同一个会话 id。智能体在同一会话里看得见自己前面的回答，这就是
 *   「连续记忆」，它不写进智能体的长期记忆，所以采访不会污染之后的仿真。
 * - 所有界面文案走 `t(key, 中文兜底)`：中文兜底让页面在 locale 文件缺键时依然可读，
 *   而键的存在让英文界面不至于突然冒出中文。
 */
(function () {
  "use strict";

  var charts = window.GAWorldSurveyCharts;

  var KINDS = ["open", "choice", "boolean"];
  var ROSTER_PAGE = 30;

  /* The default world's slug is the empty string, so "" cannot double as the
   * "all cities" sentinel — a <select> would render the two options as the
   * same value and picking 全部城市 would silently mean 默认世界. */
  var ALL_CITIES = "*";
  var MAX_RESPONDENTS = 500;

  /** i18n with an inline Chinese fallback. */
  function t(key, fallback) {
    if (typeof window.__ !== "function") return fallback;
    var value = window.__("survey." + key);
    return value && value !== "survey." + key ? value : fallback;
  }

  function tf(key, fallback, params) {
    var text = window.__f?.("survey." + key, params);
    return text && text !== "survey." + key ? text : charts.fill(fallback, params);
  }

  var cityExpansion = new Map();
  var cityLimits = new Map();
  var state = {
    step: 1,
    roster: null,
    /* uid -> respondent. A map, so picking the same person twice cannot
     * double-charge the round. */
    picked: {},
    cityFilter: ALL_CITIES,
    query: "",
    axes: [],
    age: "", gender: "", mode: "agent", sample: 5,
    loadingAxes: false, rosterError: "",
    draft: newDraft(),
    title: "",
    context: "",
    provider: "",
    session: null,
    sessionId: "",
    history: [],
    busy: false,
    pendingResult: "",
  };

  function newQuestion() {
    return { text: "", kind: "open", options: ["", ""], multi: false, attachments: [] };
  }

  function newDraft() {
    return [newQuestion()];
  }

  function $(id) {
    return document.getElementById(id);
  }

  function esc(text) {
    return charts.esc(text);
  }

  function axisLabel(axis) {
    var labels = (state.roster && state.roster.axis_labels) || charts.AXIS_LABELS;
    return t("axis_" + axis, labels[axis] || axis);
  }

  /** The city's display name, with the default world's label localized.
   *
   * The roster names the default world in Chinese (the backend also writes
   * that name into the Markdown document, which is Chinese throughout), so
   * the panel localizes it here rather than showing 默认世界 in an English UI.
   */
  function cityName(city) {
    if (!city) return "";
    if (!city.world_city && !city.slug) return t("default_world", "默认世界");
    // Geocoder display names may contain an entire address or repeated aliases.
    var name = city.world_city || city.name || city.slug;
    var short = name.split(/[,，;；]/, 1)[0].trim() || name;
    if (city.world_city) return tf("world_city", "当前世界 · {city}", {city: short});
    var duplicate = (state.roster.groups || []).some(group => group.slug !== city.slug
      && group.name?.split(/[,，;；]/, 1)[0].trim() === short);
    return duplicate ? name : short;
  }

  /** Hand the pure renderer its display strings. Re-run on locale change. */
  function syncChartLabels() {
    var placeholder = {n: "{n}"};
    charts.setLabels({
      defaultCity: t("default_world", "默认世界"),
      coverage: {
        answered: tf("cov_answered", "有效回答 {n} 份", placeholder),
        people: tf("cov_people", "代表 {n} 人", placeholder),
        unparsed: tf("cov_unparsed", "{n} 份未按题型作答，未计入统计", placeholder),
        missing: tf("cov_missing", "{n} 份缺失或出错", placeholder),
      },
    });
  }

  function kindLabel(kind) {
    return t(
      "kind_" + kind,
      { open: "开放题", choice: "选择题", boolean: "是非题" }[kind] || kind
    );
  }

  /* ------------------------------------------------------------------- api */

  /* Retry safe reads; keep the existing job busy during reconnection.
   * A run POST is never replayed after an uncertain response. */
  var request = window.GAWorldSurveyJobs.createClient({
    fetch: function (path, options) { return fetch(path, options); },
  });

  function api(method, path, body) {
    return request(method, path, body).then(function (payload) {
      if (payload && payload.httpStatus === 0) {
        payload.error = tf("no_backend", "连不上后端：{error}", { error: payload.error });
      }
      return payload;
    });
  }

  var jobStorageKey = "gaworld:interview:job:" + window.location.pathname;

  function pendingJob() {
    var id = new URLSearchParams(window.location.search).get("interview_job");
    try { id = id || sessionStorage.getItem(jobStorageKey); } catch (_) { /* Storage may be disabled. */ }
    return /^round-[a-f0-9]{8}$/.test(id || "") ? id : "";
  }

  function rememberJob(id) {
    try {
      if (id) sessionStorage.setItem(jobStorageKey, id);
      else sessionStorage.removeItem(jobStorageKey);
    } catch (_) { /* URL recovery remains available without storage. */ }
    var url = new URL(window.location.href);
    if (id) url.searchParams.set("interview_job", id);
    else url.searchParams.delete("interview_job");
    window.history.replaceState(null, "", url.pathname + url.search + url.hash);
  }

  function setProgress(message, fraction, isError) {
    var el = $("svProgress");
    if (!el) return;
    if (!message) {
      el.innerHTML = gwHTML("");
      return;
    }
    var width = Math.round(Math.max(0, Math.min(1, Number(fraction || 0))) * 100);
    el.innerHTML =
      gwHTML('<div class="sv-bar' + (isError ? " is-error" : "") + '">'
      + '<i style="width:' + width + '%"></i></div>'
      + '<span class="sv-bar-text">' + esc(message) + "</span>");
  }

  function fail(message) {
    state.busy = false;
    setProgress(message, 0, true);
    render();
  }

  function hint(text) {
    return '<p class="sv-hint">' + esc(text) + "</p>";
  }

  /* --------------------------------------------------------------- picking */

  function pickedList() {
    return Object.keys(state.picked).map(function (uid) {
      return state.picked[uid];
    });
  }

  function icon(name) {
    return '<svg class="sv-icon" aria-hidden="true"><use href="#sv-' + name + '"/></svg>';
  }

  function agentRespondent(group, row) {
    var meta = [row.age, row.gender].filter(Boolean).join(" · ");
    var label = row.name + (meta ? "（" + meta + "）" : "");
    return {
      kind: "agent", city: group.slug, ref: row.ref, size: 1,
      uid: "agent:" + group.slug + ":" + row.ref,
      label: group.slug || group.world_city ? cityName(group) + " · " + label : label,
      demographics: {
        city: group.slug || "default", age_band: row.age_band,
        gender: row.gender, hukou: row.hukou, district: row.district,
      },
    };
  }

  function cohortName(cohort) {
    return Object.entries(cohort.demographics || {})
      .filter(([axis]) => axis !== "city")
      .map(([axis, value]) => axisLabel(axis) + " " + value)
      .join(" · ") || cohort.label || cohort.ref;
  }

  function matches(row) {
    if (state.age && row.age_band !== state.age) return false;
    if (state.gender && row.gender !== state.gender) return false;
    var query = state.query.trim().toLowerCase();
    return !query || [row.name, row.job, row.hukou, row.district, row.ref]
      .join(" ").toLowerCase().includes(query);
  }

  function candidates() {
    return (state.roster.groups || [])
      .filter(group => state.cityFilter === ALL_CITIES || group.slug === state.cityFilter)
      .map(group => ({
        group, name: cityName(group),
        rows: state.mode === "agent" ? (group.agents || []).filter(matches) : (group.cohorts || []),
      })).filter(block => block.rows.length);
  }

  function toRespondent(group, row) {
    if (state.mode === "agent") return agentRespondent(group, row);
    return {...row, label: cityName(group) + " · " + cohortName(row)};
  }

  function addRespondents(items) {
    var additions = items.filter(item => !state.picked[item.uid]);
    if (pickedList().length + additions.length > MAX_RESPONDENTS) {
      setProgress(tf("limit", "最多选择 {n} 位受访者，请减少本次选择。", {n: MAX_RESPONDENTS}), 0, true);
      return;
    }
    additions.forEach(item => { state.picked[item.uid] = item; });
    setProgress("");
  }

  function sampleResidents() {
    var count = Number(state.sample);
    var pool = candidates().flatMap(({group, rows}) => rows
      .filter(row => !state.picked["agent:" + group.slug + ":" + row.ref])
      .map(row => ({group, row})));
    if (!Number.isInteger(count) || count < 1 || count > pool.length) {
      setProgress(tf("sample_error", "可再抽取 {n} 人，请填写范围内的正整数。", {n: pool.length}), 0, true);
      $("svSampleSize").focus();
      return;
    }
    // Partial Fisher–Yates over all filtered cities, including collapsed pages.
    for (var i = 0; i < count; i++) {
      var j = i + Math.floor(Math.random() * (pool.length - i));
      [pool[i], pool[j]] = [pool[j], pool[i]];
    }
    addRespondents(pool.slice(0, count).map(({group, row}) => agentRespondent(group, row)));
    render();
    $("svSample").focus({preventScroll: true});
  }

  function overlaps(items) {
    var members = new Set();
    items.filter(item => item.kind === "cohort").forEach(item => {
      (item.members || []).forEach(id => members.add("agent:" + item.city + ":" + id));
    });
    return items.filter(item => item.kind === "agent" && members.has(item.uid));
  }

  function option(value, label, selected) {
    return '<option value="' + esc(value) + '"' + (value === selected ? " selected" : "")
      + ">" + esc(label) + "</option>";
  }

  function filterSelect(id, label, options) {
    return '<label class="sv-field"><span>' + esc(label) + '</span><select id="' + id + '">'
      + options.join("") + "</select></label>";
  }

  function personFilter(field, current, id, all) {
    var values = new Set();
    (state.roster.groups || []).forEach(group => (group.agents || []).forEach(row => {
      if (row[field]) values.add(row[field]);
    }));
    return filterSelect(id, axisLabel(field), [option("", all, current)].concat(
      Array.from(values).sort().map(value => option(value, value, current))
    ));
  }

  function renderPerson(group, row) {
    var cohort = state.mode === "cohort";
    var uid = cohort ? row.uid : "agent:" + group.slug + ":" + row.ref;
    var selected = !!state.picked[uid];
    var name = cohort ? cohortName(row) : row.name || "#" + row.ref;
    var meta = cohort ? tf("represents_n", "代表 {n} 人", {n: row.size})
      : [row.age ? tf("age", "{n} 岁", {n: row.age}) : "", row.gender, row.hukou, row.district]
        .filter(Boolean).join(" · ");
    var role = (row.job || "").split(/[，。,；;]/)[0] || row.job;
    return '<label class="' + (cohort ? "sv-cohort" : "sv-person") + (selected ? " is-on" : "") + '">'
      + '<input type="checkbox" data-uid="' + esc(uid) + '"' + (selected ? " checked" : "") + " />"
      + '<span class="sv-avatar" aria-hidden="true" data-tone="' + (name.codePointAt(0) % 5) + '">'
      + (cohort ? icon("users") : esc(Array.from(name)[0])) + "</span>"
      + '<span class="sv-person-name">' + esc(name) + "</span>"
      + '<span class="sv-person-meta">' + esc(meta) + "</span>"
      + (role ? '<span class="sv-person-job" title="' + esc(row.job) + '">' + esc(role) + "</span>" : "")
      + "</label>";
  }

  function renderCity({group, rows, name}, index) {
    var cohort = state.mode === "cohort";
    var slug = esc(group.slug);
    var shown = cohort ? rows : rows.slice(0, cityLimits.get(group.slug) || ROSTER_PAGE);
    var selected = pickedList().filter(item => item.city === group.slug).length;
    var filtered = !cohort && (state.query.trim() || state.age || state.gender);
    var expanded = state.cityFilter !== ALL_CITIES || filtered
      || (index === 0 && !window.matchMedia("(max-width: 700px)").matches);
    if (cityExpansion.has(group.slug)) expanded = cityExpansion.get(group.slug);
    return '<details class="sv-city" data-slug="' + slug + '"' + (expanded ? " open" : "") + ">"
      + "<summary>" + icon("down") + '<strong title="' + esc(group.name) + '">' + esc(name) + "</strong>"
      + '<span class="sv-city-count">' + esc(cohort ? tf("groups_n", "{n} 组", {n: rows.length})
        : tf("n_selectable", "{n} 人可选", {n: rows.length})) + "</span>"
      + (selected ? '<span class="sv-tag">' + esc(tf("selected_n", "已选 {n}", {n: selected})) + "</span>" : "")
      + "</summary>"
      + '<div class="sv-city-actions">'
      + (cohort ? '<button class="sv-link" data-pick-cohorts="' + slug + '">' + esc(t("pick_cohorts", "选全部群体智能体"))
        : '<button class="sv-link" data-pick-all="' + slug + '">' + esc(tf("pick_shown", "选中已显示的 {n} 人", {n: shown.length})))
      + "</button>"
      + (selected ? '<button class="sv-link secondary" data-clear-city="' + slug + '">' + esc(t("clear_city", "取消本城选择")) + "</button>" : "")
      + "</div>"
      + '<div class="' + (cohort ? "sv-cohorts" : "sv-people") + '">'
      + shown.map(row => renderPerson(group, row)).join("") + "</div>"
      + (shown.length < rows.length
        ? '<button class="btn ghost" data-sv-more>' + esc(tf("show_more", "还有 {n} 人，展开更多", {n: rows.length - shown.length})) + "</button>" : "")
      + "</details>";
  }

  function renderStep1() {
    if (!state.roster) {
      return '<div class="sv-card">' + (state.rosterError
        ? hint(state.rosterError) + '<button class="btn" id="svRetry">' + esc(t("retry", "重新加载名单")) + "</button>"
        : hint(t("loading_roster", "正在读取城市与居民…"))) + "</div>";
    }
    var groups = candidates();
    var cohort = state.mode === "cohort";
    var cities = state.roster.cities || state.roster.groups || [];
    var cityOptions = [option(ALL_CITIES, t("all_cities", "全部城市"), state.cityFilter)].concat(
      cities.map(city => option(city.slug, cityName(city) + " (" + (city.count ?? city.agents?.length ?? 0) + ")", state.cityFilter))
    );
    var total = groups.reduce((n, block) => n + block.rows.length, 0);
    var axes = (state.roster.axes || []).map(axis =>
      '<label class="sv-chip"><input type="checkbox" data-axis="' + esc(axis) + '"'
      + (state.axes.includes(axis) ? " checked" : "") + (state.loadingAxes ? " disabled" : "")
      + " />" + esc(axisLabel(axis)) + "</label>"
    );
    var search = '<label class="sv-field sv-search"><span>' + esc(t("search", "搜索")) + "</span>"
      + '<span class="sv-search-box">' + icon("search") + '<input id="svQuery" type="search" placeholder="'
      + esc(t("search_ph", "姓名、职业、户籍或片区")) + '" value="' + esc(state.query) + '" /></span></label>';
    var sample = '<div class="sv-sample"><input id="svSampleSize" type="number" min="1" max="' + MAX_RESPONDENTS
      + '" aria-label="' + esc(t("sample_size", "抽取人数")) + '" value="' + esc(state.sample) + '" />'
      + '<button class="btn ghost" id="svSample"' + (total ? "" : " disabled") + ">" + icon("random")
      + esc(t("sample", "随机抽取")) + "</button></div>";
    var count = cohort ? tf("cohort_count", "{n} 个群体", {n: total})
      : tf("n_residents", "{n} 位可采访居民", {n: total});
    return '<div class="sv-card sv-picker">'
      + '<div class="sv-modes" role="group" aria-label="' + esc(t("respondent_type", "受访者类型")) + '">'
      + '<button data-mode="agent" aria-pressed="' + !cohort + '">' + icon("user") + esc(t("agents_head", "个体居民")) + "</button>"
      + '<button data-mode="cohort" aria-pressed="' + cohort + '">' + icon("users") + esc(t("cohort", "群体智能体")) + "</button>"
      + "</div>"
      + '<div class="sv-filters' + (cohort ? " is-cohort" : "") + '">'
      + filterSelect("svCity", t("city", "城市"), cityOptions)
      + (cohort ? '<div class="sv-axes"><span>' + esc(t("axes_label", "群体划分维度")) + "</span>"
          + '<div>' + axes.join("") + "</div></div>"
        : search + personFilter("age_band", state.age, "svAge", t("all_ages", "全部年龄段"))
          + personFilter("gender", state.gender, "svGender", t("all_genders", "全部性别")))
      + "</div>"
      + (cohort ? hint(t("cohort_explainer", "每组只回答一次，统计时按成员人数加权。更改划分维度会取消已选群体。")) : "")
      + '<div class="sv-match"><div><span aria-live="polite">'
      + esc(tf("n_cities", "{n} 座城市", {n: groups.length})) + " · " + esc(count) + "</span>"
      + (state.cityFilter !== ALL_CITIES || (!cohort && (state.query || state.age || state.gender))
        ? '<button class="sv-link" id="svReset">' + esc(t("reset_filters", "重置筛选")) + "</button>" : "")
      + "</div>" + (cohort ? "" : sample) + "</div>"
      + (state.loadingAxes ? hint(t("loading_groups", "正在重新划分群体…"))
        : groups.map(renderCity).join("") || hint(cities.some(city => city.count || city.agents?.length)
          ? t("no_match", "没有匹配的居民。") : t("no_population", "这些城市里还没有居民，先去「城市」或「人口与群体」生成。")))
      + "</div>";
  }

  /* ------------------------------------------------------------- step 2 */

  function renderQuestionEditor(question, index) {
    var kindButtons = KINDS.map(function (kind) {
      return (
        '<button class="btn tiny' + (question.kind === kind ? "" : " ghost")
        + '" aria-pressed="' + (question.kind === kind) + '" data-kind="' + kind + '" data-q="' + index + '">' + esc(kindLabel(kind)) + "</button>"
      );
    }).join("");

    var optionRows = "";
    if (question.kind === "choice") {
      optionRows =
        '<div class="sv-options">'
        + question.options.map(function (option, oi) {
          return (
            '<div class="sv-option-row">'
            + '<input maxlength="120" aria-label="' + esc(tf("option_n", "选项 {n}", {n: oi + 1})) + '" data-option="' + index + ":" + oi + '" value="' + esc(option)
            + '" placeholder="' + esc(tf("option_n", "选项 {n}", { n: oi + 1 })) + '" />'
            + '<button class="btn tiny ghost" aria-label="' + esc(tf("drop_option", "删除选项 {n}", {n: oi + 1})) + '"'
            + (question.options.length <= 2 ? " disabled" : "") + ' data-drop-option="' + index + ":" + oi + '">×</button>'
            + "</div>"
          );
        }).join("")
        + '<div class="sv-option-foot">'
        + '<button class="btn tiny ghost"' + (question.options.length >= 12 ? " disabled" : "") + ' data-add-option="' + index + '">'
        + esc(t("add_option", "+ 加一个选项")) + "</button>"
        + '<label class="sv-chip"><input type="checkbox" data-multi="' + index + '"'
        + (question.multi ? " checked" : "") + " /> " + esc(t("allow_multi", "允许多选")) + "</label>"
        + "</div></div>";
    }

    var attachmentRows = question.attachments.map(function (item, ai) {
      var head = item.kind === "url"
        ? esc(tf("attach_url_x", "网址：{url}", { url: item.value }))
        : esc(tf("attach_image_x", "图片：{name}（{kb}KB）", {
          name: item.name || t("uploaded", "已上传"),
          kb: Math.round((item.value.length * 3) / 4 / 1024),
        }));
      return (
        '<div class="sv-attach">'
        + '<span class="sv-attach-head">' + head + "</span>"
        + '<input maxlength="500" aria-label="' + esc(t("caption", "材料说明")) + '" data-caption="' + index + ":" + ai + '" value="' + esc(item.caption)
        + '" placeholder="' + esc(t("caption_ph", "说明（模型看不了图时会用这句话代替）")) + '" />'
        + '<button class="btn tiny ghost" data-drop-attach="' + index + ":" + ai + '">'
        + esc(t("remove", "移除")) + "</button>"
        + "</div>"
      );
    }).join("");

    return (
      '<article class="sv-question">'
      + '<header class="sv-question-head">'
      + "<h4>" + esc(tf("question_n", "问题 {n}", { n: index + 1 })) + "</h4>"
      + '<div class="sv-kinds">' + kindButtons + "</div>"
      + '<div class="sv-q-tools">'
      + (state.draft.length > 1 ? '<button class="btn tiny ghost" data-up="' + index + '" aria-label="'
        + esc(t("move_up", "上移问题")) + '"' + (index ? "" : " disabled") + '>↑</button>'
        + '<button class="btn tiny ghost" data-down="' + index + '" aria-label="' + esc(t("move_down", "下移问题"))
        + '"' + (index < state.draft.length - 1 ? "" : " disabled") + '>↓</button>' : "")
      + '<button class="btn tiny ghost" data-drop-q="' + index + '">'
      + esc(t("delete", "删除")) + "</button>"
      + "</div></header>"
      + '<textarea maxlength="2000" aria-label="' + esc(tf("question_n", "问题 {n}", {n: index + 1})) + '" data-text="' + index + '" rows="2" placeholder="'
      + esc(t("question_ph", "把问题写在这里")) + '">' + esc(question.text) + "</textarea>"
      + optionRows
      + '<div class="sv-attachments">' + attachmentRows
      + '<div class="sv-attach-add">'
      + '<input maxlength="2000" aria-label="' + esc(t("attach_url", "网址")) + '" value="' + esc(question.url || "") + '" data-url="' + index + '" placeholder="'
      + esc(t("url_ph", "附一个网址（会抓取正文放进提问）")) + '" />'
      + '<button class="btn tiny ghost" data-add-url="' + index + '">'
      + esc(t("add_url", "加网址")) + "</button>"
      + '<label class="btn tiny ghost sv-upload">' + esc(t("add_image", "加图片"))
      + '<input type="file" accept="image/png,image/jpeg,image/webp,image/gif" data-image="' + index + '" /></label>'
      + "</div></div>"
      + "</article>"
    );
  }

  function renderStep2() {
    var picked = pickedList();
    var providers = [option("", t("route_by_config", "按配置路由"), state.provider)];
    var list = state.roster?.providers || [];
    if (state.provider && !list.some(provider => provider.name === state.provider)) {
      providers.push(option(state.provider, state.provider, state.provider));
    }
    list.forEach(provider => {
      var label = provider.name + (provider.model ? " (" + provider.model + ")" : "");
      providers.push(option(provider.name, label, state.provider));
    });
    var previous = state.session?.questions || [];
    var heading = state.sessionId
      ? tf("followup_round", "第 {n} 轮追问", {n: (state.session.rounds || []).length + 1})
      : t("step2_title", "2 · 编写问题");
    return '<div class="sv-card sv-editor">'
      + "<h3>" + esc(heading) + "</h3>"
      + hint(t("editor_hint", "按顺序逐题提问。每位受访者都能看到自己之前的回答。"))
      + (previous.length ? '<details class="sv-previous"><summary>' + esc(t("prior", "查看之前的问题"))
        + "</summary><ol>" + previous.map(q => "<li>" + esc(q.text) + "</li>").join("") + "</ol></details>" : "")
      + '<div class="sv-settings"><label class="sv-field"><span>' + esc(t("title_label", "采访标题")) + "</span>"
      + '<input id="svTitle" maxlength="200" value="' + esc(state.title) + '" placeholder="'
      + esc(t("title_ph", "例如：地铁延伸线意见调查")) + '" /></label>'
      + filterSelect("svProvider", t("model_label", "回答用的模型"), providers)
      + '<label class="sv-field wide"><span>'
      + esc(t("context_label", "访谈背景（可选，所有问题共用）")) + "</span>"
      + '<textarea id="svContext" maxlength="4000" rows="2" placeholder="'
      + esc(t("context_ph", "例如：市里打算把 5 号线延到城西")) + '">' + esc(state.context)
      + "</textarea></label></div>"
      + '<div class="sv-questions">' + state.draft.map(renderQuestionEditor).join("") + "</div>"
      + '<div class="sv-question-tools">'
      + '<button class="btn ghost" id="svAddQ"' + (state.draft.length >= 20 ? " disabled" : "") + ">"
      + esc(t("add_question", "+ 再加一个问题")) + "</button>"
      + '<span class="sv-hint">' + state.draft.length + " / 20</span></div>"
      + '<div class="sv-question-foot"><div id="svEstimate"></div>'
      + '<button class="btn primary" id="svRun"' + (picked.length && !state.busy ? "" : " disabled") + ">"
      + esc(state.sessionId ? t("run_followup", "向原受访者发送追问") : t("run_start", "向所选受访者提问"))
      + icon("arrow") + "</button></div>"
      + (picked.length ? "" : hint(t("pick_first", "还没有选受访者，先回第 1 步。")))
      + "</div>";
  }

  function renderBasket() {
    var el = $("svBasket");
    if (!el) return;
    var picked = pickedList();
    var groups = picked.filter(item => item.kind === "cohort").length;
    $("svBasketCount").textContent = picked.length;
    $("svSelectedCount").textContent = tf("selected_total", "已选 {a} 人 · {b} 组", {a: picked.length - groups, b: groups});
    $("svWriteQuestions").disabled = !picked.length || state.busy || state.loadingAxes;
    $("svNew").hidden = !state.sessionId && !state.pendingResult;
    $("svNew").disabled = state.busy;
    if (!picked.length) {
      el.innerHTML = gwHTML('<div class="sv-empty">' + icon("users") + hint(t("pick_help", "勾选居民或随机抽取，也可以切换到群体智能体。")) + "</div>");
      return;
    }
    var locked = !!state.sessionId || state.busy || !!state.pendingResult;
    var rows = picked.map(function (item) {
      return '<div class="sv-basket-row">' + icon(item.kind === "cohort" ? "users" : "user")
        + '<span title="' + esc(item.label) + '">' + esc(item.label) + "</span>"
        + (locked ? "" : '<button class="sv-link" data-unpick="' + esc(item.uid) + '" aria-label="'
          + esc(tf("unpick", "取消选择 {name}", {name: item.label})) + '">' + icon("close") + "</button>")
        + "</div>";
    });
    el.innerHTML = gwHTML(rows.join("") + (locked ? "" : '<button class="sv-link secondary" id="svClearAll">'
      + esc(t("clear_all", "取消全部选择")) + "</button>"));
  }

  function callEstimate() {
    var summary = charts.costSummary(pickedList(), state.draft.filter(q => q.text.trim()));
    return '<strong>' + esc(tf("estimate", "{r} 位 × {q} 题，预计提问 {n} 次", {
      r: summary.respondents, q: summary.questions, n: summary.calls,
    })) + "</strong>" + hint(t("extras", "生成摘要和重试会额外调用模型。"));
  }

  function renderCost() {
    var el = $("svCost");
    if (!el) return;
    var picked = pickedList();
    var summary = charts.costSummary(picked, []);
    var duplicates = overlaps(picked);
    var warning = tf("overlap", "有 {n} 位居民也在已选群体里，代表人数和统计会重复计入他们。", {n: duplicates.length});
    var note = duplicates.length ? '<div class="sv-warn">' + esc(warning)
      + (state.sessionId || state.busy || state.pendingResult ? "" : '<button id="svDedupe" class="sv-link">'
        + esc(t("dedupe", "移除重复的个体")) + "</button>") + "</div>" : "";
    el.innerHTML = gwHTML('<div class="sv-totals">'
      + [[t("individual", "个体"), summary.individuals], [t("groups", "群体"), summary.cohorts],
        [t("cost_people", "代表人数"), summary.people]].map(([label, n]) =>
        '<div><strong>' + n + "</strong><span>" + esc(label) + "</span></div>").join("") + "</div>"
      + note + (state.step === 2 ? '<div class="sv-estimate">' + callEstimate() + "</div>" : "")
      + (state.sessionId ? hint(state.session.followup_blocked ? t("other_world", "请切换到原世界后再追问。")
        : t("locked", "追问沿用这份名单。更换受访者请新建采访。")) : ""));
    if ($("svEstimate")) $("svEstimate").innerHTML = gwHTML(callEstimate() + (duplicates.length ? hint(warning) : ""));
  }

  function filterHistory() {
    var query = $("svHistoryQuery").value.trim().toLowerCase();
    var count = 0;
    $("svHistory").querySelectorAll("[data-open-session]").forEach(btn => {
      btn.hidden = !btn.querySelector("strong").textContent.toLowerCase().includes(query);
      if (!btn.hidden) count++;
    });
    $("svHistoryEmpty").hidden = !state.history.length || count > 0;
  }

  function renderHistory() {
    var el = $("svHistory");
    if (!el) return;
    $("svHistoryCount").textContent = state.history.length;
    $("svHistoryShortcut").hidden = !state.history.length;
    $("svHistoryQuery").hidden = state.history.length < 5;
    el.innerHTML = gwHTML(state.history.map(function (row) {
      var date = row.updated_at ? new Date(row.updated_at * 1000).toLocaleDateString(
        document.documentElement.lang, {month: "short", day: "numeric"}) : "";
      return '<button class="sv-history-row" data-open-session="' + esc(row.id) + '"'
        + (state.busy ? " disabled" : "") + (row.id === state.sessionId ? ' aria-current="true"' : "") + ">"
        + "<strong>" + esc(row.title || row.id) + "</strong>"
        + '<span>' + esc(tf("history_meta", "{r} 位 · {q} 题 · {n} 轮", {
          r: Number(row.respondents || 0), q: Number(row.questions || 0), n: Number(row.rounds || 1),
        })) + "</span><time>" + esc(date) + "</time></button>";
    }).join("") || hint(t("no_history", "还没有历史记录。")));
    filterHistory();
  }

  function canVisit(step) {
    if (state.busy || state.loadingAxes || state.pendingResult) return false;
    if (step === 1) return !state.sessionId;
    if (step === 2) return !state.session?.followup_blocked && (!!state.sessionId || pickedList().length > 0);
    return !!state.session;
  }

  function visit(step) {
    if (!canVisit(step)) return;
    state.step = step;
    setProgress("");
    render();
    $("svSteps").scrollIntoView({block: "nearest"});
    document.querySelector('#svSteps [data-step="' + step + '"]').focus({preventScroll: true});
  }

  function resetFilters() {
    state.cityFilter = ALL_CITIES;
    state.query = state.age = state.gender = "";
    cityExpansion.clear();
    cityLimits.clear();
  }

  function hasDraft() {
    if (state.pendingResult) return false;
    return (!state.sessionId && (pickedList().length || state.title || state.context || state.provider))
      || state.draft.some(q => q.text || q.attachments.length || q.options.some(Boolean) || q.url)
      || (state.session && ["title", "context", "provider"].some(k => state[k] !== (state.session[k] || "")));
  }

  function mayLeave() {
    return !state.busy && !state.loadingAxes
      && (!hasDraft() || window.confirm(t("discard", "离开会丢失当前未提交的选择和问题。确定继续吗？")));
  }

  function newInterview() {
    if (!mayLeave()) return;
    if (state.pendingResult) rememberJob("");
    Object.assign(state, {
      session: null, sessionId: "", pendingResult: "", title: "", context: "", provider: "", picked: {},
      mode: "agent", draft: newDraft(), sample: 5,
    });
    resetFilters();
    visit(1);
  }

  function render() {
    var panel = $("svPanel");
    if (!panel) return;
    syncChartLabels();
    $("svMobileActions").hidden = state.step !== 1 || state.busy || !!state.pendingResult;
    var ui = {t, tf, charts};
    if (state.pendingResult) {
      panel.innerHTML = gwHTML('<div class="sv-card">' + hint(t("saved", "采访已结束，结果已保存。"))
        + '<button class="btn" id="svRetryResult"' + (state.busy ? " disabled" : "") + ">"
        + esc(t("read_saved", "读取已保存的结果")) + "</button></div>");
    } else if (state.step === 1) panel.innerHTML = gwHTML(renderStep1());
    else if (state.step === 2) panel.innerHTML = gwHTML(renderStep2());
    else {
      panel.innerHTML = gwHTML(window.GAWorldSurveyResults.render(state.session, ui));
      window.GAWorldSurveyResults.bind(panel, state.session, ui);
      if (state.session.followup_blocked) {
        $("svFollowup").disabled = true;
        $("svFollowup").title = t("other_world", "请切换到原世界后再追问。");
      }
    }
    panel.inert = state.busy;
    document.querySelectorAll("#svSteps .step").forEach(btn => {
      var step = Number(btn.dataset.step);
      btn.classList.toggle("is-active", step === state.step);
      btn.disabled = !canVisit(step) && step !== state.step;
      if (step === state.step) btn.setAttribute("aria-current", "step");
      else btn.removeAttribute("aria-current");
    });
    renderBasket();
    renderCost();
    renderHistory();
    bindPanel();
  }

  /* ------------------------------------------------------------ bindings */

  function on(selector, event, handler) {
    Array.prototype.forEach.call(document.querySelectorAll(selector), function (el) {
      el.addEventListener(event, handler);
    });
  }

  function attr(el, name) {
    return el.getAttribute(name);
  }

  function pair(value) {
    var parts = String(value).split(":");
    return [Number(parts[0]), Number(parts[1])];
  }

  function bindPanel() {
    on("#svRetry", "click", () => loadRoster());
    on("#svRetryResult", "click", () => openSession(state.pendingResult));
    on(".sv-city > summary", "click", function (event) {
      var city = event.currentTarget.parentElement;
      cityExpansion.set(city.dataset.slug, !city.open);
    });
    on("[data-mode]", "click", function (event) {
      if (state.loadingAxes) return;
      state.mode = event.currentTarget.dataset.mode;
      cityExpansion.clear();
      setProgress("");
      render();
      document.querySelector('[data-mode="' + state.mode + '"]').focus({preventScroll: true});
    });
    [["svCity", "cityFilter"], ["svAge", "age"], ["svGender", "gender"]].forEach(([id, key]) => {
      on("#" + id, "change", event => {
        state[key] = event.currentTarget.value;
        cityExpansion.clear();
        cityLimits.clear();
        render();
        $(id).focus({preventScroll: true});
      });
    });
    on("#svReset", "click", () => { resetFilters(); render(); });
    on("#svSampleSize", "input", event => { state.sample = event.currentTarget.value; });
    on("#svSample", "click", sampleResidents);

    var query = $("svQuery");
    if (query) {
      // Replacing this node while an IME owns it cancels the candidate session.
      var composing = false;
      function updateQuery() {
        var start = query.selectionStart;
        var end = query.selectionEnd;
        var direction = query.selectionDirection;
        state.query = query.value;
        cityExpansion.clear();
        cityLimits.clear();
        render();
        var again = $("svQuery");
        if (again) {
          again.focus();
          again.setSelectionRange(start, end, direction);
        }
      }
      query.addEventListener("compositionstart", function () { composing = true; });
      query.addEventListener("compositionend", function () {
        composing = false;
        updateQuery();
      });
      query.addEventListener("input", function (event) {
        if (!composing && !event.isComposing) updateQuery();
      });
    }

    on("[data-sv-more]", "click", function (event) {
      var slug = event.currentTarget.closest(".sv-city").dataset.slug;
      var limit = cityLimits.get(slug) || ROSTER_PAGE;
      cityLimits.set(slug, limit + ROSTER_PAGE);
      render();
      var city = document.querySelector('.sv-city[data-slug="' + CSS.escape(slug) + '"]');
      city.querySelectorAll(".sv-person input")[limit]?.focus();
    });

    function cityBlock(el) {
      var slug = el.closest(".sv-city").dataset.slug;
      return candidates().find(block => block.group.slug === slug);
    }

    on("[data-uid]", "change", function (event) {
      var el = event.currentTarget;
      var uid = el.dataset.uid;
      var {group, rows} = cityBlock(el);
      if (state.picked[uid]) delete state.picked[uid];
      else {
        var row = rows.find(item => (item.uid || "agent:" + group.slug + ":" + item.ref) === uid);
        if (row) addRespondents([toRespondent(group, row)]);
      }
      render();
      document.querySelector('[data-uid="' + CSS.escape(uid) + '"]')?.focus({preventScroll: true});
    });

    on("[data-axis]", "change", function (event) {
      var checkbox = event.currentTarget;
      var axis = checkbox.dataset.axis;
      var axes = checkbox.checked ? state.axes.concat(axis) : state.axes.filter(value => value !== axis);
      if (!axes.length) {
        checkbox.checked = true;
        setProgress(t("need_axis", "请保留至少一个群体划分维度。"), 0, true);
        return;
      }
      loadRoster(axes);
    });

    on("[data-pick-all], [data-pick-cohorts]", "click", event => {
      var {group, rows} = cityBlock(event.currentTarget);
      if (state.mode === "agent") rows = rows.slice(0, cityLimits.get(group.slug) || ROSTER_PAGE);
      addRespondents(rows.map(row => toRespondent(group, row)));
      render();
    });

    on("[data-clear-city]", "click", event => {
      var slug = event.currentTarget.dataset.clearCity;
      pickedList().filter(item => item.city === slug).forEach(item => { delete state.picked[item.uid]; });
      render();
    });
    on("[data-unpick]", "click", event => {
      delete state.picked[event.currentTarget.dataset.unpick];
      render();
    });
    on("#svClearAll", "click", () => { state.picked = {}; render(); });

    /* --- question editor --- */

    on("[data-text]", "input", function (event) {
      state.draft[Number(attr(event.currentTarget, "data-text"))].text = event.currentTarget.value;
      renderCost();
    });

    on("[data-kind]", "click", function (event) {
      var el = event.currentTarget;
      state.draft[Number(attr(el, "data-q"))].kind = attr(el, "data-kind");
      render();
    });

    on("[data-drop-q]", "click", function (event) {
      state.draft.splice(Number(attr(event.currentTarget, "data-drop-q")), 1);
      if (!state.draft.length) state.draft = newDraft();
      render();
    });

    on("[data-option]", "input", function (event) {
      var parts = pair(attr(event.currentTarget, "data-option"));
      state.draft[parts[0]].options[parts[1]] = event.currentTarget.value;
    });

    on("[data-add-option]", "click", function (event) {
      state.draft[Number(attr(event.currentTarget, "data-add-option"))].options.push("");
      render();
    });

    on("[data-drop-option]", "click", function (event) {
      var parts = pair(attr(event.currentTarget, "data-drop-option"));
      state.draft[parts[0]].options.splice(parts[1], 1);
      render();
    });

    on("[data-multi]", "change", function (event) {
      state.draft[Number(attr(event.currentTarget, "data-multi"))].multi =
        event.currentTarget.checked;
    });

    on("[data-url]", "input", event => {
      state.draft[Number(event.currentTarget.dataset.url)].url = event.currentTarget.value;
    });
    on("[data-add-url]", "click", event => attachURL(Number(event.currentTarget.dataset.addUrl)));

    on("[data-up], [data-down]", "click", event => {
      var button = event.currentTarget;
      var from = Number(button.dataset.up ?? button.dataset.down);
      var to = from + (button.hasAttribute("data-up") ? -1 : 1);
      state.draft.splice(to, 0, state.draft.splice(from, 1)[0]);
      render();
      document.querySelector('[data-text="' + to + '"]').focus();
    });

    on("[data-image]", "change", function (event) {
      var index = Number(attr(event.currentTarget, "data-image"));
      var file = event.currentTarget.files && event.currentTarget.files[0];
      if (!file) return;
      var question = state.draft[index];
      var reader = new FileReader();
      var sizeError = t("image_size", "图片过大，请选择不超过 5 MiB 的图片。");
      if (file.size > 5 * 1024 * 1024) return setProgress(sizeError, 0, true);
      state.busy = true;
      setProgress(t("reading_image", "正在读取图片…"), 0.5);
      render();
      reader.onerror = () => fail(t("image_failed", "无法读取图片，请重试。"));
      reader.onload = function () {
        if (reader.result.length > 8000000) return fail(sizeError);
        question.attachments.push({kind: "image", value: reader.result, caption: "", name: file.name});
        state.busy = false;
        setProgress("");
        render();
      };
      reader.readAsDataURL(file);
    });

    on("[data-caption]", "input", function (event) {
      var parts = pair(attr(event.currentTarget, "data-caption"));
      state.draft[parts[0]].attachments[parts[1]].caption = event.currentTarget.value;
    });

    on("[data-drop-attach]", "click", function (event) {
      var parts = pair(attr(event.currentTarget, "data-drop-attach"));
      state.draft[parts[0]].attachments.splice(parts[1], 1);
      render();
    });

    var title = $("svTitle");
    if (title) title.addEventListener("input", function () { state.title = title.value; });
    var context = $("svContext");
    if (context) context.addEventListener("input", function () { state.context = context.value; });
    var provider = $("svProvider");
    if (provider) provider.addEventListener("change", function () { state.provider = provider.value; });

    var addQ = $("svAddQ");
    if (addQ) {
      addQ.addEventListener("click", function () {
        state.draft.push(newQuestion());
        render();
        document.querySelector('[data-text="' + (state.draft.length - 1) + '"]').focus();
      });
    }

    var run = $("svRun");
    if (run) run.addEventListener("click", startRound);

    var downloadBtn = $("svDownload");
    if (downloadBtn) downloadBtn.addEventListener("click", downloadReport);

    on("#svFollowup", "click", () => visit(2));
  }

  function validationError(input, message) {
    input.setCustomValidity(message);
    input.addEventListener("input", () => input.setCustomValidity(""), {once: true});
    input.reportValidity();
    input.focus();
    return false;
  }

  function attachURL(index) {
    var question = state.draft[index];
    var url = (question.url || "").trim();
    if (!url) return;
    var input = document.querySelector('[data-url="' + index + '"]');
    if (!/^https?:\/\//i.test(url) || !URL.canParse(url)) {
      return validationError(input, t("bad_url", "请输入完整的 http 或 https 网址。"));
    }
    question.attachments.push({kind: "url", value: url, caption: ""});
    question.url = "";
    render();
  }

  function validateDraft() {
    return state.draft.every((question, index) => {
      var text = document.querySelector('[data-text="' + index + '"]');
      if (!question.text.trim()) return validationError(text, t("empty_question", "请写下问题，或删除这道空题。"));
      if (question.url?.trim()) {
        return validationError(document.querySelector('[data-url="' + index + '"]'),
          t("pending_url", "请先添加这个网址，或清空网址输入框。"));
      }
      if (question.kind !== "choice") return true;
      var used = new Set();
      return question.options.every((option, oi) => {
        var value = option.trim().replace(/[ \t]+/g, " ");
        if (!value || used.has(value)) {
          return validationError(document.querySelector('[data-option="' + index + ":" + oi + '"]'),
            t("unique_options", "请输入非空且不重复的选项。"));
        }
        used.add(value);
        return true;
      });
    });
  }

  function questionPayload() {
    return state.draft
      .filter(function (question) { return question.text.trim(); })
      .map(function (question) {
        var payload = {
          text: question.text.trim(),
          kind: question.kind,
          multi: question.kind === "choice" && !!question.multi,
          attachments: question.attachments.map(function (item) {
            return { kind: item.kind, value: item.value, caption: item.caption || "" };
          }),
        };
        if (question.kind === "choice") {
          payload.options = question.options
            .map(function (option) { return option.trim(); })
            .filter(Boolean);
        }
        return payload;
      });
  }

  function startRound() {
    if (state.busy) return;
    if (!validateDraft()) return;
    var questions = questionPayload();
    if (!questions.length) return fail(t("need_question", "至少写一个问题。"));
    var picked = pickedList();
    if (!picked.length) return fail(t("need_respondent", "还没有选受访者。"));

    var payload = {
      questions: questions,
      title: state.title,
      context: state.context,
      provider: state.provider,
    };
    // A follow-up round reuses the session's own respondents; sending them
    // again would let a changed basket silently redefine who is in the
    // sample halfway through a series.
    if (state.sessionId) payload.session_id = state.sessionId;
    else payload.respondents = picked;

    state.busy = true;
    setProgress(t("validating", "正在校验…"), 0.02);
    render();
    api("POST", "/api/interview/run", payload).then(function (res) {
      if (res.retryable) {
        setProgress(t("submission_unknown", "提交结果尚未确认，正在查找已有采访任务；请勿重复提交。"), 0);
        resumeJob(true);
        return;
      }
      if (res.error) return fail(res.error);
      setProgress(tf("starting", "开始采访，共 {n} 次提问…", { n: res.plan.calls }), 0.05);
      poll(res.job_id);
    });
  }

  function poll(jobId) {
    state.busy = true;
    rememberJob(jobId);
    render();
    window.GAWorldSurveyJobs.followJob({
      jobId: jobId, request: api,
      onProgress: function (job) { setProgress(job.message, job.progress); },
      onRetry: function (progress) {
        setProgress(t("reconnecting", "连接暂时中断，正在重新连接已有采访任务；请勿重复提交。"), progress);
      },
      onDone: function (result) {
        // The round has already run. A failed read must offer a GET retry
        // instead of restoring a clickable submission with the same draft.
        state.pendingResult = result.session_id;
        openSession(result.session_id);
        loadHistory();
      },
      onFail: function (message) { rememberJob(""); fail(message); },
    });
  }

  function resumeJob(uncertain) {
    var id = pendingJob();
    if (id) {
      setProgress(t("resuming", "正在恢复已有采访的进度…"), 0);
      poll(id);
      return;
    }
    // Also recover a run whose POST succeeded but its response never reached the browser.
    state.busy = true;
    return api("GET", "/api/interview/jobs").then(function (payload) {
      if (payload.retryable) {
        setProgress(t("reconnecting", "连接暂时中断，正在重新连接已有采访任务；请勿重复提交。"), 0);
        setTimeout(() => resumeJob(uncertain), 5000);
        return;
      }
      if (payload.error) return fail(payload.error);
      var active = (payload.jobs || []).filter(function (job) { return job.status === "running"; });
      if (active.length) poll(active[0].id);
      else {
        state.busy = false;
        if (!uncertain) setProgress("");
        else setProgress(t("check_history", "未找到运行中的采访。请先检查历史记录，再决定是否重新提交。"), 0, true);
        render();
      }
    });
  }

  function openSession(sessionId) {
    state.busy = true;
    setProgress(t("loading", "正在加载…"), 0.95);
    render();
    return api("GET", "/api/interview/sessions/" + encodeURIComponent(sessionId)).then(function (session) {
      if (session.error || !session.id) {
        fail(session.error || t("task_lost", "任务丢失了。"));
        return false;
      }
      state.session = session;
      state.sessionId = session.id;
      if (state.pendingResult) {
        rememberJob("");
        state.pendingResult = "";
      }
      state.draft = newDraft();
      state.title = session.title || "";
      state.context = session.context || "";
      state.provider = session.provider || "";
      state.picked = {};
      (session.respondents || []).forEach(respondent => { state.picked[respondent.uid] = respondent; });
      state.busy = false;
      visit(3);
      return true;
    });
  }

  function downloadReport() {
    if (!state.sessionId || state.busy) return;
    var sessionId = state.sessionId;
    var button = $("svDownload");
    button.disabled = true;
    setProgress(t("preparing_doc", "正在准备文档…"), 0.5);
    api("GET", "/api/interview/sessions/" + encodeURIComponent(sessionId) + "/export").then(function (res) {
      button.disabled = false;
      if (res.error) {
        if (button.isConnected) setProgress(res.error, 0, true);
        return;
      }
      saveFile(res.filename, res.markdown);
      if (!button.isConnected) return;
      setProgress(
        tf("downloaded", "已下载 {filename}（{kb}KB）", {
          filename: res.filename,
          kb: Math.round(res.bytes / 1024),
        }),
        1
      );
    });
  }

  function saveFile(filename, text) {
    var blob = new Blob([text], { type: "text/markdown;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = gwURL(url);
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    setTimeout(function () { URL.revokeObjectURL(url); }, 0);
  }

  /* ----------------------------------------------------------------- load */

  function loadRoster(axes) {
    var path = "/api/interview/roster";
    state.rosterError = "";
    if (axes) {
      path += "?axes=" + encodeURIComponent(axes.join(","));
      state.loadingAxes = true;
      setProgress("");
    }
    render();
    return api("GET", path).then(function (payload) {
      state.loadingAxes = false;
      if (payload.error) {
        if (axes) setProgress(payload.error, 0, true);
        else state.rosterError = payload.error;
      } else {
        // Cohort ids are positional. Commit the new partition and clear old
        // cohorts together only when the server has returned a usable roster.
        if (axes) pickedList().filter(item => item.kind === "cohort").forEach(item => {
          delete state.picked[item.uid];
        });
        state.roster = payload;
        state.axes = (payload.selected_axes || axes || []).slice();
      }
      render();
    });
  }

  function loadHistory() {
    return api("GET", "/api/interview/sessions").then(function (payload) {
      if (payload.error) return;
      state.history = payload.sessions || [];
      renderHistory();
    });
  }

  function init() {
    $("svWriteQuestions").addEventListener("click", () => visit(2));
    $("svSelectedCount").addEventListener("click", function () {
      $("svBasket").scrollIntoView({block: "center"});
      $("svBasket").focus({preventScroll: true});
    });
    $("svNew").addEventListener("click", newInterview);
    $("svHistoryShortcut").addEventListener("click", () => {
      $("svArchive").scrollIntoView({block: "center"});
      $("svArchive").focus({preventScroll: true});
    });
    $("svHistoryQuery").addEventListener("input", filterHistory);
    $("svHistory").addEventListener("click", event => {
      var button = event.target.closest("[data-open-session]");
      if (!button) return;
      var id = button.dataset.openSession;
      if (!state.pendingResult && id === state.sessionId) return visit(3);
      if (mayLeave()) openSession(id);
    });
    $("svCost").addEventListener("click", event => {
      if (event.target.id !== "svDedupe" || state.sessionId || state.busy) return;
      overlaps(pickedList()).forEach(item => { delete state.picked[item.uid]; });
      render();
    });
    on("#svSteps .step", "click", event => visit(Number(event.currentTarget.dataset.step)));
    document.addEventListener("locale-changed", render);
    resumeJob();
    loadRoster();
    loadHistory();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  // Exposed for the headless render test (site/dashboard/survey.test.js).
  window.__gaworldSurvey = { state: state, render: render, t: t };
})();
