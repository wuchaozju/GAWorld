
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
// 同居模式 (Roommate Mode) — front-end controller (v2: pixel canvas + auto-play).
//
// Long-lived game. Server keeps the session in memory; front-end polls and
// renders. Key behaviours:
//
//   POST /api/games/roommate/start      → { ...session } (zero model calls)
//   POST /api/games/roommate/tick       → advance N ticks (cost = interactions)
//   POST /api/games/roommate/end        → mark finished
//
// Render model (v2):
//   - The apartment is a 640x400 pixel-art canvas (16px grid). The first
//     draw paints the floor plan + furniture sprites once; subsequent
//     draws just animate residents and bubble positions.
//   - Speech bubbles are HTML overlays anchored to resident sprite pixels
//     by reading the canvas bounding rect, so they survive any zoom.
//   - The next timer is armed after each response. Polling a pending
//     conversation is read-only even when playback is paused.

(function () {
  "use strict";

  const $ = (sel, root) => (root || document).querySelector(sel);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));


  // All resident coordinates are foot points in this 640 × 400 dollhouse.
  const CANVAS_W = 640;
  const CANVAS_H = 400;
  const TILE = 8;
  // Five bedrooms stacked on the right side, each with its own door, bed,
//   and standing spots. The back-end mirrors this with a single SLEEP_ROOMS
//   tuple (master, second, third, fourth, fifth) and assigns residents
//   to the next free one when the session opens.
  const ROOMS = [
    { id: "kitchen", label: "厨房",  x: 12,  y: 12,  w: 168, h: 172 },
    { id: "living",  label: "客厅",  x: 188, y: 12,  w: 168, h: 172 },
    // Bedrooms — five small, vertically stacked cells. Each is 60×82
    // so a single bed + standing spots fit comfortably.
    { id: "master",  label: "主卧",  x: 364, y: 12,  w: 80,  h: 82 },
    { id: "second",  label: "次卧①", x: 448, y: 12,  w: 80,  h: 82 },
    { id: "third",   label: "次卧②", x: 532, y: 12,  w: 80,  h: 82 },
    { id: "fourth",  label: "次卧③", x: 364, y: 102, w: 80,  h: 82 },
    { id: "fifth",   label: "次卧④", x: 448, y: 102, w: 80,  h: 82 },
    { id: "study",   label: "书房",  x: 12,  y: 248, w: 180, h: 140 },
    { id: "bath",    label: "卫生间", x: 200, y: 248, w: 128, h: 140 },
    { id: "balcony", label: "阳台",  x: 336, y: 248, w: 160, h: 140 },
    { id: "hallway", label: "走廊",  x: 12,  y: 192, w: 600, h: 48 },
  ];
  const ROOM_DOORS = {
    kitchen: { x: 108, y: 184, side: "bottom" },
    living:  { x: 290, y: 184, side: "bottom" },
    master:  { x: 404, y: 94,  side: "bottom" },
    second:  { x: 488, y: 94,  side: "bottom" },
    third:   { x: 572, y: 94,  side: "bottom" },
    fourth:  { x: 404, y: 184, side: "bottom" },
    fifth:   { x: 488, y: 184, side: "bottom" },
    study:   { x: 154, y: 248, side: "top" },
    bath:    { x: 282, y: 248, side: "top" },
    balcony: { x: 424, y: 248, side: "top" },
  };
  const ROOM_SPOTS = Object.fromEntries(ROOMS.map(r => [r.id,
    [0.18,0.4,0.62,0.84].flatMap(t => [20,Math.min(52,r.h-16)].map(offset =>
      ({x: Math.round(r.x + r.w * t), y: r.y + r.h - offset})))]));
  const HALLWAY_PATH = [{x: 24, y: 216}, {x: 600, y: 216}];

  const SOLID_FURNITURE = new Set(["counter", "stove", "fridge", "sofa", "sofa_table",
    "tv", "tv_stand", "bed", "desk", "shelf", "tub", "toilet", "plant"]);

  // Search each room's floor on a four-pixel grid, with furniture as obstacles.
  // The final short step onto a bed or chair is intentional activity placement.
  function roomWalkPath(roomId, from, to) {
    const room = ROOMS.find(r => r.id === roomId);
    if (!room || roomId === "hallway") return [to];
    const step=4, cols=Math.floor((room.w-12)/step)+1, rows=Math.floor((room.h-16)/step)+1;
    const point=i => ({x:room.x+6+(i%cols)*step, y:room.y+8+Math.floor(i/cols)*step});
    const solids=(SPRITES[roomId] || []).filter(it => SOLID_FURNITURE.has(it.kind));
    const available=[];
    for(let i=0;i<cols*rows;i++) {
      const p=point(i);
      available[i]=!solids.some(it => p.x>=it.x-3 && p.x<=it.x+it.w+3 &&
        p.y>=it.y-2 && p.y<=it.y+it.h+3);
    }
    function nearest(p) {
      let best=-1, distance=Infinity;
      for(let i=0;i<available.length;i++) if(available[i]) {
        const q=point(i), d=(p.x-q.x)**2+(p.y-q.y)**2;
        if(d<distance) {best=i;distance=d;}
      }
      return best;
    }
    const first=nearest(from), last=nearest(to);
    if(first<0 || last<0) return [to];
    const queue=[first], previous=new Map([[first,-1]]);
    for(let cursor=0;cursor<queue.length && !previous.has(last);cursor++) {
      const i=queue[cursor], x=i%cols;
      const next=[i-cols,i+cols];
      if(x>0) next.push(i-1);
      if(x<cols-1) next.push(i+1);
      for(const n of next) if(n>=0 && n<available.length && available[n] && !previous.has(n)) {
        previous.set(n,i);queue.push(n);
      }
    }
    if(!previous.has(last)) return [to];
    const reverse=[];
    for(let i=last;i!==-1;i=previous.get(i)) reverse.push(point(i));
    const points=reverse.reverse(), turns=[];
    for(let i=0;i<points.length;i++) {
      const a=points[i-1],b=points[i],c=points[i+1];
      if(!a || !c || (b.x-a.x !== c.x-b.x) || (b.y-a.y !== c.y-b.y)) turns.push(b);
    }
    turns.push(to);
    return turns;
  }

  function computePath(fromRoom, fromSpot, toRoom, toSpot) {
    fromSpot = fromSpot || ROOM_SPOTS[fromRoom]?.[0] || ROOM_SPOTS.hallway[0];
    toSpot = toSpot || ROOM_SPOTS[toRoom]?.[0] || ROOM_SPOTS.hallway[0];
    if (fromRoom === toRoom) return roomWalkPath(toRoom,fromSpot,toSpot);
    const fromDoor = ROOM_DOORS[fromRoom] || {x: fromSpot.x, y: 216};
    const toDoor = ROOM_DOORS[toRoom] || {x: toSpot.x, y: 216};
    const points = [
      ...roomWalkPath(fromRoom,fromSpot,fromDoor),
      {x: fromDoor.x, y: 216}, {x: toDoor.x, y: 216}, toDoor,
      ...roomWalkPath(toRoom,toDoor,toSpot),
    ];
    return points.filter((p, i) => !i || p.x !== points[i-1].x || p.y !== points[i-1].y);
  }

  const floorSpotCache = new Map();
  function floorSpots(roomId) {
    if (floorSpotCache.has(roomId)) return floorSpotCache.get(roomId);
    const room = ROOMS.find(r => r.id === roomId) || ROOMS.find(r => r.id === "hallway");
    const solids=(SPRITES[room.id] || []).filter(it => SOLID_FURNITURE.has(it.kind));
    const valid=p => p.x>=room.x+12 && p.x<=room.x+room.w-12 &&
      p.y>=room.y+Math.min(36,room.h/2) && p.y<=room.y+room.h-12 &&
      !solids.some(it => p.x>=it.x-6 && p.x<=it.x+it.w+6 && p.y>=it.y-2 && p.y<=it.y+it.h+6);
    const selected=[];
    const distance=p => selected.length ? Math.min(...selected.map(q => (p.x-q.x)**2+(p.y-q.y)**2)) : 1e6;
    for (const p of ROOM_SPOTS[room.id]) if(valid(p) && distance(p)>=24**2) selected.push(p);
    const candidates=[];
    for(let y=room.y+room.h-12;y>=room.y+Math.min(36,room.h/2);y-=8) {
      for(let x=room.x+12;x<=room.x+room.w-12;x+=8) if(valid({x,y})) candidates.push({x,y});
    }
    while(selected.length<6) {
      let best=null, score=0;
      for(const p of candidates) if(distance(p)>score) {best=p;score=distance(p);}
      if(!best) break;
      selected.push(best);
    }
    floorSpotCache.set(roomId,selected);
    return selected;
  }

  function pickRoomSpot(roomId, agentId, activity = "") {
    const items = SPRITES[roomId] || [];
    const pose = pickPose({activity}, false, false);
    let kind = {cooking: "stove", sleeping: "bed", reading: "chair",
      phone: "sofa", eating: "sofa_table"}[pose];
    if (/洗澡|泡澡/.test(activity)) kind = "tub";
    if (/洗衣|洗碗|洗手/.test(activity)) kind = "sink";
    if (activity === "拿饮料") kind = "fridge";
    if (activity === "帮忙备菜") kind = "counter";
    const peers = (state.session?.residents || []).filter(r => r.room === roomId &&
      pickPose(r, false, false) === pose).sort((a,b) => a.agent_id-b.agent_id);
    const peerIndex = peers.findIndex(r => r.agent_id === agentId);
    const order = peerIndex < 0 ? Math.abs(Number(agentId)||0) : peerIndex;
    const matches = items.filter(it => it.kind === kind);
    const item = matches.length ? matches[order % matches.length] : null;
    if (item) {
      const index = peerIndex < 0 ? 0 : Math.floor(order / matches.length);
      const slots = Math.max(1, Math.floor(item.w / 22));
      const x = Math.round(item.x + item.w * ((index % slots) + 1) / (slots + 1));
      if (pose === "sleeping") return {x: item.x + 22 + (index % 2) * (item.w-44), y: item.y + 38};
      const room = ROOMS.find(r => r.id === roomId);
      const y = item.y + item.h + (pose === "phone" ? -3 : pose === "reading" ? 4 : 22) +
        Math.floor(index/slots)*24;
      return {x,y:Math.min(room.y+room.h-12,y)};
    }
    const spots=floorSpots(roomId);
    // Share the allocation across poses: a chatter and an exerciser cannot
    // each claim the first spare patch of floor.
    const roomPeers=(state.session?.residents || []).filter(r => r.room===roomId)
      .sort((a,b) => a.agent_id-b.agent_id);
    const roomIndex=roomPeers.findIndex(r => r.agent_id===agentId);
    return spots[(roomIndex<0 ? order : roomIndex) % spots.length];
  }

  // Mood -1..+1 -> color (red < 0, green > 0). Used by both the
  // pixel sprite shirt and the dashboard bar.
  function moodColor(score) {
    if (score >= 0) {
      const intensity = Math.min(1, score) * 0.6 + 0.4;
      return "hsl(120, 35%, " + Math.round(85 - intensity * 20) + "%)";
    } else {
      const intensity = Math.min(1, -score) * 0.6 + 0.4;
      return "hsl(8, 40%, " + Math.round(85 - intensity * 20) + "%)";
    }
  }

  const tr = (key, fallback) => typeof __ === "function" ? __("roommate." + key, fallback) : fallback;
  const fmt = (key, args, fallback) => {
    const id = "roommate." + key;
    const value = typeof __f === "function" ? __f(id, args) : id;
    return value !== id ? value : fallback.replace(/\{(\w+)\}/g, (_, k) => args[k]);
  };
  const roomLabelById = (s, id) => window.RoommateActions?.roomLabel(id, s)
    || (s.rooms || []).find(r => r.id === id)?.label || id || "";
  const hourText = n => String(n).padStart(2, "0") + ":00";
  const maxCast = () => state.catalogue?.max_agents || 6;
  const complete = () => state.session && (state.session.finished || !state.session.running);
  const state = {
    city: null, agents: [], picked: new Set(), catalogue: null,
    session: null, playing: false, speed: 1, pollTimer: null, busy: false,
    sprites: {}, spritesPainted: false, rafId: null, frameStamp: 0,
    bubbleTurnIdx: -1, bubbleTurnEventId: null, bubbleBuiltKey: null, bubbleTurnTimer: 0,
    currentChat: null, kind: "all", who: "", modalPlaying: false, suspended: false,
  };
  let household;
  let rosterVersion = 0;
  let pendingSince = 0;
  const path = "/api/games/roommate/";
  const sessionPath = id => path + "sessions/" + encodeURIComponent(id);
  async function api(url, body) {
    const options = { cache: "no-store", signal: AbortSignal.timeout(15000) };
    if (body) Object.assign(options, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    const response = await fetch(url, options);
    const data = await response.json().catch(() => null);
    if (!response.ok || !data) throw new Error(data?.error || "HTTP " + response.status);
    return data;
  }

  function error(message = "") {
    const box = $("#rError");
    box.hidden = !message;
    box.textContent = message;
  }

  const scenes = {
    fresh: [8, "初次合租，大家刚搬进来，商量如何分配公共空间。"],
    dinner: [18, "晚餐前，大家得商量谁掌勺、谁备菜、谁负责洗碗。"],
    movie: [20, "周末晚上，室友想在客厅一起追剧，片单还没定。"],
    quiet: [21, "有人要早睡，有人刚下班，大家需要商量夜间的作息。"],
  };

  function init() {
    const host = $("#roommateFilters");
    window.addEventListener("pageshow", e => { if (e.persisted) location.reload(); });
    household = RoommateActions.create({
      host: $("#rHousehold"), onOpen: suspend, onClose: release, onAssign: assign,
    });
    for (const type of ["input", "change"]) host.addEventListener(type, renderAgents);
    $("#rStartBtn").onclick = startSession;
    $("#rPickRandom").onclick = pickRandom;
    $("#rPickNone").onclick = () => { state.picked.clear(); renderAgents(); };
    $("#rCity").onchange = () => loadAgents($("#rCity").value);
    $("#rFilter").oninput = renderAgents;
    $("#rReset").onclick = () => {
      $("#rFilter").value = "";
      for (const input of host.querySelectorAll("[data-rf]")) input.value = "";
      renderAgents();
    };
    $("#rAgents").onchange = e => {
      const el = e.target;
      const id = Number(el.value);
      if (el.checked && state.picked.size < maxCast()) state.picked.add(id);
      else state.picked.delete(id);
      updateSelection();
    };
    $("#rChosen").onclick = event => {
      const button = event.target.closest("[data-remove]");
      if (button) {
        state.picked.delete(Number(button.dataset.remove));
        updateSelection();
        ($("#rChosen button") || $("#rFilter")).focus({preventScroll: true});
      }
    };
    $("#rPresets").onclick = event => {
      const scene = event.target.dataset.scene;
      if (!scene) return;
      const [hour, prompt] = scenes[scene];
      if (!$("#rHour").disabled) $("#rHour").value = hour;
      $("#rVibe").value = tr(scene + "Prompt", prompt);
      highlight("#rPresets", "scene", scene);
      preview();
    };
    $("#rHour").onchange = $("#rVibe").oninput = () => {
      highlight("#rPresets", "scene", "");
      preview();
    };

    $("#rResumeBtn").onclick = showRecords;
    $("#rRecords").onclose = release;
    $("#rBack").onclick = () => setup(false);
    $("#rAgain").onclick = () => setup(true);
    $("#rTick1Btn").onclick = () => requestTick(1);
    $("#rTick6Btn").onclick = () => requestTick(6);
    $("#rPauseBtn").onclick = pause;
    $("#rResumeCtrl").onclick = play;
    $(".speed-group").onclick = event => {
      const speed = event.target.dataset.speed;
      if (!speed) return;
      state.speed = Number(speed);
      highlight(".speed-group", "speed", speed);
      schedule();
    };
    $("#rEndBtn").onclick = () => {
      suspend();
      $("#rEndDialog").returnValue = "";
      $("#rEndDialog").showModal();
    };
    $("#rEndDialog").onclose = () => {
      if ($("#rEndDialog").returnValue !== "end") return release();
      state.modalPlaying = state.suspended = false;
      change("end", () => api(path + "end", {session_id: state.session.id}));
    };
    $("#rExportLink").onclick = exportMarkdown;
    $("#rCanvas").onclick = onCanvasClick;
    $("#rZoom").onclick = () => setZoom(!$(".r-viewport").classList.contains("expanded"));
    $("#rWho").onchange = e => { state.who = e.target.value; renderEvents(); };
    $("#rKinds").onclick = e => {
      if (e.target.dataset.kind) { state.kind = e.target.dataset.kind; renderEvents(); }
    };
    $("#rEvents").onclick = e => {
      const btn = e.target.closest("[data-chat]");
      if (btn) {
        selectChat(Number(btn.dataset.chat));
        $("#rConversation").scrollIntoView({block:"nearest"});
      }
    };
    $("#rPrev").onclick = () => navigate(-1);
    $("#rNext").onclick = () => navigate(1);
    $("#rLatest").onclick = () => selectChat(null);
    const resize = new ResizeObserver(() => {
      _geo.valid = false;
      if (state.session && !state.playing) renderBubbles();
    });
    resize.observe($("#rCanvas"));
    document.addEventListener("visibilitychange", () => {
      if (document.hidden && state.session) {
        state.modalPlaying = false;
        pause();
      } else schedule();
    });
    document.addEventListener("locale-changed", () => {
      renderFilters();
      renderAgents();
      if (state.session) {
        setZoom($(".r-viewport").classList.contains("expanded"));
        renderAll();
        if (!state.playing) paintPausedFrame();
      }
    });
    api("/api/population/schema").then(data => { state.schema = data; renderFilters(); })
      .catch(() => { $("#rAdvanced").hidden = true; });
    loadCatalogue();
    loadCities();
    preview();
  }

  function highlight(selector, field, selected) {
    for (const btn of document.querySelectorAll(selector + " button"))
      btn.setAttribute("aria-pressed", String(btn.dataset[field] === selected));
  }

  function renderFilters() {
    if (!state.schema) return;
    const host = $("#roommateFilters");
    host.innerHTML = gwHTML(GAWorldResidentFilters.controls(
      state.schema, GAWorldResidentFilters.read(host), "roommate", {query:false}));
  }

  function preview() {
    if (state.session) return;
    const ctx = $("#rPreview").getContext("2d");
    const hour = Number($("#rHour").value);
    ctx.imageSmoothingEnabled = false;
    paintApartment(ctx, hour);
    const slots = [[272, 116], [113, 145], [101, 350], [442, 335], [355, 158], [545, 226]];
    const people = new Map(state.agents.map(a => [a.id, a]));
    Array.from(state.picked).forEach((id, i) => {
      if (!people.has(id)) return;
      const [x, y] = slots[i];
      drawResident(ctx, x, y, {...people.get(id), agent_id: id, mood: 0}, "idle", 0, hour >= 22 || hour < 6);
    });
  }

  async function loadCatalogue() {
    try { state.catalogue = await api(path + "catalogue"); }
    catch (_) { state.catalogue = null; }
    const enabled = !!state.catalogue?.supports_start_hour;
    const hour = $("#rHour");
    if (enabled) {
      hour.replaceChildren(...Array.from({length:24}, (_, i) => new Option(hourText(i), i)));
      const selected = $('#rPresets [aria-pressed="true"]')?.dataset.scene;
      hour.value = scenes[selected]?.[0] ?? state.catalogue.default_start_hour ?? 8;
    }
    hour.disabled = !enabled;
    $("#rLegacy").hidden = enabled;
    preview();
  }

  async function loadCities() {
    const select = $("#rCity");
    try {
      const data = await api("/api/city/catalogue");
      select.replaceChildren(...(data.cities || []).map(c => new Option(c.display_name || c.name || c.slug, c.slug)));
      if (data.cities?.some(c => c.slug === data.selected)) select.value = data.selected;
      await loadAgents(select.value);
    } catch (err) {
      error(err.message);
      $("#rAgents").innerHTML = '<li><button class="button">' + esc(tr("retry","重试")) + '</button></li>';
      $("#rAgents button").onclick = loadCities;
    }
  }

  async function loadAgents(city, initial = []) {
    const version = ++rosterVersion;
    state.city = city;
    state.picked.clear();
    state.agents = [];
    state.loading = true;
    error();
    renderAgents();
    try {
      const data = await api("/api/games/agents?city=" + encodeURIComponent(city));
      if (version !== rosterVersion) return;
      state.agents = data.agents || [];
      state.picked = new Set(initial.filter(id => state.agents.some(a => a.id === id)));
      state.loading = false;
      renderAgents();
    } catch (err) {
      if (version !== rosterVersion) return;
      state.loading = false;
      error(err.message);
      $("#rAgents").innerHTML = '<li><button class="button">' + esc(tr("retry","重试")) + '</button></li>';
      $("#rAgents button").onclick = () => loadAgents(city, initial);
    }
  }

  function matchingAgents() {
    const filters = GAWorldResidentFilters.read($("#roommateFilters"));
    filters.query = $("#rFilter").value.trim().toLowerCase();
    return state.agents.filter(a => GAWorldResidentFilters.matches(a, filters));
  }

  function renderAgents() {
    const list = $("#rAgents");
    const filtered = matchingAgents();
    $("#roommateFilterCount").textContent = GAWorldResidentFilters.count(filtered.length, state.agents.length);
    $("#rPickRandom").disabled = filtered.length < 2;
    $("#rPickRandom").textContent = filtered.length < 2 ? tr("random","随机选 4 人") :
      fmt("draw", {n: Math.min(4, filtered.length)}, "随机选 {n} 人");
    const empty = state.loading ? tr("loading","正在载入…") : tr("empty","没有匹配的居民，试试换城市或调整筛选。");
    list.innerHTML = gwHTML(filtered.map(a => {
      const meta = [a.age ? fmt("age",{n:a.age},"{n}岁") : "", a.gender, a.job,
        ...[a.education,a.student_status].filter(v => v && v !== "未知").map(v => GAWorldResidentFilters.valueLabel(v))].filter(Boolean).join(" · ");
      return '<li><label title="' + esc(meta) + '"><input type="checkbox" value="' + esc(a.id) + '">'
        + '<span><b>' + esc(a.name) + '</b> <small>#' + esc(a.id) + '</small>'
        + '<span class="meta">' + esc(meta) + '</span></span></label></li>';
    }).join("") || '<li class="room-note">' + esc(empty) + '</li>');
    updateSelection();
  }

  function updateSelection() {
    const picked = state.picked;
    for (const input of document.querySelectorAll("#rAgents input")) {
      input.checked = picked.has(Number(input.value));
      input.disabled = !input.checked && picked.size >= maxCast();
    }
    $("#rPicked").textContent = picked.size;
    $("#rPickNone").disabled = !picked.size;
    $("#rStartBtn").disabled = picked.size < 2 || picked.size > maxCast();
    $("#rChosen").innerHTML = gwHTML(Array.from(picked).map(id => {
      const name = state.agents.find(a => a.id === id)?.name || "#" + id;
      return '<button data-remove="' + esc(id) + '" aria-label="' + esc(fmt("remove",{name},"移除{name}"))
        + '">' + esc(name) + ' <span aria-hidden="true">×</span></button>';
    }).join("") || '<span class="room-note">' + esc(tr("choose","选 2–6 位室友，也可以随机抽取。")) + '</span>');
    preview();
  }

  function pickRandom() {
    const pool = matchingAgents();
    for (let i = pool.length - 1; i > 0; --i) {
      const j = Math.floor(Math.random() * (i + 1));
      [pool[i], pool[j]] = [pool[j], pool[i]];
    }
    state.picked = new Set(pool.slice(0, 4).map(a => a.id));
    renderAgents();
  }

  async function startSession() {
    if (state.busy || state.picked.size < 2 || !$("#rTick").reportValidity() || !$("#rHours").reportValidity()) return;
    const body = { city: state.city, agent_ids: Array.from(state.picked), vibe: $("#rVibe").value.trim(),
      tick_minutes: Number($("#rTick").value), max_hours: Number($("#rHours").value) };
    if (!$("#rHour").disabled) body.start_hour = Number($("#rHour").value);
    state.busy = $("#rSetup").inert = true;
    error();
    try {
      const session = await api(path + "start", body);
      enterSession(session, $("#rAuto").checked);
    } catch (err) { error(err.message); }
    finally {
      state.busy = $("#rSetup").inert = false;
      if (state.session) { renderClock(); schedule(); }
    }
  }

  async function showRecords() {
    if (state.busy) return;
    const dialog = $("#rRecords");
    const box = $("#rSessions");
    suspend();
    dialog.showModal();
    box.textContent = tr("loading","正在载入…");
    try {
      const { sessions } = await api(path + "sessions");
      box.innerHTML = gwHTML(sessions.map(s => {
        const title = (s.residents || []).join(" · ");
        const created = s.created_at && new Date(s.created_at * 1000).toLocaleString(getLocale() || "zh-CN",
          {month: "short", day: "numeric", hour: "2-digit", minute: "2-digit"});
        const when = created ? fmt("created", {time: created}, "{time} 创建") : "";
        const info = [when, s.virtual_clock, s.city, s.vibe].filter(Boolean).join(" · ");
        return '<button data-session="' + esc(s.id) + '"><span><b>' + esc(title) + '</b><small>' + esc(info)
          + '</small></span><strong>' + esc(s.finished ? tr("review","回看") : tr("resume","继续")) + ' →</strong></button>';
      }).join("") || '<p>' + esc(tr("noSessions","还没有公寓记录。")) + '</p>');
    } catch (err) { box.textContent = err.message; }
    box.onclick = async e => {
      const id = e.target.closest("button")?.dataset.session;
      if (!id || state.busy) return;
      state.busy = true;
      try {
        const session = await api(sessionPath(id));
        if (!dialog.open) return;
        state.modalPlaying = false;
        dialog.close();
        enterSession(session, false);
      } catch (err) { box.textContent = err.message; }
      finally {
        state.busy = false;
        if (state.session) { renderClock(); schedule(); }
      }
    };
  }

  function setup(again) {
    if (state.busy) return;
    const s = state.session;
    state.playing = state.modalPlaying = false;
    clearTimeout(state.pollTimer);
    stopFrameLoop();
    state.session = null;
    household.close();
    error();
    $("#rBubbles").replaceChildren();
    showLive(false);
    if (again) {
      $("#rCity").value = s.city;
      $("#rVibe").value = s.vibe || "";
      $("#rTick").value = s.tick_minutes;
      $("#rHours").value = s.max_hours;
      $("#rHour").value = s.start_hour ?? 8;
      highlight("#rPresets", "scene", "");
      $("#rReset").click();
      loadAgents(s.city, s.residents.map(r => r.agent_id));
    }
    preview();
    window.scrollTo(0, 0);
  }

  function showLive(live) {
    $("#rSetup").hidden = $("#rIntro").hidden = live;
    $("#rLive").hidden = $("#rExportLink").hidden = $("#rBack").hidden = $("#rAptVibe").hidden = !live;
    $("#rAgain").hidden = !live || !complete();
  }

  function enterSession(session, auto) {
    clearTimeout(state.pollTimer);
    stopFrameLoop();
    pendingSince = 0;
    Object.assign(state, {
      session, playing: auto && !document.hidden && !session.finished,
      currentChat: null, kind: "all", who:"", sprites: {}, spritesPainted: false,
      bubbleTurnEventId:null, bubbleBuiltKey:null, bubbleTurnIdx:-1,
    });
    error();
    showLive(true);
    $("#rBubbles").replaceChildren();
    $("#rWho").replaceChildren(new Option(tr("everyone","所有室友"), ""),
      ...session.residents.map(r => new Option(r.name, r.agent_id)));
    setZoom(false);
    $("#rEvents").scrollTop = 0;
    $("#rRelations").replaceChildren();
    $("#rRelations").dataset.signature = "";
    paintPausedFrame();
    renderAll();
    if (state.playing) startFrameLoop();
    window.scrollTo(0, 0);
  }

  // Only one write or snapshot read may be in flight. Newer commands never race a late tick.
  function schedule() {
    clearTimeout(state.pollTimer);
    const s = state.session;
    if (!s || state.busy || complete() || document.hidden || state.suspended) return;
    if (s.interaction_status === "generating") {
      if (!pendingSince) pendingSince = Date.now();
      if (Date.now() - pendingSince < 92000) {
        state.pollTimer = setTimeout(() => change("read", () => api(sessionPath(s.id))), 1200);
        return;
      }
      // The server checks the dialogue watchdog on the next tick.
    } else pendingSince = 0;
    if (state.playing) state.pollTimer = setTimeout(() => requestTick(1), 6000 / state.speed);
  }

  function play() {
    if (!state.session || complete() || state.suspended || document.hidden) return;
    state.playing = true;
    error();
    renderClock();
    startFrameLoop();
    schedule();
  }

  function pause() {
    state.playing = false;
    if (!state.session) return;
    paintPausedFrame();
    renderClock();
    schedule();
  }

  function suspend() {
    state.modalPlaying = state.playing;
    state.suspended = true;
    pause();
  }

  function release() {
    state.suspended = false;
    if (state.modalPlaying) play();
    else schedule();
    state.modalPlaying = false;
  }

  function requestTick(steps) {
    return change("tick", () => api(path + "tick", { session_id: state.session.id, steps }));
  }

  async function change(kind, run) {
    if (!state.session || complete() || state.busy) return;
    state.busy = true;
    clearTimeout(state.pollTimer);
    renderClock();
    error();
    const seq = state.session.last_seq || 0;
    try {
      state.session = await run();
      const gotChat = state.session.events?.some(e => e.seq > seq && e.kind === "interact" && e.turns?.length);
      if (complete() || (gotChat && $("#rStopOnChat").checked)) {
        state.playing = state.modalPlaying = false;
      }
    } catch (err) {
      state.playing = state.modalPlaying = false;
      error(err.message);
    } finally {
      state.busy = false;
      renderAll();
      if (!state.playing) paintPausedFrame();
      if (!$("#rError").textContent) schedule();
      else $("#rError").scrollIntoView({block:"nearest"});
    }
  }

  async function assign(ids, action) {
    await change("direct", async () => {
      // Each command has its own server event. Keep prior successes visible if a later command fails.
      for (const agent_id of ids) {
        state.session = await api(sessionPath(state.session.id) + "/direct", {agent_id, ...action});
      }
      return state.session;
    });
  }

  function setZoom(zoom) {
    $(".r-viewport").classList.toggle("expanded", zoom);
    $("#rZoom").setAttribute("aria-pressed", String(zoom));
    $("#rZoom").textContent = zoom ? tr("fit","适应屏幕") : tr("zoom","放大公寓");
    _geo.valid = false;
  }

  function renderAll() {
    if (!state.session) return;
    renderClock();
    household.render(state.session);
    renderConversation();
    renderEvents();
    renderDashboard();
    renderActivityLine();
  }

  // ---- player-driven furniture click ----------------------------------
  // Convert a mouse event's pixel coordinates into the canvas's logical
  // 640×400 grid, then walk the furniture hitboxes (drawn last so they
  // sit on top of rugs and curtains) and return the first match. The
  // hit-test mirrors what is painted: ``SPRITES[roomId]`` lists items
  // in draw order, so iterating in reverse lets windows / plants win
  // over the rug underneath.
  function hitTestFurniture(canvasX, canvasY) {
    if (!state.session) return null;
    const items = [];
    for (const r of ROOMS) {
      const list = SPRITES[r.id] || [];
      // Reverse so visually-on-top pieces (plants, books, etc.) win.
      for (let i = list.length - 1; i >= 0; i--) {
        const it = list[i];
        items.push({ room: r, item: it });
      }
    }
    for (const { room, item } of items) {
      if (NON_INTERACTIVE_KINDS.has(item.kind)) continue;
      if (!FURNITURE_ACTION[item.kind]) continue;
      const x0 = item.x, y0 = item.y;
      const x1 = item.x + item.w;
      const y1 = item.y + item.h;
      if (canvasX >= x0 && canvasX < x1 && canvasY >= y0 && canvasY < y1) {
        return { room, item };
      }
    }
    return null;
  }

  function onCanvasClick(event) {
    if (state.busy || !state.session || complete()) return;
    _refreshGeometry();
    const hit = hitTestFurniture((event.clientX - _geo.rect.left) / _geo.scaleX, (event.clientY - _geo.rect.top) / _geo.scaleY);
    if (!hit) return;
    const action = FURNITURE_ACTION[hit.item.kind];
    const activities = action.activities.map(a =>
      a === "看窗外" && !state.catalogue?.supports_start_hour ? "发呆" : a);
    household.furniture({room:action.room || hit.room.id, label:action.label, activities});
  }

  function renderClock() {
    const s = state.session;
    const done = complete();
    const label = done ? tr("ended","已结束") : state.playing ? tr("running","播放中") : tr("paused","已暂停");
    $("#rClock").textContent = s.virtual_clock;
    $("#rStatus").textContent = label;
    $("#rStatus").classList.toggle("running", state.playing);
    $("#rAptVibe").textContent = s.vibe || tr("daily","没有预设剧情，让室友们自由相处。");
    $("#rAgain").hidden = !done;
    $("#rSummary").hidden = !done;
    if (done) $("#rSummary").textContent = summary(s);
    $("#rPauseBtn").hidden = done || !state.playing;
    $("#rResumeCtrl").hidden = done || state.playing;
    $("#rHint").hidden = $(".r-transport").hidden = $("#rEndBtn").hidden = $("#rStopOnChat").parentElement.hidden = done;
    const elapsed = s.virtual_clock_minutes - (s.opening_clock_minutes ?? 480);
    const limit = s.max_hours * 60;
    $("#rProgress").max = limit;
    $("#rProgress").value = elapsed;
    for (const count of [1, 6]) {
      const btn = $("#rTick" + count + "Btn");
      btn.textContent = fmt("minutes", {n: Math.min(count * s.tick_minutes, Math.max(0, limit - elapsed))}, "+{n} 分钟");
      btn.disabled = state.busy || done;
    }
    for (const id of ["#rBack", "#rEndBtn", "#rResumeBtn", "#rAgain"]) $(id).disabled = state.busy;
    $("#rHousehold").inert = state.busy;
    const pending = s.interaction_status === "generating";
    $("#rPending").hidden = !pending && s.interaction_status !== "failed";
    $("#rPending").textContent = pending ? tr("generating","室友正在交谈，等待对话生成…")
      : tr("failed","上次对话未生成，详情见公寓日记。");
  }

  // ----- pixel art -----
  function getCtx() {
    const canvas = $("#rCanvas");
    if (!canvas) return null;
    if (canvas.width !== CANVAS_W) canvas.width = CANVAS_W;
    if (canvas.height !== CANVAS_H) canvas.height = CANVAS_H;
    return canvas.getContext("2d");
  }

  // Space out guests whose shared activity would assign the same chair, hob or bed.
  // Prefer the original furniture spot, then the nearest free patch in the same room.
  function residentTargets(residents) {
    const taken = [];
    const targets = new Map();
    for (const resident of residents) {
      const {room, agent_id: id, activity} = resident;
      const target = pickRoomSpot(room, id, activity);
      const width = pickPose(resident, false, false) === "sleeping" ? 15 : 18;
      const clear = p => !taken.some(q => Math.abs(q.x-p.x) < width && Math.abs(q.y-p.y) < 31);
      let spot = target;
      if (!clear(target)) {
        let distance = Infinity;
        for (const candidate of floorSpots(room)) {
          const d = (target.x-candidate.x)**2 + (target.y-candidate.y)**2;
          if (d < distance && clear(candidate)) {
            distance = d;
            spot = candidate;
          }
        }
      }
      taken.push(spot);
      targets.set(id, spot);
    }
    return targets;
  }

  function retargetSprites(snap = false) {
    const session = state.session;
    if (!session) return;
    // Each server response replaces the session object. Only plan paths once per update.
    if (!snap && state.targetSession === session) return;
    state.targetSession = session;
    const now = performance.now();
    const residents = session.residents || [];
    const targets = residentTargets(residents);
    for (const r of residents) {
      const sp = state.sprites[r.agent_id] ||= {};
      const dest = targets.get(r.agent_id);
      const moved = !sp.lastSpot || dest.x !== sp.lastSpot.x || dest.y !== sp.lastSpot.y;
      if (snap || sp.x == null) {
        Object.assign(sp, dest, {tx: dest.x, ty: dest.y, path: null, isMoving: false, walkFrame: 0});
      } else if (r.room !== sp.lastRoom || moved) {
        const curSpot = {x: sp.x, y: sp.y};
        const physicalRoom = ROOMS.find(room => sp.x >= room.x && sp.x <= room.x+room.w &&
          sp.y >= room.y && sp.y <= room.y+room.h);
        const path = computePath(physicalRoom?.id || "hallway", curSpot, r.room, dest);
        // Use distance along the whole route. A short turn through a doorway must
        // not take as long as walking down the corridor, especially at 4× speed.
        let length = 0;
        let from = curSpot;
        sp.path = path.map(p => {
          length += Math.hypot(p.x - from.x, p.y - from.y);
          from = p;
          return {x: p.x, y: p.y, length};
        });
        sp.origin = curSpot;
        sp.tStart = now;
        sp.ms = Math.max(240, Math.min(2200, length * 5)) / Math.sqrt(state.speed);
        sp.isMoving = length > 0;
      }
      sp.lastRoom = r.room;
      sp.lastSpot = dest;
      sp.lastActivity = r.activity;
    }
  }

  function walk(sp, now) {
    const t = Math.max(0, Math.min((now - sp.tStart) / sp.ms, 1));
    if (t === 1) {
      Object.assign(sp, sp.lastSpot, {path: null, isMoving: false, walkFrame: 0});
      return;
    }
    const distance = sp.path.at(-1).length * t * t * (3 - 2 * t);
    let from = sp.origin;
    for (const to of sp.path) {
      if (to.length > distance) {
        const start = from.length || 0;
        const f = (distance - start) / (to.length - start);
        sp.x = from.x + (to.x - from.x) * f;
        sp.y = from.y + (to.y - from.y) * f;
        sp.walkFrame = Math.floor(distance / 11) % 2;
        break;
      }
      from = to;
    }
  }

  // Dimming helper: shift a hex colour towards a target by `amt` (0..1).
  function shade(hex, amt, target) {
    const h = parseInt(hex.slice(1), 16);
    let r = (h >> 16) & 0xff;
    let g = (h >> 8) & 0xff;
    let b = h & 0xff;
    const t = parseInt(target.slice(1), 16);
    const tr = (t >> 16) & 0xff;
    const tg = (t >> 8) & 0xff;
    const tb = t & 0xff;
    r = Math.round(r + (tr - r) * amt);
    g = Math.round(g + (tg - g) * amt);
    b = Math.round(b + (tb - b) * amt);
    return "#" + ((r << 16) | (g << 8) | b).toString(16).padStart(6, "0");
  }

  // Cache the house between updates. Switch window views, lamps and room labels
  // with the simulation clock and display language, without repainting every frame.
  let _bgCache = null;
  function getBgCache() {
    const hour = Math.floor((state.session?.virtual_clock_minutes ?? 480) / 60) % 24;
    const lang = document.documentElement?.lang;
    if (_bgCache?.hour === hour && _bgCache.lang === lang) return _bgCache.canvas;
    const canvas = document.createElement("canvas");
    canvas.width = CANVAS_W;
    canvas.height = CANVAS_H;
    const ctx = canvas.getContext("2d");
    ctx.imageSmoothingEnabled = false;
    paintApartment(ctx, hour);
    _bgCache = {canvas, hour, lang};
    return canvas;
  }

  function paintApartment(ctx, hour = 8) {
    ctx.fillStyle = "#443d3c";
    ctx.fillRect(0, 0, CANVAS_W, CANVAS_H);
    for (const r of ROOMS) {
      ctx.save();
      ctx.beginPath(); ctx.rect(r.x, r.y, r.w, r.h); ctx.clip();
      paintFloor(ctx, r);
      paintFloorDetails(ctx, r);
      // Rugs always belong below furniture.
      for (const it of SPRITES[r.id] || []) if (it.kind === "rug") SPRITE_DRAW.rug(ctx, it);
      paintAtmosphere(ctx, r);
      ctx.restore();
      paintWalls(ctx, r);
      if (r.id !== "hallway") paintWallDecor(ctx, r, hour);
      for (const it of SPRITES[r.id] || []) if (it.kind !== "rug") SPRITE_DRAW[it.kind]?.(ctx, it);
      paintRoomLabel(ctx, r);
    }
    // Entry alcove belongs to the corridor, with shoes, a bench and coats.
    const entry = {id: "entry", label: "玄关", x: 504, y: 248, w: 124, h: 140};
    paintFloor(ctx, entry); paintWalls(ctx, entry);
    SPRITE_DRAW.shelf(ctx, {x: 516, y: 302, w: 98, h: 32});
    SPRITE_DRAW.plant(ctx, {x: 596, y: 348, w: 16, h: 22});
    ctx.fillStyle = "#796b68"; ctx.fillRect(528, 346, 54, 24);
    ctx.fillStyle = "#baa58e"; ctx.fillRect(531, 349, 48, 18);
    for (let i=0; i<3; i++) {
      ctx.fillStyle = ["#ae6e57", "#657b83", "#818a69"][i];
      ctx.fillRect(526+i*24, 274, 14, 20);
      ctx.fillStyle = "#e7d9bc"; ctx.fillRect(531+i*24, 271, 4, 3);
    }
    paintRoomLabel(ctx, entry);
    paintWindows(ctx, Number(hour));
    paintWaypointOverlay(ctx);
  }

  function paintWindows(ctx, hour) {
    const night = hour >= 20 || hour < 6;
    const dusk = hour >= 17 || hour < 8;
    function skyline(x, y, w, h) {
      ctx.fillStyle = night ? "#22305a" : dusk ? "#e58867" : "#87c9e0";
      ctx.fillRect(x,y,w,h);
      ctx.fillStyle = night ? "#4e5982" : dusk ? "#ffc676" : "#f9e8c0";
      ctx.fillRect(x,y+Math.floor(h*.4),w,Math.ceil(h*.6));
      const unit = w > 50 ? 2 : 1;
      const cx = x+Math.floor(w*.65), cy = y+Math.floor(h*.22);
      ctx.fillStyle = "#fff5bc";
      ctx.fillRect(cx-unit*2,cy-unit*3,4*unit,6*unit);
      ctx.fillRect(cx-unit*3,cy-unit*2,6*unit,4*unit);
      ctx.fillStyle = night ? "#fcdfba" : "#fff8ed";
      for (let i=3; i<w-4; i+=13) ctx.fillRect(x+i,y+(i*7)%9+2,night?1:4,1);
      for (let i=0;i<w;i+=8) {
        const height = Math.floor(h*(.22 + (i*3%19)/50));
        const width = Math.min(w-i,8);
        ctx.fillStyle = night ? (i%16 ? "#182844" : "#253659") : (i%16 ? "#577c8f" : "#689994");
        ctx.fillRect(x+i,y+h-height,width,height);
        if (width<6) continue;
        ctx.fillStyle = night ? "#f6ba72" : "#b1d6d0";
        for(let j=3;j<height;j+=5) ctx.fillRect(x+i+2+(j+i)%3,y+h-j,2,2);
      }
    }
    for (const room of ROOMS) {
      const window = SPRITES[room.id].find(it => it.kind === "window");
      if (!window) continue;
      const {x,y,w,h} = window;
      const offset = room.id === "living" ? 10 : 0;
      skyline(x+offset,y,w-offset,h);
      ctx.fillStyle="#795348"; ctx.fillRect(x+w/2-1,y,2,h);
    }
    // The cutaway beside the bedrooms opens to the neighbourhood.
    skyline(532,102,80,82);
    ctx.fillStyle = "#3e3845";
    ctx.fillRect(532,168,80,3);
    for (let i=534;i<612;i+=8) ctx.fillRect(i,171,2,13);
    if (night || dusk) {
      ctx.fillStyle = night ? "rgba(23,33,79,.24)" : "rgba(255,119,61,.09)";
      ctx.fillRect(0,0,CANVAS_W,CANVAS_H);
      for(const [x,y] of [[62,48],[258,48],[374,74],[518,20],[604,20],[518,110],[42,289],[594,270]]) {
        for (let i=5;i>0;i--) {
          ctx.fillStyle = "rgba(255,203,91,.075)";
          ctx.fillRect(x-i*5,y-i*3,10*i,7*i);
        }
        ctx.fillStyle = "#fff0a3";
        ctx.fillRect(x-4,y,8,3);
      }
    }
  }

  function paintApartmentOnce() {
    const ctx = getCtx();
    if (!ctx) return;
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(getBgCache(), 0, 0);
    state.spritesPainted = true;
  }

  // Room-specific floor decorations: kitchen tiles, bath tile pattern,
  // living-room rug, bedroom wood plank grain. Drawn over the base floor.
  // Wall-mounted decorations: framed paintings, wall clock, hanging
  // calendar, etc. Drawn after the furniture so they sit on top of the
  // back wall. Each room gets 1–3 props selected deterministically.
  function paintWallDecor(ctx, r, hour) {
    if (r.id === "kitchen") {
      // Hanging spice rack on the back wall.
      const x = r.x + 6, y = r.y + 12;
      ctx.fillStyle = "#5d4a30";
      ctx.fillRect(x, y, 28, 2);
      const colors = ["#b45c3c", "#6ea05c", "#6fb1c4", "#e9d8a6", "#8b6f47"];
      for (let i = 0; i < 5; i++) {
        ctx.fillStyle = colors[i];
        ctx.fillRect(x + 2 + i * 5, y + 2, 4, 6);
        ctx.fillStyle = "#1a120a";
        ctx.fillRect(x + 2 + i * 5, y + 8, 4, 1);
      }
    } else if (r.id === "living") {
      // A wall clock above the sofa.
      const x = r.x + 60, y = r.y + 12;
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x - 1, y - 1, 14, 14);
      ctx.fillStyle = "#fffbe9";
      ctx.fillRect(x, y, 12, 12);
      ctx.fillStyle = "#1a120a";
      // Tick marks.
      for (let i = 0; i < 12; i++) {
        const a = (i / 12) * Math.PI * 2;
        const tx = x + 6 + Math.cos(a) * 5;
        const ty = y + 6 + Math.sin(a) * 5;
        ctx.fillRect(Math.round(tx), Math.round(ty), 1, 1);
      }
      // The apartment clock follows the simulated hour.
      const angle = hour * Math.PI / 6;
      ctx.fillStyle = "#1a120a";
      ctx.fillRect(x + 6, y + 2, 1, 4);
      for (let i=1; i<=3; i++) {
        ctx.fillRect(x+6+Math.round(Math.sin(angle)*i), y+6-Math.round(Math.cos(angle)*i), 1, 1);
      }
      ctx.fillStyle = "#b45c3c";
      ctx.fillRect(x + 6, y + 6, 1, 1); // centre
      // Big framed painting right of the clock.
      const px = r.x + 100, py = r.y + 12;
      ctx.fillStyle = "#1a120a";
      ctx.fillRect(px - 1, py - 1, 28, 24);
      ctx.fillStyle = "#6fb1c4";
      ctx.fillRect(px, py, 26, 22);
      // Mountain + sun.
      ctx.fillStyle = "#e9d8a6";
      ctx.fillRect(px + 18, py + 4, 4, 4);
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(px + 4, py + 14, 10, 8);
      ctx.fillRect(px + 12, py + 10, 8, 12);
      ctx.fillStyle = "#fffbe9";
      ctx.fillRect(px + 6, py + 18, 2, 1);
      ctx.fillRect(px + 14, py + 14, 2, 1);
    } else if (r.id === "master") {
      // A tall window with curtains.
      const x = r.x + 6, y = r.y + 10;
      ctx.fillStyle = "#1a120a";
      ctx.fillRect(x - 1, y - 1, 28, 36);
      ctx.fillStyle = "#b4d8e6";
      ctx.fillRect(x, y, 26, 34);
      // Mullion
      ctx.fillStyle = "#5d4a30";
      ctx.fillRect(x + 12, y, 2, 34);
      ctx.fillRect(x, y + 16, 26, 1);
      // Curtain sides
      ctx.fillStyle = "#5a4b8b";
      ctx.fillRect(x - 3, y - 1, 3, 36);
      ctx.fillRect(x + 26, y - 1, 3, 36);
      // Frame highlight
      ctx.fillStyle = "#a37a4b";
      ctx.fillRect(x - 1, y - 1, 28, 1);
      // A small framed photo beside the bed
      const fx = r.x + r.w - 22, fy = r.y + 12;
      ctx.fillStyle = "#1a120a";
      ctx.fillRect(fx - 1, fy - 1, 16, 16);
      ctx.fillStyle = "#fffbe9";
      ctx.fillRect(fx, fy, 14, 14);
      ctx.fillStyle = "#e9d8a6";
      ctx.fillRect(fx + 2, fy + 2, 10, 10);
      ctx.fillStyle = "#b45c3c";
      ctx.fillRect(fx + 6, fy + 6, 2, 4);
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(fx + 5, fy + 4, 4, 2);
    } else if (r.id === "second") {
      // A poster on the wall + a window
      const x = r.x + 6, y = r.y + 10;
      ctx.fillStyle = "#1a120a";
      ctx.fillRect(x - 1, y - 1, 22, 28);
      ctx.fillStyle = "#b4d8e6";
      ctx.fillRect(x, y, 20, 26);
      ctx.fillStyle = "#5d4a30";
      ctx.fillRect(x + 9, y, 2, 26);
      // Mountains outside
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x + 2, y + 18, 6, 8);
      ctx.fillRect(x + 13, y + 14, 5, 12);
      // Sun
      ctx.fillStyle = "#e9d8a6";
      ctx.fillRect(x + 4, y + 4, 3, 3);
    } else if (r.id === "study") {
      // A whiteboard / calendar on the wall.
      const x = r.x + 4, y = r.y + 12;
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x, y, 24, 18);
      ctx.fillStyle = "#fffbe9";
      ctx.fillRect(x + 1, y + 1, 22, 16);
      ctx.fillStyle = "#b45c3c";
      // Header band
      ctx.fillRect(x + 1, y + 1, 22, 3);
      // To-do lines
      ctx.fillStyle = "#1a120a";
      ctx.fillRect(x + 2, y + 6, 1, 1);
      ctx.fillRect(x + 4, y + 6, 14, 1);
      ctx.fillRect(x + 2, y + 9, 1, 1);
      ctx.fillRect(x + 4, y + 9, 12, 1);
      ctx.fillRect(x + 2, y + 12, 1, 1);
      ctx.fillRect(x + 4, y + 12, 16, 1);
      ctx.fillRect(x + 2, y + 15, 1, 1);
      ctx.fillRect(x + 4, y + 15, 10, 1);
    } else if (r.id === "bath") {
      // Mirror on the wall.
      const x = r.x + 4, y = r.y + 10;
      ctx.fillStyle = "#5d6b62";
      ctx.fillRect(x - 1, y - 1, 22, 14);
      ctx.fillStyle = "#a4d2e0";
      ctx.fillRect(x, y, 20, 12);
      // Reflective highlight
      ctx.fillStyle = "#f3e7c3";
      ctx.fillRect(x + 2, y + 2, 3, 1);
      ctx.fillRect(x + 5, y + 2, 1, 1);
    } else if (r.id === "balcony") {
      // Hanging laundry on a line.
      const x = r.x + 6, y = r.y + 6;
      // Line
      ctx.fillStyle = "#5d4a30";
      ctx.fillRect(x, y, r.w - 12, 1);
      // Clothes
      const palette = ["#b45c3c", "#6fb1c4", "#e9d8a6", "#6fb1c4", "#b45c3c"];
      for (let i = 0; i < 5; i++) {
        ctx.fillStyle = palette[i];
        const cx = x + 4 + i * 12;
        ctx.fillRect(cx, y + 1, 10, 6);
        ctx.fillStyle = "#1a120a";
        ctx.fillRect(cx, y + 7, 10, 1);
      }
    } else if (r.id === "hallway") {
      // A row of hooks on the wall with hanging coats.
      const x = r.x + 8, y = r.y + 12;
      ctx.fillStyle = "#5d4a30";
      ctx.fillRect(x, y, r.w - 16, 2);
      const colors = ["#b45c3c", "#5a4b8b", "#6ea05c", "#3a2716", "#cba46b"];
      for (let i = 0; i < colors.length; i++) {
        ctx.fillStyle = colors[i];
        ctx.fillRect(x + 6 + i * 22, y + 2, 8, 16);
        ctx.fillStyle = "#1a120a";
        ctx.fillRect(x + 7 + i * 22, y + 8, 1, 4);
      }
    }
  }

  function paintFloorDetails(ctx, r) {
    if (r.id === "kitchen") {
      // Checkerboard floor over the wooden base.
      for (let yy = 0; yy < r.h; yy += 16) {
        for (let xx = 0; xx < r.w; xx += 16) {
          const dark = ((xx / 16) + (yy / 16)) % 2 === 0;
          ctx.fillStyle = dark ? "rgba(255, 230, 180, 0.18)" : "rgba(60, 30, 20, 0.18)";
          ctx.fillRect(r.x + xx, r.y + yy, 16, 16);
        }
      }
    } else if (r.id === "bath") {
      // Bathroom: white tiles with light blue grout.
      ctx.fillStyle = "rgba(180, 215, 225, 0.4)";
      ctx.fillRect(r.x, r.y, r.w, r.h);
      ctx.fillStyle = "rgba(120, 165, 180, 0.6)";
      for (let yy = 0; yy < r.h; yy += 12) {
        ctx.fillRect(r.x, r.y + yy, r.w, 1);
      }
      for (let xx = 0; xx < r.w; xx += 12) {
        ctx.fillRect(r.x + xx, r.y + r.h - 12, 1, 12);
      }
    } else if (r.id === "hallway") {
      // Long horizontal planks.
      ctx.fillStyle = "rgba(120, 80, 40, 0.4)";
      for (let yy = 4; yy < r.h; yy += 12) {
        ctx.fillRect(r.x, r.y + yy, r.w, 1);
      }
      // A centre runner rug in the hallway.
      ctx.fillStyle = "#ba6850";
      ctx.fillRect(r.x + 8, r.y + 24, r.w - 16, 12);
      ctx.fillStyle = "#ebaf6d";
      ctx.fillRect(r.x + 8, r.y + 25, r.w - 16, 1);
      ctx.fillRect(r.x + 8, r.y + 34, r.w - 16, 1);
      for (let xx=14; xx<r.w-12; xx+=22) {
        ctx.fillRect(r.x+xx, r.y+29, 6, 2);
        ctx.fillRect(r.x+xx+2, r.y+27, 2, 6);
      }
    } else if (r.id === "balcony") {
      // Outdoor deck with horizontal boards and a low outer railing.
      ctx.fillStyle = "rgba(170, 170, 170, 0.4)";
      ctx.fillRect(r.x, r.y, r.w, r.h);
      ctx.fillStyle = "rgba(120, 120, 120, 0.6)";
      for (let yy = 0; yy < r.h; yy += 8) {
        ctx.fillRect(r.x, r.y + yy, r.w, 1);
      }
      for (let xx = 0; xx < r.w; xx += 8) {
        ctx.fillRect(r.x + xx, r.y + r.h - 12, 1, 12);
      }
      // Railing at the outside edge.
      ctx.fillStyle = "#5d6b62";
      ctx.fillRect(r.x, r.y+r.h-12, r.w, 2);
      ctx.fillStyle = "#a8b8b0";
      for (let xx = 2; xx < r.w; xx += 6) {
        ctx.fillRect(r.x + xx, r.y + r.h - 12, 1, 12);
      }
    } else if (r.id === "living") {
      // Big patterned rug in the centre.
      const rx = r.x + 16, ry = r.y + 70, rw = r.w - 32, rh = r.h - 90;
      if (rw > 30 && rh > 30) {
        ctx.fillStyle = "rgba(160, 90, 50, 0.55)";
        ctx.fillRect(rx, ry, rw, rh);
        ctx.fillStyle = "rgba(220, 180, 90, 0.5)";
        // Diamond pattern
        for (let yy = 0; yy < rh; yy += 6) {
          ctx.fillRect(rx + 2, ry + yy, rw - 4, 1);
        }
        for (let xx = 0; xx < rw; xx += 10) {
          ctx.fillRect(rx + xx, ry + 2, 1, rh - 4);
        }
        // Outer fringe.
        ctx.fillStyle = "rgba(120, 60, 30, 0.7)";
        ctx.fillRect(rx - 2, ry - 2, rw + 4, 2);
        ctx.fillRect(rx - 2, ry + rh, rw + 4, 2);
        ctx.fillRect(rx - 2, ry, 2, rh);
        ctx.fillRect(rx + rw, ry, 2, rh);
      }
    }
  }

  // Tiny indicator dots over the waypoints we use — only when debug is on,
  // but the call is harmless when off. Kept for visual reference of the
  // path system.
  function paintWaypointOverlay(ctx) {
    if (!window.__RM_DEBUG_PATH__) return;
    const doors = ROOM_DOORS;
    Object.keys(doors).forEach((rid) => {
      const d = doors[rid];
      ctx.fillStyle = "rgba(255, 200, 80, 0.55)";
      ctx.fillRect(d.x - 1, d.y - 1, 3, 3);
    });
    (ROOM_SPOTS.hallway || []).forEach((s) => {
      ctx.fillStyle = "rgba(120, 200, 255, 0.45)";
      ctx.fillRect(s.x - 1, s.y - 1, 3, 3);
    });
  }

  // Floor: 8x8 tile pattern with three brightness steps to fake plank
  // grain and grout. Each room gets its own seed offset so the pattern
  // doesn't repeat across the whole apartment.
  function paintFloor(ctx, r) {
    const tileColors = ["#edc997", "#e5bd8d"];
    const grout = "#b58765";
    ctx.fillStyle = tileColors[0];
    ctx.fillRect(r.x, r.y, r.w, r.h);
    // Plank rows: every 3rd tile is a slightly darker row.
    for (let yy = 0; yy < r.h; yy += TILE * 2) {
      ctx.fillStyle = tileColors[1];
      ctx.fillRect(r.x, r.y + yy, r.w, TILE);
    }
    // Plank seams: short dark line every ~24 px so it reads as wood.
    const seed = r.id.charCodeAt(0);
    for (let yy = TILE; yy < r.h; yy += TILE) {
      for (let xx = (seed + yy*3) % 56; xx < r.w; xx += 56) {
        ctx.fillStyle = "rgba(135,72,56,.22)";
        ctx.fillRect(r.x+xx, r.y+yy-TILE, 1, TILE);
        ctx.fillRect(r.x+xx+2, r.y+yy-2, 6, 1);
      }
    }
    // Vertical seams every 32 px.
    for (let yy = 0; yy < r.h; yy += 16) {
      const seamX = r.x + ((seed * 7 + yy) % 24);
      if (seamX < r.x + r.w - 2) {
        ctx.fillStyle = grout;
        ctx.fillRect(seamX, r.y + yy, 1, 8);
      }
    }
  }

  // Walls: top + left half-height interior partition. The top wall carries
  // the warm wood trim; the partition wall is half-height so the player can
  // still see into the next room.
  function paintWalls(ctx, r) {
    const trimLight = "#a37a4b";
    const trim = "#6b4a2b";
    const trimDark = "#3a2716";
    // Top wall: 4 px tall wood trim.
    ctx.fillStyle = trim;
    ctx.fillRect(r.x, r.y, r.w, 4);
    ctx.fillStyle = trimLight;
    ctx.fillRect(r.x, r.y, r.w, 1);
    ctx.fillStyle = trimDark;
    ctx.fillRect(r.x, r.y + 3, r.w, 1);
    // Left wall: 4 px wood trim.
    ctx.fillStyle = trim;
    ctx.fillRect(r.x, r.y, 4, r.h);
    ctx.fillStyle = trimLight;
    ctx.fillRect(r.x, r.y, 1, r.h);
    ctx.fillStyle = trimDark;
    ctx.fillRect(r.x + 3, r.y, 1, r.h);
    // Right + bottom only the dark trim (1 px) — like a picture frame.
    ctx.fillStyle = trimDark;
    ctx.fillRect(r.x + r.w - 1, r.y, 1, r.h);
    ctx.fillRect(r.x, r.y + r.h - 1, r.w, 1);
    const door = ROOM_DOORS[r.id];
    if (door) {
      ctx.fillStyle = "#d3ad76";
      ctx.fillRect(door.x - 14, door.y - (door.side === "top" ? 8 : 4), 28, 12);
      ctx.fillStyle = "#b18b61";
      ctx.fillRect(door.x - 14, door.y, 28, 1);
      ctx.fillStyle = "#f0d8ad";
      ctx.fillRect(door.x - 16, door.y - 4, 2, 8);
      ctx.fillRect(door.x + 14, door.y - 4, 2, 8);
    }
    if (r.id === "hallway") {
      // The corridor has open thresholds along both long edges.
      for (const d of Object.values(ROOM_DOORS)) {
        const edgeY = d.side === "bottom" ? r.y : r.y+r.h-4;
        ctx.fillStyle = "#d3ad76"; ctx.fillRect(d.x-14, edgeY, 28, 4);
      }
    }
  }

  function paintRoomLabel(ctx, r) {
    const name = (r.id !== "entry" && window.RoommateActions?.roomLabel?.(r.id, state.session)) ||
      (r.id === "entry" && document.documentElement?.lang === "en" ? "Entry" : r.label);
    ctx.font = "600 10px sans-serif";
    const width = Math.min(r.w-10, Math.ceil(ctx.measureText(name).width) + 8);
    ctx.fillStyle = "#51403c";
    ctx.fillRect(r.x + 5, r.y + r.h - 14, width, 13);
    ctx.fillStyle = "#ffefcf";
    ctx.fillText(name, r.x + 9, r.y + r.h - 4, width-8);
  }

  function paintSprites(ctx, roomId) {
    const items = SPRITES[roomId] || [];
    for (const it of items) {
      const fn = SPRITE_DRAW[it.kind];
      if (fn) fn(ctx, it);
    }
  }

  // Each sprite draws itself with three tones (base / shade / highlight)
  // so even small furniture reads as 3D. Sprites are positioned by
  // absolute (x, y) in canvas pixels, not by tile.
  const SPRITE_DRAW = {
    counter: (ctx, it) => {
      // Counter top: warm marble counter with shadow under.
      const x = it.x, y = it.y, w = it.w, h = it.h;
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x, y + h - 2, w, 2);
      ctx.fillStyle = "#e9d8a6";
      ctx.fillRect(x, y, w, h - 2);
      ctx.fillStyle = "#f3e7c3";
      ctx.fillRect(x, y, w, 1);
      ctx.fillStyle = "#cba46b";
      ctx.fillRect(x, y + h - 3, w, 1);
    },
    stove: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      // Body
      ctx.fillStyle = "#5d6b62";
      ctx.fillRect(x, y, w, h);
      ctx.fillStyle = "#1a120a";
      ctx.fillRect(x + 1, y + h - 2, w - 2, 1);
      // Two burners, each with a pan
      ctx.fillStyle = "#1a120a";
      ctx.fillRect(x + 4, y + 2, 6, 4);
      ctx.fillStyle = "#b45c3c";
      ctx.fillRect(x + 4, y + 1, 6, 1);
      ctx.fillRect(x + 14, y + 2, 6, 4);
      ctx.fillStyle = "#f3e7c3";
      ctx.fillRect(x + 14, y + 1, 6, 1);
      // Knobs
      ctx.fillStyle = "#cba46b";
      ctx.fillRect(x + 2, y + h - 5, 2, 2);
      ctx.fillRect(x + w - 4, y + h - 5, 2, 2);
    },
    fridge: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      ctx.fillStyle = "#1a120a";
      ctx.fillRect(x, y, w, h);
      ctx.fillStyle = "#dfe7e0";
      ctx.fillRect(x + 1, y + 1, w - 2, h - 2);
      ctx.fillStyle = "#f3e7c3";
      ctx.fillRect(x + 1, y + 1, w - 2, 1);
      // Door split
      ctx.fillStyle = "#a8b8b0";
      ctx.fillRect(x + Math.floor(w / 2), y + 2, 1, h - 4);
      // Handle
      ctx.fillStyle = "#5d6b62";
      ctx.fillRect(x + Math.floor(w / 2) + 2, y + 4, 1, 5);
    },
    sink: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x, y + h - 2, w, 2);
      ctx.fillStyle = "#a8b8b0";
      ctx.fillRect(x, y, w, h - 2);
      // Basin
      ctx.fillStyle = "#6fb1c4";
      ctx.fillRect(x + 2, y + 3, w - 4, h - 6);
      ctx.fillStyle = "#a4d2e0";
      ctx.fillRect(x + 3, y + 3, w - 6, 1);
      // Faucet
      ctx.fillStyle = "#5d6b62";
      ctx.fillRect(x + Math.floor(w / 2) - 1, y - 4, 2, 6);
      ctx.fillRect(x + Math.floor(w / 2) - 3, y - 4, 6, 1);
    },
    sofa: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      // Backrest
      ctx.fillStyle = shade("#b45c3c", 0.4, "#1a120a");
      ctx.fillRect(x, y, w, h);
      ctx.fillStyle = "#b45c3c";
      ctx.fillRect(x + 1, y + 1, w - 2, h - 1);
      ctx.fillStyle = shade("#b45c3c", 0.4, "#f3e7c3");
      ctx.fillRect(x + 1, y + 1, w - 2, 1);
      // Cushions: 3 segments
      const cw = Math.floor(w / 3);
      for (let i = 0; i < 3; i++) {
        const cx = x + 2 + i * cw;
        ctx.fillStyle = "#d9b783";
        ctx.fillRect(cx, y + 4, cw - 2, h - 5);
        ctx.fillStyle = "#f3e7c3";
        ctx.fillRect(cx, y + 4, cw - 2, 1);
      }
    },
    sofa_table: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x, y + h - 2, w, 2);
      ctx.fillStyle = "#a37a4b";
      ctx.fillRect(x, y, w, h - 2);
      ctx.fillStyle = "#cba46b";
      ctx.fillRect(x, y, w, 1);
      // A coffee mug on the table
      ctx.fillStyle = "#f3e7c3";
      ctx.fillRect(x + 6, y + 2, 4, 5);
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x + 7, y + 3, 2, 1);
    },
    tv_stand: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x, y, w, h);
      ctx.fillStyle = "#a37a4b";
      ctx.fillRect(x + 1, y + h - 6, w - 2, 4);
    },
    tv: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      // Frame
      ctx.fillStyle = "#1a120a";
      ctx.fillRect(x - 2, y - 2, w + 4, h + 4);
      // Screen
      ctx.fillStyle = "#6fb1c4";
      ctx.fillRect(x, y, w, h);
      ctx.fillStyle = "#a4d2e0";
      ctx.fillRect(x + 1, y + 1, w - 2, 2);
      // Reflection
      ctx.fillStyle = "#f3e7c3";
      ctx.fillRect(x + 1, y + 1, 4, 1);
    },
    rug: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      ctx.fillStyle = "#c8a878";
      ctx.fillRect(x, y, w, h);
      // Pattern: 3 horizontal bands
      ctx.fillStyle = "#a37a4b";
      ctx.fillRect(x, y + 3, w, 1);
      ctx.fillRect(x, y + h - 4, w, 1);
      ctx.fillStyle = "#8b6f47";
      for (let xx = 0; xx < w; xx += 6) {
        ctx.fillRect(x + xx, y + h / 2 - 1, 3, 1);
      }
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x, y, w, 1);
      ctx.fillRect(x, y + h - 1, w, 1);
    },
    bed: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      // Frame
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x, y + h - 3, w, 3);
      // Mattress
      ctx.fillStyle = "#f3e7c3";
      ctx.fillRect(x + 1, y + 1, w - 2, h - 4);
      ctx.fillStyle = shade("#f3e7c3", 0.2, "#a37a4b");
      ctx.fillRect(x + 1, y + h - 4, w - 2, 1);
      // Blanket (lower half)
      ctx.fillStyle = it.blanket || "#b45c3c";
      ctx.fillRect(x + 1, y + Math.floor(h * 0.5), w - 2, h - Math.floor(h * 0.5) - 3);
      ctx.fillStyle = shade(it.blanket || "#b45c3c", 0.3, "#1a120a");
      ctx.fillRect(x + 1, y + Math.floor(h * 0.5), w - 2, 1);
      // Pillow
      ctx.fillStyle = "#fffbe9";
      ctx.fillRect(x + 4, y + 3, 8, 6);
      ctx.fillStyle = "#cba46b";
      ctx.fillRect(x + 4, y + 8, 8, 1);
      // Second pillow for double beds
      if (w > 32) {
        ctx.fillStyle = "#fffbe9";
        ctx.fillRect(x + 14, y + 3, 8, 6);
        ctx.fillStyle = "#cba46b";
        ctx.fillRect(x + 14, y + 8, 8, 1);
      }
    },
    lamp: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x + 2, y + h - 4, 2, 4);
      ctx.fillStyle = "#f3e7c3";
      ctx.fillRect(x, y, w, 4);
      ctx.fillStyle = "#fffbe9";
      ctx.fillRect(x + 1, y + 1, w - 2, 2);
    },
    desk: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x, y + h - 2, w, 2);
      ctx.fillStyle = "#a37a4b";
      ctx.fillRect(x, y, w, h - 2);
      ctx.fillStyle = "#cba46b";
      ctx.fillRect(x, y, w, 1);
      // A laptop
      ctx.fillStyle = "#1a120a";
      ctx.fillRect(x + 4, y + 2, 10, 6);
      ctx.fillStyle = "#6fb1c4";
      ctx.fillRect(x + 5, y + 3, 8, 4);
    },
    chair: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x, y + h - 3, w, 3);
      ctx.fillStyle = "#5d6b62";
      ctx.fillRect(x, y, w, h - 3);
      ctx.fillStyle = "#a37a4b";
      ctx.fillRect(x + 1, y + 1, w - 2, 1);
    },
    shelf: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      ctx.fillStyle = "#5d4a30";
      ctx.fillRect(x, y, w, h);
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x, y, w, 1);
      ctx.fillRect(x, y + h - 1, w, 1);
      // Books on shelves
      const colors = ["#b45c3c", "#6fb1c4", "#6ea05c", "#e9d8a6", "#8b6f47", "#5d6b62"];
      const rows = Math.floor((h - 2) / 7);
      for (let row = 0; row < rows; row++) {
        const ry = y + 2 + row * 7;
        let cx = x + 1;
        while (cx < x + w - 1) {
          const bookW = 2 + ((row * 11 + cx * 7) % 3);
          const colorIdx = (row + cx) % colors.length;
          ctx.fillStyle = colors[colorIdx];
          ctx.fillRect(cx, ry, bookW, 5);
          ctx.fillStyle = shade(colors[colorIdx], 0.3, "#1a120a");
          ctx.fillRect(cx, ry + 4, bookW, 1);
          cx += bookW + 1;
        }
        ctx.fillStyle = "#3a2716";
        ctx.fillRect(x, ry + 6, w, 1);
      }
    },
    plant: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      // Pot
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x, y + h - 5, w, 5);
      ctx.fillStyle = "#8b6f47";
      ctx.fillRect(x + 1, y + h - 5, w - 2, 4);
      ctx.fillStyle = "#a37a4b";
      ctx.fillRect(x + 1, y + h - 5, w - 2, 1);
      // Leaves: cluster of triangles in two greens
      const greens = ["#6ea05c", "#8bbf72", "#547d44"];
      for (let i = 0; i < 6; i++) {
        const lx = x + 1 + (i % 3) * 3;
        const ly = y + h - 6 - Math.floor(i / 3) * 3;
        ctx.fillStyle = greens[i % greens.length];
        ctx.fillRect(lx, ly, 3, 4 - Math.floor(i / 3));
      }
    },
    tub: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      ctx.fillStyle = "#5d6b62";
      ctx.fillRect(x, y + h - 2, w, 2);
      ctx.fillStyle = "#f3e7c3";
      ctx.fillRect(x, y, w, h - 2);
      ctx.fillStyle = "#6fb1c4";
      ctx.fillRect(x + 2, y + 2, w - 4, h - 4);
      ctx.fillStyle = "#a4d2e0";
      ctx.fillRect(x + 3, y + 2, w - 6, 1);
      // Faucet
      ctx.fillStyle = "#5d6b62";
      ctx.fillRect(x + Math.floor(w / 2), y - 3, 1, 4);
    },
    toilet: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      ctx.fillStyle = "#f3e7c3";
      ctx.fillRect(x, y + h - 3, w, 3);
      ctx.fillStyle = "#fffbe9";
      ctx.fillRect(x, y, w, h - 3);
      ctx.fillStyle = "#cba46b";
      ctx.fillRect(x, y, w, 1);
    },
    window: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      // Frame, then glazing and a tiny outdoor skyline.
      ctx.fillStyle = "#675349";
      ctx.fillRect(x - 2, y - 2, w + 4, h + 4);
      ctx.fillStyle = "#b4d8e6";
      ctx.fillRect(x, y, w, h);
      ctx.fillStyle = "#8fbfd0";
      ctx.fillRect(x, y + h - 6, w, 6);
      ctx.fillStyle = "#789d90";
      for (let i=0; i<w; i+=9) ctx.fillRect(x+i,y+h-8-(i%5),6,8+(i%5));
      ctx.fillStyle = "#edf1dc";
      ctx.fillRect(x+3,y+3,5,1); ctx.fillRect(x+4,y+4,2,4);
      ctx.fillStyle = "#a37a4b";
      ctx.fillRect(x - 2, y - 2, w + 4, 1);
      // Mullion
      ctx.fillStyle = "#a37a4b";
      ctx.fillRect(x + Math.floor(w / 2) - 1, y, 2, h);
      // Sill
      ctx.fillStyle = "#8b6f47";
      ctx.fillRect(x - 2, y + h + 1, w + 4, 2);
      // Light beam coming in (warm interior reflection)
      ctx.fillStyle = "rgba(255, 215, 130, 0.15)";
      ctx.fillRect(x + 2, y + h, Math.floor(w * 0.6), 16);
    },
    curtain: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      ctx.fillStyle = "#b45c3c";
      ctx.fillRect(x, y, w, h);
      // Vertical folds
      ctx.fillStyle = shade("#b45c3c", 0.3, "#1a120a");
      for (let xx = 2; xx < w; xx += 4) {
        ctx.fillRect(x + xx, y, 1, h);
      }
      ctx.fillStyle = shade("#b45c3c", 0.4, "#f3e7c3");
      for (let xx = 4; xx < w; xx += 4) {
        ctx.fillRect(x + xx, y, 1, h);
      }
      // Rod
      ctx.fillStyle = "#a37a4b";
      ctx.fillRect(x - 1, y - 1, w + 2, 2);
    },
    picture: (ctx, it) => {
      const x = it.x, y = it.y, w = it.w, h = it.h;
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x - 1, y - 1, w + 2, h + 2);
      ctx.fillStyle = "#f3e7c3";
      ctx.fillRect(x, y, w, h);
      ctx.fillStyle = "#6fb1c4";
      ctx.fillRect(x + 1, y + 1, w - 2, Math.floor(h * 0.6));
      ctx.fillStyle = "#6ea05c";
      ctx.fillRect(x + 1, y + Math.floor(h * 0.6), w - 2, Math.floor(h * 0.4) - 1);
    },
    books: (ctx, it) => {
      // Stack on a desk
      const x = it.x, y = it.y, w = it.w, h = it.h;
      const colors = ["#b45c3c", "#6fb1c4", "#6ea05c", "#e9d8a6"];
      ctx.fillStyle = colors[0];
      ctx.fillRect(x, y + h - 4, w, 4);
      ctx.fillStyle = shade(colors[0], 0.3, "#1a120a");
      ctx.fillRect(x, y + h - 4, w, 1);
      ctx.fillStyle = colors[1];
      ctx.fillRect(x + 1, y + h - 8, w - 2, 4);
      ctx.fillStyle = shade(colors[1], 0.3, "#1a120a");
      ctx.fillRect(x + 1, y + h - 8, w - 2, 1);
      ctx.fillStyle = colors[2];
      ctx.fillRect(x + 2, y + h - 12, w - 4, 4);
      ctx.fillStyle = shade(colors[2], 0.3, "#1a120a");
      ctx.fillRect(x + 2, y + h - 12, w - 4, 1);
    },
  };

  // Additional single-pixel details give the larger furniture visible depth.
  for (const kind of ["counter", "sofa", "sofa_table", "bed", "desk", "chair", "plant", "tub", "toilet"]) {
    const draw = SPRITE_DRAW[kind];
    SPRITE_DRAW[kind] = (ctx, it) => {
      const {x,y,w,h} = it;
      ctx.fillStyle = "rgba(37,30,34,0.18)"; ctx.fillRect(x+3,y+h,w,3);
      draw(ctx,it);
      if (kind === "counter") {
        ctx.fillStyle = "#b19b7a"; ctx.fillRect(x,y+h-8,w,6);
        for (let i=4; i<w; i+=24) {
          ctx.fillStyle = "#816e59"; ctx.fillRect(x+i,y+h-8,1,6);
          ctx.fillStyle = "#e8dbc2"; ctx.fillRect(x+i+8,y+h-6,6,1);
        }
      } else if (kind === "sofa") {
        ctx.fillStyle = "#a7af9a"; ctx.fillRect(x+5,y+3,w-10,7);
        ctx.fillStyle = "#717d71"; ctx.fillRect(x+5,y+9,w-10,1);
        ctx.fillStyle = "#819281"; ctx.fillRect(x+1,y+2,6,h-4); ctx.fillRect(x+w-7,y+2,6,h-4);
        ctx.fillStyle = "#e1bd89"; ctx.fillRect(x+12,y+12,13,11);
        ctx.fillStyle = "#bb8069"; ctx.fillRect(x+w-30,y+12,14,11);
        ctx.fillStyle = "#f0d5a5"; ctx.fillRect(x+13,y+13,11,1);
        ctx.fillStyle = "#6f796d"; ctx.fillRect(x+5,y+h-3,w-10,3);
      } else if (kind === "bed") {
        const blanket = it.blanket || "#7888a0";
        ctx.fillStyle = "#806b58"; ctx.fillRect(x,y-3,w,5);
        ctx.fillStyle = "#f4ebd9";
        ctx.fillRect(x+10,y+7,24,12); ctx.fillRect(x+w-34,y+7,24,12);
        ctx.fillStyle = "#cfc7b7"; ctx.fillRect(x+10,y+18,24,1); ctx.fillRect(x+w-34,y+18,24,1);
        ctx.fillStyle = blanket; ctx.fillRect(x+2,y+24,w-4,h-28);
        ctx.fillStyle = shade(blanket,0.23,"#f9e9ce");
        ctx.fillRect(x+2,y+24,w-4,3);
        for(let i=8;i<w-4;i+=12) ctx.fillRect(x+i,y+29,1,h-35);
        ctx.fillStyle = shade(blanket,0.2,"#33323b"); ctx.fillRect(x+2,y+h-5,w-4,2);
      } else if (kind === "desk") {
        ctx.fillStyle = "#574b45"; ctx.fillRect(x+18,y+3,24,12);
        ctx.fillStyle = "#9dbdc4"; ctx.fillRect(x+20,y+5,20,8);
        ctx.fillStyle = "#d8d9cc"; ctx.fillRect(x+18,y+15,24,3);
        ctx.fillStyle = "#52656e"; ctx.fillRect(x+23,y+16,14,1);
        ctx.fillStyle = "#f4ead3"; ctx.fillRect(x+w-23,y+5,16,10);
        ctx.fillStyle = "#acb4a0"; ctx.fillRect(x+w-20,y+7,10,1); ctx.fillRect(x+w-20,y+10,8,1);
      } else if (kind === "sofa_table") {
        ctx.fillStyle = "#785f4e"; ctx.fillRect(x+2,y+h-7,w-4,4);
        ctx.fillStyle = "#dac099"; ctx.fillRect(x+2,y+1,w-4,1);
        if(w>40) {
          ctx.fillStyle = "#738f86"; ctx.fillRect(x+w-23,y+4,14,8);
          ctx.fillStyle = "#e8dec5"; ctx.fillRect(x+w-21,y+5,10,1);
          ctx.fillStyle = "#b87553"; ctx.fillRect(x+18,y+4,8,5);
        }
      } else if (kind === "chair") {
        ctx.fillStyle = "#a3ac96"; ctx.fillRect(x+2,y+2,w-4,3);
        ctx.fillStyle = "#7a8979"; ctx.fillRect(x+2,y+6,w-4,h-10);
        ctx.fillStyle = "#443d3a"; ctx.fillRect(x+1,y+h-2,2,3); ctx.fillRect(x+w-3,y+h-2,2,3);
      } else if (kind === "plant") {
        ctx.fillStyle = "#567652"; ctx.fillRect(x+w/2-1,y+6,2,h-10);
        for(let i=0;i<4;i++) {
          ctx.fillStyle = i%2 ? "#88a66c" : "#6e915f";
          ctx.fillRect(x+(i%2 ? w/2 : 2),y+3+i*4,w/2-2,5);
          ctx.fillStyle = "#b6c38d"; ctx.fillRect(x+(i%2 ? w/2+1 : 3),y+4+i*4,3,1);
        }
      } else if (kind === "tub") {
        ctx.fillStyle = "#e5e6d6"; ctx.fillRect(x+1,y+h-6,w-2,4);
        ctx.fillStyle = "#d2ebdf"; ctx.fillRect(x+8,y+8,9,1); ctx.fillRect(x+w-18,y+14,10,1);
        ctx.fillStyle = "#f8f2db"; ctx.fillRect(x+w-12,y+3,7,3);
      } else if (kind === "toilet") {
        ctx.fillStyle = "#abb9b4"; ctx.fillRect(x+3,y+3,w-6,5);
        ctx.fillStyle = "#d4ddd0"; ctx.fillRect(x+4,y+12,w-8,h-18);
        ctx.fillStyle = "#adc6c3"; ctx.fillRect(x+6,y+15,w-12,h-24);
      }
    };
  }

  // When the player clicks a piece of furniture in the canvas we offer a
  // short menu of activities that piece supports. The menu is built from
  // this table: ``activities`` is shown to the player; the first one is
  // the default. ``room`` lets us override the activity's natural room
  // (e.g. clicking a tub still maps to ``bath``). The ``label`` is the
  // action verb the prompt and dialog use ("打开电视", "看书", ...).
  const FURNITURE_ACTION = {
    tv:        { label: "看电视/追剧",   activities: ["看电视", "追剧"],      room: "living" },
    sofa:      { label: "坐下刷手机",    activities: ["刷短视频"],            room: "living" },
    sofa_table:{ label: "喝一杯",        activities: ["泡茶"],                room: "kitchen" },
    tv_stand:  { label: "路过电视柜",    activities: ["看电视", "追剧"],      room: "living" },
    stove:     { label: "做顿饭",        activities: ["做早餐", "做午餐", "做晚餐"], room: "kitchen" },
    sink:      { label: "洗东西",        activities: ["洗衣服"],              room: "bath" },
    fridge:    { label: "拿点吃的",      activities: ["拿饮料", "吃早餐", "吃午餐", "吃晚餐"], room: "kitchen" },
    counter:   { label: "做饭",          activities: ["做早餐", "做午餐", "做晚餐", "帮忙备菜"], room: "kitchen" },
    bed:       { label: "休息",          activities: ["午睡", "睡前阅读"],     room: null /* wherever the bed is */ },
    tub:       { label: "洗澡",          activities: ["洗澡"],                room: "bath" },
    toilet:    { label: "上厕所",        activities: ["发呆"],                room: "bath" },
    desk:      { label: "坐下工作/学习", activities: ["看书", "写日记", "处理工作邮件", "画一会儿画", "练琴"], room: null },
    chair:     { label: "坐下来",        activities: ["看书", "发呆"],        room: null },
    books:     { label: "翻书",          activities: ["看书"],                room: null },
    shelf:     { label: "拿本书",        activities: ["看书"],                room: "study" },
    plant:     { label: "浇花/看窗外",   activities: ["看窗外"],              room: null },
    picture:   { label: "看画",          activities: ["发呆"],                room: null },
    window:    { label: "看窗外",        activities: ["看窗外"],              room: null },
  };
  // Sprites drawn over furniture (rugs, windows, etc.) — not clickable
  // on their own; clicking them falls through to the furniture below.
  const NON_INTERACTIVE_KINDS = new Set([
    "rug", "curtain", "picture_frame", "railing"
  ]);

  // Sprites use absolute pixel coordinates (no tile math). Replaces the
  // older per-tile recipe with per-pixel layouts that read as proper
  // pixel art rather than coloured rectangles.
  const SPRITES = {
    kitchen: [
      {kind:"window",x:66,y:20,w:44,h:26},
      {kind:"counter",x:24,y:54,w:140,h:24},
      {kind:"stove",x:46,y:54,w:30,h:24},
      {kind:"sink",x:112,y:54,w:32,h:24},
      {kind:"fridge",x:24,y:90,w:28,h:48},
      {kind:"sofa_table",x:86,y:114,w:64,h:22},
      {kind:"chair",x:86,y:146,w:16,h:14},
      {kind:"chair",x:130,y:146,w:16,h:14},
      {kind:"plant",x:150,y:88,w:14,h:20},
      {kind:"rug",x:60,y:84,w:86,h:16},
    ],
    living: [
      {kind:"window",x:202,y:20,w:40,h:26},
      {kind:"curtain",x:200,y:20,w:12,h:26},
      {kind:"rug",x:212,y:80,w:142,h:66},
      {kind:"sofa",x:208,y:58,w:110,h:34},
      {kind:"sofa_table",x:230,y:114,w:72,h:20},
      {kind:"tv_stand",x:320,y:88,w:34,h:14},
      {kind:"tv",x:322,y:58,w:30,h:30},
      {kind:"plant",x:336,y:150,w:16,h:24},
    ],
    master: [
      {kind:"bed",   x:374,y:30,w:60,h:38,blanket:"#7888a0"},
      {kind:"lamp",  x:370,y:72,w:8,h:12},
      {kind:"rug",   x:378,y:72,w:52,h:14},
      {kind:"picture", x:430,y:18,w:12,h:12},
    ],
    second: [
      {kind:"bed",   x:458,y:30,w:60,h:38,blanket:"#9a887f"},
      {kind:"lamp",  x:514,y:18,w:8,h:12},
      {kind:"rug",   x:462,y:72,w:52,h:14},
      {kind:"books", x:514,y:30,w:12,h:12},
    ],
    third: [
      {kind:"bed",   x:542,y:30,w:60,h:38,blanket:"#a8b8a0"},
      {kind:"lamp",  x:600,y:18,w:8,h:12},
      {kind:"rug",   x:546,y:72,w:52,h:14},
      {kind:"chair", x:556,y:48,w:14,h:14},
    ],
    fourth: [
      {kind:"bed",   x:374,y:120,w:60,h:38,blanket:"#b89880"},
      {kind:"desk",  x:370,y:104,w:44,h:12},
      {kind:"chair", x:418,y:104,w:12,h:12},
      {kind:"books", x:396,y:104,w:12,h:10},
    ],
    fifth: [
      {kind:"bed",   x:458,y:120,w:60,h:38,blanket:"#889aa0"},
      {kind:"lamp",  x:514,y:108,w:8,h:12},
      {kind:"rug",   x:462,y:162,w:52,h:14},
      {kind:"shelf", x:514,y:120,w:12,h:40},
    ],
    study: [
      {kind:"window",x:58,y:258,w:42,h:24},
      {kind:"desk",x:32,y:296,w:94,h:22},
      {kind:"chair",x:48,y:324,w:20,h:18},
      {kind:"chair",x:90,y:324,w:20,h:18},
      {kind:"books",x:102,y:298,w:16,h:14},
      {kind:"lamp",x:36,y:288,w:12,h:16},
      {kind:"shelf",x:136,y:284,w:40,h:64},
      {kind:"plant",x:26,y:348,w:16,h:24},
      {kind:"rug",x:50,y:320,w:66,h:42},
    ],
    bath: [
      {kind:"tub",x:212,y:284,w:68,h:40},
      {kind:"toilet",x:296,y:282,w:20,h:30},
      {kind:"sink",x:212,y:344,w:32,h:20},
      {kind:"rug",x:250,y:334,w:54,h:30},
      {kind:"plant",x:300,y:352,w:14,h:20},
    ],
    balcony: [
      {kind:"plant",x:350,y:284,w:20,h:30},
      {kind:"plant",x:384,y:298,w:16,h:24},
      {kind:"plant",x:466,y:280,w:18,h:28},
      {kind:"chair",x:440,y:326,w:24,h:20},
      {kind:"sofa_table",x:396,y:330,w:30,h:18},
      {kind:"plant",x:352,y:348,w:18,h:26},
    ],
    hallway: [],
  };

  function paintAtmosphere(ctx, room) {
    const win = (SPRITES[room.id] || []).find(it => it.kind === "window");
    if (!win) return;
    for (let i=0; i<6; i++) {
      ctx.fillStyle = `rgba(255, 242, 186, ${0.12-i*0.016})`;
      ctx.fillRect(win.x+i*3, win.y+win.h+i*8, win.w+8, 8);
    }
  }

  // ----- animation system -----
  // requestAnimationFrame loop drives the canvas. The server keeps
  // providing discrete "tick" updates; the canvas smooths them by lerping
  // every sprite from its old to its new position over ~1.2 s, with a
  // 2-frame walk cycle while moving and a breathing idle frame while
  // standing still.
  function startFrameLoop() {
    stopFrameLoop();
    const motion = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    const tick = now => {
      const still = motion?.matches;
      // Keep speech turns advancing even when spatial animation is disabled.
      if (state.targetSession !== state.session || now - state.frameStamp >= (still ? 250 : 32)) {
        state.frameStamp = now;
        paintFrame(now, still);
      }
      state.rafId = requestAnimationFrame(tick);
    };
    state.rafId = requestAnimationFrame(tick);
  }

  function stopFrameLoop() {
    if (state.rafId) cancelAnimationFrame(state.rafId);
    state.rafId = null;
  }

  function paintPausedFrame() {
    stopFrameLoop();
    _geo.valid = false;
    paintFrame(performance.now(), true);
  }

  function paintFrame(now, still = false) {
    const ctx = getCtx();
    if (!ctx || !state.session) return;
    retargetSprites(still);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(getBgCache(), 0, 0);
    paintAmbient(still ? 0 : now);
    paintNightOverlay();
    paintResidentsOnce(now, still);
    renderBubbles();
  }

  // Animated ambient details drawn on top of the cached apartment each
  // frame: stove flame flicker, TV screen flicker, dust drifting. These
  // are cheap (a few pixels each) but they sell the "the apartment is
  // alive even when nobody's moving" feeling.
  function paintAmbient(now) {
    const ctx = getCtx();
    if (!ctx) return;
    const t = now / 380;
    const stove = SPRITES.kitchen.find(it => it.kind === "stove");
    if ((state.session.residents || []).some(r => r.room === "kitchen" && pickPose(r,false,false) === "cooking")) {
      ctx.fillStyle = Math.floor(t)%2 ? "#ff6e2a" : "#f3b04a";
      ctx.fillRect(stove.x+4, stove.y+3, stove.w-8, 1);
    }
    const tv = SPRITES.living.find(it => it.kind === "tv");
    ctx.fillStyle = `rgba(110, 200, 230, ${0.12+0.08*Math.sin(t)})`;
    ctx.fillRect(tv.x+3, tv.y+3, tv.w-6, tv.h-8);
    ctx.fillStyle = "rgba(255,255,255,0.12)";
    ctx.fillRect(tv.x+3, tv.y+3+((now/90)%(tv.h-8)|0), tv.w-6, 1);
  }

  // Draw the nearest bodies last, then arrange all nameplates together so a
  // guest in front cannot cover the name of the person behind them.
  function paintResidentsOnce(now, still) {
    const ctx = getCtx();
    const residents = [...(state.session.residents || [])];
    const occupied = [];
    const pos = r => state.sprites[r.agent_id];
    for (const r of residents) {
      const sp = pos(r);
      if (sp.isMoving) walk(sp, now);
      occupied.push({x: sp.x-8,y: sp.y-30,w: 16,h: 32});
    }
    residents.sort((a,b) => pos(a).y-pos(b).y);
    for (const r of residents) {
      const sp = pos(r);
      const bob = still || sp.isMoving ? 0 : Math.sin(now/600 + Number(r.agent_id));
      const night = !!state.session.is_night;
      drawResident(ctx, sp.x, sp.y + bob, r, pickPose(r, sp.isMoving, night), sp.walkFrame, night, false);
    }
    for (const r of residents) {
      const sp = pos(r);
      paintResidentName(ctx, sp.x, sp.y-37, r, occupied);
    }
  }

  // Pick the sprite pose from the resident's current activity.
  // ``moving`` overrides the static pose with a walk-cycle frame.
  function pickPose(r, moving, isNight) {
    if (moving) return "walking";
    const a = r.activity || "";
    if (/睡觉|午睡|休息睡眠/.test(a)) return "sleeping";
    if (/做饭|做早餐|做午餐|做晚餐|烹饪|准备.*餐/.test(a)) return "cooking";
    if (/吃|用餐|享用/.test(a)) return "eating";
    if (/健身|锻炼|瑜伽/.test(a)) return "exercise";
    if (/看书|阅读|日记|邮件|工作|学习/.test(a)) return "reading";
    if (/电视|刷|追剧|电话/.test(a)) return "phone";
    return "standing";
  }

  function residentAppearance(r) {
    const id = Math.abs(Number(r.agent_id) || 0);
    const shirts = ["#2a9c96", "#d9674c", "#527cca", "#77a73e", "#cc6595", "#ed9d2f"];
    const skins = ["#edc5a5", "#d8aa86", "#f0cfb3", "#c99673"];
    return {skin: skins[id%skins.length], hair: Number(r.age)>=60 ? "#aaa8a1" :
      ["#342d2c", "#6a4938", "#493e3b"][id%3], shirt: shirts[id%shirts.length],
      pants: ["#405061", "#594d53", "#536158"][id%3], shoe: "#34353d"};
  }

  // 24x40 character sprite with several poses. The standing / sleeping /
  // reading / cooking frames share a head + torso template and swap in
  // different arms, props (book / pan / phone), or rotation. ``walkFrame``
  // is 0 or 1 and flips the legs.
  function drawResident(ctx, x, y, r, pose, walkFrame, isNight, withLabel = true) {
    const look = residentAppearance(r);
    const skin = look.skin;
    const skinShade = shade(skin, 0.24, "#754d3b");
    const hair = look.hair;
    const hairShade = shade(hair, 0.16, "#211c28");
    const shirt = look.shirt;
    const shirtShade = shade(shirt, 0.24, "#282936");
    const shirtLight = shade(shirt, 0.35, "#fff0d0");
    const pants = look.pants;
    const pantsLight = shade(pants, 0.2, "#f3e7c3");
    const shoe = look.shoe;
    // Foot-point coordinates keep walking, furniture and bubbles aligned.
    x = Math.round(x)-10;
    y = Math.round(y)-(pose === "sleeping" ? 16 : 30);

    if (pose === "sleeping") {
      // Head lies on the pillow; the matching bed blanket covers the body.
      const bx=x+4, by=y-12;
      ctx.fillStyle = "#f5ead6"; ctx.fillRect(bx-2,by-1,16,10);
      ctx.fillStyle = skinShade; ctx.fillRect(bx+2,by,8,9);
      ctx.fillStyle = skin; ctx.fillRect(bx+3,by+2,6,6);
      ctx.fillStyle = hair; ctx.fillRect(bx+2,by,8,3);
      ctx.fillStyle = "#4e4544"; ctx.fillRect(bx+4,by+5,2,1); ctx.fillRect(bx+7,by+5,2,1);
      ctx.fillStyle = shade(shirt,0.25,"#e8dbc8"); ctx.fillRect(bx-1,by+10,14,16);
      ctx.fillStyle = shirtLight; ctx.fillRect(bx-1,by+10,14,2);
      ctx.fillStyle = shirtShade; ctx.fillRect(bx+2,by+14,1,9); ctx.fillRect(bx+9,by+14,1,9);
      if (withLabel) paintResidentName(ctx,x+10,by-6,r);
      return;
    }

    // Shadow (round ellipse on the floor)
    ctx.fillStyle = "rgba(0, 0, 0, 0.32)";
    ctx.beginPath();
    ctx.ellipse(x + 10, y + 32, 9, 2, 0, 0, Math.PI * 2);
    ctx.fill();

    // Legs (pose-dependent)
    ctx.fillStyle = pants;
    if (pose === "walking") {
      if (walkFrame === 0) {
        ctx.fillRect(x + 6, y + 22, 3, 6);
        ctx.fillRect(x + 11, y + 24, 3, 6);
      } else {
        ctx.fillRect(x + 6, y + 24, 3, 6);
        ctx.fillRect(x + 11, y + 22, 3, 6);
      }
    } else if (pose === "reading" || pose === "phone") {
      // Seated: cross-legged stub
      ctx.fillRect(x + 6, y + 26, 3, 3);
      ctx.fillRect(x + 11, y + 26, 3, 3);
      ctx.fillRect(x + 6, y + 22, 3, 5);
      ctx.fillRect(x + 11, y + 22, 3, 5);
    } else if (pose === "cooking") {
      // Standing, slight stagger
      ctx.fillRect(x + 6, y + 24, 3, 5);
      ctx.fillRect(x + 11, y + 24, 3, 5);
    } else {
      ctx.fillRect(x + 6, y + 24, 3, 5);
      ctx.fillRect(x + 11, y + 24, 3, 5);
    }
    // Shoes / pants highlight
    ctx.fillStyle = shoe;
    ctx.fillRect(x + 5, y + 28, 5, 2);
    ctx.fillRect(x + 10, y + 28, 5, 2);
    ctx.fillStyle = pantsLight;
    ctx.fillRect(x + 6, y + 22, 1, walkFrame === 1 ? 6 : (pose === "walking" ? 4 : 5));

    // Torso (10 wide, 12 tall, with collar V-neck)
    ctx.fillStyle = shirtShade;
    ctx.fillRect(x + 4, y + 12, 12, 12);
    ctx.fillStyle = shirt;
    ctx.fillRect(x + 5, y + 12, 10, 12);
    ctx.fillStyle = shirtLight;
    ctx.fillRect(x + 5, y + 12, 10, 1);
    // Collar V
    ctx.fillStyle = "#1a120a";
    ctx.fillRect(x + 8, y + 12, 1, 1);
    ctx.fillRect(x + 11, y + 12, 1, 1);

    // Arms by pose
    if (pose === "walking") {
      // Arms swing opposite to legs.
      if (walkFrame === 0) {
        ctx.fillStyle = shirtShade;
        ctx.fillRect(x + 3, y + 14, 2, 5);
        ctx.fillRect(x + 15, y + 16, 2, 5);
        ctx.fillStyle = skin;
        ctx.fillRect(x + 3, y + 19, 2, 2);
        ctx.fillRect(x + 15, y + 21, 2, 2);
      } else {
        ctx.fillStyle = shirtShade;
        ctx.fillRect(x + 3, y + 16, 2, 5);
        ctx.fillRect(x + 15, y + 14, 2, 5);
        ctx.fillStyle = skin;
        ctx.fillRect(x + 3, y + 21, 2, 2);
        ctx.fillRect(x + 15, y + 19, 2, 2);
      }
    } else if (pose === "reading") {
      // Both arms forward, holding a small book.
      ctx.fillStyle = shirtShade;
      ctx.fillRect(x + 4, y + 18, 3, 4);
      ctx.fillRect(x + 13, y + 18, 3, 4);
      ctx.fillStyle = skin;
      ctx.fillRect(x + 6, y + 20, 2, 2);
      ctx.fillRect(x + 12, y + 20, 2, 2);
      // Book
      ctx.fillStyle = "#e9d8a6";
      ctx.fillRect(x + 5, y + 18, 10, 4);
      ctx.fillStyle = "#b45c3c";
      ctx.fillRect(x + 5, y + 18, 10, 1);
      ctx.fillStyle = "#1a120a";
      ctx.fillRect(x + 6, y + 20, 1, 1);
      ctx.fillRect(x + 9, y + 20, 1, 1);
      ctx.fillRect(x + 12, y + 20, 1, 1);
      ctx.fillRect(x + 7, y + 21, 1, 1);
      ctx.fillRect(x + 11, y + 21, 1, 1);
    } else if (pose === "phone") {
      // Right arm up holding phone.
      ctx.fillStyle = shirtShade;
      ctx.fillRect(x + 3, y + 14, 2, 4);
      ctx.fillRect(x + 14, y + 12, 2, 4);
      ctx.fillStyle = skin;
      ctx.fillRect(x + 3, y + 18, 2, 2);
      ctx.fillRect(x + 14, y + 10, 2, 3);
      // Phone in right hand
      ctx.fillStyle = "#1a120a";
      ctx.fillRect(x + 13, y + 9, 4, 3);
      ctx.fillStyle = "#6fb1c4";
      ctx.fillRect(x + 14, y + 10, 2, 1);
    } else if (pose === "cooking") {
      // Left arm forward holding a pan, right arm to side.
      ctx.fillStyle = shirtShade;
      ctx.fillRect(x + 3, y + 14, 2, 4);
      ctx.fillRect(x + 12, y + 16, 3, 4);
      ctx.fillStyle = skin;
      ctx.fillRect(x + 3, y + 18, 2, 2);
      ctx.fillRect(x + 15, y + 20, 2, 2);
      // Pan
      ctx.fillStyle = "#1a120a";
      ctx.fillRect(x + 4, y + 17, 6, 3);
      ctx.fillStyle = "#3a2716";
      ctx.fillRect(x + 3, y + 19, 1, 2);
      // Steam
      ctx.fillStyle = "rgba(255, 255, 255, 0.5)";
      ctx.fillRect(x + 6, y + 14, 1, 2);
      ctx.fillRect(x + 8, y + 13, 1, 2);
    } else if (pose === "eating") {
      ctx.fillStyle = skin; ctx.fillRect(x+4,y+18,3,4); ctx.fillRect(x+13,y+18,3,4);
      ctx.fillStyle = "#f7ead7"; ctx.fillRect(x+6,y+19,8,4);
      ctx.fillStyle = "#738d80"; ctx.fillRect(x+7,y+22,6,1);
      ctx.fillStyle = "#dcaa60"; ctx.fillRect(x+8,y+19,4,1);
      ctx.fillStyle = "#604637"; ctx.fillRect(x+14,y+15,1,5);
    } else if (pose === "exercise") {
      ctx.fillStyle = shirtShade; ctx.fillRect(x+2,y+13,3,3); ctx.fillRect(x+15,y+13,3,3);
      ctx.fillStyle = skin; ctx.fillRect(x+1,y+8,2,7); ctx.fillRect(x+17,y+8,2,7);
      ctx.fillStyle = "#647181"; ctx.fillRect(x-1,y+6,6,3); ctx.fillRect(x+15,y+6,6,3);
    } else {
      // Default standing: arms at sides.
      ctx.fillStyle = shirtShade;
      ctx.fillRect(x + 3, y + 13, 2, 6);
      ctx.fillRect(x + 15, y + 13, 2, 6);
      ctx.fillStyle = skin;
      ctx.fillRect(x + 3, y + 19, 2, 2);
      ctx.fillRect(x + 15, y + 19, 2, 2);
    }

    // Shirt buttons, hem, stitched jeans and light sneaker soles.
    ctx.fillStyle = shirtLight; ctx.fillRect(x+9,y+15,1,1); ctx.fillRect(x+9,y+18,1,1);
    ctx.fillStyle = shirtShade; ctx.fillRect(x+5,y+23,10,1);
    ctx.fillStyle = pantsLight; ctx.fillRect(x+12,y+24,1,3);
    ctx.fillStyle = "#d9d0be"; ctx.fillRect(x+5,y+30,5,1); ctx.fillRect(x+10,y+30,5,1);
    // Head (10 wide, 12 tall)
    ctx.fillStyle = skinShade;
    ctx.fillRect(x + 5, y + 1, 10, 12);
    ctx.fillStyle = skin;
    ctx.fillRect(x + 6, y + 1, 8, 12);
    // Hair
    ctx.fillStyle = hairShade;
    if (r.gender === "女") {
      // Long hair: covers top, falls down both sides to shoulder.
      ctx.fillRect(x + 5, y + 1, 10, 3);
      ctx.fillRect(x + 4, y + 1, 1, 9);
      ctx.fillRect(x + 15, y + 1, 1, 9);
      // Highlight
      ctx.fillStyle = shade(hair, 0.4, "#f3e7c3");
      ctx.fillRect(x + 7, y + 2, 3, 1);
    } else {
      // Short: top + a fringe tuft.
      ctx.fillRect(x + 5, y + 1, 10, 3);
      ctx.fillRect(x + 7, y + 4, 5, 1);
      ctx.fillStyle = shade(hair, 0.3, "#f3e7c3");
      ctx.fillRect(x + 8, y + 2, 2, 1);
    }
    if (Math.abs(Number(r.agent_id)||0)%3 === 0) {
      ctx.fillStyle = hair; ctx.fillRect(x+13,y+3,3,6);
      ctx.fillStyle = shirtLight; ctx.fillRect(x+15,y+5,1,2);
    }
    if (Number(r.age)>=45) {
      ctx.strokeStyle = "#544d53"; ctx.lineWidth = 1;
      ctx.strokeRect(x+7,y+6,3,3); ctx.strokeRect(x+11,y+6,3,3);
    }
    // Eyes (open by default; closed when sleeping — handled in sleeping pose)
    ctx.fillStyle = "#1a120a";
    if (pose === "reading" || pose === "phone") {
      // Looking down — eyes shifted.
      ctx.fillRect(x + 8, y + 7, 1, 1);
      ctx.fillRect(x + 11, y + 7, 1, 1);
    } else {
      ctx.fillRect(x + 8, y + 6, 1, 1);
      ctx.fillRect(x + 11, y + 6, 1, 1);
    }
    // Eyebrows
    ctx.fillStyle = hair;
    ctx.fillRect(x + 8, y + 5, 1, 1);
    ctx.fillRect(x + 11, y + 5, 1, 1);
    // Mouth — smile / flat / frown
    ctx.fillStyle = "#1a120a";
    if (r.mood > 0.2) {
      ctx.fillRect(x + 9, y + 9, 2, 1);
    } else if (r.mood < -0.2) {
      ctx.fillRect(x + 9, y + 10, 2, 1);
      ctx.fillStyle = skin;
      ctx.fillRect(x + 9, y + 9, 2, 1);
    } else {
      ctx.fillRect(x + 9, y + 10, 1, 1);
    }
    // Cheek blush
    ctx.fillStyle = "rgba(180, 90, 80, 0.25)";
    ctx.fillRect(x + 6, y + 8, 2, 1);
    ctx.fillRect(x + 12, y + 8, 2, 1);

    if (withLabel) paintResidentName(ctx, x+10, y-7, r);
    drawMoodBar(ctx, x + 5, y - 4, r.mood, moodColor(r.mood), "#f3e7c3");
  }

  function paintResidentName(ctx, x, y, r, occupied = []) {
    const chars = Array.from(r.name || "");
    const name = chars.length > 6 ? chars.slice(0,5).join("") + "…" : chars.join("");
    ctx.font = "bold 11px sans-serif";
    const w = Math.min(70, Math.ceil(ctx.measureText(name).width) + 8);
    const h = 15;
    let box;
    // A row of close seats may require alternating label heights.
    for (const dy of [0,-17,56,-34,73,-51]) {
      for (const dx of [0,-10,10,-22,22]) {
        const left = Math.max(1, Math.min(CANVAS_W-w-1,Math.round(x-w/2)+dx));
        const top = Math.max(1, Math.min(CANVAS_H-h-1,Math.round(y)-12+dy));
        if (occupied.some(p => left < p.x+p.w+1 && left+w+1 > p.x && top < p.y+p.h+1 && top+h+1 > p.y)) continue;
        box = {x:left,y:top,w,h};
        break;
      }
      if (box) break;
    }
    if (!box) box = {x:Math.round(x-w/2),y:Math.max(1,Math.round(y)-12),w,h};
    occupied.push(box);
    ctx.fillStyle = "#132c35";
    ctx.fillRect(box.x, box.y, w, h);
    ctx.fillStyle = "#fff9df";
    ctx.fillText(name, box.x+4, box.y+11, w-8);
    ctx.fillStyle = residentAppearance(r).shirt;
    ctx.fillRect(box.x,box.y+1,2,h-2);
  }

  function drawMoodBar(ctx, x, y, mood, color, light) {
    ctx.fillStyle = "#1a120a";
    ctx.fillRect(x, y, 10, 3);
    const fill = Math.max(0, Math.min(10, Math.round((mood + 1) * 5)));
    ctx.fillStyle = color;
    ctx.fillRect(x, y, fill, 3);
    ctx.fillStyle = light;
    ctx.fillRect(x, y, fill, 1);
  }

  // Night overlay: a single dark blue alpha rectangle over the whole
  // canvas. ``alpha`` comes from the session's ``night_progress`` value
  // the server computes from the virtual clock.
  function paintNightOverlay() {
    const ctx = getCtx();
    if (!ctx || !state.session || !state.session.is_night) return;
    const p = Math.max(0, Math.min(1, Number(state.session.night_progress) || 0));
    if (p <= 0) return;
    ctx.fillStyle = "rgba(15, 22, 50, " + (0.28 * p).toFixed(3) + ")";
    ctx.fillRect(0, 0, CANVAS_W, CANVAS_H);
  }

  // Cached canvas-to-stage geometry. Reading ``getBoundingClientRect``
  // every frame forces a synchronous layout / reflow — at 30 fps with
  // N bubbles, that is 60N layouts per second, which is what froze the
  // page when a session went live. The cache invalidates on resize.
  const _geo = { rect: null, stage: null, scaleX: 1, scaleY: 1, offsetX: 0, offsetY: 0, valid: false };
  function _refreshGeometry() {
    const canvas = $("#rCanvas");
    if (!canvas) return false;
    const rect = canvas.getBoundingClientRect();
    const stage = canvas.parentElement ? canvas.parentElement.getBoundingClientRect() : null;
    _geo.rect = rect;
    _geo.stage = stage;
    _geo.scaleX = rect.width / CANVAS_W;
    _geo.scaleY = rect.height / CANVAS_H;
    _geo.offsetX = (stage ? rect.left - stage.left : 0);
    _geo.offsetY = (stage ? rect.top - stage.top : 0);
    _geo.valid = true;
    return true;
  }
  window.addEventListener("resize", () => { _geo.valid = false; });
  window.addEventListener("scroll", () => { _geo.valid = false; }, true);
  // Two-axis scroll can move the canvas too; cheap to refresh on each
  // frame the bubbles fire (we still avoid the per-bubble read).
  function _maybeRefreshGeometry() {
    if (!_geo.valid) _refreshGeometry();
  }

  function bubbleAnchor(agentId) {
    const sp = state.sprites[agentId];
    if (!sp) return null;
    _maybeRefreshGeometry();
    if (!_geo.valid) return null;
    // Anchor above the head: head is at sprite y, draw is 28 px tall.
    const x = sp.x;
    const y = Math.max(12, sp.y - 38);
    return {
      x: _geo.offsetX + x * _geo.scaleX,
      y: _geo.offsetY + y * _geo.scaleY,
    };
  }

  const bubbleSizes = new WeakMap();
  function positionBubble(node, anchor) {
    const width=_geo.stage?.width || _geo.rect.width;
    let size=bubbleSizes.get(node);
    if (!size || size.stageWidth!==width) {
      size={w:node.offsetWidth,h:node.offsetHeight,stageWidth:width};
      bubbleSizes.set(node,size);
    }
    node.style.left=Math.max(size.w/2+8,Math.min(width-size.w/2-8,anchor.x))+"px";
    node.style.top=Math.max(size.h+8,anchor.y)+"px";
  }

  // One bubble per utterance, even when the same resident speaks more than once.
  function renderBubbles() {
    const layer = $("#rBubbles");
    if (!layer || !state.session) return;
    const s = state.session;
    const last = (s.events || []).findLast(e => e.turns?.length);
    if (!last || s.tick_index - last.tick > 3) {
      if (state.bubbleBuiltKey) layer.replaceChildren();
      state.bubbleBuiltKey = null;
      return;
    }
    const now = performance.now();
    if (state.bubbleTurnEventId !== last.seq) {
      state.bubbleTurnEventId = last.seq;
      state.bubbleTurnIdx = 0;
      state.bubbleTurnTimer = now;
    }
    if (state.playing && now - state.bubbleTurnTimer > 2600) {
      state.bubbleTurnIdx++;
      state.bubbleTurnTimer = now;
    }
    const turn = last.turns[state.bubbleTurnIdx];
    if (!turn) {
      if (state.bubbleBuiltKey) layer.replaceChildren();
      state.bubbleBuiltKey = null;
      return;
    }
    const speaker = s.residents.find(r => r.name === turn.who && last.actor_ids.includes(r.agent_id));
    const anchor = bubbleAnchor(speaker?.agent_id ?? last.actor_ids[0]);
    if (!anchor) return;
    const key = last.seq + ":" + state.bubbleTurnIdx;
    if (state.bubbleBuiltKey !== key) {
      state.bubbleBuiltKey = key;
      const chip = document.createElement("div");
      chip.className = "speech-bubble";
      const count = last.turns.length > 1 ? " · " + (state.bubbleTurnIdx + 1) + "/" + last.turns.length : "";
      chip.innerHTML = gwHTML('<b>' + esc(turn.who + count) + '</b><p>' + esc(turn.text) + '</p>');
      layer.replaceChildren(chip);
    }
    positionBubble(layer.firstChild, anchor);
  }

  const conversations = () => (state.session.events || []).filter(e => e.kind === "interact" && e.turns?.length);
  function selectChat(seq) {
    state.currentChat = seq;
    renderConversation();
  }
  function navigate(direction) {
    const chats = conversations();
    const current = chats.findIndex(e => e.seq === state.currentChat);
    const target = (current < 0 ? chats.length - 1 : current) + direction;
    selectChat(target === chats.length - 1 ? null : chats[target]?.seq ?? null);
  }

  function renderConversation() {
    const box = $("#rConversation");
    const s = state.session;
    if (!box || !s) return;
    const chats = conversations();
    const active = chats.findIndex(e => e.seq === state.currentChat);
    const index = active < 0 ? chats.length - 1 : active;
    if (active < 0) state.currentChat = null;
    $("#rLatest").hidden = state.currentChat === null;
    $("#rPrev").disabled = index <= 0;
    $("#rNext").disabled = index >= chats.length - 1;
    const e = chats[index];
    if (!e) {
      box._content = "";
      box.textContent = s.finished ? tr("noChat","本次没有生成室友对话。")
        : tr("waiting","还没有对话。试试让室友一起活动，再推进时间。");
      return;
    }
    const meta = [e.virtual_clock, roomLabelById(s, e.room), (index + 1) + " / " + chats.length].filter(Boolean);
    const turns = e.turns.map(t =>
      '<div class="r-utterance"><b>' + esc(t.who) + '</b><span>' + esc(t.text) + '</span></div>').join("");
    const content = '<div class="room-note">' + esc(meta.join(" · ")) + '</div>' + turns + (e.thought
      ? '<details><summary>' + esc(tr("thought","内心独白")) + '</summary><p>' + esc(e.thought) + '</p></details>' : "");
    // Do not close an expanded thought or reset the reader's scroll on unrelated ticks.
    if (box._content !== content) {
      box._content = content;
      box.innerHTML = gwHTML(content);
      box.scrollTop = 0;
    }
  }

  const dimensions = () => [
    ["affinity", tr("affinity","好感")], ["trust",tr("trust","信任")], ["closeness",tr("closeness","亲密")],
  ];
  const amount = v => Number.isFinite(Number(v)) ? Number(v) : 0;
  function eventItemHtml(e) {
    const s = state.session;
    const names = (e.actor_ids || []).map(id => s.residents.find(r => r.agent_id === id)?.name || "#" + id);
    const meta = [e.virtual_clock, roomLabelById(s, e.room), names.join(" · ")].filter(Boolean).join(" · ");
    let text = esc((e.note || e.dialogue || "").replace(/^fallback: */i, ""));
    if (e.kind === "interact" && e.turns?.length) {
      const delta = Object.values(e.relationship_delta || {})[0];
      const changes = dimensions().map(([key, label]) => {
        const n = amount(typeof delta === "object" ? delta?.[key] : key === "affinity" ? delta : 0);
        return n ? label + (n > 0 ? " +" : " ") + n.toFixed(1) : "";
      }).filter(Boolean);
      if (e.mood_delta) changes.unshift(tr("mood","心情") + " " + (e.mood_delta > 0 ? "+" : "") + amount(e.mood_delta).toFixed(2));
      text = '<button class="r-link" data-chat="' + esc(e.seq) + '">' + esc(e.turns[0].text) + ' ›</button>'
        + (changes.length ? '<div class="room-note">' + esc(changes.join(" · ")) + '</div>' : "");
    }
    return '<li class="r-event-' + esc(e.kind) + '"><small>' + esc(meta) + '</small><div>' + text + '</div></li>';
  }

  function renderEvents() {
    const s = state.session;
    const all = s.events || [];
    const list = $("#rEvents");
    highlight("#rKinds","kind",state.kind);
    $("#rWho").options[0].textContent = tr("everyone","所有室友");
    const events = all.filter(e => {
      if (state.who && !e.actor_ids?.includes(Number(state.who))) return false;
      if (state.kind === "activity") return !["interact","direct"].includes(e.kind);
      return state.kind === "all" || state.kind === e.kind;
    });
    const key = [s.id, s.last_seq, state.who, state.kind, getLocale()].join("/");
    if (list.dataset.key === key) return;
    const distance = list.scrollHeight - list.scrollTop;
    const keep = list.scrollTop > 5 && list.dataset.filter === state.who + state.kind;
    list.dataset.key = key;
    list.dataset.filter = state.who + state.kind;
    list.innerHTML = gwHTML(events.reverse().map(eventItemHtml).join("") ||
      '<li class="room-note">' + esc(tr("noEvents","还没有符合条件的记录。")) + '</li>');
    list.scrollTop = keep ? list.scrollHeight - distance : 0;
    $("#rTally").textContent = fmt("tally",{shown:events.length,total:all.length,chats:conversations().length},
      "显示 {shown} / {total} 条记录 · 共 {chats} 段对话") +
      (s.events_truncated ? tr("recent"," · 仅保留近期记录") : "");
  }

  function summary(s) {
    const events = s.events || [];
    const chats = events.filter(e => e.kind === "interact" && e.turns?.length);
    const pairs = new Set(chats.map(e => [...e.actor_ids].sort().join("-")));
    return fmt("summary", {
      elapsed: s.virtual_clock_minutes - (s.opening_clock_minutes ?? 480),
      pairs: pairs.size, chats: chats.length, orders: events.filter(e => e.kind === "direct").length,
    }, "同住 {elapsed} 分钟 · {pairs} 组室友聊了 {chats} 段 · 收到 {orders} 条安排") +
      (s.events_truncated ? tr("recent"," · 仅保留近期记录") : "");
  }

  function stageLabel(stage) {
    const key = {陌生人:"stranger", 初识:"new", 熟客:"regular", 朋友:"friend", 好友:"closeFriend",
      亲密:"close", 恋人:"partner", 敌对:"hostile"}[stage];
    return key ? tr(key, stage) : stage;
  }

  // A pair is symmetric. Show it once, with the three dimensions and its recent history.
  function renderDashboard() {
    const box = $("#rRelations");
    const s = state.session;
    const signature = [s.id, s.tick_index, s.last_seq, getLocale()].join("/");
    if (box.dataset.signature === signature) return;
    box.dataset.signature = signature;
    const expanded = new Set(Array.from(box.querySelectorAll("details[open]"), d => d.dataset.pair));
    const focused = box.contains(document.activeElement) ? document.activeElement.parentElement.dataset.pair : null;
    const pairs = [];
    s.residents.forEach((a, i) => s.residents.slice(i + 1).forEach(b => {
      const r = s.relationships?.[a.agent_id]?.[b.agent_id] || {};
      const key = a.agent_id + "-" + b.agent_id;
      const scores = dimensions().map(([k, label]) => '<span>' + esc(label) + ' <b>' + amount(r[k]).toFixed(1) + '</b></span>').join("");
      const history = (r.history || []).map(h =>
        '<li>' + esc(fmt("tick",{n:h.tick},"第 {n} 步")) + " · " + esc(stageLabel(h.stage || "")) + " " + esc(h.note || "") +
        '<small>' + esc(dimensions().map(([k,label]) => label + " " + amount(h[k]).toFixed(1)).join(" · ")) + '</small></li>').join("");
      pairs.push('<details data-pair="' + key + '"' + (expanded.has(key) ? ' open' : '') + '><summary>'
        + esc(a.name + " ↔ " + b.name) + '<span>' + esc(stageLabel(r.stage || "陌生人")) + '</span></summary>'
        + '<div class="r-scores">' + scores + '</div>' + (history ? '<ol>' + history + '</ol>' :
          '<p class="room-note">' + esc(tr("noHistory","两人还没有互动记录。")) + '</p>') + '</details>');
    }));
    const content = pairs.join("");
    box.innerHTML = gwHTML(content);
    if (focused) box.querySelector('[data-pair="' + focused + '"] summary')?.focus({preventScroll:true});
  }

  function dishPromiseText(session, promise) {
    const resident = session.residents.find(r => r.agent_id === promise.owner_id);
    const day = Math.floor(promise.promised_at / 1440) + 1;
    const status = {pending: "待洗", washing: "正在洗", paused: "暂停", done: "已兑现"}[promise.status];
    const time = ["paused", "washing"].includes(promise.status) ? "，还需" + promise.remaining + "分钟" : "";
    return "第" + day + "天 · " + (resident?.name || "#" + promise.owner_id) + "约定洗碗（" + status + time + "）";
  }

  function renderActivityLine() {
    const line = $("#rActivityLine");
    if (!state.session) return;
    const items = state.session.residents.map((r) => {
      const remaining = r.dinner_remaining;
      const dinner = remaining > 0 ? (r.activity === "做晚餐" ? "（还需" : "（晚餐暂停，还需") + remaining + "分钟）" : "";
      return r.name + " " + r.activity + dinner;
    });
    const today = Math.floor(state.session.virtual_clock_minutes / 1440);
    for (const promise of state.session.dish_promises || []) {
      if (promise.status !== "done" || Math.floor(promise.promised_at / 1440) === today)
        items.push(dishPromiseText(state.session, promise));
    }
    const phase = state.session.day_phase || "";
    const clock = state.session.virtual_clock || "";
    const prefix = clock ? clock + " · " + phase : phase;
    const interactionStatus = {generating:"对话生成中", failed:"最近一次对话未生成，请查看事件", waiting:"等待碰面或共同事务邀请"}[state.session.interaction_status] || "";
    line.textContent = (prefix ? prefix + " · " : "") + "各自在:" + items.join(" · ") + (interactionStatus ? " · " + interactionStatus : "");
  }

  // -- export -------------------------------------------------------------
  function exportMarkdown(ev) {
    if (!state.session) {
      ev.preventDefault();
      return;
    }
    const md = renderMarkdown(state.session);
    const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = ev.currentTarget;
    a.href = gwURL(url);
    a.download = "同居模式-" + state.session.id + ".md";
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }

  function renderMarkdown(s) {
    const head = [
      "# 同居模式 · " + s.id,
      "",
      "- 城市:" + (s.city || "默认世界"),
      "- 氛围:" + (s.vibe || "(无)"),
      "- 节奏:1 刻 = " + s.tick_minutes + " 分钟",
      "- 入住时间 " + hourText(s.start_hour ?? 8),
      "- 最长同住 " + s.max_hours + " 小时",
      "- " + (s.finished ? "结束时间 " : "当前时间 ") + s.virtual_clock,
      ...(Number.isFinite(s.virtual_clock_minutes) ? ["- " + summary(s)] : []),
      "",
      "## 居民",
    ];
    const residentLines = s.residents.map((r) =>
      "- " + r.name + " · " + r.age + "岁 · " + (r.job || "") + " · 当前:" + r.activity + " · 心情:" + r.mood_label + " (" + r.mood.toFixed(2) + ")"
    );
    const residents = s.residents;
    const relTable = [
      "| |" + residents.map((r) => " " + r.name + " ").join("|") + "|",
      "|---" + residents.map(() => "---").join("|") + "|",
    ];
    residents.forEach((row) => {
      const cells = residents.map((col) => {
        if (row.agent_id === col.agent_id) return "—";
        const v = (((s.relationships || {})[row.agent_id] || {})[col.agent_id] || 0);
        return typeof v === "object" ? v.stage || "好感 " + Number(v.affinity || 0).toFixed(0) : v.toFixed(0);
      });
      relTable.push("| " + row.name + " |" + cells.map((c) => " " + c + " ").join("|") + "|");
    });
    const events = (s.events || []).map((e) => {
      const head = "**" + (e.virtual_clock ? e.virtual_clock + " · " : "") + "第" + e.tick + "刻 · " + roomLabelById(s, e.room) + " · " + (e.actor_ids || []).map((aid) => {
        const r = residents.find((x) => x.agent_id === aid);
        return r ? r.name : "#" + aid;
      }).join(" & ") + "**";
      if (e.kind === "move") {
        return "- 🚶 " + head + "\n  " + e.note;
      }
      if (e.kind === "activity" || e.kind === "direct") {
        return "- " + head + "\n  " + e.note + (e.dialogue ? "\n  > " + e.dialogue : "");
      }
      if (e.kind === "interact") {
        const d = (e.dialogue || "").split("\n").map((l) => "  > " + l).join("\n");
        const t = e.thought ? "\n  💭 " + e.thought : "";
        return "- 💬 " + head + "\n" + (e.note ? "  " + e.note : d) + t;
      }
      return "- " + head + "\n  " + (e.note || e.dialogue || e.kind);
    });
    return [
      ...head,
      ...residentLines,
      ...(s.dish_promises?.length ? ["", "## 洗碗约定", ...s.dish_promises.map(p =>
        "- " + dishPromiseText(s, p) + " · " + (p.request ? "「" + p.request + "」 " : "") + "「" + p.evidence + "」"
      )] : []),
      "",
      "## 关系",
      ...relTable,
      "",
      "## 事件流",
      ...events,
    ].join("\n");
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
