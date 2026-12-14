// Each pane keeps its selected record while another pane is visible. Only the
// active pane contributes record IDs to a link that someone else can reopen.
(function () {
  "use strict";
  const keys = {
    plan: ["plan_id", "design", "study_id", "batch_id"], manuscript: ["manuscript_study"],
    policy: ["policy_mode", "policy_job", "run"], replication: ["rep"], forecast: ["fc"],
    worlds: ["experiment", "resident"], "organization-intelligence": ["comparison", "oi", "oi2", "handover"],
    game: ["session", "seat"], governance: ["gov", "gov_job", "gov_scenario"],
  };
  const allKeys = new Set(Object.values(keys).flat());
  const records = new URLSearchParams(location.search);
  let active = records.get("tab") || (records.has("session") ? "game" : "plan");

  if (active === "manuscript" && !records.has("manuscript_study") && records.has("study_id")) {
    records.set("manuscript_study", records.get("study_id"));
  }

  function write() {
    if (!Object.hasOwn(keys, active)) return;
    const url = new URL(location.href);
    for (const key of allKeys) url.searchParams.delete(key);
    url.searchParams.delete("tab");
    const share = new URLSearchParams();
    if (active !== "plan") share.set("tab", active);
    for (const key of keys[active]) {
      if (records.has(key)) share.set(key, records.get(key));
    }
    for (const [key, value] of share) url.searchParams.set(key, value);
    if (url.href !== location.href) history.replaceState(history.state, "", url);
    if (window.parent !== window && !share.has("seat")) {
      if (url.hash) {
        try { share.set("anchor", decodeURIComponent(url.hash.slice(1))); }
        catch { share.set("anchor", url.hash.slice(1)); }
      }
      window.parent.postMessage({type: "gaworld-research-tool", query: share.toString()}, location.origin);
    }
  }

  window.GAWorldResearchLinks = {
    select(tab) {
      active = tab;
      write();
    },
    update(changes) {
      const changed = Object.entries(changes).filter(([key, value]) => records.get(key) !== (value || null));
      for (const [key, value] of changed) {
        if (value) records.set(key, value);
        else records.delete(key);
      }
      if (changed.some(([key]) => keys[active]?.includes(key))) write();
    },
  };
})();
