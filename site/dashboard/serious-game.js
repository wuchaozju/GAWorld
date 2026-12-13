
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
/* 研究工作台 · 严肃游戏 — 一段描述 → 一个可以开玩的回合制情景推演。
 *
 * 也管页面顶部的 Tab（实施方案 / 严肃游戏 / 政策仿真与优化 / 社会调查/实验拟合度 / 平行世界），当前 Tab 记在 ?tab= 里。
 *
 * 三种视图：
 *   - 设计：描述 → POST /api/research/games/design（后台任务）→ 游戏设计 + 座位配置；
 *   - 主持（?session=<id>）：研究者自己的面板，看得到所有角色的私密信息和居民的心里话，
 *     发真人座位链接，可以跳过未行动的玩家并结算本轮；
 *   - 玩家（?session=<id>&seat=<token>）：真人在自己的浏览器里只看到自己的角色，
 *     设计面板和侧栏都藏起来。
 * 对局没结束就每 2 秒轮询一次，居民行动、主持裁定都在服务器后台进行。
 */
(function () {
  "use strict";

  var POLL_MS = 2000;
  var JOB_POLL_MS = 1500;

  function t(key, fallback) {
    if (typeof window.__ !== "function") return fallback;
    var value = window.__("research." + key);
    return value && value !== "research." + key ? value : fallback;
  }

  function tf(key, fallback, params) {
    if (typeof window.__f === "function") {
      const value = window.__f("research." + key, params);
      if (value && value !== "research." + key) return value;
    }
    var text = fallback;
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

  function api(method, path, body) {
    var options = {
      method: method,
      headers: { "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    };
    // A preview is read-only even though its seat configuration requires a POST.
    var repeatable = (method === "GET" && path.indexOf("/api/research/games/jobs/") === 0) ||
      (method === "POST" && /^\/api\/research\/games\/[^/]+\/preview$/.test(path));
    function request(attempt) {
      return fetch(path, options).then(function (res) {
        if (repeatable && attempt < 2 && [502, 503, 504].indexOf(res.status) >= 0) {
          return new Promise(function (resolve) {
            setTimeout(resolve, 750 * (attempt + 1));
          }).then(function () { return request(attempt + 1); });
        }
        return res;
      });
    }
    return request(0)
      .then(function (res) {
        return res
          .json()
          .catch(function () {
            throw new Error("HTTP " + res.status);
          })
          .then(function (data) {
            if (!res.ok) {
              const error = new Error((data && data.error) || "HTTP " + res.status);
              error.status = res.status;
              throw error;
            }
            return data;
          });
      })
      .catch(function (err) {
        if (err instanceof TypeError) {
          throw new Error(tf("no_backend", "连不上后端：{error}", { error: err.message }));
        }
        throw err;
      });
  }

  var state = {
    providers: [],
    cities: [],
    residents: {},
    games: [],
    sessions: [],
    game: null,
    session: null,
    seat: "",
    pollTimer: null,
    busy: false,
    view: 0,
    request: 0,
    preview: null,
  };

  const roundUI = window.GAWorldGameRound?.({t, tf, esc, roleName, $});

  /* ------------------------------------------------------------------ tabs */

  function params() {
    return new URLSearchParams(window.location.search);
  }

  /* Each tab names its pane through aria-controls, so a new tab needs no
     change here. */
  function showTab(name) {
    var route = name;
    if (name === "governance") name = "organization-intelligence";
    document.querySelectorAll(".rw-tab").forEach(function (tab) {
      var on = tab.getAttribute("data-tab") === name;
      tab.tabIndex = on ? 0 : -1;
      tab.classList.toggle("is-active", on);
      if (on) {
        $("rwToolSelect").value = name;
        var heading = document.querySelector("h1.rw-default-intro");
        var sub = document.querySelector("p.rw-default-intro");
        heading.dataset.i18n = name === "plan" ? "research.headline" : tab.dataset.i18n;
        heading.textContent = name === "plan" ? t("headline", "设计仿真方案") : tab.textContent;
        if (name !== "forecast" && name !== "organization-intelligence") {
          var key = name === "plan" ? "sub" : "intro_" + name;
          sub.dataset.i18n = "research." + key;
          sub.textContent = t(key, name === "plan" ? "写下研究问题，或上传论文，生成可比较的实验方案。" : tab.textContent);
        }
      }
      tab.setAttribute("aria-selected", on ? "true" : "false");
      var pane = $(tab.getAttribute("aria-controls"));
      if (pane) pane.hidden = !on;
    });
    window.GAWorldResearchLinks.select(window.GAOrganizationWorkspace.activate(route));
  }

  /* ----------------------------------------------------------------- setup */

  function fillSelect(select, values, autoLabel) {
    select.innerHTML =
      gwHTML('<option value="0">' + esc(autoLabel) + "</option>" +
      values.map(function (n) {
        return '<option value="' + n + '">' + n + "</option>";
      }).join(""));
  }

  function fillProviders() {
    var select = $("sgProvider");
    var previous = select.value;
    select.innerHTML =
      gwHTML('<option value="">' + esc(t("route_by_config", "按配置路由（默认模型）")) + "</option>" +
      state.providers.map(function (p) {
        return (
          '<option value="' + esc(p.name) + '">' +
          esc(p.name + (p.model ? " · " + p.model : "") + (p.is_default ? " ★" : "")) +
          "</option>"
        );
      }).join(""));
    select.value = previous;
    if ($("sgRunProvider")) {
      $("sgRunProvider").innerHTML = gwHTML(select.innerHTML);
      $("sgRunProvider").value = previous;
    }
  }

  function setProgress(text, mode) {
    var el = $("sgProgress");
    el.textContent = text || "";
    el.classList.toggle("is-error", mode === "error");
    el.classList.toggle("is-live", mode === "live");
  }

  function loadCities() {
    return api("GET", "/api/city/catalogue")
      .then(function (data) {
        state.cities = data.cities || [];
        state.defaultCity = data.selected != null ? data.selected : "";
      })
      .catch(function () {
        state.cities = [];
      });
  }

  function loadResidents(city) {
    if (state.residents[city]) return Promise.resolve(state.residents[city]);
    return api("GET", "/api/city/agents?limit=2000&city=" + encodeURIComponent(city || ""))
      .then(function (data) {
        state.residents[city] = data.agents || [];
        return state.residents[city];
      })
      .catch(function () {
        return [];
      });
  }

  function refreshLists() {
    return api("GET", "/api/research/games").then(function (data) {
      state.games = data.games || [];
      state.sessions = data.sessions || [];
      renderLists();
    });
  }

  /* ---------------------------------------------------------------- design */

  function design(event) {
    const template = event.currentTarget.dataset.sgTemplate;
    const description = $("sgDesc").value.trim();
    if (state.busy) return;
    // On phones the custom form is several screens below the first case.
    const status = $("sgProgress");
    const anchor = template ? event.currentTarget.closest(".sg-cases") : $("sgDesign").closest(".rw-row");
    if (anchor) anchor.after(status);
    if (!template && !description) {
      setProgress(t("sg_need_desc", "先写一段游戏描述"), "error");
      $("sgDesc").focus();
      return;
    }
    state.busy = true;
    document.querySelectorAll("#sgDesign, [data-sg-template]").forEach(button => button.disabled = true);
    setProgress(template ? t("sg_copying", "正在复制案例…") : t("sg_designing", "正在设计游戏…"), "live");
    const view = state.view;
    api("POST", "/api/research/games/design", template ? {template_id: template} : {
      description,
      rounds: Number($("sgRounds").value) || 0,
      roles: Number($("sgRoles").value) || 0,
      provider: $("sgProvider").value,
    }).then(data => pollJob(data.job_id, view)).catch(err => doneDesign(err.message, "error"));
  }

  function doneDesign(text, mode) {
    state.busy = false;
    document.querySelectorAll("#sgDesign, [data-sg-template]").forEach(button => button.disabled = false);
    setProgress(text, mode);
  }

  function pollJob(jobId, view) {
    api("GET", "/api/research/games/jobs/" + encodeURIComponent(jobId))
      .then(function (job) {
        if (job.status === "running") {
          setTimeout(function () {
            pollJob(jobId, view);
          }, JOB_POLL_MS);
          return;
        }
        if (job.status !== "done") {
          doneDesign(job.error || t("sg_failed", "设计失败"), "error");
          return;
        }
        doneDesign(t("sg_designed", "游戏设计好了，看一下再开局。"), "");
        if (view === state.view) openGame(job.result.game_id);
        refreshLists();
      })
      .catch(function (err) {
        doneDesign(err.message, "error");
      });
  }

  function changeView(keepSessionLink = false) {
    stopPolling();
    state.view++;
    state.session = state.game = state.preview = null;
    state.seat = "";
    $("sgConnection").hidden = true;
    $("sgSession").hidden = $("sgGame").hidden = true;
    $("sgForm").hidden = false;
    $("sgSession").replaceChildren();
    $("sgGame").replaceChildren();
    if (!keepSessionLink) window.GAWorldResearchLinks.update({ session: "", seat: "" });
    state.pausedDraft = null;
    state.edited = false;
    return state.view;
  }

  function newDesign() {
    changeView();
    renderLists();
    if (!state.busy) setProgress("");
    $("sgForm").focus({preventScroll: true});
    $("sgForm").scrollIntoView({block: "start"});
  }

  function openGame(gameId) {
    const view = changeView();
    return api("GET", "/api/research/games/" + encodeURIComponent(gameId))
      .then(function (game) {
        if (view !== state.view) return;
        state.game = game;
        renderGame();
        renderLists();
        $("sgGame").focus({preventScroll: true});
        $("sgGame").scrollIntoView({block: "start"});
      })
      .catch(function (err) {
        if (view === state.view) setProgress(err.message, "error");
      });
  }

  function list(items) {
    if (!items || !items.length) return "";
    return '<ul class="rw-list">' + items.map(function (i) {
      return "<li>" + esc(i) + "</li>";
    }).join("") + "</ul>";
  }

  function cityOptions(selected) {
    var options = ['<option value="">' + esc(t("sg_default_world", "默认世界")) + "</option>"];
    state.cities.forEach(function (c) {
      options.push(
        '<option value="' + esc(c.slug) + '"' + (c.slug === selected ? " selected" : "") + ">" +
        esc(c.display_name || c.name || c.slug) + "</option>"
      );
    });
    return options.join("");
  }

  function field(id, label, value, multiline) {
    return '<label class="rw-field"><span>' + esc(label) + '</span>' + (multiline
      ? '<textarea id="' + id + '" rows="3">' + esc(value) + '</textarea>'
      : '<input id="' + id + '" value="' + esc(value) + '" />') + '</label>';
  }

  function designEditor(spec) {
    return '<details class="sg-editor" id="sgEditor"><summary>' + esc(t('sg_edit_design', '编辑游戏设计')) + '</summary>' +
      '<p class="rw-hint">' + esc(t('sg_editor_hint', '先核对角色资格、私人利益和指标定义。保存只影响新对局；已有对局保留原设计。')) + '</p>' +
      field('sgTitle', t('sg_title', '游戏名称'), spec.title, false) +
      field('sgSetting', t('sg_setting', '背景'), spec.setting, true) +
      spec.roles.map(function (r, i) { return '<fieldset><legend>' + esc(r.name) + '</legend>' +
        field('sgPublic' + i, t('sg_public', '对外身份与已知背景'), r.public, true) +
        field('sgGoal' + i, t('sg_goal', '本角色目标'), r.goal, true) +
        field('sgPrivate' + i, t('sg_private', '仅本角色知悉的信息与约束'), r.private, true) + '</fieldset>'; }).join('') +
      '<details id="sgAdvanced"><summary>' + esc(t('sg_advanced', '高级实验配置：资格、收益、指标定义与规则')) + '</summary>' +
      field('sgSpec', 'JSON', JSON.stringify(spec, null, 2), true) + '</details>' +
      '<button class="btn ghost" id="sgSaveSpec">' + esc(t('sg_save_design', '保存设计')) + '</button><p id="sgEditStatus" role="status"></p></details>';
  }

  function setupControls(spec) {
    const step = spec.classic_id ? t("sg_classics_step", "每轮结束后暂停，核对收益再继续") :
      t('sg_step_mode', '每轮结束后暂停，便于干预');
    return (spec.classic_id ? "" : designEditor(spec)) +
      '<div class="sg-config-grid"><label class="rw-field"><span>' + esc(t('sg_cast_mode', '身份安排')) + '</span><select id="sgCastMode"><option value="matched">' + esc(t('sg_matched', '按居民背景匹配')) + '</option><option value="roleplay">' + esc(t('sg_roleplay', '角色扮演（可跨背景）')) + '</option></select></label>' +
      field('sgSeed', t('sg_seed', '匹配随机起点'), 0, false) +
      (spec.classic_id && spec.rounds.length === 1 ? "" :
        '<label class="sg-step-mode"><input type="checkbox" id="sgStepMode" /> ' + esc(step) + '</label>') + '</div>' +
      (spec.classic_id ? "" : '<details id="sgAssumptionDetails"><summary>' + esc(t('sg_assumptions', '本局情境假设（独立于居民档案）')) + '</summary>' +
      '<p class="rw-hint">' + esc(t('sg_assumptions_hint', '按角色 id 登记缺少的情境事实，例如 {"owner":{"owns_home":true}}；须有研究者依据。')) + '</p>' + field('sgAssumptions', 'JSON', '{}', true) + '</details>') +
      '<div id="sgMatchResult" role="status"></div>';
  }

  function sessionPayload() {
    var seats = [];
    document.querySelectorAll('.sg-seat').forEach(function (row) {
      var kind = row.querySelector('input[type=radio]:checked').value;
      seats.push({role_id: row.getAttribute('data-role'), kind: kind,
        agent_id: kind === 'agent' ? row.querySelector('.sg-seat-agent').value : '',
        player_name: kind === 'human' ? row.querySelector('.sg-seat-name').value : ''});
    });
    const assumptions = $('sgAssumptions') ? JSON.parse($('sgAssumptions').value || '{}') : {};
    if (!assumptions || Array.isArray(assumptions) || typeof assumptions !== "object") {
      throw new Error(t("sg_bad_assumptions", "情境假设须为 JSON 对象"));
    }
    if ($('sgSeed') && !Number.isSafeInteger(Number($('sgSeed').value))) {
      throw new Error(t("sg_bad_seed", "匹配随机起点须为整数"));
    }
    return {game_id: state.game.id, seats: seats, city: $('sgCity').value, provider: $('sgRunProvider').value,
      seed: $('sgSeed') ? Number($('sgSeed').value) : 0,
      casting_mode: $('sgCastMode') ? $('sgCastMode').value : 'roleplay',
      step_mode: $('sgStepMode') ? $('sgStepMode').checked : false,
      assumptions};
  }

  function updateSeats() {
    const spec = state.game.spec;
    const seats = Array.from($("sgGame").querySelectorAll(".sg-seat"));
    const humans = seats.filter(row => {
      const human = row.querySelector("input:checked").value === "human";
      row.querySelector(".sg-seat-agent").hidden = human;
      row.querySelector(".sg-seat-name").hidden = !human;
      return human;
    }).length;
    const agents = seats.length - humans;
    if (spec.classic_id) {
      const residents = new Set(seats.filter(row => row.querySelector("input:checked").value === "agent")
        .map(row => row.dataset.role));
      const calls = spec.rounds.reduce((sum, round) =>
        sum + round.active_roles.filter(id => residents.has(id)).length, 0);
      $("sgRunProvider").closest("label").hidden = !calls;
      $("sgCity").closest("label").hidden = !agents;
      $("sgCastMode").closest("label").hidden = !agents;
      $("sgSeed").closest("label").hidden = !agents;
      if (!calls) {
        $("sgEstimate").textContent = t("sg_classics_no_model", "本局无需调用模型。系统按固定规则计算收益并生成复盘。");
      } else if (spec.classic_id === "trust") {
        $("sgEstimate").textContent = tf("sg_trust_estimate",
          "按完整流程估算，居民最多做 {calls} 次决定，每次约调用模型一次。转出 0 点时直接结算。", {calls});
      } else {
        $("sgEstimate").textContent = tf("sg_classics_estimate",
          "{agents} 位居民 · {humans} 位真人。预计调用模型 {calls} 次，仅用于居民做决定。", {agents, humans, calls});
      }
    } else {
      $("sgEstimate").textContent = tf("sg_estimate",
        "{agents} 位居民 · {humans} 位真人。按 {n} 轮估算，约调用模型 {calls} 次，含主持和复盘。", {
          agents, humans, n: spec.rounds.length, calls: (agents + 1) * spec.rounds.length + 1
        });
    }
    $("sgPreview").hidden = spec.schema_version !== 2;
    $("sgStart").disabled = state.edited || (spec.schema_version === 2 && !state.preview);
    if (state.edited) {
      $("sgPreview").disabled = true;
      $("sgStartProgress").textContent = t("sg_unsaved", "请先保存设计，再核对座位。");
    }
  }

  function invalidatePreview() {
    state.preview = null;
    $("sgMatchResult").replaceChildren();
    $("sgStartProgress").textContent = state.game.spec.schema_version === 2 ?
      t("sg_preview_first", "请先预览当前配置的角色匹配") : "";
    updateSeats();
  }

  function showMatches(payload, data) {
    const matches = data.matches || [];
    $("sgMatchResult").innerHTML = gwHTML('<ul class="rw-list">' + payload.seats.map(seat => {
      const role = roleName(state.game.spec, seat.role_id);
      const match = matches.find(m => m.role_id === seat.role_id);
      let info = [t("sg_kind_human", "真人"), seat.player_name].filter(Boolean).join(" · ");
      if (match) {
        info = [match.resident.name || match.agent_id, match.resident.age, match.resident.job, match.reason,
          Object.keys(match.assumptions || {}).length ? t("sg_assumed", "含本局假设") : ""].filter(Boolean).join(" · ");
      }
      return "<li><b>" + esc(role) + "</b> · " + esc(info) + "</li>";
    }).join("") + "</ul>");
  }

  async function previewCasting() {
    const button = $("sgPreview");
    button.disabled = true;
    invalidatePreview();
    $("sgStartProgress").textContent = "";
    try {
      const payload = sessionPayload();
      const data = await api("POST", "/api/research/games/" + encodeURIComponent(payload.game_id) + "/preview", payload);
      if (!button.isConnected || state.edited || JSON.stringify(sessionPayload()) !== JSON.stringify(payload)) return;
      state.preview = data;
      state.previewPayload = JSON.stringify(payload);
      showMatches(payload, data);
      updateSeats();
    } catch (err) {
      if (button.isConnected) $("sgMatchResult").textContent = err.message;
    } finally {
      button.disabled = Boolean(state.edited);
    }
  }

  function saveDesign() {
    var spec;
    try {
      spec = JSON.parse($('sgSpec').value);
      // Natural-language cards take precedence when edited; advanced fields retain their values.
      ["title", "setting"].forEach(key => {
        const value = $(key === "title" ? "sgTitle" : "sgSetting").value.trim();
        if (value !== state.game.spec[key]) spec[key] = value;
      });
      state.game.spec.roles.forEach(function (r, i) {
        const role = spec.roles.find(item => item.id === r.id);
        ['public', 'goal', 'private'].forEach(function (key) {
          var prefix = {public:'sgPublic', goal:'sgGoal', private:'sgPrivate'}[key];
          if ($(prefix+i).value !== r[key] && role) role[key] = $(prefix+i).value;
        });
      });
      if (!spec.game_type && state.game.spec.schema_version !== 2) spec.game_type = "scenario";
      spec.schema_version = 2;
    } catch (e) { $('sgEditStatus').textContent = e.message; return; }
    const button = $("sgSaveSpec");
    button.disabled = true;
    api("POST", "/api/research/games/" + encodeURIComponent(state.game.id) + "/update", {spec}).then(game => {
      if (!button.isConnected) return;
      state.game = game;
      state.preview = null;
      state.edited = false;
      renderGame({saved: true});
      refreshLists();
    }).catch(err => {
      if (button.isConnected) $("sgEditStatus").textContent = err.message;
    }).finally(() => button.disabled = false);
  }

  function outcomeLabel(kind) {
    var labels = {ongoing:['sg_ongoing','尚在协商'], agreement:['sg_agreement','达成协议'], partial:['sg_partial','部分达成'],
      deferred:['sg_deferred','延期'], shelved:['sg_shelved','搁置'], breakdown:['sg_breakdown','协商破裂'],
      unresolved:['sg_unresolved','到达轮数上限，仍未解决'], host_ended:['sg_host_ended','主持提前结束']};
    var entry = labels[kind] || ['sg_unknown','尚未确定']; return t(entry[0], entry[1]);
  }

  function eventLine(session, event, queued) {
    const scope = event.visibility === "public" ? t("sg_all", "所有角色") : roleName(session, event.visibility.replace(/^role:/, ""));
    const when = queued ? t("sg_queued", "等待回合边界") : event.applied_round === 0 ?
      t("sg_before", "开局前生效") : tf("sg_applied", "第 {n} 轮结束后生效", {n: event.applied_round});
    const deltas = Object.entries(event.indicator_changes || {}).map(([id, value]) => {
      const indicator = session.indicator_defs.find(item => item.id === id);
      return esc(indicator?.name || id) + " " + (value > 0 ? "+" : "") + esc(value);
    });
    return '<p class="sg-fact"><b>' + esc(when) + " · " + esc(scope) + "</b>　" + esc(event.text) +
      (deltas.length ? " · " + deltas.join(" / ") : "") + "</p>";
  }

  function negotiationBlock(session) {
    if (session.schema_version !== 2) return "";
    let html = "";
    if (session.game_type === "negotiation") {
      html += '<h4>' + esc(t("sg_negotiation", "提案与协商状态")) + ' · ' +
        esc(outcomeLabel(session.outcome.kind)) + '</h4>' + roundUI.board(session);
    } else if (session.outcome.kind === "host_ended") {
      html += "<p>" + esc(outcomeLabel("host_ended")) + "</p>";
    }
    html += roundUI.publicFacts(session);
    html += (session.interventions || []).map(event => eventLine(session, event, false)).join("");
    html += (session.intervention_queue || []).map(event => eventLine(session, event, true)).join("");
    if (session.host && session.status === "failed" && session.retry_stage) {
      html += '<button class="btn" id="sgRetry">' + esc(t("sg_retry", "重试未完成的步骤")) + "</button>";
    }
    if (session.host && ['acting','resolving','paused'].indexOf(session.status) >= 0) {
      html += '<div class="rw-actions">' + (session.status === 'paused'
        ? (session.classic_id ? "" : field('sgExtraRounds',t('sg_extra_rounds','明确追加轮数（0表示沿用预算）'),0,false)) +
          '<button class="btn" id="sgResume">' + esc(t('sg_resume','继续下一轮')) + '</button><button class="btn ghost" id="sgFinish">' + esc(t('sg_finish','结束观察并复盘')) + '</button>'
        : session.pause_requested ? '<p class="rw-hint">' + esc(t("sg_will_pause", "本轮结束后将暂停")) + '</p>' :
          '<button class="btn ghost" id="sgPause">' + esc(t('sg_pause','下一回合前暂停')) + '</button>') + '</div>';
      if (!session.classic_id) html += '<details id="sgInterventionDetails"><summary>' + esc(t('sg_intervention','外部干预')) + '</summary>' +
        field('sgEventText',t('sg_event_text','事件或政策变化'),'',true) +
        '<label class="rw-field"><span>' + esc(t('sg_visibility','可见范围')) + '</span><select id="sgEventScope"><option value="public">' + esc(t('sg_all','所有角色')) + '</option>' + session.roles.map(r => '<option value="role:' + esc(r.id) + '">' + esc(r.name) + '</option>').join('') + '</select></label>' +
        '<details id="sgAdvancedIntervention"><summary>' + esc(t('sg_advanced_intervention','资源变化或外部角色（高级配置）')) + '</summary>' + field('sgEventExtra','JSON','{}',true) + '</details>' +
        '<button class="btn ghost" id="sgIntervene">' + esc(t('sg_queue_event','提交到回合边界')) + '</button></details>';
    }
    return html ? '<section class="sg-negotiation">' + html + '</section>' : "";
  }

  // A late poll must not overwrite the response to a move or switch the active session.
  async function controlSession(action, payload = {}) {
    const session = state.session;
    if (state.posting) return;
    stopPolling();
    const request = state.request;
    state.posting = true;
    const status = action === "act" ? $("sgActProgress") : $("sgControlStatus");
    status.textContent = t("sg_sending", "提交中…");
    const buttons = $("sgSession").querySelectorAll("button:not(.sg-copy):not(#sgExport)");
    buttons.forEach(button => button.disabled = true);
    try {
      const data = await api("POST", "/api/research/games/sessions/" + encodeURIComponent(session.id) + "/" + action,
        {...payload, round_index: session.round_index});
      if (request !== state.request) return;
      if (action === "intervene") {
        $("sgEventText").value = "";
        $("sgEventExtra").value = "{}";
        state.eventRequest = null;
      }
      updateSession(data);
    } catch (err) {
      if (request !== state.request) return;
      status.textContent = err.message;
      buttons.forEach(button => button.disabled = false);
    } finally {
      if (request === state.request) {
        state.posting = false;
        schedulePoll(state.session);
      }
    }
  }

  function rememberFields(root, exclude) {
    const values = new Map();
    const active = root.contains(document.activeElement) && document.activeElement;
    const cursor = active && active.selectionStart != null ? [active.selectionStart, active.selectionEnd] : null;
    const fields = () => Array.from(root.querySelectorAll("input, select, textarea, details"))
      .filter(el => !exclude || !el.closest(exclude));
    function key(el) {
      if (el.type === "radio") return el.name + ":" + el.value;
      if (el.classList.contains("sg-seat-agent") || el.classList.contains("sg-seat-name")) {
        return el.className + ":" + el.closest("[data-role]").dataset.role;
      }
      return el.id;
    }
    function property(el) {
      if (el.tagName === "DETAILS") return "open";
      return ["checkbox", "radio"].includes(el.type) ? "checked" : "value";
    }
    fields().forEach(el => { if (key(el)) values.set(key(el), el[property(el)]); });
    return function restore() {
      fields().forEach(el => {
        const id = key(el);
        if (!id || !values.has(id)) return;
        if (el.classList.contains("sg-seat-agent")) el.dataset.selected = values.get(id);
        else el[property(el)] = values.get(id);
        if (active && id === key(active)) {
          el.focus({preventScroll: true});
          if (cursor) el.setSelectionRange(...cursor);
        }
      });
    };
  }

  function renderGame({saved = false} = {}) {
    var host = $("sgGame");
    var game = state.game;
    if (!game) {
      host.hidden = true;
      return;
    }
    $("sgForm").hidden = true;
    const restore = rememberFields(host, saved ? ".sg-editor" : "");
    var spec = game.spec;
    const negotiation = spec.game_type === "negotiation";
    var roleRows = spec.roles.map(function (r) {
      return (
        "<tr><td><b>" + esc(r.name) + "</b></td><td>" + esc(r.public) + "</td><td>" + esc(r.goal) +
        '</td><td class="sg-private">' + esc(r.private) + roundUI.privateFacts(r) + "</td></tr>"
      );
    }).join("");
    var indicators = spec.indicators.map(function (i) {
      return "<li><b>" + esc(i.name) + "</b> · " + i.initial + "（" + i.min + "–" + i.max + "）" + esc(i.description) + "</li>";
    }).join("");
    var rounds = (negotiation ? [] : spec.rounds).map(function (r) {
      return (
        '<li class="rw-step"><div class="rw-step-title">' + esc(r.title) +
        (spec.classic_id ? " · " + esc(roundUI.names(spec, r.active_roles)) : "") + '</div><p class="rw-step-detail">' +
        esc(r.event) + "<br><i>" + esc(r.prompt) + "</i>" +
        (r.options.length ? "<br>" + r.options.map(function (o) {
          return '<span class="rw-badge">' + esc(o) + "</span>";
        }).join(" ") : "") + "</p></li>"
      );
    }).join("");
    var seats = spec.roles.map(function (r) {
      return (
        '<div class="sg-seat" data-role="' + esc(r.id) + '">' +
        '<div class="sg-seat-role"><b>' + esc(r.name) + "</b>" +
        (r.suggested_player ? '<span class="rw-hint">' + esc(tf("sg_suggest", "适合：{who}", { who: r.suggested_player })) + "</span>" : "") +
        "</div>" +
        '<div class="sg-seat-kind">' +
        '<label><input type="radio" name="sgKind-' + esc(r.id) + '" value="agent" checked /> ' + esc(t("sg_kind_agent", "居民智能体")) + "</label>" +
        '<label><input type="radio" name="sgKind-' + esc(r.id) + '" value="human" /> ' + esc(t("sg_kind_human", "真人")) + "</label>" +
        "</div>" +
        '<select class="sg-seat-agent" aria-label="' + esc(r.name + " · " + t("sg_kind_agent", "居民智能体")) + '"><option value="">' + esc(t("sg_random_resident", "自动匹配居民")) + "</option></select>" +
        '<input class="sg-seat-name" type="text" maxlength="30" aria-label="' + esc(r.name + " · " + t("sg_kind_human", "真人")) + '" hidden placeholder="' + esc(t("sg_player_name", "玩家称呼（可选）")) + '" />' +
        "</div>"
      );
    }).join("");

    host.innerHTML =
      gwHTML('<div class="rw-result-head"><div><h3>' + esc(spec.title) + "</h3>" +
      '<div class="rw-badges"><span class="rw-badge">' + esc(tf("sg_n_roles", "{n} 个角色", { n: spec.roles.length })) +
      '</span><span class="rw-badge">' + esc(spec.classic_id === "trust" ?
        tf("sg_classics_max_rounds", "最多 {n} 轮", {n: spec.rounds.length}) :
        tf("sg_n_rounds", "{n} 轮", { n: spec.rounds.length })) + "</span></div></div>" +
      '<div class="rw-actions"><button class="btn ghost tiny" id="sgNew">' + esc(t("sg_new", "返回设计页")) +
      '</button><button class="btn ghost tiny" id="sgDeleteGame">' + esc(t("delete", "删除")) + "</button></div></div>" +
      '<p class="rw-summary">' + esc(spec.summary) + "</p>" +
      (spec.classic_id ? '<p class="rw-rationale">' + esc(spec.setting) + "</p>" + roundUI.matrix(spec) : "") +
      '<details class="sg-design-details" id="sgOverview"><summary>' +
      (spec.classic_id ? esc(t("sg_classics_rules", "查看角色、回合和复盘问题")) + "</summary>" :
        esc(t("sg_overview", "查看背景、角色、规则与评分标准")) + '</summary><p class="rw-rationale">' + esc(spec.setting) + "</p>") +
      (spec.learning_objectives.length ? "<h4>" + esc(t("sg_objectives", "学习目标")) + "</h4>" + list(spec.learning_objectives) : "") +
      "<h4>" + esc(t("sg_roles", "角色")) + '</h4><div class="sg-table-scroll"><table class="rw-table"><thead><tr><th>' + esc(t("sg_role", "角色")) +
      "</th><th>" + esc(t("sg_public", "对外身份与已知背景")) + "</th><th>" + esc(t("sg_goal", "本角色目标")) + "</th><th>" +
      esc(t("sg_private", "仅本角色知悉的信息与约束")) + "</th></tr></thead><tbody>" + roleRows + "</tbody></table></div>" +
      (indicators ? "<h4>" + esc(t("sg_indicators", "公共指标")) + '</h4><ul class="rw-list">' + indicators + "</ul>" : "") +
      (negotiation ? roundUI.board({...spec, status: "acting", proposals: {}}) + '<p class="rw-hint">' +
        esc(t("sg_budget", "轮数是协商上限，后续事件根据实际行动展开。")) + "</p>" :
        "<h4>" + esc(t("sg_rounds", "回合")) + '</h4><ol class="rw-steps">' + rounds + "</ol>") +
      (spec.classic_id ? "" : "<h4>" + esc(t("sg_scoring", "评分维度")) + "</h4>" + list(spec.scoring.map(function (c) {
        return c.criterion + (c.description ? "：" + c.description : "");
      }))) +
      (spec.debrief_questions.length ? "<h4>" + esc(t("sg_debrief_q", "复盘问题")) + "</h4>" + list(spec.debrief_questions) : "") +
      '</details><div class="sg-setup"><div class="rw-result-head"><h4>' + esc(t("sg_setup", "安排座位")) +
      '</h4><div class="rw-actions"><button class="btn ghost tiny" data-seat-all="human">' + esc(t("sg_all_human", "全选真人")) +
      '</button><button class="btn ghost tiny" data-seat-all="agent">' + esc(t("sg_all_agent", "全选居民")) + "</button></div></div>" +
      '<p class="rw-hint">' + esc(t("sg_setup_hint", "每个角色都选由谁来玩：居民智能体按自己的档案演这个角色；真人座位会生成一个链接，发给参与者，让他在自己的浏览器里打开。")) + "</p>" +
      '<div class="rw-row"><label class="rw-field rw-field-model"><span>' + esc(t("sg_city", "居民来自")) +
      '</span><select id="sgCity">' + cityOptions(state.defaultCity || "") + '</select></label>' +
      '<label class="rw-field rw-field-model"><span>' + esc(t("sg_run_provider", "对局模型")) +
      '</span><select id="sgRunProvider">' + $("sgProvider").innerHTML + "</select></label></div>" +
      '<div class="sg-seats">' + seats + "</div>" + setupControls(spec) +
      '<p id="sgEstimate" class="rw-hint"></p><div class="rw-row"><button class="btn ghost" id="sgPreview">' +
      esc(t("sg_preview", "预览角色匹配")) + '</button><button class="btn" id="sgStart">' + esc(t("sg_start", "开始对局")) + "</button></div>" +
      '<p class="rw-progress" role="status" id="sgStartProgress"></p></div>');
    host.hidden = false;

    restore();
    $("sgRunProvider").value = $("sgProvider").value;
    $("sgRunProvider").addEventListener("change", event => $("sgProvider").value = event.target.value);
    $("sgNew").addEventListener("click", newDesign);
    $("sgDeleteGame").addEventListener("click", deleteGame);
    $("sgStart").addEventListener("click", startSession);
    $("sgPreview").addEventListener("click", previewCasting);
    $("sgSaveSpec")?.addEventListener("click", saveDesign);
    $("sgCity").addEventListener("change", fillResidentPickers);
    host.querySelectorAll("[data-seat-all]").forEach(button => {
      button.addEventListener("click", () => {
        host.querySelectorAll('input[type=radio][value="' + button.dataset.seatAll + '"]').forEach(el => el.checked = true);
        invalidatePreview();
      });
    });
    $("sgEditor")?.addEventListener("input", () => state.edited = true);
    host.querySelector(".sg-setup").addEventListener("input", invalidatePreview);
    if (state.preview) showMatches(JSON.parse(state.previewPayload), state.preview);
    else if (spec.schema_version === 2) $("sgStartProgress").textContent = t("sg_preview_first", "请先预览当前配置的角色匹配");
    if (saved) $("sgStartProgress").textContent = t("sg_saved", "设计已保存，请重新预览座位安排。");
    updateSeats();
    fillResidentPickers();
  }

  function fillResidentPickers() {
    const picker = $("sgCity");
    const city = picker.value;
    const selects = document.querySelectorAll(".sg-seat-agent");
    selects.forEach(select => {
      select.disabled = true;
      select.value = "";
    });
    loadResidents(city).then(function (people) {
      if (!picker.isConnected || picker.value !== city) return;
      const options = '<option value="">' + esc(t("sg_random_resident", "自动匹配居民")) + "</option>" +
        people.map(p => '<option value="' + esc(p.id) + '">#' + esc(p.id) + " " + esc(p.name) + " · " +
          esc(p.age) + " · " + esc(p.job || "") + "</option>").join("");
      selects.forEach(select => {
        select.innerHTML = gwHTML(options);
        if (select.dataset.selected) select.value = select.dataset.selected;
        delete select.dataset.selected;
        select.disabled = false;
      });
    });
  }

  function deleteGame() {
    if (!state.game || !window.confirm(t("sg_confirm_delete_game", "删除这个游戏设计？已经开过的对局会保留。"))) return;
    api("POST", "/api/research/games/" + encodeURIComponent(state.game.id) + "/delete", {})
      .then(function () {
        newDesign();
        refreshLists();
      })
      .catch(function (err) {
        setProgress(err.message, "error");
      });
  }

  function startSession() {
    var payload;
    try {
      payload = sessionPayload();
      if (state.game.spec.schema_version === 2) {
        if (!state.preview || state.previewPayload !== JSON.stringify(payload)) throw new Error(t('sg_preview_first','请先预览当前配置的角色匹配'));
        payload.preview_hash = state.preview.preview_hash;
      }
    } catch (e) { $('sgStartProgress').textContent = e.message; return; }
    var button = $("sgStart");
    button.disabled = true;
    $("sgStartProgress").textContent = t("sg_starting", "正在入座…");
    api("POST", "/api/research/games/sessions", payload)
      .then(function (session) {
        refreshLists();
        if (button.isConnected) openSession(session.id, "");
      })
      .catch(function (err) {
        if (!button.isConnected) return;
        invalidatePreview();
        $("sgStartProgress").textContent = err.message;
      });
  }

  /* --------------------------------------------------------------- session */

  function stopPolling() {
    state.request++;
    state.posting = false;
    clearTimeout(state.pollTimer);
    state.pollTimer = null;
  }

  function openSession(sessionId, seat) {
    changeView(true);
    state.seat = seat || "";
    state.eventRequest = null;
    $("sgForm").hidden = true;
    window.GAWorldResearchLinks.update({ session: sessionId, seat: state.seat });
    return fetchSession(sessionId);
  }

  function schedulePoll(session) {
    clearTimeout(state.pollTimer);
    if (session.status === "finished" || (session.status === "failed" && session.host)) return;
    state.pollTimer = setTimeout(() => fetchSession(session.id), session.status === "failed" ? 5000 : POLL_MS);
  }

  function updateSession(session) {
    const first = !state.session;
    const changed = first || state.session.updated_at !== session.updated_at ||
      state.session.status !== session.status || state.session.round_index !== session.round_index;
    $("sgConnection").hidden = true;
    state.session = session;
    if (changed || state.posting) {
      renderSession();
      const item = state.sessions.find(s => s.id === session.id);
      if (item) Object.assign(item, {status: session.status, round_count: session.round_count, round_index: session.round_index});
      if (!state.seat) renderLists();
    }
    if (first && !state.seat && !$("rwPaneGame").hidden) {
      $("sgSession").focus({preventScroll: true});
      $("sgSession").scrollIntoView({block: "start"});
    }
  }

  async function fetchSession(sessionId) {
    const request = ++state.request;
    const path = "/api/research/games/sessions/" + encodeURIComponent(sessionId) +
      (state.seat ? "?seat=" + encodeURIComponent(state.seat) : "");
    let session;
    try {
      session = await api("GET", path);
    } catch (err) {
      if (request !== state.request) return;
      const retry = ![400, 401, 403, 404].includes(err.status);
      const warning = $("sgConnection");
      warning.hidden = false;
      warning.textContent = retry ? t("sg_reconnecting", "连接中断，正在重试。") + " " + err.message : err.message;
      if (retry) state.pollTimer = setTimeout(() => fetchSession(sessionId), POLL_MS);
      else if (!state.seat && !state.session) $("sgForm").hidden = false;
      return;
    }
    if (request !== state.request || session.id !== sessionId) return;
    updateSession(session);
    schedulePoll(session);
  }

  function owesMove(seat) {
    return seat.active !== false && !seat.acted;
  }

  function statusLabel(session) {
    const waiting = session.seats.filter(owesMove);
    const settling = session.classic_id ? t("sg_classics_settle", "正在按规则结算…") : t("sg_st_resolving", "主持人正在裁定本轮结果…");
    switch (session.status) {
      case "acting":
        if (session.me && owesMove(session.me)) return t("sg_to_act", "等待你提交本轮行动");
        if (!waiting.length) return settling;
        if (waiting.some(function (s) { return s.kind === "agent"; })) return t("sg_st_agents", "居民正在思考…");
        return tf("sg_st_humans", "等待真人行动（还差 {n} 位）", { n: waiting.length });
      case "resolving":
        return settling;
      case "paused":
        return t("sg_paused", "已在回合边界暂停");
      case "debriefing":
        return t("sg_st_debriefing", "正在复盘…");
      case "finished":
        return t("sg_st_finished", "对局结束");
      case "failed":
        return tf("sg_st_failed", "出错了：{error}", { error: session.error || "" });
      default:
        return session.status;
    }
  }

  function roleName(session, roleId) {
    var role = session.roles.filter(function (r) {
      return r.id === roleId;
    })[0];
    return role ? role.name : roleId;
  }

  function seatLink(token) {
    var url = new URL(window.location.href);
    url.search = "";
    url.searchParams.set("tab", "game");
    url.searchParams.set("session", state.session.id);
    url.searchParams.set("seat", token);
    return url.toString();
  }

  function indicatorBars(session) {
    if (!session.indicator_defs.length) return "";
    return '<div class="sg-indicators">' + session.indicator_defs.map(function (d) {
      var value = session.indicators[d.id];
      var pct = d.max > d.min ? Math.round(((value - d.min) / (d.max - d.min)) * 100) : 0;
      return (
        '<div class="sg-ind" title="' + esc(d.description) + '"><div class="sg-ind-head"><span>' + esc(d.name) +
        "</span><b>" + esc(value) + " " + esc(d.unit || "") + '</b></div><div class="sg-ind-bar"><i style="width:' +
        pct + '%"></i></div><small>' + esc(roundUI.source(d.method)) + '</small></div>'
      );
    }).join("") + "</div>";
  }

  function resources(role) {
    return Object.entries(role.private_state || {}).map(([id, item]) =>
      "<p><b>" + esc(id) + " · " + esc(item.value) + " " + esc(item.unit) + "</b> · " +
      esc(item.description) + " <small>" + esc(item.source) + "</small></p>"
    ).join("");
  }

  function seatsBlock(session) {
    var rows = session.seats.map(function (s) {
      var who = s.kind === "human"
        ? '<span class="rw-badge sg-human">' + esc(t("sg_kind_human", "真人")) + "</span> " + esc(s.player_name)
        : '<span class="rw-badge">' + esc(t("sg_kind_agent", "居民智能体")) + "</span> " +
          esc(s.agent ? "#" + s.agent.agent_id + " " + s.agent.name + " · " + s.agent.age + " · " + (s.agent.job || "") : s.player_name);
      const mark = session.status !== "acting" ? "" : s.active === false ?
        '<span title="' + esc(t("sg_classics_passive", "本轮无需行动")) + '">—</span>' : (s.acted ? "✓" : "…");
      var link = session.host && s.kind === "human" && s.token
        ? ' <button class="btn ghost tiny sg-copy" data-link="' + esc(seatLink(s.token)) + '">' + esc(t("sg_copy_link", "复制座位链接")) +
          '</button> <a class="btn ghost tiny" target="_blank" rel="noopener" href="' + esc(seatLink(s.token)) + '">' + esc(t("sg_open_seat", "以该角色进入")) + "</a>"
        : "";
      const role = session.roles.find(r => r.id === s.role_id);
      const details = session.host ?
        '<details class="sg-private" id="sgRole-' + esc(role.id) + '"><summary>' + esc(t("sg_card", "查看角色卡")) +
        '</summary><p>' + esc(role.public) + '</p><p>' + esc(role.goal) + '</p><p>' + esc(role.private) +
        "</p>" + roundUI.privateFacts(role) + resources(role) + "</details>" :
        '<div class="rw-hint">' + esc(role.public) + (role.goal && role.id !== session.me?.role_id ? " · " + esc(role.goal) : "") + "</div>";
      return "<tr><td><b>" + esc(roleName(session, s.role_id)) + "</b>" + details +
        '</td><td>' + who + link + '</td><td class="sg-mark">' + mark + "</td></tr>";
    }).join("");
    return '<table class="rw-table sg-seat-table"><tbody>' + rows + "</tbody></table>";
  }

  function actionLine(session, roleId, move, showThought, record) {
    return (
      "<li><b>" + esc(roleName(session, roleId)) + "</b>：" +
      (move.choice ? '<span class="rw-badge">' + esc(move.choice) + "</span> " : "") +
      (session.classic_id && move.choice ? "" : esc(move.action)) +
      roundUI.receipt(session, move, record) +
      (showThought && move.thought ? '<div class="sg-thought">' + esc(t('sg_thought','未公开的决策记录（模型生成）')) + '：' + esc(move.thought) + "</div>" : "") + "</li>"
    );
  }

  function historyBlock(session) {
    var names = {};
    session.indicator_defs.forEach(function (d) {
      names[d.id] = d.name;
    });
    return session.rounds.slice().sort(function (a,b) { return a.index - b.index; }).map(function (r) {
      const result = r.classic_result;
      const pendingOffer = r.index === 0 && !result?.terminal &&
        ["trust", "ultimatum"].includes(session.classic_id);
      var moved = result ? "" : Object.keys(r.indicator_changes || {}).filter(function (k) {
        return r.indicator_changes[k];
      }).map(function (k) {
        var v = r.indicator_changes[k];
        const source = roundUI.source(r.indicator_sources?.[k]);
        return '<span class="rw-badge ' + (v > 0 ? "sg-up" : "sg-down") + '">' + esc(names[k] || k) +
          " " + (v > 0 ? "+" : "") + esc(v) + (source ? " · " + esc(source) : "") + "</span>";
      }).join(" ");
      var outcomes = Object.keys(r.role_outcomes || {}).filter(function (k) {
        return r.role_outcomes[k];
      }).map(function (k) {
        return "<li><b>" + esc(roleName(session, k)) + "</b>：" + esc(r.role_outcomes[k]) + "</li>";
      }).join("");
      return (
        '<div class="sg-round"><div class="rw-step-title">' + esc(r.title) + "</div>" +
        (r.event && !result ? '<p class="rw-hint">' + esc(r.event) + "</p>" : "") +
        '<ul class="rw-list">' + Object.keys(r.actions).map(function (k) {
          return actionLine(session, k, r.actions[k], session.host, r);
        }).join("") + "</ul>" +
        (r.decision_errors || []).map(function(e){return '<p class="rw-hint">'+esc(roleName(session,e.role_id))+': '+esc(e.reason)+'</p>';}).join('') +
        (result ? "" : Object.entries(r.choice_counts || {}).map(([option, count]) =>
          '<span class="rw-badge">' + esc(option) + " × " + esc(count) + "</span>").join(" ")) +
        '<p class="sg-narration">' + esc(r.narration) + "</p>" + (moved ? "<p>" + moved + "</p>" : "") +
        (result && !result.valid ? '<span class="rw-badge sg-down">' + esc(t("sg_classics_invalid", "本轮未结算")) + "</span>" : "") +
        (result?.valid && !pendingOffer ? roundUI.payoffs(session, result.payoffs, t("sg_classics_points", "本轮收益")) : "") +
        (outcomes ? '<details id="sgOutcomes' + r.index + '"><summary class="rw-hint">' + esc(t("sg_outcomes", "各方得失")) + '</summary><ul class="rw-list">' + outcomes + "</ul></details>" : "") +
        "</div>"
      );
    }).join("");
  }

  function currentBlock(session) {
    var round = session.current_round;
    if (!round) return "";
    const simultaneous = session.classic_id && round.active_roles.length > 1;
    const title = simultaneous ? t("sg_classics_simultaneous", "同时选择") :
      session.game_type === "negotiation" ? t("sg_negotiate", "议题协商") : round.title;
    var html =
      '<div class="sg-current" id="sgCurrent" tabindex="-1"><div class="rw-step-title">' +
      esc(tf("sg_round_of", "第 {i} / {n} 轮 · {title}", {
        i: session.round_index + 1, n: session.round_count, title
      })) +
      '</div>' + (round.event ? '<p class="rw-step-detail">' + esc(round.event) + "</p>" : "");
    var me = session.me;
    const passive = me?.active === false;
    if (passive) {
      html += '<p class="sg-waiting" role="status">' +
        esc(tf("sg_classics_wait", "这一轮由{roles}决定。你无需提交，结果会自动更新。",
          {roles: roundUI.names(session, round.active_roles)})) + "</p>";
    } else {
      if (session.classic_id) html += '<p class="rw-hint">' + esc(t("sg_classics_active", "本轮行动者")) +
        " · " + esc(roundUI.names(session, round.active_roles)) + "</p>";
      html += "<p><i>" + esc(round.prompt) + "</i></p>";
    }
    if (me && me.kind === "human" && !passive) {
      if (me.acted) {
        html += '<p class="rw-hint">' + esc(t("sg_you_acted", "你这一轮已经行动了，等其他人。")) + "</p>" +
          (me.my_action ? '<ul class="rw-list">' + actionLine(session, me.role_id, me.my_action, false) + "</ul>" : "");
      } else {
        const last = session.rounds.at(-1);
        if (last && last.narration !== round.event) {
          html += '<p class="sg-last"><b>' + esc(t("sg_previous", "上轮结果")) + "　</b>" + esc(last.narration) + "</p>";
        }
        html +=
          (round.options.length ? '<div class="sg-options' + (session.classic_id ? " sg-classic-options" : "") + '">' + round.options.map(function (o) {
            return '<label class="rw-kind-opt"><input type="radio" name="sgChoice" value="' + esc(o) + '" /><span>' + esc(o) + "</span></label>";
          }).join("") + "</div>" : "") +
          (session.classic_id ? "" : roundUI.fields(session) +
          '<label class="rw-field"><span>' + esc(t("sg_your_action", "你的行动或发言")) + '</span><textarea id="sgAction" maxlength="600" rows="4" placeholder="' +
          esc(t("sg_action_ph", "用第一人称写：你做了什么、说了什么。")) + '"></textarea></label>') +
          '<button class="btn" id="sgSubmit">' + esc(t("sg_submit", "提交本轮行动")) + '</button> <span class="rw-progress" role="status" id="sgActProgress"></span>';
      }
    }
    if (session.host && session.status === "acting") {
      var waitingHumans = session.seats.some(function (s) { return s.kind === "human" && owesMove(s); });
      var agentsBusy = session.seats.some(function (s) { return s.kind === "agent" && owesMove(s); });
      if (waitingHumans && !agentsBusy) {
        html += '<p><button class="btn ghost" id="sgForce">' + esc(session.classic_id ?
          t("sg_classics_skip", "跳过缺席玩家，本轮不计收益") : t("sg_force", "跳过未行动的玩家，结算本轮")) + "</button></p>";
      }
      var open = session.open_actions || {};
      if (Object.keys(open).length) {
        html += '<details id="sgSubmitted"><summary class="rw-hint">' + esc(t("sg_open_actions", "本轮已提交的行动（仅主持可见）")) + '</summary><ul class="rw-list">' +
          Object.keys(open).map(function (k) {
            return actionLine(session, k, open[k], true);
          }).join("") + "</ul></details>";
      }
    }
    return html + "</div>";
  }

  function debriefBlock(session) {
    var d = session.debrief;
    if (!d) return "";
    if (session.classic_id) return roundUI.classicDebrief(session);
    var criteria = session.scoring.map(function (c) {
      return c.criterion;
    });
    var scoreRows = d.scores.map(function (row) {
      return "<tr><td><b>" + esc(roleName(session, row.role_id)) + "</b></td>" + criteria.map(function (c) {
        return "<td>" + esc(row.scores[c] ?? "—") + "</td>";
      }).join("") + "<td><b>" + esc(row.total ?? "—") + "</b></td><td>" + esc(row.comment) + "</td></tr>";
    }).join("");
    var mark = { yes: "✅", partly: "◐", no: "✗" };
    return (
      '<div class="sg-debrief"><h4>' + esc(t("sg_debrief", "复盘")) + '</h4><p class="rw-summary">' + esc(d.summary) + "</p>" +
      (scoreRows ? '<p class="rw-hint">' +
        esc(t("sg_score_hint", "模型按公开行动给出 1 到 5 分。缺少依据的项目显示为“—”，各项不合计。")) +
        '</p><div class="sg-table-scroll"><table class="rw-table"><thead><tr><th>' + esc(t("sg_role", "角色")) + "</th>" + criteria.map(function (c) {
        return "<th>" + esc(c) + "</th>";
      }).join("") + "<th>" + esc(t("sg_total", "总分")) + "</th><th>" + esc(t("sg_basis", "依据")) + "</th></tr></thead><tbody>" + scoreRows + "</tbody></table></div>" : "") +
      (d.objectives.length ? "<h4>" + esc(t("sg_objectives", "学习目标")) + '</h4><ul class="rw-list">' + d.objectives.map(function (o) {
        return "<li>" + mark[o.met] + " <b>" + esc(o.objective) + "</b>：" + esc(o.evidence) + "</li>";
      }).join("") + "</ul>" : "") +
      d.answers.map(function (a) {
        return "<h4>" + esc(a.question) + '</h4><p class="rw-rationale">' + esc(a.answer) + "</p>";
      }).join("") +
      (d.insights.length ? "<h4>" + esc(t("sg_insights", "洞见")) + "</h4>" + list(d.insights) : "") +
      "</div>"
    );
  }

  function renderSession() {
    var session = state.session;
    var host = $("sgSession");
    if (!session) {
      host.hidden = true;
      return;
    }
    const sameRound = host.dataset.round === String(session.round_index);
    const restore = rememberFields(host, sameRound ? "" : ".sg-current");
    if (!sameRound || session.me?.acted && session.status === "acting") state.pausedDraft = null;
    if ($("sgSubmit") && sameRound && ["paused", "failed"].includes(session.status)) state.pausedDraft = restore;
    host.dataset.round = session.round_index;
    var scroll = window.scrollY;
    var me = session.me;
    var myRole = me ? session.roles.filter(function (r) { return r.id === me.role_id; })[0] : null;
    var live = session.status !== "finished" && session.status !== "failed";
    const myTurn = session.status === "acting" && me && owesMove(me);

    host.innerHTML =
      gwHTML('<div class="rw-result-head"><div><h3>' + esc(session.title) + "</h3>" +
      '<div class="rw-badges"><span class="rw-badge ' + (live ? "is-live" : "") + '">' + esc(statusLabel(session)) + "</span></div></div>" +
      '<div class="rw-actions">' + (myTurn ?
        '<button class="btn" id="sgGoAct">' + esc(tf("sg_go_act", "去第 {n} 轮行动", {n: session.round_index + 1})) + "</button>" : "") +
      (session.host
        ? '<button class="btn ghost tiny" id="sgNew">' + esc(t("sg_new", "返回设计页")) + "</button>" +
          '<button class="btn ghost tiny" id="sgExport">' + esc(t("sg_export_host", "下载主持记录（含私密信息）")) +
          '</button><button class="btn ghost tiny danger" id="sgDeleteSession">' + esc(t("delete", "删除")) + "</button>"
        : "") + "</div></div>" +
      '<p class="rw-rationale">' + esc(session.setting) + "</p>" + roundUI.matrix(session) +
      (myRole
        ? '<div class="sg-brief"><div class="rw-step-title">' + esc(tf("sg_you_are", "你扮演：{name}", { name: myRole.name })) + '</div>' +
          (session.classic_id ? esc(myRole.public) : '<dl class="rw-dl">' +
          "<dt>" + esc(t("sg_public", "对外身份与已知背景")) + "</dt><dd>" + esc(myRole.public) + "</dd>" +
          "<dt>" + esc(t("sg_goal", "本角色目标")) + "</dt><dd>" + esc(myRole.goal) + "</dd>" +
          "<dt>" + esc(t("sg_private", "仅本角色知悉的信息与约束")) + "</dt><dd>" + esc(myRole.private || "—") + "</dd></dl>" +
          roundUI.privateFacts(myRole) + resources(myRole)) + "</div>"
        : "") +
      indicatorBars(session) +
      (session.host ? seatsBlock(session) : '<details id="sgRoster"><summary>' + esc(t("sg_roles", "角色")) +
        "</summary>" + seatsBlock(session) + "</details>") +
      (live || session.retry_stage ? negotiationBlock(session) : "") +
      currentBlock(session) +
      '<p class="rw-progress" id="sgControlStatus" role="status"></p>' +
      (session.rounds.length ? "<h4>" + esc(t("sg_history", "回合记录")) + "</h4>" + historyBlock(session) : "") +
      (!live && !session.retry_stage ? negotiationBlock(session) : "") +
      debriefBlock(session));
    host.hidden = false;

    restore();
    if (state.pausedDraft && $("sgSubmit")) {
      state.pausedDraft();
      state.pausedDraft = null;
    }
    roundUI.bind(session);
    window.scrollTo(0, scroll);
    $("sgNew")?.addEventListener("click", newDesign);
    $("sgGoAct")?.addEventListener("click", () => {
      $("sgCurrent").focus({preventScroll: true});
      $("sgCurrent").scrollIntoView({block: "start"});
    });
    $("sgPause")?.addEventListener("click", () => controlSession("pause"));
    $("sgFinish")?.addEventListener("click", () => controlSession("finish"));
    $("sgRetry")?.addEventListener("click", () => controlSession("resume", {retry_stage: session.retry_stage}));
    $("sgResume")?.addEventListener("click", () => {
      if (session.classic_id) return controlSession("resume");
      const extra = Number($("sgExtraRounds").value);
      if (!Number.isInteger(extra) || extra < 0 || extra > 10 || session.round_count + extra > 20) {
        $("sgControlStatus").textContent = t("sg_extra_limit", "每次可追加 0 到 10 轮，总共最多 20 轮。");
        return;
      }
      controlSession("resume", {extra_rounds: extra});
    });
    $("sgIntervene")?.addEventListener("click", () => {
      try {
        const extra = JSON.parse($("sgEventExtra").value || "{}");
        const data = {...extra, text: $("sgEventText").value, visibility: $("sgEventScope").value};
        const key = JSON.stringify(data);
        if (state.eventRequest?.key !== key) {
          // getRandomValues is also available on a LAN served over plain HTTP.
          state.eventRequest = {key, id: crypto.getRandomValues(new Uint32Array(4)).join("-")};
        }
        controlSession("intervene", {...data, id: state.eventRequest.id});
      } catch (err) {
        $("sgControlStatus").textContent = err.message;
      }
    });
    if ($("sgSubmit")) $("sgSubmit").addEventListener("click", submitAction);
    if ($("sgForce")) $("sgForce").addEventListener("click", forceResolve);
    if ($("sgExport")) $("sgExport").addEventListener("click", exportSession);
    if ($("sgDeleteSession")) $("sgDeleteSession").addEventListener("click", deleteSession);
    host.querySelectorAll(".sg-copy").forEach(function (button) {
      button.addEventListener("click", function () {
        var link = button.getAttribute("data-link");
        (navigator.clipboard ? navigator.clipboard.writeText(link) : Promise.reject())
          .then(function () {
            button.textContent = t("sg_copied", "已复制");
          })
          .catch(function () {
            window.prompt(t("sg_copy_link", "复制座位链接"), link);
          });
      });
    });
  }

  function submitAction() {
    const choice = document.querySelector("input[name=sgChoice]:checked")?.value || "";
    if (state.session.classic_id) {
      if (choice) return controlSession("act", {seat: state.seat, choice});
      $("sgActProgress").textContent = t("sg_classics_choice", "请先选择一项");
      document.querySelector("input[name=sgChoice]")?.focus();
      return;
    }
    const action = $("sgAction").value.trim();
    if (!action && !choice) {
      $("sgActProgress").textContent = t("sg_need_action", "写下你的行动，或选一个做法");
      $("sgAction").focus();
      return;
    }
    try {
      controlSession("act", {seat: state.seat, action, choice, decision: roundUI.decision(state.session)});
    } catch (err) {
      $("sgActProgress").textContent = err.message;
    }
  }

  function forceResolve() {
    controlSession("resolve");
  }

  function exportSession() {
    api("GET", "/api/research/games/sessions/" + encodeURIComponent(state.session.id) + "/export")
      .then(function (data) {
        var blob = new Blob([data.markdown], { type: "text/markdown;charset=utf-8" });
        var link = document.createElement("a");
        link.href = gwURL(URL.createObjectURL(blob));
        link.download = data.filename;
        document.body.appendChild(link);
        link.click();
        setTimeout(function () {
          URL.revokeObjectURL(link.href);
          link.remove();
        }, 0);
      })
      .catch(function (err) {
        window.alert(err.message);
      });
  }

  function deleteSession() {
    if (!window.confirm(t("sg_confirm_delete_session", "删除这局对局记录？"))) return;
    api("POST", "/api/research/games/sessions/" + encodeURIComponent(state.session.id) + "/delete", {})
      .then(function () {
        newDesign();
        refreshLists();
      })
      .catch(function (err) {
        window.alert(err.message);
      });
  }

  /* ------------------------------------------------------------------ side */

  function createdAt(item) {
    if (!item.created_at) return "";
    const date = new Date(item.created_at * 1000);
    const text = date.toLocaleString(document.documentElement.lang || "zh-CN", {
      month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit"
    });
    return '<span class="rw-hist-meta">' + esc(text) + "</span>";
  }

  function renderLists() {
    var games = $("sgGames");
    games.innerHTML = gwHTML(state.games.length
      ? state.games.map(function (g) {
          var active = state.game && state.game.id === g.id ? " is-active" : "";
          return (
            '<button type="button" class="rw-history-item' + active + '" data-game="' + esc(g.id) + '"><span class="rw-hist-title">' +
            esc(g.title) + '</span><span class="rw-hist-meta">' + esc(tf("sg_game_meta", "{roles} 个角色 · {rounds} 轮", g)) + "</span>" + createdAt(g) + "</button>"
          );
        }).join("")
      : '<p class="rw-hint">' + esc(t("sg_no_games", "还没有游戏")) + "</p>");
    var sessions = $("sgSessions");
    sessions.innerHTML = gwHTML(state.sessions.length
      ? state.sessions.map(function (s) {
          var active = state.session && state.session.id === s.id ? " is-active" : "";
          const labels = {finished: t("sg_st_finished", "对局结束"), failed: t("sg_interrupted", "推进中断"),
            paused: t("sg_paused", "已在回合边界暂停"), debriefing: t("sg_st_debriefing", "正在复盘…")};
          const progress = labels[s.status] || tf("sg_progress", "第 {i}/{n} 轮", { i: Math.min(s.round_index + 1, s.round_count), n: s.round_count });
          return (
            '<button type="button" class="rw-history-item' + active + '" data-session="' + esc(s.id) + '"><span class="rw-hist-title">' +
            esc(s.title) + '</span><span class="rw-hist-meta">' + esc(progress) + " · " +
            esc(tf("sg_seat_meta", "{agents} 居民 / {humans} 真人", s)) + "</span>" + createdAt(s) + "</button>"
          );
        }).join("")
      : '<p class="rw-hint">' + esc(t("sg_no_sessions", "还没有对局")) + "</p>");
  }

  /* ------------------------------------------------------------------ init */

  function init() {
    if (!$("rwPaneGame")) return;
    var tabs = Array.from(document.querySelectorAll(".rw-tab"));
    var select = $("rwToolSelect");
    tabs.forEach(function (tab, index) {
      var option = new Option(tab.textContent, tab.dataset.tab);
      option.dataset.i18n = tab.dataset.i18n;
      select.add(option);
      tab.tabIndex = index === 0 ? 0 : -1;
      tab.addEventListener("click", function () {
        showTab(tab.dataset.tab);
      });
      tab.addEventListener("keydown", function (event) {
        var indexByKey = {ArrowRight: (index + 1) % tabs.length,
          ArrowLeft: (index + tabs.length - 1) % tabs.length, Home: 0, End: tabs.length - 1};
        if (!Object.hasOwn(indexByKey, event.key)) return;
        event.preventDefault();
        var next = tabs[indexByKey[event.key]];
        next.focus();
        next.click();
      });
    });
    select?.addEventListener("change", function () {
      tabs[select.selectedIndex].click();
    });
    var range = [];
    for (var n = 2; n <= 8; n += 1) range.push(n);
    fillSelect($("sgRounds"), range, t("sg_auto", "自动"));
    fillSelect($("sgRoles"), range, t("sg_auto", "自动"));
    document.querySelectorAll("#sgDesign, [data-sg-template]").forEach(button => button.addEventListener("click", design));
    $("sgGames").addEventListener("click", function (event) {
      var item = event.target.closest("[data-game]");
      if (item) openGame(item.getAttribute("data-game"));
    });
    $("sgSessions").addEventListener("click", function (event) {
      var item = event.target.closest("[data-session]");
      if (item) openSession(item.getAttribute("data-session"), "");
    });
    document.addEventListener("locale-changed", function () {
      renderLists();
      renderGame();
      renderSession();
    });

    var query = params();
    var seat = query.get("seat") || "";
    var sessionId = query.get("session") || "";
    if (query.get("tab") === "game" || (sessionId && (!query.get("tab") || seat))) showTab("game");
    else if (["policy", "replication", "worlds", "organization-intelligence", "forecast", "governance"].indexOf(query.get("tab")) >= 0) showTab(query.get("tab"));

    if (sessionId && seat) {
      // Player view: one role, nothing else on the page.
      document.body.classList.add("sg-player");
      openSession(sessionId, seat);
      return;
    }
    api("GET", "/api/research/context")
      .then(function (context) {
        state.providers = context.providers || [];
        fillProviders();
      })
      .catch(function () {
        fillProviders();
      });
    if (sessionId) openSession(sessionId, "");
    Promise.all([loadCities(), refreshLists()]).catch(function (err) {
      setProgress(err.message, "error");
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
