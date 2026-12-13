import { $, dateLabel, empty, esc, focusDetail, metrics, percent, request, table } from "./organization-ui.js";

function profile(station, data) {
  const automatic = data.enabled && data.auto_digest && station.enabled && station.auto_digest;
  return `<p class="org-note">${esc(station.summary)}</p>
    ${metrics([[__("org.published"),station.published],[__("org.views"),station.settled ? station.reached : null],
      [__("org.ceiling"),percent(station.reach)],[__("org.trust"),percent(station.credibility)]])}
    <p class="org-note">${esc(__f("org.settled",{n:station.settled}))}</p>
    <div class="tv-mode"><b>${esc(__("org.automatic"))}</b><span class="org-tag ${automatic ? "is-open" : ""}">${esc(__(automatic ? "org.on" : "org.disabled"))}</span></div>
    <p class="org-note">${esc(__(automatic ? "org.autoHint" : "org.manualHint"))}</p>`;
}

function story(item, index) {
  const stats = item.stats;
  const meta = [dateLabel(item.day), item.time_str, item.topic, __(item.source === "auto" ? "org.auto" : "org.manual"),
    item.broadcast && __("org.broadcast")].filter(Boolean).join(" · ");
  const audience = stats ? __f("org.audience", {reached:stats.reached, population:stats.population || "—"}) : __("org.unsettled");
  const reach = stats ? percent(stats.reach_rate) : "—";
  return `<details class="tv-item" data-story="${index}">
    <summary><span><small>${esc(meta)}</small><strong>${esc(item.title)}</strong></span>
      <span class="tv-rate"><strong>${esc(reach)}</strong><small>${esc(audience)}</small></span></summary>
    ${item.body ? `<p class="tv-body">${esc(item.body)}</p>` : ""}
    <p class="org-note">${esc(__f("org.parameters", {tone:item.tone, importance:item.importance}))}
      ${stats ? " · " + esc(__f("org.settledDay", {day:stats.day})) : ""}</p>
    <h3>${esc(__("org.viewers"))}</h3><div class="tv-readers"></div></details>`;
}

async function viewers(host, item) {
  host.textContent = __("org.loading");
  try {
    const query = new URLSearchParams({outlet_id:item.outlet_id, message_id:item.id, published_day:item.day, limit:100});
    const {reads, total, ambiguous} = await request("/api/media/reads?" + query);
    if (ambiguous) {
      host.textContent = __("org.ambiguousReads");
      return;
    }
    const rows = reads.map(r => {
      const changes = Object.entries(r.deltas || {}).map(([name,value]) =>
        __("org.delta." + name, name) + " " + (value > 0 ? "+" : "") + Number(value).toFixed(4));
      return [[r.agent_name, "#" + r.agent_id].filter(Boolean).join(" "),
        [dateLabel(r.day), r.time_str].filter(Boolean).join(" "),changes.join(" · ") || "—"];
    });
    host.innerHTML = rows.length ? table([__("org.viewer"),__("org.time"),__("org.changes")], rows) +
      `<p class="org-note">${esc(__f("org.readCount", {shown:rows.length,total}))}</p>` : empty(__("org.noReads"));
  } catch (error) {
    host.textContent = __("org.loadError") + " " + error.message;
  }
}

