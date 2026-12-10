/* Per-hypothesis actions for saved results. Forms only create unapproved revisions. */
(function () {
  "use strict";

  function element(tag, text, className) {
    var el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (className) el.className = className;
    return el;
  }

  function field(parent, label, input) {
    var wrap = element("label", null, "rw-field");
    wrap.append(element("span", label), input);
    parent.append(wrap);
    return input;
  }

  function select(parent, label, options, selected) {
    var input = element("select");
    options.forEach(function (option) {
      var node = element("option", option.label || option.id);
      node.value = option.id;
      input.append(node);
    });
    if (selected != null) input.value = String(selected);
    return field(parent, label, input);
  }

  function inspect(panel, hypothesis, study, action, t) {
    var protocol = study.protocol || {};
    var rows = hypothesis.effects || [];
    var bySeed = new Map(rows.map(function (row) { return [String(row.seed), row]; }));
    var seeds = new Set(((protocol.validity || {}).seeds || []).map(String).concat(Array.from(bySeed.keys())));
    var conditions = protocol.conditions || [];
    function group(key, label) {
      var id = hypothesis[key];
      var condition = conditions.find(function (c) { return c.id === id; });
      return [label, (condition && condition.label) || id].filter(Boolean).join(" · ");
    }
    if (seeds.size) {
      var table = element("table", null, "rw-table");
      table.append(element("caption", [hypothesis.id, hypothesis.measure_label || hypothesis.measure].filter(Boolean).join(" · ")));
      var header = table.createTHead().insertRow();
      [t("follow_seed"), group("treatment", t("follow_treatment")), group("control", t("follow_control")), t("follow_difference")].forEach(function (name) {
        var th = element("th", name);
        th.scope = "col";
        header.append(th);
      });
      var body = table.createTBody();
      seeds.forEach(function (seed) {
        var row = bySeed.get(seed) || {};
        var tr = body.insertRow();
        var th = element("th", seed);
        th.scope = "row";
        tr.append(th);
        ["treatment_value", "control_value", "effect"].forEach(function (key) {
          var value = row[key];
          tr.insertCell().textContent = value == null || value === "" || !Number.isFinite(Number(value)) ? t("follow_missing") : String(Number(Number(value).toPrecision(5)));
        });
      });
      var scroll = element("div", null, "rw-table-scroll");
      scroll.append(table);
      panel.append(scroll);
    } else {
      panel.append(element("p", t("follow_no_rows")));
    }
    (action.issues || []).forEach(function (issue) {
      panel.append(element("p", [issue.seed, issue.condition, issue.issue, issue.detail].filter(function (v) { return v != null && v !== ""; }).join(" · ")));
    });
    var comparison = (study.evaluation || {}).comparability || {};
    if (comparison.mixed_runtime) (comparison.runtime_identities || []).forEach(function (identity) {
      panel.append(element("p", identity.join(" · ")));
    });
    if (comparison.mixed) {
      Object.entries(comparison.epochs || {}).forEach(function (pair) {
        panel.append(element("p", t("follow_seed") + " " + pair[0] + " · " + t("follow_epoch") + " " + (pair[1] == null ? t("follow_missing") : pair[1])));
      });
    }
  }

  function designFields(form, protocol, h, t) {
    var statement = element("textarea");
    statement.rows = 2;
    statement.required = true;
    statement.value = h.statement || "";
    var fields = {statement: field(form, t("follow_statement"), statement)};
    var grid = element("div", null, "rw-follow-fields");
    form.append(grid);
    fields.treatment = select(grid, t("follow_treatment"), protocol.conditions || [], h.treatment);
    fields.control = select(grid, t("follow_control"), protocol.conditions || [], h.control);
    fields.measure = select(grid, t("measure"), protocol.measures || [], h.measure);
    fields.direction = select(grid, t("follow_prediction"), [
      {id: "increase", label: t("direction_increase")}, {id: "decrease", label: t("direction_decrease")}
    ], h.direction);
    fields.aggregation = select(grid, t("follow_window"), [
      {id: "final", label: t("follow_final")}, {id: "mean", label: t("follow_mean")}
    ], h.aggregation || "final");
    var surveyNote = element("p", t("follow_survey"), "rw-hint");
    form.append(surveyNote);
    function updateWindow() {
      var survey = fields.measure.value.startsWith("survey.");
      fields.aggregation.parentElement.hidden = survey;
      surveyNote.hidden = !survey;
    }
    fields.measure.addEventListener("change", updateWindow);
    updateWindow();
    return function () {
      var changes = {};
      Object.keys(fields).forEach(function (key) { changes[key] = fields[key].value; });
      return {changes: changes};
    };
  }

  function mount(host, study, createDraft, t) {
    var brief = study.reading || {};
    var findings = brief.findings || [];
    var protocol = study.protocol || {};
    host.querySelectorAll("[data-rw-follow-up]").forEach(function (slot) {
      var finding = findings.find(function (f) { return f.id === slot.dataset.rwFollowUp; });
      if (!finding || !finding.follow_up) return;
      var action = finding.follow_up;
      var id = finding.id;
      var declared = (protocol.hypotheses || []).find(function (h) { return h.id === id; });
      var scored = ((study.evaluation || {}).hypotheses || []).find(function (h) { return h.id === id; });
      var heading = element("strong", brief.finding_labels.follow_up);
      var details = element("details");
      var toggle = element("summary", action.label);
      toggle.setAttribute("aria-label", id + " · " + action.label);
      details.append(toggle);
      slot.append(heading, element("p", action.reason), details);
      if (action.kind === "data") {
        inspect(details, Object.assign({}, declared, scored), study, action, t);
        return;
      }
      var form = element("form");
      var values;
      if (action.kind === "repeat") {
        var count = select(form, t("follow_total"), action.counts.map(function (n) { return {id: n, label: String(n)}; }));
        form.append(element("p", t("follow_repeat_hint"), "rw-hint"));
        values = function () { return {repetitions: Number(count.value)}; };
      } else if (action.kind === "design" && declared) {
        values = designFields(form, protocol, declared, t);
      } else {
        return;
      }
      var submit = element("button", t("follow_create"), "btn tiny");
      submit.type = "submit";
      var status = element("p", null, "rw-progress");
      status.setAttribute("role", "status");
      form.append(submit, status);
      var requestId = window.crypto && crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + "-" + Math.random().toString(36).slice(2);
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        if (submit.disabled) return;
        submit.disabled = true;
        status.textContent = t("follow_preparing");
        createDraft(Object.assign({kind: action.kind, hypothesis_id: id}, values()), status, requestId).catch(function (err) {
          status.textContent = err.message;
          submit.disabled = false;
        });
      });
      details.append(form);
    });
  }

  window.GAResearchFollowUp = {mount: mount};
})();
