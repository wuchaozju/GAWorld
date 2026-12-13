(() => {
  "use strict";
  const el = id => document.getElementById(id);
  const t = key => __("library." + key);
  const fmt = (key, args) => __f("library." + key, args);
  const url = path => window.GAWorldURL ? window.GAWorldURL.url(path) : path;
  const params = new URLSearchParams(location.search);
  const scope = {kind: params.get("kind") || "", key: params.get("key") || ""};
  const base = "/api/place-library";
  let data, opened, timer, version = 0, readVersion = 0;
  const scopeName = row => fmt(row.kind === "city" ? "cityName" : "countryName", {name: row.name});
  const scoped = (path, row, extra = {}) => url(path + "?" + new URLSearchParams({kind: row.kind, key: row.key, ...extra}));

  function message(text, error = false) {
    el("status").textContent = text;
    el("status").classList.toggle("error", error);
  }

  async function request(path, body) {
    const response = await fetch(path, body === undefined ? {} : {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || String(response.status));
    return result;
  }

  function render() {
    if (!data) return;
    el("heading").textContent = fmt("heading", {name: scopeName(data.scope)});
    document.title = el("heading").textContent;
    const country = scope.kind === "country";
    el("back").textContent = t(country ? "backCountry" : "backCity");
    el("back").href = url("/site/dashboard/city.html?" +
      new URLSearchParams(country ? {tab: "countries", country: scope.key} : {city: scope.key}));
    el("parent").hidden = !data.parent;
    if (data.parent) {
      el("parent").href = scoped("/site/dashboard/place-library.html", data.parent);
      el("parent").textContent = fmt("parent", {name: data.parent.name});
    }
    el("editor").hidden = !data.can_manage;
    el("count").textContent = data.items.length ? fmt("count", {count: data.items.length}) :
      t(el("search").value.trim() ? "noMatch" : "empty");
    el("results").replaceChildren(...data.items.map(row => {
      const li = document.createElement("li");
      const title = document.createElement("button");
      title.type = "button";
      title.className = "library-title";
      title.textContent = row.title;
      title.onclick = () => openItem(row);
      const meta = document.createElement("p");
      meta.className = "library-meta";
      meta.textContent = scopeName(row) + " · " + row.source;
      li.append(title, meta);
      if (row.excerpt) {
        const excerpt = document.createElement("p");
        excerpt.className = "excerpt";
        excerpt.textContent = row.excerpt;
        li.append(excerpt);
      }
      return li;
    }));
  }

  async function refresh() {
    const ticket = ++version;
    try {
      const next = await request(scoped(base, scope, {q: el("search").value.trim()}));
      if (ticket === version) { data = next; render(); }
    } catch (error) { if (ticket === version) message(error.message, true); }
  }

  async function openItem(row) {
    const ticket = ++readVersion;
    try {
      const doc = await request(scoped(base + "/document", row, {id: row.id}));
      if (ticket !== readVersion) return;
      opened = doc;
      el("readerTitle").textContent = doc.title;
      el("readerOrigin").textContent = scopeName(doc);
      el("readerSource").textContent = doc.source;
      el("readerText").textContent = doc.text;
      el("readerStatus").textContent = "";
      el("download").hidden = !doc.filename;
      if (doc.filename) {
        el("download").href = scoped(base + "/download", doc, {id: doc.id});
        el("download").download = doc.filename;
      }
      el("remove").hidden = !(data.can_manage && scope.kind === doc.kind && scope.key === doc.key);
      el("reader").showModal();
      el("reader").scrollTop = 0;
    } catch (error) { message(error.message, true); }
  }

  function fields() {
    const file = el("mode").value === "file";
    el("textField").hidden = file;
    el("body").required = !file;
    el("title").required = !file;
    el("title").placeholder = file ? t("titleFromFile") : "";
    el("fileField").hidden = !file;
    el("file").required = file;
  }

  function encoded(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.split(",")[1]);
      reader.onerror = () => reject(new Error(t("fileError")));
      reader.readAsDataURL(file);
    });
  }

  el("mode").onchange = fields;
  el("file").onchange = () => {
    if (el("file").files[0] && !el("title").value.trim()) el("title").value = el("file").files[0].name;
  };
  el("addForm").onsubmit = async event => {
    event.preventDefault();
    if (el("save").disabled) return;
    el("save").disabled = true;
    try {
      const body = {...scope, title: el("title").value.trim(), source: el("source").value.trim()};
      if (el("mode").value === "file") {
        const file = el("file").files[0];
        if (!file || file.size > 5 * 1024 * 1024) throw new Error(t("limits"));
        body.filename = file.name;
        body.data = await encoded(file);
      } else body.text = el("body").value;
      await request(url(base + "/add"), body);
      el("addForm").reset(); fields();
      el("search").value = "";
      message(t("saved"));
      await refresh();
    } catch (error) { message(error.message, true); }
    finally { el("save").disabled = false; }
  };
  el("close").onclick = () => el("reader").close();
  el("remove").onclick = async () => {
    const doc = opened;
    if (!doc || !confirm(fmt("confirm", {title: doc.title}))) return;
    el("remove").disabled = true;
    try {
      await request(url(base + "/remove"), {...scope, id: doc.id});
      el("reader").close();
      message(t("removed"));
      await refresh();
    } catch (error) { el("readerStatus").textContent = error.message; }
    finally { el("remove").disabled = false; }
  };
  el("search").oninput = () => {
    ++version;
    clearTimeout(timer);
    timer = setTimeout(refresh, 180);
  };
  document.addEventListener("locale-changed", () => { fields(); render(); });
  if (!["city", "country"].includes(scope.kind) || (scope.kind === "country" && !scope.key)) {
    document.querySelector(".library-grid").hidden = true;
    el("status").dataset.i18n = "library.chooseScope";
    el("back").dataset.i18n = "library.choosePlace";
    el("status").textContent = t("chooseScope");
    el("back").textContent = t("choosePlace");
    return;
  }
  fields();
  refresh();
})();
