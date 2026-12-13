const test = require('node:test');
const assert = require('node:assert/strict');
const C = require('./results-core.js');

test('joins capabilities and collapses identical storage copies, retaining deep-link aliases', () => {
  const base = {generated_at:'2026-10-01', frame_count:3, finished:true};
  const runs = C.mergeRuns([
    {...base,id:'output/cities/a/visualization/runs/r1',kind:'archive',trace_url:'/archive'},
    {...base,id:'output/cities/a/visualization',kind:'scenario',trace_url:'/scenario'},
    {...base,id:'output/worlds/b/visualization',kind:'scenario',trace_url:'/other'},
  ], [{id:'output/cities/a/visualization',sections:{economy:true}}]);
  assert.equal(runs.length, 2);
  assert.equal(runs[0].id, 'output/cities/a/visualization');
  assert.equal(runs[0].sections.economy, true);
  assert.equal(C.findRun(runs, 'output/cities/a/visualization/runs/r1').trace_url, '/scenario');
  assert.equal(C.findRun(runs, 'missing'), null);
});

test('partial archives and runs without provenance are never deduplicated', () => {
  const runs = C.mergeRuns([
    {id:'output/visualization',trace_url:'/a',generated_at:'same',frame_count:8},
    {id:'output/visualization/runs/1',trace_url:'/b',generated_at:'same',frame_count:7},
    {id:'output/visualization/runs/2',trace_url:'/c'},
    {id:'output/visualization/runs/3',trace_url:'/d'},
  ], []);
  assert.equal(runs.length, 4);
});

const trace = {agents:[{id:1,name:'A'},{id:2,name:'B'}], frames:[
  {day:9,time:'06:00',agents:[{agent_id:1,state:{stress:0.2}},{agent_id:2,state:{stress:0.8}}]},
  {day:9,time:'07:00',agents:[{agent_id:1,state:{stress:null}}]},
  {day:10,time:'06:00',agents:[{agent_id:1,state:{stress:0.6}},{agent_id:2,state:{stress:0.4}}]},
]};

test('curve x positions use simulation time rather than proportional frame indexes', () => {
  assert.deepEqual(C.frameTimes(trace), [0,60,1440]);
  assert.equal(C.nearestFrame(trace, 0.05), 1);
  assert.equal(C.nearestFrame(trace, 1), 2);
});

test('the legend and hover cursor agree on irregular, repeated and missing clocks', () => {
  assert.equal(C.frameAxis(trace).byTime,true);
  assert.deepEqual(C.frameAxis({frames:[{day:1,time:'10:00'},{}]}),{byTime:false,times:[0,1]});
  assert.equal(C.nearestIndex([0,20,20,60],20/60),1);
  assert.equal(C.nearestIndex([0,20,20,60],0.6),1);
  assert.equal(C.nearestIndex([0,20,20,60],0.98),3);
  assert.equal(C.nearestIndex([0],0.7),0);
});

test('the frame reading only describes observed pairs at the displayed precision', () => {
  const missing = {value:null, delta:null};
  const start = {value:0, delta:null};
  const small = {value:0.4, delta:0.00004};
  const up = {value:0.41, delta:0.01};
  const down = {value:0.2, delta:-0.33};
  assert.deepEqual(C.readings([missing,start],false).items,[start]);
  assert.equal(C.readings([missing],true).note,'no_values');
  assert.equal(C.readings([missing,start],true).note,'unpaired');
  assert.equal(C.readings([missing,small],true).note,'same');
  assert.deepEqual(C.readings([small,up,down,{value:100,delta:50}],true).items,[up,down]);
});

test('state curves keep missing samples null and population means use observed residents', () => {
  assert.deepEqual(C.series(trace,'stress',1), [0.2,null,0.6]);
  assert.deepEqual(C.series(trace,'stress',null), [0.5,null,0.5]);
  assert.deepEqual(C.series(trace,'absent',1), [null,null,null]);
  assert.deepEqual(C.metrics(trace), ['stress']);
  assert.equal(C.resident(trace,1,2), null);
  assert.equal(C.roster(trace).length, 2);
});

test('zero is a real observation, while non-numeric state values are missing', () => {
  const data = {frames:[{agents:[{agent_id:1,state:{a:0,b:'0.9',c:false}}]}]};
  assert.deepEqual(C.metrics(data), ['a']);
  assert.deepEqual(C.series(data,'a',1), [0]);
  assert.deepEqual(C.series(data,'b',1), [null]);
});

test('indexes event onset once, even when the event persists across frames', () => {
  const data = {frames:[
    {day:1,time:'08:00',env_events:[{id:'rain',name:'Rain',severity:0}]},
    {day:1,time:'09:00',env_events:[{id:'rain',name:'Rain',severity:0}]},
    {day:2,time:'08:00',env_events:[{id:'heat',name:'Heat'}]},
  ]};
  assert.deepEqual(C.events(data).map(e=>[e.index,e.name]), [[0,'Rain'],[2,'Heat']]);
});

test('empty traces and missing clocks remain navigable without invented values', () => {
  assert.deepEqual(C.frameTimes({frames:[{},{}]}), [0,1]);
  assert.deepEqual(C.frameTimes(null), []);
  assert.equal(C.nearestFrame(null,0.5), 0);
  assert.deepEqual(C.roster(null), []);
  assert.deepEqual(C.events(null), []);
  assert.equal(C.resident(null,0,1), null);
});

