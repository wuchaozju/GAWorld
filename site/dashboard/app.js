
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
const state = {
  config: null,
  agents: [],
  selectedAgentId: null,
  lifeEventCandidateKey: "",
  trace: null,
  traceRunId: null,
  traceError: "",
  traceRequest: null,
  playbackTimer: null,
  memoryPayload: null,
  profileText: "",
  rawSourceKey: "long_term",
  // Frames captured live from latest_frame.json between trace flushes
  // (the simulator only rewrites simulation_trace.json every N frames).
  liveFrames: new Map(),
  frameIndex: 0,
  follow: true,
  // Which view the map shows: "auto" follows the selected resident (at home
  // → the indoor mode of their flat, out → the city map). A click on the
  // mode buttons switches to a fixed mode until another resident is picked.
  sceneMode: "auto",
  // Signature of the home card's last render (resident + room + activity),
  // so a new frame does not rebuild the card when nothing in it changed.
  homeCardSignature: "",
  running: false,
  status: null,
  statusRequest: 0,
  rosterReady: false,
  rosterNotice: null,
  browseRequest: 0,
  traceGeneration: 0,
  savedSetup: "",
  submitting: false,
  pollTimer: null,
  avatarCache: new Map(),
  // Run log accumulated across status polls: `offset` is the byte position the
  // server already sent us, so each poll only brings back what was appended.
  // Null offset asks for a full (re)load.
  runLog: { text: "", offset: null, size: 0, skipped: 0 },
  // Wall clock ("YYYY-MM-DD HH:MM:SS") of a pending 定时运行, or null. Owned by
  // the server — the timer lives there, so it survives closing this page.
  scheduledAt: null,
  // Last schedule failure already reported, so the poll does not re-toast it.
  scheduleError: null,
  // Household assignment for the current run, read from the recorder output.
  // Null until the first fetch; `{available:false}` once we know a run has
  // not produced any yet.
  family: null,
  // The city /api/agents actually serves: the saved config's, captured on
  // every loadConfig(). The toolbar's city picker can differ from it until the
  // form is saved. null until the first loadConfig() call.
  runningCity: null,
  // True while the "人物设定" card is previewing a city other than
  // runningCity — a read-only mode mirroring Agent Studio's cross-city
  // browsing (see city-agents.js), since memory/family/big5/finance are keyed
  // by agent id *within* one city and would misattribute under a foreign id.
  browsing: false,
  browsedCity: null,
  browsedAgents: [],
};

const els = {
  citySelect: document.getElementById("citySelect"),
  rosterMode: document.getElementById("rosterMode"),
  rosterSize: document.getElementById("rosterSize"),
  rosterNotice: document.getElementById("organizationRosterNotice"),
  setupIssue: document.getElementById("setupIssue"),
  setupSummary: document.getElementById("setupSummary"),
  discardSetup: document.getElementById("discardSetup"),
  scenePlaceholder: document.getElementById("scenePlaceholder"),
  sceneResident: document.getElementById("sceneResident"),
  sceneAgent: document.getElementById("sceneAgent"),
  sceneDetail: document.getElementById("sceneDetail"),
  focusProfile: document.getElementById("focusProfile"),
  agentIdsInput: document.getElementById("agentIdsInput"),
  simDaysInput: document.getElementById("simDaysInput"),
  secondsPerDayInput: document.getElementById("secondsPerDayInput"),
  timeStepInput: document.getElementById("timeStepInput"),
  defaultProviderSelect: document.getElementById("defaultProviderSelect"),
  scheduleProviderSelect: document.getElementById("scheduleProviderSelect"),
  realtimeInput: document.getElementById("realtimeInput"),
  realRoutesInput: document.getElementById("realRoutesInput"),
  fastForwardInput: document.getElementById("fastForwardInput"),
  stepUnitSelect: document.getElementById("stepUnitSelect"),
  simSpanLabel: document.getElementById("simSpanLabel"),
  simSpanHelp: document.getElementById("simSpanHelp"),
  randomnessInput: document.getElementById("randomnessInput"),
  randomnessValue: document.getElementById("randomnessValue"),
  routineRandomnessInput: document.getElementById("routineRandomnessInput"),
  routineRandomnessValue: document.getElementById("routineRandomnessValue"),
  saveConfigBtn: document.getElementById("saveConfigBtn"),
  runBtn: document.getElementById("runBtn"),
  scheduleAtInput: document.getElementById("scheduleAtInput"),
  scheduleRunBtn: document.getElementById("scheduleRunBtn"),
  cancelScheduleBtn: document.getElementById("cancelScheduleBtn"),
  resetRunBtn: document.getElementById("resetRunBtn"),
  holidayDaysInput: document.getElementById("holidayDaysInput"),
  startHolidayBtn: document.getElementById("startHolidayBtn"),
  endHolidayBtn: document.getElementById("endHolidayBtn"),
  holidayStatusBadge: document.getElementById("holidayStatusBadge"),
  stopBtn: document.getElementById("stopBtn"),
  runStatusBadge: document.getElementById("runStatusBadge"),
  traceStatus: document.getElementById("traceStatus"),
  messageLine: document.getElementById("messageLine"),
  reloadTraceBtn: document.getElementById("reloadTraceBtn"),
  frameTitle: document.getElementById("frameTitle"),
  mapCanvas: document.getElementById("mapCanvas"),
  indoorView: document.getElementById("indoorView"),
  framePrev: document.getElementById("framePrev"),
  framePlay: document.getElementById("framePlay"),
  frameNext: document.getElementById("frameNext"),
  framePosition: document.getElementById("framePosition"),
  timelineSlider: document.getElementById("timelineSlider"),
  timelineLabel: document.getElementById("timelineLabel"),
  followLatestInput: document.getElementById("followLatestInput"),
  latestFrameBox: document.getElementById("latestFrameBox"),
  selectedAgentAvatar: document.getElementById("selectedAgentAvatar"),
  agentSelect: document.getElementById("agentSelect"),
  profileView: document.getElementById("profileView"),
  simRosterList: document.getElementById("simRosterList"),
  simRosterCount: document.getElementById("simRosterCount"),
  toggleSimBtn: document.getElementById("toggleSimBtn"),
  refreshAgentBtn: document.getElementById("refreshAgentBtn"),
  familyOverview: document.getElementById("familyOverview"),
  familyDetail: document.getElementById("familyDetail"),
  refreshFamilyBtn: document.getElementById("refreshFamilyBtn"),
  interviewBtn: document.getElementById("interviewBtn"),
  reloadLifeEventsBtn: document.getElementById("reloadLifeEventsBtn"),
  fosHintInput: document.getElementById("fosHintInput"),
  fosEnglishCheckbox: document.getElementById("fosEnglishCheckbox"),
  fosExportBtn: document.getElementById("fosExportBtn"),
  fosCopyBtn: document.getElementById("fosCopyBtn"),
  fosDownloadBtn: document.getElementById("fosDownloadBtn"),
  fosOutputBox: document.getElementById("fosOutputBox"),
  reloadMemoryBtn: document.getElementById("reloadMemoryBtn"),
  rawMemoryBtn: document.getElementById("rawMemoryBtn"),
  memoryView: document.getElementById("memoryView"),
  stateMemoryView: document.getElementById("stateMemoryView"),
  episodesView: document.getElementById("episodesView"),
  agentLogView: document.getElementById("agentLogView"),
  rawModal: document.getElementById("rawModal"),
  rawModalTabs: document.getElementById("rawModalTabs"),
  rawModalBody: document.getElementById("rawModalBody"),
  rawModalMeta: document.getElementById("rawModalMeta"),
  rawCopyBtn: document.getElementById("rawCopyBtn"),
  rawDownloadBtn: document.getElementById("rawDownloadBtn"),
  reloadStatusBtn: document.getElementById("reloadStatusBtn"),
  runLogBox: document.getElementById("runLogBox"),
  runLogMeta: document.getElementById("runLogMeta"),
  exportRunLogBtn: document.getElementById("exportRunLogBtn"),
};

// Terrain-map rendering (avatars, trails, landmarks, zoom/pan) is provided by
// the shared CityMapView module, used identically by the simviz replay tab.
const mapView = new CityMapView(els.mapCanvas, {
  getSelectedAgentId: () => state.selectedAgentId,
  onSelectAgent: inspectResident,
  legendCollapsed: true,
  // Home-mode hook: the map renderer highlights the selected agent's home
  // node and stamps a 🏠 badge on agents that are currently at home.
  // Sourced from the cached trace roster so we don't refetch every render.
  getSelectedAgentHome: () => {
    const id = Number(state.selectedAgentId);
    if (!id) return null;
    const traceAgents = (state.trace && Array.isArray(state.trace.agents)) ? state.trace.agents : [];
    const found = traceAgents.find((a) => Number(a.id) === id);
    return found ? found.home || null : null;
  },
  // Deferred: this runs at module scope, before the locale file lands.
  emptyText: () => __("trace.waiting_data"),
});

// Floor plan of the building the selected resident is in (or the busiest
// one), drawn next to the map from the same frame.
const indoorView = els.indoorView
  ? new IndoorView(els.indoorView, { getSelectedAgentId: () => state.selectedAgentId })
  : null;

function traceAgentMap() {
  const agents = (state.trace && Array.isArray(state.trace.agents)) ? state.trace.agents : [];
  return new Map(agents.map((agent) => [Number(agent.id), agent]));
}

