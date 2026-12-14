/* Headless render smoke test for the External Systems panel.
 *
 *   node site/dashboard/external.test.js
 *
 * Same convention as population.test.js: plain node, no test framework, no
 * browser. It stubs just enough DOM and fetch to boot the panel and asserts
 * the first render produced real content.
 *
 * Worth having because the Python tests cover the endpoints but cannot see the
 * panel: a typo'd element id, a crash in a renderer, or a config tree that
 * emits no inputs would leave every backend test green and the page blank.
 */
"use strict";

var path = require("path");

var HERE = __dirname;

/* Trimmed copy of the real `/api/external-systems/overview` shape. Regenerate
 * the full thing with:
 *   python -c "import json; from gaworld.apps import external_systems_api as a; \
 *     print(json.dumps(a.overview(), ensure_ascii=False))"
 * Note `"Infinity"` in the tax brackets — the wire form the backend sends so
 * the response survives JSON.parse. */
var OVERVIEW = {
  generated_at: "2026-08-01 08:00:00",
  /* Field labels arrive from the server now (overview().labels), resolved
     through gaworld.settings.config_docs and carrying both languages — this
     file used to keep its own 195-entry copy. The fixture mirrors that
     contract, so the assertion below still tests a real rendered label. */
  labels: {
    economy: { zh: "经济 / 货币系统", en: "Economy / money system" },
    monthly_exemption: { zh: "月起征点", en: "Monthly exemption" },
    tax: { zh: "个人所得税", en: "Income tax" },
    macro: { zh: "宏观周期", en: "Macro cycle" },
    initial_inflation_rate: { zh: "初始通胀率", en: "Initial inflation rate" },
    income_tax_exemption: { zh: "个税起征点（元/月）", en: "Income-tax threshold (CNY/month)" },
    "public_sector.schedule": { zh: "换届安排", en: "Changes of government" },
    brackets: { zh: "税率表 [上限, 税率, 速算扣除]", en: "Bracket table [cap, rate, quick deduction]" },
  },
  currency: {
    config: {
      economy: {
        enabled: true,
        currency: "CNY",
        work_days_per_month: 22,
        tax: { monthly_exemption: 5000.0, brackets: [[3000, 0.03, 0], ["Infinity", 0.45, 15160]] },
        // `unemployment_rate` here is a contribution rate; the macro subtree's
        // similarly-named field is a business-cycle indicator. The help lookup
        // must key off the full path or it describes one as the other.
        social_insurance: { pension_rate: 0.08, unemployment_rate: 0.005 },
        macro: { initial_inflation_rate: 0.025, initial_unemployment_rate: 0.052 },
        sectors: { initial_firms_balance: 0.0 },
      },
    },
    runtime: {
      macro: { phase: "expansion", inflation_rate: 0.025, unemployment_rate: 0.052, cumulative_inflation: 1.002 },
      sectors: { firms: 1342.24, government: 468.51, bank: 234.95 },
      money_stock: { initial_system_total: 181229.05, final_system_total: 181229.05, intervention_injected_total: 0.0 },
      conservation: {
        rows: [
          { day: 1, system_total: 181229.05, drift: 0.0 },
          { day: 2, system_total: 181229.05, drift: 0.0 },
          { day: 3, system_total: 181229.05, drift: 0.0 },
        ],
        latest: { day: 3, system_total: 181229.05, drift: 0.0 },
        max_abs_drift: 0.0,
        ok: true,
      },
      wealth: {
        agents: 3, currency: "CNY", total_balance: 96879.2, total_debt: 0.0,
        total_housing_fund: 146890.28, mean_balance: 32293.07, median_balance: 32293.07,
        min_balance: 100.0, max_balance: 60000.0, gini: 0.3142, indebted_agents: 0,
      },
      ledger: [
        { day: 1, income: 100, expense: 56, balance: 1000, net: 44 },
        { day: 2, income: 120, expense: 60, balance: 1060, net: 60 },
        { day: 3, income: 90, expense: 70, balance: 1080, net: 20 },
      ],
      output_dir: "output/economy",
      interventions: {
        pending: [{ id: "iv-abc123", day: null, note: "财政刺激", macro: { phase: "contraction" }, sector_delta: { government: 50000 } }],
        applied: [{ id: "iv-old999", applied_day: 2, note: "", applied_macro: { inflation_rate: 0.09 }, applied_sector_delta: {} }],
        path: "output/economy/interventions.json",
      },
    },
  },
  environment: {
    config: {
      external_environment: {
        enabled: true, seed: 42, max_events_per_tick: 3,
        natural: { daily_weather_chance: 0.95, extreme_events: ["短时强降雨预警"] },
      },
      policy_events: [{ day: 2, time: "10:00", name: "平台用工保护", description: "提高社保覆盖" }],
    },
    runtime: {
      available: true,
      latest_day: 49,
      day_count: 9,
      tick_records: 0,
      mean_severity: 0.524,
      event_type_counts: { natural: 9, economic: 9 },
      timeline_path: "output/environment/timeline.jsonl",
      days: [
        {
          day: 49, date: "2026-09-15", summary: "阴雨减弱但仍多云。",
          events: [
            { type: "natural", name: "雨势减弱", description: "<img src=x onerror=alert(1)>", severity: 0.3, impact_tags: ["mobility"] },
            { type: "political", name: "新型零工监管细则发布", description: "监管细则落地。", severity: 0.7, impact_tags: ["employment"] },
          ],
        },
      ],
    },
  },
  services: {
    config: {
      external_environment_service: { enabled: false, base_url: "http://127.0.0.1:8765", timeout: 6 },
      news: { enabled: true, daily_chance: 0.9 },
      llm: { routing: { "default": "minimax", tasks: { schedule: "minimax" } } },
    },
    runtime: {
      llm_providers: ["minimax", "openai_gpt"],
      llm_routing: { "default": "minimax", tasks: { schedule: "minimax" } },
      news_cache: { path: "data/news_cache.json", entries: 2, exists: true },
      targets: [
        { id: "external_environment_service", label: "外部环境服务", url: "http://127.0.0.1:8765/health", enabled: false },
        { id: "distributed_relay", label: "分布式中继", url: "http://127.0.0.1:8877/health", enabled: true },
      ],
    },
  },
  public: {
    config: {
      public_sector: {
        enabled: true,
        government: "welfare",
        announce: true,
        schedule: [{ day: 30, government: "baseline", note: "换届" }],
        governments: {
          baseline: { name: "现行体制", description: "沿用经济系统。", policies: { income_tax_exemption: null, income_tax_rate_scale: 1.0, pension_daily: 0.0 } },
          welfare: { name: "福利型政府", description: "高税收、高福利。", policies: { income_tax_exemption: 6000.0, income_tax_rate_scale: 1.3, medical_reimbursement: [0.7, 0.95], pension_daily: 120.0 } },
        },
      },
    },
    runtime: {
      enabled: true,
      government: "welfare",
      next_government: "welfare",
      schedule: [{ day: 30, government: "baseline", note: "换届" }],
      governments: [
        { id: "baseline", name: "现行体制", description: "沿用经济系统。", builtin: true, running: false,
          policies: { income_tax_exemption: null, income_tax_rate_scale: 1.0, medical_reimbursement: null, pension_daily: 0.0 },
          summary: [], brief: "本市现任政府：现行体制——沿用经济系统。" },
        { id: "welfare", name: "福利型政府", description: "高税收、高福利。", builtin: true, running: true, decreed: true,
          policies: { income_tax_exemption: 6000.0, income_tax_rate_scale: 1.3, medical_reimbursement: [0.7, 0.95], pension_daily: 120.0, min_hourly_wage: 18.0 },
          summary: ["个税起征点 6000 元/月", "养老金 120 元/天"],
          brief: "本市现任政府：福利型政府——高税收、高福利。现行政策：个税起征点 6000 元/月；养老金 120 元/天。" },
        { id: "green_city", name: "<b>绿色</b>政府", description: "", builtin: false,
          policies: { basic_income_daily: 30.0 }, summary: ["基本收入 30 元/天"], brief: "" },
      ],
      /* The lever catalogue comes from the server (gaworld/public_sector/policy.py);
         the panel must not keep its own copy. */
      levers: [
        { key: "income_tax_exemption", label: "个税起征点", unit: "元/月", kind: "number", min: 0, max: 100000, neutral: null },
        { key: "income_tax_rate_scale", label: "个税税负", unit: "倍", kind: "scale", min: 0, max: 2, neutral: 1.0 },
        { key: "social_insurance_rate_scale", label: "社保缴费", unit: "倍", kind: "scale", min: 0, max: 2, neutral: 1.0 },
        { key: "medical_reimbursement", label: "医保报销", unit: "", kind: "pair", min: 0, max: 1, neutral: null },
        { key: "min_hourly_wage", label: "最低时薪", unit: "元", kind: "number", min: 0, max: 500, neutral: null },
        { key: "unemployment_benefit_daily", label: "失业救济", unit: "元/天", kind: "number", min: 0, max: 10000, neutral: 0.0, transfer: true },
        { key: "pension_daily", label: "养老金", unit: "元/天", kind: "number", min: 0, max: 10000, neutral: 0.0, transfer: true },
        { key: "basic_income_daily", label: "基本收入", unit: "元/天", kind: "number", min: 0, max: 10000, neutral: 0.0, transfer: true },
      ],
      daily: [
        { run: "r1", day: 1, government: "welfare", transfers: { pension_daily: 240.0 }, transfers_total: 240.0, government_balance: -240.0 },
        { run: "r1", day: 2, government: "welfare", transfers: { pension_daily: 240.0 }, transfers_total: 240.0, government_balance: -480.0 },
      ],
      changes: [
        { run: "r1", day: 0, government: "welfare", name: "福利型政府", source: "config", note: "" },
        { run: "r1", day: 2, government: "baseline", name: "现行体制", source: "intervention", note: "<script>x</script>" },
        { run: "r1", day: 4, government: "welfare", name: "福利型政府", source: "schedule", note: "换届" },
      ],
      decrees: [
        { run: "r1", day: 4, government: "welfare", lever: "min_hourly_wage", label: "最低时薪",
          from: 12.0, to: 18.0, note: "上调最低工资",
          effect: [{ path: "min_hourly_income", from: 12.0, to: 18.0 }] },
      ],
      broadcasts: [
        { run: "r1", seq: 1, day: 4, message: "明日起最低时薪上调到 18 元。", delivered: 3, audience: 3 },
      ],
      transfer_totals: { pension_daily: 480.0 },
      latest_balance: -480.0,
      live: { running: true, can_switch: true, can_decree: true, can_broadcast: true },
      records_path: "output/records/public_sector.daily.jsonl",
    },
  },
};

