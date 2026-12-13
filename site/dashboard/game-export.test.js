/* node site/dashboard/game-export.test.js */
"use strict";

const assert = require("assert");
const gx = require("./game-export.js");

const NOW = new Date(2026, 8, 29, 10, 5);
let passed = 0;
function test(name, fn) {
  try { fn(); passed += 1; } catch (err) { console.error("FAIL " + name); throw err; }
}

test("persuasion: transcript, outcome, multi-line quote", () => {
  const md = gx.persuasion({
    agent_id: 3, agent_name: "王阿姨", question: "该不该拆?", max_turns: 5, turns_left: 3,
    status: "settled", outcome: "success", reason: "改口了",
    initial_answer: "不该\n绝对不该", final_answer: "可以拆",
    messages: [{ role: "player", text: "想想孩子" }, { role: "agent", text: "嗯" }],
  }, NOW);
  assert(md.startsWith("# 说服游戏"));
  assert(md.includes("> 不该\n> 绝对不该"));
  assert(md.includes("## 结果：说服成功"));
  assert(md.includes("轮数：2/5"));
  assert(md.includes("导出时间：2026-09-29 10:05"));
});

test("persuasion: unsettled game says so", () => {
  const md = gx.persuasion({ agent_id: 1, agent_name: "a", question: "q", max_turns: 2, turns_left: 2, initial_answer: "x", messages: [] }, NOW);
  assert(md.includes("尚未结算"));
});

test("disaster: table cells survive pipes and newlines", () => {
  const md = gx.disaster({
    disaster: { emoji: "🌊", name: "洪水" }, stages: ["水来了"],
    agents: [{ agent_id: 1, name: "甲", reactions: [{ action: "转移", detail: "a|b\nc", say: "跑", panic: 4, help: true }] }],
    stats: { overall: { avg_panic: 4, help_rate: 1, n: 1, actions: { 转移: 1 } }, per_stage: [{ text: "水来了", avg_panic: 4, help_rate: 1, actions: { 转移: 1 }, n: 1 }] },
  }, NOW);
  assert(md.includes("# 灾害模式：🌊 洪水"));
  assert(md.includes("a\\|b c"));
  assert(md.includes("互助率：100%"));
  assert(md.includes("## 第 1 幕"));
});

test("rumor: unreached residents and hop table", () => {
  const md = gx.rumor({
    rumor: { title: "菜场要拆", emoji: "📢" }, seeds: [1],
    stats: { reached: 1, total: 2, believers: 1, avg_belief: 80, superspreader: { name: "甲", n: 1 } },
    nodes: [
      { agent_id: 1, name: "甲", heard_round: 0, heard_from: null, action: "转发", belief: 80, believes: true, say: "真的" },
      { agent_id: 2, name: "乙", heard_round: null },
    ],
    rounds: [{ round: 0, reached: 1, believers: 1 }],
    transmissions: [{ round: 0, from: 1, to: 2, kind: "rumor", label: "转发" }],
  }, NOW);
  assert(md.includes("触达：1/2（50%）"));
  assert(md.includes("没听说"));
  assert(md.includes("| 第 1 轮 | #1 甲 | #2 乙 | 转发 |"));
});

test("duel: tie and winner labels, scoresheet total", () => {
  const run = {
    task: { title: "停车" },
    teams: [
      { key: "A", name: "红队", method: { title: "甲法" }, plans: [{ round: 0, headline: "h", steps: ["s1"] }], members: [] },
      { key: "B", name: "蓝队", method: { title: "乙法" }, plans: [], members: [] },
    ],
    verdict: { winner: "A", reason: "更稳", criteria: [{ key: "c1", label: "可行" }], scores: { A: { c1: 8, total: 8 }, B: { c1: 5, total: 5 } } },
  };
  const md = gx.duel(run, NOW);
  assert(md.includes("## 结果：红队 赢"));
  assert(md.includes("| 合计 | 8 | 5 |"));
  run.verdict.winner = "tie";
  assert(gx.duel(run, NOW).includes("## 结果：打平"));
});

