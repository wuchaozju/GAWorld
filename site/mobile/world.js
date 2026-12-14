/* Dashboard entry. City and resident identifiers travel together in the URL. */
(function () {
  "use strict";
  const el = (id) => document.getElementById(id);
  const pageSize = 20;
  let activeRequest;
  let rosterRoute = "#cities";
  const appURL = window.GAWorldURL?.url || ((url) => url);
  const stageNames = {
    protocol: "待审批",
    approved: "已批准",
    running: "运行中",
    evaluated: "已统计",
    reported: "已出报告",
    error: "运行失败",
  };
  function stageName(study) {
    return study.paused ? "已暂停" : stageNames[study.stage] || study.stage || "阶段未知";
  }

  function element(tag, value, className) {
    const node = document.createElement(tag);
    if (value != null) node.textContent = value;
    if (className) node.className = className;
    return node;
  }

  function route(name, params) {
    const query = new URLSearchParams(params).toString();
    return "#" + name + (query ? "?" + query : "");
  }

  async function read(endpoint, signal) {
    const response = await fetch(endpoint, { signal, cache: "no-store" });
    if (!response.ok) {
      const error = new Error(
        response.status === 401
          ? "请登录后继续。"
          : response.status === 403
            ? "当前账号没有查看权限。"
            : "暂时无法读取数据，请重试。",
      );
      error.status = response.status;
      throw error;
    }
    return response.json();
  }

  function cityRoute(page = 1) {
    return route("cities", { city: el("citySelect").value, q: el("residentQuery").value.trim(), page });
  }

  function residentRow(person, params) {
    const link = element("a", null, "action-row");
    params.set("id", person.id);
    link.href = route("resident", params);
    const name = person.name || "居民 #" + person.id;
    const meta = element("span");
    meta.append(
      element("b", name),
      element("small", [person.job, person.residence].filter(Boolean).join(" · ") || "编号 " + person.id),
    );
    link.append(element("span", String(name).slice(0, 1), "iconbox"), meta, element("span", "›", "chev"));
    return link;
  }

  async function showRoster(params, signal) {
    el("roster").replaceChildren();
    el("paging").hidden = true;
    el("rosterCount").textContent = "正在读取…";
    el("citySelect").disabled = true;
    el("residentQuery").value = params.get("q") || "";
    const catalog = await read("/api/city/catalogue", signal);
    el("citySelect").replaceChildren(...catalog.cities.map((city) => new Option(city.name, city.slug)));
    if (!catalog.cities.length) {
      el("rosterCount").textContent = "还没有城市";
      return;
    }
    const city = params.get("city") ?? catalog.selected ?? "";
    if (!catalog.cities.some((item) => item.slug === city))
      throw new Error("这座城市已不可用，请重新选择城市。");
    el("citySelect").value = city;
    el("citySelect").disabled = false;
    const page = Math.max(1, Math.floor(Number(params.get("page"))) || 1);
    const q = params.get("q") || "";
    const query = new URLSearchParams({ city, q, offset: (page - 1) * pageSize, limit: pageSize });
    const result = await read("/api/city/agents?" + query, signal);
    const pages = Math.max(1, Math.ceil(result.matched / pageSize));
    if (page > pages) {
      location.replace(cityRoute(pages));
      return;
    }
    el("rosterCount").textContent = result.matched + " 位居民";
    const rows = result.agents.map((person) => residentRow(person, new URLSearchParams({ city, q, page })));
    el("roster").replaceChildren(
      ...(rows.length ? rows : [element("p", "没有符合条件的居民。", "action-row")]),
    );
    el("paging").hidden = pages <= 1;
    el("pageNumber").textContent = page + " / " + pages;
    el("prevPage").disabled = page <= 1;
    el("nextPage").disabled = page >= pages;
    el("prevPage").onclick = () => {
      location.hash = route("cities", { city, q, page: page - 1 });
    };
    el("nextPage").onclick = () => {
      location.hash = route("cities", { city, q, page: page + 1 });
    };
  }

  function profileText(person) {
    const body = element("div", null, "profile-text");
    const lines = (person.profile_text || "还没有撰写个人档案。").split(/\r?\n/);
    for (const line of lines) {
      if (!line.trim() || /^#{1,6}\s+Profile \d+\s*\|/i.test(line)) continue;
      const heading = line.match(/^#{1,6}\s+(.+)/);
      const block = element(heading ? "h3" : "p");
      const parts = (heading ? heading[1] : line).split(/\*\*(.+?)\*\*/);
      parts.forEach((part, index) => block.append(index % 2 ? element("strong", part) : part));
      body.append(block);
    }
    return body;
  }

  async function showResident(params, signal) {
    const id = params.get("id");
    const city = params.get("city") || "";
    const back = new URLSearchParams(params);
    back.delete("id");
    rosterRoute = route("cities", back);
    el("rosterBack").href = rosterRoute;
    const card = el("residentCard");
    card.replaceChildren(element("p", "正在读取居民档案…"));
    const data = await read("/api/city/agent?" + new URLSearchParams({ city, id }), signal);
    const person = data.agent;
    const identity = element("dl");
    for (const [label, value] of [
      ["职业", person.job],
      ["年龄", person.age],
      ["居住", person.residence],
    ]) {
      if (value != null && value !== "") identity.append(element("dt", label), element("dd", value));
    }
    card.replaceChildren(
      element("small", data.city.name + " · #" + person.id),
      element("h1", person.name),
      identity,
      element("h2", "居民档案"),
      profileText(person),
    );
  }

  async function showStudies(signal) {
    const list = el("studyList");
    list.replaceChildren(element("p", "正在读取研究…", "action-row"));
    const data = await read("/api/research/studies", signal);
    const rows = data.studies.map((study) => {
      const link = element("a", null, "action-row");
      link.href = route("study", { id: study.id });
      const description = element("span");
      description.append(element("b", study.title), element("small", stageName(study)));
      link.append(description, element("span", "›", "chev"));
      return link;
    });
    list.replaceChildren(...(rows.length ? rows : [element("p", "当前工作区还没有研究。", "action-row")]));
  }

  async function showStudy(id, signal) {
    const card = el("studyCard");
    card.replaceChildren(element("p", "正在读取研究…"));
    const data = await read("/api/research/studies/" + encodeURIComponent(id), signal);
    const reading = data.reading || {};
    card.replaceChildren(
      element("small", stageName(data)),
      element("h1", data.title),
      element("p", reading.lead || "尚无研究摘要。"),
    );
    for (const finding of reading.findings || []) {
      const section = element("details", null, "box");
      section.append(
        element("summary", finding.title),
        element("b", finding.text),
        element("p", finding.evidence),
      );
      if (finding.limit) section.append(element("p", finding.limit, "muted"));
      card.append(section);
    }
    if (reading.notice) card.append(element("p", reading.notice, "muted"));
    const link = element("a", "在研究工作台打开 ↗", "back");
    link.href = appURL("/site/dashboard/research.html?study_id=" + encodeURIComponent(data.id));
    card.append(link);
  }

  async function render() {
    activeRequest?.abort();
    activeRequest = new AbortController();
    const signal = activeRequest.signal;
    const [target, query] = location.hash.slice(1).split("?");
    const page = target === "twin" ? "me" : target;
    const name = ["cities", "resident", "lab", "me", "studies", "study"].includes(page) ? page : "home";
    const params = new URLSearchParams(query);
    document.querySelectorAll("[data-page]").forEach((node) => {
      node.hidden = node.dataset.page !== name;
    });
    const activeTab = { resident: "cities", studies: "me", study: "me" }[name] || name;
    document.querySelectorAll("[data-nav]").forEach((node) => {
      const active = node.dataset.nav === activeTab;
      if (active) node.setAttribute("aria-current", "page");
      else node.removeAttribute("aria-current");
    });
    el("worldError").hidden = true;
    if (target === "twin") {
      el("twinEntry").open = true;
      el("twinEntry").scrollIntoView({ block: "center" });
    } else window.scrollTo(0, 0);
    try {
      if (name === "home") {
        el("cityCount").textContent = el("residentCount").textContent = "—";
        const data = await read("/api/city/catalogue", signal);
        el("cityCount").textContent = data.cities.length;
        el("residentCount").textContent = data.cities
          .reduce((total, city) => total + city.count, 0)
          .toLocaleString();
      } else if (name === "cities") {
        await showRoster(params, signal);
      } else if (name === "resident") {
        await showResident(params, signal);
      } else if (name === "studies") {
        await showStudies(signal);
      } else if (name === "study") {
        await showStudy(params.get("id"), signal);
      } else if (name === "me") {
        el("identity").textContent = "正在读取…";
        el("accountHint").textContent = "";
        const data = await read("/api/auth/me", signal);
        el("identity").textContent = data.mode === "single" ? "单人工作台" : data.user?.nickname || "访客";
        el("accountHint").textContent =
          data.mode === "single" ? "当前服务使用本机单人模式。" : "使用当前 GAWorld 账号访问工作区。";
      }
    } catch (error) {
      if (signal.aborted) return;
      if (name === "cities") {
        el("rosterCount").textContent = "未能读取";
        el("citySelect").disabled = !el("citySelect").options.length;
      }
      if (name === "resident") el("residentCard").replaceChildren();
      if (name === "studies") el("studyList").replaceChildren();
      if (name === "study") el("studyCard").replaceChildren();
      if (name === "me") el("identity").textContent = "未能读取";
      el("errorText").textContent =
        error instanceof TypeError ? "无法连接服务器，请检查网络。" : error.message;
      el("worldError").hidden = false;
      el("loginLink").hidden = error.status !== 401;
      el("loginLink").href = appURL("/login?next=" + encodeURIComponent(location.pathname + location.hash));
    }
    document.querySelector('[data-nav="cities"]').href = name === "resident" ? rosterRoute : "#cities";
  }

  el("rosterForm").addEventListener("submit", (event) => {
    event.preventDefault();
    if (!el("citySelect").disabled) location.hash = cityRoute();
  });
  el("citySelect").addEventListener("change", () => {
    el("residentQuery").value = "";
    location.hash = cityRoute();
  });
  document.querySelectorAll("[data-group]").forEach((button) => {
    button.onclick = () => {
      document
        .querySelectorAll("[data-group]")
        .forEach((item) => item.setAttribute("aria-pressed", String(item === button)));
      document.querySelectorAll("[data-group-row]").forEach((row) => {
        row.hidden = !["全部", row.dataset.groupRow].includes(button.dataset.group);
      });
    };
  });
  if (["localhost", "127.0.0.1", "[::1]"].includes(location.hostname) && location.protocol === "http:") {
    const localTwin = new URL("/site/mobile/#personal", location.origin);
    localTwin.port = "8767";
    el("twinAddress").value = localTwin.href;
  }
  el("twinConnect").onsubmit = (event) => {
    event.preventDefault();
    const input = el("twinAddress");
    const address = new URL(input.value);
    if (!["https:", "http:"].includes(address.protocol) || address.username || address.password) {
      input.setCustomValidity("请输入 http 或 https 服务地址。");
      input.reportValidity();
      return;
    }
    location.assign(address.href);
  };
  el("twinAddress").oninput = (event) => event.target.setCustomValidity("");
  el("refreshStudies").onclick = render;
  el("retry").onclick = render;
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js?app=world").catch(() => {});
  window.addEventListener("hashchange", render);
  render();
})();
