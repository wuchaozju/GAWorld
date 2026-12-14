/* Exercise topic switching and the shared resident picker through analytics.js. */
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const html = fs.readFileSync(__dirname + "/analytics.html", "utf8");
const script = fs.readFileSync(__dirname + "/analytics.js", "utf8");
const zh = require("./locales/zh-CN.json");
const en = require("./locales/en.json");

function fixture() {
  return {
    overview: {frame_count: 8, agent_count: 2, metric_count: 1, city_indicators: [{day: 1}]},
    "state-history": {
      available: true, metrics: ["emotion"],
      agents: [{id: 2, name: "阿青"}, {id: 23, name: "老李"}],
      series: {emotion: {2: [0.2, 0.6]}},
      deltas: {emotion: {2: {first: 0.2, last: 0.6, delta: 0.4}}},
    },
    economy: {
      available: true, series_keys: ["balance", "income", "expense"], wealth: [],
      ledger: [{id: 23, name: "老李", days: [1, 5], balance: [10, 20]},
        {id: 88, name: "小陈", days: [2], balance: [12]}],
    },
    social: {available: false},
    behavior: {available: false},
    events: {available: true, type_counts: {}, impact_counts: {},
      timeline: [{day: 1, events: [], policy: {name: "<涨价>", description: "试行", time: "10:30"}}]},
  };
}

function harness(data = fixture()) {
  const listeners = new Map(), controls = new Map();
  function el(id) {
    if (!controls.has(id)) controls.set(id, {
      hidden: false, innerHTML: "", value: "", style: {}, attrs: {},
      addEventListener(type, fn) { listeners.set(id + type, fn); },
      setAttribute(name, value) { this.attrs[name] = value; },
      querySelector(selector) { return el(id + selector); },
      querySelectorAll() { return this.innerHTML.match(/data-agent=/g) || []; },
    });
    return controls.get(id);
  }
  const topics = {}, panels = {};
  for (const [, topic, panel] of html.matchAll(/data-an-topic="([^"]+)" aria-controls="([^"]+)"/g)) {
    topics[topic] = Object.assign(el(topic), {dataset: {anTopic: topic}});
    panels[topic] = Object.assign(el(panel), {dataset: {anPanel: topic}});
  }
  const document = {
    body: {hasAttribute: () => true}, getElementById: el, addEventListener() {},
    querySelectorAll(selector) {
      if (selector === "[data-an-topic]") return Object.values(topics);
      if (selector === "[data-an-panel]") return Object.values(panels);
      return [];
    },
  };
  const window = {addEventListener() {}, GAWorldResultsCore: require("./results-core.js")};
  vm.runInNewContext(script.replace("if (!managed) load();", "window.reportBody = reportBody;"), {
    window, document, URLSearchParams, requestAnimationFrame() {}, MutationObserver: class {observe() {}},
    __: key => zh[key], __f: (key, values) => zh[key].replace(/{(\w+)}/g, (_, k) => values[k]),
    fetch: async url => ({ok: true, json: async () => ({
      me: {mode: "accounts", user: {role: "member"}}, runs: {runs: [{id: "a"}, {id: "b"}]}, ...data,
    })[url.split("?")[0].split("/").pop()]}),
  });
  const click = (id, target) => listeners.get(id + "click")({target: {closest: () => target}});
  const search = value => { el("anAgentSearch").value = value; listeners.get("anAgentSearchinput")(); };
  return {api: window.GAWorldAnalytics, el, topics, panels, click, search, document, window, report: window.reportBody};
}

test("topic controls name their panels and have matching locale placeholders", () => {
  const {panels} = harness();
  assert.equal(Object.keys(panels).length, 7);
  for (const [, topic, panel] of html.matchAll(/data-an-topic="([^"]+)" aria-controls="([^"]+)"/g)) {
    assert.ok(html.includes('id="' + panel + '" data-an-panel="' + topic + '"'));
  }
  for (const [, key] of (html + script).matchAll(/"(analytics\.[\w_]+)"/g)) {
    assert.ok(zh[key] && en[key], key);
    assert.deepEqual(zh[key].match(/{\w+}/g), en[key].match(/{\w+}/g), key);
  }
});

