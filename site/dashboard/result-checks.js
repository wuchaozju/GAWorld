/* Shared, read-only evidence cards. No inferred pass state for historical results. */
(function (root) {
  "use strict";
  function esc(value) {
    return String(value == null ? "" : value).replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function text(key, fallback) {
    var value = root && typeof root.__ === "function" && root.__("research.check_" + key);
    return value && value !== "research.check_" + key ? value : fallback;
  }
  var states = {untested:"没检验", insufficient:"证据不够", detected:"发现了一致的差别",
    stable:"在事先说好的范围内，差距稳定", not_applicable:"这项用不上", observed:"只做了记录"};
  var dimensions = {sampling:"重复回答与随机波动",order:"选项顺序", wording:"问法", identity:"身份与情境", interaction:"互动与记忆",
    model:"模型与评分", human:"真人参照", quality:"缺失与失败", mechanism:"机制与参数"};
  function render(card) {
    var historical = !card;
    card = card || {ref:"", scope:text("historical", "历史记录没有保存检查证据；这项没检验。"),
      checks:Object.keys(dimensions).map(function (id) { return {id:id,label:dimensions[id],status:"untested",detail:""}; })};
    var rows = card.checks || [];
    var html = '<details class="result-checks"><summary>' + esc(text("title", "偏向性与适用范围")) +
      (card.ref ? ' · ' + esc(card.ref) : '') + '</summary><p class="rw-hint">' + esc(card.scope || "") + '</p>';
    html += '<div class="rw-table-scroll"><table class="rw-table"><thead><tr><th>' + esc(text("dimension", "检查")) +
      '</th><th>' + esc(text("status", "状态")) + '</th><th>' + esc(text("evidence", "依据")) + '</th></tr></thead><tbody>';
    rows.forEach(function (row) {
      var e = row.evidence || {}, detail = row.detail || "", values = [];
      [["contrast","两边差的方向"],["a","A 线索"],["b","B 线索"],
        ["difference","差值"],["ci","校正后的可能范围"],["margin","事先说好的容许范围"],["pairs","同一批居民的人数"],
        ["missing","缺了多少"],["switch_rate","选项改变的比例"],["complete_groups","完整的小组"],["missing_groups","缺失的小组"]].forEach(function (pair) {
        if (e[pair[0]] != null) values.push(text(pair[0],pair[1]) + ': ' + JSON.stringify(e[pair[0]], function(key,value) {
          return typeof value === "number" && Number.isFinite(value) ? Number(value.toPrecision(4)) : value;
        }));
      });
      Object.keys(e.noise || {}).forEach(function(name) {
        var n = e.noise[name];
        values.push(text("noise_variant_" + name, name) + ' · ' + text('pairs','同一批居民的人数') + ': ' + n.complete_residents +
          ' · ' + text('missing','缺失数') + ': ' + n.missing + ' · ' +
          text(n.mean_disagreement != null ? 'draw_disagreement' : 'draw_sd', n.mean_disagreement != null ? '重复回答时的分歧率' : '同一个人两次回答的波动（平均值）') + ': ' +
          (n.mean_disagreement != null ? n.mean_disagreement.toPrecision(4) : n.mean_within_resident_sd != null ? n.mean_within_resident_sd.toPrecision(4) : '—'));
      });
      var contrasts = '';
      Object.keys(e.contrasts || {}).forEach(function(key) {
        var c = e.contrasts[key], ce = c.evidence || {};
        var name = text("contrast_" + key, c.label);
        var rounded = function(value) { return JSON.stringify(value, function(k,v) {
          return typeof v === 'number' && Number.isFinite(v) ? Number(v.toPrecision(4)) : v;
        }); };
        contrasts += '<p><b>' + esc(name) + '</b> · ' + esc(text(c.status,states[c.status])) +
          ' · ' + esc(text('difference','差值')) + ': ' + esc(rounded(ce.difference == null ? ce.option_shifts : ce.difference)) +
          (ce.ci ? ' · ' + esc(text('ci','校正后区间')) + ': ' + esc(rounded(ce.ci)) : '') +
          (ce.margin != null ? ' · ' + esc(text('margin','容许误差')) + ': ' + esc(rounded(ce.margin)) : '') + '</p>';
      });
      html += '<tr><td>' + esc(text(row.id, row.label || dimensions[row.id])) + '</td><td><strong>' +
        esc(text(row.status,states[row.status] || states.untested)) + '</strong></td><td>' + esc(detail) +
        (values.length ? '<p>' + esc(values.join(' · ')) + '</p>' : '') + contrasts +
        (Object.keys(e).length ? '<details><summary>' + esc(text("details", "查看记录")) + '</summary><pre>' +
          esc(JSON.stringify(e,null,2)) + '</pre></details>' : '') + '</td></tr>';
    });
    return html + '</tbody></table></div>' + (historical ? '' : '<p class="rw-hint">' +
      esc(text("scope", "这些检查不提供总体无偏保证，也不自动证明现实有效性。")) + '</p>') + '</details>';
  }
  var api = {render:render};
  if (typeof module !== "undefined") module.exports = api;
  if (root) root.GAWorldResultChecks = api;
})(typeof window !== "undefined" ? window : globalThis);
