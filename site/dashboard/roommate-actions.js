// Shared assignment picker for the live roster and apartment furniture.
(function () {
  "use strict";

  const label = (key, fallback) => typeof __ === "function" ? __("roommate.action" + key, fallback) : fallback;
  function format(key, args, fallback) {
    const full = "roommate.action" + key;
    const value = typeof __f === "function" ? __f(full, args) : full;
    return value === full ? fallback.replace(/\{(\w+)\}/g, (_, k) => String(args[k])) : value;
  }
  const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);

  const rooms = new Map([
    ["kitchen", "厨房"], ["living", "客厅"], ["study", "书房"], ["balcony", "阳台"],
    ["bath", "卫生间"], ["hallway", "走廊"], ["master", "主卧"], ["second", "次卧①"],
    ["third", "次卧②"], ["fourth", "次卧③"], ["fifth", "次卧④"],
  ]);
  const activities = new Map([
    ["看电视", ["TV", "living"]], ["追剧", ["Series", "living"]], ["健身", ["Exercise", "living"]],
    ["刷短视频", ["Videos", "living"]], ["打电话", ["Call", "living"]], ["打电话给家人", ["Family", "living"]],
    ["跟宠物玩", ["Pet", "living"]], ["打扫房间", ["Clean", "living"]],
    ["看书", ["Read", "study"]], ["写日记", ["Journal", "study"]], ["处理工作邮件", ["Mail", "study"]],
    ["画一会儿画", ["Draw", "study"]], ["练琴", ["Practice", "study"]],
    ["泡茶", ["Tea", "kitchen"]], ["做早餐", ["Breakfast", "kitchen"]], ["吃早餐", ["EatBreakfast", "kitchen"]],
    ["做午餐", ["Lunch", "kitchen"]], ["吃午餐", ["EatLunch", "kitchen"]],
    ["做晚餐", ["Dinner", "kitchen"]], ["吃晚餐", ["EatDinner", "kitchen"]],
    ["拿饮料", ["Drink", "kitchen"]], ["帮忙备菜", ["Help", "kitchen"]],
    ["洗手", ["Hands", "kitchen"]], ["洗碗", ["Dishes", "kitchen"]],
    ["洗澡", ["Shower", "bath"]], ["洗衣服", ["Wash", "bath"]],
    ["下楼散步", ["Walk", "balcony"]], ["晾衣服", ["Dry", "balcony"]],
    ["午睡", ["Nap"]], ["睡前阅读", ["BedRead"]], ["发呆", ["Rest"]],
    ["睡觉", ["Sleep"]], ["看窗外", ["Window"]],
  ]);
  const shared = ["看电视", "泡茶", "看书", "健身", "画一会儿画", "下楼散步"];
  const individual = ["做晚餐", "帮忙备菜", "拿饮料", "看电视", "看书", "泡茶", "打电话", "晾衣服", "午睡", "睡前阅读"];
  const automated = new Set(["睡觉", "洗碗", "洗手", "打扫房间"]);

  function roomLabel(room, session) {
    if (rooms.has(room)) return label("Room_" + room, rooms.get(room));
    return session?.rooms?.find(r => r.id === room)?.label || room || "";
  }

  function activityLabel(activity) {
    const entry = activities.get(activity);
    return entry ? label(entry[0], activity) : activity || "";
  }

  function moodLabel(mood) {
    if (mood >= .6) return label("Happy", "兴高采烈");
    if (mood >= .2) return label("Good", "心情不错");
    if (mood >= -.2) return label("Calm", "平平淡淡");
    if (mood >= -.6) return label("Low", "有点低落");
    return label("Sad", "情绪崩溃");
  }

  function minutes(n) {
    return format("Minutes", { n }, "{n} 分钟");
  }

  function taskNote(person, promises) {
    const notes = [];
    if (person.activity !== "做晚餐" && person.dinner_remaining > 0) {
      notes.push(format("DinnerPaused", { n: person.dinner_remaining }, "晚餐暂停，还需 {n} 分钟"));
    }
    const promise = promises.find(p => p.owner_id === person.agent_id && p.status !== "done");
    if (promise?.status === "pending") notes.push(label("Promised", "已答应洗碗"));
    if (promise?.status === "paused") notes.push(format("DishesPaused", { n: promise.remaining }, "洗碗暂停，还需 {n} 分钟"));
    if (promise?.status === "washing" && person.activity_remaining == null) notes.push(minutes(promise.remaining));
    return notes.join(" · ");
  }

  const cooking = person => person.activity === "做晚餐" && person.room === "kitchen" &&
    (person.activity_remaining ?? person.dinner_remaining ?? 1) > 0;

  function available(session, requested) {
    return [...new Set(requested)].filter(a => activities.has(a) && !automated.has(a) &&
      (a !== "帮忙备菜" || session.residents.some(cooking)));
  }

  // A private activity targets that resident's bedroom. For furniture, respect
  // the clicked room. The server still validates each individual instruction.
  function plan(session, mode, activity, selected) {
    const people = session.residents.filter(p => selected.has(p.agent_id));
    const group = mode.group;
    if (session.finished || !available(session, mode.options).includes(activity) ||
        (group ? people.length < 2 : people.length !== 1) ||
        (activity === "帮忙备菜" && people.some(cooking))) return null;
    const room = mode.room || activities.get(activity)[1] || people[0].bedroom;
    return { agentIds: people.map(p => p.agent_id), command: { activity, room } };
  }

  if (typeof module === "object" && module.exports) {
    module.exports = { available, plan, taskNote, shared, individual, moodLabel, roomLabel, activityLabel };
    return;
  }

  function create({ host, onOpen, onClose, onAssign }) {
    let session, mode, activity, busy = false;
    const selected = new Set();
    const dialog = document.createElement("dialog");
    dialog.id = "rActionDialog";
    dialog.setAttribute("aria-labelledby", "rActionTitle");
    dialog.setAttribute("aria-describedby", "rActionNote");
    document.body.append(dialog);

    function nameOf(person) {
      const duplicate = session.residents.some(p => p.agent_id !== person.agent_id && p.name === person.name);
      return duplicate ? person.name + " #" + person.agent_id : person.name;
    }

    function card(person) {
      const name = nameOf(person);
      const remaining = person.activity_remaining > 0 ? " · " + minutes(person.activity_remaining) : "";
      const status = roomLabel(person.room, session) + " · " + activityLabel(person.activity) + remaining;
      const note = taskNote(person, session.dish_promises || []);
      const mood = person.mood ?? 0;
      const tone = mood < -.2 ? "low" : mood >= .2 ? "high" : "calm";
      return `<button class="ra-card" type="button" aria-haspopup="dialog"
          data-agent-id="${esc(person.agent_id)}" ${session.finished ? "disabled" : ""}>
        <span class="ra-initial" aria-hidden="true">${esc(Array.from(person.name || "?")[0])}</span>
        <span class="ra-name" title="${esc(name)}">${esc(name)}</span>
        <span class="ra-mood ra-${tone}">${esc(moodLabel(mood))}</span>
        <span class="ra-place">${esc(status)}</span>
        ${note ? `<span class="ra-note">${esc(note)}</span>` : ""}
      </button>`;
    }

    function render(next) {
      if (mode && (next.id !== session.id || next.finished)) close();
      session = next;
      const { residents, finished } = session;
      const focused = host.contains(document.activeElement) ? document.activeElement : null;
      host.innerHTML = `<div class="ra-head">
        <h3>${esc(label("Roster", "室友动态"))}</h3>
        <button type="button" id="rGroupBtn" aria-haspopup="dialog" ${finished ? "disabled" : ""}>
          <svg aria-hidden="true" viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.5"/>
            <path d="M2 20v-1a6 6 0 0 1 6-6h2a6 6 0 0 1 6 6v1M16 5a3 3 0 0 1 0 6m2 3a5 5 0 0 1 4 5v1"/></svg>
          ${esc(label("Together", "一起活动"))}
        </button></div>
        <div class="ra-list" data-count="${residents.length}">${residents.map(card).join("")}</div>`;
      if (focused) {
        const buttons = Array.from(host.querySelectorAll("button"));
        buttons.find(b => b.dataset.agentId === focused.dataset.agentId)?.focus({ preventScroll: true });
      }
      if (dialog.open && !busy) renderDialog();
    }

    function renderDialog() {
      const previous = document.activeElement;
      const options = available(session, mode.options);
      if (!options.includes(activity)) activity = options[0];
      const title = mode.group ? label("Together", "一起活动") : label("Arrange", "安排活动");
      const room = mode.room || activities.get(activity)?.[1];
      const destination = room ? roomLabel(room, session) : label("Bedroom", "自己的卧室");
      const note = mode.group
        ? label("GroupNote", "为选中的室友安排同一项活动，会中断他们现在的事。碰面后是否聊天由室友决定。")
        : label("Note", "新安排会中断当前活动。做晚餐和按约洗碗可以稍后继续。");
      dialog.innerHTML = `<header class="ra-head"><h2 id="rActionTitle">${esc(title)}</h2>
          <b>${esc(destination)}</b></header>
        <fieldset><legend>${esc(label("PickActivity", "做什么"))}</legend>
          <div class="ra-options">${options.map(a => `<button type="button" data-activity="${esc(a)}"
            aria-pressed="${activity === a}">${esc(activityLabel(a))}</button>`).join("")}</div></fieldset>
        <fieldset><legend>${esc(mode.group ? label("PickMany", "谁参加，至少选两人") : label("PickOne", "安排给谁"))}</legend>
          <div class="ra-options ra-people">${session.residents.map(p => {
            const disabled = activity === "帮忙备菜" && cooking(p);
            if (disabled) selected.delete(p.agent_id);
            return `<button type="button" data-agent-id="${esc(p.agent_id)}"
              aria-pressed="${selected.has(p.agent_id)}" ${disabled ? "disabled" : ""}>
              ${esc(nameOf(p))}<small>${esc(activityLabel(p.activity))}</small></button>`;
          }).join("")}</div></fieldset>
        <p id="rActionNote">${esc(note)}</p>
        <div class="ra-footer">
          <button type="button" id="rActionCancel">${esc(label("Cancel", "取消"))}</button>
          <button type="button" id="rAssignBtn" ${plan(session, mode, activity, selected) ? "" : "disabled"}>
            ${esc(label("Apply", "确认安排"))}</button>
        </div>`;
      if (dialog.open && previous) {
        const buttons = Array.from(dialog.querySelectorAll("button"));
        buttons.find(b => b.id ? b.id === previous.id :
          (b.dataset.activity === previous.dataset.activity && b.dataset.agentId === previous.dataset.agentId))
          ?.focus({ preventScroll: true });
      }
    }

    function open(next, chosen) {
      if (busy || mode || !session || session.finished) return;
      const options = available(session, next.options);
      if (!options.length) return;
      mode = next;
      selected.clear();
      for (const id of chosen) selected.add(id);
      const person = session.residents.find(p => selected.has(p.agent_id));
      // A cook cannot be their own prep helper. Keep the tapped card selected.
      activity = mode.group || !person ? options[0] :
        options.find(a => a !== person.activity && !(a === "帮忙备菜" && cooking(person))) || options[0];
      onOpen();
      renderDialog();
      dialog.showModal();
    }

    function close() {
      if (!mode) return;
      const origin = mode.origin;
      mode = null;
      dialog.close();
      onClose();
      // The live roster may have repainted while a command was in flight.
      if (origin) {
        Array.from(host.querySelectorAll("button"))
          .find(b => (b.id || b.dataset.agentId) === origin)?.focus({ preventScroll: true });
      }
    }

    host.addEventListener("click", event => {
      const button = event.target.closest("button");
      if (!button || button.disabled) return;
      if (button.id === "rGroupBtn") {
        open({ group: true, options: shared, origin: button.id }, session.residents.map(p => p.agent_id));
      } else {
        open({ group: false, options: individual, origin: button.dataset.agentId }, [Number(button.dataset.agentId)]);
      }
    });

    dialog.addEventListener("cancel", event => {
      event.preventDefault();
      if (!busy) close();
    });
    dialog.addEventListener("click", async event => {
      const button = event.target.closest("button");
      if (!button || button.disabled || busy || !mode) return;
      if (button.id === "rActionCancel") return close();
      if (button.id === "rAssignBtn") {
        const assignment = plan(session, mode, activity, selected);
        if (!assignment) return;
        busy = true;
        for (const b of dialog.querySelectorAll("button")) b.disabled = true;
        try {
          await onAssign(assignment.agentIds, assignment.command);
        } finally {
          busy = false;
          close();
        }
        return;
      }
      if (button.dataset.activity) activity = button.dataset.activity;
      if (button.dataset.agentId) {
        const id = Number(button.dataset.agentId);
        if (!mode.group) selected.clear();
        if (selected.has(id)) selected.delete(id);
        else selected.add(id);
      }
      renderDialog();
    });

    function furniture({ room, activities }) {
      open({ group: false, room, options: activities }, []);
    }

    return { render, close, furniture };
  }

  window.RoommateActions = { create, roomLabel, activityLabel, moodLabel };
})();
