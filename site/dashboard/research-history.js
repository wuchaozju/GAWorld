/* One filter for the three independently refreshed lists in the plan pane. */
(function () {
  "use strict";
  const search = document.getElementById("rwHistorySearch");
  const status = document.getElementById("rwHistoryStatus");
  const clear = document.getElementById("rwHistoryClear");
  const count = document.getElementById("rwHistoryCount");
  const groups = Array.from(document.querySelectorAll("[data-history-group]"));

  function normalize(value) {
    return String(value || "").normalize("NFKC").trim().toLowerCase();
  }

  function filterStatus(value) {
    if (value === "reported") return "done";
    if (value === "draft") return "protocol";
    return value;
  }

  function statusLabel(value) {
    const option = Array.from(status.options).find(option => option.value === filterStatus(value));
    return option ? option.textContent : value;
  }

  function filter(list, items, statusOf) {
    const query = normalize(search.value);
    const selected = status.value;
    const active = Boolean(query || selected);
    const matches = active ? items.filter(item =>
      (!selected || filterStatus(statusOf(item)) === selected) &&
      (!query || normalize(item.title).includes(query) || normalize(item.id).includes(query))
    ) : items;
    const group = list.closest("[data-history-group]");
    group.hidden = active && matches.length === 0;
    group.dataset.matches = matches.length;
    feedback();
    return matches;
  }

  function feedback() {
    const active = Boolean(normalize(search.value) || status.value);
    clear.hidden = !active;
    let message = "";
    if (active && groups.every(group => group.hasAttribute("data-matches"))) {
      const n = groups.reduce((sum, group) => sum + Number(group.dataset.matches), 0);
      if (!n) message = window.__("research.history_no_match", "没有匹配的历史记录。");
      else if (n === 1) message = window.__("research.history_one", "找到 1 条记录");
      else message = window.__f("research.history_matches", {n});
    }
    if (count.textContent !== message) count.textContent = message;
  }

  function changed() {
    document.dispatchEvent(new Event("research-history-filter"));
    feedback();
  }

  search.addEventListener("input", changed);
  status.addEventListener("change", changed);
  document.getElementById("rwHistoryShortcut").addEventListener("click", () => search.focus());
  clear.addEventListener("click", () => {
    search.value = "";
    status.value = "";
    changed();
    search.focus();
  });
  window.GAWorldResearchHistory = {filter, statusLabel};
})();
