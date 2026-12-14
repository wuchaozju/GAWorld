
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
// Unified console shell: hosts the GAWorld apps as views in a grouped sidebar.
// Each app is an independent same-origin page loaded in its own iframe. Frames
// are created on first visit and kept alive (hidden, not destroyed) so each app
// preserves its state when you switch away and back.
//
// The sidebar markup (index.html) owns the grouping and order; TABS here only
// maps a view id to the page it loads, and TABS[0] is the default view.
(function () {
  "use strict";

  var TABS = [
    { id: "dashboard", src: "/dashboard" },
    { id: "resident-feed", src: "/site/dashboard/resident-feed.html" },
    { id: "job-board", src: "/site/dashboard/job-board.html" },
    { id: "city", src: "/site/dashboard/city.html" },
    { id: "analytics", src: "/site/dashboard/analytics.html" },
    // Legacy id kept routable: the homepage still links /console#simviz.
    { id: "simviz", src: "/site/dashboard/analytics.html" },
    { id: "studio", src: "/site/dashboard/studio.html" },
    { id: "organizations", src: "/site/dashboard/organizations.html" },
    { id: "background", src: "/site/dashboard/background.html" },
    { id: "play", src: "/site/dashboard/play.html" },
    { id: "survey", src: "/site/dashboard/survey.html" },
    { id: "research", src: "/site/dashboard/research.html" },
    { id: "fos", src: "/fos/" },
    { id: "collaboration", src: "/site/dashboard/collaboration.html" },
    { id: "games", src: "/site/dashboard/games.html" },
    { id: "external", src: "/site/dashboard/external.html" },
    { id: "admin", src: "/site/dashboard/admin.html" },
    { id: "settings", src: "/site/dashboard/settings.html" },
    { id: "docs", src: "/site/dashboard/docs.html" },
  ];

  var navigation = window.GAWorldNavigation;
  TABS = TABS.concat(navigation.tabs);

  var COLLAPSE_KEY = "gaworld-nav-collapsed";

  var framesEl = document.getElementById("frames");
  var loadingEl = document.getElementById("frameLoading");
  var openNewEl = document.getElementById("openNew");
  var crumbGroupEl = document.getElementById("crumbGroup");
  var crumbViewEl = document.getElementById("crumbView");
  var navToggleEl = document.getElementById("navToggle");
  var backdropEl = document.getElementById("navBackdrop");
  var tabsEl = document.getElementById("tabs");
  var tabButtons = Array.prototype.slice.call(document.querySelectorAll(".tab"));
  var sidebarEl = document.getElementById("sidebar");
  var toolsEl = document.getElementById("consoleTools");
  var toolsSummary = toolsEl.querySelector("summary");
  var drawerBackground = [framesEl, document.querySelector(".console-bar .brand"), crumbGroupEl.parentElement,
    document.getElementById("worldChip"), document.querySelector(".bar-right")];
  var phone = window.matchMedia("(max-width: 860px)");

  var frames = {}; // id -> iframe element (lazily created)
  var loaded = {}; // id -> true once the iframe fired load
  var activeId = null;
  var quickSwitch = window.GAWorldQuickSwitch?.({ tabButtons, labelOf, groupLabelOf, closeTools });

  function buttonById(id) {
    for (var i = 0; i < tabButtons.length; i++) {
      if (tabButtons[i].dataset.tab === id) return tabButtons[i];
    }
    return null;
  }

  function text(key) {
    return typeof window.__ === "function" ? window.__(key) : key;
  }

  function labelOf(btn) {
    var el = btn.querySelector("[data-i18n]");
    return el ? el.textContent.trim() : btn.dataset.tab;
  }

  function groupLabelOf(btn) {
    var group = btn.closest(".nav-group");
    var el = group && group.querySelector(".nav-group-label [data-i18n]");
    return el ? el.textContent.trim() : "";
  }

  function readCollapsed() {
    try { return localStorage.getItem(COLLAPSE_KEY) === "1"; } catch (_) { return false; }
  }

  function writeCollapsed(on) {
    try { localStorage.setItem(COLLAPSE_KEY, on ? "1" : "0"); } catch (_) { /* private mode */ }
  }

  /* ---------------------------------------------------------------- frames */

  function ensureFrame(tab) {
    if (frames[tab.id]) return frames[tab.id];
    var iframe = document.createElement("iframe");
    iframe.src = gwURL(tab.src);
    iframe.title = tab.id;
    iframe.hidden = true;
    iframe.addEventListener("load", function () {
      quickSwitch?.bindFrame(iframe);
      loaded[tab.id] = true;
      syncLoading();
    });
    framesEl.appendChild(iframe);
    frames[tab.id] = iframe;
    return iframe;
  }

  function syncLoading() {
    loadingEl.hidden = !activeId || !!loaded[activeId];
  }

  /* ---------------------------------------------------------------- chrome */

  function isCollapsed() {
    return !phone.matches && document.body.classList.contains("nav-collapsed");
  }

  // Breadcrumb, window title, and the tooltips that stand in for the labels
  // while the rail is collapsed. Re-run on every locale change, because all
  // of it is derived from the translated label text.
  function syncChrome() {
    var btn = buttonById(activeId);
    if (btn) {
      var view = labelOf(btn);
      crumbGroupEl.textContent = groupLabelOf(btn);
      crumbViewEl.textContent = view;
      document.title = "GAWorld Console · " + view;
    }
    var collapsed = isCollapsed();
    tabButtons.forEach(function (b) {
      if (collapsed) b.title = labelOf(b);
      else b.removeAttribute("title");
    });
    var toggleKey = phone.matches
      ? "console.menu"
      : (collapsed ? "console.expand_nav" : "console.collapse_nav");
    // Keep data-i18n-title in step so the next applyTranslations() agrees;
    // until the locale file has loaded, __() echoes the key, so leave the
    // markup's own title in place rather than showing "console.menu".
    navToggleEl.setAttribute("data-i18n-title", toggleKey);
    var toggleText = text(toggleKey);
    if (toggleText !== toggleKey) navToggleEl.title = toggleText;
    var expanded = phone.matches
      ? document.body.classList.contains("nav-open")
      : !collapsed;
    navToggleEl.setAttribute("aria-expanded", expanded ? "true" : "false");
    if (toggleText !== toggleKey) navToggleEl.setAttribute("aria-label", toggleText);
    sidebarEl.inert = phone.matches && !expanded;
  }

  function setCollapsed(on) {
    document.body.classList.toggle("nav-collapsed", on);
    writeCollapsed(on);
    syncChrome();
  }

  function closeTools(restoreFocus) {
    var wasOpen = toolsEl.open;
    toolsEl.open = false;
    if (wasOpen && restoreFocus) toolsSummary.focus();
  }

  function focusTab(button) {
    tabButtons.forEach(function (btn) { btn.tabIndex = btn === button ? 0 : -1; });
    button.focus();
  }

  function openDrawer() {
    closeTools(false);
    document.body.classList.add("nav-open");
    backdropEl.hidden = false;
    drawerBackground.forEach(function (el) { el.inert = true; });
    syncChrome();
    var selected = buttonById(activeId);
    if (!selected || selected.closest("[hidden]")) {
      selected = tabButtons.find(function (btn) { return !btn.closest("[hidden]"); });
    }
    if (selected) focusTab(selected);
  }

  function closeDrawer() {
    var wasOpen = document.body.classList.contains("nav-open");
    document.body.classList.remove("nav-open");
    backdropEl.hidden = true;
    drawerBackground.forEach(function (el) { el.inert = false; });
    syncChrome();
    if (wasOpen) navToggleEl.focus();
  }

  /* -------------------------------------------------------------- activate */

  function activate(id) {
    var tab = navigation.resolve(id, TABS);
    var studioRun = tab.id === "dashboard" && new URL(tab.src, location.href).searchParams.has("studioRun");
    activeId = tab.id;
    var existing = frames[tab.id];
    // Preserve loaded views unless this hash requests a different page or query.
    var settingsLink = tab.id === "settings" && id.startsWith("settings?") && existing?.hidden;
    if (existing && (settingsLink || (existing.dataset.route || existing.getAttribute('src')) !== gwURL(tab.src))) {
      var nextRoute = gwURL(tab.src);
      var nextUrl = new URL(nextRoute, location.href);
      // Switch panes in place so the current document keeps unsaved edits.
      if (["city", "external", "settings", "organizations"].includes(tab.id) && existing.contentDocument?.URL &&
          new URL(existing.contentDocument.URL).pathname === nextUrl.pathname) {
        existing.dataset.route = nextRoute;
        existing.dataset.hash = id;
        var routeType = "gaworld-" + tab.id + "-route";
        existing.contentWindow.postMessage({type: routeType, query: nextUrl.search}, location.origin);
      } else {
        delete existing.dataset.route;
        delete existing.dataset.hash;
        loaded[tab.id] = false;
        existing.src = nextRoute;
      }
    }
    var frame = ensureFrame(tab);
    // Reuse deep-linked views (e.g. a Studio interview with an unsent
    // question) on later sidebar and search visits. Explicit URLs still win.
    if (id.startsWith(tab.id + "?") && !studioRun) frame.dataset.hash = id;
    if (studioRun) {
      // A Studio launch refreshes even a cached dashboard. Keep ordinary tab
      // switches on that fresh document and consume the one-time launch route.
      frame.dataset.route = gwURL("/dashboard");
      history.replaceState(history.state, "", "#dashboard");
    }
    Object.keys(frames).forEach(function (key) {
      if (key === "analytics" && key !== tab.id && !frames[key].hidden) {
        frames[key].contentWindow.postMessage({type: "gaworld-results-hidden"}, location.origin);
      }
      frames[key].hidden = key !== tab.id;
    });
    tabButtons.forEach(function (btn) {
      var on = btn.dataset.tab === tab.id;
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
      btn.tabIndex = on ? 0 : -1; // roving tabindex: one tab stop for the list
    });
    openNewEl.setAttribute("href", frames[tab.id].dataset.route || gwURL(frames[tab.id].getAttribute("src")));
    quickSwitch?.visit(tab.id);
    syncLoading();
    if (phone.matches) closeDrawer(); else syncChrome();
  }

  function syncViewRoute(id, source, query, push) {
    var frame = frames[id];
    if (!frame || source !== frame.contentWindow || typeof query !== "string") return;
    var route = id + (query ? "?" + query : "");
    frame.dataset.hash = route;
    frame.dataset.route = gwURL(navigation.resolve(route, TABS).src);
    if (activeId !== id) return;
    openNewEl.href = frame.dataset.route;
    if (location.hash !== "#" + route) {
      if ((id === "city" || id === "organizations") && push) history.pushState(history.state, "", "#" + route);
      else history.replaceState(history.state, "", "#" + route);
    }
  }

  window.addEventListener("message", function (event) {
    if (event.origin !== location.origin) return;
    var type = event.data?.type;
    var id = type === "gaworld-results-view" ? "analytics" : type === "gaworld-research-tool" ? "research" : type === "gaworld-city-view" ? "city" : type === "gaworld-external-view" ? "external" : null;
    if (id) syncViewRoute(id, event.source, event.data.query, event.data.push);
  });

  function currentTabId() {
    var hash = navigation.canonicalHash(location.hash);
    if (location.hash && location.hash !== "#" + hash) history.replaceState(history.state, "", "#" + hash);
    if (/^simviz(?:\?|$)/.test(hash)) { hash = hash.replace(/^simviz/, 'analytics'); history.replaceState(null, '', gwURL('#' + hash)); }
    if (hash === 'worlds') { history.replaceState(null, '', gwURL('#research?tab=worlds')); hash = 'research?tab=worlds'; }
    return hash;
  }

  function openView(id) {
    // Search and child links can open the population pane from the city being edited.
    if (id === "population" && frames.city) {
      var cityRoute = frames.city.dataset.route || frames.city.getAttribute("src");
      var params = new URL(cityRoute, location.href).searchParams;
      if (params.has("city")) id += "?" + new URLSearchParams({city: params.get("city")});
    }
    id = navigation.canonicalHash(id);
    if ("#" + id === location.hash) activate(id);
    else location.hash = id;
  }

  // Same-origin child views use this to navigate without nesting another shell.
  window.GAWorldConsole = {
    worldReady: null, open: openView,
    organizationView: function (source, query, push) { syncViewRoute("organizations", source, query, push); },
    cityView: function (source, query, push) { syncViewRoute("city", source, query, push); }
  };

  /* ---------------------------------------------------------------- wiring */

  tabButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      var id = btn.dataset.tab;
      var remembered = frames[id] && frames[id].dataset.hash;
      openView(remembered || id);
    });
  });

  // Arrow keys walk the list (it is a vertical tablist); Enter/Space activate,
  // which a <button> already does on its own.
  tabsEl.addEventListener("keydown", function (event) {
    var visibleButtons = tabButtons.filter(function (btn) { return !btn.hidden && !btn.closest("[hidden]"); });
    var index = visibleButtons.indexOf(document.activeElement);
    if (index < 0) return;
    var n = visibleButtons.length;
    var next = null;
    if (event.key === "ArrowDown" || event.key === "ArrowRight") next = (index + 1) % n;
    else if (event.key === "ArrowUp" || event.key === "ArrowLeft") next = (index - 1 + n) % n;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = n - 1;
    if (next === null) return;
    event.preventDefault();
    focusTab(visibleButtons[next]);
  });

  navToggleEl.addEventListener("click", function () {
    if (phone.matches) {
      if (document.body.classList.contains("nav-open")) closeDrawer(); else openDrawer();
    } else {
      setCollapsed(!document.body.classList.contains("nav-collapsed"));
    }
  });

  backdropEl.addEventListener("click", closeDrawer);
  document.getElementById("navClose").addEventListener("click", closeDrawer);
  document.addEventListener("click", function (event) {
    if (!toolsEl.contains(event.target)) closeTools(false);
  });
  toolsEl.addEventListener("click", function (event) {
    if (event.target.closest("a")) closeTools(true);
  });
  toolsEl.addEventListener("focusout", function () {
    setTimeout(function () {
      if (!toolsEl.contains(document.activeElement)) closeTools(false);
    }, 0);
  });
  window.addEventListener("blur", function () {
    setTimeout(function () {
      if (document.activeElement && document.activeElement.tagName === "IFRAME") closeTools(false);
    }, 0);
  });

  document.addEventListener("keydown", function (event) {
    var drawerOpen = document.body.classList.contains("nav-open");
    if (event.key === "Escape") {
      if (drawerOpen) { event.preventDefault(); closeDrawer(); }
      else if (toolsEl.open) { event.preventDefault(); closeTools(true); }
    }
    if (event.key === "Tab" && drawerOpen) {
      var stops = Array.prototype.slice.call(sidebarEl.querySelectorAll("button"))
        .filter(function (el) { return el.tabIndex >= 0 && !el.disabled && el.getClientRects().length; });
      var first = stops[0], last = stops[stops.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    }
  });

  // Crossing the phone breakpoint: the drawer never stays open, and the
  // collapsed rail only means something on a desktop.
  var onPhoneChange = function () {
    var focused = sidebarEl.contains(document.activeElement);
    closeTools(toolsEl.contains(document.activeElement));
    closeDrawer();
    if (phone.matches && focused) navToggleEl.focus();
  };
  if (typeof phone.addEventListener === "function") phone.addEventListener("change", onPhoneChange);
  else if (typeof phone.addListener === "function") phone.addListener(onPhoneChange);

  // Language switch. Each page reads the saved language from localStorage on
  // load (same origin, so the value is shared); the broadcast in i18n.js is
  // what updates the frames that are already open.
  [
    { el: document.getElementById("lang-zh-btn"), locale: "zh-CN" },
    { el: document.getElementById("lang-en-btn"), locale: "en" },
  ].forEach(function (item) {
    if (!item.el) return;
    item.el.addEventListener("click", function () {
      if (typeof window.setLocale === "function") window.setLocale(item.locale);
    });
  });

  document.addEventListener("locale-changed", syncChrome);

  window.addEventListener("hashchange", function () {
    activate(currentTabId());
  });

  if (readCollapsed()) document.body.classList.add("nav-collapsed");
  activate(currentTabId());

  // Accounts mode only: who is signed in, and a way out. In single-user mode
  // /api/auth/me answers {mode: "single"} and the chip stays hidden.
  fetch("/api/auth/me")
    .then(function (resp) { return resp.ok ? resp.json() : null; })
    .then(function (me) {
      quickSwitch?.setAccount(me);
      if (!me || me.mode !== "accounts" || !me.user) return;
      navigation.tabs.filter(function (tab) { return tab.personal && tab.id !== 'moderation' && tab.id !== 'workspace'; }).forEach(function (tab) {
        buttonById(tab.id).hidden = !me.user.id;
      });
      document.getElementById('communityNav').hidden = false;
      document.querySelector('[data-tab="moderation"]').hidden = !(me.user.role === 'admin' || me.user.moderator);
      // Account users start in their existing Dashboard's personal overview.
      if (!location.hash && me.user.id) { history.replaceState(null, '', gwURL('#workspace')); activate('workspace'); }
      document.getElementById('userName').href = gwURL(me.user.id ? '#account' : '#admin');
      document.getElementById("userName").textContent = me.user.nickname;
      // The teacher console is for admins; the server checks the role again.
      var adminTab = document.querySelector('[data-tab="admin"]');
      if (adminTab) adminTab.hidden = me.user.role !== "admin";
      document.getElementById("userChip").hidden = false;
      document.getElementById("logoutBtn").hidden = !me.user.id;  // the token admin has no session
      document.getElementById("logoutBtn").addEventListener("click", function () {
        fetch("/api/auth/logout", { method: "POST" }).then(function () { location.href = gwURL("/login"); });
      });
    })
    .catch(function () {});

  // Worlds (accounts mode only): which world every panel of this browser is
  // looking at. The choice is a server-side cookie, so switching reloads the
  // page and every iframe follows; the server re-checks access each request.
  var worldState = null;

  function postJson(url, body, signal) {
    return fetch(url, {
      method: "POST",
      signal: signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }).then(function (resp) {
      return resp.json().then(function (data) {
        if (!resp.ok) throw new Error(data.error || resp.status);
        return data;
      });
    });
  }

  function worldLabel(w) {
    return w.mine ? w.name : w.name + " · " + w.owner;
  }

  function renderWorlds() {
    if (!worldState) return;
    var select = document.getElementById("worldSelect");
    select.innerHTML = gwHTML("");
    var shared = document.createElement("option");
    shared.value = "";
    shared.textContent = text("world.shared");
    select.appendChild(shared);
    worldState.worlds.forEach(function (w) {
      var option = document.createElement("option");
      option.value = w.id;
      option.textContent = worldLabel(w);
      select.appendChild(option);
    });
    var current = worldState.current;
    select.value = current ? current.id : "";
    var note = document.getElementById("worldCurrentNote");
    if (!current) {
      note.textContent = text(worldState.default_writable ? "world.shared_admin" : "world.shared_note");
    } else if (current.can_write) {
      note.textContent = current.name;
    } else {
      note.textContent = window.__f ? window.__f("world.readonly", { owner: current.owner }) : current.owner;
    }
    document.getElementById("worldOwnerControls").hidden = !(current && current.can_write);
    if (current) document.getElementById("worldVisibility").value = current.visibility;
    document.getElementById("worldChip").hidden = false;
  }

  function loadWorlds() {
    return fetch("/api/worlds")
      .then(function (resp) { return resp.ok ? resp.json() : null; })
      .then(function (data) {
        if (!data || data.mode !== "accounts") return null;
        worldState = data;
        renderWorlds();
        return (data.current || {}).id || "";
      });
  }

  function loadCities() {
    return fetch("/api/config")
      .then(function (resp) { return resp.ok ? resp.json() : { cities: [] }; })
      .then(function (cfg) {
        var select = document.getElementById("worldCity");
        select.innerHTML = gwHTML("");
        var base = document.createElement("option");
        base.value = "";
        base.textContent = text("world.default_city");
        select.appendChild(base);
        (cfg.cities || []).filter(function (c) { return c.population > 0; }).forEach(function (c) {
          var option = document.createElement("option");
          option.value = c.slug;
          option.textContent = c.display_name + " · " + c.population;
          select.appendChild(option);
        });
      });
  }

  function worldError(err) {
    document.getElementById("worldError").textContent = err ? String(err.message || err) : "";
  }

  var worldPicker = document.getElementById("worldSelect");
  var worldManage = document.getElementById("worldManageBtn");
  var switchError = document.getElementById("worldSwitchError");
  var switchErrorTimer;

  function clearSwitchError() {
    clearTimeout(switchErrorTimer);
    if (switchError.contains(document.activeElement)) worldPicker.focus();
    switchError.hidden = true;
    worldPicker.removeAttribute("aria-describedby");
  }

  switchError.querySelector("button").addEventListener("click", clearSwitchError);
  worldPicker.addEventListener("change", async function () {
    var requested = worldPicker.value;
    var focused = document.activeElement === worldPicker;
    // All open frames stay bound to the original world until the reload.
    worldPicker.value = worldState?.current?.id || "";
    if (worldPicker.disabled || requested === worldPicker.value) return;
    clearSwitchError();
    worldPicker.disabled = worldManage.disabled = true;
    var controller = new AbortController();
    var timeout = setTimeout(function () { controller.abort(); }, 15000);
    try {
      var result = await postJson("/api/worlds/select", { id: requested }, controller.signal);
      if (!result?.ok || result.id !== requested) throw new Error();
      location.reload();
    } catch (err) {
      worldPicker.disabled = worldManage.disabled = false;
      document.getElementById("worldSwitchReason").textContent = err.name === "Error" ? err.message : "";
      switchError.hidden = false;
      worldPicker.setAttribute("aria-describedby", "worldSwitchMessage");
      if (focused && document.activeElement === document.body) worldPicker.focus();
      switchErrorTimer = setTimeout(clearSwitchError, 9000);
    } finally {
      clearTimeout(timeout);
    }
  });
  // Distributed nodes (gaworld.cluster): other machines that run part of this
  // world's residents. The status refreshes while the dialog is open.
  var clusterTimer = null;
  var clusterRequest = 0;
  var nodeRows = new Map();

  function fmt(key, params) {
    return window.__f ? window.__f(key, params) : text(key);
  }

  // Use the same ranges the allocation field accepts, even for a large city.
  function residentIds(ids) {
    var sorted = (ids || []).slice().sort((a, b) => a - b);
    var parts = [];
    for (var i = 0; i < sorted.length; i++) {
      var first = sorted[i];
      while (sorted[i + 1] === sorted[i] + 1) i++;
      parts.push(first === sorted[i] ? first : first + "-" + sorted[i]);
    }
    return parts.join(", ");
  }

  function progress(node, names) {
    var parts = [];
    if (node.sim_time && node.sim_day != null) {
      parts.push(fmt("world.node_at", { day: node.sim_day, time: node.sim_time }));
    }
    if (node.waiting_for?.length) {
      var peers = node.waiting_for.map(id => names.get(id) || id);
      parts.push(fmt("world.node_waiting", { names: peers.join(", ") }));
    }
    return parts;
  }

  function nodeState(node, running) {
    if (!node.online) return text("world.node_offline");
    if (running && node.running_agent_ids?.length && node.participating === false &&
        (node.state === "idle" || node.state === "running")) {
      return text("world.node_not_joined");
    }
    var key = "world.node_state_" + node.state;
    var label = text(key);
    return label !== key ? label : text("world.node_online");
  }

  function bindAllocation(mode, input) {
    function sync() {
      input.disabled = mode.value === "auto";
      input.closest("label").hidden = input.disabled;
    }
    mode.addEventListener("change", sync);
    sync();
    return sync;
  }

  function allocationPayload(mode, ids) {
    return mode.value === "auto" ? { allocation: "auto", agent_ids: [] } : { agent_ids: ids };
  }

  function nodeRoster(node, running) {
    var auto = node.allocation === "auto";
    var assigned = residentIds(node.agent_ids);
    var current = running && Array.isArray(node.running_agent_ids) ? residentIds(node.running_agent_ids) : null;
    var preview = residentIds(node.next_agent_ids ?? (running ? node.agent_ids : node.running_agent_ids ?? node.agent_ids));
    var roster = [];
    if (current !== null) {
      roster.push(current ? fmt("world.node_current", { ids: current }) : text("world.node_unscheduled"));
    }
    if (!auto && assigned !== current) {
      roster.push(fmt(current === null ? "world.node_residents" : "world.node_next", { ids: assigned || "—" }));
    }
    if (auto && !node.online) {
      roster.push(text("world.node_auto_offline"));
    } else if (auto || preview !== assigned) {
      roster.push(preview ? fmt("world.node_preview", { ids: preview }) : text("world.node_no_share"));
    }
    return roster.join(" · ");
  }

  // Keep each editor in place across polls so that its draft, focus and
  // selection survive while the rest of the row continues to update.
  function createNodeRow(id) {
    var li = document.getElementById("worldNodeRow").content.firstElementChild.cloneNode(true);
    var title = li.querySelector("strong");
    var edit = li.querySelector(".node-edit");
    var remove = li.querySelector(".node-remove");
    var form = li.querySelector("form");
    var mode = form.querySelector("select");
    var input = form.querySelector("input");
    var syncAllocation = bindAllocation(mode, input);
    var error = form.querySelector('[role="alert"]');
    var saved = li.querySelector('[role="status"]');
    var endpoint = "/api/cluster/nodes/" + encodeURIComponent(id);
    var assigned = "";
    var allocation = "manual";
    li.dataset.nodeId = id;
    title.id = "worldNodeName-" + id;
    li.setAttribute("aria-labelledby", title.id);
    li.querySelectorAll("[data-i18n]").forEach(el => { el.textContent = text(el.dataset.i18n); });
    input.placeholder = text("world.node_agents_ph");

    function editing(open) {
      form.hidden = !open;
      edit.setAttribute("aria-expanded", String(open));
      edit.parentElement.hidden = open;
      saved.textContent = error.textContent = "";
      if (open) {
        mode.value = allocation;
        input.value = assigned;
        syncAllocation();
      }
      (open ? (input.disabled ? mode : input) : edit).focus();
    }
    edit.addEventListener("click", () => editing(true));
    form.querySelector(".node-cancel").addEventListener("click", () => editing(false));
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (mode.disabled) return;
      error.textContent = "";
      var payload = allocationPayload(mode, input.value.trim());
      for (var control of form.elements) control.disabled = true;
      try {
        var result = await postJson(endpoint + "/agents", payload);
        allocation = result.node?.allocation || mode.value;
        assigned = allocation === "auto" ? "" : residentIds(result.node?.agent_ids) || input.value.trim();
        editing(false);
        saved.textContent = text("world.node_saved");
        loadCluster();
      } catch (err) {
        error.textContent = err.message;
      } finally {
        for (var field of form.elements) field.disabled = false;
        syncAllocation();
        if (!form.hidden) (input.disabled ? mode : input).focus();
      }
    });
    remove.addEventListener("click", function () {
      if (!window.confirm(fmt("world.node_remove_confirm", { name: title.textContent }))) return;
      postJson(endpoint + "/delete", {}).then(loadCluster, worldError);
    });

    document.getElementById("worldNodes").appendChild(li);
    return {
      element: li,
      update: function (node, running, names) {
        assigned = residentIds(node.agent_ids);
        allocation = node.allocation === "auto" ? "auto" : "manual";
        title.textContent = node.name || id;
        li.querySelector(".node-allocation").textContent = text(
          allocation === "auto" ? "world.node_auto" : "world.node_manual"
        );
        li.classList.toggle("online", !!node.online && (!running || node.participating !== false));
        li.querySelector(".node-progress").textContent = [nodeState(node, running), ...progress(node, names)].join(" · ");
        li.querySelector(".node-issue").textContent = node.error || "";
        li.querySelector(".node-roster").textContent = nodeRoster(node, running);
      },
    };
  }

  function renderCluster(data) {
    var timeout = document.getElementById("worldSyncTimeout");
    if (document.activeElement !== timeout && data.sync_timeout_seconds != null) {
      timeout.value = data.sync_timeout_seconds;
    }
    var nodes = data.nodes || [];
    var names = new Map(nodes.map(node => [node.id, node.name]));
    nodeRows.forEach(function (row, id) {
      if (!names.has(id)) {
        row.element.remove();
        nodeRows.delete(id);
      }
    });
    names.set("hub", text("world.hub"));
    nodes.forEach(function (node) {
      if (!nodeRows.has(node.id)) nodeRows.set(node.id, createNodeRow(node.id));
      nodeRows.get(node.id).update(node, data.running, names);
    });
    var hub = data.hub || {};
    var hubLine = document.getElementById("worldHubLine");
    var warning = document.getElementById("worldClusterWarning");
    // Older hubs report individual assignments but no aggregate coverage.
    var unserved = data.running ? residentIds(data.unserved_agent_ids ?? nodes
      .filter(node => !node.finished && node.state !== "finished" &&
        (node.online === false || node.participating === false || node.state === "error"))
      .flatMap(node => node.running_agent_ids || [])) : "";
    hubLine.hidden = !nodes.length && !unserved;
    var current = residentIds(hub.agent_ids);
    var preview = residentIds(hub.next_agent_ids ?? hub.agent_ids);
    var parts = [fmt(data.running ? "world.hub_line" : "world.hub_preview", {
      ids: (data.running ? current : preview) || "—",
    })];
    if (data.running) parts.push(...progress(hub, names));
    if (data.running && current !== preview) parts.push(fmt("world.node_preview", { ids: preview || "—" }));
    if (hub.error) parts.push(hub.error);
    hubLine.textContent = parts.join(" · ");
    var issue = unserved ? fmt("world.node_unserved", { ids: unserved }) : "";
    if (nodes.length && (hub.next_agent_ids ?? hub.agent_ids)?.length === 0) {
      issue = [issue, text("world.hub_empty")].filter(Boolean).join(" ");
    }
    if (warning.textContent !== issue) warning.textContent = issue;
    warning.hidden = !issue;
  }

  async function loadCluster() {
    var current = worldState && worldState.current;
    if (!current || !current.can_write) return;
    var request = ++clusterRequest;
    clearTimeout(clusterTimer);
    document.getElementById("worldShareLink").value = location.origin + gwURL("/play/" + current.id);
    var stale = document.getElementById("worldClusterStale");
    try {
      var response = await fetch("/api/cluster", { signal: AbortSignal.timeout?.(15000) });
      if (!response.ok) throw new Error(response.status);
      var data = await response.json();
      if (request !== clusterRequest) return;
      if (data.world?.id && data.world.id !== current.id) throw new Error("World changed");
      renderCluster(data);
      stale.hidden = true;
    } catch (_) {
      if (request === clusterRequest) stale.hidden = false;
    } finally {
      if (request === clusterRequest && document.getElementById("worldDialog").open) {
        clusterTimer = setTimeout(loadCluster, 5000);
      }
    }
  }

  worldManage.addEventListener("click", function () {
    clearSwitchError();
    worldError(null);
    loadCities();
    if (worldState && worldState.current && worldState.current.can_write) {
      fetch("/api/config").then(function (resp) { return resp.json(); }).then(function (cfg) {
        document.getElementById("worldWait").value = (cfg.multiplayer || {}).wait_for_players_seconds || 0;
      });
      document.getElementById("worldNodeCommand").hidden = true;
      loadCluster();
    }
    document.getElementById("worldDialog").showModal();
  });
  document.getElementById("worldDialog").addEventListener("close", function () {
    clusterRequest++;
    clearTimeout(clusterTimer);
    nodeRows.clear();
    document.getElementById("worldNodes").replaceChildren();
    document.getElementById("worldHubLine").hidden = true;
    document.getElementById("worldClusterWarning").hidden = true;
    document.getElementById("worldClusterStale").hidden = true;
    document.getElementById("worldNodeCommandText").textContent = "";
  });
  document.getElementById("worldCloseBtn").addEventListener("click", function () {
    document.getElementById("worldDialog").close();
  });
  document.getElementById("worldShareLink").addEventListener("focus", function (event) {
    event.target.select();
  });
  document.getElementById("worldSyncTimeout").addEventListener("change", function (event) {
    postJson("/api/config", { cluster: { sync_timeout_seconds: Number(event.target.value) || 0 } })
      .then(function () { worldError(null); }, worldError);
  });
  var newMode = document.getElementById("worldNodeAllocation");
  var newAgents = document.getElementById("worldNodeAgents");
  bindAllocation(newMode, newAgents);
  document.getElementById("worldNodeAdd").addEventListener("click", function () {
    var button = document.getElementById("worldNodeAdd");
    if (!newAgents.reportValidity()) return;
    button.disabled = true;
    postJson("/api/cluster/nodes", {
      name: document.getElementById("worldNodeName").value.trim(),
      ...allocationPayload(newMode, newAgents.value),
    }).then(function (data) {
      button.disabled = false;
      worldError(null);
      document.getElementById("worldNodeName").value = "";
      newAgents.value = "";
      document.getElementById("worldNodeCommandText").textContent =
        "python -m gaworld.cluster join " + location.origin + (window.GAWorldURL ? window.GAWorldURL.prefix : "") + " --token " + data.token;
      document.getElementById("worldNodeCommand").hidden = false;
      return loadCluster();
    }, function (err) {
      button.disabled = false;
      worldError(err);
    });
  });
  document.getElementById("worldCreateForm").addEventListener("submit", function (event) {
    event.preventDefault();
    var button = document.getElementById("worldCreateBtn");
    button.disabled = true;
    postJson("/api/worlds/create", {
      name: document.getElementById("worldName").value.trim(),
      city: document.getElementById("worldCity").value,
    }).then(function () { location.reload(); }, function (err) {
      button.disabled = false;
      worldError(err);
    });
  });
  document.getElementById("worldVisibility").addEventListener("change", function (event) {
    var current = worldState && worldState.current;
    if (!current) return;
    postJson("/api/worlds/" + current.id + "/visibility", { visibility: event.target.value })
      .then(loadWorlds, worldError);
  });
  document.getElementById("worldWait").addEventListener("change", function (event) {
    postJson("/api/config", { multiplayer: { wait_for_players_seconds: Number(event.target.value) || 0 } })
      .then(function () { worldError(null); }, worldError);
  });
  document.getElementById("worldDeleteBtn").addEventListener("click", function () {
    var current = worldState && worldState.current;
    if (!current || !window.confirm(text("world.delete_confirm"))) return;
    postJson("/api/worlds/" + current.id + "/delete", {}).then(function () { location.reload(); }, worldError);
  });
  document.addEventListener("locale-changed", renderWorlds);
  window.GAWorldConsole.worldReady = loadWorlds();
  window.GAWorldConsole.worldReady.catch(function () {});
})();
