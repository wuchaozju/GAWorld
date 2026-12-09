(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const t = key => window.__("bg." + key);
  const f = (key, params) => window.__f("bg." + key, params);
  const format = n => n.toLocaleString(window.getLocale() || "zh-CN");
  const element = (tag, text) => {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    return node;
  };
  const option = (value, label) => new Option(label, value);
  const lineName = n => n ? f("lineN", {n}) : t("open");
  const mode = raw => ({"公交": t("bus"), "骑车": t("bike"), "其他方式": t("other")})[raw] || raw;
  const endpoints = {draft:"/api/background/draft",list: "/api/background/scenarios", view: "/api/background/view",
    advance: "/api/background/advance", interview: "/api/background/interview"};
  let catalog = {scenarios: [], providers: []}, sid = "", data = null, pending = false;
  let retry = null;
  const storageKey = "gaworld.background.selection";
  function saved() {
    try { return JSON.parse(sessionStorage.getItem(storageKey)) || {}; } catch (_) { return {}; }
  }
  function remember() {
    try { sessionStorage.setItem(storageKey, JSON.stringify({sid, resident: data?.resident?.id, district: data?.district})); }
    catch (_) { /* storage is optional */ }
    // Keep a previously shared resident link in sync when the user creates or switches scenarios.
    const current = new URL(location.href);
    if (!current.searchParams.has("scenario")) return;
    current.searchParams.set("scenario", sid);
    if (data?.resident) current.searchParams.set("resident", numberOf(data.resident.id));
    else current.searchParams.delete("resident");
    if (current.href !== location.href) history.replaceState(history.state, "", current);
    try {
      if (parent !== window && parent.location.hash.startsWith("#background?")) {
        const link = new URLSearchParams(parent.location.hash.split("?")[1]);
        link.set("scenario",sid);
        if (data?.resident) link.set("resident",numberOf(data.resident.id));
        else link.delete("resident");
        const hash = "#background?" + link;
        if (parent.location.hash !== hash) parent.history.replaceState(parent.history.state,"",hash);
      }
    } catch (_) { /* A separately embedded panel only controls its own URL. */ }
  }
  function numberOf(id) { return Number(id.split(":")[1]); }
  async function request(url, payload) {
    const response = await fetch(url, payload ? {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload)} : {cache: "no-store"});
    const body = await response.json();
    if (!response.ok) throw Object.assign(Error(body.error || response.statusText), {status:response.status});
    return body;
  }
  function message(text, error = false) {
    $("status").textContent = text;
    $("status").classList.toggle("error", error);
  }
  async function action(key, fn) {
    if (pending) return;
    pending = true;
    $("controls").disabled = true;
    $("controls").setAttribute("aria-busy", "true");
    message(t(key));
    if (key === "pairAsking") $("interview-hint").textContent = t(key);
    try { await fn(); message(""); }
    catch (err) { message(err.message, true); }
    finally {
      $("controls").disabled = false;
      $("controls").removeAttribute("aria-busy");
      if (key === "pairAsking") $("interview-hint").textContent = $("status").classList.contains("error") ? $("status").textContent : t(data?.kind === "event" ? "eventInterviewHint" : "pairHint");
      pending = false;
    }
  }
  function catalogUI() {
    const oldLine = $("line").value || "1", oldModel = $("provider").value;
    $("line").replaceChildren(...Array.from({length:9}, (_, i) => option(i, lineName(i))));
    $("line").value = oldLine;
    syncMode();
    $("provider").replaceChildren(...catalog.providers.map(p => option(p.name, p.model ? p.name + " · " + p.model : p.name)));
    if (catalog.providers.some(p => p.name === oldModel)) $("provider").value = oldModel;
    else if (catalog.providers.some(p => p.name === "ollama_gemma4")) $("provider").value = "ollama_gemma4";
    const draftModel = $("draft-provider").value;
    $("draft-provider").replaceChildren(...Array.from($("provider").options, p=>option(p.value,p.text)));
    $("draft-provider").value = catalog.providers.some(p=>p.name===draftModel) ? draftModel : $("provider").value;
    const choices = catalog.scenarios.map(row => option(row.id, row.id === "active" ? t("active") : row.kind === "event" ?
      f("eventChoice",{title:row.event.title,size:format(row.size),time:new Date(row.created).toLocaleString(window.getLocale() || "zh-CN")}) :
      f(row.paired ? "pairLabel" : "scenarioLabel", {size: format(row.size), line: lineName(row.line), start: row.start, end: row.end,
        time: new Date(row.created).toLocaleString(window.getLocale() || "zh-CN")})));
    $("scenarios").replaceChildren(...(choices.length ? choices : [option("", t("none"))]));
    $("scenarios").value = sid;
  }
  function syncMode() {
    const paired = $("run-mode").value === "paired";
    $("line").options[0].disabled = paired;
    if (paired && $("line").value === "0") $("line").value = "1";
  }
  async function view(params = {}, next = sid) {
    const query = new URLSearchParams({scenario: next, ...params});
    if (next === sid && data?.kind === "event" && !query.has("indicator")) query.set("indicator",data.indicator);
    const nextData = await request(endpoints.view + "?" + query);
    sid = next;
    data = nextData;
    $("scenarios").value = sid;
    render();
    remember();
  }
  function currentSelection() {
    return data?.resident ? {resident: numberOf(data.resident.id)} : data ? {district: data.district, offset: data.offset} : {};
  }
  function metric(label, value) {
    const node = element("div"); node.className = "metric";
    node.append(element("strong", format(value)), element("span", label));
    return node;
  }
  function table(headers, rows) {
    const node = element("table"), head = node.createTHead().insertRow(), body = node.createTBody();
    headers.forEach(label => { const th = element("th", label); th.scope = "col"; head.append(th); });
    rows.forEach(row => { const tr = body.insertRow(); row.forEach(value => { tr.insertCell().textContent = value; }); });
    return node;
  }
  function signed(n) { return n > 0 ? "+" + format(n) : format(n); }
  function render() {
    $("results").hidden = !data;
    $("empty").hidden = !!data;
    if (!data) return;
    const {config, district, districts, day, resident} = data, selected = districts[district-1];
    const custom = data.kind === "event", paired = !!data.paired, measure = $("map-metric").value;
    $("single-heat").hidden = paired;
    for (const id of ["pair-clock","district-compare","district-ranking","find-person"]) $(id).hidden = !paired;
    $("pair-map").hidden = !paired || custom;
    $("district-metrics").hidden = paired;
    $("event-summary").hidden = $("event-rules-view").hidden = !custom;
    $("lookup-number").max = config.size;
    $("pair-one").disabled = $("pair-seven").disabled = day >= 730;
    $("clock-description").textContent = t(custom ? "eventClock" : "sharedClock");
    $("people-title").textContent = t(paired ? "districtPeople" : "affectedList");
    $("people-hint").textContent = t(custom ? "eventPeople" : paired ? "pairPeopleHint" : "peopleHint");
    $("detail-title").textContent = t(custom ? "eventDetail" : paired ? "pairTrips" : "interviews");
    $("select-hint").textContent = t(paired ? "pairSelect" : "selectHint");
    $("ranking-title").textContent = t(custom ? "eventRanking" : "allDeltas");
    $("find-label").textContent = t(custom ? "findRecords" : "findTrips");
    const total = key => districts.reduce((n, d) => n+d[key], 0);
    if (custom) {
      const spec = data.event;
      $("indicator-totals").replaceChildren(table([t("measure"),t("baseline"),t("eventArm"),t("netChange")],
        data.summary.map(r=>[f("sumMetric",{metric:r.metric,unit:r.unit}),format(r.baseline),format(r.event),signed(r.delta)])));
      $("inspect-indicator").replaceChildren(...spec.indicators.map((item,i)=>option(i,item.metric+" · "+item.unit)));
      $("inspect-indicator").value = data.indicator;
      $("scenario-title").textContent = f("eventHeadline",{title:spec.title,day});
      $("scenario-info").textContent = f("eventInfo",{size:format(config.size),seed:config.seed,metric:spec.metric,
        base:format(spec.baseline),unit:spec.unit});
      $("totals").replaceChildren(metric(t("affectedCount"),total("people")),metric(t("netChange")+" · "+spec.unit,total("delta")));
      $("saved-rules").replaceChildren(table([t("start"),t("end"),t("target"),t("districts"),t("dailyChange")+" · "+spec.unit],
        spec.rules.map(r=>[r.start,r.end,t(r.group),r.district || t("allDistricts"),signed(r.change)])));
      $("district-compare").replaceChildren(table([t("measure"),t("baseline"),t("eventArm"),t("netChange")],
        [[f("sumMetric",{metric:spec.metric,unit:spec.unit}),format(selected.baseline),format(selected.event),signed(selected.delta)]]));
    } else {
      $("scenario-title").textContent = f(paired ? "pairHeadline" : "headline", {line: lineName(config.closure_line), day});
      $("scenario-info").textContent = f("description", {size:format(config.size), start:config.closure_start,
        end:config.closure_end, seed:config.seed});
      if (paired) {
        $("totals").replaceChildren(...["diverted","missed"].map(k =>
          metric(t(k+"Delta"),districts.reduce((sum,d)=>sum+d.delta[k],0))));
        $("district-compare").replaceChildren(table([t("measure"),t("open"),t("suspended"),t("delta")],
          ["diverted","missed"].map(k=>[t(k), format(selected.normal[k]), format(selected.suspended[k]), signed(selected.delta[k])])));
      } else {
        $("totals").replaceChildren(...["people","diverted","missed"].map(k => metric(t(k),total(k))));
        $("district-metrics").replaceChildren(...["people","exposures","diverted","missed"].map(k => metric(t(k), selected[k])));
      }
    }
    if ($("district-ranking").open) renderDistrictRanking();
    const intensity = d => custom ? Math.abs(d.delta) : paired ? Math.abs(d.delta[measure]) : d.people;
    const peak = Math.max(1,...districts.map(intensity));
    $("grid").replaceChildren(...districts.map(d => {
      const btn = element("button", String(d.id).padStart(2,"0"));
      btn.dataset.district = d.id;
      const label = custom ? f("pairTip",{n:d.id,metric:data.event.metric,delta:signed(d.delta)+" "+data.event.unit}) : paired ? f("pairTip",{n:d.id, metric:t(measure+"Delta"), delta:signed(d.delta[measure])}) :
        f("districtTip",{n:d.id, people:format(d.people)});
      btn.title = label; btn.setAttribute("aria-label",label); btn.setAttribute("aria-pressed",d.id === district);
      if (intensity(d)) { btn.className = "impacted"; btn.style.setProperty("--intensity", (16+40*intensity(d)/peak)+"%"); }
      return btn;
    }));
    $("district-title").textContent = f("districtN",{n:district});
    $("district-pop").textContent = f("populationN",{n:format(selected.population)});
    const start = data.offset, end = start + data.residents.length;
    const count = data.member_count ?? selected.people;
    $("page-label").textContent = count ? f("range",{start:start+1, end, total:format(count)}) : "";
    $("people").replaceChildren(...data.residents.map(row => {
      const btn = element("button");
      btn.dataset.resident = row.number;
      btn.setAttribute("aria-pressed", resident?.id === "bg:"+row.number);
      btn.append(element("strong","bg:"+row.number), element("span", custom ? signed(row.delta)+" "+data.event.unit : row.days === 0 ? t("unaffected") : f("residentLine",{
        days:row.days, outcome:t(row.missed ? "lastMissed" : "lastDiverted")})));
      return btn;
    }));
    if (!count) $("people").append(element("p",t(paired ? "emptyDistrict" : "noAffected")));
    $("prev").disabled = !start;
    $("next").disabled = end >= count;
    $("revisit").replaceChildren(option("",t("pick")), ...data.interviewed.map(id=>option(id,id)));
    $("revisit").disabled = !data.interviewed.length;
    if (resident && data.interviewed.includes(resident.id)) $("revisit").value = resident.id;
    $("select-hint").hidden = !!resident;
    $("person").hidden = !resident;
    if (resident) renderPerson();
  }
  function renderPerson() {
    const p = data.resident, history = data.history;
    $("person-id").textContent = p.id;
    const custom = data.kind === "event";
    $("person-meta").textContent = custom ? f("eventPerson",{n:p.home_district,group:t(p.employed ? "employed" : "not_employed")}) : f("personMeta",{home:p.home_district,work:p.work_district ?? "—",house:p.household,mode:mode(p.commute)});
    $("event").textContent = p.last_event;
    $("event").hidden = !!data.paired;
    $("ask").textContent = t(data.paired ? "pairAsk" : "ask");
    $("log-title").textContent = custom ? data.event.metric+" · "+data.event.unit : t("tripLog");
    $("different-label").textContent = t(custom ? "differentValues" : "differentOnly");
    $("question").placeholder = t(custom ? "eventPrompt" : data.paired ? "pairPrompt" : "prompt");
    $("interview-hint").textContent = t(custom ? "eventInterviewHint" : data.paired ? "pairHint" : "choiceHint");
    $("pair-history-label").hidden = !data.paired || !history.length;
    $("journey-panel").hidden = !data.paired;
    if (data.paired) {
      $("tracking").hidden = true;
      const picker = $("pair-history"), previous = picker.value;
      picker.replaceChildren(...history.slice().reverse().map(record =>
        option(record.request_id, f("transcript",{day:record.day,model:record.source}) + " · " + record.question)));
      if (history.some(record=>record.request_id === previous)) picker.value = previous;
      else $("include-later").checked = false;
      renderPairInterview();
      return;
    }
    $("transcripts").replaceChildren(...history.slice().reverse().map((record,index) => {
      const node = element("details"); node.open = index === 0;
      node.append(element("summary",f("transcript",{day:record.foreground.day, model:record.source})));
      const list = element("dl");
      record.questions.forEach((q,i) => {
        const a = record.transcript.answers[i];
        list.append(element("dt",q.text),element("dd",[...(a.choice || []),a.text].filter(Boolean).join(" · ")));
      });
      node.append(list); return node;
    }));
    $("tracking").hidden = !history.length;
    if (!history.length) return;
    const last = history[history.length-1], at = last.returned;
    $("period").textContent = f("period",{from:at.day,to:data.day});
    $("decision").textContent = f("decision",{before:mode(last.foreground.commute), after:mode(at.commute)});
    $("comparison").replaceChildren(table([t("measure"),t("atReturn"),t("now"),t("new")],
      [["attendance_days","attendance"],["cycling_days","cycling"],["affected_days","experienced"]].map(([k,label]) =>
        [t(label),at[k],p[k],p[k]-at[k]])));
    const active = sid === "active";
    $("advance-one").disabled = $("advance-seven").disabled = active || data.day >= 730;
    $("clock-note").textContent = active ? t("cityClock") : t("advanceHint");
    const recent = data.followup.filter(row=>row.day > at.day).slice(-14).reverse();
    $("observations").replaceChildren(element("h3",t("recent")));
    if (recent.length) $("observations").append(table([t("day"),t("mode"),t("outcome")],recent.map(row=>
      [row.day, row.commute ? mode(row.commute) : "—",t("outcome_"+row.status)])));
    else $("observations").append(element("p",t("noObs")));
  }
  function renderDistrictRanking() {
    if (!data?.paired || !$("district-ranking").open) return;
    if (data.kind === "event") {
      const sorted = [...data.districts].sort((a,b)=>Math.abs(b.delta)-Math.abs(a.delta) || a.id-b.id);
      $("all-deltas").replaceChildren(table([t("districts"),t("affectedCount"),t("baseline"),t("eventArm"),t("netChange")+" · "+data.event.unit],
        sorted.map(d=>[f("districtN",{n:d.id}),format(d.people),format(d.baseline),format(d.event),signed(d.delta)])));
      return;
    }
    const measure = $("map-metric").value;
    const districts = [...data.districts].sort((a,b)=>b.delta[measure]-a.delta[measure] || a.id-b.id);
    $("all-deltas").replaceChildren(table([t("districts"), t("divertedDelta"), t("missedDelta")],
      districts.map(d=>[f("districtN",{n:d.id}), signed(d.delta.diverted), signed(d.delta.missed)])));
  }
  $("district-ranking").ontoggle = renderDistrictRanking;
  function selectedInterview() {
    return data.history.find(record=>record.request_id === $("pair-history").value);
  }
  function renderPairInterview() {
    const record = selectedInterview(), transcripts = $("transcripts");
    transcripts.replaceChildren();
    if (record) {
      const answers = element("div"); answers.className = "pair-answers";
      const labels = data.kind === "event" ? [["baseline","baseline"],["event","eventArm"]] : [["normal","open"],["suspended","suspended"]];
      for (const [arm,label] of labels) {
        const card = element("section");
        card.append(element("h3",t(label)),element("p",record.answers[arm]));
        answers.append(card);
      }
      transcripts.append(element("p", record.question), answers);
    }
    $("later-label").hidden = !record || record.day >= data.day;
    renderJourneys();
  }
  $("pair-history").onchange = ()=>{ $("include-later").checked = false; renderPairInterview(); };
  $("include-later").onchange = renderJourneys;
  function renderJourneys() {
    const record = selectedInterview();
    const days = data.journeys.filter(row=>!record || $("include-later").checked || row.day <= record.day);
    if (data.kind === "event") {
      const selected = days.filter(row=>!$("different-only").checked || row.delta !== 0);
      $("journeys").replaceChildren(selected.length ? table([t("day"),t("baseline"),t("eventArm"),t("dayChange")],
        selected.map(row=>[row.day,format(row.baseline),format(row.event),signed(row.delta)])) : element("p",t("sameValues")));
      return;
    }
    const rows = days.filter(row => !$("different-only").checked ||
      row.normal.status !== row.suspended.status || row.normal.commute !== row.suspended.commute);
    const outcome = trip => trip.commute ? mode(trip.commute) + " · " + t("outcome_"+trip.status) : t("outcome_"+trip.status);
    $("journeys").replaceChildren(rows.length ? table([t("day"),t("open"),t("suspended")],
      rows.map(r=>[r.day, outcome(r.normal), outcome(r.suspended)])) : element("p",t("noDifference")));
  }
  $("different-only").onchange = renderJourneys;
  $("map-metric").onchange = render;
  $("run-mode").onchange = syncMode;
  $("copy-event").onclick = () => window.backgroundEvents.copy(data);
  $("find-person").onsubmit = event=>{ event.preventDefault(); pick($("lookup-number").value); };
  $("pair-one").onclick = ()=>advance(1);
  $("pair-seven").onclick = ()=>advance(7);
  async function reload(preferred = sid, linkedResident = null) {
    catalog = await request(endpoints.list);
    const old = saved();
    const next = [preferred,old.sid].find(id=>catalog.scenarios.some(r=>r.id===id)) || catalog.scenarios[0]?.id;
    catalogUI();
    if (next) {
      let selection = {};
      if (next === preferred && linkedResident && /^\d+$/.test(linkedResident)) selection = {resident: linkedResident};
      else if (next === sid && data) selection = currentSelection();
      else if (next !== "active" && next === old.sid && old.resident) selection = {resident:numberOf(old.resident)};
      try { await view(selection,next); }
      catch (err) {
        if (!selection.resident || err.status !== 400) throw err;
        await view({},next);
      }
    } else { sid=""; data=null; render(); }
  }
  $("inspect-indicator").onchange = () => {
    const indicator = $("inspect-indicator").value;
    $("inspect-indicator").value = data.indicator;
    action("loading",()=>view({...currentSelection(),indicator}));
  };
  $("draft-form").onsubmit = event => {
    event.preventDefault();
    action("generating",async()=>{
      const draft = await request(endpoints.draft,{description:$("draft-description").value.trim(),
        provider:$("draft-provider").value,size:+$("size").value,seed:+$("seed").value});
      window.backgroundEvents.copy({event:draft.event,config:draft,day:draft.day});
      $("draft-note").textContent = t("reviewDraft");
    });
  };
  $("create").onsubmit = event => {
    event.preventDefault();
    const bus = $("template").value === "bus";
    if (bus && +$("end").value < +$("start").value) { message(t("invalidDates"),true); return; }
    action("creating",async()=>{
      const spec = bus ? {closure_line:+$("line").value,paired:$("run-mode").value==="paired",
        closure_start:+$("start").value,closure_end:+$("end").value} : window.backgroundEvents.payload();
      const row = await request(endpoints.list,{size:+$("size").value,seed:+$("seed").value,...spec});
      await reload(row.id);
      $("draft-note").textContent = "";
      if (!bus && data.residents.length) {
        await view({resident:data.residents[0].number});
        $("results").scrollIntoView({block:"start"});
      }
    });
  };
  $("scenarios").onchange = () => {
    const next = $("scenarios").value;
    $("scenarios").value = sid;
    action("loading",()=>view({},next));
  };
  $("refresh").onclick = ()=>action("loading",()=>reload());
  $("grid").onclick = event=>{
    const btn = event.target.closest("[data-district]");
    if (btn) action("loading",()=>view({district:btn.dataset.district}));
  };
  function pick(number) {
    action("loading",async()=>{ await view({resident:number}); $("detail").scrollIntoView({block:"start"}); });
  }
  $("people").onclick = event=>{
    const btn = event.target.closest("[data-resident]");
    if (btn) pick(btn.dataset.resident);
  };
  $("revisit").onchange = ()=>{ if ($("revisit").value) pick(numberOf($("revisit").value)); };
  function page(step) {
    action("loading",()=>view({district:data.district,offset:data.offset+step*data.page_size}));
  }
  $("prev").onclick = ()=>page(-1); $("next").onclick = ()=>page(1);
  $("interview").onsubmit = event=>{
    event.preventDefault();
    action(data.paired ? "pairAsking" : "asking",async()=>{
      const payload = {scenario:sid,resident:numberOf(data.resident.id),day:data.day,
        provider:$("provider").value,question:$("question").value.trim() || $("question").placeholder};
      const signature = JSON.stringify(payload);
      if (retry?.signature !== signature) {
        const bytes = crypto.getRandomValues(new Uint8Array(16));
        retry = {signature,id:Array.from(bytes,b=>b.toString(16).padStart(2,"0")).join("")};
      }
      await request(endpoints.interview,{...payload,request_id:retry.id});
      if (data.paired) $("pair-history").replaceChildren();
      await view({resident:payload.resident});
      retry = null;
      $(data.paired ? "transcripts" : "tracking").scrollIntoView({block:"nearest"});
    });
  };
  function advance(days) {
    action("advancing",async()=>{
      await request(endpoints.advance,{scenario:sid,day:Math.min(730,data.day+days)});
      await view(currentSelection());
    });
  }
  $("advance-one").onclick = ()=>advance(1); $("advance-seven").onclick = ()=>advance(7);
  document.addEventListener("locale-changed",()=>{catalogUI(); render();});
  const link = new URLSearchParams(location.search);
  action("loading",async()=>{
    await reload(link.get("scenario") || "", link.get("resident"));
    if (link.has("resident") && sid === link.get("scenario") && data?.resident) {
      $("detail").scrollIntoView({block:"start"});
    }
  });
})();
