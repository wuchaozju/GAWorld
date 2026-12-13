/* One interpretation for the preview, roster and all three config submissions.
 * The API deliberately interprets a numeric string as 1..N. Always send a list
 * so a saved one-person run stays a one-person run on the next launch. */
(function (root) {
  "use strict";

  function selection(mode, value, agents) {
    if (!agents) return { ids: [], issue: "sim.roster_unavailable" };
    const available = new Set(agents.map(agent => Number(agent.id)));
    if (!available.size) return { ids: [], issue: "sim.empty_roster" };
    if (mode === "all") return { ids: [...available] };
    const raw = value.trim();
    if (mode === "first") {
      if (!/^\d+$/.test(raw) || Number(raw) < 1 || Number(raw) > available.size) {
        return { ids: [], issue: "sim.invalid_count", params: { max: available.size } };
      }
      return { ids: [...available].sort((a, b) => a - b).slice(0, Number(raw)) };
    }
    const values = raw.split(/[,，]/).map(item => item.trim());
    if (values.some(id => !/^\d+$/.test(id) || !Number.isSafeInteger(+id) || +id < 1)) {
      return { ids: [], issue: "sim.invalid_ids" };
    }
    const ids = [...new Set(values.map(Number))];
    const missing = ids.filter(id => !available.has(id));
    if (missing.length) {
      return { ids: [], issue: "sim.unknown_ids", params: { ids: missing.slice(0, 6).join(", ") } };
    }
    return { ids };
  }

  function validate(selection, span, seconds, step) {
    if (selection.issue) return { ...selection, field: "agentIdsInput" };
    if (!Number.isSafeInteger(+span) || +span < 1) return { issue: "sim.invalid_span", field: "simDaysInput" };
    if (!Number.isSafeInteger(+seconds) || +seconds < 1) {
      return { issue: "sim.invalid_seconds", field: "secondsPerDayInput" };
    }
    // Same units as gaworld.core.sim_calendar.parse_step_minutes.
    const duration = step.trim().match(/^(\d+)\s*(m|min|mins|minute|minutes|h|hour|hours)?$/i);
    if (step.trim() && (!duration || +duration[1] < 1 || !Number.isSafeInteger(+duration[1]))) {
      return { issue: "sim.invalid_step", field: "timeStepInput" };
    }
    return null;
  }

  function runState(status) {
    if (status.running) return { key: "sim.running", active: true, tone: "running" };
    if (status.queued) return { key: "sim.queued_badge", params: { position: status.queued }, active: true };
    if (status.starting) return { key: "sim.starting", active: true, starting: true };
    if (status.foreign_pid) return { key: "sim.external_run", active: true, tone: "running" };
    if (status.scheduled_at) return { key: "sim.scheduled_badge", params: { at: status.scheduled_at } };
    if (status.start_error || status.schedule_error) return { key: "sim.failed_start", tone: "error" };
    if (status.returncode == null) return { key: "sim.not_run" };
    if (status.stopped) return { key: "sim.stopped" };
    if (status.returncode === 0) return { key: "sim.finished", tone: "done" };
    return { key: "sim.exited", params: { code: status.returncode }, tone: "error" };
  }

  // IDs repeat between cities. Never import just the subset that still exists.
  function mergeOrganizationRoster(draft, scope, agents, roster) {
    const age = Date.now() - draft?.createdAt;
    if (!Number.isSafeInteger(draft?.createdAt) || age < 0 || age > 60000 ||
        typeof draft.name !== "string" || !Array.isArray(draft.ids) || !draft.ids.length ||
        draft.ids.some(id => !Number.isSafeInteger(id) || id < 1)) {
      return { issue: "sim.org_roster_expired" };
    }
    if (!["city", "world"].every(key => typeof scope?.[key] === "string" && draft.scope?.[key] === scope[key])) {
      return { issue: "sim.org_roster_scope" };
    }
    if (roster.issue) return { issue: "sim.org_roster_invalid" };
    const ids = [...new Set([...roster.ids, ...draft.ids])];
    const available = new Set(agents.map(agent => Number(agent.id)));
    if (ids.some(id => !available.has(id))) return { issue: "sim.org_roster_missing" };
    return { ids, added: ids.length - roster.ids.length };
  }

  const api = { selection, validate, runState, mergeOrganizationRoster };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.RunSetup = api;
})(globalThis);
