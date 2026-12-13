const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');

test('map residents offer keyboard and pointer selection without changing other map consumers', () => {
  const window = {};
  vm.runInNewContext(fs.readFileSync(__dirname+'/citymap-view.js','utf8'),{window,Map,Number,Array});
  const View = window.CityMapView;
  const handlers = {};
  let selected = null;
  const host = {addEventListener:(event,fn)=>{ handlers[event]=fn; }};
  const view = Object.create(View.prototype);
  Object.assign(view,{host,onSelectAgent:id=>{selected=id;},_buildControls:()=>{}});
  view._setupInteractions();
  const target = {closest:()=>({dataset:{mapAgent:'12'}})};
  assert.equal(typeof handlers.click,'function');
  handlers.click({target,preventDefault(){},stopPropagation(){}});
  assert.equal(selected,12);
  selected=null;
  handlers.keydown({target,key:'Enter',preventDefault(){},stopPropagation(){}});
  assert.equal(selected,12);
});

test('nearby thought bubbles leave space for two lines and the focused resident', () => {
  const window = {AgentThought:{thoughtOf:agent=>agent.plan}};
  vm.runInNewContext(fs.readFileSync(__dirname+'/citymap-view.js','utf8'),{window});
  const view = Object.create(window.CityMapView.prototype);
  view.map = {project:([x,y])=>({x,y})};
  view._agentLngLat = agent=>agent.point;
  const agents = [
    {agent_id:1, point:[200,236], plan:'nearby'},
    {agent_id:2, point:[200,200], plan:'selected'},
    {agent_id:3, point:[550,200], plan:'distant'},
  ];
  const html = view._thoughtBubbles(agents,2).join('');
  assert.match(html,/selected/);
  assert.match(html,/distant/);
  assert.doesNotMatch(html,/nearby/);
  assert.equal(view._thoughtBubbles(agents,NaN).length,2);
  agents[1].plan = '';
  assert.doesNotMatch(view._thoughtBubbles(agents,2).join(''),/nearby/);
});

test('the marker and trail use distance along the recorded bends, including arrival', () => {
  const window = {};
  vm.runInNewContext(fs.readFileSync(__dirname + '/street-route.js', 'utf8'), {window});
  vm.runInNewContext(fs.readFileSync(__dirname + '/citymap-view.js', 'utf8'), {window});
  const view = Object.create(window.CityMapView.prototype);
  view.nodesByName = new Map([['home', {lng:0,lat:0}], ['work',{lng:2,lat:1}]]);
  const agent = {resolved_location:'home', target_location:'work', travel:{
    status:'in_transit', progress:0.5, street_path:[[0,0,0],[0,1,100],[2,1,300]]}};
  assert.deepEqual(Array.from(view._agentLngLat(agent)), [0.5,1]);
  assert.deepEqual(JSON.parse(JSON.stringify(view._trailPoints(agent,0))), [[0,0],[0,1],[0.5,1]]);
  agent.travel.progress = 1;
  assert.deepEqual(JSON.parse(JSON.stringify(view._trailPoints(agent,0.5))), [[0.5,1],[2,1]]);
  assert.deepEqual(Array.from(view._agentLngLat({...agent, travel:{status:'unreachable'}})), [0,0]);
});

function mapBeforeLoad() {
  const window = {};
  for (const file of ['street-route.js', 'citymap-view.js']) {
    vm.runInNewContext(fs.readFileSync(__dirname + '/' + file, 'utf8'), {window});
  }
  const view = Object.create(window.CityMapView.prototype);
  view.setTrace({map: {nodes: [
    {id:'A', label:'home', lng:0, lat:0, x_km:0, y_km:0},
    {id:'B', label:'park', lng:0, lat:1, x_km:0, y_km:1},
    {id:'C', label:'work', lng:2, lat:1, x_km:2, y_km:1},
  ]}});
  return view;
}

test('named routes follow nested progress through bends, using distance and both node labels and ids', () => {
  const view = mapBeforeLoad();
  const agent = {resolved_location:'home', target_location:'work', travel_progress:1,
    travel:{status:'departed', progress:0, route:['home','B','work']}};
  assert.deepEqual(Array.from(view._agentLngLat(agent)), [0,0]);
  agent.travel.progress = 0.5;
  agent.travel.status = 'in_transit';
  assert.deepEqual(Array.from(view._agentLngLat(agent)), [0.5,1]);
  assert.deepEqual(JSON.parse(JSON.stringify(view._trailPoints(agent, 0))), [[0,0],[0,1],[0.5,1]]);
  agent.travel.status = 'arrived';
  assert.deepEqual(Array.from(view._agentLngLat(agent)), [2,1]);
  assert.deepEqual(JSON.parse(JSON.stringify(view._trailPoints(agent, 0.5))), [[0.5,1],[2,1]]);
  agent.travel.status = 'unreachable';
  assert.deepEqual(Array.from(view._agentLngLat(agent)), [0,0]);
  agent.travel.status = 'stationary';
  assert.deepEqual(Array.from(view._agentLngLat(agent)), [0,0]);
});

