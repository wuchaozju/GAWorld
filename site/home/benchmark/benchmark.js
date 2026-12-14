import { setupLocalRuns } from "./local-runs.js";
import { setupSnapshots } from "./snapshots.js";

(() => {
  "use strict";
  const byId = (id) => document.getElementById(id);
  const suite = byId("suite"), model = byId("model"), search = byId("search");
  const axes = { functional: ["task", "tools", "memory"], human: ["psych", "s2", "simbench", "population"] };
  const suites = {
    task: {
      batch: "A38", title: ["任务问答", "Task Q&A"], metric: ["准确率或首次通过率", "Accuracy or pass@1"],
      rule: ["各数据集采用准确率或首次提交通过率，格式错误也计入评分。部分任务只抽取了原数据集中的一部分题目，展开行可查看抽样量。",
        "Each dataset uses accuracy or first-attempt pass rate. Format failures count toward the score. Some tasks use a subset of the original questions. Expand a row to see the sample size."],
    },
    tools: {
      batch: "A39", title: ["工具使用", "Tool use"], metric: ["平均奖励", "Mean reward"], decimal: true,
      rule: ["采用校准后的 v2 协议，在相同工具环境中分别测试单个智能体和三人组。均值只计入有效评分，排除环境审计剔除的记录。",
        "The calibrated v2 protocol tests single agents and teams of three with common tools. Mean reward excludes results withdrawn after the environment audit."],
    },
    memory: {
      batch: "A40", title: ["记忆检索", "Memory"], metric: ["记忆任务得分", "Memory score"], decimal: true,
      rule: ["各记忆任务沿用自己的评分规则。MemoryAgentBench 混合了不同子任务，其均值仅用于检查评测覆盖情况。",
        "Each memory task keeps its own scoring rule. MemoryAgentBench mixes different subtasks, so its mean is only useful for checking coverage."],
    },
    psych: {
      batch: "A40", title: ["心理实验", "Psychology"], metric: ["选择一致率", "Choice agreement"],
      rule: ["Psych-101 按实验分别计算给定条件下模拟选择与真人选择一致的比例。这里采用改编指标，不能与官方负对数似然直接比较。",
        "For each Psych-101 experiment, this measures how often simulated choices match human choices given the same context. This adapted metric is separate from the official negative log-likelihood."],
    },
    s2: {
      batch: "A40", title: ["社会调查", "Surveys"], metric: ["选项准确率", "Option accuracy"],
      rule: ["S2Bench 使用 local160 样本，核对模拟回答和问卷原选项。数据集下方列出调查轮次、样本划分和提示方法。",
        "S2Bench compares responses with survey choices in the local160 sample. Each row identifies the wave, split and prompting method."],
    },
    simbench: {
      batch: "A40", title: ["群体分布", "Group distributions"], metric: ["有效回答的总变差距离", "Total variation on valid responses"], decimal: true, lower: true,
      rule: ["SimBench 比较模型估计的选项分布与真人分布。距离仅统计格式有效的回答。有效回答很少时，即使距离很小也不能代表整组表现。",
        "SimBench compares estimated choice distributions with human data. Only valid responses contribute to the distance. A small distance on a few valid answers tells us little about the full sample."],
    },
    population: {
      batch: "A40", title: ["行为实验", "Behavioral games"], metric: ["归一化 Wasserstein 距离", "Normalized Wasserstein distance"], decimal: true, lower: true,
      rule: ["在相同实验、提示配置和采样温度 T 下，比较有效行为与真人行为的分布。格式无效的输出不计入距离，全无有效输出时不显示分数。",
        "Compare distributions of valid actions with human behavior for each experiment, prompt configuration and sampling temperature T. Invalid actions are excluded. Without valid actions there is no score."],
    },
  };
  const modelNames = {
    "glm53-coding-low": "GLM-5.3",
    "glm53-flash-coding-low": "GLM-5.3-Flash",
    "qwen35-27b-local": "Qwen3.5-27B Q4",
  };
  const pageSize = 10;
  let data, axis = "functional", page = 0, english = false;
  const t = (zh, en) => english ? en : zh;
  let localLabels, snapshotLabels;
  const textNodes = [...document.querySelectorAll("[data-en]")].map(el => [el, el.textContent]);
  const labels = [...document.querySelectorAll("[data-en-label]")].map(el => [el, el.getAttribute("aria-label")]);

  function localize() {
    document.documentElement.lang = t("zh-CN", "en");
    for (const [el, zh] of textNodes) el.textContent = t(zh, el.dataset.en);
    for (const [el, zh] of labels) el.setAttribute("aria-label", t(zh, el.dataset.enLabel));
    search.placeholder = t("搜索数据集或实验", "Search results");
    localLabels?.();
    snapshotLabels?.();
    if (data) chooseAxis(axis);
  }

  function chooseAxis(next) {
    const previous = suite.value;
    axis = next;
    for (const button of document.querySelectorAll(".axis button")) {
      button.setAttribute("aria-pressed", button.value === axis);
    }
    suite.replaceChildren(...axes[axis].map(key => {
      const spec = suites[key];
      return new Option(t(...spec.title) + " · " + spec.batch, key);
    }));
    if (axes[axis].includes(previous)) suite.value = previous;
    else resetSuite();
    render();
  }

  function resetSuite() {
    search.value = "";
    page = 0;
  }

  function node(tag, className, content) {
    const el = document.createElement(tag);
    el.className = className;
    if (content != null) el.textContent = content;
    return el;
  }

  function filteredRows() {
    const query = search.value.trim().toLowerCase();
    return data.groups[suite.value].filter(row =>
      [row.name, row.variant].join(" ").toLowerCase().includes(query));
  }

  // Each result tuple is [score, scored, format failures or A39 audit exclusions].
  function comparison(row, spec) {
    const tools = suite.value === "tools";
    const details = node("details", "comparison");
    const summary = node("summary", "columns");
    const name = node("span", "dataset");
    name.append(node("strong", "", row.name));
    if (row.variant) name.append(node("small", "", row.variant));
    if (row.name === "MemoryAgentBench") name.append(node("small", "", t("仅供检查覆盖情况", "Coverage only")));
    if (suite.value === "psych" || spec.lower) {
      name.append(node("small", "", t("计划样本 ", "Planned ") + row.planned));
    }
    summary.append(name);

    const breakdown = node("div", "columns breakdown");
    const sample = node("span", "sample", t("计划样本 ", "Planned ") + row.planned);
    if (row.total) sample.append(node("small", "", t("原数据集 ", "Source size ") + row.total));
    breakdown.append(sample);

    row.results[model.selectedIndex].forEach(([score, count, failed], i) => {
      const cell = node("span", "cell");
      const value = score === null ? "—" : spec.decimal ? score.toFixed(3) : (score * 100).toFixed(1) + "%";
      const bar = node("span", "bar");
      if (score !== null) bar.style.setProperty("--score", score * 100 + "%");
      cell.append(node("span", "platform", data.platforms[i]), bar, node("b", "value", value));
      if (spec.lower) {
        cell.append(node("small", "coverage", (count - failed) + "/" + count + t(" 有效", " valid")));
      } else if (count !== row.planned || score === null || (!tools && count === failed)) {
        const status = !count ? (failed ? t("已剔除", "Withdrawn") : t("未评分", "Unscored"))
          : !tools && count === failed ? t("全部格式无效", "All invalid")
          : count + "/" + row.planned + t(" 已评分", " scored");
        cell.append(node("small", "status", status));
      }
      summary.append(cell);
      const info = node("span", "info");
      info.append(node("span", "platform", data.platforms[i]),
        node("span", "", t("已评分 ", "Scored ") + count + "/" + row.planned),
        node("small", "", (tools ? t("审计剔除 ", "Withdrawn ") : t("格式错误 ", "Format failures ")) + failed));
      breakdown.append(info);
    });
    details.append(summary, breakdown);
    return details;
  }

  function render() {
    const spec = suites[suite.value];
    const rows = filteredRows();
    const start = page * pageSize;
    const end = Math.min(start + pageSize, rows.length);
    const direction = spec.lower ? t("↓ 越低越好", "↓ Lower is better") : t("↑ 越高越好", "↑ Higher is better");
    byId("metric").replaceChildren(t(...spec.metric), node("span", "direction", direction));
    byId("protocol").textContent = spec.batch + " · " + t(...spec.title);
    byId("protocol").hidden = false;
    byId("explanation").textContent = t(...spec.rule);
    byId("rows").replaceChildren(...rows.slice(start, end).map(row => comparison(row, spec)));
    byId("empty").hidden = rows.length > 0;
    byId("export").disabled = !rows.length;
    byId("count").textContent = rows.length
      ? t(`第 ${start + 1}–${end} 项，共 ${rows.length} 项`, `${start + 1}–${end} of ${rows.length} results`)
      : t("0 项", "0 results");
    byId("prev").disabled = page === 0;
    byId("next").disabled = end === rows.length;
  }

  function exportCsv() {
    const key = suite.value;
    const spec = suites[key];
    const columns = ["snapshot_utc", "batch", "suite", "model", "dataset", "variant", "platform",
      "metric", "direction", "score_0_to_1", "scored", "planned", key === "tools" ? "withdrawn" : "format_failures"];
    if (spec.lower) columns.push("valid");
    const lines = [columns.join(",")];
    for (const row of filteredRows()) {
      row.results[model.selectedIndex].forEach(([score, count, failed], i) => {
        const fields = [data.capturedAt, spec.batch, key, model.value, row.name, row.variant, data.platforms[i],
          spec.metric[1], spec.lower ? "lower" : "higher", score, count, row.planned, failed];
        if (spec.lower) fields.push(count - failed);
        lines.push(fields.map(field => '"' + String(field ?? "").replaceAll('"', '""') + '"').join(","));
      });
    }
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob(["\uFEFF" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" }));
    link.download = `GAWorld-${spec.batch}-${key}-${model.value}.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  async function loadSnapshot() {
    byId("loading").hidden = false;
    byId("error").hidden = true;
    try {
      const response = await fetch("results.json");
      if (!response.ok) throw new Error(response.status);
      const template = await response.json();
      const previous = await fetch("20261102.json").then(r => r.ok ? r.json() : null).catch(() => null);
      model.replaceChildren(...template.models.map(id => new Option(modelNames[id] || id, id)));
      snapshotLabels = setupSnapshots(template, previous, item => {
        data = item;
        chooseAxis(axis);
      }, t);
      document.querySelector(".legend").append(...template.platforms.map(name => node("span", "platform", name)));
      byId("explorer").hidden = false;
    } catch {
      data = null;
      byId("error").hidden = false;
    } finally {
      byId("loading").hidden = true;
    }
  }

  try { english = localStorage.getItem("gaworld-language") === "en"; } catch {}
  localize();
  byId("language").hidden = false;
  byId("language").addEventListener("click", () => {
    english = !english;
    try { localStorage.setItem("gaworld-language", t("zh", "en")); } catch {}
    localize();
  });
  document.querySelectorAll(".axis button").forEach(button =>
    button.addEventListener("click", () => chooseAxis(button.value)));
  suite.addEventListener("change", () => { resetSuite(); render(); });
  search.addEventListener("input", () => { page = 0; render(); });
  model.addEventListener("change", render);
  for (const id of ["prev", "next"]) {
    byId(id).addEventListener("click", () => {
      page += id === "next" ? 1 : -1;
      render();
      document.querySelector("#rows summary").focus({ preventScroll: true });
      byId("results").scrollIntoView();
    });
  }
  byId("export").addEventListener("click", exportCsv);
  byId("retry").addEventListener("click", loadSnapshot);
  localLabels = setupLocalRuns(t);
  loadSnapshot();
})();
