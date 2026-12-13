// These public, bundled pages are available even when community accounts are disabled.
// Never enumerate the local user's plans or run output on the public discovery page.
const library = [
  {
    title: "早高峰多一班公交，谁会受益？",
    summary: "拖动滑杆，看看一班早车能让乘客少等多久，再比较四位居民各自的候车时间。",
    kind: "simulation", source: "互动演示 · 假设数据", tags: ["城市交通", "平行世界"],
    art: "bus", href: "/#bus-demo",
  },
  {
    title: "阅览室晚关两小时，谁会来？",
    summary: "采访模拟居民，比较支持延时的理由。把未表态的人也算进去，支持率会差多少？",
    kind: "simulation", source: "教学案例", tags: ["群体采访", "公共服务"],
    art: "reading", href: "/site/home/teaching/index.html?lesson=interview",
  },
  {
    title: "转发一条传闻，就代表相信它吗？",
    summary: "沿着校园里的熟人关系追踪一则闭馆谣言，读一读转发、求证和辟谣时的原话。",
    kind: "simulation", source: "教学案例", tags: ["信息传播", "社交网络"],
    art: "rumor", href: "/site/home/teaching/index.html?lesson=rumor",
  },
  {
    title: "租金补贴通告能缓解居民压力吗？",
    summary: "对照补贴通告、例行通知和不发通知三种情境，看看同一批模拟居民第三天的压力水平。",
    kind: "plan", source: "实验设计", tags: ["住房政策", "平行世界"],
    art: "housing", href: "/site/home/docs/research.html",
  },
  {
    title: "价格变了，居民还会买吗？",
    summary: "给出不同价格，询问模拟居民是否愿意购买。考虑预算和购买经历后，预计愿意购买的人数会怎样变化？",
    kind: "plan", source: "实验设计", tags: ["消费行为", "需求估计"],
    art: "market", href: "/site/home/docs/cases/demand.html",
  },
  {
    title: "窗口晚开晚关，办证更方便吗？",
    summary: "在两座平行城市里只调整办公时段，逐人核对三天内的办证结果。",
    kind: "simulation", source: "教学案例", tags: ["公共服务", "平行世界"],
    art: "worlds", href: "/site/home/teaching/index.html?lesson=worlds",
  },
  {
    title: "同一个选择，换种说法会怎样？",
    summary: "同一个结果，分别说成「能得到多少」和「会失去多少」。看看同一批模拟居民是否改变选择。",
    kind: "plan", source: "实验设计", tags: ["行为实验", "框架效应"],
    art: "choices", href: "/site/home/docs/cases/classics.html",
  },
  {
    title: "接触不同观点后，分歧会缩小吗？",
    summary: "回看五位模拟居民的记录，看看为什么最后一天的极化指数较高，几天里立场的平均差异却较小。",
    kind: "study", source: "仿真记录", tags: ["信息传播", "观点极化"],
    art: "networks", href: "/site/home/docs/cases/simulation-records.html#id4",
  },
  {
    title: "不同平台的仿真表现如何比较？",
    summary: "选择模型和数据集，比较三个平台的任务得分、真人作答结果和各自的样本范围。",
    kind: "study", source: "基准评测", tags: ["模型评测", "研究方法"],
    art: "benchmark", href: "/site/home/benchmark/index.html",
  },
];

