/* Policy results are read-only. The API computes ranks and paired deltas.
   All resident, researcher and model text is inserted as text nodes. */
(function () {
  "use strict";
  const t = key => window.__("policy." + key);
  const r = key => window.__("research.ps_" + key);
  const fmt = (key, params) => window.__f("policy." + key, params);
  const version = key => key + " · " + r("ver_" + key.toLowerCase());
  const number = value => value.toLocaleString(window.getLocale() || "zh-CN", {maximumFractionDigits: 2});
  const pct = value => number(value * 100) + "%";
  const signed = value => (value > 0 ? "+" : "") + number(value);

  function add(parent, tag, text, cls) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    parent.append(el);
    return el;
  }

  function fold(parent, title, open = false) {
    const box = add(parent, "details");
    add(box, "summary", title);
    box.open = open;
    return box;
  }

  function table(parent, headings) {
    const node = add(add(parent, "div", null, "rw-table-scroll"), "table", null, "rw-table");
    const head = node.createTHead().insertRow();
    for (const label of headings) add(head, "th", label).scope = "col";
    const body = node.createTBody();
    return cells => {
      const row = body.insertRow();
      for (const cell of cells) row.insertCell().textContent = cell;
      return row;
    };
  }

  function metrics(parent, run) {
    const row = table(parent, ["version", "n", "support", "oppose", "hurt", "msupport", "wellbeing",
      "finance", "compliance", "score"].map(key => r("col_" + key)));
    for (const {key} of run.policies) {
      const m = run.metrics[key];
      const n = m.n + (m.failed ? " (" + window.__f("research.ps_failed_n", {n: m.failed}) + ")" : "");
      row([version(key), n, ...(m.n ? [pct(m.support_rate), pct(m.oppose_rate), pct(m.hurt_rate),
        m.mean_support, m.mean_wellbeing, m.mean_finance, m.mean_compliance, m.score] : Array(8).fill("—"))]);
    }
  }

  function comparison(parent, run) {
    const c = run.comparison;
    if (!c) {
      add(parent, "p", t("outdated"), "ps-notice rw-warn");
      return;
    }
    const ranked = c.status === "ranked" && run.best;
    const notice = add(parent, "div", null, "ps-notice" + (ranked ? "" : " rw-warn"));
    add(notice, "strong", ranked ? fmt("winner", {version: version(run.best),
      score: c.metrics[run.best].score}) : t(c.status));
    add(notice, "div", fmt("paired", {n: c.n, excluded: c.excluded}));
    if (run.legacy) add(notice, "div", t("legacy"));
    if (run.optimisation_status && run.optimisation_status !== "ok") {
      add(parent, "p", t("opt_" + run.optimisation_status), "rw-warn");
    } else if (!run.verify && run.recommendation?.revised_policy) {
      add(parent, "p", t("unverified"), "rw-warn");
    }
    if (c.n) {
      const scores = add(parent, "div", null, "ps-scores");
      for (const {key} of run.policies) {
        const m = c.metrics[key];
        const delta = c.deltas[key];
        const line = add(scores, "div", null, "ps-score-line");
        add(line, "strong", version(key));
        const bar = add(line, "div", null, "ps-meter");
        const fill = add(bar, "div");
        fill.style.width = Math.min(100, Math.max(0, m.score)) + "%";
        if (key === run.best) line.classList.add("is-best");
        if (c.ineligible.includes(key)) line.classList.add("is-out");
        add(line, "b", number(m.score));
        add(line, "span", c.ineligible.includes(key) ? t("over_cap") :
          delta ? fmt("score_delta", {value: signed(delta.score)}) : t("baseline"));
      }
      const row = table(parent, [r("col_version"), t("support_rate"), t("hurt_rate"),
        r("col_wellbeing"), r("col_finance"), r("col_compliance")]);
      for (const {key} of run.policies) {
        const m = c.metrics[key];
        row([key, pct(m.support_rate), pct(m.hurt_rate), m.mean_wellbeing, m.mean_finance, m.mean_compliance]);
      }
      if (c.ineligible.length) add(parent, "p", t("cap_precision"), "rw-hint");
      if (Object.keys(c.deltas).length) {
        add(parent, "h4", t("changes"));
        for (const [key, d] of Object.entries(c.deltas)) {
          const line = add(parent, "div", null, "ps-delta");
          add(line, "strong", key + " − A");
          add(line, "span", fmt("changed", {up: d.improved, same: d.unchanged, down: d.worsened}));
          add(line, "small", fmt("rate_delta", {support: signed(d.support_rate * 100), hurt: signed(d.hurt_rate * 100)}));
        }
      }
    }
    const weights = ["support", "wellbeing", "finance", "compliance"]
      .map(k => t(k) + " " + pct(run.weights[k])).join(" · ");
    add(parent, "p", weights + " · " + t("cap") + " " +
      (run.max_hurt_rate == null ? t("unlimited") : pct(run.max_hurt_rate)), "rw-hint");
    add(parent, "p", t("rank_rule"), "rw-hint");
  }

  function groups(parent, run) {
    const c = run.comparison;
    if (!c?.n || !c.groups) return;
    const box = fold(parent, r("groups"));
    add(box, "p", t("group_hint"), "rw-hint");
    const row = table(box, [r("col_group"), r("col_n"), ...run.policies.map(p => version(p.key))]);
    const axes = {age_band: "age", gender: "gender", hukou: "hukou"};
    for (const [axis, label] of Object.entries(axes)) {
      for (const [name, info] of Object.entries(c.groups.A[axis])) {
        row([r("axis_" + label) + " · " + name, info.n, ...run.policies.map(({key}) => {
          const m = c.groups[key][axis][name];
          return m.mean_support + " / " + m.mean_wellbeing;
        })]);
      }
    }
    for (const {key} of run.policies) {
      const gap = c.groups[key].widest_gap;
      if (gap?.gap) add(box, "p", window.__f("research.ps_gap_line", {
        version: version(key), axis: r("axis_" + axes[gap.axis]), low: gap.low, high: gap.high, gap: gap.gap,
      }), "rw-hint");
    }
  }

  function voices(parent, run) {
    const box = fold(parent, r("reactions"));
    const filter = add(box, "div", null, "ps-inputs");
    const input = add(filter, "input");
    input.type = "search";
    input.placeholder = t("voice_search");
    input.setAttribute("aria-label", input.placeholder);
    const select = add(filter, "select");
    select.setAttribute("aria-label", t("voice_filter"));
    for (const key of ["all", "opposed", "hurt", "worse", "missing"]) select.add(new Option(t(key), key));
    const count = add(box, "p", "", "rw-hint");
    count.setAttribute("role", "status");
    const list = add(box, "div");
    const answers = run.policies.map(({key}) => new Map(run.reactions[key].map(a => [a.agent_id, a])));
    const entries = run.residents.map(person => {
      const rows = answers.map(byId => byId.get(person.agent_id));
      const name = [person.name || "#" + person.agent_id, person.age, person.gender, person.job].filter(Boolean).join(" · ");
      const card = fold(list, name);
      const valid = rows.filter(a => a?.ok);
      const flags = {
        all: true, opposed: valid.some(a => a.support < 0), hurt: valid.some(a => a.wellbeing < 0),
        worse: rows[0]?.ok && valid.length === rows.length && valid.some(a => a.wellbeing < rows[0].wellbeing),
        missing: valid.length < rows.length,
      };
      rows.forEach((a, i) => {
        const line = add(card, "div", null, "ps-voice");
        add(line, "b", run.policies[i].key, "ps-key");
        const body = add(line, "div");
        if (!a?.ok) {
          add(body, "span", r("no_answer"), "rw-warn");
          return;
        }
        add(body, "strong", ["support", "wellbeing", "finance", "compliance"].map(k => t(k) + " " + a[k]).join(" · "));
        for (const field of ["behavior", "concern", "suggestion"]) {
          if (a[field]) add(body, "div", r("col_" + field) + " · " + a[field]);
        }
      });
      return {card, flags, text: card.textContent.toLowerCase()};
    });
    function update() {
      let n = 0;
      for (const entry of entries) {
        entry.card.hidden = !entry.flags[select.value] || !entry.text.includes(input.value.trim().toLowerCase());
        if (!entry.card.hidden) n++;
      }
      count.textContent = fmt("voice_count", {n, total: entries.length});
    }
    input.addEventListener("input", update);
    select.addEventListener("change", update);
    update();
  }

  function recommendations(parent, run) {
    const rec = run.recommendation || {};
    if (run.goal) {
      add(parent, "h4", t("goal"));
      add(parent, "p", run.goal, "ps-policy-text");
    }
    if (rec.assessment) {
      add(parent, "h4", r("assessment"));
      add(parent, "p", rec.assessment);
    }
    for (const key of ["effects", "risks"]) {
      if (!rec[key]?.length) continue;
      add(parent, "h4", r(key));
      const ul = add(parent, "ul", null, "rw-list");
      for (const item of rec[key]) add(ul, "li", item);
    }
    if (rec.comparison) {
      add(parent, "h4", r("comparison"));
      add(parent, "p", rec.comparison);
    }
    if (rec.modifications?.length) {
      add(parent, "h4", r("modifications"));
      const ol = add(parent, "ol", null, "rw-steps");
      for (const mod of rec.modifications) {
        const li = add(ol, "li", null, "rw-step");
        add(li, "div", mod.change, "rw-step-title");
        for (const key of ["reason", "addresses"]) {
          if (mod[key]) add(li, "p", r(key) + " · " + mod[key], "rw-step-detail");
        }
      }
    }
    if (rec.revised_policy) {
      add(parent, "h4", r("revised"));
      add(parent, "p", rec.revised_policy, "ps-policy-text ps-revision");
    }
    if (rec.expected) {
      add(parent, "h4", r("expected"));
      add(parent, "p", rec.expected);
    }
  }

  window.GAWorldPolicyReport = function (host, run) {
    host.replaceChildren();
    const actions = add(host, "div", null, "rw-actions");
    function action(id, label, cls = "ghost") {
      const button = add(actions, "button", label, "btn tiny " + cls);
      button.type = "button";
      button.id = id;
    }
    action("psBack", "← " + t("back"));
    action("psReuse", t("reuse"));
    if (run.recommendation?.revised_policy) action("psIterate", r("iterate"), "");
    action("psExport", window.__("research.download"));
    action("psDelete", window.__("research.delete"), "ghost danger");
    add(host, "h3", run.title);
    add(host, "p", [run.city_name || run.city || window.__("research.sg_default_world"),
      window.__f("research.ps_sample_meta", {n: run.residents.length, seed: run.seed}),
      run.provider || window.__("research.route_by_config")].join(" · "), "rw-hint");
    comparison(host, run);
    const drafts = fold(host, r("policies"));
    for (const p of run.policies) {
      add(drafts, "h4", version(p.key));
      add(drafts, "p", p.text, "ps-policy-text");
    }
    metrics(fold(host, t("raw_metrics")), run);
    groups(host, run);
    voices(host, run);
    recommendations(host, run);
    add(host, "p", r("disclaimer"), "rw-hint");
  };
})();
