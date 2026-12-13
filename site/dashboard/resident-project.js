/* Resident assignments in Agent Studio. Project and acceptance files travel separately. */
(() => {
  "use strict";
  const example = `import unittest
from pathlib import Path
from html.parser import HTMLParser

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = set()

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)

class SignupPage(unittest.TestCase):
    def test_signup_form(self):
        page = Page()
        page.feed(Path("index.html").read_text(encoding="utf-8"))
        self.assertTrue({"form", "input", "button"} <= page.tags)
`;
  const base = "/api/resident-projects";
  let dialog, subject, historyTimer, generation = 0;
  const key = name => __("project." + name);

  async function readFiles(input) {
    const entries = Object.create(null);
    const files = Array.from(input.files).filter(file =>
      !(file.webkitRelativePath || file.name).split("/").some(part => part.startsWith("."))
    );
    if (files.length > 64 || files.reduce((n, f) => n + f.size, 0) > 96 * 1024) {
      throw new Error(key("limit"));
    }
    const decoder = new TextDecoder("utf-8", {fatal: true});
    for (const file of files) {
      const path = file.webkitRelativePath ? file.webkitRelativePath.split("/").slice(1).join("/") : file.name;
      entries[path] = decoder.decode(await file.arrayBuffer());
    }
    return entries;
  }

  function append(parent, tag, text) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    parent.append(el);
    return el;
  }

  function drawHistory(rows) {
    const list = dialog.querySelector("[data-history]");
    const open = new Set(Array.from(list.querySelectorAll("details[open]"), el => el.dataset.job));
    list.replaceChildren();
    for (const row of rows) {
      const item = append(list, "details");
      item.dataset.job = row.id;
      item.open = open.has(row.id);
      append(item, "summary", key(row.status) + " · " + row.brief.slice(0, 90));
      for (const attempt of row.attempts) {
        append(item, "strong", __f("project.round", {n: attempt.number}));
        const plan = attempt.method_plan;
        if (plan) {
          append(item, "p", key("basis." + plan.basis));
          for (const evidence of plan.selected) {
            append(item, "blockquote", evidence.source);
            append(item, "p", evidence.method);
          }
          append(item, "strong", key("draft"));
          append(item, "pre", plan.draft);
        } else if (attempt.approach) {
          append(item, "p", attempt.approach);
        }
        if (attempt.changed_files?.length) append(item, "code", attempt.changed_files.join(", "));
        append(item, "pre", attempt.log);
      }
      if (row.message) append(item, "p", row.message);
      if (["passed", "failed", "error"].includes(row.status)) {
        const link = append(item, "a", key("download"));
        link.href = gwURL(base + "/" + row.id + "/download");
        link.download = "";
      }
    }
  }

  async function history() {
    const token = ++generation;
    clearTimeout(historyTimer);
    try {
      const {jobs} = await api(base + "?agent_id=" + subject.id);
      if (token !== generation || !dialog.open) return;
      drawHistory(jobs);
      if (jobs.some(j => j.status === "running")) historyTimer = setTimeout(history, 1800);
    } catch (err) {
      if (token === generation) dialog.querySelector("[data-history]").textContent = err.message;
    }
  }

  function build() {
    dialog = document.createElement("dialog");
    dialog.className = "resident-project";
    dialog.setAttribute("aria-labelledby", "residentProjectTitle");
    document.body.append(dialog);
    dialog.innerHTML = `<header><h2 id="residentProjectTitle"></h2>
      <button type="button" class="button small studio-secondary" data-close data-i18n="sd.close">${esc(__("sd.close", "关闭"))}</button></header>
      <form><label class="field"><span data-i18n="project.brief">${esc(key("brief"))}</span>
      <textarea name="brief" rows="3" maxlength="6000" required></textarea></label>
      <label class="field"><span data-i18n="project.starter">${esc(key("starter"))}</span><input type="file" name="starter" webkitdirectory multiple></label>
      <label class="field"><span data-i18n="project.suite">${esc(key("suite"))}</span><input type="file" name="suite" webkitdirectory multiple></label>
      <label class="field"><span data-i18n="project.inline">${esc(key("inline"))}</span><textarea name="test" rows="6" spellcheck="false"></textarea></label>
      <p class="section-note" data-i18n="project.hint">${esc(key("hint"))}</p>
      <button type="submit" class="button primary" data-i18n="project.start">${esc(key("start"))}</button>
      <span role="status" data-message></span></form>
      <h3 data-i18n="project.history">${esc(key("history"))}</h3><div data-history></div>`;
    dialog.querySelector("[data-close]").onclick = () => dialog.close();
    dialog.addEventListener("close", () => { clearTimeout(historyTimer); generation++; });
    const form = dialog.querySelector("form");
    form.elements.suite.onchange = () => {
      form.elements.test.disabled = Boolean(form.elements.suite.files.length);
    };
    form.onsubmit = async event => {
      event.preventDefault();
      const button = form.querySelector("button");
      button.disabled = true;
      const receiver = subject;
      const message = dialog.querySelector("[data-message]");
      message.textContent = "";
      try {
        const files = await readFiles(form.elements.starter);
        const tests = form.elements.test.disabled ? await readFiles(form.elements.suite)
          : {"test_acceptance.py": form.elements.test.value};
        if (subject !== receiver) return;
        if (!Object.values(tests).some(s => s.trim())) throw new Error(key("needSuite"));
        await api(base, {method: "POST", body: JSON.stringify({
          agent_id: receiver.id, brief: form.elements.brief.value, files, tests
        })});
        if (subject !== receiver) return;
        message.textContent = key("submitted");
        await history();
      } catch (err) {
        if (subject === receiver) message.textContent = err.message;
      } finally {
        button.disabled = false;
      }
    };
  }

  document.addEventListener("locale-changed", () => {
    if (dialog && subject) {
      dialog.querySelector("h2").textContent = __f("project.assign", {name: subject.name});
      if (dialog.open) history();
    }
  });

  window.openResidentProject = (id, name, city) => {
    if (!dialog) build();
    if (!subject || subject.id !== id || subject.city !== city) {
      subject = {id, city};
      const form = dialog.querySelector("form");
      form.reset();
      form.elements.brief.value = key("example");
      form.elements.test.disabled = false;
      form.elements.test.value = example;
      dialog.querySelector("[data-message]").textContent = "";
      dialog.querySelector("[data-history]").replaceChildren();
    }
    subject.name = name;
    dialog.querySelector("h2").textContent = __f("project.assign", {name});
    dialog.showModal();
    history();
  };
})();