const C = window.Community;
const e = C.esc;
const html = value => window.GAWorldURL?.html(value) ?? value;
const pageSize = 24;
const icons = {
  arrow: '<path d="M5 19 19 5M6 5h13v13"/>',
  screen: '<rect x="2" y="4" width="20" height="13" rx="2"/><path d="M12 17v4m-4 0h8"/>',
  compass: '<circle cx="12" cy="12" r="9"/><path d="m16 8-2.6 5.4L8 16l2.6-5.4L16 8Z"/>',
  search: '<circle cx="10.5" cy="10.5" r="7.5"/><path d="m16 16 5 5"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  list: '<path d="M8 5h13M8 12h13M8 19h13M3 5h.5M3 12h.5M3 19h.5"/>',
  filter: '<path d="M3 7h4m4 0h10M3 17h10m4 0h4"/><circle cx="9" cy="7" r="2.3"/><circle cx="15" cy="17" r="2.3"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  plan: '<path d="M5 3h10l4 4v14H5zM14 3v5h5M9 12h6m-6 4h4"/>',
  simulation: '<path d="m12 2 10 5-10 5L2 7Zm-10 10 10 5 10-5M2 17l10 5 10-5"/>',
  study: '<path d="M3 3v18h18M8 16v-5m5 5V5m5 11V8"/>',
};
function icon(name) {
  return `<svg aria-hidden="true" viewBox="0 0 24 24">${icons[name]}</svg>`;
}

function readFilters(local) {
  const query = new URLSearchParams(location.search);
  const kind = query.get("kind");
  const offset = Number(query.get("offset"));
  return {
    q: (query.get("q") || "").trim().slice(0, 200),
    kind: Object.hasOwn(C.kind, kind) ? kind : "",
    tag: (query.get("tag") || "").trim(),
    offset: !local && Number.isSafeInteger(offset) && offset > 0 ? offset : 0,
  };
}

function searchPath(filters, path = "/explore") {
  const params = new URLSearchParams();
  for (const [name, value] of Object.entries(filters)) {
    if (value) params.set(name, value);
  }
  return path + (params.size ? "?" + params : "");
}

function localResults({q, kind, tag}) {
  const words = q.toLowerCase().split(/\s+/);
  return library.filter(item => {
    if ((kind && item.kind !== kind) || (tag && !item.tags.includes(tag))) return false;
    const text = [item.title, item.summary, item.source, C.kind[item.kind], ...item.tags].join(" ").toLowerCase();
    return words.every(word => text.includes(word));
  });
}

function setupNavigation(local) {
  document.title = "发现研究 · GAWorld 研究社区";
  document.body.classList.add("explore");
  const nav = document.querySelector(".topbar nav");
  if (local) {
    nav.innerHTML = html(`
      <a href="/explore">发现研究</a>
      <a href="/site/home/teaching/index.html">教学案例</a>
      <a href="/site/home/benchmark/index.html">基准评测</a>
      <a href="/site/home/docs/">文档</a>`);
    document.getElementById("accountNav").innerHTML = html(`
      <span class="explore-local">${icon("screen")}本地模式</span>
      <a class="button" href="/workspace">我的工作空间 ${icon("arrow")}</a>`);
    document.querySelector(".site-footer").innerHTML = html(`
      <span>本地模式下仅展示 GAWorld 自带的示例与文档。社区发布服务未启用。</span>
      <a href="/console#research">打开研究工作台 ${icon("arrow")}</a>`);
  }
  nav.firstElementChild.setAttribute("aria-current", "page");
}

function tagControl(local, selected) {
  if (!local) {
    return `<input name="tag" aria-label="标签" placeholder="按标签筛选" maxlength="30">
      <button type="submit" aria-label="应用标签" title="应用标签">${icon("search")}</button>`;
  }
  const tags = new Set(library.flatMap(item => item.tags));
  if (selected) tags.add(selected);
  return `<select name="tag" aria-label="标签">
    <option value="">全部标签</option>
    ${[...tags].map(tag => `<option>${e(tag)}</option>`).join("")}
  </select>${icon("down")}`;
}

