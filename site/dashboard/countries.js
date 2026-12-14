(() => {
  "use strict";
  const el = id => document.getElementById(id);
  const t = key => __("country." + key);
  const format = (key, args) => __f("country." + key, args);
  const all = "/api/countries";
  let data;
  let busy = false;
  let dirty = true;
  let requestedCountry = null;

  function options(select, pairs, preferred) {
    select.replaceChildren(...pairs.map(([value, label]) => new Option(label, value)));
    if (pairs.some(([value]) => value === preferred)) select.value = preferred;
  }

  function selected() {
    return data.countries.find(country => country.id === el("countrySelect").value);
  }

  function showRate() {
    const active = selected()?.standards.find(s => s.lever === el("lever").value);
    el("daily").value = active?.daily ?? "";
    el("withdraw").disabled = !active;
  }

  function cityName(city) {
    return city.slug === "" ? t("defaultCity") : city.name;
  }

  function showAssignment() {
    const match = data.countries.find(country => country.cities.some(city => city.slug === el("assignCity").value));
    el("assignCountry").value = match?.id || "";
  }

  function node(tag, text) {
    const result = document.createElement(tag);
    result.textContent = text;
    return result;
  }

  function receiptCell(city) {
    const receipt = city.settlement;
    const cell = document.createElement("td");
    if (!receipt) {
      cell.textContent = data.world_city !== null && data.world_city !== city.slug ? t("outsideWorld") : t("noReceipt");
      return cell;
    }
    cell.append(node("p", format("period", {version: receipt.revision, day: receipt.day, days: receipt.period_days})));
    if (receipt.node) cell.append(node("p", format("node", {name: receipt.node})));
    if (receipt.economy_enabled) {
      for (const {lever} of receipt.standards) {
        cell.append(node("p", format("paid", {name: t(lever), count: receipt.recipients[lever], amount: receipt.transfers[lever]})));
      }
    } else {
      cell.append(node("p", t("economyOff")));
    }
    return cell;
  }

  function renderCountry() {
    const country = selected();
    const link = el("countryLibrary");
    link.hidden = !country;
    if (country) {
      const target = "/site/dashboard/place-library.html?kind=country&key=" + encodeURIComponent(country.id);
      link.href = window.GAWorldURL ? window.GAWorldURL.url(target) : target;
    }
    const cities = country ? country.cities : data.unassigned;
    const count = country ? country.population : cities.reduce((sum, c) => sum + c.population, 0);
    el("countryTotals").textContent = format("totals", {cities: cities.length, people: count});
    requestedCountry = el("countrySelect").value;
    window.GAWorldCityViews.countrySelected(requestedCountry);
    el("noCities").hidden = cities.length !== 0;
    el("worldScope").hidden = data.world_city === null;
    const rows = cities.map(city => {
      const row = document.createElement("tr");
      const cityCell = node("td", "");
      const link = node("a", cityName(city));
      link.className = "city-place-link";
      link.href = "city.html?" + new URLSearchParams({city: city.slug});
      link.dataset.memberCity = city.slug;
      cityCell.append(link);
      row.append(cityCell, node("td", city.population), receiptCell(city));
      return row;
    });
    el("countryCities").replaceChildren(...rows);
    el("standards").hidden = !country;
    el("policyEditor").hidden = !country;
    if (country) {
      el("policyVersion").textContent = country.revision ? format("version", {version: country.revision}) : "";
      el("policyList").replaceChildren(...(country.standards.length
        ? country.standards.map(s => node("li", format("rate", {name: t(s.lever), amount: s.daily})))
        : [node("li", t("noPolicy"))]));
      showRate();
    }
  }

  function render(preferred) {
    if (!data) return;
    const countries = data.countries.map(c => [c.id, c.name]);
    const cities = data.countries.flatMap(c => c.cities).concat(data.unassigned);
    options(el("countrySelect"), [...countries, ["", t("unassigned")]], preferred);
    options(el("assignCity"), cities.map(c => [c.slug, cityName(c)]), el("assignCity").value);
    options(el("assignCountry"), [["", t("automatic")], ...countries]);
    showAssignment();
    el("assignForm").querySelector("button").disabled = cities.length === 0;
    el("countryTools").hidden = !data.can_manage;
    renderCountry();
  }

  function status(message, error = false) {
    el("countryStatus").textContent = message;
    el("countryStatus").classList.toggle("error", error);
  }

  async function request(url, body) {
    const response = await fetch(url, body === undefined ? {} : {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || String(response.status));
    return result;
  }

  async function refresh(url, body) {
    if (busy) return;
    busy = true;
    const controls = [el("countryTools"), el("countrySelect"), el("refresh")];
    controls.forEach(control => { control.inert = true; });
    status(t("loading"));
    let saved = false;
    try {
      if (url) {
        const result = await request(url, body);
        saved = true;
        if (url === all) {
          requestedCountry = result.id;
          el("createForm").reset();
        } else if (url === "/api/countries/assign") {
          requestedCountry = result.country;
          window.GAWorldCityViews.refreshAffiliation(body.city);
        }
      }
      dirty = false;
      data = await request(all);
      render(requestedCountry);
      status(saved ? t("saved") : "");
    } catch (error) {
      dirty = true;
      status((saved ? t("refreshFailed") + " " : "") + error.message, true);
    } finally {
      controls.forEach(control => { control.inert = false; });
      busy = false;
    }
  }

  el("countrySelect").addEventListener("change", renderCountry);
  el("assignCity").addEventListener("change", showAssignment);
  el("lever").addEventListener("change", showRate);
  el("refresh").addEventListener("click", () => refresh());
  el("createForm").addEventListener("submit", event => {
    event.preventDefault();
    refresh(all, {name: el("countryName").value.trim(), code: el("countryCode").value.trim()});
  });
  el("assignForm").addEventListener("submit", event => {
    event.preventDefault();
    refresh("/api/countries/assign", {city: el("assignCity").value, country: el("assignCountry").value || null});
  });
  el("policyForm").addEventListener("submit", event => {
    event.preventDefault();
    const daily = event.submitter === el("withdraw") ? null : el("daily").valueAsNumber;
    refresh("/api/countries/policy", {country: selected().id, lever: el("lever").value, daily});
  });
  document.addEventListener("locale-changed", () => render(el("countrySelect").value));
  window.GAWorldCountries = {
    show(preferred) {
      if (preferred !== null) requestedCountry = preferred;
      if (!data || dirty) refresh();
      else if (!busy && requestedCountry !== el("countrySelect").value) render(requestedCountry);
    },
    cityListChanged() {
      dirty = true;
      if (!el("countryPane").hidden && !busy) refresh();
    }
  };
})();