test("topic availability follows the actual run data, including policy-only frames", async () => {
  const data = fixture();
  const {api, topics, panels, el, click} = harness(data);
  assert.equal(await api.loadRun("a"), true);
  assert.equal(topics.social.disabled, true);
  assert.equal(topics.city.disabled, false);
  assert.equal(panels.overview.hidden, false);
  click("anTopics", topics.events);
  assert.equal(panels.overview.hidden, true);
  assert.equal(panels.events.hidden, false);
  assert.match(el("anEventTimeline").innerHTML, /&lt;涨价&gt;.*试行.*10:30/);
  assert.doesNotMatch(el("anEventTimeline").innerHTML, /<svg/);
  data.events = {available: false};
  data["state-history"] = {available: false, metrics: [], agents: []};
  assert.equal(await api.loadRun("b"), true);
  assert.equal(topics.events.disabled, true);
  assert.equal(panels.overview.hidden, false);
  assert.equal(api.selectTopic("history"), "economy");
  assert.equal(el("anRunNote").hidden, false);
});

test("run replacement during metadata or section reads leaves the stale panels and exports closed", async () => {
  const data = fixture();
  const {api, el} = harness(data);
  assert.equal(await api.loadRun("a", "23", [], "old"), true); // Legacy sources may lack a timestamp.
  assert.match(el("anEconGrid").innerHTML, /<svg/);
  data.runs = {runs: [{id: "a", generated_at: "new"}]};
  assert.equal(await api.loadRun("a", "23", [], "old"), false);
  assert.equal(el("anEconGrid").innerHTML, "");
  assert.equal(el("anTopics").hidden, true);
  assert.match(el("exportState").textContent, /刷新数据/);
  data.overview.generated_at = "changed-again";
  assert.equal(await api.loadRun("a", null, [], "new"), false);
  data.overview.generated_at = "new";
  data.events.meta = {generated_at: "another"};
  assert.equal(await api.loadRun("a", null, [], "new"), false);
  assert.equal(el("anOverview").innerHTML, "");
  assert.match(el("anStatus").textContent, /重新选择/);
});

test("a snapshot without a ledger and a run without economy both clear the prior charts and controls", async () => {
  const data = fixture();
  const {api, topics, el} = harness(data);
  await api.loadRun("a", "23");
  api.selectTopic("economy");
  assert.match(el("anEconSeriesPicker").innerHTML, /data-econ/);
  data.economy = {available: true, wealth: [{id: 8, name: "新居民", balance: 22}]};
  assert.equal(await api.loadRun("b"), true);
  assert.equal(el("anEconControls").hidden, true);
  assert.equal(el("anEconLegend").innerHTML, "");
  assert.equal(el("anEconSeriesPicker").innerHTML, "");
  assert.match(el("anEconGrid").innerHTML, /财富快照/);
  assert.match(el("anEconWealth").innerHTML, /新居民/);
  data.economy = {available: false};
  assert.equal(await api.loadRun("a"), true);
  assert.equal(topics.economy.disabled, true);
  assert.equal(el("anEconWealth").innerHTML, "");
});

test("the last 30 event records keep their original timeline offsets and recheck replay links", async () => {
  const data = fixture();
  data.events.timeline = Array.from({length: 31}, (_, index) => ({
    index: index * 7, day: 1, events: [{name: "test", type: "weather", severity: 0.2}],
    policy: index === 29 ? {name: "公告"} : {},
  }));
  data.events.type_counts = {weather: 31};
  const {api, el, click, window} = harness(data);
  const visits = [], match = data.events.timeline[29];
  window.GAWorldReplay = {canLocate: frame => frame === match, locate: frame => visits.push(frame)};
  assert.equal(await api.loadRun("a"), true);
  const rows = el("anEventTimeline").innerHTML;
  assert.doesNotMatch(rows, /data-an-event="0"/);
  assert.match(rows, /<div class="an-event" data-an-event="30"/);
  assert.equal(rows.match(/<button type="button" class="an-event" data-an-event="29"/g).length, 2);
  click("anEventTimeline", {dataset: {anEvent: "29"}});
  window.GAWorldReplay.canLocate = () => false;
  click("anEventTimeline", {dataset: {anEvent: "29"}});
  assert.deepEqual(visits, [match]);
});

test("HTML export includes every populated topic and materializes the deferred social graph", async () => {
  const data = fixture();
  data.social = {available: true, nodes: [{id: 2, kind: "agent", label: "甲"}, {id: 23, kind: "agent", label: "乙"}],
    links: [{source: 2, target: 23, role: "朋友", closeness: 0.7, trust: 0.8}], tier_counts: {}, role_counts: {}};
  const {api, el, panels, document, report} = harness(data);
  assert.equal(await api.loadRun("a"), true);
  assert.equal(el("anSocialGraph").innerHTML, "");
  const copy = Object.values(panels).map(panel => ({...panel, remove() { this.removed = true; }}));
  const removed = [];
  const clone = {querySelector: () => ({
    querySelectorAll(selector) {
      if (selector === "[data-an-panel]") return copy;
      if (selector === "select") return [];
      return selector.split(", ").map(name => ({remove() { removed.push(name); }}));
    },
    innerHTML: "",
  })};
  document.querySelector = () => ({cloneNode: () => clone});
  report();
  assert.match(el("anSocialGraph").innerHTML, /<svg.*朋友/);
  assert.ok(removed.includes("#anTopics") && removed.includes(".an-pickers"));
  for (const panel of copy) {
    if (panel.dataset.anPanel === "behavior") assert.ok(panel.removed);
    else assert.ok(!panel.hidden && !panel.removed, panel.dataset.anPanel);
  }
  assert.equal(panels.social.hidden, true);
});

