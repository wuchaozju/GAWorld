"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const core = require("./crowdsourcing-core.js");


test("agent ids normalize to unique positive integers", () => {
  assert.deepEqual(
    core.normalizeAgentIds(["2", 1, "2", 0, -3, "not-an-id", 4.5]),
    [2, 1],
  );
});


test("a crowd payload carries the task, the pool and the pruning switch", () => {
  const payload = core.buildPayload({
    task: "  为商业街设计夜间照明  ",
    criteria: "  可行性  ",
    strategy: "market",
    agentIds: [3, "1", 3],
    rounds: "2",
    participantsPerRound: "5",
    pruneEnabled: true,
    keep: "8",
    exploreRatio: 0.25,
  });

  assert.equal(payload.task, "为商业街设计夜间照明");
  assert.equal(payload.criteria, "可行性");
  assert.equal(payload.strategy, "market");
  assert.deepEqual(payload.agent_ids, [3, 1]);
  assert.equal(payload.rounds, 2);
  assert.equal(payload.participants_per_round, 5);
  assert.deepEqual(payload.prune, {
    enabled: true,
    keep: 8,
    explore_ratio: 0.25,
  });
});


test("the payload defaults to the market mechanism and trims the explore ratio", () => {
  const payload = core.buildPayload({
    task: "t",
    agentIds: [1, 2],
    rounds: 0,
    participantsPerRound: 0,
    pruneEnabled: false,
    keep: 0,
    exploreRatio: 4,
  });

  assert.equal(payload.strategy, "market");
  assert.equal(payload.rounds, 1);
  assert.equal(payload.participants_per_round, 1);
  assert.equal(payload.prune.enabled, false);
  assert.equal(payload.prune.explore_ratio, 1);
});


test("the call estimate counts attempts, one judge and the market's bids", () => {
  // 3 rounds x (3 attempts + 1 judge) for a plain mechanism.
  assert.equal(
    core.estimateCalls({
      strategy: "vote",
      poolSize: 9,
      rounds: 3,
      participantsPerRound: 3,
    }),
    12,
  );
  // The market quotes with the whole pool, not only the ones who work.
  assert.equal(
    core.estimateCalls({
      strategy: "market",
      poolSize: 9,
      rounds: 3,
      participantsPerRound: 3,
    }),
    39,
  );
});


test("the call estimate never exceeds the pool and needs a round to count", () => {
  assert.equal(
    core.estimateCalls({
      strategy: "vote",
      poolSize: 2,
      rounds: 1,
      participantsPerRound: 9,
    }),
    3,
  );
  assert.equal(
    core.estimateCalls({
      strategy: "vote",
      poolSize: 9,
      rounds: 0,
      participantsPerRound: 3,
    }),
    0,
  );
});

test("call estimates account for pruning, market bids and debate finalists", () => {
  const opts = {poolSize: 10, rounds: 3, participantsPerRound: 5, pruneEnabled: true, keep: 2};
  assert.equal(core.estimateCalls({...opts, strategy: "market"}), 16 + 5 + 5);
  assert.equal(core.estimateCalls({...opts, strategy: "debate"}), 9 + 6 + 6);
  assert.equal(core.estimateCalls({...opts, strategy: "debate", keep: 1}), 9 + 2 + 2);
  assert.equal(core.estimateCalls({...opts, strategy: "elite", pruneEnabled: false}), 18);
});

test("filtered bulk actions keep residents selected outside the search", () => {
  const resident = {id: 31, name: "Lin", job: "UI 设计师"};
  assert.equal(core.matchesAgent(resident, " UI "), true);
  assert.equal(core.matchesAgent(resident, "lin"), true);
  assert.equal(core.matchesAgent(resident, "#3"), false);
  assert.equal(core.matchesAgent(resident, "#31"), true);
  assert.deepEqual(core.selectPool([1, 4], [2, 3, 4], 3), [1, 4, 2]);
  assert.deepEqual(core.selectPool([1, 3], [2, 3, 4], 3, 1, () => 0), [1, 2]);
  assert.deepEqual(core.selectPool([1, 3], [], 3, 2), [1, 3]);
});

test("round summaries preserve the runner's effective bids, scoring reasons and voting result", () => {
  const record = {
    index: 1, strategy: "market", selected: [2], bids: [{agent_id: 2, bid: 0.3, effective_bid: 0.5}],
    attempts: [{agent_id: 2, text: "a"}, {agent_id: 3, text: "", error: "offline"}],
    scores: [{agent_id: 2, score: 0.7, rationale: "r"}], judged: false,
    aggregate: {agent_id: 2, votes: 1, agreement: 0.7},
  };
  const round = core.summarizeRound(record);
  assert.equal(round.clearingPrice, 0.5);
  assert.equal(round.attempts[0].score, 0.7);
  assert.equal(round.attempts[0].rationale, "r");
  assert.equal(round.attempts[1].error, "offline");
  assert.equal(round.judgeFallback, true);
  assert.deepEqual(round.votes, []);
  const vote = core.summarizeRound({...record, strategy: "vote", aggregate: {agent_id: 2, votes: 5}});
  assert.deepEqual(vote.votes, [{agent_id: 2, votes: 5}]);
});

test("progress ignores rounds in flight and repeated indices", () => {
  assert.equal(core.completedRounds({current_round: 1, round_summaries: []}), 0);
  assert.equal(core.completedRounds({current_round: 2, round_summaries: [{index: 1}, {index: 1}]}), 1);
});


test("a random sample draws distinct agents and never more than the pool", () => {
  const values = [1, 2, 3, 4, 5];
  const picked = core.randomSample(values, 3, () => 0);

  assert.deepEqual(picked, [1, 2, 3]);
  assert.deepEqual(core.randomSample(values, 99, () => 0).length, 5);
  assert.deepEqual(core.randomSample([], 3, () => 0), []);
  // The source list is not consumed.
  assert.deepEqual(values, [1, 2, 3, 4, 5]);
});


test("a status maps to its label key", () => {
  assert.equal(core.formatStatus("running"), "crowd.status_running");
  assert.equal(core.formatStatus("completed"), "crowd.status_completed");
  // An unrecognised status is echoed rather than guessed at.
  assert.equal(core.formatStatus("nonsense"), "nonsense");
});


test("a mechanism maps to its label key", () => {
  assert.equal(core.formatMethod("vote"), "crowd.method_vote");
  assert.equal(core.formatMethod("market"), "crowd.method_market");
  assert.equal(core.formatMethod("nonsense"), "nonsense");
});


test("clamp keeps a number inside its bounds", () => {
  assert.equal(core.clamp(5, 0, 1), 1);
  assert.equal(core.clamp(-5, 0, 1), 0);
  assert.equal(core.clamp(0.4, 0, 1), 0.4);
  assert.equal(core.clamp("nonsense", 0, 1), 0);
});


test("a finished crowd stops being polled", () => {
  assert.equal(core.shouldPoll({ status: "running" }), true);
  assert.equal(core.shouldPoll({ status: "queued" }), true);
  assert.equal(core.shouldPoll({ status: "paused" }), true);
  assert.equal(core.shouldPoll({ status: "completed" }), false);
  assert.equal(core.shouldPoll({ status: "cancelled" }), false);
  assert.equal(core.shouldPoll(null), false);
});
