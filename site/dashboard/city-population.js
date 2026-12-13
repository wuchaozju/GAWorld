/* The editable experiment and the roster remain separate until an explicit,
   append-only transfer of a completed, server-owned job. */
(() => {
  "use strict";
  const el = id => document.getElementById(id);
  const select = el("popTarget");
  const append = el("popAppend");
  const feedback = el("popTransferStatus");
  let overview, target, batch, transfer;
  let pending = false;
  const receipts = new Map();
  let failure = null;

  function destination() {
    return overview?.cities.find(c => c.slug && c.slug === target);
  }

  function render() {
    const city = destination();
    const receipt = receipts.get(target);
    const done = receipt && receipt.jobId === batch?.jobId;
    const available = overview?.population_import === true;
    const writable = city?.can_populate === true;
    append.disabled = pending || !available || !writable || !batch?.ready || !batch.jobId || batch.busy || done;
    select.disabled = pending || !overview || overview.failed === true;
    append.textContent = pending ? __("city.working") :
      done ? __("city.appended") : batch?.ready ? __f("city.append_count", {count: batch.count}) : __("city.append");
    el("popReturn").textContent = city ? __f("city.view_target", {name: city.name}) : __("city.back_list");
    const hint = el("popTransferHint");
    if (!overview) hint.textContent = __("city.loading");
    else if (overview.failed) hint.textContent = __("city.list_error");
    else if (!available) hint.textContent = __("city.upgrade");
    else if (target != null && !writable) hint.textContent = __("city.unavailable_target");
    else if (!city) hint.textContent = __("city.choose_target");
    else if (batch?.ready && !done) {
      hint.textContent = __f("city.append_hint", {before: city.population, after: city.population + batch.count});
    } else hint.textContent = __("city.append_note");
    if (!pending) {
      const failed = failure && failure.slug === target && failure.jobId === batch?.jobId;
      feedback.className = failed ? "city-status is-error" : "city-status is-ok";
      feedback.textContent = failed ? failure.message :
        done ? __f(receipt.duplicate ? "city.already_added" : "city.transfer_done", {...receipt, total: city?.population ?? receipt.total}) : "";
    }
  }

  function options() {
    const cities = overview?.cities || [];
    select.replaceChildren(new Option(__("city.no_target"), ""));
    for (const item of cities) {
      if (!item.slug) continue;
      const label = __f("city.target_label", {name: item.name, count: item.population});
      const option = new Option(label, item.slug);
      option.disabled = item.can_populate === false;
      select.add(option);
    }
    select.value = destination()?.slug || "";
  }

  append.addEventListener("click", async () => {
    const city = destination();
    if (append.disabled || !city) return;
    const slug = city.slug, jobId = batch.jobId;
    if (!window.confirm(__f("city.confirm_append", {name: city.name, count: batch.count}))) return;
    pending = true;
    el("populationPane").inert = true;
    failure = null;
    feedback.textContent = "";
    render();
    try {
      const result = await transfer({city: slug, population_job_id: jobId});
      receipts.set(slug, {jobId, name: city.name, ...result.population});
    } catch (err) {
      failure = {slug, jobId, message: err.message};
    } finally {
      pending = false;
      el("populationPane").inert = false;
      render();
    }
  });

  document.addEventListener("locale-changed", () => { options(); render(); });
  window.CityPopulation = {
    init(submit) { transfer = submit; },
    reset(slug) {
      receipts.delete(slug);
      if (failure?.slug === slug) failure = null;
      render();
    },
    overview(data) {
      overview = data;
      options();
      render();
    },
    update(slug, result) {
      if (result) batch = result;
      if (target !== slug) {
        target = slug;
        options();
      }
      render();
    }
  };
})();
