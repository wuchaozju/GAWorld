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
  mechanism: { frequency: 0.6666667, hits: 2, ok_worlds: 3, suspects: 1,
    hit_events: [{ world_id: "s1-baseline", first_day: 2,
      matches: [{ name: "<script>alert(1)</script>寒潮", type: "natural", severity: 0.7 }] }] },
  resident: { rate: 0.5, n: 12, invalid: 0, forms: { "本地行业停摆": 3 },
    responses: { prepare: 5 }, labels: { response: { prepare: "提前准备" } } },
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
  "fcVerdict", "fcTracks", "fcImpact", "fcResidentTrack",
].forEach(function (id) {
  els[id] = makeEl(id);
});
els.fcHorizon.value = "3m";
els.fcSeeds.value = "3";
els.fcSample.value = "12";
els.fcEvent.value = "cold_wave";

var LOCALE = require(path.join(HERE, "locales", "zh-CN.json"));
var missingKeys = [];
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
  var all = [verdict, tracks, impact, residents, estimate].join("");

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
    ["the cost estimate is shown before running", estimate.indexOf("444") >= 0],
    ["the model picker names the providers", els.fcProvider.innerHTML.indexOf("minimax") >= 0 &&
      els.fcProvider.innerHTML.indexOf("[object Object]") < 0],
    ["labels are escaped", all.indexOf("<script>alert") < 0],
    ["nothing leaks undefined or NaN", all.indexOf("undefined") < 0 && all.indexOf("NaN") < 0],
    ["every locale key the panel asks for exists", missingKeys.length === 0],
  ];

  var failed = 0;
  checks.forEach(function (pair) {
    if (!pair[1]) failed++;
    process.stdout.write((pair[1] ? "  ok   " : "  FAIL ") + pair[0] + "\n");
  });
  if (missingKeys.length) process.stdout.write("    missing: " + missingKeys.join(", ") + "\n");
  if (failed) {
    process.stdout.write("forecast.test.js: " + failed + " check(s) failed\n");
    process.exit(1);
  }
  process.stdout.write("forecast.test.js: all " + checks.length + " checks passed\n");
}, 0);
