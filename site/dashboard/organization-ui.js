// Shared presentation helpers for the two simulation plugins in Organizations.
export const $ = id => document.getElementById(id);
export const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({
  "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
})[ch]);
export const empty = message => `<div class="org-empty">${esc(message)}</div>`;
export const percent = ratio => ratio == null ? "—" : (ratio * 100).toFixed(1).replace(/\.0$/, "") + "%";
export const dateLabel = day => __f("org.day", {day});
export function metrics(items) {
  return `<dl class="org-ledger">${items.map(([label,value]) =>
    `<div><dt>${esc(label)}</dt><dd>${esc(value ?? "—")}</dd></div>`).join("")}</dl>`;
}
export function table(headers, rows) {
  return `<div class="org-table-wrap"><table class="org-table"><thead><tr>${headers.map(
    label => `<th scope="col">${esc(label)}</th>`).join("")}</tr></thead><tbody>${rows.map(
    cells => `<tr>${cells.map(value => `<td>${esc(value)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
export async function request(url, payload) {
  const response = await fetch(url, payload === undefined ? {cache:"no-store"} : {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload)
  });
  const body = await response.json();
  if (!response.ok) throw Object.assign(new Error(body.error || response.statusText), {status:response.status});
  return body;
}
export function focusDetail(panel) {
  if (matchMedia("(max-width: 760px)").matches) panel.scrollIntoView({block:"start"});
}
