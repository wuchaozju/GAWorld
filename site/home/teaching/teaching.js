import { lessons } from "./curriculum.js";
import { setupProjection } from "./projection.js";
import { setupWorksheet } from "./worksheet.js";

const byId = id => document.getElementById(id);
const mounted = path => window.GAWorldURL?.url(path) ?? path;
const durations = {
  20: [2, 3, 5, 6, 4],
  45: [5, 7, 10, 13, 10],
  90: [10, 15, 25, 25, 15],
};
const guides = { interview: "interviews", worlds: "parallel-worlds", negotiation: "policy-games" };
const params = new URLSearchParams(location.search);
const sheet = params.get("view") === "sheet";
let selected = lessons.find(item => item.id === params.get("lesson")) ?? lessons[0];
let minutes = Number(params.get("minutes"));
if (!durations[minutes]) minutes = 45;
let lang = "zh";
try {
  if (localStorage.getItem("gaworld-language") === "en") lang = "en";
} catch { /* Storage is optional on shared classroom computers. */ }

const t = (zh, en) => lang === "en" ? en : zh;
const labels = [...document.querySelectorAll("[data-en]")].map(el => [el, el.textContent]);
const ariaLabels = [...document.querySelectorAll("[data-en-label]")].map(el => [el, el.getAttribute("aria-label")]);
const projection = sheet ? null : setupProjection(t);
const worksheet = sheet ? setupWorksheet(selected.id, t) : null;
const topics = document.querySelectorAll(".topics button");
const lengths = document.querySelectorAll(".duration button");

function lessonURL(showSheet) {
  const url = new URL(location.pathname, location.origin);
  url.searchParams.set("lesson", selected.id);
  url.searchParams.set("minutes", minutes);
  if (showSheet) url.searchParams.set("view", "sheet");
  return url.href;
}

function node(tag, value) {
  const el = document.createElement(tag);
  if (value != null) el.textContent = value;
  return el;
}

function rows(pairs) {
  return pairs.map(([term, value]) => {
    const row = node("div");
    row.append(node("dt", term), node("dd", value));
    return row;
  });
}

let noticeTimeout;
async function copy(value) {
  const manual = byId("manual-copy");
  const feedback = byId("feedback");
  clearTimeout(noticeTimeout);
  manual.hidden = true;
  try {
    await navigator.clipboard.writeText(value);
    feedback.textContent = t("已复制", "Copied");
    noticeTimeout = setTimeout(() => { feedback.textContent = ""; }, 2200);
  } catch {
    feedback.textContent = t("请手动复制下方内容", "Copy the selected text manually");
    manual.value = value;
    manual.hidden = false;
    manual.onblur = () => { manual.hidden = true; feedback.textContent = ""; };
    manual.onkeydown = event => { if (event.key === "Escape") manual.blur(); };
    manual.focus();
    manual.select();
  }
}

function renderQuestions(lesson) {
  const fields = [
    [t("访谈背景", "Context"), lesson.scenario],
    [t("单选题", "Single choice"), t("你对延长阅览室开放时间的提议持什么态度？",
      "What is your view on extending the reading room’s opening hours?")],
    [t("选项 1", "Option 1"), t("支持", "In favor")],
    [t("选项 2", "Option 2"), t("反对", "Against")],
    [t("选项 3", "Option 3"), t("未决定", "Undecided")],
    [t("开放题", "Open question"), t("你做出这个选择的主要理由是什么？", "What is the main reason for your choice?")],
  ];
  byId("fields").replaceChildren(...fields.map(([name, value]) => {
    const row = node("div");
    const button = node("button", t("复制", "Copy"));
    button.setAttribute("aria-label", t("复制", "Copy ") + name);
    button.onclick = () => copy(value);
    row.append(node("strong", name), node("span", value), button);
    return row;
  }));
}

function renderPlan(content) {
  const times = durations[minutes];
  byId("plan-title").dataset.length = minutes + t(" 分钟", " min");
  const pace = {
    20: t("用虚构样例快速练习，每组分享一个发现。", "Use the fictional sample. Share one finding per group."),
    45: t("全班共用一台投影，可选课堂样例或现场操作。", "Use one projector with the sample or run a live exercise."),
    90: t("分组上机，交换记录单，按评分标准互评。", "Work in groups, exchange worksheets and review with the rubric."),
  };
  for (const btn of lengths) btn.setAttribute("aria-pressed", Number(btn.value) === minutes);
  byId("pace").textContent = pace[minutes];
  let end = 0;
  document.querySelector(".schedule").replaceChildren(...content.steps.map((step, i) => {
    const start = end;
    end += times[i];
    const row = node("li");
    const heading = node("h3", step.title);
    heading.append(node("span", start + "–" + end + t(" 分钟", " min")));
    const instruction = node("div");
    instruction.append(heading, node("p", step.instruction));
    const jump = node("button");
    jump.innerHTML = '<svg aria-hidden="true"><use href="#play"/></svg>';
    jump.title = t("投影这一步", "Present this step");
    jump.setAttribute("aria-label", t("投影第 " + (i + 1) + " 步，", "Present step " + (i + 1) + ", ") + step.title);
    jump.onclick = () => projection.showStep(i);
    row.append(node("b", i + 1), instruction, jump);
    return row;
  }));
  byId("worksheet").href = lessonURL(true);
  projection.configure(selected.id, content, times);
}

