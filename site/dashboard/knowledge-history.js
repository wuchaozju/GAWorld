(() => {
  "use strict";
  const el = id => document.getElementById(id);
  const t = key => window.__("knowledge." + key);
  const fmt = (key, args) => window.__f("knowledge." + key, args);
  let firstLoad = true;
  let rows = [], before = null, version = 0, legacyVersion = 0, legacy = null;

  function node(tag, text) {
    const item = document.createElement(tag);
    item.textContent = text;
    return item;
  }

  function disclosure(title) {
    const item = document.createElement("details");
    item.append(node("summary", title));
    return item;
  }

  function render() {
    const entries = rows.map(row => {
      const targets = row.targets;
      const delivered = targets.filter(g => g.status === "delivered");
      const count = list => list.reduce((sum, g) => sum + g.residents.length, 0);
      const status = targets.some(g => g.status === "pending") ? "pending"
        : delivered.length === targets.length ? "done" : delivered.length ? "partial" : "unsent";
      const when = new Date(row.time).toLocaleString(document.documentElement.lang);
      const title = row.materials[0].title;
      const item = disclosure(fmt("summary", {when, title, n: row.materials.length, ok: count(delivered),
        total: count(targets), status: t(status)}));
      item.append(node("p", [row.sender, t(row.mode)].filter(Boolean).join(" · ")));
      const sources = document.createElement("ul");
      for (const m of row.materials) sources.append(node("li", m.title + " · " + m.source));
      item.append(sources);
      for (const target of targets) {
        const result = target.status === "delivered" ? fmt("newRecipients", {n: target.added}) : t(target.status === "failed" ? "unsent" : "pending");
        const group = disclosure(target.label + " · " + fmt("people", {n: target.residents.length}) + " · " + result);
        group.append(node("p", target.residents.map(([id, name]) => name + " #" + id).join(", ")));
        item.append(group);
      }
      return item;
    });
    el("historyRows").replaceChildren(...entries);
    el("historyMore").hidden = before == null;
  }

  async function get(path) {
    const response = await fetch("/api/knowledge/" + path, {cache: "no-store"});
    if (!response.ok) throw Error(t("historyError") + " (HTTP " + response.status + ")");
    return response.json();
  }

  async function load(older = false) {
    const current = ++version;
    el("historyMore").disabled = true;
    el("historyStatus").textContent = t("reading");
    try {
      const result = await get("history" + (older ? "?before=" + before : ""));
      if (version !== current) return;
      rows = older ? rows.concat(result.items) : result.items;
      before = result.next_before;
      render();
      if (firstLoad && !rows.length) el("legacyHistory").open = true;
      firstLoad = false;
      el("historyStatus").textContent = rows.length ? "" : t("historyEmpty");
    } catch (err) {
      if (version === current) el("historyStatus").textContent = err.message;
    } finally {
      if (version === current) el("historyMore").disabled = false;
    }
  }

  function renderLegacy() {
    if (!legacy) return;
    const entries = legacy.map(m => {
      const item = disclosure(m.label + " · " + m.title + " · " + fmt("people", {n: m.count}));
      item.append(node("p", m.source), node("p", m.ids.map(id => "#" + id).join(", ")));
      return item;
    });
    el("legacyRows").replaceChildren(...entries);
    if (!entries.length) el("legacyRows").textContent = t("legacyEmpty");
  }

  async function loadLegacy() {
    const current = ++legacyVersion;
    el("legacyRows").textContent = t("reading");
    try {
      const result = await get("legacy");
      if (current !== legacyVersion) return;
      legacy = result.items;
      renderLegacy();
    } catch (err) {
      if (current === legacyVersion) el("legacyRows").textContent = err.message;
    }
  }

  function refresh() {
    load();
    if (el("legacyHistory").open) loadLegacy();
  }
  el("historyRefresh").onclick = refresh;
  el("historyMore").onclick = () => load(true);
  el("legacyHistory").ontoggle = () => { if (el("legacyHistory").open) loadLegacy(); };
  document.addEventListener("knowledge-delivery", refresh);
  document.addEventListener("locale-changed", refresh);
  load();
})();
