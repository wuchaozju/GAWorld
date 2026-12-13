/* Per-city drafts stay separate even when two residents share an ID. */
const ResidentModels = (() => {
  "use strict";

  const panel = document.getElementById("residentModels");
  const rows = document.getElementById("residentModelRows");
  const search = document.getElementById("residentModelSearch");
  const clear = document.getElementById("clearResidentModels");
  const more = document.getElementById("moreResidentModels");
  const count = document.getElementById("residentModelCount");
  const editor = document.getElementById("residentModelEditor");
  const cityNote = document.getElementById("modelCityNote");
  const drafts = new Map();
  const batchSize = 40;
  let savedCity, llm, lastView, lastRoster, limit = batchSize;

  function provider(entry) {
    return typeof entry === "string" ? entry : entry?.provider || "";
  }

  function restore(city, config) {
    llm = config || {};
    savedCity = city;
    drafts.clear();
    const saved = { ...llm.city_agents, [city]: llm.routing?.agents || {} };
    for (const [slug, pins] of Object.entries(saved)) {
      drafts.set(slug, Object.fromEntries(Object.entries(pins).map(([id, entry]) => [id, provider(entry)])));
    }
    search.value = "";
    limit = batchSize;
    lastView = null;
  }

  function draft() {
    const city = els.citySelect.value;
    if (!drafts.has(city)) drafts.set(city, {});
    return drafts.get(city);
  }

  function assignments(ids) {
    const routes = draft();
    return Object.fromEntries(ids.filter(id => routes[id]).map(id => [id, routes[id]]));
  }

  function problem(ids) {
    const routes = draft();
    const id = ids.find(id => routes[id] && !llm?.providers?.includes(routes[id]));
    return id == null ? null : { field: "residentModels", issue: "sim.model_invalid", params: { id } };
  }

  function render(roster, people, locked) {
    editor.disabled = locked;
    if (!llm) return;
    const routes = draft();
    const ids = roster.ids;
    const assigned = ids.filter(id => routes[id]).length;
    count.textContent = assigned ? __f("sim.models_assigned", { count: assigned }) : __("sim.models_unassigned");
    clear.hidden = !assigned;
    cityNote.hidden = savedCity === els.citySelect.value || !Object.keys(llm.routing?.agents || {}).length;
    search.hidden = ids.length <= 8;
    const query = search.hidden ? "" : search.value.trim().toLowerCase();
    const defaultName = els.defaultProviderSelect.value;
    const view = JSON.stringify([window.getLocale(), els.citySelect.value, ids, defaultName, query, limit]);
    // Status polls must not tear down a focused selector. Large rosters only
    // need options when expanded, and search always covers the whole roster.
    if (!panel.open || (lastView === view && lastRoster === people)) return;
    lastView = view;
    lastRoster = people;
    const byId = new Map((people || []).map(person => [Number(person.id), person.name]));
    const matched = ids.filter(id => !query || String(id).includes(query) ||
      String(byId.get(id)).toLowerCase().includes(query));
    const fragment = document.createDocumentFragment();
    for (const id of matched.slice(0, limit)) {
      const label = document.createElement("label");
      const name = document.createElement("span");
      const number = document.createElement("small");
      number.textContent = "#" + id + " ";
      name.append(number, byId.get(id) || "");
      name.title = name.textContent;
      const select = document.createElement("select");
      select.dataset.residentId = id;
      select.setAttribute("aria-label", name.textContent);
      const selected = routes[id] || "";
      select.add(new Option(__f("sim.model_auto", { name: providerLabel(defaultName) }), ""));
      for (const key of llm.providers || []) {
        const pin = (savedCity === els.citySelect.value ? llm.routing?.agents : llm.city_agents?.[els.citySelect.value])?.[id];
        const model = (pin?.provider === key && pin.model) || llm.models?.[key];
        const suffix = model && model !== key ? " · " + model : "";
        select.add(new Option(providerLabel(key) + suffix, key));
      }
      if (selected && !llm.providers?.includes(selected)) {
        select.add(new Option(__f("sim.model_unavailable", { name: selected }), selected));
      }
      select.value = selected;
      styleSelection(select);
      label.append(name, select);
      fragment.append(label);
    }
    if (!matched.length) fragment.append(__("sim.no_models_match"));
    rows.replaceChildren(fragment);
    more.hidden = matched.length <= limit;
  }

  function styleSelection(select) {
    select.classList.toggle("assigned", Boolean(select.value));
    select.title = select.selectedOptions[0].textContent;
  }

  panel.addEventListener("toggle", () => syncRunButtons());
  search.addEventListener("input", () => { limit = batchSize; });
  rows.addEventListener("change", event => {
    const select = event.target;
    const id = select.dataset.residentId;
    if (!id) return;
    if (select.value) draft()[id] = select.value;
    else delete draft()[id];
    styleSelection(select);
  });
  clear.addEventListener("click", () => {
    const routes = draft();
    for (const id of selection().ids) delete routes[id];
    lastView = null;
    syncRunButtons();
  });
  more.addEventListener("click", () => {
    limit += batchSize;
    syncRunButtons();
    rows.querySelectorAll("select")[limit - batchSize]?.focus();
  });

  return { restore, render, assignments, draft, problem, provider };
})();
