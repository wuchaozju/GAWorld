import { $, dateLabel, empty, esc, focusDetail, metrics, request, table } from "./organization-ui.js";

const url = "/api/education/schools?view=university";
const money = cents => "¥" + (cents / 100).toLocaleString(undefined, {maximumFractionDigits:2});
const degree = p => [p.school, p.department, p.name, p.stage === p.name ? "" : p.stage].filter(Boolean).join(" · ");
const studentName = s => [s.name, "#" + s.id].filter(Boolean).join(" ");
const actionName = key => __("org.action." + key, key);
const status = s => __("edu.status." + s.status, s.status);

function curriculum(p, preview) {
  const practice = p.practice;
  const mentors = Object.entries(p.mentors).map(([name, count]) => name + " × " + count);
  const facts = [
    [__("org.duration"), __f("org.terms", {n:p.terms})],
    [__("org.fees"), money(p.tuition_cents) + " / " + money(p.aid_cents)],
    [__("org.entry"), p.entry_degrees.join(" · ") || __("org.unspecified")],
    [__("org.minimum"), p.min_credits || __("org.byCourse")],
    practice && [__("org.placement"), __f("org.provider", {name:practice.provider, n:practice.capacity}) +
      (practice.requires_signoff ? " · " + __("org.signoff") : "")],
    mentors.length && [__("org.mentors"), mentors.join(" · ")],
    p.milestones.length && [__("org.reviews"), p.milestones.join(" → ")]
  ];
  const courses = p.courses.map(c => [c.semester, c.name, __("org.slot." + c.slot, c.slot),
    c.elective ? __("org.elective") : __("org.required"), c.credits, c.capacity]);
  return `<h3>${esc(__("org.plan"))}</h3><div class="org-facts">${facts.filter(Boolean).map(
    ([label,value]) => `<span>${esc(label)}　<strong>${esc(value)}</strong></span>`).join("")}</div>
    ${courses.length ? `<details class="uni-courses" ${preview ? "open" : ""}><summary>${esc(__("org.courses"))} (${courses.length})</summary>
      ${table(["semester","course","slot","type","credits","places"].map(key => __("org." + key)), courses)}</details>` : ""}`;
}

function details(data, p) {
  const {preview, date, next_opening:opening} = data;
  const labels = preview ? [["places",p.capacity],["course",p.courses.length],["placement",p.practice?.capacity],["duration",__f("org.terms",{n:p.terms})]] :
    [["enrolled",p.enrolled + " / " + p.capacity],["offered",p.offered],["waiting",p.waiting],["available",p.available]];
  const barriers = Object.entries(p.barriers).map(([key,n]) => __("edu.reason." + key, key) + " × " + n);
  const cohorts = data.cohorts.filter(c => c.program === p.id).map(c =>
    [dateLabel(c.cohort), c.enrolled, c.graduated, c.on_time, c.mature ? c.employed + " / " + c.mature : "—", c.unknown, c.immature]);
  const caption = preview ? __("org.previewHint") : [
    __f("org.intakes", {applied:p.applied, reported:p.reported, paused:p.paused}),
    opening && __f("edu.next", {date:opening})
  ].filter(Boolean).join(" · ");
  return `<section class="panel">
    <div class="org-identity"><div><small>${esc([p.school,p.department,p.stage].filter(Boolean).join(" · "))}</small>
      <h2>${esc(p.name)}</h2></div><span class="org-tag ${preview ? "is-waiting" : "is-open"}">${esc(preview ? __("org.preview") : date)}</span></div>
    ${metrics(labels.map(([key,value]) => [__("org." + key),value]))}
    <p class="org-note">${esc(caption)}</p>
    ${barriers.length ? `<p class="uni-barriers">${esc(barriers.join(" · "))}</p>` : ""}
    ${curriculum(p, preview)}</section>
    ${preview ? "" : `<section class="panel"><h2>${esc(__("org.roster"))}</h2><div id="uniRoster">${esc(__("org.loading"))}</div></section>`}
    ${cohorts.length ? `<section class="panel"><h2>${esc(__("org.cohorts"))}</h2>
      ${table(["intake","reported","graduated","onTime","employment","unknown","immature"].map(key => __("org." + key)), cohorts)}
      <p class="org-note">${esc(__("org.employmentHint"))}</p></section>` : ""}`;
}

function rosterRows(people) {
  if (!people.length) return empty(__("org.noStudents"));
  return `<ul class="uni-people">${people.map(s => {
    const progress = s.status === "waitlisted" ? __f("org.rank", {n:s.position ?? "—"}) :
      s.status === "offered" ? dateLabel(s.cohort) : __f("org.progress", {credits:s.credits, terms:s.terms_done});
    return `<li><button type="button" class="org-link" data-student="${esc(s.id)}">${esc(studentName(s))}</button>
      <span>${esc(progress)}</span><span class="org-tag">${esc(status(s))}${s.in_run ? "" : " · " + esc(__("org.away"))}</span></li>`;
  }).join("")}</ul>`;
}

