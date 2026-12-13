/* Five nights at a noodle stand. The deal fixes every customer and forecast up
   front, so a replay can compare pricing strategies under identical conditions. */
(function () {
  "use strict";

  const WEATHER = [
    { id: "clear", visitors: 7, change: 0 },
    { id: "hot", visitors: 6, change: -1 },
    { id: "rain", visitors: 5, change: 2 },
    { id: "cool", visitors: 8, change: 1 },
    { id: "fair", visitors: 8, change: 2 },
  ];
  const COST = 4, RENT = 6, TARGET = 120, BONUS_SALES = 5;
  const MIN_PRICE = 6, MAX_PRICE = 16;
  const BASE = [7, 7, 8, 8, 9, 9, 10, 11];

  function shuffled(values, random) {
    const copy = values.slice();
    for (let i = copy.length - 1; i > 0; --i) {
      const j = Math.floor(random() * (i + 1));
      [copy[i], copy[j]] = [copy[j], copy[i]];
    }
    return copy;
  }

  function createMarket(random) {
    const customers = shuffled(BASE, random).map(low => ({ low, budget: low + Math.floor(random() * 3) }));
    const schedule = shuffled(WEATHER, random).map(weather => ({
      weather,
      order: shuffled(customers.map((_, i) => i), random).slice(0, weather.visitors),
    }));
    return { customers, schedule, nights: [] };
  }

  function preview(market) {
    const { customers, schedule, nights } = market;
    if (nights.length === schedule.length) return null;
    const { weather, order } = schedule[nights.length];
    const bonus = nights.at(-1)?.sold >= BONUS_SALES ? 1 : 0;
    const change = weather.change + bonus;
    const seen = new Set(nights.flatMap(night => night.queue.map(row => row.id)));
    const queue = order.map(id => {
      const customer = customers[id];
      const budget = customer.budget + change;
      return seen.has(id) ? { id, low: budget, high: budget } :
        { id, low: customer.low + change, high: customer.low + 2 + change };
    });
    return { weather, bonus, queue };
  }

  const expense = stock => stock * COST + RENT;

  function forecast({ queue }, stock, price) {
    const willing = key => queue.filter(row => row[key] >= price).length;
    const net = count => Math.min(count, stock) * price - expense(stock);
    const low = willing("low"), high = willing("high");
    return { low, high, min: net(low), max: net(high) };
  }

  function openStall(market, stock, price) {
    const plan = preview(market);
    if (!plan) throw new RangeError("All nights settled");
    if (!Number.isInteger(stock) || stock < 1 || stock > BASE.length ||
        !Number.isInteger(price) || price < MIN_PRICE || price > MAX_PRICE) {
      throw new RangeError("Invalid stock or price");
    }
    const { weather, bonus } = plan;
    let sold = 0;
    const queue = plan.queue.map(({ id }) => {
      const budget = market.customers[id].budget + weather.change + bonus;
      const status = budget < price ? "pass" : sold >= stock ? "empty" : "sold";
      if (status === "sold") sold++;
      return { id, budget, status };
    });
    const profit = sold * price - expense(stock);
    const night = { weather, bonus, queue, stock, price, sold, profit };
    return { ...market, nights: [...market.nights, night] };
  }

  // Hindsight for one night only. More servings can still be worth the next-night bonus.
  function bestPlan({ queue }) {
    let best = null;
    for (let price = MIN_PRICE; price <= MAX_PRICE; ++price) {
      const stock = queue.filter(row => row.budget >= price).length;
      const profit = stock * price - expense(stock);
      if (!best || profit > best.profit) best = { stock, price, profit };
    }
    return best;
  }

  const total = market => market.nights.reduce((sum, night) => sum + night.profit, 0);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { createMarket, preview, forecast, openStall, bestPlan, total, TARGET };
    return;
  }

  const { t, fmt, esc } = window.GAWorldQuick;
  const board = document.getElementById("gameBoard");
  let market, guests, reviewing, stock, price;
  const money = n => (n < 0 ? "−" : "") + "¥" + Math.abs(n);
  const range = (lo, hi, show = String) => lo === hi ? show(lo) : show(lo) + "–" + show(hi);
  const weatherName = id => ({
    clear: t("nightmarket.clear", "晴夜"),
    hot: t("nightmarket.hot", "闷热"),
    rain: t("nightmarket.rain", "阵雨"),
    cool: t("nightmarket.cool", "凉风"),
    fair: t("nightmarket.fair", "灯会"),
  })[id];
  const nightName = n => fmt("nightmarket.night", { n }, "第 {n} 晚");
  const finished = () => market.nights.length === market.schedule.length;

  function start({ residents, random }) {
    market = createMarket(random);
    guests = residents;
    reviewing = false;
    stock = 6;
    price = 9;
  }

  function scene({ weather, bonus }, n) {
    const shift = weather.change;
    return `<section class="nm-scene" data-sky="${weather.id}">
      <svg viewBox="0 0 220 84" shape-rendering="crispEdges" aria-hidden="true">
        <defs>
          <linearGradient id="nmSky" x2="0" y2="1">
            <stop stop-color="var(--nm-night)"/><stop offset=".85" stop-color="var(--nm-horizon)"/>
          </linearGradient>
          <pattern id="nmWindows" width="8" height="10" patternUnits="userSpaceOnUse">
            <path fill="#48788d" d="M1 1h2v3H1zm4 0h2v3H5zm0 5h2v3H5z"/>
            <path fill="#f6b674" d="M1 6h2v3H1z"/>
          </pattern>
          <pattern id="nmStripes" width="16" height="16" patternUnits="userSpaceOnUse">
            <path fill="#ffe09a" d="M0 0h8v16H0z"/>
            <path fill="#ff6d47" d="M8 0h8v16H8z"/>
          </pattern>
          <pattern id="nmRain" width="17" height="18" patternUnits="userSpaceOnUse">
            <path fill="#b0efed" d="M0 0h1v3H0zm9 8h1v3H9z"/>
          </pattern>
          <g id="nmLantern">
            <path fill="#4c2637" d="M-2 0h5v4h2v10H3v2h-5v-2h-2V4h2z"/>
            <path fill="#ff644a" d="M-3 4h7v10h-7zM0 16h1v3H0z"/>
            <path fill="#ffb246" d="M-2 5h5v8h-5z"/>
            <path fill="#fff0af" d="M-1 6h2v6h-2z"/>
          </g>
          <g id="nmBowl">
            <path fill="#582931" d="M0 0h13v4h-2v2H9v2H4V6H2V4H0z"/>
            <path fill="#fff1ca" d="M0 1h13v2H0zm2 2h9v2H2zm2 2h5v1H4z"/>
            <path fill="#ec703b" d="M1 0h11v1H1z"/>
            <path fill="#9fc957" d="M4 -1h3v2H4z"/>
          </g>
        </defs>
        <path fill="url(#nmSky)" d="M0 0h220v84H0z"/>
        <path fill="#fff0ab" d="M190 8h8v2h2v2h2v8h-2v2h-2v2h-8v-2h-2v-2h-2v-8h2v-2h2zM108 8h2v2h-2zm-12 9h1v1h-1zm78-11h2v1h-2zm37 14h1v1h-1zm-80-14h1v1h-1z"/>
        <path fill="#ffc7ab" opacity=".65" d="M168 22h8v-2h7v-2h8v2h5v2h6v1h-34zM44 42h47v-2H65v-3h-9v3H44z"/>
        <path fill="#345370" d="M0 67V42h31v4h23v7h15V36h12v-5h3v5h6v12h15V32h16v16h69v-9h8v-6h5v-4h2v4h7v12h8v22z"/>
        <path fill="url(#nmWindows)" d="M70 38h19v18H70zm36-4h13v20h-13zm94 1h11v25h-11z"/>
        <path fill="#203550" d="M0 72V54h39V44h12v19h10V52h20v10h10V43h7v-6h3v6h7v22h70V52h9v-6h11v14h13V49h9v28H0z"/>
        <path fill="url(#nmWindows)" d="M40 46h10v20H40zm22 8h18v12H62zm30-9h15v19H92zm96 3h9v21h-9zm24 3h8v17h-8z"/>
        <path fill="#152b43" d="M0 69h220v15H0z"/>
        <path fill="#37617b" d="M12 74h67v1H12zm28 6h41v1H40zm54-9h18v1H94zm100 4h23v1h-23z"/>
        <path fill="#fc985a" d="M105 79h89v1h-89zm18 3h21v1h-21zm50-6h30v1h-30z"/>
        ${weather.id === "fair" ? '<use href="#nmLantern" x="93" y="12"/><use href="#nmLantern" x="73" y="9"/><use href="#nmLantern" x="211" y="3"/>' : ""}
        ${weather.id === "rain" ? '<rect width="220" height="78" fill="url(#nmRain)" opacity=".5"/>' : ""}
        <path fill="#452338" d="M112 24h71v53h-71z"/>
        <path fill="#ffd086" d="M117 32h61v27h-61z"/>
        <path fill="#e48a52" d="M117 32h61v8h-61zm1 9h2v16h-2zm57 0h2v16h-2z"/>
        <path fill="#432938" d="M140 56V45h2v-4h12v4h3v11h3v6h-23v-6z"/>
        <path fill="#ffc186" d="M142 46h13v6h-2v2h-9v-2h-2z"/>
        <path fill="#352530" d="M144 47h2v3h-2zm7 0h2v3h-2zm-4 4h3v1h-3z"/>
        <path fill="#fff0cf" d="M140 43h17v2h-17zm3 12h2v2h7v-2h2v5h-11z"/>
        <path fill="#dd493c" d="M147 42h3v4h-3z"/>
        <path fill="#582638" d="M108 25v-5h5v-6h70v6h5v5h4v11h-88V25z"/>
        <path fill="url(#nmStripes)" d="M106 27h4v-6h5v-5h66v5h5v6h4v7h-84z"/>
        <path fill="#933435" opacity=".33" d="M106 28h84v6h-84z"/>
        <path fill="#fff6c1" d="M106 27h84v1h-84z"/>
        <use href="#nmLantern" x="111" y="34"/><use href="#nmLantern" x="183" y="34"/>
        <path fill="#d3663e" d="M116 61h63v13h-63z"/>
        <path fill="#9c4036" d="M116 63h63v3h-63zm2 6h59v2h-59z"/>
        <path fill="#ffe396" d="M109 59h77v3h-77z"/>
        <path fill="#67627a" d="M121 49h15v10h-15z"/>
        <path fill="#fff1ca" d="M120 49h17v2h-17zm3 3h3v5h-3z"/>
        <path class="nm-steam" fill="#fff7cd" d="M125 48v-3h-1v-3h2v3h1v3zm5 0v-4h2v4z"/>
        <use href="#nmBowl" x="161" y="52"/>
      </svg>
      <div class="nm-sign">
        <span>${nightName(n)} / 5</span>
        <h2>${weatherName(weather.id)}</h2>
        <div>${fmt("nightmarket.footfall", { n: weather.visitors }, "{n} 人来逛")}</div>
        <div>${fmt("nightmarket.weather", { delta: (shift > 0 ? "+" : "") + money(shift) }, "每人预算 {delta}")}</div>
        ${bonus ? `<strong>${t("nightmarket.bonus", "口碑 +¥1")}</strong>` : ""}
      </div>
    </section>`;
  }

  function customers({ queue }) {
    const statuses = {
      pass: t("nightmarket.pass", "嫌贵"),
      empty: t("nightmarket.empty", "售罄"),
      sold: t("nightmarket.sold", "买到"),
    };
    return `<section class="q-panel nm-queue">
      <h3>${t("nightmarket.queue", "今晚的队伍与预算")}</h3>
      ${finished() ? "" : `<p>${reviewing ? t("nightmarket.known", "来过的顾客，下次会直接显示当晚预算。") :
        t("nightmarket.estimate", "每人最多买一碗。顾客的预算已考虑天气和口碑。第一次来店时，你只能看到预算范围。")}</p>`}
      <ol>${queue.map((row, i) => `<li>
        <small>${i + 1}</small>
        <span title="${esc(guests[row.id].name)}">${esc(guests[row.id].name)}</span>
        <b>${reviewing ? money(row.budget) : range(row.low, row.high, money)}</b>
        ${reviewing ? `<em class="nm-${row.status}">${statuses[row.status]}</em>` : ""}
      </li>`).join("")}</ol>
    </section>`;
  }

  function goal() {
    const net = total(market);
    return `<div class="nm-row nm-goal">
      <span>${t("nightmarket.target", "五晚净利目标")}</span><b>${money(net)} / ${money(TARGET)}</b>
    </div>
    <div class="nm-track" aria-hidden="true"><div style="width:${Math.min(100, Math.max(0, net * 100 / TARGET))}%"></div></div>`;
  }

  function updatePreview() {
    const { low, high, min, max } = forecast(preview(market), stock, price);
    const count = fmt("nightmarket.bowls", { n: stock }, "{n} 碗");
    board.querySelector("#marketStockValue").textContent = count;
    board.querySelector("#marketPriceValue").textContent = money(price);
    board.querySelector("#marketStock").setAttribute("aria-valuetext", count);
    board.querySelector("#marketPrice").setAttribute("aria-valuetext", money(price));
    board.querySelector("#marketCost").textContent = money(expense(stock));
    board.querySelector("#marketDemand").textContent = fmt("nightmarket.guests", { n: range(low, high) }, "{n} 人");
    board.querySelector("#marketNet").textContent = range(min, max, money);
  }

  function planner() {
    return `${goal()}
      <h2 tabindex="-1" class="nm-focus">${t("nightmarket.plan", "今晚的热汤面")}</h2>
      <p>${t("nightmarket.cost", "每碗成本 ¥4，摊租每晚 ¥6。当天剩下的面不能留到明天。")}</p>
      <label for="marketStock" class="nm-row">${t("nightmarket.stock", "备多少碗")} <b id="marketStockValue"></b></label>
      <input type="range" id="marketStock" min="1" max="${BASE.length}" value="${stock}">
      <label for="marketPrice" class="nm-row">${t("nightmarket.price", "每碗卖多少")} <b id="marketPriceValue"></b></label>
      <input type="range" id="marketPrice" min="${MIN_PRICE}" max="${MAX_PRICE}" value="${price}">
      <div class="nm-slip" aria-live="polite" aria-atomic="true">
        <div class="nm-row">${t("nightmarket.outlay", "食材和摊租")} <b id="marketCost"></b></div>
        <div class="nm-row">${t("nightmarket.willing", "愿意买单")} <b id="marketDemand"></b></div>
        <div class="nm-row nm-total">${t("nightmarket.net", "预计今晚净利")} <b id="marketNet"></b></div>
      </div>
      ${market.nights.length + 1 < market.schedule.length ?
        `<p>${t("nightmarket.rule", "卖出至少 5 碗，明晚每位顾客的预算增加 ¥1。")}</p>` : ""}
      <button type="button" class="q-btn primary" id="marketOpen">${t("nightmarket.open", "开张卖面")}</button>`;
  }

  function verdict() {
    const net = total(market);
    if (!finished()) return t("nightmarket.review", "收摊结账");
    return net >= TARGET ? t("nightmarket.win", "五晚达标，招牌打响了！") :
      fmt("nightmarket.loss", { gap: money(TARGET - net) }, "五晚收摊，离目标还差 {gap}");
  }

  function receipt(night) {
    const { price, stock, sold, profit } = night;
    const best = bestPlan(night);
    const missed = night.queue.filter(row => row.status === "empty").length;
    return `${goal()}
      <h2 tabindex="-1" class="nm-focus" ${finished() ? 'id="marketFinal"' : ""}>${verdict()}</h2>
      <p>${fmt("nightmarket.served", { sold, waste: stock - sold, missed }, "售出 {sold} 碗，剩下 {waste} 碗，有 {missed} 人想买时已卖完。")}</p>
      <div class="nm-slip">
        <div class="nm-row">${t("nightmarket.income", "营业额")} <b>${sold} × ${money(price)} = ${money(sold * price)}</b></div>
        <div class="nm-row">${t("nightmarket.outlay", "食材和摊租")} <b>${stock} × ¥4 + ¥6 = ${money(expense(stock))}</b></div>
        <div class="nm-row nm-total">${t("nightmarket.profit", "今晚净利")} <b>${money(profit)}</b></div>
      </div>
      <p>${profit === best.profit ? t("nightmarket.best", "按今晚的实际预算，你已赚到单晚最高净利。") :
        fmt("nightmarket.tip", { stock: best.stock, price: money(best.price), extra: money(best.profit - profit) },
          "只看今晚，备 {stock} 碗、每碗卖 {price}，可以多赚 {extra}。")}</p>
      ${finished() ?
        `<button type="button" class="q-btn primary" id="marketReplay">${t("nightmarket.again", "再开一摊")}</button>` :
        `<p>${sold >= BONUS_SALES ? t("nightmarket.earned", "口碑传开了！明晚每位顾客的预算增加 ¥1。") :
          t("nightmarket.missed", "今晚销量不足 5 碗，明晚没有口碑加成。")}</p>
        <button type="button" class="q-btn primary" id="marketNext">${t("nightmarket.next", "准备下一晚")}</button>`}
    `;
  }

  function record(night) {
    return fmt("nightmarket.record", { stock: night.stock, sold: night.sold, price: money(night.price) },
      "备 {stock} 碗 · 卖出 {sold} 碗 · 单价 {price}");
  }

  function ledger() {
    if (!market.nights.length) return "";
    return `<section class="q-panel nm-ledger">
      <h3>${t("nightmarket.ledger", "摊主账本")}</h3>
      ${market.nights.map((night, i) => `<div>
        <span>${nightName(i + 1)} · ${weatherName(night.weather.id)}</span>
        <span>${record(night)}</span>
        <b>${money(night.profit)}</b>
      </div>`).join("")}
    </section>`;
  }

  function summary() {
    if (!market.nights.length) return "";
    return [
      `${t("nightmarket.target", "五晚净利目标")}  ${money(total(market))} / ${money(TARGET)}`,
      ...market.nights.map((night, i) =>
        [nightName(i + 1), weatherName(night.weather.id), record(night), money(night.profit)].join(" · ")),
      finished() ? verdict() : "",
    ].join("\n").trim();
  }

  function render() {
    const plan = reviewing ? market.nights.at(-1) : preview(market);
    board.innerHTML = `<div class="nm-board">
      ${scene(plan, market.nights.length + (reviewing ? 0 : 1))}
      <section class="q-panel nm-plan">${reviewing ? receipt(plan) : planner()}</section>
      ${customers(plan)}
      ${ledger()}
    </div>`;
    if (!reviewing) {
      board.querySelector("#marketStock").oninput = e => { stock = e.target.valueAsNumber; updatePreview(); };
      board.querySelector("#marketPrice").oninput = e => { price = e.target.valueAsNumber; updatePreview(); };
      board.querySelector("#marketOpen").onclick = () => {
        market = openStall(market, stock, price);
        reviewing = true;
        render();
        board.querySelector(".nm-focus").focus();
      };
    } else if (!finished()) {
      board.querySelector("#marketNext").onclick = () => {
        reviewing = false;
        render();
        board.querySelector(".nm-focus").focus();
      };
    } else {
      board.querySelector("#marketReplay").onclick = () => window.GAWorldQuick.redeal();
    }
    if (!reviewing) updatePreview();
  }

  window.GAWorldQuick.register({
    id: "nightmarket", size: BASE.length, start, render, summary,
    inProgress: () => market.nights.length > 0 && !finished(),
  });
})();
