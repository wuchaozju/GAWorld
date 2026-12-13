/* Search the sidebar itself. Its buttons own visibility, routes and remembered subviews. */
window.GAWorldQuickSwitch = function (shell) {
  "use strict";
  const { tabButtons, labelOf, groupLabelOf, closeTools } = shell;
  const trigger = document.getElementById("quickSwitchBtn");
  const dialog = document.getElementById("quickSwitch");
  const input = document.getElementById("quickSearch");
  const results = document.getElementById("quickResults");
  const template = document.getElementById("quickOption");
  const apple = /Mac|iPhone|iPad/.test(navigator.platform);
  trigger.querySelector("kbd").textContent = apple ? "⌘ K" : "Ctrl K";
  trigger.setAttribute("aria-keyshortcuts", apple ? "Meta+K" : "Control+K");

  const aliases = {
    dashboard: "仿真 运行 模拟 日志 地图 simulation run log map",
    "resident-feed": "动态 帖子 社交 community social feed",
    "job-board": "发布任务 委托 接单 交付 验收 报酬 悬赏 task work delivery reward",
    city: "建城 国家 地图 城市管理 治理 country countries map governance",
    population: "人口与群体 人口生成 群体模拟 导入 建模 population cohorts residents import",
    government: "政府与政策 公共部门 施政 换届 财政 民意 选举 补贴 政令 government and policy public sector fiscal elections",
    organizations: "机构 公司 企业 company",
    university: "大学 院校 专业 学校 学籍 教育 招生 教务 university education college",
    tv: "电视台 电视 新闻 播报 广播 媒体 tv television media broadcast",
    studio: "居民 人物 智能体 档案 单人采访 访谈 记忆 resident profile interview memory",
    survey: "采访 调研 问卷 访谈 survey interview",
    games: "游戏 game",
    collaboration: "协作 协同 team",
    analytics: "回放 可视化 轨迹 统计 simviz trace playback visualization",
    research: "平行世界 反事实 政策 复现 论文 实验 组织智能与治理 多智能体治理 制度实验 制度库 组织对照 设计组织 worlds policy replication paper experiment organizational intelligence and governance organization & governance multi-agent multi agent rule experiments library team comparison",
    settings: "设置 参数 模型 配置中心 config model llm",
    docs: "帮助 教程 手册 help guide documentation",
  };

  // Capture both original names before i18n replaces the Chinese label.
  const catalog = tabButtons.map(button => ({
    button, id: button.dataset.tab,
    names: [labelOf(button), button.querySelector(".en")?.textContent, button.dataset.tab],
    group: button.closest(".nav-group").querySelector(".nav-group-label").textContent,
  }));
  let historyKey;
  let recent = [];
  let selected;
  let focusedChild;
  const available = button => !button.disabled && !button.closest("[hidden]");
  const normalize = value => String(value || "").normalize("NFKC").toLowerCase().trim();

  // Only tab IDs are saved, never search terms, URLs, or a document's contents.
  function setAccount(me) {
    if (!me) return;
    historyKey = ["gaworld.recent", location.pathname, me.mode, me.user?.id].join(":");
    try {
      const saved = JSON.parse(sessionStorage.getItem(historyKey) || "[]");
      if (Array.isArray(saved)) {
        const known = saved.filter(id => catalog.some(item => item.id === id));
        recent = [...new Set([...recent, ...known])].slice(0, 5);
        sessionStorage.setItem(historyKey, JSON.stringify(recent));
      }
    } catch (_) { /* Keep the in-memory list when storage is unavailable. */ }
    if (dialog.open) queueMicrotask(render);
  }

  function visit(id) {
    if (dialog.open) dialog.close();
    recent = [id, ...recent.filter(item => item !== id)].slice(0, 5);
    try {
      if (historyKey) sessionStorage.setItem(historyKey, JSON.stringify(recent));
    } catch (_) { /* Private mode. */ }
  }

  function select(option, scroll = false) {
    if (selected) selected.setAttribute("aria-selected", "false");
    selected = option;
    if (!selected) return input.removeAttribute("aria-activedescendant");
    selected.setAttribute("aria-selected", "true");
    input.setAttribute("aria-activedescendant", selected.id);
    if (scroll) selected.scrollIntoView({ block: "nearest" });
  }

  function choose(button, id) {
    if (!available(button)) return render();
    focusedChild = null;
    dialog.close();
    if (id === "government") window.GAWorldConsole.open("external?tab=public");
    else if (id === "university" || id === "tv") window.GAWorldConsole.open("organizations?tab=" + id);
    else if (id === "population") window.GAWorldConsole.open(id);
    else button.click();
    if (!button.closest("[inert]")) button.scrollIntoView({ block: "nearest" });
  }

  function appendGroup(title, items) {
    if (!items.length) return;
    const heading = document.createElement("div");
    heading.className = "quick-section";
    heading.setAttribute("aria-hidden", "true");
    heading.textContent = title;
    results.append(heading);
    for (const { button, id } of items) {
      const option = template.content.firstElementChild.cloneNode(true);
      option.id = "quick-tab-" + id;
      option.prepend(button.querySelector("svg").cloneNode(true));
      option.querySelector(".quick-name").textContent = id === "population" ? __("nav.population") :
        id === "university" ? __("org.university") : id === "tv" ? __("org.newsroom") :
        id === "government" ? __("external.tab_public") : labelOf(button);
      option.querySelector(".quick-group").textContent = groupLabelOf(button);
      option.addEventListener("click", () => choose(button, id));
      option.addEventListener("mousemove", () => { if (selected !== option) select(option); });
      results.append(option);
    }
  }

  function render() {
    results.replaceChildren();
    const visible = catalog.filter(item => available(item.button));
    const query = normalize(input.value);
    if (query) {
      const terms = query.split(/\s+/);
      const matches = [];
      for (const item of visible) {
        const names = [...item.names, labelOf(item.button)].map(normalize);
        const fields = [...names, aliases[item.id], item.group, groupLabelOf(item.button)].map(normalize);
        // Subviews share their parent button's visibility and iframe.
        const children = {city:["population"], external:["government"], organizations:["university", "tv"]};
        const child = children[item.id]?.find(key => terms.some(term => !/^[a-z]$/.test(term) && aliases[key].includes(term)));
        const matchChild = Boolean(child);
        if (matchChild) fields.push(aliases[child]);
        if (!terms.every(term => fields.some(field => field.includes(term)))) continue;
        const rank = names.includes(query) ? 0 : names.some(name => name.includes(query)) ? 1 : 2;
        matches.push({ ...item, id: matchChild ? child : item.id, rank });
      }
      appendGroup(__("console.search_results", "搜索结果"), matches.sort((a, b) => a.rank - b.rank));
    } else {
      const previous = recent.slice(1).map(id => visible.find(item => item.id === id)).filter(Boolean);
      appendGroup(__("console.search_recent", "最近访问"), previous);
      appendGroup(__("console.search_all", "全部功能"), visible.filter(item => !previous.includes(item)));
    }
    results.scrollTop = 0;
    select(results.querySelector(".quick-option"));
    dialog.querySelector(".quick-empty").hidden = !!selected;
  }

  function open() {
    closeTools(false);
    input.value = "";
    render();
    input.setAttribute("aria-expanded", "true");
    dialog.showModal();
    input.focus();
  }

  function shortcut(event) {
    if (event.defaultPrevented || event.isComposing || event.altKey || event.shiftKey ||
        !(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "k" ||
        event.target.isContentEditable || document.body.classList.contains("nav-open")) return;
    const doc = event.currentTarget.document;
    const inDialog = [...doc.querySelectorAll('dialog[open], [role="dialog"], [aria-modal="true"]')]
      .some(el => el.getClientRects().length);
    if (inDialog || document.querySelector("dialog[open]")) return;
    event.preventDefault();
    focusedChild = doc === document ? null : doc.activeElement;
    open();
  }

  trigger.addEventListener("click", open);
  dialog.querySelector(".quick-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    if (dialog.open) return;
    input.setAttribute("aria-expanded", "false");
    // Native dialog focus restoration stops at the iframe, losing the active field.
    const frame = focusedChild?.ownerDocument.defaultView?.frameElement;
    if (frame && !frame.hidden && focusedChild.isConnected) focusedChild.focus({ preventScroll: true });
    focusedChild = null;
  });
  dialog.addEventListener("click", event => {
    if (event.target !== dialog) return;
    const box = dialog.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right ||
        event.clientY < box.top || event.clientY > box.bottom) dialog.close();
  });
  input.addEventListener("input", render);
  input.addEventListener("keydown", event => {
    if (event.isComposing || !selected) return;
    if (event.key === "Enter") {
      event.preventDefault();
      selected.click();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const options = [...results.querySelectorAll(".quick-option")];
      const step = event.key === "ArrowDown" ? 1 : -1;
      select(options[(options.indexOf(selected) + step + options.length) % options.length], true);
    }
  });
  document.addEventListener("locale-changed", () => { if (dialog.open) render(); });
  window.addEventListener("keydown", shortcut);
  return {
    visit, setAccount,
    // A fresh child document needs its own listener. Bubble after its own shortcuts.
    bindFrame(frame) { frame.contentDocument?.defaultView?.addEventListener("keydown", shortcut); },
  };
};
