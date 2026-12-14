/* Unit tests for the home-mode panel renderer (home.js).
 *
 *   node site/dashboard/home.test.js
 *
 * Plain node, no framework, no browser — exercises the pure DOM helpers
 * (el, renderHomePanel) the way the survey-charts.test.js convention does.
 * The DOM is mocked just enough to satisfy the renderer; we don't need a
 * full document, just createElement + a fake root.
 */
"use strict";

const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

// Minimal DOM mock. Just enough surface for the renderer to build a tree and
// walk it; the assertions don't care about pixel layout, only structure.
class FakeClassList {
  constructor() { this.set = new Set(); }
  add(c) { this.set.add(c); }
  remove(c) { this.set.delete(c); }
  contains(c) { return this.set.has(c); }
  toggle(c, active) { if (active) this.add(c); else this.remove(c); }
}

function makeNode(tag) {
  const node = {
    tag,
    children: [],
    attrs: {},
    handlers: {},
    textContent: "",
    classList: new FakeClassList(),
    className: "",
    setAttribute(k, v) { this.attrs[k] = v; },
    getAttribute(k) { return this.attrs[k] ?? null; },
    hasAttribute(k) { return k in this.attrs; },
    addEventListener(type, fn) { this.handlers[type] = fn; },
    appendChild(child) {
      if (child == null) return child;
      if (typeof child === "string") {
        const wrapper = { text: child, children: [], classList: new FakeClassList() };
        this.children.push(wrapper);
        return wrapper;
      }
      this.children.push(child);
      return child;
    },
    querySelectorAll(sel) {
      assert.equal(sel, ".home-room[data-room]");
      return collect(this).filter(n => n.classList.contains("home-room") && n.hasAttribute("data-room"));
    },
    querySelector(sel) {
      const m = sel.match(/\.home-room\[data-room="([^"]+)"\]/);
      if (!m) return null;
      const target = m[1];
      const stack = [...this.children];
      while (stack.length) {
        const n = stack.shift();
        if (n.attrs && n.attrs["data-room"] === target) return n;
        if (n.children) stack.push(...n.children);
      }
      return null;
    },
    get innerHTML() { return ""; },
    set innerHTML(_v) {
      this.children = [];
    },
  };
  // Mirror className writes into the classList so assertions can use either.
  Object.defineProperty(node, "className", {
    get() { return Array.from(node.classList.set).join(" "); },
    set(v) {
      node.classList.set.clear();
      String(v || "").split(/\s+/).filter(Boolean).forEach((c) => node.classList.set.add(c));
    },
  });
  return node;
}

const fakeDoc = {
  createElement(tag) { return makeNode(tag); },
  createTextNode(text) { return { text, children: [], classList: new FakeClassList() }; },
  createDocumentFragment() { return makeNode("fragment"); },
};

// Load the source as a script — it writes `window.HomePanel` on execution.
const code = fs.readFileSync(__dirname + "/home.js", "utf8");
const sandbox = { window: {}, document: fakeDoc, console };
sandbox.globalThis = sandbox.window;
vm.createContext(sandbox);
vm.runInContext(code, sandbox);
const HomePanel = sandbox.window.HomePanel;
assert.ok(HomePanel, "HomePanel not exported");
assert.strictEqual(typeof HomePanel.render, "function");
assert.strictEqual(typeof HomePanel.highlightCurrentRoom, "function");

let passed = 0;

function test(name, fn) {
  try {
    fn();
    passed += 1;
  } catch (err) {
    console.error("FAIL: " + name);
    console.error(err && err.message ? err.message : err);
    process.exit(1);
  }
}

