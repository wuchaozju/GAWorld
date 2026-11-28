/* Headless render smoke test for the Future Forecast panel.
 *
 *   node site/dashboard/forecast.test.js
 *
 * Plain node, no framework, no browser — the same convention as
 * worlds.test.js. The panel draws strings into elements by id, so the test
 * stubs a DOM, feeds it one finished run, and asserts on the rendered HTML.
 * A typo'd element id, an unescaped label or a missing locale key would
 * leave every Python test green and the page blank.
 */
"use strict";

var path = require("path");
var HERE = __dirname;

var OVERVIEW = {
  events: [
    { id: "cold_wave", name: "寒潮", origin: "endogenous", summary: "强冷空气南下。",
      honest_note: "天气域的事件由环境生成器每天产出。",
      forms: ["持续低温", "急剧降温"], signature: { type: "natural", topic: "extreme",
      keywords: ["寒潮"], min_severity: 0.3 }, state_effects: {}, impacts: [] },
    { id: "earthquake", name: "地震", origin: "exogenous", summary: "突发地震。",
      honest_note: "外生事件：环境生成器不会自发产出地震。", forms: [], signature: {},
      state_effects: {}, impacts: [] },
  ],
  horizons: [
    { key: "1w", label: "一周后", unit: "day", span_steps: 7, after_steps: 7, total_steps: 14,
      total_days: 14, event_day: 7, event_step: 6 },
    { key: "3m", label: "三个月后", unit: "month", span_steps: 3, after_steps: 2, total_steps: 5,
      total_days: 150, event_day: 90, event_step: 2 },
  ],
  cities: [{ slug: "wuzhen", name: "乌镇" }, { slug: "london", name: "伦敦" }],
  limits: { seeds: [3, 5, 8], residents: [6, 12, 18, 24], max_horizon_days: 365,
    default_seeds: 3, default_residents: 12 },
  /* The bands the verdict uses, with the numbers that decide them. The
     server sends these so the page's table cannot drift from the bands
     the verdict actually applies. */
  bands: [
    { key: "near_certain", label: "几乎必然发生", range_label: "80% 以上", lower: 0.8 },
    { key: "likely", label: "更可能发生", range_label: "50%–80%", lower: 0.5 },
    { key: "risk", label: "存在风险", range_label: "20%–50%", lower: 0.2 },
    { key: "unlikely", label: "在本次设定下不太可能", range_label: "20% 以下", lower: 0.0 },
    { key: "insufficient", label: "证据不足", range_label: "跑完的安静世界少于 2 个", lower: null },
  ],
  /* The registry's real shape: {name, type, model, is_default}. A fixture
   * with a made-up shape would let a broken picker pass. */
  providers: [
    { name: "minimax", type: "anthropic", model: "MiniMax-M3", is_default: true },
    { name: "ollama_gemma4", type: "ollama", model: "gemma4:e4b", is_default: false },
  ],
  runs: [{ id: "fc_20261120_120000", city_name: "乌镇", created_at: "2026-11-20 12:00:00",
    verdict: { label: "更可能发生" } }],
};

var RUN = {
  id: "fc_20261120_120000",
  city: "wuzhen",
  city_name: "乌镇",
  event: { id: "cold_wave", name: "寒潮", origin: "endogenous",
    honest_note: "天气域的事件由环境生成器每天产出。" },
  horizon_label: "三个月后",
  seeds: 3,
  residents: 12,
  mechanism: { frequency: 0.6666667, hits: 2, ok_worlds: 3, quiet_worlds: 3, suspects: 1,
    hit_events: [{ world_id: "s1-baseline", first_day: 2,
      matches: [{ name: "<script>alert(1)</script>寒潮", type: "natural", severity: 0.7, day: 2 }] }] },
  resident: { rate: 0.5, n: 12, invalid: 0, forms: { "本地行业停摆": 3 },
    responses: { prepare: 5 },
    labels: { response: { prepare: "提前准备" }, occurs: { yes: "会发生", partial: "部分发生" } },
    answers: [{ agent_id: 31, agent_name: "邵启明", occurs: "yes",
      one_line: "三个月内大概率会受一次寒潮影响" }] },
  agreement: "consistent",
  verdict: { key: "likely", label: "更可能发生" },
  impact: { effects: [{ metric: "stress", metric_label: "压力", mean: 0.12,
    ci_low: 0.02, ci_high: 0.2, p: 0.03, q: 0.09, n: 12 }] },
  cost: { total: 438, worlds: 6, steps: 5 },
};

