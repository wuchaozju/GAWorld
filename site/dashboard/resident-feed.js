(() => {
  "use strict";
  const el = id => document.getElementById(id);
  const entries = el("entries");
  let selected = null;
  let rows = [];
  let original = null;
  let cursor = null;
  let enabled = false;
  let canConfigure = false;
  let loading = false;
  let saving = false;
  let loaded = false;
  let scope = null;
  let failed = false;
  let generation = 0;

  function node(tag, text, style) {
    const element = document.createElement(tag);
    element.textContent = text;
    if (style) element.className = style;
    return element;
  }

  function postCard(post, reply) {
    const card = document.createElement("article");
    if (reply) {
      card.className = "reply";
      card.id = "comment-" + post.id;
      card.tabIndex = -1;
    }
    const name = post.name || "#" + post.author_id;
    const identity = node("div", "", "identity");
    const avatar = node("span", Array.from(name)[0], "avatar");
    avatar.setAttribute("aria-hidden", "true");
    const byline = __f("feed.byline", {id: post.author_id, day: post.day}) + (post.time_str ? " " + post.time_str : "");
    identity.append(avatar, node("strong", name), node("span", byline, "byline"));
    card.append(identity);
    if (reply && post.reply_to) {
      const parent = post.reply_to;
      const quote = node("a", "", "reply-target");
      quote.href = "#comment-" + parent.id;
      quote.append(node("strong", __f("feed.replyTo", {name: parent.name})), node("span", parent.body));
      card.append(quote);
    }
    card.append(node("p", post.body, "body"));
    if (!reply) {
      const meta = node("div", "", "post-meta");
      const count = __f("feed.comments", {n: post.comments});
      const action = node(selected ? "span" : "button", count);
      if (!selected) action.addEventListener("click", () => navigate(post.id));
      meta.append(action, node("span", __f("feed.readers", {n: post.readers})));
      card.append(meta);
    }
    return card;
  }

  function controls() {
    el("setting").textContent = loaded ? __(enabled ? "feed.on" : "feed.off") : "";
    el("toggle").hidden = !canConfigure;
    el("toggle").textContent = __(enabled ? "feed.disable" : "feed.enable");
    el("toggle").disabled = saving;
    el("heading").textContent = __(selected ? "feed.thread" : "feed.latest");
    el("back").hidden = !selected;
    el("more").hidden = !cursor;
    el("more").textContent = __(selected ? "feed.moreReplies" : "feed.morePosts");
    el("more").disabled = loading;
    el("refresh").disabled = loading;
    entries.setAttribute("aria-busy", String(loading));
    let message = "";
    if (failed) message = __("feed.error");
    else if (!rows.length && !loading) {
      if (original) message = __("feed.noReplies");
      else if (!selected && loaded) message = __(enabled ? "feed.emptyOn" : "feed.emptyOff");
    }
    el("notice").textContent = message;
  }

  function render() {
    entries.replaceChildren();
    if (original) entries.append(postCard(original, false));
    for (const row of rows) entries.append(postCard(row, Boolean(selected)));
    controls();
  }

  async function json(url, options) {
    const response = await fetch(url, {cache: "no-store", ...options});
    if (!response.ok) throw Error(String(response.status));
    return response.json();
  }

  function navigate(post) {
    selected = post;
    rows = [];
    original = null;
    cursor = null;
    render();
    load();
    el("heading").focus();
  }

  async function load(append = false) {
    const version = ++generation;
    loading = true;
    failed = false;
    controls();
    const query = new URLSearchParams();
    if (scope !== null) query.set("scope", scope);
    if (selected) query.set("id", selected);
    if (append && cursor) query.set(selected ? "after" : "before", cursor);
    const route = selected ? "thread" : "posts";
    try {
      const data = await json("/api/resident-feed/" + route + "?" + query);
      if (version !== generation) return;
      if (!selected) {
        scope = data.scope;
        enabled = data.enabled;
        canConfigure = data.can_configure;
        loaded = true;
      }
      const incoming = selected ? data.replies : data.posts;
      const updated = append ? rows.concat(incoming) : incoming;
      const post = selected ? data.post : null;
      const changed = JSON.stringify([post, updated]) !== JSON.stringify([original, rows]);
      original = post;
      rows = updated;
      cursor = selected ? data.next_after : data.next_before;
      if (changed) render();
    } catch (error) {
      if (version !== generation) return;
      if (error.message === "409") {
        scope = null;
        loaded = false;
        canConfigure = false;
        el("saveStatus").textContent = "";
        navigate(null);
      } else {
        failed = true;
      }
    } finally {
      if (version === generation) {
        loading = false;
        controls();
      }
    }
  }

  el("heading").setAttribute("tabindex", "-1");
  el("back").addEventListener("click", () => navigate(null));
  el("refresh").addEventListener("click", () => load());
  el("more").addEventListener("click", () => load(true));
  el("toggle").addEventListener("click", async () => {
    saving = true;
    controls();
    el("saveStatus").textContent = "";
    try {
      const next = !enabled;
      await json("/api/config", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-GAWorld-World": scope.startsWith("city:") ? "" : scope,
        },
        body: JSON.stringify({resident_feed: {enabled: next}}),
      });
      enabled = next;
      el("saveStatus").textContent = __("feed.saved");
      if (!selected) await load();
    } catch (_) {
      el("saveStatus").textContent = __("feed.saveError");
    } finally {
      saving = false;
      controls();
    }
  });
  document.addEventListener("locale-changed", render);
  window.setInterval(() => {
    if (!document.hidden && !loading && !saving && rows.length <= 20 &&
        (!window.frameElement || !window.frameElement.hidden)) load();
  }, 15000);
  load();
})();
