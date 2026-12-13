"use strict";

const { test } = require("node:test");
const assert = require("node:assert/strict");
const { available, plan, taskNote, shared, individual, moodLabel, roomLabel } = require("./roommate-actions.js");

function apartment() {
  return { residents: [
    { agent_id: 4, activity: "做晚餐", room: "kitchen", bedroom: "master", activity_remaining: 5 },
    { agent_id: 2, activity: "打电话", room: "living", bedroom: "third" },
    { agent_id: 7, activity: "追剧", room: "living", bedroom: "fourth" },
  ] };
}

test("shared activities require two residents and target a common room in cast order", () => {
  const session = apartment();
  const mode = { group: true, options: shared };
  const people = new Set([7, 4, 99]);
  for (const [activity, room] of [
    ["看电视", "living"], ["泡茶", "kitchen"], ["看书", "study"],
    ["健身", "living"], ["画一会儿画", "study"], ["下楼散步", "balcony"],
  ]) {
    assert.deepEqual(plan(session, mode, activity, people), {
      agentIds: [4, 7], command: { activity, room },
    });
  }
  assert.equal(plan(session, mode, "午睡", people), null);
  assert.equal(plan(session, mode, "看电视", new Set([7, 99])), null);
  assert.equal(plan({ ...session, finished: true }, mode, "看书", people), null);
});

test("private activities use each resident's bedroom or the clicked furniture", () => {
  const session = apartment();
  const selected = new Set([2]);
  const options = ["睡前阅读", "午睡"];
  assert.deepEqual(plan(session, { options }, "午睡", selected).command, { activity: "午睡", room: "third" });
  assert.deepEqual(plan(session, { options, room: "second" }, "睡前阅读", selected).command,
    { activity: "睡前阅读", room: "second" });
  assert.equal(plan(session, { options }, "午睡", new Set()), null);
  assert.equal(plan(session, { options }, "午睡", new Set([4, 2])), null);
  assert.deepEqual(available(session, ["睡觉", "洗碗", "未知", "看窗外", "看窗外"]), ["看窗外"]);
});

test("only a housemate with another active cook can help with dinner", () => {
  const session = apartment();
  const help = id => plan(session, { options: individual }, "帮忙备菜", new Set([id]));
  const cook = session.residents[0];
  assert.equal(help(4), null);
  assert.deepEqual(help(2).command, { activity: "帮忙备菜", room: "kitchen" });
  cook.activity_remaining = 0;
  assert.equal(help(2), null);
  delete cook.activity_remaining;
  cook.dinner_remaining = 10;
  assert.ok(help(2));
  cook.activity = "打电话";
  assert.equal(help(2), null);
  assert.equal(available(session, individual).includes("帮忙备菜"), false);
});

test("interrupted tasks are shown only on their owner's card, including older snapshots", () => {
  const { residents } = apartment();
  const promises = [{ owner_id: 2, remaining: 8, status: "paused" }];
  residents[1].dinner_remaining = 15;
  const note = taskNote(residents[1], promises);
  assert.match(note, /晚餐暂停，还需 15 分钟/);
  assert.match(note, /洗碗暂停，还需 8 分钟/);
  assert.equal(taskNote(residents[0], promises), "");
  assert.equal(taskNote(residents[2], promises), "");
  assert.equal(moodLabel(-.2), "平平淡淡");
  assert.equal(moodLabel(.6), "兴高采烈");
  assert.equal(roomLabel("external", { rooms: [{ id: "external", label: "楼下" }] }), "楼下");
});