function studentInfo(s, programs) {
  const name = id => {
    const program = programs.find(p => p.id === id);
    return program ? degree(program) : id;
  };
  const course = key => s.plan?.courses?.find(c => c.id === key)?.name || __("edu.req." + key, key);
  const lines = [
    s.offer && __f("org.offer", {name:name(s.offer.program)}),
    s.requested && __f("org.requested", {name:name(s.requested)}),
    [s.program && s.plan?.school,s.program && s.plan?.name,s.education,s.student_status].filter(Boolean).join(" · "),
    s.schedule.length && __f("edu.courses", {items:s.schedule.map(course).join(" · ")}),
    s.missing.length && __f("edu.missing", {items:s.missing.map(course).join(" · ")}),
    [s.mentor,s.partner].filter(Boolean).join(" · "),
    ...s.history.map(a => __f("edu.award", {stage:a.stage, date:a.date})),
    s.in_run === false && __("org.away")
  ];
  return `<strong>${esc(studentName(s))} · ${esc(status(s))}</strong>
    ${lines.filter(Boolean).map(line => `<p>${esc(line)}</p>`).join("")}`;
}

// Only propose plausible transitions. The simulation revalidates the actual
// student, place, mentor and eligibility when it consumes the request.
function actions(s, programs, selected, eligible) {
  const options = new Map();
  const targets = rows => rows.map(p => [p.id, degree(p)]);
  const local = programs.some(p => p.id === s.program);
  if (["unassigned","withdrawn","graduated"].includes(s.status)) {
    const ordered = programs.filter(p => eligible.includes(p.id))
      .sort((a,b) => Number(b.id === selected) - Number(a.id === selected));
    if (ordered.length) options.set("apply", targets(ordered));
  }
  if (s.status === "offered" && programs.some(p => p.id === s.offer?.program)) {
    options.set("report", null).set("decline", null);
  }
  if (local && s.status === "active") {
    if (s.partner && s.practice_signoff !== s.term) options.set("signoff", null);
    const review = s.plan.milestones?.find(key => !s.milestones.includes(key));
    if (review && s.mentor && !s.approved_reviews?.includes(review)) options.set("review", [[review,review]]);
    if (s.plan.mentors) options.set("mentor", [...Object.keys(s.plan.mentors).filter(m => m !== s.mentor).map(m => [m,m]), ["",__("org.unassign")]]);
    if (s.term) options.set("absence", null);
    options.set("pause", null);
  }
  if (local && s.status === "paused") options.set("resume", null);
  if (local && ["active","paused"].includes(s.status)) {
    const peers = programs.filter(p => p.stage === s.stage && p.id !== s.program && p.available > 0);
    if (peers.length) options.set("transfer", targets(peers));
    options.set("withdraw", null);
  }
  if (s.history.some(a => programs.some(p => p.id === a.program))) {
    options.set("outcome", ["employed","unemployed","further_study","unknown"].map(key => [key,__("org." + key)]));
  }
  return options;
}

