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
