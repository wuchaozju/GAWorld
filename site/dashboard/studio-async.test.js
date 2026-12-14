"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "studio.js"), "utf8");
const locale = require("./locales/en.json");

// Keep requests and timers under test control, including replies arriving
// after a city switch or a timeout. All selectors refer to the current DOM.
function boot() {
  const requests = [], messages = [], timers = new Set(), nodes = new Map();
  const context = {
    document: { addEventListener() {}, querySelector: id => nodes.get(id) || null },
    __: key => locale[key],
    __f: (key, params) => locale[key].replace(/\{(\w+)\}/g, (_, name) => params[name]),
    fetch: (url, options) => new Promise((reply, reject) => requests.push({
      url, options, reject,
      resolve: data => reply({ ok: true, status: 200, json: async () => data }),
    })),
    statusMessage: text => messages.push(text),
    setTimeout(fn, delay) {
      const timer = { fn, delay };
      timers.add(timer);
      return timer;
    },
    clearTimeout: timer => timers.delete(timer),
  };
  const studio = vm.runInNewContext(source + `
    foot = statusMessage;
    renderStep = () => { throw new Error("unexpected replacement of the whole editor"); };
    ({
      store, loadBig5, loadAutobiography, loadLifePrediction, loadMoltbook,
      runAutobiography, runLifePrediction, syncDocumentJobs,
      select(id) {
        ++residentSelection;
        stopDocumentJobs();
        Object.assign(store, {
          currentId: id, big5: null, big5Draft: null, autobioCache: null, predictCache: null, moltbook: null,
          big5Loading: false, autobioLoading: false, predictLoading: false, moltbookLoading: false,
        });
      },
    });
  `, context);
  function showCard(kind) {
    for (const suffix of ["Btn", "Out", "Body", "Download", "Meta"]) {
      nodes.set("#" + kind + suffix, { setAttribute() {} });
    }
    studio.syncDocumentJobs();
  }
  function fire(delay) {
    const timer = [...timers].find(t => t.delay === delay);
    assert.ok(timer, "no scheduled timer at " + delay);
    timers.delete(timer);
    return timer.fn();
  }
  studio.select(7);
  return { ...studio, requests, messages, timers, nodes, showCard, fire };
}

test("late reads for a previous city cannot replace the same numbered resident or clear new busy flags", async () => {
  const s = boot();
  const load = () => Promise.all([s.loadBig5(), s.loadAutobiography(), s.loadLifePrediction(), s.loadMoltbook()]);
  const old = load();
  s.select(7);
  const fresh = load();
  const [oldTraits, oldBio, oldPrediction, oldAccount, traits, bio, prediction, account] = s.requests;
  oldTraits.resolve({ values: { o: 1 } });
  oldBio.reject(new Error("404"));
  oldPrediction.resolve({ markdown: "other resident" });
  oldAccount.reject(new Error("offline"));
  assert.equal((await old)[0], false);
  for (const key of ["big5", "autobio", "predict", "moltbook"]) assert.equal(s.store[key + "Loading"], true);
  for (const key of ["big5", "autobioCache", "predictCache", "moltbook"]) assert.equal(s.store[key], null);
  traits.resolve({ values: { o: 2 } });
  bio.resolve({ markdown: "new" });
  prediction.reject(new Error("404"));
  account.resolve({ name: "new" });
  assert.equal((await fresh)[0], true);
  assert.equal(s.store.big5Draft.o, 2);
  assert.equal(s.store.autobioCache.markdown, "new");
  assert.equal(s.store.predictCache, null);
  assert.equal(s.store.moltbook.name, "new");
});