const PAYLOAD = {
  has_home: true,
  summary: { home_id: "agent_1", home_node: "Lakeview Tower", rooms: ["living_room", "kitchen"], room_count: 2, ambiance_quality: "comfortable", vibe: "warm" },
  design: {
    home_id: "agent_1",
    home_node: "Lakeview Tower",
    rooms: {
      living_room: { name: "客厅", size_sqm: 16, furniture: ["沙发", "茶几", "电视"] },
      kitchen: { name: "厨房", size_sqm: 8, furniture: ["灶台", "抽油烟机"] },
      bedroom: { name: "卧室", size_sqm: 12, furniture: ["床"] },
    },
    ambiance_quality: "comfortable",
    vibe: "采光不错，养了几盆绿植",
    at_home_activities: {
      living_room: ["看电视", "刷手机"],
      kitchen: ["做饭", "泡茶"],
      bedroom: ["睡觉", "敷面膜"],
    },
  },
  recent_observations: [
    { day: 1, time: "07:30", current_room: { key: "kitchen", name: "厨房" }, ambiance: { lighting: "晨光初起", sound: "厨房传来锅碗声" } },
    { day: 1, time: "12:00", current_room: { key: "living_room", name: "客厅" }, ambiance: { lighting: "自然光", sound: "电视/手机的低语" } },
    { day: 1, time: "18:30", current_room: { key: null }, ambiance: {} },  // out
  ],
};

function collect(root) {
  const out = [];
  const stack = [...root.children];
  while (stack.length) {
    const n = stack.shift();
    if (n.classList) out.push(n);
    if (n.children) stack.push(...n.children);
  }
  return out;
}

function render(payload, helpers = {}) {
  const root = makeNode("div");
  HomePanel.render(payload, { root, t: (k) => k, ...helpers });
  return root;
}

test("renders empty state when payload is missing", () => {
  const root = render(null);
  const node = collect(root).find(n => n.classList.contains("home-empty"));
  assert.ok(node.classList.contains("home-empty"));
  // Nothing was asked for yet: that is not "the resident has no home".
  assert.ok(node.textContent.includes("尚无居家模式数据"));
});

test("renders empty state when has_home is false", () => {
  const root = render({ has_home: false });
  assert.ok(collect(root).some(n => n.classList.contains("home-empty")));
});

test("says the resident has no home when the server says so", () => {
  const root = render({ has_home: false, reason: "no_home_design" });
  const text = collect(root).find(n => n.classList.contains("home-empty")).textContent;
  assert.ok(text.includes("还没有家"), text);
  assert.ok(!text.includes("失败"), text);
});

test("shows the server's reason when the endpoint failed", () => {
  const root = render({ has_home: false, reason: "error", error: "HTTP 500" });
  const text = collect(root).find(n => n.classList.contains("home-empty")).textContent;
  assert.ok(text.includes("失败"), text);
  assert.ok(text.includes("HTTP 500"), text);
});

test("a flat rebuilt from the roster says it is a preview", () => {
  const root = render({ ...PAYLOAD, source: "preview" });
  const note = collect(root).find((n) => n.classList.contains("home-preview-note"));
  assert.ok(note, "preview note missing");
  assert.ok(note.textContent.includes("推算"), note.textContent);
});

test("a flat from the run carries no preview note", () => {
  const root = render({ ...PAYLOAD, source: "run" });
  const note = collect(root).find((n) => n.classList.contains("home-preview-note"));
  assert.ok(!note, "a simulated home must not be labelled a preview");
});

test("renders four-cell summary, vibe, rooms, ambiance, observations", () => {
  const root = render(PAYLOAD);
  const nodes = collect(root);
  // Each section contributes one or more rows; just sanity-check the structure.
  const has = (cls) => nodes.some((n) => n.classList.contains(cls));
  assert.ok(has("home-summary-grid"), "summary grid missing");
  assert.ok(has("home-vibe"), "vibe missing");
  assert.ok(has("home-rooms"), "rooms container missing");
  assert.ok(has("home-ambiance"), "ambiance grid missing");
  assert.ok(has("home-observations"), "observations block missing");
});

test("summary counts only the at-home observations within the returned tail", () => {
  const root = render(PAYLOAD);
  const grid = collect(root).find((n) => n.classList.contains("home-summary-grid"));
  assert.strictEqual(grid.children.length, 4);
  const values = grid.children.map((c) => {
    const val = c.children.find((k) => k.classList && k.classList.contains("home-summary-value"));
    return val ? val.textContent : null;
  });
  assert.deepStrictEqual(values, ["3", "36 m²", "舒适", "2"]);
});