test('incomplete routes fall back to recorded endpoints, and switching runs clears cached coordinates', () => {
  const view = mapBeforeLoad();
  const agent = {resolved_location:'A', target_location:'C', travel_progress:0.25};
  assert.deepEqual(Array.from(view._agentLngLat(agent)), [0.5,0.25]);
  agent.travel = {status:'in_transit', progress:0.5, route:['A','missing','C']};
  assert.deepEqual(Array.from(view._agentLngLat(agent)), [1,0.5]);
  agent.travel.route = ['A','B','C'];
  assert.deepEqual(Array.from(view._agentLngLat(agent)), [0.5,1]);
  view.setTrace({map: {nodes: [{id:'A',lng:3,lat:0}, {id:'B',lng:6,lat:0}, {id:'C',lng:7,lat:0}]}});
  assert.deepEqual(Array.from(view._agentLngLat(agent)), [5,0]);
  view.setTrace(null);
  assert.equal(view._agentLngLat(agent), null);
});

test('replay labels leave coincident coordinates intact and prioritize the selected person', () => {
  const view = mapBeforeLoad();
  view.host = {clientWidth:368, clientHeight:282};
  view.map = {project:()=>({x:184, y:140})};
  view.colorMode = 'state';
  const crowd = Array.from({length:30}, (_,i)=>({
    agent_id:i+1, name:'Person '+(i+1), resolved_location:'home',
  }));
  crowd[29].travel = {status:'in_transit',progress:0.5};
  crowd[29].target_location = 'work';
  const html = view._replayMarkers(crowd,30).join('');
  assert.equal((html.match(/data-map-agent=/g) || []).length, crowd.length);
  assert.equal((html.match(/left:178px;top:134px/g) || []).length, crowd.length);
  assert.match(html, /class="cmv-replay-marker" data-map-agent="30"/);
  assert.match(html, /→ work/);
  const labels = Array.from(html.matchAll(/class="cmv-replay-marker"[^>]+left:([\d.]+)px;top:([\d.]+)px;width:([\d.]+)px/g),
    m=>({x:Number(m[1]),y:Number(m[2]),w:Number(m[3])}));
  assert.ok(labels.length >= 3 && labels.length < crowd.length);
  for (const [i,a] of labels.entries()) {
    assert.ok(a.y+46 <= 224);
    for (const b of labels.slice(i+1)) {
      assert.ok(a.x+a.w <= b.x || b.x+b.w <= a.x || Math.abs(a.y-b.y) >= 46);
    }
  }
});

test('replay fits the recorded town without adding a fixed distance to the bounds', () => {
  const view = mapBeforeLoad();
  view.host = {clientWidth:368};
  let bounds, options;
  view.map = {fitBounds:(b,o)=>{bounds=b; options=o;}};
  view.resetView();
  assert.equal(bounds[0][0], -0.01);
  view.readableReplay = true;
  view.resetView();
  assert.deepEqual(JSON.parse(JSON.stringify(bounds)), [[0,0],[2,1]]);
  assert.ok(options.padding.bottom > options.padding.top);
});

test('legend starts expanded unless opted out and the disclosure reflects every toggle', () => {
  const window = {};
  const element = () => ({
    style:{}, classList:{toggle(){}}, appendChild(){}, querySelector(){return null;},
    setAttribute(name,value){this[name] = value;}, getAttribute(name){return this[name];},
    addEventListener(name,fn){this[name] = fn;}, closest(){return this;},
  });
  const document = {createElement:element, getElementById:()=>null, head:element()};
  vm.runInNewContext(fs.readFileSync(__dirname + '/citymap-view.js', 'utf8'), {window, document});
  class LegendView extends window.CityMapView {
    _buildHost() { this.host = element(); }
    _resolveToken() {}
    _initMap() {}
  }
  const existing = new LegendView();
  assert.equal(existing.legendHead['aria-expanded'], 'true');
  assert.equal(existing.legendBody.style.display, '');
  const replay = new LegendView(null, {legendCollapsed:true});
  const click = () => replay.legendEl.click({target:replay.legendHead, preventDefault(){}, stopPropagation(){}});
  assert.equal(replay.legendHead['aria-expanded'], 'false');
  assert.equal(replay.legendBody.style.display, 'none');
  click();
  assert.equal(replay.legendHead['aria-expanded'], 'true');
  assert.equal(replay.legendBody.style.display, '');
  click();
  assert.equal(replay.legendHead['aria-expanded'], 'false');
});