/* ------------------------------------------------------------------ stubs */

var els = {};
var listeners = {};

function makeEl(id) {
  return {
    id: id,
    innerHTML: "",
    textContent: "",
    className: "",
    disabled: false,
    setAttribute: function (key, value) { this[key] = value; },
    value: "",
    dataset: {},
    classList: { toggle: function () {}, add: function () {}, remove: function () {} },
    addEventListener: function (type, fn) {
      listeners[id] = listeners[id] || {};
      listeners[id][type] = fn;
    },
    querySelector: function () { return null; },
    querySelectorAll: function () { return []; },
    parentNode: { classList: { add: function () {}, toggle: function () {} } },
  };
}

global.document = {
  readyState: "complete",
  getElementById: function (id) {
    els[id] = els[id] || makeEl(id);
    return els[id];
  },
  querySelectorAll: function () { return []; },
  addEventListener: function () {},
};

global.window = { confirm: function () { return true; } };

global.fetch = function () {
  return Promise.resolve({
    ok: true,
    status: 200,
    json: function () { return Promise.resolve(JSON.parse(JSON.stringify(OVERVIEW))); },
  });
};

/* The panel draws every string through __()/__f() now, so supply the real
   zh-CN locale rather than a stub that echoes keys: the Chinese assertions
   below keep their meaning, and a typo'd key lands in missingKeys. */
