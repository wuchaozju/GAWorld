/* A saved rule keeps its original evidence. Only rule text may enter a new task. */
window.createGovernanceLibrary = helpers => {
  "use strict";
  const {$, t, fmt, api, node, perform, openRun, transfer, prepare, repeat, estimate, valueText, interaction} = helpers;
  const selected = new Set();
  let entries = [], bundle = [], limit = 4;
  const byId = id => entries.find(e => e.id === id);
  const chosen = () => [...selected].map(byId).filter(Boolean);
  const button = (label, handler) => {
    const el = node("button", label, "btn ghost");
    el.type = "button";
    el.onclick = handler;
    return el;
  };
  const name = e => e.scenario_title + " · " + e.title;
  const guidance = e => e.guidance || e.rule;
  const evidence = e => {
    const box = node("details", undefined, "gov-evidence");
    const primary = e.metrics[0];
    const change = m => valueText(m.unit, m.delta, true);
    const head = node("summary");
    head.append(node("strong", name(e)), node("span", [t(e.mode), primary.label + " " + change(primary)].join(" · ")));
    box.append(head, node("p", e.rule, "gov-rule"), node("p", [
      e.provider, e.mode === "llm" && (e.model || t("unversioned")),
      fmt("meta", {size:e.team_size, trials:e.trials, seed:e.seed, decisions:e.decisions}),
    ].filter(Boolean).join(" · "), "rw-hint"));
    if (e.note) box.append(node("p", e.note, "gov-note"));
    if (guidance(e) !== e.rule) box.append(node("p", t("guidance") + " · " + guidance(e), "gov-note"));
    box.append(node("p", e.setup), node("p", t("control") + " · " + e.control_rule));
    if (e.offline) box.append(node("p", e.offline, "rw-hint"));
    const list = node("ul");
    for (const m of e.metrics) {
      const row = node("li", m.label + "  " + valueText(m.unit, m.control) + " → " + valueText(m.unit, m.mean)
        + "  (" + change(m) + ")");
      if (e.adverse.includes(m.key)) row.append(node("strong", " · " + t("adverse"), "gov-error"));
      if (m.interval) row.append(node("small", " · " + fmt("interval", {
        range:m.interval.map(x => valueText(m.unit, x, true)).join(" … ")
      })));
      list.append(row);
    }
    box.append(list);
    if (e.label_effects?.metric) box.append(node("p", interaction(e.label_effects), "gov-note"));
    if (e.failures.length) {
      box.append(node("strong", t("examples")));
      for (const f of e.failures) {
        const m = e.metrics.find(m => m.key === f.metric);
        box.append(node("p", t("seed") + " " + f.seed + " · " + m.label + "  " +
          valueText(m.unit,f.control) + " → " + valueText(m.unit,f.value), "rw-hint"));
      }
    }
    box.append(node("p", e.caveat, "rw-hint"));
    return box;
  };
  function selection() {
    const disable = !selected.size;
    for (const id of ["Apply","Send","Clear"]) $(id).disabled = disable;
    for (const input of $("Shelf").querySelectorAll("input")) {
      input.checked = selected.has(input.value);
      input.disabled = !input.checked && selected.size >= limit;
    }
    $("ShelfNote").textContent = disable ? "" : chosen().map(name).join("  +  ");
  }
  function draw() {
    $("Library").hidden = false;
    $("Count").textContent = String(entries.length);
    $("ShelfHint").textContent = entries.length ? fmt("shelfHint", {limit}) : t("noRules");
    $("LibraryActions").hidden = !entries.length;
    $("Shelf").replaceChildren(...entries.map(e => {
      const item = node("div", undefined, "gov-entry");
      const input = node("input");
      input.type = "checkbox";
      input.value = e.id;
      input.setAttribute("aria-label", fmt("selectRule", {name:name(e)}));
      input.onchange = () => {
        if (input.checked) selected.add(e.id);
        else selected.delete(e.id);
        selection();
      };
      const box = evidence(e);
      const actions = node("div", undefined, "gov-actions");
      if (e.arm !== "custom") actions.append(button(t("repeat"), () => {
        $("Library").open = false;
        bundle = [];
        repeat(e);
      }));
      if (e.source_available) actions.append(button(t("original"), () => perform(async () => {
        $("Library").open = false;
        await openRun(e.run_id, e.arm);
      })));
      else actions.append(node("span", t("missingSource"), "rw-hint"));
      actions.append(button(t("removeRule"), () => {
        if (!window.confirm(t("removeConfirm"))) return;
        perform(async () => {
          await api("/library/" + encodeURIComponent(e.id) + "/delete", {});
          selected.delete(e.id);
          entries = entries.filter(item => item.id !== e.id);
          draw();
          estimate();
        });
      }));
      box.append(actions);
      item.append(input, box);
      return item;
    }));
    selection();
  }
  function showBundle(active) {
    $("Bundle").hidden = !active || !bundle.length;
    if ($("Bundle").hidden) return "";
    const items = bundle.map(byId);
    $("BundleRules").replaceChildren(...items.map(e => node("li", e ? guidance(e) : t("missingRule"))));
    return items.includes(undefined) ? "missingRule" : "";
  }
  $("Clear").onclick = () => { selected.clear(); selection(); };
  $("Detach").onclick = () => { bundle = []; estimate(); $("Custom").focus(); };
  $("Send").onclick = () => {
    const items = chosen();
    transfer(items, $("ShelfNote"));
  };
  $("Apply").onclick = () => {
    bundle = [...selected];
    $("Library").open = false;
    prepare();
  };
  return {
    load(catalog) {
      entries = catalog.library || [];
      limit = catalog.max_library_ids || 4;
      for (const id of selected) if (!byId(id)) selected.delete(id);
      draw();
    },
    draw, showBundle,
    ids: () => [...bundle],
    restore(ids) { bundle = ids ? [...ids] : []; },
    sourceRemoved(runId) {
      for (const e of entries) if (e.run_id === runId) e.source_available = false;
      draw();
    },
    origins(sources = []) {
      $("Origins").hidden = !sources.length;
      $("Sources").replaceChildren(...sources.map(evidence));
    },
    async save(runId, arm, note) {
      const entry = await api("/library", {run_id:runId, arm, note});
      entries.unshift(entry);
      draw();
      $("Note").value = "";
      $("SaveNote").textContent = fmt("saved", {name:name(entry)}) + " ";
      $("SaveNote").append(button(t("library"), () => {
        $("Library").open = true;
        $("Library").scrollIntoView({block:"start"});
        $("Shelf").querySelector("input")?.focus({preventScroll:true});
      }));
    },
  };
};
