(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const t = key => window.__("bg." + key);
  const samples = {
    learning: ["learningTitle","learningMetric","minutes",20,15],
    support: ["supportTitle","supportMetric","currency",0,30]
  };
  function updateButtons() {
    const cards = Array.from($("rules").children);
    $("add-indicator").disabled = cards.length >= 6;
    cards.forEach((card,index) => {
      card.querySelector(".remove-indicator").disabled = cards.length === 1;
      const rows = card.querySelectorAll(".event-rule");
      rows.forEach(row => row.querySelector("button").disabled = rows.length === 1);
      const add = card.querySelector(".add-rule");
      add.disabled = rows.length >= 12;
      add.id = index === 0 ? "add-rule" : "";
    });
  }
  function addRule(card, {start = 3, end = 5, group = "all", district = 0, change = 1} = {}) {
    const row = document.createElement("div");
    row.className = "event-rule";
    function field(key, input) {
      const label = document.createElement("label"), caption = document.createElement("span");
      caption.dataset.i18n = "bg." + key;
      caption.textContent = t(key);
      label.append(caption,input); row.append(label);
    }
    function numeric(key, id, min, max, value) {
      const input = document.createElement("input");
      Object.assign(input,{type:"number", min, max, value, required:true, className:id});
      field(key,input);
    }
    numeric("start","start",1,730,start);
    numeric("end","end",1,730,end);
    const people = document.createElement("select"); people.className = "group";
    for (const key of ["all","employed","not_employed"]) {
      const option = new Option(t(key),key); option.dataset.i18n = "bg."+key; people.append(option);
    }
    people.value = group; field("target",people);
    numeric("targetDistrict","district",0,128,district);
    numeric("dailyChange","change",-100000,100000,change);
    const remove = document.createElement("button");
    remove.type = "button"; remove.dataset.i18n = "bg.removeRule"; remove.textContent = t("removeRule");
    remove.onclick = () => {row.remove(); updateButtons();};
    row.append(remove);
    card.querySelector(".metric-rules").append(row); updateButtons();
  }
  function addIndicator(item = {}) {
    const card = $("indicator-template").content.firstElementChild.cloneNode(true);
    card.querySelectorAll("[data-i18n]").forEach(node => node.textContent = window.__(node.dataset.i18n));
    card.querySelector(".metric-name").value = item.metric || "";
    card.querySelector(".unit").value = item.unit || "";
    card.querySelector(".base").value = item.baseline ?? 0;
    card.querySelector(".remove-indicator").onclick = () => {card.remove(); updateButtons();};
    card.querySelector(".add-rule").onclick = () => addRule(card);
    $("rules").append(card);
    (item.rules || [{}]).forEach(rule=>addRule(card,rule));
  }
  function selectTemplate(existing) {
    const template = $("template").value, isBus = template === "bus";
    document.querySelectorAll("[data-bus]").forEach(label => {
      label.hidden = !isBus;
      label.querySelector("select,input").disabled = !isBus;
    });
    $("event-editor").disabled = $("event-editor").hidden = isBus;
    $("run-scenario").dataset.i18n = isBus ? "bg.create" : "bg.confirmRun";
    $("run-scenario").textContent = window.__($("run-scenario").dataset.i18n);
    if (isBus) return;
    const sample = samples[template];
    $("event-title").value = sample ? t(sample[0]) : "";
    $("event-day").value = 12;
    $("rules").replaceChildren();
    if (existing) {
      const {event,config,day} = existing;
      $("event-title").value = event.title;
      $("event-day").value = day;
      $("size").value = config.size;
      $("seed").value = config.seed;
      (event.indicators || [event]).forEach(addIndicator);
    } else addIndicator(sample ? {metric:t(sample[1]),unit:t(sample[2]),baseline:sample[3],rules:[{change:sample[4]}]} : {});
  }
  function payload() {
    const indicators = Array.from($("rules").children, card => {
      const rules = Array.from(card.querySelectorAll(".event-rule"), row => {
        const val = key => row.querySelector("."+key).value;
        return {start:+val("start"),end:+val("end"),district:+val("district"),group:val("group"),change:+val("change")};
      });
      if (rules.some(r => r.end < r.start)) throw Error(t("invalidDates"));
      return {metric:card.querySelector(".metric-name").value.trim(),unit:card.querySelector(".unit").value.trim(),
        baseline:+card.querySelector(".base").value,rules};
    });
    return {kind:"event", paired:true, day:+$("event-day").value,event:{title:$("event-title").value.trim(),indicators}};
  }
  $("template").onchange = () => { $("draft-note").textContent = ""; selectTemplate(); };
  $("add-indicator").onclick = () => addIndicator();
  window.backgroundEvents = {payload, copy(data) {
    $("template").value = "custom"; selectTemplate(data);
    $("event-title").focus(); $("create").scrollIntoView({block:"start"});
  }};
})();
