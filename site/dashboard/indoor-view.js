
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
/* Indoor activity view for GAWorld front-ends.
 *
 * Draws the floor plan of one building — rooms, furniture, the residents who
 * are inside it at the current frame — as a mode of the city map, in the live
 * dashboard and in the simulation replay. Each resident sits at the furniture
 * that fits what they are doing (bed for 睡觉, stove for 做饭, desk for 工作)
 * using the same detailed pixel renderer as the village view.
 *
 * Rooms and furniture come from the spatial tree (site/simviz/spatial-tree.js,
 * window.GAWorldSpatial): a preset selected by each place's use. Nothing here
 * changes the simulation; it only reads trace frames.
 *
 *   const view = new IndoorView(hostDiv, { getSelectedAgentId: () => id });
 *   view.setTrace(trace);
 *   view.render(frame);
 *
 * Exposes window.IndoorView; the pure helpers are require()-able under Node.
 */
(function (global) {
  "use strict";

  const t = (key, fallback) => {
    const v = typeof global.__ === "function" ? global.__(key) : key;
    return v && v !== key ? v : fallback;
  };

  const ROOM_ZH = {
    bedroom: "卧室", bathroom: "卫生间", study: "书房", kitchen: "厨房", living: "客厅", reception: "前台",
    ward: "病房", consult: "诊室", pharmacy: "药房", classroom: "教室", library: "图书室", office: "办公室",
    shop: "卖场", storeroom: "库房", checkout: "收银台", seating: "就餐区", counter: "吧台", meeting: "会议室",
    park: "公园", guestroom: "客房", lounge: "休息区", waiting: "等候区", treatment: "治疗室",
    reading: "阅览室", workshop: "生产车间", warehouse: "仓储区", ticket: "售票厅", concourse: "进站通道",
    fitness: "器械区", studio: "训练室", locker: "更衣室", dining: "餐厅", balcony: "阳台",
  };
  // Where a room-less activity lands: the building's common room.
  const DEFAULT_ROOM_TYPES = ["living", "seating", "shop", "office", "reception", "classroom", "park"];

  /* ============================================================
   * Pure helpers (tested under Node)
   * ============================================================ */

  // Which furniture slot an activity uses. Mirrors the Phaser village's
  // activitySlot so both indoor renderers seat people the same way.
  function activitySlot(text) {
    const s = String(text || "");
    if (/刷牙|洗漱|洗手|洗澡|brush|wash|shower/i.test(s)) return "wash";
    if (/上厕所|厕所|卫生间|如厕|toilet/i.test(s)) return "toilet";
    if (/做饭|做菜|做[早午晚]餐|烹饪|cook/i.test(s)) return "cook";
    if (/健身|锻炼|运动|跑步|exercise|workout|treadmill|jog/i.test(s)) return "exercise";
    if (/钢琴|弹琴|piano|音乐|music/i.test(s)) return "music";
    if (/睡|休息|床|sleep|rest|nap/i.test(s)) return "sleep";
    if (/咖啡|coffee|order|点单|点餐/i.test(s)) return "order";
    if (/开会|会议|meeting/i.test(s)) return "meeting";
    if (/看病|问诊|consult|诊/i.test(s)) return "consult";
    if (/吃|饭|餐|eat|用餐/i.test(s)) return "eat";
    if (/读|看书|book|read|阅读/i.test(s)) return "read";
    if (/看电视|tv|watch/i.test(s)) return "watch";
    if (/学|课|study/i.test(s)) return "study";
    if (/买|shop|购物|超市/i.test(s)) return "shop";
    if (/工作|办公|上班|work/i.test(s)) return "work";
    return null;
  }
  const SLOT_ALIASES = { sleep: ["rest"], rest: ["sleep"], order: ["eat"], watch: ["sit"], study: ["work", "read"] };

  function agentLocation(agent) {
    return String((agent && (agent.resolved_location || agent.location)) || "").trim();
  }
  function isTravelling(agent) {
    const status = agent && agent.travel && agent.travel.status;
    return /in_transit|departed/.test(String(status || ""));
  }
  function framePosition(agent, building, plan) {
    if (isTravelling(agent)) return t("indoor.on_road", "途中");
    const place = building?.label || agentLocation(agent);
    const home = homeRoomOf(agent);
    const mapped = home?.key && plan?.rooms.find(r => r.key === home.key);
    const room = home ? mapped?.name || home.name || home.key : agent?.room?.arena;
    return [place, room].filter(Boolean).join(" · ") || t("indoor.unknown_position", "本帧无位置记录");
  }
  // Residents physically inside `location` at this frame.
  function agentsAt(frame, location, node = null, aliases) {
    const agents = (frame && Array.isArray(frame.agents)) ? frame.agents : [];
    if (aliases) {
      const id = aliases.get(location) || String(location);
      return agents.filter(a => {
        const loc = agentLocation(a);
        return !isTravelling(a) && (aliases.get(loc) || loc) === id;
      });
    }
    const names = [location, node?.id, node?.label].filter(Boolean).map(String);
    return agents.filter((a) => !isTravelling(a) && names.includes(agentLocation(a)));
  }
  // [{ name, count }] for every place someone is in, busiest first.
  function occupiedLocations(frame, aliases = new Map()) {
    const counts = new Map();
    for (const a of (frame && Array.isArray(frame.agents)) ? frame.agents : []) {
      if (isTravelling(a)) continue;
      const raw = agentLocation(a);
      const loc = aliases.get(raw) || raw;
      if (loc) counts.set(loc, (counts.get(loc) || 0) + 1);
    }
    return [...counts.entries()]
      .map(([name, count]) => ({ name, count }))
      .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name));
  }
  // The frame can use a node id, its label, or a name absent from the map.
  // Keep one stable option per id, including empty buildings in a replay.
  function buildingIndex(nodes) {
    const places = new Map(), aliases = new Map(), labels = new Map(), byId = new Map();
    for (const node of nodes) {
      const id = String(node.id || node.label || "");
      if (!id) continue;
      byId.set(id, node.id ? node : { ...node, id });
      aliases.set(id, id);
      if (node.label && !aliases.has(node.label)) aliases.set(node.label, id);
      if (["road", "junction", "intersection"].includes(node.kind)) continue;
      const name = node.label || id;
      labels.set(name, (labels.get(name) || 0) + 1);
      places.set(id, { id, name, count: 0 });
    }
    for (const p of places.values()) {
      if (labels.get(p.name) > 1) p.name += " · " + p.id;
    }
    return { aliases, places, byId };
  }

  function buildingChoices(frame, index) {
    const { aliases } = index;
    const places = new Map(index.places);
    const occupied = occupiedLocations(frame, aliases);
    const choices = occupied.map(({ name: id, count }) => {
      const place = places.get(id) || { id, name: id };
      places.delete(id);
      return { ...place, count };
    });
    return choices.concat([...places.values()]);
  }

  // The building to show: the one the user pinned, else where the selected
  // resident is, else the busiest one. null when everyone is on the road.
  function pickLocation(frame, selectedId, pinned, choices) {
    if (pinned) return pinned;
    const agents = (frame && Array.isArray(frame.agents)) ? frame.agents : [];
    const sel = agents.find((a) => Number(a.agent_id) === Number(selectedId));
    if (sel && !isTravelling(sel) && agentLocation(sel)) return agentLocation(sel);
    const busiest = choices ? choices[0] : occupiedLocations(frame)[0];
    return busiest?.count ? busiest.id || busiest.name : null;
  }

  // Seat each resident in building space (0..1). Returns
  // [{ agent, x, y, room, slot }]. Two people never share one object; when
  // the slots run out they stand around the middle of the fitting room.
  function placeAgents(tree, agents) {
    const sector = tree.sector;
    const used = new Set();
    const crowd = new Map();
    const rooms = tree.arenaNames(sector);
    const defaultRoom = DEFAULT_ROOM_TYPES
      .map((type) => rooms.find((name) => (tree.arena(sector, name).meta || {}).type === type))
      .find(Boolean) || rooms[0];
    return agents.map((agent) => {
      const slot = activitySlot(agent.activity || agent.scheduled_activity || agent.action);
      const wanted = slot ? [slot, ...(SLOT_ALIASES[slot] || [])] : [];
      let rec = null;
      for (const s of wanted) {
        rec = tree.objects(sector).find((r) => r.slot === s && !used.has(r.address));
        if (rec) break;
      }
      if (rec) {
        used.add(rec.address);
        const box = tree.objectBuildingRect(rec);
        return { agent, x: box.x + box.w / 2, y: box.y + box.h / 2, room: rec.arena, slot };
      }
      let room = defaultRoom;
      for (const s of wanted) {
        const hit = tree.objects(sector).find((r) => r.slot === s);
        if (hit) { room = hit.arena; break; }
      }
      const meta = (tree.arena(sector, room) || {}).meta || { x: 0, y: 0, w: 1, h: 1 };
      const n = crowd.get(room) || 0;
      crowd.set(room, n + 1);
      // spiral out from the room centre so a crowd doesn't stack
      const ang = n * 2.4, rad = n ? 0.12 + 0.06 * Math.sqrt(n) : 0;
      return {
        agent,
        x: meta.x + meta.w * Math.min(0.9, Math.max(0.1, 0.5 + Math.cos(ang) * rad)),
        y: meta.y + meta.h * Math.min(0.9, Math.max(0.1, 0.5 + Math.sin(ang) * rad)),
        room, slot,
      };
    });
  }

  function roomLabel(meta, name) {
    const type = (meta && meta.type) || "";
    const num = ROOM_ZH[type] && String(name).match(/(?:^| )([A-Z]|\d+)$/)?.[1];
    return t(`indoor.room.${type}`, ROOM_ZH[type] || name) + (num ? " " + num : "");
  }

  /* ============================================================
   * The resident's own home
   * ============================================================ */

  // Is this resident at home in this frame? The trace says so: the home
  // plugin writes the room they are in (`home_room`) when they are home.
  function homeRoomOf(agent) {
    if (!agent || !agent.home_room) return null;
    const room = agent.home_room;
    if (!room.name && !room.key) return null;
    return room;
  }

  // The residents of the same household who are in this building right now:
  // a home shows the family, not the whole block of flats.
  function householdAtHome(frame, node, selected, aliases) {
    const household = String(selected?.household || "");
    return agentsAt(frame, agentLocation(selected), node, aliases).filter(a => household
      ? String(a.household) === household
      : Number(a.agent_id) === Number(selected.agent_id));
  }

  // An archive contains room observations, not the current world's housing
  // files. Index only rooms actually observed for this household at this address.
  function observedRooms(trace, node, selected, aliases) {
    const rooms = new Map();
    const nameOnly = new Map();
    for (const frame of trace?.frames || []) {
      for (const agent of householdAtHome(frame, node, selected, aliases)) {
        const room = homeRoomOf(agent);
        if (!room) continue;
        if (!room.key) nameOnly.set(room.name, room);
        else if (!rooms.get(room.key)?.name) rooms.set(room.key, room);
      }
    }
    for (const room of rooms.values()) nameOnly.delete(room.name);
    return [...rooms.values(), ...nameOnly.values()];
  }

  /* ============================================================
   * Shared pixel renderer adapter
   * ============================================================ */
  function element(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function activityOf(agent) {
    return agent?.activity || agent?.home_room?.activity || agent?.scheduled_activity || agent?.action || "";
  }

  class IndoorView {
    constructor(host, opts = {}) {
      this.host = host;
      this.getSelectedAgentId = opts.getSelectedAgentId || (() => null);
      this.trace = null; this.frame = null; this.pinned = ""; this.zoom = 1;
      this.mode = "city";
      this.home = null;          // the selected resident's home design
      this._plan = null; this._planKey = "";
      this.index = buildingIndex([]);
      this.rooms = [];
      this.focusedRoom = null;
      host.classList.add("iv-host"); host.innerHTML = gwHTML("");
      const head = element("div", "iv-head");
      const title = element("div", "iv-title");
      this.positionEl = element("strong", "iv-position");
      const scene = element("div", "iv-scene");
      this.titleEl = element("span", "iv-place");
      this.subEl = element("span", "iv-stats");
      scene.append(this.titleEl, this.subEl);
      title.append(this.positionEl, scene);
      this.select = element("select", "iv-building");
      this.select.addEventListener("change", () => { this.pinned = this.select.value; this.render(this.frame); });
      head.append(title, this.select);

      const body = element("div", "iv-body");
      const plan = element("div", "iv-plan");
      const stage = element("div", "iv-stage");
      this.viewport = element("div", "iv-viewport");
      this.viewport.setAttribute("role", "img");
      this.viewport.tabIndex = -1;
      this.viewport.addEventListener("pointerdown", () => this.viewport.focus({ preventScroll: true }));
      this.controls = element("div", "iv-controls");
      this.zoomEl = element("span", "iv-zoom", "100%");
      this.zoomButtons = [];
      for (const [label, key, fallback, factor] of [["−", "indoor.zoom_out", "缩小室内", 0.8],
        ["＋", "indoor.zoom_in", "放大室内", 1.25], ["⟲", "indoor.zoom_reset", "重置室内", 0]]) {
        const button = element("button", "iv-tool", label);
        button.type = "button";
        this.zoomButtons.push({ button, key, fallback, factor });
        button.addEventListener("click", () => this.renderer?.setZoom(factor ? this.zoom * factor : 1));
        this.controls.append(button);
        if (factor === 0.8) this.controls.append(this.zoomEl);
      }
      stage.append(this.viewport, this.controls);
      this.roomBar = element("div", "iv-rooms");
      this.roomBar.setAttribute("role", "group");
      this.detail = element("div", "iv-detail");
      this.note = element("div", "iv-note");
      plan.append(stage, this.roomBar, this.detail, this.note);
      this.card = element("div", "iv-card");
      this.card.id = "homeCard";
      body.append(plan, this.card);
      host.append(head, body);
      host.addEventListener("keydown", event => {
        if (event.key === "Escape" && event.target !== this.select && this.renderer) {
          this.renderer.setZoom(1);
        }
      });
      this._labels();
      this.workspace = host.closest("[data-scene-workspace]");
      if (this.workspace) {
        this.modeButtons = [...this.workspace.querySelectorAll("[data-scene-mode]")];
        this.modeButtons.forEach(button => button.addEventListener("click", () => this.setMode(button.dataset.sceneMode)));
        this.setMode("city");
      }
      if (typeof ResizeObserver !== "undefined") {
        this.resizeObserver = new ResizeObserver(() => {
          if (!this.host.hidden && this.renderer) this.renderer.resize();
        });
        this.resizeObserver.observe(this.viewport);
      }
    }

    _labels() {
      const locale = global.getLocale?.() || "";
      if (this._locale === locale) return;
      this._locale = locale;
      this.select.setAttribute("aria-label", t("indoor.building", "查看建筑"));
      this.viewport.setAttribute("aria-label", t("indoor.mode", "室内模式"));
      this.roomBar.setAttribute("aria-label", t("indoor.inspect", "选择房间"));
      for (const { button, key, fallback } of this.zoomButtons) {
        button.title = t(key, fallback);
        button.setAttribute("aria-label", button.title);
      }
    }

    focusHomeRoom(key) {
      const room = this.rooms.find(r => r.key === key);
      if (room && this.showingHome) this._toggleRoom(room.name);
    }

    _toggleRoom(name) {
      this.renderer?.focusRoom(name === this.focusedRoom ? null : name);
    }

    // The renderer is the authority on which room and flat each sprite
    // actually occupies. Never guess a second position for the inspector.
    _showRooms(rooms, placements, focus) {
      this.rooms = rooms;
      this.focusedRoom = focus;
      const active = rooms.find(r => r.name === focus);
      this.focusedKey = active?.key || null;
      const summary = placements.map(p =>
        [p.roomName, p.recorded, p.sel, p.agent.agent_id, p.agent.name, activityOf(p.agent)]);
      const signature = JSON.stringify([this._locale, rooms, focus, summary]);
      if (signature === this._roomSignature) return;
      this._roomSignature = signature;
      global.HomePanel?.highlightFocusedRoom(this.card, this.focusedKey);
      this.roomBar.hidden = this.detail.hidden = this.note.hidden = !rooms.length;
      if (!rooms.length) return;
      const buttons = [{ name: null, label: t("indoor.overview", "全景") }, ...rooms];
      const structure = JSON.stringify(buttons);
      if (structure !== this._roomStructure) {
        this._roomStructure = structure;
        this.roomBar.innerHTML = gwHTML("");
        this.roomButtons = buttons.map(({name, label}) => {
          const button = element("button", "iv-room");
          button.type = "button";
          const count = element("span", "iv-count");
          button.append(element("span", "iv-room-label", label), count);
          button.addEventListener("click", () => this._toggleRoom(name));
          this.roomBar.append(button);
          return { button, name, count };
        });
      }
      for (const { button, name, count } of this.roomButtons) {
        const present = name ? placements.filter(p => p.roomName === name) : placements;
        count.textContent = String(present.length);
        count.hidden = !present.length;
        button.setAttribute("aria-pressed", String(name === focus));
        button.classList.toggle("is-current", !!name && present.some(p => p.sel));
      }
      const here = focus ? placements.filter(p => p.roomName === focus) : placements;
      this.detail.innerHTML = gwHTML("");
      if (active) this.detail.append(element("strong", "iv-detail-room", active.label));
      if (!here.length) this.detail.append(element("span", "iv-quiet", t("indoor.vacant", "本帧无人")));
      for (const { agent, roomName, recorded, sel } of here) {
        const room = !active && rooms.find(r => r.name === roomName)?.label;
        const text = [agent.name || "#" + agent.agent_id, room, activityOf(agent)].filter(Boolean).join(" · ");
        const item = element("span", "iv-person" + (sel ? " is-selected" : ""), text);
        if (!recorded) item.append(element("small", "iv-estimate", t("indoor.inferred", "推测位置")));
        this.detail.append(item);
      }
      this.note.textContent = active ? t("indoor.back", "再次点选房间或按 Esc 返回全景")
        : t("indoor.hint", "点选房间放大，拖动画面平移");
    }

    /** The selected resident's home design (from /api/home/<id>). */
    setHome(home) {
      this.home = home || null;
      this._planKey = "";
      this.draw();
    }

    setMode(mode) {
      const indoor = mode === "indoor";
      this.mode = indoor ? "indoor" : "city";
      this.host.hidden = !indoor;
      const city = this.workspace.querySelector("[data-city-view]");
      if (city) city.hidden = indoor;
      this.modeButtons.forEach(button => {
        const active = button.dataset.sceneMode === mode;
        button.setAttribute("aria-pressed", String(active)); button.classList.toggle("is-active", active);
      });
      if (indoor) { this.draw(); if (this.renderer) this.renderer.resize(); }
      // The city map may have been initialized in a hidden container.
      if (!indoor && global.dispatchEvent && global.Event) global.dispatchEvent(new global.Event("resize"));
    }

    setTrace(trace) {
      if (trace === this.trace && trace) return;
      this._archivePlan = null;
      this.index = buildingIndex(trace?.map?.nodes || []);
      const run = trace?.meta?.run_id || trace?.meta?.generated_at;
      if (!trace || run !== this.run || (this.pinned && !run && !this.index.aliases.has(this.pinned))) {
        this.pinned = "";
      }
      this.run = run;
      this.trace = trace;
    }

    render(frame) {
      this.frame = frame || null; this.draw();
    }

    _syncSelect() {
      const places = buildingChoices(this.frame, this.index);
      if (this.pinned && !places.some(place => place.id === this.pinned || place.name === this.pinned)) {
        places.push({ id: this.pinned, name: this.pinned, count: 0 });
      }
      const html = [`<option value="">${escapeHtml(t("indoor.auto", "自动跟随"))}</option>`]
        .concat(places.map(p => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)} · ${p.count}</option>`)).join("");
      if (this._selectHtml !== html) { this.select.innerHTML = gwHTML(html); this._selectHtml = html; }
      this.select.value = this.pinned;
      return places;
    }

    _node(location) {
      if (!location) return null;
      return this.index.byId.get(this.index.aliases.get(location)) || { id: location, label: location };
    }

    // The resident's own home, compiled into a floor plan (null when they are
    // not at home, or when no home design was loaded yet).
    _homePlan(homeRoom) {
      if (!homeRoom) return null;
      const payload = this.home || {};
      const design = payload.design || (payload.rooms ? payload : null);
      if (!design || !design.rooms || !Object.keys(design.rooms).length) return null;
      if (!global.GAWorldHome || !global.GAWorldHome.buildHomePlan) return null;
      const key = JSON.stringify(design.rooms);
      if (this._planKey !== key) {
        this._planKey = key;
        this._plan = global.GAWorldHome.buildHomePlan(design, { sector: design.home_node || "home" });
      }
      return this._plan ? { plan: this._plan, design } : null;
    }

    _traceHome(node, selected) {
      if (this.host.dataset.traceHome == null || !global.GAWorldHome?.buildTracePlan) return null;
      const id = JSON.stringify([node.id, selected.household || null, selected.agent_id]);
      if (this._archivePlan?.id !== id) {
        const rooms = observedRooms(this.trace, node, selected, this.index.aliases);
        const plan = global.GAWorldHome.buildTracePlan(rooms, { sector: node.id });
        this._archivePlan = { id, plan, schematic: true };
      }
      return this._archivePlan.plan?.rooms.length ? this._archivePlan : null;
    }

    draw() {
      this._labels();
      const choices = this._syncSelect();
      const selectedId = this.getSelectedAgentId();
      const agents = (this.frame && Array.isArray(this.frame.agents)) ? this.frame.agents : [];
      const selected = agents.find(a => Number(a.agent_id) === Number(selectedId)) || null;
      const homeRoom = !isTravelling(selected) && homeRoomOf(selected);
      const location = pickLocation(this.frame, selectedId, this.pinned, choices);
      const node = this._node(location);
      const building = this._node(agentLocation(selected));
      const showingResident = node && building && !isTravelling(selected) && node.id === building.id;
      const atHome = showingResident && homeRoom;
      const home = atHome && (this._homePlan(homeRoom) || (!this.host.hidden && this._traceHome(node, selected)));
      this.showingHome = !!home && !home.schematic;
      this.card.hidden = !!this.pinned && !showingResident;
      const layout = !home && node && global.GAWorldSpatial && global.GAWorldSpatial.layoutFor(node);
      const roster = (this.trace && this.trace.agents) || [];
      const name = selected?.name || roster.find(a => Number(a.id) === Number(selectedId))?.name ||
        (selectedId != null ? "#" + selectedId : "");
      this.positionEl.hidden = selectedId == null;
      this.positionEl.textContent = [name, t("indoor.position", "当前位置"), framePosition(selected, building, home?.plan),
        activityOf(selected)].filter(Boolean).join(" · ");
      let unit = "";
      let occupants = atHome ? householdAtHome(this.frame, node, selected, this.index.aliases)
        : location ? agentsAt(this.frame, location, node, this.index.aliases) : [];
      if (home) {
        this.titleEl.textContent = name + t("indoor.possessive", "的家");
        const rooms = home.plan.rooms.length;
        const label = home.schematic ? t("indoor.observed", "个有记录的房间") : t("indoor.rooms", "个房间");
        this.subEl.textContent = `${rooms} ${label} · ${occupants.length} ${t("indoor.at_home", "人在家")}`;
        if (home.schematic) this.subEl.textContent += " · " + t("indoor.schematic", "面积和家具为示意");
      } else {
        this.titleEl.textContent = location ? (node.label || location) : t("indoor.title", "室内活动");
        const flat = global.GAWorldSpatial?.flatView && !atHome
          ? global.GAWorldSpatial.flatView(occupants, selectedId)
          : { unit: "", agents: occupants };
        occupants = flat.agents;
        unit = flat.unit;
        const layoutName = layout && t("indoor.layout." + layout.type, layout.label);
        this.subEl.textContent = location ? `${layoutName ? layoutName + " · " : ""}`
          + `${flat.unit ? `${t("indoor.flat", "户")} ${flat.unit} · ` : ""}`
          + `${flat.agents.length} ${t("indoor.present", "人在场")}` :
          selected && isTravelling(selected) ? t("indoor.travelling", "选中的居民正在路上") : t("indoor.empty", "当前帧没有居民在室内");
      }
      if (node) this.titleEl.textContent = t("indoor.scene", "查看场景") + " · " + this.titleEl.textContent;
      this.controls.hidden = !node;
      if (this.host.hidden) return;
      if (!this.renderer && global.createIndoorRenderer) {
        this.renderer = global.createIndoorRenderer(this.viewport, {
          onZoom: value => {
            this.zoom = value; this.zoomEl.textContent = Math.round(value * 100) + "%";
            for (const { button, factor } of this.zoomButtons) {
              button.disabled = factor === 0.8 ? value <= 0.75 : factor === 1.25 && value >= 3;
            }
          },
          onRooms: (rooms, placements, focus) => this._showRooms(rooms, placements, focus),
        });
      }
      if (!this.renderer) { this.subEl.textContent = t("indoor.unavailable", "室内视图未加载，请刷新页面"); return; }
      const viewKey = JSON.stringify([this.run, node?.id, layout?.type, unit, home ? selectedId : null]);
      this.renderer.render(this.trace, this.frame, node, selectedId, { tree: home?.plan, occupants, viewKey });
    }

    destroy() {
      if (this.resizeObserver) this.resizeObserver.disconnect();
      if (this.renderer) this.renderer.destroy();
    }
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  const api = { activitySlot, agentsAt, occupiedLocations, buildingIndex, buildingChoices, observedRooms, roomLabel, pickLocation, placeAgents, isTravelling,
    framePosition, homeRoomOf, householdAtHome, IndoorView };
  global.IndoorView = IndoorView;
  global.GAWorldIndoor = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