test('identical timestamps remain separate samples instead of collapsing curves', () => {
  assert.deepEqual(C.frameTimes({frames:[{day:1,time:'08:00'},{day:1,time:'08:00'}]}),[0,1]);
});

test('playback stops at the last frame and a fresh play at the end restarts', () => {
  assert.deepEqual(C.advance(1,3), {index:2,done:true});
  assert.deepEqual(C.advance(0,3), {index:1,done:false});
  assert.deepEqual(C.advance(0,0), {index:0,done:true});
});

test('historical analysis uses the selected trace names rather than active-city identities', () => {
  const names = [{id:'1',name:'乌镇居民'}];
  assert.equal(C.labelAnalytics('history',{agents:[{id:1,name:'London resident'}]},names).agents[0].name,'乌镇居民');
  assert.equal(C.labelAnalytics('economy',{ledger:[{id:1,name:'London resident'}],wealth:[]},names).ledger[0].name,'乌镇居民');
  const social = C.labelAnalytics('social',{nodes:[{id:'1',agent_id:1,kind:'agent',label:'London resident'},{id:'1:mother',kind:'ghost',label:'母亲'}]},names);
  assert.deepEqual(social.nodes.map(node=>node.label),['乌镇居民','母亲']);
  assert.equal(C.labelAnalytics('behavior',{habits:[{agent_id:1,name:'London resident'}]},names).habits[0].name,'乌镇居民');
});

test('a replay URL follows the original archive when a live path is reused', () => {
  const live = {id:'world/a', generated_at:'2026-04-03', frame_count:2};
  const archive = {id:'world/a/runs/1', generated_at:'2026-04-01', frame_count:2, mtime:2000000000};
  const runs = [archive,live,{id:'world/b',generated_at:'2026-04-05',frame_count:0}];
  assert.equal(C.recording(runs,live.id,archive.generated_at),archive);
  assert.equal(C.recording(runs,live.id,'2026-04-05'),null);
  assert.equal(C.recording(runs,live.id,null),live);
  assert.equal(C.newestRun(runs),live);
  assert.equal(C.newestRun([]),null);
  assert.equal(C.frameIndex('1.2',3),0);
  assert.equal(C.frameIndex('70',3),2);
});

test('reference values use the pinned frame, never impute absent residents or skip a gap', () => {
  const data = C.observations(trace,'stress',null);
  assert.deepEqual(data.counts,[2,0,2]);
  assert.deepEqual(C.compare(data.values,2,null),{value:0.5,reference:null,delta:null});
  assert.deepEqual(C.compare(data.values,2,0),{value:0.5,reference:0.5,delta:0});
  assert.deepEqual(C.compare([0,0.7,0.9],2,0),{value:0.9,reference:0,delta:0.9});
  assert.equal(C.compare([0.2],0,null).delta,null);
  assert.deepEqual(C.roster(trace).map(agent=>agent.name),['A','B']);
});

test('event intervals keep recurrences, simultaneous records, policies and filters aligned', () => {
  const a = {id:'a',name:'Rain',type:'natural',impact_tags:['stress']};
  const b = {type:'social',name:'Festival',description:'Evening show'};
  const data = {frames:[
    {env_events:[a,a,b]}, {env_events:[a]}, {policy:{name:'Transit'}}, {env_events:[a,b]},
  ]};
  const events = C.events(data);
  assert.deepEqual(events.map(e=>[e.index,e.endIndex]),[[0,1],[0,0],[2,2],[3,3],[3,3]]);
  const rain = C.filterEvents(events,' RAIN stress ','natural');
  assert.deepEqual(rain.map(e=>e.index),[0,3]);
  assert.deepEqual(C.eventSteps(rain,0),{previous:null,next:3});
  assert.deepEqual(C.eventSteps(rain,3),{previous:0,next:null});
  assert.deepEqual(C.eventSteps(events,2),{previous:0,next:3});
  assert.equal(C.filterEvents(events,'Evening','social').length,2);
  assert.equal(C.filterEvents(events,'Transit','policy')[0].index,2);
  assert.equal(C.filterEvents(events,'Rain','social').length,0);
  assert.equal(a.index,undefined);
});

test('blank ids fall back to distinct event descriptions on the same frame', () => {
  const a = {id:'', name:'Rain'}, b = {id:'', name:'Festival'};
  const data = {frames:[{env_events:[a,b]}, {env_events:[b]}]};
  assert.deepEqual(C.events(data).map(e=>[e.name,e.endIndex]),[['Rain',0],['Festival',1]]);
});

test('topic events can locate only a corresponding recorded frame', () => {
  const event = {type:'social',name:'Market',description:'Open'};
  const frame = {index:0, day:3, date:'2030-07-01', env_events:[event]};
  const entry = {...frame, events:[event]};
  const data = {frames:[frame]};
  assert.equal(C.matchesFrame(data,entry),true);
  assert.equal(C.matchesFrame(data,{...entry, day:1}),false);
  assert.equal(C.matchesFrame(data,{...entry, index:5}),false);
  assert.equal(C.matchesFrame(data,{...entry, events:[{...event, name:'School'}]}),false);
  const policy = {name:'No parking'};
  assert.equal(C.matchesFrame({frames:[{...frame,policy}]},{...entry,policy,events:[]}),true);
});
