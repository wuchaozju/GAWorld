
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
/* HomePanel.render(payload, {root, t, onRoom}) displays a home profile from
 * /api/home/<id> alongside the floor plan. The host supplies the current
 * trace position in payload.now and controls which room is in focus. Omit
 * onRoom to display all room details without interactive controls.
 */
(function (global) {
  "use strict";

  // A standalone panel can run without the console's locale runtime.
  const interpolate = (text, params) => {
    if (!params) return text;
    return String(text).replace(/\{(\w+)\}/g, (match, name) =>
      params[name] == null ? match : String(params[name]));
  };
  const t = (maybeT, key, params) => {
    if (params && typeof global.__f === "function") {
      const result = global.__f(key, params);
      if (result && result !== key) return result;
      return interpolate(FALLBACKS[key] || key, params);
    }
    const out = typeof maybeT === "function" ? maybeT(key) : key;
    return interpolate(out && out !== key ? out : FALLBACKS[key] || key, params);
  };

  const FALLBACKS = {
    "home.title": "Home Mode",
    "home.subtitle": "居家模式",
    "home.card_title": "住所档案",
    "home.now": "此刻",
    "home.now_room": "在{room}",
    "home.now_activity": "在{room} · {activity}",
    "home.away": "此刻不在家",
    "home.empty": "尚无居家模式数据。运行一次仿真后，这里会显示每位居民的居家环境。",
    "home.not_in_run": "这位居民还没有家：名册里没有他/她，或他/她还没参与过运行。",
    "home.load_failed": "读取居家记录失败：{error}",
    "home.preview_note": "户型是按设定推算的，这位居民还没参与过运行。",
    "home.summary.rooms": "房间",
    "home.summary.size": "总面积",
    "home.summary.quality": "档次",
    "home.summary.observations": "近期在家帧数",
    "home.rooms_label": "房间布局",
    "home.rooms_hint": "点选房间查看详情",
    "home.furniture": "家具",
    "home.activities": "常见活动",
    "home.quality.minimal": "极简",
    "home.quality.basic": "基础",
    "home.quality.comfortable": "舒适",
    "home.quality.premium": "精装",
    "home.vibe_label": "家的整体气质",
    "home.ambiance_label": "最近记录的居家氛围",
    "home.ambiance.lighting": "光线",
    "home.ambiance.sound": "声音",
    "home.ambiance.smell": "气味",
    "home.ambiance.temperature": "体感",
    "home.ambiance.tidiness": "整洁度",
    "home.observations_title": "最近活动记录",
    "home.obs.out": "外出",
    "home.obs.unknown_room": "未知房间",
    "btn.refresh": "刷新",
  };

  const SIZE_FMT = (sqm) => (sqm ? `${sqm} m²` : "—");

  // The API returns a capped observation tail, independent of the playback
  // cursor. Older rows only carry a room, newer ones state presence explicitly.
  function observedAtHome(row) {
    return row.is_at_home ?? Boolean(row.current_room?.key || row.current_room?.name);
  }

  function el(tag, opts, ...kids) {
    const node = document.createElement(tag);
    if (opts) {
      if (opts.cls) node.className = opts.cls;
      if (opts.text != null) node.textContent = String(opts.text);
      if (opts.attrs) {
        for (const [k, v] of Object.entries(opts.attrs)) {
          if (v != null) node.setAttribute(k, String(v));
        }
      }
    }
    for (const kid of kids) {
      if (kid == null) continue;
      node.appendChild(typeof kid === "string" ? document.createTextNode(kid) : kid);
    }
    return node;
  }

  function renderHomePanel(payload, helpers = {}) {
    const root = helpers.root || document.getElementById("homeCard");
    if (!root) return;
    root.innerHTML = gwHTML("");

    // The API answers with the design itself; older payloads carry an explicit
    // `has_home` flag. Either way: do we have a home to show?
    const design = (payload && payload.design) || null;
    const rooms = (design && design.rooms) || {};
    const hasHome = payload && payload.has_home !== undefined
      ? Boolean(payload.has_home)
      : Boolean(Object.keys(rooms).length);
    root.appendChild(renderHead(payload, helpers));
    if (!hasHome) {
      root.appendChild(el("div", { cls: "home-empty", text: emptyText(payload, helpers) }));
      return;
    }

    // A flat rebuilt from the roster (the resident never ran) says so.
    if (payload && payload.source === "preview") {
      root.appendChild(el("div", { cls: "home-preview-note", text: t(helpers.t, "home.preview_note") }));
    }
    const now = renderNow(payload, helpers);
    if (now) root.appendChild(now);
    const rows = payload.recent_observations || payload.observations;
    const observations = Array.isArray(rows) ? rows.filter(row => row && typeof row === "object") : [];
    root.appendChild(renderSummary(payload, helpers, observations));
    root.appendChild(renderVibe(payload, helpers));
    root.appendChild(renderRooms(payload, helpers));
    root.appendChild(renderAmbiance(observations, helpers));
    root.appendChild(renderObservations(observations, helpers));
  }

  // Three different reasons the card can be empty, and they must not borrow
  // each other's wording:
  //   · the data never arrived — the request is still running, or nobody
  //     asked for it yet;
  //   · the resident has no home — not in the roster, or never simulated;
  //   · the endpoint failed — a fault, and the reason belongs on screen.
  function emptyText(payload, helpers) {
    const reason = (payload && payload.reason) || "";
    const error = (payload && payload.error) || "";
    if (reason === "error" || (error && reason !== "no_home_design")) {
      return t(helpers.t, "home.load_failed", { error: error || "—" });
    }
    if (reason === "no_home_design") {
      return t(helpers.t, "home.not_in_run");
    }
    return t(helpers.t, "home.empty");
  }

  // The card's own header: what this panel is, and a way to reload it.
  function renderHead(payload, helpers) {
    const head = el("div", { cls: "home-card-head" });
    head.appendChild(el("span", { cls: "home-card-title", text: [payload && payload.residentName, t(helpers.t, "home.card_title")].filter(Boolean).join(" · ") }));
    const button = el("button", {
      cls: "button small ghost",
      text: t(helpers.t, "btn.refresh"),
      attrs: { type: "button", "data-action": "refresh-home" },
    });
    head.appendChild(button);
    return head;
  }

  // Where the resident is right now — the room they are in and what they are
  // doing there (`payload.now`, filled in from the current trace frame).
  function renderNow(payload, helpers) {
    const now = payload.now;
    if (!now || !now.room) return null;
    const box = el("div", { cls: "home-now" });
    box.appendChild(el("span", { cls: "home-now-label", text: t(helpers.t, "home.now") }));
    const text = now.activity
      ? t(helpers.t, "home.now_activity", { room: now.room, activity: now.activity })
      : t(helpers.t, "home.now_room", { room: now.room });
    box.appendChild(el("span", { cls: "home-now-value", text }));
    return box;
  }

  function renderSummary(payload, helpers, observations) {
    const design = payload.design || {};
    const rooms = design.rooms || {};
    const totalSize = Object.values(rooms).reduce((acc, r) => acc + (Number(r.size_sqm) || 0), 0);
    const quality = design.ambiance_quality;
    const qualityKey = `home.quality.${quality}`;
    const cells = [
      {
        label: t(helpers.t, "home.summary.rooms"),
        value: String(Object.keys(rooms).length),
      },
      {
        label: t(helpers.t, "home.summary.size"),
        value: SIZE_FMT(totalSize),
      },
      {
        label: t(helpers.t, "home.summary.quality"),
        value: FALLBACKS[qualityKey] ? t(helpers.t, qualityKey) : quality || "—",
      },
      {
        label: t(helpers.t, "home.summary.observations"),
        value: String(observations.filter(observedAtHome).length),
      },
    ];
    const grid = el("div", { cls: "home-summary-grid" });
    cells.forEach((c) => {
      grid.appendChild(
        el("div", { cls: "home-summary-item" },
          el("div", { cls: "home-summary-label", text: c.label }),
          el("div", { cls: "home-summary-value", text: c.value }),
        ),
      );
    });
    return grid;
  }

  function renderVibe(payload, helpers) {
    const design = payload.design || {};
    if (!design.vibe) return document.createDocumentFragment();
    const box = el("div", { cls: "home-vibe" });
    box.appendChild(el("span", { cls: "home-vibe-label", text: t(helpers.t, "home.vibe_label") }));
    box.appendChild(document.createTextNode(design.vibe));
    return box;
  }

  function renderRooms(payload, helpers) {
    const design = payload.design || {};
    const rooms = design.rooms || {};
    const activities = design.at_home_activities || {};
    if (!Object.keys(rooms).length) return document.createDocumentFragment();
    const interactive = typeof helpers.onRoom === "function";
    const section = el("div", { cls: "home-layout" });
    const heading = el("div", { cls: "home-section-head" },
      el("span", { text: t(helpers.t, "home.rooms_label") }));
    if (interactive) heading.appendChild(el("span", { cls: "home-hint", text: t(helpers.t, "home.rooms_hint") }));
    section.appendChild(heading);
    const wrap = el("div", { cls: "home-rooms" });
    for (const [key, room] of Object.entries(rooms)) {
      const attrs = { "data-room": key };
      if (interactive) Object.assign(attrs, { type: "button", "aria-pressed": "false", "aria-expanded": "false" });
      const roomNode = el(interactive ? "button" : "div", { cls: "home-room", attrs });
      if (interactive) roomNode.addEventListener("click", () => helpers.onRoom(key));
      const head = el("span", { cls: "home-room-head" });
      head.appendChild(el("span", { cls: "home-room-name", text: room.name || key }));
      head.appendChild(el("span", { cls: "home-room-current", text: t(helpers.t, "home.now") }));
      if (room.size_sqm) {
        head.appendChild(el("span", { cls: "home-room-size", text: SIZE_FMT(room.size_sqm) }));
      }
      roomNode.appendChild(head);
      if (Array.isArray(room.furniture) && room.furniture.length) {
        roomNode.appendChild(
          el("span", {
            cls: "home-room-furniture",
            text: [t(helpers.t, "home.furniture"), room.furniture.join("、")].join(" · "),
          }),
        );
      }
      const acts = activities[key] || [];
      if (Array.isArray(acts) && acts.length) {
        roomNode.appendChild(el("span", {
          cls: "home-room-activities",
          text: [t(helpers.t, "home.activities"), acts.join("、")].join(" · "),
        }));
      }
      wrap.appendChild(roomNode);
    }
    section.appendChild(wrap);
    return section;
  }

  function renderAmbiance(observations, helpers) {
    const dims = [
      ["lighting", "home.ambiance.lighting"],
      ["sound", "home.ambiance.sound"],
      ["smell", "home.ambiance.smell"],
      ["temperature", "home.ambiance.temperature"],
      ["tidiness", "home.ambiance.tidiness"],
    ];
    const latest = observations.findLast(row =>
      observedAtHome(row) && dims.some(([key]) => row.ambiance?.[key]));
    if (!latest) return document.createDocumentFragment();
    const stamp = [latest.day != null ? `D${latest.day}` : "", latest.time].filter(Boolean).join(" ");
    const grid = el("div", { cls: "home-ambiance" });
    dims.forEach(([key, label]) => {
      const value = latest.ambiance[key];
      if (!value) return;
      grid.appendChild(
        el("div", { cls: "home-ambiance-item" },
          el("div", { cls: "home-ambiance-label", text: t(helpers.t, label) }),
          el("div", { cls: "home-ambiance-value", text: value }),
        ),
      );
    });
    return el("div", { cls: "home-ambiance-section" },
      el("div", { cls: "home-section-head" },
        el("span", { text: t(helpers.t, "home.ambiance_label") }),
        el("span", { cls: "home-ambiance-stamp", text: stamp })),
      grid);
  }

  function renderObservations(observations, helpers) {
    if (!observations.length) return document.createDocumentFragment();
    const wrap = el("div", { cls: "home-observations" });
    wrap.appendChild(
      el("div", { cls: "home-section-head" },
        el("div", { cls: "home-observations-title", text: t(helpers.t, "home.observations_title") }),
        el("div", {
          cls: "home-observations-count",
          text: observations.length,
        }),
      ),
    );
    const list = el("ul", { cls: "home-observations-list" });
    // Newest first — observers are more interested in recent than old.
    [...observations].reverse().forEach((obs) => {
      const isHome = observedAtHome(obs);
      const row = el("li", { cls: "home-observation-row" + (isHome ? "" : " is-out") });
      row.appendChild(el("span", { cls: "home-obs-day", text: obs.day != null ? `D${obs.day}` : "—" }));
      row.appendChild(el("span", { cls: "home-obs-time", text: obs.time || "—" }));
      const roomLabel = isHome
        ? (obs.current_room?.name || obs.current_room?.key || t(helpers.t, "home.obs.unknown_room"))
        : t(helpers.t, "home.obs.out");
      row.appendChild(el("span", { cls: "home-obs-room", text: roomLabel }));
      list.appendChild(row);
    });
    wrap.appendChild(list);
    return wrap;
  }

  // The current room follows the trace. The focused room follows the viewer.
  // Compare literal keys so a room name never becomes part of a CSS selector.
  function highlightCurrentRoom(root, currentRoomKey) {
    root?.querySelectorAll(".home-room[data-room]").forEach(room => {
      const current = room.getAttribute("data-room") === currentRoomKey;
      room.classList.toggle("is-current", current);
      room.setAttribute("aria-current", current ? "location" : "false");
    });
  }

  function highlightFocusedRoom(root, key) {
    root?.querySelectorAll(".home-room[data-room]").forEach(room => {
      const focused = room.getAttribute("data-room") === key;
      room.classList.toggle("is-focused", focused);
      if (room.hasAttribute("aria-pressed")) {
        room.setAttribute("aria-pressed", String(focused));
        room.setAttribute("aria-expanded", String(focused));
      }
    });
  }

  global.HomePanel = {
    render: renderHomePanel,
    highlightCurrentRoom,
    highlightFocusedRoom,
  };
})(typeof window !== "undefined" ? window : globalThis);
