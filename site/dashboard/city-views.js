/* One city workspace. The route carries the city being viewed, never an implicit
   request to change the simulator's active city. */
(() => {
  "use strict";
  const el = id => document.getElementById(id);
  const tabs = {cities: el("tabCities"), population: el("tabPopulation"), countries: el("tabCountries")};
  const buttons = Object.values(tabs);
  let view, city, country, openCity, currentCity, updateTransfer;
  let hosted = false;
  try { hosted = Boolean(window.parent !== window && window.parent.GAWorldConsole); } catch (_) {}

  function write(push = false) {
    const url = new URL(location.href);
    url.searchParams.delete("tab");
    url.searchParams.delete("country");
    url.searchParams.delete("city");
    if (view !== "cities") url.searchParams.set("tab", view);
    if (city !== null) url.searchParams.set("city", city);
    if (view === "countries" && country !== null) url.searchParams.set("country", country);
    if (url.href !== location.href) history[push && !hosted ? "pushState" : "replaceState"](history.state, "", url);
    if (hosted) {
      // Commit both URLs before the next click, Back or a reload. Older shells
      // can still receive the same route via the message protocol.
      const query = url.searchParams.toString();
      const shell = window.parent.GAWorldConsole;
      if (shell.cityView) shell.cityView(window, query, push);
      else window.parent.postMessage({type: "gaworld-city-view", query, push}, location.origin);
    }
  }

  function show(next, {push = false, focusCity = false} = {}) {
    if (view && view !== next) window.scrollTo(0, 0);
    view = next;
    for (const [name, tab] of Object.entries(tabs)) {
      const active = name === view;
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
      el(tab.getAttribute("aria-controls")).hidden = !active;
    }
    document.querySelectorAll("[data-pane-set]").forEach(part => { part.hidden = part.dataset.paneSet !== view; });
    write(push);
    if (view === "countries") {
      window.GAWorldCountries.show(country);
    } else if (view === "population") {
      updateTransfer(city);
      window.GAWorldPopulation.show();
    } else {
      openCity(city, focusCity);
    }
  }

  function restore(search) {
    const params = new URLSearchParams(search);
    city = params.get("city");
    country = params.get("country");
    const tab = params.get("tab");
    show(Object.hasOwn(tabs, tab) ? tab : "cities");
  }

  window.GAWorldCityViews = {
    init(loadCity, getCity, renderTransfer) {
      openCity = loadCity;
      currentCity = getCity;
      updateTransfer = renderTransfer;
      for (const [name, tab] of Object.entries(tabs)) {
        tab.onclick = () => {
          if (name !== view) show(name, {push: true});
        };
        tab.onkeydown = event => {
          if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
          event.preventDefault();
          const delta = event.key === "ArrowLeft" ? -1 : 1;
          const next = event.key === "Home" ? tabs.cities : event.key === "End" ? tabs.countries :
            buttons[(buttons.indexOf(tab) + delta + buttons.length) % buttons.length];
          next.focus();
          next.click();
        };
      }
      el("popTarget").onchange = event => {
        city = event.target.value || null;
        country = null;
        write();
        updateTransfer(city);
      };
      el("popReturn").onclick = () => {
        show("cities", {push: true, focusCity: city !== null});
        if (city === null) el("citySearch").focus();
      };
      el("cityPlanPopulation").onclick = el("cityOpenPopulation").onclick = () => {
        show("population", {push: true});
        tabs.population.focus();
      };
      document.addEventListener("click", event => {
        const link = event.target.closest("a[data-member-city], a[data-country-id]");
        if (!link || event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        if (link.hasAttribute("data-member-city")) {
          city = link.dataset.memberCity;
          show("cities", {push: true, focusCity: true});
        } else {
          country = link.dataset.countryId;
          show("countries", {push: true});
          tabs.countries.focus();
        }
      });
      window.addEventListener("popstate", () => restore(location.search));
      window.addEventListener("message", event => {
        if (hosted && event.source === window.parent && event.origin === location.origin &&
            event.data?.type === "gaworld-city-route") restore(event.data.query);
      });
      restore(location.search);
    },
    selectCity(slug, focusCity = false) {
      if (city !== slug) country = null;
      city = slug;
      show("cities", {push: true, focusCity});
    },
    citySelected(slug, affiliation) {
      // A detail request may finish while the user is choosing another target.
      if (view !== "cities" || city !== slug) return;
      if (country === null) country = affiliation ?? null;
    },
    populationChanged(batch) {
      updateTransfer?.(city, batch);
    },
    countrySelected(key) {
      if (view !== "countries") return;
      country = key;
      write();
    },
    refreshAffiliation(slug) {
      if (currentCity() === slug) openCity(slug, false, true);
    }
  };
})();
