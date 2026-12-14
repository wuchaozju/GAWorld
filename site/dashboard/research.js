
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
/* 研究工作台 — 把一个研究想法或一篇论文交给模型，对照 GAWorld 的功能目录产出实施方案。
 *
 * 一次分析 = 一次后台任务（POST /api/research/analyze → 轮询 /api/research/jobs/<id>）。
 * 论文分两步：先解读（POST /api/research/digest），研究者改完解读再带着它去分析；
 * 想法仍是一步。一份方案里有几种可选的实验设计，「转成研究」编译当前选中的那个。
 * 提示词带着整份功能目录和最多一篇论文的文本，本地模型要跑几分钟，浏览器请求不该等它。
 *
 * 所有界面文案走 `t(key, 中文兜底)`：中文兜底让页面在 locale 文件缺键时依然可读，
 * 而键的存在让英文界面不至于突然冒出中文。
 */
(function () {
  "use strict";

  var POLL_MS = 1500;
  function viewLanguage() { return document.documentElement.lang.indexOf("en") === 0 ? "en" : "zh-CN"; }

  function t(key, fallback) {
    if (typeof window.__ !== "function") return fallback;
    var value = window.__("research." + key);
    return value && value !== "research." + key ? value : fallback;
  }

  function tf(key, fallback, params) {
    if (typeof window.__f === "function") {
      const value = window.__f("research." + key, params);
      if (value && value !== "research." + key) return value;
    }
    var text = fallback;
    Object.keys(params || {}).forEach(function (name) {
      text = text.split("{" + name + "}").join(String(params[name]));
    });
    return text;
  }

  function $(id) {
    return document.getElementById(id);
  }

  function esc(text) {
    return String(text == null ? "" : text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  var state = {
    context: null,
    view: "material",
    selection: 0,
    batchId: "",
    plans: [],
    plan: null,
    designIndex: 0,
    digest: null,
    studies: [],
    study: null,
    busy: false,
    pollTimer: null,
    studyPollTimer: null,
    studyRequest: 0,
    studyActionPending: false,
    providerResult: null,
    logSource: "",
    autoScroll: true,
    manuscript: { studyId: "", draftFor: "", audit: null, paper: null, busy: false, trackers: {} },
  };

  var logStream = window.GAResearchRuntime.createLogStream({ api: api,
    isHidden: function () { return document.hidden; }, onUpdate: renderLogPanel });

  function executionMode(protocol) {
    return protocol.execution_mode || (protocol.fast ? "lean_tick" : "tick");
  }

  function modeLabel(mode) {
    return { tick: t("mode_tick", "日内完整运行"), lean_tick: t("mode_lean", "精简认知（日内循环）"),
      daily_brief: t("mode_daily", "按天简报（近似探索）") }[mode] || mode;
  }

  function renderLogPanel(data) {
    var output = $("rwLogOutput");
    var picker = $("rwLogSource");
    if (!output || !picker) return;
    output.textContent = data.text || (data.missing ? t("log_missing", "此阶段尚未写入日志。") : t("log_empty", "等待日志…"));
    $("rwLogError").textContent = data.error || "";
    var sources = data.sources || [];
    var signature = JSON.stringify(sources.map(function (s) { return [s.seed, s.world, s.kind]; }));
    if (picker.dataset.sources !== signature) {
      picker.innerHTML = gwHTML(sources.map(function (s) {
        var value = JSON.stringify({ seed: s.seed, world: s.world, kind: s.kind });
        var label = s.kind === "events" ? t("log_events", "阶段记录") : "s" + s.seed + " · " + s.world + " · " + s.kind;
        return "<option value=\"" + esc(value) + "\">" + esc(label) + "</option>";
      }).join(""));
      picker.dataset.sources = signature;
      if (state.logSource && Array.from(picker.options).some(function (o) { return o.value === state.logSource; })) picker.value = state.logSource;
    }
    if (state.autoScroll) output.scrollTop = output.scrollHeight;
  }

  function renderRuntimeMetrics(job, study) {
    var target = $("rwRunMetrics");
    if (!target) return;
    var runtime = (study || {}).runtime || {};
    var stats = (job || {}).telemetry || runtime.telemetry || {};
    if (stats.available === false) {
      target.textContent = t("metrics_missing", "还没有可用的模型调用统计。");
      return;
    }
    var timing = job || runtime;
    function measuredTime(value) { return value === undefined || value === null ? "—" : duration(value); }
    var providers = Object.keys(stats.providers || {}).map(function (name) {
      var p = stats.providers[name];
      var seconds = Math.max(0, Math.ceil((p.cooldown_until || 0) - Date.now() / 1000));
      return name + (seconds ? " · " + tf("provider_cooling", "冷却 {n} 秒", { n: seconds }) : "") +
        (p.last_error ? " · " + p.last_error : "");
    });
    target.textContent = tf("run_measured", "实测请求 {requests} · 失败 {errors} · 回退 {fallbacks} · 模型尝试 {calls}", {
      requests: stats.requests || 0, errors: stats.requests_failed || 0,
      fallbacks: stats.requests_fell_back || 0, calls: stats.call_count || 0 }) + "\n" +
      (stats.http_attempts !== undefined ? tf("run_http", "HTTP 提交 {attempts} · HTTP 失败 {failures}", { attempts: stats.http_attempts || 0, failures: stats.http_failures || 0 }) + "\n" : "") +
      (stats.brief_tracking_version ? tf("run_briefs", "有效简报 {valid} · 格式错误 {invalid} · 修复后可用 {recovered} · 最终不可用 {failed}", {
        valid: stats.valid_briefs || 0, invalid: stats.brief_parse_failures || 0,
        recovered: stats.recovered_briefs || 0, failed: stats.invalid_briefs || 0 }) + "\n" : "") +
      tf("run_clocks", "活动 {active} · 日历 {wall} · 暂停 {paused} · 排队累计 {queued} · 模型冷却累计 {cooldown}", {
        active: measuredTime(timing.elapsed_seconds), wall: measuredTime(timing.wall_seconds),
        paused: measuredTime(timing.paused_seconds), queued: measuredTime(timing.queued_seconds),
        cooldown: measuredTime(stats.cooldown_seconds) }) +
      (providers.length ? "\n" + providers.join("；") : "") + (stats.reason ? "\n" + briefFailureMessage(stats.reason) : "") +
      (stats.last_brief_failure ? "\n" + t("brief_diagnostic", "最近一次简报诊断") + "：" + JSON.stringify(stats.last_brief_failure) : "") +
      (stats.partial ? "\n" + t("metrics_partial", "这些数字来自已经跑完的世界。跑失败的世界没统计进来，所以总量只可能少，不会多。") : "");
  }

  function briefFailureMessage(message) {
    return message === "研究简报失败预算已耗尽；没有可用简报数据" ?
      t("brief_stopped", "研究因简报解析错误达到失败上限而停止；此前生成的日志仍保留。重置后可使用格式修复机制重新运行。") : message;
  }

  function createQuickStudy(useCurrentSample) {
    if (!state.study) return;
    var id = state.study.id;
    var selection = state.selection;
    setStudyProgress(t("quick_creating", "正在生成独立快速试跑协议…"), "live");
    api("POST", "/api/research/studies/" + encodeURIComponent(id) + "/quick", { use_current_sample: useCurrentSample === true })
      .then(function (data) {
        if (selection !== state.selection) return refreshStudies();
        return openStudy(data.study_id).then(refreshStudies);
      })
      .catch(function (err) {
        setStudyProgress(err.message, "error");
        if ($("rwCurrentSamplePilot")) $("rwCurrentSamplePilot").hidden = false;
      });
  }

  function checkProvider(probe) {
    if (!state.study) return;
    var id = state.study.id;
    setStudyProgress(t("provider_checking", "正在检查模型…"), "live");
    api("POST", "/api/research/studies/" + encodeURIComponent(id) + "/check-provider", {
      provider: $("rwKnobSimProvider") ? $("rwKnobSimProvider").value : state.study.protocol.sim_provider,
      probe: !!probe })
      .then(function (result) {
        if (!state.study || state.study.id !== id) return;
        state.providerResult = result;
        $("rwProviderResult").textContent = JSON.stringify(result, null, 2);
        setStudyProgress(result.status, "");
      }).catch(function (err) { setStudyProgress(err.message, "error"); });
  }

  /* ------------------------------------------------------------------- api */

  var boundedRequest = window.GAResearchRuntime.createRequest({
    timeoutMs: 20000,
    timeoutMessage: t("request_timeout", "请求超时了，但正在跑的任务不会因此停下。请查看任务状态或历史记录，别重复提交。")
  });

  function api(method, path, body) {
    return boundedRequest(method, path, body);
  }

  /* Only one record is visible. Draft fields and editors stay mounted while
     moving between steps. A slower response cannot take over a newer choice. */
  function syncSteps() {
    var study = state.study;
    var batch = state.view === "batch";
    var steps = $("rwWorkflow").querySelectorAll("[data-step]");
    steps.forEach(function (button) {
      var step = button.dataset.step;
      if (step === "plan") button.disabled = !(state.plan || (study && study.plan_id));
      if (step === "study") button.disabled = !study;
      if (step === "review") button.disabled = state.manuscript.busy || !reviewable(study);
      if (batch && step !== "material") button.disabled = true;
      if (state.view === step || (batch && step === "study")) button.setAttribute("aria-current", "step");
      else button.removeAttribute("aria-current");
    });
  }

  function syncRecordLink() {
    var plan = state.view === "plan" && state.plan;
    var study = state.view === "study" && state.study;
    window.GAWorldResearchLinks.update({
      plan_id: plan && plan.id,
      design: plan && state.designIndex !== (plan.recommended_design || 0) ? String(state.designIndex + 1) : null,
      study_id: study && study.id,
      batch_id: state.view === "batch" && state.batchId,
    });
  }

  function selectView(view, batchId) {
    state.view = view;
    state.batchId = batchId || "";
    document.querySelectorAll("#rwPanePlan [data-stage]").forEach(function (section) {
      section.hidden = section.dataset.stage !== view;
    });
    syncSteps();
    syncRecordLink();
    if (!state.busy && !state.compiling) setProgress("", "");
    document.dispatchEvent(new Event("research-history-filter"));
    var flow = $("rwWorkflow");
    if (!$("rwPanePlan").hidden) {
      var rect = flow.getBoundingClientRect();
      if (rect.top < 0 || rect.bottom > window.innerHeight) flow.scrollIntoView({block: "start"});
      var target = document.querySelector('#rwPanePlan [data-stage="' + view + '"]');
      target.tabIndex = -1;
      target.focus({preventScroll: true});
    }
  }

  function beginSelection() {
    var ticket = ++state.selection;
    return function () { return ticket === state.selection; };
  }

  function discardEditors(ids) {
    var editors = ids.map($);
    if (editors.some(function (editor) { return !editor.hidden && editor.dataset.dirty; }) &&
        !window.confirm(t("discard_editor", "当前编辑尚未保存。放弃修改并切换记录？"))) return false;
    editors.forEach(function (editor) {
      editor.hidden = true;
      editor.replaceChildren();
      delete editor.dataset.dirty;
    });
    return true;
  }

  function clearStudy() {
    ++state.studyRequest;
    clearTimeout(state.studyPollTimer);
    state.study = null;
    state.providerResult = null;
    renderStudy();
  }

  function switchStep(view, draft) {
    if (view === state.view) return;
    if (view === "plan" && !state.plan && state.study) return openPlan(state.study.plan_id);
    if (view === "review" && state.study) {
      if (state.manuscript.busy) return;
      state.manuscript.studyId = state.study.id;
      state.manuscript.draftFor = draft && !hasDraft(state.study.id) ? state.study.id : "";
      $("rwTabManuscript").click();
      var controls = $("rwManuscriptControls");
      controls.focus({preventScroll: true});
      controls.scrollIntoView({block: "nearest"});
      return;
    }
    beginSelection();
    selectView(view);
  }

  function setupWorkflow() {
    $("rwWorkflow").querySelectorAll("[data-step]").forEach(function (button) {
      button.addEventListener("click", function () { switchStep(button.dataset.step); });
    });
    $("rwExamples").querySelectorAll("button").forEach(function (button) {
      button.addEventListener("click", function () {
        if (state.busy || currentKind() !== "idea" || $("rwText").value.trim()) return;
        $("rwText").value = t("sample_" + button.dataset.example, button.textContent);
        $("rwText").dispatchEvent(new Event("input", {bubbles: true}));
        $("rwText").focus();
      });
    });
    window.GAWorldResearchFlow = {
      beginSelection: beginSelection,
      openBatch: function (id, sourceId) {
        var source = $("rwBatchSource");
        source.hidden = !sourceId;
        source.onclick = function () {
          if (state.study && sourceId === state.study.id) switchStep("study");
          else openStudy(sourceId);
        };
        selectView("batch", id);
      },
      error: function (err) {
        setProgress(t("open_record_failed", "无法打开记录。") + err.message, "error");
        $("rwProgress").scrollIntoView({block: "nearest"});
      },
      isBatch: function (id) { return state.view === "batch" && state.batchId === id; }
    };
  }

  function restoreMaterial(source) {
    $("rwText").value = source.text || "";
    $("rwTitle").value = source.title || "";
    var radio = document.querySelector('input[name="rwKind"][value="' + (source.kind === "paper" ? "paper" : "idea") + '"]');
    if (radio) radio.checked = true;
    if (Array.from($("rwProvider").options).some(function (opt) { return opt.value === source.provider; })) {
      $("rwProvider").value = source.provider;
    }
    $("rwFileHint").textContent = "";
    syncKindPlaceholder(); syncRunLabel(); syncCount();
  }

  function setCompileBusy(busy) {
    state.compiling = busy;
    $("rwResult").querySelectorAll("#rwToStudy, #rwCompileProvider, #rwAutopilot, .rw-design-tab").forEach(function (el) {
      el.disabled = busy;
    });
  }

  function jobProgress(job) {
    if (job.reconnecting) return t("reconnecting", "连接断了一下，正在自动接回原来那个任务…");
    var message = job.message || t("starting", "正在提交…");
    if (job.status === "running" && job.elapsed_seconds !== undefined) {
      message += " · " + tf("task_elapsed", "已等待 {time}", { time: duration(job.elapsed_seconds) });
      message += " · " + t("task_wait_hint", "可离开或刷新此页，返回后会继续追踪。");
    }
    return message;
  }

  function setupTrackers() {
    var workspace = (state.context || {}).workspace || {};
    var key = "gaworld.research.jobs:" + JSON.stringify([workspace.mode, workspace.owner_id, workspace.world_id]);
    var storage;
    try { storage = window.localStorage; } catch (_) { storage = null; }
    function make(slot) {
      return window.GAResearchRuntime.createJobTracker({api: api, storage: storage, storageKey: key + ":" + slot,
        missingMessage: t("submission_missing", "未找到这次提交的任务；可以重新生成。已有方案和结果仍保留。"),
        isHidden: function () { return document.hidden; },
        onUpdate: function (job) {
          if (slot === "material") setBusy(job.status === "running");
          else setCompileBusy(job.status === "running");
          setProgress(jobProgress(job), job.status === "running" ? "live" : "");
        },
        onError: function (err) {
          if (slot === "material") setBusy(false); else setCompileBusy(false);
          setProgress(err.message, "error");
        },
        onDone: function (job, kind) {
          var result = job.result || {};
          if (kind === "digest") {
            state.digest = result;
            if (result.source && !$("rwText").value.trim()) restoreMaterial(result.source);
            if (result.title && !$("rwTitle").value.trim()) $("rwTitle").value = result.title;
            setProgress(t("digest_done", "论文解读好了。先核对和修改，再据此设计实验。"), "");
            renderDigest();
            if (state.view === "material") $("rwDigest").scrollIntoView({block: "start"});
            return;
          }
          var submitted = state[slot + "Selection"];
          var moved = submitted == null ? state.view === "batch" ||
            (kind === "plan" && state.view !== "material") ||
            (kind === "study" && state.view === "study" && state.study.id !== result.study_id) :
            submitted !== state.selection;
          if (moved) {
            setProgress(t("background_ready", "任务已完成，可从历史记录打开。"), "");
            return (kind === "study" ? refreshStudies() : refreshHistory()).catch(function () {});
          }
          setProgress(t(kind === "study" ? "study_created" : "done", kind === "study" ? "协议已生成。" : "方案已生成。"), "");
          var opening = kind === "study" ? openStudy(result.study_id).then(refreshStudies) : openPlan(result.plan_id).then(refreshHistory);
          return opening.catch(function (err) { setProgress(err.message, "error"); });
        }
      });
    }
    state.trackers = {material: make("material"), compile: make("compile")};
    syncRunLabel();
    return Promise.all(["material", "compile"].map(function (slot) {
      return state.trackers[slot].restore().then(function (restored) {
        if (restored) return;
        var job = ((state.context || {}).jobs || []).find(function (item) {
          return item.status === "running" && (slot === "compile" ? item.kind === "study" : item.kind === "plan" || item.kind === "digest");
        });
        if (job) return state.trackers[slot].watch(job.id, job.kind);
      });
    }));
  }

  function submissionFailed(slot, err) {
    var tracker = state.trackers[slot];
    if (!err.status || err.status >= 500 || err.status === 408 || err.status === 429) {
      setProgress(t("reconnecting", "连接断了一下，正在自动接回原来那个任务…"), "live");
      return tracker.restore();
    }
    tracker.discard();
    if (slot === "material") setBusy(false); else setCompileBusy(false);
    setProgress(err.message, "error");
  }

  /* ------------------------------------------------------------------ form */

  function currentKind() {
    var checked = document.querySelector("input[name=rwKind]:checked");
    return checked ? checked.value : "idea";
  }

  function syncKindPlaceholder() {
    var area = $("rwText");
    var paper = currentKind() === "paper";
    function prompt(id, key) {
      var element = $(id);
      element.dataset.i18n = "research." + key;
      element.textContent = t(key, element.textContent);
    }
    prompt("rwPrompt", paper ? "prompt_paper" : "prompt_idea");
    prompt("rwPromptHint", paper ? "prompt_paper_hint" : "prompt_idea_hint");
    prompt("rwActionHint", paper ? "read_hint" : "run_hint");
    $("rwExamples").hidden = paper || !!area.value.trim();
    if (currentKind() === "paper") {
      area.placeholder = t(
        "text_ph_paper",
        "把论文的摘要或全文贴在这里（标题、理论、方法、数据、主要发现）。也可以从文件读入。"
      );
    } else {
      area.placeholder = t(
        "text_ph_idea",
        "例如：我想研究在一座 500 人的县城里，给低收入家庭发放租金补贴之后，他们的社交圈会不会扩大、压力会不会下降；和不发补贴的世界比较。"
      );
    }
  }

  function syncRunLabel() {
    var paper = currentKind() === "paper";
    $("rwSkipDigest").hidden = !paper;
    if (state.busy) return;
    $("rwRun").disabled = !state.trackers;
    $("rwSkipDigest").disabled = !state.trackers;
    $("rwRun").textContent = paper ? t("run_digest", "① 解读论文") : t("run", "生成实施方案");
  }

  /* A digest answers the material it was read from; once the material or
   * its kind changes it no longer does. */
  function dropDigest() {
    if (!state.digest) return;
    state.digest = null;
    if (!state.busy && state.trackers) state.trackers.material.discard();
    renderDigest();
  }

  function syncCount() {
    var limit = (state.context && state.context.limits && state.context.limits.material_chars) || 80000;
    $("rwExamples").hidden = currentKind() !== "idea" || !!$("rwText").value.trim();
    var n = Array.from($("rwText").value.trim()).length;
    var el = $("rwCount");
    el.textContent = n ? tf("chars", "{n} 字", { n: n }) : "";
    el.classList.toggle("is-over", n > limit);
    if (n > limit) el.textContent += " " + tf("chars_over", "（超出 {limit} 字的部分会被截断）", { limit: limit });
  }

  function fillProviders() {
    var select = $("rwProvider");
    var previous = select.value;
    select.innerHTML = gwHTML("");
    var routed = document.createElement("option");
    routed.value = "";
    routed.textContent = t("route_by_config", "按配置路由（默认模型）");
    select.appendChild(routed);
    ((state.context && state.context.providers) || []).forEach(function (provider) {
      var option = document.createElement("option");
      option.value = provider.name;
      option.textContent = provider.name + (provider.model ? " · " + provider.model : "") + (provider.is_default ? " ★" : "");
      select.appendChild(option);
    });
    if (previous) select.value = previous;
  }

  /* The same provider list as the top picker, as markup — the study card is
   * built as a string. Blank = whatever the config routes `sim` to. */
  function providerOptions(selected) {
    var chosen = String(selected || "");
    var options = [{ name: "", label: t("route_by_config", "按配置路由（默认模型）") }];
    ((state.context && state.context.providers) || []).forEach(function (provider) {
      options.push({
        name: provider.name,
        label: provider.name + (provider.model ? " · " + provider.model : "") + (provider.is_default ? " ★" : ""),
      });
    });
    return options.map(function (option) {
      return "<option value=\"" + esc(option.name) + "\"" + (option.name === chosen ? " selected" : "") + ">" +
        esc(option.label) + "</option>";
    }).join("");
  }

  function providerLabel(name) {
    if (!name) return t("route_by_config_short", "按配置路由");
    var found = ((state.context && state.context.providers) || []).filter(function (provider) {
      return provider.name === name;
    })[0];
    return found && found.model ? found.name + " · " + found.model : name;
  }

  function renderCatalogueNote() {
    var el = $("rwCatalogue");
    var cat = state.context && state.context.catalogue;
    if (!cat) {
      el.textContent = "";
      return;
    }
    if (cat.available) {
      el.textContent = tf("catalogue_ok", "功能目录：{path}（{n} 字）", { path: cat.path, n: cat.chars });
      el.classList.remove("rw-warn");
    } else {
      el.textContent = tf("catalogue_missing", "找不到功能目录 {path}，方案会只依据平台概况。", { path: cat.path });
      el.classList.add("rw-warn");
    }
  }

  function setProgress(text, mode) {
    var el = $("rwProgress");
    el.textContent = text || "";
    el.classList.toggle("is-live", mode === "live");
    el.classList.toggle("is-error", mode === "error");
  }

  function setBusy(busy) {
    state.busy = busy;
    $("rwSkipDigest").disabled = busy;
    if ($("rwForm")) $("rwForm").querySelectorAll("input, textarea, select, [data-example]").forEach(function (el) {
      el.disabled = busy;
    });
    if ($("rwDesignFromDigest")) $("rwDesignFromDigest").disabled = busy || !!(state.digest && state.digest.source && state.digest.source.text.trim() !== $("rwText").value.trim());
    if ($("rwRedigest")) $("rwRedigest").disabled = busy;
    if (busy) {
      // Flip the run button's label too. saveRunLabel() restores it correctly
      // even after a locale switch in the middle of a long run.
      if (typeof setButtonBusy === "function") {
        if (!state._rwRunRelease) state._rwRunRelease = setButtonBusy($("rwRun"), "research.running", "分析中…");
      } else {
        $("rwRun").disabled = true;
        $("rwRun").textContent = t("running", "分析中…");
      }
    } else {
      if (state._rwRunRelease) { state._rwRunRelease(); state._rwRunRelease = null; }
      $("rwRun").disabled = false;
      syncRunLabel();
    }
  }

  /* ---------------------------------------------------------------- upload */

  function readFile(file) {
    var name = (file.name || "").toLowerCase();
    var hint = $("rwFileHint");
    hint.textContent = tf("reading_file", "正在读取 {name}…", { name: file.name });
    if (name.endsWith(".pdf")) {
      var reader = new FileReader();
      reader.onload = function () {
        api("POST", "/api/research/extract", { name: file.name, data: reader.result })
          .then(function (data) {
            $("rwText").value = data.text || "";
            syncCount();
            hint.textContent = tf("extracted", "已读取 {name}：{pages} 页，{n} 字", {
              name: file.name,
              pages: data.pages,
              n: (data.text || "").length,
            });
            if ((data.warnings || []).length) hint.textContent += " · " + data.warnings.join(" · ");
            if (!$("rwTitle").value) $("rwTitle").value = file.name.replace(/\.pdf$/i, "");
            var paper = document.querySelector("input[name=rwKind][value=paper]");
            if (paper) {
              paper.checked = true;
              syncKindPlaceholder();
              syncRunLabel();
            }
            dropDigest();
          })
          .catch(function (err) {
            hint.textContent = t("extract_failed", "读取失败：") + err.message;
          });
      };
      reader.onerror = function () {
        hint.textContent = t("read_failed", "读不了这个文件。");
      };
      reader.readAsDataURL(file);
      return;
    }
    var textReader = new FileReader();
    textReader.onload = function () {
      $("rwText").value = String(textReader.result || "");
      syncCount();
      dropDigest();
      hint.textContent = tf("extracted", "已读取 {name}：{pages} 页，{n} 字", {
        name: file.name,
        pages: 1,
        n: $("rwText").value.length,
      });
    };
    textReader.onerror = function () {
      hint.textContent = t("read_failed", "读不了这个文件。");
    };
    textReader.readAsText(file);
  }

  /* --------------------------------------------------------------- analyse */

  function materialPayload() {
    return {
      kind: currentKind(),
      title: $("rwTitle").value.trim(),
      text: $("rwText").value.trim(),
      provider: $("rwProvider").value,
      language: (typeof window.getLocale === "function" && window.getLocale()) || "zh-CN",
    };
  }

  function needText() {
    if ($("rwText").value.trim()) return false;
    setProgress(t("need_text", "先写下研究想法，或粘贴论文内容。"), "error");
    $("rwText").focus();
    return true;
  }

  /* The form's button: a paper is read first, an idea goes straight to a plan. */
  function runPrimary() {
    if (currentKind() === "paper") runDigest();
    else runAnalysis(null);
  }

  function runDigest() {
    if (!state.trackers || state.busy || needText()) return;
    setBusy(true);
    setProgress(t("digesting", "正在解读论文…"), "live");
    var payload = materialPayload();
    payload.request_id = state.trackers.material.begin("digest");
    api("POST", "/api/research/digest", payload)
      .then(function (data) {
        return state.trackers.material.watch(data.job_id, "digest");
      })
      .catch(function (err) {
        return submissionFailed("material", err);
      });
  }

  function runAnalysis(digest) {
    if (!state.trackers || state.busy || needText()) return;
    var payload = materialPayload();
    if (digest) payload.digest = digest;
    state.materialSelection = state.selection;
    payload.request_id = state.trackers.material.begin("plan");
    setBusy(true);
    setProgress(t("starting", "正在提交…"), "live");
    api("POST", "/api/research/analyze", payload)
      .then(function (data) {
        poll(data.job_id);
      })
      .catch(function (err) {
        return submissionFailed("material", err);
      });
  }

  /* ---------------------------------------------------------------- digest */

  function lines(text) {
    return String(text || "").split("\n").map(function (line) {
      return line.trim();
    }).filter(Boolean);
  }

  function digestField(id, label, value, rows) {
    return "<label class=\"rw-field\"><span>" + esc(label) + "</span><textarea id=\"" + id + "\" rows=\"" + rows + "\">" +
      esc(value) + "</textarea></label>";
  }

  function renderDigest() {
    var host = $("rwDigest");
    var digest = state.digest;
    if (!digest) {
      host.hidden = true;
      host.innerHTML = gwHTML("");
      return;
    }
    var paper = digest.paper_digest || {};
    var html = "<h3>" + esc(t("digest_title", "2 · 论文解读（可修改）")) + "</h3>" +
      "<p class=\"rw-hint\">" + esc(t("digest_hint", "请对照原文核对模型提取的理论、方法、变量和发现。改正错误，删除没有依据的内容。后续方案将以这里为准。列表每行写一项。")) + "</p>";
    if (digest.source) {
      html += "<details class=\"rw-technical\"><summary>" + esc(t("digest_source", "查看解读所用的材料")) + "</summary><pre class=\"rw-runtime-note\">" + esc(digest.source.text) + "</pre><button class=\"btn tiny ghost\" id=\"rwRestoreMaterial\">" + esc(t("restore_material", "使用这份材料")) + "</button></details>";
      if (digest.source.text.trim() !== $("rwText").value.trim()) html += "<p class=\"rw-hint rw-warn\">" + esc(t("digest_source_changed", "原材料已修改。请重新解读，或恢复之前的材料后再设计实验。")) + "</p>";
    }
    if (digest.truncated) html += "<p class=\"rw-hint rw-warn\">" + esc(t("truncated", "（已截断）")) + "</p>";
    if (window.GAWorldResearchAssessment) html += window.GAWorldResearchAssessment.renderSource(digest.material_source, {language:viewLanguage()});
    html += digestField("rwDgOriginal", t("original_design", "原研究设计与出处（JSON，可以核对修改；没报告的项保留为未说明）"), JSON.stringify(digest.original_design || {}, null, 2), 12);
    html += digestField("rwDgTheory", t("theory", "理论框架"), paper.theory, 3);
    html += digestField("rwDgMethod", t("method", "方法与数据"), paper.method, 3);
    html += digestField("rwDgVariables", t("variables", "关键变量"), (paper.key_variables || []).join("\n"), 3);
    html += digestField("rwDgFindings", t("findings", "主要发现"), paper.findings, 3);
    html += digestField("rwDgQuestions", t("questions", "研究问题"), (digest.research_questions || []).join("\n"), 3);
    html += digestField("rwDgHypotheses", t("hypotheses", "假设"), (digest.hypotheses || []).join("\n"), 4);
    html += "<div class=\"rw-row\"><button class=\"btn ghost\" id=\"rwRedigest\">" + esc(t("redigest", "重新解读")) + "</button>" +
      "<button class=\"btn\" id=\"rwDesignFromDigest\">" + esc(t("design_from_digest", "③ 据此设计实验")) + "</button></div>";
    host.innerHTML = gwHTML(html);
    host.hidden = false;
    if ($("rwRestoreMaterial")) $("rwRestoreMaterial").addEventListener("click", function () { restoreMaterial(digest.source); renderDigest(); });
    $("rwRedigest").addEventListener("click", runDigest);
    $("rwDesignFromDigest").addEventListener("click", function () {
      try { runAnalysis(readDigest()); }
      catch (err) { setProgress(t("original_json_error", "原研究设计的 JSON 不合法：") + err.message, "error"); }
    });
    setBusy(state.busy);
  }

  function readDigest() {
    var original = JSON.parse($("rwDgOriginal").value || "{}");
    Object.keys(original).forEach(function (key) {
      if (original[key] && typeof original[key] === "object" && JSON.stringify(original[key]) !== JSON.stringify((state.digest.original_design || {})[key])) original[key].manual_edited = true;
    });
    return {
      original_design: original,
      paper_digest: {
        theory: $("rwDgTheory").value.trim(),
        method: $("rwDgMethod").value.trim(),
        key_variables: lines($("rwDgVariables").value),
        findings: $("rwDgFindings").value.trim(),
      },
      research_questions: lines($("rwDgQuestions").value),
      hypotheses: lines($("rwDgHypotheses").value),
    };
  }

  function poll(jobId) {
    return state.trackers.material.watch(jobId, "plan");
  }

  /* ----------------------------------------------------------------- plans */

  function refreshHistory() {
    return api("GET", "/api/research/plans").then(function (data) {
      state.plans = data.plans || [];
      renderHistory();
      renderTopMeta();
    });
  }

  function openPlan(planId, designNumber) {
    if (!planId) return Promise.resolve();
    var current = beginSelection();
    setProgress(t("loading_record", "正在读取记录…"), "live");
    return api("GET", "/api/research/plans/" + encodeURIComponent(planId))
      .then(function (plan) {
        if (!current()) return;
        if (plan.id !== planId) throw new Error(planId);
        var linked = state.study && state.study.plan_id === plan.id;
        if (!discardEditors(linked ? ["rwPlanEditor"] : ["rwPlanEditor", "rwProtocolEditor"])) {
          setProgress("", "");
          return;
        }
        if (!linked) clearStudy();
        state.plan = plan;
        state.compileProvider = $("rwProvider").value;
        var choices = planDesigns(plan);
        var index = Number(designNumber) - 1;
        if (!designNumber && linked && state.study.source_plan) {
          var original = JSON.stringify(state.study.source_plan.design);
          index = choices.findIndex(function (d) { return JSON.stringify(d) === original; });
        }
        state.designIndex = choices[index] ? index : (plan.recommended_design || 0);
        renderPlan();
        selectView("plan");
      })
      .catch(function (err) {
        if (current()) window.GAWorldResearchFlow.error(err);
      });
  }

  function editPlan() {
    var plan = state.plan;
    if (!plan) return;
    if (!$("rwPlanEditor").hidden) return $("rwPlanEditor").scrollIntoView({block: "start"});
    window.ResearchEditors.open($("rwPlanEditor"), "plan", plan, function (edited) {
      var content = {};
      ["title", "summary", "research_questions", "hypotheses", "design", "designs", "recommended_design", "steps"].forEach(function (key) { content[key] = edited[key]; });
      return api("POST", "/api/research/plans/" + encodeURIComponent(plan.id) + "/update", { plan: content })
        .then(function (saved) {
          if (state.plan === plan) { state.plan = saved; renderPlan(); syncRecordLink(); }
          return refreshHistory();
        });
    });
  }

  function editProtocol() {
    var study = state.study;
    if (!study) return;
    if (!$("rwProtocolEditor").hidden) return $("rwProtocolEditor").scrollIntoView({block: "start"});
    window.ResearchEditors.open($("rwProtocolEditor"), "protocol", study.protocol, function (edited) {
      return api("POST", "/api/research/studies/" + encodeURIComponent(study.id) + "/update", { protocol: edited })
        .then(function () { if (state.study === study) return openStudy(study.id); }).then(refreshStudies);
    });
  }

  function reviseStudy() {
    if (!state.study) return;
    var selection = state.selection;
    api("POST", "/api/research/studies/" + encodeURIComponent(state.study.id) + "/revise", {})
      .then(function (data) {
        if (selection !== state.selection) return;
        return openStudy(data.study_id).then(function (draft) { if (draft) editProtocol(); });
      }).then(refreshStudies)
      .catch(function (err) { setStudyProgress(err.message, "error"); });
  }

  function createFollowUp(study, change, status, requestId) {
    var request = state.selection;
    return api("POST", "/api/research/studies/" + encodeURIComponent(study.id) + "/revise", {follow_up: change, request_id: requestId})
      .then(function (draft) {
        if (request !== state.selection || !state.study || state.study.id !== study.id) return refreshStudies();
        var link = document.createElement("a");
        link.href = gwURL("?study_id=" + encodeURIComponent(draft.study_id));
        link.textContent = t("follow_open", "打开修订草稿");
        status.replaceChildren(link);
        return openStudy(draft.study_id).then(function () {
          if (state.study && state.study.id === draft.study_id && $("rwPreflightHeading")) $("rwPreflightHeading").focus();
          refreshStudies().catch(function () { /* The saved draft is already open or linked. */ });
        });
      });
  }

  function saveMarkdown(data) {
    var blob = new Blob([data.markdown], { type: "text/markdown;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = gwURL(url);
    link.download = data.filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () {
      URL.revokeObjectURL(url);
    }, 1000);
    return tf("downloaded", "已下载 {filename}（{kb}KB）", {
      filename: data.filename,
      kb: Math.max(1, Math.round((data.bytes || blob.size) / 1024)),
    });
  }

  function downloadPlan() {
    if (!state.plan) return;
    api("GET", "/api/research/plans/" + encodeURIComponent(state.plan.id) + "/export")
      .then(function (data) {
        setProgress(saveMarkdown(data), "");
      })
      .catch(function (err) {
        setProgress(t("failed", "分析失败：") + err.message, "error");
      });
  }

  /* --------------------------------------------------------------- studies */
  /* A study is a plan carried through protocol → approval → run → verdicts →
   * report. Compiling and running are jobs; the card re-reads the study
   * between stages, so what it shows is always what is on disk. */

  function stageLabel(stage) {
    return {
      protocol: t("stage_protocol", "待批准"),
      approved: t("stage_approved", "已批准"),
      running: t("stage_running", "运行中"),
      evaluated: t("stage_evaluated", "已出结论"),
      reported: t("stage_reported", "已出报告"),
      error: t("stage_error", "出错"),
    }[stage] || stage || "";
  }

  function verdictBadge(verdict) {
    var label = {
      supported: t("verdict_supported", "支持这条假设"),
      contradicted: t("verdict_contradicted", "与预测相反"),
      inconclusive: t("verdict_inconclusive", "说不清"),
      unmeasured: t("verdict_unmeasured", "没测到"),
    }[verdict] || verdict || "";
    return "<span class=\"rw-verdict rw-verdict-" + esc(verdict) + "\">" + esc(label) + "</span>";
  }

  function roleLabel(role) {
    return {
      baseline: t("role_baseline", "基准世界"),
      treatment: t("role_treatment", "实验组"),
      placebo: t("role_placebo", "对照事件组"),
    }[role] || role || "";
  }

  function surveyKindLabel(kind) {
    return {
      scale: t("survey_scale", "量表"),
      boolean: t("survey_boolean", "是/否"),
      open: t("survey_open", "开放题（不计分）"),
    }[kind] || kind || "";
  }

  function directionLabel(direction) {
    return {
      increase: t("direction_increase", "上升"),
      decrease: t("direction_decrease", "下降"),
    }[direction] || direction || "";
  }

  function num(value, signed) {
    if (value === null || value === undefined || isNaN(Number(value))) return "—";
    var n = Number(value);
    return (signed && n > 0 ? "+" : "") + n.toFixed(4);
  }

  function setStudyProgress(text, mode) {
    var el = $("rwStudyProgress");
    if (!el) return;
    el.textContent = text || "";
    el.classList.toggle("is-live", mode === "live");
    el.classList.toggle("is-error", mode === "error");
  }

  function progressLabel(progress) {
    var percent = Math.max(0, Math.min(1, Number(progress) || 0)) * 100;
    if (percent > 0 && percent < 0.01) return "<0.01%";
    if (percent >= 99.995 && percent < 100) return ">99.99%";
    return percent.toFixed(2).replace(/\.?0+$/, "") + "%";
  }

  function duration(seconds) {
    var minutes = Math.max(1, Math.ceil(Number(seconds) / 60));
    if (Number(seconds) < 60) return tf("duration_seconds", "{n} 秒", { n: Math.max(0, Math.round(seconds)) });
    if (minutes < 60) return tf("duration_minutes", "{n} 分钟", { n: minutes });
    return tf("duration_hours", "{h} 小时 {m} 分钟", { h: Math.floor(minutes / 60), m: minutes % 60 });
  }

  function renderStudyRunStatus(job) {
    renderRuntimeMetrics(job, state.study);
    var panel = $("rwRunStatus");
    if (!panel) return;
    panel.hidden = !job;
    if (!job) return;
    var paused = !!job.paused;
    var stopping = !!job.stopping;
    var percent = Math.max(0, Math.min(1, Number(job.progress) || 0)) * 100;
    var label = progressLabel(job.progress);
    $("rwRunPercent").textContent = label;
    $("rwRunBar").value = percent;
    $("rwRunBar").setAttribute("aria-valuetext", label);
    $("rwRunLabel").textContent = stopping ? t("stage_stopping", "正在停止…")
      : paused ? t("stage_paused", "已暂停")
      : job.status === "done" ? t("run_complete", "运行完成")
      : job.status === "stopped" ? t("stage_stopped", "已停止")
      : job.status === "error" ? t("stage_error", "出错")
      : state.study && state.study.stage === "evaluated" ? t("statistics_ready", "统计完成 · 补充解读中") : t("stage_running", "运行中");
    $("rwRunMessage").textContent = job.message || "";
    $("rwRunElapsed").textContent = tf("run_elapsed", "已运行 {time}", { time: duration(job.elapsed_seconds || 0) });
    var remaining = state.study && state.study.stage === "evaluated" ? null : job.remaining_seconds;
    $("rwRunRemaining").textContent = stopping ? t("stop_pending", "正在结束当前任务…")
      : job.status !== "running" ? ""
      : remaining === null || remaining === undefined ? t("eta_pending", "剩余时间：正在估算…")
      : tf(paused ? "eta_paused" : "eta_remaining", paused ? "继续后预计还需约 {time}" : "预计剩余约 {time}", { time: duration(remaining) });
    $("rwRunHint").textContent = job.status === "running"
      ? (state.study && state.study.stage === "evaluated" ? t("statistics_ready_hint", "统计结果已保存，可先阅读和下载报告。补充解读失败不会丢失统计结果。") : t("run_control_hint", "时间是按现在的进度粗估的，暂停的时间不算在内。问卷、评分和解读会在当前这次调用结束后暂停或停下。")) : "";
    panel.classList.toggle("is-paused", paused);
    panel.classList.toggle("is-stopping", stopping);
  }

  function createStudy() {
    if (!state.plan || state.compiling || !state.trackers) return;
    state.compileSelection = state.selection;
    setCompileBusy(true);
    var autopilot = !!($("rwAutopilot") && $("rwAutopilot").checked);
    setProgress(t("compiling", "正在把方案写成固定协议…"), "live");
    api("POST", "/api/research/studies", {
      plan_id: state.plan.id,
      request_id: state.trackers.compile.begin("study"),
      design_index: (state.plan.designs || []).length > 1 ? state.designIndex : undefined,
      provider: $("rwCompileProvider").value,
      autopilot: autopilot,
    })
      .then(function (data) {
        pollStudyJob(data.job_id);
      })
      .catch(function (err) {
        return submissionFailed("compile", err);
      });
  }

  function pollStudyJob(jobId) {
    return state.trackers.compile.watch(jobId, "study");
  }

  function pollStudyRun(jobId) {
    clearTimeout(state.studyPollTimer);
    if (!state.study) return;
    var studyId = state.study.id;
    var request = state.studyRequest;
    var current = function () { return request === state.studyRequest && state.study && state.study.id === studyId; };
    Promise.all([
      api("GET", "/api/research/jobs/" + encodeURIComponent(jobId)),
      api("GET", "/api/research/studies/" + encodeURIComponent(studyId)),
    ])
      .then(function (data) {
        if (!current()) return;
        var job = data[0];
        var study = data[1];
        var changed = state.study.stage !== study.stage || state.study.paused !== study.paused ||
          state.study.stopping !== study.stopping || state.study.live !== study.live ||
          JSON.stringify(state.study.evaluation || {}) !== JSON.stringify(study.evaluation || {});
        study.run_status = job;
        state.study = study;
        if (changed) renderStudy();
        renderStudyRunStatus(job);
        if (job.status === "running") {
          state.studyPollTimer = setTimeout(function () {
            pollStudyRun(jobId);
          }, document.hidden ? 15000 : POLL_MS);
          return;
        }
        // The parallel detail request may have arrived before this terminal
        // job status. Read again so the final report and controls are current.
        return api("GET", "/api/research/studies/" + encodeURIComponent(studyId)).then(function (finalStudy) {
          if (!current()) return;
          finalStudy.run_status = job;
          state.study = finalStudy;
          renderStudy();
          if (job.status === "error") setStudyProgress(t("study_failed", "研究失败：") + (job.message || ""), "error");
          return refreshStudies();
        });
      })
      .catch(function (err) {
        if (!current()) return;
        // A job that cannot be read any more (restart, evicted record) is not
        // a study stuck at 运行中: re-read the study, which the server has by
        // then marked interrupted, so its buttons come back.
        var message = t("task_lost", "任务丢失了：") + err.message;
        api("GET", "/api/research/studies/" + encodeURIComponent(studyId)).then(function (study) {
          if (!current()) return;
          state.study = study;
          renderStudy();
          setStudyProgress(message, "error");
          if (study.live && study.active_job_id) {
            state.studyPollTimer = setTimeout(function () { if (current()) pollStudyRun(study.active_job_id); }, POLL_MS * 2);
          } else {
            refreshStudies();
          }
        }).catch(function () {
          if (!current()) return;
          setStudyProgress(message, "error");
          state.studyPollTimer = setTimeout(function () { if (current()) pollStudyRun(jobId); }, POLL_MS * 2);
        });
      });
  }

  function refreshStudies() {
    return api("GET", "/api/research/studies").then(function (data) {
      state.studies = data.studies || [];
      renderStudies();
    });
  }

  function openStudy(studyId, actionSelection) {
    if (!studyId) return Promise.resolve();
    var refresh = actionSelection !== undefined;
    var request = state.studyRequest;
    var current = refresh ? function () { return request === state.studyRequest; } : beginSelection();
    if (!refresh) setProgress(t("loading_record", "正在读取记录…"), "live");
    return api("GET", "/api/research/studies/" + encodeURIComponent(studyId))
      .then(function (study) {
        if (!current()) return;
        if (study.id !== studyId) throw new Error(studyId);
        var linked = state.plan && state.plan.id === study.plan_id;
        var editors = linked ? [] : ["rwPlanEditor"];
        if (!state.study || state.study.id !== study.id) editors.push("rwProtocolEditor");
        if (!discardEditors(editors)) { setProgress("", ""); return; }
        clearTimeout(state.studyPollTimer);
        ++state.studyRequest;
        state.providerResult = null;
        if (!linked) { state.plan = null; renderPlan(); }
        state.study = study;
        state.logSource = "";
        logStream.activate(study.id, study.attempt || 1, study.live);
        renderStudy();
        if (!refresh || actionSelection === state.selection) selectView("study");
        if (study.active_job_id) pollStudyRun(study.active_job_id);
        return study;
      })
      .catch(function (err) {
        if (current()) window.GAWorldResearchFlow.error(err);
      });
  }

  function studyAction(action, body) {
    if (!state.study || state.studyActionPending) return;
    var id = state.study.id;
    var request = state.studyRequest;
    var selection = state.selection;
    state.studyActionPending = true;
    ["rwPauseStudy", "rwResumeStudy", "rwStopStudy", "rwRunStudy", "rwApprove", "rwApproveRun", "rwRecheck"].forEach(function (id) {
      if ($(id)) $(id).disabled = true;
    });
    setStudyProgress("…", "live");
    api("POST", "/api/research/studies/" + encodeURIComponent(id) + "/" + action, body || {})
      .then(function (data) {
        state.studyActionPending = false;
        if (request !== state.studyRequest) return;
        // The card is rebuilt by openStudy, so anything the server wants said
        // has to be written into the fresh one.
        return openStudy(id, selection).then(function (study) {
          if (study) setStudyProgress(data.note || "", data.note ? "error" : "");
          return refreshStudies();
        });
      })
      .catch(function (err) {
        state.studyActionPending = false;
        if (request !== state.studyRequest) return;
        renderStudy();
        setStudyProgress(err.message, "error");
      });
  }

  function resetStudy() {
    if (!state.study) return;
    if (!window.confirm(t("reset_ask", "清空这次运行的结果并重新运行？已有的平行世界产物会保留，重跑会另起一份。"))) return;
    studyAction("reset", { run: true });
  }

  function recheckStudy() {
    studyAction("update", {
      seeds: $("rwKnobSeeds").value,
      sim_days: $("rwKnobDays").value,
      execution_mode: $("rwKnobMode").value,
      agent_ids: $("rwKnobAgents").value,
      sim_provider: $("rwKnobSimProvider").value,
      max_parallel: $("rwKnobParallel").value,
      call_budget: $("rwKnobBudget").value,
      http_budget: $("rwKnobHttpBudget").value,
    });
  }

  function downloadStudyReport() {
    if (!state.study) return;
    api("GET", "/api/research/studies/" + encodeURIComponent(state.study.id) + "/report")
      .then(function (data) {
        setStudyProgress(saveMarkdown(data), "");
      })
      .catch(function (err) {
        setStudyProgress(err.message, "error");
      });
  }

  function deleteStudy(id) {
    if (!id || !window.confirm(t("delete_study_ask", "删除这项研究？平行世界的运行产物不会删除。"))) return;
    api("POST", "/api/research/studies/" + encodeURIComponent(id) + "/delete", {})
      .then(function () {
        if (state.study && state.study.id === id) {
          $("rwProtocolEditor").hidden = true;
          $("rwProtocolEditor").replaceChildren();
          clearStudy();
          if (state.view === "study") selectView(state.plan ? "plan" : "material");
        }
        if (state.manuscript.studyId === id) {
          state.manuscript.studyId = "";
          state.manuscript.paper = state.manuscript.audit = null;
          manuscriptBusy(false);
          window.GAWorldResearchLinks.update({manuscript_study: null});
        }
        return refreshStudies();
      })
      .catch(function (err) { setProgress(err.message, "error"); });
  }

  function findingCard(finding, labels) {
    // Older servers send the original prose-only summary.
    if (!labels || !finding.uncertainty) {
      return "<article class=\"rw-reading-finding\"><strong>" + esc(finding.id) + " · " + esc(finding.text) + "</strong><p>" + esc(finding.title) + "</p><p>" + esc(finding.evidence) + "</p>" +
        (finding.limit ? "<p class=\"rw-reading-limit\">" + esc(finding.limit) + "</p>" : "") + "</article>";
    }
    function notes(key) {
      var items = finding[key] || [];
      if (!items.length) return "";
      return "<div><dt>" + esc(labels[key]) + "</dt><dd>" +
        items.map(function (text) { return "<p>" + esc(text) + "</p>"; }).join("") + "</dd></div>";
    }
    return "<article class=\"rw-reading-finding\"><div class=\"rw-finding-top\"><h5>" +
      esc([finding.id, finding.title !== finding.id && finding.title].filter(Boolean).join(" · ")) +
      "</h5><strong class=\"rw-finding-verdict\">" + esc(finding.text) + "</strong></div>" +
      (finding.comparison ? "<p class=\"rw-finding-comparison\">" + esc(finding.comparison) + "</p>" : "") +
      "<dl class=\"rw-finding-notes\">" + notes("observations") + notes("uncertainty") + "</dl>" +
      (finding.limit ? "<p class=\"rw-reading-limit\">" + esc(finding.limit) + "</p>" : "") +
      (finding.follow_up ? "<div class=\"rw-follow-up\" data-rw-follow-up=\"" + esc(finding.id) + "\"></div>" : "") +
      (finding.evidence ? "<details class=\"rw-finding-record\"><summary>" + esc(labels.reasons) + "</summary><p>" + esc(finding.evidence) + "</p></details>" : "") +
      "</article>";
  }

  function revisionSummary(revision) {
    if (!revision) return "";
    var labels = revision.labels;
    var cards = revision.rows.map(function (row) {
      var changes = row.changes.map(function (line) { return "<li>" + esc(line) + "</li>"; }).join("");
      var metrics = row.metrics.map(function (metric) {
        return "<tr><th scope=\"row\">" + esc(metric.label) + "</th><td>" + esc(metric.before) + "</td><td>" + esc(metric.after) + "</td></tr>";
      }).join("");
      return "<article class=\"rw-revision-card\"><h6>" + esc([row.id, row.statement].filter(Boolean).join(" · ")) + "</h6>" +
        "<dl><dt>" + esc(labels.design) + "</dt><dd><ul>" + changes + "</ul></dd>" +
        "<dt>" + esc(labels.conclusion) + "</dt><dd>" + esc(row.conclusion) + "</dd>" +
        "<dt>" + esc(labels.evidence) + "</dt><dd>" + esc(row.evidence) + "</dd></dl>" +
        "<details><summary>" + esc(labels.details) + "</summary><table><thead><tr><th scope=\"col\">" +
        esc(labels.metric) + "</th><th scope=\"col\">" + esc(labels.before) + "</th><th scope=\"col\">" +
        esc(labels.after) + "</th></tr></thead><tbody>" + metrics + "</tbody></table></details></article>";
    }).join("");
    return "<section class=\"rw-revision\" aria-label=\"" + esc(revision.title) + "\"><h5>" + esc(revision.title) +
      "</h5><p>" + esc(revision.notice) + "</p>" + cards + "</section>";
  }

  function readingSummary(brief) {
    if (!brief) return "";
    return "<section class=\"rw-reading\" aria-label=\"" + esc(brief.title) + "\"><h4>" + esc(brief.title) + "</h4>" +
      "<p class=\"rw-reading-lead\">" + esc(brief.lead) + "</p><dl class=\"rw-reading-facts\">" +
      (brief.facts || []).map(function (fact) { return "<div><dt>" + esc(fact.label) + "</dt><dd>" + esc(fact.text) + "</dd></div>"; }).join("") + "</dl>" +
      revisionSummary(brief.revision) + (brief.findings || []).map(function (finding) {
        return findingCard(finding, brief.finding_labels);
      }).join("") + (brief.terms ? "<details class=\"rw-reading-terms\"><summary>" + esc(brief.terms_title) + "</summary><dl>" + brief.terms.map(function (term) { return "<dt>" + esc(term.label) + "</dt><dd>" + esc(term.text) + "</dd>"; }).join("") + "</dl></details>" : "") + "<p class=\"rw-reading-notice\">" + esc(brief.notice) + "</p><p class=\"rw-reading-next\">" + esc(brief.next) + "</p></section>";
  }

  function wrapTable(table) {
    if (table.parentElement.classList.contains("rw-table-scroll")) return;
    var scroll = document.createElement("div");
    scroll.className = "rw-table-scroll";
    table.parentNode.insertBefore(scroll, table);
    scroll.appendChild(table);
  }

  function renderStudy() {
    var host = $("rwStudy");
    var study = state.study;
    syncSteps();
    document.dispatchEvent(new CustomEvent("research-study-selected", { detail: study }));
    if (!study) {
      logStream.stop();
      host.hidden = true;
      host.innerHTML = gwHTML("");
      return;
    }
    var protocol = study.protocol || {};
    var preflight = study.preflight || {};
    var stage = study.stage || "";
    var hasResults = window.ResearchEditors.hasResults(study);
    var editable = !study.live && !hasResults && (stage === "protocol" || stage === "error");
    var canEdit = editable || (!study.live && !hasResults && stage === "approved");
    var sample = protocol.sample || {};
    var validity = protocol.validity || {};

    var badges = [
      "<span class=\"rw-badge rw-stage-" + esc(stage) + "\">" + esc(stage === "protocol" ? (preflight.ok ? t("draft_ready", "待批准 · 可运行") : t("draft_blocked", "需修正")) : stageLabel(stage)) + "</span>",
      "<span class=\"rw-badge\">" + esc(t("plan_of_study", "来源方案") + "：" + (study.plan_id || "")) + "</span>",
      "<span class=\"rw-badge\">" + esc(fmtTime(study.created_at)) + "</span>",
    ];
    if (!study.plan_id) badges.splice(1, 1);
    if (study.autopilot) badges.push("<span class=\"rw-badge\">" + esc(t("autopilot_short", "自动执行")) + "</span>");
    if (study.paused) badges.push("<span class=\"rw-badge rw-stage-paused\">" + esc(t("stage_paused", "已暂停")) + "</span>");
    var actions = [];
    var more = [];
    if (reviewable(study)) {
      var reviewDisabled = state.manuscript.busy ? " disabled" : "";
      actions.push('<button class="btn" id="rwDraftStudy"' + reviewDisabled + '>' + esc(draftLabel(study.id)) + '</button>');
      actions.push('<button class="btn tiny ghost" id="rwReviewStudy"' + reviewDisabled + '>' + esc(t("review_study", "带入论文评审")) + '</button>');
    }
    if ((state.context || {}).workspace && state.context.workspace.mode === "multi_user") {
      more.push('<a class="btn tiny ghost" target="_top" href="/console#publish?kind=study&id=' + encodeURIComponent(study.id) + '">' + esc(t("publish_study", "发布成果")) + '</a>');
    }
    actions.push("<button class=\"btn tiny ghost\" id=\"rwCreateBatch\">" + esc(t("batch_open", "多模型 / 跨城 / 重复实验")) + "</button>");
    if (!study.live && executionMode(protocol) !== "daily_brief") more.push("<button class=\"btn tiny ghost\" id=\"rwQuickStudy\">" + esc(t("quick_create", "创建快速试跑版本")) + "</button>");
    if (canEdit) actions.push("<button class=\"btn tiny ghost\" id=\"rwEditProtocol\">" + esc(t("edit_protocol", "编辑运行方案")) + "</button>");
    actions.push("<button class=\"btn tiny ghost\" id=\"rwReviseStudy\">" + esc(t("revise_study", "复制并修订")) + "</button>");
    if (study.plan_id) more.push("<button class=\"btn tiny ghost\" id=\"rwSourcePlan\">" + esc(t("open_source_plan", "打开实施方案")) + "</button>");
    if (!study.live) actions.push("<button class=\"btn tiny ghost\" id=\"rwCurrentSamplePilot\" hidden>" + esc(t("quick_current_sample", "改用当前城市创建独立探索版（样本会改变）")) + "</button>");
    if (editable) {
      var can = preflight.ok ? "" : " disabled";
      actions.push("<button class=\"btn tiny\" id=\"rwApprove\"" + can + ">" + esc(t("approve", "批准")) + "</button>");
      actions.push("<button class=\"btn tiny\" id=\"rwApproveRun\"" + can + ">" + esc(t("approve_run", "批准并运行")) + "</button>");
    }
    if (stage === "approved" && !study.live) actions.push("<button class=\"btn tiny\" id=\"rwRunStudy\">" + esc(t("run_study", "运行")) + "</button>");
    if (study.live) {
      var disabled = study.stopping || state.studyActionPending ? " disabled" : "";
      actions.push(study.paused
        ? "<button class=\"btn tiny\" id=\"rwResumeStudy\"" + disabled + ">" + esc(t("resume", "继续")) + "</button>"
        : "<button class=\"btn tiny ghost\" id=\"rwPauseStudy\"" + disabled + ">" + esc(t("pause", "暂停")) + "</button>");
      actions.push("<button class=\"btn tiny ghost danger\" id=\"rwStopStudy\"" + disabled + ">" + esc(t(study.stopping ? "stage_stopping" : "stop", study.stopping ? "正在停止…" : "停止")) + "</button>");
    }
    // Anything that has already run — including a run cut short — can be put
    // back to the starting line. The old worlds stay on disk.
    if (!study.live && (stage === "evaluated" || stage === "reported" || stage === "error" || (study.runs || []).length)) {
      more.push("<button class=\"btn tiny ghost\" id=\"rwResetStudy\">" + esc(t("reset_run", "重置运行")) + "</button>");
    }
    actions.push("<button class=\"btn tiny ghost\" id=\"rwDownloadStudy\">" + esc(t("download_report", "下载报告")) + "</button>");
    if (!study.live) more.push("<button class=\"btn tiny ghost danger\" id=\"rwDeleteStudy\">" + esc(t("delete_study", "删除研究")) + "</button>");

    if (more.length) actions.push('<details class="rw-more"><summary>' + esc(t("study_more", "更多操作")) +
      '</summary><div class="rw-actions">' + more.join("") + '</div></details>');

    var html = "<div class=\"rw-result-head\"><div><h3>" + esc(study.title || study.id) + "</h3><div class=\"rw-badges\">" + badges.join("") + "</div></div>" +
      "<div class=\"rw-actions\">" + actions.join("") + "</div></div>" +
      "<div class=\"rw-run-status\" id=\"rwRunStatus\" hidden>" +
      "<div class=\"rw-run-summary\"><strong id=\"rwRunLabel\"></strong><strong id=\"rwRunPercent\"></strong></div>" +
      "<progress id=\"rwRunBar\" max=\"100\" value=\"0\" aria-label=\"" + esc(t("run_bar_label", "研究运行进度")) + "\"></progress>" +
      "<p id=\"rwRunMessage\"></p><div class=\"rw-run-times\"><span id=\"rwRunElapsed\"></span><span id=\"rwRunRemaining\"></span></div>" +
      "<p class=\"rw-run-hint\" id=\"rwRunHint\"></p></div>" +
      "<p class=\"rw-progress\" id=\"rwStudyProgress\" aria-live=\"polite\"></p>";
    html += readingSummary(study.reading);
    if (window.ResearchAdmission) html += window.ResearchAdmission.renderDiagnostic(study.diagnostic, {language:viewLanguage()});
    if (study.error && !(study.diagnostic || {}).code) html += "<p class=\"rw-rationale rw-warn\">" + esc(briefFailureMessage(study.error)) + "</p>";
    if (editable && !preflight.ok) html += "<p class=\"rw-rationale rw-warn\">" + esc(t("approval_blocked", "批准被阻止：请编辑运行方案或重新检查。") + " " + (preflight.errors || []).join("；")) + "</p>";
    if (Object.keys(study.source_plan || {}).length > 1) html += "<details class=\"rw-source-plan\"><summary>" + esc(t("source_plan_snapshot", "查看编译时的实施方案（历史版本）")) + "</summary><pre>" + esc(study.source_plan.markdown || JSON.stringify(study.source_plan, null, 2)) + "</pre></details>";
    if (protocol.purpose === "exploratory" || executionMode(protocol) === "daily_brief") {
      html += "<p class=\"rw-rationale rw-warn\">" + esc(t("quick_evidence", "此版本用于试运行和初步观察，无法正式检验假设。原研究保持不变。下方列出抽样和随机起点的变化。")) + "</p>";
    }
    if (study.parent_study_id) html += "<p class=\"rw-hint\">" + esc(t("quick_parent", "原研究") + "：" + study.parent_study_id) + "</p><pre class=\"rw-runtime-note\">" + esc(JSON.stringify(study.protocol_changes || {}, null, 2)) + "</pre>";
    if (editable && study.parent_study_id && executionMode(protocol) === "daily_brief" && !preflight.ok) {
      html += "<button class=\"btn tiny ghost\" id=\"rwExcludeIncompatible\">" + esc(t("quick_exclude", "排除不兼容指标及相关假设（仅当前探索版本）")) + "</button>";
    }
    html += "<details class=\"rw-technical\"><summary>" + esc(t("technical_details", "运行统计与模型诊断")) + "</summary><pre id=\"rwRunMetrics\" class=\"rw-runtime-note\"></pre>" +
      "<div class=\"rw-row\"><button class=\"btn tiny ghost\" id=\"rwCheckProvider\">" + esc(t("provider_inspect", "检查模型配置与本地连接")) + "</button>" +
      "<button class=\"btn tiny ghost\" id=\"rwProbeProvider\">" + esc(t("provider_probe", "测试生成（一次模型调用）")) + "</button></div>" +
      "<pre id=\"rwProviderResult\" class=\"rw-runtime-note\">" + esc(state.providerResult ? JSON.stringify(state.providerResult, null, 2) : "") + "</pre></details>" +
      "<details class=\"rw-log-panel\"><summary>" + esc(t("log_title", "运行日志")) + "</summary>" +
      "<div class=\"rw-row\"><select id=\"rwLogSource\" aria-label=\"" + esc(t("log_source", "日志来源")) + "\"></select>" +
      "<label><input type=\"checkbox\" id=\"rwLogScroll\"" + (state.autoScroll ? " checked" : "") + " /> " + esc(t("log_scroll", "自动滚动")) + "</label>" +
      "<button class=\"btn tiny ghost\" id=\"rwLogRefresh\">" + esc(t("log_refresh", "刷新日志")) + "</button></div>" +
      "<pre id=\"rwLogOutput\" tabindex=\"0\"></pre><p id=\"rwLogError\" class=\"rw-warn\"></p></details>";
    var actual = study.runtime || {};
    if (actual.actual_agent_ids) html += "<p class=\"rw-hint\">" + esc(t("actual_sample", "实际参与人数") + "：" + actual.actual_agent_ids.length + " · " + (actual.actual_city || "") + " · " + (actual.actual_provider || "")) + "</p>";

    var pf = "";
    var budget = preflight.budget || {};
    if (budget.estimated_calls !== undefined) {
      pf += "<p class=\"rw-rationale\"><b>" + esc(budget.components ? t("budget", "估算调用量") : t("budget_historical", "历史预算（按旧规则估的）")) + "：</b>" +
        esc(Number(budget.estimated_calls).toLocaleString() + " / " + Number(budget.limit).toLocaleString() +
          "（" + t("budget_simulation_only", "主体仿真") + "：" + budget.agents + " × " + budget.sim_days + "d × " + budget.calls_per_agent_day + " × " + budget.worlds + " × " + budget.seeds + "）") + "</p>";
    }
    if (protocol.fast && !budget.components) pf += "<p class=\"rw-hint rw-warn\">" + esc(t("budget_legacy_hint", "旧预算把精简认知的调用量算少了。重新检查或重跑时，会按现在的规则重新估。")) + "</p>";
    if (budget.components) pf += "<p class=\"rw-hint\">" + esc(Object.keys(budget.components).map(function (key) { return key + ": " + budget.components[key]; }).join(" · ")) + "</p>";
    if (budget.estimate_note) pf += "<p class=\"rw-hint\">" + esc(t("estimate_note", "这个粗估不算失败重试和插件带来的额外调用。精简认知模式下，日内循环照常跑。")) + "</p>";
    (preflight.errors || []).forEach(function (item) {
      pf += "<div class=\"rw-gap\"><b>" + esc(item) + "</b></div>";
    });
    (preflight.warnings || []).forEach(function (item) {
      pf += "<div class=\"rw-gap rw-gap-warn\">" + esc(item) + "</div>";
    });
    if (window.ResearchAdmission) pf += window.ResearchAdmission.renderChecks(preflight, {language:viewLanguage(),editable:editable});
    var origin = (study.protocol_changes || {}).follow_up;
    html += "<h4 id=\"rwPreflightHeading\" tabindex=\"-1\">" + esc(t("preflight", "开跑前的检查")) + "</h4>";
    if (origin && study.parent_study_id) {
      var source = study.parent_study_id + " · " + origin.hypothesis_id;
      html += "<p class=\"rw-follow-origin\">" + esc(window.__f("research.follow_origin", {id: source})) + "</p>";
    }
    html += pf;

    if (editable) {
      html += "<h4>" + esc(t("prereg", "事先写死的设定")) + "</h4><div class=\"rw-knobs\">" +
        "<label class=\"rw-field\"><span>" + esc(t("knobs_seeds", "随机起点（逗号分隔）")) + "</span><input id=\"rwKnobSeeds\" value=\"" + esc((validity.seeds || []).join(", ")) + "\" /></label>" +
        "<label class=\"rw-field\"><span>" + esc(t("knobs_days", "仿真天数")) + "</span><input id=\"rwKnobDays\" type=\"number\" min=\"1\" value=\"" + esc(protocol.sim_days) + "\" /></label>" +
        "<label class=\"rw-field\"><span>" + esc(t("knobs_agents", "参与居民 id（留空 = 全部）")) + "</span><input id=\"rwKnobAgents\" value=\"" + esc((sample.agent_ids || []).join(", ")) + "\" /></label>" +
        "<label class=\"rw-field\"><span>" + esc(t("knobs_parallel", "每项研究的世界并发数")) + "</span><input id=\"rwKnobParallel\" type=\"number\" min=\"1\" max=\"4\" value=\"" + esc(protocol.max_parallel || 2) + "\" /></label>" +
        "<label class=\"rw-field\"><span>" + esc(t("knobs_sim_provider", "模拟居民使用的模型")) + "</span>" +
        "<select id=\"rwKnobSimProvider\">" + providerOptions(protocol.sim_provider) + "</select></label>" +
        "<label class=\"rw-field\"><span>" + esc(t("execution_mode", "运行方式")) + "</span><select id=\"rwKnobMode\">" +
        ["tick", "lean_tick"].concat(executionMode(protocol) === "daily_brief" ? ["daily_brief"] : []).map(function (mode) {
          return "<option value=\"" + mode + "\"" + (executionMode(protocol) === mode ? " selected" : "") + ">" + esc(modeLabel(mode)) + "</option>";
        }).join("") + "</select></label>" +
        "<label class=\"rw-field\"><span>" + esc(t("call_budget", "申请调用预算的上限")) + "</span><input id=\"rwKnobBudget\" type=\"number\" min=\"1\" value=\"" + esc(protocol.call_budget || budget.limit || 50000) + "\" /></label>" +
        "<label class=\"rw-field\"><span>" + esc(t("http_budget", "实际请求次数上限（含重试）")) + "</span><input id=\"rwKnobHttpBudget\" type=\"number\" min=\"1\" value=\"" + esc(protocol.http_budget || budget.http_budget || budget.limit || 50000) + "\" /></label>" +
        "<button class=\"btn tiny ghost\" id=\"rwRecheck\">" + esc(t("recheck", "重新检查")) + "</button></div>";
    } else {
      html += section(t("prereg", "事先写死的设定"), dl([
        [t("knobs_seeds", "随机起点（逗号分隔）"), (validity.seeds || []).join(", ")],
        [t("knobs_days", "仿真天数"), String(protocol.sim_days) + (protocol.fast ? " · " + t("knobs_fast", "精简认知（日内循环）") : "")],
        [t("knobs_agents", "参与居民 id（留空 = 全部）"), (sample.agent_ids || []).join(", ") || "—"],
        [t("sim_model", "仿真模型"), providerLabel(protocol.sim_provider)],
        [t("execution_mode", "运行方式"), modeLabel(executionMode(protocol))],
      ]));
    }
    if (sample.note) html += "<p class=\"rw-rationale\">" + esc(sample.note) + "</p>";

    html += "<h4>" + esc(t("conditions", "实验条件")) + "</h4>" +
      "<table class=\"rw-table\"><thead><tr><th>id</th><th>" + esc(t("label", "名称")) + "</th><th>" + esc(t("role", "角色")) +
      "</th><th>" + esc(t("events", "事件")) + "</th></tr></thead><tbody>" +
      (protocol.conditions || []).map(function (cond) {
        var events = (cond.events || []).map(function (e) {
          return "Day " + e.day + " " + e.time + " " + e.name;
        }).join("；") || "—";
        return "<tr><td class=\"rw-feature\">" + esc(cond.id) + "</td><td>" + esc(cond.label) + "</td><td>" + esc(roleLabel(cond.role)) + "</td><td>" + esc(events) + "</td></tr>";
      }).join("") + "</tbody></table>";

    /* A measure's provenance grade: the weakest grade among the mechanisms
       behind it (gaworld/research/measures.py). Hover shows what drives it. */
    var grades = {};
    (protocol.measures || []).forEach(function (m) { if (m && m.id) grades[m.id] = m; });
    function gradeChip(measure, grade, basis) {
      var info = grades[measure] || {};
      grade = grade || info.grade;
      if (!grade) return "";
      return " <span class=\"rw-grade\" title=\"" + esc(basis || info.basis || "") + "\">(" + esc(grade) + ")</span>";
    }

    html += "<h4>" + esc(t("hypotheses", "假设")) + "</h4>" +
      "<table class=\"rw-table\"><thead><tr><th>id</th><th>" + esc(t("hypotheses", "假设")) + "</th><th>" + esc(t("measure", "指标")) + "</th><th>" +
      esc(t("contrast", "对比")) + "</th><th>" + esc(t("direction", "预测方向")) + "</th><th>" + esc(t("min_effect", "事先定下的最小差值")) + "</th></tr></thead><tbody>" +
      (protocol.hypotheses || []).map(function (h) {
        return "<tr><td class=\"rw-feature\">" + esc(h.id) + "</td><td>" + esc(h.statement) + "</td><td><code>" + esc(h.measure) + "</code>" + gradeChip(h.measure) + "</td><td>" +
          esc(h.treatment + " vs " + h.control) + "</td><td>" + esc(directionLabel(h.direction)) + "</td><td class=\"rw-num\">" + esc(num(h.min_effect, false)) + " · " + esc(h.aggregation) + "</td></tr>";
      }).join("") + "</tbody></table>";
    if (Object.keys(grades).some(function (id) { return grades[id].grade === "c"; })) {
      html += "<p class=\"rw-hint\">" + esc(t("grade_c_hint", "C 级指标依赖模拟参数和模型判断，只能用来观察变化方向。将鼠标移到等级上可查看依据。")) + "</p>";
    }
    var survey = protocol.survey || {};
    if ((survey.questions || []).length) {
      html += "<h4>" + esc(t("survey", "问卷（跑完后在每个世界里采访居民）")) + "</h4>" +
        (survey.context ? "<p class=\"rw-rationale\">" + esc(survey.context) + "</p>" : "") +
        "<table class=\"rw-table\"><thead><tr><th>id</th><th>" + esc(t("survey_kind", "题型")) + "</th><th>" +
        esc(t("survey_question", "问题")) + "</th></tr></thead><tbody>" +
        survey.questions.map(function (q) {
          var options = (q.options || []).length ? "<div class=\"rw-reasons\">" + esc(q.options.join(" / ")) + "</div>" : "";
          return "<tr><td class=\"rw-feature\">" + esc(q.id) + "</td><td>" + esc(surveyKindLabel(q.kind)) + "</td><td>" + esc(q.text) + options + "</td></tr>";
        }).join("") + "</tbody></table>";
    }
    if ((protocol.dropped || []).length) {
      html += section(t("dropped", "未纳入研究协议的内容"), protocol.dropped.map(function (item) {
        return "<div class=\"rw-gap rw-gap-warn\">" + esc((item.what || "") + " · " + (item.where || "") + "：" + (item.reason || "")) + "</div>";
      }).join(""));
    }

    if ((study.runs || []).length) {
      html += section(t("runs", "执行记录"), "<table class=\"rw-table\"><thead><tr><th>" + esc(t("seed", "随机起点")) + "</th><th>" + esc(t("status", "状态")) +
        "</th><th>output</th></tr></thead><tbody>" + study.runs.map(function (run) {
          var worlds = Object.keys(run.world_status || {}).map(function (k) { return k + ": " + run.world_status[k]; }).join("，");
          return "<tr><td>" + esc(run.seed) + "</td><td>" + esc(run.status) + (worlds ? "<div class=\"rw-reasons\">" + esc(worlds) + "</div>" : "") + "</td><td><code>" + esc(run.root) + "</code></td></tr>";
        }).join("") + "</tbody></table>");
    }

    var evaluation = study.evaluation || {};
    if ((evaluation.hypotheses || []).length) {
      var summary = evaluation.summary || {};
      var body = "<div class=\"rw-badges\">" + Object.keys(summary).map(function (k) {
        return verdictBadge(k) + " " + esc(summary[k]);
      }).join(" ") + "</div>";
      body += "<table class=\"rw-table\"><thead><tr><th>id</th><th>" + esc(t("verdict", "结论")) + "</th><th>" + esc(t("measure", "指标")) + "</th><th>" +
        esc(t("per_seed", "各次重复的差值")) + "</th><th>" + esc(t("mean_effect", "平均差值（ATE）")) + "</th><th>" + esc(t("noise", "模拟自身的波动")) + "</th></tr></thead><tbody>" +
        evaluation.hypotheses.map(function (h) {
          var per = (h.effects || []).map(function (row) {
            var paired = row.paired
              ? "（" + t("paired_short", "同一批居民对比") + " " + num(row.paired.ate, true) + " [" + num(row.paired.ci_low, true) + ", " +
                num(row.paired.ci_high, true) + "]）"
              : "";
            return "s" + row.seed + " " + num(row.effect, true) + paired;
          }).join("，");
          var sizeNote = h.direction_only
            ? "<div class=\"rw-reasons\">" + esc(t("direction_only", "仅判断变化方向")) + "</div>"
            : "";
          return "<tr><td class=\"rw-feature\">" + esc(h.id) + "</td><td>" + verdictBadge(h.verdict) + "</td><td>" + esc(h.measure_label || h.measure) +
            gradeChip(h.measure, h.measure_grade, h.measure_basis) +
            "</td><td class=\"rw-num\">" + esc(per) + "</td><td class=\"rw-num\">" + esc(num(h.mean_effect, true)) + sizeNote + "</td><td class=\"rw-num\">" + esc(num(h.noise, false)) + "</td></tr>" +
            "<tr><td></td><td colspan=\"5\"><div class=\"rw-reasons\">" + esc((h.statement ? h.statement + " — " : "") + (h.reasons || []).join("；")) + "</div>" + window.GAWorldResultChecks.render(h.result_checks) + "</td></tr>";
        }).join("") + "</tbody></table>";
      var quality = evaluation.quality || {};
      body += "<h4>" + esc(t("quality", "数据质量")) + "</h4>";
      if ((quality.issues || []).length) {
        body += quality.issues.map(function (issue) {
          var where = [issue.seed, issue.condition].filter(function (v) { return v !== null && v !== undefined; }).join(" · ");
          return "<div class=\"rw-gap\"><b>" + esc(issue.issue) + "</b>" + (where ? " " + esc("（" + where + "）") : "") + (issue.detail ? "<div class=\"rw-workaround\">" + esc(issue.detail) + "</div>" : "") + "</div>";
        }).join("");
      } else {
        body += "<p class=\"rw-hint\">" + esc(t("quality_ok", "所有世界都有数据，所有指标都有变化。")) + "</p>";
      }
      html += section(t("results", "结果"), body);

      var interp = study.interpretation || {};
      var ibody = "";
      if (interp.error || !(interp.findings || interp.limitations || interp.next_studies)) {
        ibody = "<p class=\"rw-hint\">" + esc(t("interpretation_missing", "解读不可用") + (interp.error ? "：" + interp.error : "")) + "</p>";
      } else {
        if ((interp.findings || []).length) {
          ibody += "<ul class=\"rw-list\">" + interp.findings.map(function (f) {
            return "<li><b>" + esc(f.hypothesis || "?") + "</b>" + (f.grounded ? "" : " <span class=\"rw-warn\">" + esc("（" + t("ungrounded", "未对应到预设假设，未计入结论") + "）") + "</span>") +
              (f.cites_size ? " <span class=\"rw-warn\">" + esc("（" + t("cites_size", "该指标只能判断变化方向，无法确定差值大小") + "）") + "</span>" : "") +
              " " + esc(f.claim) + (f.evidence ? " <span class=\"rw-reasons\">" + esc(f.evidence) + "</span>" : "") + "</li>";
          }).join("") + "</ul>";
        }
        if ((interp.limitations || []).length) ibody += "<h4>" + esc(t("limitations", "局限")) + "</h4>" + list(interp.limitations);
        if ((interp.next_studies || []).length) {
          ibody += "<h4>" + esc(t("next_studies", "后续研究")) + "</h4>" + interp.next_studies.map(function (n) {
            return "<div class=\"rw-gap\"><b class=\"rw-feature\">" + esc(n.title) + "</b> " + esc(n.rationale || "") + (n.change ? "<div class=\"rw-workaround\">" + esc(n.change) + "</div>" : "") + "</div>";
          }).join("");
        }
      }
      html += section(t("interpretation", "解读"), ibody);
    }
    if (protocol.notes) html += section(t("notes", "备注"), "<p class=\"rw-rationale\">" + esc(protocol.notes) + "</p>");

    host.innerHTML = gwHTML(html);
    host.hidden = false;
    window.GAResearchFollowUp.mount(host, study, function (change, status, requestId) {
      return createFollowUp(study, change, status, requestId);
    }, t);
    host.querySelectorAll("table.rw-table").forEach(wrapTable);
    renderStudyRunStatus(study.run_status);
    renderRuntimeMetrics(study.run_status, study);
    renderLogPanel(logStream.snapshot());
    logStream.activate(study.id, study.attempt || 1, study.live);
    var bind = function (id, fn) {
      var el = $(id);
      if (el) el.addEventListener("click", fn);
    };
    host.querySelectorAll("[data-budget-candidate]").forEach(function (button) {
      button.addEventListener("click", function () {
        var candidate = (preflight.candidates || [])[Number(button.dataset.budgetCandidate)];
        if (candidate) studyAction("update", candidate.overrides);
      });
    });
    host.querySelectorAll(".rw-knobs input, .rw-knobs select").forEach(function (input) {
      input.addEventListener("input", function () {
        ["rwApprove", "rwApproveRun"].forEach(function (id) { if ($(id)) $(id).disabled = true; });
        setStudyProgress(t("knobs_dirty", "参数已改变，请重新检查后再批准。"), "");
      });
    });
    bind("rwApprove", function () { studyAction("approve", {}); });
    bind("rwCreateBatch", function () { document.dispatchEvent(new CustomEvent("research-batch-open")); });
    bind("rwApproveRun", function () { studyAction("approve", { run: true }); });
    bind("rwRunStudy", function () { studyAction("run", {}); });
    bind("rwStopStudy", function () { studyAction("stop", {}); });
    bind("rwPauseStudy", function () { studyAction("pause", {}); });
    bind("rwResumeStudy", function () { studyAction("resume", {}); });
    bind("rwResetStudy", resetStudy);
    bind("rwRecheck", recheckStudy);
    bind("rwEditProtocol", editProtocol);
    bind("rwReviseStudy", reviseStudy);
    bind("rwSourcePlan", function () { openPlan(study.plan_id); });
    bind("rwQuickStudy", function () { createQuickStudy(false); });
    bind("rwCurrentSamplePilot", function () { createQuickStudy(true); });
    bind("rwExcludeIncompatible", function () { studyAction("update", { exclude_incompatible: true }); });
    bind("rwCheckProvider", function () { checkProvider(false); });
    bind("rwProbeProvider", function () { checkProvider(true); });
    bind("rwLogRefresh", function () { logStream.refresh(); });
    $("rwLogScroll").addEventListener("change", function () { state.autoScroll = this.checked; });
    $("rwLogSource").addEventListener("change", function () {
      state.logSource = this.value;
      logStream.select(JSON.parse(this.value));
    });
    // Picking a model is one discrete act, so save it right away rather than
    // leaving it to be lost when 批准 skips the knobs.
    var simProvider = $("rwKnobSimProvider");
    if (simProvider) simProvider.addEventListener("change", recheckStudy);
    bind("rwReviewStudy", function () { switchStep("review"); });
    bind("rwDraftStudy", function () { switchStep("review", true); });
    bind("rwDownloadStudy", downloadStudyReport);
    bind("rwDeleteStudy", function () { deleteStudy(study.id); });
  }

  function renderStudies() {
    var select = $("rwManuscriptStudy");
    if (select.options.length && !$("rwPaneManuscript").hidden && !state.manuscript.busy) {
      var selected = select.value;
      renderManuscriptStudies();
      if (selected !== select.value) openManuscriptPane();
    }
    renderStudyHistory();
  }

  function studyHistoryStatus(item) {
    return item.history_status || (item.paused ? "paused" : item.stage);
  }

  function renderStudyHistory() {
    var host = $("rwStudies");
    if (!host || !state.context) return;
    var items = window.GAWorldResearchHistory.filter(host, state.studies, studyHistoryStatus);
    if (!items.length) {
      host.innerHTML = gwHTML("<p class=\"rw-hint\">" + esc(t("no_studies", "还没有研究。")) + "</p>");
      return;
    }
    host.innerHTML = gwHTML(items.map(function (item) {
      var active = state.view === "study" && state.study && state.study.id === item.id;
      var summary = item.summary || {};
      var status = studyHistoryStatus(item);
      var label = status === item.stage ? stageLabel(status) : window.GAWorldResearchHistory.statusLabel(status);
      var meta = [fmtTime(item.created_at)];
      if ((item.stage === "reported" || item.stage === "evaluated") && item.hypotheses) {
        meta.push(t("support_short", "支持") + " " + (summary.supported || 0) + "/" + item.hypotheses);
      }
      return "<div class=\"rw-history-row\"><button type=\"button\" class=\"rw-history-item" + (active ? " is-active" : "") + "\" data-id=\"" + esc(item.id) + "\">" +
        "<span class=\"rw-hist-title\">" + esc(item.title || item.id) + "</span>" +
        (item.title ? "<span class=\"rw-hist-id\">" + esc(item.id) + "</span>" : "") +
        '<span class="rw-hist-meta"><b data-status="' + esc(status) + '">' + esc(label) + '</b> ' + esc(meta.filter(Boolean).join(" · ")) + "</span></button>" +
        (!item.live && item.stage !== "running" ? "<button type=\"button\" class=\"btn tiny ghost danger rw-history-delete\" data-delete-study=\"" + esc(item.id) + "\" aria-label=\"" + esc(tf("history_delete_study", "删除研究 {name}", {name: item.title || item.id})) + "\">" + esc(t("delete", "删除")) + "</button>" : "") + "</div>";
    }).join(""));
    Array.prototype.forEach.call(host.querySelectorAll(".rw-history-item"), function (button) {
      button.addEventListener("click", function () {
        openStudy(button.dataset.id);
      });
    });
    host.querySelectorAll("[data-delete-study]").forEach(function (button) {
      button.addEventListener("click", function () {
        deleteStudy(button.dataset.deleteStudy);
      });
    });
  }

  /* ------------------------------------------------------------ 论文与评审 */
  /* 评审与论文都由后台任务产出：这个面板负责发起任务、看着任务跑，再把落盘的
   * 结果读回来。还没有结果不是错误，是「还没跑」，下一步就是按那个按钮。 */

  function manuscriptStorage() {
    try { return window.localStorage; } catch (_) { return null; }
  }

  function setManuscriptProgress(text, mode) {
    var el = $("rwManuscriptProgress");
    if (!el) return;
    el.textContent = text || "";
    el.classList.toggle("is-live", mode === "live");
    el.classList.toggle("is-error", mode === "error");
  }

  function hasDraft(studyId) {
    var paper = state.manuscript.paper;
    return paper && paper.study_id === studyId;
  }

  function draftLabel(studyId) {
    return hasDraft(studyId)
      ? t("manuscript_view", "查看论文粗稿") : t("manuscript_run_paper", "生成论文粗稿");
  }

  function manuscriptBusy(busy) {
    var m = state.manuscript;
    m.busy = busy;
    var select = $("rwManuscriptStudy");
    select.disabled = busy || !select.querySelector("option:not([disabled])");
    syncSteps();
    if ($("rwReviewStudy")) $("rwReviewStudy").disabled = busy;
    if ($("rwDraftStudy")) {
      $("rwDraftStudy").disabled = busy;
      $("rwDraftStudy").textContent = draftLabel(state.study.id);
    }
    $("rwAuditRun").disabled = $("rwManuscriptRun").disabled = busy || !select.value;
    $("rwManuscriptRun").textContent = m.paper
      ? t("manuscript_regenerate", "重新生成粗稿") : t("manuscript_run_paper", "生成论文粗稿");
    $("rwDraftDownload").disabled = busy || !m.paper;
    $("rwSubmissionExport").disabled = busy || !m.paper || !m.paper.submission_ready;
  }

  function auditVerdictLabel(verdict) {
    return {
      publishable: t("manuscript_verdict_publishable", "可发表"),
      publishable_with_minor: t("manuscript_verdict_publishable_minor", "可发表（有次要问题）"),
      major_revision: t("manuscript_verdict_major_revision", "需大修"),
      not_publishable: t("manuscript_verdict_not_publishable", "不建议发表"),
    }[verdict] || verdict || "—";
  }

  function severityLabel(severity) {
    return {
      fatal: t("manuscript_severity_fatal", "致命"),
      major: t("manuscript_severity_major", "重要"),
      minor: t("manuscript_severity_minor", "次要"),
    }[severity] || severity || "—";
  }

  function checkStatusLabel(status) {
    return {
      detected: t("manuscript_status_detected", "发现问题"),
      stable: t("manuscript_status_stable", "通过"),
      insufficient: t("manuscript_status_insufficient", "证据不足"),
      not_applicable: t("manuscript_status_na", "不适用"),
    }[status] || status || "—";
  }

  /* 论文是 Markdown。这里只渲染它实际用到的那几种写法：标题、段落、无序列表、
   * 表格、引用、分隔线，以及行内的粗体、斜体和代码；表格沿用页面的 .rw-table，
   * 段落与标题沿用 .md-body，所以这一块不用另画一张浅色的面。 */
  function mdInline(text) {
    return esc(text)
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");
  }

  function mdCells(line) {
    return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map(function (cell) {
      return cell.trim();
    });
  }

  function mdSeparator(line) {
    return line.indexOf("|") >= 0 && line.indexOf("-") >= 0 && /^[\s|:-]+$/.test(line);
  }

  function renderMarkdown(md) {
    var lines = String(md || "").replace(/\r\n?/g, "\n").split("\n");
    var html = "";
    var list = "";
    function closeList() {
      if (list) { html += "</" + list + ">"; list = ""; }
    }
    for (var n = 0; n < lines.length; n += 1) {
      var line = lines[n];
      if (!line.trim()) { closeList(); continue; }
      if (/^\s*```/.test(line)) {
        closeList();
        var code = [];
        n += 1;
        while (n < lines.length && !/^\s*```/.test(lines[n])) { code.push(lines[n]); n += 1; }
        html += "<pre><code>" + esc(code.join("\n")) + "</code></pre>";
        continue;
      }
      var heading = line.match(/^(#{1,4})\s+(.*)$/);
      if (heading) {
        closeList();
        var level = Math.min(heading[1].length + 1, 4);
        html += "<h" + level + ">" + mdInline(heading[2]) + "</h" + level + ">";
        continue;
      }
      if (line.indexOf("|") >= 0 && n + 1 < lines.length && mdSeparator(lines[n + 1])) {
        closeList();
        var head = mdCells(line);
        n += 2;
        var rows = "";
        while (n < lines.length && lines[n].trim() && lines[n].indexOf("|") >= 0) {
          rows += "<tr>" + mdCells(lines[n]).map(function (cell) {
            return "<td>" + mdInline(cell) + "</td>";
          }).join("") + "</tr>";
          n += 1;
        }
        n -= 1;
        html += "<table class=\"rw-table\"><thead><tr>" + head.map(function (cell) {
          return "<th>" + mdInline(cell) + "</th>";
        }).join("") + "</tr></thead><tbody>" + rows + "</tbody></table>";
        continue;
      }
      var bullet = line.match(/^\s*[-*]\s+(.*)$/);
      var numbered = line.match(/^\s*\d+[.)]\s+(.*)$/);
      if (bullet || numbered) {
        var tag = bullet ? "ul" : "ol";
        if (list !== tag) { closeList(); html += "<" + tag + ">"; list = tag; }
        html += "<li>" + mdInline((bullet || numbered)[1]) + "</li>";
        continue;
      }
      var quote = line.match(/^\s*>\s?(.*)$/);
      if (quote) {
        closeList();
        html += "<blockquote>" + mdInline(quote[1]) + "</blockquote>";
        continue;
      }
      if (/^\s*([-*_])\1{2,}\s*$/.test(line)) {
        closeList();
        html += "<hr />";
        continue;
      }
      closeList();
      var para = [line];
      while (n + 1 < lines.length && lines[n + 1].trim()
        && !/^(#{1,4}\s|\s*[-*]\s|\s*\d+[.)]\s|\s*>|\s*```)/.test(lines[n + 1])
        && !mdSeparator(lines[n + 1])
        && !(lines[n + 1].indexOf("|") >= 0 && n + 2 < lines.length && mdSeparator(lines[n + 2]))) {
        n += 1;
        para.push(lines[n]);
      }
      html += "<p>" + para.map(function (text) { return mdInline(text); }).join("<br />") + "</p>";
    }
    closeList();
    return html;
  }

  function reviewable(study) {
    // During the final interpretation the evidence can still change. History
    // rows omit the full evaluation, so only check its contents when present.
    return study && !study.live && ["evaluated", "reported"].includes(study.stage) &&
      (!study.evaluation || (study.evaluation.hypotheses || []).length > 0);
  }

  function renderManuscriptStudies() {
    var select = $("rwManuscriptStudy");
    if (!select) return;
    var studies = state.studies || [];
    if (state.study) {
      studies = [state.study].concat(studies.filter(function (item) { return item.id !== state.study.id; }));
    }
    studies = studies.filter(reviewable);
    var wanted = state.manuscript.studyId || (state.study && state.study.id) || "";
    var missing = !!wanted && !studies.some(function (item) { return item.id === wanted; });
    var signature = JSON.stringify([viewLanguage(), missing, studies.map(function (item) { return [item.id, item.title, item.stage]; })]);
    if (select.dataset.signature !== signature) {
      select.dataset.signature = signature;
      var prompt = studies.length ? t("manuscript_missing", "该研究暂不可用，请选择已完成的研究")
        : t("manuscript_no_studies", "还没有已完成的研究");
      select.innerHTML = gwHTML((missing || !studies.length ? '<option disabled value="">' + esc(prompt) + '</option>' : "") +
        studies.map(function (item) {
          return "<option value=\"" + esc(item.id) + "\">" +
            esc((item.title || item.id) + " · " + stageLabel(item.stage)) + "</option>";
        }).join(""));
    }
    // A stale link must never silently open another study for writing.
    if (wanted) select.value = missing ? "" : wanted;
    state.manuscript.studyId = wanted || select.value;
  }

  function renderAudit(audit) {
    var verdict = $("rwAuditVerdict");
    var checks = $("rwAuditChecks");
    var objections = $("rwAuditObjections");
    var reportBox = $("rwAuditReportBox");
    var report = $("rwAuditReport");
    $("rwAuditDetails").hidden = !audit;
    if (!audit) {
      if (verdict) verdict.textContent = "";
      if (checks) checks.replaceChildren();
      if (objections) objections.innerHTML = gwHTML("");
      if (reportBox) reportBox.hidden = true;
      return;
    }
    if (verdict) {
      verdict.textContent = t("manuscript_verdict", "评审结论") + " · " + auditVerdictLabel(audit.verdict);
      verdict.dataset.verdict = audit.verdict || "";
    }
    var counts = audit.severity_counts || {};
    if (checks) {
      var card = audit.checks || {};
      var rows = (Array.isArray(card) ? card : card.checks || []).map(function (row) {
        return "<tr><td class=\"rw-feature\">" + esc(row.id) + "</td><td>" + esc(row.label || "") + "</td>" +
          "<td>" + esc(checkStatusLabel(row.status)) + "</td><td>" + esc(severityLabel(row.severity)) + "</td>" +
          "<td>" + esc(row.detail || "") + "</td></tr>";
      }).join("");
      checks.innerHTML = gwHTML("<p class=\"rw-hint\">" + esc(
        severityLabel("fatal") + " " + (counts.fatal || 0) + " · " +
        severityLabel("major") + " " + (counts.major || 0) + " · " +
        severityLabel("minor") + " " + (counts.minor || 0)) + "</p>" +
        "<table class=\"rw-table\"><thead><tr><th>id</th><th>" + esc(t("manuscript_check", "检查")) + "</th>" +
        "<th>" + esc(t("manuscript_status", "状态")) + "</th><th>" + esc(t("manuscript_severity", "严重度")) + "</th>" +
        "<th>" + esc(t("manuscript_detail", "说明")) + "</th></tr></thead><tbody>" + rows + "</tbody></table>");
    }
    if (objections) {
      var items = (audit.objections || []).map(function (item) {
        var marks = "";
        if (item.grounded === false) {
          marks += " <span class=\"rw-warn\">" + esc(t("manuscript_ungrounded", "找不到对应的检查结果或数据，未计入结论")) + "</span>";
        }
        if (item.status === "contradicted") {
          marks += " <span class=\"rw-warn\">" + esc(t("manuscript_contradicted", "和代码算出来的事实矛盾，已经剔除")) + "</span>";
        }
        return "<li><b>" + esc(severityLabel(item.severity)) + "</b> " + esc(item.objection || "") + marks +
          (item.why_it_matters ? "<div class=\"rw-reasons\">" + esc(item.why_it_matters) + "</div>" : "") +
          (item.improvement ? "<div class=\"rw-reasons\">" + esc(item.improvement) + "</div>" : "") + "</li>";
      }).join("");
      var html = items
        ? "<ul class=\"rw-list\">" + items + "</ul>"
        : "<p class=\"rw-hint\">" + esc(t("manuscript_no_objections", "（无质疑）")) + "</p>";
      if ((audit.not_checked || []).length) {
        html += section(t("manuscript_not_checked", "审稿人自己说的盲区"), list(audit.not_checked));
      }
      if (audit.audit_degraded) {
        html += "<p class=\"rw-hint rw-warn\">" + esc(t("manuscript_degraded", "模型未能完成评审，以下仅列出程序核对的结果。")) + "</p>";
      }
      if ((audit.warnings || []).length) {
        html += section(t("manuscript_warnings", "警告"), list(audit.warnings));
      }
      objections.innerHTML = gwHTML(html);
    }
    if (reportBox) {
      reportBox.hidden = !audit.markdown;
      if (report && audit.markdown) report.innerHTML = gwHTML(renderMarkdown(audit.markdown));
    }
    $("rwAuditDetails").querySelectorAll("table").forEach(wrapTable);
  }

  function renderPaper(paper) {
    $("rwDraftCard").hidden = !paper;
    var body = $("rwManuscriptBody");
    body.replaceChildren();
    if (!paper) return;
    var warnings = paper.warnings || {};
    var notes = (warnings.unresolved_tokens || []).concat(warnings.unbound_numbers || []);
    $("rwDraftNotice").textContent = [
      paper.submission_blocked_reason,
      notes.length ? t("manuscript_warnings", "警告") + " · " + notes.join(", ") : ""
    ].filter(Boolean).join(" ");
    body.innerHTML = gwHTML(renderMarkdown(paper.markdown));
    body.querySelectorAll("table").forEach(wrapTable);
  }

  // An explicit click on the completed study is the only read that may
  // start a job, and only when the server confirms there is no current draft.
  async function loadManuscriptPane(studyId, action) {
    var m = state.manuscript;
    var path = "/api/research/studies/" + encodeURIComponent(studyId);
    var results = await Promise.allSettled([api("GET", path + "/audit"), api("GET", path + "/manuscript")]);
    if (m.studyId !== studyId) return;
    var draftRequested = m.draftFor === studyId && action !== "manuscript";
    m.draftFor = "";
    var audit = results[0], paper = results[1];
    m.audit = audit.value || null;
    m.paper = paper.value && paper.value.markdown ? paper.value : null;
    renderAudit(m.audit);
    renderPaper(m.paper);
    $("rwAuditDetails").open = !!m.audit && (action === "audit" || !m.paper);
    manuscriptBusy(false);
    var failed = results.find(function (result) {
      return result.status === "rejected" && result.reason.status !== 404;
    });
    if (failed) {
      setManuscriptProgress(failed.reason.message, "error");
    } else if (draftRequested && paper.status === "rejected") {
      return runManuscriptJob("manuscript");
    } else if (action === "manuscript" && !m.paper) {
      setManuscriptProgress(t("manuscript_unavailable", "未读到本次粗稿，请重新打开研究核对结果。"), "error");
    } else if (action === "audit") {
      setManuscriptProgress(t("manuscript_done", "评审已完成。"), "");
    } else if (m.paper) {
      setManuscriptProgress(t("manuscript_ready", "粗稿已保存，可下载后继续修改。"), "");
    } else {
      setManuscriptProgress(t("manuscript_no_paper", "这项研究还没有论文粗稿。"), "");
    }
  }

  function manuscriptTracker(kind, studyId) {
    var key = kind + ":" + studyId;
    if (!state.manuscript.trackers[key]) {
      state.manuscript.trackers[key] = window.GAResearchRuntime.createJobTracker({
        api: api,
        storage: manuscriptStorage(),
        storageKey: "gaworld.research." + kind + ":" + studyId,
        missingMessage: t("manuscript_job_missing", "未找到这次任务；可以重新运行一次。"),
        isHidden: function () { return document.hidden; },
        onUpdate: function (job) {
          if (state.manuscript.studyId !== studyId) return;
          if (job.status === "running") setManuscriptProgress(jobProgress(job), "live");
        },
        onError: function (err) {
          if (state.manuscript.studyId !== studyId) return;
          state.manuscript.draftFor = "";
          manuscriptBusy(false);
          setManuscriptProgress(err.message, "error");
        },
        onDone: function () {
          if (state.manuscript.studyId !== studyId) return;
          return loadManuscriptPane(studyId, kind);
        },
      });
    }
    return state.manuscript.trackers[key];
  }

  function runManuscriptJob(kind) {
    var studyId = state.manuscript.studyId;
    if (!studyId || $("rwManuscriptStudy").value !== studyId || state.manuscript.busy) return Promise.resolve();
    manuscriptBusy(true);
    setManuscriptProgress(t("manuscript_starting", "正在提交…"), "live");
    return api("POST", "/api/research/studies/" + encodeURIComponent(studyId) + "/" + kind, {})
      .then(function (data) {
        return manuscriptTracker(kind, studyId).watch(data.job_id, kind);
      })
      .catch(function (err) {
        if (state.manuscript.studyId !== studyId) return;
        manuscriptBusy(false);
        setManuscriptProgress(err.message, "error");
      });
  }

  function exportSubmission() {
    var studyId = state.manuscript.studyId;
    if (studyId) window.GAWorldResearchLinks.update({manuscript_study: studyId});
    if (!studyId) return;
    setManuscriptProgress(t("manuscript_exporting", "正在导出…"), "live");
    api("GET", "/api/research/studies/" + encodeURIComponent(studyId) + "/submission")
      .then(function (data) {
        setManuscriptProgress(saveMarkdown(data), "");
      })
      .catch(function (err) {
        setManuscriptProgress(err.message, "error");
      });
  }

  function downloadDraft() {
    var m = state.manuscript;
    if (m.busy || !m.paper || m.paper.study_id !== m.studyId) return;
    var warning = $("rwDraftNotice").textContent;
    var label = t("manuscript_draft_note", "论文粗稿 · 仅供修订。结论限于本次仿真，请核对数据与评审意见。");
    var markdown = "> **" + label + "**" + (warning ? "\n> " + warning : "") + "\n\n" + m.paper.markdown;
    setManuscriptProgress(saveMarkdown({ filename: m.studyId + "-draft.md", markdown: markdown }), "");
  }

  async function openManuscriptPane() {
    var m = state.manuscript;
    if (!state.context || m.busy) return;
    renderManuscriptStudies();
    var studyId = $("rwManuscriptStudy").value;
    if (!studyId) m.draftFor = "";
    window.GAWorldResearchLinks.update({manuscript_study: m.studyId || null});
    m.audit = m.paper = null;
    renderAudit(null);
    renderPaper(null);
    manuscriptBusy(!!studyId);
    setManuscriptProgress(studyId ? t("manuscript_loading", "正在读取…") : "", studyId ? "live" : "");
    if (!studyId) return;
    try {
      // A restored tracker owns the progress and the final read. Never
      // resubmit after a reload, including when the restored job failed.
      if (await manuscriptTracker("manuscript", studyId).restore()) return;
      if (await manuscriptTracker("audit", studyId).restore()) return;
      await loadManuscriptPane(studyId);
    } catch (err) {
      m.draftFor = "";
      manuscriptBusy(false);
      setManuscriptProgress(err.message, "error");
    }
  }

  function copyPlan() {
    if (!state.plan) return;
    function failed() { setProgress(t("no_copy", "无法复制，请下载 Markdown 文件。"), "error"); }
    if (!navigator.clipboard) return failed();
    navigator.clipboard.writeText(state.plan.markdown || "").then(function () {
      setProgress(t("copied", "已复制 Markdown 到剪贴板。"), "");
    }).catch(failed);
  }

  function deletePlan(id) {
    if (!id || !window.confirm(t("delete_ask", "删除这份方案？"))) return;
    api("POST", "/api/research/delete", { plan_id: id })
      .then(function () {
        if (state.plan && state.plan.id === id) {
          $("rwPlanEditor").hidden = true;
          $("rwPlanEditor").replaceChildren();
          state.plan = null;
          renderPlan();
          syncSteps();
          if (state.view === "plan") selectView(state.study ? "study" : "material");
        }
        setProgress(t("deleted", "方案已删除。"), "");
        return refreshHistory();
      })
      .catch(function (err) { setProgress(err.message, "error"); });
  }

  /* ---------------------------------------------------------------- render */

  function kindLabel(kind) {
    return kind === "paper" ? t("kind_paper", "一篇论文") : t("kind_idea", "研究想法");
  }

  function verdictLabel(verdict) {
    return {
      high: t("feas_high", "可行性高"),
      medium: t("feas_medium", "可行性中等"),
      low: t("feas_low", "可行性低"),
    }[verdict] || "";
  }

  function fmtTime(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    if (isNaN(d.getTime())) return iso;
    return d.toLocaleString(viewLanguage(), {year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false});
  }

  function list(items) {
    if (!items || !items.length) return "";
    return "<ul class=\"rw-list\">" + items.map(function (item) {
      return "<li>" + esc(item) + "</li>";
    }).join("") + "</ul>";
  }

  function section(title, body) {
    return body ? "<h4>" + esc(title) + "</h4>" + body : "";
  }

  function designChoices(plan, designs) {
    if (designs.length < 2) return "";
    var rows = [
      ["population", "人口", function (d) { return [d.city, d.population].filter(Boolean).join(" · "); }],
      ["timeline", "时间跨度", function (d) { return d.timeline; }],
      ["conditions", "实验条件", function (d) { return (d.conditions || []).map(function (c) { return c.name; }).filter(Boolean).join(" / "); }],
      ["measures", "测量指标", function (d) { return (d.measures || []).map(function (m) { return m.name; }).filter(Boolean).join(" / "); }],
      ["strengths", "优势", function (d) { return d.strengths; }],
      ["weaknesses", "短板", function (d) { return d.weaknesses; }]
    ].filter(function (row) { return designs.some(row[2]); });
    return '<h4 id="rwCompareTitle">' + esc(t("compare_designs", "比较实验设计")) + '</h4>' +
      '<p class="rw-hint">' + esc(t("design_hint", "选择一项设计后，可在下方查看细节并转成研究。")) + '</p>' +
      '<div class="rw-design-tabs" role="group" aria-labelledby="rwCompareTitle">' + designs.map(function (d, i) {
        var selected = i === state.designIndex;
        var label = d.name || tf("design_n", "设计 {n}", {n: i + 1});
        var rec = i === plan.recommended_design ? '<small class="rw-rec">' + esc(t("recommended", "推荐")) + '</small>' : "";
        return '<button type="button" class="rw-design-tab' + (selected ? ' is-active' : '') +
          '" aria-pressed="' + selected + '" data-index="' + i + '">' +
          '<strong>' + esc(label) + rec + '</strong>' + rows.map(function (row) {
            return '<span><small>' + esc(t(row[0], row[1])) + '</small>' + esc(row[2](d) || "—") + '</span>';
          }).join("") + '</button>';
      }).join("") + '</div>';
  }

  function reuseMaterial() {
    var plan = state.plan;
    if (!plan || state.busy) return;
    var material = plan.material_original || plan.material;
    if (($("rwText").value || $("rwTitle").value) &&
        !window.confirm(t("replace_material", "用这份方案的原始材料替换当前草稿？"))) return;
    dropDigest();
    restoreMaterial({kind: plan.kind, text: material, title: plan.title, provider: plan.provider});
    switchStep("material");
    $("rwText").focus();
  }

  function renderPlan() {
    var plan = state.plan;
    var host = $("rwResult");
    if (!plan) {
      host.hidden = true;
      host.innerHTML = gwHTML("");
      return;
    }
    var designs = planDesigns(plan);
    if (!designs[state.designIndex]) state.designIndex = 0;
    var feas = plan.feasibility || {};
    var badges = [
      "<span class=\"rw-badge\">" + esc(kindLabel(plan.kind)) + "</span>",
      "<span class=\"rw-badge\">" + esc(t("model", "模型") + "：" + (plan.provider || t("route_by_config_short", "按配置路由"))) + "</span>",
      "<span class=\"rw-badge\">" + esc(fmtTime(plan.created_at)) + "</span>",
    ];
    if (feas.verdict && (!plan.assessment || plan.assessment.status === "legacy")) {
      var score = typeof feas.score === "number" && feas.score >= 0 ? " " + feas.score + "/100" : "";
      badges.push("<span class=\"rw-badge feas-" + esc(feas.verdict) + "\">" + esc(verdictLabel(feas.verdict) + score) + "</span>");
    }

    var html = "";
    html += "<div class=\"rw-result-head\"><div><h3>" + esc(plan.title || plan.id) + "</h3><div class=\"rw-badges\">" + badges.join("") + "</div></div>";
    html += '<div class="rw-actions">' +
      '<button class="btn tiny ghost" id="rwEditPlan">' + esc(t("edit_plan", "编辑实施方案")) + '</button>' +
      (plan.material || plan.material_original ? '<button class="btn tiny ghost" id="rwReuseMaterial">' + esc(t("reuse_material", "复用原始材料")) + '</button>' : "") +
      '<button class="btn tiny ghost" id="rwDownload">' + esc(t("download", "下载 Markdown")) + '</button>' +
      '<button class="btn tiny ghost" id="rwCopy">' + esc(t("copy", "复制")) + '</button>' +
      '<button class="btn tiny ghost danger" id="rwDelete">' + esc(t("delete", "删除")) + '</button></div></div>';
    html += designChoices(plan, designs);
    html += '<div class="rw-compile"><label class="rw-field rw-field-model"><span>' +
      esc(t("compile_model", "生成协议的模型")) + '</span><select id="rwCompileProvider">' +
      providerOptions(state.compileProvider) + '</select></label>' +
      '<label class="rw-check"><input type="checkbox" id="rwAutopilot" /> ' +
      esc(t("autopilot", "检查通过后自动开始模拟")) + '</label>' +
      '<button class="btn" id="rwToStudy">' + esc(t("to_study", "转成研究")) + '</button></div>';
    html += readingSummary((plan.reading_designs || [])[state.designIndex] || plan.reading);
    if (plan.summary) html += "<p class=\"rw-summary\">" + esc(plan.summary) + "</p>";
    if (window.GAWorldResearchAssessment) {
      var assessmentView = window.GAWorldResearchAssessment;
      var selectedDesign = (plan.designs || [])[state.designIndex] || {};
      html += assessmentView.render(selectedDesign.assessment || plan.assessment, {language:viewLanguage()});
      html += assessmentView.renderSource(plan.material_source, {language:viewLanguage()});
      html += assessmentView.renderOriginalDesign(plan.original_design, {language:viewLanguage()});
      html += assessmentView.renderPreservation(selectedDesign.preservation, {language:viewLanguage()});
      html += '<p class="rw-hint">' + esc(t("execution_pending", "生成协议后，系统还会核对预算和指标是否可用。通过检查并批准协议后才能运行。")) + '</p>';
    }
    if (feas.rationale) html += "<p class=\"rw-rationale\"><b>" + esc(t("feasibility", "可行性")) + "：</b>" + esc(feas.rationale) + "</p>";

    var digest = plan.paper_digest || {};
    if (digest.theory || digest.method || digest.findings || (digest.key_variables || []).length) {
      var rows = [];
      if (digest.theory) rows.push([t("theory", "理论框架"), digest.theory]);
      if (digest.method) rows.push([t("method", "方法与数据"), digest.method]);
      if ((digest.key_variables || []).length) rows.push([t("variables", "关键变量"), digest.key_variables.join("；")]);
      if (digest.findings) rows.push([t("findings", "主要发现"), digest.findings]);
      html += section(t("digest", "论文摘要"), dl(rows));
    }
    html += section(t("questions", "研究问题"), list(plan.research_questions));
    html += section(t("hypotheses", "假设"), list(plan.hypotheses));

    if (designs.length) html += section(t("design", "实验设计"), renderDesign(designs[state.designIndex]));

    if ((plan.capability_map || []).length) {
      html += section(t("map", "功能映射"),
        "<table class=\"rw-table\"><thead><tr><th>" + esc(t("need", "研究需要")) + "</th><th>" + esc(t("feature", "GAWorld 功能")) +
        "</th><th>" + esc(t("how", "用法")) + "</th><th>" + esc(t("entry", "入口")) + "</th></tr></thead><tbody>" +
        plan.capability_map.map(function (row) {
          return "<tr><td>" + esc(row.need) + "</td><td class=\"rw-feature\">" + esc(row.feature) + "</td><td>" + esc(row.how) +
            "</td><td><code>" + esc(row.entry) + "</code></td></tr>";
        }).join("") + "</tbody></table>");
    }

    if ((plan.steps || []).length) {
      html += section(t("steps", "实施步骤"), "<ol class=\"rw-steps\">" + plan.steps.map(function (step) {
        var inner = "<span class=\"rw-step-title\">" + esc(step.title) + "</span>";
        if (step.panel) inner += "<span class=\"rw-step-panel\">" + esc(step.panel) + "</span>";
        if (step.detail) inner += "<p class=\"rw-step-detail\">" + esc(step.detail) + "</p>";
        if ((step.commands || []).length) inner += "<pre>" + esc(step.commands.join("\n")) + "</pre>";
        return "<li class=\"rw-step\">" + inner + "</li>";
      }).join("") + "</ol>");
    }

    html += section(t("validation", "可信度检验"), list(plan.validation));
    if ((plan.gaps || []).length) {
      html += section(t("gaps", "局限与替代"), plan.gaps.map(function (gap) {
        return "<div class=\"rw-gap\"><b>" + esc(gap.limitation) + "</b>" +
          (gap.workaround ? "<div class=\"rw-workaround\">" + esc(t("workaround", "替代做法")) + "：" + esc(gap.workaround) + "</div>" : "") + "</div>";
      }).join(""));
    }
    var cost = plan.estimated_cost || {};
    if (cost.llm_calls || cost.note) {
      var costRows = [];
      if (cost.llm_calls) costRows.push([t("calls", "模型调用"), cost.llm_calls]);
      if (cost.note) costRows.push([t("note", "建议"), cost.note]);
      html += section(t("cost", "成本估算"), dl(costRows));
    }
    if (plan.material) {
      html += "<details class=\"rw-material\"><summary>" + esc(t("material", "原始材料")) +
        (plan.material_truncated ? " " + esc(t("truncated", "（已截断）")) : "") + "</summary><pre>" + esc(plan.material_original || plan.material) + "</pre></details>";
    }

    host.innerHTML = gwHTML(html);
    host.hidden = false;
    if ($("rwReuseMaterial")) $("rwReuseMaterial").addEventListener("click", reuseMaterial);
    $("rwCompileProvider").addEventListener("change", function () { state.compileProvider = this.value; });
    host.querySelectorAll("table.rw-table").forEach(wrapTable);
    setCompileBusy(!!state.compiling);
    $("rwToStudy").addEventListener("click", createStudy);
    $("rwEditPlan").addEventListener("click", editPlan);
    $("rwDownload").addEventListener("click", downloadPlan);
    $("rwCopy").addEventListener("click", copyPlan);
    $("rwDelete").addEventListener("click", function () { deletePlan(plan.id); });
    if ((state.context || {}).workspace && state.context.workspace.mode === "multi_user") {
      var publish = document.createElement("a");
      publish.className = "btn tiny ghost";
      publish.href = gwURL("/console#publish?kind=plan&id=" + encodeURIComponent(plan.id));
      publish.target = "_top";
      publish.textContent = t("publish_plan", "分享研究方案");
      host.querySelector(".rw-actions").appendChild(publish);
    }
    Array.prototype.forEach.call(host.querySelectorAll(".rw-design-tab"), function (tab) {
      tab.addEventListener("click", function () {
        var index = Number(tab.dataset.index);
        if (state.designIndex === index) return;
        state.designIndex = index;
        renderPlan();
        syncRecordLink();
        host.querySelector(".rw-design-tab.is-active").focus({preventScroll: true});
      });
    });
  }

  /* Plans saved before alternatives existed carry only `design`. */
  function planDesigns(plan) {
    if ((plan.designs || []).length) return plan.designs;
    var design = plan.design || {};
    return Object.keys(design).some(function (key) {
      var value = design[key];
      return Array.isArray(value) ? value.length : value;
    }) ? [design] : [];
  }

  function renderDesign(design) {
    var rows = [];
    if (design.approach) rows.push([t("approach", "思路"), design.approach]);
    if (design.strengths) rows.push([t("strengths", "优势"), design.strengths]);
    if (design.weaknesses) rows.push([t("weaknesses", "短板"), design.weaknesses]);
    if (design.city) rows.push([t("city", "城市"), design.city]);
    if (design.population) rows.push([t("population", "人口"), design.population]);
    if (design.agents) rows.push([t("agents", "居民设定"), design.agents]);
    if (design.timeline) rows.push([t("timeline", "时间跨度"), design.timeline]);
    var html = dl(rows);
    if ((design.conditions || []).length) {
      html += "<h4>" + esc(t("conditions", "实验条件")) + "</h4>" + list(design.conditions.map(function (c) {
        return (c.name || "") + (c.manipulation ? "：" + c.manipulation : "");
      }));
    }
    if ((design.events || []).length) html += "<h4>" + esc(t("events", "事件")) + "</h4>" + list(design.events);
    if ((design.measures || []).length) {
      html += "<h4>" + esc(t("measures", "测量指标")) + "</h4>" +
        "<table class=\"rw-table\"><thead><tr><th>" + esc(t("measure", "指标")) + "</th><th>" + esc(t("operationalization", "怎么把概念变成能测的数字")) +
        "</th><th>" + esc(t("source", "来源")) + "</th></tr></thead><tbody>" +
        design.measures.map(function (m) {
          return "<tr><td>" + esc(m.name) + "</td><td>" + esc(m.operationalization) + "</td><td><code>" + esc(m.source) + "</code></td></tr>";
        }).join("") + "</tbody></table>";
    }
    return html;
  }

  function dl(rows) {
    if (!rows.length) return "";
    return "<dl class=\"rw-dl\">" + rows.map(function (row) {
      return "<dt>" + esc(row[0]) + "</dt><dd>" + esc(row[1]) + "</dd>";
    }).join("") + "</dl>";
  }

  function renderHistory() {
    var host = $("rwHistory");
    if (!state.context) return;
    var items = window.GAWorldResearchHistory.filter(host, state.plans, function () { return "saved"; });
    if (!items.length) {
      host.innerHTML = gwHTML("<p class=\"rw-hint\">" + esc(t("no_history", "还没有生成过方案。")) + "</p>");
      return;
    }
    host.innerHTML = gwHTML(items.map(function (item) {
      var active = state.view === "plan" && state.plan && state.plan.id === item.id;
      var meta = [kindLabel(item.kind), verdictLabel(item.verdict), fmtTime(item.created_at)].filter(Boolean).join(" · ");
      return "<div class=\"rw-history-row\"><button type=\"button\" class=\"rw-history-item" + (active ? " is-active" : "") + "\" data-id=\"" + esc(item.id) + "\">" +
        "<span class=\"rw-hist-title\">" + esc(item.title || item.id) + "</span>" +
        (item.title ? "<span class=\"rw-hist-id\">" + esc(item.id) + "</span>" : "") +
        "<span class=\"rw-hist-meta\">" + esc(meta) + "</span></button><button type=\"button\" class=\"btn tiny ghost danger rw-history-delete\" data-delete-plan=\"" + esc(item.id) + "\" aria-label=\"" + esc(tf("history_delete_plan", "删除实施方案 {name}", {name: item.title || item.id})) + "\">" + esc(t("delete", "删除")) + "</button></div>";
    }).join(""));
    Array.prototype.forEach.call(host.querySelectorAll(".rw-history-item"), function (button) {
      button.addEventListener("click", function () {
        openPlan(button.dataset.id);
      });
    });
    host.querySelectorAll("[data-delete-plan]").forEach(function (button) {
      button.addEventListener("click", function () {
        deletePlan(button.dataset.deletePlan);
      });
    });
  }

  function renderTopMeta() {
    var el = $("rwTopMeta");
    var n = (state.context && state.context.providers || []).length;
    var workspace = (state.context || {}).workspace || {};
    var label = workspace.mode === "multi_user" ? (workspace.owner || t("private_workspace", "账号工作台")) : t("single_workspace", "单用户工作台");
    el.textContent = label + " · " + tf("topmeta", "{n} 个可用模型 · {m} 份历史方案", { n: n, m: state.plans.length });
  }

  /* ------------------------------------------------------------------ init */

  function pollHistory() {
    refreshStudies().catch(function () {}).then(function () {
      setTimeout(pollHistory, document.hidden ? 15000 : 5000);
    });
  }

  function init() {
    setupWorkflow();
    document.addEventListener("research-history-filter", function () {
      renderHistory();
      renderStudyHistory();
    });
    document.addEventListener("research-open-study", function (event) { openStudy(event.detail); });
    document.querySelectorAll("input[name=rwKind]").forEach(function (radio) {
      radio.addEventListener("change", function () {
        syncKindPlaceholder();
        syncRunLabel();
        dropDigest();
      });
    });
    $("rwText").addEventListener("input", function () {
      syncCount();
      dropDigest();
    });
    $("rwFile").addEventListener("change", function (event) {
      var file = event.target.files && event.target.files[0];
      if (file) readFile(file);
      event.target.value = "";
    });
    $("rwRun").addEventListener("click", runPrimary);
    $("rwSkipDigest").addEventListener("click", function () {
      runAnalysis(null);
    });

    /* 论文与评审这个 tab 的切换由页面自己的切换器（serious-game.js）负责，
     * 它按 aria-controls 找面板，所以这里只管这个面板自己的内容。 */
    var manuscriptTab = document.querySelector('.rw-tab[data-tab="manuscript"]');
    if (manuscriptTab) {
      manuscriptTab.addEventListener("click", openManuscriptPane);
      // 切换器认识别的 tab，不认识这个：URL 里带着 ?tab=manuscript 打开时，
      // 按一下这个按钮让它切过去（切换器在别的脚本里初始化，所以要等它装好）。
      if (new URLSearchParams(location.search).get("tab") === "manuscript") {
        setTimeout(function () { manuscriptTab.click(); }, 0);
      }
    }
    if ($("rwManuscriptStudy")) {
      $("rwManuscriptStudy").addEventListener("change", function () {
        state.manuscript.studyId = this.value;
        openManuscriptPane();
      });
    }
    if ($("rwAuditRun")) $("rwAuditRun").addEventListener("click", function () { runManuscriptJob("audit"); });
    if ($("rwManuscriptRun")) $("rwManuscriptRun").addEventListener("click", function () { runManuscriptJob("manuscript"); });
    if ($("rwDraftDownload")) $("rwDraftDownload").addEventListener("click", downloadDraft);
    if ($("rwSubmissionExport")) $("rwSubmissionExport").addEventListener("click", exportSubmission);

    document.addEventListener("locale-changed", function () {
      // These fields are rendered from saved values, which may be older than the user's edits.
      var fields = Array.from(document.querySelectorAll("#rwDigest textarea, #rwStudy .rw-knobs :is(input,select)"));
      var autopilot = $("rwAutopilot") && $("rwAutopilot").checked;
      fillProviders();
      syncKindPlaceholder();
      syncCount();
      renderCatalogueNote();
      renderDigest();
      renderPlan();
      renderHistory();
      renderStudy();
      renderStudies();
      renderTopMeta();
      syncRunLabel();
      if (autopilot && $("rwAutopilot")) $("rwAutopilot").checked = true;
      fields.forEach(function (old) {
        var field = $(old.id);
        if (!field || field.value === old.value) return;
        field.value = old.value;
        // Restoring a changed parameter must also restore the approval block.
        field.dispatchEvent(new Event("input", {bubbles: true}));
      });
      if (state.manuscript.audit) renderAudit(state.manuscript.audit);
      if (state.manuscript.paper) renderPaper(state.manuscript.paper);
      manuscriptBusy(state.manuscript.busy);
    });

    loadContext();
  }

  function loadContext() {
    return api("GET", "/api/research/context")
      .then(function (context) {
        state.context = context;
        state.plans = context.plans || [];
        state.studies = context.studies || [];
        fillProviders();
        renderCatalogueNote();
        renderHistory();
        renderStudies();
        renderTopMeta();
        syncKindPlaceholder();
        syncRunLabel();
        syncCount();
        setTimeout(pollHistory, 5000);
        setupTrackers();
        var initial = new URLSearchParams(location.search);
        if (initial.get("tab") === "manuscript") {
          state.manuscript.studyId = initial.get("manuscript_study") || initial.get("study_id") || state.manuscript.studyId;
          return openManuscriptPane();
        }
        if (state.selection !== 0) return;
        if (initial.get("study_id")) return openStudy(initial.get("study_id"));
        if (initial.get("plan_id")) return openPlan(initial.get("plan_id"), initial.get("design"));
      })
      .catch(function (err) {
        setProgress(err.message, "error");
        if (!err.status || err.status >= 500 || err.status === 408 || err.status === 429) {
          setProgress(t("context_reconnecting", "暂时连不上研究工作台，正在自动重连…"), "live");
          setTimeout(loadContext, document.hidden ? 15000 : 3000);
        }
      });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
