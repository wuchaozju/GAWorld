/* One workspace, two record namespaces. Polling never changes the visible stage. */
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const root = $("rwPaneOrganizationIntelligence");
  const flow = $("oiWorkflow");
  const study = "organization-intelligence";
  const governance = "governance";
  const query = new URLSearchParams(location.search);
  let view = query.get("tab") === governance ? governance : study;
  let step = 0;
  const buttons = [...flow.querySelectorAll("button")];

  function mark() {
    const current = view === governance ? 0 : step + 1;
    buttons.forEach((button, i) => button.setAttribute("aria-current", current === i ? "step" : "false"));
  }
  function sync() {
    $("rwPaneGovernance").hidden = root.hidden || view !== governance;
    $("oiComparisonPane").hidden = root.hidden || view !== study;
    mark();
  }
  function open(next) {
    view = next;
    if (root.hidden) $("rwTabOrganizationIntelligence").click();
    else {
      sync();
      window.GAWorldResearchLinks.select(view);
    }
  }
  $("rwTabGovernance").onclick = () => open(governance);
  if (["oi", "oi2", "handover"].some(key => query.has(key))) {
    root.querySelector(".oc-legacy").open = true;
  }
  window.GAOrganizationWorkspace = {
    root, flow, open,
    setStep(i) { step = i; mark(); },
    activate(tab) {
      if (tab === governance) view = governance;
      sync();
      return tab === study || tab === governance ? view : tab;
    },
  };
})();
