/* Read-only trace operations shared by the results UI and its Node tests. */
(function (root) {
  'use strict';
  const frames = trace => trace && Array.isArray(trace.frames) ? trace.frames : [];
  const agents = frame => frame && Array.isArray(frame.agents) ? frame.agents : [];
  const numeric = value => typeof value === 'number' && Number.isFinite(value);

  function mergeRuns(replay, analytics) {
    const capabilities = new Map((analytics || []).map(run => [run.id, run.sections || {}]));
    const groups = new Map();
    for (const run of replay || []) {
      if (!run || !run.id || !run.trace_url) continue;
      const base = run.id.replace(/\/runs\/[^/]+$/, '');
      const key = run.generated_at
        ? JSON.stringify([base, run.generated_at, run.frame_count, !!run.finished]) : run.id;
      const item = {...run, sections:capabilities.get(run.id) || {}, aliases:[run.id]};
      const previous = groups.get(key);
      if (!previous) { groups.set(key, item); continue; }
      const preferItem = previous.kind === 'archive' && item.kind !== 'archive';
      const chosen = preferItem ? item : previous;
      chosen.aliases = [...new Set([...previous.aliases, ...item.aliases])];
      groups.set(key, chosen);
    }
    return [...groups.values()];
  }
  function findRun(runs, id) {
    return (runs || []).find(run => run.id === id || (run.aliases || []).includes(id)) || null;
  }
  // Live paths can be reused. A saved cursor belongs to that recording only.
  function recording(runs, id, generated) {
    const match = findRun(runs,id);
    if (!id || !generated || match?.generated_at === generated) return match;
    const base = key => key.replace(/\/runs\/[^/]+$/, '');
    return runs.find(run => run.generated_at === generated && base(run.id) === base(id)) || null;
  }
  function newestRun(runs) {
    const timestamp = run => Date.parse(run.last_updated) || Date.parse(run.generated_at) || run.mtime * 1000 || 0;
    return runs.filter(run=>run.frame_count > 0).sort((a,b)=>timestamp(b)-timestamp(a))[0] || runs[0] || null;
  }
  function frameIndex(value, count) {
    const index = Number(value);
    return Number.isInteger(index) && index >= 0 ? Math.min(index,Math.max(0,count-1)) : 0;
  }
  function frameAxis(trace) {
    const list = frames(trace);
    const clocks = list.map(frame => {
      const match = /^(\d{1,2}):([0-5]\d)/.exec(frame.time || frame.time_str || '');
      return numeric(frame.day) && match ? frame.day * 1440 + Number(match[1]) * 60 + Number(match[2]) : null;
    });
    // Missing/nonmonotone clocks use the explicit sample order, never fabricated dates.
    if (clocks.some((clock, i) => clock === null || (i && clock < clocks[i - 1])) ||
      (clocks.length > 1 && clocks.at(-1) === clocks[0])) return {times:list.map((_,i) => i), byTime:false};
    return {times:clocks.map(clock => clock - clocks[0]), byTime:true};
  }
  const frameTimes = trace => frameAxis(trace).times;
  function nearestFrame(trace, fraction) {
    return nearestIndex(frameTimes(trace),fraction);
  }
  function nearestIndex(times, fraction) {
    const target = Math.max(0, Math.min(1, Number(fraction) || 0)) * (times.at(-1) || 0);
    let lo = 0, hi = times.length;
    while (lo < hi) {
      const mid = Math.floor((lo + hi) / 2);
      if (times[mid] < target) lo = mid + 1;
      else hi = mid;
    }
    if (lo > 0 && target - times[lo-1] <= times[lo] - target) {
      lo--;
      while (lo && times[lo-1] === times[lo]) lo--;
    }
    return lo;
  }
  function resident(trace, index, id) {
    return agents(frames(trace)[index]).find(agent => String(agent.agent_id) === String(id)) || null;
  }
  function roster(trace) {
    const map = new Map();
    for (const agent of (trace && trace.agents) || []) {
      if (agent.id != null) map.set(String(agent.id), {id:String(agent.id),name:agent.name || String(agent.id)});
    }
    for (const frame of frames(trace)) for (const agent of agents(frame)) {
      if (agent.agent_id == null) continue;
      const id = String(agent.agent_id);
      map.set(id, {id, name:agent.name || map.get(id)?.name || id});
    }
    return [...map.values()];
  }
  function metrics(trace) {
    const keys = new Set();
    for (const frame of frames(trace)) for (const agent of agents(frame)) {
      for (const [key,value] of Object.entries(agent.state || {})) if (numeric(value)) keys.add(key);
    }
    return [...keys].sort();
  }
  function observations(trace, metric, id) {
    const values = [], counts = [];
    for (const frame of frames(trace)) {
      let sum = 0, count = 0;
      for (const agent of agents(frame)) {
        if (id != null && String(agent.agent_id) !== String(id)) continue;
        const value = agent.state?.[metric];
        if (numeric(value)) { sum += value; count++; }
      }
      values.push(count ? sum / count : null);
      counts.push(count);
    }
    return {values, counts};
  }
  function series(trace, metric, id) {
    return observations(trace, metric, id).values;
  }
  function compare(values, index, pin) {
    const base = pin ?? (index - 1);
    const value = values[index], reference = values[base];
    const delta = numeric(value) && numeric(reference) ? value - reference : null;
    return {value, reference, delta};
  }
  // Describe the first two changed indicators in the reader's chosen order.
  // Comparing magnitudes across different units would imply a ranking.
  function readings(rows, hasBase) {
    const observed = rows.filter(row=>numeric(row.value));
    if (!observed.length) return {note:'no_values', items:[]};
    if (!hasBase) return {note:null, items:observed.slice(0,2)};
    const paired = observed.filter(row=>numeric(row.delta));
    if (!paired.length) return {note:'unpaired', items:[]};
    const items = paired.filter(row=>Number(row.delta.toFixed(3)) !== 0).slice(0,2);
    return {note:items.length ? null : 'same', items};
  }
  function events(trace) {
    const last = new Map(), output = [];
    frames(trace).forEach((frame,index) => {
      const entries = Array.isArray(frame.env_events) ? frame.env_events : [];
      const policy = frame.policy;
      const hasPolicy = policy && typeof policy === 'object' && Object.keys(policy).length;
      const records = hasPolicy ? [...entries,{...policy,type:'policy',isPolicy:true}] : entries;
      for (const event of records) {
        if (!event) continue;
        const name = event.name || event.title || event.topic || event.type || event.description || '—';
        const identity = event.id == null || event.id === ''
          ? [name,event.type,event.topic,event.start_day,event.start_time,event.time] : event.id;
        const key = JSON.stringify([!!event.isPolicy,identity]);
        const prior = last.get(key);
        // A repeated id after a gap starts a new *recorded* interval.
        if (prior && prior.endIndex >= index - 1) { prior.endIndex = index; continue; }
        const item = {...event, index, endIndex:index, name};
        last.set(key,item);
        output.push(item);
      }
    });
    return output;
  }
  function filterEvents(list, query, type) {
    const words = query.trim().toLowerCase().split(/\s+/);
    return list.filter(event => {
      if (type && event.type !== type) return false;
      const text = [event.name,event.description,event.type,event.topic,event.impact_tags].join(' ').toLowerCase();
      return words.every(word=>text.includes(word));
    });
  }
  function matchesFrame(trace, item) {
    const frame = frames(trace)[item?.index];
    if (!frame || !Number.isInteger(item.index) || frame.index !== item.index ||
        frame.day !== item.day || (frame.date || '') !== (item.date || '')) return false;
    if (item.policy && Object.keys(item.policy).length && frame.policy &&
        JSON.stringify(frame.policy) === JSON.stringify(item.policy)) return true;
    return (item.events || []).some(e=>(frame.env_events || []).some(raw=>
      (raw.type || 'unknown') === e.type && (raw.name || '') === e.name &&
      (raw.description || '') === e.description));
  }
  function eventSteps(list, index) {
    let previous = null, next = null;
    for (const event of list) {
      if (event.index < index) previous = event.index;
      if (event.index > index) { next = event.index; break; }
    }
    return {previous, next};
  }
  function advance(index, count) {
    const next = Math.min(Math.max(0, count-1), index+1);
    return {index:next, done:next >= count-1};
  }
  function labelAnalytics(section, payload, residents) {
    const names = new Map((residents || []).map(agent=>[String(agent.id),agent.name]));
    const out = {...payload};
    const keys = {history:['agents'],economy:['ledger','wealth'],social:['nodes'],behavior:['agents','habits']}[section] || [];
    for (const key of keys) out[key] = (payload[key] || []).map(row=>{
      if (section === 'social' && row.kind !== 'agent') return row;
      const name = names.get(String(row.agent_id == null ? row.id : row.agent_id));
      return name ? {...row,[section === 'social' ? 'label' : 'name']:name} : row;
    });
    return out;
  }
  const api = {mergeRuns,findRun,recording,newestRun,frameIndex,frameAxis,frameTimes,nearestFrame,nearestIndex,resident,roster,
    metrics,series,observations,compare,readings,events,filterEvents,matchesFrame,eventSteps,advance,labelAnalytics};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.GAWorldResultsCore = api;
})(typeof window !== 'undefined' ? window : globalThis);
