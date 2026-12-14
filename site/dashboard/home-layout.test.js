/* Unit tests for the home layout compiler (home-layout.js).
 *
 *   node site/dashboard/home-layout.test.js
 *
 * The compiler turns a resident's home design (rooms + furniture) into the
 * floor-plan tree the pixel renderer draws.
 */
"use strict";

const assert = require("assert");
const home = require("./home-layout.js");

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

const DESIGN = {
  home_id: "agent_1",
  home_node: "湖滨街道",
  rooms: {
    bedroom: { name: "卧室", size_sqm: 12, furniture: ["床", "床头柜", "衣柜", "窗帘"] },
    living_room: { name: "客厅", size_sqm: 18, furniture: ["沙发", "茶几", "电视", "地毯"] },
    dining_room: { name: "餐厅", size_sqm: 9, furniture: ["餐桌", "餐椅", "碗柜"] },
    kitchen: { name: "厨房", size_sqm: 8, furniture: ["灶台", "冰箱", "微波炉", "砧板"] },
    study: { name: "书房", size_sqm: 7, furniture: ["书桌", "电脑", "书柜", "台灯"] },
    bathroom: { name: "卫生间", size_sqm: 5, furniture: ["马桶", "洗手台", "淋浴"] },
  },
  at_home_activities: {
    bedroom: ["睡觉"],
    dining_room: ["吃饭"],
    kitchen: ["做饭"],
  },
};

test("maps furniture to the kinds the renderer draws", () => {
  assert.equal(home.furnitureKind("床").kind, "bed");
  assert.equal(home.furnitureKind("床").slot, "sleep");
  assert.equal(home.furnitureKind("灶台").kind, "stove");
  assert.equal(home.furnitureKind("灶台").slot, "cook");
  assert.equal(home.furnitureKind("餐桌").kind, "table");
  assert.equal(home.furnitureKind("餐桌").slot, "eat");
  assert.equal(home.furnitureKind("沙发").kind, "sofa");
  assert.equal(home.furnitureKind("书桌").kind, "desk");
  assert.equal(home.furnitureKind("马桶").kind, "toilet");
  // The bed head-board is not a bed.
  assert.equal(home.furnitureKind("床头柜").kind, "nightstand");
  assert.equal(home.furnitureKind("床头灯").kind, "nightstand");
  assert.equal(home.furnitureKind("床垫"), null);
  assert.equal(home.furnitureKind("落地灯").kind, "lamp");
  assert.equal(home.furnitureKind("台灯").kind, "lamp");
  // Things the renderer cannot draw are skipped, not drawn as junk.
  assert.equal(home.furnitureKind("地毯"), null);
});

test("every room of the design becomes an arena with a type", () => {
  const plan = home.buildHomePlan(DESIGN);
  const names = plan.arenaNames(plan.sector);
  assert.deepEqual(names, ["卧室", "客厅", "餐厅", "厨房", "书房", "卫生间"]);
  const living = plan.arena(plan.sector, "客厅");
  assert.equal(living.meta.type, "living");
  assert.equal(plan.arena(plan.sector, "餐厅").meta.type, "dining");
  assert.equal(plan.arena(plan.sector, "卧室").meta.type, "bedroom");
});

test("rooms tile the floor without overlapping", () => {
  const plan = home.buildHomePlan(DESIGN);
  const rooms = plan.rooms.map((room) => room.meta);
  const total = plan.rooms.reduce((sum, room) => sum + room.size_sqm, 0);
  for (const { size_sqm, meta } of plan.rooms) {
    assert.ok(Math.abs(meta.w * meta.h - size_sqm / total) < 1e-9, "area follows the design");
  }
  for (const room of rooms) {
    assert.ok(room.x >= 0 && room.y >= 0, "room starts inside the plan");
    assert.ok(room.x + room.w <= 1.0001, "room ends inside the plan");
    assert.ok(room.y + room.h <= 1.0001, "room ends inside the plan");
  }
  for (let i = 0; i < rooms.length; i += 1) {
    for (let j = i + 1; j < rooms.length; j += 1) {
      const a = rooms[i];
      const b = rooms[j];
      const overlap = a.x < b.x + b.w - 1e-9 && b.x < a.x + a.w - 1e-9 &&
        a.y < b.y + b.h - 1e-9 && b.y < a.y + a.h - 1e-9;
      assert.ok(!overlap, `rooms ${i} and ${j} overlap`);
    }
  }
});

