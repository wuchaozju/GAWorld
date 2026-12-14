/* Player decisions use the public snapshot at the beginning of the round. */
window.GAWorldGameRound = function ({t, tf, esc, roleName, $}) {

  const intents = {
    maintain: "维持立场", propose: "提出方案", accept: "接受此版本", reject: "拒绝此版本",
    ask: "提问", respond: "回应", defer: "请求延期", shelve: "请求搁置", withdraw: "退出"
  };
  function intentLabel(intent) {
    return t("sg_intent_" + intent, intents[intent] || intent);
  }

  function names(session, ids) {
    return ids.map(id => roleName(session, id)).join(" · ") || "—";
  }

  function matrix(game) {
    if (!game.payoff_matrix) return "";
    const {options, cells} = game.payoff_matrix;
    const [a, b] = game.roles.map(r => r.name);
    return '<figure class="sg-matrix"><figcaption><b>' + esc(t("sg_classics_matrix", "每轮收益表")) +
      "</b><p>" + esc(tf("sg_classics_axes", "行是{a}的选择，列是{b}的选择。每格按{a}、{b}的顺序显示收益。", {a, b})) +
      "</p></figcaption><table><thead><tr><th>" + esc(a) + " ↓ / " + esc(b) + " →</th>" +
      options.map(option => '<th scope="col">' + esc(option) + "</th>").join("") +
      "</tr></thead><tbody>" + cells.map((row, i) =>
        '<tr><th scope="row">' + esc(options[i]) + "</th>" +
        row.map(pair => "<td>" + esc(pair.join(", ")) + "</td>").join("") + "</tr>"
      ).join("") + "</tbody></table></figure>";
  }

  function payoffs(session, values, label) {
    return '<div class="sg-payoffs"><b>' + esc(label) + "</b>" + session.roles.map(r =>
      "<span>" + esc(r.name) + " <strong>" + esc(values[r.id]) + "</strong></span>"
    ).join("") + "</div>";
  }

  function classicDebrief(session) {
    const {summary, questions} = session.debrief;
    return '<div class="sg-debrief"><h4>' + esc(t("sg_classics_summary", "对局复盘")) + '</h4>' +
      payoffs(session, session.indicators, t("sg_classics_total", "累计收益")) +
      '<p class="rw-summary">' + esc(summary) + "</p>" +
      (questions?.length ? "<h4>" + esc(t("sg_debrief_q", "复盘问题")) + '</h4><ol class="rw-list">' +
        questions.map(q => "<li>" + esc(q) + "</li>").join("") + "</ol>" : "") + "</div>";
  }

  function board(session) {
    if (session.game_type !== "negotiation") return "";
    const required = session.negotiation.required_roles;
    const proposals = Object.values(session.proposals);
    const issues = session.negotiation.issues;
    return '<div class="sg-board"><p class="rw-hint">' +
      esc(t("sg_required", "必需签署方")) + " · " + esc(names(session, required)) +
      (issues.length ? "<br>" + esc(t("sg_issue", "议题")) + " · " + esc(issues.join(" / ")) : "") +
      "</p>" + proposals.map(p => {
        const pending = required.filter(id => !p.accepted_by.includes(id) && !p.rejected_by.includes(id));
        return '<article class="sg-proposal"><b>' + esc(p.issue) + " · " + esc(p.id) + " v" + esc(p.version) +
          "</b>　" + esc(roleName(session, p.author)) + "<p>" + esc(p.terms) + "</p>" +
          [[t("sg_signed", "已明确接受"), p.accepted_by], [t("sg_rejected", "已拒绝"), p.rejected_by],
            [t("sg_pending", "待表态"), pending]].map(([label, ids]) =>
            '<div class="sg-signatures"><span>' + esc(label) + "</span>" + esc(names(session, ids)) + "</div>"
          ).join("") + "</article>";
      }).join("") +
      (session.status === "acting" ? '<p class="rw-hint">' +
        esc(t("sg_consent", "每个议题都需要必需签署方明确接受同一版本。提案人也要在后续轮次选择接受，改动条款会清除旧签署。")) +
        "</p>" : "") + "</div>";
  }

  function publicFacts(session) {
    return Object.values(session.disclosed_facts || {}).map(f =>
      '<p class="sg-fact"><b>' + esc(tf("sg_disclosed", "第 {n} 轮公开", {n: f.round + 1})) +
      " · " + esc(roleName(session, f.role_id)) + "</b>　" + esc(f.text) + "</p>"
    ).join("");
  }

  function privateFacts(role) {
    if (!role.private_facts?.length) return "";
    return '<ul class="rw-list">' + role.private_facts.map(f =>
      "<li><b>" + esc(f.disclosable ? t("sg_shareable", "可选择公开") : t("sg_secret", "请保密")) +
      "</b> · " + esc(f.text) + "</li>"
    ).join("") + "</ul>";
  }

  function select(id, label, entries) {
    return '<label class="rw-field"><span>' + esc(label) + '</span><select id="' + id + '">' +
      entries.map(([value, text]) => '<option value="' + esc(value) + '">' + esc(text) + "</option>").join("") +
      "</select></label>";
  }

  function fields(session) {
    if (session.schema_version !== 2) return "";
    const rid = session.me.role_id;
    const role = session.roles.find(r => r.id === rid);
    const facts = (role.private_facts || []).filter(f => f.disclosable &&
      !Object.hasOwn(session.disclosed_facts || {}, rid + ":" + f.id));
    let controls = "";
    let details = "";
    if (session.game_type === "negotiation") {
      const proposals = Object.values(session.proposals);
      const mine = proposals.filter(p => p.author === rid);
      const choices = Object.keys(intents).filter(i => {
        if (i === "withdraw") return session.negotiation.withdrawal_roles.includes(rid);
        return proposals.length || !["accept", "reject"].includes(i);
      });
      controls = select("sgIntent", t("sg_intent", "本轮决定"), choices.map(i => [i, intentLabel(i)]));
      const issues = session.negotiation.issues;
      const option = p => [p.id, p.id + " v" + p.version + " · " + roleName(session, p.author) + " · " + p.issue];
      details = '<div id="sgRespond" hidden>' +
        select("sgResponse", t("sg_response", "选择提案及版本"),
          [["", t("sg_choose", "请选择")], ...proposals.map(option)]) +
        '<p id="sgReview" class="sg-terms"></p></div><div id="sgPropose" hidden>' +
        (mine.length ? select("sgRevision", t("sg_revision", "新建或修改"),
          [["", t("sg_new_proposal", "新提案（自动编号）")], ...mine.map(option)]) : "") +
        (issues.length ? select("sgIssue", t("sg_issue", "议题"), issues.map(i => [i, i])) :
          '<label class="rw-field"><span>' + esc(t("sg_issue", "议题")) +
          '</span><input id="sgIssue" maxlength="60" value="main"></label>') +
        '<label class="rw-field"><span>' + esc(t("sg_terms", "提出或修改的具体条款")) +
        '</span><textarea id="sgTerms" rows="3" maxlength="1200"></textarea></label></div>';
    }
    return '<div class="sg-config-grid">' + controls + select("sgTarget", t("sg_target", "回应对象"),
      [["", t("sg_all", "所有角色")], ...session.roles.filter(r => r.id !== rid).map(r => [r.id, r.name])]) +
      "</div>" + details + (facts.length ? '<fieldset class="sg-disclosure"><legend>' +
        esc(t("sg_disclose", "勾选的事实会在本轮结算后向所有人公开")) + "</legend>" +
        facts.map((f, i) => '<label><input type="checkbox" id="sgFact' + i +
          '" name="sgFact" value="' + esc(f.id) + '"> ' + esc(f.text) + "</label>").join("") + "</fieldset>" : "");
  }

  function bind(session) {
    if (!$("sgIntent")) return;
    function sync() {
      const intent = $("sgIntent").value;
      $("sgPropose").hidden = intent !== "propose";
      $("sgRespond").hidden = !["accept", "reject"].includes(intent);
      $("sgReview").textContent = session.proposals[$("sgResponse").value]?.terms || "";
    }
    $("sgIntent").addEventListener("change", sync);
    $("sgResponse").addEventListener("change", sync);
    $("sgRevision")?.addEventListener("change", function () {
      const proposal = session.proposals[this.value];
      $("sgIssue").value = proposal?.issue || session.negotiation.issues[0] || "main";
      $("sgTerms").value = proposal?.terms || "";
    });
    sync();
  }

  function decision(session) {
    if (!$("sgTarget")) return undefined;
    const intent = $("sgIntent")?.value || "maintain";
    const result = {
      intent, target_role_id: $("sgTarget").value,
      disclose_fact_ids: Array.from(document.querySelectorAll("input[name=sgFact]:checked"), el => el.value)
    };
    if (intent === "propose") {
      const terms = $("sgTerms").value.trim();
      if (!terms) throw new Error(t("sg_need_terms", "请填写具体条款"));
      // Every seat can table one new proposal per round. Avoid reusing historical IDs.
      const number = session.seats.findIndex(s => s.role_id === session.me.role_id) + 1;
      const base = "p" + (session.round_index + 1) + "_" + number;
      let id = base;
      for (let n = 2; Object.hasOwn(session.proposals, id); n++) id = base + "_" + n;
      Object.assign(result, {proposal_id: $("sgRevision")?.value || id, issue: $("sgIssue").value.trim(), terms});
    } else if (intent === "accept" || intent === "reject") {
      const p = session.proposals[$("sgResponse").value];
      if (!p) throw new Error(t("sg_need_response", "请选择要回应的提案及版本"));
      Object.assign(result, {proposal_id: p.id, proposal_version: p.version});
    }
    return result;
  }

  function receipt(session, move, record) {
    const d = move.decision;
    if (!d) return "";
    const parts = [];
    if (session.game_type === "negotiation") parts.push(intentLabel(d.intent));
    if (d.target_role_id) parts.push("→ " + roleName(session, d.target_role_id));
    if (d.proposal_id) {
      const version = d.proposal_version || record?.proposals?.[d.proposal_id]?.version;
      parts.push(d.proposal_id + (version ? " v" + version : ""));
    }
    if (d.issue) parts.push(d.issue);
    if (d.terms) parts.push(d.terms);
    return parts.length ? '<div class="sg-receipt">' + esc(parts.join(" · ")) + "</div>" : "";
  }

  function source(method) {
    if (method === "registered_rules") return t("sg_rule_source", "登记规则");
    if (method === "model_estimate") return t("sg_model_source", "模型估计");
    return "";
  }

  return {board, publicFacts, privateFacts, fields, bind, decision, receipt, source,
    names, matrix, payoffs, classicDebrief};
};