export function university(send) {
  const dialog = $("uniDialog"), lookup = $("uniLookup"), input = lookup.elements.agent_id;
  const change = $("uniChange"), action = $("uniAction"), target = $("uniTarget");
  let catalog, selected, access, student, choices, requestId = 0;
  function directory() {
    const q = $("uniSearch").value.trim().toLowerCase();
    const schools = new Map();
    const programs = catalog.programs.filter(p => degree(p).toLowerCase().includes(q));
    for (const p of programs) {
      if (!schools.has(p.school)) schools.set(p.school, []);
      schools.get(p.school).push(p);
    }
    $("uniCount").textContent = __f("org.count", {schools:schools.size, programs:programs.length});
    const scroll = $("uniList").scrollTop;
    $("uniList").innerHTML = programs.length ? [...schools].map(([name, rows]) =>
      `<h3>${esc(name)}</h3>${rows.map(p =>
        `<button type="button" data-program="${esc(p.id)}" aria-current="${p.id === selected}">
          <span class="uni-degree">${esc(p.stage)}</span><span><strong>${esc(p.name)}</strong>
          <small>${esc(p.department || p.school)}</small></span><span aria-hidden="true">›</span></button>`).join("")}`).join("") :
      empty(__(q ? "org.noMatch" : "org.noPrograms"));
    const list = $("uniList");
    list.scrollTop = scroll;
    const current = list.querySelector("[aria-current=true]");
    if (current) {
      const group = current.previousElementSibling;
      const top = (group?.tagName === "H3" ? group : current).getBoundingClientRect().top;
      const bottom = current.getBoundingClientRect().bottom;
      const bounds = list.getBoundingClientRect();
      if (bottom > bounds.bottom) list.scrollTop += bottom - bounds.bottom;
      else if (top < bounds.top) list.scrollTop += top - bounds.top;
    }
  }
  async function selectProgram(id) {
    selected = id;
    directory();
    const program = catalog.programs.find(p => p.id === id);
    if (!program) {
      $("uniMain").innerHTML = empty(__("org.noPrograms"));
      return;
    }
    const open = $("uniMain").querySelector(".uni-courses")?.open;
    $("uniMain").innerHTML = details(catalog, program);
    const courses = $("uniMain").querySelector(".uni-courses");
    if (courses && open !== undefined) courses.open = open;
    const roster = $("uniRoster");
    if (!roster) return;
    try {
      const data = await request(url + "&program=" + encodeURIComponent(id));
      if (roster.isConnected) roster.innerHTML = rosterRows(data.roster);
    } catch (error) {
      roster.textContent = __("org.loadError") + " " + error.message;
    }
  }
  $("uniSearch").oninput = directory;
  $("uniList").onclick = event => {
    const button = event.target.closest("[data-program]");
    if (!button) return;
    selectProgram(button.dataset.program);
    $("uniList").querySelector("[aria-current=true]")?.focus({preventScroll:true});
    focusDetail($("uniMain"));
  };
  function invalidate() {
    requestId++;
    student = null;
    change.hidden = true;
    $("uniStudent").replaceChildren();
    $("uniError").textContent = "";
  }
  function targetOptions() {
    const key = action.value;
    const options = choices.get(key);
    $("uniTargetField").hidden = !options;
    $("uniTargetLabel").textContent = __("org.target." + key, __("org.program"));
    target.replaceChildren(...(options || []).map(([value,label]) => new Option(label,value)));
    $("uniHint").textContent = __("org.hint." + key, __("org.hint"));
    change.querySelector("button").disabled = !key;
  }
  action.onchange = targetOptions;
  async function findStudent() {
    invalidate();
    const token = requestId;
    $("uniStudent").textContent = __("org.loading");
    try {
      const {student:s, eligible_programs:eligible} = await request("/api/education/resident?id=" + encodeURIComponent(input.value));
      if (token !== requestId) return;
      student = s;
      $("uniStudent").innerHTML = studentInfo(s, catalog.programs);
      choices = actions(s, catalog.programs, selected, eligible);
      const pending = access.pending.some(r => Number(r.kwargs?.resident_id) === s.id);
      if (!access.ready || s.in_run === false || pending || !choices.size) {
        const reason = ["unassigned","withdrawn","graduated"].includes(s.status) ? "org.ineligible" : "org.noActions";
        $("uniError").textContent = !access.ready ? access.hint : pending ? __("org.pending") : __(reason);
        return;
      }
      change.hidden = false;
      action.replaceChildren(new Option(__("org.choose"), ""), ...[...choices.keys()].map(key => new Option(actionName(key), key)));
      targetOptions();
    } catch (error) {
      if (token !== requestId) return;
      $("uniStudent").textContent = error.status === 404 ? __("edu.empty") : error.message;
    }
  }
  function open(id) {
    invalidate();
    input.value = id || "";
    OrgResidents.sync(lookup);
    dialog.showModal();
    if (id) findStudent();
    else input.focus();
  }
  $("uniManage").onclick = () => open();
  $("uniMain").onclick = event => {
    const button = event.target.closest("[data-student]");
    if (button) open(button.dataset.student);
  };
  input.oninput = invalidate;
  lookup.onsubmit = event => { event.preventDefault(); findStudent(); };
  change.onsubmit = async event => {
    event.preventDefault();
    if (!student || !access.ready || !choices.has(action.value) || change.querySelector("fieldset").disabled) return;
    const payload = {resident_id:student.id, action:action.value};
    if (choices.get(action.value)) payload.target = target.value;
    change.querySelector("fieldset").disabled = true;
    lookup.inert = true;
    try {
      await send(payload);
      dialog.close();
    } catch (error) {
      $("uniError").textContent = error.message;
    } finally {
      change.querySelector("fieldset").disabled = false;
      lookup.inert = false;
    }
  };
  return {
    url, section:"education", name:"education.change", post:"/api/interventions/education.change",
    describe(args) {
      const program = catalog.programs.find(p => p.id === args.target);
      const label = args.action === "outcome" ? __("org." + args.target, args.target) : program?.name || args.target;
      return ["#" + args.resident_id, actionName(args.action), label].filter(Boolean).join(" · ");
    },
    reset() { $("uniManage").disabled = true; dialog.close(); invalidate(); },
    render(data, state) {
      $("orgUniversity").hidden = false;
      const order = ["本科", "大专", "硕士", "博士"];
      data.programs.sort((a,b) => order.indexOf(a.stage) - order.indexOf(b.stage));
      catalog = data;
      access = state;
      $("uniManage").disabled = data.preview;
      const first = data.programs.find(p => p.id === selected) || data.programs.find(p => p.enrolled || p.offered || p.waiting) ||
        data.programs.find(p => p.stage === "本科") || data.programs[0];
      selectProgram(first?.id);
      if (dialog.open && student && !state.ready) { change.hidden = true; $("uniError").textContent = state.hint; }
    }
  };
}
