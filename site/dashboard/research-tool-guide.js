/* Match the question locally. Every example is also an ordinary deep link. */
(() => {
  "use strict";

  const guide = document.getElementById("rwToolGuide");
  const input = document.getElementById("rwGuideQuestion");
  const list = document.getElementById("rwGuideChoices");
  const clear = document.getElementById("rwGuideClear");
  const feedback = document.getElementById("rwGuideFeedback");
  const choices = Array.from(list.querySelectorAll("a[data-tool]"));
  const tabs = new Map(Array.from(document.querySelectorAll(".rw-tab"), tab => [tab.dataset.tab, tab]));

  // Specific methods carry more weight than shared materials such as a paper.
  const vocabulary = {
    plan: {
      methods: ["实施方案", "研究设计", "实验设计", "设计实验", "研究方案", "设计方案", "提出假设", "研究假设", "怎么开始", "从哪里开始", "study plan", "study plans", "study design", "experiment design", "design an experiment", "research idea", "hypothesis"],
      topics: ["想法", "课题", "假设", "论文", "idea", "paper"],
    },
    policy: {
      methods: ["政策", "补贴", "补助", "税率", "个税", "税收", "福利", "养老金", "救济", "政策支持度", "policy", "policies", "subsidy", "subsidies", "tax", "taxes", "benefits", "pension"],
      topics: ["财政", "受益", "支持度", "基本收入", "津贴", "support", "budget", "unemployment payments"],
    },
    worlds: {
      methods: ["反事实", "平行世界", "对照世界", "对照组", "因果", "干预效果", "相同起点", "同一批居民", "有无干预", "counterfactual", "parallel worlds", "control group", "causal", "with and without", "same residents"],
      topics: ["干预", "对照", "如果", "随机种子", "what if", "intervention", "baseline"],
    },
    replication: {
      methods: ["复现", "复刻", "拟合", "真人", "人类数据", "真实受访者", "调查结果", "重复实验", "replicate", "replicating", "replication", "reproduce", "human data", "human responses", "published survey"],
      topics: ["论文", "问卷", "调查", "受访者", "survey", "paper", "respondents"],
    },
    game: {
      methods: ["严肃游戏", "角色扮演", "分角色", "协商", "谈判", "多轮互动", "对局", "negotiation", "negotiate", "negotiating", "role play", "roleplay", "serious game", "serious games"],
      topics: ["角色", "回合", "游戏", "多方", "role", "roles", "rounds", "game"],
    },
    "organization-intelligence": {
      methods: ["组织智能", "组织方式", "决策方式", "团队分工", "团队投票", "团队协作", "集体决策", "组织结构", "分工", "拍板", "organizational", "organisational", "organization", "decision rules", "team structure", "division of labor"],
      topics: ["团队", "投票", "协作", "组织", "team", "voting", "coordination"],
    },
    governance: {
      methods: [
        "多智能体治理", "制度库", "协作规则", "重复执行", "重复办理", "信息级联", "公地悲剧", "协调失灵", "规则膨胀", "规则增殖", "搭便车",
        "群体迷思", "隐藏信息", "相关性忽视", "少数派", "群体极化", "交互记忆", "心理安全", "探索与利用", "间歇性交互", "双环学习",
        "委托代理", "古德哈特", "重复博弈", "交易成本", "机制设计", "权力制衡", "寡头", "结构洞", "弱关系", "多中心治理",
        "multi agent governance", "coordination failure", "information cascade", "rule proliferation", "free riding", "tragedy of the commons",
        "groupthink", "hidden profile", "correlation neglect", "minority influence", "group polarization", "transactive memory",
        "psychological safety", "exploration and exploitation", "intermittent interaction", "double loop learning", "principal agent",
        "goodhart", "repeated games", "transaction costs", "mechanism design", "checks and balances", "oligarchy", "structural holes", "weak ties", "polycentric governance",
      ],
      topics: ["多智能体", "认领", "从众", "工单", "配额", "轮值", "公共品", "governance", "herding", "quota"],
    },
    forecast: {
      methods: ["未来", "预测", "发生概率", "发生几率", "会发生", "会不会发生", "发生的可能", "明年", "半年后", "forecast", "forecasting", "predict", "prediction", "likelihood", "next year", "six months"],
      topics: ["趋势", "风险", "事件", "future", "event", "chance"],
    },
    manuscript: {
      methods: ["评审", "审稿", "投稿", "写论文", "写成论文", "论文初稿", "论文草稿", "实验跑完", "实验已经结束", "manuscript", "peer review", "write a paper", "draft a paper", "completed study"],
      topics: ["结论", "写作", "论文", "结果报告", "paper", "review", "findings"],
    },
  };

  function normalize(text) {
    return text.normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  }

  function mentions(query, term) {
    // English words have boundaries; Chinese phrases occur within a sentence.
    return /[a-z]/.test(term) ? (" " + query + " ").includes(" " + term + " ") : query.includes(term);
  }

  function score(link, query) {
    const terms = vocabulary[link.dataset.tool];
    const example = normalize(link.querySelector("strong").textContent);
    const name = normalize(link.querySelector(".rw-guide-name").textContent);
    if (query === example || query === name) return 100;
    const inDescription = query.length >= 2 && mentions(normalize(link.textContent), query);
    return Number(inDescription) + terms.methods.filter(term => mentions(query, term)).length * 4 +
      terms.topics.filter(term => mentions(query, term)).length;
  }

  function render() {
    const query = normalize(input.value);
    // Both entry points open the same workspace. Route a governance question
    // to the experiment stage without adding another search result or tab.
    const organization = list.querySelector('[data-tool="organization-intelligence"]');
    const terms = vocabulary.governance;
    const governance = terms.methods.some(term => mentions(query, term)) ||
      terms.topics.some(term => mentions(query, term)) && !vocabulary["organization-intelligence"].methods.some(term => mentions(query, term));
    organization.setAttribute("href", governance ? "?tab=governance" : "?tab=organization-intelligence");
    const ranked = choices.map(link => ({link, score: (query ? score(link, query) : 0) +
      (link === organization && governance ? 5 : 0)}));
    ranked.sort((a, b) => b.score - a.score);
    const matches = ranked.filter(item => item.score > 0).length;
    ranked.forEach(({link, score}, i) => {
      link.hidden = matches > 0 && !score;
      if (list.children[i] !== link) list.insertBefore(link, list.children[i]);
    });
    clear.hidden = input.value.length === 0;
    let message = "";
    if (query) {
      if (matches) {
        message = window.__f("research.guide.matches", {n: matches});
        if (message === "research.guide.matches") message = "找到 " + matches + " 个相关工具";
      } else {
        message = window.__("research.guide.fallback", "没有找到明确匹配。可以从「实施方案」开始，或选择下面最接近的问题。");
      }
    }
    feedback.textContent = message;
  }

  const url = new URL(location.href);
  if (url.searchParams.has("seat") && url.searchParams.has("session")) {
    guide.hidden = true;
    return;
  }
  const explicit = url.hash === "#rwToolGuide";
  guide.open = explicit;
  if (explicit) {
    url.hash = "";
    history.replaceState(history.state, "", url);
    input.focus();
  }
  input.addEventListener("input", render);
  window.addEventListener("pageshow", render);
  clear.addEventListener("click", () => {
    input.value = "";
    render();
    input.focus();
  });
  document.addEventListener("locale-changed", render);
  document.querySelector(".rw-tabs").addEventListener("click", event => {
    if (event.target.closest(".rw-tab")) guide.open = false;
  });
  list.addEventListener("click", event => {
    const link = event.target.closest("a[data-tool]");
    if (!link || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const tab = tabs.get(link.dataset.tool);
    if (!tab) return;
    event.preventDefault();
    if (link.dataset.tool === "organization-intelligence") {
      window.GAOrganizationWorkspace.open(new URL(link.href).searchParams.get("tab"));
      guide.open = false;
    } else tab.click();
    if (link.dataset.tool === "plan") {
      document.querySelector('#rwWorkflow [data-step="material"]').click();
    }
    if (link.dataset.tool === "plan" && input.value.trim()) {
      const material = document.getElementById("rwText");
      const idea = document.querySelector('input[name="rwKind"][value="idea"]');
      if (idea.checked && !material.value && !document.getElementById("rwRun").disabled) {
        material.value = input.value.trim();
        material.dispatchEvent(new Event("input", {bubbles: true}));
      }
    }
    const pane = document.getElementById(tab.getAttribute("aria-controls"));
    pane.tabIndex = -1;
    pane.focus();
    pane.scrollIntoView({block: "start"});
  });
})();
