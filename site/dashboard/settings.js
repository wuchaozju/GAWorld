var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
/* 配置中心，项目里所有配置项的唯一入口。
 *
 * 四个刻意的设计：
 *
 * - **表单是从配置本身长出来的**，和 external.js 同因：这棵树有 900+ 个叶子，
 *   手写表单写不完，也会在加旋钮的当天过期。这里按 JSON 形状渲染控件，后端再按
 *   现有配置的类型把补丁强制成形。
 * - **左边是分区，右边是这一区的每一项**。以前 16 个分区排成一排 tab，
 *   「通胀」藏在经济还是环境，得靠运气猜；现在分区按「跑起来 / 居民的世界 /
 *   他们是谁 / 他们组成的社会 / 对外连接」折起来，找得到。
 * - **每一项都把三件事写在明面上**：它是干什么的（标签下面那句话）、原本
 *   的默认值是多少（只在真的改过时显示）、现在这个值是哪一层说了算。
 *   面板最贵的困惑是「改了、保存成功、却什么都没变」，所以这件事必须不用
 *   悬停就能看见：悬停提示只作补充。
 * - **搜索是跨分区的**。一个人想调「通胀」时，他不知道通胀属于哪个分区，也不该知道。
 *
 * 摆放上的决定（分组、行的模型、来源判断）都在 settings-core.js 里，
 * 那里是纯函数，能单测；这个文件只负责把决定变成 DOM。
 */