test("switching during enqueue or a poll leaves the next resident's jobs and results alone", async () => {
  const s = boot();
  const submitted = s.runAutobiography();
  const prediction = s.runLifePrediction();
  s.requests[1].resolve({ job_id: "first" });
  await prediction;
  const pending = s.fire(3000);
  assert.equal(s.requests[2].url, "/api/agents/7/life-prediction/jobs/first");
  s.select(8);
  assert.equal(s.timers.size, 0);
  const next = s.runLifePrediction();
  s.requests[3].resolve({ job_id: "second" });
  await next;
  const messages = s.messages.slice();
  s.requests[0].resolve({ job_id: "old" });
  s.requests[2].resolve({ status: "done", result: { markdown: "old" } });
  await Promise.all([pending, submitted]);
  assert.equal(s.store.predictCache, null);
  assert.deepEqual(s.messages, messages);
  assert.equal(s.timers.size, 2);
  const final = s.fire(3000);
  assert.equal(s.requests[4].url, "/api/agents/8/life-prediction/jobs/second");
  s.requests[4].resolve({ status: "done", result: { markdown: "new" } });
  await final;
  assert.equal(s.store.predictCache.markdown, "new");
  assert.equal(s.timers.size, 0);
});

test("generation survives step changes, blocks duplicates and wins over a slow initial read", async () => {
  const s = boot();
  s.showCard("predict");
  const initial = s.loadLifePrediction();
  s.store.predictDraft = { direction: "move", randomness: 0, turbulence: 80 };
  const posted = s.runLifePrediction();
  assert.deepEqual(JSON.parse(s.requests[1].options.body), { direction: "move", randomness: 0, turbulence: 80 });
  s.requests[1].resolve({ job_id: "result" });
  await posted;
  s.nodes.clear();
  s.showCard("predict");
  assert.equal(s.nodes.get("#predictBtn").disabled, true);
  await s.runLifePrediction();
  assert.equal(s.requests.length, 2);
  const first = s.fire(3000);
  s.requests[2].reject(new Error("offline"));
  await first;
  const retry = s.fire(3000);
  s.requests[3].resolve({ status: "done", result: { markdown: "fresh <draft>" } });
  await retry;
  s.requests[0].resolve({ markdown: "stale" });
  await initial;
  assert.equal(s.store.predictCache.markdown, "fresh <draft>");
  assert.equal(s.nodes.get("#predictBtn").disabled, false);
  assert.equal(s.nodes.get("#predictBtn").textContent, locale["sd.predict_regen"]);
  assert.match(s.nodes.get("#predictBody").innerHTML, /fresh &lt;draft&gt;/);
  assert.equal(s.nodes.get("#predictDownload").hidden, false);
  assert.equal(s.timers.size, 0);
});

test("a timeout releases the control and ignores an outstanding reply", async () => {
  const s = boot();
  s.showCard("autobio");
  const posted = s.runAutobiography();
  s.requests[0].resolve({ job_id: "slow" });
  await posted;
  const pending = s.fire(3000);
  s.fire(12 * 60 * 1000);
  assert.equal(s.nodes.get("#autobioBtn").disabled, false);
  s.requests[1].resolve({ status: "done", result: { markdown: "too late" } });
  await pending;
  assert.equal(s.store.autobioCache, null);
  assert.equal(s.nodes.get("#autobioMeta").textContent, locale["sd.autobio_timeout"]);
  assert.equal(s.timers.size, 0);
});

test("an HTTP 200 job failure immediately stops polling and preserves the previous document", async () => {
  const s = boot();
  s.showCard("autobio");
  const initial = s.loadAutobiography();
  s.requests[0].resolve({ markdown: "saved biography" });
  await initial;
  const posted = s.runAutobiography();
  s.requests[1].resolve({ job_id: "failed" });
  await posted;
  const pending = s.fire(3000);
  s.requests[2].resolve({ status: "error", error: { type: "ValueError" }, message: "empty document" });
  await pending;
  assert.match(s.nodes.get("#autobioMeta").textContent, /empty document/);
  assert.equal(s.nodes.get("#autobioBtn").disabled, false);
  assert.match(s.nodes.get("#autobioBody").innerHTML, /saved biography/);
  assert.equal(s.timers.size, 0);
});
