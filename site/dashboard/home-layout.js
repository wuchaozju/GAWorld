/* Home layout — turn a resident's home design into a floor plan.
 *
 * The home-environment plugin designs every resident's flat: rooms (living
 * room, bedroom, dining room, kitchen, …), the furniture in each room and how
 * big it is. The indoor renderer draws floor plans from a *tree* (rooms with
 * geometry, furniture with slots), so this module compiles the home design
 * into such a tree — the resident's own flat, with their own furniture.
 *
 *   const plan = buildHomePlan(home.design);
 *   plan.arenaNames(plan.sector);   // ["卧室", "厨房", …]
 *
 * Furniture names are Chinese ("床", "灶台", "餐桌"), so they are matched by
 * keyword against the kinds the pixel renderer knows how to draw (bed, sofa,
 * stove, …). The slot is what an activity needs to sit there: sleep → bed,
 * cook → stove, eat → dining table.
 */
(function (global) {
  "use strict";

  // Which room type the renderer paints each home room as (floor + rug style).
  const ROOM_TYPES = {
    living_room: "living",
    bedroom: "bedroom",
    bedroom_2: "bedroom",
    dining_room: "dining",
    kitchen: "kitchen",
    study: "study",
    bathroom: "bathroom",
    balcony: "balcony",
  };

  // Trace-only replays record room names but have no inventory or dimensions.
  // These examples supply activity slots in recognised rooms only.
  const TRACE_ROOMS = {
    living: { label: "客厅", furniture: ["沙发", "茶几", "电视", "绿植", "书架"] },
    bedroom: { label: "卧室", furniture: ["床", "床头柜", "衣柜"] },
    dining: { label: "餐厅", furniture: ["餐桌", "餐椅", "餐边柜"] },
    kitchen: { label: "厨房", furniture: ["灶台", "冰箱", "水槽"] },
    study: { label: "书房", furniture: ["书桌", "椅子", "书架", "台灯"] },
    bathroom: { label: "卫生间", furniture: ["洗手台", "淋浴", "马桶"] },
    balcony: { label: "阳台", furniture: ["绿植", "藤椅", "小茶几"] },
  };

  // Furniture name → [kind, slot]. First match wins; the kind is one the
  // pixel renderer draws, the slot is the activity it serves.
  const FURNITURE_RULES = [
    [/床头柜|床头灯/, "nightstand", null],
    [/床(?!垫)/, "bed", "sleep"],
    [/衣柜/, "wardrobe", null],
    [/梳妆台|电视柜|柜台/, "counter", null],
    [/沙发/, "sofa", "watch"],
    [/茶几/, "coffee_table", null],
    [/电视/, "tv", null],
    [/冰箱/, "fridge", null],
    [/洗衣机/, "machine", null],
    [/微波炉|烤箱|电饭煲|电水壶|咖啡机/, "coffee_machine", null],
    [/抽油烟机|油烟机/, "machine", null],
    [/灶台|炉灶|灶/, "stove", "cook"],
    [/砧板|菜板/, "crate", null],
    [/书桌|写字台/, "desk", "work"],
    [/餐桌|饭桌|桌子/, "table", "eat"],
    [/书柜|书架/, "bookshelf", "read"],
    [/调料架|柜/, "shelf", null],
    [/椅/, "chair", "sit"],
    [/马桶/, "toilet", "toilet"],
    [/淋浴|浴缸/, "bathtub", "wash"],
    [/洗手台|水槽/, "sink", "wash"],
    [/毛巾/, "shelf", null],
    [/晾衣架/, "crate", null],
    [/花盆|绿植/, "plant", null],
    [/花瓶/, "crate", null],
    [/落地灯|台灯/, "lamp", null],
    [
      /地毯|抱枕|窗帘|镜子|耳机|打印机|吹风机|遮阳伞|被子|床垫|电脑|显示器|音箱/,
      null,
      null,
    ],
  ];

  // Preferred x, y, width, height within a room. Keep tall pieces at the
  // back and line chairs up with desks and tables, independent of list order.
  const FURNITURE_RECTS = {
    bed: [0.06, 0.08, 0.43, 0.52],
    sofa: [0.10, 0.43, 0.40, 0.19],
    chair: [0.33, 0.55, 0.14, 0.13],
    table: [0.18, 0.22, 0.44, 0.27],
    desk: [0.18, 0.29, 0.44, 0.19],
    coffee_table: [0.22, 0.71, 0.24, 0.13],
    bookshelf: [0.07, 0.06, 0.43, 0.16],
    wardrobe: [0.74, 0.08, 0.18, 0.28],
    counter: [0.55, 0.43, 0.37, 0.16],
    nightstand: [0.54, 0.10, 0.14, 0.14],
    fridge: [0.07, 0.06, 0.21, 0.25],
    stove: [0.36, 0.09, 0.24, 0.18],
    sink: [0.73, 0.35, 0.19, 0.17],
    toilet: [0.45, 0.09, 0.21, 0.25],
    bathtub: [0.07, 0.09, 0.32, 0.55],
    tv: [0.65, 0.06, 0.26, 0.11],
    plant: [0.77, 0.24, 0.16, 0.18],
    lamp: [0.63, 0.27, 0.10, 0.10],
    shelf: [0.68, 0.08, 0.22, 0.15],
    crate: [0.74, 0.74, 0.14, 0.12],
    machine: [0.72, 0.08, 0.19, 0.19],
    coffee_machine: [0.08, 0.47, 0.15, 0.17],
  };

  /** The (kind, slot) a piece of furniture maps to, or null when it is not drawn. */
  function furnitureKind(name) {
    const text = String(name || "");
    for (const [pattern, kind, slot] of FURNITURE_RULES) {
      if (pattern.test(text)) return kind ? { kind, slot } : null;
    }
    return null;
  }

  /** Rooms of a home design, in a stable order (the design's own order). */
  function homeRooms(design) {
    const rooms = (design && design.rooms) || {};
    return Object.keys(rooms).map((key) => {
      const room = rooms[key] || {};
      const size = Number(room.size_sqm);
      return {
        key,
        name: String(room.name || "").trim() || key,
        type: ROOM_TYPES[key] || "living",
        size_sqm: Number.isFinite(size) && size > 0 ? size : 0,
        furniture: Array.isArray(room.furniture) ? room.furniture : [],
      };
    });
  }

  // Choose horizontal bands that minimise the worst room aspect ratio in
  // the renderer's 1100 x 760 floor. A band's height is its share of the
  // total area, so rooms share exact edges even when rows differ in length.
  function roomRects(rooms) {
    const known = rooms.map((room) => room.size_sqm).filter(Boolean);
    const fallback = known.length ? known.reduce((a, b) => a + b) / known.length : 1;
    const sizes = rooms.map((room) => room.size_sqm || fallback);
    const total = sizes.reduce((a, b) => a + b);
    const areas = sizes.map((size) => size / total);
    // best[end] describes the best partition of rooms [0, end).
    const best = [{ ratio: 1 }];
    for (let start = 0; start < rooms.length; start++) {
      let h = 0, min = Infinity, max = 0;
      for (let end = start + 1; end <= rooms.length; end++) {
        const area = areas[end - 1];
        h += area;
        min = Math.min(min, area);
        max = Math.max(max, area);
        const ratioPerArea = 1100 / (760 * h * h);
        const ratio = Math.max(best[start].ratio, max * ratioPerArea, 1 / (min * ratioPerArea));
        if (!best[end] || ratio < best[end].ratio) best[end] = { ratio, start, h };
      }
    }
    const rects = [];
    let bottom = 1;
    for (let end = rooms.length; end > 0;) {
      const { start, h } = best[end];
      const y = start === 0 ? 0 : bottom - h;
      let x = 0;
      for (let i = start; i < end; i++) {
        const w = i === end - 1 ? 1 - x : areas[i] / h;
        rects[i] = { x, y, w, h: bottom - y };
        x += w;
      }
      bottom = y;
      end = start;
    }
    return rects;
  }

  // Repeated pieces and unusual combinations may need a second spot.
  function placeFurniture(room) {
    const items = [];
    for (const name of room.furniture) {
      const hit = furnitureKind(name);
      if (!hit || !hit.kind) continue;
      const [x, y, w, h] = FURNITURE_RECTS[hit.kind];
      items.push({ name: String(name), ...hit, x, y, w, h });
    }
    const placed = [];
    // Reserve large pieces first. A small plant is easier to move than a
    // bookshelf, which would obscure the reading spot at the front.
    for (const item of [...items].sort((a, b) => b.w * b.h - a.w * a.h)) {
      const fits = (x, y) => placed.every((other) =>
        x + item.w <= other.x || x >= other.x + other.w || y + item.h <= other.y || y >= other.y + other.h);
      if (!fits(item.x, item.y)) {
        let found = false;
        for (let y = 0.05; !found && y + item.h <= 0.96; y += 0.10) {
          for (let x = 0.05; x + item.w <= 0.96; x += 0.10) {
            if (!fits(x, y)) continue;
            item.x = x; item.y = y; found = true;
            break;
          }
        }
        if (!found) return furnitureGrid(items);
      }
      placed.push(item);
    }
    return items;
  }

  // Densely furnished custom rooms still have to fit every drawable piece.
  function furnitureGrid(items) {
    const cols = Math.ceil(Math.sqrt(items.length));
    const cellW = 1 / cols;
    const cellH = 1 / Math.ceil(items.length / cols);
    return items.map((item, index) => {
      const col = index % cols;
      const row = Math.floor(index / cols);
      const w = Math.min(item.w, cellW * 0.9);
      const h = Math.min(item.h, cellH * 0.9);
      const x = col * cellW + (cellW - w) / 2;
      const y = row * cellH + (cellH - h) / 2;
      return { ...item, x, y, w, h };
    });
  }

  /**
   * Build the floor-plan tree of a home design.
   *
   * The returned object answers the same questions the spatial tree does:
   * `arenaNames`, `arena`, `objects`, `arenaForActivity`, `objectBuildingRect`.
   */
  function buildHomePlan(design, options) {
    return compilePlan(homeRooms(design), options);
  }

  function traceRoomType(key, name) {
    for (const value of [key, name]) {
      const base = value.toLowerCase().replace(/[_ ]*\d+$/, "").replace(/ /g, "_");
      if (Object.hasOwn(ROOM_TYPES, base)) return ROOM_TYPES[base];
      if (Object.hasOwn(TRACE_ROOMS, base)) return base;
      if (base === "次卧" || base === "主卧") return "bedroom";
      const match = Object.keys(TRACE_ROOMS).find((type) => TRACE_ROOMS[type].label === base);
      if (match) return match;
    }
    return "other";
  }

  /** A schematic for a replay with no home design. Keep the recorded keys
   * and labels, including distinct keys that share a display name. */
  function buildTracePlan(observedRooms, options) {
    const rooms = [];
    for (const observed of Array.isArray(observedRooms) ? observedRooms : []) {
      const key = String(observed?.key || "").trim();
      const name = String(observed?.name || "").trim();
      if (!key && !name) continue;
      const type = traceRoomType(key, name);
      const example = TRACE_ROOMS[type];
      rooms.push({
        key, name: name || (key === "bedroom_2" ? "次卧" : example?.label) || key,
        type, size_sqm: 0, furniture: example?.furniture || [],
      });
    }
    return compilePlan(rooms, { label: "居家示意", ...options });
  }

  function compilePlan(rooms, options) {
    const opts = options || {};
    const sector = String(opts.sector || "home");
    const tree = {
      sector,
      layoutType: "home",
      layoutLabel: opts.label || "家",
      world: "home",
      rooms: [],
      _arenas: new Map(),
      _objects: [],
    };

    tree.arenaNames = () => tree.rooms.map((room) => room.name);
    tree.arena = (_sector, name) => tree._arenas.get(name) || null;
    tree.objects = (_sector, arena) => tree._objects.filter((rec) => !arena || rec.arena === arena);
    tree.arenaForActivity = (_sector, slot) => {
      if (slot) {
        const hit = tree._objects.find((rec) => rec.slot === slot);
        if (hit) return hit.arena;
      }
      return tree.rooms.length ? tree.rooms[0].name : null;
    };
    tree.objectBuildingRect = (rec) => {
      const arena = tree._arenas.get(rec.arena);
      if (!arena) return null;
      const meta = arena.meta;
      return {
        x: meta.x + rec.geom.x * meta.w,
        y: meta.y + rec.geom.y * meta.h,
        w: rec.geom.w * meta.w,
        h: rec.geom.h * meta.h,
      };
    };

    if (!rooms.length) return tree;

    const rects = roomRects(rooms);
    rooms.forEach((room, index) => {
      // Arena names must be unique (the renderer looks rooms up by name); the
      // room's own name stays on the label.
      let arenaName = room.name;
      if (tree._arenas.has(arenaName)) {
        let i = 2;
        while (tree._arenas.has(`${room.name} ${i}`)) i += 1;
        arenaName = `${room.name} ${i}`;
      }
      const meta = { key: room.key, type: room.type, ...rects[index], door: "S", label: room.name };
      const objects = new Map();
      tree._arenas.set(arenaName, { meta, objects });
      tree.rooms.push({ key: room.key, name: arenaName, label: room.name, type: room.type, size_sqm: room.size_sqm, meta });

      for (const item of placeFurniture(room)) {
        let object = item.name;
        for (let i = 2; objects.has(object); i++) object = `${item.name} ${i}`;
        const rec = {
          world: "home",
          sector,
          arena: arenaName,
          object,
          kind: item.kind,
          slot: item.slot || null,
          geom: { x: item.x, y: item.y, w: item.w, h: item.h },
          address: ["home", sector, arenaName, object].join(":"),
        };
        objects.set(object, rec);
        tree._objects.push(rec);
      }
    });

    return tree;
  }

  const api = { ROOM_TYPES, FURNITURE_RULES, furnitureKind, homeRooms, placeFurniture, buildHomePlan, buildTracePlan };
  global.GAWorldHome = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
