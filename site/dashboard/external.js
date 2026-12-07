
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
/* 外部系统观测台，看住世界本身：货币系统 / 外部环境 / 对外服务 / 公共部门。
 *
 * 三个刻意的设计：
 *
 * - **配置表单是从配置本身长出来的**，不是手写的。economy 一棵子树就有上百个叶子，
 *   手写表单既写不完也会在加旋钮的当天过期。这里按 JSON 形状渲染控件，后端再按
 *   现有配置的类型把补丁强制成形（见 external_systems_api._coerce_like）。
 * - **"改运行时状态"走干预队列，不是直接改 macro_state.json**。那个文件是 run 的
 *   *产物*：仿真在 on_simulation_start 从配置重建宏观状态，从不回读它。直接改它会
 *   看起来生效、实际什么都没发生。
 * - 图表手写 SVG，与 population.js 同因：本目录没有构建步骤，引 CDN 图表库会让
 *   dashboard 失去离线可用性。
 */
(function () {
  "use strict";

  var TABS = ["currency", "environment", "services", "public"];

  var state = {
    tab: "currency",
    data: null,
    health: null,
    dirty: {},    // "economy.macro.initial_inflation_rate" -> value
    invalid: {},  // same key -> true when the textarea holds unparseable JSON
    busy: false,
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

  function money(v) {
    var n = Number(v);
    if (!isFinite(n)) return "—";
    return n.toLocaleString("zh-CN", { maximumFractionDigits: 0 });
  }

  function pct(v, digits) {
    var n = Number(v);
    if (!isFinite(n)) return "—";
    return (n * 100).toFixed(digits == null ? 2 : digits) + "%";
  }

  function fixed(v, digits) {
    var n = Number(v);
    return isFinite(n) ? n.toFixed(digits == null ? 3 : digits) : "—";
  }

  /* Enum display names come from the locale at call time. The machine key is
     the identity; an unknown one is shown raw rather than replaced by a
     missing-key name, since the simulator may emit a phase or event type this
     page has not been taught yet. */
  var PHASES = ["expansion", "peak", "contraction", "trough"];
  var EVENT_TYPES = ["natural", "economic", "political", "technology"];
  var HEALTH_STATES = ["ok", "down", "error", "disabled"];

  function enumLabel(known, prefix, key) {
    return known.indexOf(key) >= 0 ? __(prefix + key) : (key || "");
  }

  function phaseLabel(key) { return enumLabel(PHASES, "ext.label.", key); }
  function phaseShort(key) { return enumLabel(PHASES, "ext.phase.", key); }
  function typeLabel(key) { return enumLabel(EVENT_TYPES, "ext.evt.", key); }
  function healthLabel(key) { return enumLabel(HEALTH_STATES, "ext.health.", key); }

  /* Field labels come from the server (`overview().labels`), which resolves them
     through gaworld.settings.config_docs — the same bilingual table the 配置
     panel uses. This file used to carry its own 195-entry copy, 182 of them
     byte-identical to that table: a second source of truth that would also
     silently miss any knob added after it was written.
     These few keys mean something narrower here than they do in 配置
     ("routing" is payment routing, not task routing), so they still override. */
  var LABEL_OVERRIDES = [
    "expansion", "peak", "contraction", "trough", "routing", "mode",
    "description", "policy_events", "news", "local_agent_ids",
    "peer_agent_ids", "llm", "default",
  ];

  /* `path` lets a full-path label win (`public_sector.schedule` is a list of
     elections, `llm.routing.tasks.schedule` a model task), and names a
     government's subtree by the government's own name rather than its key. */
  function label(key, path) {
    if (LABEL_OVERRIDES.indexOf(key) >= 0) return __("ext.label." + key);
    var government = /^public_sector\.governments\.([^.]+)$/.exec(path || "");
    if (government) {
      var gov = findGovernment(government[1]);
      if (gov) return gov.name + " · " + gov.id;
    }
    var labels = (state.data && state.data.labels) || {};
    var entry = (path && labels[path]) || labels[key] || null;
    if (!entry) return key;
    var english = typeof getLocale === "function" && getLocale() === "en";
    return (english && entry.en) || entry.zh || key;
  }

  /* ------------------------------------------------------------------- help */

  /* 说明文字的写法约定：说**改了会怎样**，不要复述标题。
   * "通胀率：通货膨胀的比率" 等于没说；"物价每年涨多少，只作用在支出侧、工资不跟涨"
   * 才是用户真正需要知道的那句。
   *
   * 查表先试完整路径、再退回末段键名：`unemployment_rate` 在社保里是缴费比例、
   * 在宏观里是失业率，`routing` 在 economy 里是支付路由、在 llm 里是模型路由——
   * 只按末段查会把两件事说成一件。 */
  /* Help texts live in the locale files; this is the set of keys that have one.
     The table used to hold the Chinese prose directly — 160 entries evaluated
     at load time, which froze whatever language was current then, before the
     locale JSON had even arrived.

     Lookup is full-path-first, then last segment: `unemployment_rate` is a
     contribution rate under social insurance and the unemployment level under
     macro; `routing` is payment routing under economy and model routing under
     llm. Resolving only by last segment would tell two different stories as
     one. */
  var HELP_KEYS = [
    "aggressive", "annual_interest_rate", "asset_returns", "auto_save_enabled", "base_cap",
    "base_floor", "base_url", "block.conservation", "block.ledger", "block.queue",
    "block.sectors", "block.wealth", "bootstrap", "brackets", "budget_template",
    "cfg.card", "checking_buffer_months", "conservative", "contraction", "credit",
    "credit_limit_months", "currency", "cycle_phase_duration_days", "daily_chance",
    "daily_market_volatility", "daily_policy_chance", "daily_tech_chance",
    "daily_utilities_cost", "daily_variance", "daily_weather_chance", "default",
    "default_special_deduction", "description", "distributed", "economic", "economy",
    "economy.macro.enabled", "economy.routing",
    "economy.social_insurance.unemployment_rate", "enabled", "engel_curve",
    "env.day_count", "env.latest_day", "env.sev_bar", "env.severity", "env.tags",
    "env.ticks", "env.type", "environment", "environment_server", "expansion",
    "expense_mult", "expense_ranges", "external_environment",
    "external_environment_service", "external_rag", "extreme_chance", "extreme_events",
    "fallback_to_empty", "friend_loans", "generator", "hardship_liquidity_months",
    "history_days", "host", "housing_fund_employer_rate", "housing_fund_rate",
    "income_elasticity", "income_mult", "income_volatility", "industry_conditions",
    "info_seek", "inheritance_base_probability", "inheritance_enabled",
    "inheritance_hukou_bonus", "initial_bank_balance", "initial_firms_balance",
    "initial_government_balance", "initial_inflation_rate", "initial_unemployment_rate",
    "intraday", "investment", "iv.day", "iv.form", "iv.inflation", "iv.note", "iv.phase",
    "iv.sector", "iv.unemployment", "landlord_keywords", "landlord_share",
    "layoff_base_prob", "layoff_risk", "lender_buffer_months", "llm", "llm.routing",
    "macro", "macro_event_chance", "macro_events", "market_correlation",
    "market_news_threshold_pct", "max_events_per_tick", "max_outstanding_months",
    "max_reads_per_day", "medical_cost_range", "medical_emergency_prob", "medical_rate",
    "merchant_labor_share", "min_hourly_income", "min_spend_factor", "mode", "moderate",
    "monthly_exemption", "natural", "news", "output_dir", "peak", "pension_rate",
    "phase_effects", "phases", "policy_events", "political", "port", "portfolio_profiles",
    "raise_base_prob", "raise_chance", "relay", "runtime_absorb", "sectors", "seed",
    "send_probability", "server", "shocks", "social_insurance", "spending", "svc.llm",
    "svc.news", "svc.probe", "svc.status", "tab.currency", "tab.environment",
    "tab.services", "tasks", "tax", "technology", "tile.drift", "tile.gini",
    "tile.indebted", "tile.inflation", "tile.money_total", "tile.phase",
    "tile.price_index", "tile.unemployment", "timeout", "top_k",
    "traffic.congested_ticks", "traffic.peak", "traffic.peak_flow", "trough",
    "use_cache_first", "weather_states", "willingness_factor", "year_end_bonus_enabled",
    "year_end_bonus_months",
    // 公共部门
    "basic_income_daily", "income_tax_exemption", "income_tax_rate_scale", "medical_reimbursement",
    "min_hourly_wage", "pension_daily", "pub.balance", "pub.brief", "pub.broadcast",
    "pub.compare", "pub.decree", "pub.fiscal", "pub.effective", "pub.books", "pub.opinion",
    "pub.elections",
    "pub.new", "pub.pick", "pub.switch", "public_sector", "public_sector.announce",
    "public_sector.enabled", "public_sector.government", "public_sector.governments",
    "public_sector.schedule", "social_insurance_rate_scale", "tab.public",
    "unemployment_benefit_daily",
  ];

  function helpText(key) {
    return key && HELP_KEYS.indexOf(key) >= 0 ? __("ext.help." + key) : "";
  }

  /** The "?" dot for a hover explanation. Nothing is added when there is none. */
  function tip(key, fallbackKey) {
    var text = helpText(key) || helpText(fallbackKey);
    return text ? ' <span class="help-tip" data-help="' + esc(text) + '"></span>' : "";
  }

  /* -------------------------------------------------------------------- api */

  /** 任何失败都要看得见，并且一定把 busy 清掉：卡住的 busy 看起来就是"按钮没反应"。 */
  function api(method, path, body) {
    return fetch(path, {
      method: method,
      headers: { "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    })
      .then(function (res) {
        return res
          .json()
          .catch(function () {
            return { error: __f("ext.not_json", { status: res.status }) };
          })
          .then(function (payload) {
            if (!res.ok && !payload.error) payload.error = "HTTP " + res.status;
            return payload;
          });
      })
      .catch(function (err) {
        return { error: String((err && err.message) || err) };
      });
  }

  function status(text, kind) {
    var el = $("extStatus");
    if (!el) return;
    el.textContent = text || "";
    el.className = "ext-status" + (kind ? " " + kind : "");
  }

  /* ----------------------------------------------------------------- charts */

  /** 多序列折线图，共用 y 轴。points 为等间距数值数组。 */
  function lineChart(series, opts) {
    opts = opts || {};
    var width = opts.width || 640;
    var height = opts.height || 132;
    var pad = 26;
    var lengths = series.map(function (s) { return s.points.length; });
    var count = Math.max.apply(null, lengths.concat([0]));
    if (count < 2) return '<p class="ext-hint">' + esc(__("ext.too_few_points")) + "</p>";

    var all = [];
    series.forEach(function (s) { all = all.concat(s.points.filter(isFinite)); });
    var lo = Math.min.apply(null, all);
    var hi = Math.max.apply(null, all);
    if (lo === hi) { lo -= 1; hi += 1; }

    function x(i) { return pad + (i * (width - pad * 2)) / (count - 1); }
    function y(v) { return height - pad - ((v - lo) / (hi - lo)) * (height - pad * 2); }

    var paths = series.map(function (s) {
      var d = s.points.map(function (v, i) {
        return (i ? "L" : "M") + x(i).toFixed(1) + " " + y(v).toFixed(1);
      }).join(" ");
      return '<path d="' + d + '" fill="none" stroke="' + s.color + '" stroke-width="1.8" />';
    }).join("");

    var legend = series.map(function (s) {
      return '<span><i style="background:' + s.color + '"></i>' + esc(s.label) + "</span>";
    }).join("");

    return (
      '<svg class="ext-chart" viewBox="0 0 ' + width + " " + height + '" preserveAspectRatio="none" role="img">' +
      '<line x1="' + pad + '" y1="' + (height - pad) + '" x2="' + (width - pad) + '" y2="' + (height - pad) +
      '" stroke="#dde6de" />' +
      paths +
      '<text x="' + pad + '" y="14" font-size="10" fill="#66746c">' + esc(opts.hiLabel || String(Math.round(hi))) + "</text>" +
      '<text x="' + pad + '" y="' + (height - 6) + '" font-size="10" fill="#66746c">' +
      esc(opts.loLabel || String(Math.round(lo))) + "</text>" +
      "</svg>" +
      '<div class="ext-chart-legend">' + legend + "</div>"
    );
  }

  function tiles(items) {
    return '<div class="ext-tiles">' + items.map(function (t) {
      return '<div class="ext-tile' + (t.warn ? " is-warn" : "") + '"><b>' + esc(t.value) +
        "</b><span>" + esc(t.label) + (t.help ? tip(t.help) : "") + "</span></div>";
    }).join("") + "</div>";
  }

  /* --------------------------------------------------------- config editor */

  function pathKey(prefix, key) {
    return prefix ? prefix + "." + key : String(key);
  }

  function currentValue(path, fallback) {
    return Object.prototype.hasOwnProperty.call(state.dirty, path) ? state.dirty[path] : fallback;
  }

  function fieldClass(path) {
    return "ext-field" +
      (Object.prototype.hasOwnProperty.call(state.dirty, path) ? " is-dirty" : "") +
      (state.invalid[path] ? " is-bad" : "");
  }

  /** 按 JSON 形状渲染控件。数组和无法判型的值退化为 JSON 文本框。
   *  每个节点带一个 hover 说明（`HELP` 里查得到的话），说的是"改了会怎样"。 */
  function renderNode(key, value, path, depth) {
    var hint = tip(path, key);

    if (value && typeof value === "object" && !Array.isArray(value)) {
      var body = Object.keys(value).map(function (childKey) {
        return renderNode(childKey, value[childKey], pathKey(path, childKey), depth + 1);
      }).join("");
      return '<details class="ext-group"' + (depth === 0 ? " open" : "") + ">" +
        "<summary>" + esc(label(key, path)) + hint + "</summary>" +
        '<div class="ext-group-body">' + body + "</div></details>";
    }

    if (typeof value === "boolean") {
      var on = currentValue(path, value);
      return '<label class="' + fieldClass(path) + ' inline">' +
        '<input type="checkbox" data-path="' + esc(path) + '" data-kind="bool"' + (on ? " checked" : "") + " />" +
        "<span>" + esc(label(key, path)) + hint + "</span></label>";
    }

    if (typeof value === "number") {
      return '<label class="' + fieldClass(path) + '"><span>' + esc(label(key, path)) + hint + "</span>" +
        '<input type="number" step="any" data-path="' + esc(path) + '" data-kind="number" value="' +
        esc(currentValue(path, value)) + '" /></label>';
    }

    if (typeof value === "string") {
      return '<label class="' + fieldClass(path) + '"><span>' + esc(label(key, path)) + hint + "</span>" +
        '<input type="text" data-path="' + esc(path) + '" data-kind="text" value="' +
        esc(currentValue(path, value)) + '" /></label>';
    }

    // 数组 / null：JSON 文本框。结构化控件在这里得不偿失，而 JSON 是可校验的。
    var raw = currentValue(path, value);
    var text = typeof raw === "string" && state.invalid[path] ? raw : JSON.stringify(raw);
    return '<label class="' + fieldClass(path) + '"><span>' + esc(label(key, path)) + hint +
      (state.invalid[path] ? ' <b class="ext-warn">' + esc(__("ext.json_invalid")) + "</b>" : "") + "</span>" +
      '<textarea data-path="' + esc(path) + '" data-kind="json">' + esc(text) + "</textarea></label>";
  }

  function renderConfigEditor(config) {
    var keys = Object.keys(config || {});
    if (!keys.length) return '<p class="ext-hint">' + esc(__("ext.no_editable")) + "</p>";
    return keys.map(function (key) {
      return renderNode(key, config[key], key, 0);
    }).join("");
  }

  function dirtyCount() {
    return Object.keys(state.dirty).length;
  }

  /** 把扁平的 dirty 路径还原成嵌套补丁。 */
  function buildPatch() {
    var patch = {};
    Object.keys(state.dirty).forEach(function (path) {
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

  /* -------------------------------------------------------- observe: money */

  function renderCurrencyObserve(data) {
    var rt = data.runtime;
    var macro = rt.macro || {};
    var cons = rt.conservation || {};
    var latest = cons.latest;
    var wealth = rt.wealth || {};
    var sectors = rt.sectors || {};

    var head = tiles([
      { label: __("ext.tile_phase"), value: phaseShort(macro.phase) || "—", help: "tile.phase" },
      { label: __("ext.tile_inflation"), value: pct(macro.inflation_rate), help: "tile.inflation" },
      { label: __("ext.tile_unemployment"), value: pct(macro.unemployment_rate), help: "tile.unemployment" },
      { label: __("ext.tile_price_index"), value: fixed(macro.cumulative_inflation, 4), help: "tile.price_index" },
      {
        label: __("ext.tile_money_total"),
        value: money(latest ? latest.system_total : rt.money_stock.final_system_total),
        help: "tile.money_total",
      },
      {
        label: __("ext.tile_drift"),
        value: cons.max_abs_drift == null ? "—" : money(cons.max_abs_drift),
        warn: cons.ok === false,
        help: "tile.drift",
      },
      { label: __("ext.tile_gini"), value: wealth.gini == null ? "—" : fixed(wealth.gini, 4), help: "tile.gini" },
      {
        label: __("ext.tile_indebted"),
        value: (wealth.indebted_agents || 0) + " / " + (wealth.agents || 0),
        help: "tile.indebted",
      },
    ]);

    var sectorRows = ["firms", "government", "bank"].map(function (name) {
      var cn = __("ext.pool_" + name);
      return "<tr><td>" + cn + " <code>" + name + "</code></td><td class=\"num\">" +
        money(sectors[name]) + "</td></tr>";
    }).join("");

    var injected = Number(rt.money_stock.intervention_injected_total || 0);
    var conservationNote = cons.ok === false
      ? '<p class="ext-hint ext-warn">' + esc(__("ext.cons_drift")) + "</p>"
      : cons.ok === true
        ? '<p class="ext-hint ext-ok">' + esc(__("ext.cons_ok")) + "</p>"
        : '<p class="ext-hint">' + esc(__("ext.cons_none")) + "</p>";

    var ledger = rt.ledger || [];
    var ledgerChart = lineChart(
      [
        { label: __("ext.series_income"), color: "#0e7a58", points: ledger.map(function (d) { return d.income; }) },
        { label: __("ext.series_expense"), color: "#c04545", points: ledger.map(function (d) { return d.expense; }) },
      ],
      { hiLabel: __("ext.axis_high"), loLabel: __("ext.axis_low") }
    );

    var totalChart = lineChart(
      [{ label: __("ext.tile_money_total"), color: "#3c5a68", points: (cons.rows || []).map(function (r) { return r.system_total; }) }],
      { hiLabel: __("ext.axis_high"), loLabel: __("ext.axis_low") }
    );

    var iv = rt.interventions || { pending: [], applied: [] };
    var pendingList = iv.pending.length
      ? '<ul class="ext-queue">' + iv.pending.map(function (item) {
        return "<li><b>" + esc(item.id) + "</b> · " +
          (item.day == null ? esc(__("ext.iv_next_day")) : esc(__f("ext.iv_on_day", { day: item.day }))) +
          (item.note ? " · " + esc(item.note) : "") +
          "<br/><code>" + esc(JSON.stringify({ macro: item.macro, sector_delta: item.sector_delta })) + "</code></li>";
      }).join("") + "</ul>"
      : '<p class="ext-hint">' + esc(__("ext.iv_none_pending")) + "</p>";

    var appliedList = (iv.applied || []).length
      ? '<ul class="ext-queue">' + iv.applied.slice().reverse().map(function (item) {
        return "<li><b>" + esc(__f("ext.iv_applied_day", { day: item.applied_day })) + "</b> · " + esc(item.id) +
          (item.note ? " · " + esc(item.note) : "") +
          "<br/><code>" + esc(JSON.stringify({
            macro: item.applied_macro, sector_delta: item.applied_sector_delta,
          })) + "</code></li>";
      }).join("") + "</ul>"
      : '<p class="ext-hint">' + esc(__("ext.iv_none_applied")) + "</p>";

    return (
      '<div class="ext-card"><h2>' + esc(__("ext.currency_title")) + "</h2>" +
      '<p class="ext-lede">' + __f("ext.currency_lede", { path: esc(rt.output_dir) }) + "</p>" +
      head +
      "<h3>" + esc(__("ext.sector_balances")) + tip("block.sectors") + "</h3>" +
      '<table class="ext-table"><thead><tr><th>' + esc(__("ext.col_sector")) +
        '</th><th class="num">' + esc(__("ext.col_balance")) + "</th></tr></thead><tbody>" +
      sectorRows +
      (injected ? "<tr><td>" + esc(__("ext.injected_total")) + tip("iv.sector") +
        '</td><td class="num">' + money(injected) + "</td></tr>" : "") +
      "</tbody></table>" +
      "<h3>" + esc(__("ext.conservation")) + tip("block.conservation") + "</h3>" + conservationNote + totalChart +
      "<h3>" + esc(__("ext.daily_ledger")) + tip("block.ledger") + "</h3>" + ledgerChart +
      "</div>" +

      '<div class="ext-card"><h2>' + esc(__("ext.wealth_title")) + tip("block.wealth") + "</h2>" +
      '<p class="ext-lede">' + esc(__("ext.wealth_lede")) + "</p>" +
      '<table class="ext-table"><tbody>' +
      [[__("ext.w_residents"), wealth.agents || 0],
       [__("ext.w_total"), money(wealth.total_balance)],
       [__("ext.w_mean"), money(wealth.mean_balance)],
       [__("ext.w_median"), money(wealth.median_balance), __("ext.w_median_help")],
       [__("ext.w_minmax"), money(wealth.min_balance) + " / " + money(wealth.max_balance)],
       [__("ext.w_fund"), money(wealth.total_housing_fund), __("ext.w_fund_help")],
       [__("ext.w_debt"), money(wealth.total_debt)],
       [__("ext.w_gini"), wealth.gini == null ? __("ext.w_gini_na") : fixed(wealth.gini, 4), helpText("tile.gini")]]
        .map(function (row) {
          var hint = row[2] ? ' <span class="help-tip" data-help="' + esc(row[2]) + '"></span>' : "";
          return "<tr><td>" + esc(row[0]) + hint + '</td><td class="num">' + esc(row[1]) + "</td></tr>";
        }).join("") +
      "</tbody></table></div>" +

      '<div class="ext-card"><h2>' + esc(__("ext.queue_title")) + tip("block.queue") + "</h2>" +
      '<p class="ext-lede">' + __f("ext.queue_lede", { path: esc(iv.path) }) + "</p>" +
      "<h3>" + esc(__("ext.queue_pending")) + "</h3>" + pendingList +
      "<h3>" + esc(__("ext.queue_applied")) + "</h3>" + appliedList +
      "</div>"
    );
  }

  function renderCurrencyEdit(data) {
    var macro = (data.runtime && data.runtime.macro) || {};
    var phases = ["", "expansion", "peak", "contraction", "trough"];
    var options = phases.map(function (p) {
      return '<option value="' + esc(p) + '">' + (p ? esc(phaseLabel(p)) : esc(__("ext.no_change"))) + "</option>";
    }).join("");

    return (
      '<div class="ext-edit-card"><h3>' + esc(__("ext.iv_form_title")) + tip("iv.form") + "</h3>" +
      '<p class="ext-note">' + __("ext.iv_form_lede") + "</p>" +
      '<label class="ext-field"><span>' +
      esc(__f("ext.iv_phase_current", { phase: phaseLabel(macro.phase) || "—" })) +
      tip("iv.phase") + "</span>" +
      '<select id="ivPhase">' + options + "</select></label>" +
      '<div class="ext-row">' +
      '<label class="ext-field"><span>' +
      esc(__f("ext.iv_inflation_current", { value: pct(macro.inflation_rate) })) +
      tip("iv.inflation") + "</span>" +
      '<input type="number" step="any" id="ivInflation" placeholder="0.08" /></label>' +
      '<label class="ext-field"><span>' +
      esc(__f("ext.iv_unemployment_current", { value: pct(macro.unemployment_rate) })) +
      tip("iv.unemployment") + "</span>" +
      '<input type="number" step="any" id="ivUnemployment" placeholder="0.09" /></label>' +
      "</div>" +
      '<div class="ext-row">' +
      '<label class="ext-field"><span>' + esc(__("ext.iv_firms")) + tip("iv.sector") +
        '</span><input type="number" step="any" id="ivFirms" /></label>' +
      '<label class="ext-field"><span>' + esc(__("ext.iv_government")) + tip("iv.sector") +
        '</span><input type="number" step="any" id="ivGovernment" /></label>' +
      '<label class="ext-field"><span>' + esc(__("ext.iv_bank")) + tip("iv.sector") +
        '</span><input type="number" step="any" id="ivBank" /></label>' +
      "</div>" +
      '<div class="ext-row">' +
      '<label class="ext-field"><span>' + esc(__("ext.iv_day")) + tip("iv.day") +
        '</span><input type="number" step="1" id="ivDay" /></label>' +
      '<label class="ext-field"><span>' + esc(__("ext.iv_note")) + tip("iv.note") +
        '</span><input type="text" id="ivNote" placeholder="' + esc(__("ext.iv_note_ph")) + '" /></label>' +
      "</div>" +
      '<div class="ext-edit-actions">' +
      '<button class="button" id="ivSubmit">' + esc(__("ext.iv_submit")) + "</button>" +
      '<button class="button subtle" id="ivClear">' + esc(__("ext.iv_clear")) + "</button>" +
      "</div></div>" +
      renderConfigCard("currency", data.config, __("ext.cfg_currency_hint"))
    );
  }

  /* --------------------------------------------------- observe: environment */

  function renderTrafficCard(traffic) {
    if (!traffic || !traffic.available) {
      return '<div class="ext-card"><h2>' + esc(__("ext.traffic_title")) + "</h2>" +
        '<p class="ext-hint">' + __("ext.traffic_off") + "</p></div>";
    }
    // "Never congested" is the reading that matters on a small population:
    // it means every trip ran at free flow, not that the model is quiet.
    var quiet = !traffic.ever_congested;
    var rows = (traffic.ticks || []).slice().reverse().slice(0, 12).map(function (tick) {
      var busiest = (tick.busiest || []).map(function (item) {
        return '<span class="ext-badge">' + esc(String(item.edge).replace("||", " ↔ ")) +
          " ×" + esc(fixed(item.factor, 2)) + "</span>";
      }).join("");
      return '<div class="ext-event"><div class="ext-event-head">' +
        "<b>" + esc(__f("ext.env_day", { day: tick._day })) + " " + esc(tick._time || "") + "</b>" +
        '<span class="ext-badge">' + esc(__f("ext.traffic_edges", {
          congested: tick.edges_congested, loaded: tick.edges_loaded,
        })) + "</span>" +
        '<span class="ext-badge">' + esc(__f("ext.traffic_flow", { pcu: tick.flow_pcu })) + "</span>" +
        busiest + "</div></div>";
    }).join("");

    return (
      '<div class="ext-card"><h2>' + esc(__("ext.traffic_title")) + "</h2>" +
      '<p class="ext-lede">' + __f("ext.traffic_lede", { path: esc(traffic.records_path) }) + "。</p>" +
      tiles([
        { label: __("ext.traffic_peak"), value: fixed(traffic.peak_congestion, 2) + "×",
          help: "traffic.peak", warn: quiet },
        { label: __("ext.traffic_congested_ticks"),
          value: traffic.congested_ticks + " / " + traffic.tick_count,
          help: "traffic.congested_ticks", warn: quiet },
        { label: __("ext.traffic_peak_flow"), value: fixed(traffic.peak_flow_pcu, 1),
          help: "traffic.peak_flow" },
      ]) +
      (quiet ? '<p class="ext-hint">' + __("ext.traffic_never") + "</p>" : rows) +
      "</div>"
    );
  }

  function renderEnvironmentObserve(data) {
    var rt = data.runtime;
    if (!rt.available) {
      return '<div class="ext-card"><h2>' + esc(__("ext.env_title")) + "</h2>" +
        '<p class="ext-hint">' + __("ext.env_empty") + "</p></div>" +
        renderTrafficCard(data.traffic);
    }

    var counts = rt.event_type_counts || {};
    var countTiles = Object.keys(counts).map(function (key) {
      return { label: __f("ext.evt_count_label", { type: typeLabel(key) }), value: counts[key], help: "env.type" };
    });

    var days = (rt.days || []).slice().reverse().map(function (day) {
      var events = (day.events || []).map(function (ev) {
        var sev = Number(ev.severity) || 0;
        return '<div class="ext-event"><div class="ext-event-head">' +
          '<span class="ext-badge t-' + esc(ev.type) + '" data-help="' + esc(helpText("env.type")) + '">' +
          esc(typeLabel(ev.type)) + "</span>" +
          "<b>" + esc(ev.name) + "</b>" +
          '<span class="ext-sev' + (sev >= 0.6 ? " high" : "") +
          '" data-help="' + esc(__f("ext.severity_prefix", { value: sev }) + helpText("env.sev_bar")) +
          '"><i style="width:' + Math.round(Math.min(1, sev) * 100) + '%"></i></span>' +
          (ev.impact_tags || []).map(function (tag) {
            return '<span class="ext-badge" data-help="' + esc(helpText("env.tags")) + '">' + esc(tag) + "</span>";
          }).join("") +
          "</div><p>" + esc(ev.description) + "</p></div>";
      }).join("");
      return '<div class="ext-day"><div class="ext-day-head"><b>' +
        esc(__f("ext.env_day", { day: day.day })) + "</b>" +
        "<span>" + esc(day.date || "") + "</span></div>" +
        '<p class="ext-day-summary">' + esc(day.summary || "") + "</p>" + events + "</div>";
    }).join("");

    return (
      '<div class="ext-card"><h2>' + esc(__("ext.env_overview_title")) + "</h2>" +
      '<p class="ext-lede">' + __f("ext.env_overview_lede", { path: esc(rt.timeline_path) }) + "。</p>" +
      tiles([
        {
          label: __("ext.env_latest_day"),
          value: rt.latest_day == null ? "—" : __f("ext.env_day", { day: rt.latest_day }),
          help: "env.latest_day",
        },
        { label: __("ext.env_day_count"), value: rt.day_count, help: "env.day_count" },
        { label: __("ext.env_ticks"), value: rt.tick_records, help: "env.ticks" },
        {
          label: __("ext.env_severity"),
          value: rt.mean_severity == null ? "—" : fixed(rt.mean_severity, 3),
          help: "env.severity",
        },
      ].concat(countTiles)) +
      "</div>" +
      '<div class="ext-card"><h2>' +
      esc(__f("ext.env_recent_title", { days: (rt.days || []).length })) + "</h2>" +
      (days || '<p class="ext-hint">' + esc(__("ext.env_no_events")) + "</p>") + "</div>" +
      renderTrafficCard(data.traffic)
    );
  }

  function renderEnvironmentEdit(data) {
    return renderConfigCard("environment", data.config, __("ext.cfg_env_hint"));
  }

  /* ------------------------------------------------------ observe: services */

  function renderServicesObserve(data) {
    var rt = data.runtime;
    var probed = {};
    ((state.health && state.health.targets) || []).forEach(function (t) { probed[t.id] = t; });

    var rows = (rt.targets || []).map(function (target) {
      var result = probed[target.id];
      var cls = result ? result.status : (target.enabled ? "" : "disabled");
      var text;
      if (!result) {
        text = __(target.enabled ? "ext.svc_unprobed" : "ext.svc_disabled");
      } else {
        // `latency_ms` is absent for a target that was never dialled, so it is
        // appended only when a probe actually happened.
        text = healthLabel(result.status) +
          "（" + (result.detail || "") +
          (result.latency_ms == null ? "" : "，" + result.latency_ms + "ms") + "）";
      }
      return "<tr><td>" + esc(target.label) + "</td>" +
        "<td><code>" + esc(target.url || "—") + "</code></td>" +
        '<td data-help="' + esc(helpText("svc.status")) + '"><span class="ext-dot ' + esc(cls) + '"></span>' +
        esc(text) + "</td></tr>";
    }).join("");

    var tasks = (rt.llm_routing && rt.llm_routing.tasks) || {};
    var taskRows = Object.keys(tasks).map(function (key) {
      return "<tr><td>" + esc(key) + "</td><td>" + esc(tasks[key]) + "</td></tr>";
    }).join("") || '<tr><td colspan="2">' + esc(__("ext.svc_all_default")) + "</td></tr>";

    return (
      '<div class="ext-card"><h2>' + esc(__("ext.svc_title")) + tip("svc.probe") + "</h2>" +
      '<p class="ext-lede">' + esc(__("ext.svc_lede")) + "</p>" +
      '<table class="ext-table"><thead><tr><th>' + esc(__("ext.svc_col_service")) +
        "</th><th>" + esc(__("ext.svc_col_url")) + "</th><th>" + esc(__("ext.svc_col_status")) +
        tip("svc.status") + "</th></tr></thead><tbody>" +
      (rows || '<tr><td colspan="3">' + esc(__("ext.svc_none")) + "</td></tr>") + "</tbody></table>" +
      '<div class="ext-edit-actions"><button class="button subtle" id="svcProbe">' +
        esc(__("ext.svc_probe_btn")) + "</button>" +
      '<span class="ext-note">' + esc(state.health
        ? __("ext.svc_last_probe") + state.health.checked_at
        : __("ext.svc_never")) + "</span></div>" +
      "</div>" +

      '<div class="ext-card"><h2>' + esc(__("ext.llm_title")) + tip("svc.llm") + "</h2>" +
      '<p class="ext-lede">' + esc(__("ext.llm_lede")) + "</p>" +
      tiles([
        { label: __("ext.llm_available"), value: (rt.llm_providers || []).length },
        { label: __("ext.llm_default"), value: (rt.llm_routing && rt.llm_routing["default"]) || "—", help: "default" },
      ]) +
      "<h3>" + esc(__("ext.llm_list")) + '</h3><p class="ext-hint">' +
        esc((rt.llm_providers || []).join(" · ") || __("ext.llm_none")) + "</p>" +
      "<h3>" + esc(__("ext.llm_per_task")) + "</h3>" +
      '<table class="ext-table"><thead><tr><th>' + esc(__("ext.llm_col_task")) +
        "</th><th>" + esc(__("ext.llm_col_model")) + "</th></tr></thead><tbody>" +
        taskRows + "</tbody></table>" +
      "</div>" +

      '<div class="ext-card"><h2>' + esc(__("ext.src_title")) + tip("svc.news") + "</h2>" +
      tiles([
        { label: __("ext.src_cached"), value: (rt.news_cache && rt.news_cache.entries) || 0, help: "svc.news" },
        {
          label: __("ext.src_cache_file"),
          value: __((rt.news_cache && rt.news_cache.exists) ? "ext.exists" : "ext.missing"),
        },
      ]) +
      '<p class="ext-hint">' + esc(__("ext.src_cache_path")) + "<code>" +
        esc((rt.news_cache && rt.news_cache.path) || "—") + "</code></p></div>"
    );
  }

  function renderServicesEdit(data) {
    return renderConfigCard("services", data.config, __("ext.cfg_svc_hint"));
  }

  /* --------------------------------------------------- observe: public sector */

  /* The levers a government pulls come from the server (see leverSpec below):
     one catalogue, in the simulator and in the browser. */
  function leverList() {
    return publicRuntime().levers || [];
  }

  var CHANGE_SOURCES = ["config", "schedule", "intervention"];

  function publicRuntime() {
    return (state.data && state.data.public && state.data.public.runtime) || {};
  }

  function findGovernment(id) {
    var list = publicRuntime().governments || [];
    for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i];
    return null;
  }

  function governmentName(id) {
    var gov = findGovernment(id);
    return gov ? gov.name : String(id || "—");
  }

  /** A policy value as a resident would read it; null means "the economy decides". */
  function leverValue(key, value) {
    if (value == null) return __("ext.pub_inherit");
    if (/_scale$/.test(key)) return pct(value, 0);
    if (key === "medical_reimbursement") {
      return Array.isArray(value) && value.length === 2 ? pct(value[0], 0) + "–" + pct(value[1], 0) : String(value);
    }
    if (/_daily$/.test(key) && !(Number(value) > 0)) return __("ext.pub_not_paid");
    var n = Number(value);
    return isFinite(n) ? String(n) : String(value);
  }

  function governmentOptions(selected) {
    return (publicRuntime().governments || []).map(function (gov) {
      return '<option value="' + esc(gov.id) + '"' + (gov.id === selected ? " selected" : "") + ">" +
        esc(gov.name) + " (" + esc(gov.id) + ")</option>";
    }).join("");
  }

  /* The levers come from the server's catalogue (gaworld/public_sector/policy.py):
     the browser must not keep a second list of them, or the form and the
     simulator would disagree about what a policy is. */
  function leverSpec(key) {
    var list = leverList();
    for (var i = 0; i < list.length; i++) if (list[i].key === key) return list[i];
    return null;
  }

  function leverOptions() {
    return leverList().map(function (lever) {
      return '<option value="' + esc(lever.key) + '" data-kind="' + esc(lever.kind) + '">' +
        esc(lever.label) + (lever.unit ? "（" + esc(lever.unit) + "）" : "") + "</option>";
    }).join("");
  }

  /** What the government in office runs for this lever right now. */
  function leverCurrent(key) {
    var gov = findGovernment(publicRuntime().government);
    if (!gov) return null;
    var policies = gov.policies || {};
    return Object.prototype.hasOwnProperty.call(policies, key) ? policies[key] : null;
  }

  function liveNoteKey(live) {
    if (live.can_switch) return "ext.pub_live_on";
    return live.running ? "ext.pub_live_off" : "ext.pub_no_run";
  }

  function renderFiscal(rt) {
    var daily = rt.daily || [];
    if (!daily.length) {
      return '<p class="ext-hint">' + __f("ext.pub_no_records", { path: esc(rt.records_path) }) + "</p>";
    }
    var totals = rt.transfer_totals || {};
    var grand = Object.keys(totals).reduce(function (sum, key) { return sum + Number(totals[key] || 0); }, 0);
    var balance = rt.latest_balance;
    var transferKeys = leverList().filter(function (lever) { return lever.transfer; })
      .map(function (lever) { return lever.key; });
    return tiles([
      { label: __("ext.pub_days"), value: daily.length },
      { label: __("ext.pub_transfers_total"), value: money(grand) },
      { label: __("ext.pub_balance"), value: money(balance), warn: Number(balance) < 0, help: "pub.balance" },
    ].concat(transferKeys.map(function (key) {
      return { label: label(key), value: money(totals[key] || 0) };
    }))) +
      lineChart([{
        label: __("ext.pub_balance_series"), color: "#3c5a68",
        points: daily.map(function (d) { return Number(d.government_balance); }),
      }], { hiLabel: __("ext.axis_high"), loLabel: __("ext.axis_low") }) +
      lineChart([{
        label: __("ext.pub_transfers_series"), color: "#0e7a58",
        points: daily.map(function (d) { return Number(d.transfers_total); }),
      }], { hiLabel: __("ext.axis_high"), loLabel: __("ext.axis_low") });
  }

  /* What the government announced against what the residents actually bear:
     the gap is the ministries' execution, and it is the point of the panel. */
  function renderEffective(rt) {
    var effective = rt.effective_policies || {};
    var gov = findGovernment(rt.government) || { policies: {} };
    var rows = leverList().filter(function (lever) {
      var value = effective[lever.key];
      return value !== undefined && value !== null;
    }).map(function (lever) {
      var announced = (gov.policies || {})[lever.key];
      var actual = effective[lever.key];
      var gap = 0;
      if (typeof announced === "number" && typeof actual === "number") {
        gap = Math.abs(announced - actual);
      } else if (Array.isArray(announced) && Array.isArray(actual)) {
        for (var i = 0; i < announced.length; i += 1) {
          gap = Math.max(gap, Math.abs(Number(announced[i] || 0) - Number(actual[i] || 0)));
        }
      }
      var pending = gap > 0.05;
      return "<tr><td>" + esc(label(lever.key)) + "</td>" +
        '<td class="num">' + esc(leverValue(lever.key, announced)) + "</td>" +
        '<td class="num">' + esc(leverValue(lever.key, actual)) +
        (pending ? ' <span class="ext-badge t-economic">' + esc(__("ext.pub_pending")) + "</span>" : "") +
        "</td></tr>";
    }).join("");
    if (!rows) {
      return '<p class="ext-hint">' + esc(__("ext.pub_no_effective")) + "</p>";
    }
    return '<div class="ext-scroll"><table class="ext-table"><thead><tr>' +
      "<th>" + esc(__("ext.pub_col_policy")) + "</th>" +
      "<th>" + esc(__("ext.pub_col_announced")) + "</th>" +
      "<th>" + esc(__("ext.pub_col_effective")) + "</th>" +
      "</tr></thead><tbody>" + rows + "</tbody></table></div>";
  }

  /* The government's books: what came in, what went out, what it owes, and
     how the city is doing. */
  function renderBooks(rt) {
    var fiscal = rt.fiscal || [];
    var metrics = rt.metrics || [];
    var last = fiscal[fiscal.length - 1] || {};
    var lastMetric = metrics[metrics.length - 1] || {};
    var books = tiles([
      { label: __("ext.pub_revenue"), value: money(last.revenue) },
      { label: __("ext.pub_outlay"), value: money(last.outlay) },
      { label: __("ext.pub_debt"), value: money(last.debt), warn: Number(last.debt) > 0 },
    ]);
    var chart = "";
    if (fiscal.length > 1) {
      chart = lineChart([
        {
          label: __("ext.pub_revenue_series"), color: "#0e7a58",
          points: fiscal.map(function (row) { return Number(row.revenue); }),
        },
        {
          label: __("ext.pub_outlay_series"), color: "#c04545",
          points: fiscal.map(function (row) { return Number(row.outlay); }),
        },
      ], { hiLabel: __("ext.axis_high"), loLabel: __("ext.axis_low") });
    }
    var perf = "";
    if (Object.keys(lastMetric).length) {
      perf = "<h3>" + esc(__("ext.pub_metrics_title")) + "</h3>" + tiles([
        { label: __("ext.pub_unemployment"), value: pct(lastMetric.unemployment_rate) },
        { label: __("ext.pub_gini"), value: fixed(lastMetric.gini, 3) },
        { label: __("ext.pub_median_income"), value: money(lastMetric.median_income) },
      ]);
    }
    return books + chart + perf;
  }

  /* What the residents make of the government: the support and the trust,
     who is happy and who is not, and the three things they complain about. */
  function renderOpinion(rt) {
    var opinion = rt.opinion || [];
    if (!opinion.length) {
      return '<p class="ext-hint">' + esc(__("ext.pub_no_opinion")) + "</p>";
    }
    var last = opinion[opinion.length - 1] || {};
    var chart = lineChart([
      {
        label: __("ext.pub_support_series"), color: "#0e7a58",
        points: opinion.map(function (row) { return Number(row.mean_support); }),
      },
      {
        label: __("ext.pub_trust_series"), color: "#3c5a68",
        points: opinion.map(function (row) { return Number(row.mean_trust); }),
      },
    ], { hiLabel: __("ext.axis_high"), loLabel: __("ext.axis_low") });
    var bandLabels = {
      young: "ext.pub_band_young",
      working: "ext.pub_band_working",
      old: "ext.pub_band_old",
      low: "ext.pub_band_low",
      middle: "ext.pub_band_middle",
      high: "ext.pub_band_high",
    };
    var bands = [];
    ["by_age", "by_income"].forEach(function (group) {
      var values = last[group] || {};
      Object.keys(values).forEach(function (key) {
        bands.push({
          label: __(bandLabels[key] || key),
          value: pct(values[key], 0),
        });
      });
    });
    var grievances = (last.top_grievances || []);
    var list = grievances.length
      ? '<ul class="ext-queue">' + grievances.map(function (text) {
        return "<li>" + esc(text) + "</li>";
      }).join("") + "</ul>"
      : '<p class="ext-hint">' + esc(__("ext.pub_no_grievance")) + "</p>";
    return tiles([
      { label: __("ext.pub_support"), value: pct(last.mean_support, 0) },
      { label: __("ext.pub_trust"), value: pct(last.mean_trust, 0) },
      { label: __("ext.pub_heard"), value: String(last.residents || 0) },
    ]) + chart + (bands.length ? tiles(bands) : "") +
      "<h3>" + esc(__("ext.pub_grievances")) + "</h3>" + list;
  }

  /* Every election held in this world: the candidates, the counts, who won. */
  function renderElections(rt) {
    var elections = rt.elections || [];
    if (!elections.length) {
      return '<p class="ext-hint">' + esc(__("ext.pub_no_election")) + "</p>";
    }
    var rows = elections.slice().reverse().map(function (row) {
      var names = row.names || {};
      var candidates = (row.candidates || []).map(function (gid) {
        return names[gid] || gid;
      }).join("、");
      var winner = row.winner ? (names[row.winner] || row.winner) : "";
      return "<li><b>" + esc(__f("ext.env_day", { day: row.day })) + "</b> · " +
        esc(candidates) +
        (winner ? " · " + esc(__("ext.pub_election_winner")) + esc(winner) : "") +
        (row.note ? " · " + esc(row.note) : "") +
        " · " + esc(__f("ext.pub_election_turnout", { count: row.cast || 0 })) +
        "</li>";
    }).join("");
    return '<ul class="ext-queue">' + rows + "</ul>";
  }

  /* What the government did while the city was running: the policies it
     promulgated and the announcements it sent, with the count of residents
     who have read each announcement. */
  function renderPublicActions(rt) {
    var decrees = rt.decrees || [];
    var broadcasts = rt.broadcasts || [];
    if (!decrees.length && !broadcasts.length) {
      return '<p class="ext-hint">' + esc(__("ext.pub_no_decrees")) + "</p>";
    }
    var decreeItems = decrees.map(function (row) {
      var effect = (row.effect || []).map(function (item) {
        return esc(item.path) + " " + esc(String(item.from)) + " → " + esc(String(item.to));
      }).join("；");
      return "<li><b>" + esc(__f("ext.env_day", { day: row.day })) + "</b> · " +
        esc(row.label || row.lever || "") + " " + esc(String(row.from)) + " → " + esc(String(row.to)) +
        (row.note ? " · " + esc(row.note) : "") +
        (effect ? '<div class="ext-hint">' + effect + "</div>" : "") + "</li>";
    }).join("");
    var broadcastItems = broadcasts.map(function (row) {
      return "<li><b>" + esc(__f("ext.env_day", { day: row.day })) + "</b> · " + esc(row.message || "") +
        ' <span class="ext-hint">' + esc(__f("ext.pub_delivered", {
          delivered: Number(row.delivered || 0), audience: Number(row.audience || 0),
        })) + "</span></li>";
    }).join("");
    return (decrees.length
      ? "<h3>" + esc(__("ext.pub_decrees_title")) + "</h3><ul class=\"ext-queue\">" + decreeItems + "</ul>"
      : "") +
      (broadcasts.length
        ? "<h3>" + esc(__("ext.pub_broadcasts_title")) + "</h3><ul class=\"ext-queue\">" + broadcastItems + "</ul>"
        : "");
  }

  function renderPublicObserve(data) {
    var rt = data.runtime;
    var current = findGovernment(rt.government) ||
      { id: rt.government, name: rt.government, summary: [], brief: "", description: "" };

    var summary = (current.summary || []).length
      ? "<ul>" + current.summary.map(function (line) { return "<li>" + esc(line) + "</li>"; }).join("") + "</ul>"
      : '<p class="ext-hint">' + esc(__("ext.pub_no_policy")) + "</p>";

    var govs = rt.governments || [];
    var head = "<tr><th>" + esc(__("ext.pub_col_policy")) + "</th>" + govs.map(function (gov) {
      var on = gov.id === rt.government;
      return "<th" + (on ? ' class="is-current"' : "") + ">" + esc(gov.name) + (on ? " ★" : "") +
        (gov.decreed ? ' <span class="ext-badge t-political">' + esc(__("ext.pub_decreed")) + "</span>" : "") +
        "</th>";
    }).join("") + "</tr>";
    var rows = leverList().map(function (lever) {
      var key = lever.key;
      return "<tr><td>" + esc(label(key)) + tip(key) + "</td>" + govs.map(function (gov) {
        return '<td class="num' + (gov.id === rt.government ? " is-current" : "") + '">' +
          esc(leverValue(key, (gov.policies || {})[key])) + "</td>";
      }).join("") + "</tr>";
    }).join("");

    var changes = (rt.changes || []).slice().reverse().map(function (row) {
      var source = CHANGE_SOURCES.indexOf(row.source) >= 0
        ? __("ext.pub_src_" + row.source) : String(row.source || "");
      return "<li><b>" + esc(__f("ext.env_day", { day: row.day })) + "</b> · " + esc(row.name) +
        " · " + esc(source) + (row.note ? " · " + esc(row.note) : "") + "</li>";
    }).join("");

    return (
      '<div class="ext-card"><h2>' + esc(__("ext.pub_current_title")) + tip("tab.public") + "</h2>" +
      '<p class="ext-lede">' + esc(__("ext.pub_lede")) + "</p>" +
      '<div class="ext-gov"><b>' + esc(current.name) + "</b> <code>" + esc(current.id) + "</code>" +
        (current.description ? "<p>" + esc(current.description) + "</p>" : "") + summary + "</div>" +
      '<p class="ext-hint ' + (rt.enabled ? "ext-ok" : "ext-warn") + '">' +
        esc(__(rt.enabled ? "ext.pub_on" : "ext.pub_off")) + "</p>" +
      '<p class="ext-hint">' + esc(__(liveNoteKey(rt.live || {}))) + "</p>" +
      "<h3>" + esc(__("ext.pub_brief_title")) + tip("pub.brief") + "</h3>" +
      '<blockquote class="ext-brief">' + esc(current.brief || "") + "</blockquote>" +
      "<h3>" + esc(__("ext.pub_effective_title")) + tip("pub.effective") + "</h3>" +
      renderEffective(rt) +
      "</div>" +

      '<div class="ext-card"><h2>' + esc(__("ext.pub_compare_title")) + tip("pub.compare") + "</h2>" +
      '<div class="ext-scroll"><table class="ext-table ext-compare"><thead>' + head + "</thead><tbody>" +
        rows + "</tbody></table></div></div>" +

      '<div class="ext-card"><h2>' + esc(__("ext.pub_fiscal_title")) + tip("pub.fiscal") + "</h2>" +
      renderFiscal(rt) +
      "<h3>" + esc(__("ext.pub_books_title")) + tip("pub.books") + "</h3>" +
      renderBooks(rt) +
      "<h3>" + esc(__("ext.pub_changes_title")) + "</h3>" +
      (changes ? '<ul class="ext-queue">' + changes + "</ul>"
        : '<p class="ext-hint">' + esc(__("ext.pub_no_changes")) + "</p>") +
      "</div>" +

      '<div class="ext-card"><h2>' + esc(__("ext.pub_opinion_title")) + tip("pub.opinion") + "</h2>" +
      renderOpinion(rt) +
      "</div>" +

      '<div class="ext-card"><h2>' + esc(__("ext.pub_elections_title")) + tip("pub.elections") + "</h2>" +
      renderElections(rt) +
      "</div>" +

      '<div class="ext-card"><h2>' + esc(__("ext.pub_actions_title")) + tip("pub.decree") + "</h2>" +
      renderPublicActions(rt) +
      "</div>"
    );
  }

  function renderPublicEdit(data) {
    var rt = data.runtime;
    var live = rt.live || {};
    var custom = (rt.governments || []).filter(function (gov) { return !gov.builtin; });
    var customList = custom.map(function (gov) {
      return "<li><b>" + esc(gov.name) + "</b> <code>" + esc(gov.id) + "</code> " +
        '<button class="button subtle" data-del="' + esc(gov.id) + '">' + esc(__("ext.pub_delete")) + "</button></li>";
    }).join("");

    return (
      '<div class="ext-edit-card"><h3>' + esc(__("ext.pub_pick_title")) + tip("pub.pick") + "</h3>" +
      '<p class="ext-note">' + esc(__("ext.pub_pick_note")) + "</p>" +
      '<label class="ext-field inline"><input type="checkbox" id="pubEnabled"' + (rt.enabled ? " checked" : "") +
        " /><span>" + esc(__("ext.pub_enable")) + tip("public_sector.enabled") + "</span></label>" +
      '<label class="ext-field"><span>' + esc(__("ext.pub_government")) + tip("public_sector.government") +
        '</span><select id="pubGovernment">' + governmentOptions(rt.next_government || rt.government) + "</select></label>" +
      '<div class="ext-edit-actions"><button class="button" id="pubApply">' + esc(__("ext.pub_apply")) +
        "</button></div></div>" +

      '<div class="ext-edit-card"><h3>' + esc(__("ext.pub_switch_title")) + tip("pub.switch") + "</h3>" +
      '<p class="ext-note">' + esc(__(live.can_switch ? "ext.pub_switch_note" : liveNoteKey(live))) + "</p>" +
      '<label class="ext-field"><span>' + esc(__("ext.pub_government")) +
        '</span><select id="pubSwitchGov">' + governmentOptions(rt.government) + "</select></label>" +
      '<label class="ext-field"><span>' + esc(__("ext.pub_note")) +
        '</span><input type="text" id="pubSwitchNote" placeholder="' + esc(__("ext.pub_switch_note_ph")) + '" /></label>' +
      '<div class="ext-edit-actions"><button class="button" id="pubSwitch"' + (live.can_switch ? "" : " disabled") + ">" +
        esc(__("ext.pub_switch_btn")) + "</button></div></div>" +

      '<div class="ext-edit-card"><h3>' + esc(__("ext.pub_decree_title")) + tip("pub.decree") + "</h3>" +
      '<p class="ext-note">' + esc(__("ext.pub_decree_note")) + "</p>" +
      '<p class="ext-hint ' + (live.can_decree ? "ext-ok" : "ext-warn") + '">' +
        esc(__(live.can_decree ? "ext.pub_decree_ready" : liveNoteKey(live))) + "</p>" +
      '<label class="ext-field"><span>' + esc(__("ext.pub_lever")) +
        '</span><select id="pubLever">' + leverOptions() + "</select></label>" +
      '<label class="ext-field" id="pubValueField"><span>' + esc(__("ext.pub_value")) +
        '</span><input type="text" id="pubValue" /></label>' +
      '<div id="pubPairFields" style="display:none">' +
      '<label class="ext-field"><span>' + esc(__("ext.pub_value_low")) +
        '</span><input type="text" id="pubValueLow" /></label>' +
      '<label class="ext-field"><span>' + esc(__("ext.pub_value_high")) +
        '</span><input type="text" id="pubValueHigh" /></label>' +
      "</div>" +
      '<p class="ext-hint">' + esc(__("ext.pub_value_hint")) + "</p>" +
      '<label class="ext-field"><span>' + esc(__("ext.pub_note")) +
        '</span><input type="text" id="pubDecreeNote" /></label>' +
      '<label class="ext-field inline"><input type="checkbox" id="pubDecreeBroadcast" />' +
        "<span>" + esc(__("ext.pub_decree_broadcast")) + "</span></label>" +
      '<div class="ext-edit-actions"><button class="button" id="pubDecree"' +
        (live.can_decree ? "" : " disabled") + ">" + esc(__("ext.pub_decree_btn")) + "</button></div></div>" +

      '<div class="ext-edit-card"><h3>' + esc(__("ext.pub_broadcast_title")) + tip("pub.broadcast") + "</h3>" +
      '<p class="ext-note">' + esc(__("ext.pub_broadcast_note")) + "</p>" +
      '<p class="ext-hint ' + (live.can_broadcast ? "ext-ok" : "ext-warn") + '">' +
        esc(__(live.can_broadcast ? "ext.pub_broadcast_ready" : liveNoteKey(live))) + "</p>" +
      '<label class="ext-field"><span>' + esc(__("ext.pub_broadcast_message")) +
        '</span><textarea id="pubBroadcastMessage" rows="3"></textarea></label>' +
      '<div class="ext-edit-actions"><button class="button" id="pubBroadcast"' +
        (live.can_broadcast ? "" : " disabled") + ">" + esc(__("ext.pub_broadcast_btn")) + "</button></div></div>" +

      '<div class="ext-edit-card"><h3>' + esc(__("ext.pub_new_title")) + tip("pub.new") + "</h3>" +
      '<p class="ext-note">' + esc(__("ext.pub_new_note")) + "</p>" +
      '<div class="ext-row">' +
      '<label class="ext-field"><span>' + esc(__("ext.pub_new_id")) +
        '</span><input type="text" id="pubNewId" placeholder="green_city" /></label>' +
      '<label class="ext-field"><span>' + esc(__("ext.pub_new_name")) + '</span><input type="text" id="pubNewName" /></label>' +
      "</div>" +
      '<label class="ext-field"><span>' + esc(__("ext.pub_new_base")) + '</span><select id="pubNewBase">' +
        governmentOptions(rt.government) + "</select></label>" +
      '<div class="ext-edit-actions"><button class="button" id="pubCreate">' + esc(__("ext.pub_create")) + "</button></div>" +
      (customList ? "<h3>" + esc(__("ext.pub_custom")) + '</h3><ul class="ext-queue">' + customList + "</ul>" : "") +
      "</div>" +
      renderConfigCard("public", data.config, __("ext.cfg_public_hint"))
    );
  }

  /* -------------------------------------------------------------- rendering */

  function renderConfigCard(tab, config, note) {
    var count = dirtyCount();
    return (
      '<div class="ext-edit-card"><h3>' + esc(__("ext.cfg_title")) + tip("cfg.card") + "</h3>" +
      '<p class="ext-note">' + esc(note) + "</p>" +
      '<div id="extConfigTree">' + renderConfigEditor(config) + "</div>" +
      '<div class="ext-edit-actions">' +
      '<button class="button" id="cfgSave"' + (count ? "" : " disabled") + ">" +
        esc(count ? __f("ext.save_n", { count: count }) : __("ext.save")) + "</button>" +
      '<button class="button subtle" id="cfgReset"' + (count ? "" : " disabled") + ">" +
        esc(__("ext.discard")) + "</button>" +
      "</div></div>"
    );
  }

  var RENDERERS = {
    currency: { observe: renderCurrencyObserve, edit: renderCurrencyEdit },
    environment: { observe: renderEnvironmentObserve, edit: renderEnvironmentEdit },
    services: { observe: renderServicesObserve, edit: renderServicesEdit },
    public: { observe: renderPublicObserve, edit: renderPublicEdit },
  };

  function render() {
    var data = state.data && state.data[state.tab];
    if (!data) {
      // Loaded, yet no payload for this tab: the dashboard process predates
      // the tab. Saying "loading" here would spin forever.
      $("extObserve").innerHTML = gwHTML('<div class="ext-card"><p class="ext-hint' +
        (state.data ? ' ext-warn">' + esc(__("ext.tab_missing")) : '">' + esc(__("ext.loading"))) +
        "</p></div>");
      $("extEdit").innerHTML = gwHTML("");
      return;
    }
    var renderer = RENDERERS[state.tab];
    $("extObserve").innerHTML = gwHTML(renderer.observe(data));
    $("extEdit").innerHTML = gwHTML(renderer.edit(data));
    // The decree form shows the fields the chosen lever needs, and what that
    // lever runs right now — only meaningful once the pane exists.
    if (state.tab === "public") syncLeverForm();

    Array.prototype.forEach.call(document.querySelectorAll("#extTabs .step"), function (btn) {
      btn.classList.toggle("is-active", btn.dataset.tab === state.tab);
    });

    var meta = $("extTopMeta");
    if (meta) {
      meta.innerHTML = gwHTML(esc(__f("ext.observed_at", { at: state.data.generated_at })) +
        (dirtyCount() ? "<br/>" + __f("ext.unsaved_n", { count: dirtyCount() }) : ""));
    }

    // 每次渲染都重建了 innerHTML，之前绑好的「?」全没了，要重新扫一遍。
    if (window.HelpTips) window.HelpTips.scan();
  }

  /** Wrap an async handler with the standard button-busy treatment. */
  function withBusy(btn, fn, busyKey, busyFallback) {
    return function () {
      if (!btn || btn.disabled) return;
      var release = (typeof setButtonBusy === "function")
        ? setButtonBusy(btn, busyKey || "", busyFallback || "")
        : (function () { btn.disabled = true; return function () { btn.disabled = false; }; })();
      var p;
      try { p = fn(); } catch (err) { release(); throw err; }
      Promise.resolve(p).then(release, function (err) { release(); throw err; });
    };
  }

  function load() {
    return api("GET", "/api/external-systems/overview").then(function (payload) {
      if (payload.error) {
        $("extObserve").innerHTML = gwHTML('<div class="ext-card"><h2>' + esc(__("ext.load_failed")) +
          '</h2><p class="ext-warn">' + esc(payload.error) + "</p></div>");
        status(payload.error, "err");
        return;
      }
      state.data = payload;
      render();
    });
  }

  /* ---------------------------------------------------------------- actions */

  function onConfigInput(event) {
    var el = event.target;
    var path = el.dataset && el.dataset.path;
    if (!path) return;
    var kind = el.dataset.kind;

    if (kind === "bool") {
      state.dirty[path] = el.checked;
    } else if (kind === "number") {
      if (el.value === "") { delete state.dirty[path]; } else { state.dirty[path] = Number(el.value); }
    } else if (kind === "json") {
      try {
        state.dirty[path] = JSON.parse(el.value);
        delete state.invalid[path];
      } catch (err) {
        state.dirty[path] = el.value;
        state.invalid[path] = true;
      }
    } else {
      state.dirty[path] = el.value;
    }
    el.parentNode.classList.add("is-dirty");
    el.parentNode.classList.toggle("is-bad", !!state.invalid[path]);
    syncSaveButton();
  }

  function syncSaveButton() {
    var count = dirtyCount();
    var save = $("cfgSave");
    var reset = $("cfgReset");
    if (save) {
      save.disabled = !count;
      save.textContent = count ? __f("ext.save_n", { count: count }) : __("ext.save");
    }
    if (reset) reset.disabled = !count;
    var meta = $("extTopMeta");
    if (meta && state.data) {
      meta.innerHTML = gwHTML(esc(__f("ext.observed_at", { at: state.data.generated_at })) +
        (count ? "<br/>" + __f("ext.unsaved_n", { count: count }) : ""));
    }
  }

  function saveConfig() {
    var bad = Object.keys(state.invalid);
    if (bad.length) {
      status(__f("ext.json_errors", { count: bad.length, paths: bad.join("、") }), "err");
      return;
    }
    if (!dirtyCount()) return;
    status(__("ext.saving"));
    api("POST", "/api/external-systems/config", { config: buildPatch() }).then(function (res) {
      if (res.error) { status(res.error, "err"); return; }
      state.dirty = {};
      state.invalid = {};
      var dropped = res.dropped || [];
      status(
        __f("ext.saved_n", { count: (res.applied || []).join("、") }) +
        (dropped.length ? __f("ext.dropped_keys", { keys: dropped.join("、") }) : ""),
        dropped.length ? "err" : "ok"
      );
      load();
    });
  }

  function submitIntervention() {
    var macro = {};
    var phase = $("ivPhase").value;
    if (phase) macro.phase = phase;
    if ($("ivInflation").value !== "") macro.inflation_rate = Number($("ivInflation").value);
    if ($("ivUnemployment").value !== "") macro.unemployment_rate = Number($("ivUnemployment").value);

    var sector = {};
    ["Firms:firms", "Government:government", "Bank:bank"].forEach(function (pair) {
      var parts = pair.split(":");
      var value = $("iv" + parts[0]).value;
      if (value !== "") sector[parts[1]] = Number(value);
    });

    status(__("ext.submitting_iv"));
    api("POST", "/api/external-systems/interventions", {
      macro: macro,
      sector_delta: sector,
      day: $("ivDay").value,
      note: $("ivNote").value,
    }).then(function (res) {
      if (res.error) { status(res.error, "err"); return; }
      status(__f("ext.iv_queued", { id: res.queued.id }), "ok");
      load();
    });
  }

  function clearInterventions() {
    api("POST", "/api/external-systems/interventions/cancel", { all: true }).then(function (res) {
      if (res.error) { status(res.error, "err"); return; }
      status(__f("ext.iv_cleared_n", { count: res.removed }), "ok");
      load();
    });
  }

  /* The government picked here is for the next run, saved through the same
     config endpoint as the tree below; the running one is only reachable
     through the kernel queue (`public/switch`). */
  function applyGovernment() {
    var enabled = $("pubEnabled").checked;
    var government = $("pubGovernment").value;
    status(__("ext.saving"));
    api("POST", "/api/external-systems/config", {
      config: { public_sector: { enabled: enabled, government: government } },
    }).then(function (res) {
      if (res.error) { status(res.error, "err"); return; }
      status(enabled ? __f("ext.pub_applied", { name: governmentName(government) }) : __("ext.pub_applied_off"), "ok");
      load();
    });
  }

  function switchGovernment() {
    var government = $("pubSwitchGov").value;
    api("POST", "/api/external-systems/public/switch", {
      government: government,
      note: $("pubSwitchNote").value,
    }).then(function (res) {
      if (res.error) { status(res.error, "err"); return; }
      status(__f("ext.pub_switch_queued", { name: governmentName(government) }), "ok");
      load();
    });
  }

  function createGovernment() {
    var name = $("pubNewName").value;
    api("POST", "/api/external-systems/public/governments", {
      id: $("pubNewId").value,
      name: name,
      base: $("pubNewBase").value,
    }).then(function (res) {
      if (res.error) { status(res.error, "err"); return; }
      status(__f("ext.pub_created", { name: name }), "ok");
      load();
    });
  }

  /* ------------------------------------------------------------ decrees */

  /** Show the fields the chosen lever needs, and prefill what it runs now. */
  function syncLeverForm() {
    var select = $("pubLever");
    if (!select) return;
    var spec = leverSpec(select.value);
    var pair = !!(spec && spec.kind === "pair");
    var pairFields = $("pubPairFields");
    var singleField = $("pubValueField");
    if (pairFields && pairFields.style) pairFields.style.display = pair ? "" : "none";
    if (singleField && singleField.style) singleField.style.display = pair ? "none" : "";
    var current = leverCurrent(select.value);
    var value = $("pubValue");
    if (value) {
      value.value = !pair && current !== null && current !== undefined ? String(current) : "";
      value.placeholder = spec && spec.neutral !== null && spec.neutral !== undefined ? String(spec.neutral) : "";
    }
    var low = $("pubValueLow");
    var high = $("pubValueHigh");
    if (low) low.value = pair && Array.isArray(current) ? String(current[0]) : "";
    if (high) high.value = pair && Array.isArray(current) ? String(current[1]) : "";
  }

  function promulgatePolicy() {
    var select = $("pubLever");
    if (!select) return;
    var lever = select.value;
    var spec = leverSpec(lever);
    var value = null;
    if (spec && spec.kind === "pair") {
      var low = $("pubValueLow").value;
      var high = $("pubValueHigh").value;
      if (low !== "" || high !== "") value = [Number(low || 0), Number(high || 0)];
    } else {
      var raw = $("pubValue").value;
      if (raw !== "") value = Number(raw);
    }
    status(__("ext.submitting_iv"));
    api("POST", "/api/external-systems/public/decree", {
      lever: lever,
      value: value,
      note: $("pubDecreeNote").value,
      broadcast: $("pubDecreeBroadcast").checked,
    }).then(function (res) {
      if (res.error) { status(res.error, "err"); return; }
      status(__f("ext.pub_decree_queued", { name: spec ? spec.label : lever }), "ok");
      load();
    });
  }

  function broadcastToResidents() {
    status(__("ext.submitting_iv"));
    api("POST", "/api/external-systems/public/broadcast", {
      message: $("pubBroadcastMessage").value,
    }).then(function (res) {
      if (res.error) { status(res.error, "err"); return; }
      status(__("ext.pub_broadcast_queued"), "ok");
      load();
    });
  }

  function deleteGovernment(id) {
    if (!window.confirm(__f("ext.pub_delete_confirm", { name: governmentName(id) }))) return;
    api("POST", "/api/external-systems/public/governments/delete", { id: id }).then(function (res) {
      if (res.error) { status(res.error, "err"); return; }
      status(__("ext.pub_deleted"), "ok");
      load();
    });
  }

  function probeServices() {
    status(__("ext.probing"));
    api("GET", "/api/external-systems/health").then(function (res) {
      if (res.error) { status(res.error, "err"); return; }
      state.health = res;
      status(__("ext.probe_done"), "ok");
      render();
    });
  }

  /* ------------------------------------------------------------------- boot */

  function switchTab(tab) {
    if (TABS.indexOf(tab) < 0 || tab === state.tab) return;
    if (dirtyCount() && !window.confirm(__("ext.confirm_switch"))) return;
    state.dirty = {};
    state.invalid = {};
    state.tab = tab;
    status("");
    render();
  }

  function boot() {
    $("extTabs").addEventListener("click", function (event) {
      var btn = event.target.closest(".step");
      if (btn) switchTab(btn.dataset.tab);
    });

    $("extEdit").addEventListener("change", onConfigInput);
    $("extEdit").addEventListener("change", function (event) {
      if (event.target && event.target.id === "pubLever") syncLeverForm();
    });
    $("extEdit").addEventListener("click", function (event) {
      var id = event.target.id;
      if (id === "cfgSave") saveConfig();
      else if (id === "cfgReset") { state.dirty = {}; state.invalid = {}; status(""); render(); }
      else if (id === "ivSubmit") submitIntervention();
      else if (id === "ivClear") clearInterventions();
      else if (id === "pubApply") applyGovernment();
      else if (id === "pubSwitch") switchGovernment();
      else if (id === "pubDecree") promulgatePolicy();
      else if (id === "pubBroadcast") broadcastToResidents();
      else if (id === "pubCreate") createGovernment();
      else if (event.target.dataset && event.target.dataset.del) deleteGovernment(event.target.dataset.del);
    });

    $("extObserve").addEventListener("click", function (event) {
      if (event.target.id === "svcProbe") probeServices();
    });

    $("extRefresh").addEventListener("click", withBusy($("extRefresh"), function () {
      status(__("ext.refreshing"));
      return load().then(function () { status(__("ext.refreshed"), "ok"); });
    }, "external.refresh", "刷新中…"));

    load();
  }

  /* Every label, tile and note here is drawn from JS, and the field labels come
     from the payload already in `state.data` in both languages — so a language
     switch just re-runs render() over what is loaded. No refetch. Transient
     status messages are left as written: they are a record of something that
     already happened. */
  document.addEventListener("locale-changed", function () {
    if (!state.data) return;
    render();
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
