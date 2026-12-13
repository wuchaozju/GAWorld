(() => {
  "use strict";
  const el = id => document.getElementById(id);
  const t = key => window.__("knowledge." + key);
  const fmt = (key, args) => window.__f("knowledge." + key, args);
  let scopes = [], materials = [], selected = new Map(), checked = new Set();
  let maxMaterials = 0;
  let sending = false, loading = false, reading = false;

  async function api(endpoint, payload) {
    const response = await fetch("/api/knowledge/" + endpoint, payload ? {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)
    } : {});
    const body = await response.json();
    if (!response.ok) throw Error(body.error || String(response.status));
    return body;
  }

  function recipients() {
    const mode = el("mode").value;
    const groups = {};
    for (const scope of scopes) {
      let ids;
      if (mode === "selected") ids = [...(selected.get(scope.id) || [])];
      else if (mode === "all" || scope.id === el("scope").value) ids = scope.agents.map(a => a.id);
      if (ids?.length) groups[scope.id] = ids;
    }
    return groups;
  }

  function update() {
    const groups = recipients();
    const n = Object.values(groups).reduce((sum, ids) => sum + ids.length, 0);
    el("counts").textContent = fmt("counts", {items: checked.size, people: n});
    el("breakdown").textContent = scopes.filter(s => groups[s.id]).map(s => s.label + " (" + groups[s.id].length + ")").join(" · ");
    let hint = maxMaterials ? fmt("limit", {max: maxMaterials}) : "";
    if (!checked.size) hint = t(materials.length ? "checkMaterials" : "needMaterials");
    else if (maxMaterials && checked.size > maxMaterials) hint = fmt("overLimit", {max: maxMaterials});
    else if (!loading && scopes.length && !n) hint = t("needRecipients");
    el("batchLimit").textContent = hint;
    el("send").disabled = sending || loading || reading || !n || !checked.size || checked.size > maxMaterials;
    el("listActions").hidden = materials.length === 0;
    el("toggleMaterials").textContent = t(checked.size === materials.length ? "uncheck" : "checkAll");
    el("clearMaterials").disabled = el("toggleMaterials").disabled = reading || sending;
    el("importFields").disabled = reading || sending;
    el("audienceFields").disabled = loading || sending;
    el("materials").querySelectorAll("input").forEach(input => { input.disabled = sending || reading; });
  }

  function checkbox(label, on, change) {
    const line = document.createElement("label");
    line.className = "check";
    const input = document.createElement("input");
    input.type = "checkbox"; input.checked = on;
    input.addEventListener("change", () => { change(input.checked); el("receipt").textContent = ""; update(); });
    line.append(input, document.createTextNode(label));
    return line;
  }

  function showResidents() {
    const mode = el("mode").value;
    el("scopeField").hidden = mode === "all";
    el("residents").replaceChildren();
    const scope = scopes.find(s => s.id === el("scope").value);
    if (mode === "selected" && scope) {
      const ids = selected.get(scope.id) || new Set();
      selected.set(scope.id, ids);
      for (const a of scope.agents) {
        el("residents").append(checkbox(a.name + " · #" + a.id, ids.has(a.id), on => on ? ids.add(a.id) : ids.delete(a.id)));
      }
    }
    update();
  }

  async function loadTargets() {
    loading = true; update();
    const before = el("scope").value;
    try {
      const data = await api("targets");
      scopes = data.scopes;
      maxMaterials = data.max_materials;
      const options = scopes.map(s => new Option(s.label, s.id));
      el("scope").replaceChildren(...options);
      const active = [before, data.active].find(id => scopes.some(s => s.id === id));
      if (active) el("scope").value = active;
      selected = new Map(scopes.map(s => [s.id, new Set(s.agents.filter(a => selected.get(s.id)?.has(a.id)).map(a => a.id))]));
      el("receipt").textContent = scopes.length ? "" : t("none");
    } catch (error) {
      scopes = []; el("scope").replaceChildren(); el("receipt").textContent = error.message;
    } finally { loading = false; showResidents(); }
  }

  function showMaterials() {
    el("materials").replaceChildren();
    materials.forEach((m, i) => {
      const article = document.createElement("article");
      const source = document.createElement("small"); source.textContent = m.source;
      const text = document.createElement("pre"); text.textContent = m.text;
      const details = document.createElement("details");
      const summary = document.createElement("summary"); summary.textContent = t("body");
      details.open = materials.length === 1;
      details.append(summary, text);
      article.append(checkbox(m.title, checked.has(i), on => on ? checked.add(i) : checked.delete(i)), source, details);
      el("materials").append(article);
    });
    update();
  }

  el("clearMaterials").onclick = () => {
    materials = []; checked.clear();
    el("importStatus").textContent = ""; el("receipt").textContent = "";
    showMaterials();
  };
  el("toggleMaterials").onclick = () => {
    if (checked.size === materials.length) checked.clear();
    else checked = new Set(materials.keys());
    el("receipt").textContent = "";
    showMaterials();
  };

  function appendMaterials(items, autoSelect) {
    for (const item of items) {
      if (materials.some(m => m.source === item.source && m.title === item.title && m.text === item.text)) continue;
      if (autoSelect) checked.add(materials.length);
      materials.push(item);
    }
  }
  function readFile(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.split(",")[1]);
      reader.onerror = () => reject(Error(t("readError")));
      reader.readAsDataURL(file);
    });
  }
  el("kind").onchange = () => {
    const kind = el("kind").value;
    el("queryField").hidden = kind !== "search";
    el("urlField").hidden = kind !== "url";
    el("fileField").hidden = kind !== "file";
    el("importStatus").textContent = "";
  };

  el("preview").onclick = async () => {
    const kind = el("kind").value;
    const before = materials.length;
    const errors = [];
    const inputs = kind === "file" ? Array.from(el("file").files)
      : kind === "url" ? [...new Set(el("url").value.split(/\s+/).filter(Boolean))]
      : [el("query").value.trim()].filter(Boolean);
    if (!inputs.length) {
      el("importStatus").textContent = t({file: "chooseFile", url: "enterLinks", search: "needQuery"}[kind]);
      return;
    }
    reading = true; update();
    el("receipt").textContent = "";
    let found = 0;
    try {
      for (const [index, input] of inputs.entries()) {
        el("importStatus").textContent = fmt("progress", {n: index + 1, total: inputs.length});
        try {
          const payload = {kind};
          if (kind === "file") {
            if (input.size > 5 * 1024 * 1024) throw Error(t("chooseFile"));
            payload.name = input.name; payload.data = await readFile(input);
          } else if (kind === "search") payload.query = input;
          else payload.url = input;
          const result = await api("preview", payload);
          found += result.materials.length;
          appendMaterials(result.materials, kind !== "search");
        } catch (error) {
          errors.push((input.name || input) + " · " + error.message);
        }
      }
      const status = [fmt("imported", {added: materials.length - before, total: materials.length})];
      if (kind === "search" && !errors.length) status.push(t(found ? "excerpts" : "emptySearch"));
      el("importStatus").textContent = [...status, ...errors].join("\n");
    } finally { reading = false; showMaterials(); }
  };
  el("scope").onchange = el("mode").onchange = () => { el("receipt").textContent = ""; showResidents(); };
  el("refresh").onclick = loadTargets;
  el("send").onclick = async () => {
    sending = true; update();
    const payload = {mode: el("mode").value, recipients: recipients(), materials: materials.filter((_, i) => checked.has(i))};
    el("receipt").textContent = t("sending");
    try {
      const result = await api("send", payload);
      el("receipt").textContent = fmt("receipt", {n: result.delivered, added: result.added});
      if (result.failed.length) el("receipt").textContent += " " + fmt("failed", {names: result.failed.map(k => scopes.find(s => s.id === k)?.label || k).join(", ")});
    } catch (error) { el("receipt").textContent = error.message; }
    finally { sending = false; update(); document.dispatchEvent(new Event("knowledge-delivery")); }
  };
  document.addEventListener("locale-changed", update);
  loadTargets();
})();
