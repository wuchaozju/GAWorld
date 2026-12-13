/* Participatory budgets are settled by the simulation at the next day boundary. */
(function (global) {
  "use strict";

  const phases = {
    project: "提议项目", discuss: "讨论项目", allocate: "分配投票", delivery: "等待交付",
    completed: "已结算", cancelled: "已取消",
  };
  const instructions = {
    project: "每人可提一个项目，费用不能超过预留资金。在仿真中，休息室缓解压力，互助照护缓解时间压力。",
    discuss: "每人对每个项目可表态一次。讨论不计入下一阶段的投票。",
    allocate: "每人只能投一个项目。得票多的优先，同票按提议顺序。无票或余额不足的项目不获拨款。",
    delivery: "获选项目将在下一模拟日交付。届时没有在场成员的项目不支付费用。",
  };
  const actions = {project: "提交项目", discuss: "提交意见", allocate: "确认投票"};
  const outcomes = {
    proposed: "提议中", selected: "已获选", unfunded: "未获选", delivered: "已交付",
    undelivered: "未交付", cancelled: "已取消",
  };
  const kinds = {room: "休息室", care: "互助照护"};
  const esc = value => String(value ?? "").replace(/[&<>"']/g,
    c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[c]);
  const person = id => global.OrgResidents?.label(id) || "#" + id;
  const money = cents => "¥" + (cents / 100).toLocaleString("zh-CN", {minimumFractionDigits: 2});
  const title = p => p.sequence + ". " + kinds[p.kind] + " · " + person(p.author);
  const html = (node, text) => { node.innerHTML = global.GAWorldURL ? global.GAWorldURL.html(text) : text; };

  function summary(cycle, projects) {
    const {phase, initial_cents, reserved, electorate} = cycle;
    const closed = phase === "completed" || phase === "cancelled";
    const when = closed ? "Day " + cycle.day : "Day " + cycle.deadline + " 日初处理";
    const paid = projects.reduce((total, p) => total + p.paid_cents, 0);
    const rows = projects.map(p => {
      const comments = p.comments.map(c =>
        `<li>${esc(person(c.agent_id))} · ${c.choice === "support" ? "支持" : "反对"}　${esc(c.reason)}</li>`).join("");
      const measure = p.kind === "room" ? "压力" : "时间压力";
      const mean = key => (p.benefits.reduce((sum, b) => sum + b[key], 0) / p.benefits.length).toFixed(3);
      return `<div class="budget-project">
        <div><strong>${esc(title(p))}</strong><span>${esc(outcomes[p.status])}</span></div>
        <div>申请 ${money(p.cost_cents)} · ${p.votes.length} 票 · 实付 ${money(p.paid_cents)} · ${p.benefits.length} 人受益</div>
        ${p.benefits.length ? `<div>模拟交付前后，受益成员的平均${measure} ${mean("before")} → ${mean("after")}</div>` : ""}
        ${comments ? `<details><summary>查看 ${p.comments.length} 条意见</summary><ul>${comments}</ul></details>` : ""}
      </div>`;
    }).join("");
    return `<div class="budget-head"><h3>参与式预算 · ${esc(phases[phase])}</h3><span>${esc(when)}</span></div>
      <div class="budget-amounts"><span>总预算 <strong>${money(initial_cents)}</strong></span>
        <span>当前预留 <strong>${money(reserved)}</strong></span><span>实付 <strong>${money(paid)}</strong></span>
        <span>初始名单 ${electorate.length} 人</span></div>
      ${instructions[phase] ? `<p class="org-note">${instructions[phase]}</p>` : ""}
      ${rows || '<p class="org-note">暂无预算项目。</p>'}`;
  }

  function formMarkup(phase, projects) {
    const fields = phase === "project"
      ? `<label class="field"><span>项目类型</span><select name="kind" required>
           <option value="">请选择</option><option value="room">休息室</option><option value="care">互助照护</option>
         </select></label>
         <label class="field"><span>申请费用（元）</span><input name="cost" inputmode="decimal" required /></label>`
      : `<label class="field"><span>预算项目</span><select name="project_id" required>
           <option value="">请选择项目</option>
           ${projects.map(p => `<option value="${esc(p.project_id)}">${esc(title(p))} · ${money(p.cost_cents)}</option>`).join("")}
         </select></label>`;
    const response = phase === "discuss"
      ? `<label class="field"><span>意见</span><select name="choice" required>
           <option value="">请选择</option><option value="support">支持</option><option value="oppose">反对</option>
         </select></label>
         <label class="field"><span>理由（选填）</span><input name="reason" maxlength="2000" /></label>` : "";
    return `<form><p class="org-note">仅初始名单中仍在组织、且参与本次仿真的成员有资格提交。</p>
      <fieldset><div class="budget-fields">${fields}
      <label class="field"><span>代哪位成员提交</span><select name="agent_id" required></select></label>${response}
      </div><button type="submit" class="button primary">${actions[phase]}</button></fieldset></form>`;
  }

  function command(org, cycle, fields) {
    const data = {type: cycle.phase, organization_id: org.organization_id, agent_id: Number(fields.agent_id.value)};
    if (data.type === "project") {
      data.kind = fields.kind.value;
      const raw = fields.cost.value.trim();
      if (!/^\d+(\.\d{1,2})?$/.test(raw)) throw new Error("请填写金额，最多保留两位小数。");
      const [yuan, fraction = ""] = raw.split(".");
      data.cost_cents = Number(yuan) * 100 + Number(fraction.padEnd(2, "0"));
      if (!data.cost_cents || data.cost_cents > cycle.reserved) {
        throw new Error("费用须大于零，且不得超过 " + money(cycle.reserved) + "。");
      }
    } else {
      data.project_id = fields.project_id.value;
      if (data.type === "discuss") {
        data.choice = fields.choice.value;
        data.reason = fields.reason.value.trim();
      }
    }
    return data;
  }

  // A vote is unique across all projects. An opinion is unique within a project.
  function members(org, cycle, projects, pending, projectId) {
    const current = new Map(org.members.filter(m => m.left_day == null).map(m => [m.agent_id, m]));
    const queued = new Set(pending.filter(p => cycle.phase !== "discuss" || p.project_id === projectId)
      .map(p => p.agent_id));
    const used = new Set(projects.flatMap(p => {
      if (cycle.phase === "project") return [p.author];
      if (cycle.phase === "allocate") return p.votes;
      return p.project_id === projectId ? p.comments.map(c => c.agent_id) : [];
    }));
    return cycle.electorate.map(id => {
      const reason = !current.has(id) ? "已退出" : current.get(id).active === false ? "本次不活跃"
        : used.has(id) ? "已提交" : queued.has(id) ? "排队中" : "";
      const option = new Option(person(id) + (reason && " · " + reason), id);
      option.disabled = !!reason;
      return option;
    });
  }

  function render(root, org, options) {
    const cycle = org?.budgets?.[0];
    root.hidden = !cycle;
    if (!cycle) {
      root.replaceChildren();
      delete root.dataset.stage;
      return;
    }
    const {phase} = cycle;
    const projects = org.projects || [];
    const eligible = projects.filter(p => p.status === "proposed");
    const pending = (options.commands || []).filter(c => c.organization_id === org.organization_id &&
      c.type === phase && c.status === "pending" &&
      (!c.target_generation_id || c.target_generation_id === org.generation_id)).map(c => c.payload);
    const disabled = org.kind !== "community" || org.status !== "open" || org.retired_by || !options.governanceEnabled ||
      !org.governance || org.governance.mode === "off" || options.budgetEnabled === false;
    const writable = options.canWrite && !disabled && actions[phase] &&
      (phase === "project" || eligible.length > 0);
    const stage = JSON.stringify([org.generation_id, org.organization_id, phase, cycle.deadline, !!writable]);
    if (root.dataset.stage !== stage) {
      root.dataset.stage = stage;
      html(root, `<div class="budget-summary"></div>${writable ? formMarkup(phase, eligible) : ""}
        <p role="status" class="org-note budget-feedback"></p>`);
    }
    const block = root.querySelector(".budget-summary");
    const markup = summary(cycle, projects) +
      (pending.length ? `<p class="org-note">本阶段有 ${pending.length} 笔申请排队中。</p>` : "");
    if (block._markup !== markup) {
      html(block, markup);
      block._markup = markup;
    }
    const notice = root.querySelector(".budget-feedback");
    if (!writable) {
      if (actions[phase]) notice.textContent = disabled ? "当前组织未开放预算操作。" :
        !options.canWrite ? "当前世界只读。" : "";
      return;
    }
    const form = root.querySelector("form");
    const fields = form.elements;
    function updateMembers() {
      const picker = fields.agent_id;
      const previous = picker.value;
      const choices = members(org, cycle, projects, pending, fields.project_id?.value);
      const waiting = fields.project_id && !fields.project_id.value;
      picker.disabled = waiting || choices.every(o => o.disabled);
      const hint = !picker.disabled ? "请选择成员" : waiting ? "请先选择项目" : "暂无可提交的成员";
      const next = [new Option(hint, ""), ...choices];
      if (next.length !== picker.length || next.some((item, i) => !item.isEqualNode(picker.options[i]))) {
        picker.replaceChildren(...next);
        picker.value = choices.some(o => o.value === previous && !o.disabled) ? previous : "";
      }
      form.querySelector("button").disabled = picker.disabled;
    }
    updateMembers();
    if (fields.project_id) fields.project_id.onchange = updateMembers;
    form.onsubmit = async event => {
      event.preventDefault();
      const fieldset = form.querySelector("fieldset");
      if (fieldset.disabled || fields.agent_id.disabled || !form.checkValidity()) return;
      notice.classList.remove("is-error");
      try {
        const payload = command(org, cycle, fields);
        fieldset.disabled = true;
        notice.textContent = "正在提交…";
        await options.submit(payload);
        form.reset();
        fields.project_id?.onchange();
        notice.textContent = "申请已排队，日初处理后可查看结果。";
      } catch (error) {
        notice.classList.add("is-error");
        notice.textContent = error.message;
      } finally {
        fieldset.disabled = false;
      }
    };
  }

  global.OrgBudget = {render};
})(globalThis);
