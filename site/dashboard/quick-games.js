// Shared by the three instant games. Only the roster picker reads from the server.
(() => {
  "use strict";

  const $ = selector => document.querySelector(selector);
  const t = (key, fallback) => __(key, fallback);
  const fmt = (key, params, fallback) => {
    const value = __f(key, params);
    return value === key ? (fallback || key).replace(/\{(\w+)\}/g, (_, k) => params[k]) : value;
  };
  const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);

  const DEMO = "@demo"; // The empty slug is the real default city.
  const samples = ["林夏", "阿杰", "小满", "陈叔", "安宁", "阿桃", "周岚", "叶青", "小乔", "阿卓", "孟竹", "方禾"];
  const demo = { slug: DEMO, roster: samples.map((name, i) => ({ id: i + 1, name })) };
  let source = demo;
  let game, seed, exporter;

  // Mulberry32. Replay draws the same cast and then consumes the same game stream.
  function generator(state) {
    return () => {
      state = (state + 0x6d2b79f5) | 0;
      let x = Math.imul(state ^ (state >>> 15), state | 1);
      x ^= x + Math.imul(x ^ (x >>> 7), x | 61);
      return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
    };
  }

  function cast(roster, size, random) {
    const list = roster.slice();
    const result = [];
    while (result.length < size) {
      const i = Math.floor(random() * list.length);
      result.push(list[i]);
      list[i] = list[list.length - 1];
      list.pop();
    }
    const names = result.map(person => person.name);
    return result.map(({ id, name }) => ({
      id, name: names.indexOf(name) === names.lastIndexOf(name) ? name : name + " #" + id,
    }));
  }

  function sourceName() {
    return source === demo ? t("quick.demo", "示例街区") : source.name;
  }

  function start(nextSeed) {
    seed = nextSeed ?? crypto.getRandomValues(new Uint32Array(1))[0];
    const random = generator(seed);
    const residents = cast(source.roster, game.size, random);
    game.start({ residents, city: source.slug, demo: source === demo, random });
    game.render();
    $("#quickShare").hidden = source !== demo;
    $("#quickCity").value = source.slug;
    $("#quickStatus").textContent = "";
    $("#quickLive").textContent = fmt("quick.started", { city: sourceName() }, "已开局 · {city}");
    exporter.sync();
  }

  function redeal() {
    // A link to a previous challenge should no longer describe the new board.
    const url = new URL(location.href);
    if (url.searchParams.has("challenge")) {
      url.searchParams.delete("challenge");
      history.replaceState(history.state, "", url);
    }
    start();
    window.scrollTo(0, 0);
  }

  async function read(path) {
    const response = await fetch(path, { cache: "no-store", signal: AbortSignal.timeout(15000) });
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
  }

  async function loadCities() {
    const select = $("#quickCity");
    $("#quickUnavailable").hidden = true;
    try {
      const { cities } = await read("/api/city/catalogue");
      for (const city of cities) {
        select.add(new Option(city.display_name || city.name || city.slug, city.slug));
      }
    } catch (_) {
      $("#quickUnavailable").hidden = false;
    }
  }

  async function switchCity(option) {
    const setup = $("#quickSetup");
    const board = $("#gameBoard");
    const status = $("#quickStatus");
    if (option.value === DEMO) {
      source = demo;
      redeal();
      return;
    }
    setup.inert = board.inert = true;
    status.textContent = t("quick.loading", "正在抽取居民…");
    try {
      const { agents } = await read("/api/games/agents?city=" + encodeURIComponent(option.value));
      const unique = new Map();
      for (const { id, name } of agents) {
        if (id != null && name) unique.set(String(id), { id, name: String(name) });
      }
      if (unique.size < game.size) {
        status.textContent = fmt("quick.short", { size: game.size, count: unique.size },
          "本局需要 {size} 位居民，这座城市只有 {count} 位可选。请换一座城市。");
        return;
      }
      source = { slug: option.value, name: option.text, roster: [...unique.values()] };
    } catch (_) {
      status.textContent = t("quick.error", "未能载入居民。已保留本局，可以重新选择。");
      return;
    } finally {
      setup.inert = board.inert = false;
      $("#quickCity").focus({ preventScroll: true });
    }
    redeal();
  }

  function showDialog(title, text, action, onAction) {
    const dialog = $("#quickDialog");
    $("#quickHeading").textContent = title;
    $("#quickMessage").textContent = text;
    $("#quickLink").hidden = true;
    $("#quickCancel").textContent = action ? t("quick.cancel", "继续本局") : t("playground.close", "关闭");
    const ok = $("#quickOk");
    ok.hidden = !action;
    ok.textContent = action || "";
    ok.onclick = onAction;
    dialog.showModal();
  }

  function replace(title, action) {
    if (!game.inProgress()) return action();
    showDialog(title, t("quick.confirm", "当前进度会清空。可以先返回本局，下载回顾。"), title, () => {
      $("#quickDialog").close();
      action();
    });
  }

  function share() {
    if (source !== demo) return;
    const url = new URL(location.pathname, location.origin);
    url.searchParams.set("challenge", seed.toString(16).padStart(8, "0"));
    const link = $("#quickLink");
    showDialog(t("quick.share", "分享同一局"), t("quick.linkInfo", "对方可以从相同的初始条件开始。"),
      t("quick.copy", "复制链接"), async () => {
        link.select();
        try {
          await navigator.clipboard.writeText(link.value);
          $("#quickOk").textContent = t("quick.copied", "已复制");
        } catch (_) {
          $("#quickMessage").textContent = t("quick.manual", "请手动复制已选中的链接。");
        }
      });
    link.hidden = false;
    link.value = url.href;
  }

  function recap() {
    const result = game.summary();
    if (!result) return null;
    // The indented block treats city-provided names as literal text in Markdown.
    const label = $(".q-heading h1").textContent;
    const body = [sourceName(), result].join("\n\n").replace(/^/gm, "    ");
    return { game: game.id, label, markdown: "# " + label + "\n\n" + body + "\n\n" + $(".quick-shell footer").textContent + "\n" };
  }

  function register(controller) {
    game = controller;
    $("#quickSetup").innerHTML = `
      <select id="quickCity" data-i18n-aria="quick.city" aria-label="居民来源">
        <option value="@demo" data-i18n="quick.demo">示例街区</option>
      </select>
      <button class="q-btn" id="quickRetry" type="button" data-i18n="quick.retry">重玩本局</button>
      <button class="q-btn" id="quickNew" type="button" data-i18n="quick.new">换一局</button>`;
    $("#quickStatus").insertAdjacentHTML("beforebegin", `
      <div id="quickUnavailable" hidden>
        <span data-i18n="quick.unavailable">城市列表暂时不可用，仍可在示例街区游玩。</span>
        <button type="button" data-i18n="quick.reload">重试</button>
      </div>
      <span id="quickLive" role="status"></span>
      <dialog id="quickDialog" class="q-panel" aria-labelledby="quickHeading" aria-describedby="quickMessage">
        <h2 id="quickHeading"></h2>
        <p id="quickMessage"></p>
        <input id="quickLink" aria-label="挑战链接" data-i18n-aria="quick.link" readonly hidden />
        <form method="dialog">
          <button class="q-btn" id="quickCancel" type="submit" autofocus></button>
          <button class="q-btn primary" id="quickOk" type="button"></button>
        </form>
      </dialog>`);
    $("#quickRules").onclick = () => showDialog($("#quickRules").textContent, $("#quickRuleText").textContent);
    $("#quickShare").onclick = share;
    $("#quickNew").onclick = () => replace($("#quickNew").textContent, redeal);
    $("#quickRetry").onclick = () => replace($("#quickRetry").textContent, () => start(seed));
    $("#quickUnavailable button").onclick = loadCities;
    $("#quickCity").onchange = event => {
      const option = event.target.selectedOptions[0];
      event.target.value = source.slug;
      if (option.value !== source.slug) replace(t("quick.switch", "换城市开局"), () => switchCity(option));
    };

    const challenge = new URL(location.href).searchParams.get("challenge");
    exporter = GAWorldGameExport.attach(() => seed == null ? null : recap());
    start(/^[a-f0-9]{8}$/i.test(challenge) ? parseInt(challenge, 16) : undefined);
    new MutationObserver(exporter.sync).observe($("#gameBoard"), { childList: true });
    document.addEventListener("locale-changed", () => {
      if ($("#quickDialog").open) $("#quickDialog").close();
      game.render();
    });
    window.addEventListener("pageshow", event => {
      if (event.persisted && source !== demo) location.reload();
    });
    loadCities();
  }

  window.GAWorldQuick = { register, t, fmt, esc, redeal };
})();
