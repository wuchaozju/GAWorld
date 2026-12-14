"use strict";

// 配置面板纯逻辑的单测。settings.js 的渲染决定全部走这里，所以这里的失败
// 一定会反映到浏览器侧。
//
//   node site/dashboard/settings-core.test.js

const test = require("node:test");
const assert = require("node:assert/strict");
const core = require("./settings-core.js");

/* ------------------------------------------------------------------ 导航 */

test("分组导航按 group id 排序，且每组只含自己的分区", () => {
  const sections = [
    { id: "economy", title: "经济", group: "society" },
    { id: "simulation", title: "仿真", group: "run" },
    { id: "llm", title: "模型", group: "run" },
    { id: "family", title: "家庭", group: "society" },
  ];
  const groups = core.groupSections(sections, { run: { zh: "跑起来" } });
  assert.deepEqual(groups.map((g) => g.id), ["run", "society"]);
  assert.deepEqual(groups[0].sections.map((s) => s.id), ["simulation", "llm"]);
  assert.deepEqual(groups[1].sections.map((s) => s.id), ["economy", "family"]);
});

test("没有 group 的分区落到 other，不会消失", () => {
  const groups = core.groupSections([{ id: "mystery", title: "?" }], {});
  assert.equal(groups.length, 1);
  assert.equal(groups[0].id, "other");
  assert.equal(groups[0].sections[0].id, "mystery");
});

test("未知的新分组排在已知组之后，但相对顺序不变", () => {
  const sections = [
    { id: "a", group: "brand_new" },
    { id: "b", group: "brand_new" },
    { id: "c", group: "run" },
  ];
  const groups = core.groupSections(sections, {});
  assert.deepEqual(groups.map((g) => g.id), ["run", "brand_new"]);
  assert.deepEqual(groups[1].sections.map((s) => s.id), ["a", "b"]);
});

/* --------------------------------------------------------------- 来源 */

test("environment_config.json 与环境变量盖住的项被标成改不动", () => {
  const sources = { "a.b": "env_file", "a.c": "env", "a.d": "dashboard", "a.e": "default" };
  assert.equal(core.provenance("a.b", sources).shadowed, true);
  assert.equal(core.provenance("a.b", sources).editable, false);
  assert.equal(core.provenance("a.c", sources).shadowed, true);
  assert.equal(core.provenance("a.d", sources).shadowed, false);
  assert.equal(core.provenance("a.d", sources).editable, true);
  assert.equal(core.provenance("a.missing", sources).source, "default");
});

test("相对默认值的判断认得出改了又改回", () => {
  const defaults = { n: 3, s: "x" };
  assert.equal(core.differsFromDefault("n", 5, defaults), true);
  assert.equal(core.differsFromDefault("n", 3, defaults), false);
  assert.equal(core.differsFromDefault("s", "x", defaults), false);
  assert.equal(core.differsFromDefault("s", "y", defaults), true);
});

/* ------------------------------------------------------------- 字段行 */

test("字段行只在值真的与默认值不同时才要求显示默认值", () => {
  const ctx = { defaults: { a: 3 }, sources: {}, dirty: {} };
  const same = core.fieldRow("a", 3, ctx);
  assert.equal(same.changed, false);
  assert.equal(same.showDefault, false);

  const diff = core.fieldRow("a", 9, ctx);
  assert.equal(diff.changed, true);
  assert.equal(diff.showDefault, true);
  assert.equal(diff.defaultText, "3");
});

test("字段行拿未保存的草稿值作当前值，并标出 dirty", () => {
  const ctx = { defaults: { a: 3 }, sources: {}, dirty: { a: 7 } };
  const row = core.fieldRow("a", 3, ctx);
  assert.equal(row.value, 7);
  assert.equal(row.dirty, true);
  assert.equal(row.changed, true);
});

test("只读子树里的项标成 locked", () => {
  const ctx = { defaults: {}, sources: {}, dirty: {}, readOnly: ["llm.providers"] };
  assert.equal(core.fieldRow("llm.providers.x", 1, ctx).locked, true);
  assert.equal(core.fieldRow("llm.routing.default", "a", ctx).locked, false);
});

test("默认值为 undefined 时不显示默认值那一栏", () => {
  const row = core.fieldRow("nope", 5, { defaults: {}, sources: {} });
  assert.equal(row.showDefault, false);
});

/* --------------------------------------------------------------- 搜索 */