export function television(send) {
  const form = $("tvForm"), fields = form.elements, dialog = $("tvDialog"), drafts = new Map();
  const draftFields = ["title","body","tone","importance","topic"];
  let stations, selected, data, access, day = "", limit = 20, revision = 0, editing;
  async function archive() {
    const token = ++revision;
    const box = $("tvArchive");
    $("tvMore").hidden = true;
    if (!selected) {
      box.innerHTML = empty(__("org.noStations"));
      return;
    }
    const open = new Set([...box.querySelectorAll("details[open]")].map(node => node.dataset.key));
    box.textContent = __("org.loading");
    const query = new URLSearchParams({outlet_id:selected.id, limit});
    if (day) query.set("day", day);
    try {
      const {messages, total} = await request("/api/media/messages?" + query);
      if (token !== revision) return;
      box.innerHTML = messages.length ? messages.map(story).join("") : empty(__(day ? "org.noDay" : "org.noStories"));
      box.querySelectorAll("details").forEach((node,i) => {
        const item = messages[i];
        node.dataset.key = JSON.stringify([item.outlet_id,item.id,item.day]);
        node.ontoggle = () => {
          if (node.open) viewers(node.querySelector(".tv-readers"), item);
        };
        if (open.has(node.dataset.key)) node.open = true;
      });
      $("tvMore").hidden = messages.length >= total;
    } catch (error) {
      if (token === revision) box.textContent = __("org.loadError") + " " + error.message;
    }
  }
  function select(station) {
    selected = station;
    $("tvCompose").disabled = !station?.enabled || !access.write || !data.enabled;
    $("tvList").innerHTML = stations.map(s =>
      `<button type="button" data-station="${esc(s.id)}" aria-current="${s === selected}">
        <span class="org-emblem" aria-hidden="true"><svg viewBox="0 0 24 24"><rect x="2" y="6" width="20" height="14" rx="3"/>
          <path d="M8 2l4 4 4-4M8 13h.5l2-3 3 6 2-3H17"/></svg></span>
        <span><strong>${esc(s.name)}</strong><small>${esc(s.enabled ? s.id : __("org.offAir"))}</small></span><span aria-hidden="true">›</span></button>`).join("");
    $("tvProfile").innerHTML = station ? profile(station, data) : "";
    archive();
  }
  $("tvList").onclick = event => {
    const button = event.target.closest("[data-station]");
    if (!button) return;
    limit = 20;
    select(stations.find(s => s.id === button.dataset.station));
    $("tvList").querySelector("[aria-current=true]")?.focus({preventScroll:true});
    focusDetail($("tvMain"));
  };
  $("tvFilter").onsubmit = event => {
    event.preventDefault();
    day = $("tvDay").value ? String($("tvDay").valueAsNumber) : "";
    limit = 20;
    archive();
  };
  $("tvFilter").onreset = () => { day = ""; limit = 20; archive(); };
  $("tvMore").onclick = () => { limit += 20; archive(); };

  function composeStatus() {
    $("tvAudience").textContent = __(fields.broadcast.checked ? "org.everyone" : "org.normal");
    $("tvHint").textContent = access.ready ? __("org.publishHint") : access.hint + " · " + __("org.draft");
    form.querySelector("button").disabled = !access.ready || !selected?.enabled || editing !== selected?.id;
  }
  fields.broadcast.onchange = composeStatus;
  fields.title.oninput = () => fields.title.setCustomValidity("");
  $("tvCompose").onclick = () => {
    editing = selected.id;
    form.reset();
    fields.title.setCustomValidity("");
    fields.topic.replaceChildren(...data.topics.map(topic => new Option(topic,topic)));
    const draft = drafts.get(editing);
    if (draft) {
      for (const key of draftFields) fields[key].value = draft[key];
      fields.broadcast.checked = draft.broadcast;
    }
    $("tvChannel").textContent = selected.name;
    $("tvError").textContent = "";
    composeStatus();
    dialog.showModal();
    fields.title.focus();
  };
  dialog.onclose = () => {
    // FormData would omit disabled inputs if the dialog closes during a request.
    if (editing) {
      const draft = {broadcast:fields.broadcast.checked};
      for (const key of draftFields) draft[key] = fields[key].value;
      drafts.set(editing, draft);
    }
    editing = null;
  };
  form.onsubmit = async event => {
    event.preventDefault();
    if (!access.ready || !selected.enabled || editing !== selected.id || form.querySelector("fieldset").disabled) return;
    if (!fields.title.value.trim()) {
      fields.title.setCustomValidity(__("org.titleRequired"));
      fields.title.reportValidity();
      return;
    }
    const payload = {
      outlet:editing, title:fields.title.value.trim(), body:fields.body.value.trim(),
      topic:fields.topic.value, tone:fields.tone.valueAsNumber, importance:fields.importance.valueAsNumber,
      broadcast:fields.broadcast.checked
    };
    form.querySelector("fieldset").disabled = true;
    try {
      await send(payload);
      drafts.delete(payload.outlet);
      editing = null;
      day = "";
      limit = 20;
      $("tvDay").value = "";
      dialog.close();
    } catch (error) {
      $("tvError").textContent = error.message;
    } finally {
      form.querySelector("fieldset").disabled = false;
    }
  };
  return {
    url:"/api/media/outlets", name:"media.publish", section:"media", post:"/api/media/publish",
    accepts:args => stations.some(s => s.id === args.outlet),
    describe:args => [stations?.find(s => s.id === args.outlet)?.name || args.outlet,args.title].filter(Boolean).join(" · "),
    reset() { revision++; $("tvCompose").disabled = true; dialog.close(); },
    render(snapshot, state) {
      data = snapshot;
      access = state;
      stations = data.outlets.filter(s => s.kind === "tv");
      $("orgTv").hidden = false;
      $("tvCount").textContent = stations.length;
      select(stations.find(s => s.id === selected?.id) || stations.find(s => s.enabled) || stations[0]);
      if (dialog.open) composeStatus();
    }
  };
}
