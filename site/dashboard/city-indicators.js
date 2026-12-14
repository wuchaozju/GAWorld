/* City outcomes belong to the selected run. All text enters the DOM as text. */
(function () {
  "use strict";

  function recovery(rows, shock, read) {
    const days = new Map(rows.filter(row => row.settled && row.span === 1).map(row => [row.day, row]));
    const baseline = [];
    for (let day = shock - 7; day < shock; day++) {
      const value = read(days.get(day));
      if (!Number.isFinite(value)) return "missing";
      baseline.push(value);
    }
    // The reader orients each series so a larger value is worse.
    const ceiling = Math.max(...baseline);
    const end = rows[rows.length - 1].day;
    for (let day = shock; day <= end; day++) {
      const value = read(days.get(day));
      if (!Number.isFinite(value)) return "missing";
      if (value <= ceiling) return day - shock;
    }
    return "pending";
  }

  if (typeof module !== "undefined") module.exports = { recovery };
  if (typeof window === "undefined") return;

  const byId = id => document.getElementById(id);
  const text = key => __("cityobs." + key);
  const message = (key, args) => __f("cityobs." + key, args);
  const number = value => Number.isFinite(value) ? String(Math.round(value * 100) / 100) : "—";
  let rows = [];
  const daySelect = byId("cityObservationDay");
  const shockSelect = byId("cityShockDay");

  function element(tag, className, value) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.textContent = value;
    return node;
  }

  function detail(key, item, row) {
    if (!item) return text("missing_" + key);
    switch (key) {
      case "traffic":
        if (!item.trips) return text("no_trips");
        return message("trip_detail", {trips:item.trips, measured:item.measured, delay:number(item.delay)});
      case "happiness":
        return message("happy_detail", {count:item.residents, low:number(item.low)});
      case "economy":
        return message("econ_detail", {start:row.window_start, base:number(item.base_day), jobs:number(item.employment),
          income:number(item.real_income), spending:number(item.real_expense)});
      case "housing":
        return message("rent_detail", {start:row.window_start, count:item.households, zero:item.zero_income});
      case "aid":
        return item.requests ? message("aid_detail", {requests:item.requests, helped:item.helped}) : text("no_requests");
      case "fairness":
        if (!Object.keys(item.services).length) return text("fair_no_need");
        return item.widest ? message("fair_detail", {service:text(item.widest)}) : text("fair_few");
      case "inequality":
        return message("share_detail", {start:row.window_start, count:item.residents});
    }
  }

  function fairnessDetails(services) {
    const details = document.createElement("details");
    details.append(element("summary", "", text("fair_districts")));
    for (const [service, comparison] of Object.entries(services)) {
      details.append(element("strong", "", text(service)));
      const list = document.createElement("ul");
      for (const district of Object.keys(comparison.districts).sort()) {
        const counts = comparison.districts[district];
        list.append(element("li", "", district + " · " + message("service_count", {
          within:counts.within, total:counts.people, rate:number(counts.rate),
        })));
      }
      if (comparison.unknown) list.append(element("li", "", message("fair_unknown", {count:comparison.unknown})));
      details.append(list);
    }
    return details;
  }

  function incomeAccessDetails(income, start) {
    const details = document.createElement("details");
    details.append(element("summary", "", text("income_access")));
    if (!income) {
      details.append(element("p", "", text("income_access_missing")));
      return details;
    }
    if (income.population.low + income.population.other) {
      details.append(element("p", "", message("income_access_groups", {
        start, low:income.population.low, other:income.population.other,
      })));
    } else {
      details.append(element("p", "", text("income_access_no_ledger")));
    }
    for (const service of ["medical", "education", "government"]) {
      details.append(element("strong", "", text(service)));
      const comparison = income.services[service];
      if (!comparison) {
        details.append(element("p", "", text("no_need")));
        continue;
      }
      const list = document.createElement("ul");
      for (const group of ["low", "other"]) {
        const counts = comparison[group];
        const result = counts.people ? message("service_count", {
          within:counts.within, total:counts.people, rate:number(counts.rate),
        }) : text("income_access_no_demand");
        list.append(element("li", "", text("income_access_" + group) + " · " + result));
      }
      if (comparison.unknown) list.append(element("li", "", message("income_access_unknown", {count:comparison.unknown})));
      details.append(list, element("p", "", comparison.gap == null ? text("income_access_no_gap")
        : message("income_access_gap", {gap:number(comparison.gap)})));
    }
    return details;
  }

  function draw() {
    const index = rows.findIndex(r => r.day === Number(daySelect.value));
    const row = rows[index] || {};
    const previous = rows[index - 1] || {};
    const panel = byId("cityObservations");
    panel.replaceChildren();
    for (const key of ["traffic", "happiness", "economy", "housing", "aid", "inequality", "fairness"]) {
      const item = row[key];
      const value = item?.value;
      const pct = ["housing", "aid", "inequality"].includes(key);
      const card = element("article", "an-kpi", "");
      card.append(element("span", "an-kpi-label", text(key)),
        element("strong", "an-kpi-value", key === "fairness" && value != null
          ? message("fair_points", {value:number(value)}) : number(value) + (pct && value != null ? "%" : "")),
        element("span", "an-kpi-hint", detail(key, item, row)));
      if (key === "fairness" && item && Object.keys(item.services).length) {
        card.append(fairnessDetails(item.services));
      }
      if (key === "fairness") card.append(incomeAccessDetails(item?.income, row.window_start));
      if (key !== "fairness" && Number.isFinite(value) && Number.isFinite(previous[key]?.value)) {
        const delta = value - previous[key].value;
        card.append(element("span", "an-kpi-hint", message(pct ? "delta_pct" : "delta",
          {day:previous.day, delta:(delta > 0 ? "+" : "") + number(delta)})));
      }
      panel.append(card);
    }
    const services = byId("cityServices");
    services.replaceChildren(element("p", "", text("service_rule")));
    for (const key of ["medical", "education", "government"]) {
      const service = row.services?.[key];
      const result = service ? message("service_count", {within:service.within, total:service.people,
        rate:number(service.value)}) : text(row.services ? "no_need" : "missing_service");
      services.append(element("p", "", text(key) + " · " + result));
    }
    drawRecovery();
  }

  function drawTrend() {
    const weeks = new Map();
    for (const row of rows) {
      if (row.economy) weeks.set(Math.floor((row.day - rows[0].day) / 7), row);
    }
    const panel = byId("cityTrend");
    panel.replaceChildren();
    if (!weeks.size) {
      panel.textContent = text("missing_economy");
      return;
    }
    const table = document.createElement("table");
    table.className = "an-table";
    const head = table.createTHead().insertRow();
    for (const key of ["period", "economy", "employment", "income", "spending"]) {
      head.append(element("th", "", text(key)));
    }
    const body = table.createTBody();
    for (const row of weeks.values()) {
      const line = body.insertRow();
      const econ = row.economy;
      for (const cell of [message("day", {day:row.day}), number(econ.value),
        econ.employment == null ? "—" : number(econ.employment) + "%", number(econ.real_income), number(econ.real_expense)]) {
        line.insertCell().textContent = cell;
      }
    }
    panel.append(table);
  }

  function drawRecovery() {
    const shock = Number(shockSelect.value);
    const node = byId("cityRecovery");
    if (!shock || !rows.length) {
      node.textContent = text("recovery_rule");
      return;
    }
    node.textContent = [
      ["commute", r => r?.commute],
      ["employment", r => Number.isFinite(r?.employment) ? -r.employment : null],
      ["stress", r => r?.happiness?.stress],
    ].map(([key, read]) => {
      const days = recovery(rows, shock, read);
      return text(key) + " · " + (typeof days === "number" ? message("days", {days}) : text(days));
    }).join(" / ");
  }

  daySelect.addEventListener("change", draw);
  shockSelect.addEventListener("change", drawRecovery);
  window.GAWorldCityIndicators = { render(data) {
    const same = rows === data;
    const selected = same ? daySelect.value : "";
    const shock = same ? shockSelect.value : "";
    rows = data;
    daySelect.replaceChildren();
    shockSelect.replaceChildren(new Option(text("choose"), ""));
    for (const row of rows) {
      const label = message("day", {day:row.day}) + (row.span > 1 ? " · " + message("days", {days:row.span}) : "") +
        (row.settled ? "" : " · " + text("frame"));
      daySelect.add(new Option(label, String(row.day)));
      shockSelect.add(new Option(message("day", {day:row.day}), String(row.day)));
    }
    daySelect.value = selected || String(rows.at(-1)?.day ?? "");
    shockSelect.value = shock;
    daySelect.disabled = shockSelect.disabled = !rows.length;
    drawTrend();
    draw();
  }};
})();