test("搜索命中中英文两种语言的标签", () => {
  const doc = { label: "通胀", label_en: "Inflation", help: "物价上涨" };
  assert.equal(core.matchesQuery("economy.x", doc, "通胀"), true);
  assert.equal(core.matchesQuery("economy.x", doc, "inflation"), true);
  assert.equal(core.matchesQuery("economy.x", doc, "物价"), true);
  assert.equal(core.matchesQuery("economy.x", doc, "货币"), false);
});

test("空搜索词命中一切", () => {
  assert.equal(core.matchesQuery("a.b", {}, ""), true);
  assert.equal(core.matchesQuery("a.b", {}, "   "), true);
});

test("命中分组后显示子项，来源筛选和各层计数一致", () => {
  const tree = { grp: { child: { leaf: 1 }, other: [] }, unrelated: false };
  const docs = { grp: { label: "通胀" }, "grp.child.leaf": { help_en: "Price index" } };
  const all = core.visibleCounts(tree, docs, "通胀");
  assert.equal(all.grp, 2);
  assert.equal(all["grp.child.leaf"], 1);
  assert.equal(all.unrelated, 0);
  const configured = core.visibleCounts(tree, docs, "通胀", { "grp.other": "env" });
  assert.equal(configured.grp, 1);
  assert.equal(configured["grp.child"], 0);
  assert.equal(configured["grp.other"], 1);
  assert.equal(core.visibleCounts(tree, docs, "PRICE").grp, 1);
  assert.equal(core.visibleCounts(tree, docs, "无关").grp, 0);
});

/* --------------------------------------------------------------- 计数 */

test("叶子计数递归到叶子，分组本身不算一项", () => {
  // 导航上那个「配置项 957」数的是叶子：分组只是容器。
  assert.equal(core.countLeaves({ a: 1, b: 2 }), 2);
  assert.equal(core.countLeaves({ a: { b: 1, c: 2 } }), 2);
  assert.equal(core.countLeaves({ a: { b: { c: 1 } } }), 1);
  assert.equal(core.countLeaves({}), 1);
});

test("覆盖计数只数属于本分区的路径", () => {
  const sources = { "economy.a": "dashboard", "economy.b": "dashboard", "llm.c": "dashboard" };
  assert.equal(core.countOverridden(sources, ["economy"]), 2);
  assert.equal(core.countOverridden(sources, ["llm"]), 1);
  assert.equal(core.countOverridden(sources, ["other"]), 0);
});

/* ----------------------------------------------------------- 待保存清单 */

test("待保存清单带上原值与新值", () => {
  // 读取时的生效配置是嵌套的树，待保存的键是点分路径。
  const summary = core.pendingSummary({ "a.b": 5 }, { a: { b: 3 } }, {});
  assert.equal(summary.length, 1);
  assert.equal(summary[0].fromText, "3");
  assert.equal(summary[0].toText, "5");
  assert.equal(summary[0].shadowed, false);
});

test("待保存清单里没有默认值的项，原值留空而不是编一个", () => {
  const summary = core.pendingSummary({ "a.b": 5 }, {}, {});
  assert.equal(summary[0].fromText, "");
  assert.equal(summary[0].from, undefined);
});

test("被 environment_config.json 盖住的待保存项被标出", () => {
  const summary = core.pendingSummary({ "a.b": 5 }, {}, { "a.b": "env_file" });
  assert.equal(summary[0].shadowed, true);
});

/* --------------------------------------------------------------- 路径 */

test("显示路径从分区根起算，同名的子项不再分不清", () => {
  const keys = ["economy", "llm"];
  assert.equal(core.displayPath("economy.spending.food", keys), "spending.food");
  assert.equal(core.displayPath("economy.food", keys), "food");
  // 不属于任何分区时原样返回，不丢信息。
  assert.equal(core.displayPath("other.thing", keys), "other.thing");
});

/* --------------------------------------------------------------- 预览 */

test("短说明只取第一句，并在过长时截断", () => {
  assert.equal(core.shortDescription("跑几个仿真日。天数决定成本。", 96), "跑几个仿真日");
  assert.equal(core.shortDescription("How many days to run. It drives cost.", 96), "How many days to run");
  assert.equal(core.shortDescription("x".repeat(200), 20).length, 20);
  assert.equal(core.shortDescription("", 96), "");
  assert.equal(core.shortDescription(undefined, 96), "");
});
test("预览值把长文本截断，短文本照原样", () => {
  assert.equal(core.previewValue("short", 20), "short");
  assert.equal(core.previewValue("x".repeat(50), 10).length, 10);
  assert.equal(core.previewValue(undefined), "");
  assert.equal(core.previewValue(null), "null");
  assert.equal(core.previewValue(42), "42");
});
