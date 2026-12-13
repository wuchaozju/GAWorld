/* The seating clues are about this fictional dinner, never a real social graph. */
(() => {
  "use strict";

  // Every set describes the table 0,1,2,3,4,5 clockwise. No clue is redundant.
  // Assign residents and pick a scramble separately, so seat numbers are never clues.
  const sets = [
    [[1,2,"near"], [0,1,"offset"], [2,5,"apart"], [2,4,"gap"], [3,5,"gap"]],
    [[0,4,"gap"], [0,1,"near"], [2,3,"near"], [1,3,"gap"], [2,5,"apart"]],
    [[0,3,"apart"], [1,5,"gap"], [1,4,"across"], [3,5,"apart"], [1,2,"near"]],
    [[2,4,"apart"], [1,4,"across"], [3,5,"offset"], [1,3,"apart"], [0,5,"offset"]],
    [[1,2,"near"], [1,4,"apart"], [2,5,"across"], [1,3,"offset"], [0,4,"apart"]],
    [[1,4,"across"], [0,5,"offset"], [2,4,"apart"], [1,3,"gap"], [0,2,"offset"]],
  ];
  // All 12 starting shapes that take three swaps, up to rotation and reflection.
  const starts = [
    "013524", "014253", "023514", "024135", "024513", "025134",
    "025143", "025413", "031425", "032514", "035124", "035214",
  ];
  const rules = {
    near: d => d === 1,
    gap: d => d === 2,
    across: d => d === 3,
    apart: d => d !== 1,
    offset: d => d !== 3,
  };
  function meets(order, [a, b, kind]) {
    const apart = Math.abs(order.indexOf(a) - order.indexOf(b));
    return rules[kind](Math.min(apart, order.length - apart));
  }

  function shuffle(items, random) {
    const copy = items.slice();
    for (let i = copy.length - 1; i > 0; i--) {
      const j = Math.floor(random() * (i + 1));
      [copy[i], copy[j]] = [copy[j], copy[i]];
    }
    return copy;
  }

  function deal(random) {
    const pick = array => array[Math.floor(random() * array.length)];
    const target = shuffle([0, 1, 2, 3, 4, 5], random);
    const order = Array.from(pick(starts), index => target[index]);
    const clues = shuffle(pick(sets), random).map(([a, b, kind]) => [target[a], target[b], kind]);
    return { target, clues, order, history: [], hints: 0, hint: null, won: false };
  }

  function swap(order, a, b) {
    const next = order.slice();
    [next[a], next[b]] = [next[b], next[a]];
    return next;
  }

  // For a fixed target, each swap puts a misplaced guest in their own seat
  // and splits one permutation cycle. Choose the shortest of the 12 equivalents.
  function shortestPath(order, target) {
    let best;
    for (const ring of [target, target.slice().reverse()]) {
      for (let offset = 0; offset < ring.length; offset++) {
        const path = [];
        let seats = order;
        for (let i = 0; i < ring.length; i++) {
          const j = seats.indexOf(ring[(i + offset) % ring.length]);
          if (i === j) continue;
          seats = swap(seats, i, j);
          path.push([i, j]);
        }
        if (!best || best.length > path.length) best = path;
      }
    }
    return best;
  }

  function move(state, a, b) {
    if (state.won || a === b) return;
    state.history.push(state.order);
    state.order = swap(state.order, a, b);
    state.hint = null;
    state.won = state.clues.every(clue => meets(state.order, clue));
  }

  function ask(state) {
    if (state.won || state.hint) return;
    state.hint = shortestPath(state.order, state.target)[0];
    state.hints++;
  }

  function undo(state) {
    if (!state.won && state.history.length) {
      state.order = state.history.pop();
      state.hint = null;
    }
  }

  function score(state) {
    return Math.max(0, 100 - Math.max(0, state.history.length - 3) * 5 - state.hints * 10);
  }

  if (typeof module === "object" && module.exports) {
    module.exports = { sets, starts, meets, deal, move, ask, undo, shortestPath, score };
    return;
  }

  const { t, fmt, esc, register, redeal } = window.GAWorldQuick;
  const board = document.getElementById("gameBoard");
  let guests, state, selected;

  function start({ residents, random }) {
    state = deal(random);
    guests = residents;
    selected = null;
  }

  // A stable letter and a pixel portrait distinguish guests with the same name.
  const tag = id => "ABCDEF"[id];
  const name = id => tag(id) + " · " + guests[id].name;

  function portrait(id) {
    const hair = ["#293640", "#633552", "#eee4ce", "#392942", "#a54833", "#184659"][id];
    const skin = ["#ffd7a4", "#bd7652", "#ecaa7d", "#ffd1a7", "#f5bd90", "#b97851"][id];
    const style = [
      "M3 9V4h2V2h9V1h2v5h-1v4h-2V6h-3v1H5v2z",
      "M1 13V7h2V4h2V2h8v2h2v2h2v8h-3v-4h-1V7h-3V5H8v2H5v4H4v2z",
      "M3 9V4h1V3h2V2h6v1h3v6h-2V6h-2V5H7v1H5v3z",
      "M3 10V4h2V2h8v2h2v6h-2V7H8V5H7v2H5v3zM6 0h5v3H6z",
      "M2 13V6h1V4h2V2h8v2h2v2h1v7h-3V7h-1V5h-1v2H5v6z",
      "M2 9V5h2V3h2V1h3v1h3v1h2v2h2v4h-3V6H5v3z",
    ][id];
    return `<svg class="seat-face" aria-hidden="true" viewBox="0 0 18 18" shape-rendering="crispEdges">
      <path fill="#172f38" d="M1 18v-3h2v-2h12v2h2v3z"/>
      <path fill="var(--guest)" d="M2 18v-3h2v-1h10v1h2v3z"/>
      <path fill="${skin}" d="M4 4h10v5h1v2h-2v1h-2v2h-1v1H8v-1H7v-2H5v-1H3V9h1z"/>
      <path fill="${hair}" d="${style}"/>
      <path fill="#282c36" d="M6 8h1v2H6zm5 0h1v2h-1zm-3 3h2v1H8z"/>
      ${id === 2 || id === 5 ? '<path fill="none" stroke="#243844" d="M5 8h3v2H5zm5 0h3v2h-3zm-2 1h2"/>' : ""}
    </svg>`;
  }

  function dinner() {
    // Stepped walnut table, six porcelain bowls and a steaming hotpot.
    return `<svg class="seat-scene" viewBox="0 0 160 128" shape-rendering="crispEdges" aria-hidden="true">
      <defs>
        <path id="seatRim" d="M68 24h24v3h8v4h6v5h6v6h4v8h3v8h2v12h-2v8h-3v8h-4v6h-6v5h-6v4h-8v3H68v-3h-8v-4h-6v-5h-6v-6h-4v-8h-3v-8h-2V58h2v-8h3v-8h4v-6h6v-5h6v-4h8z"/>
        <g id="seatDish">
          <path fill="#b97448" d="M-5 -3H5v8H3v2h-6V5h-2z"/>
          <path fill="#fff5cf" d="M-3 -5h6v1h2v8H3v1h-6V4h-2v-8h2z"/>
          <path fill="#81bebe" d="M-2 -3h4v1h1v4H2v1h-4V2h-1v-4h1z"/>
          <path fill="#f5fbdf" d="M-2 -2h4v4h-4z"/>
          <path fill="#7e412f" d="M7 -5h1V6H7zm2 0h1V6H9z"/>
        </g>
      </defs>
      <use href="#seatRim" y="4" fill="#123834" opacity=".45"/>
      <use href="#seatRim" y="2" fill="#692f28"/>
      <use href="#seatRim" fill="#99432c"/>
      <use href="#seatRim" transform="translate(4 3.2) scale(.95)" fill="#ffca79"/>
      <use href="#seatRim" transform="translate(8 6.4) scale(.9)" fill="#ce7c45"/>
      <use href="#seatRim" transform="translate(10 8) scale(.875)" fill="#f0a95d"/>
      <path fill="#ffd78f" opacity=".44" d="M58 43h44v1H58zM47 53h64v1H47zM45 63h70v1H45zM47 73h66v1H47zM55 83h50v1H55z"/>
      <use href="#seatDish" x="55" y="64"/><use href="#seatDish" x="104" y="64"/>
      <use href="#seatDish" x="66" y="42"/><use href="#seatDish" x="92" y="42"/>
      <use href="#seatDish" x="66" y="86"/><use href="#seatDish" x="92" y="86"/>
      <path fill="#723f34" d="M67 58h26v4h3v7h-4v5h-5v3H73v-3h-5v-5h-4v-7h3z"/>
      <path fill="#204957" d="M70 55h4v-2h12v2h4v3h3v10h-3v4h-5v2H75v-2h-5v-4h-3V58h3z"/>
      <path fill="#fff4ce" d="M71 56h4v-2h10v2h4v3h2v7h-2v3h-5v1h-8v-1h-5v-3h-2v-7h2z"/>
      <path fill="#dd5938" d="M73 58h3v-2h8v2h3v2h2v5h-2v2H73v-2h-2v-5h2z"/>
      <path fill="#ffe892" d="M74 60h4v3h-4zm8 4h3v2h-3zm2-5h2v2h-2z"/>
      <path fill="#75b547" d="M77 65h3v2h-3zm4-5h2v2h-2zM73 63h2v2h-2z"/>
      <path class="seat-steam" fill="#fffbd6" d="M76 54v-4h-2v-5h2v5h2v4zm5-3v-5h2v-4h2v4h-2v5z"/>
    </svg>`;
  }

  function clueText([a, b, kind]) {
    const params = { a: name(a), b: name(b) };
    switch (kind) {
      case "near": return fmt("seating.near", params, "{a} 和 {b} 要挨着坐");
      case "gap": return fmt("seating.gap", params, "{a} 和 {b} 中间隔一位");
      case "across": return fmt("seating.across", params, "{a} 和 {b} 要坐正对面");
      case "apart": return fmt("seating.apart", params, "{a} 和 {b} 不能挨着坐");
      case "offset": return fmt("seating.offset", params, "{a} 和 {b} 不能坐正对面");
    }
  }

  function seat(id, i) {
    return `<button type="button" data-seat="${i}" data-guest="${id}"
        title="${esc(name(id))}" aria-pressed="${selected === i}" ${state.won ? "disabled" : ""}
        aria-description="${esc(t("seating.clockwise", "顺时针座次"))} ${i + 1}"
        class="seat-guest${state.hint?.includes(i) ? " is-hint" : ""}">
      ${portrait(id)}
      <span class="seat-label"><b>${tag(id)}</b><bdi>${esc(guests[id].name)}</bdi></span>
    </button>`;
  }

  function clueRow(clue) {
    const ok = meets(state.order, clue);
    const related = selected !== null && (clue[0] === state.order[selected] || clue[1] === state.order[selected]);
    const status = ok ? t("seating.ok", "已满足") : t("seating.open", "未满足");
    return `<li class="seat-clue${ok ? " is-met" : ""}${related ? " is-related" : ""}">
      <span class="seat-check" role="img" aria-label="${esc(status)}">${ok ? "✓" : ""}</span>
      <span>${esc(clueText(clue))}</span>
    </li>`;
  }

  function progress() {
    return fmt("seating.stats", { moves: state.history.length, hints: state.hints },
      "换座 {moves} 次 · 提示 {hints} 次");
  }

  function result() {
    return fmt("seating.result", { score: score(state) }, "全员入座！得分 {score}");
  }

  function instruction() {
    if (state.won) return result();
    if (selected !== null) {
      return fmt("seating.pick", { guest: name(state.order[selected]) }, "已选 {guest}，再选一位换座");
    }
    if (state.hint) {
      const [a, b] = state.hint.map(i => tag(state.order[i]));
      return fmt("seating.suggest", { a, b }, "试试交换 {a} 和 {b} 的座位");
    }
    return t("seating.how", "依次点选两人换座，让五条线索都成立。");
  }

  function summary() {
    return [
      state.won ? result() : t("seating.ongoing", "尚未完成"),
      progress(),
      t("seating.clockwise", "顺时针座次"),
      state.order.map(name).join(" → "),
      ...state.clues.map(c => (meets(state.order, c) ? "✓ " : "○ ") + clueText(c)),
    ].join("\n");
  }

  function render() {
    const count = state.clues.filter(c => meets(state.order, c)).length;
    board.innerHTML = `<div class="seat-game">
      <div class="seat-stage">
        <div class="seat-table">${dinner()}${state.order.map(seat).join("")}</div>
        <div class="seat-notice" ${state.won ? 'id="seatingWon"' : ""}>
          ${esc(instruction())}
        </div>
      </div>
      <div class="q-panel seat-panel">
        <div class="seat-heading">
          <h2>${t("seating.clues", "入座线索")}</h2>
          <strong>${count} / 5</strong>
        </div>
        <ul>${state.clues.map(clueRow).join("")}</ul>
        <div class="seat-bottom">
          <b>${progress()}</b>
          <div class="seat-actions">
            ${state.won
              ? `<button type="button" class="q-btn primary" id="seatingNext">${t("seating.next", "再摆一桌")}</button>`
              : `<button type="button" class="q-btn" id="seatingUndo" ${!state.history.length ? "disabled" : ""}>
                  ${t("seating.undo", "撤销")}
                </button>
                <button type="button" class="q-btn" id="seatingHint" ${state.hint ? "disabled" : ""}>
                  ${t("seating.hint", "提示 −10")}
                </button>`}
          </div>
        </div>
        <p>${t("seating.scoring", "满分 100 分。前三次换座不扣分，之后每换一次扣 5 分。每次提示扣 10 分，撤销换座不会退还提示分。")}</p>
      </div>
    </div>`;

    const seats = board.querySelectorAll("[data-seat]");
    seats.forEach((item, i) => item.addEventListener("click", () => {
      if (selected === null) selected = i;
      else {
        move(state, selected, i);
        selected = null;
      }
      update(`[data-seat="${i}"]`);
    }));

    board.querySelector("#seatingHint")?.addEventListener("click", () => {
      ask(state);
      selected = null;
      update(".is-hint");
    });
    board.querySelector("#seatingUndo")?.addEventListener("click", () => {
      undo(state);
      selected = null;
      update(state.history.length ? "#seatingUndo" : "[data-seat]");
    });
    board.querySelector("#seatingNext")?.addEventListener("click", () => redeal());
  }

  function update(focus) {
    const previous = new Map(Array.from(board.querySelectorAll("[data-guest]"),
      item => [item.dataset.guest, item.getBoundingClientRect()]));
    render();
    board.querySelector(state.won ? "#seatingNext" : focus)?.focus({ preventScroll: true });
    const status = document.getElementById("quickLive");
    if (status) status.textContent = [instruction(), progress(), board.querySelector(".seat-heading").innerText].join(" · ");
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    for (const item of board.querySelectorAll("[data-guest]")) {
      const from = previous.get(item.dataset.guest);
      const to = item.getBoundingClientRect();
      const dx = from.x - to.x, dy = from.y - to.y;
      if (dx || dy) {
        item.animate([{ translate: `${dx}px ${dy}px` }, { translate: "0px 0px" }],
          { duration: 280, easing: "ease-out" });
      }
    }
  }

  register({ id: "seating", size: 6, start, render, summary,
    inProgress: () => !state.won && (state.history.length > 0 || state.hints > 0) });
})();
