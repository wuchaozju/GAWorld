"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const charts = require("./survey-charts.js");
const results = require("./survey-results.js");
const ui = {
  charts,
  t: (key, fallback) => fallback,
  tf: (key, fallback, params) => charts.fill(fallback, params),
};

function fixture() {
  const questions = [
    {id: "q1", kind: "choice", round: 1, multi: true, text: "哪几项重要？"},
    {id: "q2", kind: "boolean", round: 2, text: "你会乘坐吗？"},
  ];
  return {
    title: "公交线路调整",
    respondents: [
      {uid: "agent:east:1", label: "东城·林", kind: "agent", size: 1},
      {uid: "cohort:west:1", label: "西城·学生", kind: "cohort", size: 4},
      {uid: "agent:west:2", label: "西城·周", kind: "agent", size: 1},
    ],
    questions, rounds: [{round: 1}, {round: 2, failures: ["东城网络中断"]}],
    analysis: {questions: [
      {question: questions[0], summary: "票价和班次都很重要",
        stats: {answered: 2, answered_people: 5, missing: 1, rows: [
          {label: "票价", respondents: 2, people: 5, share: 1},
          {label: "班次", respondents: 1, people: 4, share: .8},
        ]},
        breakdown: {city: [
          {value: "default", answered_people: 4, counts: {票价: 1, 班次: 1}, people: {票价: 4, 班次: 4}},
          {value: "east", answered_people: 1, counts: {票价: 1, 班次: 0}, people: {票价: 1, 班次: 0}},
        ]},
      },
      {question: questions[1], stats: {answered: 1, answered_people: 4, missing: 2}},
    ]},
    transcripts: {
      "agent:east:1": {error: "Timeout", answers: [
        {question_id: "q1", choice: ["票价"], text: "每月通勤", reason: "票价影响生活费"},
      ]},
      "cohort:west:1": {answers: [
        {question_id: "q1", choice: ["票价", "班次"], text: "学生想法", reason: "学生想法"},
        {question_id: "q2", boolean: false, reason: "候车太久", degraded: "缺图片"},
      ]},
    },
  };
}

test("weighted results and multi-select breakdowns use each group's own denominator", () => {
  const html = results.render(fixture(), ui);
  assert.match(html, /模拟居民/);
  assert.match(html, /群体回答一次/);
  assert.match(html, /共 2 个问题、2 轮/);
  assert.match(html, /有效回答 2 份.*代表 5 人.*1 份缺失或出错/);
  assert.match(html, /1 份 · 4 人.*80%/);
  assert.match(html, /占比之和可能超过 100%/);
  assert.match(html, /按城市拆分.*默认世界/);
  assert.deepEqual([...html.matchAll(/width:([\d.]+)%/g)].map(match => Number(match[1])), [100, 80, 100, 100, 100, 0]);
  assert.match(html, /id="svDownload"/);
  assert.match(html, /id="svFollowup"/);
});

test("a later error retains earlier answers and missing transcripts stay visible", () => {
  const html = results.render(fixture(), ui);
  assert.match(html, /第 2 轮 · 东城网络中断/);
  assert.match(html, /每月通勤.*票价影响生活费.*Timeout/);
  assert.match(html, /回答：否.*候车太久.*缺图片/);
  assert.equal(html.split("学生想法").length, 2);
  assert.match(html, /西城·周.*未作答/);
});

test("legacy cohort labels include the city and readable axes without replacing custom labels", () => {
  const session = fixture();
  const person = session.respondents[1];
  Object.assign(person, {city: "west", ref: "c001", label: "c001（4人｜age_band=20–29）",
    demographics: {city: "west", age_band: "20–29"}});
  assert.match(results.render(session, ui), /west · c001 · 年龄段 20–29/);
  person.label = "西城 · 大学生";
  assert.match(results.render(session, ui), /西城 · 大学生/);
});

test("report text, option values, answer errors and explanation fields are HTML escaped", () => {
  const session = fixture();
  const injected = '"><img src=x onerror=BAD>';
  session.title = injected;
  session.questions[0].text = injected;
  session.questions[0].id = injected;
  session.analysis.questions[0].summary = injected;
  session.analysis.questions[0].stats.rows[1].label = injected;
  session.transcripts["agent:east:1"].error = injected;
  session.transcripts["cohort:west:1"].answers[1].reason = injected;
  const html = results.render(session, ui);
  assert.doesNotMatch(html, /<img/);
  assert.match(html, /&quot;&gt;&lt;img/);
});

function bind(session) {
  const controls = {};
  for (const id of ["svAnswerReader", "svAnswerQuestion", "svAnswerQuery", "svAnswerIssues",
    "svAnswerCount", "svMoreAnswers", "svTranscripts", "read"]) {
    controls[id] = Object.assign(new EventTarget(), {
      value: "", checked: false, dataset: {svRead: "q1"},
      querySelector: selector => controls[selector.slice(1)],
      querySelectorAll: () => [controls.read],
      replaceChildren() { this.html = ""; },
      insertAdjacentHTML(position, html) { this.html += html; },
      focus() {}, scrollIntoView() {},
      children: [], childElementCount: 25, html: "",
    });
  }
  results.bind(controls.svAnswerReader, session, ui);
  return controls;
}

test("drill-down, keyword and exception filters act on the same individual answer", () => {
  const session = fixture();
  const controls = bind(session);
  const list = controls.svTranscripts;
  const search = controls.svAnswerQuery;
  controls.read.dispatchEvent(new Event("click"));
  assert.equal(controls.svAnswerQuestion.value, "q1");
  assert.match(list.html, /每月通勤/);
  assert.doesNotMatch(list.html, /Timeout|缺图片/);
  search.value = "票价影响生活费";
  search.dispatchEvent(new Event("input"));
  assert.match(list.html, /东城·林/);
  assert.doesNotMatch(list.html, /西城·学生/);
  controls.svAnswerIssues.checked = true;
  controls.svAnswerIssues.dispatchEvent(new Event("change"));
  assert.equal(list.html, "");
  assert.match(controls.svAnswerCount.textContent, /没有匹配/);
  controls.svAnswerQuestion.value = "";
  search.value = "timeOUT";
  search.dispatchEvent(new Event("input"));
  assert.match(list.html, /Timeout/);
  assert.doesNotMatch(list.html, /每月通勤/);
  search.value = "西城";
  search.dispatchEvent(new Event("input"));
  assert.match(list.html, /候车太久/);
  assert.doesNotMatch(list.html, /学生想法/);
});

test("search reaches respondents beyond the first page and reveals unparsed answers", () => {
  const session = fixture();
  const last = session.respondents.pop();
  session.respondents.push(...Array.from({length: 24}, (_, i) => ({uid: String(i), label: "居民" + i})), last);
  session.transcripts[last.uid] = {answers: [{question_id: "q1", text: "选项以外", unparsed: true}]};
  const html = results.render(session, ui);
  assert.doesNotMatch(html, /西城·周/);
  const controls = bind(session);
  controls.svMoreAnswers.dispatchEvent(new Event("click"));
  assert.match(controls.svTranscripts.html, /西城·周/);
  assert.equal(controls.svMoreAnswers.hidden, true);
  controls.svAnswerQuery.value = "选项以外";
  controls.svAnswerQuery.dispatchEvent(new Event("input"));
  assert.match(controls.svTranscripts.html, /西城·周.*选项以外.*未计入统计/);
  assert.doesNotMatch(controls.svTranscripts.html, /东城/);
});