function resolveAssetPath(assetPath) {
  const text = String(assetPath || "").trim();
  if (!text) return "";
  if (/^(https?:)?\/\//.test(text) || text.startsWith("data:")) return text;
  // The trace stores paths relative to the visualization output dir
  // (e.g. "avatars/agent_33.svg"), not relative to this page.
  if (!text.startsWith("/")) return `/output/visualization/${text}`;
  return text;
}

function getAgentAvatarPath(agentId) {
  return `/api/agents/${Number(agentId)}/avatar`;
}

function loadAvatar(path) {
  const resolved = resolveAssetPath(path);
  if (!resolved) return null;
  if (state.avatarCache.has(resolved)) {
    const cached = state.avatarCache.get(resolved);
    return cached.loaded ? cached.img : null;
  }
  const img = new Image();
  img.decoding = "async";
  state.avatarCache.set(resolved, { img, loaded: false });
  img.onload = () => {
    const item = state.avatarCache.get(resolved);
    if (item) item.loaded = true;
    renderTrace();
  };
  img.onerror = () => {
    state.avatarCache.delete(resolved);
  };
  img.src = gwURL(resolved);
  return null;
}

function renderSelectedAgentAvatar() {
  els.interviewBtn.disabled = state.browsing || !state.residentScope || !state.agents.some(a => Number(a.id) === Number(state.selectedAgentId));
  if (!state.selectedAgentId) {
    els.selectedAgentAvatar.removeAttribute("src");
    els.selectedAgentAvatar.alt = "";
    return;
  }
  const selected = state.agents.find((agent) => Number(agent.id) === Number(state.selectedAgentId));
  const avatarPath = getAgentAvatarPath(state.selectedAgentId);
  if (state.browsing) return;
  if (els.selectedAgentAvatar.getAttribute("src") !== gwURL(avatarPath)) {
    els.selectedAgentAvatar.src = gwURL(avatarPath);
  }
  els.selectedAgentAvatar.alt = `${selected ? selected.name : `Agent ${state.selectedAgentId}`} avatar`;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const payload = await response.json();
  if (!response.ok || payload.error) {
    const error = new Error(payload.error || `HTTP ${response.status}`);
    // Keep the body: a caller may need to tell "this resident has no record"
    // (a state) from "the endpoint failed" (a fault).
    error.status = response.status;
    error.payload = payload;
    throw error;
  }
  return payload;
}

let messageTimer = null;
function message(text, tone = "") {
  els.messageLine.textContent = text || "";
  els.messageLine.className = `toast${text ? " show" : ""}${tone ? ` ${tone}` : ""}`;
  if (messageTimer) window.clearTimeout(messageTimer);
  if (text) {
    messageTimer = window.setTimeout(() => {
      els.messageLine.className = "toast";
    }, tone === "error" ? 10000 : 4000);
  }
}

function selectedRoster() {
  if (state.browsing) return state.browsedAgents;
  return state.rosterReady ? state.agents : null;
}

function selection() {
  return RunSetup.selection(els.rosterMode.value, els.agentIdsInput.value, selectedRoster());
}

function setupProblem(roster) {
  return RunSetup.validate(roster, els.simDaysInput.value, els.secondsPerDayInput.value, els.timeStepInput.value)
    || ResidentModels.problem(roster.ids);
}

// Track edits independently of validation, even if the input is incomplete.
function setupSignature() {
  const controls = document.querySelectorAll(".setup-fields input, .setup-fields select, .advanced-fields input, .advanced-fields select");
  const values = Array.from(controls, el => el.type === "checkbox" ? el.checked : el.value);
  return JSON.stringify([values, ResidentModels.draft()]);
}

function renderSetup(roster, problem) {
  const total = selectedRoster()?.length || 0;
  const count = roster.ids.length;
  const mode = els.rosterMode.value;
  els.rosterSize.textContent = __f("sim.roster_size", { count, total });
  if (mode === "all") els.agentIdsInput.placeholder = __f("sim.all_placeholder", { total });
  if (mode === "first") els.agentIdsInput.placeholder = __("sim.first_placeholder");
  for (const field of ["agentIdsInput", "simDaysInput", "secondsPerDayInput", "timeStepInput"]) {
    if (problem?.field === field) els[field].setAttribute("aria-invalid", "true");
    else els[field].removeAttribute("aria-invalid");
  }
  const issue = problem && state.config ? __f(problem.issue, problem.params) : "";
  els.setupIssue.hidden = !issue;
  if (els.setupIssue.textContent !== issue) els.setupIssue.textContent = issue;
  const span = els.simDaysInput.value;
  const unit = els.stepUnitSelect.selectedOptions[0].textContent;
  els.setupSummary.textContent = problem ? "" : __f("sim.preview", {
    count, span, unit: window.getLocale() === "en" ? unit.toLowerCase() + (Number(span) === 1 ? "" : "s") : unit,
    mode: __(els.fastForwardInput.checked ? "sim.fast_mode" : "sim.tick_mode"),
  });
  els.discardSetup.hidden = !state.savedSetup || state.savedSetup === setupSignature();
}

function syncRunButtons() {
  const roster = selection();
  const problem = setupProblem(roster);
  const running = state.running;
  const locked = running || state.submitting || !state.config;
  ResidentModels.render(roster, selectedRoster(), locked);
  const cannotStart = locked || !!problem || !state.status;
  els.runBtn.disabled = cannotStart;
  els.resetRunBtn.disabled = cannotStart;
  els.saveConfigBtn.disabled = cannotStart;
  els.runBtn.hidden = running;
  els.stopBtn.hidden = !running;
  els.stopBtn.disabled = !running || !state.status || !!state.status.starting || state.submitting;
  if (!isButtonBusy(els.stopBtn)) {
    const key = state.status?.queued ? "sim.cancel_queue" : "btn.stop";
    els.stopBtn.dataset.i18n = key;
    els.stopBtn.textContent = __(key);
  }
  const scheduled = Boolean(state.scheduledAt);
  els.scheduleRunBtn.hidden = scheduled;
  els.cancelScheduleBtn.hidden = !scheduled;
  els.cancelScheduleBtn.disabled = state.submitting;
  els.scheduleAtInput.disabled = locked || scheduled;
  els.scheduleRunBtn.disabled = cannotStart || scheduled;
  [
    els.rosterMode, els.simDaysInput, els.defaultProviderSelect,
    els.scheduleProviderSelect, els.fastForwardInput, els.stepUnitSelect,
    els.routineRandomnessInput, els.discardSetup,
  ].forEach(el => { el.disabled = locked; });
  // Personal worlds own a fixed copy of their city. The server ignores a
  // different city in a patch but would still apply the corresponding IDs.
  els.citySelect.disabled = locked || !state.rosterReady || Boolean(state.residentScope?.world);
  document.getElementById("fixedCityNote").hidden = !state.residentScope?.world;
  els.agentIdsInput.disabled = locked || els.rosterMode.value === "all";
  els.randomnessInput.disabled = locked || !els.fastForwardInput.checked;
  const invalidTick = ["secondsPerDayInput", "timeStepInput"].includes(problem?.field);
  for (const field of [els.secondsPerDayInput, els.timeStepInput, els.realtimeInput]) {
    // While correcting a saved value, allow typing "2h" past the valid "2".
    field.disabled = locked || (els.fastForwardInput.checked && !invalidTick && field !== document.activeElement);
  }
  if (invalidTick) document.getElementById("advancedSetup").open = true;
  const waiting = state.browsing && !state.browsedAgents?.length;
  // Avatar files are scoped to the running city. IDs recur in other cities.
  els.selectedAgentAvatar.parentElement.hidden = state.browsing;
  els.agentSelect.disabled = waiting;
  els.refreshAgentBtn.disabled = waiting || isButtonBusy(els.refreshAgentBtn);
  els.toggleSimBtn.disabled = locked || state.browsing || !state.rosterReady;
  const useCity = document.getElementById("caUseCityBtn");
  if (useCity) useCity.disabled = els.saveConfigBtn.disabled;
  updateStreetChoice();
  renderSetup(roster, problem);
  document.body.classList.toggle("is-running", running);
}

// A save, launch or schedule uses the same form. Keep other actions locked
// until the server has replied, even when a status poll finishes in between.
function runAction(btn, fn, key, fallback) {
  btn.addEventListener("click", withBusy(btn, async () => {
    state.submitting = true;
    syncRunButtons();
    try { await fn(); }
    finally { state.submitting = false; }
  }, key, fallback));
}

// Wrap an async click handler: disable the button, flip its label to a
// "busy" copy (so the user sees "运行中…" instead of greying out silently),
// and restore both when the work finishes — even when it throws.
function withBusy(btn, fn, busyKey, busyFallback) {
  return async () => {
    if (btn.disabled) return;
    const release = (typeof setButtonBusy === "function")
      ? setButtonBusy(btn, busyKey || "", busyFallback || "")
      : (() => { btn.disabled = true; btn.classList.add("busy"); return () => {
          btn.disabled = false; btn.classList.remove("busy");
        }; })();
    try {
      await fn();
    } catch (error) {
      message(error.message, "error");
    } finally {
      release();
      // Re-apply run-state locking in case this button is one of the
      // run controls (e.g. 停止 must stay disabled once nothing runs).
      syncRunButtons();
    }
  };
}

// Replace a log box's text, keeping it pinned to the bottom if the user
// hasn't scrolled up.
function setLogText(el, text) {
  if (el.textContent === text) return;
  const nearBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 30;
  el.textContent = text;
  if (nearBottom) el.scrollTop = el.scrollHeight;
}

// The run horizon is entered in whatever the step unit is: "30 天", "24 月",
// "10 年". Only the label and the number change here — the day count is
// derived server-side, where the calendar lives.
const SPAN_FIELD_KEYS = {
  day: ["sim.days", "sim.days_hint"],
  month: ["sim.months", "sim.months_hint"],
  year: ["sim.years", "sim.years_hint"],
};
const SPAN_APPROX_DAYS = { day: 1, month: 30, year: 365 };

function currentStepUnit() {
  const unit = els.stepUnitSelect ? els.stepUnitSelect.value : "day";
  return SPAN_FIELD_KEYS[unit] ? unit : "day";
}

function applyStepUnitLabels() {
  const [labelKey, helpKey] = SPAN_FIELD_KEYS[currentStepUnit()];
  els.simSpanLabel.setAttribute("data-i18n", labelKey);
  els.simSpanHelp.setAttribute("data-i18n-help", helpKey);
  // Translating the entire page would overwrite live status and log text.
  if (window.getLocale()) {
    els.simSpanLabel.textContent = __(labelKey);
    els.simSpanHelp.dataset.help = __(helpKey);
  }
  // Remember what the number currently means, so the next change can rescale
  // it. Kept on the element rather than in a closure: loadConfig() sets the
  // unit after the listeners are bound, and a closure would go stale.
  els.stepUnitSelect.dataset.spanUnit = currentStepUnit();
}

// Switching the unit rescales the number so the horizon stays roughly where
// it was (30 days -> 1 month). Approximate on purpose: it is a starting
// value the user then edits, and whatever they submit is converted exactly.
function onStepUnitChanged() {
  const previousUnit = els.stepUnitSelect.dataset.spanUnit || "day";
  const unit = currentStepUnit();
  const days = Number(els.simDaysInput.value || 1) * (SPAN_APPROX_DAYS[previousUnit] || 1);
  els.simDaysInput.value = Math.max(1, Math.round(days / SPAN_APPROX_DAYS[unit]));
  // Picking 月/年 is picking fast-forward — there is no per-month tick loop.
  // Tick the box so the toolbar shows what will actually run instead of
  // quietly falling back to a day-by-day run over a now-huge horizon.
  if (unit !== "day") els.fastForwardInput.checked = true;
  updateStreetChoice();
  applyStepUnitLabels();
}

// ...and the reverse: turning fast-forward off leaves no runner that can take
// a month-long step, so the unit has to come back to 天.
function onFastForwardChanged() {
  updateStreetChoice();
  if (els.fastForwardInput.checked || currentStepUnit() === "day") return;
  els.stepUnitSelect.value = "day";
  onStepUnitChanged();
}

function configPayloadFromForm() {
  if (state.residentScope?.world && isForeignCitySelected()) throw new Error(__("sim.fixed_city"));
  const roster = selection();
  const problem = setupProblem(roster);
  if (problem) throw new Error(__f(problem.issue, problem.params));
  const defaultProvider = els.defaultProviderSelect.value;
  const scheduleProvider = els.scheduleProviderSelect.value || defaultProvider;
  return {
    city: els.citySelect ? els.citySelect.value : "",
    agent_ids: roster.ids,
    // The horizon field is expressed in the step unit; the server does the
    // calendar math (leap years, 28/31-day months) and derives sim_days.
    sim_span: { unit: currentStepUnit(), count: Number(els.simDaysInput.value || 1) },
    seconds_per_day: Number(els.secondsPerDayInput.value || 10),
    simulate_realtime: els.realtimeInput.checked,
    real_routes: els.realRoutesInput.checked,
    time_step_minutes: els.timeStepInput.value.trim(),
    long_run: {
      enabled: els.fastForwardInput.checked,
      unit: els.stepUnitSelect.value || "day",
      randomness: Number(els.randomnessInput.value),
    },
    routine_change: {
      randomness: Number(els.routineRandomnessInput.value),
    },
    llm: {
      routing: {
        default: defaultProvider,
        tasks: { schedule: scheduleProvider },
        agents: ResidentModels.assignments(roster.ids),
      },
    },
  };
}

// The run happens in whichever city is selected here. A city that has no
// residents yet cannot be run at all, so it is labelled and disabled rather
// than offered and then rejected by the server.
function renderCityChoices(cities, selected) {
  const select = els.citySelect;
  if (!select) return;
  select.innerHTML = gwHTML("");

  const blank = document.createElement("option");
  blank.value = "";
  blank.textContent = __("sim.city_default");
  select.appendChild(blank);

  cities.forEach((city) => {
    const option = document.createElement("option");
    option.value = city.slug;
    const map = city.map_mode === "real" ? __("sim.city_real") : __("sim.city_procedural");
    option.textContent = `${city.display_name} · ${city.population} ${__("sim.city_agents")} · ${map}`;
    if (!city.population) {
      option.disabled = true;
      option.textContent += ` (${__("sim.city_empty")})`;
    }
    select.appendChild(option);
  });

  const match = cities.some((city) => city.slug === selected && city.population);
  select.value = match ? selected : "";
  // Mirror onto the attribute: a later form.reset() restores the option
  // carrying `selected`, and with none set it would silently snap back to
  // "默认世界" — i.e. the next run would happen in a different city.
  for (let i = 0; i < select.options.length; i += 1) {
    if (select.options[i].value === select.value) select.options[i].setAttribute("selected", "selected");
    else select.options[i].removeAttribute("selected");
  }
  updateCityHint();
}

function updateStreetChoice() {
  if (!els.realRoutesInput || !state.config) return;
  const city = (state.config.cities || []).find(item => item.slug === els.citySelect.value);
  const ready = city ? city.real_routes_ready : state.config.default_real_routes_ready;
  const fast = els.fastForwardInput.checked;
  els.realRoutesInput.disabled = Boolean(state.running || state.submitting || fast || !ready);
  if (fast || !ready) els.realRoutesInput.checked = false;
  document.getElementById("streetRouteHint").textContent = !ready ? __("sim.routes_missing")
    : fast ? __("sim.routes_tick_only") : "";
}

function updateCityHint() {
  updateStreetChoice();
  const select = els.citySelect;
  if (!select || !state.config) return;
  const city = (state.config.cities || []).find((item) => item.slug === select.value);
  els.agentIdsInput.placeholder = __("agent.ids_placeholder");
  els.agentIdsInput.title = city?.population && els.rosterMode.value === "ids"
    ? __f("sim.city_ids_hint", { max: city.population }) : "";
}

async function loadConfig() {
  state.config = await api("/api/config");
  restoreSetup();
}

function restoreSetup() {
  const cfg = state.config;
  showRosterNotice();
  renderCityChoices(cfg.cities || [], cfg.city || "");
  // Captured from the picker's own (post-fallback) value, not cfg.city
  // directly: a saved city that no longer exists falls back to the default
  // world the same way the server does when it resolves paths, so this has to
  // agree with that fallback rather than the raw, possibly-stale slug.
  state.runningCity = els.citySelect ? els.citySelect.value : "";
  els.rosterMode.dataset.previous = els.rosterMode.value = "ids";
  els.agentIdsInput.inputMode = "text";
  els.agentIdsInput.value = (cfg.agent_ids || []).join(",");
  const span = cfg.sim_span || { unit: "day", count: cfg.sim_days || 1 };
  els.simDaysInput.value = span.count || 1;
  els.secondsPerDayInput.value = cfg.seconds_per_day || 10;
  els.timeStepInput.value = cfg.time_step_minutes == null ? "" : cfg.time_step_minutes;
  els.realtimeInput.checked = Boolean(cfg.simulate_realtime);
  els.stepUnitSelect.value = cfg.long_run?.unit || span.unit || "day";
  els.fastForwardInput.checked = currentStepUnit() !== "day" || Boolean(cfg.long_run?.enabled);
  els.realRoutesInput.checked = Boolean(cfg.real_routes);
  updateStreetChoice();
  applyStepUnitLabels();
  const randomness = cfg.long_run && cfg.long_run.randomness != null ? cfg.long_run.randomness : 0.3;
  els.randomnessInput.value = randomness;
  els.randomnessValue.textContent = Number(randomness).toFixed(2);
  const routineRandomness =
    cfg.routine_change && cfg.routine_change.randomness != null ? cfg.routine_change.randomness : 0;
  els.routineRandomnessInput.value = routineRandomness;
  els.routineRandomnessValue.textContent = Number(routineRandomness).toFixed(2);
  const providers = (cfg.llm && cfg.llm.providers) || [];
  const routing = (cfg.llm && cfg.llm.routing) || {};
  ResidentModels.restore(state.runningCity, cfg.llm);
  fillProviderSelect(els.defaultProviderSelect, providers, ResidentModels.provider(routing.default));
  fillProviderSelect(els.scheduleProviderSelect, providers, ResidentModels.provider(routing.tasks?.schedule || routing.default));
  state.savedSetup = setupSignature();
  syncRunButtons();
}

function providerLabel(provider) {
  return provider === "chatgpt_subscription" ? __("set.chatgpt_subscription") : provider;
}

function fillProviderSelect(select, providers, selected) {
  select.innerHTML = gwHTML("");
  providers.forEach((provider) => {
    const option = document.createElement("option");
    option.value = provider;
    option.textContent = providerLabel(provider);
    option.selected = provider === selected;
    select.appendChild(option);
  });
}

// A save that changes the city swaps the population /api/agents serves, so the
// roster below is reloaded rather than left on the old city's residents.
async function saveConfig() {
  await api("/api/config", { method: "POST", body: JSON.stringify(configPayloadFromForm()) });
  const changed = await reloadSavedSetup();
  if (changed) {
    const city = state.config.cities?.find(item => item.slug === state.runningCity);
    message(__f("sim.city_switch_notice", { name: city?.display_name || __("sim.city_default") }));
  } else {
    message(__("config.saved"));
  }
}

async function reloadSavedSetup() {
  const previousCity = state.runningCity;
  await loadConfig();
  if (previousCity === state.runningCity) {
    refreshAgentOptionLabels();
    lifePanel.syncResident();
    return false;
  }
  // An old city's pending poll can finish after the new roster is installed.
  // Invalidate it before allowing a profile jump from the new map.
  ++state.traceGeneration;
  state.traceRequest = null;
  state.traceRunId = null;
  state.trace = null;
  state.traceError = "";
  state.liveFrames.clear();
  state.follow = true;
  state.frameIndex = 0;
  state.sceneMode = "auto";
  state.selectedAgentId = null;
  state.rosterReady = false;
  state.agents = [];
  state.profileText = "";
  state.memoryPayload = null;
  state.family = null;
  state.home = null;
  clearLifeEventCandidates();
  lifePanel.clearCity();
  if (indoorView) indoorView.setHome(null);
  exitCityBrowse();
  renderTrace();
  renderMemory();
  renderFamilyCard();
  await loadAgents();
  await Promise.all([loadTrace(), loadProfile(), loadFamily(), loadMemory(), loadHome(),
    loadLifeEvents(), loadLifeEventCandidates(true)]);
  return true;
}

function configuredIdSet() {
  return new Set(selection().ids);
}

function showRosterNotice(key, params) {
  const note = els.rosterNotice;
  const changed = key && key !== state.rosterNotice?.key;
  state.rosterNotice = key ? { key, params } : null;
  note.hidden = !key;
  note.classList.toggle("issue", !!key && !params);
  note.textContent = key ? (params ? __f(key, params) : __(key)) : "";
  if (changed) note.scrollIntoView({ block: "nearest" });
}

let rosterRequest = 0;
// The organization view hands off IDs within this tab only. A cached run panel
// may have both unsaved edits and a stale roster, so check the live scope before
// merging into the current selection. Never save or launch from this path.
async function takeOrganizationRoster(cached) {
  if (window.frameElement?.hidden) return;
  const key = "gaworld.organizationRoster";
  let raw, draft;
  try {
    raw = sessionStorage.getItem(key);
    if (!raw) return;
    sessionStorage.removeItem(key);
    draft = JSON.parse(raw);
  } catch {
    if (raw) showRosterNotice("sim.org_roster_expired");
    return;
  }
  const request = ++rosterRequest;
  const signature = setupSignature();
  let live = { agents: state.agents, scope: state.residentScope };
  if (cached) {
    try {
      [live] = await Promise.all([api("/api/agents"), refreshStatus()]);
    } catch {
      if (request === rosterRequest) showRosterNotice("sim.org_roster_busy");
      return;
    }
  }
  if (request !== rosterRequest) return;
  if (!state.config || !state.status || !state.rosterReady || state.running || state.submitting ||
      signature !== setupSignature()) {
    return showRosterNotice("sim.org_roster_busy");
  }
  if (isForeignCitySelected() || state.browsing ||
      ["city", "world"].some(k => state.residentScope?.[k] !== live.scope?.[k])) {
    return showRosterNotice("sim.org_roster_scope");
  }
  const empty = els.rosterMode.value === "ids" && !els.agentIdsInput.value.trim();
  const result = RunSetup.mergeOrganizationRoster(draft, live.scope, live.agents || [], empty ? { ids: [] } : selection());
  if (result.issue) return showRosterNotice(result.issue);
  if (result.added) {
    const ids = result.ids.join(",");
    if (RunSetup.selection("ids", ids, state.agents).issue) return showRosterNotice("sim.org_roster_missing");
    els.rosterMode.dataset.previous = els.rosterMode.value = "ids";
    els.agentIdsInput.inputMode = "text";
    els.agentIdsInput.value = ids;
    updateCityHint();
    refreshAgentOptionLabels();
    showRosterNotice("sim.org_roster_added", { count: result.added, name: draft.name });
  } else showRosterNotice("sim.org_roster_included", { name: draft.name });
}

function bindOrganizationRoster() {
  if (window.frameElement) {
    new MutationObserver(() => takeOrganizationRoster(true))
      .observe(window.frameElement, { attributeFilter: ["hidden"] });
  }
  return takeOrganizationRoster(false);
}

function changeRosterMode() {
  const current = els.rosterMode.value;
  const previous = els.rosterMode.dataset.previous || "ids";
  const ids = RunSetup.selection(previous, els.agentIdsInput.value, selectedRoster()).ids;
  els.agentIdsInput.value = current === "all" ? "" : current === "first" ? String(ids.length || 1) : ids.join(",");
  els.rosterMode.dataset.previous = current;
  els.agentIdsInput.inputMode = current === "first" ? "numeric" : "text";
  updateCityHint();
  refreshAgentOptionLabels();
}

function refreshAgentOptionLabels() {
  const configured = configuredIdSet();
  // The "▶ in sim" markers only mean something for the running city's roster;
  // while browsing, agentSelect holds a foreign city's ids, which collide by
  // number with the running config's agent_ids and would mislabel here.
  if (!state.browsing) {
    const byId = new Map(state.agents.map(agent => [Number(agent.id), agent]));
    Array.from(els.agentSelect.options).forEach((option) => {
      const agent = byId.get(Number(option.value));
      if (!agent) return;
      const inSim = configured.has(Number(agent.id));
      option.textContent = `${inSim ? "▶ " : ""}${String(agent.id).padStart(2, "0")} · ${agent.name}${inSim ? __("agent.in_sim_suffix") : ""}`;
    });
  }
  updateToggleSimBtn();
  renderSimRoster();
  syncRunButtons();
}

// Avatar strip of the residents on the current run roster (the toolbar
// "Agent IDs" list). Clicking a face selects that resident.
function renderSimRoster() {
  if (!els.simRosterList) return;
  const ids = Array.from(configuredIdSet()).sort((a, b) => a - b);
  if (els.simRosterCount) els.simRosterCount.textContent = ids.length ? String(ids.length) : "";
  els.simRosterList.innerHTML = gwHTML("");
  const byId = new Map((selectedRoster() || []).map(agent => [Number(agent.id), agent]));
  ids.forEach((id) => {
    const agent = byId.get(id);
    const name = agent ? agent.name : `Agent ${id}`;
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "roster-chip";
    chip.dataset.agentId = String(id);
    chip.disabled = !agent || state.browsing;
    chip.title = `${String(id).padStart(2, "0")} · ${name}`;
    chip.classList.toggle("is-active", !state.browsing && id === Number(state.selectedAgentId));

    const face = document.createElement("span");
    face.className = "roster-face";
    face.textContent = String(name).trim().slice(0, 1).toUpperCase();
    const img = document.createElement("img");
    img.alt = "";
    // No avatar file for this resident yet — fall back to the initial
    // rendered underneath.
    img.addEventListener("error", () => img.remove());
    if (!state.browsing) {
      img.loading = "lazy";
      img.src = gwURL(getAgentAvatarPath(id));
      face.appendChild(img);
    }

    const label = document.createElement("span");
    label.className = "roster-name";
    label.textContent = name;

    chip.append(face, label);
    els.simRosterList.appendChild(chip);
  });
}

// Switch the profile / memory / map focus to another resident.
async function selectAgent(agentId) {
  const id = Number(agentId);
  if (!id || id === Number(state.selectedAgentId)) return;
  state.sceneChoice = null;
  state.selectedAgentId = id;
  clearLifeEventCandidates();
  lifePanel.syncResident();
  loadLifeEventCandidates(true).catch(error => message(error.message, "error"));
  state.home = null;
  if (indoorView) { indoorView.pinned = ""; indoorView.setHome(null); }
  // A new resident: the view follows them again (at home → their flat).
  state.sceneMode = "auto";
  els.agentSelect.value = String(id);
  renderSelectedAgentAvatar();
  updateToggleSimBtn();
  renderSimRoster();
  renderTrace();
  renderFamilyDetail();
  // The home panel is independent of the agent detail payload: it pulls
  // its own /api/home/<id> so a click on a different agent updates the panel
  // without re-downloading the heavy /detail blob.
  loadHome(id);
  try {
    await loadProfile();
    await loadMemory();
  } catch (error) {
    message(error.message, "error");
  }
}

function updateToggleSimBtn() {
  if (!els.toggleSimBtn) return;
  const inSim = configuredIdSet().has(Number(state.selectedAgentId));
  els.toggleSimBtn.textContent = __(inSim ? "btn.leave_sim" : "btn.join_sim");
  els.toggleSimBtn.classList.toggle("primary", inSim);
}

function toggleSelectedAgentInSim() {
  const id = Number(state.selectedAgentId);
  if (!id) return;
  showRosterNotice();
  const ids = configuredIdSet();
  if (ids.has(id)) ids.delete(id);
  else ids.add(id);
  els.rosterMode.dataset.previous = els.rosterMode.value = "ids";
  els.agentIdsInput.inputMode = "text";
  updateCityHint();
  els.agentIdsInput.value = Array.from(ids).sort((a, b) => a - b).join(",");
  refreshAgentOptionLabels();
  message(__f("agent.roster_changed", {
    id,
    action: __(ids.has(id) ? "agent.roster_added" : "agent.roster_removed"),
  }));
}

// Populate agentSelect from the running city's roster (state.agents). Split
// out of loadAgents() so exiting a city-browse preview can restore the picker
// without refetching data that is already cached.
function renderRunningAgentOptions() {
  els.agentSelect.innerHTML = gwHTML("");
  state.agents.forEach((agent) => {
    const option = document.createElement("option");
    option.value = String(agent.id);
    option.textContent = `${String(agent.id).padStart(2, "0")} · ${agent.name}`;
    option.selected = agent.id === state.selectedAgentId;
    els.agentSelect.appendChild(option);
  });
  refreshAgentOptionLabels();
}

async function loadAgents() {
  const payload = await api("/api/agents");
  state.residentScope = payload.scope;
  state.agents = payload.agents || [];
  state.rosterReady = true;
  if (!state.selectedAgentId && state.agents.length) {
    const configured = state.agents.find((agent) => agent.configured);
    state.selectedAgentId = (configured || state.agents[0]).id;
  }
  renderRunningAgentOptions();
  renderSelectedAgentAvatar();
  lifePanel.syncResident();
}

/* ------------------------------------------------------- city browse mode
 * The toolbar's city picker is part of the unsaved config form, but /api/agents
 * (and every per-agent endpoint memory/family/big5/finance rely on) serves
 * runningCity's residents until the config is saved. Picking a different city
 * here previews that city's roster read-only — identity + profile text only —
 * instead of mixing a foreign agent's name into the running city's
 * memory/family data. Saving makes it the running city (see saveConfig).
 */

function cityView() {
  return window.GAWorldCityAgents;
}

function isForeignCitySelected() {
  if (!els.citySelect) return false;
  return els.citySelect.value !== (state.runningCity || "");
}

async function handleCitySelectionChange() {
  updateCityHint();
  if (isForeignCitySelected()) {
    await enterCityBrowse(els.citySelect.value);
  } else if (state.browsing) {
    exitCityBrowse();
  }
}

async function enterCityBrowse(slug) {
  els.interviewBtn.disabled = true;
  state.browsing = true;
  lifePanel.syncResident();
  const request = ++state.browseRequest;
  state.browsedAgents = null;
  els.agentSelect.replaceChildren();
  els.selectedAgentAvatar.removeAttribute("src");
  els.selectedAgentAvatar.alt = "";
  renderSceneResident(currentFrame());
  refreshAgentOptionLabels();
  if (els.toggleSimBtn) els.toggleSimBtn.disabled = true;
  els.profileView.innerHTML = gwHTML(`<p class="muted-line">${__("sd.loading")}</p>`);
  const path = "/api/city/agents?city=" + encodeURIComponent(slug) + "&limit=2000";
  let payload, agents;
  try {
    payload = await api(path);
    agents = payload.agents || [];
    while (request === state.browseRequest && agents.length < payload.matched) {
      const next = await api(path + "&offset=" + agents.length);
      if (!next.agents?.length || next.offset !== agents.length) throw new Error(__("sim.roster_unavailable"));
      agents.push(...next.agents);
    }
  } catch (error) {
    if (request !== state.browseRequest) return;
    els.citySelect.value = state.runningCity;
    updateCityHint();
    exitCityBrowse();
    throw error;
  }
  if (request !== state.browseRequest) return;
  state.browsedCity = payload.city;
  state.browsedAgents = agents;
  refreshAgentOptionLabels();
  const firstId = state.browsedAgents.length ? state.browsedAgents[0].id : null;
  els.agentSelect.innerHTML = gwHTML(cityView().agentOptions(state.browsedAgents, firstId));
  if (firstId == null) {
    els.selectedAgentAvatar.removeAttribute("src");
    els.selectedAgentAvatar.alt = "";
    els.profileView.innerHTML = gwHTML(cityView().browseNotice(state.browsedCity) +
      `<p class="section-note">${__("sd.browse_empty")}</p>`);
    bindBrowseUseCityBtn();
    return;
  }
  await browseCityAgent(slug, firstId);
}

async function browseCityAgent(slug, id) {
  if (!state.browsing || !state.browsedAgents?.length) return;
  const request = ++state.browseRequest;
  const detail = await api(`/api/city/agent?city=${encodeURIComponent(slug)}&id=${encodeURIComponent(id)}`);
  if (request !== state.browseRequest || !state.browsing) return;
  state.browsedCity = detail.city;
  els.agentSelect.value = String(id);
  const view = cityView();
  const rows = view.identityRows(detail.agent, detail.city)
    .map(([label, value]) => `<tr><th>${view.esc(label)}</th><td>${view.esc(value)}</td></tr>`).join("");
  els.profileView.innerHTML = gwHTML(view.browseNotice(detail.city) +
    `<table class="ca-kv">${rows}</table>` +
    renderMarkdown(detail.agent.profile_text || ""));
  bindBrowseUseCityBtn();
}

function bindBrowseUseCityBtn() {
  const btn = document.getElementById("caUseCityBtn");
  if (!btn) return;
  btn.disabled = els.saveConfigBtn.disabled;
  btn.addEventListener("click", () => els.saveConfigBtn.click());
}

function exitCityBrowse() {
  ++state.browseRequest;
  state.browsing = false;
  lifePanel.syncResident();
  state.browsedCity = null;
  state.browsedAgents = [];
  renderSceneResident(currentFrame());
  if (els.toggleSimBtn) els.toggleSimBtn.disabled = Boolean(state.running);
  renderRunningAgentOptions();
  renderSelectedAgentAvatar();
  renderProfileView();
}

// A poll started before a write or a city change must not restore a stale
// queue. Candidate tags also depend on the selected resident.
let queueGeneration = 0;
let candidateGeneration = 0;
const lifePanel = LifeEventsPanel.create({
  state, selectAgent, message,
  add: (payload, candidate) => updateLifeEvents("/api/life-events",
    candidate ? { ...payload, candidate_key: candidate.key } : payload),
  cancel: id => updateLifeEvents("/api/life-events/cancel", { id, resident_scope: state.residentScope }),
});

function clearLifeEventCandidates() {
  ++candidateGeneration;
  state.lifeEventCandidateKey = "";
  lifePanel.setCandidates([]);
}

async function loadLifeEvents() {
  const city = state.runningCity;
  const generation = ++queueGeneration;
  const payload = await api("/api/life-events");
  if (generation === queueGeneration && city === state.runningCity) lifePanel.setQueue(payload);
}

async function loadLifeEventCandidates(force = false) {
  const id = state.selectedAgentId;
  if (!id || state.browsing) return;
  const generation = ++candidateGeneration;
  const city = state.runningCity;
  const payload = await api(
    `/api/life-events/candidates?agent_id=${encodeURIComponent(id)}&limit=16`
  );
  if (generation !== candidateGeneration || city !== state.runningCity || id !== state.selectedAgentId
      || Number(payload.agent_id) !== Number(id)) return;
  const key = `${id}:${payload.signature}`;
  if (force || key !== state.lifeEventCandidateKey) lifePanel.setCandidates(payload.candidates || []);
  state.lifeEventCandidateKey = key;
}

async function updateLifeEvents(path, body) {
  const city = state.runningCity;
  try {
    const result = await api(path, { method: "POST", body: JSON.stringify(body) });
    if (city !== state.runningCity) return null;
    ++queueGeneration;
    lifePanel.setQueue(result);
    return result.event;
  } catch (error) {
    // A pending event may have fired while the confirmation was open.
    if (error.status === 409 || error.status === 404) loadLifeEvents().catch(() => {});
    throw error;
  } finally {
    loadLifeEventCandidates(true).catch(() => {});
  }
}

function renderMarkdown(md) {
  const esc = (s) => String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const inline = (t) => esc(t)
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*]+)\*/g, "$1<em>$2</em>")
    .replace(/`([^`]+)`/g, "<code>$1</code>");
  const lines = String(md || "").replace(/\r\n?/g, "\n").split("\n");
  let html = "";
  let inList = false;
  const closeList = () => { if (inList) { html += "</ul>"; inList = false; } };
  for (const ln of lines) {
    const h = ln.match(/^(#{1,4})\s+(.*)$/);
    const li = ln.match(/^\s*[-*]\s+(.*)$/);
    if (h) {
      closeList();
      const lvl = Math.min(h[1].length + 1, 5);
      html += `<h${lvl}>${inline(h[2])}</h${lvl}>`;
    } else if (li) {
      if (!inList) { html += "<ul>"; inList = true; }
      html += `<li>${inline(li[1])}</li>`;
    } else if (ln.trim() === "") {
      closeList();
    } else {
      closeList();
      html += `<p>${inline(ln)}</p>`;
    }
  }
  closeList();
  return html;
}

function renderProfileView() {
  if (!els.profileView) return;
  els.profileView.innerHTML = gwHTML(renderMarkdown(state.profileText));
}

// ---------------------------------------------------------------------------
// 家庭结构 card
//
// Reads `/api/family/overview`, which serves the recorder output of the last
// run rather than re-deriving households on request: the assignment the agents
// are actually living in is the one worth showing, and re-deriving it would
// silently disagree with the run whenever the config changed since it started.
// ---------------------------------------------------------------------------

/* Household types, marital statuses and family roles: the machine key is the
   identity, the text comes from the locale at call time. These used to hold
   the Chinese directly, which froze whatever language was current when this
   file was evaluated — and the locale JSON has not loaded by then. */
const HOUSEHOLD_TYPES = [
  "single", "shared", "with_parents", "cohabit",
  "couple", "nuclear", "single_parent", "multigen",
];

const MARITAL_STATUSES = ["never", "married", "divorced", "widowed"];

const FAMILY_ROLES = [
  "spouse", "partner", "child", "father", "mother",
  "parent", "sibling", "ex", "roommate",
];

/* An unknown key is shown raw rather than replaced by a missing-key name:
   the simulator may emit a type this dashboard has not been taught yet. */
function enumLabel(known, prefix, key) {
  return known.indexOf(key) >= 0 ? __(prefix + key) : (key || "");
}

function familyTypeLabel(key) {
  return enumLabel(HOUSEHOLD_TYPES, "family.type.", key) || "?";
}

async function loadFamily() {
  try {
    state.family = await api("/api/family/overview");
  } catch (error) {
    // A run that never started has no records; that is not an error worth
    // shouting about in the message line.
    state.family = { available: false, error: error.message };
  }
  renderFamilyCard();
}

let homeRequest = 0;
async function loadHome(agentId) {
  const request = ++homeRequest;
  const id = agentId != null ? Number(agentId) : Number(state.selectedAgentId);
  if (!id) return;
  let home;
  try {
    home = await api(`/api/home/${id}`);
  } catch (error) {
    // A resident the last run never touched has no home record; that is a
    // state, not a failure. Anything else is a real fault and has to say so
    // instead of borrowing the "no record" wording.
    // A 404 is the "no home" answer even when the body carries no reason
    // (an older server answers with the message alone).
    const reason = (error.payload && error.payload.reason)
      || (error.status === 404 ? "no_home_design" : "error");
    home = { has_home: false, reason, error: error.message };
  }
  if (request !== homeRequest || id !== Number(state.selectedAgentId)) return;
  state.home = home;
  // The indoor mode draws the resident's own flat from this design.
  if (indoorView) indoorView.setHome(state.home);
  renderHomePanel(true);
}

// The home card lives inside the indoor mode, next to the floor plan.
function homeCardRoot() {
  return indoorView ? indoorView.card : null;
}

// Where the selected resident is right now, read from the current frame.
function homeNow() {
  const frame = currentFrame();
  const agents = (frame && Array.isArray(frame.agents)) ? frame.agents : [];
  const selected = agents.find((a) => Number(a.agent_id) === Number(state.selectedAgentId));
  const room = selected && !GAWorldIndoor.isTravelling(selected) && selected.home_room;
  if (!room || !(room.name || room.key)) return null;
  const rooms = state.home?.design?.rooms || {};
  const key = room.key || Object.keys(rooms).find(id => rooms[id].name === room.name) || "";
  return { key, room: rooms[key]?.name || room.name || key, activity: room.activity || selected.activity || "" };
}

function renderHomePanel(force) {
  const root = homeCardRoot();
  if (!root) return;
  if (typeof window.HomePanel !== "object" || !window.HomePanel) {
    return;
  }
  const now = homeNow();
  // The card is rebuilt only when something it shows actually changed.
  const signature = JSON.stringify([state.selectedAgentId, now, state.home?.agent_id,
    indoorView.showingHome, window.getLocale?.()]);
  if (!force && signature === state.homeCardSignature) return;
  state.homeCardSignature = signature;
  const person = state.agents.find(agent => Number(agent.id) === Number(state.selectedAgentId));
  const onRoom = indoorView.showingHome ? key => indoorView.focusHomeRoom(key) : null;
  window.HomePanel.render({ ...(state.home || {}), residentName: person?.name, now }, { root, t: translate, onRoom });
  if (now?.key) window.HomePanel.highlightCurrentRoom(root, now.key);
  if (onRoom) window.HomePanel.highlightFocusedRoom(root, indoorView.focusedKey);
}

// The translator the shared panels get: the locale string, or a readable
// fallback when the key is not in the locale file.
function translate(key, fallback) {
  if (typeof window.__ === "function") {
    const out = window.__(key, fallback);
    if (out && out !== key) return out;
  }
  return fallback || key;
}

function renderFamilyCard() {
  renderFamilyOverview();
  renderFamilyDetail();
}

function renderFamilyOverview() {
  if (!els.familyOverview) return;
  const data = state.family;
  if (!data || !data.available) {
    els.familyOverview.innerHTML = gwHTML("");
    return;
  }
  const summary = data.summary || {};
  const types = summary.household_types || {};
  const statuses = summary.marital_statuses || {};
  const people = Number(summary.agents || (data.agents || []).length) || 0;
  const single = Number(statuses.never || 0);

  const stat = (label, value, hint) =>
    `<div class="family-stat" title="${escapeHtml(hint || "")}">
       <span class="family-stat-value">${escapeHtml(value)}</span>
       <span class="family-stat-label">${escapeHtml(label)}</span>
     </div>`;

  const stats = [
    stat(__("family.stat.households"), summary.households || (data.households || []).length,
      __("family.stat.households_hint")),
    stat(__("family.stat.couples"), summary.in_sim_couples || 0,
      __("family.stat.couples_hint")),
    stat(__("family.stat.with_children"), summary.with_children || 0,
      __("family.stat.with_children_hint")),
    stat(__("family.stat.single"), people ? `${single}/${people}` : single,
      __("family.stat.single_hint")),
  ].join("");

  const total = Object.values(types).reduce((sum, n) => sum + Number(n || 0), 0);
  const order = Object.keys(types).sort((a, b) => Number(types[b]) - Number(types[a]));
  const bar = total
    ? order
        .map((key, index) => {
          const count = Number(types[key] || 0);
          const pct = ((count / total) * 100).toFixed(1);
          return `<span class="family-bar-seg" data-seg="${index % 6}" style="width:${pct}%"
                        title="${escapeHtml(__f("family.bar_tooltip", {type: familyTypeLabel(key), count, pct}))}"></span>`;
        })
        .join("")
    : "";
  const legend = order
    .map(
      (key, index) =>
        `<span class="family-legend-item"><i data-seg="${index % 6}"></i>${escapeHtml(
          familyTypeLabel(key)
        )} <b>${Number(types[key] || 0)}</b></span>`
    )
    .join("");

  els.familyOverview.innerHTML =
    gwHTML(`<div class="family-stats">${stats}</div>` +
    (total
      ? `<div class="family-bar">${bar}</div><div class="family-legend">${legend}</div>`
      : ""));
}

function familyMemberChip(member) {
  const role = enumLabel(FAMILY_ROLES, "family.role.", member.role);
  const age = Number(member.age || 0);
  const where = __(member.coresident ? "family.coresident_yes" : "family.coresident_no");
  const inSim = member.kind === "agent";
  return `<li class="family-member${member.coresident ? " is-coresident" : ""}">
      <span class="family-member-role">${escapeHtml(role)}</span>
      <span class="family-member-name">${escapeHtml(member.name || "")}</span>
      <span class="family-member-meta">${age ? escapeHtml(__f("family.member_age", {age})) : ""}${escapeHtml(where)}${
        inSim ? escapeHtml(__("family.member_in_sim")) : ""
      }</span>
    </li>`;
}

function renderFamilyDetail() {
  if (!els.familyDetail) return;
  const data = state.family;
  if (!data || !data.available) {
    els.familyDetail.innerHTML = gwHTML("");
    return;
  }
  const agentId = Number(state.selectedAgentId);
  const row = (data.agents || []).find((item) => Number(item.agent_id) === agentId);
  if (!row) {
    els.familyDetail.innerHTML = gwHTML(`<p class="family-note">${escapeHtml(
      __("family.not_in_run")
    )}</p>`);
    return;
  }

  const members = Array.isArray(row.members) ? row.members : [];
  const coresident = members.filter((m) => m.coresident);
  const elsewhere = members.filter((m) => !m.coresident);
  const finance = (data.finance || {})[row.household_id];

  const tags =
    `<span class="family-tag">${escapeHtml(
      enumLabel(MARITAL_STATUSES, "family.marital.", row.marital_status) || "?"
    )}</span>` +
    `<span class="family-tag">${escapeHtml(familyTypeLabel(row.household_type))}</span>` +
    (Number(row.care_load) > 0
      ? `<span class="family-tag subtle" title="${escapeHtml(__("family.care_load_hint"))}">${escapeHtml(
          __f("family.care_load", {value: Number(row.care_load).toFixed(2)})
        )}</span>`
      : "");

  const group = (title, list) =>
    list.length
      ? `<div class="family-group"><p class="family-group-title">${escapeHtml(title)}</p>
           <ul class="family-members">${list.map(familyMemberChip).join("")}</ul></div>`
      : "";

  const money =
    finance && (finance.dependant_cost || finance.partner_transfer)
      ? `<p class="family-note">${__f("family.money", {
          dependant: Number(finance.dependant_cost || 0).toFixed(2),
          transfer: finance.partner_transfer
            ? __f("family.money_transfer", {amount: Number(finance.partner_transfer).toFixed(2)})
            : "",
          days: Number(finance.days || 0),
        })}</p>`
      : "";

  els.familyDetail.innerHTML =
    gwHTML(`<div class="family-head-row"><strong>${escapeHtml(row.name || "")}</strong>${tags}</div>` +
    (row.brief ? `<p class="family-brief">${escapeHtml(row.brief)}</p>` : "") +
    group(__("family.coresident"), coresident) +
    group(__("family.elsewhere"), elsewhere) +
    money);
}

// The homepage shows profiles read-only; editing lives in Agent Studio.
async function loadProfile() {
  if (!state.selectedAgentId) return;
  const id = state.selectedAgentId;
  const city = state.runningCity;
  const profile = await api(`/api/agents/${id}/profile`);
  if (id !== state.selectedAgentId || city !== state.runningCity) return;
  state.profileText = profile.text || "";
  if (!state.browsing) renderProfileView();
}

async function loadMemory() {
  if (!state.selectedAgentId) return;
  const id = state.selectedAgentId;
  const city = state.runningCity;
  const payload = await api(`/api/agents/${id}/memory`);
  if (id !== state.selectedAgentId || city !== state.runningCity) return;
  state.memoryPayload = payload;
  renderMemory();
}

// ------------------------------------------------------------ memory views
//
// The memory endpoint hands back raw simulator artefacts (JSON arrays, keyed
// habit tables, an episode JSONL tail and a plain-text log). The panel shows a
// human-readable rendering of each; the untouched originals stay reachable
// through the raw-data modal below.

function escapeHtml(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function textOf(value) {
  if (value == null) return "";
  if (typeof value === "string") return value.trim();
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}

function emptyHtml(text) {
  return `<p class="mem-empty">${escapeHtml(text)}</p>`;
}

function memBlock(title, bodyHtml) {
  if (!bodyHtml) return "";
  return `<section class="mem-block"><p class="mem-block-title">${escapeHtml(title)}</p>${bodyHtml}</section>`;
}

function memRow(label, valueHtml) {
  if (!valueHtml) return "";
  return `<div class="mem-row"><span class="mem-label">${escapeHtml(label)}</span><span class="mem-value">${valueHtml}</span></div>`;
}

function memChips(values, cls) {
  const list = (Array.isArray(values) ? values : [values]).map(textOf).filter(Boolean);
  if (!list.length) return "";
  const klass = cls ? ` ${cls}` : "";
  return list.map((v) => `<span class="mem-chip${klass}">${escapeHtml(v)}</span>`).join("");
}

function memBar(value) {
  const pct = Math.max(0, Math.min(1, Number(value) || 0)) * 100;
  return `<span class="mem-bar"><i style="width:${pct.toFixed(0)}%"></i></span>`
    + `<span class="mem-strength">${(Number(value) || 0).toFixed(2)}</span>`;
}

function renderMemory() {
  const payload = state.memoryPayload || {};
  renderLongTermMemory(payload.memory);
  renderStateMemory(payload);
  renderEpisodes(payload.episodes_tail);
  renderAgentLog(payload.log_tail);
}

function renderLongTermMemory(memory) {
  const items = Array.isArray(memory) ? memory : [];
  if (!items.length) {
    els.memoryView.innerHTML = gwHTML(emptyHtml(__("memory.no_long_term")));
    return;
  }
  els.memoryView.innerHTML = gwHTML(items.map((entry) => {
    const text = textOf(entry);
    // Entries are written as "[Day 2 12:00 MemoryReview] <text>".
    const match = text.match(/^\[([^\]]{1,80})\]\s*([\s\S]*)$/);
    const tag = match ? match[1] : "";
    const body = match ? match[2] : text;
    return `<div class="mem-item">${tag ? `<span class="mem-chip time">${escapeHtml(tag)}</span>` : ""}`
      + `<p>${escapeHtml(body)}</p></div>`;
  }).join(""));
}

function scheduleEntries(schedule) {
  if (Array.isArray(schedule)) {
    return schedule.map((item) => (item && typeof item === "object")
      ? { time: textOf(item.time), activity: textOf(item.activity) }
      : { time: "", activity: textOf(item) });
  }
  if (schedule && typeof schedule === "object") {
    return Object.entries(schedule).map(([time, activity]) => ({ time, activity: textOf(activity) }));
  }
  return [];
}

/* Same as above: membership, not text. The order is the display order. */
const INTENTION_KEYS = [
  "priorities", "avoidances", "growth_focus", "target_social", "target_recovery",
];

/* Which record types have a translated name. The table used to hold the
   Chinese text as well; the locale files now own every one of these, so
   keeping a second copy here only risked the two drifting apart. */
const EMPLOYMENT_RECORD_TYPES = ["job_change", "unemployment", "rehired"];

// The profile markdown carries the Day-1 job, which is exactly what stops
// being true once a 换工作/失业 event fires — so the live job comes from the
// economy state instead, together with the changes that produced it.
function employmentHtml(employment) {
  const info = (employment && typeof employment === "object") ? employment : {};
  const job = textOf(info.job);
  if (!job) return "";
  const unemployed = info.status === "unemployed";
  const statusChip = `<span class="mem-chip${unemployed ? " warn" : ""}">`
    + `${escapeHtml(unemployed ? __("memory.employment_unemployed")
      : __("memory.employment_employed"))}</span>`;

  let html = memRow(__("memory.employment_job"), escapeHtml(job) + statusChip);
  const hourly = Number(info.hourly_income) || 0;
  if (hourly > 0) {
    html += memRow(__("memory.employment_hourly"), escapeHtml(hourly.toFixed(2)));
  }
  const recovery = Number(info.recovery_days) || 0;
  if (unemployed && recovery > 0) {
    const previous = textOf(info.previous_job);
    html += memRow(
      __("memory.employment_recovery"),
      escapeHtml(__f("memory.employment_days", {days: recovery})
        + (previous ? ` · ${previous}` : "")));
  }

  const history = Array.isArray(info.history) ? info.history : [];
  html += history.slice().reverse().map((row) => {
    const label = EMPLOYMENT_RECORD_TYPES.indexOf(row.type) >= 0
      ? __(`memory.employment.${row.type}`)
      : textOf(row.type);
    const move = `${textOf(row.from_job) || "—"} → ${textOf(row.to_job)}`;
    const pay = (row.from_hourly == null || row.to_hourly == null) ? ""
      : `（${Number(row.from_hourly).toFixed(2)} → ${Number(row.to_hourly).toFixed(2)}）`;
    return `<div class="mem-item">`
      + (row.day == null ? "" : `<span class="mem-chip time">Day ${escapeHtml(row.day)}</span>`)
      + `<span class="mem-chip">${escapeHtml(label)}</span>`
      + `<p>${escapeHtml(move + pay)}</p></div>`;
  }).join("");
  return html;
}

function renderStateMemory(payload) {
  const slots = scheduleEntries(payload.schedule);
  const scheduleHtml = slots.length
    ? `<div class="mem-timeline">${slots.map((slot) => `<div class="mem-slot">`
      + `<span class="mem-slot-time">${escapeHtml(slot.time || "—")}</span>`
      + `<span class="mem-slot-activity">${escapeHtml(slot.activity)}</span></div>`).join("")}</div>`
    : "";

  const habits = (payload.habits && typeof payload.habits === "object") ? payload.habits : {};
  const habitRows = Object.entries(habits)
    .filter(([, v]) => v && typeof v === "object")
    .sort((a, b) => (Number(b[1].strength) || 0) - (Number(a[1].strength) || 0));
  const habitsHtml = habitRows.length
    ? habitRows.map(([key, habit]) => {
      const context = String(key).split("|").filter(Boolean);
      const day = habit.last_updated_day;
      return `<div class="mem-item">${memChips(context, "neutral")}`
        + `<p>${escapeHtml(textOf(habit.preferred_action))}</p>`
        + `<div class="mem-row"><span class="mem-label">${escapeHtml(__("memory.habit_strength"))}</span>`
        + `<span class="mem-value">${memBar(habit.strength)}`
        + (day == null ? "" : `<span class="mem-strength">· ${escapeHtml(__("memory.habit_updated"))} ${escapeHtml(day)}</span>`)
        + `</span></div></div>`;
    }).join("")
    : "";

  const intentions = (payload.intentions && typeof payload.intentions === "object") ? payload.intentions : {};
  const intentionRows = Object.entries(intentions).map(([key, value]) => {
    const label = INTENTION_KEYS.indexOf(key) >= 0 ? __(`memory.intent.${key}`) : key;
    if (Array.isArray(value)) return memRow(label, memChips(value, key === "avoidances" ? "warn" : ""));
    const text = textOf(value);
    return text ? memRow(label, escapeHtml(text)) : "";
  }).join("");

  const html = memBlock(__("memory.block_employment"), employmentHtml(payload.employment))
    + memBlock(__("memory.block_schedule"), scheduleHtml)
    + memBlock(__("memory.block_habits"), habitsHtml)
    + memBlock(__("memory.block_intentions"), intentionRows);
  els.stateMemoryView.innerHTML = gwHTML(html || emptyHtml(__("memory.no_state")));
}

// The episodes endpoint returns a byte tail of a JSONL file, so the first line
// is often truncated mid-object — unparseable lines are simply skipped.
function parseEpisodes(text) {
  const out = [];
  String(text || "").split("\n").forEach((line) => {
    const trimmed = line.trim();
    if (!trimmed) return;
    try {
      const parsed = JSON.parse(trimmed);
      if (parsed && typeof parsed === "object") out.push(parsed);
    } catch (_) { /* partial line from the tail cut */ }
  });
  return out;
}

const PLAN_FIELDS = ["goal", "constraint", "urge", "plan", "expected_outcome"];
const REFLECTION_FIELDS = ["result", "feeling", "lesson", "next_bias"];

function structRows(struct, known, prefix) {
  if (!struct || typeof struct !== "object") return "";
  return Object.entries(struct)
    .map(([key, value]) => memRow(enumLabel(known, prefix, key), escapeHtml(textOf(value))))
    .join("");
}

function travelHtml(travel) {
  if (!travel || typeof travel !== "object") return "";
  const bits = [];
  if (travel.mode) bits.push(textOf(travel.mode));
  if (Number(travel.distance_km)) bits.push(`${Number(travel.distance_km).toFixed(2)} km`);
  if (Number(travel.minutes)) bits.push(`${Number(travel.minutes)} min`);
  if (Number(travel.cost)) bits.push(`¥${Number(travel.cost).toFixed(2)}`);
  if (travel.status) bits.push(textOf(travel.status));
  return bits.length ? memChips(bits, "neutral") : "";
}

function deltaChips(delta) {
  if (!delta || typeof delta !== "object") return "";
  const entries = Object.entries(delta)
    .filter(([, v]) => typeof v === "number" && Math.abs(v) >= 0.005)
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))
    .slice(0, 8);
  return entries.map(([key, value]) => `<span class="mem-chip ${value >= 0 ? "up" : "down"}">`
    + `${escapeHtml(key)} ${value >= 0 ? "+" : "−"}${Math.abs(value).toFixed(2)}</span>`).join("");
}

function renderEpisodes(tailText) {
  const episodes = parseEpisodes(tailText);
  if (!episodes.length) {
    els.episodesView.innerHTML = gwHTML(emptyHtml(__("memory.no_episodes")));
    return;
  }
  // Newest first: the tail is chronological.
  els.episodesView.innerHTML = gwHTML(episodes.slice().reverse().map((ep) => {
    const when = `D${textOf(ep.day) || "?"} · ${textOf(ep.time) || "--:--"}`;
    const valence = typeof ep.valence === "number" ? ep.valence : null;
    const summary = `<summary><span class="mem-chip time">${escapeHtml(when)}</span>`
      + `<span class="ep-title">${escapeHtml(textOf(ep.final_activity) || textOf(ep.scheduled_activity))}</span>`
      + (ep.location ? `<span class="mem-chip neutral">${escapeHtml(textOf(ep.location))}</span>` : "")
      + (valence == null ? "" : `<span class="mem-chip ${valence >= 0 ? "up" : "down"}">${valence >= 0 ? "+" : "−"}${Math.abs(valence).toFixed(2)}</span>`)
      + `</summary>`;
    const body = memRow(__("memory.ep.scheduled"), escapeHtml(textOf(ep.scheduled_activity)))
      + memRow(__("memory.ep.action"), escapeHtml(textOf(ep.action)))
      + memRow(__("memory.ep.travel"), travelHtml(ep.travel))
      + memRow(__("memory.ep.env_events"), memChips(ep.env_events, "warn"))
      + memRow(__("memory.ep.life_events"), memChips(ep.life_events, "warn"))
      + memRow(__("memory.ep.partners"), memChips(ep.social_partners, "neutral"))
      + memRow(__("memory.ep.perception"), escapeHtml(textOf(ep.perception)))
      + structRows(ep.plan_struct, PLAN_FIELDS, "memory.plan.")
      + memRow(__("memory.ep.outcome"), escapeHtml(textOf(ep.outcome)))
      + structRows(ep.reflection_struct, REFLECTION_FIELDS, "memory.reflect.")
      + memRow(__("memory.ep.delta"), deltaChips(ep.delta))
      + memRow(__("memory.ep.tags"), memChips(ep.tags, "neutral"));
    return `<details class="ep-card">${summary}<div class="ep-body">${body}</div></details>`;
  }).join(""));
}

function renderAgentLog(logText) {
  const lines = String(logText || "").split("\n").filter((line) => line.trim());
  if (!lines.length) {
    els.agentLogView.innerHTML = gwHTML(emptyHtml(__("memory.no_agent_log")));
    return;
  }
  const nearBottom = els.agentLogView.scrollTop + els.agentLogView.clientHeight
    >= els.agentLogView.scrollHeight - 30;
  els.agentLogView.innerHTML = gwHTML(lines.map((line) => {
    // Simulator log lines are either "[Tag ...] body" or "Label: body".
    const bracket = line.match(/^\s*\[([^\]]{1,60})\]\s*([\s\S]*)$/);
    const labelled = bracket ? null : line.match(/^\s*([A-Za-z]{1,12}):\s*([\s\S]*)$/);
    const match = bracket || labelled;
    if (!match) return `<div class="log-line plain"><span class="log-text">${escapeHtml(line)}</span></div>`;
    return `<div class="log-line"><span class="log-tag">${escapeHtml(match[1])}</span>`
      + `<span class="log-text">${escapeHtml(match[2])}</span></div>`;
  }).join(""));
  if (nearBottom) els.agentLogView.scrollTop = els.agentLogView.scrollHeight;
}

// ------------------------------------------------------------- raw data modal

function memoryRawSources() {
  const payload = state.memoryPayload || {};
  const id = state.selectedAgentId || 0;
  return [
    {
      key: "long_term",
      label: __("memory.long_term"),
      format: "JSON",
      filename: `agent_${id}.json`,
      mime: "application/json;charset=utf-8",
      text: JSON.stringify(payload.memory || [], null, 2),
    },
    {
      key: "state",
      label: __("memory.schedule"),
      format: "JSON",
      filename: `agent_${id}_state_memory.json`,
      mime: "application/json;charset=utf-8",
      text: JSON.stringify({
        schedule: payload.schedule || {},
        habits: payload.habits || {},
        intentions: payload.intentions || {},
      }, null, 2),
    },
    {
      key: "episodes",
      label: __("memory.recent_episodes"),
      format: "JSONL",
      filename: `agent_${id}_episodes.jsonl`,
      mime: "application/x-ndjson;charset=utf-8",
      text: payload.episodes_tail || "",
    },
    {
      key: "log",
      label: __("memory.agent_log"),
      format: "TEXT",
      filename: `agent_${id}.log`,
      mime: "text/plain;charset=utf-8",
      text: payload.log_tail || "",
    },
    {
      key: "all",
      label: __("raw.all"),
      format: "JSON",
      filename: `agent_${id}_memory_payload.json`,
      mime: "application/json;charset=utf-8",
      text: JSON.stringify(payload, null, 2),
    },
  ];
}

function currentRawSource() {
  const sources = memoryRawSources();
  return sources.find((s) => s.key === state.rawSourceKey) || sources[0];
}

function renderRawModal() {
  const sources = memoryRawSources();
  els.rawModalTabs.innerHTML = gwHTML(sources.map((source) => `<button type="button" class="raw-modal-tab`
    + `${source.key === state.rawSourceKey ? " active" : ""}" data-raw-tab="${source.key}">`
    + `${escapeHtml(source.label)}</button>`).join(""));
  const active = currentRawSource();
  els.rawModalBody.textContent = active.text || __("raw.empty");
  const chars = (active.text || "").length;
  els.rawModalMeta.textContent = `${active.filename} · ${active.format} · ${chars.toLocaleString()} chars`;
  els.rawDownloadBtn.disabled = !chars;
  els.rawCopyBtn.disabled = !chars;
}