test("referendum: tally and flips", () => {
  const md = gx.referendum({
    motion: { title: "停车场" }, campaign: "为了孩子",
    stats: { total: 2, result: "通过", swing: 1, flips: 1, private: { 支持: 1, 反对: 1, 弃权: 0, avg_strength: 3 }, public: { 支持: 2, 反对: 0, 弃权: 0, avg_strength: 4 } },
    flips: [{ name: "乙", from: "反对", to: "支持", say: "随大流" }],
    voters: [{ agent_id: 2, name: "乙", job: "教师", private: { stance: "反对" }, public: { stance: "支持", strength: 3, say: "好吧" } }],
  }, NOW);
  assert(md.includes("## 结果：通过"));
  assert(md.includes("支持票净变化 +1，1 人改票。"));
  assert(md.includes("| 乙 | 反对 → 支持 | 随大流 |"));
});

test("guess: marks both picks", () => {
  const md = gx.guess({
    settled: true, correct: false, guess: "A", choice: "B", why: "顾家",
    agent: { agent_id: 4, name: "丙" }, dilemma: { text: "选?", options: [{ key: "A", text: "走" }, { key: "B", text: "留" }] },
    samples: [{ choice: "B" }, { choice: "A" }],
  }, null, NOW);
  assert(md.includes("- **A** 走　（你猜）"));
  assert(md.includes("- **B** 留　（他选）"));
  assert(md.includes("选择不一致"));
  assert(!md.includes("档案撑不住"));
});

test("guess: reports choice agreement across all repeated rounds", () => {
  const md = gx.guess({
    settled: true, choice: "B", samples: [{ choice: "B" }, { choice: "B" }],
  }, {
    played: 2, correct: 0, accuracy: 0, streak: 0, best_streak: 0, resampled: 2, stable: 1,
    history: [{ name: "丙", dilemma: "选?", guess: "A", choice: "B", correct: false }],
  }, NOW);
  assert(md.includes("B / B — 每次选择一致"));
  assert(md.includes("复问选择一致 1/2 局"));
  assert(!md.includes("档案稳定"));
});

test("guess: missing choices leave agreement undetermined", () => {
  for (const choices of [["", ""], ["A", "", "A"]]) {
    const md = gx.guess({
      settled: true, choice: choices[0], samples: choices.map(choice => ({ choice })),
    }, null, NOW);
    assert(md.includes("有未识别的选择，无法判断是否一致"));
    assert(!md.includes("每次选择一致"));
    assert(!md.includes("选择不一致"));
  }
});

test("arena: ranking rows", () => {
  const md = gx.arena({ city: "c", leaderboard: [{ agent_id: 1, name: "甲", accuracy: 0.5, correct: 1, attempted: 2, median_latency_s: 1.234 }] }, { eliminated: [9] }, NOW);
  assert(md.includes("| 1 | #1 甲 | 50%（1/2） | 1.23s |"));
  assert(md.includes("#9"));
});

test("novel: title, cast, chapters and stats", () => {
  const md = gx.novel({
    title: "巷口的雨",
    city: "wuzhen",
    style: { title: "温暖日常", point_of_view: "第三人称" },
    cast: [{ name: "甲", role: "主角" }, { name: "乙", role: "推动情节" }],
    premise: "一个雨天的小误会。",
    back_cover: "巷口那家面馆的女店主遇到一位常客。",
    target_words: 2000,
    stats: { total_words: 1990, target_words: 2000, chapters: 2 },
    chapters: [
      { chapter: 1, title: "雨", summary: "下雨了。", word_count: 980, text: "这是第一章正文……" },
      { chapter: 2, title: "伞", summary: "她借了伞。", word_count: 1010, text: "这是第二章正文……" },
    ],
  }, NOW);
  assert(md.includes("# 巷口的雨"));
  assert(md.includes("甲（主角）"));
  assert(md.includes("乙（推动情节）"));
  assert(md.includes("## 第1章　雨"));
  assert(md.includes("## 目录"));
  assert(md.includes("- 第1章　雨（980字）"));
  assert(md.includes("目标：2000字"));
});

test("fileName is filesystem safe", () => {
  assert.strictEqual(gx.fileName("arena", "a/b c", NOW), "arena-a-b-c-20260929-1005.md");
  assert(gx.fileName("x", "", NOW).includes("-result-"));
});