// In projection, let the class make a prediction before revealing the next round.
function showEvidence(part) {
  const { reveals } = selected;
  const limit = reveals?.[part] ?? Infinity;
  const complete = limit >= selected[lang].sample.length;
  [...byId("evidence").children].forEach((row, i) => { row.hidden = i >= limit; });
  byId("answer").hidden = sheet || !complete;
  byId("reveal").hidden = complete;
  if (complete) return;
  byId("batch").textContent = t("已展示 ", "Shown ") + (part + 1) + " / " + reveals.length;
  byId("more-evidence").textContent = selected.id === "worlds"
    ? t("下一组对照", "Next pair") : t("下一轮", "Next round");
  byId("more-evidence").onclick = () => showEvidence(part + 1);
  byId("all-evidence").onclick = () => showEvidence(reveals.length - 1);
}

function render() {
  const content = selected[lang];
  const interview = selected.id === "interview";
  document.documentElement.lang = t("zh-CN", "en");
  document.title = content.title + (sheet ? t(" · 学生记录单", " · Worksheet") : t(" · 教学指南", " · Teaching")) + " · GAWorld";
  for (const [el, zh] of labels) el.textContent = t(zh, el.dataset.en);
  for (const [el, zh] of ariaLabels) el.setAttribute("aria-label", t(zh, el.dataset.enLabel));

  byId("sample-title").textContent = content.sampleTitle;
  byId("sample-context").textContent = content.scenario;
  byId("memo").querySelector("p").textContent = content.question;
  byId("evidence").replaceChildren(...rows(content.sample));
  if (sheet) {
    byId("back").href = lessonURL(false);
    worksheet(content);
    return;
  }

  byId("answer").querySelector("p").textContent = content.debrief;
  byId("teacher-notes").querySelector("p").textContent = content.debrief;
  for (const btn of topics) btn.setAttribute("aria-pressed", btn.value === selected.id);
  const number = String(lessons.indexOf(selected) + 1).padStart(2, "0");
  byId("subject").textContent = t("第 " + number + " 课", "Lesson " + number) + "  ·  " + content.subject;
  byId("title").textContent = content.title;
  byId("intro").textContent = content.intro;
  byId("scenario").textContent = content.scenario;
  byId("question").textContent = content.question;
  const tool = document.querySelector(".cta");
  tool.href = mounted(selected.toolUrl);
  tool.querySelector("span").textContent = t("打开", "Open ") + content.tool;
  const scores = [2, 2, 3, 3];
  byId("rubric").replaceChildren(...rows(content.rubric.map((label, i) => [label, scores[i]])));
  byId("prep").replaceChildren(...content.prep.map(note => node("li", note)));
  byId("docs").hidden = !guides[selected.id];
  if (guides[selected.id]) byId("docs").href = mounted("/site/home/docs/" + guides[selected.id] + ".html");
  byId("questions").hidden = byId("media").hidden = !interview;
  byId("practice").hidden = interview;
  byId("practice-title").textContent = content.sampleTitle;
  if (interview) renderQuestions(content);
  else document.querySelector("video").pause();
  renderPlan(content);
}

for (const btn of topics) {
  btn.onclick = () => {
    if (btn.value === selected.id) return;
    selected = lessons.find(item => item.id === btn.value);
    history.replaceState(null, "", lessonURL(false));
    render();
  };
}
for (const btn of lengths) {
  btn.onclick = () => {
    if (minutes === Number(btn.value)) return;
    minutes = Number(btn.value);
    history.replaceState(null, "", lessonURL(false));
    renderPlan(selected[lang]);
  };
}
byId("language").onclick = () => {
  lang = lang === "zh" ? "en" : "zh";
  try { localStorage.setItem("gaworld-language", lang); } catch { /* Switch in memory. */ }
  render();
};
byId("print").onclick = byId("print-sample").onclick = () => window.print();
byId("share").onclick = () => copy(lessonURL(true));
byId("local-note").hidden = !["localhost", "127.0.0.1", "[::1]", "0.0.0.0"].includes(location.hostname);
for (const btn of document.querySelectorAll(".show-sample")) {
  btn.onclick = () => {
    byId("answer").open = false;
    showEvidence(byId("projection").open ? 0 : -1);
    byId("sample").showModal();
    byId("sample").scrollTop = 0;
  };
}
byId("close-sample").onclick = () => byId("sample").close();
render();
byId("language").hidden = false;
byId("guide").hidden = sheet;
byId("sheet").hidden = byId("back").hidden = !sheet;
for (const link of document.querySelectorAll(".teacher-link")) link.hidden = sheet;