function openRawModal(sourceKey) {
  if (!state.memoryPayload) {
    message(__("raw.no_data"), "error");
    return;
  }
  if (sourceKey) state.rawSourceKey = sourceKey;
  renderRawModal();
  els.rawModal.hidden = false;
}

function closeRawModal() {
  els.rawModal.hidden = true;
}

function downloadText(filename, text, mime) {
  const url = URL.createObjectURL(new Blob([text], { type: mime || "text/plain;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = gwURL(url);
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function runSimulation(reset = false) {
  if (reset && !window.confirm(__("sim.reset_confirm"))) return;
  message(__(reset ? "sim.resetting" : "sim.starting"));
  const payload = { reset, config: configPayloadFromForm() };
  const launched = await api("/api/run/start", { method: "POST", body: JSON.stringify(payload) });
  window.GAWorldRecap?.expect(launched.simulation_id);
  // A new run truncates the log file, so the offset we hold no longer maps to
  // anything — drop it and let the next poll reload from the top.
  resetRunLog();
  state.follow = true;
  await refreshStatus();
  if (state.status?.running) message(__("sim.started_following"));
  else message(els.runStatusBadge.textContent);
  // Start writes the submitted config too, including a changed city.
  await reloadSavedSetup();
}

// 定时运行: hand the server the wall clock and the current form config, and let
// its timer start the run — the page does not have to stay open.
async function scheduleSimulation() {
  const at = els.scheduleAtInput.value;
  if (!at) {
    message(__("sim.schedule_pick_time"), "error");
    return;
  }
  const payload = { at, reset: false, config: configPayloadFromForm() };
  const status = await api("/api/run/schedule", { method: "POST", body: JSON.stringify(payload) });
  message(window.__f("sim.scheduled", { at: status.scheduled_at || at }));
  await refreshStatus();
}

async function cancelScheduledSimulation() {
  await api("/api/run/schedule/cancel", { method: "POST", body: "{}" });
  message(__("sim.schedule_cancelled"));
  await refreshStatus();
}

async function stopSimulation() {
  if (!state.status || state.status.starting) return;
  if (state.status.foreign_pid && !window.confirm(__("sim.external_confirm"))) return;
  const queued = Boolean(state.status?.queued);
  await api("/api/run/stop", { method: "POST", body: "{}" });
  message(__(queued ? "sim.queue_removed" : "sim.stopped"));
  await refreshStatus();
}

// 放假: 与运行时协作。当仿真没在跑时点击会收到 4xx,
// dashboard 已经在 message 里把它翻译成人话。
async function startHoliday() {
  const raw = els.holidayDaysInput.value;
  const days = parseInt(raw, 10);
  if (!Number.isFinite(days) || days < 1) {
    message(__("holiday.invalid_days"), "error");
    return;
  }
  try {
    await api("/api/interventions/start_holiday", {
      method: "POST",
      body: JSON.stringify({ days }),
    });
    message(window.__f("holiday.started", { days }), "info");
    await refreshHolidayStatus();
  } catch (err) {
    message(err.message || __("holiday.start_failed"), "error");
  }
}

async function endHoliday() {
  try {
    await api("/api/interventions/end_holiday", {
      method: "POST",
      body: JSON.stringify({}),
    });
    message(__("holiday.ended"), "info");
    await refreshHolidayStatus();
  } catch (err) {
    message(err.message || __("holiday.end_failed"), "error");
  }
}

async function refreshHolidayStatus() {
  // 与仿真状态分离轮询，放假结束由控制器审计,这只是顶部状态条。
  try {
    const data = await api("/api/interventions");
    const applied = Array.isArray(data.applied) ? data.applied : [];
    const lastStart = applied.find((row) => row && row.kwargs && row.kwargs.days);
    if (lastStart) {
      els.holidayStatusBadge.hidden = false;
      els.holidayStatusBadge.textContent = `🎉 放假 ${lastStart.kwargs.days} 天`;
      els.endHolidayBtn.hidden = false;
    } else {
      els.holidayStatusBadge.hidden = true;
      els.endHolidayBtn.hidden = true;
    }
  } catch (_) {
    // 仿真实时轮询失败是常见路径(机器人在 CLI 跑),这里静默吞掉,
    // 状态条保持隐藏。
  }
}

function resetRunLog() {
  state.runLog = { text: "", offset: null, size: 0, skipped: 0 };
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

// The status poll ships only the bytes appended since our offset, so the panel
// accumulates the full log instead of the trailing window it used to show.
function applyRunLog(status) {
  const text = status.log_tail || "";
  if (status.log_append) {
    if (text) state.runLog.text += text;
  } else {
    state.runLog.text = text;
    // Only a full reload can drop the head of the log, so the notice about it
    // survives the appends that follow.
    state.runLog.skipped = Number(status.log_skipped_bytes || 0);
  }
  state.runLog.offset = Number(status.log_offset || 0);
  state.runLog.size = Number(status.log_size || 0);
  setLogText(els.runLogBox, state.runLog.text || __("run_log.no_log"));
  renderRunLogMeta();
}

function renderRunLogMeta() {
  const { text, size, skipped } = state.runLog;
  if (!size) {
    els.runLogMeta.textContent = "";
    return;
  }
  const lines = text ? text.replace(/\n$/, "").split("\n").length : 0;
  const parts = [window.__f("run_log.meta", { lines, size: formatBytes(size) })];
  if (skipped) parts.push(window.__f("run_log.truncated", { size: formatBytes(skipped) }));
  els.runLogMeta.textContent = parts.join(" · ");
}

function exportRunLog() {
  if (!state.runLog.size) {
    message(__("run_log.no_log"), "error");
    return;
  }
  // The server streams the untruncated log as Markdown and names the file via
  // Content-Disposition, so nothing has to be buffered in the page.
  const link = document.createElement("a");
  link.href = gwURL("/api/run/log/export");
  document.body.appendChild(link);
  link.click();
  link.remove();
  message(__("run_log.exported"));
}

const studioRunQuery = new URLSearchParams(window.location.search);
const studioRunId = Number(studioRunQuery.get("studioRun"));
let studioRunStartedAt = studioRunQuery.get("startedAt");

function updateStudioRunNotice(status) {
  if (!studioRunId) return;
  const notice = document.getElementById("studioRunNotice");
  const wasHidden = notice.hidden;
  const ids = state.config?.agent_ids || [];
  const agent = state.agents.find(row => Number(row.id) === studioRunId);
  const sameScope = ["world", "city"].every(key =>
    !studioRunQuery.has(key) || studioRunQuery.get(key) === state.residentScope?.[key]);
  const startedAt = !status.queued && !status.starting && status.started_at;
  const sameRun = !studioRunStartedAt || studioRunStartedAt === startedAt;
  notice.hidden = !agent || ids.length !== 1 || Number(ids[0]) !== studioRunId || !sameScope || !sameRun;
  if (notice.hidden) return;
  if (startedAt) studioRunStartedAt = startedAt;
  let key;
  if (status.queued) key = "sim.studio_run_queued";
  else if (status.start_error) key = "sim.studio_run_failed";
  else if (status.running) key = "sim.studio_run_started";
  else if (status.starting) key = "sim.studio_run_starting";
  else if (status.stopped) { notice.hidden = true; return; }
  else if (status.returncode != null) key = status.returncode === 0 ? "sim.studio_run_done" : "sim.studio_run_failed";
  else { notice.hidden = true; return; }
  const label = notice.querySelector('[role="status"]');
  const text = __f(key, { name: agent.name, id: studioRunId, position: status.queued });
  if (label.textContent !== text) label.textContent = text;
  if (wasHidden && !window.frameElement?.hidden && document.activeElement === document.body) {
    label.focus({ preventScroll: true });
  }
}

async function refreshStatus() {
  const request = ++state.statusRequest;
  const offset = state.runLog.offset;
  let status;
  try {
    const query = offset == null ? "" : `log_offset=${offset}`;
    const params = [query, window.GAWorldRecap?.cursor()].filter(Boolean).join("&");
    status = await api(`/api/run/status${params ? "?" + params : ""}`);
  } catch (error) {
    if (request !== state.statusRequest) return;
    state.status = null;
    els.runStatusBadge.textContent = __("sim.status_error");
    els.runStatusBadge.className = "status-badge error";
    syncRunButtons();
    throw error;
  }
  if (request !== state.statusRequest) return;
  const view = RunSetup.runState(status);
  state.status = status;
  state.running = Boolean(view.active);
  window.GAWorldRecap?.observe(status, state.config);
  updateStudioRunNotice(status);
  if (status.scheduled_at && status.scheduled_at !== state.scheduledAt) {
    document.getElementById("runOptions").open = true;
    els.scheduleAtInput.value = status.scheduled_at.replace(" ", "T");
  }
  state.scheduledAt = status.scheduled_at || null;
  syncRunButtons();
  const badge = view.params ? __f(view.key, view.params) : __(view.key);
  if (els.runStatusBadge.textContent !== badge) els.runStatusBadge.textContent = badge;
  els.runStatusBadge.className = "status-badge " + (view.tone || "");
  // A timer that fired but could not start the run reports once, here.
  if (status.schedule_error && status.schedule_error !== state.scheduleError) {
    message(window.__f("sim.schedule_failed", { error: status.schedule_error }), "error");
  }
  state.scheduleError = status.schedule_error || null;
  if (status.start_error && status.start_error !== state.startError) {
    message(window.__f("sim.start_failed", { error: status.start_error }), "error");
  }
  state.startError = status.start_error || null;
  applyRunLog(status);
  // Holiday badge: read from the controller's applied audit. Safe to call
  // even when the sim isn't running — refreshHolidayStatus swallows the error.
  refreshHolidayStatus();
}

// The simulator only rewrites simulation_trace.json every N frames but
// updates latest_frame.json on every step, so a live view has to merge both.
function allFrames() {
  const traceFrames = state.trace && Array.isArray(state.trace.frames) ? state.trace.frames : [];
  if (!state.liveFrames.size) return traceFrames;
  const lastFlushed = traceFrames.length
    ? Number(traceFrames[traceFrames.length - 1].index ?? traceFrames.length - 1)
    : -1;
  const extra = Array.from(state.liveFrames.values())
    .filter((frame) => Number(frame.index) > lastFlushed)
    .sort((a, b) => Number(a.index) - Number(b.index));
  return traceFrames.concat(extra);
}

// Share a slow poll with manual refreshes. A late response must never rewind
// the cursor or put an old run's live frames back on the map.
function loadTrace() {
  if (!state.traceRequest) {
    const generation = state.traceGeneration;
    state.traceRequest = refreshTrace(generation).finally(() => {
      if (generation === state.traceGeneration) state.traceRequest = null;
    });
  }
  return state.traceRequest;
}

function traceId(trace) {
  return trace?.meta?.run_id || trace?.meta?.generated_at || null;
}

async function refreshTrace(generation) {
  let payload;
  try {
    payload = await api("/api/trace/data");
  } catch (error) {
    if (generation !== state.traceGeneration) return false;
    // Keep the last usable frame and the cursor. A failed fetch is different
    // from a successful response for a run with no frames yet.
    state.traceError = error.message;
    if (!currentFrame()) renderTrace();
    else setTraceStatus("");
    return false;
  }
  if (generation !== state.traceGeneration) return false;
  state.traceError = "";
  const trace = payload.trace || {};
  if (Array.isArray(trace.agents)) {
    trace.agents = trace.agents.map(agent => ({ ...agent, avatar_path: getAgentAvatarPath(agent.id) }));
  }
  const runId = traceId(trace);
  if (runId !== state.traceRunId) {
    stopPlayback();
    state.traceRunId = runId;
    state.sceneChoice = null;
    state.liveFrames.clear();
    state.frameIndex = 0;
    state.follow = true;
    state.avatarCache.clear();
    renderSimRoster();
  }
  const selectedIndex = !state.follow ? currentFrame()?.index : null;
  state.trace = trace;
  // The two files are replaced independently, with the base trace first.
  const latest = payload.latest || {};
  const latestId = traceId(latest);
  const frame = latest.frame;
  if ((!latestId || latestId === runId) && frame?.index != null && Array.isArray(frame.agents)) {
    state.liveFrames.set(Number(frame.index), frame);
  } else if (!trace.frames?.length) {
    state.liveFrames.clear();
  }
  const traceFrames = Array.isArray(state.trace.frames) ? state.trace.frames : [];
  const lastFlushed = traceFrames.length
    ? Number(traceFrames[traceFrames.length - 1].index ?? traceFrames.length - 1)
    : -1;
  Array.from(state.liveFrames.keys()).forEach((key) => {
    if (key <= lastFlushed) state.liveFrames.delete(key);
  });
  const frames = allFrames();
  // A trace flush can fill gaps between live frames. Keep the selected
  // simulation frame even if its position on the slider changed.
  const selected = selectedIndex == null ? -1 : frames.findIndex(item => item.index === selectedIndex);
  if (state.follow) state.frameIndex = Math.max(0, frames.length - 1);
  else if (selected >= 0) state.frameIndex = selected;
  else state.frameIndex = Math.max(0, Math.min(state.frameIndex, frames.length - 1));
  renderTrace();
  return true;
}

function setTraceStatus(status) {
  const text = state.traceError ? __("trace.load_failed") + ": " + state.traceError : status;
  if (els.traceStatus.textContent !== text) els.traceStatus.textContent = text;
}

function currentFrame() {
  return allFrames()[state.frameIndex] || null;
}

function stopPlayback() {
  window.clearInterval(state.playbackTimer);
  state.playbackTimer = null;
}

function syncTimeline(count) {
  const last = Math.max(0, count - 1);
  if (state.frameIndex >= last || state.follow) stopPlayback();
  const playing = state.playbackTimer !== null;
  const playKey = playing ? "trace.pause" : "trace.play";
  els.framePlay.disabled = count < 2;
  els.framePlay.dataset.i18nAria = playKey;
  els.framePlay.title = __(playKey);
  els.framePlay.setAttribute("aria-label", els.framePlay.title);
  els.framePlay.setAttribute("aria-pressed", String(playing));
  els.framePrev.disabled = state.frameIndex <= 0;
  els.frameNext.disabled = state.frameIndex >= last;
  els.framePosition.textContent = `${count ? state.frameIndex + 1 : 0} / ${count}`;
  els.timelineSlider.disabled = count < 2;
  els.timelineSlider.max = String(last);
  els.timelineSlider.value = String(state.frameIndex);
  els.timelineSlider.setAttribute("aria-valuetext", els.framePosition.textContent);
  els.followLatestInput.checked = state.follow;
}

function seekFrame(index) {
  stopPlayback();
  const last = Math.max(0, allFrames().length - 1);
  state.frameIndex = Math.max(0, Math.min(last, index));
  // Manually returning to the end resumes live tracking.
  state.follow = state.frameIndex === last;
  renderTrace();
}

function bindTimeline() {
  // These values are rendered from the frame, including on locale changes.
  // A form label refresh must not replace them with their empty placeholders.
  [els.frameTitle, els.timelineLabel, els.latestFrameBox].forEach(el => el.removeAttribute("data-i18n"));
  els.framePrev.addEventListener("click", () => seekFrame(state.frameIndex - 1));
  els.frameNext.addEventListener("click", () => seekFrame(state.frameIndex + 1));
  els.timelineSlider.addEventListener("input", () => seekFrame(Number(els.timelineSlider.value)));
  els.followLatestInput.addEventListener("change", () => {
    stopPlayback();
    state.follow = els.followLatestInput.checked;
    if (state.follow) state.frameIndex = Math.max(0, allFrames().length - 1);
    renderTrace();
  });
  els.framePlay.addEventListener("click", () => {
    if (state.playbackTimer !== null) {
      stopPlayback();
    } else {
      state.follow = false;
      if (state.frameIndex >= allFrames().length - 1) state.frameIndex = 0;
      state.playbackTimer = window.setInterval(() => {
        state.frameIndex++;
        renderTrace();
      }, 1000);
    }
    renderTrace();
  });
  // A hidden console iframe still has a visible document. Pause for either
  // kind of navigation and fetch the current trace when the user returns.
  function visibilityChanged() {
    if (document.hidden || window.frameElement?.hidden) {
      stopPlayback();
      syncTimeline(allFrames().length);
    } else if (state.pollTimer !== null) {
      loadTrace().catch(() => {});
    }
  }
  document.addEventListener("visibilitychange", visibilityChanged);
  if (window.frameElement) {
    new MutationObserver(visibilityChanged).observe(window.frameElement, { attributeFilter: ["hidden"] });
  }
}

function renderTrace() {
  const frames = allFrames();
  const frame = frames[state.frameIndex] || null;
  syncTimeline(frames.length);
  renderSceneResident(frame);
  const hasNodes = Boolean(state.trace?.map?.nodes?.length);
  const empty = !frame && !hasNodes;
  els.scenePlaceholder.parentElement.classList.toggle("is-empty", empty);
  const unavailable = empty && state.traceError;
  const placeholder = unavailable ? "trace.load_failed" : !empty ? "trace.basemap"
    : state.running ? "trace.preparing" : "trace.empty";
  const note = unavailable ? "trace.retry_note" : empty ? "trace.empty_note" : "trace.basemap_note";
  document.getElementById("scenePlaceholderTitle").textContent = __(placeholder);
  document.getElementById("scenePlaceholderNote").textContent = __(note);
  if (!frame) {
    els.frameTitle.textContent = __("trace.not_loaded");
    els.timelineLabel.textContent = __("trace.no_frames");
    els.latestFrameBox.textContent = __("trace.no_current_frame");
    syncSceneMode(null);
    // No agent frames yet — but if the trace already carries the map, draw it
    // (terrain + nodes) instead of a blank placeholder, so the city map is
    // visible as soon as a run starts, before any frame is produced.
    if (hasNodes) {
      drawMap([]);
    } else {
      drawEmptyMap();
    }
    renderHomePanel();
    // A running simulation has not produced a frame yet — say so, instead of
    // leaving the panel looking like a broken run.
    setTraceStatus(state.running
      ? __("trace.preparing")
      : __(state.trace && state.trace.meta ? "trace.initialized" : "trace.waiting_data"));
    return;
  }
  renderSelectedAgentAvatar();
  // The start-positions frame is a preview, not a moment in the simulation.
  const isStartFrame = frame.phase === "init";
  els.frameTitle.textContent = isStartFrame ? __("trace.start_positions")
    : [__f("results.day", { day: frame.day }), frame.time].filter(Boolean).join(" · ");
  const finished = state.trace.meta && state.trace.meta.finished;
  const traceFrameCount = Array.isArray(state.trace.frames) ? state.trace.frames.length : 0;
  const liveCount = frames.length - traceFrameCount;
  const live = liveCount > 0 ? __f("trace.live_frames", { count: liveCount }) : "";
  const status = finished ? __("trace.completed") : state.running ? __("trace.writing") : "";
  setTraceStatus([__f("trace.frames", { count: frames.length }) + live, status].filter(Boolean).join(" · "));
  els.timelineLabel.textContent = isStartFrame
    ? __("trace.start_positions")
    : `${frame.date || ""} ${frameWeekday(frame)} ${frame.time || ""}`.trim();
  els.latestFrameBox.textContent = JSON.stringify(frame, null, 2);
  drawMap(frames.slice(0, state.frameIndex + 1));
  syncSceneMode(frame);
  renderHomePanel();
}

/**
 * The view follows the resident: at home the indoor mode shows their own
 * flat (the rooms they move through), out of the house the city map does.
 * A manual choice on the mode buttons wins until another resident is picked.
 */
function syncSceneMode(frame) {
  if (!indoorView || state.sceneMode !== "auto" || indoorView.pinned) return;
  const agents = (frame && Array.isArray(frame.agents)) ? frame.agents : [];
  const selected = agents.find((a) => Number(a.agent_id) === Number(state.selectedAgentId));
  const atHome = GAWorldIndoor.homeRoomOf(selected) && !GAWorldIndoor.isTravelling(selected);
  const mode = atHome ? "indoor" : "city";
  if (indoorView.mode !== mode) indoorView.setMode(mode);
}

/** The frame's weekday, in the reader's language.
 *
 * The backend ships `weekday` already written out in Chinese ("周二"), so the
 * timeline label read "2043-02-17 周二" in English mode. The date itself is
 * locale-neutral, so derive the weekday from it and keep the server's string
 * only as a fallback for frames that carry no date.
 */
function frameWeekday(frame) {
  if (!frame.date) return frame.weekday || "";
  const parsed = new Date(frame.date);
  if (isNaN(parsed.getTime())) return frame.weekday || "";
  const locale = typeof window.getLocale === "function" ? window.getLocale() : "zh-CN";
  return parsed.toLocaleDateString(locale, { weekday: "short", timeZone: "UTC" });
}

function drawEmptyMap() {
  if (mapView.trace) mapView.setTrace(null);
  mapView.renderEmpty(__("trace.waiting"));
  if (indoorView) {
    indoorView.setTrace(null);
    indoorView.render(null);
  }
}

// The terrain map (baked tiles, place markers, LOD landmark labels, agent
// trails, large avatars, zoom/pan) is rendered by the shared CityMapView
// module (site/dashboard/citymap-view.js) — the same renderer the simviz replay
// tab uses, so the two views stay identical.
function drawMap(framesUpTo) {
  // setTrace rebuilds and recentres the basemap. Keep the static run layer
  // across polls and scrubs without retaining a second copy of every frame.
  const { map, agents, meta } = state.trace;
  if (!state.traceRunId || traceId(mapView.trace) !== state.traceRunId ||
      mapView.hasMap() !== Boolean(map?.nodes?.length)) {
    mapView.setTrace({ map, agents, meta });
  }
  mapView.render(framesUpTo);
  if (indoorView) {
    indoorView.setTrace(state.trace);
    indoorView.render(framesUpTo[framesUpTo.length - 1] || null);
  }
}

// The current trace can be from an earlier run. Only allow a profile jump
// when the resident belongs to the running city and exists in the roster.
function canInspect(id) {
  return !state.browsing && state.agents.some(agent => Number(agent.id) === Number(id));
}

function inspectResident(id) {
  if (canInspect(id)) {
    state.sceneChoice = null;
    selectAgent(id);
  }
}

function renderSceneResident(frame) {
  const people = Array.isArray(frame?.agents) ? frame.agents : [];
  els.sceneResident.hidden = !people.length;
  document.getElementById("previewCityNote").hidden = !state.browsing;
  if (!people.length) return;
  const signature = JSON.stringify(people.map(person => [person.agent_id, person.name]));
  if (signature !== state.sceneRoster) {
    state.sceneRoster = signature;
    els.sceneAgent.replaceChildren(...people.map(person =>
      new Option(person.name || "#" + person.agent_id, person.agent_id)));
  }
  const person = people.find(item => String(item.agent_id) === state.sceneChoice)
    || people.find(item => Number(item.agent_id) === Number(state.selectedAgentId)) || people[0];
  els.sceneAgent.value = String(person.agent_id);
  const place = person.resolved_location || person.location;
  const activity = person.activity || person.action || person.scheduled_activity;
  const detail = [place, activity].filter(item => typeof item === "string" && item.trim()).join(" · ");
  els.sceneDetail.textContent = detail || AgentThought.thoughtOf(person);
  els.focusProfile.hidden = !canInspect(person.agent_id);
}

function setupMapInteractions() {
  // MapLibre also needs a resize when the sidebar changes width without a
  // window resize, and when we return to a previously hidden tab.
  if (window.ResizeObserver && mapView.host) {
    new ResizeObserver(() => {
      if (mapView.host.clientWidth) mapView.map?.resize();
    }).observe(mapView.host);
  }
  els.sceneAgent.addEventListener("change", () => {
    const id = els.sceneAgent.value;
    state.sceneChoice = id;
    if (canInspect(id)) inspectResident(id);
    renderSceneResident(currentFrame());
  });
  els.focusProfile.addEventListener("click", () => {
    inspectResident(els.sceneAgent.value);
    els.agentSelect.focus({ preventScroll: true });
    els.agentSelect.closest(".panel").scrollIntoView({ block: "start" });
  });
}

async function fosExport() {
  const hint = els.fosHintInput.value.trim() || null;
  const english = els.fosEnglishCheckbox.checked;
  const payload = { hint, english };
  const result = await api("/api/fos-export", { method: "POST", body: JSON.stringify(payload) });
  if (!result.prompt?.trim()) throw new Error(__("fos_export.empty"));
  els.fosOutputBox.removeAttribute("data-i18n");
  els.fosOutputBox.textContent = [result.summary, result.prompt].filter(Boolean).join("\n\n");
  els.fosCopyBtn.disabled = false;
  els.fosDownloadBtn.disabled = false;
}

function openResidentInterview() {
  if (!state.selectedAgentId || state.browsing || !state.residentScope) return;
  const query = new URLSearchParams({ ...state.residentScope, agent: state.selectedAgentId, view: "interview" });
  window.top.location.href = gwURL("/console#studio?" + query);
}

let collapsibleSeq = 0;

/** Name a panel's collapse button after the panel it collapses.
 *
 * The label was hardcoded Chinese, so English readers heard "折叠 / 展开"; and
 * nine identically-named buttons gave a screen-reader user no way to tell
 * which panel each one belonged to. Re-run on locale-changed, since __()
 * echoes the key back until the locale file lands.
 */
function labelCollapseToggle(chevron, head) {
  const title = head.querySelector("h2");
  const name = (title && title.textContent.trim()) || "";
  const label = __("btn.collapse_panel");
  chevron.setAttribute("aria-label", name ? `${label}: ${name}` : label);
}

function relabelCollapseToggles() {
  document.querySelectorAll(".panel.collapsible").forEach((panel) => {
    const head = panel.querySelector(".section-head");
    const chevron = head && head.querySelector(".collapse-toggle");
    if (chevron) labelCollapseToggle(chevron, head);
  });
}

function initCollapsibles() {
  document.querySelectorAll(".panel.collapsible").forEach((panel) => {
    const head = panel.querySelector(".section-head");
    if (!head || head.__collapseWired) return;
    head.__collapseWired = true;
    const chevron = document.createElement("button");
    chevron.type = "button";
    chevron.className = "collapse-toggle";
    labelCollapseToggle(chevron, head);
    // The button controls the panel, so say which element that is.
    if (!panel.id) panel.id = `panel-${++collapsibleSeq}`;
    chevron.setAttribute("aria-controls", panel.id);
    const host = head.querySelector(".head-actions") || head;
    host.appendChild(chevron);
    const sync = () => chevron.setAttribute("aria-expanded", String(!panel.classList.contains("is-collapsed")));
    sync();
    head.addEventListener("click", (e) => {
      const t = e.target;
      if (t !== chevron && t.closest && t.closest("button, a, select, input, textarea, .help-tip")) return;
      panel.classList.toggle("is-collapsed");
      sync();
    });
  });
}

function initFrameJson() {
  const box = document.querySelector(".frame-json");
  if (!box) return;
  const toggle = box.querySelector(".frame-json-toggle");
  if (!toggle || toggle.__wired) return;
  toggle.__wired = true;
  toggle.addEventListener("click", (e) => {
    if (e.target.closest(".help-tip")) return;
    box.classList.toggle("is-collapsed");
  });
}

function bindEvents() {
  initCollapsibles();
  function showLog() {
    const panel = els.runLogBox.closest(".panel");
    const toggle = panel.querySelector(".collapse-toggle");
    if (panel.classList.contains("is-collapsed")) toggle.click();
    toggle.focus();
    panel.scrollIntoView({ block: "start" });
  }
  document.getElementById("showStudioRunLog").addEventListener("click", showLog);
  document.getElementById("showRunLog").addEventListener("click", showLog);
  document.getElementById("lastRunRecap").addEventListener("click", () => window.GAWorldRecap?.reopen());
  if (studioRunId) window.GAWorldRecap?.expect(studioRunQuery.get("simulationId"));
  initFrameJson();
  syncRunButtons();
  els.rosterMode.addEventListener("change", changeRosterMode);
  els.discardSetup.addEventListener("click", () => {
    restoreSetup();
    exitCityBrowse();
    els.citySelect.focus();
  });
  const toolbar = document.querySelector(".toolbar");
  for (const field of [els.rosterMode, els.agentIdsInput, els.citySelect]) {
    field.addEventListener("input", () => showRosterNotice());
  }
  toolbar.addEventListener("input", syncRunButtons);
  toolbar.addEventListener("change", syncRunButtons);
  els.timeStepInput.addEventListener("blur", syncRunButtons);
  els.secondsPerDayInput.addEventListener("blur", syncRunButtons);
  if (els.citySelect) {
    els.citySelect.addEventListener("change", () => {
      handleCitySelectionChange().catch((error) => message(error.message, "error"));
    });
  }
  // applyTranslations() rewrites the Agent IDs placeholder from
  // data-i18n-placeholder, and the console's cross-frame locale sync fires it
  // *after* loadConfig — so re-assert the per-city range once it has run.
  document.addEventListener("locale-changed", () => {
    if (state.rosterNotice) showRosterNotice(state.rosterNotice.key, state.rosterNotice.params);
    if (!state.config) return;
    renderCityChoices(state.config.cities || [], els.citySelect.value);
    for (const el of [els.defaultProviderSelect, els.scheduleProviderSelect]) {
      fillProviderSelect(el, state.config.llm?.providers || [], el.value);
    }
    syncRunButtons();
  });
  els.stepUnitSelect.addEventListener("change", onStepUnitChanged);
  els.fastForwardInput.addEventListener("change", onFastForwardChanged);
  runAction(els.saveConfigBtn, saveConfig, "btn.saving", "保存中…");
  runAction(els.runBtn, () => runSimulation(false), "btn.starting", "启动中…");
  runAction(els.scheduleRunBtn, scheduleSimulation, "btn.scheduling", "定时中…");
  runAction(els.cancelScheduleBtn, cancelScheduledSimulation, "btn.cancelling", "取消中…");
  runAction(els.resetRunBtn, () => runSimulation(true), "btn.starting", "启动中…");
  runAction(els.stopBtn, stopSimulation, "btn.stopping", "停止中…");
  els.startHolidayBtn.addEventListener("click", withBusy(els.startHolidayBtn, startHoliday, "btn.starting", "启动中…"));
  els.endHolidayBtn.addEventListener("click", withBusy(els.endHolidayBtn, endHoliday, "btn.stopping", "停止中…"));
  els.reloadTraceBtn.addEventListener("click", withBusy(els.reloadTraceBtn, async () => {
    if (await loadTrace()) message(__("msg.trace_refreshed"));
    else message(els.traceStatus.textContent, "error");
  }, "btn.reloading", "刷新中…"));
  els.reloadStatusBtn.addEventListener("click", withBusy(els.reloadStatusBtn, async () => {
    // An explicit refresh reloads the whole log, so a panel that missed polls
    // (or a log rotated behind our back) recovers.
    resetRunLog();
    await refreshStatus();
    message(__("msg.status_refreshed"));
  }, "btn.reloading", "刷新中…"));
  els.exportRunLogBtn.addEventListener("click", exportRunLog);
  els.agentSelect.addEventListener("change", () => {
    if (state.browsing) {
      browseCityAgent(els.citySelect.value, els.agentSelect.value).catch((error) => message(error.message, "error"));
    } else {
      selectAgent(els.agentSelect.value);
    }
  });
  if (els.simRosterList) {
    els.simRosterList.addEventListener("click", (event) => {
      const chip = event.target.closest(".roster-chip");
      if (chip) selectAgent(chip.dataset.agentId);
    });
  }
  els.agentIdsInput.addEventListener("input", refreshAgentOptionLabels);
  els.randomnessInput.addEventListener("input", () => {
    els.randomnessValue.textContent = Number(els.randomnessInput.value).toFixed(2);
  });
  els.routineRandomnessInput.addEventListener("input", () => {
    els.routineRandomnessValue.textContent = Number(els.routineRandomnessInput.value).toFixed(2);
  });
  if (els.toggleSimBtn) els.toggleSimBtn.addEventListener("click", toggleSelectedAgentInSim);
  els.refreshAgentBtn.addEventListener("click", withBusy(els.refreshAgentBtn, async () => {
    if (state.browsing) {
      await browseCityAgent(els.citySelect.value, els.agentSelect.value);
    } else {
      await loadProfile();
    }
    message(__("msg.profile_refreshed"));
  }, "btn.reloading", "刷新中…"));
  if (els.refreshFamilyBtn) {
    els.refreshFamilyBtn.addEventListener("click", withBusy(els.refreshFamilyBtn, async () => {
      await loadFamily();
      message(__("msg.family_refreshed"));
    }, "btn.reloading", "刷新中…"));
  }
  // The home card is rendered inside the indoor mode, so its refresh button
  // lives in a container that is rebuilt on every render — listen on the
  // pane and delegate.
  if (els.indoorView) {
    indoorView.select.addEventListener("change", () => renderHomePanel());
    els.indoorView.addEventListener("click", (event) => {
      const trigger = event.target.closest('[data-action="refresh-home"]');
      if (!trigger) return;
      event.preventDefault();
      loadHome().then(() => message(__("msg.home_refreshed", "居家模式已刷新")));
    });
  }
  // A click on 城市地图 / 室内模式 overrides the automatic switch.
  const sceneButtons = document.querySelectorAll("[data-scene-mode]");
  sceneButtons.forEach((button) => {
    button.addEventListener("click", () => {
      state.sceneMode = button.dataset.sceneMode === "indoor" ? "indoor" : "city";
    });
  });
  els.reloadMemoryBtn.addEventListener("click", withBusy(els.reloadMemoryBtn, async () => {
    await loadMemory();
    if (!els.rawModal.hidden) renderRawModal();
    message(__("msg.memory_refreshed"));
  }, "btn.reloading", "刷新中…"));
  els.rawMemoryBtn.addEventListener("click", () => openRawModal(state.rawSourceKey));
  document.querySelectorAll("[data-raw-open]").forEach((btn) => {
    btn.addEventListener("click", () => openRawModal(btn.getAttribute("data-raw-open")));
  });
  els.rawModal.addEventListener("click", (event) => {
    if (event.target.closest("[data-raw-close]")) { closeRawModal(); return; }
    const tab = event.target.closest("[data-raw-tab]");
    if (tab) {
      state.rawSourceKey = tab.getAttribute("data-raw-tab");
      renderRawModal();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !els.rawModal.hidden) closeRawModal();
  });
  els.rawCopyBtn.addEventListener("click", () => {
    const source = currentRawSource();
    if (!source.text) return;
    navigator.clipboard.writeText(source.text)
      .then(() => message(__("raw.copied")))
      .catch(() => message(__("raw.copy_failed"), "error"));
  });
  els.rawDownloadBtn.addEventListener("click", () => {
    const source = currentRawSource();
    if (!source.text) return;
    downloadText(source.filename, source.text, source.mime);
    message(`${source.filename} ${__("raw.downloaded")}`);
  });
  els.interviewBtn.addEventListener("click", openResidentInterview);
  els.reloadLifeEventsBtn.addEventListener("click", withBusy(els.reloadLifeEventsBtn, async () => {
    await loadLifeEvents();
    await loadLifeEventCandidates(true);
    message(__("msg.life_events_refreshed"));
  }, "btn.reloading", "刷新中…"));
  els.fosExportBtn.addEventListener("click", () => withBusy(els.fosExportBtn, () => fosExport().catch((error) => message(error.message, "error")), "fos_export.generating", "FOS prompt 生成中...")());
  els.fosCopyBtn.addEventListener("click", () => {
    const text = els.fosOutputBox.textContent;
    if (!navigator.clipboard) return message(__("raw.copy_failed"), "error");
    navigator.clipboard.writeText(text)
      .then(() => message(__("research.sg_copied")))
      .catch(() => message(__("raw.copy_failed"), "error"));
  });
  els.fosDownloadBtn.addEventListener("click", () => {
    const text = els.fosOutputBox.textContent;
    const blob = new Blob([text], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = gwURL(url);
    const stamp = new Date().toISOString().slice(0, 19).replace(/-/g, "").replace("T", "-").replace(/:/g, "");
    link.download = `fos-prompt-${stamp}.md`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    message(window.__("fos_export.downloaded"));
  });
  bindTimeline();
  els.selectedAgentAvatar.addEventListener("error", () => {
    els.selectedAgentAvatar.style.visibility = "hidden";
  });
  els.selectedAgentAvatar.addEventListener("load", () => {
    els.selectedAgentAvatar.style.visibility = "visible";
  });
}

async function init() {
  bindEvents();
  setupMapInteractions();
  renderTrace();
  const steps = [
    ["load.config", loadConfig],
    ["load.agents", loadAgents],
    ["load.run_status", refreshStatus],
    ["load.agents", bindOrganizationRoster],
    ["load.life_events", loadLifeEvents],
    ["load.candidates", () => loadLifeEventCandidates(true)],
    ["load.profile", loadProfile],
    // The home card and the resident's own flat are drawn from /api/home/<id>,
    // so the first resident needs it too — not only the ones you click on
    // afterwards.
    ["load.home", loadHome],
    ["load.family", loadFamily],
    ["load.memory", loadMemory],
  ];
  for (const [labelKey, step] of steps) {
    try {
      await step();
    } catch (error) {
      message(__f("load.failed", { label: __(labelKey), error: error.message }), "error");
    }
  }
  await loadTrace();
  state.pollTimer = window.setInterval(() => {
    refreshStatus().catch(() => {});
    if (!document.hidden && !window.frameElement?.hidden) loadTrace().catch(() => {});
    loadLifeEvents().catch(() => {});
    loadLifeEventCandidates().catch(() => {});
  }, 2500);
}

// i18n.js fires locale-changed on `document` with bubbles:false, so re-render
// the memory views (whose labels are baked in at render time) from the cached
// payload — no refetch needed.
document.addEventListener("locale-changed", function () {
  // Panel titles are translated by the i18n pass, so the buttons named after
  // them have to follow.
  relabelCollapseToggles();
  refreshAgentOptionLabels();
  if (!state.memoryPayload) return;
  renderMemory();
  if (!els.rawModal.hidden) renderRawModal();
});

// Re-render dynamic UI when language changes (on document — see above; on
// window this never fired, leaving the empty map labelled "trace.waiting")
document.addEventListener("locale-changed", function () {
  // During startup the first status read gates the one-shot roster handoff.
  // Do not supersede it for translation before it has supplied any state.
  if (state.status || state.pollTimer !== null) refreshStatus().catch(() => {});
  loadLifeEvents().catch(() => {});
  lifePanel.relabel();
  loadMemory().then(() => { if (!els.rawModal.hidden) renderRawModal(); }).catch(() => {});
  renderTrace();
});

init().catch((error) => message(error.message, "error"));
