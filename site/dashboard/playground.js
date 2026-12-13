// Keep links and descriptions in games.html so the catalogue works without JavaScript.
(function () {
  "use strict";

  const $ = (selector) => document.querySelector(selector);
  const cards = Array.from(document.querySelectorAll(".game-card"));
  const games = new Map(cards.map(card => [card.dataset.game, card]));
  const categories = Array.from(document.querySelectorAll("button[data-group]"));
  const views = Array.from(document.querySelectorAll("button[data-view]"));
  const search = $("#gameSearch");
  const preview = $("#gamePreview");
  const random = $("#randomGame");
  const grid = $(".games-grid");
  let view = "all";
  let group = "all";
  let visible = [];
  let selected = null;

  // Never reuse a shared anonymous list while account identification is pending or fails.
  // Only game IDs go to local storage. No resident IDs, room links or play data.
  let storageKey = null;
  let saved = [];
  let recent = [];
  let identityRequest = 0;

  function validIds(value) {
    return Array.isArray(value) ? [...new Set(value.filter(id => games.has(id)))] : [];
  }

  function loadLists() {
    if (!storageKey) return;
    try {
      const data = JSON.parse(localStorage.getItem(storageKey)) || {};
      saved = validIds(data.saved);
      recent = validIds(data.recent);
    } catch (_) { /* Keep working in memory when storage is unavailable. */ }
  }

  function storeLists() {
    if (!storageKey) return;
    try {
      localStorage.setItem(storageKey, JSON.stringify({ saved, recent }));
    } catch (_) { storageKey = null; }
  }

  async function identify() {
    const request = ++identityRequest;
    let me;
    try {
      const response = await fetch("/api/auth/me", { cache: "no-store" });
      if (!response.ok) return;
      me = await response.json();
    } catch (_) { return; }
    if (request !== identityRequest) return;
    const owner = me?.mode === "single" ? "single"
      : me?.mode === "accounts" && me.user?.id ? "user:" + me.user.id : null;
    if (!owner) return;
    storageKey = "gaworld:playground:v1:" + (window.GAWorldURL?.prefix || "") + ":" + owner;
    const pending = { saved, recent };
    loadLists();
    saved = validIds([...pending.saved, ...saved]);
    recent = validIds([...pending.recent, ...recent]);
    if (pending.saved.length || pending.recent.length) storeLists();
    render();
  }

  function recordOpen(id) {
    loadLists();
    recent = [id, ...recent.filter(item => item !== id)];
    storeLists();
  }

  function track(link, gameId) {
    link.addEventListener("click", () => recordOpen(gameId()));
    link.addEventListener("auxclick", event => {
      if (event.button === 1) recordOpen(gameId());
    });
  }

  function localized(key, args, fallback) {
    const label = __f(key, args);
    return label === key ? fallback : label;
  }

  function updateCard(card) {
    const title = card.querySelector("h2").textContent;
    const active = saved.includes(card.dataset.game);
    const button = card.querySelector(".save-game");
    const action = active ? "playground.remove" : "playground.save";
    button.title = localized(action, { game: title }, (active ? "取消收藏" : "收藏") + title);
    button.setAttribute("aria-label", button.title);
    button.setAttribute("aria-pressed", String(active));
    card.querySelector(".game-info").setAttribute("aria-label",
      localized("playground.detail", { game: title }, title + "的玩法与用量"));
  }

  function render() {
    const ids = view === "saved" ? saved : view === "recent" ? recent : [...games.keys()];
    const terms = search.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const filtered = group !== "all" || terms.length > 0;
    const labels = new Map(categories.map(b => [b.dataset.group, b.textContent]));
    visible = ids.filter(id => {
      const card = games.get(id);
      if (group !== "all" && group !== card.dataset.group) return false;
      const text = [id, labels.get(card.dataset.group), card.querySelector(".game-open").textContent,
        card.querySelector(".game-tagline").textContent, card.querySelector(".rules").textContent]
        .join(" ").toLowerCase();
      return terms.every(term => text.includes(term));
    });

    // Keep DOM order and tab order aligned. Do not detach focused controls on every keystroke.
    for (const [index, id] of ids.entries()) {
      const card = games.get(id);
      if (grid.children[index] !== card) grid.insertBefore(card, grid.children[index]);
    }
    for (const [id, card] of games) {
      card.hidden = !visible.includes(id);
      updateCard(card);
    }
    for (const pane of document.querySelectorAll("[data-pane-set]")) pane.hidden = pane.dataset.paneSet !== view;
    for (const btn of views) btn.setAttribute("aria-pressed", String(btn.dataset.view === view));
    for (const btn of categories) btn.setAttribute("aria-pressed", String(btn.dataset.group === group));
    $('button[data-view="all"] small').textContent = games.size;
    $('button[data-view="saved"] small').textContent = saved.length;
    const empty = ids.length ? "filtered" : view;
    $("#gameEmpty").hidden = visible.length > 0;
    for (const hint of document.querySelectorAll("[data-empty]")) hint.hidden = hint.dataset.empty !== empty;
    $("#browseAll").hidden = ids.length > 0;
    $("#gameCount").textContent = filtered
      ? localized("playground.count", { count: visible.length }, "找到 " + visible.length + " 款游戏") : "";
    $("#resetGames").hidden = !filtered;
    $("#clearRecent").hidden = view !== "recent" || !recent.length;
    random.disabled = !visible.length;
    $("#tutorial").hash = getLocale() === "en" ? "playground-en" : "playground";
    if (preview.open) showPreview(selected);
  }

  function switchView(next) {
    view = next;
    group = "all";
    search.value = "";
    render();
  }

  function showPreview(id) {
    selected = id;
    const card = games.get(id);
    preview.dataset.tone = card.dataset.tone;
    preview.querySelector(".tile use").setAttribute("href", card.querySelector("use").getAttribute("href"));
    $("#previewTitle").textContent = card.querySelector("h2").textContent;
    $("#previewMeta").textContent = card.querySelector(".game-open span").textContent;
    $("#previewRules").textContent = card.querySelector(".rules").textContent;
    $("#previewCost").textContent = card.querySelector(".cost").textContent;
    preview.querySelector("small").hidden = card.dataset.group === "instant";
    $("#previewOpen").href = card.querySelector("a").href;
    $("#reroll").hidden = visible.length <= 1;
    if (!preview.open) preview.showModal();
  }

  function suggest() {
    if (!visible.length) return;
    const pool = visible.length > 1 ? visible.filter(id => id !== selected) : visible;
    showPreview(pool[Math.floor(Math.random() * pool.length)]);
  }

  for (const [id, card] of games) {
    card.append($("#gameActions").content.cloneNode(true));
    track(card.querySelector(".game-open"), () => id);
    card.querySelector(".game-info").addEventListener("click", () => showPreview(id));
    card.querySelector(".save-game").addEventListener("click", () => {
      loadLists();
      const index = visible.indexOf(id);
      saved = saved.includes(id) ? saved.filter(item => item !== id) : [id, ...saved];
      storeLists();
      render();
      if (card.hidden) {
        const next = games.get(visible[index] || visible[index - 1]);
        (next?.querySelector(".save-game") || $('button[data-view="saved"]')).focus();
      }
    });
  }
  track($("#quickGame"), () => "guess");
  track($("#previewOpen"), () => selected);
  random.addEventListener("click", suggest);
  $("#reroll").addEventListener("click", suggest);
  preview.addEventListener("click", event => {
    if (event.target !== preview) return;
    const rect = preview.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right ||
        event.clientY < rect.top || event.clientY > rect.bottom) preview.close();
  });

  for (const btn of views) btn.addEventListener("click", () => switchView(btn.dataset.view));
  for (const btn of categories) btn.addEventListener("click", () => {
    group = btn.dataset.group;
    render();
  });
  $("#resetGames").addEventListener("click", () => {
    switchView(view);
    search.focus();
  });
  $("#browseAll").addEventListener("click", () => {
    switchView("all");
    views[0].focus();
  });
  $("#clearRecent").addEventListener("click", () => {
    loadLists();
    recent = [];
    storeLists();
    switchView("recent");
    $("#browseAll").focus();
  });
  search.addEventListener("input", render);
  document.addEventListener("keydown", event => {
    if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey || event.isComposing ||
        preview.open || event.target === search) return;
    event.preventDefault();
    search.focus();
  });
  document.addEventListener("locale-changed", render);
  window.addEventListener("storage", event => {
    if (storageKey && (!event.key || event.key === storageKey)) {
      loadLists();
      render();
    }
  });
  window.addEventListener("pageshow", event => {
    if (!event.persisted) return;
    // A different account may be signed in when restoring from the back/forward cache.
    preview.close();
    storageKey = null;
    saved = [];
    recent = [];
    render();
    identify();
  });
  $("#discovery").hidden = $(".collections").hidden = random.hidden = false;
  render();
  identify();
})();
