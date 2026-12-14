/* Interview reports use the stored analysis. The filters below narrow the
 * transcript reader only, never the denominator printed with each chart. */
(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.GAWorldSurveyResults = api;
}(typeof window !== "undefined" ? window : globalThis, function () {
  "use strict";

  const PAGE_SIZE = 25;

  function roundLabel(question, {tf}) {
    return tf("round_n", "第 {n} 轮", {n: question.round || 1});
  }

  function optionLabel(question, value, {t}) {
    if (question.kind === "boolean") {
      if (value === "是") return t("yes", "是");
      if (value === "否") return t("no", "否");
    }
    return value;
  }

  // Give each option its own scale. A stacked bar would run off the page for
  // multiple-choice questions, and an SVG with fixed label widths clips long answers.
  function distribution(question, rows, total, ui) {
    const {tf, charts} = ui;
    const {esc} = charts;
    return '<div class="sv-distribution">' + rows.map((row, i) => {
      const share = total > 0 ? Number(row.people) / total : 0;
      const width = Math.min(100, Math.max(0, share * 100));
      const tally = tf("results_tally", "{r} 份 · {p} 人", {r: row.respondents ?? "—", p: row.people});
      return '<div class="sv-outcome">'
        + '<span>' + esc(optionLabel(question, row.label, ui)) + '</span>'
        + '<span class="sv-outcome-tally">' + esc(tally) + '</span>'
        + '<strong>' + (total > 0 ? charts.pct(share) : "—") + '</strong>'
        + '<span class="sv-meter" aria-hidden="true"><i style="background:' + charts.colorOf(i)
        + ';width:' + width.toFixed(2) + '%"></i></span></div>';
    }).join("") + '</div>';
  }

  function breakdowns(entry, ui) {
    const {t, tf, charts} = ui;
    const {esc} = charts;
    const labels = charts.bucketsOf(entry);
    if (!labels.length) return "";
    return Object.entries(entry.breakdown || {}).map(([axis, groups]) => {
      const usable = groups.filter(group => group.answered_people > 0);
      if (!usable.length) return "";
      const axisName = t("axis_" + axis, charts.AXIS_LABELS[axis] || axis);
      const heading = tf("breakdown_by", "按{axis}拆分", {axis: axisName});
      return '<details class="sv-breakdown"><summary>' + esc(heading) + '</summary>'
        + '<div class="sv-group-grid">' + usable.map(group => {
          const rows = labels.map(label => ({
            label, people: group.people?.[label] ?? 0, respondents: group.counts?.[label],
          }));
          return '<section><h5>' + esc(charts.groupLabel(axis, group.value))
            + ' · ' + esc(tf("represents_n", "代表 {n} 人", {n: group.answered_people})) + '</h5>'
            + distribution(entry.question, rows, group.answered_people, ui) + '</section>';
        }).join("") + '</div></details>';
    }).join("");
  }

  function questionBlock(entry, number, canRead, ui) {
    const {t, charts} = ui;
    const {esc} = charts;
    const {question, stats = {}} = entry;
    const kind = t("kind_" + question.kind,
      {open: "开放题", choice: "选择题", boolean: "是非题"}[question.kind] || question.kind);
    const rows = stats.rows || [];
    return '<article class="sv-result">'
      + '<header class="sv-result-head"><span class="sv-question-no">Q' + number + '</span>'
      + '<h4>' + esc(question.text) + '</h4>'
      + '<span class="sv-tag">' + esc(roundLabel(question, ui)) + ' · ' + esc(kind) + '</span></header>'
      + (entry.summary
        ? '<p class="sv-summary">' + esc(entry.summary) + '</p>'
        : '<p class="sv-hint">' + esc(t("no_summary", "（未生成摘要）")) + '</p>')
      + (rows.length ? distribution(question, rows, stats.answered_people, ui) : "")
      + (question.multi || stats.multi
        ? '<p class="sv-hint">' + esc(t("results_multi", "本题可多选，各项占比之和可能超过 100%。")) + '</p>' : "")
      + '<div class="sv-result-foot">' + charts.coverageNote(stats)
      + (canRead ? '<button class="btn tiny ghost" type="button" data-sv-read="' + esc(question.id) + '">'
        + esc(t("results_read", "查看本题回答")) + '</button>' : "") + '</div>'
      + breakdowns(entry, ui) + '</article>';
  }

  function answerLabel(answer, {t, tf}) {
    if (answer.choice?.length) return tf("chose_x", "选择：{options}", {options: answer.choice.join("、")});
    if (typeof answer.boolean !== "boolean") return "";
    return tf("answered_x", "回答：{value}", {value: answer.boolean ? t("yes", "是") : t("no", "否")});
  }

  function respondentName(person, {t, charts}) {
    const label = person.label || person.uid;
    // Older cohort labels start with a city-local ID and raw axis names.
    if (person.kind !== "cohort" || !person.ref || !label.startsWith(person.ref + "（")) return label;
    const location = charts.groupLabel("city", person.city);
    const fields = Object.entries(person.demographics || {}).filter(([key]) => key !== "city")
      .map(([key, value]) => t("axis_" + key, charts.AXIS_LABELS[key] || key) + " " + value);
    return [location, person.ref, ...fields].join(" · ");
  }

  function records(session, questions, ui) {
    const lastRound = session.rounds?.length || questions.at(-1)?.round || 1;
    return (session.respondents || []).map(person => {
      const transcript = session.transcripts?.[person.uid] || {};
      const byQuestion = new Map((transcript.answers || []).map(a => [a.question_id, a]));
      const answers = questions.map((question, index) => {
        const answer = byQuestion.get(question.id);
        // Session merging keeps older successful answers even if a city failed
        // in the most recent round. The transcript error belongs only to that round.
        const error = answer?.error || ((question.round || 1) === lastRound && transcript.error) || "";
        const label = answer ? answerLabel(answer, ui) : "";
        const flagged = !answer || error || answer.unparsed || answer.degraded
          || !(label || answer.text || answer.reason);
        const search = [label, answer?.text, answer?.reason, answer?.degraded, error].join(" ").toLowerCase();
        return {question, number: index + 1, answer, error, label, flagged, search};
      });
      const display = respondentName(person, ui);
      return {person, answers, display, name: [display, person.label, person.city].join(" ").toLowerCase()};
    });
  }

  function matchRecords(list, {questionId, query, issues}) {
    const needle = query.trim().toLowerCase();
    return list.map(record => {
      const matchesName = record.name.includes(needle);
      const answers = record.answers.filter(row =>
        (!questionId || row.question.id === questionId)
        && (!issues || row.flagged)
        && (matchesName || row.search.includes(needle)));
      return {...record, answers};
    }).filter(record => record.answers.length);
  }

  function renderAnswer(row, ui) {
    const {t, tf, charts} = ui;
    const {esc} = charts;
    const {question, number, answer, error, label} = row;
    const said = [];
    if (label) said.push('<strong>' + esc(label) + '</strong>');
    // The parser often stores the same explanation in both fields.
    if (answer?.text && answer.text !== answer.reason) said.push(esc(answer.text));
    if (answer?.reason) said.push('<b>' + esc(t("results_reason", "理由")) + '</b> ' + esc(answer.reason));
    if (!said.length && !error) said.push(esc(t("no_answer", "未作答")));
    if (error) said.push('<i class="sv-warn">' + esc(tf("errored_x", "出错：{error}", {error})) + '</i>');
    if (answer?.unparsed && !error) {
      said.push('<i class="sv-warn">' + esc(t("unparsed", "未按题型解析，未计入统计")) + '</i>');
    }
    if (answer?.degraded) {
      said.push('<i class="sv-warn">'
        + esc(tf("degraded_x", "材料降级：{note}", {note: answer.degraded})) + '</i>');
    }
    return '<div class="sv-qa"><p class="sv-qa-q">Q' + number + ' · ' + esc(roundLabel(question, ui))
      + '　' + esc(question.text) + '</p><p class="sv-qa-a">' + said.join("<br>") + '</p></div>';
  }

  function transcript({person, answers, display}, ui, expanded) {
    const {t, tf, charts} = ui;
    const {esc} = charts;
    const cohort = person.kind === "cohort";
    const type = cohort ? t("cohort", "群体智能体") : t("individual", "个体");
    const sample = cohort ? ' · ' + tf("represents_n", "代表 {n} 人", {n: person.size}) : "";
    const missing = answers.every(row => !row.answer || row.error);
    return '<details class="sv-transcript"' + (expanded ? ' open' : '') + '><summary>'
      + esc(display) + ' <span class="sv-tag">' + esc(type + sample) + '</span>'
      + (missing ? ' <span class="sv-warn">' + esc(t("no_answer", "未作答")) + '</span>' : "")
      + '</summary>' + answers.map(row => renderAnswer(row, ui)).join("") + '</details>';
  }

  function countLabel(count, {t, tf}) {
    return count ? tf("results_count", "匹配 {n} 位受访者", {n: count})
      : t("results_empty", "没有匹配的回答，请调整筛选条件。");
  }

  function moreLabel(remaining, {tf}) {
    return tf("results_more", "再显示 {n} 位受访者", {n: Math.min(PAGE_SIZE, remaining)});
  }

  function reader(session, questions, ui) {
    const {t, charts} = ui;
    const {esc} = charts;
    if (!questions.length || !session.respondents?.length) {
      return '<p class="sv-hint">' + esc(t("results_none", "没有可查看的回答。")) + '</p>';
    }
    const count = session.respondents.length;
    const page = records({...session, respondents: session.respondents.slice(0, PAGE_SIZE)}, questions, ui);
    return '<section id="svAnswerReader"><h4>' + esc(t("all_answers", "全部回答")) + '</h4>'
      + '<div class="sv-answer-fields">'
      + '<label class="sv-field">' + esc(t("results_question", "按问题查看"))
      + '<select id="svAnswerQuestion"><option value="">' + esc(t("results_all_questions", "全部问题")) + '</option>'
      + questions.map((question, i) => '<option value="' + esc(question.id) + '">Q' + (i + 1)
        + ' · ' + esc(roundLabel(question, ui)) + ' · ' + esc(question.text) + '</option>').join("")
      + '</select></label><label class="sv-field">' + esc(t("results_search", "搜索回答"))
      + '<input type="search" id="svAnswerQuery" placeholder="'
      + esc(t("results_search_ph", "受访者、选项、原话或理由")) + '"></label></div>'
      + '<div class="sv-answer-status"><label><input type="checkbox" id="svAnswerIssues"> '
      + esc(t("results_issues", "只看缺失或有异常的回答")) + '</label>'
      + '<span id="svAnswerCount" role="status">' + esc(countLabel(count, ui)) + '</span></div>'
      + '<div id="svTranscripts">' + page.map(record => transcript(record, ui, false)).join("") + '</div>'
      + '<button type="button" class="btn ghost" id="svMoreAnswers"' + (count > PAGE_SIZE ? "" : " hidden") + '>'
      + esc(moreLabel(count - page.length, ui)) + '</button></section>';
  }

  function questionsOf(session) {
    return session.questions?.length ? session.questions : (session.analysis?.questions || []).map(e => e.question);
  }

  function render(session, ui) {
    const {t, tf, charts} = ui;
    const {esc} = charts;
    if (!session) return '<div class="sv-card"><p class="sv-hint">'
      + esc(t("no_results", "还没有结果。先在第 2 步开始一次采访。")) + '</p></div>';
    const analysis = session.analysis || {};
    const questions = questionsOf(session);
    const sample = charts.costSummary(session.respondents || [], questions);
    const rounds = session.rounds || [];
    const failures = rounds.filter(round => round.failures?.length).map(round =>
      roundLabel(round, ui) + ' · ' + round.failures.join(" / "));
    if (!failures.length && analysis.failures?.length) failures.push(...analysis.failures);
    const meta = tf("result_meta", "受访者 {respondents} 位（个体 {individuals}，群体智能体 {cohorts}），代表 {people} 人；共 {questions} 个问题、{rounds} 轮。", {
      respondents: analysis.respondents ?? sample.respondents, individuals: analysis.individuals ?? sample.individuals,
      cohorts: analysis.cohorts ?? sample.cohorts, people: analysis.people ?? sample.people,
      questions: questions.length, rounds: rounds.length,
    });
    return '<div class="sv-card sv-report"><header class="sv-result-top"><h3>'
      + esc(tf("step3_title_named", "3 · 结果：{title}", {title: session.title || t("untitled", "未命名采访")}))
      + '</h3><div class="sv-result-actions">'
      + '<button type="button" class="btn ghost" id="svDownload">' + esc(t("download", "下载采访报告（.md）")) + '</button>'
      + '<button type="button" class="btn" id="svFollowup">' + esc(t("followup", "编写追问")) + '</button></div></header>'
      + '<p class="sv-result-meta">' + esc(meta) + '</p>'
      + '<p class="sv-hint">' + esc(t("results_scope", "回答来自模拟居民，不能据此推断真实民意。"))
      + (sample.cohorts ? ' ' + esc(t("results_weighting", "每个群体回答一次，统计时按它代表的人数计入。")) : "") + '</p>'
      + (failures.length ? '<p class="sv-warn">' + esc(tf("city_failed_x", "有城市没问到：{cities}", {
        cities: failures.join(" / "),
      })) + '</p>' : "")
      + '<div class="sv-results">' + (analysis.questions || []).map((entry, i) =>
        questionBlock(entry, i + 1, sample.respondents > 0, ui)).join("")
      + '</div>' + reader(session, questions, ui) + '</div>';
  }

  function bind(panel, session, ui) {
    const reader = panel.querySelector("#svAnswerReader");
    if (!reader || !session) return;
    const question = reader.querySelector("#svAnswerQuestion");
    const search = reader.querySelector("#svAnswerQuery");
    const issues = reader.querySelector("#svAnswerIssues");
    const count = reader.querySelector("#svAnswerCount");
    const more = reader.querySelector("#svMoreAnswers");
    const list = reader.querySelector("#svTranscripts");
    const all = records(session, questionsOf(session), ui);
    let matches = all;
    let shown = list.childElementCount;

    function addPage() {
      const page = matches.slice(shown, shown + PAGE_SIZE);
      const expanded = Boolean(search.value.trim() || question.value || issues.checked);
      const markup = page.map(record => transcript(record, ui, expanded)).join("");
      list.insertAdjacentHTML("beforeend", globalThis.GAWorldURL ? globalThis.GAWorldURL.html(markup) : markup);
      shown += page.length;
      more.hidden = shown >= matches.length;
      more.textContent = moreLabel(matches.length - shown, ui);
    }

    function update() {
      matches = matchRecords(all, {questionId: question.value, query: search.value, issues: issues.checked});
      list.replaceChildren();
      shown = 0;
      addPage();
      count.textContent = countLabel(matches.length, ui);
    }

    more.addEventListener("click", () => {
      const index = shown;
      addPage();
      list.children[index]?.querySelector("summary").focus();
    });
    search.addEventListener("input", update);
    question.addEventListener("change", update);
    issues.addEventListener("change", update);
    panel.querySelectorAll("[data-sv-read]").forEach(button => {
      button.addEventListener("click", () => {
        question.value = button.dataset.svRead;
        search.value = "";
        issues.checked = false;
        update();
        reader.scrollIntoView({block: "start"});
        question.focus({preventScroll: true});
      });
    });
  }

  return {render, bind};
}));
