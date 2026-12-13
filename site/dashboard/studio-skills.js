/* Read-only view. Each mount owns its request and selection, so replacing the
 * editor (even with the same resident number in another city) retires both. */
"use strict";
const StudioSkills = (() => {
  const day = n => n == null ? __("sk.undated") : __f("sk.day", { day: n });
  const title = s => s.name.replace(/^#+\s*/, "") || s.skill_id;
  const source = s => s.source === "private" ? __("sd.private_skills") : __("sd.skill_library");
  const origin = key => enumLabel(["consolidation", "creativity", "seed", "market", "external"], "sk.origin.", key);
  const count = n => `<span class="tag">${esc(__f("sd.n_items", { n }))}</span>`;

  function list(skills, privateCount, work) {
    const usesById = new Map();
    for (const row of work) {
      for (const id of row.skill_ids) usesById.set(id, (usesById.get(id) || 0) + 1);
    }
    function group(start, end, label, empty) {
      const rows = skills.slice(start, end).map((s, i) => {
        const uses = usesById.get(s.skill_id);
        const meta = [];
        if (s.source === "private") meta.push(day(s.created_day));
        if (s.versions?.length > 1) meta.push(__f("sk.versions", { n: s.versions.length }));
        if (uses) meta.push(__f("sk.tasks", { n: uses }));
        return `<button type="button" data-skill="${start + i}" aria-controls="skillDetail">
          <strong>${esc(title(s))}</strong>${meta.length ? `<small>${esc(meta.join(" · "))}</small>` : ""}
        </button>`;
      });
      return `<section><h3>${esc(label)} ${count(rows.length)}</h3>
        ${rows.join("") || `<p>${esc(empty)}</p>`}</section>`;
    }
    return group(0, privateCount, __("sd.private_skills"), __("sd.private_skills_empty"))
      + group(privateCount, skills.length, __("sd.skill_library"), __("sd.skill_library_empty"));
  }

  function detail(s) {
    const meta = [source(s), origin(s.origin)];
    if (s.created_day != null) meta.push(__f("sk.saved", { day: s.created_day }));
    return `<div class="sk-meta"><span>${esc(meta.filter(Boolean).join(" · "))}</span>
        <button type="button" class="text-action" data-history>${esc(__("sk.jump"))} ↓</button></div>
      <h3>${esc(title(s))}</h3>
      ${s.description ? `<p class="sk-description">${esc(s.description)}</p>` : ""}
      ${s.triggers.length ? `<div class="sk-triggers"><b>${esc(__("sk.triggers"))}</b>${chips(s.triggers)}</div>` : ""}
      <h4>${esc(__("sk.body"))}</h4>
      <div class="sk-body">${s.body ? renderMarkdown(s.body) : esc(__("sk.no_body"))}</div>
      ${s.source === "global" ? `<small>${esc(__("sk.library_note"))}</small>` : ""}`;
  }

  // Compare the same ID only. A similar name is not evidence of a revision.
  function changes(before, after) {
    const fields = { name: __("sk.name"), description: __("sk.description"),
      triggers: __("sk.triggers"), body: __("sk.body"), origin: __("sk.source") };
    const keys = Object.keys(fields).filter(k => JSON.stringify(before[k]) !== JSON.stringify(after[k]));
    const value = (row, k) => k === "triggers" ? row[k].join(" · ") : k === "origin" ? origin(row[k]) : row[k];
    return `<details class="sk-diff"><summary>${esc(__f("sk.compare", { fields: keys.map(k => fields[k]).join(" / ") }))}</summary>
      ${keys.map(k => `<h5>${esc(fields[k])}</h5>
        <div class="sk-old"><b>${esc(__("sk.before"))}</b>${esc(value(before, k) || "—")}</div>
        <div class="sk-new"><b>${esc(__("sk.after"))}</b>${esc(value(after, k) || "—")}</div>`).join("")}
    </details>`;
  }

  function revision(s, v, index, all) {
    const previous = s.versions[index - 1];
    const label = v.kind === "snapshot" ? __("sk.snapshot") : previous ? __("sk.revised") : __("sk.created");
    const inputs = v.episodes || [];
    const diaries = v.diaries || [];
    return {
      day: v.day,
      html: `<div class="sk-event"><strong>${esc(label)}</strong>
        ${all ? esc(title(v)) : ""} <small>${esc(origin(v.origin))}</small></div>
        ${all && v.description ? `<p>${esc(v.description)}</p>` : ""}
        ${v.kind === "snapshot" && !all ? `<p>${esc(__("sk.no_prior"))}</p>` : ""}
        ${diaries.length ? `<details class="sk-inputs" ${all ? "" : "open"}><summary>${esc(__f("sk.diaries", { n: diaries.length }))}</summary>
          <p>${esc(__("sk.diary_note"))}</p>
          ${diaries.map(ep => `<blockquote><small>${esc(day(ep.day))} · ${esc(ep.trigger)}</small>${esc(ep.text)}</blockquote>`).join("")}
        </details>` : ""}
        ${previous ? changes(previous, v) : ""}
        ${inputs.length ? `<details class="sk-inputs"><summary>${esc(__f("sk.inputs", { total: v.episode_count, n: inputs.length }))}</summary>
          ${inputs.map(ep => `<blockquote><small>${esc(day(ep.day))} ${esc(ep.time)}</small>${esc(ep.text)}</blockquote>`).join("")}
        </details>` : ""}
        ${index + 1 < s.versions.length ? `<details><summary>${esc(__("sk.old_version"))}</summary>
          <b>${esc(title(v))}</b><p>${esc(v.description)}</p>${chips(v.triggers)}<div class="sk-body">${renderMarkdown(v.body)}</div>
        </details>` : ""}`
    };
  }

  function timeline(skills, work, selected, all) {
    const events = [];
    const names = new Map();
    for (const s of skills) {
      const id = s.skill_id;
      names.set(id, names.has(id) ? __f("sk.shared_id", { id }) : title(s));
      if (all || s === selected) {
        for (let i = (s.versions?.length || 0) - 1; i >= 0; i--) {
          events.push(revision(s, s.versions[i], i, all));
        }
      }
    }
    for (const w of work) {
      if (!all && !w.skill_ids.includes(selected.skill_id)) continue;
      const label = w.status === "ok" ? __("sk.completed") : w.status === "timeout" ? __("sk.timeout") : __("sk.failed");
      const ids = all ? w.skill_ids : [selected.skill_id];
      events.push({
        day: w.day, time: w.time,
        html: `<div class="sk-event sk-work"><strong>${esc(__("sk.work"))}</strong>
          ${esc(ids.map(id => names.get(id) || id).join(" / "))} <small>${esc(label)}</small></div>
          <p>${esc(w.task)}</p>`
      });
    }
    // Simulated day, then task submission time. Preserve the order of saves
    // for two revisions on the same day; no clock time is known for them.
    events.sort((a, b) => (b.day ?? -1) - (a.day ?? -1) || (b.time || "").localeCompare(a.time || ""));
    const legacy = all && skills.some(s => s.versions?.some(v => v.kind === "snapshot"));
    return `${legacy ? `<p class="sk-notice">${esc(__("sk.legacy"))}</p>` : ""}
      ${events.length ? `<ol>${events.map(e => `<li><div class="sk-when">${esc(day(e.day))}${e.time ? ` · ${esc(e.time)}` : ""}</div>${e.html}</li>`).join("")}</ol>`
        : `<p>${esc(__("sk.no_events"))}</p>`}`;
  }

  async function mount(root, refresh, id, scope, previous) {
    refresh.disabled = true;
    root.innerHTML = gwHTML(`<p role="status">${esc(__("sd.loading"))}</p>`);
    let data;
    try {
      data = await api(`/api/skills/residents/${Number(id)}`);
      if (!root.isConnected) return;
      if (data.agent_id !== id || data.scope?.city !== scope?.city || data.scope?.world !== scope?.world) {
        throw new Error(__("sk.scope_changed"));
      }
    } catch (err) {
      root.innerHTML = gwHTML(`<p role="alert">${esc(__("sd.load_failed") + err.message)}
        <button type="button" class="text-action">${esc(__("sk.retry"))}</button></p>`);
      refresh.onclick = root.querySelector("button").onclick = () => mount(root, refresh, id, scope, previous);
      return;
    } finally {
      refresh.disabled = false;
    }
    const skills = [...data.private_skills, ...data.skills];
    const match = skills.find(s => s.skill_id === previous?.skill_id && s.source === previous?.source);
    let selected = match || skills[0];
    let all = match ? previous.all : !selected || selected.source === "global"
      || (selected.versions?.length === 1 && selected.versions[0].kind === "snapshot");
    refresh.onclick = () => mount(root, refresh, id, scope, {
      skill_id: selected?.skill_id, source: selected?.source, all,
    });
    root.innerHTML = gwHTML(`<div class="sk-book">
      <div class="sk-list">${list(skills, data.private_skills.length, data.work)}</div>
      <article id="skillDetail" aria-live="polite"></article>
    </div>
    <div class="sk-history">
      <div class="sk-top"><h3 tabindex="-1">${esc(__("sk.timeline"))}</h3>
        ${selected ? `<div role="group" aria-label="${esc(__("sk.timeline"))}">
          <button type="button" data-show="one">${esc(__("sk.this"))}</button>
          <button type="button" data-show="all">${esc(__("sk.all"))}</button>
        </div>` : ""}
      </div>
      ${data.work_unavailable ? `<p role="status">${esc(__("sk.work_error"))}</p>` : ""}
      <div class="sk-events"></div>
    </div>`);
    function showEvents() {
      root.querySelector(".sk-top h3").textContent = all
        ? __("sk.timeline") : __f("sk.timeline_for", { name: title(selected) });
      root.querySelectorAll("[data-show]").forEach(btn => {
        btn.setAttribute("aria-pressed", String(all === (btn.dataset.show === "all")));
      });
      const pane = root.querySelector(".sk-events");
      pane.innerHTML = gwHTML(timeline(skills, data.work, selected, all));
      pane.scrollTop = 0;
    }
    function showSkill() {
      root.querySelectorAll("[data-skill]").forEach(btn => {
        btn.setAttribute("aria-pressed", String(skills[Number(btn.dataset.skill)] === selected));
      });
      root.querySelector("#skillDetail").innerHTML = gwHTML(selected ? detail(selected) : esc(__("sk.empty")));
      showEvents();
    }
    root.onclick = e => {
      const pick = e.target.closest("[data-skill]");
      const filter = e.target.closest("[data-show]");
      if (e.target.closest("[data-history]")) {
        all = false;
        showEvents();
        const heading = root.querySelector(".sk-top h3");
        heading.focus({ preventScroll: true });
        heading.scrollIntoView({ block: "start" });
      } else if (pick) {
        selected = skills[Number(pick.dataset.skill)];
        all = false;
        showSkill();
      } else if (filter) {
        all = filter.dataset.show === "all";
        showEvents();
      }
    };
    showSkill();
  }
  return { mount };
})();
