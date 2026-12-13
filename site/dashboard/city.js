
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
/* City panel.
 *
 * Create a whole simulation world from a place name, then put agents in it.
 * The right column creates a new city or shows the directory selection.
 * Only an explicit selection for a run changes the simulator's city.
 *
 * Everything here is a thin shell over /api/city/* — the map, environment and
 * population generation all happen server-side in gaworld.city, so this file
 * stays a form-and-list renderer with no simulation logic of its own.
 */
(function () {
  "use strict";

  var state = {
    overview: null,
    // null = nothing picked yet; "" is a real slug once picked — the default
    // world. The two must stay distinguishable or every check below that
    // means "no city chosen" would also swallow the default world.
    selected: null,
    detail: null,
    busy: false,
    admin: false,
    canCreate: false,
    detailToken: 0,
    overviewToken: 0,
    mapView: null,
    mapToken: 0,
    knowledge: null,
    agents: null,      // payload of /api/city/agents for the selected city
    agentsToken: 0,    // guards against a slow search landing after a newer one
    agentsQuery: "",
    agentsTimer: null, // debounce for the search box
    createMode: "real", // "real" = look the place up; "virtual" = invent it
    sketch: "",         // data URL of the uploaded topology sketch, if any
  };

  var agentsView = window.GAWorldCityAgents;

  function el(id) { return document.getElementById(id); }

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  async function api(path, options) {
    var settings = Object.assign({}, options || {});
    settings.headers = Object.assign(
      { "Content-Type": "application/json" }, settings.headers || {}
    );
    var response = await fetch(path, settings);
    var payload = {};
    try { payload = await response.json(); } catch (_) { payload = {}; }
    if (!response.ok) throw new Error(payload.error || (__("city.request_failed") + response.status));
    return payload;
  }

  function post(path, body) {
    return api(path, { method: "POST", body: JSON.stringify(body || {}) });
  }

  function status(node, message, kind) {
    if (!node) return;
    node.className = "city-status" + (kind ? " is-" + kind : "");
    node.textContent = message || "";
  }

  function rosterBusy(slug) {
    return slug === state.overview?.selected && window.GAWorldPopulation.enrichmentBusy();
  }

  function reportEnrichment() {
    status(el("cityActionStatus"), __("city.enrichment_busy"), "error");
  }

  function setBusy(busy, busyMessage) {
    state.busy = busy;
    // Using inert keeps access controls and intentionally disabled fields intact.
    for (const node of document.querySelectorAll("#cityPane .city-card, #populationPane .city-transfer")) {
      node.inert = busy;
    }
    if (busy && state._lastPressedButton && busyMessage) {
      state._busyRelease = setButtonBusy(state._lastPressedButton, "", busyMessage);
    } else if (!busy) {
      state._busyRelease?.();
      state._busyRelease = null;
      state._lastPressedButton = null;
    }
  }

  function localLabel(kind, key) {
    return key ? __("city." + kind + "_" + key, key) : "—";
  }

  function fillOptions(select, values, placeholderText, preferred) {
    if (!select) return;
    var current = select.value;
    select.innerHTML = gwHTML("");
    if (placeholderText != null) {
      var blank = document.createElement("option");
      blank.value = "";
      blank.textContent = placeholderText;
      select.appendChild(blank);
    }
    values.forEach(function (value) {
      var option = document.createElement("option");
      option.value = value;
      option.textContent = select.id === "migrateFrom"
        ? (state.overview.cities.find(c => c.slug === value)?.name || value)
        : localLabel(select.id === "cityScale" ? "scale" : "preset", value);
      select.appendChild(option);
    });
    // The server sorts presets alphabetically, which would otherwise leave
    // "aging_community" selected by default rather than the general-purpose one.
    var chosen = null;
    if (current && values.indexOf(current) !== -1) chosen = current;
    else if (preferred && values.indexOf(preferred) !== -1) chosen = preferred;
    if (chosen == null) return;
    select.value = chosen;
    // Set the `selected` ATTRIBUTE too, not just the property: form.reset()
    // (which the create form runs on success) restores each select to the
    // option carrying that attribute, and with none set it silently falls back
    // to the first option — i.e. the next city would quietly be generated with
    // "aging_community" instead of the preset the operator last chose.
    for (var i = 0; i < select.options.length; i += 1) {
      if (select.options[i].value === chosen) select.options[i].setAttribute("selected", "selected");
      else select.options[i].removeAttribute("selected");
    }
  }

  // ------------------------------------------------------------- rendering

  function renderTopMeta() {
    var node = el("cityTopMeta");
    if (!node || !state.overview) return;
    const {cities, selected} = state.overview;
    const residents = cities.reduce((n, c) => n + c.population, 0);
    const active = cities.find(c => c.slug === selected);
    const fields = [
      [__("city.meta_cities"), cities.length],
      [__("city.total_residents"), residents.toLocaleString()],
      [__("city.meta_in_use"), active?.name || selected || __("city.default_world")],
    ];
    node.innerHTML = gwHTML(fields.map(([label, value]) =>
      '<div class="city-meta-item"><span>' + esc(label) + '</span><b>' + esc(value) + '</b></div>'
    ).join(""));
  }

  function renderList() {
    const node = el("cityList");
    if (!state.overview) return;
    const all = state.overview.cities;
    const needle = el("citySearch").value.trim().toLowerCase();
    const cities = all.filter(c => [c.name, c.display_name, c.slug].some(value =>
      String(value || "").toLowerCase().includes(needle)));
    const sort = el("citySort").value;
    if (sort !== "default") {
      const order = sort === "largest" ? -1 : 1;
      cities.sort((a, b) => order * (a.population - b.population));
    }
    if (!cities.length) {
      node.innerHTML = gwHTML('<p class="city-hint">' + esc(__(all.length ? "city.no_matches" : "city.empty")) + "</p>");
      return;
    }
    const max = all.reduce((n, c) => Math.max(n, c.population), 1);
    node.innerHTML = gwHTML(cities.map(city => {
      const active = city.slug === state.selected;
      const mode = city.map_mode === "real" ? "city.badge_real" :
        (city.place?.source === "imagined" ? "city.badge_imagined" : "city.badge_procedural");
      const inUse = city.slug === state.overview.selected
        ? '<span class="city-badge is-use">' + esc(__("city.badge_running")) + "</span>" : "";
      const place = city.display_name && city.display_name !== city.name ? city.display_name : localLabel("scale", city.scale);
      const sub = [__(mode), place === "—" ? "" : place].filter(Boolean).join(" · ");
      return '<button type="button" class="city-item' + (active ? ' is-active' : '') +
        '" aria-pressed="' + active + '" data-slug="' + esc(city.slug) + '">' +
        '<span class="city-item-head"><b>' + esc(city.name) + '</b>' + inUse + '</span>' +
        '<span class="city-item-sub" title="' + esc(sub) + '">' + esc(sub) + '</span>' +
        '<span class="city-item-stats">' + esc(__f("city.agent_count", {count: city.population})) +
        '<i aria-hidden="true"><i style="width:' + (100 * city.population / max) + '%"></i></i></span></button>';
    }).join(""));
  }

  function renderDetail() {
    var active = state.overview && (state.selected == null || state.selected === (state.overview.selected || ""));
    window.showLifecyclePanel?.(Boolean(active));
    window.showEducationPanel?.("cityEducation", active
      ? "/api/education/schools" : null);
    el("cityEnrichment").hidden = !active || !state.admin;
    el("cityNew").hidden = !state.canCreate;
    el("cityCreateCard").hidden = !state.canCreate || state.selected !== null;
    el("cityReadHint").hidden = state.canCreate || state.selected !== null;
    el("cityDetailCard").hidden = !state.detail;
    if (!state.detail) return;

    var node = el("cityDetail");
    var detail = state.detail;
    var writable = Boolean(detail.slug && state.overview?.cities.some(c =>
      c.slug === detail.slug && (c.can_populate ?? state.admin)));
    el("cityDetailName").textContent = detail.name;
    el("cityPlanPopulation").hidden = !writable;
    ["cityKnowledgeRebuild", "cityKnowledgeOffline", "cityNewsRefresh"].forEach(id => {
      el(id).hidden = !writable;
    });
    ["cityRegionRebuild", "cityCultureRebuild"].forEach(id => { el(id).hidden = !state.admin; });
    var place = detail.place || {};
    var inUse = state.overview && state.overview.selected === detail.slug;
    var rows = [
      [__("city.kv_place"), detail.display_name],
      [__("country.destination"), detail.country?.name || __("country.unassigned"), detail.country?.id || ""],
      [__("city.kv_scale"), localLabel("scale", detail.scale)],
      [__("city.kv_map"), __(
        detail.map_mode === "real" ? "city.map_real"
          : (place.source === "imagined" ? "city.map_imagined" : "city.map_procedural"))],
      [__("city.kv_coords"), Number.isFinite(place.lat) && Number.isFinite(place.lng) ? place.lat.toFixed(4) + ", " + place.lng.toFixed(4) : "—"],
      [__("city.kv_source"), __(
        place.source === "nominatim" ? "city.source_online"
          : (place.source === "imagined" ? "city.source_imagined" : "city.source_offline"))],
      [__("city.kv_agents"), detail.population],
      [__("city.kv_districts"), (detail.districts || []).slice(0, 6).join("、")],
    ];
    node.innerHTML =
      gwHTML('<dl class="city-kv">' +
        rows.map(function (row) {
          var value = esc(row[1] == null ? "—" : row[1]);
          if (row.length > 2) {
            value = '<a class="city-place-link" href="/site/dashboard/city.html?tab=countries&amp;country=' +
              encodeURIComponent(row[2]) + "&amp;city=" + encodeURIComponent(detail.slug) + '" data-country-id="' + esc(row[2]) + '">' + value + '</a>';
          }
          return "<dt>" + esc(row[0]) + "</dt><dd>" + value + "</dd>";
        }).join("") +
      "</dl>" +
      '<div class="city-detail-actions">' +
        '<a class="button" href="/site/dashboard/place-library.html?kind=city&amp;key=' +
          encodeURIComponent(detail.slug || "") + '">' + esc(__("library.cityLink")) + "</a>" +
        '<button type="button" class="button' + (inUse ? " ghost" : " primary") + '" id="cityUseBtn">' +
          esc(__(inUse ? "city.stop_using" : "city.use_for_run")) +
        "</button>" +
        // The default world has no bundle directory to delete — deleting it
        // is not a supported action, so the button is left out rather than
        // offered and then rejected by the server.
        (writable
          ? '<button type="button" class="button danger" id="cityDeleteBtn">' +
            esc(__("city.delete")) + "</button>"
          : "") +
      "</div>");

    el("cityUseBtn").hidden = !state.admin || (!detail.slug && inUse);
    el("cityUseBtn").addEventListener("click", function () {
      onSelectForRun(inUse ? { clear: true } : { city: detail.slug });
    });
    var deleteBtn = el("cityDeleteBtn");
    if (deleteBtn) deleteBtn.addEventListener("click", onDelete);

    // Adding, generating, or migrating residents all write into a bundle
    // directory; the default world predates the bundle format and has none.
    var writeForms = el("cityWriteForms");
    if (writeForms) writeForms.hidden = !writable;
    var defaultNote = el("cityDefaultWorldNote");
    if (defaultNote) defaultNote.hidden = Boolean(detail.slug);

    fillOptions(
      el("migrateFrom"),
      (state.overview?.cities || [])
        .filter(c => c.slug && c.slug !== detail.slug && (c.can_populate ?? state.admin))
        .map(c => c.slug),
      __("city.default_dataset")
    );
  }

  // ------------------------------------------------------------------- map

  /* The preview reuses CityMapView — the renderer the console map panel and
     the simviz replay already use — so a city looks here exactly as it will
     when it runs. It expects a "trace"; a map with no agents and no frames is
     a legitimate one, so we hand it `{map}` and render zero frames. */
  function ensureMapView() {
    if (state.mapView) return state.mapView;
    var canvas = el("cityMapCanvas");
    if (!canvas || typeof window.CityMapView !== "function") return null;
    state.mapView = new window.CityMapView(canvas, {
      getSelectedAgentId: function () { return null; },
      emptyText: function () { return __("city.map_empty"); },
    });
    return state.mapView;
  }

  function setMapOverlay(message) {
    var overlay = el("cityMapOverlay");
    if (!overlay) return;
    overlay.hidden = !message;
    overlay.textContent = message || "";
  }

  async function loadMap(slug) {
    var view = ensureMapView();
    if (!view) return;
    // Selecting cities faster than they load would let an earlier response
    // paint over a later one; only the newest token is allowed to render.
    var token = (state.mapToken += 1);

    var card = el("cityMapCard");
    if (!slug) {
      if (card) card.hidden = true;
      view.setTrace(null);
      view.render([]);
      setMapOverlay("");
      status(el("cityMapMeta"), "");
      return;
    }
    if (card) card.hidden = false;
    var nameNode = el("cityMapName");
    if (nameNode) nameNode.textContent = state.detail ? state.detail.name : "";

    setMapOverlay(__("city.map_loading"));
    try {
      var payload = await api("/api/city/map?city=" + encodeURIComponent(slug));
      if (token !== state.mapToken) return;
      view.setTrace({ map: payload.map, agents: [], meta: {} });
      view.render([]);
      setMapOverlay("");
      var meta = payload.meta || {};
      var bits = [
        __(meta.mode === "real" ? "city.map_real"
           : (meta.imagined ? "city.map_imagined" : "city.map_procedural")),
        meta.nodes + " " + __("city.map_nodes"),
        meta.edges + " " + __("city.map_edges"),
      ];
      if (meta.river) bits.push(meta.river);
      if ((meta.metro_lines || []).length) {
        bits.push(__("city.map_metro") + " " + meta.metro_lines.join("/"));
      }
      status(el("cityMapMeta"), bits.join(" · "));
    } catch (err) {
      if (token !== state.mapToken) return;
      view.setTrace(null);
      view.render([]);
      setMapOverlay(err.message);
      status(el("cityMapMeta"), "");
    }
  }

  // ------------------------------------------------------- knowledge base

  function renderKnowledge(payload) {
    var card = el("cityKnowledgeCard");
    var node = el("cityKnowledge");
    if (!card || !node) return;
    card.hidden = false;
    state.knowledge = payload;

    var profile = (payload && payload.profile) || {};
    el("cityKnowledgeSource").textContent = payload && payload.empty
      ? __("city.knowledge_none")
      : __("city.knowledge_source_" + (profile.source || "stub"));

    if (!payload || payload.empty) {
      node.innerHTML = gwHTML('<p class="city-hint">' + esc(__("city.knowledge_empty")) + "</p>");
      return;
    }

    var arrows = { growing: "↑", declining: "↓", stable: "·" };
    var rows = (profile.industries || []).map(function (industry) {
      return (
        '<li><span class="city-ind-trend is-' + esc(industry.trend) + '">' +
          esc(arrows[industry.trend] || "·") + "</span>" +
        "<b>" + esc(industry.name) + "</b>" +
        '<span class="city-ind-weight">' + Math.round((industry.weight || 0) * 100) + "%</span>" +
        '<span class="city-ind-note">' + esc(industry.note || "") + "</span></li>"
      );
    }).join("");

    var channels = (payload && payload.channels) || {};
    var economy = Object.keys(channels.economy || {}).sort().map(function (key) {
      return key + " " + channels.economy[key];
    }).join("  ");

    var meta = [];
    if (profile.summary) meta.push("<p>" + esc(profile.summary) + "</p>");
    if ((profile.priorities || []).length) {
      meta.push("<p><em>" + esc(__("city.knowledge_priorities")) + "</em>" +
                esc(profile.priorities.join("、")) + "</p>");
    }
    if ((profile.labor_demand || []).length) {
      meta.push("<p><em>" + esc(__("city.knowledge_demand")) + "</em>" +
                esc(profile.labor_demand.join("、")) + "</p>");
    }
    if (economy) {
      meta.push("<p><em>" + esc(__("city.knowledge_income")) + "</em>" + esc(economy) + "</p>");
    }
    var sources = (profile.sources || []).slice(0, 4).map(function (s) {
      return '<a href="' + esc(s.url) + '" target="_blank" rel="noopener">' +
             esc(s.title || s.url) + "</a>";
    }).join(" · ");
    if (sources) meta.push('<p class="city-knowledge-sources">' + sources + "</p>");

    node.innerHTML = gwHTML((rows ? '<ul class="city-industries">' + rows + "</ul>" : "") + meta.join(""));
  }

  async function loadKnowledge(slug) {
    var card = el("cityKnowledgeCard");
    if (!slug) {
      if (card) card.hidden = true;
      return;
    }
    try {
      var result = await api("/api/city/knowledge?city=" + encodeURIComponent(slug));
      if (state.selected === slug) renderKnowledge(result);
    } catch (err) {
      if (state.selected !== slug) return;
      if (card) card.hidden = false;
      el("cityKnowledge").innerHTML = gwHTML('<p class="city-hint">' + esc(err.message) + "</p>");
    }
  }

  function knowledgeAction(path, body, busyKey) {
    return async function (event) {
      if (state.busy || !state.detail) return;
      const slug = state.detail.slug;
      var node = el("cityKnowledgeStatus");
      // Capture the pressed button so setBusy can flip its label too.
      var btn = event && (event.currentTarget || event.target);
      state._lastPressedButton = (btn && btn.tagName === "BUTTON") ? btn : null;
      setBusy(true, __(busyKey));
      status(node, __(busyKey), "busy");
      try {
        var result = await post(path, Object.assign({ city: slug }, body || {}));
        if (state.selected !== slug) return;
        if (result.profile) renderKnowledge(result);
        else await loadKnowledge(slug);
        status(node, __("city.knowledge_done"), "ok");
      } catch (err) {
        status(node, err.message, "error");
      } finally {
        setBusy(false);
      }
    };
  }

  // ------------------------------------------------------ regional dossier

  function renderRegion(payload) {
    var card = el("cityRegionCard");
    var node = el("cityRegion");
    if (!card || !node) return;
    card.hidden = false;

    var region = (payload && payload.region) || {};
    el("cityRegionSource").textContent = payload && payload.empty
      ? __("city.region_none")
      : __("city.region_source_" + (region.source || "stub"));

    if (!payload || payload.empty) {
      node.innerHTML = gwHTML('<p class="city-hint">' + esc(__("city.region_empty")) + "</p>");
      return;
    }

    var rows = [];
    function add(label, value) {
      if (!value) return;
      var items = Array.isArray(value) ? value : [value];
      if (!items.length) return;
      rows.push("<p><em>" + esc(label) + "</em>" + esc(items.join("、")) + "</p>");
    }
    add(__("city.region_terrain"), region.terrain);
    add(__("city.region_water"), region.water);
    add(__("city.region_climate"), region.climate);
    add(__("city.region_hazards"), region.hazards);
    add(__("city.region_seasons"), region.seasons);
    add(__("city.region_culture"), region.culture);
    add(__("city.region_dialect"), region.dialect);
    add(__("city.region_diet"), region.diet);
    add(__("city.region_commuting"), region.commuting);
    add(__("city.region_livelihood"), region.livelihood);
    add(__("city.region_habits"), region.habits);

    var sources = (region.sources || []).slice(0, 4).map(function (s) {
      return '<a href="' + esc(s.url) + '" target="_blank" rel="noopener">' +
             esc(s.title || s.url) + "</a>";
    }).join(" · ");
    if (sources) rows.push('<p class="city-knowledge-sources">' + sources + "</p>");

    node.innerHTML = gwHTML(rows.join(""));
  }

  async function loadRegion(slug) {
    var card = el("cityRegionCard");
    if (!slug) {
      if (card) card.hidden = true;
      return;
    }
    try {
      var result = await api("/api/city/region?city=" + encodeURIComponent(slug));
      if (state.selected === slug) renderRegion(result);
    } catch (err) {
      if (state.selected !== slug) return;
      if (card) card.hidden = false;
      el("cityRegion").innerHTML = gwHTML('<p class="city-hint">' + esc(err.message) + "</p>");
    }
  }

  function regionAction(path, body, busyKey) {
    return async function (event) {
      if (state.busy || !state.detail) return;
      const slug = state.detail.slug;
      var node = el("cityRegionStatus");
      var btn = event && (event.currentTarget || event.target);
      state._lastPressedButton = (btn && btn.tagName === "BUTTON") ? btn : null;
      setBusy(true, __(busyKey));
      status(node, __(busyKey), "busy");
      try {
        var result = await post(path, Object.assign({ city: slug }, body || {}));
        if (state.selected !== slug) return;
        if (result.region) renderRegion(result);
        else await loadRegion(slug);
        status(node, __("city.region_done"), "ok");
      } catch (err) {
        status(node, err.message, "error");
      } finally {
        setBusy(false);
      }
    };
  }

  // ---------------------------------------------------------- culture dossier

  function renderCulture(payload) {
    var card = el("cityCultureCard");
    var node = el("cityCulture");
    if (!card || !node) return;
    card.hidden = false;

    var culture = (payload && payload.culture) || {};
    el("cityCultureSource").textContent = payload && payload.empty
      ? __("city.culture_none")
      : __("city.culture_source_" + (culture.source || "stub"));

    if (!payload || payload.empty) {
      node.innerHTML = gwHTML('<p class="city-hint">' + esc(__("city.culture_empty")) + "</p>");
      return;
    }

    var rows = [];
    function add(label, value) {
      if (!value) return;
      var items = Array.isArray(value) ? value : [value];
      if (!items.length) return;
      rows.push("<p><em>" + esc(label) + "</em>" + esc(items.join("、")) + "</p>");
    }
    add(__("city.culture_family"), culture.family_structure);
    add(__("city.culture_religion"), culture.religion);
    add(__("city.culture_etiquette"), culture.etiquette);
    add(__("city.culture_work"), culture.work_culture);
    add(__("city.culture_public"), culture.public_norms);
    add(__("city.culture_gender"), culture.gender_generation);
    add(__("city.culture_ethnicity"), culture.ethnicity);
    add(__("city.culture_identity"), culture.identity);
    add(__("city.culture_rituals"), culture.rituals);
    add(__("city.culture_holidays"), culture.holidays);

    var sources = (culture.sources || []).slice(0, 4).map(function (s) {
      return '<a href="' + esc(s.url) + '" target="_blank" rel="noopener">' +
             esc(s.title || s.url) + "</a>";
    }).join(" · ");
    if (sources) rows.push('<p class="city-knowledge-sources">' + sources + "</p>");

    node.innerHTML = gwHTML(rows.join(""));
  }

  async function loadCulture(slug) {
    var card = el("cityCultureCard");
    if (!slug) {
      if (card) card.hidden = true;
      return;
    }
    try {
      var result = await api("/api/city/culture?city=" + encodeURIComponent(slug));
      if (state.selected === slug) renderCulture(result);
    } catch (err) {
      if (state.selected !== slug) return;
      if (card) card.hidden = false;
      el("cityCulture").innerHTML = gwHTML('<p class="city-hint">' + esc(err.message) + "</p>");
    }
  }

  function cultureAction(path, body, busyKey) {
    return async function (event) {
      if (state.busy || !state.detail) return;
      const slug = state.detail.slug;
      var node = el("cityCultureStatus");
      var btn = event && (event.currentTarget || event.target);
      state._lastPressedButton = (btn && btn.tagName === "BUTTON") ? btn : null;
      setBusy(true, __(busyKey));
      status(node, __(busyKey), "busy");
      try {
        var result = await post(path, Object.assign({ city: slug }, body || {}));
        if (state.selected !== slug) return;
        if (result.culture) renderCulture(result);
        else await loadCulture(slug);
        status(node, __("city.culture_done"), "ok");
      } catch (err) {
        status(node, err.message, "error");
      } finally {
        setBusy(false);
      }
    };
  }

  // ---------------------------------------------------------- residents

  /* The list is read from the city's own bundle, so it works for a city that
     is not the one the simulator is pointed at. Clicking a resident hands the
     city *and* the id to Agent Studio — an id alone would be ambiguous, since
     every city numbers its residents from 1. */
  function renderAgents() {
    var card = el("cityAgentsCard");
    var node = el("cityAgents");
    var count = el("cityAgentsCount");
    if (!card || !node) return;
    el("cityPager").hidden = true;
    if (!state.detail) {
      card.hidden = true;
      return;
    }
    card.hidden = false;
    if (!state.agents) {
      node.innerHTML = gwHTML('<p class="city-hint">' + esc(__("city.loading")) + "</p>");
      if (count) count.textContent = "";
      return;
    }
    // A failed read must not render as "this city has no residents" — that is
    // a statement about the city, and we do not know it.
    if (state.agents.error) {
      if (count) count.textContent = "";
      node.innerHTML = gwHTML('<p class="city-status is-error">' + esc(state.agents.error) + "</p>");
      return;
    }
    const {offset, matched, limit, agents} = state.agents;
    if (count) count.textContent = __f("ca.count", {matched});
    if (!matched && state.agentsQuery) {
      node.textContent = __("city.no_agents");
      return;
    }
    el("cityPager").hidden = matched <= limit;
    el("cityAgentsPrev").disabled = offset === 0;
    el("cityAgentsNext").disabled = offset + agents.length >= matched;
    el("cityAgentsPage").textContent = (offset + 1) + "–" + (offset + agents.length) + " / " + matched;
    node.innerHTML = gwHTML(agentsView.agentTable(state.agents, function (person) {
      return "/site/dashboard/studio.html?city=" +
        encodeURIComponent(state.agents.city.slug) + "&agent=" + encodeURIComponent(person.id);
    }));
  }

  async function loadAgents(slug, offset = 0) {
    var token = (state.agentsToken += 1);
    state.agents = null;
    renderAgents();
    if (slug == null) return;
    try {
      var payload = await api(
        "/api/city/agents?city=" + encodeURIComponent(slug) + "&limit=50&offset=" + offset +
        (state.agentsQuery ? "&q=" + encodeURIComponent(state.agentsQuery) : "")
      );
      if (token !== state.agentsToken) return; // a newer search already landed
      state.agents = payload;
      el("cityAgents").scrollTop = 0;
    } catch (error) {
      if (token !== state.agentsToken) return;
      state.agents = { city: { slug: slug }, matched: 0, agents: [], error: error.message };
    }
    renderAgents();
  }

  function onAgentsSearch(event) {
    state.agentsQuery = String(event.target.value || "").trim();
    state.agentsToken++;
    el("cityPager").hidden = true;
    clearTimeout(state.agentsTimer);
    // Typing a name should not fire one request per keystroke at a CSV read.
    state.agentsTimer = setTimeout(function () { loadAgents(state.selected); }, 250);
  }

  function render() {
    renderTopMeta();
    renderList();
    renderDetail();
    renderAgents();
  }

  // --------------------------------------------------------------- actions

  function fillPresets() {
    fillOptions(el("cityScale"), state.overview.scales, __("city.scale_auto"));
    for (const id of ["cityPreset", "popPreset"]) {
      fillOptions(el(id), state.overview.presets, __("city.preset_auto"));
    }
  }

  async function loadOverview() {
    const token = ++state.overviewToken;
    const overview = await api("/api/city");
    if (token !== state.overviewToken) return;
    if (!Array.isArray(overview.cities)) throw new Error(__("city.list_error"));
    if (state.overview) window.GAWorldCountries.cityListChanged();
    window.GAWorldPopulation.activeCityChanged(overview.selected);
    state.overview = overview;
    fillPresets();
    render();
    window.CityPopulation.overview(overview);
  }

  async function loadDetail(slug) {
    const token = ++state.detailToken;
    const switched = slug !== state.selected;
    state.selected = slug;
    state.agentsToken++;
    clearTimeout(state.agentsTimer);
    state.agentsQuery = "";
    state.agents = null;
    el("cityAgentsSearch").value = "";
    el("popReplace").checked = false;
    if (switched) {
      state.detail = null;
      state.mapToken++;
      for (const kind of ["Map", "Knowledge", "Region", "Culture"]) {
        el("city" + kind + "Card").hidden = true;
        const note = el("city" + kind + "Status");
        if (note) status(note, "");
      }
      document.querySelectorAll("#cityWriteForms details").forEach(panel => { panel.open = false; });
      status(el("cityActionStatus"), "");
      render();
    }
    // The empty string selects the default dataset. Null opens the creation form.
    if (slug === null) return;
    const detail = await api("/api/city/detail?city=" + encodeURIComponent(slug));
    if (token !== state.detailToken) return;
    state.detail = detail;
    window.GAWorldCityViews.citySelected(slug, detail?.country?.id || "");
    render();
    loadMap(slug);
    loadKnowledge(slug);
    loadRegion(slug);
    loadCulture(slug);
    loadAgents(slug);
  }

  async function transferPopulation(payload) {
    if (state.busy) throw new Error(__("city.working"));
    if (rosterBusy(payload.city)) throw new Error(__("city.enrichment_busy"));
    setBusy(true);
    try {
      const result = await post("/api/city/population", payload);
      // Keep the receipt even if refreshing the catalogue fails after a successful write.
      if (state.selected === payload.city && state.detail) {
        state.detail.population = result.population.total;
        loadAgents(payload.city);
      }
      const entry = state.overview.cities.find(c => c.slug === payload.city);
      if (entry) entry.population = result.population.total;
      try { await loadOverview(); }
      catch (error) {
        render();
        window.CityPopulation.overview(state.overview);
        status(el("cityCreateStatus"), error.message, "error");
      }
      return result;
    } finally {
      setBusy(false);
    }
  }

  function numberOrNull(id) {
    var raw = el(id).value.trim();
    if (!raw) return null;
    var parsed = Number(raw);
    return isFinite(parsed) ? parsed : null;
  }

  /* Creation mode. The two routes ask for different evidence — a name to look
     up, or a description to design from — but produce the same bundle, so only
     the inputs that are meaningless in the other mode are hidden. */
  function setCreateMode(mode) {
    state.createMode = mode === "virtual" ? "virtual" : "real";
    var virtual = state.createMode === "virtual";
    Array.prototype.forEach.call(document.querySelectorAll(".city-mode"), function (button) {
      var active = button.dataset.mode === state.createMode;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-checked", active ? "true" : "false");
    });
    el("cityVirtualFields").hidden = !virtual;
    // Nothing to skip fetching when there is nothing to fetch: an invented
    // city never touches Nominatim or Overpass in the first place.
    el("cityOfflineField").hidden = virtual;
    el("cityNameLabel").textContent = __(virtual ? "city.field_city_name" : "city.field_name");
    el("cityName").placeholder = __(virtual ? "city.virtual_name_ph" : "city.name_ph");
    el("cityCreateNote").textContent = __(virtual ? "city.virtual_note" : "city.create_note");
  }

  function readSketch(file) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () { resolve(String(reader.result || "")); };
      reader.onerror = function () { reject(new Error(__("city.sketch_failed"))); };
      reader.readAsDataURL(file);
    });
  }

  async function onSketchPicked(event) {
    var file = event.target.files && event.target.files[0];
    if (!file) { clearSketch(); return; }
    try {
      state.sketch = await readSketch(file);
      el("citySketchImage").src = gwURL(state.sketch);
      el("citySketchPreview").hidden = false;
    } catch (error) {
      clearSketch();
      status(el("cityCreateStatus"), error.message, "error");
    }
  }

  function clearSketch() {
    state.sketch = "";
    el("citySketch").value = "";
    el("citySketchImage").removeAttribute("src");
    el("citySketchPreview").hidden = true;
  }

  async function onCreate(event) {
    event.preventDefault();
    if (state.busy) return;
    var node = el("cityCreateStatus");
    var name = el("cityName").value.trim();
    if (!name) { status(node, __("city.need_name"), "error"); return; }

    var virtual = state.createMode === "virtual";
    var description = virtual ? el("cityDescription").value.trim() : "";
    // The name alone is not a brief: without either input the server would
    // have nothing to design from and would quietly build a generic city.
    if (virtual && !description && !state.sketch) {
      status(node, __("city.need_brief"), "error");
      return;
    }

    // The submitter is the actual button pressed (forms can be submitted by
    // Enter on any input, so the submit event doesn't always carry it).
    var submitter = event.submitter || event.currentTarget.querySelector("button[type=submit]");
    state._lastPressedButton = submitter;
    var busyMsg = __(
      virtual ? "city.imagining" : (el("cityOffline").checked ? "city.generating" : "city.geocoding")
    );
    setBusy(true, busyMsg);
    status(node, busyMsg, "busy");
    try {
      var result = await post("/api/city/create", {
        name: name,
        scale: el("cityScale").value || null,
        offline: !virtual && el("cityOffline").checked,
        size: Number(el("citySize").value) || 0,
        preset: el("cityPreset").value,
        seed: numberOrNull("citySeed"),
        description: description,
        image: virtual ? state.sketch : "",
      });
      var city = result.city;
      var mode = __(
        city.map_mode === "real" ? "city.mode_real"
          : (virtual ? "city.mode_imagined" : "city.mode_procedural")
      );
      status(node, result.population
        ? __f("city.created_with_pop", {
            name: city.name, mode: mode, count: result.population.total,
          })
        : __f("city.created", { name: city.name, mode: mode }), "ok");
      el("cityCreateForm").reset();
      // reset() leaves a file input's picked file and our copy of it behind.
      clearSketch();
      setCreateMode(state.createMode);
      // reset() snaps every select back to its first option, so re-apply the
      // preferred defaults rather than leaving "aging_community" selected.
      await loadOverview();
      el("citySearch").value = "";
      window.GAWorldCityViews.selectCity(city.slug, true);
    } catch (error) {
      status(node, error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  /* The three "add agents" forms share one submit path: they differ only in
     endpoint and payload, and every one of them ends by refreshing the same
     two views. */
  function agentAction(endpoint, buildPayload, describe) {
    return async function (event) {
      event.preventDefault();
      if (state.busy || !state.detail) return;
      const city = state.detail;
      if (rosterBusy(city.slug)) return reportEnrichment();
      const payload = buildPayload();
      if (payload.replace && !window.confirm(__f("city.confirm_replace", {
        name: city.name, before: city.population, count: Math.max(payload.size, 20),
      }))) return;
      var node = el("cityActionStatus");
      var submitter = event.submitter || event.currentTarget.querySelector("button[type=submit]");
      state._lastPressedButton = submitter;
      setBusy(true, __("city.working"));
      status(node, __("city.working"), "busy");
      try {
        var result = await post(endpoint, Object.assign(
          { city: city.slug }, payload
        ));
        if (payload.replace) {
          window.CityPopulation.reset(city.slug);
          if (state.overview.selected === city.slug) window.GAWorldPopulation.activeCityChanged(city.slug, true);
        }
        if (city.slug !== state.selected) { await loadOverview(); return; }
        el("popReplace").checked = false;
        status(node, "✓ " + describe(result), "ok");
        await loadOverview();
        if (city.slug === state.selected) await loadDetail(city.slug);
      } catch (error) {
        status(node, error.message, "error");
      } finally {
        setBusy(false);
      }
    };
  }

  async function onSelectForRun(payload) {
    if (state.busy) return;
    if (window.GAWorldPopulation.enrichmentBusy()) return reportEnrichment();
    var node = el("cityActionStatus");
    state._lastPressedButton = null;
    setBusy(true);
    try {
      var result = await post("/api/city/select", payload);
      status(node, result.selected
        ? __f("city.will_use", { name: result.selected })
        : __("city.restored_default"), "ok");
      await loadOverview();
      await loadDetail(state.selected);
    } catch (error) {
      status(node, error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function onDelete() {
    if (state.busy || !state.detail) return;
    const slug = state.detail.slug;
    if (rosterBusy(slug)) return reportEnrichment();
    if (!window.confirm(__f("city.confirm_delete", { name: state.detail.name }))) {
      return;
    }
    var node = el("cityActionStatus");
    state._lastPressedButton = el("cityDeleteBtn") || null;
    setBusy(true, __("city.deleting", "删除中…"));
    try {
      await post("/api/city/delete", { city: slug });
      window.CityPopulation.reset(slug);
      window.GAWorldCityViews.selectCity(null);
      status(el("cityCreateStatus"), __("city.deleted"), "ok");
      await loadOverview();
    } catch (error) {
      status(node, error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  // ------------------------------------------------------------------ init

  function bind() {
    el("cityCreateForm").addEventListener("submit", onCreate);
    Array.prototype.forEach.call(document.querySelectorAll(".city-mode"), function (button) {
      button.addEventListener("click", function () { setCreateMode(button.dataset.mode); });
    });
    el("citySketch").addEventListener("change", onSketchPicked);
    el("citySketchClear").addEventListener("click", clearSketch);
    el("cityKnowledgeRebuild").addEventListener(
      "click", knowledgeAction("/api/city/knowledge", {}, "city.knowledge_building"));
    el("cityKnowledgeOffline").addEventListener(
      "click", knowledgeAction("/api/city/knowledge", { offline: true }, "city.knowledge_building"));
    el("cityNewsRefresh").addEventListener(
      "click", knowledgeAction("/api/city/news", { force: true }, "city.news_fetching"));
    el("cityRegionRebuild").addEventListener(
      "click", regionAction("/api/city/region", {}, "city.region_building"));
    el("cityCultureRebuild").addEventListener(
      "click", cultureAction("/api/city/culture", {}, "city.culture_building"));

    el("cityList").addEventListener("click", function (event) {
      var item = event.target.closest(".city-item");
      if (item) {
        status(el("cityCreateStatus"), "");
        window.GAWorldCityViews.selectCity(item.dataset.slug, true);
      }
    });

    el("citySearch").addEventListener("input", renderList);
    el("citySort").addEventListener("change", renderList);
    el("cityNew").onclick = () => {
      status(el("cityCreateStatus"), "");
      window.GAWorldCityViews.selectCity(null);
      el("cityName").focus();
    };
    el("cityAgentsPrev").onclick = () => loadAgents(state.selected, Math.max(0, state.agents.offset - state.agents.limit));
    el("cityAgentsNext").onclick = () => loadAgents(state.selected, state.agents.offset + state.agents.limit);
    el("cityAgentsSearch").addEventListener("input", onAgentsSearch);

    el("cityPopForm").addEventListener("submit", agentAction(
      "/api/city/population",
      function () {
        return {
          size: Number(el("popSize").value) || 0,
          preset: el("popPreset").value,
          replace: el("popReplace").checked,
        };
      },
      function (result) {
        var pop = result.population;
        var note = pop.added !== pop.requested
          ? __f("city.pop_clamped", { requested: pop.requested }) : "";
        return __f("city.pop_added", { added: pop.added, total: pop.total, note: note });
      }
    ));

    el("cityAgentForm").addEventListener("submit", agentAction(
      "/api/city/agent",
      function () {
        return {
          name: el("agentName").value.trim(),
          age: Number(el("agentAge").value),
          gender: el("agentGender").value,
          job: el("agentJob").value.trim() || undefined,
        };
      },
      function (result) {
        return __f("city.agent_joined", {
          name: result.agent.name, residence: result.agent.residence,
        });
      }
    ));

    el("cityMigrateForm").addEventListener("submit", agentAction(
      "/api/city/migrate",
      function () {
        return {
          agent_id: Number(el("migrateId").value),
          from_city: el("migrateFrom").value || undefined,
          rehome: el("migrateRehome").checked,
        };
      },
      function (result) {
        return __f("city.agent_migrated", {
          source: result.agent.source_id, id: result.agent.id,
        });
      }
    ));
  }

  async function openCityInView(slug, focusDetail, refreshAffiliation) {
    try {
      if (refreshAffiliation) {
        var detail = await api("/api/city/detail?city=" + encodeURIComponent(slug));
        if (state.selected === slug) { state.detail = detail; renderDetail(); }
      } else if ((state.detail?.slug ?? null) !== slug || state.selected !== slug) {
        await loadDetail(slug);
      }
      if (focusDetail && state.selected === slug && !el("cityPane").hidden) {
        var card = el("cityDetailCard");
        card.tabIndex = -1;
        card.focus();
      }
    } catch (error) {
      status(el("cityCreateStatus"), error.message, "error");
    }
  }

  async function init() {
    bind();
    setCreateMode("real");
    window.CityPopulation.init(transferPopulation);
    window.GAWorldCityViews.init(openCityInView, () => state.selected, window.CityPopulation.update);
    try {
      const me = await api("/api/auth/me");
      state.admin = me.mode === "single" || me.user?.role === "admin";
      state.canCreate = state.admin || Boolean(me.user?.can_create_city);
    } catch (_) { /* The public catalogue can still be browsed. */ }
    try {
      await loadOverview();
    } catch (error) {
      el("cityList").textContent = __("city.list_error");
      status(el("cityCreateStatus"), error.message, "error");
      window.CityPopulation.overview({cities: [], failed: true});
    }
  }

  /* Every label here is drawn from JS, so the language switch has to redraw.
     The two <select> placeholders are rebuilt through loadOverview() because
     fillOptions() bakes the placeholder text in at build time. Transient status
     messages are left alone: re-translating "✓ 已删除" after the fact would be
     rewriting a record of something that already happened. */
  document.addEventListener("locale-changed", function () {
    // The three labels setCreateMode writes depend on the mode, so data-i18n
    // alone cannot restore them — they have to be re-applied for the mode.
    setCreateMode(state.createMode);
    if (!state.overview) return;
    fillPresets();
    render();
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
