"use strict";
/* One draft for the next run. Runtime decrees and the last run's national
   standards never become defaults for the editor. */
window.GAWorldPublicPlan = function ({state, esc, label, tip, leverValue, renderNode, markField, syncSaveButton, status}) {

  const el = id => document.getElementById(id);
  const runtime = () => state.data.public.runtime;
  const config = () => state.data.public.config.public_sector;
  const pathOf = id => "public_sector.governments." + id;
  const saved = path => path.split(".").reduce((obj, key) => obj?.[key], state.data.public.config);
  const value = path => Object.hasOwn(state.dirty, path) ? state.dirty[path] : saved(path);
  const selected = () => value("public_sector.government") || runtime().next_government;
  const choices = () => runtime().governments || [];
  const nameOf = id => value(pathOf(id) + ".name") || choices().find(g => g.id === id)?.name || id;
  const floors = () => runtime().minimums || {};
  const enabled = () => value("public_sector.enabled") || Object.keys(floors()).length > 0;
  const schedulePath = "public_sector.schedule";

  function schedule() {
    const list = value(schedulePath);
    if (list == null) return [];
    return (Array.isArray(list) ? list : [list]).map(row => row && typeof row === "object" ? row : {});
  }

  function set(path, next) {
    if (JSON.stringify(next) === JSON.stringify(saved(path))) delete state.dirty[path];
    else state.dirty[path] = next;
  }

  function options(id) {
    const list = choices().map(g => '<option value="' + esc(g.id) + '"' +
      (g.id === id ? " selected" : "") + ">" + esc(nameOf(g.id)) + "</option>");
    if (!choices().some(g => g.id === id)) list.unshift('<option value="" selected>—</option>');
    return list.join("");
  }

  function planValue(id, spec) {
    const path = pathOf(id) + ".policies." + spec.key;
    const raw = value(path);
    const policy = raw === undefined ? spec.neutral : raw;
    if (Object.hasOwn(floors(), spec.key)) return Math.max(floors()[spec.key], policy || 0);
    return policy;
  }

  function timeline() {
    const rows = schedule().slice().sort((a, b) => a.day - b.day);
    if (!rows.length) return "";
    return '<ol class="pub-timeline">' + [{government: selected()}, ...rows].map((row, i) => {
      const day = i === 0 ? __("ext.pub_start") : __f("ext.env_day", {day: row.day || "—"});
      return '<li><span>' + esc(day) + '</span><b>' + esc(nameOf(row.government)) + '</b>' +
        (row.note ? '<small>' + esc(row.note) + '</small>' : '') + '</li>';
    }).join("") + '</ol>';
  }

  function preview() {
    const id = selected();
    const description = value(pathOf(id) + ".description");
    const note = Object.keys(floors()).length ? "ext.pub_national" : enabled() ? "ext.pub_on" : "ext.pub_off";
    const minima = Object.entries(floors()).map(([key, floor]) => label(key) + " ≥ " + floor);
    const economyOff = state.data.currency?.config?.economy?.enabled === false;
    return '<div class="pub-intro"><div class="pub-kicker">' + esc(__("ext.pub_preview")) +
      '<span class="pub-state' + (enabled() ? ' on' : '') + '">' +
      esc(__(enabled() ? "ext.pub_enabled" : "ext.pub_disabled")) + '</span></div>' +
      '<h2>' + esc(nameOf(id)) + '</h2>' +
      (description ? '<p>' + esc(__f("ext.pub_profile_note", {description})) + '</p>' : '') +
      '<p class="pub-explain">' + esc(__(note)) + '</p></div>' + timeline() +
      (minima.length ? '<p class="pub-notice">' + esc(minima.join(" · ")) + '</p>' : '') +
      (economyOff && enabled() ? '<p class="pub-notice">' + esc(__("ext.pub_economy_off")) + '</p>' : '');
  }

  function comparison() {
    const id = selected();
    const governments = choices().slice().sort((a, b) => Number(b.id === id) - Number(a.id === id));
    const header = governments.map(g => '<th scope="col"' + (g.id === id ? ' class="is-current"' : '') +
      '><button type="button" data-pick="' + esc(g.id) + '" aria-pressed="' + (g.id === id) + '">' +
      esc(nameOf(g.id)) + (g.id === id ? ' ✓' : '') + '</button></th>').join("");
    const rows = runtime().levers.map(spec => {
      const cells = governments.map(g => {
        const path = pathOf(g.id) + ".policies." + spec.key;
        const text = state.invalid[path] ? "—" : leverValue(spec.key, planValue(g.id, spec));
        return '<td class="num' + (g.id === id ? ' is-current' : '') + '">' + esc(text) + '</td>';
      }).join("");
      const title = ["scale", "pair"].includes(spec.kind) ? label(spec.key).split(/[（(\[]/)[0].trim() : label(spec.key);
      return '<tr><th scope="row">' + esc(title) + tip(spec.key) + '</th>' + cells + '</tr>';
    }).join("");
    return '<table class="ext-table ext-compare"><thead><tr><th scope="col">' +
      esc(__("ext.pub_col_policy")) + '</th>' + header + '</tr></thead><tbody>' + rows + '</tbody></table>';
  }

  function scheduleRows() {
    if (!schedule().length) return '<p class="ext-note">' + esc(__("ext.pub_no_schedule")) + '</p>';
    return schedule().map((row, i) =>
      '<div class="pub-entry" data-row="' + i + '"><label class="ext-field"><span>' +
      esc(__("ext.pub_day")) + '</span><input type="number" required min="1" step="1" data-entry="day" value="' +
      esc(row.day) + '"></label><label class="ext-field"><span>' + esc(__("ext.pub_successor")) +
      '</span><select required data-entry="government">' + options(row.government) + '</select></label>' +
      '<button type="button" class="button small" data-remove="' + i + '">' + esc(__("ext.pub_remove")) +
      '</button><input type="text" data-entry="note" maxlength="200" aria-label="' + esc(__("ext.pub_note")) +
      '" placeholder="' + esc(__("ext.pub_note")) + '" value="' + esc(row.note) + '"></div>'
    ).join("");
  }

  // These inputs use the simulator's catalogue even when the previous value is
  // null. The generic config tree cannot infer a type from a null setting.
  function policyField(id, spec) {
    const path = pathOf(id) + ".policies." + spec.key;
    const raw = value(path);
    const pair = spec.kind === "pair";
    const title = label(spec.key);
    const inputs = (pair ? [0, 1] : [0]).map(index => {
      const part = pair ? (index ? __("ext.pub_value_high") : __("ext.pub_value_low")) : "";
      const v = pair ? raw?.[index] : raw;
      const placeholder = pair ? part : spec.neutral == null ? __("ext.pub_inherit") : spec.neutral;
      return '<input type="number" step="any" min="' + esc(spec.min) + '" max="' + esc(spec.max) +
        '" data-kind="' + (pair ? "pair" : "policy") + '" data-path="' + esc(path) + '" aria-label="' +
        esc((title + " " + part).trim()) + '" placeholder="' + esc(placeholder) + '" value="' + esc(v) + '">';
    }).join("");
    return '<div class="ext-field pub-policy"><span>' + esc(title) + tip(spec.key) + '</span>' +
      '<div class="ext-row">' + inputs + '</div></div>';
  }

  function profiles() {
    return Object.entries(config().governments).map(([id, profile]) => {
      const prefix = pathOf(id);
      const fields = Object.keys(profile).map(key => {
        if (key !== "policies") return renderNode(key, profile[key], prefix + "." + key, 2);
        return runtime().levers.filter(spec => Object.hasOwn(profile.policies, spec.key))
          .map(spec => policyField(id, spec)).join("");
      }).join("");
      return '<details class="ext-group" data-profile="' + esc(id) + '"><summary>' +
        esc(label(id, prefix)) + '</summary><div class="ext-group-body">' + fields + '</div></details>';
    }).join("");
  }

  const enums = {
    deficit_policy: ["debt", "austerity", "freeze"],
    opinion_source: ["llm", "deterministic"],
    elections_mode: ["off", "scheduled", "event"],
  };

  function settings() {
    const section = config();
    const fields = Object.keys(section.options || {}).map(key => {
      const path = "public_sector.options." + key;
      if (!Object.hasOwn(enums, key)) return renderNode(key, section.options[key], path, 1);
      const opts = enums[key].map(option => '<option value="' + option + '"' +
        (value(path) === option ? " selected" : "") + '>' + esc(__("ext.pub_opt_" + option)) + '</option>');
      return '<label class="ext-field"><span>' + esc(label(key, path)) + '</span><select data-path="' +
        path + '" data-kind="text">' + opts.join("") + '</select></label>';
    }).join("");
    return Object.keys(section.modules || {}).map(key =>
      renderNode(key, section.modules[key], "public_sector.modules." + key, 1)).join("") + fields;
  }

  function editor() {
    return '<section class="ext-edit-card pub-plan" id="pubPlan"><h2>' + esc(__("ext.pub_pick_title")) +
      tip("pub.pick") + '</h2><p class="ext-note">' + esc(__("ext.pub_pick_note")) + '</p>' +
      '<label class="ext-field inline"><input type="checkbox" id="pubEnabled" data-path="public_sector.enabled" data-kind="bool"' +
      (value("public_sector.enabled") ? " checked" : "") + '><span>' + esc(__("ext.pub_enable")) +
      tip("public_sector.enabled") + '</span></label>' +
      '<label class="ext-field"><span>' + esc(__("ext.pub_opening")) + '</span><select id="pubGovernment" required data-path="public_sector.government" data-kind="text">' +
      options(selected()) + '</select></label>' + renderNode("announce", config().announce, "public_sector.announce", 1) +
      '<div class="pub-line"><h3>' + esc(label("schedule", schedulePath)) + tip(schedulePath) +
      '</h3><button type="button" class="button small" id="pubAdd">' + esc(__("ext.pub_add")) +
      '</button></div><div id="pubSchedule">' + scheduleRows() + '</div>' +
      '<div id="pubScheduleError" class="ext-note ext-warn" role="alert">' + esc(scheduleError()) + '</div>' +
      '<details id="pubProfiles" class="pub-fold"><summary>' + esc(__("ext.pub_profiles")) +
      '</summary><p class="ext-note">' + esc(__("ext.cfg_public_hint")) + '</p>' + profiles() + '</details>' +
      '<details id="pubOptions" class="pub-fold"><summary>' + esc(__("ext.pub_options")) + '</summary>' +
      '<p class="ext-note">' + esc(__("ext.pub_module_note")) + '</p>' + settings() + '</details>' +
      '<div class="ext-edit-actions"><button class="button primary" id="pubApply">' + esc(__("ext.pub_apply")) +
      '</button><button class="button subtle" id="cfgReset">' + esc(__("ext.discard")) + '</button></div></section>';
  }

  function scheduleError() {
    const days = new Set();
    for (const row of schedule()) {
      if (!Number.isSafeInteger(Number(row.day)) || Number(row.day) < 1) return __("ext.pub_bad_day");
      if (days.has(Number(row.day))) return __f("ext.pub_same_day", {day: row.day});
      if (!choices().some(g => g.id === row.government)) return __("ext.pub_bad_government");
      days.add(Number(row.day));
    }
    return "";
  }

  function sync() {
    const error = scheduleError();
    el("pubScheduleError").textContent = error;
    el("pubPlan").querySelectorAll('#pubGovernment option, [data-entry="government"] option').forEach(option => {
      if (option.value) option.textContent = nameOf(option.value);
    });
    el("pubPlan").querySelectorAll("[data-profile]").forEach(group => {
      const id = group.dataset.profile;
      group.querySelector("summary").textContent = nameOf(id) + " · " + id;
    });
    el("pubPreview").innerHTML = gwHTML(preview());
    el("pubComparison").innerHTML = gwHTML(comparison());
    if (window.HelpTips) window.HelpTips.scan();
    syncSaveButton();
  }

  function input(target) {
    const {entry, path, kind} = target.dataset;
    if (entry) {
      const rows = schedule().slice();
      const i = Number(target.closest("[data-row]").dataset.row);
      rows[i] = {...rows[i], [entry]: entry === "day" ? (target.value === "" ? "" : Number(target.value)) : target.value};
      set(schedulePath, rows);
    } else if (path) {
      const spec = runtime().levers.find(s => s.key === path.split(".").pop());
      const fields = Array.from(target.closest(".pub-policy").querySelectorAll("input"));
      let next = target.value === "" ? spec.neutral : Number(target.value);
      let error = "";
      if (kind === "pair") {
        const values = fields.map(field => field.value === "" ? null : Number(field.value));
        next = values.every(v => v == null) ? null : values;
        if (next && (values.includes(null) || values[0] > values[1])) error = "ext.pub_bad_pair";
      }
      if (fields.some(field => !field.validity.valid)) error = "ext.invalid_number";
      if (error) {
        state.dirty[path] = next;
        state.invalid[path] = error;
      } else {
        delete state.invalid[path];
        set(path, next);
      }
      fields.forEach(markField);
    } else return;
    status("");
    sync();
  }

  function editSchedule(removeIndex) {
    const rows = schedule().slice();
    const adding = removeIndex == null;
    if (adding) {
      const last = rows.reduce((prev, row) => row.day > prev.day ? row : prev, {day: 0, government: selected()});
      const alternative = choices().find(g => g.id !== last.government);
      rows.push({day: Number(last.day) + 30, government: alternative?.id || selected(), note: ""});
    } else rows.splice(removeIndex, 1);
    set(schedulePath, rows);
    el("pubSchedule").innerHTML = gwHTML(scheduleRows());
    status("");
    sync();
    if (adding) el("pubSchedule").lastElementChild.querySelector("input").focus();
    else el("pubAdd").focus();
  }

  function validate() {
    const error = scheduleError();
    if (error) {
      status(error, "err");
      el("pubSchedule").scrollIntoView({block: "center"});
      return false;
    }
    const bad = el("pubPlan").querySelector(":invalid, .is-bad textarea, .is-bad input");
    if (bad) {
      for (let p = bad.parentElement; p; p = p.parentElement) if (p.tagName === "DETAILS") p.open = true;
      bad.focus();
      bad.reportValidity();
      status(__("ext.pub_check_fields"), "err");
      return false;
    }
    return true;
  }

  return {preview, comparison, editor, input, sync, editSchedule, validate};
};