var els = {};

function makeEl(id) {
  return {
    id: id, innerHTML: "", textContent: "", value: "", disabled: false, hidden: false,
    dataset: {},
    classList: { toggle: function () {}, add: function () {}, remove: function () {} },
    addEventListener: function () {},
    getAttribute: function () { return null; },
    setAttribute: function () {},
    querySelector: function () { return null; },
    querySelectorAll: function () { return []; },
  };
}

global.document = {
  readyState: "complete",
  getElementById: function (id) { els[id] = els[id] || makeEl(id); return els[id]; },
  querySelectorAll: function () { return []; },
  addEventListener: function () {},
  createElement: function () { return makeEl("created"); },
};
global.setInterval = function () { return 0; };
global.clearInterval = function () {};

/* The panel reads window.location and window.__; both are stubbed so the
   script can be loaded outside a browser. */
global.window = {
  location: { search: "", pathname: "/site/dashboard/research.html" },
  history: { replaceState: function () {} },
  alert: function () {},
  confirm: function () { return true; },
};

/* The panel reads the form's current values, so the elements it renders into
   are created up front with the values the assertions expect: three months,
   three seeds, twelve residents — 6 worlds × 5 steps × 12 residents = 360
   briefs, plus the environment, appraisal and rehearsal calls = 438. */
[
  "fcCity", "fcHorizon", "fcEvent", "fcSeeds", "fcSample", "fcProvider",
  "fcCustomWrap", "fcCustomName", "fcCustomDescription", "fcCustomOrigin",
  "fcCustomKeywords", "fcStart", "fcEventNote", "fcEstimate", "fcProgress",
  "fcVerdict", "fcTracks", "fcImpact", "fcResidentTrack", "fcBands",
].forEach(function (id) {
  els[id] = makeEl(id);
});
els.fcHorizon.value = "3m";
els.fcSeeds.value = "3";
els.fcSample.value = "12";
els.fcEvent.value = "cold_wave";

var LOCALE = require(path.join(HERE, "locales", "zh-CN.json"));
var LOCALE_EN = require(path.join(HERE, "locales", "en.json"));
var missingKeys = [];

/* The explainer lives in the HTML, not in the panel's JavaScript, so the
   runtime check above never sees its keys. A key that is missing from a
   locale leaves the Chinese text in place on an English page — quiet,
   and wrong. So the panel's own HTML is read here and every forecast key
   it names is looked up in both locales. */
var HTML = require("fs").readFileSync(path.join(HERE, "research.html"), "utf8");
var htmlKeys = [];
var keyRe = /data-i18n="(forecast\.[^"]+)"/g;
var found;
while ((found = keyRe.exec(HTML)) !== null) {
  if (htmlKeys.indexOf(found[1]) < 0) htmlKeys.push(found[1]);
}
var missingHtmlKeys = [];
htmlKeys.forEach(function (key) {
  if (!Object.prototype.hasOwnProperty.call(LOCALE, key)) missingHtmlKeys.push(key + " (zh-CN)");
  if (!Object.prototype.hasOwnProperty.call(LOCALE_EN, key)) missingHtmlKeys.push(key + " (en)");
});
global.__ = function (key) {
  if (Object.prototype.hasOwnProperty.call(LOCALE, key)) return LOCALE[key];
  missingKeys.push(key);
  return key;
};
global.__f = function (key, params) {
  var text = global.__(key);
  Object.keys(params || {}).forEach(function (name) {
    text = text.split("{" + name + "}").join(String(params[name]));
  });
  return text;
};
global.window.__ = global.__;
global.window.__f = global.__f;

var requested = [];
global.fetch = function (url) {
  requested.push(String(url));
  var body = String(url).indexOf("/api/research/forecast/") >= 0 ? RUN : OVERVIEW;
  return Promise.resolve({
    ok: true, status: 200,
    json: function () { return Promise.resolve(JSON.parse(JSON.stringify(body))); },
  });
};

