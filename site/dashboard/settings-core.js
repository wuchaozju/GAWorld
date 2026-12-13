/**
 * 配置面板的纯逻辑：不碰 DOM，所以能单测。
 *
 * 这个文件回答的是「怎么摆」的问题，不是「长什么样」的问题：
 *
 * - **分组导航**：16 个分区平铺成一排时，「通胀」藏在哪儿是猜的。分组表
 *   （服务端给的 group id）把导航折成「跑起来 / 居民的世界 / 他们是谁 /
 *   他们组成的社会 / 对外连接」，每个组里再列分区。
 * - **字段行**：每一项渲染成「标签 + 说明 + 控件」一行，而不是把控件撑满
 *   整行。一行放得下，才谈得上「扫一眼就知道有多少项」。
 * - **默认值的可见性**：面板最贵的困惑是「改了、保存成功、却什么都没变」。
 *   所以「这个值原本是多少 / 现在来自哪一层」必须**不用悬停就能看见**，
 *   而不是只藏在 tooltip 里。
 * - **有效性的判断**：哪些项被后面那层盖住了（改了也不生效），单独标出。
 *
 * 浏览器侧（settings.js）只负责把这些决定变成 DOM。
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.SettingsCore = api;
})(typeof window === "undefined" ? globalThis : window, function () {
  "use strict";

  /* ------------------------------------------------------------------ utils */

  function has(obj, key) {
    return Object.prototype.hasOwnProperty.call(obj, key);
  }

  /** 按点分路径取值；中途断链返回 undefined，而不是抛错。 */
  function at(root, path) {
    var node = root;
    var parts = String(path).split(".");
    for (var i = 0; i < parts.length; i++) {
      if (node == null || typeof node !== "object") return undefined;
      node = node[parts[i]];
    }
    return node;
  }

  function pathKey(prefix, key) {
    return prefix ? prefix + "." + key : String(key);
  }

  /* ------------------------------------------------------- 分组导航 */

  /* 分组在服务端给（section_meta() 里的 group 字段），浏览器只负责排版，
     所以加一个分区时导航不会失配。分组标题也从服务端来 bilingual 表格，
     免得中英文两处各写一份。 */
  var GROUP_ORDER = ["run", "world", "people", "society", "outside", "other"];

  /**
   * 把扁平的分区列表折成「组 → 分区」。
   *
   * @param {Array} sections 每项 {id, title, help, group}
   * @param {Object} groupTitles group id -> {zh, en}
   * @returns {Array} [{id, title, sections: [...]}]，按 GROUP_ORDER 排序
   */
  function groupSections(sections, groupTitles) {
    var buckets = {};
    var order = [];
    (sections || []).forEach(function (section) {
      var gid = section.group || "other";
      if (!buckets[gid]) {
        buckets[gid] = [];
        order.push(gid);
      }
      buckets[gid].push(section);
    });
    // 已知组先按 GROUP_ORDER 排，未知的组（以后新增的）排在后面但仍保持
    // 相对顺序，新分区不该因为排序规则而消失。
    order.sort(function (a, b) {
      var ia = GROUP_ORDER.indexOf(a);
      var ib = GROUP_ORDER.indexOf(b);
      if (ia === -1) ia = GROUP_ORDER.length;
      if (ib === -1) ib = GROUP_ORDER.length;
      return ia - ib;
    });
    return order.map(function (gid) {
      var titles = (groupTitles || {})[gid] || {};
      return {
        id: gid,
        title: titles.zh || gid,
        title_en: titles.en || "",
        sections: buckets[gid],
      };
    });
  }

  /* --------------------------------------------------------- 值的呈现 */

  /** 值的类型名（英文 key，交给 i18n 翻）。 */
  function valueType(value) {
    if (value === null) return "null";
    if (Array.isArray(value)) return "list";
    if (typeof value === "object") return "group";
    if (typeof value === "boolean") return "bool";
    if (typeof value === "number") return "number";
    return "text";
  }

  /** 一个值短到能直接印在行里吗？（用来决定要不要藏进 tooltip） */
  function isShortValue(value) {
    if (value === null || value === undefined) return true;
    if (typeof value === "number" || typeof value === "boolean") return true;
    if (typeof value === "string") return value.length <= 24;
    return false;
  }

  /** 把值压成一行可读文字。长的截断，短的照原样。 */
  function previewValue(value, limit) {
    var max = limit || 60;
    if (value === undefined) return "";
    if (value === null) return "null";
    if (typeof value === "string") {
      return value.length > max ? value.slice(0, max - 1) + "…" : value;
    }
    var text;
    try {
      text = JSON.stringify(value);
    } catch (err) {
      text = String(value);
    }
    if (!text) return "";
    return text.length > max ? text.slice(0, max - 1) + "…" : text;
  }

  /**
   * 一项的「来源」结论，面板最贵的那种困惑就在这里。
   *
   * 一个值可能同时是：被 dashboard 覆盖过、又被 environment_config.json
   * 盖住。改了 dashboard 这层也不生效，因为最后一层说了算。所以这里分
   * 出「你能改的层」和「真正说话的那层」。
   *
   * @returns {{source: string, editable: boolean, shadowed: boolean, shadowBy: string}}
   */
  function provenance(path, sources) {
    var source = (sources || {})[path] || "default";
    var shadowed = source === "env" || source === "env_file";
    return {
      source: source,
      editable: !shadowed,
      shadowed: shadowed,
      shadowBy: shadowed ? source : "",
    };
  }

  /**
   * 一项相对代码默认值变没变。这是「已改」标记的唯一依据：不是「有 badge
   * 就叫改过」，而是「这个值真的不等于代码里的默认值」。
   */
  function differsFromDefault(path, current, defaults) {
    var original = at(defaults, path);
    if (original === undefined) return current !== undefined;
    return JSON.stringify(current) !== JSON.stringify(original);
  }

  /* ------------------------------------------------------- 字段行的模型 */

  /**
   * 把一段说明压成一行能直接印在标签下面的短句。
   *
   * 面板以前把说明全藏在悬停提示里，于是「改之前先知道它管什么」这句话只
   * 在你恰好把鼠标停上去时才成立。现在短句直接印在标签下面：不用悬停
   * 也能读懂这一项是干什么的；完整说明仍在提示里，需要时再看。
   *
   * @param {string} text 说明全文
   * @param {number} max 最长字符数
   */
  function shortDescription(text, max) {
    var limit = max || 96;
    var body = String(text || "").trim();
    if (!body) return "";
    // 第一句优先：中文按「。！？」断，英文按 ". ! ? " 断。
    var cut = body.search(/[。！？]|\.\s|\!\s|\?\s/);
    if (cut > 0) body = body.slice(0, cut);
    body = body.replace(/[。！？]\s*$/, "").trim();
    if (body.length > limit) body = body.slice(0, limit - 1) + "…";
    return body;
  }

  /**
   * 把一项配置变成渲染用的行模型。
   *
   * 关键取舍：**默认值的可见性**。面板以前只在 tooltip 里写「默认：3」，
   * 于是「我改的到底是多少」要靠悬停才看得见。现在默认值得直接印在行里
   *，只在它和当前值不同时印，免得 900 多行全是重复的「默认：3」。
   *
   * @param {string} path 点分路径
   * @param {*} value 当前值
   * @param {Object} ctx {defaults, sources, readOnly, dirty}
   */
  function fieldRow(path, value, ctx) {
    var context = ctx || {};
    var defaults = context.defaults || {};
    var sources = context.sources || {};
    var dirty = context.dirty || {};
    var readOnly = context.readOnly || [];
    var current = has(dirty, path) ? dirty[path] : value;
    var prov = provenance(path, sources);
    var original = at(defaults, path);
    var changed = differsFromDefault(path, current, defaults);
    return {
      path: path,
      value: current,
      type: valueType(value),
      source: prov.source,
      shadowed: prov.shadowed,
      locked: readOnly.some(function (p) {
        return path === p || path.indexOf(p + ".") === 0;
      }),
      dirty: has(dirty, path),
      changed: changed,
      // 只在真的不一样时才显示默认值，否则 900 多行都在重复同一个数字。
      showDefault: changed && original !== undefined,
      defaultValue: original,
      defaultText: previewValue(original, 40),
    };
  }

  /* --------------------------------------------------------- 搜索命中 */

  /**
   * 搜索命中判断：标签、路径、说明都算，中英文都算。
   *
   * 一个人读英文面板时，很可能只记得中文标签（「通胀」）。所以两种语言都
   * 进 haystack，跟查一个词而不是读一个词。
   */
  function matchesQuery(path, doc, query) {
    var q = String(query || "").trim().toLowerCase();
    if (!q) return true;
    var d = doc || {};
    var hay = [path, d.label, d.label_en, d.help, d.help_en]
      .filter(Boolean).join(" ").toLowerCase();
    return hay.indexOf(q) >= 0;
  }

  // Walk once so section counts, expanded groups and individual rows agree.
  // A matching group name includes its children, still respecting the source filter.
  function visibleCounts(tree, docs, query, configuredSources) {
    var counts = Object.create(null);
    function visit(node, path, inherited) {
      var keys = valueType(node) === "group" ? Object.keys(node) : [];
      var match = inherited || matchesQuery(path, (docs || {})[path], query);
      if (keys.length) {
        counts[path] = keys.reduce(function (n, key) {
          return n + visit(node[key], pathKey(path, key), match);
        }, 0);
      } else {
        var included = !configuredSources || provenance(path, configuredSources).source !== "default";
        counts[path] = match && included ? 1 : 0;
      }
      return counts[path];
    }
    Object.keys(tree).forEach(function (key) { visit(tree[key], key, false); });
    return counts;
  }

  /* ------------------------------------------------------- 计数与统计 */

  /**
   * 数一棵子树里的叶子数（递归到底）。
   *
   * 这个数字就是导航上「配置项 957」那个总数：它数的是**叶子**（真正能改
   * 的值），分组本身不算一项，否则一个只有子项的分组会被数两次。
   */
  function countLeaves(node) {
    if (node && typeof node === "object" && !Array.isArray(node)) {
      var keys = Object.keys(node);
      if (!keys.length) return 1;
      return keys.reduce(function (sum, key) {
        return sum + countLeaves(node[key]);
      }, 0);
    }
    return 1;
  }

  /**
   * 一个分区里有多少项被覆盖了（= 导航上的那个数字）。
   * 数字要能解释，所以它只数「路径的根键属于这个分区」的覆盖项。
   */
  function countOverridden(sources, keys) {
    var total = 0;
    Object.keys(sources || {}).forEach(function (path) {
      var head = path.split(".")[0];
      if (keys.indexOf(head) >= 0) total += 1;
    });
    return total;
  }

  /* --------------------------------------------------- 概览（改了什么） */

  /**
   * 把待保存的改动折成一份人能读的清单。
   *
   * 面板以前只列路径和值。「你改了哪些、每项原来是多少」才是复盘时真正
   * 要问的，所以每条都带上原值，新旧并排。
   */
  function pendingSummary(dirty, saved, sources) {
    return Object.keys(dirty || {}).map(function (path) {
      var original = at(saved, path);
      var prov = provenance(path, sources);
      return {
        path: path,
        from: original,
        fromText: previewValue(original, 40),
        to: dirty[path],
        toText: previewValue(dirty[path], 40),
        shadowed: prov.shadowed,
        source: prov.source,
      };
    });
  }

  /* --------------------------------------------------------- 路径显示 */

  /**
   * 一项在页面上显示的「技术名」。
   *
   * 以前只显示路径的末段（`food`），两棵子树里各有一个 `food` 就分不清
   * 是哪个。现在显示从分区根起算的相对路径（`economy.spending.food`），
   * 短且能定位。
   */
  function displayPath(path, sectionKeys) {
    var parts = String(path).split(".");
    var keys = sectionKeys || [];
    for (var i = 0; i < parts.length; i++) {
      if (keys.indexOf(parts[i]) >= 0) {
        return parts.slice(i + 1).join(".") || parts[i];
      }
    }
    return path;
  }

  return {
    at: at,
    has: has,
    pathKey: pathKey,
    groupSections: groupSections,
    valueType: valueType,
    isShortValue: isShortValue,
    previewValue: previewValue,
    provenance: provenance,
    differsFromDefault: differsFromDefault,
    shortDescription: shortDescription,
    fieldRow: fieldRow,
    matchesQuery: matchesQuery,
    visibleCounts: visibleCounts,
    countLeaves: countLeaves,
    countOverridden: countOverridden,
    pendingSummary: pendingSummary,
    displayPath: displayPath,
    GROUP_ORDER: GROUP_ORDER,
  };
});
