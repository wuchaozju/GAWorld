// Only a teacher advances the class. A stalled background tab must not extend a step.
export function setupProjection(t) {
  const byId = id => document.getElementById(id);
  const stage = byId("projection");
  const startLabel = byId("start").querySelector("span");
  const timer = byId("toggle-timer");
  const next = byId("next");
  const prev = byId("prev");
  let lessonId, lesson, times, index, remaining, deadline, interval;

  function displayTime() {
    const seconds = Math.ceil(remaining / 1000);
    const pad = n => String(n).padStart(2, "0");
    const value = pad(Math.floor(seconds / 60)) + ":" + pad(seconds % 60);
    if (byId("counter").textContent !== value) byId("counter").textContent = value;
  }

  function updateControls() {
    const fresh = remaining === times[index] * 60000;
    startLabel.textContent = index || !fresh ? t("继续授课", "Resume lesson") : t("开始授课", "Present");
    timer.textContent = interval ? t("暂停", "Pause") : !remaining ? t("重新计时", "Restart")
      : fresh ? t("开始计时", "Start timer") : t("继续计时", "Resume");
    byId("time-up").textContent = remaining ? "" : t("时间到", "Time’s up");
    displayTime();
  }

  function stop() {
    clearInterval(interval);
    interval = null;
  }

  function resetClock() {
    stop();
    remaining = times[index] * 60000;
    updateControls();
  }

  function pause() {
    if (interval) remaining = Math.max(0, deadline - Date.now());
    stop();
    updateControls();
  }

  function showStep(step) {
    if (index !== step) {
      index = step;
      resetClock();
    }
    const current = lesson.steps[index];
    byId("stage-lesson").textContent = lesson.title;
    byId("step-count").textContent = (index + 1) + " / " + lesson.steps.length;
    byId("step-progress").style.width = (index + 1) / lesson.steps.length * 100 + "%";
    byId("stage-context").textContent = lesson.scenario + (index === 0 ? " " + lesson.question : "");
    byId("stage-title").textContent = current.title;
    byId("stage-instruction").textContent = current.instruction;
    byId("stage-prompt").textContent = current.prompt;
    prev.disabled = index === 0;
    next.querySelector("span").textContent = index === lesson.steps.length - 1
      ? t("结束授课", "Finish") : t("下一步", "Next");
    if (!stage.open) {
      document.querySelector("video").pause();
      stage.showModal();
    }
    stage.scrollTop = 0;
  }

  function configure(id, content, durations) {
    lesson = content;
    if (id === lessonId && times === durations) return updateControls();
    lessonId = id;
    times = durations;
    index = 0;
    resetClock();
  }

  byId("start").onclick = () => showStep(index);
  byId("exit").onclick = () => stage.close();
  byId("reset").onclick = resetClock;
  timer.onclick = () => {
    if (interval) return pause();
    if (!remaining) resetClock();
    deadline = Date.now() + remaining;
    interval = setInterval(() => {
      remaining = Math.max(0, deadline - Date.now());
      if (remaining) displayTime();
      else pause();
    }, 250);
    updateControls();
  };
  prev.onclick = () => showStep(index - 1);
  next.onclick = () => {
    if (index < lesson.steps.length - 1) return showStep(index + 1);
    stage.close();
    index = 0;
    resetClock();
  };
  stage.addEventListener("close", pause);
  stage.addEventListener("keydown", event => {
    if (event.repeat || event.altKey || event.metaKey || event.ctrlKey) return;
    if (event.key === "ArrowLeft" && index) showStep(index - 1);
    if (event.key === "ArrowRight" && index < lesson.steps.length - 1) showStep(index + 1);
  });
  // Preserve the remaining time if the browser puts the page in the back-forward cache.
  window.addEventListener("pagehide", () => { if (stage.open) pause(); });
  return { configure, showStep };
}
