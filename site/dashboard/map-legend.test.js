const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');

function loadView() {
  const window = {};
  vm.runInNewContext(fs.readFileSync(__dirname + '/citymap-view.js', 'utf8'), { window, Map, Number, Array });
  return window.CityMapView;
}

test('a resident is classified into exactly one colourable state', () => {
  const View = loadView();
  const state = View.agentStateOf;

  // Moving right now wins over everything else.
  assert.equal(state({ travel: { status: 'in_transit' }, home: 'A', resolved_location: 'A' }), 'transit');
  assert.equal(state({ travel: { status: 'departed' } }), 'transit');
  // A route that is half-way through also counts as travelling.
  assert.equal(state({ travel: { status: '', route: ['A', 'B'], progress: 0.4 } }), 'transit');
  // A finished trip is not travelling.
  assert.equal(state({ travel: { status: 'stationary', route: ['A'], progress: 1 } }), 'out');

  assert.equal(state({ home: '家', resolved_location: '家', travel: { status: 'stationary' } }), 'home');
  assert.equal(state({ home: '家', workplace: '公司', resolved_location: '公司', travel: { status: 'stationary' } }), 'work');
  assert.equal(state({ home: '家', workplace: '公司', resolved_location: '图书馆', travel: { status: 'stationary' } }), 'out');
  // Nothing to go on → "out", never a crash.
  assert.equal(state({}), 'out');
  assert.equal(state(null), 'out');
});

test('every state has its own colour and the states are the legend', () => {
  const View = loadView();
  const states = View.AGENT_STATES;
  assert.deepEqual(Array.from(states, (s) => s.key), ['transit', 'home', 'work', 'out']);
  const colours = Array.from(states, (s) => s.color);
  assert.equal(new Set(colours).size, colours.length, 'each state needs a distinct colour');

  const view = Object.create(View.prototype);
  view.colorMode = 'state';
  assert.equal(view.agentColor({ travel: { status: 'in_transit' } }), states[0].color);
  assert.equal(view.agentColor({ home: '家', resolved_location: '家' }), states[1].color);
  assert.equal(view.agentColor({ workplace: '班', resolved_location: '班' }), states[2].color);
  assert.equal(view.agentColor({ resolved_location: '公园' }), states[3].color);

  // Identity mode keeps the old per-resident palette.
  view.colorMode = 'agent';
  assert.equal(view.agentColor({ agent_id: 3 }), View.agentIdentityColor(3));
  assert.notEqual(View.agentIdentityColor(3), View.agentIdentityColor(4));
});

test('the legend names every colour and counts the residents in each state', () => {
  const View = loadView();
  const counts = { transit: 1, home: 3, work: 0, out: 2 };
  const html = View.legendStateRows(counts);

  for (const s of View.AGENT_STATES) {
    assert.ok(html.includes(s.color), `legend must show the ${s.key} colour`);
    assert.ok(html.includes(s.fallback), `legend must name the ${s.key} state`);
  }
  // 居家 3 · 在途 1 · 外出 2
  assert.ok(/居家[\s\S]{0,160}?>3</.test(html), 'legend must count residents per state');
  assert.ok(/在途[\s\S]{0,160}?>1</.test(html));
  assert.ok(/外出[\s\S]{0,160}?>2</.test(html));
});

test('identity mode lists the residents instead of the states', () => {
  const View = loadView();
  const html = View.legendResidentRows([{ id: 7, name: '张三' }], 0);

  assert.ok(html.includes('张三'));
  assert.ok(html.includes(View.agentIdentityColor(7)));
  assert.ok(html.includes('data-legend="resident"'));
  assert.ok(html.includes('data-agent="7"'));
  // The state dot is filled in later, per frame.
  assert.ok(html.includes('data-state-dot="7"'));
});

test('the legend keeps one stable skeleton and a live region', () => {
  const View = loadView();
  const source = fs.readFileSync(__dirname + '/citymap-view.js', 'utf8');

  // The legend body must not be rewritten wholesale on every frame: that
  // would swallow the click on a button pressed as the frame changed.
  assert.ok(source.includes('data-legend-live'));
  assert.ok(source.includes('legendSignature'));
  assert.ok(!/this\.legendBody\.innerHTML = gwHTML\(rows\.join\(""\)\)/.test(source));
});

test('the trail scope can hide every trail but the picked resident', () => {
  const View = loadView();
  const view = Object.create(View.prototype);
  const trails = new Map([[1, [1, 2]], [2, [3, 4]], [3, [5, 6]]]);

  view.trailScope = 'all';
  assert.equal(view._visibleTrails(trails, 2).length, 3);
  // The picked resident is drawn last, so their trail sits on top.
  assert.equal(view._visibleTrails(trails, 2)[2][0], 2);

  view.trailScope = 'selected';
  const only = view._visibleTrails(trails, 2);
  assert.equal(only.length, 1);
  assert.equal(only[0][0], 2);
});
