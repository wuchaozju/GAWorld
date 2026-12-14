/* DOM wiring for the twin mobile client.
 *
 * Deliberately thin: everything worth testing lives in core.js. This file
 * holds only the browser-API glue a headless test cannot meaningfully drive —
 * Geolocation, IndexedDB, fetch, canvas, and event listeners.
 */
(function () {
  "use strict";

  const core = window.GAWorldTwinCore;
  const TOKEN_KEY = "gaworld.twin.token";
  const INTRO_KEY = "gaworld.twin.introSeen";
  const DB_NAME = "gaworld-twin";
  const STORE = "queue";
  const POLL_MS = 30000;

  const OWNER_KEY = "gaworld.twin.personalOwner";
  const AGENT_KEY = "gaworld.twin.boundAgent";
  const AUTO_KEY = "gaworld.twin.autoSample";
  const AUTO_INTERVAL_MIN = 10;

  let token = localStorage.getItem(TOKEN_KEY) || "";
  let selectedTag = "work";
  let trailPoints = [];
  let lastAutoSampleTs = null;
  let pendingManualReport = null;
  let lastAgentList = {};
  let agentId = localStorage.getItem(AGENT_KEY);
  let pollTimer;
  let reconnect;
  let replayTimer;
  let refreshSequence = 0;
  let placeSequence = 0;
  let reportBusy = false;
  let allReports = [];
  let allPoints = [];
  let selectedDay = "";
  let lastDay = "";
  let bindingVersion = 0;
  let notebook;

  function navigate() {
    const target = location.hash.slice(1);
    const page = ["record", "history", "settings", "personal"].includes(target) ? target : "today";
    document.querySelectorAll("[data-page]").forEach(node => { node.hidden = node.dataset.page !== page; });
    document.querySelectorAll("[data-nav]").forEach(node => {
      if (node.dataset.nav === (page === "personal" ? "settings" : page)) node.setAttribute("aria-current", "page");
      else node.removeAttribute("aria-current");
    });
    clearInterval(replayTimer);
    if (page !== "personal") el("pairDetails").open = false;
    window.scrollTo(0, 0);
  }

  function feedback(text) { el("feedback").textContent = text; }

  function stopSession() {
    clearInterval(pollTimer);
    reconnect = null;
    clearInterval(replayTimer);
    refreshSequence++;
    bindingVersion++;
    closePicker();
  }


  const el = function (id) { return document.getElementById(id); };

  /* -- offline queue (IndexedDB) ------------------------------------- */

  function openDb() {
    return new Promise(function (resolve, reject) {
      const request = indexedDB.open(DB_NAME, 1);
      request.onupgradeneeded = function () {
        request.result.createObjectStore(STORE, {keyPath: "report_id"});
      };
      request.onsuccess = function () { resolve(request.result); };
      request.onerror = function () { reject(request.error); };
    });
  }

  function queueTx(mode, fn) {
    return openDb().then(function (db) {
      return new Promise(function (resolve, reject) {
        const tx = db.transaction(STORE, mode);
        const result = fn(tx.objectStore(STORE));
        tx.oncomplete = function () { resolve(result && result.result); };
        tx.onerror = function () { reject(tx.error); };
      });
    });
  }

  function enqueue(report) {
    return queueTx("readwrite", function (store) { return store.put(report); });
  }

  function readQueue() {
    return queueTx("readonly", function (store) { return store.getAll(); })
      .then(function (rows) { return rows || []; });
  }

  function removeSynced(ids) {
    return queueTx("readwrite", function (store) {
      ids.forEach(function (id) { store.delete(id); });
      return null;
    });
  }

  /* -- API ----------------------------------------------------------- */

  function api(path, options) {
    const opts = options || {};
    const headers = {"Content-Type": "application/json"};
    if (token) { headers.Authorization = "Bearer " + token; }
    return fetch(path, {
      method: opts.method || "GET",
      headers: headers,
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    }).then(function (response) {
      return response.json().then(function (data) {
        return {status: response.status, data: data};
      });
    });
  }

  /* -- rendering ------------------------------------------------------ */

  function renderTagGrid() {
    const grid = el("tagGrid");
    grid.innerHTML = "";
    core.ACTION_TAGS.forEach(function (tag) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = core.TAG_LABELS[tag] || tag;
      button.setAttribute("aria-pressed", String(tag === selectedTag));
      button.addEventListener("click", function () {
        selectedTag = tag;
        renderTagGrid();
      });
      grid.appendChild(button);
    });
  }

  function renderSnapshot(snapshot) {
    const nowTs = Date.now() / 1000;
    const label = core.syncLabel(snapshot, nowTs);
    const badge = el("syncState");
    badge.textContent = label;
    badge.setAttribute("data-sync", label);

    const report = snapshot.report;
    el("avatar").setAttribute("data-state", report ? report.action_tag : "rest");
    el("currentState").textContent = report
      ? (core.TAG_LABELS[report.action_tag] || report.action_tag)
        + " · " + core.locationLabel(report)
      : "还没有上报过";

    const notice = core.outOfMapNotice(report);
    el("notice").textContent = notice;
    el("notice").hidden = !notice;
  }

  function drawTrail(points) {
    const canvas = el("trail");
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    const outside = points.filter(function (p) { return p.out_of_map; }).length;
    el("trailSummary").textContent = points.length
      ? points.length + " 个位置点" + (points.length === 1 ? "，尚未形成路线" : "")
        + (outside ? " · " + outside + " 个在仿真地图外" : "")
      : "尚无有效位置记录";
    el("replayButton").disabled = trailPoints.length < 2;
    if (!points.length) {
      ctx.fillStyle = "#486554";
      ctx.font = "16px sans-serif";
      ctx.fillText("这一天还没有轨迹", 20, 30);
      return;
    }
    const bounds = core.trailBounds(trailPoints.length ? trailPoints : points);
    const projected = points.map(function (p) {
      return core.projectPoint(p, bounds, w, h, 24);
    });

    ctx.strokeStyle = "#3e765c";
    ctx.lineWidth = 2;
    ctx.beginPath();
    projected.forEach(function (pt, i) {
      if (i === 0) { ctx.moveTo(pt.x, pt.y); } else { ctx.lineTo(pt.x, pt.y); }
    });
    ctx.stroke();

    projected.forEach(function (pt, i) {
      const last = i === projected.length - 1;
      ctx.beginPath();
      ctx.fillStyle = last ? "#bc643e" : "#386a51";
      ctx.arc(pt.x, pt.y, last ? 7 : 4, 0, Math.PI * 2);
      ctx.fill();
    });
  }

  function renderLife(data) {
    const diary = (data.diary || {}).text || "";
    el("lifeDiary").textContent = diary
      ? (data.diary.day ? "第 " + data.diary.day + " 天\n\n" : "") + diary
      : "还没有日记。跑一次仿真后这里会出现它写的东西。";

    const bars = core.stateBars(data.state);
    const stateEl = el("lifeState");
    stateEl.innerHTML = "";
    bars.forEach(function (bar) {
      const row = document.createElement("div");
      row.className = "bar-row";

      const name = document.createElement("span");
      name.className = "name";
      name.textContent = bar.label;

      const track = document.createElement("span");
      track.className = "bar-track";
      const fill = document.createElement("span");
      fill.className = "bar-fill";
      fill.setAttribute("data-tone", bar.tone);
      fill.style.width = bar.percent + "%";
      track.appendChild(fill);

      const pct = document.createElement("span");
      pct.className = "pct";
      pct.textContent = bar.percent;

      row.appendChild(name);
      row.appendChild(track);
      row.appendChild(pct);
      stateEl.appendChild(row);
    });

    const TIERS = {life_goals: "人生", long_term_goals: "长期", short_term_goals: "近期"};
    const goalsEl = el("lifeGoals");
    goalsEl.innerHTML = "";
    Object.keys(TIERS).forEach(function (tier) {
      ((data.goals || {})[tier] || []).forEach(function (goal) {
        const li = document.createElement("li");
        const badge = document.createElement("span");
        badge.className = "tier";
        badge.textContent = TIERS[tier];
        const text = document.createElement("span");
        text.textContent = goal.title || "";
        li.appendChild(badge);
        li.appendChild(text);
        goalsEl.appendChild(li);
      });
    });
  }

  function renderHistory(reports) {
    const listEl = el("historyList");
    listEl.innerHTML = "";
    const today = reports;

    if (!today.length) {
      const empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = "这一天还没有上报。";
      listEl.appendChild(empty);
      return;
    }

    today.forEach(function (report) {
      const row = document.createElement("div");
      row.className = "history-row";

      const time = document.createElement("span");
      time.className = "time";
      const when = new Date((Number(report.ts) + Number(report.tz_offset || 0) * 60) * 1000);
      time.textContent = when.toISOString().slice(11, 16);

      const what = document.createElement("span");
      what.className = "what";
      const select = document.createElement("select");
      select.setAttribute("aria-label", "更正行为");
      core.ACTION_TAGS.forEach(function (tag) {
        const option = document.createElement("option");
        option.value = tag;
        option.textContent = core.TAG_LABELS[tag] || tag;
        option.selected = tag === report.action_tag;
        select.appendChild(option);
      });
      select.addEventListener("change", function () {
        amend(report.report_id, "update", {action_tag: select.value});
      });
      const where = document.createElement("div");
      where.className = "where";
      where.textContent = core.locationLabel(report)
        + (report.note ? " · " + report.note : "");
      what.appendChild(select);
      what.appendChild(where);

      const del = document.createElement("button");
      del.type = "button";
      del.className = "del";
      del.setAttribute("aria-label", "删除这条上报");
      del.textContent = "✕";
      del.addEventListener("click", function () {
        /* Deletion cannot be undone from the phone, so it asks first. */
        if (window.confirm("删除这条上报？无法撤销。")) {
          amend(report.report_id, "delete");
        }
      });

      row.appendChild(time);
      row.appendChild(what);
      row.appendChild(del);
      listEl.appendChild(row);
    });
  }

  function amend(target, op, patch) {
    return api("/api/twin/amend", {
      method: "POST",
      body: {
        target: target,
        op: op,
        patch: patch || {},
        amend_id: (crypto.randomUUID && crypto.randomUUID())
          || String(Date.now()) + Math.random().toString(16).slice(2),
      },
    }).then(function (result) {
      if (result.status !== 200) throw new Error();
      feedback("记录已更新");
      return refresh();
    }).catch(function () {
      feedback("更新失败，请联网后重试。");
      renderActivity();
    });
  }

  /* Temporal animation: replay the day's points along their own timeline. */
  function replayTrail() {
    if (trailPoints.length < 2) { drawTrail(trailPoints); return; }
    let index = 1;
    clearInterval(replayTimer);
    replayTimer = setInterval(function () {
      drawTrail(trailPoints.slice(0, index));
      index += 1;
      if (index > trailPoints.length) { clearInterval(replayTimer); }
    }, 240);
  }

  /* -- flows ---------------------------------------------------------- */

  function renderActivity() {
    clearInterval(replayTimer);
    const today = core.localDayKey({ts: Date.now() / 1000, tz_offset: -new Date().getTimezoneOffset()});
    const days = [...new Set([today, ...allReports.map(core.localDayKey)])].sort().reverse();
    if (!days.includes(selectedDay) || (today !== lastDay && selectedDay === lastDay)) selectedDay = today;
    lastDay = today;
    const picker = el("historyDay");
    picker.replaceChildren(...days.map(day => new Option(day === today ? "今天 · " + day : day, day)));
    picker.value = selectedDay;
    const activity = core.activityDay(allReports, allPoints, selectedDay);
    trailPoints = activity.points;
    drawTrail(trailPoints);
    renderHistory(activity.reports);
  }

  function refresh() {
    if (!token) { return Promise.resolve(); }
    const sequence = ++refreshSequence;
    return Promise.all([
      api("/api/twin/snapshot"),
      api("/api/twin/trail"),
      api("/api/twin/life"),
      api("/api/twin/reports"),
    ])
      .then(function (results) {
        if (sequence !== refreshSequence || el("main").hidden) return;
        const snapshot = results[0];
        const trail = results[1];
        if (snapshot.status === 401 || trail.status === 401) {
          return signOut();
        }
        /* 409 = valid token, no agent chosen yet (a rebind can land here too). */
        if (snapshot.status === 409) {
          return showAgentGate();
        }
        if (results.some(result => result.status !== 200)) throw new Error();
        renderSnapshot(snapshot.data);
        allReports = results[3].data.reports || [];
        allPoints = trail.data.points || [];
        renderActivity();
        renderLife(results[2].data || {});
        renderRepeat(snapshot.data.report);
      })
      .catch(function () {
        /* Offline: keep the last render rather than blanking the screen. */
        if (sequence === refreshSequence) el("syncState").textContent = "暂未连接";
      });
  }

  function flushQueue() {
    if (!token || !agentId || el("main").hidden) return Promise.resolve();
    const version = bindingVersion;
    return readQueue().then(function (rows) {
      if (version !== bindingVersion) return;
      const queue = rows.filter(row => row.bound_agent == null || String(row.bound_agent) === String(agentId));
      if (!queue.length) {
        el("queueState").textContent = "";
        return null;
      }
      el("queueState").textContent = "待上传 " + queue.length + " 条";
      return api("/api/twin/report", {method: "POST", body: queue})
        .then(function (result) {
          if (result.status !== 200) {
            el("queueState").textContent = result.status === 409
              ? "绑定已变更，记录仍留在本机。" : "尚未上传，请检查连接后重试。";
            return null;
          }
          /* The server is idempotent on report_id, so everything we just sent
           * is now durable regardless of accepted-vs-duplicate. */
          const ids = queue.map(function (r) { return r.report_id; });
          return removeSynced(ids).then(function () {
            el("queueState").textContent = "";
            return refresh();
          });
        })
        .catch(function () {
          el("queueState").textContent = "待上传 " + queue.length + " 条（离线）";
        });
    });
  }

  function currentPosition() {
    return new Promise(function (resolve) {
      if (!navigator.geolocation) { return resolve(null); }
      navigator.geolocation.getCurrentPosition(
        function (position) { resolve(position.coords); },
        function () { resolve(null); },
        {enableHighAccuracy: true, timeout: 10000, maximumAge: 60000}
      );
    });
  }

  function renderRepeat(report) {
    const button = el("repeatButton");
    if (!report || !report.action_tag) {
      button.hidden = true;
      return;
    }
    button.hidden = false;
    button.textContent = "和刚才一样 · "
      + (core.TAG_LABELS[report.action_tag] || report.action_tag);
    button.onclick = function () {
      selectedTag = report.action_tag;
      renderTagGrid();
      submitReport();
    };
  }

  function newReportId() {
    return (crypto.randomUUID && crypto.randomUUID())
      || String(Date.now()) + Math.random().toString(16).slice(2);
  }

  function sendReport(coords, options) {
    const opts = options || {};
    const report = core.buildReport({
      reportId: newReportId(),
      ts: Math.floor(Date.now() / 1000),
      tzOffset: -new Date().getTimezoneOffset(),
      coords: coords,
      tag: opts.tag || selectedTag,
      note: opts.note === undefined ? el("noteInput").value : opts.note,
      manual: !!opts.manual,
    });
    if (!agentId) return Promise.reject(new Error("未绑定居民"));
    report.bound_agent = agentId;
    return enqueue(report).then(flushQueue).then(function () {
      feedback(el("queueState").textContent || "行为已上报");
      if (opts.note === undefined) { el("noteInput").value = ""; }
    });
  }

  /* -- manual place picking ------------------------------------------- */

  function renderPlaces(places) {
    const listEl = el("placeList");
    listEl.innerHTML = "";
    (places || []).forEach(function (place) {
      const button = document.createElement("button");
      button.type = "button";
      const name = document.createElement("span");
      name.textContent = place.name;
      const dist = document.createElement("span");
      dist.className = "dist";
      dist.textContent = place.distance_km + " km";
      button.appendChild(name);
      button.appendChild(dist);
      button.addEventListener("click", function () {
        const tag = pendingManualReport && pendingManualReport.tag;
        closePicker();
        /* A manually chosen node still travels as a coordinate, so the server
         * runs the same snapping and out-of-map logic as a real GPS fix — the
         * client never gets to assert a node id directly. */
        sendReport(
          {latitude: place.lat, longitude: place.lng, accuracy: 0},
          {manual: true, tag: tag}
        ).catch(() => feedback("保存失败，请重试。"));
      });
      listEl.appendChild(button);
    });
  }

  function openPicker() {
    pendingManualReport = {tag: selectedTag};
    el("placePicker").hidden = false;
    el("placeSearch").value = "";
    el("placeList").textContent = "正在读取地点…";
    el("placePicker").scrollIntoView({block: "nearest"});
    searchPlaces();
  }

  function closePicker() {
    placeSequence++;
    el("placePicker").hidden = true;
    pendingManualReport = null;
  }

  async function searchPlaces() {
    const sequence = ++placeSequence;
    const q = encodeURIComponent(el("placeSearch").value.trim());
    try {
      const result = await api("/api/twin/places?q=" + q);
      if (sequence !== placeSequence) return;
      if (result.status !== 200) throw new Error();
      renderPlaces(result.data.places);
      if (!result.data.places.length) el("placeList").textContent = "没有匹配的地点。";
    } catch {
      if (sequence === placeSequence) el("placeList").textContent = "地点列表暂不可用，仍可仅上报行为。";
    }
  }

  async function submitReport() {
    if (reportBusy) return;
    if (!agentId) return feedback("请先联网确认绑定的居民。");
    const version = bindingVersion;
    reportBusy = true;
    el("reportButton").disabled = true;
    closePicker();
    try {
      const coords = await currentPosition();
      if (version !== bindingVersion) return;
      if (coords) await sendReport(coords);
      else openPicker();
    } catch {
      feedback("未能保存，请重试。");
    } finally {
      reportBusy = false;
      el("reportButton").disabled = false;
    }
  }

  /* -- auto-sampling --------------------------------------------------- */

  function maybeAutoSample() {
    if (!el("autoSample").checked) { return; }
    const visible = document.visibilityState === "visible";
    const now = Date.now() / 1000;
    if (!core.shouldAutoSample(lastAutoSampleTs, now, AUTO_INTERVAL_MIN, visible)) {
      return;
    }
    const version = bindingVersion;
    currentPosition().then(function (coords) {
      if (!coords || version !== bindingVersion) { return; }
      lastAutoSampleTs = now;
      /* Auto samples carry the last chosen tag and no note: they record where
       * you were, not a fresh claim about what you were doing. */
      sendReport(coords, {note: ""}).catch(() => feedback("自动记录保存失败。"));
    });
  }

  function showAuthGate() {
    stopSession();
    el("intro").hidden = true;
    el("agentGate").hidden = true;
    el("main").hidden = true;
    el("authGate").hidden = false;
  }

  /* -- agent selection ------------------------------------------------- */

  function renderAgents(data) {
    const listEl = el("agentList");
    listEl.innerHTML = "";
    const needle = el("agentSearch").value.trim().toLowerCase();

    (data.agents || []).forEach(function (agent) {
      if (needle && agent.name.toLowerCase().indexOf(needle) === -1
          && String(agent.id).indexOf(needle) === -1) {
        return;
      }
      const button = document.createElement("button");
      button.type = "button";
      /* An agent another phone already twins is shown but not selectable:
       * hiding it entirely would make the roster look wrong to someone who
       * knows that resident exists. */
      button.disabled = !!agent.taken && agent.id !== data.current;

      const name = document.createElement("span");
      name.textContent = agent.name
        + (agent.job ? " · " + agent.job : "")
        + (agent.id === data.current ? "（当前）" : "");

      const note = document.createElement("span");
      note.className = "dist";
      if (button.disabled) {
        note.textContent = "已被占用";
      } else if (!agent.simulated) {
        /* Reports still record, but nothing steps this agent, so it will
         * never mirror. Say so before the choice, not after. */
        note.textContent = "未在仿真中";
      } else {
        note.textContent = "#" + agent.id;
      }

      button.appendChild(name);
      button.appendChild(note);
      button.addEventListener("click", function () {
        api("/api/twin/bind", {method: "POST", body: {agent_id: agent.id}})
          .then(function (result) {
            if (result.status !== 200) {
              /* Silently doing nothing on a rejected bind made the tap look
               * broken. Refresh so the roster reflects reality, then say why
               * — showAgentGate clears the message, so order matters. */
              showAgentGate();
              el("agentError").textContent = result.status === 409
                ? "这一位已经被另一台设备孪生了。"
                : ((result.data && result.data.error) || "选择失败，请重试。");
              return;
            }
            el("agentError").textContent = "";
            el("agentGate").hidden = true;
            start(result.data.agent_id);
          }).catch(() => { el("agentError").textContent = "连接失败，请重试。"; });
      });
      listEl.appendChild(button);
    });
    if (!listEl.childElementCount) listEl.textContent = "没有匹配的居民。";
  }

  function showAgentGate() {
    stopSession();
    el("cancelSwitch").hidden = !agentId;
    el("agentList").replaceChildren();
    el("intro").hidden = true;
    el("authGate").hidden = true;
    el("main").hidden = true;
    el("agentGate").hidden = false;
    el("agentSearch").value = "";
    el("agentError").textContent = "";
    lastAgentList = {};
    api("/api/twin/agents").then(function (result) {
      if (result.status === 401) { return signOut(); }
      if (result.status !== 200) throw new Error();
      lastAgentList = result.data || {};
      renderAgents(lastAgentList);
    }).catch(() => { el("agentError").textContent = "无法读取名单，请联网后刷新页面。"; });
  }

  function dismissIntro() {
    localStorage.setItem(INTRO_KEY, "1");
    showAuthGate();
  }

  function signOut() {
    notebook.setOwner(null);
    localStorage.removeItem(OWNER_KEY);
    token = "";
    agentId = null;
    localStorage.removeItem(AGENT_KEY);
    localStorage.removeItem(TOKEN_KEY);
    el("main").hidden = true;
    /* Signing out returns to the gate, not the intro: the user has already
     * seen the explainer and just needs to re-enter a code. */
    showAuthGate();
  }

  function signIn() {
    const code = el("codeInput").value.trim();
    if (!code) { return; }
    if (el("codeSubmit").disabled) return;
    el("codeSubmit").disabled = true;
    el("authError").textContent = "";
    api("/api/twin/auth", {method: "POST", body: {code: code}})
      .then(function (result) {
        if (result.status !== 200 || !result.data.token) {
          el("authError").textContent = "邀请码或配对码无效、已使用或已过期。";
          return;
        }
        localStorage.removeItem(OWNER_KEY);
        el("codeInput").value = "";
        token = result.data.token;
        localStorage.setItem(TOKEN_KEY, token);
        /* An unbound invite code means the user picks their own agent. */
        if (result.data.agent_id === null || result.data.agent_id === undefined) {
          showAgentGate();
        } else {
          start(result.data.agent_id);
        }
      })
      .catch(function () {
        el("authError").textContent = "无法连接服务器";
      }).finally(() => { el("codeSubmit").disabled = false; });
  }

  function start(boundAgent) {
    stopSession();
    const version = bindingVersion;
    if (boundAgent != null) {
      agentId = String(boundAgent);
      localStorage.setItem(AGENT_KEY, agentId);
    }
    allReports = [];
    allPoints = [];
    selectedDay = "";
    lastAutoSampleTs = null;
    renderActivity();
    renderSnapshot({});
    renderLife({});
    renderRepeat(null);
    el("agentLabel").textContent = "我的居民";
    el("avatar").replaceChildren();
    el("noteInput").value = "";
    feedback("");
    el("intro").hidden = el("agentGate").hidden = el("authGate").hidden = true;
    el("main").hidden = false;
    el("autoSample").checked = localStorage.getItem(AUTO_KEY) === "1";
    notebook.setOwner(localStorage.getItem(OWNER_KEY));
    renderTagGrid();
    navigate();

    async function synchronize() {
      const result = await api("/api/twin/profile");
      if (version !== bindingVersion) return;
      if (result.status === 401) return signOut();
      if (result.status === 409) {
        agentId = null;
        localStorage.removeItem(AGENT_KEY);
        return showAgentGate();
      }
      if (result.status !== 200) throw new Error();
      agentId = String(result.data.agent_id);
      localStorage.setItem(AGENT_KEY, agentId);
      if (result.data.personal_owner) {
        localStorage.setItem(OWNER_KEY, result.data.personal_owner);
        notebook.setOwner(result.data.personal_owner);
        notebook.sync();
      }
      el("avatar").innerHTML = result.data.avatar_svg || "";
      el("agentLabel").textContent = result.data.label || "居民 #" + agentId;
      await flushQueue();
      if (version !== bindingVersion) return;
      await refresh();
    }
    let syncing = false;
    async function tick(sample) {
      if (syncing || version !== bindingVersion) return;
      syncing = true;
      try {
        await synchronize();
        if (sample && version === bindingVersion) maybeAutoSample();
      } catch {
        if (version === bindingVersion) el("syncState").textContent = "暂未连接";
      } finally { syncing = false; }
    }
    reconnect = () => tick(false);
    reconnect();
    pollTimer = setInterval(() => tick(true), POLL_MS);
  }

  function init() {
    notebook = window.createTwinNotebook(api, signOut);
    window.addEventListener("storage", event => { if (event.key === TOKEN_KEY) location.reload(); });
    window.addEventListener("hashchange", navigate);
    el("historyDay").onchange = function () { selectedDay = this.value; renderActivity(); };
    el("codeForm").onsubmit = function (event) { event.preventDefault(); signIn(); };
    el("cancelSwitch").onclick = () => start();
    el("introStart").addEventListener("click", dismissIntro);
    el("reportButton").addEventListener("click", submitReport);
    el("replayButton").addEventListener("click", replayTrail);
    el("placeCancel").addEventListener("click", function () {
      const tag = pendingManualReport && pendingManualReport.tag;
      closePicker();
      /* "Activity only": send with no usable fix. The server flags it
       * out-of-map and the mirror channel skips the position, but the
       * behaviour is still recorded. */
      sendReport({latitude: 0, longitude: 0, accuracy: 0}, {manual: true, tag: tag}).catch(() => feedback("未能保存，请重试。"));
    });
    el("placeSearch").addEventListener("input", searchPlaces);
    el("agentSearch").addEventListener("input", function () {
      renderAgents(lastAgentList);
    });
    el("switchAgent").onclick = async function () {
      if (reportBusy) return feedback("请等待本次记录完成。");
      try {
        const queue = await readQueue();
        if (queue.some(row => row.bound_agent == null || String(row.bound_agent) === String(agentId))) {
          return feedback("请先联网同步待上传的记录，再更换居民。");
        }
        showAgentGate();
      } catch { feedback("无法读取待上传的记录，请重试。"); }
    };
    el("autoSample").addEventListener("change", function () {
      localStorage.setItem(AUTO_KEY, el("autoSample").checked ? "1" : "0");
    });
    window.addEventListener("online", () => reconnect?.());

    if (token) {
      start();
    } else if (core.shouldShowIntro(!!token, !!localStorage.getItem(INTRO_KEY))) {
      el("intro").hidden = false;
    } else {
      showAuthGate();
    }

    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("sw.js").catch(function () {});
    }
  }

  document.addEventListener("DOMContentLoaded", init);
}());