function controls(local, filters) {
  const kinds = { "": local ? "全部研究" : "公开研究", ...C.kind };
  return `<form id="searchForm" role="search" aria-label="发现研究">
    <section class="explore-hero">
      <div class="explore-wrap">
        <p class="explore-kicker">${icon("compass")} Research Explorer</p>
        <h1>发现研究</h1>
        <p class="explore-intro">${local
          ? `从公交班次到租金补贴，<span>探索 ${library.length} 个社会仿真案例。</span>`
          : "探索社区分享的研究方案、研究报告和仿真案例。"}</p>
        <div class="explore-search">
          ${icon("search")}
          <input type="search" name="q" aria-label="搜索研究" maxlength="200"
            placeholder="${local ? "搜索问题、主题或研究方法" : "搜索研究标题或摘要"}">
          <button type="submit" class="button">搜索</button>
        </div>
      </div>
    </section>
    <div class="explore-wrap explore-tools">
      <div class="explore-kinds" role="group" aria-label="成果类型">
        ${Object.entries(kinds).map(([key, name]) =>
          `<button type="button" data-kind="${key}">${name}</button>`).join("")}
      </div>
      <div class="explore-filters">
        <div class="explore-tag">${icon("filter")}${tagControl(local, filters.tag)}</div>
        <div class="explore-views" role="group" aria-label="展示方式">
          <button type="button" data-view="grid" aria-label="网格视图" title="网格视图">${icon("grid")}</button>
          <button type="button" data-view="list" aria-label="列表视图" title="列表视图">${icon("list")}</button>
        </div>
      </div>
    </div>
  </form>
  <section class="explore-wrap" aria-labelledby="exploreHeading">
    <h2 class="visually-hidden" id="exploreHeading">${local ? "内置研究资料" : "公开研究"}</h2>
    <div class="explore-feedback">
      <span id="exploreCount" role="status"></span>
      <a href="/explore" hidden>清除筛选</a>
    </div>
    <div id="exploreResults"></div>
  </section>`;
}

function card(item, local, filters) {
  const kind = item.kind;
  const source = local ? item.source : [
    item.featured ? "精选" : "", C.status[item.result_status] !== C.kind[kind] ? C.status[item.result_status] : "",
    "v" + Number(item.version),
  ].filter(Boolean).join(" · ");
  const href = local ? item.href : "/publications/" + encodeURIComponent(item.id);
  const tags = (item.tags || []).map(tag => {
    const dest = searchPath({ ...filters, tag: tag === filters.tag ? "" : tag, offset: 0 });
    return `<a class="explore-chip" href="${e(dest)}"${tag === filters.tag ? ' aria-current="true"' : ""}>${e(tag)}</a>`;
  });
  return `<article class="explore-card">
    ${local ? `<img width="480" height="180" alt="" loading="lazy" src="/site/community/art/${item.art}.svg">` : ""}
    <div class="explore-copy">
      <div class="explore-meta">
        <span>${icon(kind)}${e(C.kind[kind])}</span>
        <span>${e(source)}</span>
        ${icon("arrow")}
      </div>
      <h3><a href="${href}"${local ? ' target="_top"' : ""}>${e(item.title)}</a></h3>
      <p>${e(item.summary || (item.body || "").slice(0, 200))}</p>
      ${tags.length ? `<div class="explore-tags">${tags.join("")}</div>` : ""}
      ${local ? "" : `<footer>${C.author(item.author || {})}<time>${C.date(item.published_at)}</time></footer>`}
    </div>
  </article>`;
}

function pager(filters, count) {
  const {offset} = filters;
  if (!offset && count < pageSize) return "";
  const link = next => e(searchPath({ ...filters, offset: next }));
  return `<nav class="pager" aria-label="研究分页">
    ${offset ? `<a href="${link(Math.max(0, offset - pageSize))}">← 上一页</a>` : "<span></span>"}
    ${count === pageSize ? `<a href="${link(offset + pageSize)}">下一页 →</a>` : ""}
  </nav>`;
}

function emptyState(filters) {
  if (filters.offset) return C.empty("这一页没有更多研究", "可以返回上一页继续浏览。");
  if (filters.q || filters.tag || filters.kind) {
    return C.empty("没有找到符合条件的研究", "试试其他关键词，或清除筛选后查看全部研究。");
  }
  const action = C.user?.id
    ? '<a class="button" href="/workspace?view=publish">发布研究</a>'
    : '<a class="button" href="/site/home/teaching/index.html" target="_top">浏览教学案例</a>';
  return `<div class="empty"><h3>社区暂时没有公开研究</h3>${action}</div>`;
}