(function () {
  "use strict";

  var Core = globalThis.SettingsCore;

  /* These tables hold locale *keys*, not text. They are module-level, so any
     literal in them would freeze whatever language was current when this file
     was evaluated — and the locale JSON has not even arrived by then. */
  var META_TABS = [
    { id: "__env", titleKey: "set.tab_env", helpKey: "set.tab_env_help", group: "outside" },
    { id: "__files", titleKey: "set.tab_files", helpKey: "set.tab_files_help", group: "outside" },
  ];

  var SOURCE_LABEL_KEYS = {
    "default": "set.src_default",
    dashboard: "set.src_dashboard",
    world: "set.src_world",
    env: "set.src_env",
  };

  var SOURCE_SHORT_KEYS = {
    dashboard: "set.src_short_dashboard",
    world: "set.src_short_world",
    env: "set.src_short_env",
    env_file: "set.src_short_env_file",
  };

  /* data/environment_config.json is a path, not prose, so it has no key. */
  function sourceLabel(source) {
    var key = SOURCE_LABEL_KEYS[source];
    if (key) return __(key);
    return source === "env_file" ? "data/environment_config.json" : source;
  }

  function sourceShort(source) {
    var key = SOURCE_SHORT_KEYS[source];
    return key ? __(key) : source;
  }

  // The API sorts keys alphabetically. Put the run controls first without
  // duplicating fields or dropping unfamiliar settings supplied by plugins.
  var COMMON_RUN_KEYS = [
    "sim_days", "agent_ids", "simulation_mode", "simulate_realtime",
    "seconds_per_day", "stateful", "time_step_minutes", "background",
  ];

  var PROVIDER_TYPES = {
    ollama: {
      labelKey: "set.pt_ollama",
      endpoint: "http://localhost:11434/api/generate",
      needsKey: false,
      noteKey: "set.pt_ollama_note",
    },
    openai: {
      labelKey: "set.pt_openai",
      endpoint: "https://api.openai.com/v1",
      needsKey: true,
      noteKey: "set.pt_openai_note",
    },
    anthropic: {
      labelKey: "set.pt_anthropic",
      endpoint: "https://api.anthropic.com",
      needsKey: true,
      noteKey: "set.pt_anthropic_note",
    },
  };

  var state = {
    data: null,
    tab: requestedSection(window.location.search),
    query: "",
    onlyOverridden: false,
    dirty: {},   // "economy.macro.initial_inflation_rate" -> value
    invalid: {}, // path -> validation message key, kept while changing sections
    counts: {},
    busy: false,
    probes: {},  // 后端名 -> {busy|ok|error}，测试结果就地更新，不重绘整页
    draft: { type: "ollama", name: "", endpoint: "", model: "", api_key_env: "", timeout: "" },
    hits: 0,
  };

  /* ----------------------------------------------------------------- utils */

  function $(id) {
    return document.getElementById(id);
  }

  function esc(text) {
    return String(text == null ? "" : text).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }

  function has(obj, key) {
    return Object.prototype.hasOwnProperty.call(obj, key);
  }

  function pathKey(prefix, key) {
    return prefix ? prefix + "." + key : String(key);
  }

  /** 按点分路径取值。中途断链返回 undefined，而不是抛错。 */
  function at(root, path) {
    return Core.at(root, path);
  }

  function typeName(value) {
    if (value === null) return __("set.type_null");
    if (Array.isArray(value)) return __f("set.type_list", { count: value.length });
    if (typeof value === "object") return __("set.type_group");
    if (typeof value === "boolean") return __("set.type_bool");
    if (typeof value === "number") return __("set.type_number");
    return __("set.type_text");
  }

  function preview(value) {
    return Core.previewValue(value, 60);
  }

  function docFor(path) {
    return (state.data && state.data.docs && state.data.docs[path]) || {};
  }

  /* The server sends both languages per field (label / label_en, help /
     help_en) and leaves the choice here, so switching language needs no
     refetch. A missing *_en means nobody has written the English — the ~600
     extracted source comments never will, since they are Python comments for
     whoever maintains the settings modules. Falling back to the Chinese shows
     the only text that exists, which beats a blank tooltip. */
  function english() {
    return typeof getLocale === "function" && getLocale() === "en";
  }

  function pickLang(zh, en) {
    return (english() && en) || zh || "";
  }

  function labelFor(path) {
    var doc = docFor(path);
    return pickLang(doc.label, doc.label_en) || path.split(".").pop();
  }

  function helpFor(path) {
    var doc = docFor(path);
    return pickLang(doc.help, doc.help_en);
  }

  function sectionTitle(section) {
    return pickLang(section.title, section.title_en);
  }

  function sectionHelp(section) {
    return pickLang(section.help, section.help_en);
  }

  function sourceFor(path) {
    return (state.data && state.data.sources && state.data.sources[path]) || "default";
  }

  function defaultFor(path) {
    return at(state.data ? state.data.defaults : null, path);
  }

  /** 闭集取值（目前只有模型路由）。没有就返回 null，走原来的自由文本框。 */
  function choicesFor(path) {
    var map = (state.data && state.data.choices) || {};
    return has(map, path) ? map[path] : null;
  }

  function isReadOnly(path) {
    return Core.fieldRow(path, null, { readOnly: state.data.read_only || [] }).locked;
  }

  function editable(path) {
    if (isReadOnly(path)) return false;
    return state.data.can_edit_config !== false ||
      (state.data.can_edit_model_routing && path.startsWith("llm.routing."));
  }

  /** 每一项都有说明：人写的在前，「路径/类型/默认/来源」永远兜底。 */
  function helpText(path, value) {
    var lines = [];
    var curated = helpFor(path);
    if (curated) lines.push(curated);
    var source = sourceFor(path);
    lines.push(__("set.help_path") + path);
    lines.push(__("set.help_type") + typeName(value));
    if (!value || typeof value !== "object" || Array.isArray(value)) {
      lines.push(__("set.help_default") + preview(defaultFor(path)));
    }
    lines.push(__("set.help_source") + sourceLabel(source));
    if (source === "env_file") {
      lines.push(__("set.warn_env_file"));
    } else if (source === "env") {
      lines.push(__("set.warn_env"));
    }
    if (isReadOnly(path)) {
      lines.push(__("set.warn_readonly"));
    }
    return lines.join("\n");
  }

  function tipFor(path, value) {
    return ' <span class="help-tip" data-help="' + esc(helpText(path, value)) + '"></span>';
  }

  /* -------------------------------------------------------------------- api */

  /** Wrap an async click handler with the standard button-busy treatment. */
  function withBusy(btn, fn, busyKey, busyFallback) {
    return function () {
      if (!btn || btn.disabled) return;
      var release = (typeof setButtonBusy === "function")
        ? setButtonBusy(btn, busyKey || "", busyFallback || "")
        : (function () { btn.disabled = true; return function () { btn.disabled = false; }; })();
      var p;
      try { p = fn(); } catch (err) { release(); throw err; }
      return Promise.resolve(p).finally(function () {
        release();
        syncFooter();
      });
    };
  }

  /** 失败一定看得见，busy 一定清掉：卡住的 busy 看起来就是「按钮没反应」。 */
  function setBusy(busy) {
    state.busy = busy;
    $("setBody").inert = busy;
    $("setSide").inert = busy;
    syncFooter();
  }

  function api(method, path, body) {
    // Probes may take minutes and never replace the settings tree.
    var isProbe = path === "/api/settings/llm/test";
    if (!isProbe) setBusy(true);
    return fetch(path, {
      method: method,
      headers: { "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    })
      .then(function (res) {
        return res
          .json()
          .catch(function () {
            throw new Error(__f("set.not_json", { status: res.status }));
          })
          .then(function (payload) {
            if (!res.ok) throw new Error(payload.error || "HTTP " + res.status);
            return payload;
          });
      })
      .catch(function (err) {
        status(String(err.message || err), "bad");
        throw err;
      })
      .finally(function () {
        if (!isProbe) setBusy(false);
      });
  }

  function status(text, kind) {
    var el = $("setStatus");
    el.className = "set-status" + (kind ? " is-" + kind : "");
    el.textContent = text || "";
  }

  /* ------------------------------------------------------------- 树的渲染 */

  function currentValue(path, fallback) {
    return has(state.dirty, path) ? state.dirty[path] : fallback;
  }

  function runDescription(path, value) {
    if (path === "agent_ids" && typeof value === "number") return __("settings.desc_agent_ids_count");
    if (path === "time_step_minutes" && typeof value === "number") return __("settings.desc_time_step_minutes_number");
    return __("settings.desc_" + path);
  }

  function fieldMeta(path, value) {
    var row = Core.fieldRow(path, value, {
      defaults: state.data.defaults,
      sources: state.data.sources,
      readOnly: state.data.read_only || [],
      dirty: state.dirty,
    });
    var bits = [];
    var desc = COMMON_RUN_KEYS.includes(path)
      ? runDescription(path, value) : Core.shortDescription(helpFor(path), 110);
    if (desc) bits.push('<span class="set-desc">' + esc(desc) + "</span>");
    if (row.showDefault && row.type !== "group") {
      var original = typeof row.defaultValue === "boolean" ? __(row.defaultValue ? "set.on" : "set.off") : row.defaultText;
      bits.push('<span class="set-fact">' + esc(__("set.fact_default")) +
        '<code>' + esc(original) + "</code></span>");
    }
    if (row.shadowed) bits.push('<span class="set-note">' + esc(__("set.note_shadowed")) + "</span>");
    if (row.locked) bits.push('<span class="set-note">' + esc(__("set.note_readonly")) + "</span>");
    return bits.join("");
  }

  function fieldClass(path) {
    var source = sourceFor(path);
    return "set-field" +
      (has(state.dirty, path) ? " is-dirty" : "") +
      (state.invalid[path] ? " is-bad" : "") +
      (source !== "default" ? " is-overridden" : "") +
      (source === "env_file" || source === "env" ? " is-shadowed" : "");
  }

  /** 「已改 / 环境文件」小标签 + 单项恢复默认。 */
  function badges(path) {
    var source = sourceFor(path);
    if (source === "default") return "";
    var out = '<span class="set-badge is-' + esc(source) + '" title="' + esc(sourceLabel(source)) + '">' +
      esc(sourceShort(source)) + "</span>";
    var worldRouting = state.data.can_edit_model_routing && path.startsWith("llm.routing.");
    if (source === "dashboard" && !worldRouting && state.data.can_edit_config !== false && !isReadOnly(path)) {
      out += '<button type="button" class="set-revert" data-revert="' + esc(path) +
        '" title="' + esc(__("set.revert_title")) + '" aria-label="' +
        esc(labelFor(path) + " · " + __("set.revert_title")) + '">↺</button>';
    }
    return '<span class="set-provenance">' + out + "</span>";
  }

  function labelCell(path, value) {
    var label = labelFor(path);
    var relative = Core.displayPath(path, currentSectionKeys());
    var name = label === relative ? "" : '<code class="set-path">' + esc(relative) + "</code>";
    return '<span class="set-label"><span>' + esc(label) + '</span>' + tipFor(path, value) +
      name + badges(path) + '</span><span class="set-facts">' + fieldMeta(path, value) + "</span>";
  }

  /** 下拉选项。当前值不在清单里也要列出来并标明 ——
   *  悄悄显示成另一个后端，比显示一个坏值更危险。 */
  function optionsHtml(options, current) {
    var list = options.slice();
    var stale = current && list.indexOf(current) < 0;
    if (stale) list.unshift(current);
    return list.map(function (name) {
      return '<option value="' + esc(name) + '"' + (name === current ? " selected" : "") + ">" +
        esc(name === "chatgpt_subscription" ? __("set.chatgpt_subscription") : name) + (stale && name === current ? esc(__("set.provider_missing")) : "") + "</option>";
    }).join("");
  }

  function filtering() {
    return !!state.query || state.onlyOverridden;
  }

  /**
   * 控件本身。一行里右边那个可操作的东西。
   *
   * 布尔用开关（带「开 / 关」字样，而不是一个要猜的方框）；数字、文本、闭集
   * 下拉各用各的控件；列表和 null 用 JSON 文本框。
   */
  function controlHtml(path, value) {
    var locked = !editable(path);
    var attrs = ' data-path="' + esc(path) + '" aria-label="' + esc(labelFor(path)) + '"' +
      (state.invalid[path] ? ' aria-invalid="true"' : "") + (locked ? " disabled" : "");

    if (typeof value === "boolean") {
      var on = currentValue(path, value);
      return '<label class="set-toggle' + (on ? " is-on" : "") + '">' +
        '<input type="checkbox" data-kind="bool"' + attrs + (on ? " checked" : "") + " />" +
        '<span class="set-toggle-track" aria-hidden="true"><span class="set-toggle-knob"></span></span>' +
        '<span class="set-toggle-text">' + esc(on ? __("set.on") : __("set.off")) + "</span>" +
        "</label>";
    }

    if (typeof value === "number") {
      var stepped = path === "sim_days" || path === "seconds_per_day";
      var number = '<input type="number" ' + (stepped ? 'min="1" step="1"' : 'step="any"') +
        ' data-kind="number"' + attrs + ' value="' + esc(currentValue(path, value)) + '" />';
      if (!stepped || locked) return number;
      function step(delta, label, sign) {
        return '<button type="button" data-step="' + delta + '" aria-label="' +
          esc(__f(label, { name: labelFor(path) })) + '">' + sign + "</button>";
      }
      return '<div class="set-stepper">' + step(-1, "settings.decrease", "−") +
        number + step(1, "settings.increase", "+") + "</div>";
    }

    if (typeof value === "string") {
      var text = String(currentValue(path, value));
      if (path === "simulation_mode" && ["individual", "group"].includes(text)) {
        return '<select data-kind="text"' + attrs + ">" + ["individual", "group"].map(function (mode) {
          return '<option value="' + mode + '"' + (mode === text ? " selected" : "") + ">" +
            esc(__("settings.mode_" + mode)) + "</option>";
        }).join("") + "</select>";
      }
      var options = choicesFor(path);
      if (options) {
        return '<select data-kind="text"' + attrs + ">" + optionsHtml(options, text) + "</select>";
      }
      if (path === "background" || text.length > 80 || text.includes("\n")) {
        return '<textarea data-kind="text"' + attrs + ">" + esc(text) + "</textarea>";
      }
      return '<input type="text" data-kind="text"' + attrs + ' value="' + esc(text) + '" />';
    }

    // 列表 / null / 空对象：JSON 文本框。给这些做结构化控件得不偿失，而 JSON 可校验。
    var raw = currentValue(path, value);
    var json = typeof raw === "string" && state.invalid[path] ? raw : JSON.stringify(raw);
    var rows = json.length <= 36 ? 1 : 3;
    return '<textarea data-kind="json" rows="' + rows + '"' + attrs + ">" + esc(json) + "</textarea>";
  }

  function renderNode(value, path, depth) {
    if (!state.counts[path]) return "";

    if (value && typeof value === "object" && !Array.isArray(value) && Object.keys(value).length) {
      var body = Object.keys(value).map(function (childKey) {
        return renderNode(value[childKey], pathKey(path, childKey), depth + 1);
      }).join("");
      var open = filtering() || (depth === 0 && state.tab !== "simulation");
      // Wrap the group name in a heading so the collapsible groups show up in
      // the document outline. The role goes on an inner span, not on <summary>
      // itself — that would override summary's own disclosure role and cost
      // the expand/collapse semantics. display:contents keeps the extra
      // element out of the layout.
      var level = Math.min(depth + 3, 6);
      var kids = state.counts[path];
      return '<details class="set-group depth-' + depth + '" data-group="' + esc(path) + '"' +
        (open ? " open" : "") + ">" +
        "<summary>" +
        '<span class="set-group-heading" role="heading" aria-level="' + level + '">' +
        labelCell(path, value) + "</span>" +
        '<span class="set-group-count">' + kids + "</span>" +
        "</summary>" +
        '<div class="set-group-body">' + body + "</div></details>";
    }

    return '<div class="set-row ' + fieldClass(path) + '">' +
      '<div class="set-row-main">' + labelCell(path, value) + "</div>" +
      '<div class="set-row-ctl">' +
      controlHtml(path, value) +
      '<span class="set-warn" role="alert">' + (state.invalid[path] ? esc(__(state.invalid[path])) : "") + "</span>" +
      "</div></div>";
  }

  /* ---------------------------------------------------------- 语言模型卡片 */

  /* 这一段是整个面板里唯一一处手写表单，因为「模型」这一项的三件事都是通用树渲染
   * 不可能长出来的：选后端要的是闭集下拉而不是自由文本、加后端要的是一次写进一整
   * 个块、测连通性根本不是配置读写。其余 900 多项仍然走下面的通用渲染。 */

  function providerRows() {
    return (state.data && state.data.providers) || [];
  }

  function probeHtml(probe) {
    if (!probe) return "";
    if (probe.busy) return '<span class="llm-result is-busy">' + esc(__("set.probe_busy")) + "</span>";
    if (probe.ok) {
      return '<span class="llm-result is-ok">' + esc(probe.sample
        ? __f("set.probe_ok_sample", { ms: probe.latency_ms, sample: probe.sample })
        : __f("set.probe_ok", { ms: probe.latency_ms })) + "</span>";
    }
    return '<span class="llm-result is-bad">✗ ' + esc(probe.error || __("set.probe_failed")) + "</span>";
  }

  function renderPicker() {
    var path = "llm.routing.default";
    var value = String(currentValue(path, at(state.data.tree, path) || ""));
    var options = choicesFor(path) || [];
    var help = __("set.pick_help");
    var readonly = state.data.can_edit_config === false && !state.data.can_edit_model_routing;
    var hintKey = readonly ? "set.pick_world_required" :
      (state.data.can_edit_model_routing ? "set.pick_world_hint" : "set.pick_hint");
    return '<div class="llm-card llm-pick">' +
      "<h3>" + esc(__("set.pick_title")) +
        '<span class="help-tip" data-help="' + esc(help) + '"></span></h3>' +
      '<label for="setDefaultProvider" class="' + fieldClass(path) + '">' +
      '<span class="set-label">' + esc(__("set.pick_default")) +
        '<code class="set-path">' + esc(path) + "</code>" + badges(path) + "</span>" +
      '<select id="setDefaultProvider" data-kind="text" data-path="' + esc(path) + '"' +
      (editable(path) ? "" : " disabled") + ">" + optionsHtml(options, value) + "</select></label>" +
      '<p class="set-hint">' + esc(__(hintKey)) +
      (readonly ? ' <a id="llmWorldSetup" href="' + esc(gwURL("/console#settings")) +
        '" target="_top">' + esc(__("set.pick_world_setup")) + "</a>" : "") + "</p></div>";
  }

  function renderProviderList() {
    var rows = providerRows().map(function (item) {
      var meta = [
        item.type === "chatgpt_subscription" ? __("set.chatgpt_subscription_note") : item.type,
        item.model,
        item.endpoint,
        item.timeout ? __f("set.timeout_meta", { seconds: item.timeout }) : "",
      ].filter(Boolean).map(esc).join(" · ");
      var key = "";
      if (item.needs_key) {
        key = item.key_ready
          ? '<span class="llm-key is-ok">' + esc(__("set.key_ready")) + "</span>"
          : '<span class="llm-key is-bad">' + esc(__f("set.key_missing", {
              envs: item.api_key_envs.join("、") || __("set.key_env_unset"),
            })) + "</span>";
      }
      return '<div class="llm-row' + (item.is_default ? " is-default" : "") + '">' +
        '<div class="llm-row-head"><b>' + esc(item.name === "chatgpt_subscription" ? __("set.chatgpt_subscription") : item.name) + "</b>" +
        (item.is_default
          ? '<span class="set-badge is-dashboard">' + esc(__("set.badge_default")) + "</span>" : "") +
        (item.editable
          ? '<span class="set-badge is-dashboard">' + esc(__("set.badge_added_here")) + "</span>" : "") +
        key + "</div>" +
        '<div class="llm-row-meta">' + meta + "</div>" +
        credentialHtml(item) +
        '<div class="llm-row-actions">' +
        '<button type="button" class="button subtle" data-test-provider="' + esc(item.name) + '">' +
          esc(__("set.test_connection")) + "</button>" +
        (item.editable && state.data.can_edit_config !== false
          ? '<button type="button" class="button subtle" data-drop-provider="' + esc(item.name) +
            '" title="' + esc(__("set.drop_provider_title")) + '">' + esc(__("set.drop_provider")) + "</button>"
          : "") +
        '<span class="llm-slot" data-result="' + esc(item.name) + '">' +
        probeHtml(state.probes[item.name]) + "</span></div></div>";
    }).join("");
    var help = __("set.provider_list_help");
    return '<div class="llm-card">' +
      "<h3>" + esc(__("set.provider_list_title")) +
      ' <span class="set-count">' + providerRows().length + "</span>" +
      '<span class="help-tip" data-help="' + esc(help) + '"></span></h3>' +
      (rows || '<p class="set-hint">' + esc(__("set.no_providers")) + "</p>") + "</div>";
  }

  function credentialHtml(item) {
    if (!item.needs_key || item.managed_supported === false || !state.data.can_manage_credentials) return "";
    return '<div class="llm-credential" data-credential="' + esc(item.name) + '">' +
      '<label class="llm-field"><span>' + esc(__("set.team_key")) +
      '<span class="help-tip" data-help="' + esc(__("set.team_key_help")) + '"></span></span>' +
      '<input type="password" autocomplete="new-password" spellcheck="false" maxlength="4096"' +
      ' aria-label="' + esc(item.name + " API Key") + '" /></label>' +
      '<button type="button" class="button primary" data-save-key="' + esc(item.name) + '">' +
      esc(__(item.managed_key ? "set.replace_key" : "set.save_key")) + "</button>" +
      (item.managed_key ? '<button type="button" class="button subtle" data-delete-key="' + esc(item.name) +
        '">' + esc(__("set.delete_key")) + "</button>" : "") +
      '<span class="llm-result" role="status" data-key-result></span></div>';
  }

  function renderAddForm() {
    var draft = state.draft;
    var spec = PROVIDER_TYPES[draft.type] || PROVIDER_TYPES.ollama;
    var types = Object.keys(PROVIDER_TYPES).map(function (id) {
      return '<option value="' + id + '"' + (id === draft.type ? " selected" : "") + ">" +
        esc(__(PROVIDER_TYPES[id].labelKey)) + "（" + id + "）</option>";
    }).join("");
    function field(key, label, placeholder, help) {
      return '<label class="llm-field"><span>' + esc(label) +
        '<span class="help-tip" data-help="' + esc(help) + '"></span></span>' +
        '<input type="text" data-draft="' + key + '" value="' + esc(draft[key]) +
        '" placeholder="' + esc(placeholder) + '" /></label>';
    }
    return '<div class="llm-form">' +
      '<label class="llm-field"><span>' + esc(__("set.field_type")) + '<span class="help-tip" data-help="' + esc(__(spec.noteKey)) +
      '"></span></span><select data-draft="type">' + types + "</select></label>" +
      field("name", __("set.field_name"), __("set.field_name_ph"), __("set.field_name_help")) +
      field("model", __("set.field_model"), draft.type === "ollama" ? "qwen3.5:9b" : "gpt-5.4",
        __("set.field_model_help")) +
      field("endpoint", __("set.field_endpoint"), spec.endpoint,
        __f("set.field_endpoint_help", { endpoint: spec.endpoint })) +
      (spec.needsKey
        ? field("api_key_env", __("set.field_key_env"), "MY_PROVIDER_API_KEY",
            __("set.field_key_env_help"))
        : "") +
      field("timeout", __("set.field_timeout"), spec.needsKey ? "120" : "600",
        __("set.field_timeout_help")) +
      '<div class="llm-form-actions">' +
      '<button type="button" class="button subtle" id="llmDraftTest">' + esc(__("set.draft_test")) + "</button>" +
      '<button type="button" class="button primary" id="llmDraftSave">' + esc(__("set.draft_save")) + "</button>" +
      '<span class="llm-slot" id="llmDraftResult">' + probeHtml(state.probes.__draft) + "</span></div></div>";
  }

  function renderAddCard() {
    var help = __("set.add_card_help");
    return '<div class="llm-card">' +
      "<h3>" + esc(__("set.add_card_title")) +
        '<span class="help-tip" data-help="' + esc(help) + '"></span></h3>' +
      '<div id="llmAddBox">' + renderAddForm() + "</div></div>";
  }

  function renderLlmPanel() {
    return renderPicker() + renderProviderList() + (state.data.can_edit_config !== false ? renderAddCard() : "");
  }

  /* ------------------------------------------------------------ 各页签内容 */

  /** 当前分区的顶层键，显示路径要相对它算，否则「food」这种末段分不清。 */
  function currentSectionKeys() {
    return filtering() ? [] : state.sectionKeys;
  }

  function renderKeys(keys) {
    return keys.map(function (key) { return renderNode(state.data.tree[key], key, 0); }).join("");
  }

  function renderSection(section) {
    var hint = section.id === "simulation" ? __("settings.sub") : sectionHelp(section);
    var lead = hint ? '<p class="set-section-help">' + esc(hint) + "</p>" : "";
    if (section.id === "llm") lead += renderLlmPanel();
    if (section.id === "organizations" && typeof state.data.tree.distributed?.enabled === "boolean") {
      // Reuse the underlying setting. Switching on organizations never changes relay use silently.
      var relay = "distributed.enabled";
      lead += '<h3 class="set-more">' + esc(labelFor("distributed")) + "</h3>" +
        renderNode(state.data.tree.distributed.enabled, relay, 0);
    }
    if (!section.keys.length) return lead || '<p class="set-hint">' + esc(__("set.section_empty")) + "</p>";
    if (section.id !== "simulation") return lead + renderKeys(section.keys);

    var common = COMMON_RUN_KEYS.filter(function (key) { return section.keys.includes(key); });
    var rest = section.keys.filter(function (key) { return !common.includes(key); });
    if (!common.length) return lead + renderKeys(rest);
    return lead + renderKeys(common) + (rest.length
      ? '<h3 class="set-more">' + esc(__("settings.more")) + "</h3>" + renderKeys(rest) : "");
  }

  function sectionCount(section) {
    return section.keys.reduce(function (total, key) { return total + (state.counts[key] || 0); }, 0);
  }

  function renderSearch() {
    state.hits = 0;
    var blocks = state.data.sections.map(function (section) {
      var count = sectionCount(section);
      if (!count) return "";
      state.hits += count;
      return '<div class="set-search-group"><h3>' + esc(sectionTitle(section)) +
        ' <span class="set-group-count">' + count + "</span></h3>" + renderKeys(section.keys) + "</div>";
    }).join("");
    return blocks || '<p class="set-hint set-empty">' + esc(state.query ?
      __f("set.search_no_match", { query: state.query }) : __("settings.no_configured")) + "</p>";
  }

  function renderEnv() {
    var env = state.data.env;
    var groups = {};
    var order = [];
    env.vars.forEach(function (item) {
      var name = item.group || __("set.env_group_other");
      if (!groups[name]) { groups[name] = []; order.push(name); }
      groups[name].push(item);
    });
    var rows = order.map(function (name) {
      var items = groups[name].map(function (item) {
        var help = [
          item.help || __("set.env_no_doc"),
          __f("set.env_var_name", { name: item.name }),
          __(item.set ? "set.env_state_set" : "set.env_state_unset"),
          __(item.secret ? "set.env_is_secret" : "set.env_not_secret"),
          __("set.env_edit_note"),
        ].join("\n");
        return '<div class="set-env-row' + (item.set ? " is-set" : "") + '">' +
          '<code class="set-env-name">' + esc(item.name) + "</code>" +
          '<span class="help-tip" data-help="' + esc(help) + '"></span>' +
          '<span class="set-env-state">' + esc(__(item.set ? "set.env_set" : "set.env_unset")) + "</span>" +
          '<span class="set-env-value">' + (item.value ? esc(item.value) : "—") + "</span>" +
          '<span class="set-env-help">' + esc(item.help || "") + "</span></div>";
      }).join("");
      return '<div class="set-env-group"><h3>' + esc(name) + "</h3>" + items + "</div>";
    }).join("");
    return '<p class="set-section-help">' + __("set.env_intro") + "</p>" +
      '<p class="set-envfile">' + esc(__("set.env_file_label")) +
      "<code>" + esc(env.env_file) + "</code> · " +
      (env.env_file_exists
        ? esc(__("set.exists"))
        : '<b class="set-warn">' + esc(__("set.not_exists")) + "</b>") + "</p>" + rows;
  }

  function renderFiles() {
    var files = state.data.files;
    function block(id, title, note, info) {
      return '<div class="set-file"><h3>' + esc(title) +
        '<span class="help-tip" data-help="' + esc(note) + '"></span></h3>' +
        '<p class="set-filepath"><code>' + esc(info.path) + "</code> · " +
        esc(__(info.exists ? "set.exists" : "set.not_exists")) + "</p>" +
        '<pre class="codebox">' + esc(info.text || __("set.file_empty")) + "</pre></div>";
    }
    return block(
      "dashboard",
      "dashboard_config.json",
      __("set.file_dashboard_note"),
      files.dashboard_config
    ) + block(
      "environment",
      "data/environment_config.json",
      __("set.file_env_note"),
      files.environment_config
    );
  }

  /* ---------------------------------------------------------- 底部状态区 */

  function dirtyPaths() {
    return Object.keys(state.dirty);
  }

  /**
   * 底部那一条：这一轮改了什么、还剩几项、覆盖情况如何。
   *
   * 它以前是右边一栏，而那一栏在控制台里被挤到了页面最底下：也就是
   * 「我改了什么」和「保存」这两件最该一直在手边的事，全都看不见。现在
   * 它就在底栏上，页面多长都在。
   */
  function renderSide() {
    var summary = Core.pendingSummary(state.dirty, state.data.tree, state.data.sources);
    var overridden = Object.keys(state.data.sources || {});
    var shadowed = overridden.filter(function (p) {
      return state.data.sources[p] === "env_file" || state.data.sources[p] === "env";
    });

    var pending = summary.length
      ? '<ul class="set-pending">' + summary.map(function (item) {
          return "<li" + (state.invalid[item.path] ? ' class="is-bad"' : "") + ">" +
            '<button type="button" class="set-jump" data-jump="' + esc(item.path) + '">' +
            esc(labelFor(item.path)) + " <code>" + esc(item.path) + "</code></button>" +
            '<span class="set-pending-values">' +
            "<s>" + esc(item.fromText || "—") + "</s> → " +
            "<b>" + esc(item.toText || "—") + "</b>" +
            (state.invalid[item.path] ? ' <em class="set-warn">' + esc(__(state.invalid[item.path])) + "</em>" : "") +
            (item.shadowed ? ' <em class="set-pending-warn">' + esc(__("set.pending_shadowed")) + "</em>" : "") +
            "</span>" +
            '<button type="button" class="set-undo" data-undo="' + esc(item.path) + '" title="' +
            esc(__("set.undo_title")) + '" aria-label="' + esc(__("set.undo_title") + " · " + labelFor(item.path)) + '">×</button>' +
            "</li>";
        }).join("") + "</ul>"
      : '<p class="set-hint">' + esc(__("set.no_pending")) + "</p>";

    /* 每张卡的展开内容包在一个容器里：浮层样式挂在这个容器上，而不是
       挂在里面每一个子元素上，否则统计句、两个按钮、提示句会各自绝对
       定位到同一个位置，互相盖住，最后只看得见最上面那句。 */
    function card(name, title, count, content) {
      return '<details class="set-card set-' + name + '-card"><summary>' +
        esc(__(title)) + ' <span class="set-count">' + count + "</span></summary>" +
        '<div class="set-card-body">' + content + "</div></details>";
    }
    var pendingCard = card("pending", "set.pending_title", summary.length, pending +
      '<p class="set-hint">' + esc(__("set.pending_help")) + "</p>");
    var stats = '<p class="set-stat">' + __f("set.overrides_stat", {
      overridden: overridden.length, shadowed: shadowed.length,
    }) + "</p>";
    var sources = ["dashboard", "world", "env", "env_file"].map(function (source) {
      var count = overridden.filter(function (path) { return state.data.sources[path] === source; }).length;
      return count ? '<div class="set-source"><span>' + esc(sourceLabel(source)) + "</span><b>" +
        count + "</b></div>" : "";
    }).join("");
    var show = '<button type="button" class="button subtle" id="setShowOverridden">' +
      esc(__("set.show_overridden")) + "</button>";
    var reset = state.data.can_edit_config === false ? "" :
      '<button type="button" class="button danger" id="setResetAll">' +
      esc(__("set.reset_all")) + '</button><p class="set-hint">' + esc(__("set.reset_all_hint")) + "</p>";
    return pendingCard + card("overrides", "set.overrides_title", overridden.length, stats + sources + show + reset);
  }

  /* ---------------------------------------------------------------- 导航 */

  /* The server's sections arrive with `title`/`help` already; the meta tabs
     carry keys, so resolve them here and every consumer keeps working. */
  function allTabs() {
    return state.data.sections.concat(META_TABS.map(function (tab) {
      return { id: tab.id, title: __(tab.titleKey), help: __(tab.helpKey), group: tab.group };
    }));
  }

  /** 分组表（服务端给，两种语言都在）→ 导航用的 {zh, en} 映射。 */
  function groupTitleMap() {
    var out = {};
    (state.data.groups || []).forEach(function (g) {
      out[g.id] = { zh: g.title, en: g.title_en };
    });
    return out;
  }

  function renderRail() {
    var groups = Core.groupSections(allTabs(), groupTitleMap());
    var options = filtering() ? '<option selected disabled value="">' + esc($("setSectionTitle").textContent) + "</option>" : "";
    var html = groups.map(function (group) {
      var title = sectionTitle(group);
      options += '<optgroup label="' + esc(title) + '">';
      var items = group.sections.map(function (tab) {
        var active = !filtering() && tab.id === state.tab;
        var count = tab.keys ? Core.countOverridden(state.data.sources, tab.keys) : 0;
        var label = esc(sectionTitle(tab));
        options += '<option value="' + esc(tab.id) + '"' + (active ? " selected" : "") + ">" + label + "</option>";
        return '<a class="set-rail-item' + (active ? " is-active" : "") + '" href="#' +
          esc(tab.id) + '" data-tab="' + esc(tab.id) + '"' +
          (active ? ' aria-current="true"' : "") + ">" +
          '<span class="set-rail-label">' + label + "</span>" +
          (count ? '<span class="set-rail-count" title="' + esc(__("set.rail_count_title")) + '">' +
            count + "</span>" : "") + "</a>";
      }).join("");
      options += "</optgroup>";
      return '<div class="set-rail-group"><p class="set-rail-title">' +
        esc(title) + "</p>" + items + "</div>";
    }).join("");
    $("setRail").innerHTML = gwHTML(html);
    $("setSectionSelect").innerHTML = gwHTML(options);
  }

  function syncGroups() {
    var button = $("setExpand");
    if (button.hidden) return;
    var expand = !!$("setBody").querySelector(".set-group:not([open])");
    button.dataset.expand = String(expand);
    button.textContent = __(expand ? "settings.expand" : "settings.collapse");
  }

  function render(newView) {
    if (!state.data) return;
    // Preserve disclosure state on save, undo and locale changes.
    var openGroups = new Map();
    if (!newView) {
      $("setBody").querySelectorAll(".set-group").forEach(function (group) {
        openGroups.set(group.dataset.group, group.open);
      });
    }
    var section = allTabs().find(function (item) { return item.id === state.tab; });
    state.sectionKeys = (section && section.keys) || [];
    var docs = Object.assign({}, state.data.docs);
    if (state.query) {
      COMMON_RUN_KEYS.forEach(function (key) {
        var doc = docs[key] || {};
        docs[key] = Object.assign({}, doc, { help: [doc.help, runDescription(key, state.data.tree[key])].join(" ") });
      });
    }
    state.counts = Core.visibleCounts(state.data.tree, docs, state.query,
      state.onlyOverridden ? state.data.sources || {} : null);
    var title = section ? sectionTitle(section) : __("set.fallback_title");
    var content;
    if (filtering()) {
      title = state.query ? __f("set.search_results", { query: state.query }) : __("settings.configured_title");
      content = renderSearch();
    } else if (state.tab === "__env") {
      content = renderEnv();
    } else if (state.tab === "__files") {
      content = renderFiles();
    } else {
      content = section ? renderSection(section) : '<p class="set-hint">' + esc(__("set.unknown_section")) + "</p>";
    }
    var count = filtering() ? state.hits : (section && section.keys ? sectionCount(section) : null);
    var total = count === null ? "" : __f(filtering() ? "set.search_hits" : "settings.item_count", { count: count });
    $("setSectionTitle").textContent = title;
    $("setSearchCount").textContent = total;
    $("setClear").hidden = !filtering();
    renderRail();
    $("setBody").innerHTML = gwHTML(content);
    var groups = $("setBody").querySelectorAll(".set-group");
    $("setExpand").hidden = filtering() || !groups.length;
    groups.forEach(function (group) {
      if (openGroups.has(group.dataset.group)) group.open = openGroups.get(group.dataset.group);
    });
    syncGroups();
    $("setTopMeta").textContent = __f("settings.summary", {
      count: Core.countLeaves(state.data.tree).toLocaleString(english() ? "en" : "zh-CN"),
      configured: Object.keys(state.data.sources || {}).length,
    });
    renderSidePanel();
    syncFooter();
    if (window.HelpTips) window.HelpTips.scan($("setBody"));
  }

  /** 底部那一条（待保存 / 覆盖情况）。 */
  function renderSidePanel() {
    var host = $("setSide");
    if (!host) return;
    host.innerHTML = gwHTML(renderSide());
    if (window.HelpTips) window.HelpTips.scan(host);
  }

  function syncFooter() {
    var count = dirtyPaths().length;
    var bad = Object.keys(state.invalid).length;
    $("setSave").disabled = state.busy || !count || !!bad;
    $("setDiscard").disabled = state.busy || (!count && !bad);
    $("setReload").disabled = state.busy;
    $("setSide").classList.toggle("has-changes", !!count);
    $("setSide").classList.toggle("has-errors", !!bad);
    if (!$("setSave").hasAttribute("aria-busy")) {
      $("setSave").textContent = count ? __f("set.save_n", { count: count }) : __("set.save");
    }
  }

  function readControl(el, original) {
    var kind = el.getAttribute("data-kind");
    if (kind === "bool") return el.checked;
    if (kind === "number") {
      if (!Number.isFinite(el.valueAsNumber)) throw new Error("settings.invalid_number");
      if (!el.validity.valid) throw new Error("settings.invalid_positive");
      return el.valueAsNumber;
    }
    if (kind === "json") {
      var parsed = JSON.parse(el.value);
      if (Array.isArray(original) && !Array.isArray(parsed)) throw new Error("settings.invalid_list");
      return parsed;
    }
    return el.value;
  }

  function onFieldChange(event) {
    var el = event.target;
    var path = el.getAttribute && el.getAttribute("data-path");
    if (!path || !editable(path)) return;
    var original = at(state.data.tree, path);
    var value;
    try {
      value = readControl(el, original);
      delete state.invalid[path];
    } catch (err) {
      state.invalid[path] = err instanceof SyntaxError ? "set.json_invalid" : err.message;
      value = el.value;
    }
    if (!state.invalid[path] && JSON.stringify(value) === JSON.stringify(original)) {
      delete state.dirty[path];
    } else {
      state.dirty[path] = value;
    }
    // The default model has controls in both the picker and the routing tree.
    document.querySelectorAll('[data-path="' + CSS.escape(path) + '"]').forEach(function (control) {
      if (control !== el) control.value = el.value;
      var field = control.closest(".set-field");
      field.classList.toggle("is-dirty", has(state.dirty, path));
      field.classList.toggle("is-bad", !!state.invalid[path]);
      control.setAttribute("aria-invalid", String(!!state.invalid[path]));
      var warning = field.querySelector(".set-warn");
      if (warning) warning.textContent = state.invalid[path] ? __(state.invalid[path]) : "";
      var facts = field.querySelector(".set-facts");
      if (facts) facts.innerHTML = gwHTML(fieldMeta(path, original));
    });
    var toggle = el.closest(".set-toggle");
    if (toggle) {
      toggle.classList.toggle("is-on", el.checked);
      toggle.querySelector(".set-toggle-text").textContent = __(el.checked ? "set.on" : "set.off");
    }
    status("");
    renderSidePanel();
    syncFooter();
  }

  /** 把扁平的 dirty 路径还原成嵌套补丁。 */
  function buildPatch(paths) {
    var patch = {};
    paths.forEach(function (path) {
      var parts = path.split(".");
      var node = patch;
      for (var i = 0; i < parts.length - 1; i++) {
        if (typeof node[parts[i]] !== "object" || node[parts[i]] === null) node[parts[i]] = {};
        node = node[parts[i]];
      }
      node[parts[parts.length - 1]] = state.dirty[path];
    });
    return patch;
  }

  function clearDraft(path) {
    delete state.dirty[path];
    delete state.invalid[path];
  }

  // An operation only replaces the drafts that it actually committed.
  function absorb(payload, replaced) {
    state.data = payload;
    (replaced || []).forEach(clearDraft);
    render();
  }

  async function save() {
    var paths = dirtyPaths();
    if (state.busy || !paths.length || Object.keys(state.invalid).length) return;
    var routing = paths.filter(function (path) {
      return state.data.can_edit_model_routing && path.startsWith("llm.routing.");
    });
    var global = paths.filter(function (path) { return !routing.includes(path); });
    var notes = [];
    var problems = [];
    async function write(endpoint, body, requested) {
      var result = await api("POST", endpoint, body);
      var applied = result.applied || [];
      var complete = requested.filter(function (path) {
        return applied.some(function (key) { return key === path || key.startsWith(path + "."); });
      });
      var left = requested.filter(function (path) { return !complete.includes(path); });
      absorb(result, complete);
      if (complete.length) {
        notes.push(__f(endpoint.endsWith("/routing") ? "settings.saved_world" : "set.saved_n",
          { count: complete.length }));
      }
      if (left.length) problems.push(__f("settings.unsaved", { paths: left.join(", ") }));
      var shadowed = complete.filter(function (path) {
        var source = sourceFor(path);
        return source === "env" || source === "env_file" || (source === "world" && endpoint.endsWith("/save"));
      });
      if (shadowed.length) problems.push(__f("settings.shadowed", { paths: shadowed.join(", ") }));
    }
    try {
      // World routing and global settings have separate permissions and APIs.
      // If the second request fails, only its uncommitted fields remain for retry.
      if (routing.length) {
        await write("/api/settings/llm/routing", { routing: buildPatch(routing).llm.routing }, routing);
      }
      if (global.length) {
        await write("/api/settings/save", { config: buildPatch(global) }, global);
      }
    } catch (err) {
      problems.push(err.message || String(err));
    }
    if (!problems.length && notes.length) {
      status(notes.join(" · ") + __("set.applies_next_run"), "ok");
    } else {
      status(notes.concat(problems).join(" · "), notes.length ? "warn" : "bad");
    }
  }

  function revert(path) {
    if (!window.confirm(__f("settings.confirm_revert", { name: labelFor(path) }))) return;
    api("POST", "/api/settings/reset", { paths: [path] }).then(function (payload) {
      absorb(payload, payload.removed);
      status(payload.removed.length
        ? __f("set.restored_defaults", { paths: payload.removed.join("、") })
        : __("set.not_overridden"), "ok");
    }).catch(function () {});
  }

  function resetAll() {
    if (!window.confirm(__("set.confirm_reset_all"))) return;
    api("POST", "/api/settings/reset-all", {}).then(function (payload) {
      absorb(payload, dirtyPaths());
      status(__f("set.cleared_n", { count: payload.removed.length }), "ok");
    }).catch(function () {});
  }

  /* -------------------------------------------------------- 语言模型的动作 */

  function updateCredential(button, remove) {
    var box = button.closest(".llm-credential");
    var name = box.getAttribute("data-credential");
    var input = box.querySelector("input");
    var slot = box.querySelector("[data-key-result]");
    if (remove && !window.confirm(__("set.confirm_delete_key"))) return;
    if (!remove && !input.value) {
      slot.textContent = __("set.enter_key");
      input.focus();
      return;
    }
    var payload = { name: name, action: remove ? "delete" : "save" };
    if (!remove) payload.api_key = input.value;
    input.value = "";
    var buttons = box.querySelectorAll("button");
    buttons.forEach(function (el) { el.disabled = true; });
    slot.textContent = __("set.key_saving");
    api("POST", "/api/settings/llm/credential", payload).then(function (result) {
      var row = providerRows().find(function (item) { return item.name === name; });
      row.key_ready = result.key_ready;
      row.managed_key = result.managed_key;
      var badge = box.closest(".llm-row").querySelector(".llm-key");
      badge.className = "llm-key " + (row.key_ready ? "is-ok" : "is-bad");
      badge.textContent = row.key_ready ? __("set.key_ready") : __f("set.key_missing", {
        envs: row.api_key_envs.join("、") || __("set.key_env_unset"),
      });
      delete state.probes[name];
      paintProbe(name);
      box.outerHTML = gwHTML(credentialHtml(row));
      var replacement = document.querySelector('[data-credential="' + name + '"]');
      replacement.querySelector("[data-key-result]").textContent = __(remove ? "set.key_deleted" : "set.key_saved");
      if (window.HelpTips) window.HelpTips.scan(replacement);
    }).catch(function (err) {
      slot.textContent = err.message || __("set.probe_failed");
      buttons.forEach(function (el) { el.disabled = false; });
    }).finally(function () { delete payload.api_key; });
  }

  /** 测试结果就地更新：整页重绘会把用户正在填的表单和滚动位置一起清掉。 */
  function paintProbe(key) {
    var slot = key === "__draft" ? $("llmDraftResult") : document.querySelector('[data-result="' + key + '"]');
    if (slot) slot.innerHTML = gwHTML(probeHtml(state.probes[key]));
  }

  function probe(key, payload) {
    if (state.probes[key] && state.probes[key].busy) return;
    var credentialResult = document.querySelector('[data-credential="' + key + '"] [data-key-result]');
    if (credentialResult) credentialResult.textContent = "";
    var label = key === "__draft"
      ? __("set.probe_draft_label")
      : __f("set.probe_provider_label", { name: key });
    state.probes[key] = { busy: true };
    paintProbe(key);
    api("POST", "/api/settings/llm/test", payload).then(function (result) {
      state.probes[key] = result;
      paintProbe(key);
      status(result.ok
        ? __f("set.probe_reached", { label: label, ms: result.latency_ms })
        : __f("set.probe_unreachable", { label: label }),
        result.ok ? "ok" : "bad");
    }).catch(function (err) {
      state.probes[key] = { ok: false, error: String((err && err.message) || err) };
      paintProbe(key);
    });
  }

  /** 表单 -> provider 配置块。地址的键名随类型变，所以在这里而不是在后端拍板。 */
  function draftPayload() {
    var draft = state.draft;
    var spec = PROVIDER_TYPES[draft.type] || PROVIDER_TYPES.ollama;
    var config = { type: draft.type, model: draft.model.trim() };
    config[draft.type === "ollama" ? "url" : "base_url"] = draft.endpoint.trim() || spec.endpoint;
    if (spec.needsKey && draft.api_key_env.trim()) config.api_key_env = draft.api_key_env.trim();
    if (draft.timeout.trim()) config.timeout = draft.timeout.trim();
    return { name: draft.name.trim(), config: config };
  }

  function addProvider() {
    var payload = draftPayload();
    api("POST", "/api/settings/llm/provider", payload).then(function (result) {
      state.draft = { type: state.draft.type, name: "", endpoint: "", model: "", api_key_env: "", timeout: "" };
      delete state.probes.__draft;
      absorb(result);
      status(__f("set.provider_added", { name: result.name }), "ok");
    }).catch(function () {});
  }

  function dropProvider(name) {
    if (!window.confirm(__f("set.confirm_drop_provider", { name: name }))) return;
    // 复用通用的 reset：删一个覆盖项本来就是「把这个路径从覆盖文件里剪掉」。
    api("POST", "/api/settings/reset", { paths: ["llm.providers." + name] }).then(function (result) {
      delete state.probes[name];
      absorb(result);
      status(result.removed.length
        ? __f("set.provider_dropped", { name: name })
        : __("set.provider_not_overridden"),
        result.removed.length ? "ok" : "warn");
    }).catch(function () {});
  }

  function load() {
    if (dirtyPaths().length && !window.confirm(__("settings.confirm_reload"))) return;
    status(__("set.loading"));
    return api("GET", "/api/settings/overview").then(function (payload) {
      if (!state.tab) state.tab = (payload.sections[0] || {}).id || "__env";
      absorb(payload, dirtyPaths());
      status("");
    }).catch(function (err) {
      if (!state.data) $("setBody").textContent = err.message || String(err);
    });
  }

  /* ------------------------------------------------------------------ wire */

  var body = $("setBody");
  // Text fields emit change on blur. Rebuilding the footer between a pointer
  // press and release would swallow the first click on Pending.
  body.addEventListener("input", function (event) {
    if (event.target.matches("input[data-kind]:not([type=checkbox]), textarea[data-kind]")) onFieldChange(event);
  });
  body.addEventListener("change", function (event) {
    if (event.target.matches("input[type=checkbox], select[data-kind]")) onFieldChange(event);
  });
  // 新增表单的输入只记进 state.draft，不触发重绘：边打字边重绘会把光标弹走。
  body.addEventListener("input", function (event) {
    var key = event.target.getAttribute && event.target.getAttribute("data-draft");
    if (key && key !== "type") state.draft[key] = event.target.value;
  });
  body.addEventListener("change", function (event) {
    if (!event.target.getAttribute) return;
    if (event.target.getAttribute("data-draft") !== "type") return;
    // 换类型要换字段（本地后端没有密钥环境变量）和占位提示，只重画这一张表单。
    state.draft.type = event.target.value;
    var box = $("llmAddBox");
    if (box) {
      box.innerHTML = gwHTML(renderAddForm());
      if (window.HelpTips) window.HelpTips.scan(box);
    }
  });

  body.addEventListener("toggle", function (event) {
    if (event.target.classList.contains("set-group")) syncGroups();
  }, true);

  body.addEventListener("click", function (event) {
    var step = event.target.closest("[data-step]");
    if (step) {
      var input = step.parentNode.querySelector("input");
      if (step.dataset.step === "1") input.stepUp();
      else input.stepDown();
      input.dispatchEvent(new Event("input", { bubbles: true }));
      return;
    }
    var keyAction = event.target.closest("[data-save-key], [data-delete-key]");
    if (keyAction) {
      updateCredential(keyAction, keyAction.hasAttribute("data-delete-key"));
      return;
    }
    var test = event.target.closest("[data-test-provider]");
    if (test) {
      probe(test.getAttribute("data-test-provider"), { name: test.getAttribute("data-test-provider") });
      return;
    }
    var drop = event.target.closest("[data-drop-provider]");
    if (drop) {
      dropProvider(drop.getAttribute("data-drop-provider"));
      return;
    }
    if (event.target.id === "llmDraftTest") {
      probe("__draft", draftPayload());
      return;
    }
    if (event.target.id === "llmDraftSave") {
      addProvider();
      return;
    }
    var target = event.target.closest("[data-revert]");
    if (!target) return;
    event.preventDefault();
    revert(target.getAttribute("data-revert"));
  });

  $("setClear").addEventListener("click", function () {
    selectSection(state.tab);
    $("setSearch").focus();
  });
  $("setExpand").addEventListener("click", function () {
    var expand = this.dataset.expand === "true";
    body.querySelectorAll(".set-group").forEach(function (group) { group.open = expand; });
    syncGroups();
  });

  var searchTimer;
  function updateFilter(query, configured) {
    window.clearTimeout(searchTimer);
    state.query = query.trim();
    state.onlyOverridden = configured;
    $("setSearch").value = query;
    $("setOnlyOverridden").checked = configured;
    render(true);
    document.querySelector(".set-main").scrollTop = 0;
  }

  function selectSection(tab) {
    state.tab = tab;
    updateFilter("", false);
  }

  function requestedSection(query) {
    const tab = new URLSearchParams(query).get("tab");
    return ["llm", "organizations", "education", "media"].includes(tab) ? tab : null;
  }

  window.addEventListener("message", function (event) {
    if (event.origin !== location.origin || event.source !== window.parent || event.data?.type !== "gaworld-settings-route") return;
    const tab = requestedSection(event.data.query);
    if (!tab) return;
    if (state.data) selectSection(tab);
    else state.tab = tab;
  });

  $("setRail").addEventListener("click", function (event) {
    var btn = event.target.closest("[data-tab]");
    if (!btn) return;
    event.preventDefault();
    selectSection(btn.dataset.tab);
    $("setRail").querySelector(".is-active").focus({ preventScroll: true });
  });
  $("setSectionSelect").addEventListener("change", function (event) {
    selectSection(event.target.value);
  });

  $("setSide").addEventListener("click", function (event) {
    var jump = event.target.closest("[data-jump]");
    if (jump) {
      var path = jump.dataset.jump;
      var section = state.data.sections.find(function (item) { return item.keys.includes(path.split(".")[0]); });
      if (!section) return;
      selectSection(section.id);
      var control = body.querySelector('[data-path="' + CSS.escape(path) + '"]');
      if (!control) return;
      for (var parent = control.closest("details"); parent; parent = parent.parentNode.closest("details")) {
        parent.open = true;
      }
      control.focus({ preventScroll: true });
      control.closest(".set-field").scrollIntoView({ block: "center" });
      return;
    }
    var undo = event.target.closest("[data-undo]");
    if (undo) {
      clearDraft(undo.dataset.undo);
      render();
      return;
    }
    if (event.target.id === "setResetAll") resetAll();
    if (event.target.id === "setShowOverridden") updateFilter("", true);
  });

  /* 同一时刻只开一张卡。两张浮层都从底栏上方浮起来，同时开着会叠在一起，
     下面那张既看不见也点不着。toggle 不冒泡，所以用捕获阶段。 */
  $("setSide").addEventListener("toggle", function (event) {
    var card = event.target.closest && event.target.closest(".set-card");
    if (!card || !card.open) return;
    $("setSide").querySelectorAll(".set-card").forEach(function (other) {
      if (other !== card) other.open = false;
    });
  }, true);

  function closeCards() {
    $("setSide").querySelectorAll(".set-card[open]").forEach(function (card) { card.open = false; });
  }
  document.addEventListener("click", function (event) {
    if (!event.target.closest(".set-side")) closeCards();
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") closeCards();
    if (event.key === "/" && !event.ctrlKey && !event.metaKey && !event.altKey &&
        !event.target.closest("input, select, textarea, [contenteditable]")) {
      event.preventDefault();
      $("setSearch").focus();
    }
  });
  $("setSearch").addEventListener("input", function () {
    window.clearTimeout(searchTimer);
    searchTimer = window.setTimeout(function () {
      updateFilter($("setSearch").value, $("setOnlyOverridden").checked);
    }, 140);
  });

  $("setOnlyOverridden").addEventListener("change", function (event) {
    updateFilter($("setSearch").value, event.target.checked);
  });

  $("setSave").addEventListener("click", withBusy($("setSave"), save, "settings.saving", "保存中…"));
  $("setReload").addEventListener("click", withBusy($("setReload"), load, "settings.reloading", "读取中…"));
  $("setDiscard").addEventListener("click", withBusy($("setDiscard"), function () {
    state.dirty = {};
    state.invalid = {};
    render();
    status(__("set.discarded"));
  }, "settings.discard", "放弃中…"));

  /* Redraw on a language switch. render() rebuilds the rail, the main column
     and the side panel, and syncFooter() relabels the save button; the 900-odd
     field labels and help texts come from the server with the section payload,
     so they are not this file's to translate. Pending edits live in state.dirty
     and survive the redraw. */
  document.addEventListener("locale-changed", function () {
    if (!state.data) return;
    // 状态栏那句是刚才那次动作的回执，已经写成了旧语言的样子；留着比空着更
    // 误导（读的人会以为刚刚真的做了什么）。清掉，等下一次动作再说。
    status("");
    render();
  });

  load();
})();
