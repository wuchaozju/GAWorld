(function () {
  'use strict';
  const core = window.OrganizationPickerCore;
  const select = document.getElementById('organizationMethodSelect');
  const note = document.getElementById('organizationMethodNote');
  const refresh = document.getElementById('organizationMethodRefresh');
  if (!select || !note || !core) return;
  let methods = [], entries = [], generation = 0, members = 0;
  const en = () => document.documentElement.lang.startsWith('en');
  const T = (zh, english) => en() ? english : zh;

  function selected() { return methods.find(m => m.id === select.value) || null; }
  function current() { return entries.find(e => e.id === select.value) || null; }
  function describe() {
    const entry = current();
    note.textContent = entry ? core.describe(entry, members, en()) : __('cl.default_method');
  }

  function changed() {
    describe();
    document.dispatchEvent(new CustomEvent('collab:method-change'));
  }

  function render(previous, before) {
    entries = core.entries(methods);
    select.replaceChildren(new Option(T('默认协作方式', 'Default cooperation'), ''));
    entries.forEach(entry => select.add(new Option(core.label(entry, en()), entry.id)));
    if (entries.some(entry => entry.id === previous)) select.value = previous;
    if (before !== JSON.stringify(selected())) changed();
    else describe();
  }

  async function load() {
    const currentGeneration = ++generation;
    try {
      const response = await fetch('/api/collaboration/organization-methods?include=builtin', { credentials: 'same-origin' });
      const result = await response.json();
      if (!response.ok || result.error) throw new Error(result.error || `HTTP ${response.status}`);
      if (currentGeneration !== generation) return;
      const before = JSON.stringify(selected());
      methods = result.methods || [];
      render(select.value, before);
    } catch (e) {
      if (currentGeneration !== generation) return;
      note.textContent = T('读取组织方式失败：', 'Could not load methods: ') + e.message;
    }
  }

  select.addEventListener('change', changed);
  if (refresh) {
    refresh.addEventListener('click', function () {
      refresh.disabled = true;
      refresh.setAttribute('aria-busy', 'true');
      load().finally(() => {
        refresh.disabled = false;
        refresh.removeAttribute('aria-busy');
      });
    });
  }
  // The team size decides how many roles a built-in structure runs with.
  document.addEventListener('collab:roster-change', function (event) {
    const count = Number((event.detail && event.detail.count) || 0);
    if (count === members) return;
    members = count;
    describe();
  });
  document.addEventListener('locale-changed', load);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
  window.addEventListener('focus', load);
  window.OrganizationMethodPicker = { selected, load };
  load();
}());
