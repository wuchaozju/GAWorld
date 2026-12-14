// Keep drafts in this tab, separately for each lesson. Never serialize them into links.
export function setupWorksheet(id, t) {
  const byId = name => document.getElementById(name);
  const key = "gaworld.teaching.sheet.v1." + (window.GAWorldURL?.prefix || "") + "." + id;
  const answers = Array(5).fill("");
  let canSave = true;
  let content;
  try {
    const draft = JSON.parse(sessionStorage.getItem(key));
    if (Array.isArray(draft) && draft.length === answers.length && draft.every(x => typeof x === "string")) {
      answers.splice(0, answers.length, ...draft);
    }
  } catch {
    canSave = false;
  }

  function status() {
    byId("save-state").textContent = canSave
      ? t("内容仅保存在当前标签页，关闭前请下载。记录单不会自动提交给老师。",
          "Saved in this tab only. Download before closing. Your work is never submitted automatically.")
      : t("浏览器无法保存草稿，请在离开前下载记录单。", "Draft storage is unavailable. Download before leaving.");
  }

  function save() {
    const previous = canSave;
    try {
      if (answers.some(Boolean)) sessionStorage.setItem(key, JSON.stringify(answers));
      else sessionStorage.removeItem(key);
      canSave = true;
    } catch {
      canSave = false;
    }
    if (canSave !== previous) status();
  }

  function render(lesson) {
    content = lesson;
    byId("sheet-title").textContent = lesson.title;
    byId("sheet-scenario").textContent = lesson.scenario + " " + lesson.question;
    byId("prompts").replaceChildren(...lesson.steps.map((step, i) => {
      const item = document.createElement("li");
      const label = document.createElement("label");
      const input = document.createElement("textarea");
      const printText = document.createElement("p");
      input.id = label.htmlFor = "response-" + i;
      input.rows = 3;
      label.textContent = (i + 1) + ". " + step.prompt;
      input.value = printText.textContent = answers[i];
      input.oninput = () => {
        answers[i] = printText.textContent = input.value;
        save();
      };
      const help = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = t("查看任务说明", "Show instructions");
      help.append(summary, step.instruction);
      item.append(label, help, input, printText);
      return item;
    }));
    status();
  }

  function download() {
    const markdown = [
      "# " + content.title + t(" · 学生记录单", " · Student worksheet"),
      content.scenario + " " + content.question,
      ...content.steps.map((step, i) => "## " + (i + 1) + ". " + step.prompt + "\n\n" + answers[i]),
    ].join("\n\n");
    const file = new Blob([markdown + "\n"], { type: "text/markdown;charset=utf-8" });
    const link = document.createElement("a");
    link.download = "gaworld-" + id + ".md";
    link.href = URL.createObjectURL(file);
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  byId("clear").onclick = () => {
    if (!answers.some(Boolean) || !window.confirm(t("清空本课的全部回答？此操作无法撤销。",
      "Clear every response for this lesson? This cannot be undone."))) return;
    answers.fill("");
    save();
    render(content);
  };
  byId("download").onclick = byId("export").onclick = download;
  byId("print-sheet").onclick = () => window.print();
  return render;
}
