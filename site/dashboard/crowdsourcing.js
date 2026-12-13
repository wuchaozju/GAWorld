/* Page controller for the swarm-crowdsourcing pane (#paneCrowd).
 *
 * Mirrors the sibling cooperation page: the same fetch/JSON helper, the same
 * generation-guarded polling, the same DOM-only rendering (every node is
 * built with createElement/textContent, never from a markup string). Every
 * element lookup is optional -- the pane may be embedded
 * where the crowdsourcing markup is absent, and a missing node must never
 * take the page down.
 */
(function (root, factory) {
  "use strict";

  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.GAWorldCrowdsourcingPage = api;
  }
  if (root && root.document) {
    api.boot();
  }
}(typeof window !== "undefined" ? window : globalThis, function () {
  "use strict";

  /* The page is required headlessly by the front-end tests, where i18n.js is
   * not loaded. Delegate to the globals when they exist and fall back to the
   * key, exactly like the sibling cooperation page does. */
  const t = (key) => (typeof __ === "function" ? __(key) : key);
  const tf = (key, params) => (typeof __f === "function" ? __f(key, params) : key);

  const STRATEGY_LABEL_KEYS = {
    market: "crowd.strategy_market",
    vote: "crowd.strategy_vote",
    elite: "crowd.strategy_elite",
    debate: "crowd.strategy_debate",
  };

  const STRATEGY_DESC_KEYS = {
    market: "crowd.strategy_market_desc",
    vote: "crowd.strategy_vote_desc",
    elite: "crowd.strategy_elite_desc",
    debate: "crowd.strategy_debate_desc",
  };

  /* Used when /api/crowdsourcing/strategies is unreachable: the four
   * mechanisms are fixed, only their copy comes from the API. */
  const FALLBACK_STRATEGIES = [
    {id: "market", source: "https://arxiv.org/abs/2610.22322"},
    {id: "vote"},
    {id: "elite"},
    {id: "debate"},
  ];

  const DEFAULT_LIMITS = {
    max_pool_size: 200,
    max_rounds: 8,
    max_participants_per_round: 32,
    max_keep: 200,
  };

  const DEFAULT_PRUNE = {
    enabled: true,
    keep: 8,
    explore_ratio: 0.25,
  };

  const POLL_INTERVAL_MS = 1000;

  function setText(element, value) {
    if (!element) {
      return;
    }
    const text = String(value ?? "");
    if (element.textContent !== text) element.textContent = text;
  }

  function clearElement(element) {
    if (!element) {
      return;
    }
    element.replaceChildren();
  }

  function formatNumber(value, digits) {
    if (value === null || value === undefined) return "—";
    const number = Number(value);
    if (!Number.isFinite(number)) {
      return "";
    }
    return number.toFixed(digits === undefined ? 2 : digits);
  }

  function formatPercent(value) {
    const number = Number(value);
    if (!Number.isFinite(number)) {
      return "";
    }
    return String(Math.round(number <= 1 ? number * 100 : number)) + "%";
  }

  function isHttpUrl(value) {
    return /^https?:\/\//i.test(String(value || ""));
  }

  function boot() {
    const scope = typeof window !== "undefined" ? window : globalThis;
    if (!scope.document) {
      return;
    }
    const core = scope.GAWorldCrowdsourcingCore;
    if (!core) {
      return;
    }
    /* Captured locally so the controller can also be driven by a stub DOM
     * in a head-less test. */
    const document = scope.document;

    const state = {
      strategies: [],
      defaults: {},
      limits: Object.assign({}, DEFAULT_LIMITS),
      strategy: "market",
      agents: [],
      selected: new Set(),
      sessions: [],
      session: null,
      rounds: [],
      selectedRound: null,
      sessionError: "",
      finalUrl: null,
      expanded: new Set(),
      generation: 0,
      lastSeq: 0,
      pollTimer: null,
      polling: null,
      actionGeneration: 0,
      actionPending: null,
      creating: false,
      listGeneration: 0,
      poolNotice: "",
      formStatus: {message: "", error: false},
    };

    const els = {};

    async function request(path, options) {
      const settings = Object.assign({}, options || {});
      settings.headers = Object.assign(
        {"Content-Type": "application/json"},
        settings.headers || {},
      );
      const response = await fetch(path, settings);
      let payload;
      try {
        payload = await response.json();
      } catch (_) {
        throw new Error("HTTP " + response.status + " · " + t("crowd.form_status_error"));
      }
      // A failed session has an error field too. It still carries the task,
      // partial results and the id needed to resume it.
      if (!response.ok || (payload.error && !(payload.id && payload.status))) {
        throw new Error(String(payload.error || "HTTP " + response.status));
      }
      return payload;
    }

    function setFormStatus(message, error) {
      state.formStatus = {
        message: String(message || ""),
        error: Boolean(error),
      };
      if (!els.formStatus) {
        return;
      }
      els.formStatus.textContent = state.formStatus.message;
      els.formStatus.classList.toggle("is-error", state.formStatus.error);
    }

    function syncFormStatus(invalid) {
      if (state.formStatus.error) return;
      if (state.creating) {
        setFormStatus(t("crowd.starting"), false);
        return;
      }
      if (invalid) {
        setFormStatus(invalid, false);
        return;
      }
      const task = String(els.taskInput ? els.taskInput.value : "").trim();
      if (!task || state.selected.size < 2) {
        setFormStatus(t(task ? "crowd.select_at_least" : "crowd.form_status_select"), false);
        return;
      }
      setFormStatus(t("crowd.form_status_ready"), false);
    }

    function clearPollTimer() {
      if (state.pollTimer !== null) {
        scope.clearTimeout(state.pollTimer);
        state.pollTimer = null;
      }
    }

    function identity(generation, sessionId) {
      return {generation: generation, sessionId: sessionId};
    }

    function currentIdentity() {
      return identity(
        state.generation,
        state.session ? state.session.id : null,
      );
    }

    function isCurrent(candidate) {
      const current = currentIdentity();
      return Boolean(
        current
        && candidate
        && current.generation === candidate.generation
        && String(current.sessionId) === String(candidate.sessionId)
      );
    }

    function invalidateSession() {
      clearPollTimer();
      state.generation += 1;
      state.polling = null;
      state.actionPending = null;
      return state.generation;
    }

    function agentFor(agentId) {
      const wanted = Number(agentId);
      return state.agents.find(function (agent) {
        return Number(agent.id) === wanted;
      });
    }

    function agentName(agentId) {
      const agent = agentFor(agentId);
      const name = agent ? String(agent.name || "") : "";
      const id = Number(agentId);
      return name ? "#" + id + " " + name : "#" + id;
    }

    function jobLabel(agent) {
      return String(agent && agent.job || "").split(/[，。；\n]/)[0];
    }

    function limits() {
      return Object.assign({}, DEFAULT_LIMITS, state.limits || {});
    }

    function maxPoolSize() {
      return Math.max(1, Math.round(Number(limits().max_pool_size) || 1));
    }

    function numberFrom(input, fallback, min, max) {
      const value = Number(input && input.value);
      if (!Number.isFinite(value)) {
        return fallback;
      }
      return core.clamp(Math.round(value), min, max);
    }

    function roundsValue() {
      return numberFrom(els.rounds, 1, 1, limits().max_rounds);
    }

    function participantsValue() {
      return numberFrom(
        els.participants,
        1,
        1,
        limits().max_participants_per_round,
      );
    }

    function keepValue() {
      return numberFrom(els.keep, DEFAULT_PRUNE.keep, 1, limits().max_keep);
    }

    function invalidScale() {
      const fields = [
        [els.rounds, "crowd.rounds_desc"],
        [els.participants, "crowd.participants_desc"],
        [els.keep, "crowd.keep_desc"],
      ];
      let message = "";
      for (const [input, key] of fields) {
        if (!input) continue;
        const value = Number(input.value);
        const invalid = !input.disabled
          && (!Number.isInteger(value) || value < 1 || value > Number(input.max));
        input.setAttribute("aria-invalid", String(invalid));
        if (invalid && !message) {
          message = tf("crowd.invalid_number", {field: t(key), max: input.max});
        }
      }
      return message;
    }

    function selectedIds() {
      return core.normalizeAgentIds(Array.from(state.selected));
    }

    /* -- strategies ---------------------------------------------------- */

    function normalizeStrategy(raw) {
      if (!raw || typeof raw !== "object") {
        return null;
      }
      const id = String(raw.id || "").trim();
      if (!id) {
        return null;
      }
      return {
        id: id,
        name: String(raw.name || ""),
        summary: String(raw.summary || ""),
        source: String(raw.source || ""),
      };
    }

    function strategyLabel(strategyId, fallbackText) {
      const id = String(strategyId || "").trim();
      const key = STRATEGY_LABEL_KEYS[id];
      return key ? t(key) : String(fallbackText || id);
    }

    function strategyDesc(strategyId, fallbackText) {
      const id = String(strategyId || "").trim();
      const key = STRATEGY_DESC_KEYS[id];
      return key ? t(key) : String(fallbackText || "");
    }

    function renderStrategies() {
      const grid = els.strategyGrid;
      if (!grid) {
        return;
      }
      clearElement(grid);
      const list = state.strategies.length
        ? state.strategies
        : FALLBACK_STRATEGIES.map(normalizeStrategy);
      list.forEach(function (strategy, index) {
        const active = strategy.id === state.strategy;
        const card = document.createElement("div");
        card.className = "crowd-strategy-card";
        card.classList.toggle("is-active", active);
        card.setAttribute("role", "radio");
        card.setAttribute("aria-checked", String(active));
        card.setAttribute("tabindex", active ? "0" : "-1");
        card.dataset.strategy = strategy.id;

        const name = document.createElement("strong");
        name.className = "crowd-strategy-name";
        name.textContent = strategyLabel(strategy.id, strategy.name);
        card.appendChild(name);

        const desc = document.createElement("span");
        desc.className = "crowd-strategy-desc";
        desc.textContent = strategyDesc(strategy.id, strategy.summary);
        card.appendChild(desc);

        if (strategy.id === "market" && isHttpUrl(strategy.source)) {
          const link = document.createElement("a");
          link.className = "crowd-strategy-source";
          link.href = strategy.source;
          link.target = "_blank";
          link.rel = "noopener";
          link.textContent = t("crowd.source_market");
          link.addEventListener("click", function (event) {
            event.stopPropagation();
          });
          card.appendChild(link);
        }

        function choose() {
          selectStrategy(strategy.id);
        }
        card.addEventListener("click", choose);
        card.addEventListener("keydown", function (event) {
          if (event.target !== card) return;
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            choose();
          } else if (["ArrowLeft", "ArrowUp", "ArrowRight", "ArrowDown"].includes(event.key)) {
            event.preventDefault();
            const offset = ["ArrowLeft", "ArrowUp"].includes(event.key) ? -1 : 1;
            const next = (index + list.length + offset) % list.length;
            selectStrategy(list[next].id);
            grid.children[next].focus();
          }
        });
        grid.appendChild(card);
      });
    }

    function selectStrategy(strategyId) {
      if (state.creating || state.actionPending) {
        return;
      }
      state.strategy = String(strategyId || "market");
      for (const card of els.strategyGrid.children) {
        const active = card.dataset.strategy === state.strategy;
        card.classList.toggle("is-active", active);
        card.setAttribute("aria-checked", String(active));
        card.tabIndex = active ? 0 : -1;
      }
      renderComposer();
    }

    async function loadStrategies() {
      try {
        const payload = await request("/api/crowdsourcing/strategies");
        const list = Array.isArray(payload.strategies) ? payload.strategies : [];
        const normalized = list.map(normalizeStrategy).filter(Boolean);
        if (!normalized.length) {
          throw new Error("no strategies returned");
        }
        state.strategies = normalized;
        state.defaults = payload.defaults && typeof payload.defaults === "object"
          ? payload.defaults
          : {};
        state.limits = Object.assign({}, DEFAULT_LIMITS, payload.limits || {});
        applyDefaults();
        renderStrategies();
        renderComposer();
      } catch (error) {
        state.strategies = FALLBACK_STRATEGIES.map(normalizeStrategy);
        renderStrategies();
        setFormStatus(
          error && error.message ? error.message : t("crowd.form_status_error"),
          true,
        );
      }
    }

    function applyDefaults() {
      const defaults = state.defaults || {};
      if (els.poolCount) {
        els.poolCount.max = String(maxPoolSize());
        els.poolCount.value = String(Math.min(Number(els.poolCount.value), maxPoolSize()));
      }
      if (els.rounds) els.rounds.max = String(limits().max_rounds);
      if (els.participants) els.participants.max = String(limits().max_participants_per_round);
      if (els.keep) els.keep.max = String(limits().max_keep);
      if (els.rounds && defaults.rounds !== undefined) {
        els.rounds.value = String(core.clamp(
          Math.round(Number(defaults.rounds) || 1),
          1,
          limits().max_rounds,
        ));
      }
      if (els.participants && defaults.participants_per_round !== undefined) {
        els.participants.value = String(core.clamp(
          Math.round(Number(defaults.participants_per_round) || 1),
          1,
          limits().max_participants_per_round,
        ));
      }
      if (els.keep && defaults.keep !== undefined) {
        els.keep.value = String(core.clamp(
          Math.round(Number(defaults.keep) || DEFAULT_PRUNE.keep),
          1,
          limits().max_keep,
        ));
      }
      if (defaults.strategy && STRATEGY_LABEL_KEYS[defaults.strategy]) {
        state.strategy = String(defaults.strategy);
      }
    }

    /* -- pool ---------------------------------------------------------- */

    function filteredAgents() {
      const query = els.poolSearch && els.poolSearch.value;
      return query ? state.agents.filter(agent => core.matchesAgent(agent, query)) : state.agents;
    }

    function renderPool() {
      const grid = els.poolGrid;
      if (!grid) {
        return;
      }
      clearElement(grid);
      const list = filteredAgents();
      if (els.poolAll) els.poolAll.disabled = !list.length;
      if (els.poolRandom) els.poolRandom.disabled = !list.length;
      if (!list.length) {
        const empty = document.createElement("p");
        empty.className = "empty-state";
        empty.textContent = state.agents.length
          ? t("crowd.emptypool")
          : t("crowd.no_pool");
        grid.appendChild(empty);
        return;
      }
      list.forEach(function (agent) {
        const agentId = Number(agent.id);
        const selected = state.selected.has(agentId);
        const button = document.createElement("button");
        button.type = "button";
        button.className = "crowd-pool-chip";
        button.classList.toggle("is-selected", selected);
        button.setAttribute("aria-pressed", String(selected));
        const id = document.createElement("span");
        id.className = "crowd-pool-id";
        id.textContent = "#" + String(agentId);
        const name = document.createElement("strong");
        name.className = "crowd-pool-name";
        name.textContent = String(agent.name || "");
        button.append(id, name);

        const job = jobLabel(agent);
        if (job) {
          const label = document.createElement("span");
          label.className = "crowd-pool-job";
          label.textContent = job;
          label.title = String(agent.job);
          button.appendChild(label);
        }

        button.addEventListener("click", function () {
          toggleAgent(agentId, button);
        });
        grid.appendChild(button);
      });
    }

    function toggleAgent(agentId, button) {
      if (state.creating || state.actionPending) {
        return;
      }
      if (state.selected.has(agentId)) {
        state.selected.delete(agentId);
      } else {
        const cap = maxPoolSize();
        if (state.selected.size >= cap) {
          state.poolNotice = tf("crowd.pool_cap", {n: cap});
          renderPoolNote();
          return;
        }
        state.selected.add(agentId);
      }
      state.poolNotice = "";
      button.classList.toggle("is-selected", state.selected.has(agentId));
      button.setAttribute("aria-pressed", String(state.selected.has(agentId)));
      renderComposer();
    }

    function selectAgents(sampleSize) {
      if (state.creating || state.actionPending) {
        return;
      }
      const cap = maxPoolSize();
      const pool = filteredAgents().map(agent => Number(agent.id));
      const picked = core.selectPool(selectedIds(), pool, cap, sampleSize);
      state.selected = new Set(picked);
      const count = pool.filter(id => state.selected.has(id)).length;
      state.poolNotice = "";
      if (count < Math.min(sampleSize ?? pool.length, pool.length)) {
        state.poolNotice = tf("crowd.pool_cap", {n: cap});
      } else if (sampleSize > pool.length) {
        state.poolNotice = tf("crowd.pool_sampled", {count: count});
      }
      renderPool();
      renderComposer();
    }

    function clearAgents() {
      if (state.creating || state.actionPending) {
        return;
      }
      state.selected = new Set();
      state.poolNotice = "";
      renderPool();
      renderComposer();
    }

    function renderPoolNote() {
      if (!els.poolNote) {
        return;
      }
      const parts = [tf("crowd.pool_selected", {count: state.selected.size})];
      if (els.poolSearch && els.poolSearch.value.trim()) {
        parts.push(tf("crowd.pool_matches", {count: filteredAgents().length}));
      }
      const requested = participantsValue();
      const poolSize = state.selected.size;
      if (poolSize > 0 && requested > poolSize) {
        parts.push(tf("crowd.participants_cap", {n: poolSize}));
      }
      if (state.poolNotice) {
        parts.push(state.poolNotice);
      }
      setText(els.poolNote, parts.join(" · "));
    }

    /* -- cost ---------------------------------------------------------- */

    function renderCost(invalid) {
      if (!els.costEstimate) {
        return;
      }
      if (invalid) {
        setText(els.costEstimate, "—");
        return;
      }
      const calls = core.estimateCalls({
        strategy: state.strategy,
        poolSize: state.selected.size,
        rounds: roundsValue(),
        participantsPerRound: participantsValue(),
        pruneEnabled: Boolean(els.pruneEnabled && els.pruneEnabled.checked),
        keep: keepValue(),
      });
      setText(els.costEstimate, tf("crowd.cost_calls", {count: calls}));
    }

    function renderStartButton(invalid) {
      if (!els.startBtn) {
        return;
      }
      const task = String(els.taskInput ? els.taskInput.value : "").trim();
      const locked = state.creating || Boolean(state.actionPending);
      els.startBtn.disabled = locked || !task || state.selected.size < 2 || Boolean(invalid);
      els.startBtn.classList.toggle("busy", state.creating);
      const label = els.startBtn.querySelector("span");
      if (label) {
        label.textContent = state.creating
          ? t("crowd.starting")
          : t("crowd.start");
      }
    }

    function renderComposer() {
      if (els.keep && els.pruneEnabled) els.keep.disabled = !els.pruneEnabled.checked;
      if (els.poolClear) els.poolClear.disabled = state.selected.size === 0;
      const invalid = invalidScale();
      renderStartButton(invalid);
      renderCost(invalid);
      renderPoolNote();
      syncFormStatus(invalid);
    }

    /* -- session list -------------------------------------------------- */

    function renderSessionList() {
      const list = els.sessionList;
      if (!list) {
        return;
      }
      clearElement(list);
      if (!state.sessions.length) {
        const empty = document.createElement("p");
        empty.className = "empty-state";
        empty.textContent = t("crowd.no_sessions");
        list.appendChild(empty);
        return;
      }
      const locked = state.creating || Boolean(state.actionPending);
      state.sessions.forEach(function (entry) {
        const active = state.session && state.session.id === entry.id;
        const session = active ? state.session : entry;
        const button = document.createElement("button");
        button.type = "button";
        button.className = "session-entry";
        button.classList.toggle("is-active", Boolean(active));
        button.dataset.status = String(session.status || "");
        button.dataset.sessionId = String(session.id);
        button.disabled = locked;
        const title = document.createElement("strong");
        title.textContent = String(session.task || session.title || session.id);
        const meta = document.createElement("span");
        const created = new Date(session.created_at);
        const date = Number.isNaN(created.valueOf()) ? session.id
          : created.toLocaleString(document.documentElement.lang, {
              dateStyle: "medium", timeStyle: "short",
            });
        meta.textContent = [t(core.formatStatus(session.status)), strategyLabel(session.strategy), date]
          .filter(Boolean).join(" · ");
        button.append(title, meta);
        button.addEventListener("click", function () {
          openSession(session);
        });
        list.appendChild(button);
      });
    }

    /* -- activity feed ------------------------------------------------- */

    function renderEmptyActivity() {
      const feed = els.activityFeed;
      if (!feed || feed.childElementCount) {
        return;
      }
      const empty = document.createElement("p");
      empty.className = "empty-state";
      empty.dataset.activityEmpty = "true";
      empty.textContent = t("crowd.awaiting");
      feed.appendChild(empty);
    }

    function roundIndexOf(metadata) {
      const candidates = [
        metadata.round,
        metadata.round_index,
        metadata.index,
        metadata.current_round,
      ];
      for (let index = 0; index < candidates.length; index += 1) {
        const number = Number(candidates[index]);
        if (Number.isFinite(number) && number > 0) {
          return Math.round(number);
        }
      }
      return null;
    }

    function activityEntry(event) {
      const type = String(event && event.type || "event");
      const metadata = (event && event.metadata) || {};
      const content = String(event && event.content || "");
      const rawAgentId = event ? event.agent_id : null;
      const hasAgent = rawAgentId !== null && rawAgentId !== undefined;
      const agentId = hasAgent ? Number(rawAgentId) : null;
      const speaker = hasAgent && Number.isFinite(agentId)
        ? agentName(agentId)
        : "GAWorld";
      const roundIndex = roundIndexOf(metadata);

      let action = content;
      let detail = "";

      if (!action) {
        if (type === "round_started" || type === "round_finished") {
          action = roundIndex
            ? tf("crowd.round_n", {n: roundIndex})
            : t("crowd.progress");
        } else if (type === "bid") {
          action = t("crowd.bid");
        } else if (type === "attempt") {
          action = t("crowd.agent");
        } else if (type === "scored") {
          action = t("crowd.score");
        } else if (type === "pruned") {
          action = t("crowd.prune_action");
        } else if (type === "final") {
          action = t("crowd.final_title");
        } else if (type === "paused") {
          action = t("crowd.pause");
        } else if (type === "resumed") {
          action = t("crowd.resume");
        } else if (type === "cancelled") {
          action = t("crowd.cancel");
        } else if (type === "error") {
          action = t("crowd.form_status_error");
        } else {
          action = type.toUpperCase();
        }
      }

      if (type === "bid") {
        const value = metadata.value !== undefined ? metadata.value : metadata.bid;
        const confidence = metadata.confidence;
        detail = [
          value === undefined ? "" : t("crowd.bid") + " " + formatNumber(value),
          confidence === undefined
            ? ""
            : t("crowd.confidence") + " " + formatPercent(confidence),
        ].filter(Boolean).join(" · ");
      } else if (type === "scored") {
        const score = metadata.score !== undefined ? metadata.score : metadata.value;
        detail = score === undefined ? "" : t("crowd.score") + " " + formatNumber(score);
      } else if (type === "pruned") {
        const survivors = Array.isArray(metadata.survivors)
          ? metadata.survivors.length
          : null;
        detail = survivors === null
          ? ""
          : tf("crowd.survivors", {count: survivors});
      } else if (type === "round_started" || type === "round_finished") {
        const method = strategyLabel(metadata.method || metadata.strategy);
        const agreement = metadata.agreement;
        detail = [
          roundIndex ? tf("crowd.round_n", {n: roundIndex}) : "",
          method,
          agreement === undefined
            ? ""
            : formatRoundScore(metadata.method, agreement),
        ].filter(Boolean).join(" · ");
      } else if (type === "created") {
        detail = strategyLabel(state.session && state.session.strategy || state.strategy);
      } else if (type === "final") {
        detail = metadata.agent_id
          ? tf("crowd.final_from", {name: agentName(metadata.agent_id)})
          : "";
      }

      return {
        type: type,
        speaker: speaker,
        action: action,
        detail: detail,
      };
    }

    function appendEvents(events) {
      const feed = els.activityFeed;
      if (!feed) {
        return;
      }
      const pinned = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 40;
      (Array.isArray(events) ? events : []).forEach(function (event) {
        const sequence = Number(event && event.seq || 0);
        if (sequence <= state.lastSeq) {
          return;
        }
        state.lastSeq = sequence;
        const placeholder = feed.querySelector("[data-activity-empty]");
        if (placeholder) {
          placeholder.remove();
        }
        const entry = activityEntry(event);
        const item = document.createElement("article");
        item.className = "activity-event";
        item.dataset.eventType = entry.type;
        const time = document.createElement("time");
        time.textContent = "#" + String(sequence).padStart(4, "0");
        const body = document.createElement("div");
        const head = document.createElement("div");
        head.className = "activity-speaker";
        const speaker = document.createElement("strong");
        speaker.textContent = entry.speaker;
        head.appendChild(speaker);
        const action = document.createElement("p");
        action.className = "activity-action";
        action.textContent = entry.action;
        body.append(head, action);
        if (entry.detail) {
          const detail = document.createElement("p");
          detail.className = "activity-detail";
          detail.textContent = entry.detail;
          body.appendChild(detail);
        }
        item.append(time, body);
        feed.appendChild(item);
      });
      setText(els.eventCursor, "SEQ " + String(state.lastSeq).padStart(4, "0"));
      renderEmptyActivity();
      if (pinned) {
        feed.scrollTop = feed.scrollHeight;
      }
    }

    function resetActivity() {
      state.lastSeq = 0;
      clearElement(els.activityFeed);
      setText(els.eventCursor, "SEQ 0000");
      renderEmptyActivity();
    }

    /* -- workspace ----------------------------------------------------- */

    function currentRound() {
      return state.rounds.findLast(round => round.index === state.selectedRound)
        || state.rounds.at(-1) || null;
    }

    function lastSummary() {
      const session = state.session;
      const summaries = session && Array.isArray(session.round_summaries)
        ? session.round_summaries
        : [];
      return summaries.length ? summaries[summaries.length - 1] : null;
    }

    function survivors() {
      const summary = lastSummary();
      if (!summary || !Array.isArray(summary.survivors)) {
        return null;
      }
      return new Set(summary.survivors.map(Number));
    }

    function renderHeader() {
      const session = state.session;
      if (els.status) els.status.dataset.status = session ? session.status : "";
      if (els.sessionNotice) {
        const message = [session?.error, state.sessionError].filter(Boolean).join(" · ");
        els.sessionNotice.hidden = !message;
        setText(els.sessionNotice, message);
      }
      setText(els.status, session
        ? t(core.formatStatus(session.status))
        : t("crowd.awaiting"));
      setText(els.sessionCode, session
        ? String(session.id)
        : "NO ACTIVE SESSION");
      setText(els.activeTitle, session
        ? String(session.task || session.title || session.id)
        : t("crowd.pick_or_start"));
    }

    function renderActions() {
      const session = state.session;
      const status = String(session && session.status || "");
      const locked = state.creating || Boolean(state.actionPending);
      if (els.newTaskBtn) els.newTaskBtn.disabled = locked;
      if (els.historyBtn) els.historyBtn.disabled = locked;
      if (els.pauseBtn) {
        els.pauseBtn.hidden = !["queued", "running"].includes(status);
      }
      if (els.resumeBtn) {
        els.resumeBtn.hidden = !["paused", "failed", "interrupted"].includes(status);
      }
      if (els.cancelBtn) {
        els.cancelBtn.hidden = !session || ["completed", "cancelled"].includes(status);
      }
      [els.pauseBtn, els.resumeBtn, els.cancelBtn].forEach(function (button) {
        if (!button) {
          return;
        }
        button.disabled = locked;
        button.classList.toggle(
          "busy",
          Boolean(
            state.actionPending
            && state.actionPending.action === button.dataset.action
          ),
        );
      });
    }

    function renderProgress() {
      const session = state.session;
      const total = Number(session && session.rounds) || 0;
      const current = Math.min(core.completedRounds(session), total);
      const percent = total > 0 ? Math.round(current * 100 / total) : 0;
      setText(els.progressText, current + " / " + total);
      if (els.progress) {
        els.progress.setAttribute("aria-valuenow", String(percent));
      }
      if (els.progressBar) {
        els.progressBar.style.width = String(percent) + "%";
      }
    }

    function renderRoundStrip() {
      const strip = els.roundStrip;
      if (!strip) {
        return;
      }
      clearElement(strip);
      const session = state.session;
      const summaries = session && Array.isArray(session.round_summaries)
        ? session.round_summaries
        : [];
      const total = Number(session && session.rounds) || 0;
      if (!summaries.length && !total) {
        const empty = document.createElement("p");
        empty.className = "empty-state";
        empty.textContent = t("crowd.no_rounds");
        strip.appendChild(empty);
        return;
      }
      const current = currentRound();
      const count = total || summaries.length;
      for (let index = 1; index <= count; index += 1) {
        const summary = summaries.findLast(function (item) {
          return Number(item.index) === index;
        }) || null;
        const record = state.rounds.findLast(round => round.index === index);
        const active = Boolean(current && current.index === index);
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "crowd-round-chip";
        chip.classList.toggle("is-current", active);
        chip.classList.toggle("is-done", Boolean(summary || record));
        chip.disabled = !record;
        chip.setAttribute("aria-pressed", String(active));
        chip.setAttribute("aria-controls", "crowdBidTable crowdAttemptList");
        chip.title = tf("crowd.round_of", {n: index, total: count});
        chip.addEventListener("click", function () {
          // The newest round follows the run. Older selections stay pinned.
          state.selectedRound = record === state.rounds.at(-1) ? null : index;
          renderRoundStrip();
          renderBids();
          renderAttempts();
          renderAgreement();
          strip.children[index - 1].focus({preventScroll: true});
        });

        const number = document.createElement("strong");
        number.textContent = tf("crowd.round_n", {n: index});
        chip.appendChild(number);

        const method = document.createElement("span");
        method.className = "crowd-round-method";
        method.textContent = strategyLabel(record?.method || summary?.method);
        chip.appendChild(method);

        const winner = record?.winner_agent_id || summary?.aggregated_agent_id || summary?.winner_agent_id;
        if (winner) {
          const owner = document.createElement("span");
          owner.className = "crowd-round-winner";
          owner.textContent = agentName(winner);
          chip.appendChild(owner);
        }
        strip.appendChild(chip);
      }
    }

    function renderBids() {
      const table = els.bidTable;
      if (!table) {
        return;
      }
      clearElement(table);
      setText(els.clearingPrice, "");
      const session = state.session;
      const strategy = String(session && session.strategy || state.strategy);
      const panel = table.closest(".crowd-panel");
      if (panel) panel.hidden = strategy !== "market";
      if (strategy !== "market") {
        return;
      }
      const round = currentRound();
      const bids = round ? round.bids : [];
      if (!bids.length) {
        const empty = document.createElement("p");
        empty.className = "empty-state";
        empty.textContent = t("crowd.awaiting");
        table.appendChild(empty);
        return;
      }
      const grid = document.createElement("table");
      grid.className = "crowd-bid-grid";
      const head = document.createElement("thead");
      const headRow = document.createElement("tr");
      ["crowd.agent", "crowd.effective_bid", "crowd.confidence", "crowd.reason"].forEach(
        function (key) {
          const cell = document.createElement("th");
          cell.textContent = t(key);
          headRow.appendChild(cell);
        },
      );
      head.appendChild(headRow);
      const body = document.createElement("tbody");
      const selected = round && Array.isArray(round.selected) ? round.selected : [];
      bids.slice().sort((a, b) => b.value - a.value).forEach(function (bid) {
        const row = document.createElement("tr");
        row.classList.toggle("is-winner", selected.includes(bid.agent_id));
        const agent = document.createElement("td");
        agent.textContent = agentName(bid.agent_id);
        const value = document.createElement("td");
        value.className = "crowd-num";
        value.textContent = formatNumber(bid.value);
        const confidence = document.createElement("td");
        confidence.className = "crowd-num";
        confidence.textContent = formatPercent(bid.confidence);
        const reason = document.createElement("td");
        reason.className = "crowd-reason";
        reason.textContent = bid.reason;
        row.append(agent, value, confidence, reason);
        body.appendChild(row);
      });
      grid.append(head, body);
      table.appendChild(grid);

      if (round && round.clearingPrice !== null && round.clearingPrice !== undefined) {
        setText(
          els.clearingPrice,
          tf("crowd.clearing_price", {n: formatNumber(round.clearingPrice)}),
        );
      }
    }

    function renderAttempts() {
      const list = els.attemptList;
      if (!list) {
        return;
      }
      clearElement(list);
      const round = currentRound();
      const attempts = round ? round.attempts : [];
      if (!attempts.length) {
        const empty = document.createElement("p");
        empty.className = "empty-state";
        empty.textContent = t("crowd.awaiting");
        list.appendChild(empty);
        return;
      }
      if (round.judgeFallback) {
        const warning = document.createElement("p");
        warning.className = "field-note";
        warning.textContent = t("crowd.judge_fallback");
        list.appendChild(warning);
      }
      const winner = round.winner_agent_id;
      attempts.forEach(function (attempt) {
        const card = document.createElement("article");
        card.className = "crowd-attempt-card";
        const isWinner = winner === attempt.agent_id;
        card.classList.toggle("is-winner", isWinner);

        const head = document.createElement("header");
        head.className = "crowd-attempt-head";
        const who = document.createElement("strong");
        who.textContent = agentName(attempt.agent_id);
        head.appendChild(who);
        const job = jobLabel(agentFor(attempt.agent_id));
        if (job) {
          const label = document.createElement("span");
          label.className = "crowd-attempt-job";
          label.textContent = job;
          head.appendChild(label);
        }
        const score = document.createElement("span");
        score.className = "crowd-attempt-score";
        score.textContent = t("crowd.score") + " "
          + formatNumber(attempt.score);
        head.appendChild(score);
        const votes = (round.votes || []).find(function (item) {
          return item.agent_id === attempt.agent_id;
        });
        if (votes) {
          const tally = document.createElement("span");
          tally.className = "crowd-attempt-votes";
          tally.textContent = tf("crowd.votes", {n: formatNumber(votes.votes, 0)});
          head.appendChild(tally);
        }
        if (isWinner) {
          const badge = document.createElement("span");
          badge.className = "crowd-winner-badge";
          badge.textContent = t("crowd.winner");
          head.appendChild(badge);
        }
        card.appendChild(head);

        const answer = document.createElement("p");
        answer.className = "crowd-attempt-answer";
        answer.textContent = attempt.answer || attempt.error || t("crowd.no_answer");
        card.appendChild(answer);

        if (answer.textContent.length > 120 || answer.textContent.includes("\n")) {
          const toggle = document.createElement("button");
          toggle.type = "button";
          toggle.className = "crowd-attempt-toggle";
          const key = round.index + "/" + attempt.agent_id;
          function syncExpansion() {
            const expanded = state.expanded.has(key);
            card.classList.toggle("is-expanded", expanded);
            toggle.setAttribute("aria-expanded", String(expanded));
            toggle.textContent = expanded ? t("crowd.collapse") : t("crowd.expand");
          }
          syncExpansion();
          toggle.addEventListener("click", function () {
            if (!state.expanded.delete(key)) state.expanded.add(key);
            syncExpansion();
          });
          card.appendChild(toggle);
        } else {
          card.classList.add("is-expanded");
        }

        if (attempt.rationale) {
          const rationale = document.createElement("p");
          rationale.className = "crowd-attempt-rationale";
          rationale.textContent = t("crowd.rationale") + " · " + attempt.rationale;
          card.appendChild(rationale);
        }
        list.appendChild(card);
      });
    }

    function formatRoundScore(method, value) {
      if (value == null || !Number.isFinite(Number(value))) return "";
      return method === "vote"
        ? tf("crowd.agreement", {n: formatPercent(value)})
        : tf("crowd.score_mean", {n: formatNumber(value)});
    }

    function renderAgreement() {
      const round = currentRound();
      setText(els.agreement, round ? formatRoundScore(round.method, round.agreement) : "");
    }

    function renderLeaderboard() {
      const board = els.leaderboard;
      if (!board) {
        return;
      }
      clearElement(board);
      const session = state.session;
      const rows = session && Array.isArray(session.leaderboard)
        ? session.leaderboard
        : [];
      const alive = survivors();
      if (els.survivorCount) {
        setText(
          els.survivorCount,
          alive ? tf("crowd.survivors", {count: alive.size}) : "",
        );
      }
      if (!rows.length) {
        const empty = document.createElement("p");
        empty.className = "empty-state";
        empty.textContent = t("crowd.awaiting");
        board.appendChild(empty);
        return;
      }
      const strategy = String(session && session.strategy || state.strategy);
      const market = strategy === "market";
      const grid = document.createElement("table");
      grid.className = "crowd-leaderboard-grid";
      const head = document.createElement("thead");
      const headRow = document.createElement("tr");
      const keys = ["crowd.rank", "crowd.agent", "crowd.credit", "crowd.rounds_acted"];
      if (market) {
        keys.push("crowd.bid_adjust");
      }
      keys.forEach(function (key) {
        const cell = document.createElement("th");
        cell.textContent = t(key);
        headRow.appendChild(cell);
      });
      head.appendChild(headRow);
      const body = document.createElement("tbody");
      rows.forEach(function (row) {
        const agentId = Number(row.agent_id);
        const eliminated = Boolean(alive) && !alive.has(agentId);
        const tr = document.createElement("tr");
        tr.classList.toggle("is-eliminated", eliminated);
        const rank = document.createElement("td");
        rank.className = "crowd-num";
        rank.textContent = String(row.rank === undefined ? "" : row.rank);
        const agent = document.createElement("td");
        agent.textContent = agentName(agentId);
        const credit = document.createElement("td");
        credit.className = "crowd-num";
        credit.textContent = formatNumber(row.credit);
        const acted = document.createElement("td");
        acted.className = "crowd-num";
        acted.textContent = String(row.rounds === undefined ? "" : row.rounds);
        tr.append(rank, agent, credit, acted);
        if (market) {
          const adjust = document.createElement("td");
          adjust.className = "crowd-num";
          adjust.textContent = formatNumber(row.bid_adjust);
          tr.appendChild(adjust);
        }
        body.appendChild(tr);
      });
      grid.append(head, body);
      board.appendChild(grid);
    }

    function renderFinal() {
      const box = els.finalAnswer;
      if (!box) {
        return;
      }
      clearElement(box);
      const session = state.session;
      const answer = String(session && session.final_answer || "").trim();
      if (!answer) {
        const pending = document.createElement("p");
        pending.className = "empty-state";
        pending.textContent = t(isTerminal(session) ? "crowd.no_result" : "crowd.final_pending");
        box.appendChild(pending);
        return;
      }
      const text = document.createElement("p");
      text.className = "crowd-final-text";
      text.textContent = answer;
      box.appendChild(text);
      const finalAgent = Number(session.final_agent_id) || 0;
      if (finalAgent) {
        const from = document.createElement("p");
        from.className = "crowd-final-from";
        from.textContent = tf("crowd.final_from", {name: agentName(finalAgent)});
        box.appendChild(from);
      }
    }

    function renderArtifacts() {
      const list = els.artifactList;
      if (!list) return;
      clearElement(list);
      if (state.finalUrl) {
        URL.revokeObjectURL(state.finalUrl);
        state.finalUrl = null;
      }
      // The runner writes the session's final_answer verbatim to final.md.
      // The dashboard does not serve /output/ as a public file tree.
      const answer = state.session && state.session.final_answer;
      if (!answer || !String(answer).trim()) return;
      state.finalUrl = URL.createObjectURL(new Blob([answer], {type: "text/markdown;charset=utf-8"}));
      const item = document.createElement("div");
      item.className = "artifact-item";
      const label = document.createElement("span");
      label.textContent = "final.md";
      const save = document.createElement("a");
      save.className = "artifact-download";
      save.href = state.finalUrl;
      save.download = "final.md";
      save.textContent = t("crowd.artifact_download");
      item.append(label, save);
      list.appendChild(item);
    }

    function renderCallCount() {
      const session = state.session;
      const stats = session && session.stats ? session.stats : {};
      const calls = Math.max(0, Math.round(Number(stats.calls) || 0));
      setText(els.callCount, tf("crowd.calls", {n: calls}));
      if (els.callCount) {
        const elapsed = Number(stats.elapsed_seconds);
        els.callCount.title = Number.isFinite(elapsed)
          ? tf("crowd.elapsed", {seconds: formatNumber(elapsed, 1)})
          : "";
      }
    }

    function renderWorkspace() {
      els.pane?.classList.toggle("has-session", Boolean(state.session));
      const composer = els.pane?.querySelector(".composer");
      if (composer) composer.inert = state.creating;
      renderHeader();
      renderActions();
      renderProgress();
      renderRoundStrip();
      renderBids();
      renderAttempts();
      renderAgreement();
      renderLeaderboard();
      renderFinal();
      renderArtifacts();
      renderCallCount();
      renderSessionList();
      renderComposer();
    }

    /* -- polling ------------------------------------------------------- */

    function isTerminal(session) {
      return Boolean(
        session
        && ["completed", "cancelled"].includes(String(session.status))
      );
    }

    function schedulePoll() {
      clearPollTimer();
      if (
        document.hidden
        || els.pane?.hidden
        || state.creating
        || state.actionPending
        || !core.shouldPoll(state.session)
      ) {
        return;
      }
      state.pollTimer = scope.setTimeout(function () {
        refreshSession();
      }, POLL_INTERVAL_MS);
    }

    /**
     * Fetch a session's full detail: the session, the activity log and the
     * per-round records. This is what fills the workspace, and it has to
     * run for a finished session too -- polling stops once a run reaches a
     * terminal status, so opening it from the archive would otherwise show
     * an empty workspace.
     */
    async function loadSessionDetail(candidate) {
      const pending = state.polling;
      if (
        pending
        && pending.generation === candidate.generation
        && String(pending.sessionId) === String(candidate.sessionId)
      ) {
        return;
      }
      state.polling = candidate;
      clearPollTimer();
      const sessionId = encodeURIComponent(String(candidate.sessionId));
      try {
        const [detail, log, trajectory] = await Promise.allSettled([
          request("/api/crowdsourcing/sessions/" + sessionId),
          request(
            "/api/crowdsourcing/sessions/"
            + sessionId
            + "/events?after="
            + String(state.lastSeq),
          ),
          request("/api/crowdsourcing/sessions/" + sessionId + "/rounds"),
        ]);
        if (!isCurrent(candidate)) {
          return;
        }
        if (detail.status === "rejected") throw detail.reason;
        const previous = state.session;
        state.session = detail.value;
        state.sessionError = log.reason?.message || trajectory.reason?.message || "";
        const records = trajectory.value?.rounds;
        const updated = Array.isArray(records) && records.length !== state.rounds.length;
        if (updated) {
          state.rounds = records.map(core.summarizeRound);
        }
        appendEvents(log.value?.events);
        // Records are append-only. Keep focus and selection in the visible
        // round when a poll only appends events to the live log.
        if (updated || JSON.stringify(previous) !== JSON.stringify(state.session)) {
          renderWorkspace();
        } else {
          renderHeader();
        }
        if (!isTerminal(previous) && isTerminal(state.session)) {
          loadSessions();
        }
      } catch (error) {
        if (isCurrent(candidate)) {
          state.sessionError = error.message;
          renderHeader();
        }
      } finally {
        if (!isCurrent(candidate)) {
          return;
        }
        state.polling = null;
        schedulePoll();
      }
    }

    async function refreshSession() {
      if (
        !state.session
        || document.hidden
        || els.pane?.hidden
        || state.creating
        || state.actionPending
      ) {
        return;
      }
      await loadSessionDetail(
        identity(state.generation, String(state.session.id)),
      );
    }

    async function loadSessions() {
      state.listGeneration += 1;
      const requestGeneration = state.listGeneration;
      if (els.refreshSessionsBtn) {
        els.refreshSessionsBtn.disabled = true;
      }
      try {
        const payload = await request("/api/crowdsourcing/sessions");
        if (requestGeneration !== state.listGeneration) {
          return;
        }
        state.sessions = Array.isArray(payload.sessions)
          ? payload.sessions.slice()
          : [];
        setText(els.historyError, "");
        renderSessionList();
      } catch (error) {
        if (requestGeneration !== state.listGeneration) {
          return;
        }
        setText(els.historyError, error.message);
      } finally {
        if (requestGeneration !== state.listGeneration) {
          return;
        }
        if (els.refreshSessionsBtn) {
          els.refreshSessionsBtn.disabled = false;
        }
      }
    }

    async function loadAgents() {
      try {
        const payload = await request("/api/agents");
        state.agents = Array.isArray(payload.agents)
          ? payload.agents.slice()
          : [];
        renderPool();
        if (state.session) renderWorkspace();
        else renderComposer();
      } catch (error) {
        state.agents = [];
        renderPool();
        setFormStatus(error.message, true);
      }
    }

    function openSession(session) {
      if (state.creating || state.actionPending) {
        return;
      }
      invalidateSession();
      state.session = session;
      state.sessionError = "";
      state.selectedRound = null;
      state.rounds = [];
      state.expanded = new Set();
      if (els.history?.open) els.history.close();
      resetActivity();
      renderWorkspace();
      const target = session ? els.activeTitle : els.taskInput;
      target?.focus({preventScroll: true});
      scope.scrollTo({top: 0});
      if (!session) return;
      // A finished session never polls, so the rounds, the bids and the
      // activity log have to be fetched right here.
      loadSessionDetail(identity(state.generation, String(session.id)));
    }

    async function startSession() {
      if (state.creating || state.actionPending) {
        return;
      }
      const task = String(els.taskInput ? els.taskInput.value : "").trim();
      const agentIds = selectedIds();
      if (agentIds.length < 2) {
        setFormStatus(t("crowd.select_at_least"), true);
        return;
      }
      const invalid = invalidScale();
      if (!task || invalid) {
        setFormStatus(invalid || t("crowd.form_status_select"), true);
        return;
      }
      const generation = invalidateSession();
      state.creating = true;
      state.formStatus.error = false;
      renderWorkspace();
      const payload = core.buildPayload({
        task: task,
        criteria: String(els.criteriaInput ? els.criteriaInput.value : ""),
        strategy: state.strategy,
        agentIds: agentIds,
        rounds: roundsValue(),
        participantsPerRound: Math.min(
          participantsValue(),
          agentIds.length,
        ),
        pruneEnabled: Boolean(els.pruneEnabled && els.pruneEnabled.checked),
        keep: keepValue(),
        exploreRatio: state.defaults.explore_ratio ?? DEFAULT_PRUNE.explore_ratio,
      });
      try {
        const session = await request("/api/crowdsourcing/sessions", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        if (generation !== state.generation) {
          return;
        }
        state.creating = false;
        openSession(session);
        loadSessions();
      } catch (error) {
        if (generation !== state.generation) {
          return;
        }
        state.creating = false;
        renderWorkspace();
        setFormStatus(error.message, true);
        schedulePoll();
      }
    }

    /* -- controls ------------------------------------------------------ */

    async function changeSession(action) {
      if (!state.session || state.creating || state.actionPending) {
        return;
      }
      if (action === "cancel" && !scope.confirm(t("crowd.confirm_cancel"))) return;
      state.sessionError = "";
      const sessionId = String(state.session.id);
      const generation = invalidateSession();
      state.actionGeneration += 1;
      const candidate = {
        generation: generation,
        sessionId: sessionId,
        actionGeneration: state.actionGeneration,
        action: action,
      };
      state.actionPending = candidate;
      const busyBtn = action === "pause"
        ? els.pauseBtn
        : action === "resume" ? els.resumeBtn : els.cancelBtn;
      let release = null;
      if (busyBtn && typeof scope.setButtonBusy === "function") {
        const key = {pause: "collab.pausing", resume: "collab.resuming", cancel: "collab.cancelling"}[action];
        release = scope.setButtonBusy(busyBtn, key, t(key));
      }
      renderWorkspace();
      try {
        const session = await request(
          "/api/crowdsourcing/sessions/"
          + encodeURIComponent(sessionId)
          + "/"
          + action,
          {method: "POST", body: "{}"},
        );
        if (!isCurrentAction(candidate)) {
          return;
        }
        state.session = session;
        state.actionPending = null;
        if (release) {
          release();
        }
        renderWorkspace();
        loadSessions();
        refreshSession();
      } catch (error) {
        if (!isCurrentAction(candidate)) {
          return;
        }
        state.actionPending = null;
        if (release) {
          release();
        }
        state.sessionError = error.message;
        renderWorkspace();
        schedulePoll();
      }
    }

    function isCurrentAction(candidate) {
      return Boolean(
        state.actionPending
        && candidate
        && state.actionPending.actionGeneration === candidate.actionGeneration
        && state.actionPending.action === candidate.action
        && isCurrent(candidate)
      );
    }

    /* -- wiring -------------------------------------------------------- */

    function bindEvents() {
      function updateForm() {
        state.formStatus.error = false;
        renderComposer();
      }
      [els.taskInput, els.criteriaInput, els.rounds, els.participants, els.keep].forEach(input => {
        input?.addEventListener("input", updateForm);
      });
      els.pruneEnabled?.addEventListener("change", updateForm);
      if (els.poolSearch) {
        els.poolSearch.addEventListener("input", function () {
          state.poolNotice = "";
          renderPool();
          renderPoolNote();
          if (els.poolGrid) els.poolGrid.scrollTop = 0;
        });
      }
      if (els.poolAll) {
        els.poolAll.addEventListener("click", () => selectAgents());
      }
      if (els.poolRandom) {
        els.poolRandom.addEventListener("click", function () {
          if (els.poolCount && !els.poolCount.reportValidity()) return;
          selectAgents(Number(els.poolCount?.value || 1));
        });
      }
      if (els.poolClear) {
        els.poolClear.addEventListener("click", clearAgents);
      }
      if (els.startBtn) {
        els.startBtn.addEventListener("click", startSession);
      }
      els.newTaskBtn?.addEventListener("click", () => openSession(null));
      if (els.refreshSessionsBtn) {
        els.refreshSessionsBtn.addEventListener("click", loadSessions);
      }
      if (els.pauseBtn) {
        els.pauseBtn.addEventListener("click", function () {
          changeSession("pause");
        });
      }
      if (els.resumeBtn) {
        els.resumeBtn.addEventListener("click", function () {
          changeSession("resume");
        });
      }
      if (els.cancelBtn) {
        els.cancelBtn.addEventListener("click", function () {
          changeSession("cancel");
        });
      }
      function syncPolling() {
        if (document.hidden || els.pane?.hidden) {
          clearPollTimer();
        } else if (
          state.session
          && !state.creating
          && !state.actionPending
        ) {
          // A run that reached its end while the tab sat in the background
          // still owes the workspace its last round.
          refreshSession();
        }
      }
      document.addEventListener("visibilitychange", syncPolling);
      document.addEventListener("gaworld:pane-changed", syncPolling);
    }

    function collectElements() {
      els.pane = document.getElementById("paneCrowd");
      els.history = document.getElementById("crowdHistory");
      els.historyBtn = document.getElementById("crowdHistoryBtn");
      els.historyError = els.history?.querySelector(".history-error");
      els.sessionNotice = document.getElementById("crowdSessionNotice");
      els.newTaskBtn = document.getElementById("crowdNewTaskBtn");
      els.status = document.getElementById("crowdStatus");
      els.taskInput = document.getElementById("crowdTaskInput");
      els.criteriaInput = document.getElementById("crowdCriteriaInput");
      els.strategyGrid = document.getElementById("crowdStrategyGrid");
      els.poolSearch = document.getElementById("crowdPoolSearch");
      els.poolCount = document.getElementById("crowdPoolCount");
      if (els.poolCount) els.poolCount.required = true;
      els.poolAll = document.getElementById("crowdPoolAll");
      els.poolRandom = document.getElementById("crowdPoolRandom");
      els.poolClear = document.getElementById("crowdPoolClear");
      els.poolNote = document.getElementById("crowdPoolNote");
      els.poolGrid = document.getElementById("crowdPoolGrid");
      els.rounds = document.getElementById("crowdRounds");
      els.participants = document.getElementById("crowdParticipants");
      els.keep = document.getElementById("crowdKeep");
      els.pruneEnabled = document.getElementById("crowdPruneEnabled");
      els.costEstimate = document.getElementById("crowdCostEstimate");
      els.startBtn = document.getElementById("crowdStartBtn");
      els.formStatus = document.getElementById("crowdFormStatus");
      els.refreshSessionsBtn = document.getElementById("crowdRefreshSessionsBtn");
      els.sessionList = document.getElementById("crowdSessionList");
      els.sessionCode = document.getElementById("crowdSessionCode");
      els.activeTitle = document.getElementById("crowdActiveTitle");
      els.pauseBtn = document.getElementById("crowdPauseBtn");
      els.resumeBtn = document.getElementById("crowdResumeBtn");
      els.cancelBtn = document.getElementById("crowdCancelBtn");
      els.progressText = document.getElementById("crowdProgressText");
      els.progress = document.getElementById("crowdProgress");
      els.progressBar = document.getElementById("crowdProgressBar");
      els.roundStrip = document.getElementById("crowdRoundStrip");
      els.clearingPrice = document.getElementById("crowdClearingPrice");
      els.bidTable = document.getElementById("crowdBidTable");
      els.agreement = document.getElementById("crowdAgreement");
      els.attemptList = document.getElementById("crowdAttemptList");
      els.survivorCount = document.getElementById("crowdSurvivorCount");
      els.leaderboard = document.getElementById("crowdLeaderboard");
      els.eventCursor = document.getElementById("crowdEventCursor");
      els.activityFeed = document.getElementById("crowdActivityFeed");
      els.callCount = document.getElementById("crowdCallCount");
      els.finalAnswer = document.getElementById("crowdFinalAnswer");
      els.artifactList = document.getElementById("crowdArtifactList");
      if (els.pauseBtn) {
        els.pauseBtn.dataset.action = "pause";
      }
      if (els.resumeBtn) {
        els.resumeBtn.dataset.action = "resume";
      }
      if (els.cancelBtn) {
        els.cancelBtn.dataset.action = "cancel";
      }
    }

    function init() {
      collectElements();
      if (!els.strategyGrid && !els.formStatus && !els.poolGrid) {
        return;
      }
      bindEvents();
      renderWorkspace();
      renderStrategies();
      renderPool();
      renderEmptyActivity();
      setFormStatus(t("crowd.loading_roster"), false);
      Promise.all([loadStrategies(), loadAgents(), loadSessions()]);
    }

    /* The pane is drawn from JS, so a language switch has to redraw it. The
     * activity feed is left alone: its entries are a log of what happened at
     * the time, and rebuilding them would mean keeping the raw events around
     * only to re-translate history. */
    document.addEventListener("locale-changed", function () {
      if (!els.strategyGrid && !els.formStatus) {
        return;
      }
      renderStrategies();
      renderPool();
      renderWorkspace();
      const placeholder = els.activityFeed
        ? els.activityFeed.querySelector("[data-activity-empty]")
        : null;
      if (placeholder) {
        placeholder.remove();
        renderEmptyActivity();
      }
    });

    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", init);
    } else {
      init();
    }
  }

  return {
    boot: boot,
    formatPercent: formatPercent,
  };
}));
