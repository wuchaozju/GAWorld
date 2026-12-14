// The two plugins have their own catalogs and live intervention queue. They
// remain usable even when the community/company ledger is disabled.
import { $, dateLabel, esc, request } from "./organization-ui.js";
import { university } from "./organization-university.js";
import { television } from "./organization-tv.js";

const tabs = [...document.querySelectorAll(".org-tabs [role=tab]")];
const views = {university:university(send), tv:television(send)};
let view, current, revision = 0, timer, queuedId;
const host = window.parent !== window && window.parent.GAWorldConsole;

function notice(message = "", error = false) {
  if (!message) queuedId = null;
  const box = $("instFeedback");
  box.textContent = message;
  box.hidden = !message;
  box.classList.toggle("org-error", error);
}

function receipts(service, queue) {
  const rows = [...queue.pending.slice().reverse(), ...queue.applied]
    .filter(r => r.name === service.name && (!service.accepts || service.accepts(r.kwargs)));
  if (queuedId && (!queue.running || !queue.pending.some(item => item.id === queuedId))) notice();
  const list = $("instReceipts");
  list.hidden = !rows.length;
  const expanded = list.querySelector("details")?.open;
  const row = item => {
    const status = item.status === "pending" && !queue.running ? "stopped" : item.status;
    const day = item.result?.day ?? item.applied_at?.day;
    return `<div class="inst-receipt"><b>${esc(service.describe(item.kwargs))}</b>
      <small>${day != null ? esc(dateLabel(day)) + " · " : ""}${esc(item.id)}</small>
      <span class="org-tag ${status === "applied" ? "is-open" : "is-waiting"}">${esc(__("org." + status))}</span>
      ${item.error ? `<span class="org-error">${esc(item.error)}</span>` : ""}</div>`;
  };
  list.innerHTML = rows.length ? row(rows[0]) + (rows.length > 1 ?
    `<details ${expanded ? "open" : ""}><summary>${esc(__("org.recent"))} (${rows.length - 1})</summary>${rows.slice(1).map(row).join("")}</details>` : "") : "";
}

async function refresh() {
  if (!current) return;
  const token = ++revision;
  clearTimeout(timer);
  const service = current;
  $("instRefresh").disabled = true;
  $("instEnable").hidden = $("instSettings").hidden = $("instRun").hidden = true;
  $("instStatus").textContent = __("org.loading");
  try {
    const [data, queue] = await Promise.all([
      request(service.url), request("/api/interventions?name=" + encodeURIComponent(service.name))
    ]);
    if (token !== revision) return;
    if (!Array.isArray(queue.pending) || typeof data.enabled !== "boolean") throw new Error(__("org.missingApi"));
    const write = queue.can_write === true;
    const live = queue.running && queue.registered.includes(service.name);
    const ready = live && (service !== views.tv || data.publish_ready && data.enabled);
    const status = ready ? "live" : !data.enabled ? "off" : queue.running ? "restart" : "idle";
    $("instStatus").textContent = [__("org." + status), !write && __("org.readonly")].filter(Boolean).join(" · ");
    $("instStatus").className = ready ? "is-live" : "";
    $("instEnable").hidden = data.enabled || !write;
    $("instEnable").textContent = __("org.enable." + view);
    $("instSettings").hidden = !write;
    $("instSettings").href = gwURL("/console#settings?tab=" + service.section);
    $("instSettings").textContent = __("org.settings." + view);
    $("instRun").hidden = !write || ready || !data.enabled;
    service.render(data, {write, ready:ready && write, hint:$("instStatus").textContent, pending:queue.pending});
    receipts(service, queue);
    if (queue.running && queue.pending.length && !window.frameElement?.hidden) {
      timer = setTimeout(refresh, 2500);
    }
  } catch (error) {
    if (token !== revision) return;
    $("instStatus").className = "org-error";
    $("instStatus").textContent = __("org.loadError") + " " + error.message;
    $(tabs.find(t => t.dataset.view === view).getAttribute("aria-controls")).hidden = true;
    $("instReceipts").hidden = true;
    service.reset();
  } finally {
    if (token === revision) $("instRefresh").disabled = false;
  }
}

async function send(payload) {
  const service = current;
  const item = await request(service.post, payload);
  if (current === service) {
    queuedId = item.id;
    notice(__f("org.queued", {id:item.id}));
    refresh();
  }
}

$("instEnable").onclick = async function () {
  const service = current;
  notice();
  this.disabled = true;
  try {
    const config = await request("/api/config", {[service.section]:{enabled:true}});
    if (!config[service.section]?.enabled) throw new Error(__("org.enableFailed"));
    if (current === service) {
      notice(__("org.enabled." + view));
      refresh();
    }
  } catch (error) {
    if (current === service) notice(error.message, true);
  } finally {
    this.disabled = false;
  }
};
$("instRefresh").onclick = () => { notice(); refresh(); };
document.querySelectorAll("[data-close]").forEach(button => {
  button.onclick = () => button.closest("dialog").close();
});

function show(search, push = false) {
  const params = new URLSearchParams(search);
  const next = tabs.find(tab => tab.dataset.view === params.get("tab"))?.dataset.view || "community";
  const previous = view;
  clearTimeout(timer);
  revision++;
  if (previous !== next) {
    document.querySelectorAll(".org-institution-dialog[open]").forEach(dialog => dialog.close());
    notice();
    $("instReceipts").hidden = true;
    if (previous) window.scrollTo(0, 0);
  }
  view = next;
  current = views[view];
  for (const tab of tabs) {
    const selected = tab.dataset.view === view;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
    $(tab.getAttribute("aria-controls")).hidden = !selected;
  }
  document.querySelectorAll("[data-pane-set]").forEach(part => { part.hidden = part.dataset.paneSet !== view; });
  $("orgInstitutions").hidden = !current;
  const url = new URL(location.href);
  url.search = search;
  if (view === "community") url.searchParams.delete("tab");
  if (url.href !== location.href) history[push && !host ? "pushState" : "replaceState"](history.state, "", url);
  if (host) host.organizationView?.(window, url.searchParams.toString(), push);
  if (current) refresh();
  else if (previous) $("orgCommunity").dispatchEvent(new Event("activate"));
}

tabs.forEach((tab, i) => {
  tab.onclick = () => {
    if (view === tab.dataset.view) return;
    const params = new URLSearchParams(location.search);
    params.set("tab", tab.dataset.view);
    show(params.toString(), true);
  };
  tab.onkeydown = event => {
    const next = {Home:0, End:tabs.length-1, ArrowLeft:(i+tabs.length-1)%tabs.length, ArrowRight:(i+1)%tabs.length}[event.key];
    if (next === undefined) return;
    event.preventDefault();
    tabs[next].focus();
    tabs[next].click();
  };
});
window.addEventListener("message", event => {
  if (event.origin === location.origin && event.source === window.parent && event.data?.type === "gaworld-organizations-route") {
    show(event.data.query);
  }
});
window.addEventListener("popstate", () => show(location.search));
document.addEventListener("locale-changed", () => { if (view) refresh(); else show(location.search); });
if (window.frameElement) new MutationObserver(() => {
  if (window.frameElement.hidden) clearTimeout(timer);
  else if (view) refresh();
}).observe(window.frameElement, {attributeFilter:["hidden"]});
if (getLocale()) show(location.search);
