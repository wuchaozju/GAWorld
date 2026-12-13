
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
    if (Number.isFinite(node.lng) && Number.isFinite(node.lat)) {
      return [node.lng, node.lat];
    }
    return null;
  }
  function tripProgress(agent) {
    const travel = agent.travel || {};
    if (travel.status === "arrived" || travel.status === "stationary") return 1;
    return Number(travel.progress ?? agent.travel_progress);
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
  display:flex;flex-direction:column;max-height:calc(100% - 24px);max-width:calc(100% - 24px);
  background:rgba(14,18,25,.9);border:1px solid rgba(255,255,255,.14);border-radius:10px;
  padding:7px 9px 8px;color:#e7ecf3;
  font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;
  font-size:11px;line-height:1.5;box-shadow:0 8px 24px rgba(0,0,0,.42);}
.cmv-legend.is-collapsed{width:auto;min-width:90px;}
.cmv-legend-body{overflow-y:auto;overscroll-behavior:contain;scrollbar-width:thin;}
.cmv-legend-head{display:flex;flex:none;align-items:center;justify-content:space-between;width:100%;min-height:24px;
  background:none;border:0;color:#e7ecf3;font-family:inherit;font-size:11px;font-weight:600;
  line-height:1.4;cursor:pointer;padding:0 0 5px;}