test("room cards carry the furniture string", () => {
  const root = render(PAYLOAD);
  const wrap = collect(root).find((n) => n.classList.contains("home-rooms"));
  const living = wrap.children.find((c) => c.attrs["data-room"] === "living_room");
  assert.ok(living, "living_room card missing");
  assert.equal(living.tag, "div", "without an onRoom handler the room is static");
  assert.ok(!living.hasAttribute("aria-pressed"));
  const furnitureLine = living.children.find((c) => c.classList && c.classList.contains("home-room-furniture"));
  assert.ok(furnitureLine.textContent.includes("沙发"));
  assert.ok(furnitureLine.textContent.includes("茶几"));
});

test("recorded ambiance carries its own timestamp and excludes explicit away rows", () => {
  const root = render({
    ...PAYLOAD,
    now: { key: "bedroom", room: "卧室" },
    recent_observations: [...PAYLOAD.recent_observations, null, {
      day: 2, time: "08:00", is_at_home: false,
      current_room: { key: "bedroom" }, ambiance: { lighting: "外出" },
    }],
  });
  const nodes = collect(root);
  const stamp = nodes.find(n => n.classList.contains("home-ambiance-stamp"));
  assert.equal(stamp.textContent, "D1 12:00");
  assert.equal(nodes.find(n => n.classList.contains("home-ambiance-value")).textContent, "自然光");
  assert.equal(nodes.find(n => n.classList.contains("home-summary-grid")).children[3].children[1].textContent, "2");
  assert.equal(nodes.find(n => n.classList.contains("home-observations-list")).children.length, 4);
});

test("the API's observations field works even when an at-home room is unknown", () => {
  const root = render({
    ...PAYLOAD,
    recent_observations: undefined,
    observations: [{ day: 1, time: "07:30", is_at_home: true }],
  });
  const nodes = collect(root);
  assert.equal(nodes.find(n => n.classList.contains("home-summary-grid")).children[3].children[1].textContent, "1");
  assert.equal(nodes.find(n => n.classList.contains("home-obs-room")).textContent, "未知房间");
  assert.ok(!nodes.some(n => n.classList.contains("home-ambiance")));
});

test("room buttons send keys and focus independently of the resident's location", () => {
  const picks = [];
  const root = render(PAYLOAD, { onRoom: key => picks.push(key) });
  const living = root.querySelector('.home-room[data-room="living_room"]');
  const kitchen = root.querySelector('.home-room[data-room="kitchen"]');
  assert.equal(living.tag, "button");
  assert.equal(living.attrs.type, "button");
  assert.equal(living.attrs["aria-pressed"], "false");
  living.handlers.click();
  assert.deepEqual(picks, ["living_room"]);
  HomePanel.highlightCurrentRoom(root, "kitchen");
  HomePanel.highlightFocusedRoom(root, "living_room");
  assert.ok(living.classList.contains("is-focused"));
  assert.equal(living.attrs["aria-pressed"], "true");
  assert.equal(living.attrs["aria-expanded"], "true");
  assert.ok(kitchen.classList.contains("is-current"));
  assert.equal(kitchen.attrs["aria-current"], "location");
  assert.equal(kitchen.attrs["aria-pressed"], "false");
  HomePanel.highlightFocusedRoom(root, "kitchen");
  assert.equal(living.attrs["aria-pressed"], "false");
  assert.ok(kitchen.classList.contains("is-focused"));
  HomePanel.highlightFocusedRoom(root, null);
  assert.equal(kitchen.attrs["aria-pressed"], "false");
  assert.ok(!kitchen.classList.contains("is-focused"));
  assert.equal(kitchen.attrs["aria-expanded"], "false");
  assert.ok(kitchen.classList.contains("is-current"));
  HomePanel.highlightCurrentRoom(root, null);
  assert.ok(!kitchen.classList.contains("is-current"));
});

test("room keys from the design are treated as literal text", () => {
  const key = 'room"] [data-test="abc';
  const root = render({ design: { rooms: { [key]: { name: "书房" } } } });
  HomePanel.highlightCurrentRoom(root, key);
  const room = collect(root).find(n => n.classList.contains("home-room"));
  assert.ok(room.classList.contains("is-current"));
});