require(path.join(HERE, "forecast.js"));

setTimeout(function () {
  var verdict = els.fcVerdict.innerHTML;
  var tracks = els.fcTracks.innerHTML;
  var impact = els.fcImpact.innerHTML;
  var residents = els.fcResidentTrack.innerHTML;
  var estimate = els.fcEstimate.innerHTML;
  var bands = els.fcBands.innerHTML;
  var all = [verdict, tracks, impact, residents, estimate, bands].join("");

  var checks = [
    ["the verdict is shown", verdict.indexOf("更可能发生") >= 0],
    ["the disclaimer is on the page", all.indexOf("经验频率") >= 0],
    ["the mechanism track shows its frequency", tracks.indexOf("67%") >= 0],
    ["the resident track shows its rate", tracks.indexOf("50%") >= 0],
    ["the two tracks' agreement is stated", tracks.indexOf("两轨一致") >= 0],
    ["the effects table shows the interval", impact.indexOf("0.120") >= 0],
    ["the effects table names the metric the way the report does",
      impact.indexOf("压力") >= 0],
    ["the residents' forms are listed", residents.indexOf("本地行业停摆") >= 0],
    ["the residents' responses are named", residents.indexOf("提前准备") >= 0 && residents.indexOf("prepare（") < 0],
    ["the form follows the run that is open", els.fcEvent.value === "cold_wave" &&
      els.fcHorizon.value === "3m" && els.fcSeeds.value === "3" && els.fcSample.value === "12"],
    ["the cost estimate is shown before running", estimate.indexOf("444") >= 0],
    ["the model picker names the providers", els.fcProvider.innerHTML.indexOf("minimax") >= 0 &&
      els.fcProvider.innerHTML.indexOf("[object Object]") < 0],
    ["labels are escaped", all.indexOf("<script>alert") < 0],
    ["nothing leaks undefined or NaN", all.indexOf("undefined") < 0 && all.indexOf("NaN") < 0],
    ["every locale key the panel asks for exists", missingKeys.length === 0],
    ["the explainer's locale keys exist in both languages", missingHtmlKeys.length === 0 &&
      htmlKeys.length > 10],

    /* The plain-language explanations: the page has to say what the
       numbers mean, not only show them. */
    ["the band table is drawn with the thresholds", bands.indexOf("50%–80%") >= 0 &&
      bands.indexOf("20% 以下") >= 0],
    ["the run's own band is marked", bands.indexOf("is-current") >= 0 &&
      bands.indexOf("这次落在这一档") >= 0],
    ["the verdict says which band it landed in", verdict.indexOf("50%–80%") >= 0],
    ["the verdict explains the band in plain words",
      verdict.indexOf("一半以上城市走到了这一步") >= 0],
    ["the mechanism track says what it counts", tracks.indexOf("什么都没加") >= 0],
    ["the agreement is explained", tracks.indexOf("两条轨说的不是同一件事") >= 0],
    ["the resident track says it is intuition, not a result",
      tracks.indexOf("此刻的直觉") >= 0],
    ["the events the city wrote are listed with their day",
      tracks.indexOf("寒潮") >= 0 && tracks.indexOf("第 2 天") >= 0],
    ["the residents' own sentences are shown",
      residents.indexOf("邵启明") >= 0 && residents.indexOf("三个月内大概率会受一次寒潮影响") >= 0],
  ];

  var failed = 0;
  checks.forEach(function (pair) {
    if (!pair[1]) failed++;
    process.stdout.write((pair[1] ? "  ok   " : "  FAIL ") + pair[0] + "\n");
  });
  if (missingKeys.length) process.stdout.write("    missing: " + missingKeys.join(", ") + "\n");
  if (missingHtmlKeys.length) {
    process.stdout.write("    missing in the HTML: " + missingHtmlKeys.join(", ") + "\n");
  }
  if (failed) {
    process.stdout.write("forecast.test.js: " + failed + " check(s) failed\n");
    process.exit(1);
  }
  process.stdout.write("forecast.test.js: all " + checks.length + " checks passed\n");
}, 0);
