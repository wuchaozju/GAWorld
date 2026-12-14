
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
(function (root, factory) {
  "use strict";

  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.GAWorldCooperationPage = api;
  }
  if (root && root.document) {
    api.boot();
  }
}(typeof window !== "undefined" ? window : globalThis, function () {
  "use strict";

  /* The page is required headlessly by tests/test_collaboration_frontend.py,
     where i18n.js is not loaded. Delegate to the globals when they exist and
     fall back to the key so the module stays importable either way; in the
     browser collaboration.html loads i18n.js first, so the globals are there. */
  const t = (key) => (typeof __ === "function" ? __(key) : key);
  const tf = (key, params) => (typeof __f === "function" ? __f(key, params) : key);

  function safeArtifactUrl(rawUrl, sessionId, baseHref, rawScope) {
    const cleanSessionId = String(sessionId || "");
    if (
      typeof rawUrl !== "string"
      || !rawUrl.trim()
      || typeof rawScope !== "string"
      || !rawScope.startsWith("/")
      || rawScope.startsWith("//")
      || !rawUrl.startsWith(rawScope)
      || !/^cs_[A-Za-z0-9_-]+$/.test(cleanSessionId)
      || rawScope.includes("\\")
      || /%2e|%2f|%5c/i.test(rawScope)
      || rawScope.split("/").some(function (segment) {
        return segment === "." || segment === "..";
      })
    ) {
      return null;
    }
    try {
      const base = new URL(baseHref);
      const scope = new URL(rawScope, base);
      const parsed = new URL(rawUrl, base);
      if (
        parsed.origin !== base.origin
        || parsed.username
        || parsed.password
        || parsed.search
        || parsed.hash
        || scope.origin !== base.origin
        || scope.username
        || scope.password
        || scope.search
        || scope.hash
      ) {
        return null;
      }
      const expectedSuffix = "/"
        + encodeURIComponent(cleanSessionId)
        + "/artifacts/";
      if (
        !scope.pathname.endsWith(expectedSuffix)
        || /%2e|%2f|%5c/i.test(scope.pathname)
        || !parsed.pathname.startsWith(scope.pathname)
      ) {
        return null;
      }
      const decodedScope = decodeURIComponent(scope.pathname);
      if (
        decodedScope.includes("\\")
        || decodedScope.split("/").some(function (segment) {
          return segment === "." || segment === "..";
        })
        || /[\u0000-\u001f\u007f]/.test(decodedScope)
      ) {
        return null;
      }
      const encodedFilename = parsed.pathname.slice(scope.pathname.length);
      if (
        !encodedFilename
        || encodedFilename.includes("/")
        || /%2f|%5c/i.test(encodedFilename)
      ) {
        return null;
      }
      const filename = decodeURIComponent(encodedFilename);
      if (
        !filename
        || filename === "."
        || filename === ".."
        || filename.includes("/")
        || filename.includes("\\")
        || /%2e|%2f|%5c/i.test(filename)
        || /[\u0000-\u001f\u007f]/.test(filename)
      ) {
        return null;
      }
      return parsed.pathname;
    } catch (_) {
      return null;
    }
  }

  function isLatestRequest(currentGeneration, requestGeneration) {
    return currentGeneration === requestGeneration;
  }

  function reviewText(content) {
    // Older histories can hold the raw model reply, sometimes cut off
    // mid-feedback. Keep the recorded verdict and only clean up its text.
    const raw = content.trim().replace(/^```(?:json)?\s*/i, "").replace(/\s*```$/, "");
    if (!raw.startsWith("{")) return content;
    try {
      const reply = JSON.parse(raw);
      if (typeof reply.feedback === "string") return reply.feedback;
      if (typeof reply.approved === "boolean" && Object.keys(reply).length === 1) return "";
    } catch (_) {
      const partial = raw.match(/"feedback"\s*:\s*"((?:[^"\\]|\\.)+)$/);
      if (partial) {
        try {
          return JSON.parse('"' + partial[1] + '"') + "…";
        } catch (_) {
          // Preserve unrecognised text verbatim.
        }
      }
    }
    return content;
  }

  function activityEntry(event, context) {
    const scope = context || {};
    const names = scope.names || {};
    const roles = scope.roles || {};
    const plan = Array.isArray(scope.plan) ? scope.plan : [];
    const type = String(event && event.type || "event");
    const metadata = (event && event.metadata) || {};
    const content = String(event && event.content || "");
    const rawAgentId = event ? event.agent_id : null;
    const hasAgent = rawAgentId !== null && rawAgentId !== undefined;
    const agentId = hasAgent ? Number(rawAgentId) : null;

    function nameOf(candidate) {
      const id = Number(candidate);
      return String(names[id] || tf("cl.resident_n", { id: id }));
    }

    const badges = [];
    if (hasAgent) {
      const role = String(roles[String(agentId)] || "").trim();
      if (role) {
        badges.push(role);
      }
      if (Number(scope.leaderId) === agentId) {
        badges.push(t("cl.leader"));
      }
    }

    const stepIndex = Number(metadata.step_index);
    const hasStep = Number.isInteger(stepIndex);
    const step = hasStep ? plan[stepIndex] : null;
    const stepLabel = step
      ? tf("cl.step_n", { n: stepIndex + 1 }) + " · " + String(step.title || "")
      : "";
    const phase = String(metadata.phase || "");
    let round = hasStep ? tf("cl.round_n", { n: stepIndex + 1 }) : "";
    if (metadata.final === true || phase === "synthesis") {
      round = t("cl.round_synthesis");
    }
    const excerpt = String(metadata.excerpt || "");

    let action = content || type.toUpperCase();
    let detail = "";
    let speech = "";

    if (type === "turn_started") {
      action = t({
        execute: "cl.turn_execute",
        review: "cl.turn_review",
        revision: "cl.turn_revision",
        synthesis: "cl.turn_synthesis",
      }[phase] || "cl.turn_default");
      detail = [stepLabel, content].filter(Boolean).join(" · ");
    } else if (type === "artifact") {
      action = t(metadata.final === true ? "cl.artifact_final" : "cl.artifact_sub");
      detail = [stepLabel, content].filter(Boolean).join(" · ");
      speech = excerpt;
    } else if (type === "revision") {
      action = t("cl.revision_done");
      detail = [stepLabel, content].filter(Boolean).join(" · ");
      speech = excerpt;
    } else if (type === "review") {
      action = t(metadata.approved === true ? "cl.review_approved" : "cl.review_changes");
      detail = [stepLabel, String(metadata.artifact || "")]
        .filter(Boolean)
        .join(" · ");
      speech = reviewText(content);
    } else if (type === "plan_created") {
      const steps = Array.isArray(metadata.plan) ? metadata.plan : [];
      detail = steps.length ? tf("cl.plan_steps", { count: steps.length }) : "";
    } else if (type === "role_assigned") {
      detail = metadata.leader_id === null || metadata.leader_id === undefined
        ? ""
        : tf("cl.leader_is", { name: nameOf(metadata.leader_id) });
    } else if (type === "created") {
      action = t("cl.created");
      detail = content;
    } else if (type === "error") {
      action = t("cl.errored");
      speech = content;
    }

    return {
      type,
      speaker: hasAgent ? nameOf(agentId) : t("cl.system"),
      role: badges.join(" · "),
      round,
      action,
      detail,
      speech,
    };
  }

  function boot() {
    const core = window.GAWorldCollaborationCore;
    if (!core) {
      return;
    }

    const state = {
      agents: [],
      byId: new Map(),
      matches: [],
      loading: true,
      rosterError: "",
      agentDetails: new Map(),
      detailLoading: new Set(),
      selected: new Set(),
      roles: new Map(),
      sessions: [],
      session: null,
      generation: 0,
      lastSeq: 0,
      pollTimer: null,
      polling: null,
      actionGeneration: 0,
      actionPending: null,
      creating: false,
      listGeneration: 0,
      // Which of the two panes is on screen. The page now hosts "简单协作
      // 任务" and "群体智能众包" side by side, and the hidden one must stop
      // polling — a crowd session costs model calls, and so does a
      // cooperation session.
      pane: "simple",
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
        throw new Error(t("cl.missing_response"));
      }
      if (!payload || typeof payload !== "object") throw new Error(t("cl.missing_response"));
      if (!response.ok || (payload.error && !(payload.id && payload.status))) {
        throw new Error(String(payload.error || "HTTP " + response.status));
      }
      if ((options?.method === "POST" || /\/sessions\/[^/]+$/.test(path)) && (!payload.id || !payload.status)) {
        throw new Error(t("cl.missing_response"));
      }
      return payload;
    }

    function setFormStatus(message, error) {
      els.formStatus.textContent = String(message || "");
      els.formStatus.classList.toggle("is-error", Boolean(error));
    }

    function clearPollTimer() {
      if (state.pollTimer !== null) {
        window.clearTimeout(state.pollTimer);
        state.pollTimer = null;
      }
    }

    function identity(generation, sessionId) {
      return {generation, sessionId};
    }

    function currentIdentity() {
      return identity(
        state.generation,
        state.session ? state.session.id : null,
      );
    }

    function isCurrent(candidate) {
      return core.isCurrentPoll(currentIdentity(), candidate);
    }

    function invalidateSession() {
      clearPollTimer();
      state.generation += 1;
      state.polling = null;
      state.actionPending = null;
      return state.generation;
    }

    function agentFor(agentId) {
      return state.byId.get(Number(agentId));
    }

    function agentName(agentId) {
      const agent = agentFor(agentId);
      return agent
        ? String(agent.name || tf("cl.resident_n", { id: agentId }))
        : tf("cl.resident_n", { id: agentId });
    }

    function capabilityHint(agentId) {
      const detail = state.agentDetails.get(Number(agentId));
      if (!detail) {
        return state.detailLoading.has(Number(agentId))
          ? t("cl.caps_loading")
          : t("cl.caps_hint");
      }
      const capabilities = detail.capabilities || {};
      const values = []
        .concat(capabilities.skills || [])
        .concat(capabilities.deliverables || [])
        .filter(Boolean)
        .slice(0, 3);
      return values.length ? values.join(" · ") : t("cl.caps_none");
    }

    function selectedIds() {
      return core.normalizeAgentIds(Array.from(state.selected));
    }

    function selectedRoles() {
      const roles = {};
      selectedIds().forEach(function (agentId) {
        const value = String(state.roles.get(agentId) || "").trim();
        if (value) {
          roles[String(agentId)] = value;
        }
      });
      return roles;
    }

    function method() {
      return window.OrganizationMethodPicker?.selected() || null;
    }

    function avatar(agent) {
      const frame = document.createElement("span");
      frame.className = "avatar";
      frame.setAttribute("aria-hidden", "true");
      frame.textContent = Array.from(agent.name || "?")[0];
      const img = document.createElement("img");
      img.alt = "";
      img.loading = "lazy";
      img.addEventListener("error", () => img.remove());
      img.src = gwURL("/api/agents/" + Number(agent.id) + "/avatar");
      frame.appendChild(img);
      return frame;
    }

    function renderMemberPicker() {
      const list = els.memberPicker;
      list.replaceChildren();
      for (const agent of state.agents) {
        const id = Number(agent.id);
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.agent = String(id);
        button.className = "member-card";
        const info = document.createElement("span");
        const name = document.createElement("strong");
        name.textContent = agentName(id);
        const number = document.createElement("small");
        number.textContent = "#" + id;
        const job = document.createElement("span");
        job.className = "member-job";
        job.textContent = String(agent.job || "").split(/[，。；,;\n]/)[0] || agent.residence || t("cl.no_job");
        button.title = [agent.name, agent.residence, agent.job].filter(Boolean).join(" · ");
        info.append(name, number, job);
        const check = document.createElement("span");
        check.className = "member-check";
        check.setAttribute("aria-hidden", "true");
        button.append(avatar(agent), info, check);
        button.addEventListener("click", () => toggleMember(id));
        list.appendChild(button);
      }
      const empty = document.createElement("p");
      empty.className = "empty-state";
      empty.textContent = state.agents.length ? t("cl.none") : t(state.loading ? "collab.loading_roster" : "cl.no_agents");
      if (state.rosterError) {
        const retry = document.createElement("button");
        retry.className = "text-action";
        retry.type = "button";
        retry.textContent = t("cl.retry");
        retry.addEventListener("click", () => {
          retry.disabled = true;
          loadAgents();
        });
        empty.append(" ", retry);
      }
      list.appendChild(empty);
      filterMembers();
    }

    function filterMembers() {
      const query = els.memberSearch.value.trim().toLowerCase();
      state.matches = [];
      state.agents.forEach((agent, index) => {
        const match = window.GAWorldCrowdsourcingCore.matchesAgent(agent, query)
          || String(agent.residence || "").toLowerCase().includes(query);
        els.memberPicker.children[index].hidden = !match;
        if (match) state.matches.push(Number(agent.id));
      });
      els.memberPicker.lastElementChild.hidden = Boolean(state.matches.length);
      els.memberCount.textContent = tf(query ? "crowd.pool_matches" : "cl.total", { count: state.matches.length });
      els.memberPicker.scrollTop = 0;
      updateSampleButton();
    }

    function targetSize() {
      const choice = method();
      return choice && !choice.builtin ? choice.method.roles.length : 3;
    }

    function updateSampleButton() {
      const count = targetSize();
      els.sampleTeamBtn.title = tf("cl.sample_info", { count: count });
      els.sampleTeamBtn.disabled = state.creating || state.selected.size >= count
        || !state.matches.some(id => !state.selected.has(id));
    }

    function sampleTeam() {
      const pool = state.matches.filter(id => !state.selected.has(id));
      const ids = window.GAWorldCrowdsourcingCore.randomSample(pool, targetSize() - state.selected.size);
      for (const id of ids) {
        state.selected.add(id);
        loadAgentDetail(id);
      }
      renderTeam();
    }

    function renderLeaderSelect() {
      const previous = els.leaderSelect.value;
      els.leaderSelect.replaceChildren(new Option(t("cl.leader_auto"), ""));
      selectedIds().forEach(id => {
        els.leaderSelect.add(new Option(agentName(id) + " · #" + id, String(id)));
      });
      els.leaderSelect.value = state.selected.has(Number(previous)) ? previous : "";
    }

    function renderRoleOverrides() {
      const choice = method();
      els.teamRows.replaceChildren();
      els.teamCount.textContent = tf("cl.selected", { count: state.selected.size });
      els.clearTeamBtn.hidden = !state.selected.size;
      els.teamEmpty.hidden = Boolean(state.selected.size);
      els.roleNote.hidden = !state.selected.size || Boolean(choice);
      els.leaderField.hidden = Boolean(choice);
      els.leaderSelect.disabled = Boolean(choice);
      selectedIds().forEach((id, index) => {
        const row = document.createElement("div");
        row.className = "role-row";
        const label = document.createElement("label");
        label.htmlFor = "role-agent-" + id;
        label.textContent = agentName(id);
        label.title = agentName(id) + " · #" + id;
        const input = document.createElement("input");
        input.id = label.htmlFor;
        input.className = "role-input";
        input.placeholder = t("cl.role_auto");
        input.value = choice
          ? (choice.method.roles[index] || tf("cl.method_role", { n: index + 1 }))
          : state.roles.get(id) || "";
        input.disabled = Boolean(choice);
        input.addEventListener("input", () => state.roles.set(id, input.value));
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "remove-member";
        remove.textContent = "×";
        remove.setAttribute("aria-label", tf("cl.remove", { name: agentName(id) }));
        remove.addEventListener("click", () => {
          toggleMember(id);
          (els.teamRows.children[index]?.querySelector("button") || els.memberSearch).focus();
        });
        const skills = document.createElement("span");
        skills.className = "role-skills";
        skills.id = "role-skills-" + id;
        skills.textContent = capabilityHint(id);
        input.setAttribute("aria-describedby", skills.id);
        row.append(avatar(agentFor(id)), label, input, remove, skills);
        els.teamRows.appendChild(row);
      });
    }

    function formIssue() {
      const choice = method();
      const count = state.selected.size;
      if (!state.agents.length) return state.rosterError || t(state.loading ? "collab.loading_roster" : "cl.roster_empty");
      if (choice?.builtin && count > 12) return t("cl.builtin_size");
      if (choice && !choice.builtin && count !== choice.method.roles.length) {
        return tf("cl.method_size", { count: choice.method.roles.length });
      }
      if (!els.taskInput.value.trim()) return t(count < 2 ? "cl.form_incomplete" : "cl.enter_task");
      if (count < 2) return tf("cl.need_members", { count: 2 - count });
      return "";
    }

    function updateDraft() {
      const issue = formIssue();
      els.taskLength.textContent = tf("cl.chars", { count: Array.from(els.taskInput.value).length });
      els.startTaskBtn.disabled = Boolean(issue) || state.creating;
      els.startTaskBtn.querySelector("span").textContent = t(state.creating ? "cl.creating" : "collab.start");
      setFormStatus(state.creating ? t("cl.creating") : issue || t("cl.default_ready"), state.rosterError);
    }

    function renderTeam() {
      for (const button of els.memberPicker.querySelectorAll(".member-card")) {
        const selected = state.selected.has(Number(button.dataset.agent));
        button.classList.toggle("is-selected", selected);
        button.setAttribute("aria-pressed", String(selected));
      }
      renderLeaderSelect();
      renderRoleOverrides();
      document.dispatchEvent(new CustomEvent("collab:roster-change", { detail: { count: state.selected.size } }));
      updateSampleButton();
      updateDraft();
    }

    function loadAgentDetail(id) {
      if (state.agentDetails.has(id) || state.detailLoading.has(id)) return;
      state.detailLoading.add(id);
      request("/api/agents/" + id + "/detail")
        .then(detail => state.agentDetails.set(id, { capabilities: detail.capabilities }))
        .catch(() => state.agentDetails.set(id, {}))
        .finally(() => {
          state.detailLoading.delete(id);
          const skills = document.getElementById("role-skills-" + id);
          if (skills) skills.textContent = capabilityHint(id);
          const card = els.memberPicker.querySelector('[data-agent="' + id + '"]');
          if (card) card.title += " · " + capabilityHint(id);
        });
    }

    function toggleMember(agentId) {
      if (state.creating || state.actionPending) return;
      if (state.selected.has(agentId)) {
        state.selected.delete(agentId);
        state.roles.delete(agentId);
      } else {
        state.selected.add(agentId);
        loadAgentDetail(agentId);
      }
      renderTeam();
    }

    function statusLabel(status) {
      return t(window.GAWorldCrowdsourcingCore.formatStatus(status));
    }

    function bindHistory(dialog) {
      const trigger = document.getElementById(dialog.id + "Btn");
      const input = dialog.querySelector("input");
      const list = dialog.querySelector(".session-list");
      const refresh = dialog.querySelector(".section-head button");
      function filter() {
        const rows = list.querySelectorAll(".session-entry");
        trigger.querySelector("b").textContent = rows.length || "";
        const query = input.value.toLowerCase().trim();
        let found = false;
        for (const row of rows) {
          row.hidden = !(row.textContent + " " + row.dataset.sessionId).toLowerCase().includes(query);
          if (!row.hidden) found = true;
        }
        dialog.querySelector(".history-missing").hidden = !rows.length || found;
      }
      input.addEventListener("input", filter);
      new MutationObserver(filter).observe(list, { childList: true });
      trigger.addEventListener("click", () => {
        input.value = "";
        filter();
        dialog.showModal();
        input.focus();
        refresh.click();
      });
    }

    function renderSessionList() {
      els.sessionList.replaceChildren();
      if (!state.sessions.length) {
        const empty = document.createElement("p");
        empty.className = "empty-state";
        empty.textContent = t("cl.no_sessions");
        els.sessionList.appendChild(empty);
        return;
      }
      const locked = state.creating || Boolean(state.actionPending);
      state.sessions.forEach(function (session) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "session-entry";
        button.dataset.status = session.status;
        button.dataset.sessionId = session.id;
        button.classList.toggle(
          "is-active",
          Boolean(state.session && state.session.id === session.id),
        );
        button.disabled = locked;
        const title = document.createElement("strong");
        title.textContent = String(session.task || session.title || session.id);
        const meta = document.createElement("span");
        const date = new Date(session.created_at);
        meta.textContent = [
          statusLabel(session.status),
          tf("cl.members", { n: (session.member_ids || []).length }),
          Number.isFinite(date.getTime()) ? date.toLocaleString(document.documentElement.lang, {
            dateStyle: "medium", timeStyle: "short",
          }) : session.id,
        ].join(" · ");
        button.append(title, meta);
        button.addEventListener("click", function () {
          openSession(session);
        });
        els.sessionList.appendChild(button);
      });
    }

    function renderEmptyActivity() {
      if (els.activityFeed.childElementCount) {
        return;
      }
      const empty = document.createElement("p");
      empty.className = "empty-state";
      empty.dataset.activityEmpty = "true";
      empty.textContent = t("cl.activity_empty");
      els.activityFeed.appendChild(empty);
    }

    function activityContext() {
      const session = state.session;
      const names = {};
      state.agents.forEach(function (agent) {
        names[Number(agent.id)] = String(agent.name || "");
      });
      return {
        names,
        roles: Object.assign(
          {},
          session && session.role_overrides || {},
          session && session.roles || {},
        ),
        leaderId: session ? session.leader_id : null,
        plan: session && Array.isArray(session.plan) ? session.plan : [],
      };
    }

    function appendEvents(events) {
      if (!events?.length) return;
      const context = activityContext();
      const feed = els.activityFeed;
      // Keep the feed pinned to the newest turn only while the observer is
      // already at the bottom; otherwise reading an earlier round would be
      // interrupted every poll.
      const pinned = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 40;
      (Array.isArray(events) ? events : []).forEach(function (event) {
        const sequence = Number(event.seq || 0);
        if (sequence <= state.lastSeq) {
          return;
        }
        state.lastSeq = sequence;
        const empty = els.activityFeed.querySelector(
          "[data-activity-empty]",
        );
        if (empty) {
          empty.remove();
        }
        const entry = activityEntry(event, context);
        const item = document.createElement("article");
        item.className = "activity-event";
        item.classList.toggle("is-speech", Boolean(entry.speech));
        item.dataset.eventType = entry.type;
        const time = document.createElement("time");
        time.textContent = "#" + String(sequence).padStart(4, "0");
        const body = document.createElement("div");
        const head = document.createElement("div");
        head.className = "activity-speaker";
        const speaker = document.createElement("strong");
        speaker.textContent = entry.speaker;
        head.appendChild(speaker);
        if (entry.role) {
          const role = document.createElement("span");
          role.className = "activity-role";
          role.textContent = entry.role;
          head.appendChild(role);
        }
        if (entry.round) {
          const round = document.createElement("span");
          round.className = "activity-round";
          round.textContent = entry.round;
          head.appendChild(round);
        }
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
        if (entry.speech) {
          const speech = document.createElement("p");
          speech.className = "activity-speech";
          speech.textContent = entry.speech;
          body.appendChild(speech);
        }
        item.append(time, body);
        feed.appendChild(item);
      });
      els.eventCursor.textContent = "SEQ "
        + String(state.lastSeq).padStart(4, "0");
      renderEmptyActivity();
      if (pinned) {
        feed.scrollTop = feed.scrollHeight;
      }
    }

    function renderActiveTeam() {
      els.activeTeam.replaceChildren();
      const session = state.session;
      if (!session || !(session.member_ids || []).length) {
        const empty = document.createElement("p");
        empty.className = "empty-state";
        empty.textContent = t("cl.team_empty");
        els.activeTeam.appendChild(empty);
        els.leaderBadge.textContent = t("cl.leader_unset");
        return;
      }
      const roles = Object.assign(
        {},
        session.role_overrides || {},
        session.roles || {},
      );
      (session.member_ids || []).forEach(function (agentId) {
        const card = document.createElement("article");
        card.className = "active-member";
        const id = document.createElement("b");
        id.textContent = "#" + String(agentId);
        const name = document.createElement("strong");
        name.textContent = agentName(agentId);
        const role = document.createElement("span");
        role.textContent = String(roles[String(agentId)] || t("cl.role_pending"));
        card.append(id, name, role);
        els.activeTeam.appendChild(card);
      });
      els.leaderBadge.textContent = session.leader_id
        ? tf("cl.leader_is", { name: agentName(session.leader_id) })
        : t("cl.leader_auto_note");
    }

    function renderPlan() {
      els.taskPlan.replaceChildren();
      const session = state.session;
      const plan = session && Array.isArray(session.plan)
        ? session.plan
        : [];
      if (!plan.length) {
        const empty = document.createElement("li");
        empty.className = "empty-state";
        empty.textContent = t("cl.plan_empty");
        els.taskPlan.appendChild(empty);
        els.currentStepText.textContent = t("cl.plan_waiting");
        els.progressText.textContent = "0 / 0";
        els.taskProgress.setAttribute("aria-valuenow", "0");
        els.taskProgressBar.style.width = "0%";
        return;
      }
      const currentStep = Number(session.current_step || 0);
      const completed = plan.filter(function (step, index) {
        return step.status === "completed" || index < currentStep;
      }).length;
      const progress = Math.round((completed / plan.length) * 100);
      els.progressText.textContent = String(completed)
        + " / "
        + String(plan.length);
      els.taskProgress.setAttribute("aria-valuenow", String(progress));
      els.taskProgressBar.style.width = String(progress) + "%";
      const running = session.status === "running";
      const liveStep = running && !session.organization_method && currentStep < plan.length;
      els.currentStepText.textContent = liveStep
        ? tf("cl.current_step", { n: currentStep + 1, name: agentName(plan[currentStep].agent_id) })
        : running && currentStep >= plan.length ? t("cl.last_step") : statusLabel(session.status);

      plan.forEach(function (step, index) {
        const item = document.createElement("li");
        item.className = "plan-step";
        item.classList.toggle("is-current", liveStep && index === currentStep);
        item.classList.toggle(
          "is-completed",
          step.status === "completed" || index < currentStep,
        );
        const body = document.createElement("div");
        const title = document.createElement("strong");
        title.textContent = String(step.title || t("cl.step_untitled"));
        const owner = document.createElement("span");
        owner.textContent = agentName(step.agent_id)
          + (step.artifact ? " · " + String(step.artifact) : "");
        body.append(title, owner);
        const status = document.createElement("span");
        status.className = "step-status";
        status.textContent = item.classList.contains("is-completed") ? statusLabel("completed")
          : liveStep && index === currentStep ? statusLabel("running") : t("cl.pending");
        item.append(body, status);
        els.taskPlan.appendChild(item);
      });
    }

    function artifactName(artifact) {
      if (artifact && artifact.filename) {
        return String(artifact.filename);
      }
      if (artifact && artifact.path) {
        const parts = String(artifact.path).split("/");
        return parts[parts.length - 1] || "artifact";
      }
      return "artifact";
    }

    function downloadUrl(artifact) {
      const id = state.session.id;
      const name = artifactName(artifact);
      // Older servers publish repo-relative URLs for plain cooperation.
      // Only registered files are served by the authenticated download route.
      const scope = state.session.artifact_base_url;
      if (artifact.url && !safeArtifactUrl(artifact.url, id, location.href, scope)) return null;
      if (artifact.path && artifact.path !== "artifacts/" + name) return null;
      if (!artifact.path && !artifact.url) return null;
      if (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(name)) return null;
      const base = "/api/collaboration/files/" + id + "/artifacts/";
      return safeArtifactUrl(base + name, id, location.href, base);
    }

    async function previewFile(name, url) {
      const dialog = els.filePreview;
      els.previewTitle.textContent = name;
      els.previewDownload.href = gwURL(url);
      els.previewDownload.download = name;
      els.previewText.textContent = t("cl.preview_loading");
      dialog.showModal();
      const controller = new AbortController();
      dialog.addEventListener("close", () => controller.abort(), { once: true });
      try {
        const response = await fetch(gwURL(url), { signal: controller.signal });
        if (!response.ok || /text\/html/.test(response.headers.get("content-type"))) {
          throw new Error("Preview unavailable");
        }
        const content = await response.text();
        if (!controller.signal.aborted) els.previewText.textContent = content;
      } catch (_) {
        if (!controller.signal.aborted) els.previewText.textContent = t("cl.preview_error");
      }
    }

    function renderArtifacts() {
      const artifacts = state.session?.artifacts || [];
      const signature = JSON.stringify([state.session?.id, artifacts, document.documentElement.lang]);
      if (state.artifactSignature === signature) return;
      state.artifactSignature = signature;
      els.artifactList.replaceChildren();
      els.artifactCount.textContent = tf("cl.file_count", { count: artifacts.length });
      if (!artifacts.length) {
        const empty = document.createElement("p");
        empty.className = "empty-state";
        empty.textContent = t("cl.artifacts_empty");
        els.artifactList.appendChild(empty);
        return;
      }
      const isFinal = artifact => artifactName(artifact) === "final.md";
      artifacts.slice().sort((a, b) => Number(isFinal(b)) - Number(isFinal(a))).forEach(artifact => {
        const item = document.createElement("div");
        item.className = "artifact-item";
        const safeUrl = downloadUrl(artifact);
        const name = artifactName(artifact);
        const label = document.createElement(safeUrl ? "button" : "span");
        item.classList.toggle("is-final", isFinal(artifact));
        label.textContent = isFinal(artifact) ? t("cl.final_file") + " · " + name : name;
        label.title = name;
        item.appendChild(label);
        if (safeUrl) {
          label.type = "button";
          label.addEventListener("click", () => previewFile(name, safeUrl));
          const save = document.createElement("a");
          save.className = "artifact-download";
          save.href = gwURL(safeUrl);
          save.download = name;
          save.textContent = t("cl.artifact_download");
          save.setAttribute("aria-label", save.textContent + " " + name);
          item.appendChild(save);
        }
        els.artifactList.appendChild(item);
      });
    }

    function showNotice(message) {
      els.sessionNotice.hidden = !message;
      els.sessionNotice.textContent = message || "";
    }

    function editTask(reuse) {
      if (state.creating || state.actionPending) return;
      const session = state.session;
      if (reuse) {
        const chosen = session.organization_method;
        const ids = core.normalizeAgentIds(session.member_ids);
        const picker = els.organizationMethodSelect;
        const previous = picker.value;
        picker.value = chosen?.id || "";
        if (!ids.every(agentFor) || (chosen && (!chosen.id || method()?.version !== chosen.version))) {
          picker.value = previous;
          showNotice(t("cl.reuse_unavailable"));
          return;
        }
        if ((els.taskInput.value.trim() || state.selected.size) && !window.confirm(t("cl.reuse_confirm"))) {
          picker.value = previous;
          return;
        }
        els.taskInput.value = session.task || "";
        els.memberSearch.value = "";
        state.selected = new Set(ids);
        ids.forEach(loadAgentDetail);
        state.roles = new Map(ids.map(id => [id, session.role_overrides?.[id] || ""]));
        picker.dispatchEvent(new Event("change"));
        filterMembers();
        renderTeam();
        els.leaderSelect.value = chosen ? "" : String(session.leader_id || "");
      }
      invalidateSession();
      state.session = null;
      renderWorkspace();
      resetActivity();
      updateDraft();
      els.taskInput.focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }

    function renderSessionActions() {
      const session = state.session;
      const status = String(session && session.status || "");
      const locked = state.creating || Boolean(state.actionPending);
      els.pauseTaskBtn.hidden = status !== "running";
      els.resumeTaskBtn.hidden = ![
        "paused",
        "failed",
        "interrupted",
      ].includes(status);
      els.cancelTaskBtn.hidden = !session
        || ["completed", "cancelled"].includes(status);
      [
        els.pauseTaskBtn,
        els.resumeTaskBtn,
        els.cancelTaskBtn,
      ].forEach(function (button) {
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

    function renderWorkspace() {
      const session = state.session;
      els.paneSimple.classList.toggle("has-session", Boolean(session));
      els.paneSimple.querySelector(".composer").inert = state.creating;
      els.taskHistoryBtn.disabled = state.creating || Boolean(state.actionPending);
      els.newTaskBtn.disabled = Boolean(state.actionPending);
      els.reuseTaskBtn.disabled = Boolean(state.actionPending) || !state.agents.length;
      els.taskStatus.textContent = session ? statusLabel(session.status) : t("cl.awaiting_task");
      els.taskStatus.dataset.status = session?.status || "";
      showNotice(session?.error);
      els.sessionCode.textContent = session
        ? String(session.id)
        : "NO ACTIVE SESSION";
      els.activeTaskTitle.textContent = session
        ? String(session.task || session.title || session.id)
        : t("cl.pick_or_start");
      renderSessionActions();
      renderActiveTeam();
      renderPlan();
      renderArtifacts();
      if (!session) updateDraft();
    }

    function schedulePoll() {
      clearPollTimer();
      if (
        document.hidden
        || state.pane !== "simple"
        || state.creating
        || state.actionPending
        || !core.shouldPoll(state.session)
      ) {
        return;
      }
      state.pollTimer = window.setTimeout(function () {
        refreshSession();
      }, 1000);
    }

    async function refreshSession() {
      if (
        !state.session
        || document.hidden
        || state.pane !== "simple"
        || state.creating
        || state.actionPending
      ) {
        return;
      }
      const candidate = identity(state.generation, String(state.session.id));
      if (core.isCurrentPoll(state.polling, candidate)) {
        return;
      }
      state.polling = candidate;
      clearPollTimer();
      const sessionId = encodeURIComponent(String(candidate.sessionId));
      try {
        const [detail, log] = await Promise.allSettled([
          request("/api/collaboration/sessions/" + sessionId),
          request(
            "/api/collaboration/sessions/"
            + sessionId
            + "/events?after="
            + String(state.lastSeq),
          ),
        ]);
        if (!isCurrent(candidate)) {
          return;
        }
        if (detail.status === "rejected") throw detail.reason;
        const previous = state.session;
        state.session = detail.value;
        const changed = previous.status !== state.session.status;
        appendEvents(log.value?.events);
        if (changed || JSON.stringify(previous) !== JSON.stringify(state.session)) {
          renderWorkspace();
        }
        showNotice(state.session.error || log.reason?.message);
        if (changed) loadSessions();
      } catch (error) {
        if (isCurrent(candidate)) {
          showNotice(error.message);
        }
      } finally {
        if (!isCurrent(candidate)) {
          return;
        }
        state.polling = core.releaseCurrentPoll(
          state.polling,
          candidate,
        );
        schedulePoll();
      }
    }

    async function loadAgents() {
      try {
        const payload = await request("/api/agents");
        state.agents = Array.isArray(payload.agents)
          ? payload.agents.slice()
          : [];
        state.rosterError = "";
      } catch (error) {
        state.agents = [];
        state.rosterError = error.message;
      }
      state.byId = new Map(state.agents.map(agent => [Number(agent.id), agent]));
      state.loading = false;
      renderMemberPicker();
      renderTeam();
      renderWorkspace();
    }

    async function loadSessions() {
      state.listGeneration += 1;
      const requestGeneration = state.listGeneration;
      els.refreshSessionsBtn.disabled = true;
      const errorLabel = els.taskHistory.querySelector(".history-error");
      errorLabel.textContent = "";
      try {
        const payload = await request(
          "/api/collaboration/sessions?kind=cooperation",
        );
        if (!isLatestRequest(state.listGeneration, requestGeneration)) {
          return;
        }
        state.sessions = Array.isArray(payload.sessions)
          ? payload.sessions.slice()
          : [];
        renderSessionList();
      } catch (error) {
        if (!isLatestRequest(state.listGeneration, requestGeneration)) {
          return;
        }
        errorLabel.textContent = error.message;
      } finally {
        if (!isLatestRequest(state.listGeneration, requestGeneration)) {
          return;
        }
        els.refreshSessionsBtn.disabled = false;
      }
    }

    function resetActivity() {
      state.lastSeq = 0;
      els.activityFeed.replaceChildren();
      els.eventCursor.textContent = "SEQ 0000";
      renderEmptyActivity();
    }

    function openSession(session) {
      if (state.creating || state.actionPending) {
        return;
      }
      els.taskHistory.close();
      invalidateSession();
      state.session = session;
      resetActivity();
      renderWorkspace();
      focusSession();
      refreshSession();
    }

    function focusSession() {
      if (state.pane !== "simple") return;
      els.activeTaskTitle.focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }

    async function startTask() {
      if (state.creating || state.actionPending) {
        return;
      }
      const agentIds = selectedIds();
      const task = els.taskInput.value.trim();
      if (formIssue()) {
        updateDraft();
        return;
      }
      const previousSession = state.session;
      const generation = invalidateSession();
      state.creating = true;
      state.session = null;
      resetActivity();
      renderWorkspace();
      setFormStatus(t("cl.creating"), false);
      const payload = core.cooperationPayload(
        agentIds,
        task,
        els.leaderSelect.value,
        selectedRoles(),
        method(),
      );
      try {
        const session = await request(
          "/api/collaboration/sessions",
          {
            method: "POST",
            body: JSON.stringify(payload),
          },
        );
        if (generation !== state.generation) {
          return;
        }
        state.creating = false;
        state.session = session;
        resetActivity();
        renderWorkspace();
        focusSession();
        loadSessions();
        refreshSession();
      } catch (error) {
        if (generation !== state.generation) {
          return;
        }
        state.creating = false;
        state.session = previousSession;
        renderWorkspace();
        setFormStatus(error.message, true);
        schedulePoll();
      }
    }

    function actionIdentity(
      generation,
      sessionId,
      actionGeneration,
      action,
    ) {
      return {
        generation,
        sessionId,
        actionGeneration,
        action,
      };
    }

    function isCurrentAction(candidate) {
      return core.isCurrentAction(state.actionPending, candidate)
        && isCurrent(candidate);
    }

    async function changeSession(action) {
      if (!state.session || state.creating || state.actionPending) {
        return;
      }
      const sessionId = String(state.session.id);
      const generation = invalidateSession();
      state.actionGeneration += 1;
      const candidate = actionIdentity(
        generation,
        sessionId,
        state.actionGeneration,
        action,
      );
      state.actionPending = candidate;
      // Flip the trigger button into a busy state so the user sees a
      // "处理中…" label instead of the disappearing pause/resume/cancel
      // trio that renderWorkspace() just hid.
      const busyBtn = document.getElementById(
        action === "pause" ? "pauseTaskBtn"
          : action === "resume" ? "resumeTaskBtn"
          : "cancelTaskBtn"
      );
      if (busyBtn && typeof setButtonBusy === "function") {
        state._busyRelease = setButtonBusy(busyBtn,
          action === "pause" ? "collab.pausing"
            : action === "resume" ? "collab.resuming"
            : "collab.cancelling",
          action === "pause" ? "暂停中…"
            : action === "resume" ? "恢复中…"
            : "取消中…"
        );
      }
      renderWorkspace();
      try {
        const session = await request(
          "/api/collaboration/sessions/"
          + encodeURIComponent(sessionId)
          + "/"
          + action,
          {
            method: "POST",
            body: "{}",
          },
        );
        if (!isCurrentAction(candidate)) {
          return;
        }
        state.session = session;
        state.actionPending = core.releaseCurrentAction(
          state.actionPending,
          candidate,
        );
        if (state._busyRelease) { state._busyRelease(); state._busyRelease = null; }
        renderWorkspace();
        loadSessions();
        refreshSession();
      } catch (error) {
        if (!isCurrentAction(candidate)) {
          return;
        }
        state.actionPending = core.releaseCurrentAction(
          state.actionPending,
          candidate,
        );
        if (state._busyRelease) { state._busyRelease(); state._busyRelease = null; }
        renderWorkspace();
        showNotice(error.message);
        schedulePoll();
      }
    }

    function bindEvents() {
      document.querySelectorAll(".history-dialog").forEach(bindHistory);
      document.querySelectorAll("[data-close]").forEach(btn => {
        btn.addEventListener("click", () => btn.closest("dialog").close());
      });
      document.querySelectorAll("[data-example]").forEach(btn => {
        btn.addEventListener("click", () => {
          const text = t(btn.dataset.example);
          if (els.taskInput.value.trim() && els.taskInput.value !== text && !window.confirm(t("cl.replace"))) return;
          els.taskInput.value = text;
          els.taskInput.focus();
          updateDraft();
        });
      });
      els.memberSearch.addEventListener("input", filterMembers);
      els.sampleTeamBtn.addEventListener("click", sampleTeam);
      els.clearTeamBtn.addEventListener("click", () => {
        state.selected.clear();
        state.roles.clear();
        renderTeam();
      });
      document.addEventListener("collab:method-change", () => {
        renderRoleOverrides();
        updateSampleButton();
        updateDraft();
      });
      els.newTaskBtn.addEventListener("click", () => editTask(false));
      els.reuseTaskBtn.addEventListener("click", () => editTask(true));
      els.taskInput.addEventListener("input", updateDraft);
      els.startTaskBtn.addEventListener("click", startTask);
      els.refreshSessionsBtn.addEventListener("click", loadSessions);
      els.pauseTaskBtn.addEventListener("click", function () {
        changeSession("pause");
      });
      els.resumeTaskBtn.addEventListener("click", function () {
        changeSession("resume");
      });
      els.cancelTaskBtn.addEventListener("click", function () {
        if (window.confirm(t("cl.confirm_cancel"))) changeSession("cancel");
      });
      document.addEventListener("visibilitychange", function () {
        if (document.hidden) {
          clearPollTimer();
        } else if (
          !state.creating
          && !state.actionPending
          && state.session
        ) {
          refreshSession();
        }
      });
    }

    /* ---------------------------------------------------------------- panes */

    const PANES = ["simple", "crowd"];

    function setPane(name) {
      const next = PANES.indexOf(name) >= 0 ? name : "simple";
      state.pane = next;
      PANES.forEach(function (pane) {
        const section = document.getElementById("pane" + pane.charAt(0).toUpperCase() + pane.slice(1));
        if (section) {
          section.hidden = pane !== next;
        }
      });
      const tabButtons = document.querySelectorAll("#viewTabs .view-tab");
      tabButtons.forEach(function (button) {
        const on = button.dataset.pane === next;
        button.classList.toggle("is-active", on);
        button.setAttribute("aria-selected", on ? "true" : "false");
        button.tabIndex = on ? 0 : -1;
      });
      // Keep the headline and history button in sync with the active pane.
      document.querySelectorAll("[data-pane-set]").forEach(function (block) {
        block.hidden = block.dataset.paneSet !== next;
      });
      // The other pane runs its own controller; it has to know it went
      // off-screen so it stops polling too.
      document.dispatchEvent(
        new CustomEvent("gaworld:pane-changed", { detail: { pane: next } }),
      );
      if (next === "simple") {
        refreshSession();
      } else {
        clearPollTimer();
      }
    }

    function requestedPane() {
      try {
        const params = new URLSearchParams(window.location.search);
        return params.get("tab") === "crowd" ? "crowd" : "simple";
      } catch (_) {
        return "simple";
      }
    }

    function bindPanes() {
      const tabButtons = document.querySelectorAll("#viewTabs .view-tab");
      tabButtons.forEach(function (button) {
        button.addEventListener("click", function () {
          setPane(button.dataset.pane);
        });
        button.addEventListener("keydown", event => {
          if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
          event.preventDefault();
          const next = event.key === "Home" ? 0 : event.key === "End" ? 1 : 1 - PANES.indexOf(state.pane);
          tabButtons[next].focus();
          setPane(PANES[next]);
        });
      });
      setPane(requestedPane());
    }

    function collectElements() {
      els.paneSimple = document.getElementById("paneSimple");
      els.taskHistoryBtn = document.getElementById("taskHistoryBtn");
      els.paneSimple.querySelectorAll("[id]").forEach(el => { els[el.id] = el; });
      document.querySelectorAll("#filePreview, #filePreview [id]").forEach(el => { els[el.id] = el; });
      els.pauseTaskBtn.dataset.action = "pause";
      els.resumeTaskBtn.dataset.action = "resume";
      els.cancelTaskBtn.dataset.action = "cancel";
    }

    function init() {
      collectElements();
      bindEvents();
      bindPanes();
      renderMemberPicker();
      renderWorkspace();
      renderEmptyActivity();
      Promise.all([loadAgents(), loadSessions()]);
    }

    /* The whole page is drawn from JS, so the language switch has to redraw it.
       The activity feed is not re-rendered from here: its entries are a log of
       what was said at the time, and rebuilding them would need the raw events
       kept around purely to re-translate history. Whatever arrives next is in
       the new language; what already happened stays as it was written. */
    document.addEventListener("locale-changed", function () {
      renderMemberPicker();
      renderTeam();
      state.artifactSignature = null;
      renderSessionList();
      renderWorkspace();
      // The activity placeholder is painted at init, before the locale file
      // lands, so it is the one node that can be left showing a raw key. Drop
      // it and let renderEmptyActivity() put it back in the new language; real
      // entries are left alone (see the note above).
      const placeholder = els.activityFeed.querySelector("[data-activity-empty]");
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
    boot,
    activityEntry,
    isLatestRequest,
    safeArtifactUrl,
  };
}));
