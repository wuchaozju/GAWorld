const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function load(search) {
  const location = new URL("https://example.test/lab/site/dashboard/research.html" + search);
  const messages = [];
  const window = {parent: {postMessage: message => messages.push(message.query)}};
  const history = {replaceState: (_, __, url) => { location.href = url; }};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "research-links.js"), "utf8"),
    {window, location, history, URL, URLSearchParams});
  return {links: window.GAWorldResearchLinks, messages, location};
}

test("background results stay with their tool and cannot replace the visible selection", () => {
  const {links, messages, location} = load("?tab=policy&run=first&embedded=1");
  links.update({fc: "forecast-id"});
  assert.equal(messages.length, 0);
  links.update({run: "second"});
  assert.equal(messages.at(-1), "tab=policy&run=second");
  assert.equal(location.searchParams.get("embedded"), "1");
  links.select("forecast");
  assert.equal(messages.at(-1), "tab=forecast&fc=forecast-id");
  links.select("policy");
  assert.equal(messages.at(-1), "tab=policy&run=second");
  links.update({run: null});
  assert.equal(messages.at(-1), "tab=policy");
});

test("a player seat URL remains local to the game frame", () => {
  const {links, messages, location} = load("?tab=game&session=game1&seat=private");
  links.select("game");
  assert.equal(location.searchParams.get("seat"), "private");
  assert.equal(messages.length, 0);
});

test("governance jobs and organization studies keep independent resumable links", () => {
  const {links, messages} = load("?tab=governance&gov_job=job1");
  links.select("organization-intelligence");
  links.update({comparison:"C1"});
  links.update({gov_job:null, gov:"gov-1"});
  assert.equal(messages.at(-1), "tab=organization-intelligence&comparison=C1");
  links.select("governance");
  assert.equal(messages.at(-1), "tab=governance&gov=gov-1");
  links.update({comparison:"C2"});
  assert.equal(messages.at(-1), "tab=governance&gov=gov-1");
  links.select("organization-intelligence");
  assert.equal(messages.at(-1), "tab=organization-intelligence&comparison=C2");
});

test("policy mode and active job do not leak into another research tool", () => {
  const {links, messages} = load("?tab=policy");
  links.update({policy_mode: "economic", policy_job: "policy-123"});
  assert.equal(messages.at(-1), "tab=policy&policy_mode=economic&policy_job=policy-123");
  links.select("game");
  assert.equal(messages.at(-1), "tab=game");
  links.update({policy_job: null, policy_mode: null, run: "pol-finished"});
  assert.equal(messages.at(-1), "tab=game");
  links.select("policy");
  assert.equal(messages.at(-1), "tab=policy&run=pol-finished");
});