test("resident search preserves selections, deltas ignore missing observations and clear stays empty", async () => {
  const {api, el, click, search} = harness();
  assert.equal(await api.loadRun("a", "2", [{id: 2, name: "<阿青>"}]), true);
  api.selectTopic("history");
  assert.match(el("anAgentPicker").innerHTML, /&lt;阿青&gt;/);
  assert.match(el("anEconGrid").innerHTML, /没有逐日账本/);
  search("#2");
  assert.doesNotMatch(el("anAgentPicker").innerHTML, /老李/);
  search("李");
  assert.doesNotMatch(el("anAgentPicker").innerHTML, /阿青/);
  click("anAgentPicker", {dataset: {agent: "23"}, classList: {toggle: () => true}, setAttribute() {}});
  assert.match(el("anStateLegend").innerHTML, /阿青.*老李/);
  assert.match(el("anStateGrid").innerHTML, /Δ \+0\.400 · 1/);
  api.selectTopic("economy");
  assert.match(el("anEconLegend").innerHTML, /无记录.*老李/);
  click("anAgentClear");
  assert.match(el("anEconGrid").innerHTML, /请至少选择/);
  assert.doesNotMatch(el("anEconGrid").innerHTML, /<svg/);
  click("anAgentReset");
  assert.equal(el("anAgentSearch").value, "");
  assert.match(el("anEconLegend").innerHTML, /老李.*小陈/);
  // Day 2 is one quarter of the distance between days 1 and 5. An
  // isolated observation is visible even though no line can be drawn.
  assert.match(el("anEconGrid").innerHTML, /<circle cx="103\.5"/);
  api.clear();
  assert.equal(el("anTopics").hidden, true);
  assert.equal(el("anAgentPicker").innerHTML, "");
  assert.equal(el("anStateLegend").innerHTML, "");
});

test("overview explains the recorded period and all-resident mean while the state view follows selections", async () => {
  const data = fixture();
  data.overview.day_span = {first: 3, last: 6};
  data.overview.top_movers = [{metric: "emotion", mean_delta: 0.2}];
  const history = data["state-history"];
  history.sampled = true;
  history.series.emotion[23] = [0];
  history.deltas.emotion[23] = {first: 0, last: 0, delta: 0};
  const {api, el} = harness(data);
  assert.equal(await api.loadRun("a", "2"), true);
  assert.match(el("anOverviewReading").innerHTML, /3–6.*8 帧.*2 人.*0\.1000.*0\.3000.*\+0\.2000/);
  assert.match(el("anStateReading").innerHTML, /1 人.*0\.200.*0\.600.*\+0\.400.*抽样/);
  assert.match(el("anStateGrid").innerHTML, /<th scope="row">.*阿青.*0\.200.*0\.600.*\+0\.400/);
  api.focus("23");
  assert.match(el("anStateReading").innerHTML, /无法比较/);
  assert.match(el("anStateGrid").innerHTML, /0\.000.*仅 1 次/);
  api.clear();
  for (const key of ["anStateReading", "anEconReading", "anOverviewReading"]) assert.equal(el(key).innerHTML, "");
});

test("ledger readings use each resident's observed dates, mark single samples and distinguish series by line style", async () => {
  const data = fixture();
  const ledger = data.economy.ledger[0];
  ledger.days = [1, 3, 7, 8];
  ledger.balance = [null, 48000, 32000, null];
  const {api, el, click} = harness(data);
  await api.loadRun("a");
  api.selectTopic("economy");
  click("anAgentReset");
  assert.match(el("anEconReading").innerHTML, /1 人.*48,000\.00.*32,000\.00.*-16,000\.00/);
  assert.match(el("anEconGrid").innerHTML, /48,000\.00.*第 3 天.*32,000\.00.*第 7 天.*-16,000\.00/);
  assert.match(el("anEconGrid").innerHTML, /小陈.*12\.00.*仅 1 次/);
  assert.match(el("anEconLegend").innerHTML, /stroke-dasharray="none".*stroke-dasharray="8 4"/);
  click("anAgentClear");
  assert.equal(el("anEconReading").innerHTML, "");
});
