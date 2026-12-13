(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const api = "/api/job-board";
  const tr = key => __("jobBoard." + key);
  const money = amount => __f("jobBoard.money", {amount: amount.toLocaleString(getLocale())});
  const active = job => job && ["matching", "working"].includes(job.status);
  const fields = ["title", "brief", "skills", "criteria", "reward", "format"];
  let scope, selected, focused, jobs = [], canPost = false, busy = false, generation = 0, timer;
  const drafts = new Map();
  let page = null, previousPage = null, reading = false, sourceUrl = "";

  function el(tag, text, css) {
    const n = document.createElement(tag);
    if (text != null) n.textContent = text;
    if (css) n.className = css;
    return n;
  }

  function button(label, action, css) {
    const b = el("button", label, css);
    b.type = "button";
    b.addEventListener("click", action);
    return b;
  }

  function bar(...children) {
    const line = el("div", null, "bar");
    line.append(...children);
    return line;
  }

  function badge(job) {
    return el("span", tr(job.status), "badge " + job.status);
  }

  function time(seconds) {
    return new Date(seconds * 1000).toLocaleString(getLocale(), {dateStyle: "medium", timeStyle: "short"});
  }

  function ticket(job) {
    const item = button("", () => open(job.id), "ticket");
    item.setAttribute("aria-current", String(job.id === selected));
    item.append(bar(badge(job), el("span", money(job.reward), "price")), el("strong", job.title),
      el("small", [job.name, time(job.created)].filter(Boolean).join(" · ")));
    return item;
  }

  function download(job, version) {
    const link = el("a", __f("jobBoard.download", {format: job.format, version}), "download");
    link.href = gwURL(api + "/" + job.id + "/download?version=" + version);
    link.download = "";
    return link;
  }

  function sourceLink(url, target = el("a", "", "source-link")) {
    const link = new URL(url);
    if (!["http:", "https:"].includes(link.protocol) || link.username || link.password) return target;
    target.href = link.href;
    target.textContent = __f("jobBoard.original", {site: link.host});
    target.title = link.href;
    target.target = "_blank";
    target.rel = "noopener noreferrer";
    return target;
  }

  function setSource(url) {
    sourceUrl = url || "";
    $("chosenSource").hidden = !sourceUrl;
    if (sourceUrl) sourceLink(sourceUrl, $("sourceLink"));
    else $("sourceLink").removeAttribute("href");
  }

  function hasDraft() {
    return ["title", "brief", "criteria", "skills"].some(k => $(k).value);
  }

  function pickTask(task) {
    if (busy || reading || (hasDraft() && !confirm(tr("replaceTask")))) return;
    $("title").value = task.title;
    $("brief").value = task.brief;
    $("skills").value = task.skills.join(", ");
    $("criteria").value = task.criteria;
    $("format").value = task.format || "md";
    setSource(task.source_url);
    $("urlStatus").textContent = tr("imported");
    $("title").focus({preventScroll: true});
    $("chosenSource").scrollIntoView({block: "start"});
    message("");
  }

  function renderPreview() {
    $("pagePreview").hidden = !page;
    $("urlResults").replaceChildren();
    $("pageText").textContent = page?.text || "";
    if (!page) return;
    $("backToList").hidden = !previousPage;
    $("pageTitle").textContent = page.title || new URL(page.source_url).host;
    $("cut").hidden = !page.truncated;
    $("rawPreview").hidden = !page.text;
    $("assist").hidden = !page.text || page.tasks.length >= 20;
    $("urlStatus").textContent = page.tasks.length
      ? __f("jobBoard.found", {count: page.tasks.length})
      : tr(page.text ? "noTasks" : "unreadable");
    page.tasks.forEach((task, index) => {
      const card = el("div", null, "web-task");
      const use = button(tr("use"), () => pickTask(task));
      use.dataset.import = String(index);
      card.append(bar(el("h3", task.title), use));
      if (task.brief) card.append(el("p", task.brief, "excerpt"));
      else card.append(el("p", tr("titleOnly"), "hint"));
      const meta = [...task.skills];
      if (task.format) meta.push("." + task.format);
      if (task.reward_text) meta.push(__f("jobBoard.webPrice", {price: task.reward_text}));
      if (meta.length) card.append(el("p", meta.join(" · "), "meta"));
      const links = bar(sourceLink(task.source_url));
      if (task.source_url.split("#")[0] !== page.source_url.split("#")[0]) {
        links.append(button(tr("readDetails"), () => readTasks(false, task.source_url), "link"));
      }
      card.append(links);
      $("urlResults").append(card);
    });
  }

  async function readTasks(assist, detailUrl) {
    if (reading || busy || !canPost) return;
    reading = true;
    $("urlStatus").classList.remove("error");
    $("urlStatus").textContent = tr(assist ? "extracting" : "fetching");
    $("fetchTasks").disabled = $("sourceUrl").disabled = true;
    $("pagePreview").inert = true;
    try {
      if (assist) {
        const extra = await request("/extract", {text: page.text, source_url: page.source_url});
        const previous = new Set(page.tasks.map(t => t.brief.replace(/\s+/g, " ").trim()));
        const added = extra.tasks.filter(t => !previous.has(t.brief));
        page.truncated ||= page.tasks.length + added.length > 20;
        page.tasks = [...page.tasks, ...added].slice(0, 20);
        renderPreview();
        if (!added.length) $("urlStatus").textContent = tr("nothingMore");
      } else {
        const result = await request("/import", {url: detailUrl || $("sourceUrl").value.trim()});
        if (detailUrl) {
          previousPage ||= {data: page, input: $("sourceUrl").value, scroll: $("urlResults").scrollTop};
          $("sourceUrl").value = detailUrl;
        }
        page = result;
        $("rawPreview").open = false;
        renderPreview();
        $("urlResults").scrollTop = 0;
      }
    } catch (error) {
      $("urlStatus").classList.add("error");
      $("urlStatus").textContent = error.message || tr("network");
    } finally {
      reading = false;
      $("fetchTasks").disabled = $("sourceUrl").disabled = false;
      $("pagePreview").inert = false;
    }
  }

  $("urlForm").onsubmit = event => {
    event.preventDefault();
    readTasks(false);
  };
  $("sourceUrl").oninput = () => {
    page = null;
    previousPage = null;
    $("urlStatus").textContent = "";
    renderPreview();
  };
  $("backToList").onclick = () => {
    const previous = previousPage;
    page = previous.data;
    previousPage = null;
    $("sourceUrl").value = previous.input;
    $("urlStatus").classList.remove("error");
    $("rawPreview").open = false;
    renderPreview();
    $("urlResults").scrollTop = previous.scroll;
  };
  $("extractTasks").onclick = () => readTasks(true);
  $("detach").onclick = () => setSource("");

  function decisions(job) {
    const panel = el("details");
    panel.open = job.status === "unclaimed";
    panel.append(el("summary", __f("jobBoard.decisions", {count: job.decisions.length})));
    for (const reply of job.decisions) {
      const row = el("div", null, "decision");
      row.append(el("strong", [reply.name, reply.job, tr(reply.accepted ? "yes" : "no")].filter(Boolean).join(" · ")));
      if (reply.matched_skills.length) row.append(el("p", __f("jobBoard.matchedSkills", {items: reply.matched_skills.join(", ")}), "hint"));
      if (reply.matched_interests.length) row.append(el("p", __f("jobBoard.matchedInterests", {items: reply.matched_interests.join(", ")}), "hint"));
      row.append(el("p", reply.reason));
      panel.append(row);
    }
    return panel;
  }

  function review(job) {
    const box = el("div", null, "review");
    const key = job.id + "/" + job.version;
    const label = el("label", tr("feedback"));
    const feedback = el("textarea");
    feedback.id = "feedback";
    feedback.maxLength = 2000;
    feedback.rows = 2;
    feedback.value = drafts.get(key) || "";
    feedback.placeholder = tr("feedbackHint");
    feedback.addEventListener("input", () => {
      feedback.setCustomValidity("");
      drafts.set(key, feedback.value);
    });
    label.append(feedback);
    const revise = button(tr("revise"), () => {
      if (!feedback.value.trim()) {
        feedback.setCustomValidity(tr("needFeedback"));
        feedback.reportValidity();
        return;
      }
      send("/" + job.id + "/revise", {version: job.version, feedback: feedback.value.trim()});
    });
    revise.id = "revise";
    const accept = button(__f("jobBoard.accept", {amount: money(job.reward)}), () => {
      send("/" + job.id + "/accept", {version: job.version});
    }, "primary");
    accept.id = "accept";
    box.append(label, revise, accept);
    return box;
  }

  function renderJob(job) {
    const view = $("detail");
    view.replaceChildren(bar(badge(job), el("span", money(job.reward), "price")), el("h2", job.title));
    if (job.source_url) view.append(sourceLink(job.source_url));
    const summary = el("details");
    summary.open = !job.version;
    summary.append(el("summary", tr("brief") + " · ." + job.format), el("p", job.brief));
    if (job.skills.length) summary.append(el("p", job.skills.join(" · "), "meta"));
    if (job.criteria) summary.append(el("h3", tr("check")), el("p", job.criteria));
    view.append(summary);
    if (job.resident) {
      const r = job.resident;
      view.append(el("div", [r.name + " #" + r.agent_id, r.job].filter(Boolean).join(" · "), "price"));
      view.append(el("p", r.reason));
    }
    if (job.decisions.length) view.append(decisions(job));
    if (active(job)) view.append(el("p", tr(job.status + "Hint"), "note"));
    if (job.status === "unclaimed" || job.status === "failed") {
      const why = job.error || (job.decisions.length ? "declined" : "nobody");
      view.append(el("p", tr(why), "note " + job.status));
      if (canPost) view.append(button(tr(job.error ? "retry" : "invite"), () => send("/" + job.id + "/retry", {})));
    }
    if (job.status === "paid") {
      view.append(el("p", __f("jobBoard.receipt", {
        name: job.resident.name, amount: money(job.reward), when: time(job.paid_at)
      }), "note"), el("p", tr(job.income_status || "income"), "hint"));
    }
    if (job.feedback) view.append(el("p", job.feedback, "hint"));
    if (job.version) {
      const latest = job.deliveries[0];
      view.append(bar(el("h3", tr("file") + " · v" + job.version), download(job, job.version)));
      if (latest.feedback) view.append(el("p", latest.feedback, "hint"));
      const content = el("pre", job.content);
      content.tabIndex = 0;
      view.append(content);
      if (job.format === "py") view.append(el("p", tr("codeNotice"), "hint"));
      if (job.version > 1) {
        const history = el("details");
        history.append(el("summary", tr("previous")));
        for (const d of job.deliveries.slice(1)) {
          const line = bar(el("small", time(d.delivered)), download(job, d.version));
          line.classList.add("past");
          history.append(line);
          if (d.feedback) history.append(el("p", d.feedback, "hint"));
        }
        view.append(history);
      }
      if (job.status === "delivered" && canPost) view.append(review(job));
    }
  }

  function render(updateDetail = true) {
    $("jobs").replaceChildren(...jobs.map(ticket));
    $("empty").hidden = !!jobs.length;
    $("examples").hidden = !!selected || !canPost;
    $("new").hidden = !selected || !canPost;
    $("readonly").hidden = canPost;
    $("composer").hidden = $("post").hidden = !!selected || !canPost;
    $("detail").hidden = !focused;
    $("loading").hidden = !selected || !!focused;
    if (focused && updateDetail) renderJob(focused);
  }

  function message(text) {
    $("notice").textContent = text;
    if (text) $("notice").scrollIntoView({block: "nearest"});
  }

  async function request(path, body) {
    const response = await fetch(api + path, body ? {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({...body, scope})
    } : {cache: "no-store"});
    const data = await response.json();
    if (!response.ok) throw Error(data.error || tr("network"));
    return data;
  }

  async function load(refocus = false) {
    const revision = ++generation;
    clearTimeout(timer);
    try {
      const list = await request("");
      if (revision !== generation) return;
      if (scope !== undefined && scope !== list.scope) {
        message(tr("world"));
        $("desk").inert = true;
        return;
      }
      scope = list.scope;
      jobs = list.jobs;
      canPost = list.can_post;
      if (selected === undefined) selected = jobs[0]?.id || null;
      const job = selected ? await request("/" + selected) : null;
      if (revision !== generation) return;
      // A different task may still be running. Keep focus and open reviews intact.
      const changed = !focused || !job || job.id !== focused.id || job.version !== focused.version ||
        job.status !== focused.status || job.income_status !== focused.income_status ||
        job.decisions.length !== focused.decisions.length;
      focused = job;
      render(changed);
      message("");
      if (refocus) $("desk").focus();
      if (active(job) || jobs.some(active)) timer = setTimeout(() => load(), 2000);
    } catch (error) {
      if (revision === generation) {
        $("loading").hidden = true;
        message(error.message || tr("network"));
        if (jobs.some(active)) timer = setTimeout(() => load(), 5000);
      }
    }
  }

  function open(id) {
    if (busy) return;
    selected = id;
    focused = null;
    render();
    load(true);
  }

  async function send(path, payload) {
    if (busy || !canPost) return;
    busy = true;
    ++generation;
    clearTimeout(timer);
    $("desk").inert = true;
    $("refresh").disabled = true;
    message("");
    try {
      const response = await request(path, payload);
      if (!path) {
        $("post").reset();
        setSource("");
        if (page && !reading) renderPreview();
      }
      if (focused) drafts.delete(focused.id + "/" + focused.version);
      selected = response.job_id || response.id;
      focused = null;
      render();
      await load();
    } catch (error) {
      message(error.message || tr("network"));
    } finally {
      busy = false;
      $("desk").inert = false;
      $("refresh").disabled = false;
      if (!$("notice").textContent) $("desk").focus();
    }
  }

  $("post").addEventListener("submit", event => {
    event.preventDefault();
    const payload = Object.fromEntries(fields.map(id => [id, $(id).value.trim()]));
    payload.reward = Number(payload.reward);
    if (sourceUrl) payload.source_url = sourceUrl;
    payload.skills = payload.skills.split(/[,，、;；]/).map(x => x.trim()).filter(Boolean);
    if (payload.skills.length > 12 || payload.skills.some(s => s.length > 40)) return message(tr("tagsLimit"));
    send("", payload);
  });

  $("attach").onclick = () => $("file").click();
  $("file").onchange = async () => {
    const file = $("file").files[0];
    $("file").value = "";
    if (!file) return;
    try {
      if (file.size > 64000) throw Error();
      const text = new TextDecoder("utf-8", {fatal: true}).decode(await file.arrayBuffer());
      const combined = [$("brief").value, text].filter(Boolean).join("\n\n");
      if (combined.length > 16000 || text.includes("\0")) throw Error();
      $("brief").value = combined;
      message("");
      $("brief").focus();
    } catch (_) {
      message(tr("fileLimit"));
    }
  };
  for (const example of document.querySelectorAll("[data-example]")) {
    example.onclick = () => {
      if (busy || (hasDraft() && !confirm(tr("replace")))) return;
      setSource("");
      const kind = example.dataset.example;
      for (const key of ["title", "brief", "criteria", "skills"]) $(key).value = tr(kind + "." + key);
      $("format").value = {copy: "txt", table: "csv", code: "py"}[kind];
      $("reward").value = {copy: 120, table: 80, code: 300}[kind];
      $("title").focus();
    };
  }
  $("new").onclick = () => open(null);
  $("refresh").onclick = () => load();
  document.addEventListener("locale-changed", () => {
    if (page && !reading) renderPreview();
    if (sourceUrl) setSource(sourceUrl);
    if (scope === undefined) load();
    else render();
  });
  if (getLocale()) load();
})();
