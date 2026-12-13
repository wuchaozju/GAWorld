/* The simulation owns delivery. This editor keeps an unsent draft separate
 * from the queue and the current resident's periodically refreshed shortlist. */
window.LifeEventsPanel = (() => {
  "use strict";

  function node(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text != null) el.textContent = text;
    return el;
  }

  const when = event => event.schedule_mode === "scheduled"
    ? __f("life_event.scheduled_fmt", { day: event.day, time: event.time || __("life_event.first_step") })
    : __("life_event.immediate");

  function recipients(event) {
    if (Array.isArray(event.agent_ids)) return event.agent_ids;
    const id = event.agent_id ?? event.resident_id;
    return id == null ? [] : [id];
  }

  function showEffects(box, effects, severity, amplify) {
    // Mirrors LifeEventsPlugin._severity_state_factor, before per-resident
    // clipping, other state updates and subsequent consequences.
    const factor = Math.max(0.5, Math.min(1.8, 1 + amplify * (severity - 0.5)));
    box.replaceChildren();
    for (const [key, base] of Object.entries(effects || {})) {
      const delta = base * factor;
      const row = node("div", "life-effect");
      const track = node("span", "life-track");
      const bar = node("i", delta < 0 ? "decrease" : "increase");
      bar.style.width = Math.min(50, Math.abs(delta) * 100) + "%";
      track.setAttribute("aria-hidden", "true");
      track.append(bar);
      row.append(node("span", "", __("an.metric_" + key, key)), track,
        node("b", "", (delta > 0 ? "+" : "") + delta.toFixed(2)));
      box.append(row);
    }
  }

  function create({ state, selectAgent, message, add, cancel }) {
    const field = name => document.getElementById("lifeEvent" + name);
    const editor = field("Editor");
    const resident = field("ResidentSelect");
    const template = field("TemplateSelect");
    const scope = field("ScopeSelect");
    const ids = field("AgentInput");
    const mode = field("ModeSelect");
    const day = field("DayInput");
    const time = field("TimeInput");
    const strength = field("SeverityInput");
    const title = field("TitleInput");
    const description = field("DescriptionInput");
    const job = field("NewJobInput");
    const submit = document.getElementById("addLifeEventBtn");
    const list = field("ListBox");
    const status = field("StatusFilter");
    const onlyCurrent = field("OnlyCurrent");
    const pageSize = 12;
    let limit = pageSize;
    let records = [];
    let templates = [];
    let candidates = [];
    let candidate = null;
    let amplify = 0.8;
    let roster, residentId, historyKey;
    const names = new Map();
    let configured = new Set();

    function targets(agentIds) {
      if (!agentIds.length) return __("life_event.everyone");
      const labels = agentIds.slice(0, 4).map(id => names.get(Number(id)) || "#" + id);
      if (agentIds.length === 1) return labels[0];
      return __f("life_event.group", { names: labels.join(", ") + (agentIds.length > 4 ? "…" : ""), count: agentIds.length });
    }

    function draft() {
      const event = candidate || templates.find(item => item.key === template.value);
      const severity = Number(strength.value);
      const body = {
        agent_ids: [], resident_scope: state.residentScope, severity, schedule_mode: mode.value,
        title: title.value.trim(), description: description.value.trim(),
      };
      if (!candidate) body.template_key = template.value;
      if (event?.key === "job_change") body.new_job = job.value.trim();
      let issue = "";
      if (scope.value !== "all") {
        const selection = RunSetup.selection("ids", scope.value === "ids" ? ids.value : String(residentId || ""), roster);
        body.agent_ids = selection.ids;
        if (selection.issue) issue = selection.params ? __f(selection.issue, selection.params) : __(selection.issue);
      }
      if (mode.value === "scheduled") {
        body.day = Number(day.value);
        body.time = time.value.trim();
        if (!/^\d+$/.test(day.value) || !Number.isSafeInteger(body.day) || body.day < 1) {
          issue ||= __("life_event.invalid_day");
        } else if (body.time && !/^([01]?\d|2[0-3]):[0-5]\d$/.test(body.time)) {
          issue ||= __("life_event.invalid_time");
        }
      }
      if (!body.title || !body.description) issue ||= __("life_event.missing_text");
      if (candidate && (scope.value !== "current" || !candidates.some(item => item.key === candidate.key))) {
        issue = __("life_event.stale");
      }
      if (state.browsing || !state.rosterReady || !roster?.length || !template.value) {
        issue = __("sim.roster_unavailable");
      }
      return { event, body, issue };
    }

    function preview() {
      const { event, body, issue } = draft();
      field("Schedule").hidden = mode.value !== "scheduled";
      field("IdsField").hidden = scope.value !== "ids";
      field("NewJobField").hidden = event?.key !== "job_change";
      field("SeverityValue").textContent = body.severity.toFixed(2);
      field("Summary").textContent = issue ? "" : targets(body.agent_ids) + " · " + when(body);
      const effects = field("Effects");
      showEffects(effects, event?.state_effects, body.severity, amplify);
      field("EffectNote").textContent = __(effects.childElementCount ? "life_event.estimate" : "life_event.no_effects");
      const unselected = body.agent_ids.filter(id => !configured.has(id));
      const note = field("Issue");
      note.textContent = issue || (unselected.length ? __f("life_event.outside_run", { names: targets(unselected) }) : "");
      note.hidden = !note.textContent;
      note.classList.toggle("invalid", Boolean(issue));
      submit.disabled = Boolean(issue) || isButtonBusy(submit);
    }

    function choose(item, suggested = false) {
      candidate = suggested ? item : null;
      template.querySelector('[value="suggestion"]')?.remove();
      if (candidate) {
        scope.value = "current";
        template.prepend(new Option(__f("life_event.suggested", { title: item.title }), "suggestion"));
      }
      scope.disabled = suggested;
      template.value = suggested ? "suggestion" : item?.key || "custom";
      title.value = item?.title || "";
      description.value = item?.description || "";
      strength.value = item?.severity ?? 0.7;
      job.value = "";
      for (const tag of field("Candidates").querySelectorAll(".candidate-tag")) {
        tag.setAttribute("aria-pressed", String(tag.dataset.key === candidate?.key));
      }
      preview();
    }

    function reset() {
      scope.value = "current";
      mode.value = "immediate";
      day.value = time.value = ids.value = "";
      choose(templates[0]);
    }

    function setCandidates(items) {
      candidates = items;
      const box = field("Candidates");
      box.replaceChildren();
      if (!items.length) box.append(node("span", "candidate-empty", __("life_event.candidates_empty")));
      for (const item of items) {
        const tag = node("button", "candidate-tag", item.title);
        tag.type = "button";
        tag.dataset.key = item.key;
        tag.setAttribute("aria-pressed", String(item.key === candidate?.key));
        tag.title = item.description + "\n" + __f("life_event.severity_label", { value: Number(item.severity).toFixed(2) });
        tag.addEventListener("click", () => choose(item, true));
        box.append(tag);
      }
      preview();
    }

    function recordRow(event) {
      const key = event.status || "pending";
      const row = node("article", "life-record");
      row.dataset.status = key;
      const top = node("div", "life-record-head");
      top.append(node("span", "life-state", __("life_event." + key, key)),
        node("strong", "", event.title || __("life_event.title")));
      if (key === "pending" && event.id) {
        const button = node("button", "button small", __("life_event.cancel"));
        button.type = "button";
        button.dataset.cancelEvent = event.id;
        button.addEventListener("click", async () => {
          if (!window.confirm(__f("life_event.cancel_confirm", { title: event.title }))) return;
          try {
            const result = await withButtonBusy(button, "life_event.cancelling", "撤回中…", () => cancel(event.id));
            if (result) message(__("life_event.cancelled"));
          } catch (error) { message(error.message, "error"); }
        });
        top.append(button);
      }
      const detail = node("details");
      const summary = node("summary", "", [
        targets(recipients(event)), when(event), __f("life_event.severity_label", { value: Number(event.severity ?? 0.6).toFixed(2) })
      ].join(" · "));
      detail.append(summary, node("p", "", event.description));
      if (event.new_job) detail.append(node("p", "", __("life_event.new_job") + " · " + event.new_job));
      row.append(top);
      if (key === "consumed" && event.triggered_day) {
        row.append(node("div", "life-time", __f("life_event.triggered_at", {
          day: event.triggered_day, time: event.triggered_time || "",
        })));
      } else if (key === "cancelled" && event.cancelled_at) {
        row.append(node("div", "life-time", event.cancelled_at));
      }
      row.append(detail);
      return row;
    }

    function history() {
      const filtered = records.filter(event => {
        if (status.value !== "all" && (event.status || "pending") !== status.value) return false;
        const people = recipients(event);
        return !onlyCurrent.checked || !people.length || people.some(id => Number(id) === residentId);
      }).reverse();
      const visible = filtered.slice(0, limit);
      field("More").hidden = filtered.length <= limit;
      const pending = records.filter(item => !item.status || item.status === "pending").length;
      field("PendingCount").hidden = !pending || state.browsing;
      field("PendingCount").textContent = __f("life_event.pending_count", { count: pending });
      // Polling should leave focus, expanded details and scroll position alone.
      const key = JSON.stringify([getLocale(), records.length, visible]);
      if (historyKey === key) return;
      historyKey = key;
      const expanded = new Set(Array.from(list.querySelectorAll("details[open]"), el => el.parentElement.dataset.id));
      list.replaceChildren();
      if (!visible.length) list.append(node("p", "", __(records.length ? "life_event.no_matches" : "life_event.none")));
      for (const event of visible) {
        const row = recordRow(event);
        row.dataset.id = event.id;
        row.querySelector("details").open = expanded.has(event.id);
        list.append(row);
      }
    }

    function setQueue(payload) {
      records = payload.events || [];
      if (payload.templates?.length && !templates.length) {
        templates = payload.templates;
        template.replaceChildren(...templates.map(t => new Option(t.title, t.key)), new Option(__("life_event.custom"), "custom"));
        reset();
      }
      if (payload.severity_state_amplify != null && payload.severity_state_amplify !== amplify) {
        amplify = payload.severity_state_amplify;
        preview();
      }
      history();
    }

    function syncResident() {
      field("Workspace").hidden = state.browsing;
      field("BrowseNote").hidden = !state.browsing;
      if (roster !== state.agents) {
        roster = state.agents;
        names.clear();
        for (const agent of roster) names.set(Number(agent.id), "#" + agent.id + " " + agent.name);
        resident.replaceChildren(...Array.from(names, ([id, name]) => new Option(name, id)));
        historyKey = null;
      }
      configured = new Set((state.config?.agent_ids || []).map(Number));
      const next = Number(state.selectedAgentId);
      if (next !== residentId && candidate) reset();
      residentId = next;
      resident.value = String(next);
      history();
      preview();
    }

    function clearCity() {
      records = [];
      templates = [];
      historyKey = null;
      limit = pageSize;
      template.replaceChildren();
      reset();
      history();
    }

    function relabel() {
      const custom = template.querySelector('[value="custom"]');
      if (custom) custom.textContent = __("life_event.custom");
      if (candidate) template.selectedOptions[0].textContent = __f("life_event.suggested", { title: candidate.title });
      setCandidates(candidates);
      history();
    }

    resident.addEventListener("change", () => selectAgent(resident.value));
    template.addEventListener("change", () => choose(templates.find(item => item.key === template.value)));
    editor.addEventListener("input", preview);
    editor.addEventListener("change", preview);
    field("Reset").addEventListener("click", reset);
    field("PendingCount").addEventListener("click", () => {
      const panel = field("Panel");
      if (panel.classList.contains("is-collapsed")) panel.querySelector(".collapse-toggle").click();
      status.value = "pending";
      onlyCurrent.checked = false;
      limit = pageSize;
      history();
      status.focus({ preventScroll: true });
      field("History").scrollIntoView({ block: "center" });
    });
    field("More").addEventListener("click", () => { limit += pageSize; history(); });
    for (const control of [status, onlyCurrent]) {
      control.addEventListener("change", () => { limit = pageSize; history(); });
    }
    submit.addEventListener("click", async () => {
      const { body, issue } = draft();
      if (issue || editor.disabled) return preview();
      if (scope.value === "all" && !window.confirm(__f("life_event.confirm_all", { title: body.title }))) return;
      editor.disabled = true;
      try {
        const result = await withButtonBusy(submit, "life_event.sending", "加入中…", () => add(body, candidate));
        if (!result) return;
        message(__f("life_event.candidate_queued", { agent: targets(body.agent_ids), title: result.title }));
        if (candidate || scope.value === "all") reset();
        if (status.value !== "all" && status.value !== "pending") status.value = "all";
        if (body.agent_ids.length && !body.agent_ids.includes(residentId)) onlyCurrent.checked = false;
        history();
        list.scrollTop = 0;
      } catch (error) {
        message(error.message, "error");
      } finally {
        editor.disabled = false;
        preview();
      }
    });
    return { clearCity, syncResident, setCandidates, setQueue, relabel };
  }

  return { create };
})();