test("incomplete rows leave no holes or detached rooms, including odd-sized homes", () => {
  for (let count = 1; count <= 8; count += 1) {
    const rooms = Object.fromEntries(Array.from({ length: count }, (_, index) => [
      "room" + index, { size_sqm: index % 2 ? 10 : 7 },
    ]));
    const plan = home.buildHomePlan({ rooms });
    const rects = plan.rooms.map(({ meta }) => meta);
    assert.ok(Math.abs(rects.reduce((sum, r) => sum + r.w * r.h, 0) - 1) < 1e-9);
    const touches = (a, b) => (Math.abs(a.x + a.w - b.x) < 1e-9 &&
      Math.min(a.y + a.h, b.y + b.h) > Math.max(a.y, b.y) + 1e-9) ||
      (Math.abs(a.y + a.h - b.y) < 1e-9 &&
      Math.min(a.x + a.w, b.x + b.w) > Math.max(a.x, b.x) + 1e-9);
    const connected = new Set([rects[0]]);
    for (const a of connected) {
      for (const b of rects) if (touches(a, b) || touches(b, a)) connected.add(b);
    }
    assert.equal(connected.size, count, "the renderer can join adjacent rooms with partitions");
  }
});

test("invalid or missing areas yield usable rooms without inventing reported square metres", () => {
  const rooms = { study: {}, kitchen: { size_sqm: "abc" }, balcony: { size_sqm: -1 },
    bathroom: { size_sqm: Infinity }, bedroom: { size_sqm: "12" } };
  const plan = home.buildHomePlan({ rooms });
  assert.deepEqual(plan.rooms.map((r) => r.size_sqm), [0, 0, 0, 0, 12]);
  assert.equal(plan.arena(plan.sector, "balcony").meta.type, "balcony");
  for (const { key, name, meta } of plan.rooms) {
    assert.equal(name, key);
    assert.equal(meta.key, key);
    assert.ok(Math.abs(meta.w * meta.h - 0.2) < 1e-9);
  }
});

test("furniture sits inside its room and carries its slot", () => {
  const plan = home.buildHomePlan(DESIGN);
  const bed = plan.objects(plan.sector).find((rec) => rec.kind === "bed");
  assert.ok(bed, "the bed is in the plan");
  assert.equal(bed.arena, "卧室");
  assert.equal(bed.slot, "sleep");
  const room = plan.arena(plan.sector, bed.arena).meta;
  assert.ok(bed.geom.x >= 0 && bed.geom.y >= 0);
  assert.ok(bed.geom.x + bed.geom.w <= 1.0001);
  assert.ok(bed.geom.y + bed.geom.h <= 1.0001);
  // The stove serves cooking, the table serves eating.
  assert.equal(plan.objects(plan.sector, "厨房").find((rec) => rec.kind === "stove").slot, "cook");
  assert.equal(plan.objects(plan.sector, "餐厅").find((rec) => rec.kind === "table").slot, "eat");
});

test("the room that hosts an activity is found by its slot", () => {
  const plan = home.buildHomePlan(DESIGN);
  assert.equal(plan.arenaForActivity(plan.sector, "sleep"), "卧室");
  assert.equal(plan.arenaForActivity(plan.sector, "cook"), "厨房");
  assert.equal(plan.arenaForActivity(plan.sector, "eat"), "餐厅");
});

test("a work chair sits in front of its desk and tall furniture stays behind them", () => {
  const furniture = ["椅子", "书桌", "书柜"];
  const layout = home.placeFurniture({ furniture });
  const desk = layout.find((item) => item.kind === "desk");
  const chair = layout.find((item) => item.kind === "chair");
  const shelf = layout.find((item) => item.kind === "bookshelf");
  assert.ok(shelf.y + shelf.h < desk.y);
  assert.ok(chair.y > desk.y + desk.h);
  assert.ok(chair.x >= desk.x && chair.x + chair.w <= desk.x + desk.w);
  assert.deepEqual(layout.find((item) => item.kind === "desk"),
    home.placeFurniture({ furniture: [...furniture].reverse() }).find((item) => item.kind === "desk"));
});

