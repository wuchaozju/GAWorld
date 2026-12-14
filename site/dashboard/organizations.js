
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
(function () {
  "use strict";

  var RULES = {equal_split: "等额分配", need_first: "困难优先", lottery: "资格达标后抽签", skill_first: "技能匹配优先"};
  var TYPES = {create: "创建组织", add_member: "加入成员", remove_member: "退出成员", handover: "交接负责人",
    project:"提议预算项目", discuss:"参与项目讨论", allocate:"投票分配预算",
    produce:"安排生产", invest:"投资扩产", set_price:"调整单价", buy:"代居民下单",
    respond:"代成员回应规则",
    found:"发起互助会", charter:"回应结社倡议",
    offer:"代居民提出协议", sign:"代居民签署或拒绝",
    fund: "补充资金", apply_aid: "提交资助申请", publish_job: "发布岗位", apply_job: "提交应聘", set_rule: "更新决策规则", update_profile: "修改名称与目标", close: "关闭组织",
    set_governance:"设置组织治理", propose_rule:"代成员提交规则提案", cast_vote:"代成员投票", leader_decide:"代负责人决策"};
  var MODES = {off:"关闭治理", leader:"负责人决策", member_vote:"成员表决"};
  var RESPONSES = {stay:"明确留下", complain:"投诉", petition:"联署复议", leave:"主动退出"};
  var OFFERS = {share:"共享资金",recruit:"邀请加入",split:"分立",merge:"合并",dissolve:"解散"};
  var AGREEMENT_STATUS = {pending:"待签署",executed:"已执行",rejected:"已拒绝",expired:"已截止",
    invalidated:"协议失效",insufficient_funds:"可用资金不足",outstanding_obligations:"仍有待付义务"};
  var THRESHOLDS = {quorum_majority:"至少半数参与，赞成多于反对", electorate_majority:"全体有资格成员过半赞成", simple_majority:"投票者多数，无参与门槛"};
  var PROPOSAL_STATUSES = {open:"表决中", approved:"通过待执行", rejected:"未通过", expired:"截止未成决议", invalidated:"提案失效", executed:"已执行", execution_failed:"执行失败"};
  var GOVERNANCE_REASONS = {threshold_met:"达到通过门槛",threshold_not_met:"未达到通过门槛",participation_insufficient:"参与人数不足",
    leader_decision:"负责人已作出决定",leader_did_not_decide:"负责人未在截止前决定",leader_changed:"负责人发生交接",
    rule_version_changed:"规则已被更新",governance_version_changed:"治理政策已更新",organization_closed:"组织已关闭",
    governance_disabled:"治理功能已关闭",execution_command_collision:"执行命令编号冲突"};
  var STATUSES = {pending: "排队等待", applied: "已应用", rejected: "已拒绝", open: "运行中", active: "有效", closed: "已关闭",
    inactive: "本次不活跃", paid: "已支付", hired: "已录用", approved: "已通过"};

  function esc(value) { return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]; }); }
  function money(cents) { return cents == null ? "—" : "¥" + (Number(cents) / 100).toLocaleString("zh-CN", {minimumFractionDigits: 2, maximumFractionDigits: 2}); }
  function cents(raw) {
    var value = String(raw == null ? "" : raw).trim();
    if (!/^\d+(\.\d{1,2})?$/.test(value)) throw new Error("金额须为非负数，最多两位小数");
    var parts = value.split(".");
    var result = Number(parts[0]) * 100 + Number(((parts[1] || "") + "00").slice(0, 2));
    if (!Number.isSafeInteger(result)) throw new Error("金额超出可用范围");
    return result;
  }
  function integer(raw, label, minimum) {
    var text = String(raw == null ? "" : raw).trim();
    var result = Number(text);
    if (!/^-?\d+$/.test(text) || !Number.isSafeInteger(result) || (minimum != null && result < minimum)) throw new Error(label + "须为有效整数");
    return result;
  }
  function sourceLabel(source) { return {government: "政府部门池", firms: "企业部门池"}[source] || source || "—"; }
  function residentLabel(id) {
    if (id == null) return "—";
    return globalThis.OrgResidents?.label(id) || "#" + id;
  }
  function aidParams(fields) {
    var params = {};
    if (String(fields.cap ?? "").trim()) params.max_award_cents = cents(fields.cap);
    if (fields.min_age != null) {
      params.min_age = integer(fields.min_age, "最低年龄", 0);
      if (params.min_age > 150) throw new Error("最低年龄应在 0 到 150 岁之间");
    }
    if (fields.members_only != null) params.members_only = fields.members_only === "true";
    return params;
  }
  var commandSpecs = {}, cities = [], reports = [], commandDay = 0;
  Object.assign(TYPES, {
    relocate:"代居民迁居", move_company:"迁移企业", city_policy:"调整城市政策",
    assign_staff:"指定经办人", request_grant:"申请政策补助", process_grant:"办理补助",
    union:"加入或退出工会", demand:"提出加薪诉求", negotiate:"回应工资诉求", ratify:"表决薪资方案",
    commons:"提议共建休息室", contribute:"参与共建", raise_issue:"提出公共议题", endorse:"联署议题", reply_issue:"回应议题",
    opinion:"登记私人态度", express:"公开表态", reconsider:"再次表态", publish_result:"发布业绩", learn:"借鉴同业规则",
    stand:"登记参选", elect:"选举负责人", recall:"发起罢免", confidence:"表决罢免",
    organize:"组建议题联盟", invite:"邀请加入联盟", align:"回应或退出联盟",
    practice:"使用公共空间", imitate:"模仿他人", praise:"赞许他人", remind:"提醒他人"
  });
  const FIELD_NAMES = {
    agent_id:"居民 ID", kind:"项目类型", cost_cents:"项目成本（分）", project_id:"项目", choice:"选择",
    origin:"迁出城市", destination:"迁入城市", capacity:"人口上限", company_cents:"企业迁入补助（分）", resident_cents:"居民迁入补助（分）",
    staff_id:"经办人 ID", case_id:"补助申请", raise_percent:"加薪幅度（%）", bargain_id:"薪资方案",
    rule:"规则", issue_id:"在展示的议题", round_id:"发起日", position:"私人态度", expect:"预计多数意见", report_id:"同业报告",
    term:"届次", candidate_id:"候选人", faction_id:"议题联盟", invitee_id:"受邀居民 ID", event_id:"观察到的行为"
  };
  const VALUES = {
    room:"休息室", care:"互助照护", support:"支持", oppose:"反对", pay:"付款", deny:"拒绝", defer:"延期",
    join:"加入", leave:"退出", accept:"接受", reject:"拒绝", counter:"还价", yes:"赞成", no:"反对", labor:"出力",
    consider:"考虑", unknown:"不确定", silent:"保持沉默", copy:"照搬", adapt:"修改后提案", decline:"拒绝",
    remove:"罢免", retain:"留任", tidy:"收拾公共空间", mess:"留下杂物"
  };
  function institutionPayload(type, fields, payload) {
    if (type === "relocate" || type === "city_policy") {
      if (!fields.origin || fields.origin === fields.destination) throw new Error("请选择有效且不同的城市");
      payload.organization_id = fields.origin;
    }
    for (const [key, spec] of Object.entries(commandSpecs[type].fields)) {
      const value = fields[key], label = FIELD_NAMES[key];
      if (spec.type === "integer") {
        payload[key] = integer(value, label, spec.minimum);
        if (payload[key] > spec.maximum) throw new Error(label + "超过上限");
      } else {
        if (!value || (spec.enum && !spec.enum.includes(value))) throw new Error("请选择" + label);
        payload[key] = value;
      }
    }
    if (fields.reason) payload.reason = fields.reason;
    return payload;
  }
  // Restrict choices to open records. Final eligibility is checked at the next day boundary.
  function recordChoices(org, type, key) {
    const term = org.terms?.at(-1);
    switch (key) {
      case "candidate_id": return (term?.candidates || []).map(c=>[c.agent_id, residentLabel(c.agent_id)+" · "+RULES[c.rule]]);
      case "destination": case "origin":
        return cities.filter(c=>type!=="move_company" || c.city!==org.city).map(c=>[c.city,c.city]);
      case "report_id": return reports.filter(r=>r.organization_id!==org.organization_id && r.kind===org.kind)
        .map(r=>[r.report_id, r.organization_id+" · Day "+r.as_of+" · "+RULES[r.rule]+" · "+r.covered+"/"+r.eligible]);
      case "event_id": return (org.practices||[]).filter(r=>["practice","imitate"].includes(r.type) && r.day>commandDay-commandSpecs[type].window_days)
        .map(r=>[r.event_id,"Day "+r.day+" · "+residentLabel(r.agent_id)+" · "+VALUES[r.choice]]);
      case "issue_id": return (org.issues||[]).filter(r=>r.status==="open" && org.exposures?.at(-1)?.shown.includes(r.issue_id)
        && (type!=="reply_issue" || !r.response)).map(r=>[r.issue_id,residentLabel(r.author)+" · "+(r.reason||RULES[r.rule])]);
      case "faction_id": return (org.factions||[]).filter(r=>r.status==="active")
        .map(r=>[r.faction_id,residentLabel(r.founder)+" · "+RULES[r.rule]+" · "+VALUES[r.stance]]);
      case "case_id": return (org.grants||[]).filter(r=>r.status==="pending").map(r=>[r.case_id,residentLabel(r.applicant_id)+" · Day "+r.submitted]);
      case "bargain_id": return (org.bargains||[]).filter(r=>r.status===(type==="ratify"?"ratifying":"proposed"))
        .map(r=>[r.bargain_id,"Day "+r.opened+" · "+(r.percent||r.requested_percent)+"%"]);
      case "project_id":
        if (type==="contribute") return (org.collective||[]).filter(r=>r.status==="open").map(r=>[r.project_id,"共建休息室 · "+money(r.cost_cents)]);
        return (org.projects||[]).filter(r=>r.status==="proposed").map(r=>[r.project_id,residentLabel(r.author)+" · "+VALUES[r.kind]+" · "+money(r.cost_cents)]);
      default: return null;
    }
  }
  function institutionAvailable(org, type) {
    const spec = commandSpecs[type], term = org.terms?.at(-1);
    if (!Object.hasOwn(TYPES,type) || org.status!=="open") return false;
    if (spec.requires_governance && (!org.governance || org.governance.mode==="off")) return false;
    if (["move_company","union","demand","negotiate","ratify"].includes(type) && org.kind!=="company") return false;
    if (["assign_staff","request_grant","process_grant"].includes(type) && org.mandates?.[0]?.status!=="active") return false;
    // The budget panel has its own phase-specific member and ballot controls.
    if (globalThis.OrgBudget && ["project","discuss","allocate"].includes(type)) return false;
    if (["project","discuss","allocate"].includes(type) && org.budgets?.[0]?.phase!==type) return false;
    if (spec.fields.round_id && org.opinions?.[0]?.phase!==type) return false;
    if (spec.fields.term) {
      if (term?.outcome!=="open") return false;
      if (type==="confidence") return term.recall?.passed===null;
      if (type==="recall" && term.recall) return false;
      if ((type==="elect") !== (commandDay>=term.nomination_end)) return false;
    }
    if (type==="commons" && org.collective?.some(r=>r.status==="open")) return false;
    return Object.keys(spec.fields).every(key=>recordChoices(org,type,key)?.length!==0);
  }
  function institutionInputs(type, org) {
    function select(key, choices, label) {
      return '<label class="field"><span>'+esc(label || FIELD_NAMES[key])+'</span><select name="'+esc(key)+'" required>'+
        choices.map(([value,text])=>'<option value="'+esc(value)+'">'+esc(text)+'</option>').join("")+'</select></label>';
    }
    let html = "";
    if (type==="relocate" || type==="city_policy") {
      html += select("origin", recordChoices(org,type,"origin"),type==="city_policy"?"政策适用城市":"迁出城市");
    }
    for (const [key,spec] of Object.entries(commandSpecs[type].fields)) {
      const choices = recordChoices(org,type,key);
      if (choices) html += select(key,choices);
      else if (key==="rule") {
        const rules = org.kind==="company"?["lottery","skill_first"]:["equal_split","need_first"];
        html += select(key,rules.filter(r=>type!=="raise_issue" || r!==org.rule).map(r=>[r,RULES[r]]));
      } else if (spec.enum) html += select(key,spec.enum.map(v=>[v,VALUES[v] || v]));
      else {
        const fixed = key==="term"?org.terms.at(-1).term:key==="round_id"?org.opinions[0].opened:null;
        const max = key==="raise_percent"?100:key==="cost_cents"?org.budgets[0].reserved:spec.maximum;
        html += field(esc(key),esc(FIELD_NAMES[key]),'type="number" min="'+esc(spec.minimum)+'" max="'+esc(max)+'" required'+
          (fixed==null?"":' readonly value="'+esc(fixed)+'"'));
      }
    }
    if (["discuss","raise_issue","process_grant"].includes(type)) html += field("reason","理由（选填）");
    if (type==="project") html += '<p class="org-note">可安排 '+money(org.budgets[0].reserved)+'，请按分填写成本。</p>';
    if (type==="opinion") html += '<p class="org-note">个人回答保存在本地数据库，居民只能看到达到人数门槛后按配置公开的汇总。</p>';
    return html+'<p class="org-note">由研究者代办，下一模拟日开始时核验资格并执行。</p>';
  }
  function buildCommand(type, fields, organizationId) {
    var payload = {type: type, organization_id: type === "create" || type === "found" ? String(fields.organization_id || "").trim() : organizationId};
    if (!payload.organization_id) throw new Error("请选择或填写组织 ID");
    if (Object.hasOwn(commandSpecs,type)) return institutionPayload(type,fields,payload);
    if (type === "create") {
      Object.assign(payload, {name: String(fields.name || "").trim(), kind: fields.kind, goal: fields.goal || "",
        leader_id: integer(fields.leader_id, "负责人 ID", 1), member_ids: String(fields.member_ids || "").split(/[,，\s]+/).filter(Boolean).map(function (n) { return integer(n, "成员 ID", 1); }),
        initial_balance_cents: cents(fields.initial_balance), funding_source: fields.funding_source || (fields.kind === "company" ? "firms" : "government"),
        rule: fields.rule, rule_params: fields.kind === "community" ? aidParams(fields) : {},
        decision_interval: integer(fields.decision_interval, "决策间隔", 1), seed: integer(fields.seed, "随机种子")});
      if (!payload.name) throw new Error("组织名称不能为空");
      payload.member_ids = [...new Set(payload.member_ids)].filter(id => id !== payload.leader_id);
    } else if (type === "set_governance") {
      payload.governance = {mode:fields.mode, threshold:fields.threshold, voting_days:integer(fields.voting_days, "表决天数", 1)};
      if (!Object.hasOwn(MODES, fields.mode) || !Object.hasOwn(THRESHOLDS, fields.threshold) || payload.governance.voting_days > 365) throw new Error("治理政策无效");
    } else if (["produce","invest","set_price","buy"].includes(type)) {
      payload.agent_id = integer(fields.agent_id,"居民 ID",1);
      if (type !== "set_price") payload.quantity = integer(fields.quantity,"数量",1);
      if (type === "set_price" || type === "buy") {
        payload.price_cents = cents(fields.price);
        if (!payload.price_cents) throw new Error("单价须大于零");
      }
    } else if (type === "offer") {
      var op = fields.operation;
      if (!Object.hasOwn(OFFERS,op)) throw new Error("请选择协议类型");
      payload.operation = op;
      payload.agent_id = integer(fields.agent_id,"居民 ID",1);
      if (op === "recruit") payload.invitee_id = integer(fields.invitee_id,"受邀居民 ID",1);
      if (["merge","split","share"].includes(op)) {
        payload.target_id = (fields.target_id || "").trim();
        if (!payload.target_id || payload.target_id === organizationId) throw new Error("请填写不同的组织代号");
      }
      if (op === "share") {
        payload.amount_cents = cents(fields.amount);
        if (!payload.amount_cents) throw new Error("共享金额必须大于零");
      }
      if (op === "split") {
        payload.name = (fields.name || "").trim();
        if (!payload.name) throw new Error("请填写分会名称");
      }
    } else if (type === "sign") {
      var pair = (fields.agreement || "").split(":");
      if (!pair[0] || !pair[1] || !["accept","decline"].includes(fields.choice)) throw new Error("请选择协议和回应");
      Object.assign(payload,{organization_id:pair[0],agreement_id:pair[1],agent_id:integer(fields.agent_id,"居民 ID",1),choice:fields.choice});
    } else if (type === "found" || type === "charter") {
      payload.agent_id = integer(fields.agent_id,"居民 ID",1);
      if (type === "found") {
        Object.assign(payload,{name:fields.name.trim(),goal:fields.goal.trim(),mode:fields.mode,rule:fields.rule});
        if (!payload.name || !payload.goal) throw new Error("请填写名称和共同目标");
      } else {
        if (!["join","withdraw","decline"].includes(fields.choice)) throw new Error("请选择有效回应");
        payload.choice = fields.choice;
      }
    } else if (type === "respond") {
      if (!Object.hasOwn(RESPONSES,fields.choice)) throw new Error("请选择有效回应");
      Object.assign(payload, {agent_id:integer(fields.agent_id,"居民 ID",1),
        rule_version:integer(fields.rule_version,"规则版本",1),choice:fields.choice,reason:fields.reason || ""});
    } else if (type === "propose_rule") {
      Object.assign(payload, {agent_id:integer(fields.agent_id,"居民 ID",1), rule:fields.rule,
        rule_params:fields.cap ? {max_award_cents:cents(fields.cap)} : {}, title:fields.title || "", reason:fields.reason || ""});
    } else if (type === "cast_vote" || type === "leader_decide") {
      var choices = type === "cast_vote" ? ["yes","no","abstain"] : ["yes","no"];
      if (choices.indexOf(fields.choice) < 0 || !fields.proposal_id) throw new Error("请选择有效提案和表决选项");
      Object.assign(payload, {agent_id:integer(fields.agent_id,"居民 ID",1), proposal_id:fields.proposal_id,choice:fields.choice,reason:fields.reason || ""});
    } else if (type === "fund") Object.assign(payload, {amount_cents: cents(fields.amount), source: fields.source});
    else if (type === "update_profile") {
      payload.name = String(fields.name || "").trim();
      if (!payload.name) throw new Error("组织名称不能为空");
      payload.goal = fields.goal || "";
    }
    else if (type === "handover") payload.leader_id = integer(fields.leader_id, "负责人 ID", 1);
    else if (type === "publish_job") {
      var skill = Number(fields.min_income_skill);
      if (!Number.isFinite(skill) || skill < 0 || skill > 1) throw new Error("最低技能须在 0 到 1 之间");
      Object.assign(payload, {occupation: fields.occupation, vacancies: integer(fields.vacancies, "岗位人数", 1),
        monthly_salary_cents: cents(fields.monthly_salary), min_income_skill: skill, location: fields.location || ""});
      if (fields.job_id) payload.job_id = fields.job_id;
    } else if (type === "set_rule") {
      payload.rule = fields.rule;
      payload.rule_params = aidParams(fields);
    } else if (type === "close") payload.reason = fields.reason || "";
    else {
      payload.agent_id = integer(fields.agent_id, "居民 ID", 1);
      payload.reason = fields.reason || "";
      if (type === "add_member") payload.role = fields.role || "member";
      if (type === "apply_aid") payload.amount_cents = cents(fields.amount);
      if (type === "apply_job") payload.job_id = fields.job_id;
    }
    return payload;
  }
  function empty(message) { return '<div class="org-empty">' + esc(message) + '</div>'; }
  function table(headers, rows) {
    if (!rows.length) return empty("暂无记录");
    return '<div class="org-table-wrap"><table class="org-table"><thead><tr>' + headers.map(function (h) { return "<th>" + esc(h) + "</th>"; }).join("") + "</tr></thead><tbody>" + rows.map(function (row) { return "<tr>" + row.map(function (cell) { return "<td>" + esc(cell) + "</td>"; }).join("") + "</tr>"; }).join("") + "</tbody></table></div>";
  }
  function reasonText(reason) {
    const labels = {
      "resident is inactive in this run": "本次仿真未包含申请所需的居民，请核对运行名单。",
      "organization_id already exists": "组织代号已被使用，请更换代号。",
      "organization is closed": "组织已关闭", "organization does not exist": "该组织尚未成立或已不存在",
      "new leader must be a current member": "新负责人必须是现有成员",
      "job does not exist or is closed": "岗位已关闭或不存在", "job_id already exists": "岗位代号已被使用",
      organization_closed: "组织已关闭", inactive_resident: "居民未参与本次仿真", not_member: "并非组织成员",
      age_missing: "年龄缺失", under_age: "未达到最低年龄", under_age_or_age_missing: "未满 18 岁或缺少年龄",
      economic_account_missing: "缺少独立经济账户", duplicate_batch_application: "同批次重复申请",
      cash_missing: "缺少现金记录", budget_exhausted: "无可分配资助", approved: "已批准",
      qualification_not_met: "技能未达要求", income_skill_missing: "缺少技能记录", hired: "已录用",
      already_employed_by_organization: "已在本企业任职", already_hired_this_batch: "本批次已获聘",
      employer_budget_exhausted: "企业预算不足", vacancy_filled: "名额已满"
    };
    return Object.hasOwn(labels, reason) ? labels[reason] : reason || "—";
  }
  function momentText(value) {
    if (!value) return "";
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN", {
      year:"numeric", month:"2-digit", day:"2-digit", hour:"2-digit", minute:"2-digit", hour12:false
    });
  }
  function renderCommand(command, index) {
    const status = command.status || "pending";
    const payload = command.payload || {}, result = command.result || {};
    const name = (command.type === "create" && payload.name) || command.organization_id;
    const retry = status === "rejected" && command.type === "create" && canWrite && payload.kind;
    const when = [momentText(command.created_at), command.applied_day != null ? "Day " + command.applied_day + " 处理" : ""].filter(Boolean);
    return '<article class="org-command is-' + esc(status) + '"><div class="org-command-head"><strong>' +
      esc(TYPES[command.type] || command.type) + " · " + esc(name) + '</strong><span class="org-tag">' +
      esc(STATUSES[status] || status) + '</span></div>' +
      (status === "rejected" ? '<p class="org-error">' + esc(reasonText(result.reason || result.error)) + '</p>' : '') +
      '<div class="org-receipt-meta"><span>' + esc(when.join(" · ")) + '</span>' +
      (retry ? '<button type="button" class="org-link" data-retry="' + index + '">修改后重提</button>' : '') +
      '</div><details><summary>查看申请明细</summary><pre>' +
      esc(JSON.stringify({command_id:command.command_id, generation_id:command.generation_id, payload, result:command.result}, null, 2)) +
      '</pre></details></article>';
  }
  // Do not collapse open receipts or disturb focus on the five-second queue refresh.
  const rendered = new WeakMap();
  function paint(node, html) {
    if (rendered.get(node) === html) return;
    node.innerHTML = gwHTML(html);
    rendered.set(node, html);
  }
  function renderReceipts() {
    const filter = el("orgReceiptFilter").value;
    const current = pendingSelection()?.organization_id || selected;
    const generation = overview.meta?.generation_id;
    const rows = [];
    let hasMore = false;
    for (let n = commands.length - 1; n >= 0; n--) {
      const c = commands[n];
      if (filter === "selected") {
        if (c.organization_id !== current || (generation && c.generation_id && c.generation_id !== generation)) continue;
      } else if (filter && c.status !== filter) continue;
      if (rows.length === receiptLimit) { hasMore = true; break; }
      rows.push(renderCommand(c, n));
    }
    el("orgMore").hidden = !hasMore;
    paint(el("orgCommands"), rows.join("") || empty(filter ? "没有符合条件的申请。" : "还没有提交过申请。"));
  }
  function renderCharters(rows) {
    var statuses = {recruiting:"招募中", cancelled:"已撤回", disabled:"结社功能已关闭",
      formed:"已成立",expired:"已过期",founder_absent:"发起人已离开"};
    var choices = {found:"发起",join:"加入",decline:"拒绝",withdraw:"撤回"};
    return rows.slice().reverse().map(function (c) {
      return '<article class="org-command"><div class="org-command-head"><strong>' + esc(c.name) +
        '</strong><span class="org-tag">' + esc(statuses[c.status] || c.status) + '</span></div><p>' + esc(c.goal) +
        ' · ' + esc(RULES[c.rule]) + ' · ' + esc(MODES[c.governance.mode]) + '</p><p>发起人 #' + esc(c.founder_id) +
        ' · 已签署 ' + c.signers.length + ' / ' + esc(c.minimum_members) + ' · 截止 Day ' + esc(c.deadline) +
        (c.founding_members ? ' · 实际创始成员 ' + esc(c.founding_members.join("、")) : "") +
        '</p><details><summary>查看回应记录</summary>' + table(["日期","居民","选择","来源"], c.history.map(function (r) {
          return ["Day " + r.day,"#" + r.agent_id,choices[r.choice],r.actor && r.actor.source === "resident" ? "居民自主" : "研究者代理"];
        })) + "</details></article>";
    }).join("");
  }
  function updateCharters(overview) {
    var rows = overview.charters || [], active = rows.filter(c=>c.status === "recruiting");
    var editable = overview.founding_enabled && overview.can_write;
    el("orgFoundPanel").hidden = !editable;
    el("orgFoundFields").disabled = !editable;
    el("orgCharterPanel").hidden = !rows.length;
    paint(el("orgCharters"), renderCharters(rows));
    el("orgCharterForm").hidden = !editable || !active.length;
    el("orgCharterFields").disabled = !editable || !active.length;
    var picker = el("orgCharterId"), previous = picker.value;
    picker.innerHTML = gwHTML('<option value="">请选择倡议</option>' + active.map(c=>'<option value="' +
      esc(c.organization_id) + '">' + esc(c.name) + ' · ' + esc(c.organization_id) + '</option>').join(""));
    picker.value = active.some(c=>c.organization_id === previous) ? previous : "";
  }
  function kindLabel(org) { return org.kind === "company" ? "企业" : "社区组织"; }
  function emblem(org) {
    const path = org.kind === "company"
      ? 'M3 21h18M5 21V4h10v17M15 10h5v11M8.5 8h3M8.5 12h3M9 21v-5h2v5'
      : 'M2 11 12 3l10 8M5 9v11h14V9M12 17c-7-4.5-2.5-8 0-5 2.5-3 7 .5 0 5Z';
    return '<span class="org-emblem"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + path + '"/></svg></span>';
  }
  function organizationTitle(org, pending = false) {
    return '<div class="org-identity">' + emblem(org) + '<div><h2>' + esc(org.name) +
      '</h2><small>' + kindLabel(org) + ' · ' + esc(org.organization_id) + '</small></div>' +
      '<span class="org-tag ' + (pending ? 'is-waiting' : org.status === "open" ? 'is-open' : '') + '">' +
      esc(pending ? "待创建" : STATUSES[org.status] || org.status) + '</span></div>' +
      '<p class="org-purpose">' + esc(org.goal || "尚未填写组织目标") + '</p>';
  }
  function matches(org, query, filter, pending) {
    if (filter && filter !== org.kind && filter !== (pending ? "pending" : org.status)) return false;
    return [org.name, org.organization_id, residentLabel(org.leader_id)].join(" ").toLowerCase().includes(query.trim().toLowerCase());
  }
  function pendingSelection() {
    return pendingKey == null ? null : commands.find((c, i) =>
      c.type === "create" && c.status === "pending" && (c.command_id || String(i)) === pendingKey);
  }
  function renderDirectory() {
    const organizations = overview.organizations, query = el("orgSearch").value, filter = el("orgFilter").value;
    const entries = [];
    let pending = 0;
    function item(org, key) {
      const queued = key != null;
      if (!matches(org, query, filter, queued)) return;
      const active = queued ? pendingKey === key : selected === org.organization_id;
      const start = queued ? '<a href="#orgPreview" data-pending="' + esc(key) + '"' :
        '<button type="button" data-org-id="' + esc(org.organization_id) + '"';
      entries.push(start + ' aria-current="' + active + '">' + emblem(org) + '<span><strong>' +
        esc(org.name || org.organization_id) + '</strong><small>' + kindLabel(org) + ' · ' +
        esc(queued ? "待创建" : STATUSES[org.status] || org.status) +
        (!queued && org.balance_cents != null ? " · 可用 " + money(freeFunds(org)) : "") + '</small></span>' +
        '<span aria-hidden="true">›</span>' + (queued ? '</a>' : '</button>'));
    }
    organizations.forEach(org => item(org));
    commands.forEach((c, i) => {
      if (c.type !== "create" || c.status !== "pending") return;
      pending++;
      item({...c.payload, organization_id:c.organization_id}, c.command_id || String(i));
    });
    el("orgCount").textContent = organizations.length + " 个已创建" + (pending ? " · " + pending + " 待创建" : "");
    el("orgFilters").hidden = !organizations.length && !pending;
    paint(el("orgList"), entries.join("") || empty(organizations.length || pending ? "没有匹配的组织，试试其他关键词或筛选条件。" : "当前世界还没有组织。"));
  }
  function rosterCheck(payload, roster) {
    const ids = [...new Set([payload.leader_id, ...(payload.member_ids || [])].filter(id => Number.isSafeInteger(id) && id > 0))];
    const residents = new Map((roster?.agents || []).map(a => [Number(a.id), a]));
    const known = Array.isArray(roster?.agents), configured = roster?.agents?.some(a => a.configured);
    const unknown = known ? ids.filter(id => !residents.has(id)) : [];
    const missing = configured ? ids.filter(id => residents.get(id)?.configured === false) : [];
    const brief = list => list.slice(0, 6).map(id => "#" + id).join("、") + (list.length > 6 ? " 等" : "");
    let title = "请在运行前核对成员名单";
    if (unknown.length) title = "居民名册中未找到 " + brief(unknown);
    else if (missing.length) title = "已保存的运行名单缺少 " + missing.length + " 位成员";
    else if (configured && ids.length) title = "已保存的运行名单包含全部成员";
    return {ids, unknown, missing, title, warning: !!(unknown.length || missing.length)};
  }
  function ruleSummary(org) {
    const rule = org.rule || (org.kind === "company" ? "lottery" : "equal_split");
    const params = org.rule_params || {};
    let text = RULES[rule] || rule;
    if (org.kind === "community") text += " · " + (params.members_only === false ? "所有居民" : "仅限成员") +
      " · 满 " + (params.min_age ?? 18) + " 岁" + (params.max_award_cents != null ? " · 每人上限 " + money(params.max_award_cents) : "");
    return text;
  }
  function pendingRoster(queue, roster) {
    const creates = queue.filter(c => c.type === "create" && c.status === "pending");
    const member_ids = creates.flatMap(c => [c.payload.leader_id, ...(c.payload.member_ids || [])]);
    return {count:creates.length, ...rosterCheck({member_ids}, roster)};
  }
  function renderPreview(command, context = {}, queue = []) {
    const org = {...command.payload, organization_id:command.organization_id};
    const roster = globalThis.OrgResidents?.roster();
    const check = rosterCheck(org, roster);
    const funding = org.funding_source || (org.kind === "company" ? "firms" : "government");
    const action = context.can_write && context.enabled && roster?.scope && !check.unknown.length && check.ids.length;
    const all = pendingRoster(queue, roster);
    const group = all.count > 1 ? '<p>下个模拟日会同时处理 ' + all.count + ' 笔创建申请。' +
      (all.unknown.length ? '部分居民不在名册中，请逐一核对。' : action ?
        '可只带入当前组织，或 <button class="org-link" type="button" id="orgAllToRun">带入全部 ' + all.ids.length + ' 位成员 →</button>' : '') + '</p>' : '';
    const unknown = new Set(check.unknown), missing = new Set(check.missing);
    const members = check.ids.map(id => {
      const state = unknown.has(id) ? "名册未找到" : missing.has(id) ? "未列入" : "";
      return '<li><strong>' + esc(residentLabel(id)) + '</strong><small>' + (id === org.leader_id ? "负责人" : "成员") +
        (state ? ' · <span>' + state + '</span>' : '') + '</small></li>';
    });
    return organizationTitle(org, true) +
      '<dl class="org-plan"><div><dt>拟拨资金</dt><dd>' + money(org.initial_balance_cents ?? 0) +
      '</dd></div><div><dt>拨款来源</dt><dd>' + esc(sourceLabel(funding)) + '</dd></div><div><dt>决策间隔</dt><dd>每 ' +
      esc(org.decision_interval || 1) + ' 天</dd></div></dl><div class="org-rule">' +
      (org.kind === "company" ? "招聘规则" : "资助规则") + '　<strong>' + esc(ruleSummary(org)) + '</strong></div>' +
      '<h3>拟加入成员 · ' + check.ids.length + ' 人</h3><ul class="org-people">' + members.join("") + '</ul>' +
      '<div class="org-check' + (check.warning ? ' is-warning' : '') + '"><div><strong>' + esc(check.title) + '</strong>' +
      '<p>' + (context.enabled ? "下个模拟日开始时，若有成员未参与仿真，创建申请会被拒绝。" : "请先启用持久组织和经济系统，再让全部成员参与仿真。") +
      (action ? (context.launch_issue ? "可先预填运行草稿，解决配置冲突后再运行。" : "带入名单只会更新运行草稿。") : "") + '</p>' + group + '</div>' +
      (action ? '<button type="button" class="button" id="orgToRun">带入运行面板 →</button>' : "") + '</div>';
  }
  function freeFunds(org) {
    return org.balance_cents == null ? null : Math.max(0, org.balance_cents - (org.committed_cents || 0));
  }
  function openJobs(org) {
    return (org.jobs || []).filter(j => j.status !== "closed" && j.vacancies > (j.occupied || 0));
  }
  function renderDetail(org) {
    var members = org.members || [], jobs = org.jobs || [], applications = org.applications || [];
    const current = members.filter(m => m.left_day == null);
    var result = organizationTitle(org);
    result += '<dl class="org-ledger"><div><dt>可用资金</dt><dd>' + money(freeFunds(org)) +
      '</dd></div><div><dt>账面余额</dt><dd>' + money(org.balance_cents) + '</dd></div><div><dt>承诺未付</dt><dd>' +
      money(org.committed_cents) + '</dd></div><div class="' + (org.arrears_cents > 0 ? 'org-arrears' : '') +
      '"><dt>其中工资欠付</dt><dd>' + money(org.arrears_cents) + '</dd></div></dl>';
    result += '<div class="org-facts"><span>负责人 <strong>' + esc(residentLabel(org.leader_id)) +
      '</strong></span><span>拨款来源 <strong>' + esc(sourceLabel(org.funding_source)) +
      '</strong></span><span>决策间隔 <strong>每 ' + esc(org.decision_interval || 1) +
      ' 天</strong></span><span>累计收入 / 支出 <strong>' + money(org.income_cents) + " / " + money(org.expense_cents) +
      '</strong></span><span>规则 <strong>' + esc(ruleSummary(org)) + " · v" + esc(org.rule_version || 1) + '</strong></span></div>';
    result += '<div id="orgShortcuts" class="org-links"></div>';
    result += "<h3>成员 · 在册 " + current.length + " 人</h3>" + table(["居民", "角色", "状态", "岗位"], members.map(function (m) {
      const status = m.left_day != null ? "Day " + m.left_day + " 已退出" : STATUSES[m.status] || m.status || (m.active === false ? "本次不活跃" : "有效");
      return [residentLabel(m.agent_id), {leader:"负责人",employee:"员工",member:"成员"}[m.role] || m.role, status, m.job_id || "—"];
    }));
    if (org.kind === "company" || jobs.length) {
      result += "<h3>岗位与工资</h3>" + table(["岗位", "职业", "空缺 / 总数", "月薪", "最低技能", "地点"], jobs.map(function (j) {
        const remaining = org.status === "closed" || j.status === "closed" ? "已关闭" : Math.max(0, j.vacancies - (j.occupied || 0)) + " / " + j.vacancies;
        return [j.job_id, j.occupation, remaining, money(j.monthly_salary_cents), j.min_income_skill, j.location || "—"];
      }));
    }
    result += "<h3>申请与结果</h3>" + table(["居民", "申请", "状态", org.kind === "company" ? "岗位" : "申请 / 实付", "理由 / 结果"], applications.map(function (a) {
      const kind = a.kind || a.type;
      return [residentLabel(a.agent_id), {aid:"资助",job:"应聘"}[kind] || kind || "—", STATUSES[a.status] || a.status,
        a.job_id || money(a.amount_cents) + " / " + (a.status === "pending" ? "待处理" : money(a.paid_cents)), reasonText(a.rejection_reason || a.reason)];
    }));
    if (org.business) {
      var b = org.business;
      result += '<h3>企业经营 · 日用品</h3><p>库存 ' + esc(b.inventory) + ' 件 · 每件 ' + money(b.price_cents) +
        ' · 成本 ' + money(b.unit_cost_cents) + ' · 日产能 ' + esc(b.capacity) + ' 件 · 每增一件日产能需 ' +
        money(b.equipment_cents) + '</p>';
      if (org.close_reason==="bankruptcy") result += '<p>已因连续欠薪破产，仍可补款偿付欠薪。</p>';
      result += table(["日期","生产","卖出","销售额","销售成本","应计工资","经营利润","投资"],
        (org.business_daily||[]).slice().reverse().map(r=>["Day "+r.day,r.production,r.sold,money(r.revenue_cents),
          money(r.cost_of_sales_cents),money(r.payroll_cents),money(r.profit_cents),money(r.investment_cents)]));
    }
    if ((org.agreements || []).length) {
      result += "<h3>组织签约与重组</h3>" + org.agreements.slice().reverse().map(function (a) {
        var target = a.target_id || (a.invitee_id ? "#" + a.invitee_id : "原拨款部门");
        var price = a.settled_cents == null ? a.amount_cents : a.settled_cents;
        return '<article class="org-command"><strong>' + esc(OFFERS[a.operation]) + ' · ' +
          esc(AGREEMENT_STATUS[a.status]) + '</strong><p>' + esc(a.organization_id) + ' → ' + esc(target) +
          (price == null ? "" : " · " + money(price)) + '</p><p>截止 Day ' + esc(a.deadline) +
          ' · 必须签署 ' + esc(a.required.map(n=>"#"+n).join("、")) + '</p><p>协议编号 ' + esc(a.agreement_id) +
          '</p>' + table(["居民","选择","日期"],a.signatures.map(s=>["#"+s.agent_id,s.choice==="accept"?"签署":"拒绝","Day "+s.day])) +
          '</article>';
      }).join("");
    }
    if (org.city) result += '<p>企业所在城市 ' + esc(org.city) + '</p>';
    if ((org.mandates||[]).length) {
      result += "<h3>专项补助执行</h3>" + table(["政府","拨款","经办人","剩余","退回"],
        org.mandates.map(r=>[r.government,money(r.budget_cents),r.staff_id||"—",money(r.remaining_cents),money(r.returned_cents)]));
      result += table(["申请人","经办人","结果","实付"],(org.grants||[]).map(r=>[r.applicant_id,r.staff_id||"—",
         {paid:"已发放",pending:"待处理",unfunded:"经费不足",denied:"被拒绝",expired:"到期",cancelled:"取消"}[r.status],money(r.paid_cents)]));
    }
    if ((org.bargains||[]).length) {
      const status={proposed:"待回应",ratifying:"待表决",executed:"已执行",rejected:"已拒绝",failed:"未达成",invalidated:"失效"};
      result += "<h3>劳资协商</h3>" + table(["提出日","会员","诉求","报价","已投票","状态"],
        org.bargains.map(r=>[r.opened,r.electorate.length,r.requested_percent+"%",r.percent?r.percent+"%":"—",
        Object.keys(r.votes).length,status[r.status]]));
    }
    if ((org.collective||[]).length) {
      const status={open:"征集中",failed:"未达标",cancelled:"已取消",delivered:"已交付"};
      result += "<h3>共建休息室</h3>" + table(["截止日","费用","承诺人数","实际劳动","实际受益","结果"],
         org.collective.map(r=>[r.deadline,money(r.cost_cents),r.pledges.length,r.workers_delivered?.length||0,
         r.beneficiaries.length,status[r.status]]));
    }
    if ((org.opinions||[]).length) {
      result += "<h3>多数意见误判</h3>" + table(["成员","私下答复","误判","明确沉默","未作答","再次发言人数","由沉默转发言"],
         org.opinions.map(r=>[r.members.length,r.answered??"—",r.misjudged??"—",r.baseline?.silent??"—",
           r.baseline?.missing??"—",r.followup?.spoke??"—",r.new_speakers??"—"]));
    }
    if ((org.issues||[]).length) {
      result += "<h3>公共议程</h3>" + table(["诉求","规则","支持人数","负责人回应","提案"],
         org.issues.map(r=>[r.reason||r.issue_id,RULES[r.rule],r.signers.length,
         {consider:"考虑",oppose:"反对"}[r.response]||"未回应",r.proposal_id||"—"]));
    }
    if ((org.reports||[]).length) {
      result += "<h3>公开业绩</h3>" + table(["截至日期","规则","符合条件","获助或获聘","报告编号"],
        org.reports.map(r=>[r.as_of,RULES[r.rule],r.eligible,r.covered,r.report_id]));
    }
    if ((org.learning||[]).length) {
      result += "<h3>制度学习</h3>" + table(["日期","来源","选择","提案","结果"],
        org.learning.map(r=>[r.day,r.source_id,{copy:"借鉴",adapt:"修改",decline:"不采用"}[r.choice],
        r.proposal_id||"—",PROPOSAL_STATUSES[r.status]||"不采用"]));
    }
    if ((org.terms||[]).length) {
      const results={open:"任内",elected:"选出负责人",recalled:"罢免通过",no_majority:"未过半，留任",superseded:"已中止"};
      const promises={pending:"待兑现",fulfilled:"已兑现",unfulfilled:"未兑现",interrupted:"任期中断"};
      result += "<h3>任期与承诺</h3>" + table(["届次","负责人","任期","承诺","兑现","投票人数","结果"],
        org.terms.slice().reverse().map(r=>[r.term,"#"+r.leader_id,r.start+"–"+r.end,RULES[r.promise]||"—",
         promises[r.promise_status]||"—",Object.keys(r.votes).length+" / "+r.electorate.length,results[r.outcome]]));
      const active = org.terms.at(-1);
      if (active.outcome==="open") {
        result += '<p class="org-note">第 '+esc(active.term)+' 届 · 报名截止 Day '+esc(active.nomination_end)+' · 投票截止 Day '+esc(active.end)+'</p>';
        for (const c of active.candidates || []) result += '<p>竞选人 #'+esc(c.agent_id)+' · 承诺采用'+esc(RULES[c.rule])+'</p>';
        if (active.recall) result += '<p>罢免动议 · 挑战者 #'+esc(active.recall.challenger)+' · 截止 Day '+esc(active.recall.deadline)+'</p>';
      }
    }
    if ((org.factions||[]).length) {
      result += "<h3>议题联盟</h3>" + table(["发起人","议题","建议","成员","状态"],org.factions.map(r=>[
        "#"+r.founder,RULES[r.rule],r.stance==="yes"?"赞成":"反对",r.members.join("、"),r.status==="active"?"活动中":"已解散"]));
    }
    if ((org.norms_daily||[]).length) {
      const changes = {none:"未形成",formed:"形成",sustained:"持续",changed:"改变",lost:"消失"};
      result += "<h3>公共空间规范</h3>" + table(["日期","收拾","留杂物","未行动","模仿","现存杂物","规范","变化"],
        org.norms_daily.slice().reverse().map(r=>["Day "+r.day,r.tidy,r.mess,r.silent,r.imitations,r.litter,
          r.norm==="tidy"?"收拾":r.norm==="mess"?"留杂物":"无",changes[r.transition]]));
    }
    if ((org.participation || []).length) {
      result += "<h3>成员发声与退出</h3>";
      result += org.participation.slice().sort((a,b)=>b.rule_version-a.rule_version).map(function (r) {
        var state = {collecting:"联署中", submitted:"已启动复议", invalidated:"已失效", expired:"已截止"};
        var html = '<article class="org-command"><strong>规则 v' + esc(r.rule_version) + ' · 原成员 ' + r.cohort.length +
          ' 人</strong><p>明确留下 ' + r.stayed_ids.length + ' · 投诉 ' + r.complainants.length +
          ' · 主动退出 ' + r.voluntary_exits.length + ' · 未表态 ' + r.silent_ids.length + '</p>';
        if (r.deadline != null) html += '<p>联署 ' + r.signers.length + ' / ' + esc(r.required) + ' · 截止 Day ' +
          esc(r.deadline) + ' · ' + esc(state[r.petition_status] || r.petition_status) + ' ' + esc(r.review_proposal_id) + '</p>';
        if (r.responses.length) html += table(["日期","居民","回应","理由","来源"], r.responses.map(function (v) {
          return ["Day " + v.day,"#" + v.agent_id,RESPONSES[v.choice],v.reason || "未提供",
            v.actor && v.actor.source === "resident" ? "居民自主" : "研究者代理"];
        }));
        return html + '</article>';
      }).join("");
      result += '<p class="org-note">人数按开始观察该版规则时的成员统计。同一人可以先投诉再退出。未表态不计为支持。</p>';
    }
    if (org.governance || (org.proposals || []).length) {
      var policy = org.governance || {};
      var policyText = policy.mode === "leader" ? "由固定负责人作出赞成或反对决策；交接会使旧提案失效" : policy.mode === "member_vote" ? (THRESHOLDS[policy.threshold] || policy.threshold || "—") + "；弃权计入参与，首次投票不可改" : "当前不接收治理提案";
      result += '<h3>组织治理：提案—表决—执行</h3><p class="org-note">' + esc(MODES[policy.mode] || policy.mode || "—") + " · " + esc(policyText) + " · 表决 " + esc(policy.voting_days) + " 天 · 治理 v" + esc(org.governance_version) + "。提案开启时固定资格。通过后下一日边界执行。</p>";
      result += (org.proposals || []).length ? org.proposals.slice().reverse().map(function (p) {
        var t = p.tally, before = p.before || {}, after = p.after || {};
        var ruleText = function (r) { return (RULES[r.rule] || r.rule || "—") + (r.rule_params && r.rule_params.max_award_cents != null ? "，单人上限 " + money(r.rule_params.max_award_cents) : ""); };
        var authority = (p.policy || policy).mode === "leader" ? "固定决策者：#" + p.leader_id : "固定成员：" + (p.electorate || []).map(function (n) { return "#" + n; }).join("、");
        var html = '<article class="org-command"><div class="org-command-head"><strong>' + esc(p.title || p.proposal_id) + '</strong><span class="org-tag">' + esc(PROPOSAL_STATUSES[p.status] || p.status) + '</span></div><p>' + esc(ruleText(before)) + " → " + esc(ruleText(after)) + '</p><p class="org-note">提案者 #' + esc(p.proposer_id) + " · 原规则 v" + esc(p.base_rule_version) + " · Day " + esc(p.opened_day) + " 开启 · 截止 Day " + esc(p.closing_day) + " 日边界</p><p>理由：" + esc(p.reason || "未提供") + '</p><p class="org-note">' + esc(authority) + "</p>";
        if (t) html += '<p>赞成 ' + esc(t.yes) + " / 反对 " + esc(t.no) + " / 弃权 " + esc(t.abstain) + " · 参与 " + esc(t.participation) + " / " + esc(t.eligible) + " · 决议 Day " + esc(p.resolved_day) + "（" + esc(GOVERNANCE_REASONS[p.resolution_reason] || p.resolution_reason || "—") + "）</p>";
        if (p.factions && p.factions.length) html += table(["联盟","投票","跟随建议","少数联盟","移除跟随票后改变结果"],
          p.factions.map(f=>[f.faction_id,f.voted,f.aligned,f.minority?"是":"否",f.pivotal?"是":"否"]));
        if (p.execute_not_before_day != null) html += '<p class="org-note">最早执行 Day ' + esc(p.execute_not_before_day) + " · 执行命令 <code>" + esc(p.execution_command_id) + "</code></p>";
        if (p.execution_day != null || p.execution_reason) html += "<p>执行" + (p.execution_day != null ? " Day " + esc(p.execution_day) : "") + (p.execution_rule_version != null ? " · 规则 v" + esc(p.execution_rule_version) : " · " + esc(GOVERNANCE_REASONS[p.execution_reason] || p.execution_reason || "失败")) + "</p>";
        html += table(["居民", "选择", "理由", "来源"], (org.ballots || []).filter(function (b) { return b.proposal_id === p.proposal_id; }).map(function (b) { return ["#" + b.agent_id,{yes:"赞成",no:"反对",abstain:"弃权"}[b.choice] || b.choice,b.reason || "未提供", b.actor && b.actor.source || "研究者代理 / CLI"]; }));
        return html + "</article>";
      }).join("") : empty("尚无治理提案");
    }
    result += '<details><summary>查看完整记录与规则版本</summary><pre>' + esc(JSON.stringify(org, null, 2)) + "</pre></details>";
    return result;
  }

  function currentParticipation(org) {
    return (org.participation || []).find(r=>r.rule_version === org.rule_version);
  }
  function operationsFor(org, enabled, participation, agreements, business) {
    if (org.retired_by) return [];
    if (org.close_reason==="bankruptcy") return ["fund"];
    var transfers = (org.members || []).some(m => m.left_day == null && m.agent_id !== org.leader_id)
      ? ["remove_member", "handover"] : [];
    if (org.status === "closed") return ["fund", ...transfers];
    var operations = ["fund", "add_member", ...transfers, "update_profile", "set_rule", "close"];
    if (org.kind === "company") {
      operations.push("publish_job");
      if (openJobs(org).length) operations.push("apply_job");
    } else operations.push("apply_aid");
    if (business && org.business && org.status==="open") {
      operations.push("produce","invest","set_price");
      if (org.business.inventory>0) operations.push("buy");
    }
    if (enabled) {
      if (participation && org.status === "open" && currentParticipation(org)) operations.push("respond");
      operations.push("set_governance");
      var mode = (org.governance || {}).mode;
      if (agreements && mode && mode !== "off" && org.status === "open") {
        operations.push("offer");
        if ((org.agreements || []).some(a=>a.status==="pending")) operations.push("sign");
      }
      var open = (org.proposals || []).some(function (p) { return p.status === "open"; });
      var unfinished = (org.proposals || []).some(function (p) { return p.status === "open" || p.status === "approved"; });
      if (mode && mode !== "off" && !unfinished) operations.push("propose_rule");
      if (open && mode === "member_vote") operations.push("cast_vote");
      if (open && mode === "leader") operations.push("leader_decide");
    }
    return operations.concat(Object.keys(commandSpecs).filter(type=>institutionAvailable(org,type)));
  }
  if (typeof module !== "undefined" && module.exports) module.exports = {
    buildCommand, renderCommand, renderDetail, operationsFor, renderCharters, rosterCheck, matches, renderPreview
  };
  if (typeof document === "undefined") return;

  var selected = null, selectedOrg = null, canWrite = false, timer = null, refreshing = null, refreshRequested = false;
  var overview = {}, commands = [], pendingKey = null, receiptLimit = 15;
  var exportMeta = null, exporting = false;
  var governanceEnabled = false, participationEnabled = false, agreementsEnabled = false, businessEnabled = false, operationKey = "";
  var el = function (id) { return document.getElementById(id); };
  function status(message, error) { el("orgStatus").textContent = message; el("orgStatus").classList.toggle("is-error", !!error); }
  async function api(url, payload) {
    var response = await fetch(url, payload ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)} : {});
    var body = await response.json();
    if (!response.ok) throw new Error(body.error || "读取失败（" + response.status + "）");
    return body;
  }
  function updateDownload() {
    el("orgDownload").disabled = exporting || !exportMeta;
    el("orgDownload").textContent = exporting ? "正在读取指标……" : exportMeta ? "下载 Day " + exportMeta.day + " 指标 JSON" : "下载完成日指标 JSON";
  }
  async function downloadMetrics() {
    if (exporting || !exportMeta) return;
    var requested = exportMeta;
    exporting = true;
    updateDownload();
    try {
      var data = await api("/api/organizations/exports/metrics?generation_id=" + encodeURIComponent(requested.generation_id) + "&day=" + requested.day);
      if (data.generation_id !== requested.generation_id || data.day !== requested.day || typeof data.content !== "string" || typeof data.filename !== "string") throw new Error("指标文件与请求的世代或完成日不一致");
      var url = URL.createObjectURL(new Blob([data.content], {type: "application/json"}));
      var link = document.createElement("a");
      try {
        link.href = gwURL(url);
        link.download = data.filename;
        document.body.appendChild(link);
        link.click();
      } finally {
        link.remove();
        URL.revokeObjectURL(url);
      }
      status("已下载 Day " + data.day + " 的本世代累计指标。可与另一个世界同一完成日的文件进行离线规则对照。");
    } catch (error) { status(error.message, true); }
    finally { exporting = false; updateDownload(); }
  }
  function ruleOptions(kind) {
    return (kind === "company" ? ["lottery", "skill_first"] : ["equal_split", "need_first"]).map(function (r) { return '<option value="' + r + '">' + RULES[r] + "</option>"; }).join("");
  }
  function updateTemplate() {
    var kind = el("orgKind").value;
    el("orgRuleLabel").textContent = kind === "company" ? "招聘规则" : "资助规则";
    el("orgName").placeholder = kind === "company" ? "例如：河畔超市" : "例如：河畔互助会";
    el("orgCreateRule").innerHTML = gwHTML(ruleOptions(kind));
    el("orgFunding").value = kind === "company" ? "firms" : "government";
    el("orgCapField").hidden = kind === "company";
    el("orgEligibility").hidden = kind === "company";
    if (el("orgCreateForm").elements) el("orgCreateForm").elements.min_age.disabled = kind === "company";
  }
  function field(name, label, extra) { return '<label class="field"><span>' + label + '</span><input name="' + name + '" ' + (extra || "") + ' /></label>'; }
  function offerInputs() {
    var op = el("orgOperation").value, text = "";
    if (op === "share") text = field("target_id","收款组织代号","required") + field("amount","共享金额（元）","required");
    if (op === "merge") text = field("target_id","并入的组织代号","required") + "<p>双方全体成员签署后，原组织的成员和余额转入对方。</p>";
    if (op === "split") text = field("target_id","分会新代号","required") + field("name","分会名称","required") + "<p>由普通成员发起。负责人同意且至少两名普通成员签署后，按转出人数比例划款。</p>";
    if (op === "recruit") text = field("invitee_id","受邀居民编号",'type="number" min="1" required');
    if (op === "dissolve") text = "<p>全员签署后解散，余额退回原拨款部门。</p>";
    el("orgTerms").innerHTML = gwHTML(text);
    globalThis.OrgResidents?.attach(el("orgTerms"));
  }
  function commandInputs() {
    var type = el("orgCommandType").value, html = "";
    var resident = field("agent_id", "居民 ID", 'type="number" min="1" step="1" required');
    var reason = field("reason", "原因", 'type="text"');
    if (Object.hasOwn(commandSpecs,type)) html = institutionInputs(type,selectedOrg);
    else if (["produce","invest","set_price","buy"].includes(type)) {
      html = resident + '<p>' + (type==="buy" ? "买方活期将按报价扣款，价格或库存变化可能使订单失效。" : "仅企业负责人可执行。") + '</p>';
      if (type !== "set_price") html += field("quantity", type==="invest"?"新增日产能（件）":"数量（件）",'type="number" min="1" step="1" value="1" required');
      if (type==="buy" || type==="set_price") html += field("price","单价（元）",'inputmode="decimal" value="' +
          (selectedOrg.business.price_cents / 100).toFixed(2) + '" required' + (type==="buy"?" readonly":""));
    } else if (type === "offer") {
      var ops = selectedOrg.kind==="company" ? ["share"] : Object.keys(OFFERS);
      html = resident + '<label class="field"><span>协议类型</span><select name="operation" id="orgOperation" required>' +
        '<option value="">请选择协议类型</option>' + ops.map(k=>'<option value="' + k + '">' + OFFERS[k] + '</option>').join("") +
        '</select></label><div class="org-command-inputs" id="orgTerms"></div><p>分立由普通成员发起，其他协议由负责人发起。</p>';
    } else if (type === "sign") {
      html = resident + '<label class="field"><span>协议</span><select name="agreement" required><option value="">请选择协议</option>' +
        selectedOrg.agreements.filter(a=>a.status==="pending").map(a=>'<option value="' + esc(a.organization_id+":"+a.agreement_id) +
          '">' + esc(OFFERS[a.operation]+" · "+a.agreement_id) + '</option>').join("") +
        '</select></label><label class="field"><span>回应</span><select name="choice" required><option value="">请选择回应</option><option value="accept">签署</option><option value="decline">拒绝</option></select></label>';
    } else if (type === "respond") {
      var row = currentParticipation(selectedOrg);
      var choices = Object.keys(RESPONSES).filter(k => k !== "petition" || row.petition_status === "collecting");
      html = resident + '<input type="hidden" name="rule_version" value="' + esc(row.rule_version) +
        '" /><label class="field"><span>回应规则 v' + esc(row.rule_version) + '</span><select name="choice" required>' +
        '<option value="">请选择</option>' + choices.map(k=>'<option value="' + k + '">' + RESPONSES[k] + '</option>').join("") +
        '</select></label>' + reason + '<p class="org-note">负责人退出前须先交接。员工退出会解除雇佣，已有欠薪保留。联署达到门槛后仍需重新决策。</p>';
    } else if (type === "set_governance") {
      var policy = selectedOrg.governance || {mode:"member_vote",threshold:"quorum_majority",voting_days:1};
      html = '<label class="field"><span>治理方式</span><select name="mode">' + Object.keys(MODES).map(function (m) { return '<option value="' + m + '"' + (m === policy.mode ? ' selected' : '') + '>' + MODES[m] + '</option>'; }).join("") + '</select></label><label class="field"><span>成员表决门槛</span><select name="threshold">' + Object.keys(THRESHOLDS).map(function (t) { return '<option value="' + t + '"' + (t === policy.threshold ? ' selected' : '') + '>' + THRESHOLDS[t] + '</option>'; }).join("") + '</select></label>' + field("voting_days","表决天数",'type="number" min="1" max="365" value="' + esc(policy.voting_days) + '" required');
    } else if (type === "propose_rule") html = resident + field("title","提案标题") + '<label class="field"><span>拟议规则</span><select name="rule">' + ruleOptions(selectedOrg.kind) + '</select></label>' + (selectedOrg.kind === "community" ? field("cap","拟议单人上限（元，留空保持当前值）",'inputmode="decimal"') : "") + reason + '<p class="org-note">由研究者代指定成员提交。提案开启时才固定成员名单和规则版本。</p>';
    else if (type === "cast_vote" || type === "leader_decide") html = resident + '<label class="field"><span>开放提案</span><select name="proposal_id">' + (selectedOrg.proposals || []).filter(function (p) { return p.status === "open"; }).map(function (p) { return '<option value="' + esc(p.proposal_id) + '">' + esc(p.title || p.proposal_id) + '</option>'; }).join("") + '</select></label><label class="field"><span>选择</span><select name="choice"><option value="yes">赞成</option><option value="no">反对</option>' + (type === "cast_vote" ? '<option value="abstain">弃权</option>' : "") + '</select></label>' + reason + '<p class="org-note">由研究者代理提交；运行时检查固定资格。首次有效选择不可改。</p>';
    else if (type === "fund") html = field("amount", "拨款金额（元）", 'inputmode="decimal" required') + '<label class="field"><span>资金来源</span><select name="source"><option value="government">政府部门池</option><option value="firms">企业部门池</option></select></label>';
    else if (type === "handover" || type === "remove_member") {
      const handover = type === "handover";
      html = '<label class="field"><span>' + (handover ? '新负责人' : '退出成员') +
        '</span><select required name="' + (handover ? 'leader_id' : 'agent_id') + '"><option value="">请选择在册成员</option>' +
        selectedOrg.members.filter(m => m.left_day == null && m.agent_id !== selectedOrg.leader_id)
          .map(m => '<option value="' + esc(m.agent_id) + '">' + esc(residentLabel(m.agent_id)) + '</option>').join("") +
        '</select></label>' + (handover ? "" : reason);
    }
    else if (type === "update_profile") html = field("name", "组织名称", 'required value="' + esc(selectedOrg.name) + '"') + '<label class="field"><span>组织目标</span><textarea name="goal" rows="2">' + esc(selectedOrg.goal || "") + '</textarea></label>';
    else if (type === "publish_job") html = field("occupation", "职业", "required") + field("job_id", "岗位 ID（可留空）") + field("vacancies", "岗位人数", 'type="number" min="1" value="1" required') + field("monthly_salary", "月薪（元）", 'inputmode="decimal" required') + field("min_income_skill", "最低 income_skill", 'type="number" min="0" step="0.01" value="0" required') + field("location", "工作地点");
    else if (type === "set_rule") {
      const params = selectedOrg.rule_params || {};
      html = '<label class="field"><span>新决策规则</span><select name="rule">' + ruleOptions(selectedOrg.kind) + '</select></label>';
      if (selectedOrg.kind === "community") {
        const cap = params.max_award_cents == null ? "" : (params.max_award_cents / 100).toFixed(2);
        html += field("cap", "单人资助上限（元）", 'inputmode="decimal" placeholder="留空不设上限" value="' + cap + '"') +
          field("min_age", "最低年龄（岁）", 'type="number" min="0" max="150" required value="' + esc(params.min_age ?? 18) + '"') +
          '<label class="field"><span>资助范围</span><select name="members_only"><option value="true">仅限成员</option>' +
          '<option value="false"' + (params.members_only === false ? ' selected' : '') + '>所有居民</option></select></label>';
      }
    }
    else if (type === "close") html = reason + '<p class="org-error">关闭后不能重新开放，新的申请与招聘将停止，已有工资义务仍需履行。</p>';
    else if (type === "apply_job") html = resident + '<label class="field"><span>应聘岗位</span><select name="job_id" required><option value="">请选择空缺岗位</option>' +
      openJobs(selectedOrg).map(j => '<option value="' + esc(j.job_id) + '">' + esc(j.occupation + " · " + j.job_id + " · 余 " +
        (j.vacancies - (j.occupied || 0)) + " 人") + '</option>').join("") + '</select></label>' + reason;
    else html = resident + (type === "apply_aid" ? field("amount", "申请金额（元）", 'inputmode="decimal" required') : "") + reason;
    el("orgCommandInputs").innerHTML = gwHTML(html);
    const inputs = el("orgCommandForm").elements;
    if (type === "fund" && inputs?.source) inputs.source.value = selectedOrg.funding_source || "government";
    if (type === "set_rule" && inputs?.rule && selectedOrg.rule) inputs.rule.value = selectedOrg.rule;
    globalThis.OrgResidents?.attach(el("orgCommandInputs"));
    if (type === "offer") el("orgOperation").addEventListener("change",offerInputs);
  }
  async function loadDetail() {
    if (!selected) return;
    var requested = selected;
    var base = "/api/organizations/" + encodeURIComponent(requested);
    var results = await Promise.all([api(base), api(base + "/history")]);
    if (requested !== selected) return;
    var operations = operationsFor(results[0], governanceEnabled, participationEnabled, agreementsEnabled,businessEnabled);
    var openProposalIds = (results[0].proposals || []).filter(function (p) { return p.status === "open"; }).map(function (p) { return p.proposal_id; });
    var nextOperationKey = requested + ":" + operations.join(",") + ":" + openProposalIds.join(",") + ":" + (results[0].governance_version || "");
    var participation = currentParticipation(results[0]);
    nextOperationKey += ":" + (results[0].agreements || []).filter(a=>a.status==="pending").map(a=>a.agreement_id).join(",");
    if (participation) nextOperationKey += ":" + participation.rule_version + ":" + participation.petition_status;
    if (results[0].business) nextOperationKey += ":" + results[0].business.price_cents;
    if (Object.keys(commandSpecs).length) nextOperationKey += ":" + commandDay;
    nextOperationKey += JSON.stringify([results[0].generation_id, results[0].rule_version, results[0].leader_id,
      (results[0].members || []).filter(m => m.left_day == null).map(m => m.agent_id),
      openJobs(results[0]).map(j => [j.job_id, j.occupied])]);
    var rebuildForm = operationKey !== nextOperationKey;
    operationKey = nextOperationKey;
    selectedOrg = results[0];
    paint(el("orgDetail"), renderDetail(selectedOrg));
    const quick = ["fund", "add_member", "publish_job", "apply_job", "apply_aid", "cast_vote", "sign"];
    const buttons = quick.filter(key => operations.includes(key)).map(key =>
      '<button type="button" class="button" data-shortcut="' + key + '">' + TYPES[key] + '</button>');
    if (operations.length) buttons.push('<button type="button" class="org-link" data-shortcut="">全部操作 ↓</button>');
    paint(el("orgShortcuts"), canWrite ? buttons.join("") : "");
    globalThis.OrgBudget?.render(el("orgBudget"), selectedOrg, {
      canWrite, governanceEnabled, commands,
      budgetEnabled: overview.institution_commands ? !!commandSpecs.project : undefined,
      async submit(payload) {
        if (!canWrite || !selectedOrg || selected !== payload.organization_id || selectedOrg.organization_id !== selected) {
          throw new Error("组织已切换，请重新选择。");
        }
        const command = await api("/api/organizations/commands", payload);
        await refresh();
        return command;
      }
    });
    el("orgDetailPanel").hidden = false;
    el("orgHistoryPanel").hidden = false;
    paint(el("orgHistory"), results[1].history.length ? results[1].history.map(renderEvent).join("") : empty("尚无已执行的决策或交易"));
    el("orgOperations").hidden = !operations.length || !canWrite;
    el("orgCommandFields").disabled = !canWrite;
    if (rebuildForm) {
      var current = el("orgCommandType").value;
      el("orgCommandType").innerHTML = gwHTML(operations.map(function (type) { return '<option value="' + type + '">' + TYPES[type] + "</option>"; }).join(""));
      if (operations.indexOf(current) >= 0) el("orgCommandType").value = current;
      if (operations.length) commandInputs();
    }
  }
  function renderEvent(row) {
    const labels = {command:"管理申请", membership:"成员变动", decision:"申请决策", transaction:"资金往来",
      employment_ended:"雇佣结束", receipt_reconciled:"账目核对", term:"负责人任期", budgets:"预算进度", projects:"预算项目"};
    const type = row.type || row.kind || row.event;
    const items = [row.day == null ? momentText(row.created_at) : "Day " + row.day,
      TYPES[row.command_type] || TYPES[type] || labels[type] || type || "记录"];
    if (row.agent_id != null) items.push(residentLabel(row.agent_id));
    if (row.status) items.push(STATUSES[row.status] || row.status);
    if (row.paid_cents != null) items.push("实付 " + money(row.paid_cents));
    if (row.reason) items.push(reasonText(row.reason));
    return '<details><summary>' + esc(items.filter(Boolean).join(" · ")) + '</summary><pre>' +
      esc(JSON.stringify(row, null, 2)) + '</pre></details>';
  }
  function clearSelection() {
    selectedOrg = null;
    operationKey = "";
    el("orgCommandFields").disabled = true;
    el("orgFeedback").textContent = "";
    el("orgCommandType").value = "";
    el("orgDetailPanel").hidden = el("orgHistoryPanel").hidden = el("orgOperations").hidden = true;
    globalThis.OrgBudget?.render(el("orgBudget"), null, {});
  }
  function reconcileSelection() {
    let pending = pendingSelection();
    if (!pending && pendingKey != null) {
      const previous = commands.find((c, i) => (c.command_id || String(i)) === pendingKey);
      selected = previous?.status === "applied" ? previous.organization_id : null;
      pendingKey = null;
    }
    if (!pending && !overview.organizations.some(org => org.organization_id === selected)) {
      const first = overview.organizations.find(org => org.status === "open") || overview.organizations[0];
      selected = first?.organization_id || null;
      if (!selected) {
        const index = commands.findIndex(c => c.status === "pending" && c.type === "create");
        if (index >= 0) {
          pending = commands[index];
          pendingKey = pending.command_id || String(index);
        }
      }
    }
    if (!selected || selectedOrg?.organization_id !== selected) clearSelection();
    el("orgPreview").hidden = !!selected;
    if (!selected) paint(el("orgPreview"), pending ? renderPreview(pending, overview, commands) :
      '<h2>从第一家组织开始</h2><p class="org-purpose">社区可用共同预算资助居民，企业可发布岗位并向员工支付工资。</p>' +
      (canWrite ? '<button type="button" class="button primary" data-new="community">创建社区组织</button> <button type="button" class="button" data-new="company">创建企业</button>' : ""));
    renderDirectory();
    renderReceipts();
  }
  // Older dashboard processes serve updated static pages before their Python API reloads.
  // Read the settings once on entry or manual refresh, never on every queue poll.
  let legacyLaunchIssue;
  async function launchIssue(info, force) {
    let message = info.launch_issue;
    if (message == null && info.execution === "next_day_boundary" && info.enabled && info.can_write) {
      if (force || legacyLaunchIssue == null) {
        const {tree} = await api("/api/settings/overview").catch(() => ({}));
        legacyLaunchIssue = tree?.economy?.enabled === false ? "请开启经济系统。" :
          tree?.long_run?.unit && tree.long_run.unit !== "day" ? "请使用按日或逐步仿真。" :
          tree?.distributed?.enabled || tree?.cluster?.enabled ? "distributed worlds" : "";
      }
      message = legacyLaunchIssue;
    }
    if (message?.includes("distributed worlds")) return "组织仅支持单机仿真。请在「持久组织」中关闭分布式中继，并使用未分配节点的世界。";
    if (message?.includes("economy.enabled")) return "请开启经济系统。";
    if (message?.includes("long_run.unit")) return "请使用按日或逐步仿真。";
    return message || "";
  }
  async function refresh(forceRoster = false) {
    if (el("orgCommunity").hidden) return;
    if (refreshing) { refreshRequested = true; return refreshing; }
    // Callers may edit the freshly rendered form once their refresh resolves.
    refreshing = (async () => {
      do {
        refreshRequested = false;
        await refreshOnce(forceRoster);
        forceRoster = true;
      } while (refreshRequested && !el("orgCommunity").hidden);
    })();
    try { await refreshing; } finally { refreshing = null; }
  }
  async function refreshOnce(forceRoster) {
    try {
      var results = await Promise.all([api("/api/organizations"), api("/api/organizations/commands"),
        globalThis.OrgResidents?.load(forceRoster)]);
      // Settlement can land between the two reads. Keep the newly created organization selected.
      const settled = pendingKey && results[1].commands.find(c => c.command_id === pendingKey && c.status === "applied");
      if (settled && !results[0].organizations.some(o => o.organization_id === settled.organization_id)) {
        results[0] = await api("/api/organizations");
      }
      results[0].launch_issue = await launchIssue(results[0], forceRoster);
      overview = results[0];
      commands = results[1].commands;
      governanceEnabled = !!overview.governance_enabled;
      participationEnabled = !!overview.participation_enabled;
      agreementsEnabled = !!overview.agreements_enabled;
      businessEnabled = !!overview.business_enabled;
      commandSpecs = overview.institution_commands || {};
      cities = overview.cities || [];
      reports = overview.reports || [];
      commandDay = overview.command_day || 0;
      var meta = overview.meta || {};
      exportMeta = typeof meta.generation_id === "string" && Number.isSafeInteger(meta.last_processed_day) && meta.last_processed_day > 0 ? {generation_id:meta.generation_id, day:meta.last_processed_day} : null;
      updateDownload();
      canWrite = overview.can_write;
      updateCharters(overview);
      el("orgNew").hidden = el("orgNew").disabled = !canWrite;
      el("orgCreateFields").disabled = !canWrite;
      el("orgCommandFields").disabled = !canWrite || !selectedOrg || selectedOrg.organization_id !== selected;
      reconcileSelection();
      var hasPending = commands.some(function (c) { return c.status === "pending"; });
      el("orgSettingsLink").hidden = (overview.enabled && !overview.launch_issue) || !canWrite;
      el("orgRunLink").hidden = !!overview.launch_issue || !overview.enabled || !hasPending || !canWrite;
      var guidance = overview.enabled
        ? "社区与企业已启用" + (exportMeta ? " · 已完成 Day " + exportMeta.day : "") + " · 申请在模拟日开始时处理"
        : "社区与企业尚未启用。请在配置中开启「持久组织」和经济系统，保存后运行仿真。";
      status(guidance + (canWrite ? "" : " · 当前世界只读，管理操作由世界拥有者或管理员办理。"));
      if (overview.launch_issue) status(overview.launch_issue + (canWrite ? "" : " 当前世界只读。"), true);
      if (overview.meta && overview.meta.recovery_required) status("组织状态需要核对恢复：新的组织支付已停止。请查看运行错误与持久记录。", true);
      if (selected) await loadDetail();
      clearTimeout(timer);
      if (hasPending && !el("orgCommunity").hidden && !globalThis.frameElement?.hidden) timer = setTimeout(refresh, 5000);
    } catch (error) {
      exportMeta = null;
      updateDownload();
      status(error.message, true);
      clearTimeout(timer);
      if (!globalThis.frameElement?.hidden && commands.some(c => c.status === "pending")) timer = setTimeout(refresh, 5000);
    }
  }
  function values(form) { var result = {}; new FormData(form).forEach(function (value, key) { result[key] = value; }); return result; }
  async function submit(event, create, charterType) {
    event.preventDefault();
    if (!canWrite || (!create && !charterType && (!selectedOrg || selectedOrg.organization_id !== selected))) return;
    var button = event.target.querySelector('button[type="submit"]');
    var release = (typeof setButtonBusy === "function")
      ? setButtonBusy(button, "organizations.submitting", "提交中…")
      : (function () { button.disabled = true; return function () { button.disabled = !canWrite; }; })();
    try {
      var fields = values(event.target);
      const type = charterType || (create ? "create" : fields.type);
      const payload = buildCommand(type, fields, charterType ? fields.organization_id : selected);
      if (create || type === "found") {
        const id = payload.organization_id;
        if (id === "commands" || overview.organizations.some(org => org.organization_id === id) ||
            (overview.charters || []).some(c => c.organization_id === id) ||
            commands.some(c => ["create","found"].includes(c.type) && c.status === "pending" && c.organization_id === id)) {
          throw new Error("该组织代号已使用或正在排队，请更换代号。");
        }
      }
      const command = await api("/api/organizations/commands", payload);
      if (create) {
        el("orgCreateDialog").close();
        event.target.reset();
        updateTemplate();
        globalThis.OrgResidents?.sync(event.target);
        selected = null;
        pendingKey = command.command_id;
        clearSelection();
        el("orgSearch").value = el("orgFilter").value = el("orgReceiptFilter").value = "";
      }
      await refresh();
      if (command.status === "pending") {
        const msg = (create ? "已收到「" + fields.name + "」的创建申请。" : "已收到管理申请。") +
          (overview.launch_issue || (el("orgSettingsLink").hidden ? "请在下一个模拟日开始后查看处理结果。" : "请在配置中开启「持久组织」和经济系统，保存后运行仿真。"));
        status(msg);
        if (!create) el("orgFeedback").textContent = msg;
      }
    } catch (error) {
      if (create) el("orgCreateError").textContent = error.message;
      else {
        status(error.message, true);
        el("orgFeedback").textContent = error.message;
      }
    } finally { release(); }
  }
  function reviewCreation() {
    const fields = values(el("orgCreateForm"));
    const check = rosterCheck({
      leader_id:Number(fields.leader_id),
      member_ids:(fields.member_ids || "").split(/[,，\s]+/).map(Number)
    }, globalThis.OrgResidents?.roster());
    const review = el("orgCreateReview");
    review.classList.toggle("is-warning", check.warning);
    review.textContent = (check.ids.length ? "共 " + check.ids.length + " 位成员 · " + check.title + "。" : "") +
      "提交后将在模拟日开始时处理，届时所有成员都须参与仿真。";
    el("orgCreateError").textContent = "";
  }
  function openCreate(kind, payload) {
    if (!canWrite) return;
    const form = el("orgCreateForm");
    if (kind) {
      el("orgKind").value = kind;
      updateTemplate();
    }
    if (payload) {
      const params = payload.rule_params || {};
      const fields = {
        name:payload.name, organization_id:payload.organization_id, goal:payload.goal ?? "",
        leader_id:payload.leader_id, member_ids:(payload.member_ids || []).filter(n => n !== payload.leader_id).join(", "),
        initial_balance:((payload.initial_balance_cents ?? 0) / 100).toFixed(2),
        funding_source:payload.funding_source, rule:payload.rule,
        cap:params.max_award_cents == null ? "" : (params.max_award_cents / 100).toFixed(2),
        members_only:params.members_only ?? true, min_age:params.min_age ?? 18,
        decision_interval:payload.decision_interval ?? 1, seed:payload.seed ?? 42
      };
      for (const [key, value] of Object.entries(fields)) if (value != null) form.elements[key].value = String(value);
      globalThis.OrgResidents?.sync(form);
    }
    reviewCreation();
    el("orgCreateDialog").showModal();
    el("orgName").focus();
  }
  el("orgNew").addEventListener("click", () => openCreate());
  el("orgDismiss").addEventListener("click", () => el("orgCreateDialog").close());
  el("orgCreateForm").addEventListener("input", reviewCreation);
  el("orgCreateForm").addEventListener("invalid", e => {
    if (el("orgAdvanced").contains(e.target)) el("orgAdvanced").open = true;
  }, true);
  el("orgCommands").addEventListener("click", event => {
    const retry = event.target.closest("[data-retry]");
    if (!retry) return;
    const payload = commands[Number(retry.dataset.retry)]?.payload;
    if (payload) openCreate(payload.kind, payload);
  });
  el("orgPreview").addEventListener("click", event => {
    if (event.target.dataset.new) return openCreate(event.target.dataset.new);
    const all = event.target.id === "orgAllToRun";
    if ((!all && event.target.id !== "orgToRun") || !canWrite || !overview.enabled) return;
    const payload = pendingSelection()?.payload;
    const roster = globalThis.OrgResidents?.roster();
    if (!payload || !roster?.scope) return;
    const {ids, unknown, count} = all ? pendingRoster(commands, roster) : rosterCheck(payload, roster);
    if (!ids.length || unknown.length) return;
    try {
      sessionStorage.setItem("gaworld.organizationRoster", JSON.stringify({
        ids, scope:roster.scope, name:all ? count + " 家待创建组织" : payload.name, createdAt:Date.now()
      }));
      window.top.location.href = gwURL("/console#dashboard");
    } catch {
      status("无法带入名单，请在运行面板手动加入居民 " + ids.join(", ") + "。", true);
    }
  });
  el("orgDetail").addEventListener("click", event => {
    const button = event.target.closest("[data-shortcut]");
    if (!button || !canWrite || !selectedOrg) return;
    const picker = el("orgCommandType");
    if (button.dataset.shortcut && button.dataset.shortcut !== picker.value) {
      picker.value = button.dataset.shortcut;
      commandInputs();
    }
    el("orgOperations").scrollIntoView({block:"center"});
    picker.focus({preventScroll:true});
  });
  el("orgList").addEventListener("click", function (event) {
    const button = event.target.closest("[data-org-id], [data-pending]");
    if (!button) return;
    event.preventDefault?.();
    selected = button.dataset.orgId || null;
    pendingKey = button.dataset.pending ?? null;
    if (selectedOrg?.organization_id !== selected) clearSelection();
    reconcileSelection();
    if (selected) refresh();
    if (globalThis.matchMedia?.("(max-width: 760px)").matches) el("orgMain").scrollIntoView({block:"start"});
  });
  el("orgSearch").addEventListener("input", renderDirectory);
  el("orgFilter").addEventListener("change", renderDirectory);
  el("orgReceiptFilter").addEventListener("change", () => { receiptLimit = 15; renderReceipts(); });
  el("orgMore").addEventListener("click", () => { receiptLimit += 15; renderReceipts(); });
  el("orgRefresh").addEventListener("click", function () {
    if (typeof setButtonBusy === "function") {
      var release = setButtonBusy(el("orgRefresh"), "organizations.refresh", "刷新中…");
      return Promise.resolve(refresh(true)).then(release, release);
    }
    return refresh(true);
  });
  el("orgDownload").addEventListener("click", function () {
    if (typeof setButtonBusy === "function") {
      var release = setButtonBusy(el("orgDownload"), "organizations.downloading", "下载中…");
      return Promise.resolve(downloadMetrics()).then(release, release);
    }
    return downloadMetrics();
  });
  el("orgKind").addEventListener("change", updateTemplate);
  el("orgCommandType").addEventListener("change", () => {
    el("orgFeedback").textContent = "";
    commandInputs();
  });
  el("orgCreateForm").addEventListener("submit", function (event) { submit(event, true); });
  el("orgFoundForm").addEventListener("submit", function (event) { submit(event, false, "found"); });
  el("orgCharterForm").addEventListener("submit", function (event) { submit(event, false, "charter"); });
  el("orgCommandForm").addEventListener("submit", function (event) { submit(event, false); });
  globalThis.OrgResidents?.attach(document);
  el("orgCommunity").addEventListener("activate", () => refresh(true));
  if (globalThis.frameElement) {
    new MutationObserver(() => {
      if (globalThis.frameElement.hidden) clearTimeout(timer);
      else refresh(true);
    }).observe(globalThis.frameElement, {attributeFilter:["hidden"]});
  }
  updateTemplate();
  updateDownload();
  if (!globalThis.location || !["university", "tv"].includes(new URLSearchParams(location.search).get("tab"))) refresh();
}());
