/* Keep the original numeric fields as the source of truth for commands. */
(function () {
  "use strict";

  const fields = {
    leader_id: "选择负责人", member_ids: "选择其他成员",
    agent_id: "选择居民", invitee_id: "选择受邀居民"
  };
  const selector = Object.keys(fields).map(name => 'input[name="' + name + '"]').join(",");
  const hints = new WeakMap();
  let roster = null, residents = new Map(), pending = null;

  async function readRoster() {
    try {
      const response = await fetch("/api/agents");
      if (!response.ok) throw new Error("无法读取居民名单");
      const data = await response.json();
      if (!Array.isArray(data.agents)) throw new Error("居民名单格式有误");
      residents = new Map(data.agents.map(agent => [String(agent.id), agent]));
      roster = data;
    } catch {
      // A previous city's names should never be shown when a refresh fails.
      residents.clear();
      roster = null;
    }
    sync(document);
    return roster;
  }

  async function load(force = false) {
    if (pending) return pending;
    if (roster && !force) return roster;
    pending = readRoster().finally(() => { pending = null; });
    return pending;
  }

  function label(id) {
    const name = residents.get(String(id))?.name;
    return (name ? name + " " : "") + "#" + id;
  }

  function ids(input) {
    return new Set(input.value.split(/[,，\s]+/).filter(Boolean).map(value => value.replace(/^0+(?=\d)/, "")));
  }

  function describe(input) {
    const hint = hints.get(input);
    if (!hint) return;
    const selected = Array.from(ids(input));
    hint.textContent = selected.slice(0, 5).map(label).join("、") +
      (selected.length > 5 ? " 等 " + selected.length + " 人" : "");
    hint.hidden = !selected.length;
  }

  function sync(root = document) {
    root.querySelectorAll(selector).forEach(describe);
  }

  function attach(root = document) {
    root.querySelectorAll(selector).forEach(input => {
      const field = input.closest("label.field");
      if (!field || hints.has(input)) return;
      const wrapper = document.createElement("div");
      wrapper.className = "org-resident-field";
      const trigger = document.createElement("input");
      trigger.type = "button";
      trigger.className = "button";
      trigger.value = input.name === "member_ids" ? "多选" : "选人";
      trigger.setAttribute("aria-label", fields[input.name]);
      trigger.setAttribute("aria-haspopup", "dialog");
      trigger.addEventListener("click", () => pick(input));
      const hint = document.createElement("small");
      hint.setAttribute("aria-live", "polite");
      hints.set(input, hint);
      field.before(wrapper);
      wrapper.append(field, trigger, hint);
      input.addEventListener("input", () => describe(input));
      describe(input);
    });
  }

  async function pick(input) {
    if (input.matches(":disabled") || input.readOnly) return;
    const multi = input.name === "member_ids";
    const selected = ids(input);
    const leader = multi && input.form?.elements.leader_id?.value;
    if (leader) selected.delete(leader);
    const dialog = document.createElement("dialog");
    dialog.className = "org-resident-dialog";
    dialog.setAttribute("aria-labelledby", "orgResidentTitle");
    dialog.innerHTML = `
      <header>
        <h2 id="orgResidentTitle"></h2>
        <input type="search" aria-label="搜索居民" placeholder="输入姓名、编号或职业" autofocus>
        <div><span role="status">正在读取居民名单…</span>
          <label hidden><input type="checkbox">只看已选</label>
        </div>
      </header>
      <div class="org-resident-results"></div>
      <footer>
        <button type="button" class="button">取消</button>
        <button type="button" class="button primary" hidden></button>
      </footer>`;
    const search = dialog.querySelector("input[type=search]");
    const chosen = dialog.querySelector("header input[type=checkbox]");
    const status = dialog.querySelector("[role=status]");
    const list = dialog.querySelector(".org-resident-results");
    const apply = dialog.querySelector(".primary");
    dialog.querySelector("h2").textContent = fields[input.name];
    dialog.querySelector("button").onclick = () => dialog.close();
    dialog.addEventListener("keydown", event => {
      if (event.key === "Escape") {
        event.preventDefault();
        dialog.close();
      }
    });
    dialog.addEventListener("close", () => dialog.remove());
    document.body.append(dialog);
    dialog.showModal();

    const current = await load();
    if (!dialog.open) return;
    if (!current || !residents.size) {
      status.textContent = current ? "当前世界没有居民。" : "名单读取失败，请手填编号或重新打开选择器。";
      search.disabled = true;
      dialog.querySelector("footer button").focus();
      return;
    }
    chosen.parentElement.hidden = apply.hidden = !multi;
    // Keep manually entered IDs editable even when a profile is missing.
    const extra = multi ? [...selected].filter(id => !residents.has(id)) : [];
    const candidates = [...extra, ...residents.keys()].filter(id => id !== leader);
    function commit(value) {
      dialog.close();
      if (current !== roster || !input.isConnected || input.matches(":disabled") || input.readOnly) return;
      input.value = value;
      input.dispatchEvent(new Event("input", {bubbles: true}));
      input.dispatchEvent(new Event("change", {bubbles: true}));
    }
    function count() {
      apply.textContent = "确认选择（" + selected.size + " 人）";
    }
    function option(id) {
      const person = residents.get(id);
      const entry = document.createElement(multi ? "label" : "button");
      entry.className = "org-resident-option";
      if (multi) {
        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.checked = selected.has(id);
        checkbox.onchange = () => {
          if (checkbox.checked) selected.add(id);
          else selected.delete(id);
          count();
          if (chosen.checked) {
            render();
            chosen.focus();
          }
        };
        entry.append(checkbox);
      } else {
        entry.type = "button";
        entry.onclick = () => commit(id);
        if (selected.has(id)) entry.setAttribute("aria-current", "true");
      }
      const text = document.createElement("span"), name = document.createElement("strong");
      name.textContent = label(id);
      text.append(name);
      const job = document.createElement("small");
      job.textContent = person ? [person.age && person.age + " 岁", person.job].filter(Boolean).join(" · ") : "未找到对应档案";
      if (job.textContent) text.append(job);
      entry.append(text);
      if (person?.configured) {
        const tag = document.createElement("em");
        tag.textContent = "在运行名单";
        entry.append(tag);
      }
      return entry;
    }
    function render() {
      const query = search.value.trim().toLowerCase();
      const matches = candidates.filter(id => {
        if (chosen.checked && !selected.has(id)) return false;
        if (!query) return true;
        if (/^#?\d+$/.test(query)) return id === query.replace(/^#/, "");
        const person = residents.get(id);
        return [person?.name, person?.job].join(" ").toLowerCase().includes(query);
      });
      status.textContent = matches.length ? "共 " + matches.length + " 人" : "没有匹配的居民";
      if (leader) status.textContent += " · 已排除负责人 #" + leader;
      list.replaceChildren();
      list.scrollTop = 0;
      let shown = 0;
      function more() {
        const batch = matches.slice(shown, shown + 50);
        list.append(...batch.map(option));
        shown += batch.length;
        if (shown < matches.length) {
          const next = document.createElement("button");
          next.type = "button";
          next.className = "button";
          next.textContent = "显示更多（剩余 " + (matches.length - shown) + " 人）";
          next.onclick = () => { next.remove(); more(); };
          list.append(next);
        }
      }
      more();
    }
    apply.onclick = () => commit([...selected].join(", "));
    search.oninput = chosen.onchange = render;
    count();
    render();
  }

  globalThis.OrgResidents = {load, roster: () => roster, label, attach, sync};
}());
