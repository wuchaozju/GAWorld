
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
/* Shared terrain-map renderer for GAWorld front-ends.
 *
 * One renderer, used by the Dashboard (控制台) map panel, the City tab
 * preview, and the Simulation replay (仿真回放) tab. Layers a real
 * vector basemap (Mapbox when a token is provided, MapLibre + the public
 * OpenFreeMap demo otherwise) with an HTML overlay for the trace-time
 * dynamic layer (agent avatars, movement trails, home ring, name pills).
 *
 *   const view = new CityMapView(canvas, { getSelectedAgentId: () => id });
 *   view.setTrace(trace);
 *   view.render(framesUpTo);   // framesUpTo = frames[0..current]; [] = base only
 *
 * Same external API as the legacy Canvas renderer so callers stay
 * untouched. Exposes window.CityMapView (no build step / modules).
 */
(function (global) {
  "use strict";

  // The map is rendered on pages that ship a locale (console) and on pages
  // that do not (terminal, standalone). ``__`` takes a fallback so the
  // second kind still reads as prose instead of a raw key.
  const t = (key, fallback) => (typeof global.__ === "function" ? global.__(key, fallback) : (fallback || key));

  const MAPBOX_DEFAULT_STYLE = "mapbox://styles/mapbox/dark-v11";
  const MAPBOX_LIGHT_STYLE = "mapbox://styles/mapbox/light-v11";
  const MAPLIBRE_DARK_STYLE = "https://tiles.openfreemap.org/styles/positron";
  const MAPLIBRE_LIGHT_STYLE = "https://tiles.openfreemap.org/styles/liberty";

  const CDN = {
    mapbox: "https://api.mapbox.com/mapbox-gl-js/v3.7.0/mapbox-gl.js",
    mapboxCss: "https://api.mapbox.com/mapbox-gl-js/v3.7.0/mapbox-gl.css",
    maplibre: "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js",
    maplibreCss: "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css",
  };

  const ROAD_TYPE_COLOR = {
    arterial: "#ffd166", collector: "#9bd1ff", road: "#9bd1ff",
    local: "#7a8aa0", bridge: "#ff9b6a",
  };
  const ROAD_TYPE_WIDTH = {
    arterial: 3.4, collector: 2.4, road: 2.0, local: 1.2, bridge: 2.6,
  };
  const agentColors = ["#13795b", "#b73e3e", "#385866", "#d6a81e", "#6e5f97", "#1f8a9b", "#8a5b30"];

  /* ---- resident colour semantics --------------------------------------
   * Residents used to be coloured by ``agent_id % palette`` — a repeating
   * arbitrary ramp, so a colour on the map stood for nothing and no legend
   * could honestly name it. A resident now carries a readable *state* and
   * the colour says that state; the per-resident palette survives as a
   * second mode for "follow one person's trail".
   *
   * States, in the order the classifier tests them:
   *   transit — walking / riding / driving right now
   *   home    — standing in their own flat
   *   work    — standing at their workplace
   *   out     — anywhere else (school, shops, a friend's place, a park)
   */
  const AGENT_STATES = [
    { key: "transit", color: "#e0913c", labelKey: "map.state.transit", fallback: "在途" },
    { key: "home", color: "#2f9e6e", labelKey: "map.state.home", fallback: "居家" },
    { key: "work", color: "#3d82d6", labelKey: "map.state.work", fallback: "在岗" },
    { key: "out", color: "#8e9aab", labelKey: "map.state.out", fallback: "外出" },
  ];
  const AGENT_STATE_COLOR = {};
  AGENT_STATES.forEach((s) => { AGENT_STATE_COLOR[s.key] = s.color; });
  const AGENT_STATE_ORDER = AGENT_STATES.map((s) => s.key);

  /* ---- road legend ----------------------------------------------------- */
  const ROAD_LEGEND = [
    { key: "arterial", labelKey: "map.legend.road_arterial", fallback: "主干道" },
    { key: "collector", labelKey: "map.legend.road_collector", fallback: "次干道" },
    { key: "local", labelKey: "map.legend.road_local", fallback: "支路" },
    { key: "bridge", labelKey: "map.legend.road_bridge", fallback: "桥梁" },
  ];

  /** Classify one frame's agent record into a colourable state. */
  function agentStateOf(agent) {
    const a = agent || {};
    const travel = a.travel || {};
    const status = String(travel.status || "").toLowerCase();
    if (/transit|departed|moving|commuting/.test(status)) return "transit";
    const progress = Number(travel.progress != null ? travel.progress : a.travel_progress);
    const route = Array.isArray(travel.route) ? travel.route : [];
    if (!status && route.length >= 2 && Number.isFinite(progress) && progress > 0 && progress < 1) {
      return "transit";
    }
    const current = String(a.resolved_location || a.location || "").trim();
    const home = String(a.home || "").trim();
    if (home && current === home) return "home";
    const work = String(a.workplace || "").trim();
    if (work && current === work) return "work";
    return "out";
  }

  /** The per-resident identity colour (unchanged from the old palette). */
  function agentIdentityColor(agentId) {
    const id = Math.abs(Number(agentId || 0));
    return agentColors[id % agentColors.length];
  }

  /** The localized word for a resident's state ("在途" / "居家" / …). */
  function stateLabelOf(agent) {
    const key = agentStateOf(agent);
    const found = AGENT_STATES.find((s) => s.key === key) || AGENT_STATES[AGENT_STATES.length - 1];
    return t(found.labelKey, found.fallback);
  }

  /* ---- legend rows (pure, so they can be tested without a DOM) -------- */
  function legendStateRows(counts) {
    return AGENT_STATES.map((s) => (
      `<div class="cmv-legend-row">`
      + `<span class="cmv-swatch" style="background:${s.color}"></span>`
      + `<span class="cmv-legend-name">${escapeHtml(t(s.labelKey, s.fallback))}</span>`
      + `<span class="cmv-legend-count">${(counts && counts[s.key]) || 0}</span></div>`
    )).join("");
  }

  function legendResidentRows(residents, hiddenCount) {
    const rows = residents.map((r) => {
      const id = Number(r.id);
      const name = String(r.name || "#" + id).replace(/[<>&]/g, "");
      return `<button type="button" class="cmv-legend-row cmv-legend-resident" data-legend="resident" data-agent="${id}">`
        + `<span class="cmv-swatch" style="background:${agentIdentityColor(id)}"></span>`
        + `<span class="cmv-legend-name">${escapeHtml(name)}</span>`
        + `<span class="cmv-swatch cmv-swatch-mini" data-state-dot="${id}" style="background:transparent"></span></button>`;
    });
    if (hiddenCount > 0) {
      rows.push(`<div class="cmv-legend-note">${escapeHtml(t("map.legend.more", "还有 {n} 位居民")
        .replace("{n}", String(hiddenCount)))}</div>`);
    }
    return rows.join("");
  }

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      if (document.querySelector(`script[src="${src}"]`)) return resolve();
      const s = document.createElement("script");
      s.src = gwURL(src); s.async = true;
      s.onload = () => resolve();
      s.onerror = () => reject(new Error("failed to load " + src));
      document.head.appendChild(s);
    });
  }
  function loadCss(href) {
    return new Promise((resolve) => {
      if (document.querySelector(`link[href="${href}"]`)) return resolve();
      const link = document.createElement("link");
      link.rel = "stylesheet"; link.href = gwURL(href); link.onload = () => resolve();
      document.head.appendChild(link);
    });
  }
  async function ensureMapLibre() {
    if (global.maplibregl) return global.maplibregl;
    await loadCss(CDN.maplibreCss);
    await loadScript(CDN.maplibre);
    return global.maplibregl;
  }
  async function ensureMapbox() {
    if (global.mapboxgl) return global.mapboxgl;
    await loadCss(CDN.mapboxCss);
    await loadScript(CDN.mapbox);
    return global.mapboxgl;
  }

  /* ============================================================
   * Helpers
   * ============================================================ */
  function num(v, fallback) {
    return (typeof v === "number" && Number.isFinite(v)) ? v : fallback;
  }
  function nodeLngLat(node) {
    if (!node) return null;
    if (typeof node.lng === "number" && typeof node.lat === "number") {
      return [node.lng, node.lat];
    }
    return null;
  }
  // Project (lng, lat) → screen (x, y) inside a container at the current
  // zoom. Returns null when the basemap is not yet ready.
  function projectToScreen(map, lng, lat) {
    if (!map) return null;
    try {
      const p = map.project([lng, lat]);
      return [p.x, p.y];
    } catch (e) { return null; }
  }
  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function getNodeByName(nodesByName, name) {
    if (!name) return null;
    return nodesByName.get(String(name)) || nodesByName.get(String(name).trim()) || null;
  }

  /* ---- legend stylesheet (injected once per page) --------------------- */
  const LEGEND_CSS = `
.cmv-legend{position:absolute;left:12px;bottom:12px;z-index:7;width:208px;box-sizing:border-box;
  background:rgba(14,18,25,.9);border:1px solid rgba(255,255,255,.14);border-radius:10px;
  padding:7px 9px 8px;color:#e7ecf3;
  font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;
  font-size:11px;line-height:1.5;box-shadow:0 8px 24px rgba(0,0,0,.42);}
.cmv-legend-head{display:flex;align-items:center;justify-content:space-between;width:100%;
  background:none;border:0;color:#e7ecf3;font-family:inherit;font-size:11px;font-weight:600;
  line-height:1.4;cursor:pointer;padding:0 0 5px;}
.cmv-legend-caret{opacity:.6;}
.cmv-legend-title{flex:1;text-align:left;}
.cmv-legend-sub{margin:7px 0 3px;font-size:10px;letter-spacing:.6px;text-transform:uppercase;color:#9aa7b8;}
.cmv-legend-live{margin-top:4px;}
.cmv-legend-row{display:flex;align-items:center;gap:6px;width:100%;background:none;border:0;
  color:#e7ecf3;text-align:left;font-family:inherit;font-size:11px;line-height:1.5;padding:1px 0;cursor:default;}
.cmv-legend-resident{cursor:pointer;}
.cmv-legend-resident:hover{color:#fff;}
.cmv-legend-name{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.cmv-legend-count{color:#9aa7b8;font-variant-numeric:tabular-nums;}
.cmv-legend-modes{display:flex;gap:5px;}
.cmv-legend-toggle{flex:1;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.14);
  border-radius:6px;padding:3px 6px;color:#cbd4e0;font-family:inherit;font-size:11px;line-height:1.3;cursor:pointer;}
.cmv-legend-toggle:hover{border-color:rgba(110,168,254,.6);}
.cmv-legend-toggle.is-on{background:rgba(110,168,254,.22);border-color:rgba(110,168,254,.55);color:#fff;}
.cmv-swatch{width:10px;height:10px;border-radius:3px;flex:none;box-shadow:0 0 0 1px rgba(0,0,0,.35);}
.cmv-swatch-mini{width:7px;height:7px;border-radius:50%;}
.cmv-swatch-line{width:16px;height:3px;border-radius:2px;}
.cmv-legend-note{color:#9aa7b8;font-size:10px;margin-top:2px;}
`;
  function ensureLegendStyles() {
    if (typeof document === "undefined") return;
    if (document.getElementById("cmv-legend-styles")) return;
    const style = document.createElement("style");
    style.id = "cmv-legend-styles";
    style.textContent = LEGEND_CSS;
    document.head.appendChild(style);
  }

  /* ============================================================
   * Main class
   * ============================================================ */
  class CityMapView {
    constructor(canvas, opts) {
      opts = opts || {};
      this.canvas = canvas;
      // Backwards-compatible: callers do `new CityMapView(canvas, ...)`
      // expecting canvas to be the host. We replace it in-place with a
      // div container that holds the basemap + overlay.
      this._buildHost();
      this._buildLegend();
      // Public, mutable knobs (legacy callers may set avatarBase after).
      this.avatarBase = opts.avatarBase || "/output/visualization/";
      this.getSelectedAgentId = opts.getSelectedAgentId || (() => null);
      this.getSelectedAgentHome = opts.getSelectedAgentHome || (() => null);
      this.emptyText = opts.emptyText || (() => t("map.waiting_data"));
      this.trailFrames = opts.trailFrames || 96;
      this.showThoughts = opts.showThoughts !== false;
      this.onSelectAgent = opts.onSelectAgent || null;
      // Colour mode: "state" (colour = what the resident is doing, the
      // default) or "agent" (colour = who they are). Trail scope: "all" or
      // "selected" (only the picked resident's trail).
      this.colorMode = opts.colorMode === "agent" ? "agent" : "state";
      this.trailScope = opts.trailScope === "selected" ? "selected" : "all";
      this.token = this._resolveToken();
      this.theme = "dark";
      this.engine = null;
      this.map = null;
      this.trace = null;
      this.framesUpTo = [];
      this.layersInstalled = false;
      this.nodesByName = new Map();
      this.avatarCache = new Map();
      this._empty = true;
      this._setupInteractions();
      this._initMap();
    }

    _resolveToken() {
      // Look for ?token=pk.xxx in URL (added when users paste a token into
      // the dashboard's settings) or in localStorage (set by the mapbox
      // compare page). Either source works.
      const params = new URLSearchParams(location.search);
      const fromUrl = params.get("token");
      if (fromUrl) return fromUrl;
      try { return localStorage.getItem("gaworld.mapboxToken") || ""; }
      catch (e) { return ""; }
    }

    _buildHost() {
      const canvas = this.canvas;
      const host = document.createElement("div");
      host.className = "cmv-host";
      // The legacy renderer relied on the caller's #mapCanvas CSS
      // (width:100%; aspect-ratio:16/10) to size the slot. Carry those
      // visual properties over to host so the panel still grows to the
      // same rectangle as before — otherwise the flex parent collapses the
      // slot to header-only height.
      const ccs = getComputedStyle(canvas);
      const propsToCopy = ["display", "width", "height", "aspectRatio", "border",
                            "borderRadius", "boxSizing"];
      const baseStyle = propsToCopy
        .filter((p) => ccs[p] && ccs[p] !== "none" && ccs[p] !== "auto" && ccs[p] !== "")
        .map((p) => p + ":" + ccs[p])
        .join(";");
      host.style.cssText = [
        baseStyle,
        "position:relative",        // host itself is a normal block
        "overflow:hidden",          // clip the absolute Mapbox + overlay
        "background:#0c1118",
        // Default to a 16:10 box when the caller didn't pin a height: some
        // pages (e.g. the city tab) wrap canvas in a `.city-map-wrap` that
        // relies on the canvas's intrinsic aspect-ratio to size itself;
        // without this host collapses to zero height. The dashboard tab
        // already pins aspect-ratio via #mapCanvas so this is additive.
        "aspect-ratio:16/10",
      ].join(";").replace(/^;/, "");

      // Make the immediate parent a positioned, clipped container so any
      // absolute children of host stay inside its box. Callers frequently
      // leave the canvas wrapper as position:static — that let the old
      // absolute host escape its slot and cover the whole page.
      const parent = canvas.parentNode;
      if (parent) {
        const pcs = getComputedStyle(parent);
        if (pcs.position === "static") parent.style.position = "relative";
        if (pcs.overflow === "visible") parent.style.overflow = "hidden";
      }

      // Mapbox container
      const mapEl = document.createElement("div");
      mapEl.className = "cmv-map";
      mapEl.style.cssText = "position:absolute;inset:0;";
      host.appendChild(mapEl);
      // Overlay layer (HTML agents / trails / pills / home ring)
      const overlay = document.createElement("div");
      overlay.className = "cmv-overlay";
      overlay.style.cssText = [
        "position:absolute", "inset:0", "pointer-events:none",
        "z-index:5",
      ].join(";");
      host.appendChild(overlay);
      // Empty-state placeholder (shown until a trace arrives)
      const emptyEl = document.createElement("div");
      emptyEl.className = "cmv-empty";
      emptyEl.style.cssText = [
        "position:absolute", "left:24px", "top:24px", "color:#cfd8cf",
        "font:600 14px -apple-system,PingFang SC,sans-serif",
        "background:rgba(20,25,33,.78)", "padding:6px 12px", "border-radius:8px",
        "border:1px solid rgba(255,255,255,.08)",
      ].join(";");
      host.appendChild(emptyEl);
      // Insert host where canvas used to be.
      if (parent) {
        parent.replaceChild(host, canvas);
        this.host = host;
        this.overlay = overlay;
        this.mapEl = mapEl;
        this.emptyEl = emptyEl;
        this.canvas = mapEl;
      }
    }

    /* ---- public API (legacy-compatible) ------------------------------ */
    setTrace(trace) { this.trace = trace; this._refreshLayers(); }
    get selectedAgentId() { return this.getSelectedAgentId(); }
    /** "state" — colour says what the resident is doing; "agent" — colour says who they are. */
    setColorMode(mode) {
      this.colorMode = mode === "agent" ? "agent" : "state";
      this._drawOverlay();
    }
    /** "all" — every resident's trail; "selected" — only the picked resident. */
    setTrailScope(scope) {
      this.trailScope = scope === "selected" ? "selected" : "all";
      this._drawOverlay();
    }
    /** The colour this resident is drawn in, under the active colour mode. */
    agentColor(agent) {
      if (this.colorMode === "agent") return agentIdentityColor(agent && agent.agent_id);
      return AGENT_STATE_COLOR[agentStateOf(agent)] || AGENT_STATE_COLOR.out;
    }
    render(framesUpTo) {
      this.framesUpTo = framesUpTo || [];
      this._empty = false;
      this.emptyEl.style.display = "none";
      this._drawOverlay();
    }
    rerender() { this._drawOverlay(); }
    renderEmpty(text) {
      this._empty = true;
      const fallback = typeof this.emptyText === "function" ? this.emptyText() : this.emptyText;
      this.emptyEl.textContent = text || fallback || "";
      this.emptyEl.style.display = "block";
      this.overlay.innerHTML = gwHTML("");
      this._updateLegend(null);
    }
    hasMap() {
      const m = this.trace && this.trace.map;
      return !!(m && Array.isArray(m.nodes) && m.nodes.length);
    }
    zoomAt(cx, cy, factor) {
      // Mapbox's scroll-zoom handles wheel; this is for the + / - buttons.
      if (!this.map) return;
      try { this.map.zoomTo(this.map.getZoom() * (factor > 1 ? 1.25 : 1 / 1.25), { around: [cx, cy] }); }
      catch (e) { /* ignore — map not ready */ }
    }
    resetView() {
      if (!this.map || !this.hasMap()) return;
      const nodes = this.trace.map.nodes.filter(nodeLngLat);
      if (!nodes.length) return;
      let minLng = Infinity, minLat = Infinity, maxLng = -Infinity, maxLat = -Infinity;
      for (const n of nodes) {
        if (n.lng < minLng) minLng = n.lng;
        if (n.lat < minLat) minLat = n.lat;
        if (n.lng > maxLng) maxLng = n.lng;
        if (n.lat > maxLat) maxLat = n.lat;
      }
      this.map.fitBounds([[minLng - 0.01, minLat - 0.01], [maxLng + 0.01, maxLat + 0.01]],
                         { padding: 60, duration: 600 });
    }

    /* ---- interactions ------------------------------------------------ */
    _setupInteractions() {
      // Mapbox has wheel-zoom + drag-pan + dblclick-zoom-in built in. We
      // add a small + / − / reset cluster to match the legacy renderer's
      // controls. The legacy renderer's resetView dblclick is replaced by
      // Mapbox's own dblclick-zoom-in; we wire resetView to a button.
      this._buildControls();
      if (this.onSelectAgent && this.host) {
        const select = event => {
          const target = event.target.closest('[data-map-agent]');
          if (!target) return;
          event.preventDefault(); event.stopPropagation();
          this.onSelectAgent(Number(target.dataset.mapAgent));
        };
        this.host.addEventListener('click', select);
        this.host.addEventListener('keydown', event => {
          if (event.key === 'Enter' || event.key === ' ') select(event);
        });
      }
    }
    _buildControls() {
      const parent = this.host ? this.host.parentElement : null;
      if (!parent) return;
      if (parent.querySelector(".cmv-zoom")) return;
      const wrap = document.createElement("div");
      wrap.className = "cmv-zoom";
      wrap.style.cssText = "position:absolute;right:16px;bottom:18px;display:flex;flex-direction:column;gap:6px;z-index:6;";
      const mk = (label, title, fn) => {
        const b = document.createElement("button");
        b.type = "button"; b.textContent = label; b.title = title;
        b.style.cssText = "width:36px;height:36px;border-radius:9px;border:1px solid rgba(0,0,0,0.14);" +
          "background:rgba(255,255,255,0.94);color:#20321f;font-size:19px;line-height:1;cursor:pointer;" +
          "box-shadow:0 1px 5px rgba(0,0,0,0.18);";
        b.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); fn(); });
        return b;
      };
      wrap.appendChild(mk("+", t("map.zoom_in", "放大"), () => {
        if (!this.map) return;
        this.map.zoomTo(this.map.getZoom() * 1.25, { duration: 200 });
      }));
      wrap.appendChild(mk("−", t("map.zoom_out", "缩小"), () => {
        if (!this.map) return;
        this.map.zoomTo(this.map.getZoom() / 1.25, { duration: 200 });
      }));
      wrap.appendChild(mk("↻", t("map.reset_view", "复位"), () => this.resetView()));
      parent.appendChild(wrap);
    }

    /* ---- legend --------------------------------------------------------
     * A coloured map leaves one question open — "what does this colour
     * mean?". The legend answers it, and it is built by the renderer so
     * every surface that shows the map (console panel, replay tab, city
     * preview, results workbench) reads the same colours the same way.
     *
     * The skeleton is built once and only the *live* part is rewritten per
     * frame. A legend that re-renders wholesale would swallow the click on
     * a button that was pressed as the frame changed — and the map replays
     * every few hundred milliseconds.
     */
    _buildLegend() {
      if (this.legendEl || !this.host) return;
      ensureLegendStyles();
      const box = document.createElement("div");
      box.className = "cmv-legend";
      const head = document.createElement("button");
      head.type = "button";
      head.className = "cmv-legend-head";
      head.setAttribute("data-legend", "collapse");
      const headTitle = document.createElement("span");
      headTitle.className = "cmv-legend-title";
      const caret = document.createElement("span");
      caret.className = "cmv-legend-caret";
      caret.textContent = "▾";
      head.appendChild(headTitle);
      head.appendChild(caret);
      const body = document.createElement("div");
      body.className = "cmv-legend-body";
      body.innerHTML = gwHTML([
        `<div class="cmv-legend-sub" data-legend-sub="color"></div>`,
        `<div class="cmv-legend-modes">`,
        `<button type="button" class="cmv-legend-toggle" data-legend="mode-state"></button>`,
        `<button type="button" class="cmv-legend-toggle" data-legend="mode-agent"></button>`,
        `</div>`,
        `<div class="cmv-legend-live" data-legend-live></div>`,
        `<div class="cmv-legend-sub" data-legend-sub="trail"></div>`,
        `<div class="cmv-legend-modes">`,
        `<button type="button" class="cmv-legend-toggle" data-legend="scope-all"></button>`,
        `<button type="button" class="cmv-legend-toggle" data-legend="scope-selected"></button>`,
        `</div>`,
        `<div class="cmv-legend-sub" data-legend-sub="roads"></div>`,
        `<div class="cmv-legend-roads" data-legend-roads></div>`,
      ].join(""));
      box.appendChild(head);
      box.appendChild(body);
      box.addEventListener("click", (ev) => {
        const btn = ev.target && ev.target.closest ? ev.target.closest("[data-legend]") : null;
        if (!btn) return;
        ev.preventDefault(); ev.stopPropagation();
        const action = btn.getAttribute("data-legend");
        if (action === "collapse") {
          const open = body.style.display !== "none";
          body.style.display = open ? "none" : "";
          const caret = head.querySelector(".cmv-legend-caret");
          if (caret) caret.textContent = open ? "▸" : "▾";
          return;
        }
        if (action === "mode-state") this.setColorMode("state");
        else if (action === "mode-agent") this.setColorMode("agent");
        else if (action === "scope-all") this.setTrailScope("all");
        else if (action === "scope-selected") this.setTrailScope("selected");
        else if (action === "resident") {
          const id = Number(btn.getAttribute("data-agent"));
          if (this.onSelectAgent) this.onSelectAgent(id);
        }
      });
      this.host.appendChild(box);
      this.legendEl = box;
      this.legendHead = head;
      this.legendBody = body;
      this.legendLive = body.querySelector("[data-legend-live]");
      this.legendRoads = body.querySelector("[data-legend-roads]");
      this.legendTitle = headTitle;
      this.legendSignature = "";
    }

    /** Which residents' trails are drawn, and in which order (selected last). */
    _visibleTrails(trailByAgent, selectedId) {
      return [...trailByAgent.entries()]
        .filter(([agentId]) => this.trailScope !== "selected" || agentId === selectedId)
        .sort((a, b) => (a[0] === selectedId ? 1 : 0) - (b[0] === selectedId ? 1 : 0));
    }

    _legendLabel(selector, text) {
      const el = this.legendBody.querySelector(selector);
      if (el && el.textContent !== text) el.textContent = text;
    }

    _legendToggleState(action, label, on) {
      const btn = this.legendBody.querySelector(`[data-legend="${action}"]`);
      if (!btn) return;
      if (btn.textContent !== label) btn.textContent = label;
      btn.classList.toggle("is-on", !!on);
    }

    _updateLegend(frame) {
      if (!this.legendBody) return;
      const agents = (frame && frame.agents) || [];
      const counts = {};
      AGENT_STATE_ORDER.forEach((k) => { counts[k] = 0; });
      agents.forEach((a) => { const s = agentStateOf(a); counts[s] = (counts[s] || 0) + 1; });

      const title = t("map.legend.title", "图例");
      if (this.legendTitle && this.legendTitle.textContent !== title) this.legendTitle.textContent = title;
      this._legendLabel('[data-legend-sub="color"]', t("map.legend.color", "着色"));
      this._legendLabel('[data-legend-sub="trail"]', t("map.legend.trail", "轨迹"));
      this._legendLabel('[data-legend-sub="roads"]', t("map.legend.roads", "道路"));
      this._legendToggleState("mode-state", t("map.legend.by_state", "按状态"), this.colorMode === "state");
      this._legendToggleState("mode-agent", t("map.legend.by_agent", "按居民"), this.colorMode === "agent");
      this._legendToggleState("scope-all", t("map.legend.trail_all", "全部"), this.trailScope === "all");
      this._legendToggleState("scope-selected", t("map.legend.trail_selected", "仅选中"), this.trailScope === "selected");

      // Roads never change: write them once.
      if (!this.legendRoadsDone) {
        this.legendRoadsDone = true;
        this.legendRoads.innerHTML = gwHTML(ROAD_LEGEND.map((r) => (
          `<div class="cmv-legend-row">`
          + `<span class="cmv-swatch cmv-swatch-line" style="background:${ROAD_TYPE_COLOR[r.key] || "#9aa3b2"}"></span>`
          + `<span class="cmv-legend-name">${escapeHtml(t(r.labelKey, r.fallback))}</span></div>`
        )).join(""));
      }

      if (this.colorMode === "state") {
        // Plain rows, no buttons — safe to rewrite on every frame.
        const rows = legendStateRows(counts);
        if (rows !== this.legendSignature) {
          this.legendSignature = rows;
          this.legendLive.innerHTML = gwHTML(rows);
        }
        return;
      }

      // Identity mode: the colour *is* the resident — list them, and keep a
      // small state dot beside each name so the two encodings never fight.
      const roster = (this.trace && Array.isArray(this.trace.agents)) ? this.trace.agents : [];
      const shown = roster.slice(0, 60);
      const signature = `agent:${shown.map((r) => r.id).join(",")}`;
      if (signature !== this.legendSignature) {
        this.legendSignature = signature;
        this.legendLive.innerHTML = gwHTML(legendResidentRows(shown, roster.length - shown.length));
      }
      // Refresh the state dots in place — the resident rows must not be
      // replaced while the reader is reaching for one.
      agents.forEach((a) => {
        const dot = this.legendLive.querySelector(`[data-state-dot="${Number(a.agent_id)}"]`);
        if (dot) dot.style.background = AGENT_STATE_COLOR[agentStateOf(a)];
      });
    }

    /* ---- map engine bootstrap --------------------------------------- */
    async _initMap() {
      try {
        let map, kind;
        // No fixed center here: we don't yet know where the trace is from,
        // and a hardcoded Hangzhou center meant Chicago / London / Wuzhen
        // traces would all open with the basemap framed on the wrong city.
        // ``_refreshLayers`` calls ``fitBounds`` once the trace arrives,
        // so we let the basemap pick its own default until then.
        if (this.token) {
          const mapboxgl = await ensureMapbox();
          mapboxgl.accessToken = this.token;
          const styleUrl = this.theme === "light" ? MAPBOX_LIGHT_STYLE : MAPBOX_DEFAULT_STYLE;
          map = new mapboxgl.Map({
            container: this.mapEl, style: styleUrl,
            center: [0, 20], zoom: 1.6,
            attributionControl: true,
          });
          kind = "mapbox";
        } else {
          const maplibregl = await ensureMapLibre();
          const styleUrl = this.theme === "light" ? MAPLIBRE_LIGHT_STYLE : MAPLIBRE_DARK_STYLE;
          map = new maplibregl.Map({
            container: this.mapEl, style: styleUrl,
            center: [0, 20], zoom: 1.6,
            attributionControl: true,
          });
          kind = "maplibre";
        }
        this.map = map; this.engine = kind;
        map.on("load", () => this._refreshLayers());
        map.on("move", () => this._drawOverlay());
      } catch (err) {
        // If Mapbox/MapLibre fails to load (offline, CSP, etc.), show a
        // friendly message instead of leaving the container empty.
        this.emptyEl.style.display = "block";
        this.emptyEl.textContent = "底图加载失败：" + (err.message || err);
      }
    }

    /* ---- basemap layers --------------------------------------------- */
    _refreshLayers() {
      if (!this.map || !this.map.isStyleLoaded()) {
        // try again after style is
        if (this.map) this.map.once("load", () => this._refreshLayers());
        return;
      }
      // Remove any prior gaworld-* sources we own, then reinstall.
      const style = this.map.getStyle();
      const existing = (style.layers || []).filter((l) => l.id.startsWith("cmv-"));
      existing.forEach((l) => { try { this.map.removeLayer(l.id); } catch (e) {} });
      for (const id of ["cmv-edges", "cmv-metro", "cmv-river", "cmv-nodes"]) {
        try { if (this.map.getLayer(id)) this.map.removeLayer(id); } catch (e) {}
        try { if (this.map.getSource(id)) this.map.removeSource(id); } catch (e) {}
      }
      const m = (this.trace || {}).map || {};
      const nodesArr = Array.isArray(m.nodes) ? m.nodes.filter(nodeLngLat) : [];
      this.nodesByName = new Map();
      for (const n of m.nodes || []) {
        const key = n.label || n.id || "";
        if (key) this.nodesByName.set(String(key), n);
      }
      // Sources
      this.map.addSource("cmv-edges", {
        type: "geojson",
        data: this._buildEdgesFC(m),
      });
      this.map.addSource("cmv-metro", {
        type: "geojson",
        data: this._buildMetroFC(m),
      });
      this.map.addSource("cmv-river", {
        type: "geojson",
        data: this._buildRiverFC(m),
      });
      this.map.addSource("cmv-nodes", {
        type: "geojson",
        data: this._buildNodesFC(m),
      });
      // River
      this.map.addLayer({
        id: "cmv-river", type: "line", source: "cmv-river",
        paint: {
          "line-color": "#5fb1e8", "line-width": 4, "line-opacity": 0.85, "line-blur": 0.6,
        },
      });
      // Edges
      this.map.addLayer({
        id: "cmv-edges", type: "line", source: "cmv-edges",
        paint: {
          "line-color": ["get", "color"],
          "line-width": ["interpolate", ["linear"], ["zoom"], 11, ["*", ["get", "width"], 0.5],
                         14, ["get", "width"], 17, ["*", ["get", "width"], 1.6]],
          "line-opacity": ["case", ["==", ["get", "roadType"], "local"], 0.55, 0.85],
        },
      });
      // Metro (glow + line)
      this.map.addLayer({
        id: "cmv-metro-glow", type: "line", source: "cmv-metro",
        paint: { "line-color": ["get", "color"], "line-width": 10, "line-opacity": 0.18, "line-blur": 5 },
      });
      this.map.addLayer({
        id: "cmv-metro", type: "line", source: "cmv-metro",
        paint: {
          "line-color": ["get", "color"], "line-width": 3, "line-opacity": 0.95,
          "line-dasharray": [0.5, 1.4],
        },
      });
      // Nodes
      this.map.addLayer({
        id: "cmv-nodes", type: "circle", source: "cmv-nodes",
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 12, 3, 16, 6],
          "circle-color": ["coalesce", ["get", "color"], "#9aa3b2"],
          "circle-stroke-color": "#0c1118", "circle-stroke-width": 1, "circle-opacity": 0.85,
        },
      });
      this.layersInstalled = true;
      // Frame the map on the current trace's bounds every time, not just
      // on first install: a user switching between cities in the console
      // city panel expects the basemap to follow. The ``isStyleLoaded``
      // guard above means we only run this after the basemap is ready,
      // which is the only timing constraint here. ``duration: 0`` makes
      // the snap feel instant when the user picks a city.
      if (nodesArr.length) {
        let minLng = Infinity, minLat = Infinity, maxLng = -Infinity, maxLat = -Infinity;
        for (const n of nodesArr) {
          if (n.lng < minLng) minLng = n.lng; if (n.lat < minLat) minLat = n.lat;
          if (n.lng > maxLng) maxLng = n.lng; if (n.lat > maxLat) maxLat = n.lat;
        }
        this.map.fitBounds([[minLng - 0.01, minLat - 0.01], [maxLng + 0.01, maxLat + 0.01]],
                           { padding: 50, duration: 0 });
      }
      this._drawOverlay();
    }
    _buildEdgesFC(m) {
      const features = [];
      const nodesById = {};
      for (const n of (m.nodes || [])) nodesById[n.id] = n;
      for (const e of (m.edges || [])) {
        const a = nodesById[e.source || e.from || e.a];
        const b = nodesById[e.target || e.to || e.b];
        if (!a || !b) continue;
        if (!nodeLngLat(a) || !nodeLngLat(b)) continue;
        const t = (e.road_type || e.type || "local");
        // A bridge keeps its own colour even though it also has a road type,
        // otherwise the "bridge" entry in the legend would name nothing.
        const kind = e.bridge ? "bridge" : t;
        features.push({
          type: "Feature",
          geometry: { type: "LineString", coordinates: [[a.lng, a.lat], [b.lng, b.lat]] },
          properties: { roadType: kind, color: ROAD_TYPE_COLOR[kind] || ROAD_TYPE_COLOR.local,
                        width: ROAD_TYPE_WIDTH[kind] || 1.2 },
        });
      }
      return { type: "FeatureCollection", features };
    }
    _buildMetroFC(m) {
      const features = [];
      const nodesByName = {};
      for (const n of (m.nodes || [])) if (n.label || n.id) nodesByName[n.label || n.id] = n;
      for (const line of (m.metro_lines || [])) {
        const coords = (line.stops || [])
          .map((name) => nodesByName[name]).filter(Boolean).filter(nodeLngLat)
          .map((n) => [n.lng, n.lat]);
        if (coords.length < 2) continue;
        features.push({
          type: "Feature",
          geometry: { type: "LineString", coordinates: coords },
          properties: { color: line.color || "#8f5bd8" },
        });
      }
      return { type: "FeatureCollection", features };
    }
    _buildRiverFC(m) {
      const r = m.river;
      if (!r || !r.path || r.path.length < 2) return { type: "FeatureCollection", features: [] };
      return {
        type: "FeatureCollection",
        features: [{
          type: "Feature",
          geometry: { type: "LineString", coordinates: r.path.map(([lng, lat]) => [lng, lat]) },
          properties: { name: r.name || "" },
        }],
      };
    }
    _buildNodesFC(m) {
      const features = [];
      const styleByCat = (m.category_style) || {};
      for (const n of (m.nodes || [])) {
        if (!nodeLngLat(n)) continue;
        const cat = n.category || "mixed";
        const style = styleByCat[cat] || {};
        features.push({
          type: "Feature",
          geometry: { type: "Point", coordinates: [n.lng, n.lat] },
          properties: { color: style.color || "#9aa3b2" },
        });
      }
      return { type: "FeatureCollection", features };
    }

    /* ---- overlay: agent avatars / trails / home ring ----------------- */
    _drawOverlay() {
      if (!this.map || this._empty) return;
      const frame = this.framesUpTo[this.framesUpTo.length - 1];
      if (!frame) {
        this.overlay.innerHTML = gwHTML("");
        this._updateLegend(null);
        return;
      }
      const agents = (frame.agents || []);
      // Home ring for the selected agent's home node
      const homeId = this.getSelectedAgentHome ? this.getSelectedAgentHome() : null;
      // Trail: up to N frames
      const trailByAgent = new Map();
      const previous = new Map();
      const slice = this.framesUpTo.slice(-this.trailFrames);
      for (const fr of slice) {
        for (const a of (fr.agents || [])) {
          const k = Number(a.agent_id);
          if (!trailByAgent.has(k)) trailByAgent.set(k, []);
          const arr = trailByAgent.get(k);
          const travel = a.travel || {};
          if (travel.completed_street_path) {
            const lastLeg = {travel:{street_path: travel.completed_street_path, progress: 1}};
            for (const p of this._trailPoints(lastLeg, previous.get(k) || 0)) arr.push(p);
          }
          const from = travel.status === "departed" ? 0 : previous.get(k) || 0;
          for (const p of this._trailPoints(a, from)) {
            const last = arr[arr.length - 1];
            if (!last || last[0] !== p[0] || last[1] !== p[1]) arr.push(p);
          }
          previous.set(k, travel.street_path ? travel.progress : 0);
        }
      }
      // The current frame decides each resident's colour (state mode) — the
      // trail inherits the colour of the person walking it.
      const currentById = new Map();
      agents.forEach((a) => { currentById.set(Number(a.agent_id), a); });
      const html = [];
      // Home ring (drawn first so avatars sit on top)
      if (homeId) {
        const node = this._nodeById(homeId);
        if (node && nodeLngLat(node)) {
          const pt = projectToScreen(this.map, node.lng, node.lat);
          if (pt) {
            html.push(`<div style="position:absolute;left:${pt[0] - 14}px;top:${pt[1] - 14}px;width:28px;height:28px;
              border:2px dashed rgba(214,124,56,.85);border-radius:50%;
              box-shadow:0 0 0 6px rgba(214,124,56,.18);"></div>`);
          }
        }
      }
      // Trails (SVG polyline per agent). The picked resident's trail is drawn
      // last so it sits on top; the rest stay faint so the map does not turn
      // into a hairball.
      const selectedId = Number(this.selectedAgentId);
      const trailEntries = this._visibleTrails(trailByAgent, selectedId);
      for (const [agentId, pts] of trailEntries) {
        if (pts.length < 2) continue;
        const isSelected = agentId === selectedId;
        const current = currentById.get(agentId);
        const color = current ? this.agentColor(current) : agentIdentityColor(agentId);
        const svgPts = pts.map((lnglat) => projectToScreen(this.map, lnglat[0], lnglat[1]))
          .filter(Boolean).map((p) => `${p[0]},${p[1]}`).join(" ");
        if (!svgPts) continue;
        // A soft under-stroke gives the picked trail a readable edge over a
        // busy basemap without changing its colour.
        if (isSelected) {
          html.push(`<svg style="position:absolute;left:0;top:0;width:100%;height:100%;overflow:visible;pointer-events:none;">
            <polyline points="${svgPts}" fill="none" stroke="${color}" stroke-width="9"
              stroke-opacity="0.22" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>`);
        }
        html.push(`<svg style="position:absolute;left:0;top:0;width:100%;height:100%;overflow:visible;pointer-events:none;">
          <polyline points="${svgPts}" fill="none" stroke="${color}"
            stroke-width="${isSelected ? 3.4 : 1.8}"
            stroke-opacity="${isSelected ? 0.95 : 0.4}"
            stroke-dasharray="${isSelected ? "" : "6,5"}"
            stroke-linecap="round" stroke-linejoin="round"/>
        </svg>`);
      }
      // Avatars + name pills
      for (const a of agents) {
        const p = this._agentLngLat(a);
        if (!p) continue;
        const pt = projectToScreen(this.map, p[0], p[1]);
        if (!pt) continue;
        const isSelected = Number(a.agent_id) === selectedId;
        const r = isSelected ? 22 : 16;
        const color = this.agentColor(a);
        const avatarPath = this._avatarPath(a.agent_id);
        const name = (a.name || String(a.agent_id)).replace(/[<>&]/g, "");
        // The state is spelled out on the pill in state mode: the colour says
        // it, the words make it unambiguous.
        const stateLabel = this.colorMode === "state" ? stateLabelOf(a) : "";
        const homeBadge = this._isAgentAtHome(a)
          ? `<span style="position:absolute;right:-4px;bottom:-4px;width:18px;height:18px;border-radius:50%;
              background:#fffef9;border:1.5px solid #13795b;display:flex;align-items:center;justify-content:center;
              font-size:11px;line-height:1;">🏠</span>` : "";
        const selectAttrs = this.onSelectAgent ? `data-map-agent="${Number(a.agent_id)}" role="button" tabindex="0" aria-label="${escapeHtml(name)}" aria-pressed="${isSelected}"` : '';
        html.push(`<div ${selectAttrs} style="${this.onSelectAgent ? 'pointer-events:auto;cursor:pointer;' : ''}position:absolute;left:${pt[0] - r - 3}px;top:${pt[1] - r - 3}px;
          width:${(r + 3) * 2}px;height:${(r + 3) * 2}px;border-radius:50%;
          background:#fffef9;box-shadow:0 4px 12px rgba(0,0,0,.35);">
          <div style="position:relative;width:${r * 2}px;height:${r * 2}px;margin:3px auto;
            border-radius:50%;overflow:hidden;border:${isSelected ? 3 : 2}px solid ${isSelected ? color : "#fffef9"};
            background:${color};">
            <img src="${avatarPath}" crossorigin="anonymous"
              style="width:100%;height:100%;object-fit:cover;display:block;"
              onerror="this.style.display='none'"/>
            ${homeBadge}
          </div>
        </div>
        <div style="position:absolute;left:${pt[0]}px;top:${pt[1] + r + 6}px;transform:translateX(-50%);
          background:rgba(23,33,29,.85);color:#fffef9;font:600 11px -apple-system,PingFang SC,sans-serif;
          padding:2px 7px;border-radius:5px;white-space:nowrap;max-width:160px;overflow:hidden;
          text-overflow:ellipsis;">${stateLabel ? `${name} · ${escapeHtml(stateLabel)}` : name}</div>`);
      }
      if (this.showThoughts) html.push(...this._thoughtBubbles(agents, selectedId));
      this.overlay.innerHTML = gwHTML(html.join(""));
      this._updateLegend(frame);
    }
    // Speech bubbles with each resident's main thought, above the avatar.
    // The selected resident goes first; a bubble that would overlap one
    // already placed is dropped, so a crowded node shows one, not a pile.
    _thoughtBubbles(agents, selectedId) {
      const thoughtOf = global.AgentThought && global.AgentThought.thoughtOf;
      if (!thoughtOf) return [];
      const ordered = agents.slice().sort((a, b) =>
        (Number(b.agent_id) === selectedId) - (Number(a.agent_id) === selectedId));
      const placed = [];
      const out = [];
      for (const a of ordered) {
        const isSelected = Number(a.agent_id) === selectedId;
        const text = thoughtOf(a, isSelected ? 80 : 40);
        if (!text) continue;
        const p = this._agentLngLat(a);
        const pt = p && projectToScreen(this.map, p[0], p[1]);
        if (!pt) continue;
        const r = isSelected ? 22 : 16;
        const w = Math.min(isSelected ? 260 : 200, Array.from(text).length * 12 + 20);
        const h = w >= (isSelected ? 260 : 200) ? 46 : 28;
        const box = { x: pt[0] - w / 2, y: pt[1] - r - 12 - h, w, h };
        if (placed.some((b) => box.x < b.x + b.w && b.x < box.x + box.w && box.y < b.y + b.h && b.y < box.y + box.h)) {
          continue;
        }
        placed.push(box);
        out.push(`<div class="cmv-thought" title="${escapeHtml(a.plan || text)}" style="position:absolute;
          left:${box.x}px;top:${box.y}px;width:${w}px;box-sizing:border-box;
          background:#fffef9;color:#17211d;border:1px solid rgba(23,33,29,.18);border-radius:10px;
          padding:5px 9px;font:500 12px/1.4 -apple-system,PingFang SC,sans-serif;
          box-shadow:0 3px 10px rgba(0,0,0,.25);${isSelected ? "z-index:2;" : "opacity:.93;"}
          display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;">
          💭 ${escapeHtml(text)}</div>
          <div style="position:absolute;left:${pt[0] - 6}px;top:${box.y + h - 1}px;width:0;height:0;
          border:6px solid transparent;border-top-color:#fffef9;border-bottom:0;
          filter:drop-shadow(0 1px 0 rgba(23,33,29,.18));"></div>`);
      }
      return out;
    }
    _trailPoints(agent, from) {
      const travel = agent.travel || {};
      const path = travel.street_path;
      if (!path || !path.length) {
        const p = this._agentLngLat(agent);
        return p ? [p] : [];
      }
      const total = path[path.length - 1][2];
      const to = travel.progress;
      const points = [global.GAStreet.position(path, from)];
      for (const [lng, lat, metres] of path) {
        if (metres > total * from && metres < total * to) points.push([lng, lat]);
      }
      points.push(global.GAStreet.position(path, to));
      return points;
    }
    _agentLngLat(agent) {
      const travel = agent.travel || {};
      if (travel.street_path && travel.street_path.length) {
        return global.GAStreet.position(travel.street_path, travel.progress);
      }
      if (travel.status === "unreachable") {
        return nodeLngLat(getNodeByName(this.nodesByName, agent.resolved_location));
      }
      // Try to find a node by resolved/target name; if both exist and
      // travel_progress is in (0,1), interpolate the lng/lat so the agent
      // slides between two nodes mid-travel (matches the legacy renderer's
      // behaviour).
      const cur = getNodeByName(this.nodesByName, agent.resolved_location || agent.location);
      const tgt = getNodeByName(this.nodesByName, agent.target_location);
      const p = Number(agent.travel_progress);
      if (cur && tgt && cur !== tgt && Number.isFinite(p) && p >= 0 && p <= 1) {
        const ca = nodeLngLat(cur), ta = nodeLngLat(tgt);
        if (ca && ta) {
          return [ca[0] + (ta[0] - ca[0]) * p, ca[1] + (ta[1] - ca[1]) * p];
        }
      }
      const node = tgt || cur;
      const ll = nodeLngLat(node);
      return ll ? [ll[0], ll[1]] : null;
    }
    _nodeById(idOrLabel) {
      // Match either node.id or node.label — the trace stores names.
      for (const n of ((this.trace && this.trace.map && this.trace.map.nodes) || [])) {
        if (n.id === idOrLabel || n.label === idOrLabel) return n;
      }
      return null;
    }
    _avatarPath(agentId) {
      const agents = (this.trace && Array.isArray(this.trace.agents)) ? this.trace.agents : [];
      const meta = agents.find((a) => Number(a.id) === Number(agentId));
      const raw = (meta && meta.avatar_path) || `avatars/agent_${Number(agentId || 0)}.svg`;
      if (/^(https?:)?\/\//.test(raw) || raw.startsWith("data:")) return raw;
      if (!raw.startsWith("/")) return this.avatarBase + raw;
      return raw;
    }
    _isAgentAtHome(agent) {
      const home = String(agent.home || "").trim();
      const current = String(agent.resolved_location || agent.location || "").trim();
      if (!home || !current) return false;
      return home === current;
    }
  }

  // Exposed for the frontend test suite: the colour contract (state →
  // colour) is the thing worth pinning, not the DOM around it.
  CityMapView.agentStateOf = agentStateOf;
  CityMapView.agentIdentityColor = agentIdentityColor;
  CityMapView.AGENT_STATES = AGENT_STATES;
  CityMapView.legendStateRows = legendStateRows;
  CityMapView.legendResidentRows = legendResidentRows;

  global.CityMapView = CityMapView;
})(window);