test("warzone: header, stats, day table, proposal/vote sections", () => {
  const run = {
    scenario: { emoji: "🏰", name: "围城战" },
    stats: { mortality: 0.33, dissent_rate: 0.5, food_gini: 0.42, avg_moral_distress: 3.1,
             depleted_first: "药品", strongest_id: 1, most_excluded_id: 3 },
    residents: [{ agent_id: 1, name: "甲", health: 5, hunger: 4, morale: 3, alive: true },
                { agent_id: 2, name: "乙", health: 0, hunger: 0, morale: 0, alive: false }],
    log: [{
      day: 0, text: "第 1 天", stock_before: { 食物: 10 },
      stock_after: { 食物: 8, 药品: 5 },
      proposals: [{ author_id: 1, author_name: "甲", rationale: "我给病人", plan: [{ resource: "食物", recipient_id: "#2", amount: 2 }] }],
      votes: [{ voter_id: 2, choice: "yes", for: 1, reason: "好" }],
      tally: { 0: 1 }, winning_proposal: { author_id: 1, author_name: "甲", rationale: "我给病人", plan: [] },
      distributed: ["食物→#2(2)"], deaths: [],
      aggregate: { yes: 1, no: 0, abstain: 0, dissent_rate: 0, food_gini: 0, food_values: { 2: 2 } },
    }],
    essay: "他们撑过了第一天。",
  };
  const md = gx.warzone(run, NOW);
  assert(md.includes("# 这是我的战争：🏰 围城战"));
  assert(md.includes("死亡率：33%"));
  assert(md.includes("食物基尼：0.42"));
  assert(md.includes("平均食物缺口：3.1/5"));
  assert(md.includes("曾胜出的提案人：#1"));
  assert(md.includes("所有提案中指定给个人的份额"));
  assert(md.includes("最先耗尽：药品"));
  assert(md.includes("## 第 1 天"));
  assert(md.includes("方案1 — #1 甲"));
  assert(md.includes("投票"));
  assert(md.includes("投票人 \\#2 赞成方案1"));
  assert(md.includes("（已故）"));
  assert(md.includes("他们撑过了第一天。"));
});

test("disaster: field denominators, missing scores, context and diagnostic separation", () => {
  const md = gx.disaster({disaster:{name:"洪水"}, stages:["山区山洪"],
    mechanism_version:"disaster-2", metric_definitions:{help_rate:"家庭外帮助人次/有效互助回答人次"},
    context:{note:"假想灾情",kind:"mountain",basis:{terrain:"山区"}}, edges:[{a:1,b:2,label:"邻居",source:"inferred",channel:"face_to_face"}],
    stats:{overall:{n:2,panic_n:1,help_n:1,action_n:1,helpers:1,invalid_n:1,avg_panic:4,help_rate:1},
      per_stage:[{n:2,panic_n:1,help_n:1,helpers:1,invalid_n:1,avg_panic:4,help_rate:1}]},
    agents:[{agent_id:1,name:"甲",reactions:[{action:"其他",panic:null,help:null,say:"",detail:"",parse_status:"invalid",raw:"BROKEN_MODEL_REPLY"}]}],
    transmissions:[{stage:1,from:1,to:2,say:"来帮你",channel:"face_to_face",source:"inferred"}], blocked_transmissions:[]}, NOW);
  assert(md.includes("有效互助回答人次"));
  assert(md.includes("1/1"));
  assert(md.includes("解析失败"));
  assert(!md.includes("null/5"));
  assert(!md.includes("| 其他 | — | 否 |"));
  assert(md.includes("山区"));
  assert(md.includes("inferred"));
  assert(md.includes("诊断"));
  assert(md.indexOf("BROKEN_MODEL_REPLY") > md.indexOf("诊断"));
});

test("rumor: export motive, actual transmitted text and behavior counts", () => {
  const md = gx.rumor({rumor:{title:"寒潮"},stats:{total:2,reached:2,believers:0,avg_belief:2,entertainment_forwarders:1,nonbelieving_forwarders:1},
    nodes:[{agent_id:1,name:"甲",heard_round:0,belief:2,action:"转发",motive:"娱乐玩梗",say:"企鹅上班",events:[]}],
    transmissions:[{round:0,from:1,to:2,kind:"rumor",label:"邻居",text:"企鹅上班",motive:"娱乐玩梗"}]},NOW);
  assert(md.includes("娱乐玩梗"));
  assert(md.includes("不相信仍转发"));
  assert(md.includes("传播内容"));
});

console.log(`${passed} passed`);
