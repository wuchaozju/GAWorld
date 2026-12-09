
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
/* 群体采访 — 跨城市问一群智能体同一个问题。
 *
 * 三步：选受访者 → 出题 → 看结果（然后可以追问，或下载完整 Markdown）。
 *
 * 几个刻意的设计：
 *
 * - 受访者名单、城市、群体划分维度、可用模型全部来自 `GET /api/interview/roster`，
 *   这里不再抄第二份。一次请求拿齐，首屏不用等两个来回。
 * - 图表与统计块在 survey-charts.js 里，纯函数、无 DOM，可以用 node 单独测。
 *   site/dashboard 没有构建步骤，也不 vendored 图表库。
 * - 开跑前先让后端 plan 一次，把「要问多少人、多少次调用」显示出来。80 人 × 5 题
 *   是 400 次模型调用，用户有权在花掉它之前看到这个数。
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
  var ALL_CITIES = "\u0000all";

  /** i18n with an inline Chinese fallback. */
  function t(key, fallback) {
    if (typeof window.__ !== "function") return fallback;
    var value = window.__("survey." + key);
    return value && value !== "survey." + key ? value : fallback;
  }

  function tf(key, fallback, params) {
    var text = t(key, fallback);
    Object.keys(params || {}).forEach(function (name) {
      text = text.split("{" + name + "}").join(String(params[name]));
    });
    return text;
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
    draft: newDraft(),
    title: "",
    context: "",
    provider: "",
    session: null,
    sessionId: "",
    history: [],
    busy: false,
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
    return city.slug ? city.name : t("default_world", "默认世界");
  }

  /** Hand the pure renderer its display strings. Re-run on locale change. */
  function syncChartLabels() {
    var axes = {};
    Object.keys(charts.AXIS_LABELS).forEach(function (axis) {
      axes[axis] = axisLabel(axis);
    });
    charts.setLabels({
      defaultCity: t("default_world", "默认世界"),
      axes: axes,
      kinds: { open: kindLabel("open"), choice: kindLabel("choice"), boolean: kindLabel("boolean") },
      round: t("round_n", "第 {n} 轮"),
      noSummary: t("no_summary", "（未生成摘要）"),
      breakdownBy: t("breakdown_by", "按{axis}拆分"),
      people: t("people_unit", "人"),
      coverage: {
        answered: t("cov_answered", "有效回答 {n} 份"),
        people: t("cov_people", "代表 {n} 人"),
        unparsed: t("cov_unparsed", "{n} 份未按题型作答，未计入统计"),
        missing: t("cov_missing", "{n} 份缺失或出错"),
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
    setProgress("❌ " + message, 0, true);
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

  function toggle(respondent) {
    if (state.picked[respondent.uid]) delete state.picked[respondent.uid];
    else state.picked[respondent.uid] = respondent;
    render();
  }

  function agentRespondent(group, row) {
    // City-qualified: populations are generated from one name pool, so a
    // cross-city pick routinely lands two residents with the same name, and
    // an unqualified label makes the transcript unreadable. Mirrors
    // gaworld/interview/roster.py's label.
    var label = row.name + "（" + row.age + "·" + row.gender + "）";
    return {
      kind: "agent",
      city: group.slug,
      ref: row.ref,
      label: group.slug ? cityName(group) + "·" + label : label,
      size: 1,
      uid: "agent:" + group.slug + ":" + row.ref,
      demographics: {
        city: group.slug || "default",
        age_band: row.age_band,
        gender: row.gender,
        hukou: row.hukou,
        district: row.district,
      },
    };
  }

  function visibleGroups() {
    var groups = (state.roster && state.roster.groups) || [];
    if (state.cityFilter === ALL_CITIES) return groups;
    return groups.filter(function (group) {
      return group.slug === state.cityFilter;
    });
  }

  function matches(row) {
    var query = state.query.trim();
    if (!query) return true;
    return [row.name, row.job, row.hukou, row.district, row.ref].join(" ").indexOf(query) >= 0;
  }

  function findGroup(slug) {
    return ((state.roster && state.roster.groups) || []).filter(function (group) {
      return group.slug === slug;
    })[0];
  }

  function findRespondent(uid) {
    if (state.picked[uid]) return state.picked[uid];
    var groups = (state.roster && state.roster.groups) || [];
    for (var i = 0; i < groups.length; i++) {
      var group = groups[i];
      var cohorts = group.cohorts || [];
      for (var c = 0; c < cohorts.length; c++) {
        if (cohorts[c].uid === uid) return cohorts[c];
      }
      var agents = group.agents || [];
      for (var a = 0; a < agents.length; a++) {
        var candidate = agentRespondent(group, agents[a]);
        if (candidate.uid === uid) return candidate;
      }
    }
    return null;
  }

  /* ------------------------------------------------------------- step 1 */

  function renderStep1() {
    if (!state.roster) {
      return '<div class="sv-card">' + hint(t("loading_roster", "正在读取城市与居民…")) + "</div>";
    }
    var cityOptions = [
      '<option value="' + ALL_CITIES + '"'
      + (state.cityFilter === ALL_CITIES ? " selected" : "") + ">"
      + esc(t("all_cities", "全部城市")) + "</option>",
    ].concat(
      (state.roster.cities || []).map(function (city) {
        return (
          '<option value="' + esc(city.slug) + '"'
          + (city.slug === state.cityFilter ? " selected" : "") + ">"
          + esc(cityName(city)) + "（" + city.count + "）</option>"
        );
      })
    );

    var axisBoxes = (state.roster.axes || []).map(function (axis) {
      var on = state.axes.indexOf(axis) >= 0;
      return (
        '<label class="sv-chip"><input type="checkbox" data-axis="' + esc(axis) + '"'
        + (on ? " checked" : "") + " /> " + esc(axisLabel(axis)) + "</label>"
      );
    });

    var blocks = visibleGroups().map(function (group) {
      var rows = (group.agents || []).filter(matches);
      var shown = rows.slice(0, cityLimits.get(group.slug) || ROSTER_PAGE);
      var agentRows = shown.map(function (row) {
        var respondent = agentRespondent(group, row);
        var on = !!state.picked[respondent.uid];
        return (
          '<label class="sv-person' + (on ? " is-on" : "") + '">'
          + '<input type="checkbox" data-uid="' + esc(respondent.uid) + '"' + (on ? " checked" : "") + " />"
          + '<span class="sv-person-name">' + esc(row.name) + "</span>"
          + '<span class="sv-person-meta">'
          + esc(row.age + " · " + row.gender + " · " + row.hukou) + "</span>"
          + '<span class="sv-person-job">' + esc(row.job || "") + "</span>"
          + "</label>"
        );
      });
      var cohortRows = (group.cohorts || []).map(function (cohort) {
        var on = !!state.picked[cohort.uid];
        var tags = Object.keys(cohort.demographics || {})
          .filter(function (key) { return key !== "city"; })
          .map(function (key) { return axisLabel(key) + "=" + cohort.demographics[key]; })
          .join("，");
        return (
          '<label class="sv-cohort' + (on ? " is-on" : "") + '">'
          + '<input type="checkbox" data-uid="' + esc(cohort.uid) + '"' + (on ? " checked" : "") + " />"
          + '<span class="sv-person-name">' + esc(tags || cohort.ref) + "</span>"
          + '<span class="sv-person-meta">'
          + esc(tf("represents_n", "代表 {n} 人", { n: Number(cohort.size || 0) })) + "</span>"
          + "</label>"
        );
      });
      var hidden = rows.length - shown.length;
      var expanded = state.cityFilter !== ALL_CITIES || (state.query.trim() && rows.length)
        || !window.matchMedia("(max-width: 700px)").matches;
      if (cityExpansion.has(group.slug)) expanded = cityExpansion.get(group.slug);
      return (
        '<details class="sv-city" data-slug="' + esc(group.slug) + '"' + (expanded ? " open" : "") + ">"
        + "<summary>" + esc(cityName(group))
        + '<span class="sv-tag">'
        + esc(tf("n_selectable", "{n} 人可选", { n: rows.length })) + "</span></summary>"
        + '<div class="sv-city-actions">'
        + '<button class="btn tiny" data-pick-all="' + esc(group.slug) + '">'
        + esc(t("pick_page", "全选本页个体")) + "</button>"
        + '<button class="btn tiny ghost" data-pick-cohorts="' + esc(group.slug) + '">'
        + esc(t("pick_cohorts", "选全部群体智能体")) + "</button>"
        + '<button class="btn tiny ghost" data-clear-city="' + esc(group.slug) + '">'
        + esc(t("clear_city", "清空本城")) + "</button>"
        + "</div>"
        + (cohortRows.length
          ? '<h5 class="sv-subhead">'
            + esc(t("cohorts_head", "群体智能体（一次回答代表整群人）")) + "</h5>"
            + '<div class="sv-cohorts">' + cohortRows.join("") + "</div>"
          : "")
        + '<h5 class="sv-subhead">' + esc(t("agents_head", "个体居民")) + "</h5>"
        + '<div class="sv-people">'
        + (agentRows.join("") || hint(t("no_match", "没有匹配的居民。")))
        + "</div>"
        + (hidden > 0
          ? '<button class="btn tiny ghost" data-sv-more>'
            + esc(tf("show_more", "还有 {n} 人，展开更多", { n: hidden })) + "</button>"
          : "")
        + "</details>"
      );
    });

    return (
      '<div class="sv-card">'
      + "<h3>" + esc(t("step1_title", "1 · 选受访者")) + "</h3>"
      + hint(t("step1_hint", "可以跨城市混选。群体智能体按下面的维度划分，一位群体智能体代表整群人回答一次。"))
      + '<div class="sv-filters">'
      + '<label class="sv-field"><span>' + esc(t("city", "城市")) + "</span>"
      + '<select id="svCity">' + cityOptions.join("") + "</select></label>"
      + '<label class="sv-field"><span>' + esc(t("search", "搜索")) + "</span>"
      + '<input id="svQuery" placeholder="' + esc(t("search_ph", "姓名 / 职业 / 户籍"))
      + '" value="' + esc(state.query) + '" /></label>'
      + "</div>"
      + '<div class="sv-axes"><span class="sv-axes-label">'
      + esc(t("axes_label", "群体划分维度")) + "</span>" + axisBoxes.join("") + "</div>"
      + (blocks.join("")
        || hint(t("no_population", "这些城市里还没有居民，先去「城市」或「人口与群体」生成。")))
      + "</div>"
    );
  }

  /* ------------------------------------------------------------- step 2 */

  function renderQuestionEditor(question, index) {
    var kindButtons = KINDS.map(function (kind) {
      return (
        '<button class="btn tiny' + (question.kind === kind ? "" : " ghost")
        + '" data-kind="' + kind + '" data-q="' + index + '">' + esc(kindLabel(kind)) + "</button>"
      );
    }).join("");

    var optionRows = "";
    if (question.kind === "choice") {
      optionRows =
        '<div class="sv-options">'
        + question.options.map(function (option, oi) {
          return (
            '<div class="sv-option-row">'
            + '<input data-option="' + index + ":" + oi + '" value="' + esc(option)
            + '" placeholder="' + esc(tf("option_n", "选项 {n}", { n: oi + 1 })) + '" />'
            + '<button class="btn tiny ghost" data-drop-option="' + index + ":" + oi + '">×</button>'
            + "</div>"
          );
        }).join("")
        + '<div class="sv-option-foot">'
        + '<button class="btn tiny ghost" data-add-option="' + index + '">'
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
        + '<input data-caption="' + index + ":" + ai + '" value="' + esc(item.caption)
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
      + '<button class="btn tiny ghost" data-drop-q="' + index + '">'
      + esc(t("delete", "删除")) + "</button>"
      + "</header>"
      + '<textarea data-text="' + index + '" rows="2" placeholder="'
      + esc(t("question_ph", "把问题写在这里")) + '">' + esc(question.text) + "</textarea>"
      + optionRows
      + '<div class="sv-attachments">' + attachmentRows
      + '<div class="sv-attach-add">'
      + '<input data-url="' + index + '" placeholder="'
      + esc(t("url_ph", "附一个网址（会抓取正文放进提问）")) + '" />'
      + '<button class="btn tiny ghost" data-add-url="' + index + '">'
      + esc(t("add_url", "加网址")) + "</button>"
      + '<label class="btn tiny ghost sv-upload">' + esc(t("add_image", "加图片"))
      + '<input type="file" accept="image/*" data-image="' + index + '" hidden /></label>'
      + "</div></div>"
      + "</article>"
    );
  }

  function renderStep2() {
    var picked = pickedList();
    var providers = ['<option value="">' + esc(t("route_by_config", "按配置路由")) + "</option>"].concat(
      ((state.roster && state.roster.providers) || []).map(function (provider) {
        var label = provider.name + (provider.model ? "（" + provider.model + "）" : "");
        return (
          '<option value="' + esc(provider.name) + '"'
          + (provider.name === state.provider ? " selected" : "") + ">" + esc(label) + "</option>"
        );
      })
    );
    return (
      '<div class="sv-card">'
      + "<h3>" + esc(t("step2_title", "2 · 出题")) + "</h3>"
      + hint(t("step2_hint", "每位受访者会按顺序逐题作答，答后面的题时看得见自己前面的回答。选择题和是非题的结果会被统计；开放题会生成摘要。"))
      + '<label class="sv-field wide"><span>' + esc(t("title_label", "这次采访的标题")) + "</span>"
      + '<input id="svTitle" value="' + esc(state.title) + '" placeholder="'
      + esc(t("title_ph", "例如：地铁延伸线意见调查")) + '" /></label>'
      + '<label class="sv-field wide"><span>'
      + esc(t("context_label", "访谈背景（可选，所有问题共用）")) + "</span>"
      + '<textarea id="svContext" rows="2" placeholder="'
      + esc(t("context_ph", "例如：市里打算把 5 号线延到城西")) + '">' + esc(state.context)
      + "</textarea></label>"
      + '<label class="sv-field"><span>' + esc(t("model_label", "回答用的模型")) + "</span>"
      + '<select id="svProvider">' + providers.join("") + "</select></label>"
      + '<div class="sv-questions">' + state.draft.map(renderQuestionEditor).join("") + "</div>"
      + '<div class="sv-question-foot">'
      + '<button class="btn ghost" id="svAddQ">' + esc(t("add_question", "+ 再加一个问题")) + "</button>"
      + '<button class="btn primary" id="svRun"' + (picked.length && !state.busy ? "" : " disabled") + ">"
      + esc(state.sessionId ? t("run_followup", "追问这一轮") : t("run_start", "开始采访")) + "</button>"
      + "</div>"
      + (picked.length ? "" : hint(t("pick_first", "还没有选受访者，先回第 1 步。")))
      + "</div>"
    );
  }

  /* ------------------------------------------------------------- step 3 */

  function renderTranscripts(session) {
    var byId = {};
    (session.questions || []).forEach(function (question) { byId[question.id] = question; });
    var stored = session.transcripts || {};
    return (session.respondents || []).map(function (respondent) {
      var entry = stored[respondent.uid];
      if (!entry) return "";
      if (entry.error) {
        return (
          '<details class="sv-transcript is-error"><summary>' + esc(respondent.label)
          + '<span class="sv-tag">' + esc(t("no_answer", "未作答")) + "</span></summary>"
          + hint(entry.error) + "</details>"
        );
      }
      var answers = (entry.answers || []).map(function (answer) {
        var question = byId[answer.question_id] || { text: answer.question_id };
        var said = [];
        if (answer.choice && answer.choice.length) {
          said.push(
            "<b>"
            + esc(tf("chose_x", "选择：{options}", { options: answer.choice.join("、") }))
            + "</b>"
          );
        } else if (answer.boolean === true || answer.boolean === false) {
          said.push(
            "<b>"
            + esc(tf("answered_x", "回答：{value}", {
              value: answer.boolean ? t("yes", "是") : t("no", "否"),
            }))
            + "</b>"
          );
        }
        if (answer.text) said.push(esc(answer.text));
        if (answer.error) {
          said.push(
            '<i class="sv-warn">'
            + esc(tf("errored_x", "出错：{error}", { error: answer.error }))
            + "</i>"
          );
        }
        if (answer.unparsed && !answer.error) {
          said.push('<i class="sv-warn">' + esc(t("unparsed", "未按题型解析，未计入统计")) + "</i>");
        }
        if (answer.degraded) {
          said.push(
            '<i class="sv-warn">'
            + esc(tf("degraded_x", "材料降级：{note}", { note: answer.degraded }))
            + "</i>"
          );
        }
        return (
          '<div class="sv-qa"><p class="sv-qa-q">' + esc(question.text) + "</p>"
          + '<p class="sv-qa-a">' + (said.join("<br />") || esc(t("empty_answer", "（空回答）")))
          + "</p></div>"
        );
      });
      return (
        '<details class="sv-transcript"><summary>' + esc(respondent.label)
        + '<span class="sv-tag">'
        + esc(respondent.kind === "cohort" ? t("cohort", "群体智能体") : t("individual", "个体"))
        + " · " + esc(tf("represents_n", "代表 {n} 人", { n: Number(respondent.size || 1) }))
        + "</span></summary>" + answers.join("") + "</details>"
      );
    }).join("");
  }

  function renderStep3() {
    var session = state.session;
    if (!session) {
      return '<div class="sv-card">'
        + hint(t("no_results", "还没有结果。先在第 2 步开始一次采访。")) + "</div>";
    }
    var analysis = session.analysis || {};
    var failures = analysis.failures || [];
    return (
      '<div class="sv-card">'
      + '<header class="sv-result-top">'
      + "<h3>" + esc(tf("step3_title_named", "3 · 结果：{title}", {
        title: session.title || t("untitled", "未命名采访"),
      })) + "</h3>"
      + '<div class="sv-result-actions">'
      + '<button class="btn" id="svDownload">' + esc(t("download", "下载完整 Markdown")) + "</button>"
      + '<button class="btn ghost" id="svFollowup">' + esc(t("followup", "继续追问")) + "</button>"
      + "</div></header>"
      + hint(tf(
        "result_meta",
        "受访者 {respondents} 位（个体 {individuals}，群体智能体 {cohorts}），代表 {people} 人；共 {questions} 个问题、{rounds} 轮。",
        {
          respondents: Number(analysis.respondents || 0),
          individuals: Number(analysis.individuals || 0),
          cohorts: Number(analysis.cohorts || 0),
          people: Number(analysis.people || 0),
          questions: (session.questions || []).length,
          rounds: (session.rounds || []).length,
        }
      ))
      + (failures.length
        ? '<p class="sv-warn">'
          + esc(tf("city_failed_x", "有城市没问到：{cities}", { cities: failures.join("；") }))
          + "</p>"
        : "")
      + '<div class="sv-results">'
      + (analysis.questions || []).map(function (entry, index) {
        return charts.questionBlock(entry, index + 1);
      }).join("")
      + "</div>"
      + "<h4>" + esc(t("all_answers", "全部回答")) + "</h4>"
      + '<div class="sv-transcripts">' + renderTranscripts(session) + "</div>"
      + "</div>"
    );
  }

  /* ----------------------------------------------------------- side rail */

  function renderBasket() {
    var el = $("svBasket");
    if (!el) return;
    var picked = pickedList();
    var groups = picked.filter(function (item) { return item.kind === "cohort"; }).length;
    $("svSelectedCount").textContent = tf("selected_total", "已选 {a} 人 · {b} 组", { a: picked.length - groups, b: groups });
    $("svWriteQuestions").disabled = !picked.length;
    if (!picked.length) {
      el.innerHTML = gwHTML(hint(t("nobody_picked", "还没选人。")));
      return;
    }
    var rows = picked.map(function (item) {
      return (
        '<div class="sv-basket-row"><span>' + esc(item.label) + "</span>"
        + '<button class="btn tiny ghost" data-unpick="' + esc(item.uid) + '">×</button></div>'
      );
    });
    if (picked.length > 12) {
      var rest = rows.splice(12);
      rows.push("<details><summary>" + esc(tf("and_n_more", "…以及另外 {n} 位", { n: rest.length }))
        + "</summary>" + rest.join("") + "</details>");
    }
    rows.push('<button class="btn tiny ghost" id="svClearAll">' + esc(t("clear_all", "清空全部")) + "</button>");
    el.innerHTML = gwHTML(rows.join(""));
  }

  function renderCost() {
    var el = $("svCost");
    if (!el) return;
    var summary = charts.costSummary(
      pickedList(),
      state.draft.filter(function (question) { return question.text.trim(); })
    );
    el.innerHTML =
      gwHTML('<ul class="sv-cost-list">'
      + "<li>" + esc(t("cost_respondents", "受访者")) + " <b>" + summary.respondents + "</b> "
      + esc(tf("cost_split", "（个体 {a}，群体 {b}）", { a: summary.individuals, b: summary.cohorts }))
      + "</li>"
      + "<li>" + esc(t("cost_people", "代表人数")) + " <b>" + summary.people + "</b></li>"
      + "<li>" + esc(t("cost_questions", "问题")) + " <b>" + summary.questions + "</b></li>"
      + "<li>" + esc(t("cost_calls", "模型调用")) + " <b>" + summary.calls + "</b></li>"
      + "</ul>");
  }

  function renderHistory() {
    var el = $("svHistory");
    if (!el) return;
    if (!state.history.length) {
      el.innerHTML = gwHTML(hint(t("no_history", "还没有历史记录。")));
      return;
    }
    // The list scrolls on its own now, so it may show every session instead
    // of only the newest few; the count says how many there are in all.
    el.innerHTML = gwHTML(state.history.map(function (row) {
      return (
        '<div class="sv-history-row">'
        + '<button class="btn tiny ghost" data-open-session="' + esc(row.id) + '">'
        + esc(row.title || row.id) + "</button>"
        + '<span class="sv-hint">'
        + esc(tf("history_meta", "{r} 人 · {q} 题 · {n} 轮", {
          r: Number(row.respondents || 0),
          q: Number(row.questions || 0),
          n: Number(row.rounds || 1),
        }))
        + "</span></div>"
      );
    }).join("") + '<p class="sv-hint">' + esc(tf("history_count", "共 {n} 次采访记录", { n: state.history.length })) + "</p>");
  }

  function renderTopMeta() {
    var el = $("svTopMeta");
    if (!el) return;
    var cities = (state.roster && state.roster.cities) || [];
    var total = cities.reduce(function (acc, city) { return acc + Number(city.count || 0); }, 0);
    el.innerHTML =
      gwHTML('<span class="sv-meta-pill">' + esc(tf("n_cities", "{n} 座城市", { n: cities.length })) + "</span>"
      + '<span class="sv-meta-pill">' + esc(tf("n_residents", "{n} 位可采访居民", { n: total })) + "</span>"
      + (state.sessionId
        ? '<span class="sv-meta-pill is-live">'
          + esc(tf("session_x", "会话 {id}", { id: state.sessionId })) + "</span>"
        : ""));
  }

  /* -------------------------------------------------------------- render */

  function render() {
    var panel = $("svPanel");
    if (!panel) return;
    syncChartLabels();
    $("svMobileActions").hidden = state.step !== 1;
    if (state.step === 1) panel.innerHTML = gwHTML(renderStep1());
    else if (state.step === 2) panel.innerHTML = gwHTML(renderStep2());
    else panel.innerHTML = gwHTML(renderStep3());

    Array.prototype.forEach.call(document.querySelectorAll("#svSteps .step"), function (btn) {
      btn.classList.toggle("is-active", Number(btn.getAttribute("data-step")) === state.step);
    });
    renderBasket();
    renderCost();
    renderHistory();
    renderTopMeta();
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
    on(".sv-city > summary", "click", function (event) {
      var city = event.currentTarget.parentElement;
      cityExpansion.set(city.dataset.slug, !city.open);
    });
    var city = $("svCity");
    if (city) {
      city.addEventListener("change", function () {
        state.cityFilter = city.value;
        cityExpansion.delete(city.value);
        cityLimits.clear();
        render();
      });
    }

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

    on("[data-uid]", "change", function (event) {
      var found = findRespondent(attr(event.currentTarget, "data-uid"));
      if (found) {
        toggle(found);
        document.querySelector('[data-uid="' + CSS.escape(found.uid) + '"]')?.focus({preventScroll: true});
      }
    });

    on("[data-axis]", "change", function (event) {
      var axis = attr(event.currentTarget, "data-axis");
      var index = state.axes.indexOf(axis);
      if (index >= 0) state.axes.splice(index, 1);
      else state.axes.push(axis);
      if (!state.axes.length) {
        // The backend refuses an empty axis set (it would mean "one cohort
        // for the whole city"), so keep at least one selected.
        state.axes.push(axis);
        return;
      }
      // Cohort ids are positional within a partition, so a changed axis set
      // invalidates every cohort already picked.
      Object.keys(state.picked).forEach(function (uid) {
        if (state.picked[uid].kind === "cohort") delete state.picked[uid];
      });
      loadRoster();
    });

    on("[data-pick-all]", "click", function (event) {
      var group = findGroup(attr(event.currentTarget, "data-pick-all"));
      if (!group) return;
      (group.agents || []).filter(matches).slice(0, cityLimits.get(group.slug) || ROSTER_PAGE).forEach(function (row) {
        var respondent = agentRespondent(group, row);
        state.picked[respondent.uid] = respondent;
      });
      render();
    });

    on("[data-pick-cohorts]", "click", function (event) {
      var group = findGroup(attr(event.currentTarget, "data-pick-cohorts"));
      if (!group) return;
      (group.cohorts || []).forEach(function (cohort) {
        state.picked[cohort.uid] = cohort;
      });
      render();
    });

    on("[data-clear-city]", "click", function (event) {
      var slug = attr(event.currentTarget, "data-clear-city");
      Object.keys(state.picked).forEach(function (uid) {
        if (state.picked[uid].city === slug) delete state.picked[uid];
      });
      render();
    });

    on("[data-unpick]", "click", function (event) {
      delete state.picked[attr(event.currentTarget, "data-unpick")];
      render();
    });

    var clearAll = $("svClearAll");
    if (clearAll) {
      clearAll.addEventListener("click", function () {
        state.picked = {};
        render();
      });
    }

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

    on("[data-add-url]", "click", function (event) {
      var index = Number(attr(event.currentTarget, "data-add-url"));
      var input = document.querySelector('[data-url="' + index + '"]');
      var value = ((input && input.value) || "").trim();
      if (!value) return;
      state.draft[index].attachments.push({ kind: "url", value: value, caption: "" });
      render();
    });

    on("[data-image]", "change", function (event) {
      var index = Number(attr(event.currentTarget, "data-image"));
      var file = event.currentTarget.files && event.currentTarget.files[0];
      if (!file) return;
      var reader = new FileReader();
      reader.onload = function () {
        state.draft[index].attachments.push({
          kind: "image",
          value: String(reader.result || ""),
          caption: "",
          name: file.name,
        });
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
      });
    }

    var run = $("svRun");
    if (run) run.addEventListener("click", startRound);

    var downloadBtn = $("svDownload");
    if (downloadBtn) downloadBtn.addEventListener("click", downloadReport);

    var followup = $("svFollowup");
    if (followup) {
      followup.addEventListener("click", function () {
        state.draft = newDraft();
        state.step = 2;
        render();
      });
    }

    on("[data-open-session]", "click", function (event) {
      openSession(attr(event.currentTarget, "data-open-session"));
    });
  }

  /* -------------------------------------------------------------- actions */

  function questionPayload() {
    return state.draft
      .filter(function (question) { return question.text.trim(); })
      .map(function (question) {
        var payload = {
          text: question.text.trim(),
          kind: question.kind,
          multi: !!question.multi,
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
        resumeJob();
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
        state.busy = false;
        state.draft = newDraft();
        setProgress("", 0);
        openSession(result.session_id).then(function (opened) {
          if (opened) rememberJob("");
        });
        loadHistory();
      },
      onFail: function (message) { rememberJob(""); fail(message); },
    });
  }

  function resumeJob() {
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
        setTimeout(resumeJob, 5000);
        return;
      }
      if (payload.error) return fail(payload.error);
      var active = (payload.jobs || []).filter(function (job) { return job.status === "running"; });
      if (active.length) poll(active[0].id);
      else { state.busy = false; render(); }
    });
  }

  function openSession(sessionId) {
    return api("GET", "/api/interview/sessions/" + sessionId).then(function (session) {
      if (session.error) { fail(session.error); return false; }
      state.session = session;
      state.sessionId = session.id;
      state.title = session.title || state.title;
      state.context = session.context || state.context;
      state.provider = session.provider || state.provider;
      // Reinstate the session's own respondents so a follow-up asks the same
      // people even after a reload emptied the basket.
      state.picked = {};
      (session.respondents || []).forEach(function (respondent) {
        state.picked[respondent.uid] = respondent;
      });
      state.step = 3;
      render();
      return true;
    });
  }

  function downloadReport() {
    if (!state.sessionId) return;
    setProgress(t("preparing_doc", "正在准备文档…"), 0.5);
    api("GET", "/api/interview/sessions/" + state.sessionId + "/export").then(function (res) {
      if (res.error) return fail(res.error);
      saveFile(res.filename, res.markdown);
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

  function loadRoster() {
    var path = "/api/interview/roster";
    if (state.axes.length) path += "?axes=" + encodeURIComponent(state.axes.join(","));
    return api("GET", path).then(function (payload) {
      if (payload.error) return fail(payload.error);
      state.roster = payload;
      if (!state.axes.length) state.axes = (payload.selected_axes || []).slice();
      render();
    });
  }

  function loadHistory() {
    return api("GET", "/api/interview/sessions").then(function (payload) {
      if (payload.error) return;
      state.history = payload.sessions || [];
      // A full render, not just renderHistory(): the side-rail markup is
      // replaced wholesale, and only render() rebinds. Calling renderHistory()
      // alone leaves every history entry unclickable.
      render();
    });
  }

  function init() {
    $("svWriteQuestions").addEventListener("click", function () {
      document.querySelector('#svSteps [data-step="2"]').click();
      $("svSteps").scrollIntoView({block: "start"});
      document.querySelector('#svSteps [data-step="2"]').focus();
    });
    $("svSelectedCount").addEventListener("click", function () {
      $("svBasket").scrollIntoView({block: "center"});
      $("svBasket").focus({preventScroll: true});
    });
    Array.prototype.forEach.call(document.querySelectorAll("#svSteps .step"), function (btn) {
      btn.addEventListener("click", function () {
        state.step = Number(btn.getAttribute("data-step"));
        render();
      });
    });
    var prev = $("svPrev");
    if (prev) {
      prev.addEventListener("click", function () {
        state.step = Math.max(1, state.step - 1);
        render();
      });
    }
    var next = $("svNext");
    if (next) {
      next.addEventListener("click", function () {
        state.step = Math.min(3, state.step + 1);
        render();
      });
    }
    render();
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
