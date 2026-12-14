/* One private notebook per paired identity. Saved edits stay in a durable outbox
 * until the server acknowledges that exact edit. The pull cursor advances only on reads. */
window.createTwinNotebook = function (api, unauthorized) {
  "use strict";
  const el = (id) => document.getElementById(id);
  const labels = {
    nickname: "称呼",
    routine: "作息",
    interests: "兴趣",
    goals: "近期目标",
    steps: "步数",
    sleep: "睡眠（小时）",
    mood: "心情",
    note: "生活小记",
  };
  const forms = [el("personalForm"), el("dailyForm")];
  const views = new Map();
  let session = null;
  let expiryTimer;
  let status = "";
  let importRows = [];

  function today() {
    const date = new Date();
    return [
      date.getFullYear(),
      String(date.getMonth() + 1).padStart(2, "0"),
      String(date.getDate()).padStart(2, "0"),
    ].join("-");
  }
  function read(name, fallback) {
    const stored = localStorage.getItem(session.prefix + name);
    return stored === null ? fallback : JSON.parse(stored);
  }
  function put(name, value) {
    localStorage.setItem(session.prefix + name, JSON.stringify(value));
  }
  function remove(name) {
    localStorage.removeItem(session.prefix + name);
  }
  function list(type) {
    const prefix = session.prefix + type + "/";
    return Object.keys(localStorage)
      .filter((name) => name.startsWith(prefix))
      .map((name) => JSON.parse(localStorage.getItem(name)))
      .filter(Boolean);
  }
  function server(key) {
    return read("server/" + key, { key, revision: 0, value: {} });
  }
  function remember(record) {
    if (record.revision > server(record.key).revision) put("server/" + record.key, record);
  }
  function drafts() {
    return list("draft").sort((a, b) => a.created - b.created);
  }
  function describe(value) {
    return (
      Object.entries(value)
        .map(([key, text]) => labels[key] + "：" + text)
        .join("；") || "空记录"
    );
  }
  function fill(form, key, queue) {
    const view = views.get(form);
    if (view?.dirty && view.key === key) return;
    const draft = queue.filter((item) => item.key === key).at(-1);
    const record = draft || server(key);
    for (const input of form.elements) {
      if (input.name) input.value = record.value[input.name] ?? "";
    }
    views.set(form, { key, revision: record.revision, id: draft?.id, dirty: false });
  }
  function queueEdit(key, revision, value, previousId) {
    const id = Array.from(crypto.getRandomValues(new Uint32Array(4)), (n) =>
      n.toString(16).padStart(8, "0"),
    ).join("");
    put("draft/" + id, { id, key, revision, value, created: Date.now() });
    if (previousId) remove("draft/" + previousId);
  }
  function conflictRow(draft) {
    const block = document.createElement("section");
    const current = server(draft.key);
    const title = document.createElement("h3");
    title.textContent = draft.key === "profile" ? "个人资料" : draft.key;
    const text = document.createElement("p");
    text.textContent = "本机：" + describe(draft.value) + "\n服务器：" + describe(current.value);
    block.append(title, text);
    for (const keep of [false, true]) {
      const button = document.createElement("button");
      button.textContent = keep ? "保留本机版本" : "使用服务器版本";
      button.onclick = () => {
        if (!session || !read("draft/" + draft.id, null)) return;
        if (keep) queueEdit(draft.key, current.revision, draft.value, draft.id);
        else remove("draft/" + draft.id);
        render();
        sync();
      };
      block.append(button);
    }
    return block;
  }
  function changeDay(day) {
    const previous = views.get(forms[1]);
    if (!day || (previous?.dirty && !window.confirm("放弃当前日期尚未保存的修改？"))) {
      el("personalDay").value = previous?.key || today();
      return;
    }
    el("personalDay").value = day;
    render();
  }
  function render() {
    if (!session) return;
    const queue = drafts();
    const day = el("personalDay").value || today();
    fill(forms[0], "profile", queue);
    fill(forms[1], day, queue);
    const problems = queue.filter((item) => item.conflict);
    el("conflictList").replaceChildren(...problems.map(conflictRow));
    el("personalConflicts").hidden = !problems.length;
    const last = read("last", 0);
    el("personalStatus").textContent =
      [
        status,
        queue.length ? "本机待同步 " + queue.length + " 条" : "",
        problems.length ? problems.length + " 条需选择版本" : "",
        last ? "上次同步 " + new Date(last).toLocaleString("zh-CN") : "",
      ]
        .filter(Boolean)
        .join(" · ") || "等待首次同步";
    const daily = queue.filter((item) => item.key === today()).at(-1) || server(today());
    const metrics = Object.fromEntries(Object.entries(daily.value).filter(([field]) => field !== "note"));
    el("daySummary").textContent = Object.keys(daily.value).length
      ? "今日 · " +
        (Object.keys(metrics).length ? describe(metrics) : "已记录小记") +
        (daily.id ? "（本机待同步）" : "")
      : "记录步数、睡眠和心情";
    const keys = new Set(
      [...list("server"), ...queue]
        .filter((item) => item.key !== "profile" && Object.keys(item.value).length)
        .map((item) => item.key),
    );
    el("recentDays").replaceChildren(
      ...[...keys]
        .sort()
        .reverse()
        .slice(0, 7)
        .map((key) => {
          const button = document.createElement("button");
          button.textContent = key.slice(5);
          button.setAttribute("aria-label", key);
          button.onclick = () => changeDay(key);
          return button;
        }),
    );
  }
  function setOwner(owner) {
    if (session?.owner === owner) return;
    session = owner ? { owner, prefix: "gaworld.notebook." + owner + ".", sending: false } : null;
    views.clear();
    importRows = [];
    el("dayFile").value = "";
    el("importPreview").textContent = "";
    el("importDays").hidden = true;
    for (const form of forms) {
      form.reset();
      for (const input of form.elements) input.disabled = !owner;
    }
    for (const id of ["personalDay", "personalRefresh", "dayFile", "pairDevice", "toReport"])
      el(id).disabled = !owner;
    el("personalDay").value = today();
    el("pairDetails").open = false;
    el("pairResult").textContent = "";
    el("pairedDevices").replaceChildren();
    el("conflictList").replaceChildren();
    el("recentDays").replaceChildren();
    el("personalConflicts").hidden = true;
    el("daySummary").textContent = "查看资料、每日记录与同步状态";
    status = "";
    el("personalStatus").textContent = "正在连接个人空间…";
    render();
  }

  async function sync() {
    const active = session;
    if (!active) return;
    if (active.sending) {
      active.again = true;
      return;
    }
    active.sending = true;
    try {
      status = "正在同步";
      render();
      const pulled = await api("/api/twin/personal?since=" + read("cursor", 0));
      if (session !== active) return;
      if (pulled.status === 401) return unauthorized();
      if (pulled.status !== 200 || pulled.data.owner !== active.owner) throw new Error("个人空间暂不可用");
      for (const record of pulled.data.records) remember(record);
      if (pulled.data.records.length)
        put("cursor", Math.max(read("cursor", 0), pulled.data.records.at(-1).revision));
      for (const item of drafts()) {
        if (item.conflict || !read("draft/" + item.id, null)) continue;
        const result = await api("/api/twin/personal", {
          method: "POST",
          body: {
            key: item.key,
            revision: item.revision,
            value: item.value,
          },
        });
        if (session !== active) return;
        if (result.status === 401) return unauthorized();
        if (result.status !== 200 && result.status !== 409) throw new Error(result.data.error || "同步失败");
        remember(result.data.record);
        if (result.status === 200) remove("draft/" + item.id);
        else if (read("draft/" + item.id, null)) put("draft/" + item.id, { ...item, conflict: true });
      }
      put("last", Date.now());
      status = "已连接";
      if (el("pairDetails").open) showDevices();
    } catch (error) {
      if (session === active) status = error instanceof TypeError ? "暂时无法连接服务器" : error.message;
    } finally {
      if (session === active) {
        active.sending = false;
        render();
        if (active.again) {
          active.again = false;
          sync();
        }
      }
    }
  }

  for (const form of forms) {
    form.oninput = () => {
      const view = views.get(form);
      if (view) view.dirty = true;
    };
    form.onsubmit = (event) => {
      event.preventDefault();
      const view = views.get(form);
      if (!session || !view) return;
      const value = {};
      for (const input of form.elements) {
        if (input.name && input.value.trim())
          value[input.name] = input.type === "number" ? input.valueAsNumber : input.value.trim();
      }
      try {
        queueEdit(view.key, view.revision, value, view.id);
      } catch {
        el("personalStatus").textContent = "本机存储不足，修改尚未保存。";
        return;
      }
      view.dirty = false;
      render();
      sync();
    };
  }
  function importChanges() {
    const queue = new Map(drafts().map((draft) => [draft.key, draft]));
    const changes = [];
    for (const row of importRows) {
      const previous = queue.get(row.key) || server(row.key);
      if (previous.conflict) continue;
      if (Object.keys(row.value).some((field) => previous.value[field] == null)) {
        changes.push({ key: row.key, value: { ...row.value, ...previous.value }, previous });
      }
    }
    return changes;
  }
  el("dayFile").onchange = async (event) => {
    const active = session;
    const file = event.target.files[0];
    importRows = [];
    el("importDays").hidden = true;
    el("importPreview").textContent = "";
    if (!file || !active) return;
    try {
      if (file.size > 131072) throw new Error("文件上限为 128 KB。");
      const text = await file.text();
      if (session !== active || file !== el("dayFile").files[0]) return;
      importRows = window.GAWorldTwinCore.parseDailyCsv(text);
      const changes = importChanges();
      el("importPreview").textContent =
        "读取 " +
        importRows.length +
        " 天，可补全 " +
        changes.length +
        " 天。" +
        changes
          .slice(0, 3)
          .map((row) => row.key + " · " + describe(row.value))
          .join(" / ");
      el("importDays").hidden = !changes.length;
    } catch (error) {
      el("importPreview").textContent = error.message;
    }
  };
  el("importDays").onclick = () => {
    if (!session) return;
    let count = 0;
    try {
      for (const { key, previous, value } of importChanges()) {
        queueEdit(key, previous.revision, value, previous.id);
        count++;
      }
      el("importPreview").textContent = "已保存 " + count + " 天，详见设备同步状态。";
      el("importDays").hidden = true;
      importRows = [];
      el("dayFile").value = "";
    } catch {
      el("importPreview").textContent = "本机已保存 " + count + " 天，其余可重试。";
    }
    render();
    sync();
  };
  el("toReport").onclick = () => {
    const values = {};
    for (const input of forms[1].elements) {
      if (input.name && input.value.trim()) values[input.name] = input.value.trim();
    }
    if (!session || !forms[1].reportValidity()) return;
    if (!Object.keys(values).length) {
      el("personalStatus").textContent = "请先填写每日记录。";
      return;
    }
    const note = el("noteInput");
    const summary = el("personalDay").value + " · " + describe(values);
    if (!note.value.includes(summary)) note.value = [note.value, summary].filter(Boolean).join(" / ");
    location.hash = "record";
  };
  el("personalDay").onchange = (event) => changeDay(event.target.value);
  el("personalRefresh").onclick = sync;
  async function showDevices() {
    const active = session;
    const list = el("pairedDevices");
    if (!active) return;
    try {
      const result = await api("/api/twin/devices");
      if (session !== active || !el("pairDetails").open) return;
      if (result.status === 401) return unauthorized();
      if (result.status !== 200) throw new Error();
      list.replaceChildren(
        ...result.data.devices.map((device) => {
          const row = document.createElement("p");
          const name = (device.current ? "本机" : "设备") + " · " + device.id.slice(-6);
          row.textContent =
            name +
            (device.connected_at
              ? " · " + new Date(device.connected_at * 1000).toLocaleDateString("zh-CN")
              : "");
          if (!device.current) {
            const button = document.createElement("button");
            button.textContent = "断开";
            button.onclick = async () => {
              if (!window.confirm("断开" + name + "的后续访问？")) return;
              button.disabled = true;
              try {
                const reply = await api("/api/twin/devices/disconnect", {
                  method: "POST",
                  body: { id: device.id },
                });
                if (session !== active) return;
                if (reply.status === 401) return unauthorized();
                if (reply.status !== 200 && reply.status !== 404) throw new Error();
                await showDevices();
              } catch {
                if (session === active) {
                  button.disabled = false;
                  el("pairResult").textContent = "断开失败，请重试。";
                }
              }
            };
            row.append(" ", button);
          }
          return row;
        }),
      );
    } catch {
      if (session === active) list.textContent = "设备列表暂不可用。";
    }
  }
  el("pairDetails").ontoggle = () => {
    if (el("pairDetails").open) showDevices();
    else el("pairResult").textContent = "";
  };
  el("pairDevice").onclick = async () => {
    const active = session;
    if (!active) return;
    el("pairDevice").disabled = true;
    try {
      const result = await api("/api/twin/pair", { method: "POST" });
      if (session !== active || !el("pairDetails").open) return;
      if (result.status === 401) return unauthorized();
      if (result.status !== 200) throw new Error();
      el("pairResult").textContent = result.data.code;
      clearTimeout(expiryTimer);
      expiryTimer = setTimeout(() => {
        el("pairResult").textContent = "";
      }, result.data.expires_in * 1000);
    } catch {
      if (session === active) el("pairResult").textContent = "生成失败，请联网后重试。";
    } finally {
      el("pairDevice").disabled = !session;
    }
  };
  window.addEventListener("storage", (event) => {
    if (session && event.key?.startsWith(session.prefix)) render();
  });
  return { setOwner, sync };
};
