/* node --test site/dashboard/seating.test.js */
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { sets, starts, meets, deal, move, ask, undo, shortestPath, score } = require("./seating.js");

const target = [0, 1, 2, 3, 4, 5];
const key = order => order.join("");
const ring = new Set();
for (let i = 0; i < 6; i++) {
  const order = target.slice(i).concat(target.slice(0, i));
  ring.add(key(order));
  ring.add(key(order.reverse()));
}

// Independent multi-source breadth-first search over all 6! seatings.
const queue = Array.from(ring, code => Array.from(code, Number));
const distance = new Map(queue.map(order => [key(order), 0]));
for (const order of queue) {
  for (let i = 0; i < 6; i++) {
    for (let j = 0; j < i; j++) {
      const next = order.slice();
      [next[i], next[j]] = [next[j], next[i]];
      if (distance.has(key(next))) continue;
      distance.set(key(next), distance.get(key(order)) + 1);
      queue.push(next);
    }
  }
}

test("every clue set needs all five clues and identifies one ring up to rotation and reflection", () => {
  const solutions = clues => queue.filter(order => clues.every(c => meets(order, c)));
  for (const clues of sets) {
    assert.equal(clues.length, 5);
    assert.deepEqual(new Set(solutions(clues).map(key)), ring);
    assert.deepEqual(new Set(clues.flatMap(([a, b]) => [a, b])), new Set(target));
    for (const omit of clues) {
      assert.ok(solutions(clues.filter(c => c !== omit)).length > 12);
    }
  }
});

test("initial shapes take three moves and hints are optimal from any seating", () => {
  assert.equal(queue.length, 720);
  for (const shape of starts) assert.equal(distance.get(shape), 3);
  for (const order of queue) {
    const path = shortestPath(order, target);
    assert.equal(path.length, distance.get(key(order)));
    const moved = order.slice();
    for (const [i, j] of path) [moved[i], moved[j]] = [moved[j], moved[i]];
    assert.ok(ring.has(key(moved)));
  }
});

function random(seed) {
  return () => {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  };
}

test("replayable deals, hint costs and frozen final score", () => {
  for (let i = 1; i <= 400; i++) {
    const game = deal(random(i * 12345));
    assert.deepEqual(game, deal(random(i * 12345)));
    assert.equal(score(game), 100);
    for (let step = 0; step < 3; step++) {
      assert.equal(game.won, false);
      ask(game);
      ask(game);
      assert.equal(game.hints, step + 1);
      move(game, ...game.hint);
      assert.equal(game.hint, null);
    }
    assert.ok(game.won);
    assert.equal(score(game), 70);
    const final = structuredClone(game);
    move(game, 2, 3);
    ask(game);
    undo(game);
    assert.deepEqual(game, final);
  }
});

test("same-seat selection is free, undo refunds only moves and score cannot go negative", () => {
  const game = deal(random(42));
  const order = game.order.slice();
  move(game, 1, 1);
  assert.equal(game.history.length, 0);
  ask(game);
  move(game, ...game.hint);
  undo(game);
  assert.deepEqual(game.order, order);
  assert.equal(score(game), 90);
  for (let i = 0; i < 4; i++) move(game, 1, 2);
  assert.equal(score(game), 85);
  undo(game);
  assert.equal(score(game), 90);
  for (let i = 0; i < 32; i++) move(game, 1, 2);
  assert.equal(score(game), 0);
});
