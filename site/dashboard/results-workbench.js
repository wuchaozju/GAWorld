/* One run, one time cursor, one resident focus. No simulation/model calls. */
(function () {
  'use strict';
  if (!document.body.hasAttribute('data-results-workbench')) return;
  const C = window.GAWorldResultsCore;
  const $ = id => document.getElementById(id);
  const esc = value => String(value == null ? '' : value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const t = (key, params) => params ? window.__f('results.' + key, params) : window.__('results.' + key);
  const metricLabel = key => window.__('an.metric_' + key, key);
  const initial = new URLSearchParams(location.search);
  let viewInteracted = false;
  let legacyRequested = false;
  const state = {
    runs:[], run:null, trace:null, index:0, resident:null, metrics:[], roster:[], events:[], times:[],
    pin:null, matches:[], available:[], plots:null, failed:false,
    view:['analysis','system','hbe'].includes(initial.get('view')) ? initial.get('view') : 'replay',
    request:0, timer:null, analyticsRun:null, series:new Map(), loading:false, initialApplied:false,
  };
  const map = new window.CityMapView($('mapCanvas'), {
    getSelectedAgentId:() => state.resident,
    onSelectAgent:id => selectResident(String(id)),
    showThoughts:true, legendCollapsed:true, readableReplay:true,
    onMapReady() {
      state.mapReady = true;
      renderPlaces(state.trace?.frames[state.index]);
    },
  });
  const indoor = window.IndoorView ? new window.IndoorView($('indoorView'), {getSelectedAgentId:() => state.resident}) : null;

  async function json(url, signal) {
    const response = await fetch(url, {cache:'no-store', signal});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }
  function frameLabel(frame, index) {
    if (!frame) return '—';
    const clock = frame.time === 'fast_forward' ? t('fast_forward') : frame.time || frame.time_str || '';
    return [frame.date || (frame.day != null ? t('day',{day:frame.day}) : ''), clock].filter(Boolean).join(' · ') || t('frame',{index:index+1});
  }
  function runName(run) {
    const parts = String(run.label || run.id).split('/').filter(Boolean);
    return parts.filter(part => !['cities','worlds','parallel_worlds','visualization'].includes(part)).join(' / ') || t('current_source');
  }
  function message(text) {
    $('legacyMessage').hidden = state.view === 'hbe' || !text;
    $('resultsMessage').hidden = !text;
    $('resultsMessage').textContent = text || '';
  }
  function syncUrl() {
    const url = new URL(location.href);
    const params = url.searchParams;
    params.set('view',state.view);
    if (state.view === 'hbe') {
      for (const name of ['run','frame','agent','recorded','pin','metrics']) params.delete(name);
      window.GAWorldHbeResults.writeSelection(url);
    } else {
      for (const name of ['hbe_run','hbe_agent']) params.delete(name);
      if (state.run && !state.trace) {
        params.set('run',state.run.id);
        for (const name of ['frame','agent','recorded','pin','metrics']) params.delete(name);
      } else if (state.run) {
        params.set('run',state.run.id);
        params.set('frame',String(state.index));
        for (const [key,value] of Object.entries({agent:state.resident, pin:state.pin, recorded:state.run.generated_at || null})) {
          if (value == null) params.delete(key); else params.set(key,String(value));
        }
        params.set('metrics',state.metrics.join(','));
      }
    }
    history.replaceState(null,'',url);
    // The console remembers this route, and ignores updates from hidden tabs.
    if (window.parent !== window) {
      window.parent.postMessage({type:'gaworld-results-view',query:params.toString()},location.origin);
    }
  }
  let noticeTimer;
  async function copyReplay() {
    stop();
    const params = new URLSearchParams(), current = new URLSearchParams(location.search);
    // Don't share unrelated query parameters (e.g. a map provider token).
    for (const name of ['view','run','frame','agent','recorded','pin','metrics']) {
      const value = current.get(name);
      if (value != null) params.set(name,value);
    }
    const path = window.GAWorldURL ? window.GAWorldURL.url('/console') : '/console';
    const url = new URL(path,location.origin);
    url.hash = 'analytics?' + params.toString();
    const status = $('linkStatus');
    clearTimeout(noticeTimer);
    try {
      await navigator.clipboard.writeText(url.href);
      status.textContent = t('copied');
      noticeTimer = setTimeout(()=>{ status.hidden = true; },2600);
    } catch {
      status.innerHTML = '<input readonly /> <button type="button">' + esc(t('close')) + '</button>';
      const field = status.querySelector('input');
      field.setAttribute('aria-label',t('copy_link'));
      field.value = url.href;
      status.querySelector('button').onclick = ()=>{ status.hidden = true; };
    }
    status.hidden = false;
    status.querySelector('input')?.select();
  }
  let streetAnimation = null;
  function cancelStreetAnimation() {
    if (streetAnimation !== null) window.cancelAnimationFrame(streetAnimation);
    streetAnimation = null;
  }
  function animateStreetTrips() {
    cancelStreetAnimation();
    const frames = state.trace && state.trace.frames;
    if (!state.timer || !frames || state.index >= frames.length - 1 || state.view !== 'replay') return;
    const frame = frames[state.index];
    const moving = a => a.travel && a.travel.street_path && a.travel.progress < 1 && a.travel.minutes > 0;
    if (!(frame.agents || []).some(moving)) return;
    const next = frames[state.index + 1];
    const duration = Number($('speedSelect').value);
    const history = frames.slice(Math.max(0, state.index - 96), state.index);
    const start = performance.now();
    let last = start;
    function animate(now) {
      if (now - last >= 60) {
        last = now;
        const fraction = (now - start) / duration;
        const agents = frame.agents.map(a => {
          if (!moving(a)) return a;
          const progress = window.GAStreet.progressAt(a.travel, frame, next, fraction);
          return {...a, travel:{...a.travel, progress}};
        });
        map.render([...history, {...frame, agents}]);
      }
      streetAnimation = window.requestAnimationFrame(animate);
    }
    streetAnimation = window.requestAnimationFrame(animate);
  }
  function stop() {
    const interpolated = streetAnimation !== null;
    cancelStreetAnimation();
    clearInterval(state.timer); state.timer = null;
    if (interpolated && state.trace?.frames.length) {
      map.render(state.trace.frames.slice(Math.max(0,state.index-96),state.index+1));
    }
    $('playBtn').textContent = t('play');
    $('playBtn').setAttribute('aria-pressed','false');
  }
  function seek(index) {
    const count = (state.trace && state.trace.frames || []).length;
    state.index = C.frameIndex(index,count);
    renderFrame(); syncUrl();
  }
  function play() {
    if (state.timer) return stop();
    const count = (state.trace && state.trace.frames || []).length;
    if (count < 2) return;
    if (state.index >= count-1) seek(0);
    $('playBtn').textContent = t('pause');
    $('playBtn').setAttribute('aria-pressed','true');
    state.timer = setInterval(() => {
      const next = C.advance(state.index,count);
      seek(next.index);
      if (next.done) stop();
    },Number($('speedSelect').value));
    animateStreetTrips();
  }
  function selectedSeries(metric, id) {
    const key = JSON.stringify([metric,id]);
    if (!state.series.has(key)) state.series.set(key,C.observations(state.trace,metric,id));
    return state.series.get(key);
  }
  function selectResident(id) {
    state.resident = state.roster.some(agent => agent.id === id) ? id : null;
    $('residentSelect').value = state.resident || '';
    $('residentDetail').scrollTop = 0;
    state.plots = null;
    if (window.GAWorldAnalytics) window.GAWorldAnalytics.focus(state.resident);
    renderFrame(); syncUrl();
  }
  function renderRuns() {
    const search = $('runSearch').value.trim().toLowerCase(), kind = $('runKind').value;
    $('runFilters').setAttribute('data-filtered',String(!!(search || kind)));
    const runs = state.runs.filter(run => (!kind || run.kind === kind) &&
      [runName(run),run.label,run.id,run.generated_at,run.last_updated].join(' ').toLowerCase().includes(search));
    $('runCount').textContent = t('run_count',{count:runs.length});
    const selected = state.run;
    // Filtering never replaces the recording being inspected.
    const outside = selected && !runs.some(run => run.id === selected.id);
    const options = outside ? [selected,...runs] : runs;
    $('anRunSelect').innerHTML = options.length ? options.map(run => {
      const date = (run.generated_at || '').replace('T',' ').slice(0,16);
      const source = t(run.kind === 'live' ? 'current_source' : run.kind === 'archive' ? 'archives' : 'scenarios');
      const label = [outside && run === selected ? t('outside_filter') : '',source,
        runName(run) === source ? '' : runName(run),date && date + (run.generated_at.endsWith('Z') ? ' UTC' : ''),
        t('frames',{count:run.frame_count || 0})].filter(Boolean).join(' · ');
      return `<option value="${esc(run.id)}">${esc(label)}</option>`;
    }).join('') : `<option value="">${esc(t('no_matching_runs'))}</option>`;
    if (selected) $('anRunSelect').value = selected.id;
    $('anRunSelect').title = $('anRunSelect').selectedOptions?.[0]?.textContent || '';
    $('anRunSelect').disabled = !runs.length;
  }
  function renderSummary() {
    const frames = state.trace?.frames || [];
    const run = state.run;
    $('runHealth').innerHTML = run ? `<strong>${esc(t(run.finished ? 'finished' : 'unfinished'))}</strong><span> · ${esc(t('storage_copies',{count:run.aliases.length}))}</span>` : '';
    if (!frames.length) { $('runSummary').textContent = ''; return; }
    const start = frameLabel(frames[0],0), end = frameLabel(frames.at(-1),frames.length-1);
    const range = start === end ? start : start + ' → ' + end;
    $('runSummary').innerHTML = [
      [t('recorded_range'),range], [t('recorded_residents'),state.roster.length],
      [t('recorded_frames'),frames.length], [t('event_total'),state.events.length],
    ].map(([label,value])=>`<span>${esc(label)} <strong>${esc(value)}</strong></span>`).join('');
  }
  function renderRoster() {
    $('residentSelect').innerHTML = `<option value="">${esc(t('population'))}</option>` + state.roster.map(agent=>`<option value="${esc(agent.id)}">${esc(agent.name)} · #${esc(agent.id)}</option>`).join('');
    $('residentSelect').value = state.resident || '';
    $('residentSelect').disabled = !state.roster.length;
  }
  function renderMetrics() {
    state.plots = null;
    const button = metric=>`<button type="button" data-result-metric="${esc(metric)}" aria-pressed="${state.metrics.includes(metric)}">${esc(metricLabel(metric))}</button>`;
    const remaining = state.available.filter(metric=>!state.metrics.includes(metric));
    $('metricPicker').innerHTML = state.metrics.map(button).join('') + (remaining.length ? `<details class="results-more-metrics"><summary>${esc(t('more_metrics'))}</summary><div>${remaining.map(button).join('')}</div></details>` : '');
  }
  function number(value) { return value == null ? '—' : value.toFixed(3); }
  function difference(delta) {
    if (delta == null) return '—';
    const rounded = Number(delta.toFixed(3));
    return (rounded > 0 ? '+' : '') + rounded.toFixed(3);
  }
  function metricRows() {
    return state.metrics.map(metric=>{
      const {values,counts} = selectedSeries(metric,state.resident);
      return {metric,counts,...C.compare(values,state.index,state.pin)};
    });
  }
  function renderReading(rows, agent, base) {
    const reading = $('frameReading');
    reading.hidden = !rows.length || (state.resident != null && !agent);
    if (reading.hidden) return;
    const sameFrame = base === state.index;
    const hasBase = base >= 0 && !sameFrame;
    const {note,items} = C.readings(rows,hasBase);
    const label = agent ? agent.name || '#' + agent.agent_id : t('mean');
    const context = sameFrame ? t('at_pin') : base < 0 ? t('at_start') :
      t(state.pin == null ? 'vs_previous' : 'vs_pin');
    const summary = note ? t(note) : items.map(({metric,value,delta})=>t(
      !hasBase ? 'read_value' : delta > 0 ? 'higher' : 'lower',
      {metric:metricLabel(metric),value:number(hasBase ? Math.abs(delta) : value)}
    )).join(t('join'));
    reading.innerHTML = `<strong>${esc(label)}</strong><span>${esc(context)}</span><b>${esc(summary)}</b>`;
  }
  function stateTable(rows,base) {
    if (!rows.length) return '<p>'+esc(t('pick_metrics'))+'</p>';
    const population = state.resident == null;
    const comparing = base >= 0 && base !== state.index;
    const header = ['metric_name',...(comparing ? [state.pin == null ? 'before' : 'pinned'] : []),'now',...(comparing ? ['delta'] : [])];
    const cell = (value,count,current)=>`<td>${current ? '<strong>'+number(value)+'</strong>' : number(value)}${population ?
      '<small>'+esc(t('observed',{count}))+'</small>' : ''}</td>`;
    const body = rows.map(({metric,value,reference,delta,counts})=>{
      const change = difference(delta);
      const direction = change.startsWith('+') ? 'up' : change.startsWith('-') ? 'down' : 'flat';
      return `<tr><th scope="row">${esc(metricLabel(metric))}</th>${comparing ? cell(reference,counts[base],false) : ''}
        ${cell(value,counts[state.index],true)}${comparing ? '<td><em data-direction="'+direction+'">'+change+'</em></td>' : ''}</tr>`;
    }).join('');
    const missing = rows.some(row=>row.value == null || (comparing && row.reference == null));
    const rounded = comparing && rows.some(({value,reference,delta})=>
      delta != null && difference(Number(number(value))-Number(number(reference))) !== difference(delta));
    return `<table class="results-state-grid"><thead><tr>${header.map(key=>'<th scope="col">'+esc(t(key))+'</th>').join('')}</tr></thead>
      <tbody>${body}</tbody></table>` + (population ? '<p class="results-muted">'+esc(t('mean_note'))+'</p>' : '') +
      (missing ? '<p class="results-muted">'+esc(t('missing_note'))+'</p>' : '') +
      (rounded ? '<p class="results-muted">'+esc(t('rounding'))+'</p>' : '');
  }
  function detailText(value) {
    // Preserve the recorded wording and order. Separate labelled plan steps
    // into lines, leaving free prose and unlabelled clauses intact.
    return String(value).split(/(?:[；;]\s*|\n+)(?=[\p{L} ]{1,12}[：:](?!\/))/u).map(part=>{
      const match = /^([\p{L} ]{1,12})[：:](?!\/)\s*(.*)$/su.exec(part);
      return match ? '<p><b>'+esc(match[1])+'</b> '+esc(match[2])+'</p>' : '<p>'+esc(part)+'</p>';
    }).join('');
  }
  function renderDetail(frame) {
    const agents = frame?.agents || [];
    const detail = $('residentDetail');
    const base = state.pin ?? (state.index - 1);
    const pinned = state.pin != null;
    const baseTime = frameLabel(state.trace?.frames[base],base);
    $('comparisonLabel').textContent = pinned ? t('versus',{time:baseTime}) :
      t(state.index > 0 ? 'vs_previous' : 'first_observation');
    $('pinFrame').textContent = t(pinned ? 'unpin' : 'pin');
    $('pinFrame').setAttribute('aria-pressed',String(pinned));
    $('pinFrame').disabled = !(state.trace?.frames.length > 1);
    $('residentCount').textContent = t('people',{count:agents.length});
    const sections = state.run?.sections || {};
    $('analyzeResident').hidden = state.resident == null || !(sections['state-history'] || sections.economy);
    $('frameReading').hidden = true;
    if (!frame) { detail.textContent = t(state.loading ? 'loading' : 'no_frames'); return; }
    const agent = C.resident(state.trace,state.index,state.resident);
    if (state.resident != null && !agent) { detail.textContent = t('resident_missing'); return; }
    const rows = metricRows();
    renderReading(rows,agent,base);
    const grid = stateTable(rows,base);
    if (state.resident == null) {
      const rows = agents.map(person=>`<button type="button" data-follow="${esc(person.agent_id)}">
        <b>${esc(person.name || person.agent_id)}</b>
        <span>${esc(person.activity || person.scheduled_activity || person.resolved_location || person.location || '—')}</span> ›</button>`).join('');
      detail.innerHTML = `<span class="sr-only">${esc(t('mean'))}</span>${grid}
        <div class="results-activities">${rows}</div>`;
      return;
    }
    const fields = [
      ['location',agent.resolved_location || agent.location], ['activity',agent.activity || agent.scheduled_activity],
      ['action',agent.action], ['outcome',agent.outcome], ['change_reason',agent.change_reason],
    ];
    const thoughts = [['perception',agent.perception],['plan',agent.plan],['reflection',agent.reflection]];
    const disclosure = new Map([...detail.querySelectorAll('details')].map(el=>[el.dataset.field,el.open]));
    detail.innerHTML = '<dl>' + fields.slice(0,2).filter(([,value])=>value)
      .map(([label,value])=>`<dt>${esc(t(label))}</dt><dd>${esc(value)}</dd>`).join('') + '</dl>' + grid +
      [...fields.slice(2),...thoughts].filter(([,value])=>value).map(([label,value])=>{
        const open = disclosure.get(label) ?? (label === 'action' || label === 'plan');
        return `<details data-field="${label}"${open ? ' open' : ''}><summary>${esc(t(label))}</summary>${detailText(value)}</details>`;
      }).join('');
  }
  // Only move cursors during playback. Replacing the charts every frame is
  // expensive on long traces and takes keyboard focus away from the slider.
  function buildCharts(frames) {
    const focus = state.roster.find(agent => agent.id === state.resident);
    const subject = focus ? focus.name : t('mean');
    const legend = $('chartLegend');
    legend.hidden = false;
    legend.innerHTML = `<span class="legend-subject">${esc(subject)}</span>
      ${focus ? '<span class="legend-mean">'+esc(t('mean'))+'</span>' : ''}
      ${state.pin == null ? '' : '<span class="legend-pin">'+esc(t('versus',{time:frameLabel(frames[state.pin],state.pin)}))+'</span>'}
      <span class="legend-axis">${esc(t(state.byTime ? 'time_axis' : 'frame_axis'))} · ${esc(t('gaps'))}</span>`;
    const denominator = state.times.at(-1) || 1;
    const x = i => state.times[i] / denominator * 100;
    const plots = [];
    $('signalCharts').innerHTML = state.metrics.map(metric => {
      const {values} = selectedSeries(metric,state.resident);
      const mean = selectedSeries(metric,null);
      let low = 0, high = 1;
      for (const points of [values,mean.values]) for (const v of points) {
        if (v != null) { low = Math.min(low,v); high = Math.max(high,v); }
      }
      low = Math.floor(low*10)/10;
      high = Math.ceil(high*10)/10;
      const y = value => 100 - (value-low) / (high-low) * 100;
      function path(points) {
        return points.map((value,i)=>{
          if (value == null) return '';
          const isolated = points[i-1] == null && points[i+1] == null;
          return `${points[i-1] == null ? 'M' : 'L'}${x(i).toFixed(3)},${y(value).toFixed(2)}${isolated ? 'h0.1' : ''}`;
        }).join(' ');
      }
      const label = metricLabel(metric);
      plots.push({x,y,values,mean,subject,focus});
      const axis = [high,(low+high)/2,low].map(n=>'<span>'+Number(n.toFixed(2))+'</span>').join('');
      const stamp = i=>state.byTime ? frameLabel(frames[i],i) : t('frame',{index:i+1});
      return `<article class="results-chart"><header><span>${esc(label)}</span><strong></strong></header>
        <div class="plot-scale"><div class="plot-ticks" aria-hidden="true">${axis}</div>
        <div class="plot-area">
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" tabindex="0" role="slider" aria-label="${esc(t('chart_seek',{metric:label}))}" aria-valuemin="1" aria-valuemax="${frames.length}" data-result-chart="${esc(metric)}">
          <path d="M0 0H100M0 50H100M0 100H100" class="plot-grid" />
          ${focus ? `<path d="${path(mean.values)}" class="plot-line plot-reference"/>` : ''}
          <path d="${path(values)}" class="plot-line"/>
          ${state.pin == null ? '' : `<line x1="${x(state.pin)}" y1="0" x2="${x(state.pin)}" y2="100" class="plot-pin"/>`}
          <line y1="0" y2="100" class="plot-cursor"/>
        </svg><i class="plot-point"></i><i class="plot-probe" hidden></i>
        </div></div>
        <footer><span>${esc(stamp(0))}</span>${frames.length > 1 ? '<span>'+esc(stamp(frames.length-1))+'</span>' : ''}</footer>
        <div class="plot-mean"></div><div class="plot-tip" hidden aria-hidden="true"></div></article>`;
    }).join('');
    $('signalCharts').querySelectorAll('article').forEach((el,i)=>{
      const plot = plots[i];
      Object.assign(plot,{label:el.querySelector('strong'),svg:el.querySelector('svg'),
        cursor:el.querySelector('.plot-cursor'),point:el.querySelector('.plot-point'),
        average:el.querySelector('.plot-mean'),tip:el.querySelector('.plot-tip'),probe:el.querySelector('.plot-probe')});
      const frameAt = event=>{
        const rect = plot.svg.getBoundingClientRect();
        return C.nearestIndex(state.times,(event.clientX-rect.left)/rect.width);
      };
      plot.svg.addEventListener('click',event=>{ stop(); seek(frameAt(event)); });
      plot.svg.addEventListener('pointermove',event=>{
        if (event.pointerType === 'touch' || state.timer) return;
        const index = frameAt(event);
        plot.probe.hidden = plot.tip.hidden = false;
        plot.probe.style.left = x(index)+'%';
        plot.tip.style.left = x(index) > 50 ? '8px' : 'auto';
        plot.tip.style.right = x(index) > 50 ? 'auto' : '8px';
        plot.tip.textContent = [frameLabel(frames[index],index),
          focus && subject+'  '+number(plot.values[index]),meanLabel(plot.mean,index)].filter(Boolean).join('\n');
      });
      plot.svg.addEventListener('pointerleave',()=>{ plot.tip.hidden = plot.probe.hidden = true; });
    });
    return plots;
  }
  function meanLabel(mean,index) {
    return t('mean')+' '+number(mean.values[index])+' · '+t('observed',{count:mean.counts[index]});
  }
  function renderCharts() {
    const frames = state.trace?.frames || [];
    if (!state.metrics.length || !frames.length) {
      $('chartLegend').hidden = true;
      $('signalScope').textContent = '';
      $('signalCharts').innerHTML = `<p class="results-empty">${esc(t(frames.length ? 'pick_metrics' : 'no_frames'))}</p>`;
      return;
    }
    state.plots ??= buildCharts(frames);
    const time = frameLabel(frames[state.index],state.index);
    $('signalScope').textContent = t('current_at',{time});
    for (const {x,y,values,mean,focus,svg,label,cursor,point,average,tip,probe} of state.plots) {
      const value = values[state.index], cx = x(state.index);
      tip.hidden = probe.hidden = true;
      label.textContent = number(value);
      average.textContent = focus ? meanLabel(mean,state.index) : t('observed',{count:mean.counts[state.index]});
      svg.setAttribute('aria-valuenow',state.index+1);
      svg.setAttribute('aria-valuetext',time + ' · ' + number(value)+' · '+average.textContent);
      cursor.setAttribute('x1',cx); cursor.setAttribute('x2',cx);
      point.hidden = value == null;
      if (value != null) { point.style.left = cx+'%'; point.style.top = y(value)+'%'; }
    }
  }
  const eventTypeLabel = type => window.__('results.type_' + type,type);
  function renderEventTypes(selected) {
    const types = [...new Set(state.events.map(event=>event.type).filter(Boolean))].sort();
    $('eventType').innerHTML = `<option value="">${esc(t('all_events'))}</option>` +
      types.map(type=>`<option value="${esc(type)}">${esc(eventTypeLabel(type))}</option>`).join('');
    $('eventType').value = types.includes(selected) ? selected : '';
  }
  function renderEvents() {
    const query = $('eventSearch').value, type = $('eventType').value;
    const events = state.matches = C.filterEvents(state.events,query,type);
    const filtered = !!(query.trim() || type);
    $('clearEvents').hidden = !filtered;
    $('eventCount').textContent = t('event_count',{count:events.length});
    $('openEvents').textContent = t('event_short') + (filtered ? ' · ' + events.length : '');
    const frames = state.trace?.frames || [];
    const at = index => frameLabel(frames[index],index);
    $('eventList').innerHTML = events.length ? events.map(event=>{
      const start = frames[event.index], end = frames[event.endIndex];
      const sameDay = start.date ? start.date === end.date : start.day != null && start.day === end.day;
      const clock = end.time || end.time_str;
      const finish = sameDay && clock && clock !== 'fast_forward' ? clock : at(event.endIndex);
      const time = at(event.index) + (event.endIndex > event.index ? ' → ' + finish : '');
      const meta = [event.type && eventTypeLabel(event.type),
        Number.isFinite(event.severity) ? t('severity',{value:event.severity}) : ''].filter(Boolean);
      const description = String(event.description || '');
      const name = event.isPolicy && event.name === 'policy' ? eventTypeLabel('policy') : event.name;
      const text = description !== name && !description.startsWith(name+'（') ? description : '';
      return `<button type="button" data-event-frame="${event.index}" data-event-end="${event.endIndex}" title="${esc(t('jump_event'))}">
        <span><time>${esc(time)}</time><small>${esc(meta.join(' · '))}</small></span>
        <span><strong>${esc(name)}</strong><b class="event-active">${esc(t('event_active'))}</b>${text ? `<small>${esc(text)}</small>` : ''}</span>
        <span aria-hidden="true">↗</span></button>`;
    }).join('') : `<p class="results-empty">${esc(t(state.events.length ? 'no_events' : 'no_recorded_events'))}</p>`;
    const groups = new Map();
    for (const event of events) {
      if (!groups.has(event.index)) groups.set(event.index,[]);
      groups.get(event.index).push(event.name);
    }
    const marks = [...groups].map(([index,names])=>{
      const percent = index / Math.max(1,frames.length-1) * 100;
      return `<i data-mark="${index}" style="left:${percent}%" title="${esc(at(index)+' · '+names.join(' / '))}"></i>`;
    });
    $('eventMarks').innerHTML = marks.join('');
    updateEvents();
  }
  function updateEvents() {
    const {previous,next} = C.eventSteps(state.matches,state.index);
    $('prevEvent').disabled = previous == null;
    $('nextEvent').disabled = next == null;
    const active = state.matches.filter(e=>e.index <= state.index && e.endIndex >= state.index);
    const first = active.find(e=>e.index === state.index) || active[0];
    const caption = $('sceneCaption');
    caption.disabled = !active.length;
    const frame = state.trace?.frames[state.index];
    caption.textContent = active.length ? t('current_events',{count:active.length})+' · '+(first.isPolicy && first.name === 'policy' ? eventTypeLabel('policy') : first.name) :
      frame ? t($('clearEvents').hidden ? 'none_now' : 'none_matched_now') : t(state.loading ? 'loading' : 'no_frames');
    caption.title = active.map(event=>event.name).join('\n');
    const list = $('eventList');
    let anchor;
    list.querySelectorAll('[data-event-frame]').forEach(button=>{
      const current = state.index >= Number(button.dataset.eventFrame) && state.index <= Number(button.dataset.eventEnd);
      if (button.dataset.current !== String(current)) button.dataset.current = String(current);
      if (current && !anchor) anchor = button;
    });
    // Follow the cursor within the list, without moving the whole page or
    // interrupting a reader who's browsing the other records.
    if (anchor && list.clientHeight && !list.matches(':hover, :focus-within')) {
      const top = anchor.offsetTop;
      if (top < list.scrollTop || top + anchor.offsetHeight > list.scrollTop + list.clientHeight) {
        list.scrollTop = top - 4;
      }
    }
  }
  function showEvents() {
    stop();
    const active = $('eventList').querySelector(`[data-event-frame="${state.index}"]`) ||
      $('eventList').querySelector('[data-current="true"]');
    const target = active || $('eventSearch');
    target.focus({preventScroll:true});
    target.scrollIntoView({block:'center'});
  }
  function stepEvent(direction) {
    const index = C.eventSteps(state.matches,state.index)[direction];
    if (index == null) return;
    stop(); seek(index);
    const list = $('eventList');
    const active = list.querySelector(`[data-event-frame="${index}"]`);
    if (active) list.scrollTop += active.getBoundingClientRect().top - list.getBoundingClientRect().top;
  }
  function renderPlaces(frame) {
    // Keep the inspector usable when the map library or coordinates are unavailable.
    const fallback = $('placeFallback');
    fallback.hidden = !frame || (state.hasCoordinates && state.mapReady);
    if (fallback.hidden) {
      if (fallback.textContent) fallback.textContent = '';
      return;
    }
    const heading = t(state.hasCoordinates ? 'map_waiting' : 'no_coordinates');
    const rows = (frame.agents || []).map(person=>{
      const place = person.resolved_location || person.location || '—';
      const destination = person.target_location;
      const trip = person.travel?.status;
      const route = destination && destination !== place && ['in_transit','departed'].includes(trip)
        ? place + ' → ' + destination : place;
      return `<button type="button" data-follow="${esc(person.agent_id)}"><b>${esc(person.name || person.agent_id)}</b>
        <span>${esc(route)}</span><small>${esc(person.activity || person.scheduled_activity || '')}</small></button>`;
    }).join('');
    fallback.innerHTML = `<p>${esc(heading)}</p>${rows}`;
  }
  function renderBlank() {
    const empty = !state.trace?.frames.length;
    $('anExport').hidden = state.loading || state.failed;
    $('resultsReplay').setAttribute('data-empty',String(empty));
    $('resultsTransport').hidden = state.view !== 'replay' || empty;
    if (!empty) return;
    $('blankTitle').textContent = state.loading ? t('loading') : state.failed ? t('blank_error') : t(state.run ? 'no_frames' : 'no_runs');
    $('latestRecording').hidden = state.loading || !state.runs.some(run=>run !== state.run && run.frame_count > 0);
    $('emptyAnalysis').hidden = state.loading || !state.trace;
  }
  function renderFrame() {
    renderBlank();
    const frames = state.trace && state.trace.frames || [], frame = frames[state.index];
    $('frameStamp').textContent = frameLabel(frame,state.index);
    $('timeLabel').textContent = frameLabel(frame,state.index);
    $('timeline').max = String(Math.max(0,frames.length-1)); $('timeline').value = String(state.index);
    $('timeline').setAttribute('aria-valuetext',frameLabel(frame,state.index));
    $('framePosition').textContent = frames.length ? `${state.index+1} / ${frames.length}` : '0 / 0';
    $('timeJump').value = String(state.index);
    for (const id of ['timeline','timeJump','playBtn','firstFrame','previousFrame','nextFrame','lastFrame','speedSelect']) $(id).disabled = !frames.length || (id === 'playBtn' && frames.length < 2);
    $('copyReplay').disabled = !frames.length;
    $('openEvents').disabled = !frames.length;
    $('firstFrame').disabled = $('previousFrame').disabled = state.index === 0;
    $('lastFrame').disabled = $('nextFrame').disabled = state.index >= frames.length-1;
    $('timeline').style?.setProperty('--progress', (100 * state.index / Math.max(1,frames.length-1))+'%');
    $('frameContext').textContent = frame && frame.env_context || t('no_context');
    if (frame) map.render(frames.slice(Math.max(0,state.index-96),state.index+1));
    else map.renderEmpty(t(state.loading ? 'loading' : 'no_frames'));
    animateStreetTrips();
    if (indoor) indoor.render(frame);
    renderPlaces(frame); renderDetail(frame); renderCharts();
    updateEvents();
  }
  async function ensureAnalytics() {
    return loadAnalytics(false);
  }
  let analyticsPending = null, analyticsTarget = null;
  function loadAnalytics(forExport) {
    if (!state.run || state.loading || state.failed || state.view === 'hbe' || (!forExport && state.view === 'replay')) return Promise.resolve(false);
    if (state.analyticsRun === state.run.id) return Promise.resolve(true);
    const runId = state.run.id;
    if (analyticsPending && analyticsTarget === runId) return analyticsPending;
    analyticsTarget = runId;
    const pending = window.GAWorldAnalytics.loadRun(runId,state.resident,state.roster,state.run.generated_at).then(ok=>{
      if (ok && analyticsPending === pending && state.run?.id === runId) {
        state.analyticsRun = runId;
        window.GAWorldAnalytics.focus(state.resident);
      }
      return ok;
    }).finally(()=>{ if (analyticsPending === pending) { analyticsPending = null; analyticsTarget = null; } });
    analyticsPending = pending;
    return pending;
  }
  function setView(view) {
    if (!['replay','analysis','system','hbe'].includes(view)) view = 'replay';
    if (view === 'system' && $('systemTab').hidden) view = 'replay';
    const leftHbe = state.view === 'hbe' && view !== 'hbe';
    state.view = view;
    if (view !== 'replay') stop();
    document.querySelectorAll('[data-results-view]').forEach(button => {
      const on = button.dataset.resultsView === view;
      button.setAttribute('aria-selected',String(on)); button.tabIndex = on ? 0 : -1;
    });
    document.querySelectorAll('[data-results-pane]').forEach(pane => pane.hidden = pane.dataset.resultsPane !== view);
    $('resultsTransport').hidden = view !== 'replay' || !state.trace?.frames.length;
    if (view === 'replay') { window.dispatchEvent(new Event('resize')); if (map.map) map.map.resize(); }
    for (const id of ['legacyHeaderActions','legacyRunbar']) $(id).hidden = view === 'hbe';
    $('legacyMessage').hidden = view === 'hbe' || $('resultsMessage').hidden;
    $('copyReplay').hidden = view !== 'replay';
    if (view === 'hbe') window.GAWorldHbeResults.activate(syncUrl);
    else {
      if (leftHbe) window.GAWorldHbeResults.deactivate();
      if (leftHbe && !legacyRequested) refresh(false);
      ensureAnalytics();
    }
    syncUrl();
  }
  let traceRequest;
  async function loadRun(run, preserve) {
    const request = ++state.request;
    if (traceRequest) traceRequest.abort();
    traceRequest = new AbortController();
    const oldIndex = state.index, oldResident = state.resident, oldMetrics = state.metrics;
    const oldPin = state.pin, eventType = preserve ? $('eventType').value : '';
    if (!preserve) $('eventSearch').value = '';
    state.pin = null; state.available = []; state.failed = false;
    stop(); state.loading = true; state.run = run; state.trace = null; state.index = 0; state.resident = null;
    state.metrics = []; state.roster = []; state.events = []; state.times = []; state.series.clear(); state.analyticsRun = null;
    analyticsPending = null; analyticsTarget = null;
    $('anExport').open = false;
    window.GAWorldAnalytics.clear();
    map.setTrace(null); if (indoor) indoor.setTrace(null);
    if (run && state.initialApplied) syncUrl();
    message(''); renderRuns(); renderSummary(); renderRoster(); renderMetrics(); renderEventTypes(); renderEvents(); renderFrame();
    $('timeJump').innerHTML = '';
    if (!run) { state.loading = false; renderFrame();
      // Even with nothing selectable, the overview KPIs describe the current
      // world — render them instead of leaving the pane skeleton forever.
      if (window.GAWorldAnalytics && window.GAWorldAnalytics.load) window.GAWorldAnalytics.load();
      return; }
    try {
      const trace = await json(run.trace_url,traceRequest.signal);
      if (request !== state.request) return;
      if (!trace || !Array.isArray(trace.frames) || (run.generated_at && trace.meta?.generated_at &&
        run.generated_at !== trace.meta.generated_at)) throw new Error(t('invalid_trace'));
      state.trace = trace; state.loading = false;
      state.roster = C.roster(trace); state.events = C.events(trace); const axis = C.frameAxis(trace);
      state.times = axis.times; state.byTime = axis.byTime;
      const available = state.available = C.metrics(trace);
      const restore = !state.initialApplied;
      const defaults = ['emotion','stress','energy','econ_security'];
      const wanted = preserve ? oldMetrics : restore && initial.has('metrics') ? initial.get('metrics').split(',') : defaults;
      state.metrics = [...new Set(wanted.filter(metric=>available.includes(metric)))];
      if (!state.metrics.length && wanted.join(',')) state.metrics = available.slice(0,4);
      const pin = preserve ? oldPin : restore ? initial.get('pin') : null;
      if (pin != null && pin !== '' && Number.isInteger(+pin) && +pin >= 0 && +pin < trace.frames.length) state.pin = +pin;
      const target = preserve ? oldResident : restore ? initial.get('agent') : null;
      state.resident = state.roster.some(agent=>agent.id === target) ? target : null;
      state.hasCoordinates = !!trace.map?.nodes?.some(node=>Number.isFinite(node.lng) && Number.isFinite(node.lat));
      renderBlank();
      map.map?.resize();
      map.avatarBase = run.avatar_base; map.setTrace(trace);
      if (indoor) { indoor.avatarBase = run.avatar_base; indoor.setTrace(trace); }
      $('timeJump').innerHTML = trace.frames.map((frame,index)=>`<option value="${index}">${esc(frameLabel(frame,index))}</option>`).join('');
      renderSummary(); renderRoster(); renderMetrics(); renderEventTypes(eventType); renderEvents();
      seek(preserve ? oldIndex : state.initialApplied ? 0 : Number(initial.get('frame')) || 0);
      state.initialApplied = true;
      if (!trace.frames.length && state.view !== 'replay') message(t('no_frames'));
      ensureAnalytics();
    } catch (error) {
      if (request !== state.request || error.name === 'AbortError') return;
      state.failed = true; state.loading = false; state.trace = null;
      message(t('load_failed',{error:error.message})); renderFrame(); syncUrl();
    }
  }
  async function refresh(preserve) {
    if (state.view === 'hbe') return;
    legacyRequested = true;
    const refreshButton = $('anRefreshBtn'); refreshButton.disabled = true;
    try {
      const [replay,analytics] = await Promise.allSettled([json('/api/replay/runs'),json('/api/analytics/runs')]);
      if (replay.status === 'rejected') throw replay.reason;
      state.runs = C.mergeRuns(replay.value.runs,analytics.status === 'fulfilled' ? analytics.value.runs : []);
      const wanted = state.run ? state.run.id : initial.get('run');
      const generated = state.run ? state.run.generated_at : initial.get('recorded');
      const match = wanted && C.recording(state.runs,wanted,generated);
      const unavailable = wanted && !match;
      if (unavailable) state.initialApplied = true;
      const run = match || C.newestRun(state.runs);
      await loadRun(run,preserve && !!match);
      if (unavailable && state.run === run && run && state.trace) message(t('run_unavailable'));
    } catch (error) { message(t('load_failed',{error:error.message})); renderBlank(); }
    finally { refreshButton.disabled = false; }
  }

  function showFrame(index) {
    stop(); seek(index);
    $('frameStamp').scrollIntoView({block:'start'});
    $('playBtn').focus({preventScroll:true});
  }
  window.GAWorldReplay = {
    canLocate: item => C.matchesFrame(state.trace,item),
    locate(item) {
      if (!C.matchesFrame(state.trace,item)) return;
      viewInteracted = true;
      setView('replay');
      $('eventType').value = ''; $('eventSearch').value = '';
      renderEvents();
      showFrame(item.index);
    },
  };
  if (window.ResizeObserver && map.host) {
    new ResizeObserver(()=>{
      if (map.host.clientWidth) map.map?.resize();
    }).observe(map.host);
  }
  $('latestRecording').addEventListener('click',()=>{
    const run = C.newestRun(state.runs.filter(item=>item !== state.run && item.frame_count > 0));
    if (run) { state.initialApplied = true; loadRun(run,false); }
  });
  $('emptyAnalysis').addEventListener('click',()=>{ viewInteracted = true; setView('analysis'); $('analysisTab').focus(); });
  $('copyReplay').addEventListener('click',copyReplay);
  $('runFilters').addEventListener('click',event=>{
    const button = event.currentTarget;
    button.setAttribute('aria-expanded',String(button.getAttribute('aria-expanded') !== 'true'));
  });
  $('pinFrame').addEventListener('click',()=>{
    stop(); state.pin = state.pin == null ? state.index : null;
    state.plots = null;
    renderFrame(); syncUrl();
  });
  for (const id of ['residentDetail','placeFallback']) $(id).addEventListener('click',event=>{
    const button = event.target.closest('[data-follow]');
    if (button) { selectResident(button.dataset.follow); $('residentSelect').focus({preventScroll:true}); }
  });
  $('analyzeResident').addEventListener('click',async()=>{
    const request = state.request;
    viewInteracted = true;
    setView('analysis');
    $('analysisTab').focus();
    if (await ensureAnalytics() && request === state.request && state.view === 'analysis') {
      window.GAWorldAnalytics.focus(state.resident);
      window.GAWorldAnalytics.selectTopic('history');
    }
  });
  $('anRunSelect').addEventListener('change',event=>{
    state.initialApplied = true;
    loadRun(C.findRun(state.runs,event.target.value),false);
  });
  $('runSearch').addEventListener('input',renderRuns); $('runKind').addEventListener('change',renderRuns);
  $('anRefreshBtn').addEventListener('click',()=>refresh(true));
  $('residentSelect').addEventListener('change',event=>selectResident(event.target.value));
  $('metricPicker').addEventListener('click',event=>{
    const button = event.target.closest('[data-result-metric]'); if (!button) return;
    const metric = button.dataset.resultMetric;
    state.metrics = state.metrics.includes(metric) ? state.metrics.filter(value=>value !== metric) : [...state.metrics,metric];
    renderMetrics(); renderFrame(); syncUrl();
  });
  $('signalCharts').addEventListener('keydown',event=>{
    const chart = event.target.closest('[data-result-chart]'); if (!chart) return;
    const jump = {ArrowLeft:state.index-1,ArrowRight:state.index+1,Home:0,End:(state.trace.frames || []).length-1}[event.key];
    if (jump == null) return;
    event.preventDefault(); stop(); seek(jump);
  });
  $('prevEvent').addEventListener('click',()=>stepEvent('previous'));
  $('nextEvent').addEventListener('click',()=>stepEvent('next'));
  $('openEvents').addEventListener('click',showEvents);
  $('sceneCaption').addEventListener('click',showEvents);
  $('eventMarks').addEventListener('click',event=>{
    if (event.target.dataset.mark != null) { stop(); seek(event.target.dataset.mark); }
  });
  $('eventType').addEventListener('change',renderEvents);
  $('clearEvents').addEventListener('click',()=>{
    $('eventType').value = ''; $('eventSearch').value = ''; renderEvents(); $('eventSearch').focus();
  });
  $('eventSearch').addEventListener('input',renderEvents);
  $('eventList').addEventListener('click',event=>{
    const button = event.target.closest('[data-event-frame]');
    if (button) showFrame(button.dataset.eventFrame);
  });
  $('playBtn').addEventListener('click',play);
  $('timeline').addEventListener('input',event=>{ stop(); seek(event.target.value); });
  $('timeJump').addEventListener('change',event=>{ stop(); seek(event.target.value); });
  for (const [id,index] of [['firstFrame',()=>0],['previousFrame',()=>state.index-1],['nextFrame',()=>state.index+1],['lastFrame',()=>state.trace.frames.length-1]]) {
    $(id).addEventListener('click',()=>{ stop(); seek(index()); });
  }
  $('speedSelect').addEventListener('change',()=>{ if (state.timer) { stop(); play(); } });
  $('thoughtsToggle').addEventListener('change',event=>{ map.showThoughts = event.target.checked; map.rerender(); });
  document.querySelectorAll('[data-results-view]').forEach(button=>button.addEventListener('click',()=>{ viewInteracted = true; setView(button.dataset.resultsView); }));
  document.querySelector('.results-tabs').addEventListener('keydown',event=>{
    if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
    const buttons = [...document.querySelectorAll('[data-results-view]')].filter(button=>!button.hidden);
    const index = buttons.indexOf(event.target); if (index < 0) return;
    event.preventDefault();
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length-1 : (index+(event.key === 'ArrowRight' ? 1 : -1)+buttons.length)%buttons.length;
    viewInteracted = true; buttons[next].focus(); setView(buttons[next].dataset.resultsView);
  });
  $('anExport').addEventListener('toggle',()=>{ if ($('anExport').open) loadAnalytics(true); });
  document.addEventListener('locale-changed',()=>{
    renderRuns(); renderSummary(); renderRoster(); renderMetrics(); renderEventTypes($('eventType').value); renderEvents(); renderFrame();
    $('playBtn').textContent = t(state.timer ? 'pause' : 'play');
    $('timeJump').innerHTML = (state.trace && state.trace.frames || []).map((frame,index)=>`<option value="${index}">${esc(frameLabel(frame,index))}</option>`).join('');
    $('timeJump').value = String(state.index);
  });
  document.addEventListener('keydown',event=>{
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey ||
        state.view !== 'replay' || !state.trace?.frames.length ||
        event.target.closest('button,input,select,summary,a,textarea,[contenteditable],[role="button"],[role="slider"],.cmv-host')) return;
    if (!['ArrowLeft','ArrowRight',' '].includes(event.key)) return;
    event.preventDefault();
    if (event.key === ' ') { if (!event.repeat) play(); }
    else { stop(); seek(state.index + (event.key === 'ArrowLeft' ? -1 : 1)); }
  });
  window.addEventListener('message',event=>{
    if (event.origin === location.origin && event.source === window.parent && event.data?.type === 'gaworld-results-hidden') stop();
  });
  document.addEventListener('visibilitychange',()=>{ if (document.hidden) stop(); });
  window.addEventListener('pagehide',stop);
  json('/api/auth/me').then(account=>{
    $('systemTab').hidden = !(account.mode === 'single' || (account.user && account.user.role === 'admin'));
    if (!viewInteracted && initial.get('view') === 'system') setView('system');
  }).catch(()=>{});
  setView(state.view); refresh(false);
})();