var LOCALE = require(path.join(HERE, "locales", "zh-CN.json"));
var missingKeys = [];
global.__ = function (key) {
  if (!Object.prototype.hasOwnProperty.call(LOCALE, key)) {
    missingKeys.push(key);
    return key;
  }
  return LOCALE[key];
};
global.__f = function (key, params) {
  var text = global.__(key);
  Object.keys(params || {}).forEach(function (name) {
    text = text.split("{" + name + "}").join(String(params[name]));
  });
  return text;
};

require(path.join(HERE, "public-plan.js"));
require(path.join(HERE, "external.js"));

/* ----------------------------------------------------------------- checks */

function switchTo(tab) {
  // The panel binds one delegated click handler on the rail.
  listeners.extTabs.click({ target: { closest: function () { return { dataset: { tab: tab } }; } } });
}

setTimeout(function () {
  var observe = els.extObserve.innerHTML;
  var edit = els.extEdit.innerHTML;
  var meta = els.extTopMeta.innerHTML;

  var checks = [
    // --- currency tab (default) ---
    ["currency observation renders", observe.indexOf("货币系统现状") >= 0],
    ["macro phase is shown", observe.indexOf("扩张") >= 0],
    ["sector pools are listed", observe.indexOf("企业部门账户") >= 0 && observe.indexOf("1,342") >= 0],
    ["conservation verdict is stated plainly", observe.indexOf("实际总额与预期总额相差都小于 0.01") >= 0],
    ["gini is reported", observe.indexOf("0.3142") >= 0],
    ["charts render as inline svg", observe.indexOf("<svg") >= 0],
    ["pending interventions are visible", observe.indexOf("iv-abc123") >= 0],
    ["applied interventions are visible", observe.indexOf("iv-old999") >= 0],

    // The point of the runtime form: it must say the money is really injected.
    ["intervention form is present", edit.indexOf('id="ivSubmit"') >= 0],
    ["intervention form explains sector deltas", edit.indexOf("增减量") >= 0],
    ["config editor emits real inputs", edit.indexOf('data-path="economy.macro.initial_inflation_rate"') >= 0],
    ["booleans render as checkboxes", edit.indexOf('data-kind="bool"') >= 0],
    ["lists fall back to a JSON textarea", edit.indexOf('data-kind="json"') >= 0],
    ["known keys carry Chinese labels", edit.indexOf("月起征点") >= 0],
    ["unbounded tax bracket is preserved for editing", edit.indexOf("Infinity") >= 0],
    ["every locale key the panel asks for exists",
      missingKeys.length === 0 || !process.stdout.write(
        "    missing: " + missingKeys.join(", ") + "\n")],
    ["save starts disabled with nothing dirty", edit.indexOf("disabled") >= 0],
    ["header states the observation time", meta.indexOf("2026-08-01 08:00:00") >= 0],

    // --- hover help ---
    // Every metric on this panel is jargon to someone. The explanations must
    // say what the number *means*, not restate its label.
    ["metrics carry hover help", observe.indexOf('class="help-tip" data-help=') >= 0],
    ["drift measures the largest gap from the adjusted total", observe.includes("相差最多的一次") && observe.includes("同步调整预期总额")],
    ["gini help explains the scale and handling of negative balances", observe.includes("基尼系数越接近 0") && observe.includes("负值按 0 计算")],
    ["unemployment help corrects the obvious misreading", observe.indexOf("还要看各阶段的裁员概率") >= 0],
    ["sector pools are explained in plain language", observe.indexOf("企业发工资、收货款") >= 0],
    ["intervention deltas are explained", edit.includes("增加 5 万") && edit.includes("-50000 会扣除 5 万")],
    ["config card says when edits take effect", edit.indexOf("下一次运行的规则") >= 0],
    ["config knobs carry hover help", edit.indexOf("每月算税前先扣除这个金额") >= 0],
    ["ambiguous keys resolve by full path", edit.indexOf("失业保险的个人缴费比例") >= 0],
    // Tooltips render via textContent, so markdown emphasis would show as
    // literal asterisks.
    ["no markdown leaks into tooltips", (observe + edit).indexOf("**") < 0],
  ];

  switchTo("environment");
  var envObserve = els.extObserve.innerHTML;
  var envEdit = els.extEdit.innerHTML;
  checks = checks.concat([
    ["environment timeline renders", envObserve.indexOf("第 49 天") >= 0],
    ["events carry type badges", envObserve.indexOf("ext-badge t-natural") >= 0],
    ["event severity is drawn", envObserve.indexOf("ext-sev") >= 0],
    // LLM-authored text lands in innerHTML; it must arrive escaped.
    ["llm event text is escaped", envObserve.indexOf("<img src=x") < 0 && envObserve.indexOf("&lt;img") >= 0],
    ["policy event schedule is editable", envEdit.indexOf('data-path="policy_events"') >= 0],
    ["severity bars explain themselves on hover", envObserve.indexOf("严重度 0.3") >= 0],
    ["impact tags explain themselves on hover", envObserve.indexOf("影响居民的哪些方面") >= 0],
    ["policy_events explains why to prefer it", envEdit.indexOf("比调概率靠谱") >= 0],
  ]);

  switchTo("services");
  var svcObserve = els.extObserve.innerHTML;
  var svcEdit = els.extEdit.innerHTML;
  checks = checks.concat([
    ["service targets are listed", svcObserve.indexOf("分布式中继") >= 0],
    ["unprobed targets say so", svcObserve.indexOf("未测试") >= 0],
    ["probe button exists", svcObserve.indexOf('id="svcProbe"') >= 0],
    ["llm routing is shown", svcObserve.indexOf("minimax") >= 0],
    ["llm routing is editable", svcEdit.indexOf('data-path="llm.routing.default"') >= 0],
    ["provider credentials are not rendered", svcEdit.indexOf("providers") < 0],
    ["health statuses are decoded on hover", svcObserve.indexOf("无法连接") >= 0],
    ["llm routing help suggests a real use", svcObserve.indexOf("再为个别任务指定其他模型") >= 0],
  ]);

  switchTo("public");
  var pubObserve = els.extObserve.innerHTML;
  var pubEdit = els.extEdit.innerHTML;
  checks = checks.concat([
    ["current government is named", pubObserve.indexOf("福利型政府") >= 0 && pubObserve.indexOf("个税起征点 6000 元/月") >= 0],
    ["the resident brief is shown", pubObserve.indexOf("ext-brief") >= 0],
    ["governments are compared side by side", pubObserve.indexOf("ext-compare") >= 0 && pubObserve.indexOf("现行体制") >= 0],
    ["a null policy reads as inherited", pubObserve.indexOf("沿用经济设置") >= 0],
    ["rate scales read as percentages", pubObserve.indexOf("130%") >= 0],
    ["reimbursement reads as a range", pubObserve.indexOf("70%–95%") >= 0],
    ["a deficit is flagged", pubObserve.indexOf("ext-tile is-warn") >= 0],
    ["fiscal charts render", pubObserve.indexOf("<svg") >= 0],
    ["changes of government are listed", pubObserve.indexOf("手动换届") >= 0],
    ["user-written text is escaped", (pubObserve + pubEdit).indexOf("<script>") < 0 && (pubObserve + pubEdit).indexOf("<b>绿色") < 0],
    ["next-run picker is present", pubEdit.indexOf('id="pubGovernment"') >= 0 && pubEdit.indexOf('id="pubApply"') >= 0],
    ["live switch is enabled while a run can take it", pubEdit.indexOf('id="pubSwitch">') >= 0],
    ["custom governments can be deleted", pubEdit.indexOf('data-del="green_city"') >= 0],
    ["built-in governments cannot", pubEdit.indexOf('data-del="welfare"') < 0],
    ["the config tree edits government policies",
      pubEdit.indexOf('data-path="public_sector.governments.welfare.policies.income_tax_rate_scale"') >= 0],
    ["a government subtree is labelled by its name", pubEdit.indexOf("福利型政府 · welfare") >= 0],
    ["full-path labels win over the bare key", pubEdit.indexOf("换届安排") >= 0],
    ["levers explain themselves on hover", pubObserve.indexOf("原来 10% 的税率调到 12%") >= 0],
    // 颁布政策 / 政府公告
    ["the decree form lists the levers", pubEdit.indexOf('id="pubLever"') >= 0 && pubEdit.indexOf("个税起征点（元/月）") >= 0],
    ["the decree form takes a new value", pubEdit.indexOf('id="pubValue"') >= 0 && pubEdit.indexOf('id="pubDecreeNote"') >= 0],
    ["a decree can be broadcast with it", pubEdit.indexOf('id="pubDecreeBroadcast"') >= 0],
    ["the announcement form is present", pubEdit.indexOf('id="pubBroadcastMessage"') >= 0],
    ["both actions are enabled while a run can take them",
      pubEdit.indexOf('id="pubDecree">') >= 0 && pubEdit.indexOf('id="pubBroadcast">') >= 0],
    ["a promulgated policy is listed with its before and after",
      pubObserve.indexOf("最低时薪") >= 0 && pubObserve.indexOf("12 → 18") >= 0],
    ["a decree says what it changed in the economy", pubObserve.indexOf("min_hourly_income") >= 0],
    ["an announcement is listed with how many residents read it",
      pubObserve.indexOf("明日起最低时薪上调到 18 元。") >= 0 && pubObserve.indexOf("3/3") >= 0],
    ["a government changed this run is marked", pubObserve.indexOf("本轮已改") >= 0],
    ["no locale key is missing after the public tab",
      missingKeys.length === 0 || !process.stdout.write("    missing: " + missingKeys.join(", ") + "\n")],
  ]);

  var failed = 0;
  checks.forEach(function (pair) {
    if (!pair[1]) failed++;
    process.stdout.write((pair[1] ? "  ok   " : "  FAIL ") + pair[0] + "\n");
  });

  if (failed) {
    process.stdout.write("external.test.js: " + failed + " check(s) failed\n");
    process.exit(1);
  }
  process.stdout.write("external.test.js: all " + checks.length + " checks passed\n");
}, 30);
