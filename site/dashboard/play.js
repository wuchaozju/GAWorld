/* A local rehearsal never contacts the play API. Live rooms take their roster,
 * lease and simulation state from /api/play, and their feed only from records. */
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const url = path => window.GAWorldURL ? GAWorldURL.url(path) : path;
  const REFRESH_MS = 5000, HEARTBEAT_MS = 30000;
  const tables = ["multiplayer.act", "multiplayer.say", "multiplayer.presence", "agent.step"];
  const colors = ["mint", "blue", "peach", "lemon", "lilac", "beige", "coral", "teal"];
  const cast = ["林夏", "陈屿", "苏晴", "周伯", "叶青", "陆川", "小满", "阿哲"];
  let play, world, source, poll, heartbeatDue = 0;
  let local = false, busy = false, refreshing = false, offline = false;
  let roster = new Map(), claims = new Map(), available = [];
  const events = [];
  let lastStep, lastRoster, lastList;
  let notice = null;

  function element(tag, className, text) {
    const el = document.createElement(tag);
    el.className = className;
    if (text != null) el.textContent = text;
    return el;
  }

  function portrait(id) {
    const index = Math.abs(Number(id) - 1) % colors.length;
    const icon = element("span", "portrait");
    icon.setAttribute("aria-hidden", "true");
    icon.style.setProperty("--index", index);
    icon.style.backgroundColor = "var(--" + colors[index] + ")";
    return icon;
  }

  function nameOf(id) {
    return roster.get(id)?.name || "#" + id;
  }

  function identity(person, holder) {
    const copy = element("div", "identity");
    const job = local && __("play.job_" + person.id);
    copy.append(element("strong", "", person.name));
    copy.append(element(job || holder ? "span" : "small", "number", "#" + person.id));
    if (holder) copy.append(element("small", "", __f("play.played_by", { player: holder.player })));
    else if (job) copy.append(element("small", "", job));
    return copy;
  }

  function renderList() {
    const query = $("pSearch").value.trim().toLowerCase();
    const free = $("pFree").checked;
    const signature = JSON.stringify([getLocale(), play.residents, play.claims, play.mine, query, free]);
    if (lastList === signature) return;
    lastList = signature;
    const matches = play.residents.filter(({ id, name }) =>
      (!free || !claims.has(id)) && (!query || name.toLowerCase().includes(query)
        || (/^#?\d+$/.test(query) && Number(query.replace("#", "")) === id)));
    available = matches.filter(r => !claims.has(r.id));
    $("pCount").textContent = matches.length;
    $("pEmpty").hidden = matches.length > 0;
    $("pClear").hidden = !query && !free;
    $("pEmptyText").textContent = !roster.size ? __("play.no_residents") : __("play.no_match");
    $("pPickHint").textContent = !roster.size ? __("play.no_residents")
      : !available.length ? __("play.no_free") : __("play.pick");
    const list = $("pResidents");
    const focused = document.activeElement.closest(".play-row")?.dataset.id;
    const rows = matches.map(person => {
      const holder = claims.get(person.id);
      const mine = person.id === play.mine;
      const row = element("div", "play-row" + (mine ? " mine" : holder ? " taken" : ""));
      row.dataset.id = person.id;
      row.append(portrait(person.id), identity(person, !mine && holder));
      if (mine) row.append(element("span", "badge", __("play.you")));
      else if (!holder) {
        const label = play.mine == null ? __("play.claim") : __("play.switch");
        const button = element("button", "", label);
        button.type = "button";
        button.setAttribute("aria-label", label + " " + person.name + " #" + person.id);
        button.addEventListener("click", () => changeResident(person.id, button));
        row.append(button);
      }
      return row;
    });
    list.replaceChildren(...rows);
    if (focused) rows.find(row => row.dataset.id === focused)?.querySelector("button")?.focus({preventScroll: true});
    updateControls();
  }

  function editor(talk) {
    $("pActMode").setAttribute("aria-pressed", String(!talk));
    $("pSayMode").setAttribute("aria-pressed", String(talk));
    $("pActForm").hidden = talk;
    $("pSayForm").hidden = !talk;
    updateEditor();
  }

  function updateControls() {
    for (const button of $("pResidents").querySelectorAll("button")) button.disabled = busy || offline;
    $("pRandom").disabled = busy || offline || !available.length;
    $("pRelease").disabled = busy || offline;
    updateEditor();
  }

  function updateEditor() {
    if (!play || play.mine == null) return;
    const noTarget = roster.size < 2;
    const talk = !$("pSayForm").hidden;
    const blocked = busy || offline || !play.running;
    $("pSayTo").disabled = busy || noTarget;
    $("pActForm").querySelector("button").disabled = blocked || !$("pAct").value.trim();
    $("pSayForm").querySelector("button").disabled = blocked || !$("pSayTo").value || !$("pSay").value.trim();
    $("pEditorHint").textContent = talk && noTarget ? __("play.no_target")
      : !play.running ? __("play.draft") : local ? __("play.local_send")
      : talk ? __("play.public") : __("play.next");
  }

  function feedback(key = "", error = "") {
    notice = {key, error};
    $("pStatus").textContent = error || (key && __(key));
    $("pStatus").classList.toggle("error", !!error);
  }

  function render() {
    if (!play) return;
    const mine = play.mine;
    $("pWorld").textContent = local ? __("play.demo_world") : play.world.name;
    $("pMode").textContent = local ? __("play.demo") : play.running ? __("play.status_running") : __("play.status_stopped");
    $("pMode").classList.toggle("stopped", !play.running);
    $("pHint").textContent = local ? __("play.demo_hint") : (!play.running && mine == null) ? __("play.wait")
      : play.world.visibility === "open" ? __f("play.count", { n: claims.size }) : __("play.closed");
    $("pSetup").hidden = !local;
    $("pInvite").hidden = local || play.world.visibility !== "open";
    $("pRun").hidden = local || play.running || !world.can_write;
    $("pControls").hidden = $("pRelease").hidden = mine == null;
    $("pUnclaimed").hidden = mine != null;
    $("pBoard").classList.toggle("has-role", mine != null);
    renderList();
    if (mine != null) {
      const person = roster.get(mine);
      $("pMine").replaceChildren(portrait(mine), identity(person));
      const key = JSON.stringify([getLocale(), mine, play.residents]);
      if (lastRoster !== key) {
        const target = $("pSayTo");
        const keep = target.value;
        const options = play.residents.filter(r => r.id !== mine).map(r => new Option(r.name + " · #" + r.id, r.id));
        target.replaceChildren(...options);
        // If the recipient disappears, never silently send the draft to somebody else.
        if (lastRoster && !options.some(option => option.value === keep)) {
          const removed = new Option(__("play.select_again"), "");
          removed.disabled = true;
          target.prepend(removed);
          target.value = "";
        } else if (keep) target.value = keep;
        lastRoster = key;
      }
    }
    updateControls();
    renderStep();
    feedState();
    if (notice) feedback(notice.key, notice.error);
  }

  function applyState(data) {
    const changed = data.mine !== play?.mine;
    play = data;
    roster = new Map(data.residents.map(r => [r.id, r]));
    claims = new Map(data.claims.map(c => [c.agent_id, c]));
    if (changed) {
      lastStep = lastRoster = null;
      $("pAct").value = $("pSay").value = "";
      $("pSayTo").replaceChildren();
      editor(false);
      feedback();
    }
    $("pBoard").hidden = false;
    render();
  }

  // Rehearsals use only an in-memory roster and log. No simulated replies.
  function rehearsal() {
    local = true;
    $("pRelease").dataset.i18n = "play.end_preview";
    $("pRelease").textContent = __("play.end_preview");
    applyState({
      residents: cast.map((name, i) => ({ id: i + 1, name })),
      running: true, mine: null, claims: [],
    });
    addEvent("example", { agent_id: 1, key: "play.example_shop" });
    addEvent("example", { agent_id: 2, key: "play.example_market" });
  }

  function localChange(id) {
    const old = play.mine;
    const next = id == null ? [] : [{ agent_id: id, mine: true }];
    applyState({ ...play, mine: id, claims: next });
    if (old != null) addEvent("local_release", { agent_id: old });
    if (id != null) addEvent("local_claim", { agent_id: id });
  }

  function renderStep() {
    const box = $("pNow");
    box.hidden = !lastStep;
    if (!lastStep) return;
    const {location, activity, action} = lastStep;
    const what = [...new Set([activity, action].filter(Boolean))].join(" · ");
    box.textContent = [timeOf(lastStep), location, what].filter(Boolean).join(" · ");
  }

  function timeOf(row) {
    if (row._day != null) return "D" + row._day + " " + (row._time || "");
    return row._time || new Date(row._wall * 1000).toLocaleTimeString(getLocale(), {hour: "2-digit", minute: "2-digit"});
  }

  function feedState() {
    const online = source?.readyState === 1;
    $("pFeedState").classList.toggle("connected", online);
    $("pFeedState").textContent = local ? __("play.local_feed") : online ? __("play.live") : __("play.connecting");
  }

  function entry({table, row}) {
    const line = element("div", "event");
    const text = element("div", "");
    const name = row.agent_name || nameOf(row.agent_id);
    const target = row.target_name || nameOf(row.target_id);
    const speaker = row.player ? __f("play.speaker", { name, player: row.player }) : name;
    text.append(element("strong", "", speaker));
    if (table === "example") text.append(__(row.key));
    else if (table === "multiplayer.say") text.append(__f("play.said", { target, text: row.text }));
    else if (table === "multiplayer.act") text.append(row.text);
    else if (table === "multiplayer.presence") text.append(__("play.presence_" + row.event));
    else text.append(table === "local_claim" ? __("play.local_claim") : __("play.local_release"));
    const stamp = table === "example" ? element("small", "", __("play.sample")) : element("time", "", timeOf(row));
    line.append(portrait(row.agent_id), text, stamp);
    return line;
  }

  function addEvent(table, row) {
    if (table === "agent.step") {
      if (play.mine != null && Number(row.agent_id) === play.mine) {
        lastStep = row;
        renderStep();
      }
      return;
    }
    if (table === "multiplayer.presence") {
      if (!["claim", "release", "lapse"].includes(row.event)) return;
      refresh();
    }
    const feed = $("pFeed");
    if (!events.length) feed.replaceChildren();
    events.unshift({ table, row: { _wall: Date.now() / 1000, ...row } });
    feed.prepend(entry(events[0]));
    if (events.length > 100) {
      events.pop();
      feed.lastChild.remove();
    }
  }

  function listen() {
    if (source || !window.EventSource) return;
    source = new EventSource(url("/api/events/stream?tables=" + encodeURIComponent(tables.join(","))));
    source.onopen = feedState;
    source.onerror = () => {
      // Recheck the selected world before opening another stream.
      closeStream();
      feedState();
    };
    for (const table of tables) source.addEventListener(table, event => {
      if (event.target !== source) return;
      let row;
      try { row = JSON.parse(event.data); } catch { return; }
      if (row && typeof row === "object") addEvent(table, row);
    });
  }

  function closeStream() {
    if (source) source.close();
    source = null;
  }

  async function api(path, body, keepalive = false) {
    const options = body ? {
      method: "POST", keepalive,
      headers: { "Content-Type": "application/json", "X-GAWorld-World": world.id },
      body: JSON.stringify(body),
    } : { cache: "no-store" };
    if (!keepalive) options.signal = AbortSignal.timeout(15000);
    const resp = await fetch(path, options);
    if (!resp.ok) {
      const data = await resp.json().catch(() => ({}));
      throw Object.assign(new Error(data.error || __("play.unavailable")), {status: resp.status});
    }
    return resp.json();
  }

  function post(action, payload) {
    return api("/api/play/" + action, payload);
  }

  async function mutate(button, task, releasing = false) {
    if (busy || offline || button.disabled) return;
    busy = true;
    const restore = releasing ? setButtonBusy(button, "play.releasing") : null;
    updateControls();
    feedback();
    try {
      await task();
    } catch (err) {
      if (err.status === 409) await refresh(true);
      feedback("", err.status ? err.message : __("play.failed"));
      $("pStatus").scrollIntoView({block: "nearest"});
    } finally {
      busy = false;
      restore?.();
      updateControls();
    }
  }

  function changeResident(id, button) {
    if (($("pAct").value.trim() || $("pSay").value.trim()) && !confirm(__("play.discard"))) return;
    mutate(button, async () => {
      if (local) localChange(id);
      else {
        if (id == null) await post("release", {});
        else await post("claim", { agent_id: id });
        heartbeatDue = Date.now() + HEARTBEAT_MS;
        await refresh(true);
      }
      if (id != null && play?.mine === id) {
        $("pActMode").focus({preventScroll: true});
        $("pRole").scrollIntoView({block: "nearest"});
      } else if (id == null && play && play.mine == null) {
        $("pRosterTitle").focus({preventScroll: true});
        $("pRosterTitle").scrollIntoView({block: "nearest"});
      }
    }, id == null);
  }

  function send(event) {
    event.preventDefault();
    const talk = event.currentTarget.id === "pSayForm";
    const input = $(talk ? "pSay" : "pAct");
    const draft = input.value;
    const payload = {text: draft.trim()};
    if (talk) payload.target_id = Number($("pSayTo").value);
    if (!payload.text || play.mine == null || !play.running || (talk && !$("pSayTo").value)) return;
    mutate(event.currentTarget.querySelector("button"), async () => {
      if (local) addEvent(talk ? "multiplayer.say" : "multiplayer.act", {agent_id: play.mine, ...payload});
      else await post(talk ? "say" : "act", payload);
      if (input.value === draft) input.value = "";
      feedback(local ? "play.logged" : "play.sent");
      // On small screens the confirmation can fall just below the keyboard.
      const receipt = local ? $("pFeed").firstElementChild : $("pStatus");
      receipt.scrollIntoView({block: "nearest"});
    });
  }

  // A console keeps iframes alive. A world switch in another tab must not
  // retarget this room's actions, drafts, event stream or release request.
  let request = 0, gate = null;
  function showGate(kind, worlds = []) {
    gate = {kind, worlds};
    clearInterval(poll);
    closeStream();
    play = null;
    events.length = 0;
    $("pGuide").close();
    lastList = null;
    $("pBoard").hidden = $("pPlace").hidden = $("pConnection").hidden = true;
    $("pInvite").hidden = $("pRun").hidden = true;
    $("pHint").textContent = "";
    $("pGate").hidden = false;
    $("pGateTitle").textContent = __("play.gate_" + kind);
    $("pGateHint").textContent = __("play.gate_" + kind + "_hint");
    const choices = worlds.filter(w => w.can_write || w.visibility === "open");
    $("pWorlds").replaceChildren(...choices.map(w => {
      const link = element("a", "outline", w.name + " · " + w.owner);
      link.href = url("/play/" + encodeURIComponent(w.id));
      link.target = "_top";
      return link;
    }));
    const action = $("pGateAction");
    const login = kind === "login";
    action.hidden = !login && kind !== "choose";
    action.textContent = login ? __("play.login") : __("play.manage");
    action.href = login ? url("/login?next=" + encodeURIComponent("/console#play")) : url("/console#myworlds");
    $("pRetry").textContent = kind === "choose" ? __("play.refresh") : __("play.retry");
  }

  async function refresh(force = false) {
    if (local || gate || (!force && (busy || refreshing))) return;
    refreshing = true;
    const id = ++request;
    try {
      const data = await api("/api/play");
      if (id !== request || (busy && !force)) return;
      if (data.world.id !== world.id) return showGate("changed");
      offline = false;
      $("pConnection").hidden = true;
      applyState(data);
      listen();
      // Renew only the resident that the latest poll still says we hold.
      if (play.mine != null && !busy && Date.now() >= heartbeatDue) {
        heartbeatDue = Date.now() + HEARTBEAT_MS;
        await post("claim", {agent_id: play.mine});
      }
    } catch (err) {
      if (id !== request) return;
      if (err.status === 401) return showGate("login");
      if (err.status === 403) return showGate("changed");
      if (!play) return showGate("error");
      offline = true;
      $("pConnection").className = "error";
      $("pConnection").textContent = __("play.reconnect");
      $("pConnection").hidden = false;
      updateControls();
    } finally {
      if (id === request) refreshing = false;
    }
  }

  async function start() {
    try {
      const data = await api("/api/worlds");
      const expected = await window.parent.GAWorldConsole?.worldReady;
      if (expected != null && expected !== (data.current?.id || "")) return showGate("changed");
      if (data.mode === "single") rehearsal();
      else if (data.mode === "accounts") {
        world = data.current;
        if (!world || (!world.can_write && world.visibility !== "open")) return showGate("choose", data.worlds);
        heartbeatDue = Date.now() + HEARTBEAT_MS;
        await refresh();
        if (gate) return;
        poll = setInterval(() => refresh(), REFRESH_MS);
      } else return showGate("error");
      $("pPlace").hidden = false;
      $("pConnection").hidden = true;
      renderHistory();
    } catch (err) {
      showGate(err.status === 401 ? "login" : "error");
    }
  }

  function renderHistory() {
    $("pFeed").replaceChildren(...(events.length ? events.map(entry) : [element("p", "", __("play.feed_empty"))]));
  }

  function guide(panel, title) {
    for (const id of ["pHow", "pConnect", "pShare"]) $(id).hidden = id !== panel;
    $("pGuideTitle").dataset.i18n = title;
    $("pGuideTitle").textContent = __(title);
    $("pHowMode").hidden = !local;
    $("pGuide").showModal();
  }

  $("pRules").onclick = () => guide("pHow", "play.rules");
  $("pSetup").onclick = () => guide("pConnect", "play.setup");
  $("pInvite").onclick = () => {
    $("pLink").value = location.origin + url("/play/" + encodeURIComponent(world.id));
    $("pLocalhost").hidden = !["127.0.0.1", "localhost", "[::1]"].includes(location.hostname);
    $("pCopied").textContent = "";
    guide("pShare", "play.invite");
  };
  $("pClose").onclick = () => $("pGuide").close();
  $("pCopy").onclick = async () => {
    try {
      await navigator.clipboard.writeText($("pLink").value);
      $("pCopied").textContent = __("play.copied");
    } catch {
      $("pLink").select();
      $("pCopied").textContent = __("play.manual");
    }
  };
  $("pRetry").onclick = () => {
    if (gate.kind === "changed") window.top.location.reload();
    else location.reload();
  };
  $("pSearch").oninput = $("pFree").onchange = renderList;
  $("pClear").onclick = () => {
    $("pSearch").value = "";
    $("pFree").checked = false;
    renderList();
    $("pSearch").focus();
  };
  $("pActMode").onclick = () => editor(false);
  $("pSayMode").onclick = () => editor(true);
  $("pAct").oninput = $("pSay").oninput = $("pSayTo").onchange = () => {
    if (notice?.key) feedback();
    updateEditor();
  };
  $("pActForm").onsubmit = $("pSayForm").onsubmit = send;
  $("pRandom").onclick = () => {
    if (available.length) changeResident(available[Math.floor(Math.random() * available.length)].id, $("pRandom"));
  };
  $("pRelease").onclick = () => changeResident(null, $("pRelease"));

  window.addEventListener("pagehide", () => {
    clearInterval(poll);
    closeStream();
    if (!local && play?.mine != null) api("/api/play/release", {}, true).catch(() => {});
  });
  window.addEventListener("pageshow", event => {
    if (event.persisted && !local) location.reload();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && play && !local) refresh();
  });
  document.addEventListener("locale-changed", () => {
    if (gate) showGate(gate.kind, gate.worlds);
    if (play) {
      render();
      renderHistory();
      if (offline) $("pConnection").textContent = __("play.reconnect");
    }
  });
  if (getLocale()) start();
  else document.addEventListener("locale-changed", start, {once: true});
})();
