/* Runtime records belong to the selected world, independently of the editable city seeds. */
(() => {
  const panel = document.getElementById("cityLifecycle");
  if (!panel) return;
  const status = panel.querySelector("[role=status]");
  const picker = panel.querySelector("select");
  const details = panel.querySelector("[aria-live]");
  let request = 0;

  function line(text) {
    const p = document.createElement("p");
    p.textContent = text;
    details.append(p);
  }

  async function load(record = false) {
    const sequence = ++request;
    if (!panel.open || panel.hidden) return;
    const id = record && picker.value;
    if (record) details.replaceChildren();
    if (record && !id) return;
    try {
      const response = await fetch("/api/resident-lifecycle" + (id ? "?id=" + encodeURIComponent(id) : ""), {cache: "no-store"});
      if (!response.ok) throw new Error(String(response.status));
      const data = await response.json();
      if (sequence !== request) return;
      if (id) {
        const r = data.resident;
        line([r.name, "#" + r.id, __f("lc.age", {age: r.age}), r.job,
          r.birth_day != null && __f("lc.born", {day: r.birth_day}),
          r.death_day != null && __f("lc.died", {day: r.death_day}),
          r.removed_day != null && __f("lc.removed_day", {day: r.removed_day})].filter(Boolean).join(" · "));
        const relatives = r.family.members.map(m => [m.name, m.agent_id != null ? "#" + m.agent_id : ""].filter(Boolean).join(" "));
        if (relatives.length) line(__f("lc.family", {names: relatives.join(", ")}));
        for (const e of r.health_history) line(__f("lc.event", {day: e.day, kind: __("lc." + e.kind), name: e.label || ""}));
        return;
      }
      const previous = picker.value;
      details.replaceChildren();
      status.textContent = data.day == null ? __("lc.empty") : __f("lc.summary", data);
      picker.replaceChildren(new Option(__("lc.pick"), ""));
      for (const r of data.residents) {
        const state = r.death_day != null ? __("lc.archived") : (r.removed_day != null ? __("lc.removed") : "");
        const name = ["#" + r.id, r.name, state].filter(Boolean).join(" · ");
        picker.add(new Option(name, String(r.id)));
      }
      picker.parentElement.hidden = !data.residents.length;
      picker.value = previous;
      if (picker.value) load(true);
    } catch {
      if (sequence !== request) return;
      if (id) line(__("lc.error"));
      else {
        status.textContent = __("lc.error");
        picker.parentElement.hidden = true;
        details.replaceChildren();
      }
    }
  }

  panel.addEventListener("toggle", () => load());
  picker.addEventListener("change", () => load(true));
  document.addEventListener("locale-changed", () => load());
  window.showLifecyclePanel = visible => {
    if (panel.hidden === !visible) return;
    panel.hidden = !visible;
    picker.replaceChildren();
    picker.parentElement.hidden = true;
    details.replaceChildren();
    status.textContent = "";
    load();
  };
})();
