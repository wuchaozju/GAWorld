const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const read = name => fs.readFileSync(path.join(__dirname, name), 'utf8');
function harness() {
  const elements = new Map();
  const element = id => {
    if (!elements.has(id)) elements.set(id, {
      hidden: false, disabled: false, value: '', innerHTML: '', textContent: '', listeners: {},
      addEventListener(event, fn) { this.listeners[event] = fn; },
      setAttribute() {},
    });
    return elements.get(id);
  };
  const requests = [];
  const window = {__: (key, fallback) => fallback ?? key, __f: key => key, addEventListener(){}};
  const document = {getElementById: element, addEventListener(){}, hidden:false};
  const fetch = (url, options) => new Promise(resolve => requests.push({
    url: String(url), options, answer: (body, status=200) => resolve({ok: status < 400, status, json: async () => body})
  }));
  vm.runInNewContext(read('results-hbe.js'), {window, document, location: new URL('http://local/analytics.html'),
    URL, URLSearchParams, AbortController, Intl, fetch, setTimeout(){}, clearTimeout(){}});
  return {panel:window.GAWorldHbeResults, element, requests};
}

test('HBE is a selectable results view with a separate intent and observed activity surface', () => {
  const html=read('analytics.html');
  for (const id of ['hbeTab','hbeRunSelect','hbeStart','hbeResident','hbeActual','hbeIntents','hbeDownloads']) {
    assert.ok(html.includes('id="'+id+'"'), id);
  }
  assert.ok(html.includes('data-results-pane="hbe"'));
  for (const locale of ['zh-CN','en']) {
    const messages=JSON.parse(read('locales/'+locale+'.json'));
    for (const [,key] of html.matchAll(/data-i18n(?:-aria)?="(hbe\.[^"]+)"/g)) assert.ok(messages[key], key);
  }
});

test('an obsolete world-list response cannot repopulate a closed and reopened HBE panel', async () => {
  const {panel, element, requests} = harness();
  const obsolete = panel.activate(()=>{});
  panel.deactivate();
  const fresh = panel.activate(()=>{});
  requests[1].answer({runs:[],can_manage:false});
  await fresh;
  requests[0].answer({runs:[{id:'old',status:'running'}],can_manage:true});
  await obsolete;
  assert.equal(requests.length,2);
  assert.equal(element('hbeDetail').hidden,true);
  assert.equal(element('hbeStart').disabled,true);
  assert.doesNotMatch(element('hbeRunSelect').innerHTML,/old/);
});

const flush = async () => { for (let i=0;i<8;i++) await Promise.resolve(); };
const job = (id,status='completed') => ({id, status, submitted_at:10});
const complete = (id,agent) => ({
  job:job(id),agent,agents:['a0000','a0001'],page:0,can_manage:true,can_resume:false,has_more:false,
  episodes:[{activity:'meal',start_s:3600,end_s:4500,status:'completed',location:'<market>'}],
  intentions:[{activity:'commute',duration_s:1200,sim_time_s:4500,decision_mode:'habit',
    outcome:'rejected',rejection_reasons:['AT_CAPACITY']}],
  downloads:['report','decisions'],needs:null,performance:{},validation:null,model:{provider:'none', network_requests:0},
  limitation_codes:['synthetic_only'],
});

