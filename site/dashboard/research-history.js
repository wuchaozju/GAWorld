/* Search all three inventories. Type counts follow the query and status, so
   switching type never requires clearing either field. */
(function () {
  "use strict";
  const search = document.getElementById("rwHistorySearch");
  const status = document.getElementById("rwHistoryStatus");
  const clear = document.getElementById("rwHistoryClear");
  const count = document.getElementById("rwHistoryCount");
  const groups = Array.from(document.querySelectorAll("[data-history-group]"));
  const types = Array.from(document.querySelectorAll("#rwHistoryTypes button"));
  const scroll = document.querySelector(".rw-library-list");
  let kind = "";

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
    const matches = items.filter(item =>
      (!selected || filterStatus(statusOf(item)) === selected) &&
      (!query || normalize(item.title).includes(query) || normalize(item.id).includes(query))
    );
    const group = list.closest("[data-history-group]");
    group.dataset.matches = matches.length;
    group.hidden = !matches.length || Boolean(kind && kind !== group.dataset.historyGroup);
    feedback();
    return matches;
  }

  function feedback() {
    const active = Boolean(kind || normalize(search.value) || status.value);
    clear.hidden = !active;
    const totals = {};
    for (const group of groups) totals[group.dataset.historyGroup] = Number(group.dataset.matches);
    totals[""] = Object.values(totals).reduce((a, b) => a + b, 0);
    for (const button of types) {
      button.setAttribute("aria-pressed", String(kind === button.dataset.kind));
      const n = totals[button.dataset.kind];
      button.querySelector("b").textContent = Number.isFinite(n) ? n : "…";
    }
    const n = totals[kind];
    let message = "";
    if (groups.some(group => group.dataset.failed)) {
      message = window.__("research.history_unavailable", "部分记录暂时无法加载。");
    } else if (n === 0) {
      message = active ? window.__("research.history_no_match", "没有匹配的历史记录。") :
        window.__("research.history_empty", "这里会列出已保存的方案、研究和实验批次。");
    } else if (active && Number.isFinite(n)) {
      message = n === 1 ? window.__("research.history_one", "找到 1 条记录") :
        window.__f("research.history_matches", {n});
    }
    if (count.textContent !== message) count.textContent = message;
  }

  function changed() {
    document.dispatchEvent(new Event("research-history-filter"));
    scroll.scrollTop = 0;
    feedback();
  }

  types.forEach(button => button.addEventListener("click", () => {
    kind = button.dataset.kind;
    changed();
  }));
  search.addEventListener("input", changed);
  status.addEventListener("change", changed);
  document.getElementById("rwHistoryShortcut").addEventListener("click", () => search.focus());
  clear.addEventListener("click", () => {
    search.value = "";
    status.value = "";
    kind = "";
    changed();
    search.focus();
  });
  window.GAWorldResearchHistory = {filter, statusLabel, feedback};
})();