test("ambiance grid picks the latest at-home observation", () => {
  const root = render(PAYLOAD);
  const grid = collect(root).find((n) => n.classList.contains("home-ambiance"));
  // Latest at-home is the second row (living_room at 12:00, lighting=自然光).
  const labels = grid.children.map((c) => {
    const label = c.children.find((k) => k.classList && k.classList.contains("home-ambiance-label"));
    const value = c.children.find((k) => k.classList && k.classList.contains("home-ambiance-value"));
    return [label && label.textContent, value && value.textContent];
  });
  // The renderer's built-in FALLBACKS resolves the keys without a host t().
  assert.deepStrictEqual(labels[0], ["光线", "自然光"]);
  assert.deepStrictEqual(labels[1], ["声音", "电视/手机的低语"]);
});

test("observations list is rendered newest-first with out flag on the right row", () => {
  const root = render(PAYLOAD);
  const list = collect(root).find((n) => n.classList.contains("home-observations-list"));
  assert.strictEqual(list.children.length, 3);
  // PAYLOAD ends with the "out" observation. The renderer reverses the array,
  // so the "out" row becomes children[0] of the rendered list (the newest).
  const outRow = list.children[0];
  assert.ok(outRow.classList.contains("is-out"));
  // The first at-home observation (07:30, kitchen) ends up at the tail.
  const lastRow = list.children[2];
  assert.ok(!lastRow.classList.contains("is-out"));
});

test("highlightCurrentRoom flips the matching card's class", () => {
  const root = render(PAYLOAD);
  HomePanel.highlightCurrentRoom(root, "kitchen");
  const kitchen = root.querySelector('.home-room[data-room="kitchen"]');
  assert.ok(kitchen.classList.contains("is-current"));
  const living = root.querySelector('.home-room[data-room="living_room"]');
  assert.ok(!living.classList.contains("is-current"));
});

test("escapes the vibe text against HTML injection", () => {
  const malicious = {
    ...PAYLOAD,
    design: { ...PAYLOAD.design, vibe: '<script>alert(1)</script>' },
  };
  const root = render(malicious);
  // Renderer's textContent path neutralises the tag — the DOM node only
  // stores the literal string. Confirm the renderer did not expose a node
  // whose tag name is 'script'.
  const stack = [...root.children];
  while (stack.length) {
    const n = stack.shift();
    if (n.tag === "script") {
      throw new Error("vibe string was injected as a script node");
    }
    if (n.children) stack.push(...n.children);
  }
});

test("renders a card header with a reload button", () => {
  const root = render({ ...PAYLOAD, residentName: "李泽宇" });
  const nodes = collect(root);
  assert.equal(nodes.find(n => n.classList.contains("home-card-title")).textContent, "李泽宇 · 住所档案");
  const head = nodes.find((n) => n.classList.contains("home-card-head"));
  assert.ok(head, "card header missing");
  const button = head.children.find((c) => c.attrs && c.attrs["data-action"] === "refresh-home");
  assert.ok(button, "the reload button is missing");
});

test("the now line says which room the resident is in", () => {
  const root = render({ ...PAYLOAD, now: { key: "living_room", room: "客厅", activity: "看电视" } });
  const nodes = collect(root);
  const value = nodes.find((n) => n.classList.contains("home-now-value"));
  assert.ok(value, "the now line is missing");
  assert.strictEqual(value.textContent, "在客厅 · 看电视");
});

test("a home profile without a current room makes no presence claim", () => {
  const root = render({ ...PAYLOAD, now: null });
  const nodes = collect(root);
  const value = nodes.find((n) => n.classList.contains("home-now-value"));
  assert.equal(value, undefined);
});

test("localized home labels and formatted activity use the console translators", () => {
  sandbox.window.__f = (key, params) => {
    assert.equal(key, "home.now_activity");
    return `in ${params.room} · ${params.activity}`;
  };
  try {
    const root = render({ ...PAYLOAD, now: { room: "Study", activity: "Reading" } }, {
      t: key => {
        assert.notEqual(key, "home.now_activity");
        return key === "home.quality.comfortable" ? "Comfortable" : key;
      },
    });
    const nodes = collect(root);
    assert.equal(nodes.find(n => n.classList.contains("home-now-value")).textContent, "in Study · Reading");
    assert.ok(nodes.some(n => n.textContent === "Comfortable"));
  } finally {
    delete sandbox.window.__f;
  }
});

console.log("home.test.js: " + passed + " passed");
