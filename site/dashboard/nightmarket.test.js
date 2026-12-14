// node --test site/dashboard/nightmarket.test.js
"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const { createMarket, preview, forecast, openStall, bestPlan, total, TARGET } = require("./nightmarket.js");

function deal(seed) {
  return createMarket(() => {
    seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
    return seed / 4294967296;
  });
}

test("a deal fixes the same budgets and weather without depending on the player's choices", () => {
  const market = deal(90);
  assert.deepEqual(market, deal(90));
  assert.notDeepEqual(market, deal(91));
  assert.equal(market.customers.length, 8);
  assert.equal(new Set(market.schedule.map(row => row.weather.id)).size, 5);
  for (const { weather, order } of market.schedule) {
    assert.equal(order.length, weather.visitors);
    assert.equal(new Set(order).size, order.length);
  }
  const next = openStall(market, 5, 6);
  assert.equal(market.nights.length, 0);
  assert.deepEqual(next.schedule, openStall(market, 1, 16).schedule);
});

test("serve in line order, one bowl per willing visitor, charging waste and rent", () => {
  const market = deal(1);
  const { weather, order } = market.schedule.find(row => row.weather.id === "rain");
  market.schedule[0] = { weather, order };
  order.forEach((id, i) => { market.customers[id].budget = [7, 8, 12, 10, 7][i]; });
  const night = openStall(market, 2, 10).nights[0];
  assert.deepEqual(night.queue.map(row => row.budget), [9, 10, 14, 12, 9]);
  assert.deepEqual(night.queue.map(row => row.status), ["pass", "sold", "sold", "empty", "pass"]);
  assert.equal(night.profit, 2 * 10 - 2 * 4 - 6);
  const wasted = openStall(market, 8, 10);
  assert.equal(wasted.nights[0].sold, 3);
  assert.equal(total(wasted), 3 * 10 - 8 * 4 - 6);
});

test("initial ranges become exact after a visit and the bonus lasts one night only", () => {
  let market = deal(71);
  const first = preview(market);
  assert.equal(first.bonus, 0);
  assert.ok(first.queue.every(row => row.high - row.low === 2 && !("budget" in row)));
  assert.equal(preview(openStall(market, 4, 6)).bonus, 0);
  market = openStall(market, 5, 6);
  const second = preview(market);
  assert.equal(second.bonus, 1);
  for (const { id, low, high } of second.queue) {
    if (first.queue.some(row => row.id === id)) {
      assert.equal(low, high);
      assert.equal(low, market.customers[id].budget + second.weather.change + 1);
    } else {
      assert.equal(high - low, 2);
    }
  }
  market = openStall(market, 1, 6);
  assert.equal(preview(market).bonus, 0);
});

test("forecasts bracket actual results and hindsight matches exhaustive valid plans", () => {
  for (let seed = 1; seed <= 12; seed++) {
    let market = deal(seed);
    for (let day = 0; day < 5; day++) {
      const plan = preview(market);
      let best = -Infinity;
      for (let stock = 1; stock <= 8; stock++) {
        for (let price = 6; price <= 16; price++) {
          const { low, high, min, max } = forecast(plan, stock, price);
          const night = openStall(market, stock, price).nights[day];
          const willing = night.queue.filter(row => row.status !== "pass").length;
          assert.ok(low <= willing && willing <= high);
          assert.ok(min <= night.profit && night.profit <= max);
          best = Math.max(night.profit, best);
        }
      }
      market = openStall(market, (seed + day) % 8 + 1, 9);
      const advice = bestPlan(market.nights[day]);
      assert.equal(advice.profit, best);
    }
  }
});

test("each game can be won using only visible budgets, oversupply can lose, and a sixth night is rejected", () => {
  for (let seed = 1; seed <= 150; seed++) {
    let prudent = deal(seed);
    let wasteful = deal(seed);
    for (let day = 0; day < 5; day++) {
      const { queue } = preview(prudent);
      prudent = openStall(prudent, queue.length, Math.min(...queue.map(row => row.low)));
      wasteful = openStall(wasteful, 8, 6);
    }
    assert.ok(total(prudent) >= TARGET);
    assert.ok(total(wasteful) < TARGET);
    assert.equal(preview(prudent), null);
    assert.throws(() => openStall(prudent, 8, 6), RangeError);
  }
});

test("invalid quantities and prices cannot create a receipt", () => {
  for (const [stock, price] of [[0, 8], [9, 8], [2.5, 9], [4, 5], [4, 17], [8, NaN]]) {
    assert.throws(() => openStall(deal(22), stock, price), RangeError);
  }
});
