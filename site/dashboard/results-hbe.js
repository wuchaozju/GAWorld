/* Owned behavior-engine attempts inside the existing results workbench. */
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const t = (key, params) => params ? window.__f('hbe.' + key, params) : window.__('hbe.' + key);
  const label = (group, code) => code == null ? '—' : window.__('hbe.' + group + '.' + code, String(code));
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const active = status => ['running','queued','starting'].includes(status);
  const initial = new URLSearchParams(location.search);
  const state = {
    open:false, runs:[], run:initial.get('hbe_run'), agent:initial.get('hbe_agent'), page:0, detail:null,
    canManage:false, loading:false, busy:false, version:0, request:null, poll:null, sync:()=>{},
  };
  function clock(seconds) {
    if (!Number.isFinite(seconds)) return '—';
    const pad = part => String(part).padStart(2, '0');
    return t('clock', {day: Math.floor(seconds / 86400) + 1,
      time: pad(Math.floor(seconds / 3600) % 24) + ':' + pad(Math.floor(seconds / 60) % 60)});
  }
  function numeric(n, digits=0) {
    return Number.isFinite(n) ? n.toLocaleString(window.getLocale?.() || 'zh-CN', {maximumFractionDigits:digits}) : '—';
  }
  function message(text) {
    $('hbeMessage').textContent = text;
    $('hbeMessage').hidden = !text;
  }
  function empty(text) { return '<p class="results-empty">' + esc(text) + '</p>'; }
  function pairList(id, pairs) {
    $(id).innerHTML = pairs.length ? '<dl class="hbe-values">' + pairs.map(([key, value]) =>
      '<dt>' + esc(key) + '</dt><dd>' + esc(value) + '</dd>').join('') + '</dl>' : empty(t('unavailable'));
  }
  function logs(id, rows) {
    $(id).innerHTML = rows.length ? '<ol>' + rows.map(([when,what,detail]) =>
      '<li><time>' + esc(when) + '</time><strong>' + esc(what) + '</strong><small>' + esc(detail) +
      '</small></li>').join('') + '</ol>' : empty(t('empty_page'));
  }
  function buttons() {
    const job = state.detail?.job;
    $('hbeStart').hidden = !state.canManage;
    $('hbeStart').disabled = !state.canManage || state.loading || state.busy || state.runs.some(r => active(r.status));
    $('hbeRunSelect').disabled = state.busy || !state.runs.length;
    $('hbeResident').disabled = state.busy || !state.detail?.agents?.length;
    $('hbeRefresh').disabled = state.busy || state.loading;
    $('hbeStop').hidden = !(state.detail?.can_manage && ['running','queued'].includes(job?.status));
    $('hbeResume').hidden = !(state.detail?.can_manage && state.detail?.can_resume);
    $('hbeStop').disabled = $('hbeResume').disabled = state.busy || state.loading;
  }
  function runOptions() {
    const names = state.runs.map(r => {
      const when = Number.isFinite(r.submitted_at) ? new Date(r.submitted_at * 1000).toLocaleString(window.getLocale?.() || 'zh-CN') : '';
      return '<option value="' + esc(r.id) + '">' + esc([when,label('status',r.status),r.id.slice(0,8)].filter(Boolean).join(' · ')) + '</option>';
    });
    $('hbeRunSelect').innerHTML = names.length ? names.join('') : '<option>' + esc(t('empty_runs')) + '</option>';
    $('hbeRunSelect').value = state.run || '';
  }
  function render() {
    runOptions();
    const d = state.detail;
    $('hbeDetail').hidden = !d;
    buttons();
    if (!d) return;
    $('hbeStatus').textContent = label('status',d.job.status);
    const progress = d.progress || {};
    $('hbeProgress').textContent = [
      d.job.failure_code ? label('reason',d.job.failure_code) : '', Number.isFinite(progress.sim_time_s) ? t('through', {time:clock(progress.sim_time_s)}) : '',
      Number.isFinite(progress.horizon_s) ? t('horizon',{days:numeric(progress.horizon_s / 86400,1)}) : '',
    ].filter(Boolean).join(' · ');
    const model = d.model || {}, perf = d.performance || {}, checks = d.validation || {};
    const limits = d.limitation_codes ? d.limitation_codes.filter(code=>code !== 'synthetic_only').map(code=>label('limit',code)) : d.limitations || [];
    $('hbeEvidence').textContent = [t('synthetic_pending'), ...limits].join(' · ');
    $('hbeResident').innerHTML = (d.agents || []).map(id => '<option value="'+esc(id)+'">'+esc(id)+'</option>').join('');
    $('hbeResident').value = d.agent || '';
    logs('hbeActual', (d.episodes || []).map(e=>[
      clock(e.start_s) + ' – ' + clock(e.end_s), label('activity',e.activity),
      [label('outcome',e.status), e.location].filter(Boolean).join(' · '),
    ]));
    logs('hbeIntents', (d.intentions || []).map(i=>[
      clock(i.sim_time_s),label('activity',i.activity),[
        Number.isFinite(i.duration_s) ? t('planned',{minutes:numeric(i.duration_s / 60,1)}) : '',
        i.decision_mode ? label('mode',i.decision_mode) : '', label('outcome',i.outcome),
        Number.isFinite(i.actual_start_s) && Number.isFinite(i.actual_end_s)
          ? t('observed',{activity:label('activity',i.actual_activity),minutes:numeric((i.actual_end_s-i.actual_start_s)/60,1)}) : '',
        i.reason_code ? label('reason',i.reason_code) : '',
        ...(i.rejection_reasons || []).map(r=>t('rejected_for',{reason:label('reason',r)})),
      ].filter(Boolean).join(' · '),
    ]));
    $('hbePaging').innerHTML = '';
    if (state.page > 0 || d.has_more) {
      $('hbePaging').innerHTML = '<button type="button" data-page="-1" '+(state.page === 0 ? 'disabled' : '')+'>'+esc(t('previous'))+'</button>'+
        '<span>'+esc(t('page',{number:state.page+1}))+'</span>'+
        '<button type="button" data-page="1" '+(d.has_more ? '' : 'disabled')+'>'+esc(t('next'))+'</button>';
    }
    const needs = d.needs;
    pairList('hbeNeeds', needs ? Object.entries(needs).filter(([key,v]) =>
      ['hunger','fatigue','stress','social_need','valence','arousal','last_s'].includes(key) && Number.isFinite(v)
    ).map(([key,v]) => [label('need',key),key === 'last_s' ? clock(v) : numeric(v,3)]) : []);
    const routing = [];
    if (model.provider != null) routing.push([t('provider'),model.provider === 'none' ? t('offline') : model.provider]);
    if (model.network_requests != null) routing.push([t('requests'),numeric(model.network_requests)]);
    for (const [mode,count] of Object.entries(model.decision_modes || {})) routing.push([label('mode',mode),numeric(count)]);
    for (const [why,count] of Object.entries(model.fallback_reasons || {})) routing.push([t('fallback_reason',{reason:label('reason',why)}),numeric(count)]);
    pairList('hbeRouting',routing);
    const resource = [];
    if (Number.isFinite(perf.elapsed_s)) resource.push([t('elapsed'),t('seconds',{number:numeric(perf.elapsed_s,2)})]);
    if (Number.isFinite(perf.peak_rss_bytes)) resource.push([t('memory'),numeric(perf.peak_rss_bytes/1048576,1)+' MiB']);
    pairList('hbeResources',resource);
    const pass = flag => flag == null ? t('unavailable') : flag ? t('passed') : t('failed');
    const validation = [[t('hard'),pass(checks.valid)], [t('quality'),pass(checks.quality_passed)]];
    if (checks.violation_count != null) validation.push([t('violations'),numeric(checks.violation_count)]);
    if (checks.quality_failure_count != null) validation.push([t('quality_failures'),numeric(checks.quality_failure_count)]);
    pairList('hbeValidation',validation);
    const downloads = (d.downloads || []).map(key=>{
      const query = new URLSearchParams({id:d.job.id,artifact:key});
      const path = '/api/hbe/download?' + query;
      const href = window.GAWorldURL ? window.GAWorldURL.url(path) : path;
      return '<a href="' + esc(href) + '" download>' + esc(label('file',key)) + '</a>';
    });
    $('hbeDownloads').innerHTML = downloads.length ? downloads.join('') : empty(t('unavailable'));
  }
  async function api(path, options) {
    const res = await fetch(path,{cache:'no-store',...options});
    const data = await res.json();
    if (!res.ok) {
      const error = new Error(data.error || 'HTTP ' + res.status);
      error.status = res.status;
      throw error;
    }
    return data;
  }
  function schedule() {
    clearTimeout(state.poll);
    if (state.open && !state.busy && !document.hidden && state.runs.some(run=>active(run.status))) {
      state.poll = setTimeout(() => refresh(true),2500);
    }
  }
  async function refresh(list) {
    const version = ++state.version;
    state.request?.abort();
    const controller = new AbortController();
    state.request = controller;
    clearTimeout(state.poll);
    state.loading = true;
    buttons();
    message(state.detail ? '' : t('loading'));
    let selectionLost = false;
    try {
      if (list) {
        const data = await api('/api/hbe/runs',{signal:controller.signal});
        if (state.version !== version) return;
        state.canManage = data.can_manage === true;
        state.runs = data.runs || [];
        if (!state.runs.some(run=>run.id === state.run)) {
          selectionLost = Boolean(state.run);
          state.run = state.runs[0]?.id || null;
          state.agent = null;
          state.page = 0;
          state.detail = null;
        }
      }
      if (state.run) {
        const q = new URLSearchParams({id:state.run,page:String(state.page)});
        if (state.agent) q.set('agent',state.agent);
        let detail;
        try {
          detail = await api('/api/hbe/view?' + q, {signal:controller.signal});
        } catch (error) {
          // An old resident link can outlive an attempt's roster. Reopen the same owned attempt.
          if (state.version !== version || !state.agent || ![400,404].includes(error.status)) throw error;
          q.delete('agent');
          q.set('page','0');
          detail = await api('/api/hbe/view?' + q, {signal:controller.signal});
          selectionLost = true;
        }
        if (state.version !== version) return;
        state.detail = detail;
        state.agent = detail.agent || null;
        state.page = detail.page || 0;
      }
      state.sync();
      message(selectionLost ? t('selection_lost') : !state.run ? t('empty_runs') : '');
    } catch (error) {
      if (version !== state.version || error.name === 'AbortError') return;
      state.detail = null;
      message(t('error',{error:error.message}));
    } finally {
      if (version === state.version) {
        state.loading = false;
        render();
        schedule();
      }
    }
  }
  const example = {config:{
    simulation:{agents:6,days:2,seed:21}, llm:{provider:'none'}, decision:{enabled:true}, needs:{enabled:true},
    social:{enabled:true}, norms:{enabled:true}, learning:{enabled:true}, subsidy:{enabled:true},
  }};
  async function action(kind) {
    if (state.busy || !state.canManage) return;
    const id = state.run;
    const version = ++state.version;
    state.request?.abort();
    clearTimeout(state.poll);
    state.busy = true;
    buttons();
    message(t('working'));
    try {
      const result = await api('/api/hbe/'+kind,{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(kind === 'start' ? example : {id})});
      if (version !== state.version) return;
      if (result.id !== state.run) { state.agent = null; state.page = 0; }
      state.run = result.id || id;
      state.detail = null;
      state.sync();
      await refresh(true);
    } catch (error) {
      if (version === state.version) message(t('error',{error:error.message}));
    } finally {
      state.busy = false;
      if (state.open) { buttons(); schedule(); }
    }
  }
  function select(run,agent,page) {
    if (state.busy) return;
    Object.assign(state,{run,agent,page,detail:null});
    state.sync();
    render();
    refresh(false);
  }
  $('hbeRunSelect').addEventListener('change',e=>select(e.target.value,null,0));
  $('hbeResident').addEventListener('change',e=>select(state.run,e.target.value,0));
  $('hbePaging').addEventListener('click',e=>{
    const button = e.target.closest('button[data-page]');
    if (button && !button.disabled) select(state.run,state.agent,state.page+Number(button.dataset.page));
  });
  $('hbeRefresh').addEventListener('click',()=>refresh(true));
  for (const [id,command] of [['hbeStart','start'],['hbeStop','stop'],['hbeResume','resume']]) {
    $(id).addEventListener('click',()=>action(command));
  }
  document.addEventListener('locale-changed',()=>{ if (state.open) render(); });
  document.addEventListener('visibilitychange',()=>{
    if (document.hidden) clearTimeout(state.poll);
    else if (state.open && !state.busy) refresh(true);
  });
  function deactivate() {
    state.open = false;
    state.version++;
    state.request?.abort();
    clearTimeout(state.poll);
  }
  window.addEventListener('pagehide',deactivate);
  window.GAWorldHbeResults = {
    activate(sync) {
      if (state.open) return;
      state.open = true;
      state.sync = sync;
      state.detail = null;
      state.runs = [];
      state.canManage = false;
      render();
      return refresh(true);
    },
    deactivate,
    writeSelection(url) {
      for (const [key,value] of [['hbe_run',state.run],['hbe_agent',state.agent]]) {
        if (value) url.searchParams.set(key,value); else url.searchParams.delete(key);
      }
    },
  };
})();
