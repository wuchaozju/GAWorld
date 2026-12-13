// Six alternating investments. Styles are dealt for this game, never inferred from a profile.
(function () {
  "use strict";

  const ROUNDS = 6;
  const GRANT = 10;
  const TARGET = 144;
  const MAX_GAP = 18;
  const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));

  // Trust responds to the player's last action, after the partner has acted this round.
  const styles = [
    { send: v => 6 + 2 * v, repay: (n, v) => n * (1.5 + .2 * v) },
    { send: v => 4 + 2 * v, repay: (n, v) => n * (1 + .2 * v) },
    { send: v => 8 + v, repay: (n, v) => Math.min(n * 1.6, 8 + v) },
  ];

  function deal(random) {
    return { style: Math.floor(random() * styles.length), trust: 0, rounds: [], you: 0, partner: 0 };
  }

  function turn(game) {
    if (game.rounds.length >= ROUNDS) return null;
    const investing = game.rounds.length % 2 === 0;
    // A partner whose trust has been lost still offers a single coin to rebuild it.
    const stake = game.trust < 0 ? 1 : Math.min(GRANT, styles[game.style].send(game.trust));
    const sent = investing ? null : stake;
    return { investing, sent, limit: investing ? GRANT : 3 * sent };
  }

  function play(game, choice) {
    const move = turn(game);
    if (!move || !Number.isInteger(choice) || choice < 0 || choice > move.limit) {
      throw new RangeError("Invalid trust move");
    }
    const { investing } = move;
    const sent = investing ? choice : move.sent;
    const returned = investing ? Math.round(styles[game.style].repay(sent, game.trust)) : choice;
    const investor = GRANT - sent + returned;
    const recipient = 3 * sent - returned;
    const you = investing ? investor : recipient;
    const partner = investing ? recipient : investor;
    const change = investing ? (sent >= 7 ? 1 : sent < 4 ? -1 : 0)
      : (returned * 2 >= 3 * sent ? 2 : returned < sent ? -3 : -1);
    return {
      style: game.style, trust: clamp(game.trust + change, -3, 3),
      rounds: [...game.rounds, { investing, sent, returned, you, partner }],
      you: game.you + you, partner: game.partner + partner,
    };
  }

  function result(game) {
    if (turn(game)) return null;
    const total = game.you + game.partner;
    const gap = Math.abs(game.you - game.partner);
    if (total < TARGET) return "short";
    if (gap > MAX_GAP) return "uneven";
    return total >= 162 && gap <= 4 ? "perfect" : "win";
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { deal, turn, play, result };
    return;
  }

  const { t, fmt, esc, register, redeal } = window.GAWorldQuick;
  const board = document.getElementById("gameBoard");
  const get = id => document.getElementById(id);
  let game, name, choice, revealed;

  function start({ residents, random }) {
    game = deal(random);
    name = residents[0].name;
    revealed = false;
    choice = 5;
  }

  function verdict() {
    switch (result(game)) {
      case "perfect": return t("trust.perfect", "黄金搭档");
      case "win": return t("trust.win", "合作成功");
      case "short": return t("trust.short", "共同收益不足");
      case "uneven": return t("trust.uneven", "分配失衡");
    }
  }

  function strategy() {
    return [
      t("trust.mirror", "互惠派 · 开局愿意平分。信任越高，投入和返还比例越高。"),
      t("trust.patient", "慢热派 · 开局只还本金，信任提高后才会多投、多还。"),
      t("trust.capped", "留底派 · 出手大方，但单次返还最多 11 枚。"),
    ][game.style];
  }

  function recap(row) {
    const { sent, returned, you, partner } = row;
    return fmt("trust.recap", {
      who: row.investing ? t("trust.you", "你") : t("trust.partner", "对方"),
      sent, returned, you, partner,
    }, "{who}投入 {sent}，收回 {returned}。你 +{you}，对方 +{partner}。");
  }

  function summary() {
    if (!game.rounds.length) return "";
    const lines = [
      fmt("trust.summary", { name, you: game.you, partner: game.partner, total: game.you + game.partner },
        "与 {name} 合作，共赚 {total} 枚。你 {you} 枚，对方 {partner} 枚。"),
      ...game.rounds.map((row, i) => (i + 1) + ". " + recap(row)),
    ];
    if (result(game)) lines.push(verdict(), strategy());
    return lines.join("\n");
  }

  // The two banks of the canal face each other. Coin direction follows the current transfer.
  function canal(toRight, showCoins) {
    const person = (partner) => `
      <g transform="${partner ? "translate(142 18) scale(-1 1)" : "translate(18 18)"}">
        <path fill="#173444" d="M5 2h12v2h3v3h2v12h-3v3h-3v2h4v3h2v8h-3v5h-7v-4H9v4H1v-5h2v-3H0V15h2V5h3z"/>
        <path fill="${partner ? "#c5794f" : "#754a45"}" d="M5 4h12v2h3v8H3V7h2zM2 15h4v13H2z"/>
        <path fill="#f9bc85" d="M7 11h4V8h2v3h7v7h-3v2H8v-3H5v-4h2z"/>
        <path fill="#ffe3b7" d="M11 11h9v7h-9z"/>
        <path fill="#173444" d="M11 12h2v3h-2zM17 12h2v3h-2zM14 17h3v1h-3z"/>
        <path fill="#f38c76" d="M8 15h3v2H8z"/>
        <path fill="${partner ? "#f38758" : "#35b798"}" d="M6 23h10v4h4v6H5v-8h1z"/>
        <path fill="#ffe3b7" d="M15 27h5v4h-5zM7 30h3v3H7z"/>
        ${partner ? `
          <path fill="#753f3f" d="M2 9H0V3h2V1h5v2h2v5H6v2z"/>
          <path fill="#ffd369" d="M4 21h14v3H9v5H6v-5H4z"/>` : `
          <path fill="#17736f" d="M1 10V5h3V2h2V1h10v2h3v4h5v3z"/>
          <path fill="#66edbb" d="M4 5h14v2H4zM7 2h7v1H7zM2 7h2v2H2zM6 23h8v2H6z"/>`}
      </g>`;
    return `<svg class="tr-art" viewBox="0 0 160 64" shape-rendering="crispEdges" aria-hidden="true">
      <defs>
        <linearGradient id="trSky" x2="0" y2="1"><stop stop-color="#39618d"/><stop offset="1" stop-color="#f4ae8b"/></linearGradient>
        <g id="trCoin">
          <path fill="#a45129" d="M2 0h6v2h2v6H8v2H2V8H0V2h2z"/>
          <path fill="#f4a93e" d="M2 1h5v1h2v5H7v2H2V7H1V2h1z"/>
          <path fill="#ffee98" d="M2 1h5v1H3v5H1V2h1zM5 3h2v4H5z"/>
        </g>
        <g id="trPier">
          <path fill="#213947" d="M0 52h52v12H0z"/>
          <path fill="#d88351" d="M0 52h52v2H0zM42 54h6v9h-6z"/>
          <path fill="#754c42" d="M0 54h42v3H0zM43 56h3v7h-3z"/>
          <path fill="#192e43" d="M9 52V25H7v-8H5v-2h3v-2h4v2h3v2h-2v8h-2v27z"/>
          <path fill="#ffcd70" d="M8 17h4v6H8z"/><path fill="#fff5bf" d="M9 17h2v5H9z"/>
        </g>
      </defs>
      <path fill="url(#trSky)" d="M0 0h160v40H0z"/>
      <path fill="#ffe8a0" d="M132 4h5v2h2v5h-2v2h-5v-2h-2V6h2zM20 9h1v1h-1zM47 5h1v1h-1zM105 8h1v1h-1z"/>
      <path fill="#f8c3ab" d="M26 15h9v-3h9v2h5v2h5v1H26zM114 12h7V9h7v2h6v2h-20zM90 23h13v1H90z"/>
      <path fill="#625974" d="M0 21h8v4h17v9h13v-8h6v-5h11v10h8v-3h9v10h21v-6h5v-4h6v-6h9v6h6v-5h7v9h18V20h5v-3h7v5h4v18H0z"/>
      <path fill="#344965" d="M0 32h9v3h31v-4h9v5h9v-4h8v6h25v-2h21v-5h9v3h17v-7h10v3h12v11H0z"/>
      <path fill="#ffe09a" d="M46 23h2v2h-2zM51 26h2v2h-2zM61 34h2v2h-2zM106 24h2v3h-2zM115 33h2v3h-2zM151 20h2v2h-2z"/>
      <path fill="#31788a" d="M0 40h160v24H0z"/>
      <path fill="#79c9b5" d="M58 44h6v1h-6zM78 41h12v1H78zM74 52h8v1h-8zM92 55h11v1H92zM63 59h5v1h-5zM86 61h9v1h-9z"/>
      <path fill="#ffc486" d="M100 43h6v1h-6zM98 46h9v1h-9zM101 48h3v1h-3zM56 49h6v1h-6zM53 54h4v1h-4z"/>
      <use href="#trPier"/><use href="#trPier" transform="translate(160 0) scale(-1 1)"/>
      ${person(false)}${person(true)}
      ${showCoins ? `<g transform="${toRight ? "" : "translate(160 0) scale(-1 1)"}">
        <g class="tr-transfer">
          <use href="#trCoin" x="53" y="19"/><use href="#trCoin" x="75" y="10"/><use href="#trCoin" x="97" y="19"/>
          <path fill="#fff5ba" d="M105 30h4v-3h2v6h-6zM69 9h1v5h-1zM67 11h5v1h-5zM90 19h1v3h-1zM89 20h3v1h-3z"/>
        </g>
      </g>` : ""}
    </svg>`;
  }

  function scores(move) {
    const row = revealed ? game.rounds.at(-1) : null;
    const investing = row ? row.investing : move.investing;
    const total = game.you + game.partner;
    const gap = Math.abs(game.you - game.partner);
    const badge = (label, score) => `<div class="tr-score"><span title="${esc(label)}">${esc(label)}</span><b>${score}</b></div>`;
    const goal = (label, n, ok, suffix = "") => `<div class="tr-goal ${ok ? "met" : ""}">
      <span>${esc(label)}</span><strong>${n}${suffix ? `<small>${suffix}</small>` : ""}</strong></div>`;
    return `<div class="q-panel tr-scene">
      ${canal(row ? !investing : investing, !row || row.returned > 0)}
      <div class="tr-scores">
        ${badge(t("trust.you", "你"), game.you)}
        <span class="tr-middle">${esc(t("trust.earnings", "累计赚取"))}</span>
        ${badge(name, game.partner)}
      </div>
      <div class="tr-goals">
        ${goal(t("trust.team", "共同收益"), total, total >= TARGET, " / " + TARGET)}
        ${goal(t("trust.gap", "差距上限") + " " + MAX_GAP, gap, gap <= MAX_GAP)}
      </div>
    </div>`;
  }

  function preview() {
    const move = turn(game);
    if (move.investing) {
      return fmt("trust.hold", { keep: GRANT - choice, receive: 3 * choice },
        "你留下 {keep} 枚，对方收到 {receive} 枚。");
    }
    const projected = play(game, choice);
    return fmt("trust.projection", {
      you: move.limit - choice, partner: GRANT - move.sent + choice,
      gap: Math.abs(projected.you - projected.partner),
    }, "本轮你 +{you}，对方 +{partner}。累计差距将为 {gap} 枚。");
  }

  function controls(move) {
    const title = move.investing ? t("trust.invest", "你要投入多少？") : t("trust.repay", "你要返还多少？");
    const rule = move.investing
      ? t("trust.grant", "你有 10 枚金币。投入的部分会变成 3 倍，再由对方决定还你多少。")
      : fmt("trust.received", { sent: move.sent, amount: move.limit },
          "对方从 10 枚中投入 {sent} 枚，变成了 {amount} 枚。返还后，剩下的都归你。");
    return `<h2 id="trustHeading">${esc(title)}</h2>
      <p>${esc(rule)}</p>
      <div class="tr-picker">
        <button class="q-btn" id="trustLess" type="button" aria-label="${esc(t("trust.less", "减少一枚"))}">−</button>
        <output for="trustAmount"><strong id="trustChoice">${choice}</strong> / ${move.limit}</output>
        <button class="q-btn" id="trustMore" type="button" aria-label="${esc(t("trust.more", "增加一枚"))}">+</button>
      </div>
      <input id="trustAmount" type="range" min="0" max="${move.limit}" value="${choice}" aria-labelledby="trustHeading" aria-describedby="trustPreview">
      <p id="trustPreview">${esc(preview())}</p>
      <button id="trustCommit" class="q-btn primary" type="button">${esc(move.investing
        ? t("trust.send", "确认投入") : t("trust.return", "确认返还"))}</button>`;
  }

  function review(move) {
    const row = game.rounds.at(-1);
    const title = !move ? verdict() : row.investing
      ? fmt("trust.got", { n: row.returned }, "对方还了 {n} 枚")
      : fmt("trust.kept", { n: row.you }, "你留下了 {n} 枚");
    const note = !move ? strategy() : move.investing
      ? t("trust.swap", "下轮换你投资。对方会根据之前的合作情况决定返还多少。")
      : fmt("trust.nextOffer", { n: move.sent }, "下轮对方愿意投 {n} 枚。轮到你决定返还多少了。");
    return `<h2 id="trustHeading" tabindex="-1">${esc(title)}</h2>
      <p class="tr-recap">${esc(recap(row))}</p>
      <p>${esc(note)}</p>
      ${move ? `<button class="q-btn primary" type="button" id="trustNext">${esc(t("trust.next", "下一轮"))}</button>`
        : `<button class="q-btn primary" type="button" id="trustAgain">${esc(t("trust.again", "再玩一局"))}</button>`}`;
  }

  function ledger() {
    const headings = [
      t("trust.round", "轮次"), t("trust.investor", "投资方"), t("trust.sent", "投入"),
      t("trust.returned", "返还"), t("trust.you", "你"), t("trust.partner", "对方"),
    ];
    return `<section class="q-panel tr-log">
      <h2 id="trustHistory">${esc(t("trust.history", "合作记录"))}</h2>
      <p>${esc(t("trust.rules", "两人轮流投资，共 6 轮。多投入、返还至少一半会增进信任。结束时两人合计至少赚到 144 枚金币，且收入相差不超过 18 枚，就能一起获胜。"))}</p>
      ${game.rounds.length ? `<table id="trustLedger" aria-labelledby="trustHistory">
        <thead><tr>${headings.map(col => `<th scope="col">${esc(col)}</th>`).join("")}</tr></thead>
        <tbody>${game.rounds.map((row, i) => `<tr>
          <th scope="row">${i + 1}</th><td>${esc(headings[row.investing ? 4 : 5])}</td>
          <td>${row.sent}</td><td>${row.returned}</td>
          <td>+${row.you}</td><td>+${row.partner}</td></tr>`).join("")}</tbody>
      </table>` : ""}
    </section>`;
  }

  function setChoice(value) {
    const { limit } = turn(game);
    choice = clamp(value, 0, limit);
    const coins = board.querySelector(".tr-transfer");
    if (coins) coins.style.visibility = choice ? "visible" : "hidden";
    get("trustAmount").value = choice;
    get("trustChoice").textContent = choice;
    get("trustPreview").textContent = preview();
    get("trustLess").disabled = choice === 0;
    get("trustMore").disabled = choice === limit;
  }

  function render() {
    const move = turn(game);
    const n = revealed ? game.rounds.length : game.rounds.length + 1;
    board.innerHTML = `<div class="tr-layout">
      ${scores(move)}
      <section class="q-panel tr-decision">
        <div class="tr-step">${esc(fmt("trust.step", { n }, "第 {n} / 6 轮"))}
          <span aria-hidden="true">${Array.from({ length: ROUNDS }, (_, i) => `<i class="${i < n ? "lit" : ""}"></i>`).join("")}</span>
        </div>
        ${revealed ? review(move) : controls(move)}
      </section>
      ${ledger()}
    </div>`;
    if (!revealed) {
      setChoice(choice);
      get("trustAmount").oninput = e => setChoice(e.target.valueAsNumber);
      get("trustLess").onclick = () => setChoice(choice - 1);
      get("trustMore").onclick = () => setChoice(choice + 1);
      get("trustCommit").onclick = () => {
        game = play(game, choice);
        revealed = true;
        render();
        get("trustHeading").focus();
      };
    } else if (move) {
      get("trustNext").onclick = () => {
        revealed = false;
        choice = Math.ceil(move.limit / 2);
        render();
        get("trustAmount").focus();
      };
    } else {
      get("trustAgain").onclick = () => redeal();
    }
  }

  register({ id: "trust", size: 1, start, render, summary,
    inProgress: () => Boolean(game.rounds.length && !result(game)) });
})();