test("plants never displace the bookshelf into the reading space", () => {
  const items = ["沙发", "茶几", "电视", "绿植", "书架"];
  for (const furniture of [items, [...items].reverse()]) {
    const layout = home.placeFurniture({ furniture });
    const shelf = layout.find((item) => item.kind === "bookshelf");
    const sofa = layout.find((item) => item.kind === "sofa");
    const plant = layout.find((item) => item.kind === "plant");
    assert.ok(shelf.y + shelf.h < sofa.y - 0.15);
    assert.ok(plant.x >= shelf.x + shelf.w);
    const readerX = shelf.x + shelf.w / 2;
    assert.ok(!layout.some((item) => item.x < readerX && item.x + item.w > readerX &&
      item.y >= shelf.y + shelf.h && item.y < sofa.y), "the floor in front of the bookcase stays clear");
  }
});

test("repeated items remain distinct, bounded and collision-free even in crowded rooms", () => {
  for (const furniture of [["餐椅", "餐桌", "餐椅", "碗柜", "电饭煲", "餐边柜"], Array(12).fill("餐桌")]) {
    const plan = home.buildHomePlan({ rooms: { dining_room: { furniture } } });
    const objects = plan.objects(plan.sector);
    assert.equal(new Set(objects.map((o) => o.address)).size, furniture.length);
    for (const { geom: a } of objects) {
      assert.ok(a.x >= 0 && a.y >= 0 && a.x + a.w <= 1 && a.y + a.h <= 1);
      for (const { geom: b } of objects) {
        if (a === b) continue;
        assert.ok(a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y);
      }
    }
  }
});

test("an empty design yields an empty plan instead of throwing", () => {
  const plan = home.buildHomePlan({});
  assert.deepEqual(plan.arenaNames(plan.sector), []);
  assert.equal(plan.arenaForActivity(plan.sector, "sleep"), null);
});

test("two rooms with the same name still get their own arena", () => {
  const plan = home.buildHomePlan({
    rooms: {
      bedroom: { name: "卧室", size_sqm: 12, furniture: ["床"] },
      bedroom_2: { name: "卧室", size_sqm: 10, furniture: ["床"] },
    },
  });
  const names = plan.arenaNames(plan.sector);
  assert.equal(new Set(names).size, 2, "arena names must be unique");
  // The room's own name stays on the label.
  assert.deepEqual(plan.rooms.map((room) => room.label), ["卧室", "卧室"]);
  assert.deepEqual(names.map((name) => plan.arena(plan.sector, name).meta.key), ["bedroom", "bedroom_2"]);
});

test("replay plans draw only observed rooms, with equal areas and distinct keys", () => {
  const observed = [
    { key: "bedroom", name: "卧室" }, { key: "bedroom_2", name: "卧室" },
    { key: "kitchen" }, { name: "书房" }, { key: "loft", name: "阁楼" },
  ];
  const before = JSON.stringify(observed);
  const plan = home.buildTracePlan(observed, { sector: "南苑" });
  assert.equal(plan.sector, "南苑");
  assert.equal(plan.layoutType, "home");
  assert.deepEqual(plan.arenaNames(plan.sector), ["卧室", "卧室 2", "厨房", "书房", "阁楼"]);
  assert.deepEqual(plan.rooms.map((room) => room.meta.key), ["bedroom", "bedroom_2", "kitchen", "", "loft"]);
  for (const room of plan.rooms) {
    assert.equal(room.size_sqm, 0);
    assert.ok(Math.abs(room.meta.w * room.meta.h - 1 / observed.length) < 1e-9);
  }
  for (const [name, slot] of [["卧室", "sleep"], ["卧室 2", "sleep"], ["厨房", "cook"], ["书房", "work"]]) {
    assert.ok(plan.objects(plan.sector, name).some((o) => o.slot === slot));
  }
  assert.deepEqual(plan.objects(plan.sector, "阁楼"), []);
  assert.equal(JSON.stringify(observed), before);
});

test("name-only replay records pick appropriate furniture and blanks add no rooms", () => {
  const plan = home.buildTracePlan([null, {}, { key: " " }, { name: "次卧" }, { name: "餐厅" },
    { name: "客厅" }, { name: "卫生间" }, { name: "阳台" }]);
  assert.equal(plan.rooms.length, 5);
  for (const [slot, room] of [["sleep", "次卧"], ["eat", "餐厅"], ["watch", "客厅"], ["wash", "卫生间"]]) {
    assert.equal(plan.arenaForActivity(plan.sector, slot), room);
  }
  assert.ok(plan.objects(plan.sector, "阳台").some((o) => o.kind === "plant"));
  assert.deepEqual(home.buildTracePlan([]).rooms, []);
});

console.log("home-layout.test.js: " + passed + " passed");
