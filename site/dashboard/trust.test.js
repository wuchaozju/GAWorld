"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { deal, turn, play, result } = require("./trust.js");
const seeds = [0, .5, .99999];

test("deals are reproducible, with three different partner strategies", () => {
  const games = seeds.map(seed => deal(() => seed));
  assert.deepEqual(games, seeds.map(seed => deal(() => seed)));
  const openers = games.map(game => play(game, 10));
  assert.deepEqual(openers.map(g => g.rounds[0].returned), [15, 10, 8]);
  assert.deepEqual(openers.map(g => turn(g).sent), [8, 6, 9]);
});

test("a round triples the stake, not the 10 coin grant, and switches roles", () => {
  const initial = deal(() => 0);
  const g1 = play(initial, 6);
  assert.deepEqual(g1.rounds[0], { investing: true, sent: 6, returned: 9, you: 13, partner: 9 });
  assert.deepEqual(turn(g1), { investing: false, sent: 6, limit: 18 });
  const g2 = play(g1, 18);
  assert.deepEqual(g2.rounds[1], { investing: false, sent: 6, returned: 18, you: 0, partner: 22 });
  assert.equal(g2.you, 13);
  assert.equal(g2.partner, 31);
  assert.equal(initial.rounds.length, 0);
  assert.equal(g1.rounds.length, 1);
  assert.equal(result(g2), null);
});

test("all legal moves respect coin conservation across every reachable trust level", () => {
  for (const seed of seeds) {
    let levels = [deal(() => seed)];
    for (let i = 0; i < 6; i++) {
      const next = new Map();
      for (const game of levels) {
        const { limit, investing } = turn(game);
        assert.equal(investing, i % 2 === 0);
        assert.ok(limit >= 1 && limit <= 30);
        for (let n = 0; n <= limit; n++) {
          const g = play(game, n);
          const row = g.rounds[i];
          assert.ok(row.sent >= 0 && row.sent <= 10);
          assert.ok(row.returned >= 0 && row.returned <= 3 * row.sent);
          assert.ok(row.you >= 0 && row.partner >= 0);
          assert.equal(row.you + row.partner, 10 + row.sent * 2);
          assert.equal(g.you + g.partner, game.you + game.partner + 10 + row.sent * 2);
          assert.ok(g.trust >= -3 && g.trust <= 3);
          next.set(g.trust, g);
        }
      }
      levels = [...next.values()];
    }
    for (const game of levels) {
      assert.equal(turn(game), null);
      assert.throws(() => play(game, 0), RangeError);
    }
  }
});

test("zero returns reduce subsequent offers and a fair split can restore trust", () => {
  for (const seed of seeds) {
    const g = play(deal(() => seed), 10);
    const generous = play(play(g, turn(g).limit), 10);
    const selfish = play(play(g, 0), 10);
    assert.ok(generous.rounds[2].returned > selfish.rounds[2].returned);
    assert.equal(turn(selfish).sent, 1);
    assert.ok(turn(play(play(selfish, 2), 10)).sent > 1);
    assert.equal(result(play(play(play(selfish, 0), 10), 0)), "short");
  }
});

test("both targets matter and a golden partnership is possible with every style", () => {
  for (const seed of seeds) {
    const g = [10, null, 10, null, 10].reduce((game, choice) =>
      play(game, choice ?? Math.ceil(turn(game).limit / 2)), deal(() => seed));
    const outcomes = new Set(Array.from({ length: turn(g).limit + 1 }, (_, n) => result(play(g, n))));
    assert.deepEqual(outcomes, new Set(["win", "perfect", "uneven"]));
  }
  const rounds = Array(6);
  assert.equal(result({ rounds, you: 63, partner: 81 }), "win");
  assert.equal(result({ rounds, you: 62, partner: 82 }), "uneven");
  assert.equal(result({ rounds, you: 70, partner: 72 }), "short");
  assert.equal(result({ rounds, you: 79, partner: 83 }), "perfect");
});

test("only integer choices inside the displayed budget are accepted", () => {
  const g = deal(() => 0);
  assert.equal(play(g, 0).rounds[0].returned, 0);
  for (const game of [g, play(g, 1)]) {
    for (const n of [-1, turn(game).limit + 1, .3, NaN, null, "1"]) {
      assert.throws(() => play(game, n), RangeError);
    }
  }
});