.cmv-legend-caret{opacity:.6;}
.cmv-legend.is-collapsed .cmv-legend-head{padding-bottom:0;}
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
.cmv-replay-marker{position:absolute;display:flex;align-items:center;gap:6px;padding:4px 7px 4px 4px;
  box-sizing:border-box;height:46px;border-radius:11px;background:var(--paper,#fffef9);color:var(--ink,#17211d);
  box-shadow:0 1px 3px #192d2840,0 3px 10px #192d2829;pointer-events:auto;cursor:pointer;}
.cmv-replay-marker[aria-pressed=true]{background:#0d483f;color:white;box-shadow:0 0 0 2px white,0 2px 10px #192d2855;}
.cmv-replay-marker:is(:hover,:focus-visible){outline:3px solid #e0913c;outline-offset:1px;}
.cmv-replay-marker img{border-radius:50%;background:#fbfaf4;box-sizing:border-box;border:2.5px solid var(--state);width:34px;height:34px;}
.cmv-replay-marker .cmv-name{min-width:0;font:650 14px/19px var(--font-sans,sans-serif);}
.cmv-replay-marker .cmv-name span{display:block;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;}
.cmv-replay-place{font-size:12px;font-weight:500;line-height:17px;opacity:.87;}
.cmv-replay-dot{position:absolute;width:12px;height:12px;box-sizing:border-box;pointer-events:auto;cursor:pointer;
  background:var(--state);border:2px solid white;border-radius:50%;box-shadow:0 0 0 1px #192d2880;}
.cmv-replay-marker .cmv-thought{position:absolute;bottom:calc(100% + 8px);border-radius:9px;color:var(--ink,#17211d);
  background:var(--paper,#fffef9);box-shadow:0 2px 10px #192d2844;box-sizing:border-box;padding:6px 10px;
  font:500 13px/18px var(--font-sans,sans-serif);overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;
  -webkit-box-orient:vertical;pointer-events:none;}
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
      this.readableReplay = opts.readableReplay === true;
      // Backwards-compatible: callers do `new CityMapView(canvas, ...)`
      // expecting canvas to be the host. We replace it in-place with a
      // div container that holds the basemap + overlay.
      this._buildHost();
      this._buildLegend(opts.legendCollapsed === true);
      // Public, mutable knobs (legacy callers may set avatarBase after).
      this.avatarBase = opts.avatarBase || "/output/visualization/";
      this.getSelectedAgentId = opts.getSelectedAgentId || (() => null);
      this.getSelectedAgentHome = opts.getSelectedAgentHome || (() => null);
      this.emptyText = opts.emptyText || (() => t("map.waiting_data"));
      this.trailFrames = opts.trailFrames || 96;
      this.showThoughts = opts.showThoughts !== false;
      this.onSelectAgent = opts.onSelectAgent || null;
      this.onMapReady = opts.onMapReady || null;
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
    setTrace(trace) {
      this.trace = trace;
      this.framesUpTo = [];
      this.legendSignature = "";
      // Location lookup follows the selected trace even before the basemap loads.
      this.nodesByName = new Map();
      this.routePaths = new WeakMap();
      for (const node of trace?.map?.nodes || []) {
        if (node.id != null) this.nodesByName.set(String(node.id), node);
        if (node.label) this.nodesByName.set(String(node.label), node);
      }
      this._refreshLayers();
    }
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
      this._fitCity(this.trace.map.nodes.filter(nodeLngLat), 600);
    }
    _fitCity(nodes, duration) {
      if (!nodes.length) return;
      let minLng = Infinity, minLat = Infinity, maxLng = -Infinity, maxLat = -Infinity;
      for (const n of nodes) {
        if (n.lng < minLng) minLng = n.lng;
        if (n.lat < minLat) minLat = n.lat;
        if (n.lng > maxLng) maxLng = n.lng;
        if (n.lat > maxLat) maxLat = n.lat;
      }
      // Pixel padding keeps smaller towns visible without the large fixed
      // geographic margin. Keep the fit stable while playing or scrubbing.
      const margin = this.readableReplay ? 0 : 0.01;
      const options = this.readableReplay
        ? { padding: {top:26, bottom:this.host.clientWidth < 480 ? 62 : 40, left:38, right:54}, maxZoom:16, duration }
        : { padding:duration ? 60 : 50, duration };
      this.map.fitBounds([[minLng - margin, minLat - margin], [maxLng + margin, maxLat + margin]], options);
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
      if (this.readableReplay) { wrap.style.top = "12px"; wrap.style.bottom = "auto"; }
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
        const zoom = this.map.getZoom();
        this.map.zoomTo(this.readableReplay ? zoom + 1 : zoom * 1.25, { duration: 200 });
      }));
      wrap.appendChild(mk("−", t("map.zoom_out", "缩小"), () => {
        if (!this.map) return;
        const zoom = this.map.getZoom();
        this.map.zoomTo(this.readableReplay ? zoom - 1 : zoom / 1.25, { duration: 200 });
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
    _buildLegend(collapsed) {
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
      headTitle.textContent = t("map.legend.title", "图例");
      const caret = document.createElement("span");
      caret.className = "cmv-legend-caret";
      caret.setAttribute("aria-hidden", "true");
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
      const expand = open => {
        head.setAttribute("aria-expanded", String(open));
        box.classList.toggle("is-collapsed", !open);
        body.style.display = open ? "" : "none";
        caret.textContent = open ? "▾" : "▸";
      };
      expand(!collapsed);
      box.addEventListener("click", (ev) => {
        const btn = ev.target && ev.target.closest ? ev.target.closest("[data-legend]") : null;
        if (!btn) return;
        ev.preventDefault(); ev.stopPropagation();
        const action = btn.getAttribute("data-legend");
        if (action === "collapse") {
          expand(body.style.display === "none");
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
      btn.setAttribute("aria-pressed", String(!!on));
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
        map.on("load", () => {
          this.basemapReady = true;
          this._refreshLayers();
          this.onMapReady?.();
        });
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
      // The initial load callback uses the latest trace. After that, pending
      // source tiles may make isStyleLoaded() false without another load event.
      if (!this.map || !this.basemapReady) return;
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
      // city panel expects the basemap to follow. ``duration: 0`` makes
      // the snap feel instant when the user picks a city.
      this._fitCity(nodesArr, 0);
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
          // Short abstract trips can start and finish in a single "arrived" frame.
          const startsTrip = travel.status === "departed" || travel.status === "arrived";
          const from = startsTrip ? 0 : previous.get(k) || 0;
          for (const p of this._trailPoints(a, from)) {
            const last = arr[arr.length - 1];
            if (!last || last[0] !== p[0] || last[1] !== p[1]) arr.push(p);
          }
          const progress = tripProgress(a);
          previous.set(k, progress > 0 && progress < 1 ? progress : 0);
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
      const selectedId = Number(this.selectedAgentId ?? NaN);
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
      html.push(...(this.readableReplay ? this._replayMarkers(agents, selectedId) : this._avatarMarkers(agents, selectedId)));
      this.overlay.innerHTML = gwHTML(html.join(""));
      this._updateLegend(frame);
    }
    _avatarMarkers(agents, selectedId) {
      const html = [];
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
        <div class="cmv-name" style="position:absolute;left:${pt[0]}px;top:${pt[1] + r + 6}px;transform:translateX(-50%);
          background:rgba(23,33,29,.85);color:#fffef9;font:600 11px -apple-system,PingFang SC,sans-serif;
          padding:2px 7px;border-radius:5px;white-space:nowrap;max-width:160px;overflow:hidden;
          text-overflow:ellipsis;">${stateLabel ? `${name} · ${escapeHtml(stateLabel)}` : name}</div>`);
      }
      if (this.showThoughts) html.push(...this._thoughtBubbles(agents, selectedId));
      return html;
    }
    // Move only the labels. The dots and trail endpoints stay at projected
    // coordinates. Reserve the selected resident's space first, then use
    // nearby free slots. On crowded maps the remaining residents stay dots.
    _replayMarkers(agents, selectedId) {
      const width = this.host.clientWidth, height = this.host.clientHeight;
      const w = width < 480 ? 126 : 144, h = 46;
      const bottom = height - (width < 480 ? 58 : 38);
      const placed = [{x:width - 57, y:0, w:57, h:138}];
      const legend = this.legendEl;
      if (legend) placed.push({x:legend.offsetLeft,y:legend.offsetTop,w:legend.offsetWidth,h:legend.offsetHeight});
      const free = b => b.x >= 6 && b.x + b.w <= width - 6 && b.y >= 6 && b.y + b.h <= bottom &&
        !placed.some(o => b.x < o.x + o.w + 7 && b.x + b.w + 7 > o.x &&
          b.y < o.y + o.h + 7 && b.y + b.h + 7 > o.y);
      const ordered = agents.filter(a => Number(a.agent_id) !== selectedId);
      const focus = agents.find(a => Number(a.agent_id) === selectedId);
      if (focus) ordered.unshift(focus);
      const visible = [];
      for (const a of ordered) {
        const p = this._agentLngLat(a);
        const pt = p && projectToScreen(this.map, p[0], p[1]);
        if (!pt || pt[0] < 0 || pt[1] < 0 || pt[0] > width || pt[1] > height) continue;
        visible.push({a, x:pt[0], y:pt[1]});
        if (visible.length <= 4) placed.push({x:pt[0]-5, y:pt[1]-5, w:10, h:10});
      }
      const lines = [], dots = [], labels = [];
      for (const {a,x,y} of visible) {
        const selected = Number(a.agent_id) === selectedId;
        const color = this.agentColor(a);
        const name = escapeHtml(a.name || a.agent_id);
        const place = escapeHtml(agentStateOf(a) === 'transit' && a.target_location
          ? '→ ' + a.target_location : a.resolved_location || a.location || stateLabelOf(a));
        const title = `${name} · ${escapeHtml(stateLabelOf(a))} · ${place}`;
        const attrs = `data-map-agent="${Number(a.agent_id)}" role="button" tabindex="0" title="${title}" aria-label="${title}" aria-pressed="${selected}"`;
        let box;
        for (const dy of [0, -58, 58, -94, 94]) {
          const top = Math.max(6, Math.min(bottom - h, y + dy - h/2));
          const xs = x < width/2 ? [x - 22 - w, x + 22] : [x + 22, x - 22 - w];
          if (dy) xs.push(Math.max(6, Math.min(width - w - 6, x - w/2)));
          if (dy && width < 480) xs.push(6, width - w - 6);
          box = xs.map(left => ({x:left,y:top,w,h})).find(free);
          if (box) break;
        }
        dots.push(`<div class="cmv-replay-dot" ${box ? 'aria-hidden="true"' : attrs}
          style="--state:${color};left:${x-6}px;top:${y-6}px;${box ? 'pointer-events:none' : ''}"></div>`);
        if (!box) continue;
        placed.push(box);
        lines.push(`<line x1="${x}" y1="${y}" x2="${box.x+w/2}" y2="${box.y+h/2}"/>`);
        let bubble = "";
        const text = this.showThoughts && (selected || (!focus && !labels.length)) && global.AgentThought?.thoughtOf(a, 45);
        if (text) {
          const bw = Math.min(235, width < 480 ? width-174 : width-12);
          const b = [box.x+(w-bw)/2, box.x+w-bw, box.x].map(left =>
            ({x:Math.max(6, Math.min(width-bw-64,left)), y:box.y-56, w:bw, h:48})).find(free);
          if (b) {
            placed.push(b);
            bubble = `<span class="cmv-thought" style="width:${bw}px;left:${b.x-box.x}px">💭 ${escapeHtml(text)}</span>`;
          }
        }
        const avatar = escapeHtml(this._avatarPath(a.agent_id));
        labels.push(`<div class="cmv-replay-marker" ${attrs} style="--state:${color};left:${box.x}px;top:${box.y}px;width:${w}px">
          <img src="${avatar}" alt="" crossorigin="anonymous" onerror="this.style.display='none'">
          <span class="cmv-name"><span>${name}</span><span class="cmv-replay-place">${place}</span></span>${bubble}</div>`);
      }
      return [`<svg aria-hidden="true" width="100%" height="100%" style="position:absolute;inset:0" stroke="#385866" stroke-width="1.5">${lines.join('')}</svg>`,
        ...dots, ...labels];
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
      // Keep other residents' bubbles off the selected avatar and name pill.
      const focus = ordered[0];
      if (focus && Number(focus.agent_id) === selectedId) {
        const p = this._agentLngLat(focus);
        const pt = p && projectToScreen(this.map, p[0], p[1]);
        if (pt) placed.push({ x: pt[0] - 80, y: pt[1] - 25, w: 160, h: 74 });
      }
      const out = [];
      for (const a of ordered) {
        const isSelected = Number(a.agent_id) === selectedId;
        const text = thoughtOf(a, isSelected ? 80 : 40);
        if (!text) continue;
        const p = this._agentLngLat(a);
        const pt = p && projectToScreen(this.map, p[0], p[1]);
        if (!pt) continue;
        const r = isSelected ? 22 : 16;
        // Allow for the icon and reserve both lines even when font fallback
        // makes a short thought wrap. Anchor the visible bubble to its tail.
        const w = Math.min(isSelected ? 260 : 200, Array.from(text).length * 12 + 42);
        const h = 46;
        const box = { x: pt[0] - w / 2, y: pt[1] - r - 12 - h, w, h };
        if (placed.some((b) => box.x < b.x + b.w && b.x < box.x + box.w && box.y < b.y + b.h && b.y < box.y + box.h)) {
          continue;
        }
        placed.push(box);
        out.push(`<div class="cmv-thought" title="${escapeHtml(a.plan || text)}" style="position:absolute;
          left:${box.x}px;top:${box.y + h}px;transform:translateY(-100%);width:${w}px;box-sizing:border-box;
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
    _travelPath(agent) {
      const travel = agent.travel || {};
      if (travel.status === "unreachable") return null;
      if (travel.street_path?.length) return travel.street_path;
      const route = travel.route;
      if (!Array.isArray(route) || route.length < 2 || travel.status === "stationary") return null;
      if (this.routePaths?.has(route)) return this.routePaths.get(route);
      // Abstract routes record stop names, not street vertices. Estimate distance
      // along those stops in the city's km grid, or locally from lon/lat on old maps.
      const path = [];
      let previous, metres = 0;
      for (const name of route) {
        const node = getNodeByName(this.nodesByName, name);
        if (!nodeLngLat(node)) return null;
        if (previous) {
          const inGrid = [node.x_km, node.y_km, previous.x_km, previous.y_km].every(Number.isFinite);
          const cos = Math.cos((node.lat + previous.lat) * Math.PI / 360);
          metres += inGrid
            ? 1000 * Math.hypot(node.x_km - previous.x_km, node.y_km - previous.y_km)
            : 111195 * Math.hypot((node.lng - previous.lng) * cos, node.lat - previous.lat);
        }
        path.push([node.lng, node.lat, metres]);
        previous = node;
      }
      const result = metres > 0 ? path : null;
      this.routePaths?.set(route, result);
      return result;
    }
    _trailPoints(agent, from) {
      const path = this._travelPath(agent);
      const to = tripProgress(agent);
      if (!path || !Number.isFinite(to)) {
        const p = this._agentLngLat(agent);
        return p ? [p] : [];
      }
      const total = path[path.length - 1][2];
      const points = [global.GAStreet.position(path, from)];
      for (const [lng, lat, metres] of path) {
        if (metres > total * from && metres < total * to) points.push([lng, lat]);
      }
      points.push(global.GAStreet.position(path, to));
      return points;
    }
    _agentLngLat(agent) {
      const travel = agent.travel || {};
      const cur = nodeLngLat(getNodeByName(this.nodesByName, agent.resolved_location || agent.location));
      if (travel.status === "unreachable") return cur;
      const p = tripProgress(agent);
      const path = this._travelPath(agent);
      if (path && Number.isFinite(p)) return global.GAStreet.position(path, p);
      if (travel.status === "stationary" && cur) return cur;
      // Missing waypoints and legacy traces can still supply both endpoints.
      const tgt = nodeLngLat(getNodeByName(this.nodesByName, agent.target_location));
      if (cur && tgt && p >= 0 && p < 1) {
        return [cur[0] + (tgt[0] - cur[0]) * p, cur[1] + (tgt[1] - cur[1]) * p];
      }
      return p >= 1 ? tgt || cur : cur || tgt;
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
