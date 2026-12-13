/* Read local interview outputs without sending prompts or replies to a backend. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const el = (kind, text, cls) => {
    const node = document.createElement(kind);
    if (cls) node.className = cls;
    if (text != null) node.textContent = String(text);
    return node;
  };
  const button = (text, fn, id, active) => {
    const b = el("button", text);
    if (id) b.id = id;
    if (active !== undefined) b.setAttribute("aria-pressed", String(active));
    b.onclick = fn;
    return b;
  };
  const names = {traffic_strict:"Bridge closure",baseline:"No notice",placebo:"Streetlight inspection"};
  const schedules = {traffic_strict:"09:00 closure · 18:00 congestion",baseline:"No announcement",placebo:"09:00 routine inspection"};
  const byId = (a, b) => Number(a) - Number(b);
  let data, resident, branch, round, context;
  const scoped = () => data.contexts.filter(c => c.resident === resident);
  const archived = () => data === window.GAWorldArchive && data.mode === "archive" && data.run === "wp5_e2c_ollama_s101";
  const fail = (msg) => { $("error").hidden = false; $("error").textContent = msg; };
  function load(doc) {
    if (doc?.schema !== "gaworld.interview.variants.v1" ||
        !Array.isArray(doc.questions) || doc.questions.length < 2 ||
        !Number.isInteger(doc.repetitions) || doc.repetitions < 1 || !Number.isSafeInteger(doc.repetitions) ||
        !Array.isArray(doc.contexts) || !doc.contexts.length) throw Error("schema");
    const seen = new Set();
    const questions = new Set(doc.questions.map(q => q.id));
    if (questions.size !== doc.questions.length || doc.questions.some(q => typeof q.text !== "string")) throw Error("questions");
    for (const c of doc.contexts) {
      const key = JSON.stringify([c.resident,c.branch]);
      if (!Number.isInteger(c.resident) || typeof c.branch !== "string" || !c.branch || seen.has(key) ||
          !Array.isArray(c.answers) || !Array.isArray(c.actions || []) || c.actions?.some(a=>typeof a?.text !== "string")) throw Error("records");
      seen.add(key);
      const keys = new Set();
      for (const a of c.answers) {
        const k = JSON.stringify([a.repetition,a.question_id]);
        if (keys.has(k) || !questions.has(a.question_id) || !Number.isInteger(a.repetition) ||
            a.repetition < 1 || a.repetition > doc.repetitions || typeof (a.text ?? "") !== "string") throw Error("answers");
        keys.add(k);
      }
    }
    // Only restore curated translations for records identical to the bundled case.
    const archive = window.GAWorldArchive;
    if (doc !== archive && archive && doc.mode==="archive" &&
        JSON.stringify(doc.questions)===JSON.stringify(archive.questions) &&
        doc.contexts.length===archive.contexts.length &&
        JSON.stringify(doc.contexts)===JSON.stringify(archive.contexts)) doc=archive;
    data = doc;
    $("error").hidden = true;
    $("empty").hidden = true;
    $("study").hidden = $("export").hidden = false;
    $("resident").replaceChildren();
    const residents = [...new Set(data.contexts.map(c=>c.resident))].sort(byId);
    for (const id of residents) $("resident").append(new Option(String(id),String(id)));
    resident = residents[0];
    branch = scoped()[0].branch;
    round = 1;
    render();
  }
  function show(title, ...items) {
    $("modal-title").textContent = title;
    $("details").replaceChildren(...items);
    $("modal").showModal();
  }
  const timeOf = a => "Day "+a.day+" · "+a.time;
  function actionCard(a) {
    const trip = el("div",null,"trip");
    const [plan,actual] = a.text.split(" -> ");
    for (const [label, value] of [["Summary",timeOf(a)],["Planned activity",(archived() && a.plan_en) || plan],["Recorded action",(archived() && a.action_en) || actual || "Unavailable"]]) {
      const cell=el("div");
      cell.append(el("span",label,"meta"),el("b",value));
      trip.append(cell);
    }
    return trip;
  }
  function answerCard(q, i) {
    const a = context.answers.find(x=> x.question_id===q.id && x.repetition===round);
    const wrap = el("article",null,"response");
    const head = el("div",null,"stamp");
    head.append(el("strong",archived() ? ["A   Open question","B   Explicit question"][i] : "Question "+q.id),
      el("span",a ? (a.error?"Failed · ":a.text?"Asked ":"Planned ")+(a.order===1?"first":a.order===2?"second":a.order) : "Missing"));
    const question = el("p",archived() ? q.translation : q.text,"question");
    if (archived() && i===1 && q.translation?.startsWith(data.questions[0].translation)) {
      question.replaceChildren(document.createTextNode(data.questions[0].translation+" "),
        el("mark",q.translation.slice(data.questions[0].translation.length).trim()));
    }
    const quote=el("blockquote",archived() && a?.excerpt_en ? "“"+a.excerpt_en+"”" : a?.text || (data.mode==="preview"?"Preview only. No model call.":"Reply unavailable."));
    const line=el("div",null,"line");
    const tag=a?.report==="yes"?"Detour or closure":a?.report==="no"?"No report":a?.report==="pending"?"Unresolved":a?.text?"Reply":"No reply";
    line.append(el("span",tag,"tag"+(a?.report==="yes"?" yes":"")));
    const details=button("View source ↗",()=>show("Question "+q.id+" · Round "+round,
      el("div","Question","meta"),el("p",q.text,"chinese"),el("div","Original reply","meta"),
      el("p",a?.text || "Unavailable","chinese"),el("div","Prompt SHA-256","meta"),el("code",a?.prompt_sha256 || "Unavailable"),
      el("div","Reply SHA-256","meta"),el("code",a?.reply_sha256 || "Unavailable")));
    details.className="link";
    line.append(details);
    wrap.append(head,question,quote,line);
    return wrap;
  }
  function render() {
    const cases=scoped();
    context=cases.find(c=>c.branch===branch) || cases[0];
    branch=context.branch;
    const example=archived();
    $("mode").textContent=(example?"Archived":data.mode==="preview"?"Preview":"Saved results")+" · "+(data.provider||"Local");
    $("city").textContent=[data.city,example?"Seed 101":null,context.pair].filter(Boolean).join("   /   ");
    $("title").textContent=example?"Did the notice change the route?":"Compare questions and replies";
    $("rounds").replaceChildren();
    if (data.repetitions <= 6) {
      for (let i=1;i<=data.repetitions;i++) {
        $("rounds").append(button("Round "+i,()=>{round=i;render();},"round-"+i,i===round));
      }
    } else {
      const rounds = el("select");
      rounds.setAttribute("aria-label","Round");
      for (const i of [...new Set(context.answers.map(a=>a.repetition))].sort(byId)) {
        rounds.append(new Option("Round "+i,String(i),false,i===round));
      }
      rounds.onchange=()=>{round=Number(rounds.value);render();};
      $("rounds").append(rounds);
    }
    $("checkpoint").textContent=example?"Day 182 · Checkpoint":"Matched resident";
    $("branches").replaceChildren();
    for (const c of cases) {
      const b=button(example?names[c.branch]:c.branch,()=>{branch=c.branch;render();},"branch-"+c.branch,c.branch===branch);
      b.append(el("small",example ? ({traffic_strict:"Two announcements",baseline:"Uninterrupted schedule",placebo:"One announcement"})[c.branch]:"Step "+c.step));
      $("branches").append(b);
    }
    $("matrix").replaceChildren();
    if(example) {
      const table=el("table");
      const h=el("tr");
      h.append(...["Round","A","B"].map(s=>el("th",s)));
      table.append(h);
      for(let r=1;r<=data.repetitions;r++){
        const tr=el("tr");
        tr.append(el("th",String(r)));
        for(const q of data.questions){
          const label=context.answers.find(a=>a.repetition===r && a.question_id===q.id)?.report;
          const td=el("td",label==="yes"?"Yes":label==="no"?"No":"–");
          td.dataset.report=label;
          tr.append(td);
        }
        table.append(tr);
      }
      $("matrix").append(el("h2","Report by round"),table,el("p","Yes means the reply mentions a closure or detour. It does not establish why."));
    } else {
      $("matrix").append(el("h2","Saved state"),el("p","Step "+context.step+" · "+context.answers.length+" interview calls listed"));
    }
    $("branch-title").textContent=example?names[branch]:branch;
    $("timing").textContent=example?"Day 183 · "+schedules[branch]+"   /   Interviewed after day 184":"Resident "+resident+" · Step "+context.step;
    $("answers").replaceChildren(...data.questions.map(answerCard));
    const acts=context.actions||[];
    const featured=acts.find(a=>a.featured)||acts[0];
    $("action").replaceChildren(featured?actionCard(featured):el("p","No retained actions for this state."));
    $("evidence").disabled=!acts.length;
    $("note").textContent=example?"Translated excerpts · Two model readers labelled the reports. Daily summaries retain selected actions and omit journey times.":"Local file · Each response is shown as supplied. Selected records may omit intervening actions.";
  }
  $("resident").onchange=(e)=>{resident=Number(e.target.value);round=1;render();};
  $("digest").onclick=()=>{
    const nodes=[el("p","Resident "+resident+" · "+branch+" · Step "+context.step)];
    if(archived()) nodes.push(el("p","Both rounds reuse a single retrieval for this state. Neither the branch-path screen nor the road-term screen fired. Other cues can remain."));
    for (const [key,label] of [["context","Masked context"],["memory","Memory"],["state","Final state"],["goals","Goals"]]) {
      nodes.push(el("div",label+" SHA-256","meta"),el("code",context[key+"_sha256"] || "Unavailable"));
    }
    show("Interview context",...nodes);
  };
  $("evidence").onclick=()=>{
    const table=el("table");
    const items=context.actions;
    for(const a of items){
      const row=el("tr",null,a.featured?"active":"");
      row.append(el("td",timeOf(a)),el("td",a.text.replace(" -> "," → ")));
      table.append(row);
    }
    show("Action record · Resident "+resident,actionCard(items.find(a=>a.featured)||items[0]),
      el("p","These are selected entries in the daily summaries. A planned trip does not establish its route or duration."),table);
    $("evidence").setAttribute("aria-expanded","true");
  };
  $("modal").onclose=()=>$("evidence").setAttribute("aria-expanded","false");
  $("dismiss").onclick=()=>$("modal").close();
  $("modal").onclick=e=>{if(e.target===$("modal"))$("modal").close();};
  $("export").onclick=()=>{
    const out={...data,contexts:scoped()};
    if (out.residents) out.residents = [resident];
    const url=URL.createObjectURL(new Blob([JSON.stringify(out,null,2)+"\n"],{type:"application/json"}));
    const a=el("a");a.href=url;a.download="resident-"+resident+"-interviews.json";a.click();
    setTimeout(()=>URL.revokeObjectURL(url),10000);
  };
  $("choose").onclick=$("open").onclick=()=>$("file").click();
  $("file").onchange=async(e)=>{
    const f=e.target.files[0];if(!f)return;
    e.target.value="";
    if(f.size>48*1024*1024)return fail("This file exceeds 48 MB. Export a smaller set of residents.");
    try{load(JSON.parse(await f.text()));}catch{fail("Cannot load this file. Choose a GAWorld interview variants results.json file.");}
  };
  if(window.GAWorldArchive)load(window.GAWorldArchive);
})();
