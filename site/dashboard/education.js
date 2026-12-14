/* Read the active world's school records only when the corresponding panel is opened. */
(() => {
  const panels = new WeakMap();

  function line(parent, text) {
    const p = document.createElement("p");
    p.textContent = text;
    parent.append(p);
  }

  function render(body, data) {
    body.replaceChildren();
    if (data.student) {
      const s = data.student;
      const courseNames = new Map((s.plan?.courses || []).map(c => [c.id, c.name || c.id]));
      line(body, [s.plan?.school, s.plan?.department, s.plan?.name || s.stage, __("edu.status." + s.status)].filter(Boolean).join(" · "));
      if (s.missing.length) {
        const missing = s.missing.map(key => courseNames.get(key) ||
          (["practice", "terms", "mentor", "credits"].includes(key) ? __("edu.req." + key) : key));
        line(body, __f("edu.missing", {items: missing.join(" · ")}));
      }
      if (s.schedule.length) line(body, __f("edu.courses", {items: s.schedule.map(k => courseNames.get(k) || k).join(" · ")}));
      if (s.partner || s.mentor) line(body, [s.partner, s.mentor].filter(Boolean).join(" · "));
      (s.job_openings || []).forEach(job => line(body, __f("edu.opening", {title: job.title})));
      s.history.forEach(a => line(body, __f("edu.award", {stage: a.stage, date: a.date})));
    } else if (data.programs.length) {
      for (const p of data.programs) {
        line(body, __f("edu.seats", {school: [p.school,p.department].filter(Boolean).join(" · "), program: p.name, used: p.enrolled,
          total: p.capacity, applied: p.applied, waiting: p.waiting}));
        for (const [reason, count] of Object.entries(p.barriers || {})) {
          line(body, __("edu.reason." + reason) + " · " + count);
        }
      }
      for (const c of data.cohorts) {
        line(body, __f("edu.outcomes", {cohort: c.cohort, program: c.program,
          ontime: c.on_time, enrolled: c.enrolled, employed: c.employed,
          mature: c.mature, unknown: c.unknown, immature: c.immature}));
      }
    } else {
      line(body, __("edu.empty"));
    }
    if (data.next_opening) line(body, __f("edu.next", {date: data.next_opening}));
  }

  async function load(panel, state) {
    if (!state.url || !panel.open) return;
    const url = state.url;
    const token = ++state.sequence;
    const body = panel.querySelector("[role='status']");
    body.textContent = __("sd.loading");
    try {
      const response = await fetch(url, {cache: "no-store"});
      if (!response.ok) throw new Error(String(response.status));
      const data = await response.json();
      if (token === state.sequence && state.url === url) render(body, data);
    } catch (error) {
      if (token === state.sequence) body.textContent = __(error.message === "404" ? "edu.empty" : "edu.error");
    }
  }

  window.showEducationPanel = function (id, url) {
    const panel = document.getElementById(id);
    if (!panel) return;
    if (!panels.has(panel)) {
      const state = {url: null, sequence: 0};
      panels.set(panel, state);
      panel.addEventListener("toggle", () => load(panel, state));
      document.addEventListener("locale-changed", () => load(panel, state));
    }
    const state = panels.get(panel);
    panel.hidden = !url;
    if (state.url !== url) {
      state.sequence++;
      state.url = url;
      panel.querySelector("[role='status']").replaceChildren();
      load(panel, state);
    }
  };
})();