test('switching the run while the earlier detail is pending keeps the selected evidence and URL', async()=>{
  const {panel,element,requests}=harness();
  const selection=new URL('http://local/analytics.html?view=hbe');
  const older=panel.activate(()=>panel.writeSelection(selection));
  requests[0].answer({can_manage:true,runs:[job('one'),job('two')]});
  await flush();
  assert.match(requests[1].url,/id=one/);
  element('hbeRunSelect').listeners.change({target:{value:'two'}});
  assert.match(requests[2].url,/id=two/);
  requests[2].answer(complete('two','a0001'));
  await flush();
  requests[1].answer(complete('one','a0000'));
  await older;
  assert.equal(selection.searchParams.get('hbe_run'),'two');
  assert.equal(selection.searchParams.get('hbe_agent'),'a0001');
  assert.match(element('hbeActual').innerHTML,/meal/);
  assert.doesNotMatch(element('hbeActual').innerHTML,/commute/);
  assert.match(element('hbeActual').innerHTML,/&lt;market&gt;/);
  assert.match(element('hbeIntents').innerHTML,/commute/);
  assert.match(element('hbeDownloads').innerHTML,/id=two&amp;artifact=report/);
  assert.match(element('hbeRouting').innerHTML,/<dd>0<\/dd>/);
  assert.match(element('hbeResources').innerHTML,/unavailable/);
});

test('a permitted double click submits a single bounded offline job and keeps controls usable after conflict', async()=>{
  const {panel,element,requests}=harness();
  const initial=panel.activate(()=>{});
  requests[0].answer({can_manage:true,runs:[]});
  await initial;
  assert.equal(element('hbeStart').disabled,false);
  const action=element('hbeStart').listeners.click();
  element('hbeStart').listeners.click();
  assert.equal(requests.length,2);
  const {config}=JSON.parse(requests[1].options.body);
  assert.equal(config.llm.provider,'none');
  assert.equal(config.simulation.days*config.simulation.agents,12);
  requests[1].answer({error:'Busy'},409);
  await action;
  assert.equal(element('hbeStart').disabled,false);
  assert.equal(element('hbeMessage').hidden,false);
});

test('refreshing a console HBE deep link reads the saved resident and leaves legacy traces unloaded', async()=>{
  const elements = new Map();
  function element(id) {
    if (!elements.has(id)) elements.set(id, {id, hidden:false, value:'', setAttribute(){}, addEventListener(){}, querySelectorAll(){return [];}});
    return elements.get(id);
  }
  const route = 'http://local/site/dashboard/analytics.html?view=hbe&hbe_run=owned&hbe_agent=a0001';
  const location = new URL(route);
  const requests=[];
  const context = {
    document: {body:{hasAttribute:()=>true},getElementById:element,querySelector:()=>element('tabs'),querySelectorAll:()=>[],addEventListener(){}},
    window: {CityMapView:class{}, GAWorldResultsCore:require('./results-core.js'),addEventListener(){}, __:key=>key},
    location,URL,URLSearchParams,AbortController,Event,Intl,clearInterval(){},clearTimeout(){},setTimeout(){},
    history:{replaceState(_a,_b,url){location.href=url;}},
    fetch:async url=>{
      requests.push(String(url));
      let data;
      if (url === '/api/auth/me') data={mode:'single'};
      else if (url === '/api/hbe/runs') data={runs:[job('owned')],can_manage:true};
      else data=complete('owned','a0001');
      return {ok:true, json:async()=>data};
    },
  };
  context.window.__f = key=>key;
  context.window.GAWorldURL = {path: value => value.replace(/^\/classroom/, ''), url: value => '/classroom' + value};
  const parentLocation=new URL('http://local/classroom/console#analytics?view=hbe');
  context.window.parent={postMessage(message, origin){
    assert.equal(origin,parentLocation.origin);
    assert.equal(message.type,'gaworld-results-view');
    parentLocation.hash='analytics?'+message.query;
  }};
  vm.runInNewContext(read('results-hbe.js'),context);
  vm.runInNewContext(read('results-workbench.js'),context);
  await flush(); await flush();
  assert.ok(requests.includes('/api/hbe/view?id=owned&page=0&agent=a0001'));
  assert.ok(!requests.some(url=>url.includes('/api/replay/') || url.includes('/api/analytics/')));
  assert.match(parentLocation.hash,/view=hbe&hbe_run=owned&hbe_agent=a0001/);
  assert.match(element('hbeDownloads').innerHTML,/href="\/classroom\/api\/hbe\/download/);
  assert.equal(element('legacyRunbar').hidden,true);
});
