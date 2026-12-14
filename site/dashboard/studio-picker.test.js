"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const GAWorldResidentFilters = require("./resident-filters.js");

const studio = fs.readFileSync(path.join(__dirname, "studio.js"), "utf8");
const agents = [
  { id: 12, name: "叶青林", job: "记者", gender: "男" },
  { id: 7, name: "<林>", job: "工程师", gender: "女" },
  { id: 1, name: "叶青", job: "记者", gender: "女" },
];

function picker(currentId = 7) {
  const elements = new Map();
  const $ = selector => {
    if (!elements.has(selector)) elements.set(selector, Object.assign(new EventTarget(), { value: "" }));
    return elements.get(selector);
  };
  const gender = { dataset: { rf: "gender" }, value: "" };
  $("#studioFilters").querySelectorAll = () => [gender];
  const context = {
    document: Object.assign(new EventTarget(), { querySelector: $ }),
    Event, GAWorldResidentFilters,
    __: key => key,
    __f: (_, { count, total }) => `${count}/${total}`,
    fetch: async () => ({ ok: true, json: async () => ({ agents, scope: { city: "test" } }) }),
  };
  const store = vm.runInNewContext(studio + "\nstore;", context);
  Object.assign(store, { agents, currentId });
  context.bindStudioPicker();
  const select = $("#agentSelect");
  const changes = [];
  select.addEventListener("change", () => changes.push(select.value));
  const search = $("#studioSearch");
  const query = text => {
    search.value = text;
    search.dispatchEvent(new Event("input"));
  };
  const enter = extra => search.dispatchEvent(Object.assign(new Event("keydown"), { key: "Enter", ...extra }));
  return { $, store, context, gender, select, changes, query, enter };
}

test("search intersects advanced filters without selecting a different resident, and reset restores the picker", () => {
  const { $, store, gender, select, changes, query } = picker();
  assert.doesNotMatch($("#studioFilters").innerHTML, /data-rf="query"/);
  assert.match(select.innerHTML, /&lt;林&gt;/);
  query(" 记者 ");
  assert.equal($("#studioFilterCount").textContent, "2/3");
  assert.match(select.innerHTML, /studio.outside_results/);
  assert.equal(select.value, "");
  gender.value = "女";
  $("#studioFilters").dispatchEvent(new Event("change"));
  assert.equal($("#studioFilterCount").textContent, "1/3");
  assert.doesNotMatch(select.innerHTML, /叶青林/);
  query("#12");
  assert.match(select.innerHTML, /studio.no_matches/);
  assert.ok($("#agentPrev").disabled && $("#agentNext").disabled);
  $("#studioResetFilters").dispatchEvent(new Event("click"));
  assert.equal($("#studioSearch").value, "");
  assert.equal(gender.value, "");
  assert.equal($("#studioFilterCount").textContent, "3/3");
  assert.equal(store.currentId, 7);
  assert.equal(select.value, "7");
  assert.deepEqual(changes, []);
});

test("Enter prioritizes exact IDs and names, ignores IME confirmation, and uses the native change handler", () => {
  const { $, store, query, enter, changes } = picker();
  query("1");
  enter({ isComposing: true });
  enter({ keyCode: 229 });
  assert.deepEqual(changes, []);
  enter();
  query("叶青");
  enter();
  query("记者");
  enter();
  query("#1");
  assert.equal($("#studioFilterCount").textContent, "1/3");
  enter();
  query("#99");
  enter();
  assert.deepEqual(changes, ["1", "1", "12", "1"]);
  assert.equal(store.currentId, 7);
});

test("previous and next respect filtered order, boundaries and disabled controls", () => {
  const { $, store, context, query, select, changes } = picker();
  query("记者");
  const prev = $("#agentPrev"), next = $("#agentNext");
  assert.ok(prev.disabled && !next.disabled);
  next.dispatchEvent(new Event("click"));
  assert.deepEqual(changes, ["12"]);
  store.currentId = 12;
  context.renderAgentOptions();
  assert.ok(prev.disabled && !next.disabled);
  next.dispatchEvent(new Event("click"));
  store.currentId = 1;
  context.renderAgentOptions();
  assert.ok(!prev.disabled && next.disabled);
  select.disabled = true;
  prev.dispatchEvent(new Event("click"));
  select.disabled = false;
  prev.dispatchEvent(new Event("click"));
  assert.deepEqual(changes, ["12", "1", "12"]);
});

test("roster refresh preserves new drafts and never implicitly selects the first resident", async () => {
  const { store, context, select } = picker(null);
  store.agents = [];
  context.renderAgentOptions();
  assert.match(select.innerHTML, /studio.no_residents/);
  await context.loadAgents();
  assert.equal(store.currentId, null);
  assert.equal(store.residentScope.city, "test");
  assert.match(select.innerHTML, /sample.choose/);
  store.creating = true;
  await context.loadAgents();
  assert.match(select.innerHTML, /sd.new_resident/);
  assert.equal(select.value, "");
  store.browsing = true;
  select.innerHTML = "foreign roster";
  context.renderAgentOptions();
  assert.equal(select.innerHTML, "foreign roster");
});
