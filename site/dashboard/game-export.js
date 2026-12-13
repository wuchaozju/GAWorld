
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
(function (root, factory) {
  "use strict";

  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.GAWorldGameExport = api;
  }
}(typeof window !== "undefined" ? window : globalThis, function () {
  "use strict";

  /* 游戏场结果 → Markdown。
   *
   * Every builder takes the same payload the page already holds in memory and
   * returns a string; none touch the DOM, so they run under
   * `node site/dashboard/game-export.test.js`. The browser glue at the bottom
   * (attach/sync) is the only part that needs a page.
   */

  const one = (s) => String(s == null ? "" : s).replace(/\s*\n\s*/g, " ").trim();
  const cell = (s) => one(s).replace(/\|/g, "\\|") || "—";
  const quote = (s) => String(s == null ? "" : s).trim().split("\n").map((l) => "> " + l).join("\n");
  const pct = (x) => Math.round((Number(x) || 0) * 100) + "%";
  const who = (id, name) => `#${id} ${name || ""}`.trim();

  function table(head, rows) {
    return [
      "| " + head.join(" | ") + " |",
      "| " + head.map(() => "---").join(" | ") + " |",
    ].concat(rows.map((r) => "| " + r.map(cell).join(" | ") + " |")).join("\n");
  }

  function counts(map) {
    const ranked = Object.entries(map || {}).sort((a, b) => b[1] - a[1]);
    return ranked.length ? ranked.map(([k, n]) => `${k} ×${n}`).join("、") : "—";
  }

  function stamp(now) {
    const d = now || new Date();
    const p = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }

  function doc(title, meta, sections, now) {
    const head = [`# ${title}`, ""];
    const line = [].concat(meta || [], [`导出时间：${stamp(now)}`]).filter(Boolean);
    return head.concat([line.join(" · "), ""], sections.filter(Boolean).join("\n\n"), [""]).join("\n");
  }

  // -- 说服游戏 -------------------------------------------------------------
  function persuasion(session, now) {
    const name = who(session.agent_id, session.agent_name);
    const settled = session.status === "settled";
    const lines = [`**${name}**（开场答复）\n\n${quote(session.initial_answer)}`];
    (session.messages || []).forEach((m) => {
      lines.push(`**${m.role === "player" ? "你" : name}**\n\n${quote(m.text)}`);
    });
    if (session.final_answer) lines.push(`**${name}**（复问）\n\n${quote(session.final_answer)}`);

    const verdict = settled
      ? [
        `## 结果：${session.outcome === "success" ? "说服成功" : "没说动"}`,
        `- 最初：${one(session.initial_answer)}`,
        `- 复问：${one(session.final_answer)}`,
        session.reason ? `- 裁判：${one(session.reason)}` : "",
      ].filter(Boolean).join("\n")
      : "## 结果\n\n对局尚未结算。";

    return doc(
      "说服游戏",
      [`对手：${name}`, `轮数：${(session.max_turns || 0) - (session.turns_left || 0)}/${session.max_turns}`],
      [`## 问题\n\n${quote(session.question)}`, "## 对话\n\n" + lines.join("\n\n"), verdict],
      now
    );
  }

  // -- 灾害模式 -------------------------------------------------------------
  function disaster(run, now) {
    const d = run.disaster || {};
    const overall = (run.stats || {}).overall || {};
    const perStage = (run.stats || {}).per_stage || [];
    const agents = run.agents || [];
    const missing = (x) => x == null ? "—" : x;
    const helpRate = (x) => x == null ? "—" : pct(x);
    const quality = (x) => x.help_n == null ? "旧版结果：未记录字段有效数，可能包含旧版默认值。" :
      `互助 ${x.helpers}/${x.help_n}（有效互助回答人次）；有效恐慌 ${x.panic_n}；有效主行动 ${x.action_n}；解析失败 ${x.invalid_n || 0}；字段缺失 ${x.partial_n || 0}；容错恢复 ${x.repaired_n || 0}。`;
    const sections = [
      run.summary ? `## 城市简报\n\n${run.summary.trim()}` : "",
      "## 总览\n\n" + [
        `- 平均恐慌：${missing(overall.avg_panic)} / 5`,
        `- 互助率：${helpRate(overall.help_rate)}`,
        `- 反应数：${overall.n == null ? "—" : overall.n} 人次`,
        `- 选择分布：${counts(overall.actions)}`,
        `- ${quality(overall)}`,
      ].join("\n"),
      "## 指标口径\n\n" + Object.values(run.metric_definitions || {
        legacy:"旧版：反应数为居民×阶段人次；互助率为help=true人次/全部反应人次；恐慌为模型角色自报。旧版可能将解析失败补为3分及不互助。"
      }).join("\n\n"),
    ];
    const context = run.context;
    if (context) sections.push("## 地域情境\n\n" + [context.note, `类型：${context.kind}；地域资料来源：${context.source || "未记录"}`, ...(context.sources || []).map(source => typeof source === "string" ? source : [source.title,source.url].filter(Boolean).join(" · ")), ...Object.entries(context.basis || {}).map(([k,v]) => `${k}：${Array.isArray(v) ? v.join("、") : v}`)].join("\n\n"));
    if (run.edges) sections.push("## 社会关系\n\n" + table(["居民A", "居民B", "关系", "关系来源", "渠道"], run.edges.map(e => [e.a,e.b,e.label,e.source,e.channel])) + "\n\nexplicit=种子已有关系；inferred=档案推断；face_to_face=同住址可见接触假设；remote=远程联络。只传播上一阶段消息。种子关系也不是现实关系的验证。");
    perStage.forEach((stage, i) => {
      const rows = agents.map((p) => {
        const r = (p.reactions || [])[i];
        return r ? [who(p.agent_id, p.name), r.valid_action === false ? "未解析" : r.action, r.panic == null ? "—" : `${r.panic}/5`,
          r.help == null ? "—" : r.help ? "是" : "否", r.detail, r.say ? `「${one(r.say)}」` : "",
          (r.secondary_actions || []).join("、"), r.parse_status || "旧版未记录"] : null;
      }).filter(Boolean);
      sections.push([
        `## 第 ${i + 1} 幕`, quote(stage.text || (run.stages || [])[i] || ""),
        `平均恐慌 ${missing(stage.avg_panic)} · 互助率 ${helpRate(stage.help_rate)} · ${counts(stage.actions)}`,
        quality(stage),
        table(["居民", "行动", "恐慌", "顾得上别人", "经过", "原话", "次要行动", "数据状态"], rows),
      ].join("\n\n"));
    });
    if (run.transmissions) sections.push("## 信息传递\n\n" + table(["接收幕", "来自", "传给", "渠道", "关系来源", "内容"], run.transmissions.map(e => [e.stage + 1,e.from,e.to,e.channel,e.source, e.say || e.detail])));
    if ((run.blocked_transmissions || []).length) sections.push("## 未送达信息\n\n" + table(["幕", "来自", "传给", "原因"],run.blocked_transmissions.map(e => [e.stage+1,e.from,e.to,e.reason])));
    const diagnostics = [];
    agents.forEach(p => (p.reactions || []).forEach((r,i) => {
      if (r.raw) diagnostics.push(`### ${who(p.agent_id,p.name)} · 第${i+1}幕 · ${r.parse_status}\n\n${quote(r.raw)}`);
    }));
    if (diagnostics.length) sections.push("## 解析诊断（原始回答，不计作居民原话）\n\n" + diagnostics.join("\n\n"));
    return doc(`灾害模式：${d.emoji || ""} ${d.name || ""}`.trim(),
      [run.city ? `城市：${run.city}` : "", `${agents.length} 人`, `${(run.stages || []).length} 幕`, run.mechanism_version || "旧版"], sections, now);
  }

  // -- 传闻扩散 -------------------------------------------------------------
  function rumor(run, now) {
    const r = run.rumor || {};
    const stats = run.stats || {};
    const nodes = run.nodes || [];
    const names = {};
    nodes.forEach((n) => { names[n.agent_id] = n.name; });
    const seeds = (run.seeds || []).map((id) => who(id, names[id]));
    const sup = stats.superspreader;

    const rounds = (run.rounds || []).map((x) => [`第 ${x.round + 1} 轮`, x.reached, x.believers]);
    const hops = (run.transmissions || []).map((h) => [
      `第 ${h.round + 1} 轮`, who(h.from, names[h.from]), who(h.to, names[h.to]), h.label || h.kind, h.motive || "未说明", h.text || "",
    ]);
    const people = nodes.slice()
      .sort((a, b) => (a.heard_round == null ? 99 : a.heard_round) - (b.heard_round == null ? 99 : b.heard_round))
      .map((n) => n.heard_round == null
        ? [who(n.agent_id, n.name), "没听说", "—", "—", "—", "", ""]
        : [
          who(n.agent_id, n.name),
          `第 ${n.heard_round + 1} 轮`,
          n.heard_from != null ? names[n.heard_from] : "自己刷到的",
          n.action,
          `${n.belief}%${n.believes ? "（信）" : "（存疑）"}`,
          n.say ? `「${one(n.say)}」` : "", n.motive || "未说明",
        ]);

    return doc(
      `传闻扩散：${r.emoji || ""} ${r.title || ""}`.trim(),
      [run.city ? `城市：${run.city}` : "", `起点：${seeds.join("、") || "—"}`],
      [
        r.text ? `## 传闻\n\n${quote(r.text)}` : "",
        run.summary ? `## 简报\n\n${run.summary.trim()}` : "",
        "## 总览\n\n" + [
          `- 触达：${stats.reached}/${stats.total}（${stats.total ? Math.round((stats.reached / stats.total) * 100) : 0}%）`,
          `- 相信：${stats.believers} 人，平均信任度 ${stats.avg_belief}%`,
          `- 娱乐玩梗转发：${stats.entertainment_forwarders == null ? "未记录" : stats.entertainment_forwarders} 人；不相信仍转发：${stats.nonbelieving_forwarders == null ? "未记录" : stats.nonbelieving_forwarders} 人；因相信内容转发：${stats.belief_forwarders == null ? "未记录" : stats.belief_forwarders} 人（均为至少一次、去重人数，可重叠）`,
          `- 最大传播者：${sup ? `${sup.name} ×${sup.n}` : "—"}`,
        ].join("\n"),
        rounds.length ? "## 逐轮\n\n" + table(["轮次", "累计听说", "累计相信"], rounds) : "",
        "## 每个人\n\n" + table(["居民", "何时听说", "来自", "反应", "信任度", "原话", "最后动机"], people),
        (run.nodes || []).some(n => (n.events || []).length) ? "## 每轮发言\n\n" + table(["居民", "轮次", "相信程度", "行动", "动机", "原话"], nodes.flatMap(n => (n.events || []).map(e => [who(n.agent_id,n.name), e.round+1,e.belief,e.action,e.motive,e.say]))) : "",
        hops.length ? "## 传播路径\n\n" + table(["轮次", "谁", "传给", "方式", "传播动机", "传播内容"], hops) : "",
      ],
      now
    );
  }

  // -- 这是我的战争 -------------------------------------------------------
  function warzone(run, now) {
    const sc = run.scenario || {};
    const stats = run.stats || {};
    const residents = run.residents || [];
    const log = run.log || [];

    const overview = [
      `- 死亡率：${pct(stats.mortality)}`,
      `- 反对与弃权占比：${pct(stats.dissent_rate)}`,
      `- 提案食物基尼：${stats.food_gini == null ? "—" : stats.food_gini}`,
      `- 平均食物缺口：${stats.avg_moral_distress == null ? "—" : stats.avg_moral_distress}/5`,
      `- 最先耗尽：${stats.depleted_first || "（未耗尽）"}`,
      `- 曾胜出的提案人：${stats.strongest_id ? "#" + stats.strongest_id : "—"}`,
      `- 点名分配中份额最少者：${stats.most_excluded_id ? "#" + stats.most_excluded_id : "—"}`,
    ].join("\n");

    const finalRoster = residents
      .map((r) => `- #${r.agent_id} ${one(r.name)}(健康${r.health}/${5}, 饱腹${r.hunger}, 士气${r.morale})${r.alive ? "" : "（已故）"}`)
      .join("\n");

    const sections = [
      run.essay ? `## 战后总结\n\n${quote(run.essay)}` : "",
      `## 总览\n\n${overview}\n\n食物指标汇总所有提案中指定给个人的份额。基尼系数越接近 1，分配越不均。平均食物缺口按每人 5 份计算。每日实际分配请看获胜方案。`,
      `## 最终状态\n\n${finalRoster}`,
    ];

    log.forEach((day, index) => {
      const winner = day.winning_proposal || {};
      const tally = day.tally || {};
      const tallyLine = Object.entries(tally)
        .map(([idx, n]) => `方案${parseInt(idx, 10) + 1}:${n}`).join(" · ") || "（无）";
      const proposalRows = (day.proposals || []).map((p, i) => {
        const rows = (p.plan || []).map((row) =>
          `- ${row.resource} → ${row.recipient_id}:${row.amount}`
        ).join("\n") || "-（无条目）";
        return [
          `### 方案${i + 1} — #${p.author_id} ${one(p.author_name)}`,
          `${one(p.rationale)}`,
          rows,
        ].filter(Boolean).join("\n\n");
      }).join("\n\n");
      const voteRows = (day.votes || []).map((v) => {
        const target = v.for ? `方案${v.for}` : "";
        const choice = v.choice === "yes" ? "赞成" : v.choice === "no" ? "反对" : "弃权";
        return `- 投票人 \\#${v.voter_id} ${choice}${target} — ${one(v.reason)}`;
      }).join("\n") || "-（无人投票）";
      const distributed = (day.distributed || []).join(" · ") || "（无）";
      sections.push([
        `## 第 ${index + 1} 天`,
        quote(day.text || ""),
        `**胜出方案：** ${winner.author_id ? "#" + winner.author_id + " " + one(winner.author_name) : "（无）"} — ${one(winner.rationale || "")}`,
        `**票数：** ${tallyLine}`,
        `**执行结果：** ${distributed}`,
        `**库存（执行后）：** ${Object.entries(day.stock_after || {}).map(([k, v]) => `${k} ${v}`).join(" · ")}`,
        day.deaths && day.deaths.length ? `**今天走了：** ${day.deaths.join("、")}` : "",
        `### 提议\n\n${proposalRows}`,
        `### 投票\n\n${voteRows}`,
      ].filter(Boolean).join("\n\n"));
    });

    return doc(
      `这是我的战争：${sc.emoji || ""} ${sc.name || ""}`.trim(),
      [run.city ? `城市：${run.city}` : "", `${residents.length} 人`, `${log.length} 天`],
      sections,
      now
    );
  }

  // -- 团队对决 -------------------------------------------------------------
  function duel(run, now) {
    const task = run.task || {};
    const verdict = run.verdict || {};
    const scores = verdict.scores || {};
    const byKey = (key) => (run.teams || []).find((t) => t.key === key) || { members: [], plans: [], method: {} };
    const A = byKey("A");
    const B = byKey("B");
    const winner = verdict.winner;
    const label = winner === "tie" ? "打平" : `${winner === "A" ? A.name : B.name} 赢`;
    const criteria = verdict.criteria || [];
    const sheet = criteria.map((c) => [c.label, (scores.A || {})[c.key] || 0, (scores.B || {})[c.key] || 0]);
    sheet.push(["合计", (scores.A || {}).total || 0, (scores.B || {}).total || 0]);

    const board = (team) => {
      const plans = team.plans || [];
      const last = plans[plans.length - 1] || {};
      const members = (team.members || []).map((m) => {
        const mv = (m.moves || [])[(m.moves || []).length - 1] || {};
        return [m.name, m.job, mv.move, mv.why, mv.confidence];
      });
      return [
        `## ${team.name}：${(team.method || {}).title || ""}`,
        (team.method || {}).text ? quote(team.method.text) : "",
        `**最终方案：** ${one(last.headline)}`,
        (last.steps || []).map((s, i) => `${i + 1}. ${one(s)}`).join("\n"),
        last.risk ? `**最可能栽在：** ${one(last.risk)}` : "",
        plans.length > 1
          ? "**更早几轮：**\n" + plans.slice(0, -1).map((p) => `- 第 ${p.round + 1} 轮：${one(p.headline)}`).join("\n")
          : "",
        table(["成员", "职业", "出招", "理由", "把握"], members),
      ].filter(Boolean).join("\n\n");
    };

    return doc(
      `团队对决：${task.emoji || ""} ${task.title || ""}`.trim(),
      [run.city ? `城市：${run.city}` : "", `${A.name} vs ${B.name}`],
      [
        task.text ? `## 任务\n\n${quote(task.text)}` : "",
        [`## 结果：${label}`, one(verdict.reason)].filter(Boolean).join("\n\n"),
        "## 评分表\n\n" + table(["维度", A.name, B.name], sheet),
        board(A),
        board(B),
      ],
      now
    );
  }

  // -- 陪审团 ---------------------------------------------------------------
  function jury(run, now) {
    const c = run.case || {};
    const tally = run.tally || {};
    const stats = run.stats || {};
    const question = run.question || {};
    const jurors = run.jurors || [];
    const verdict = tally.verdict || "无罪";
    const headline =
      `陪审团：${c.emoji || ""} ${c.title || ""}`.trim()
      + ` — 裁决${verdict}（${tally.guilty || 0} 有罪 / ${tally.not_guilty || 0} 无罪）`;

    const ballots = jurors.map((j, i) => [
      `陪审员 #${i + 1}`,
      j.name || "",
      j.verdict || "—",
      String(j.confidence || 0),
      one(j.quote || ""),
      one(j.secondary_value || ""),
    ]);
    const rounds = (run.rounds_log || []).map((log) => {
      const speeches = (log.speeches || []).map((sp) =>
        `- **${sp.name || ("#" + sp.agent_id)}**：${one(sp.text || "")}`
      ).join("\n");
      return `### 第 ${(log.round || 0) + 1} 轮\n\n${speeches}`;
    }).join("\n\n");

    return doc(
      headline,
      [
        run.city ? `城市：${run.city}` : "",
        c.defendants ? `被告：${c.defendants}` : "",
        `第二个问题：${(question.label || "")}`,
      ],
      [
        c.facts ? `## 案情\n\n${quote(c.facts)}` : "",
        [
          `## 裁决：${verdict}`,
          `${tally.guilty || 0} 票有罪、${tally.not_guilty || 0} 票无罪`,
          `把握度差值：${stats.spread || 0} / 100`,
          `把握度中位数：${stats.median_confidence || 0} / 100`,
          "把握度差值是最高分减最低分。两位陪审员即使同样有把握，也可能投出不同的票。",
          (tally.supporting || []).length
            ? `\n**${verdict}方：**\n` + (tally.supporting || []).map((s) => `- ${s.name || ""}：${one(s.quote || "")}`).join("\n")
            : "",
          (tally.dissenting || []).length
            ? `\n**反对方：**\n` + (tally.dissenting || []).map((s) => `- ${s.name || ""}：${one(s.quote || "")}`).join("\n")
            : "",
        ].filter(Boolean).join("\n\n"),
        `## 投票明细\n\n` + table(
          ["席位", "姓名", "投票", "信心", "理由", question.text ? "量刑题回答" : ""],
          ballots,
        ),
        rounds,
      ],
      now
    );
  }

// -- 公投 -----------------------------------------------------------------
  function referendum(run, now) {
    const motion = run.motion || {};
    const stats = run.stats || {};
    const priv = stats.private || {};
    const pub = stats.public || {};
    const stances = ["支持", "反对", "弃权"];
    const tally = stances.map((s) => [s, priv[s] || 0, pub[s] || 0]);
    tally.push(["平均坚定度", priv.avg_strength, pub.avg_strength]);

    const flips = (run.flips || []).map((f) => [f.name, `${f.from} → ${f.to}`, f.say]);
    const voters = (run.voters || []).map((v) => {
      const p = v.public || {};
      return [
        who(v.agent_id, v.name),
        [v.job, v.residence].filter(Boolean).join(" · "),
        (v.private || {}).stance,
        p.stance,
        p.strength,
        p.say ? `「${one(p.say)}」` : "",
      ];
    });

    return doc(
      `公投：${motion.emoji || ""} ${motion.title || ""}`.trim(),
      [run.city ? `城市：${run.city}` : "", `${stats.total} 人`],
      [
        motion.text ? `## 议案\n\n${quote(motion.text)}` : "",
        run.campaign ? `## 宣传语\n\n${quote(run.campaign)}` : "",
        [
          `## 结果：${stats.result}`,
          `支持 ${pub["支持"] || 0} · 反对 ${pub["反对"] || 0} · 弃权 ${pub["弃权"] || 0}。`
            + `支持票净变化 ${stats.swing > 0 ? "+" : ""}${stats.swing}，${stats.flips} 人改票。`,
        ].join("\n\n"),
        "## 两轮票数对比\n\n" + table(["立场", "私下表态", "正式投票"], tally),
        flips.length ? "## 改票的人\n\n" + table(["居民", "改票", "原话"], flips) : "",
        run.summary ? `## 简报\n\n${run.summary.trim()}` : "",
        "## 每位选民\n\n" + table(["居民", "身份", "私下", "正式", "坚定度", "原话"], voters),
      ],
      now
    );
  }

  // -- 猜人局 ---------------------------------------------------------------
  function guess(round, board, now) {
    const agent = round.agent || {};
    const dilemma = round.dilemma || {};
    const settled = round.settled;
    const choices = (round.samples || []).map((s) => one(s.choice));
    const agreement = choices.includes("")
      ? "有未识别的选择，无法判断是否一致"
      : new Set(choices).size === 1 ? "每次选择一致" : "选择不一致";
    const options = (dilemma.options || []).map((o) => {
      const tags = [];
      if (settled && o.key === round.guess) tags.push("你猜");
      if (settled && o.key === round.choice) tags.push("他选");
      return `- **${o.key}** ${one(o.text)}${tags.length ? `　（${tags.join("、")}）` : ""}`;
    });
    const meta = [agent.age ? agent.age + "岁" : "", agent.gender, agent.job, agent.residence].filter(Boolean).join(" · ");

    const result = !settled
      ? "## 结果\n\n尚未作答。"
      : [
        `## 结果：${round.correct ? "猜中了" : "没猜中"}`,
        round.why ? `他的理由：${one(round.why)}` : "",
        choices.length > 1
          ? `问了 ${choices.length} 次，${choices.map((choice) => choice || "?").join(" / ")} — ${agreement}`
          : "",
      ].filter(Boolean).join("\n\n");

    const history = board && (board.history || []).length
      ? "## 战绩\n\n" + [
        `命中率 ${board.played ? pct(board.accuracy) : "—"}（${board.correct}/${board.played}） · 连胜 ${board.streak}（最佳 ${board.best_streak}）`
          + (board.resampled ? ` · 复问选择一致 ${board.stable}/${board.resampled} 局` : ""),
        table(["", "居民", "题目", "你猜", "他选"],
          board.history.map((h) => [h.correct ? "✅" : "❌", h.name, h.dilemma, h.guess, h.choice || "?"])),
      ].join("\n\n")
      : "";

    return doc(
      "猜人局",
      [`对象：${who(agent.agent_id, agent.name)}`, meta],
      [
        agent.file ? `## 档案\n\n${quote(agent.file)}` : "",
        `## 题目\n\n${quote(dilemma.text)}\n\n${options.join("\n")}`,
        result,
        history,
      ],
      now
    );
  }

  // -- 斗兽场 ---------------------------------------------------------------
  function arena(result, extra, now) {
    const rows = (result.leaderboard || []).map((row, i) => [
      i + 1,
      who(row.agent_id, row.name),
      `${(row.accuracy * 100).toFixed(0)}%（${row.correct}/${row.attempted}）`,
      `${Number(row.median_latency_s || 0).toFixed(2)}s`,
    ]);
    const eliminated = (extra && extra.eliminated) || [];
    return doc(
      "斗兽场",
      [
        result.city ? `城市：${result.city}` : "",
        `${rows.length} 位选手`,
        (result.task_ids || []).length ? `${result.task_ids.length} 道题` : "",
      ],
      [
        "## 排行榜\n\n" + table(["名次", "选手", "正确率", "响应中位数"], rows),
        eliminated.length ? `## 已淘汰\n\n${eliminated.map((id) => `#${id}`).join("、")}` : "",
      ],
      now
    );
  }

  // -- 小说局 -------------------------------------------------------------
  function novel(run, now) {
    const cast = (run.cast || []).map((c) => `${c.name}（${c.role || "—"}）`).join("、");
    const stats = run.stats || {};
    const totalWords = stats.total_words || run.chapters.reduce((s, c) => s + (c.word_count || 0), 0);
    const targetWords = run.target_words || stats.target_words || 0;
    const chapters = (run.chapters || []).map((c) => {
      const head = `## 第${c.chapter}章　${one(c.title)}\n\n`;
      const meta = c.summary ? `> ${one(c.summary)}\n\n` : "";
      return head + meta + (c.text || "");
    });
    const toc = (run.chapters || []).map((c) => `- 第${c.chapter}章　${one(c.title)}（${c.word_count || 0}字）`).join("\n");

    const meta = [
      run.city ? `城市：${run.city}` : "",
      `风格：${(run.style && run.style.title) || "—"} · 视角：${(run.style && run.style.point_of_view) || "—"}`,
      `角色：${cast || "—"}`,
      targetWords ? `目标：${targetWords}字 · 实写：${totalWords}字` : "",
    ].filter(Boolean);

    return doc(
      run.title || "未命名小说",
      meta,
      [
        run.premise ? `## 核心情境\n\n${one(run.premise)}` : "",
        run.back_cover ? `## 封面简介\n\n${run.back_cover}` : "",
        chapters.length ? `## 目录\n\n${toc}\n\n---\n\n` + chapters.join("\n\n") : "",
      ].filter(Boolean),
      now
    );
  }

  // -- 新闻评论 -------------------------------------------------------------
  function commentary(run, now) {
    const news = run.news || {};
    const related = run.related || [];
    const stats = run.stats || {};
    const counts = stats.stance_counts || {};
    const breakdown = ["支持", "反对", "中立", "质疑", "其他"]
      .filter((s) => counts[s])
      .map((s) => `${s} ×${counts[s]}`)
      .join("、") || "—";

    const rows = (run.nodes || [])
      .slice()
      .sort((a, b) => (b.strength || 0) - (a.strength || 0))
      .map((n) => [who(n.agent_id, n.name), n.job || "—", n.stance || "其他", n.strength || 0, n.comment || "(没说话)"]);

    const strongest = stats.strongest
      ? `${stats.strongest.name}（${stats.strongest.stance} · 强度 ${stats.strongest.strength}）`
      : "—";

    const meta = [
      run.city ? `城市：${run.city}` : "",
      `来源：${news.source === "url" ? (news.url || "网址") : "粘贴文本"}`,
      related.length ? `相关阅读：${related.length} 条` : "",
      `${stats.total || 0} 人 · ${stats.spoke || 0} 出声`,
      `平均强度 ${stats.avg_strength || 0}`,
    ];

    const relatedSection = related.length
      ? "## 相关阅读（仅作背景）\n\n" + related.map((r) => {
          const head = `《${one(r.title) || "(无题)"}》`;
          const src = r.source === "url" ? `[链接](${r.url})` : "粘贴文本";
          const err = r.fetch_error ? ` ⚠ ${one(r.fetch_error)}` : "";
          return `- ${head} · ${src}${err}`;
        }).join("\n")
      : "";

    const sections = [
      news.title ? `## 新闻\n\n**${one(news.title)}**` : "",
      news.body ? quote(news.body) : "",
      news.fetch_error ? `> ⚠ ${one(news.fetch_error)}` : "",
      relatedSection,
      run.summary ? `## 总览\n\n${one(run.summary)}` : "",
      "## 立场分布\n\n" + breakdown,
      `**最坚定：** ${strongest}`,
      rows.length ? "## 每个人的评论\n\n" + table(["居民", "职业", "立场", "强度", "评论"], rows) : "",
    ];

    return doc(
      `新闻评论：${one(news.title) || "(无题)"}`.trim(),
      meta.filter(Boolean),
      sections,
      now
    );
  }

  // -- 浏览器胶水 -----------------------------------------------------------
  function download(filename, markdown) {
    const blob = new Blob(["﻿" + markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = gwURL(url);
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function safeName(s) {
    return one(s).replace(/[\\/:*?"<>|\s]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40) || "result";
  }

  // -- 穿越历史 -----------------------------------------------------------
  function timeslip(run, now) {
    const dyn = run.dynasty || {};
    const stats = run.stats || {};
    const stages = run.stages || [];
    const residents = stats.residents || [];
    const quickest = residents.slice().sort((a, b) => (b.scores.era_fit + 0) - (a.scores.era_fit + 0));
    const summary = (stats.most_in_period && stats.most_in_period.name)
      ? `时代用语得分最高 #${stats.most_in_period.agent_id} ${one(stats.most_in_period.name)}；时代用语得分最低 #${stats.least_in_period.agent_id} ${one(stats.least_in_period.name)}；台词与独白反差分最高 #${stats.most_torn.agent_id} ${one(stats.most_torn.name)}。`
      : "";

    const meta = [
      run.city ? `城市：${run.city}` : "",
      `朝代：${one(dyn.dynasty || "—")}`,
      `背景：${one(dyn.frame || "—")}`,
      `人数：${residents.length || "—"} · 幕数：${stats.stages || stages.length || "—"}`,
    ].filter(Boolean);

    const headings = stages.map((stage) => {
      const lines = (stage.reactions || []).map((r) => {
        return `- **#${r.agent_id} ${one(r.name || "")}**，「${one(r.line || "—")}」\n  _内心独白：${one(r.inner || "—")}_\n  时代用语 ${r.scores.era_fit} · 完整度 ${r.scores.stability} · 台词与独白反差 ${r.scores.inner_conflict}`;
      }).join("\n");
      return `## 第${stage.index + 1}幕　${one(stage.stage_mood || "")}\n\n${one(stage.text || "")}\n\n${lines}`;
    }).join("\n\n");

    const rosterTable = [
      "| # | 居民 | 时代用语 | 完整度 | 台词与独白反差 | 名句 |",
      "| --- | --- | ---: | ---: | ---: | --- |",
      ...residents.map((p) => `| #${p.agent_id} | ${one(p.name || "")}（${one(p.job || "—")}） | ${p.scores.era_fit} | ${p.scores.stability} | ${p.scores.inner_conflict} | ${one(p.best_line || "—")} |`),
    ].join("\n");

    return doc(
      dyn.dynasty || "穿越历史",
      meta,
      [
        summary,
        "## 一幕一幕",
        headings || "（无）",
        "## 穿越者速写",
        rosterTable,
        run.essay ? "## 穿越纪实\n\n" + one(run.essay) : "",
        "## 关于分数\n\n" + one(run.scoring_note || ""),
      ],
      now
    );
  }

  function fileName(game, label, now) {
    const d = now || new Date();
    const p = (n) => String(n).padStart(2, "0");
    return `${game}-${safeName(label)}-${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}.md`;
  }

  /** `build()` returns `{game, label, markdown}` or null while there is nothing to save. */
  function attach(build) {
    const btn = document.getElementById("gameExportBtn");
    if (!btn) return { sync() {} };
    btn.addEventListener("click", () => {
      const out = build();
      if (out) download(fileName(out.game, out.label), out.markdown);
    });
    const sync = () => { btn.hidden = !build(); };
    sync();
    return { sync };
  }

  return { arena, attach, commentary, disaster, duel, fileName, guess, jury, novel, persuasion, referendum, rumor, timeslip, warzone };
}));
