/* A Studio page owns its interview drafts. A pending reply always goes to the
 * session that sent it, even if the interviewer has opened another resident. */
window.StudioInterview = (() => {
  const dialog = document.getElementById("depthDialog");
  const launch = document.getElementById("openDepthInterview");
  const sessions = new Map();
  let subject = null;

  function fresh() {
    return { background: "", outline: "", question: "", turns: [], reference: null, busy: false, error: "" };
  }

  function attach(scope, id, name) {
    if (!scope || id == null) return detach();
    const key = JSON.stringify([scope.world, scope.city, id]);
    if (!sessions.has(key)) sessions.set(key, fresh());
    subject = { key, scope, id, name, session: sessions.get(key) };
    launch.disabled = false;
  }

  function detach() {
    if (dialog.open) dialog.close();
    subject = null;
    launch.disabled = true;
  }

  function open() {
    if (!subject || dialog.open) return;
    render();
    dialog.showModal();
    dialog.querySelector(subject.session.turns.length ? "#depthQuestion" : "#depthBackground").focus();
  }

  function render() {
    const { name, id, session: s } = subject;
    const locked = s.busy ? "disabled" : "";
    const turns = s.turns.map((turn, index) => `
      <li><h3>${esc(turn.question)}</h3>
        ${turn.reference != null ? `<small>${esc(__f("depth.reference", { n: turn.reference + 1 }))}</small>` : ""}
        <p class="depth-answer">${esc(turn.answer)}</p>
        <button class="button" type="button" data-ref="${index}" ${locked}>${esc(__("depth.follow"))}</button></li>`).join("");
    dialog.innerHTML = gwHTML(`
      <header class="depth-header"><div><h2 id="depthTitle">${esc(__f("depth.title", { name }))}</h2><small>#${esc(id)}</small></div>
        <button type="button" class="button" data-act="close">${esc(__("studio.close"))}</button></header>
      <div class="depth-body">
        <label class="field"><span>${esc(__("depth.background"))}</span>
          <textarea id="depthBackground" data-field="background" maxlength="4000" rows="2" ${s.busy || s.turns.length ? "readonly" : ""}>${esc(s.background)}</textarea></label>
        <label class="field"><span>${esc(__("depth.outline"))}</span>
          <textarea id="depthOutline" data-field="outline" rows="3" ${locked}>${esc(s.outline)}</textarea></label>
        <button class="button" type="button" data-act="next" ${locked}>${esc(__("depth.next"))}</button>
        ${turns ? `<ol class="depth-turns">${turns}</ol>` : ""}
        ${s.reference != null ? `<p>${esc(__f("depth.reference", { n: s.reference + 1 }))}
          <button class="button" data-act="unref" ${locked}>${esc(__("depth.unref"))}</button></p>` : ""}
        <label class="field"><span>${esc(__("depth.question"))}</span>
          <textarea id="depthQuestion" data-field="question" rows="2" maxlength="2000" ${locked}>${esc(s.question)}</textarea></label>
        <button class="button primary" type="button" data-act="ask" ${locked}>${esc(__("depth.ask"))}</button>
        <p role="status" class="depth-status">${esc(s.busy ? __("sd.interview_running") : s.error)}</p>
      </div>
      <footer class="depth-footer"><small>${esc(__("depth.retention"))}</small>
        <div><button class="button" data-act="export" ${s.turns.length ? "" : "disabled"}>${esc(__("depth.export"))}</button>
        <button class="button" data-act="reset" ${locked}>${esc(__("depth.new"))}</button></div></footer>`);
    syncButtons();
  }

  function syncButtons() {
    const s = subject.session;
    dialog.querySelector('[data-act="ask"]').disabled = s.busy || !s.question.trim();
    dialog.querySelector('[data-act="next"]').disabled = s.busy || !s.outline.trim();
  }

  async function ask(fromOutline) {
    const { scope, id, session: s } = subject;
    if (s.busy) return;
    const lines = s.outline.trim().split(/\r?\n/);
    const question = (fromOutline ? lines.shift() : s.question).trim();
    if (!question) return;
    if (question.length > 2000) {
      s.error = __("depth.tooLong");
      render();
      return;
    }
    const reference = fromOutline ? null : s.reference;
    s.busy = true;
    s.error = "";
    render();
    try {
      const payload = { scope, agent_id: id, context: s.background, questions: [question],
        history: s.turns.slice(-6) };
      if (reference != null) payload.follow_up = s.turns[reference];
      const result = await api("/api/interview", { method: "POST", body: JSON.stringify(payload) });
      const answer = result.answers?.[0]?.answer;
      if (result.returncode !== 0 || !answer?.trim()) throw new Error(__("depth.noAnswer"));
      s.turns.push({ question, answer, reference });
      if (fromOutline) s.outline = lines.join("\n").trimStart();
      else { s.question = ""; s.reference = null; }
    } catch (error) {
      s.error = __f("interview.failed", { error: error.message });
    } finally {
      s.busy = false;
      if (subject?.session === s && dialog.open) {
        render();
        dialog.querySelector(fromOutline && s.outline ? '[data-act="next"]' : "#depthQuestion").focus();
      }
    }
  }

  function exportTranscript() {
    const { name, id, scope, session: s } = subject;
    const text = [`# ${__f("depth.title", { name })}`, [scope.world, scope.city, "#" + id].filter(Boolean).join(" · ")];
    if (s.background.trim()) text.push(`## ${__("depth.background")}`, s.background.trim());
    s.turns.forEach((turn, i) => {
      text.push(`## ${i + 1}. ${turn.question}`);
      if (turn.reference != null) text.push(__f("depth.reference", { n: turn.reference + 1 }));
      text.push(turn.answer);
    });
    const url = URL.createObjectURL(new Blob([text.join("\n\n") + "\n"], { type: "text/markdown;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `interview-${id}-${name}.md`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  launch.addEventListener("click", open);
  dialog.addEventListener("input", event => {
    const key = event.target.dataset.field;
    if (key && subject) { subject.session[key] = event.target.value; syncButtons(); }
  });
  dialog.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button || button.disabled || !subject) return;
    const s = subject.session;
    if (button.dataset.ref != null || button.dataset.act === "unref") {
      s.reference = button.dataset.ref == null ? null : Number(button.dataset.ref);
      render();
      dialog.querySelector("#depthQuestion").focus();
      return;
    }
    switch (button.dataset.act) {
      case "ask": return ask(false);
      case "next": return ask(true);
      case "close": return dialog.close();
      case "export": return exportTranscript();
      case "reset":
        if ((s.turns.length || s.background || s.outline || s.question) && !window.confirm(__("depth.confirm"))) return;
        subject.session = fresh();
        sessions.set(subject.key, subject.session);
        render();
        dialog.querySelector("#depthBackground").focus();
    }
  });
  document.addEventListener("locale-changed", () => { if (dialog.open && subject) render(); });
  return { attach, detach, open };
})();
