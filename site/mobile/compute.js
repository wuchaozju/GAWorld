/* A foreground-only device. Keep one small replayable batch until its submission is acknowledged. */
(() => {
  "use strict";
  const el = (id) => document.getElementById(id);
  const version = "hbe-mobile-routine-v1";
  const active = new Set(["starting", "running", "queued"]);
  let db,
    key,
    session,
    timer,
    busy = false,
    working,
    worker,
    stopped = false;
  let worldName, ownedRun, mayStart, hasReport;
  const status = (text) => {
    el("computeStatus").textContent = text;
  };

  function openCache() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open("gaworld-compute-v1", 1);
      request.onupgradeneeded = () => request.result.createObjectStore("devices");
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }

  function saved(op, value, suffix = "") {
    return new Promise((resolve, reject) => {
      const tx = db.transaction("devices", op === "get" ? "readonly" : "readwrite");
      const store = tx.objectStore("devices");
      const request = op === "put" ? store.put(value, key + suffix) : store[op](key + suffix);
      tx.oncomplete = () => resolve(request.result);
      tx.onabort = tx.onerror = () => reject(tx.error);
    });
  }

  async function post(path, body) {
    const response = await fetch("/api/hbe/" + path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
      signal: AbortSignal.timeout(12000),
    });
    const reply = await response.json();
    if (!response.ok) throw Object.assign(new Error(reply.error || "请求失败"), { status: response.status });
    return reply;
  }
  const call = (action, extra = {}) =>
    post("mobile/" + action, { id: session.id, token: session.token, ...extra });
  function scope(text, limit) {
    const ids = new Set();
    for (const part of text.trim().split(/[,，]/)) {
      const match = /^(\d+)(?:\s*-\s*(\d+))?$/.exec(part.trim());
      const first = Number(match?.[1]),
        last = Number(match?.[2] ?? first);
      if (!match || first < 1 || last < first || last > limit)
        throw new Error("请输入有效的居民编号，例如 1-4,8。");
      for (let i = first; i <= last; i++) ids.add("a" + String(i - 1).padStart(4, "0"));
    }
    return [...ids];
  }

  function display() {
    el("computeSetup").hidden = !!session;
    el("computeLive").hidden = !session;
    el("deviceManage").hidden = !session?.owner;
    const report = el("computeReport");
    report.hidden = !(session?.owner && stopped && hasReport);
    if (!report.hidden)
      report.href = window.GAWorldURL.url(
        "/api/hbe/download?" + new URLSearchParams({ id: session.id, artifact: "mobile_compute" }),
      );
    el("computeInvite").disabled = stopped;
    el("computeToggle").disabled = stopped;
    el("computeToggle").textContent = session?.paused ? "继续接收任务" : "暂停接收任务";
  }
  function showCounts(info) {
    const counts = info.counts;
    el("computeWorld").textContent =
      (worldName || info.world_id) + " · " + (info.mode === "trusted" ? "允许采用手机结果" : "只核对");
    el("computeResidents").textContent =
      "参与居民 " + info.agents.map((a) => Number(a.slice(1)) + 1).join("、");
    el("computeAccepted").textContent = counts.accepted || 0;
    el("computeFallback").textContent = counts.fallback || 0;
    el("computeCompared").textContent =
      "与服务器一致 " + (counts.matched || 0) + " 次 · 不同 " + (counts.mismatch || 0) + " 次";
    el("computeSync").textContent = "最近同步 " + new Date().toLocaleTimeString();
  }
  function compute(tasks) {
    worker ??= new Worker("compute-worker.js");
    return new Promise((resolve, reject) => {
      worker.onmessage = (event) => resolve(event.data);
      worker.onerror = () => {
        worker.terminate();
        worker = null;
        reject(new Error("手机未能开始计算，请刷新页面重试。"));
      };
      worker.postMessage(tasks);
    });
  }
  function schedule(delay = 0) {
    clearTimeout(timer);
    if (session && !document.hidden && !stopped) timer = setTimeout(tick, delay);
  }
  const waiting = new Set(["leased", "received", "selected"]);
  const verdicts = {
    accepted: "已采用手机结果",
    matched: "与服务器一致",
    mismatch: "与服务器不同",
    expired: "已过期",
    fallback: "服务器已接手",
    conflict: "结果冲突",
  };
  async function acknowledge(states) {
    const pending = session.pending.filter((task) => {
      const outcome = states[task.id];
      if (!outcome || waiting.has(outcome)) return true;
      el("computeReceipt").textContent = "最近一次任务 · " + task.id + " · " + (verdicts[outcome] || outcome);
      return false;
    });
    if (pending.length !== session.pending.length) {
      session.pending = pending;
      await saved("put", session);
    }
  }
  async function send(answers) {
    if (!answers.length) return;
    const reply = await call("results", { answers });
    await acknowledge(Object.fromEntries(answers.map((t, i) => [t.id, reply.statuses[i]])));
  }
  async function cycle() {
    let previous;
    if (session.pending.length) {
      const tasks = session.pending.map(({ id, revision, lease }) => ({ id, revision, lease }));
      previous = await call("resume", { tasks });
      await acknowledge(previous.receipts);
      const retry = session.pending.filter((t) => previous.receipts[t.id] === "leased");
      for (let i = 0; i < retry.length; i += 16) await send(retry.slice(i, i + 16));
    }
    const canClaim =
      !session.paused &&
      !document.hidden &&
      session.pending.length <= 16 &&
      (!previous || active.has(previous.status));
    const info = canClaim ? await call("claim", { version }) : previous || (await call("resume"));
    showCounts(info);
    if (!active.has(info.status)) {
      stopped = true;
      hasReport = info.report_available;
      status(info.status === "completed" ? "本次仿真已完成。" : "本次仿真已结束（" + info.status + "）。");
      display();
      return;
    }
    if (info.tasks?.length) {
      const answers = await compute(info.tasks);
      session.pending.push(...answers);
      await saved("put", session);
      await send(answers);
    }
    status(
      session.paused
        ? "已暂停接收任务，服务器继续运行。"
        : info.status === "queued"
          ? "世界正在排队。"
          : "已连接，等待下一批居民行动。",
    );
  }
  async function tick() {
    if (!session || working || busy || stopped || document.hidden) return;
    let delay = session.paused ? 1500 : 180;
    working = cycle();
    try {
      await working;
    } catch (error) {
      delay = 2000;
      if ([403, 404].includes(error.status)) {
        session = null;
        await saved("delete");
        display();
        status("当前世界的设备授权已失效，请重新加入。");
      } else status("同步暂缓，联网后自动重试。" + (error.status ? " " + error.message : ""));
    } finally {
      working = null;
      schedule(delay);
    }
  }
  async function interact(action) {
    if (busy) return;
    busy = true;
    clearTimeout(timer);
    el("computeStart").disabled = true;
    try {
      if (working) await working.catch(() => {});
      await action();
    } catch (error) {
      status(error.message || "暂时无法连接服务器。");
    } finally {
      busy = false;
      el("computeStart").disabled = !db;
      schedule();
    }
  }
  async function connect(id, grant, owner, limit) {
    session = { id, ...grant, owner, limit, paused: false, pending: [] };
    stopped = false;
    await saved("put", session);
    el("inviteScope").value = "1-" + limit;
    display();
    status("正在连接任务队列…");
  }
  async function findOwnedRun() {
    if (!mayStart || session) return;
    const response = await fetch("/api/hbe/runs", { cache: "no-store" });
    if (!response.ok) return;
    ownedRun = (await response.json()).runs.find((r) => r.mobile_mode && active.has(r.status));
    el("ownedRun").hidden = !ownedRun;
    el("startForm").hidden = el("startTitle").hidden = !!ownedRun;
    if (ownedRun) {
      el("ownedRunInfo").textContent =
        ownedRun.mobile_population +
        " 位模拟居民 · " +
        (ownedRun.mobile_mode === "trusted" ? "允许采用手机结果" : "只核对");
      el("rejoinScope").value = "1-" + ownedRun.mobile_population;
    }
  }
  async function join(id, code, owner, limit) {
    let retry = await saved("get", null, "/join");
    if (!retry || retry.id !== id || retry.code !== code) {
      const bytes = crypto.getRandomValues(new Uint8Array(32));
      retry = { id, code, retry_key: Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("") };
      await saved("put", retry, "/join");
    }
    const grant = await post("mobile/exchange", retry);
    await connect(id, grant, owner, limit);
    await saved("delete", null, "/join");
  }
  el("computeRejoin").onclick = () =>
    interact(async () => {
      const agents = scope(el("rejoinScope").value, ownedRun.mobile_population);
      const reply = await post("mobile/invite", { id: ownedRun.id, agents });
      await join(ownedRun.id, reply.code, true, ownedRun.mobile_population);
    });
  el("startForm").onsubmit = (event) => {
    event.preventDefault();
    interact(async () => {
      const count = Number(el("computePopulation").value);
      const agents = scope(el("computeScope").value, count);
      try {
        const reply = await post("start", {
          config: { simulation: { agents: count, days: Number(el("computeDays").value) } },
          mobile: { agents, mode: el("computeMode").value },
        });
        await connect(reply.id, reply.device_grant, true, count);
      } catch (error) {
        await findOwnedRun();
        throw error;
      }
    });
  };
  el("computePopulation").onchange = () => {
    el("computeScope").value = "1-" + el("computePopulation").value;
  };
  el("joinForm").onsubmit = (event) => {
    event.preventDefault();
    interact(async () => {
      const [id, code] = el("computeCode").value.trim().split(".");
      if (!db) throw new Error("请联网读取工作台后重试。");
      if (!id || !code) throw new Error("请粘贴完整的设备邀请码。");
      await join(id, code, false, 0);
      el("computeCode").value = "";
    });
  };
  el("computeToggle").onclick = () =>
    interact(async () => {
      if (!session) return;
      session.paused = !session.paused;
      await saved("put", session);
      display();
      if (session.paused) await call("release");
    });
  el("computeLeave").onclick = () =>
    interact(async () => {
      if (!session) return;
      let remote = true;
      try {
        await call("leave");
      } catch (error) {
        if (error.status && ![403, 404].includes(error.status)) throw error;
        remote = false;
      }
      await saved("delete");
      session = null;
      stopped = false;
      worker?.terminate();
      worker = null;
      el("invitation").textContent = "";
      el("deviceList").replaceChildren();
      display();
      await findOwnedRun().catch(() => {});
      status(remote ? "本机已退出。" : "本机记录已清除。设备授权可由世界所有者撤销，也会自动到期。");
    });
  async function devices() {
    const data = await call("devices");
    el("deviceList").replaceChildren(
      ...data.devices
        .filter((d) => d.expires * 1000 > Date.now() || d.invite_until * 1000 > Date.now())
        .map((d) => {
          const row = document.createElement("p"),
            button = document.createElement("button");
          row.textContent = d.id === session.device ? "本机 " : "设备 " + d.id.slice(-6) + " ";
          button.textContent = "撤销";
          button.disabled = d.id === session.device;
          button.onclick = () =>
            interact(async () => {
              await call("revoke", { device: d.id });
              await devices();
            });
          row.append(button);
          return row;
        }),
    );
  }
  el("deviceManage").ontoggle = () => {
    if (el("deviceManage").open && session?.owner) interact(devices);
  };
  el("computeInvite").onclick = () =>
    interact(async () => {
      const agents = scope(el("inviteScope").value, session.limit);
      const reply = await call("invite", { agents });
      el("invitation").textContent = session.id + "." + reply.code;
      status("邀请码十分钟内有效。另一台手机请在同一世界加入。");
      await devices();
    });
  document.addEventListener("visibilitychange", () => {
    clearTimeout(timer);
    if (!document.hidden) schedule();
    else if (session && !stopped && !session.pending.length && !working) {
      const url = window.GAWorldURL.url("/api/hbe/mobile/release");
      navigator.sendBeacon(
        url,
        new Blob([JSON.stringify({ id: session.id, token: session.token })], { type: "application/json" }),
      );
    }
  });
  window.addEventListener("online", () => {
    if (db) schedule();
    else init().catch((error) => status(error.message));
  });
  async function init() {
    el("computeStart").disabled = true;
    const me = await fetch("/api/auth/me", { cache: "no-store" }).then((r) => {
      if (!r.ok) throw new Error("请先登录当前工作台。");
      return r.json();
    });
    const worlds =
      me.mode === "accounts"
        ? await fetch("/api/worlds", { cache: "no-store" }).then((r) => {
            if (!r.ok) throw new Error("无法读取当前世界。");
            return r.json();
          })
        : {};
    worldName = worlds.current?.name || "默认世界";
    mayStart = me.mode === "single" || me.user?.role === "admin" || worlds.current?.can_write;
    el("startForm").hidden = el("startTitle").hidden = !mayStart;
    el("currentWorld").textContent = "当前世界 · " + worldName;
    el("chooseWorld").hidden = me.mode === "single";
    el("chooseWorld").href = window.GAWorldURL.url("/console#workspace");
    key = [location.pathname, me.user?.id ?? me.mode, worlds.current?.id ?? "default"].join("|");
    db = await openCache();
    session = await saved("get");
    if (session?.owner) el("inviteScope").value = "1-" + session.limit;
    if (!session) {
      const retry = await saved("get", null, "/join");
      if (retry) el("computeCode").value = retry.id + "." + retry.code;
      await findOwnedRun();
    }
    el("computeStart").disabled = false;
    display();
    schedule();
  }
  init().catch((e) => status(e.message));
})();