export function showExplore(me) {
  const local = me.mode === "single";
  const app = document.getElementById("app");
  let filters = readFilters(local);
  setupNavigation(local);
  app.innerHTML = html(controls(local, filters));
  const form = document.getElementById("searchForm");
  const { q, tag } = form.elements;
  const count = document.getElementById("exploreCount");
  const clear = app.querySelector(".explore-feedback a");
  const results = document.getElementById("exploreResults");
  const kinds = form.querySelectorAll("[data-kind]");
  const views = form.querySelectorAll("[data-view]");

  function setView(view) {
    results.dataset.view = view;
    for (const button of views) button.setAttribute("aria-pressed", button.dataset.view === view);
  }

  async function refresh() {
    const current = filters;
    q.value = current.q;
    tag.value = current.tag;
    for (const button of kinds) button.setAttribute("aria-pressed", button.dataset.kind === current.kind);
    const filtered = Boolean(current.q || current.kind || current.tag || current.offset);
    clear.hidden = !filtered;
    count.textContent = "正在读取研究…";
    count.classList.remove("visually-hidden");
    results.replaceChildren();
    results.setAttribute("aria-busy", "true");
    try {
      const items = local
        ? localResults(current)
        : (await C.api("GET", searchPath(current, "/api/community/publications"))).publications;
      // An older request can finish after a filter change or browser Back.
      if (current !== filters) return;
      count.textContent = local ? `共 ${items.length} 项研究资料` : `本页 ${items.length} 项 · 精选优先`;
      count.classList.toggle("visually-hidden", !filtered && local);
      const content = items.length
        ? `<div class="explore-grid">${items.map(item => card(item, local, current)).join("")}</div>`
        : emptyState(current);
      results.innerHTML = html(content + (local ? "" : pager(current, items.length)));
    } catch {
      if (current !== filters) return;
      count.textContent = "研究列表加载失败";
      results.innerHTML = '<div class="empty"><h3>暂时无法读取研究</h3><button class="button">重试</button></div>';
      results.querySelector("button").onclick = refresh;
    } finally {
      if (current === filters) results.removeAttribute("aria-busy");
    }
  }

  function apply(next) {
    const path = searchPath(next);
    if (C.embedded) return C.navigate(path);
    if (path !== searchPath(filters)) history.pushState(null, "", window.GAWorldURL?.url(path) ?? path);
    filters = next;
    refresh();
  }

  function search(kind = filters.kind) {
    apply({ q: q.value.trim(), kind, tag: tag.value.trim(), offset: 0 });
  }

  form.onsubmit = event => { event.preventDefault(); search(); };
  if (local) tag.onchange = () => search();
  q.addEventListener("search", () => { if (!q.value && filters.q) search(); });
  for (const button of kinds) button.onclick = () => search(button.dataset.kind);
  let layout = "grid";
  try { if (localStorage.getItem("gaworld.explore.view") === "list") layout = "list"; } catch { /* Optional. */ }
  setView(layout);
  for (const button of views) {
    button.onclick = () => {
      setView(button.dataset.view);
      try { localStorage.setItem("gaworld.explore.view", button.dataset.view); } catch { /* Optional. */ }
    };
  }

  // In the console, common.js owns links and synchronises the parent hash.
  if (!C.embedded) {
    app.addEventListener("click", event => {
      const link = event.target.closest(".explore-chip, .explore-feedback a, .pager a");
      if (!link || event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
      event.preventDefault();
      history.pushState(null, "", link.href);
      filters = readFilters(local);
      refresh();
      if (link === clear) q.focus({ preventScroll: true });
      form.querySelector(".explore-tools").scrollIntoView({ block: "nearest" });
    });
    window.addEventListener("popstate", () => {
      filters = readFilters(local);
      refresh();
    });
  }
  return refresh();
}
