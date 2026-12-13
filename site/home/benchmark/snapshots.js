// Compare a fixed protocol across dates. The public feed also contains older,
// incompatible protocols and checkpoints, so match exact sources and row keys.
const scoreKeys = {
  tools: "mean_reward_completed",
  simbench: "mean_total_variation_valid_only",
  population: "valid_only_wasserstein_normalized",
};

function rowKey(kind, row) {
  if (kind === "tools") return [row.benchmark, row.mode];
  if (kind === "psych") return [row.experiment.replace(/\.csv$/, ""), ""];
  if (kind === "s2") return [row.dataset, [row.cohort.wave, row.cohort.split, row.cohort.method].join(" · ")];
  if (kind === "population") return [row.dataset, row.cohort.config + " · T=" + row.cohort.temperature];
  return [row.dataset, row.split || ""];
}

function check(value) {
  if (!value) throw new Error("Incompatible benchmark snapshot");
}

function validateCell(kind, planned, [score, count, failed]) {
  check(Number.isInteger(count) && count >= 0 && count <= planned);
  check(Number.isInteger(failed) && failed >= 0 && failed <= (kind === "tools" ? planned - count : count));
  const empty = count === 0 || (["population", "simbench"].includes(kind) && failed === count);
  check(empty ? score === null : Number.isFinite(score) && score >= 0 && score <= 1);
}

// Only retain aggregates for the known comparisons. No raw answers, logs or
// additional fields from a publication become part of the table or CSV.
export function projectSnapshot(payload, template, checkpoint = "") {
  const batches = {}, cells = new Map();
  let latest = 0;
  for (const [id, batch] of Object.entries(template.batches)) {
    const source = batch.source.replace("runs/", "runs/" + checkpoint);
    const archive = payload.archives.find(item => item.source === source);
    check(archive && /^[a-f0-9]{64}$/.test(archive.sha256));
    batches[id] = { source, sha256: archive.sha256 };
    latest = Math.max(latest, Date.parse(archive.modifiedAt));
    for (const row of archive.data.rows) {
      const kind = id === "A39" ? "tools" : row.kind;
      const key = JSON.stringify([kind, ...rowKey(kind, row), row.profile, row.platform]);
      check(!cells.has(key));
      cells.set(key, row);
    }
  }
  const capturedAt = checkpoint ? new Date(latest).toISOString() : payload.transport.receivedAt;
  check(Number.isFinite(Date.parse(capturedAt)));
  const { source, models, platforms } = template;
  const groups = {};
  for (const [kind, rows] of Object.entries(template.groups)) {
    groups[kind] = rows.map(item => {
      const results = models.map(model => platforms.map(platform => {
        const key = JSON.stringify([kind, item.name, item.variant || "", model, platform]);
        const row = cells.get(key);
        check(row && item.planned === (row.n_planned_sample ?? row.n_planned));
        if (kind === "task") check(row.n_source === item.total);
        const score = row[scoreKeys[kind] || "score_completed"] ?? null;
        const cell = [score, row.n_scored, kind === "tools" ? row.n_quarantined : row.format_failures];
        validateCell(kind, item.planned, cell);
        if (score !== null) cell[0] = Math.round(score * 1e6) / 1e6;
        return cell;
      }));
      return { ...item, results };
    });
  }
  return { source, capturedAt, batches, models, platforms, groups };
}

const historyKey = "gaworld.bench.public.v1";
const byId = id => document.getElementById(id);

function dateLabel(value) {
  return new Date(value).toLocaleString("sv-SE", {
    timeZone: "Asia/Shanghai", dateStyle: "short", timeStyle: "short",
  });
}

function cachedSnapshots(template) {
  try {
    const cache = JSON.parse(localStorage.getItem(historyKey));
    if (cache?.base !== template.capturedAt) return [];
    return cache.items.filter(item => Number.isFinite(Date.parse(item.capturedAt))
      && item.capturedAt > template.capturedAt
      && Object.keys(template.groups).every(kind =>
        item.groups[kind].length === template.groups[kind].length
        && item.groups[kind].every((row, i) => {
          const ref = template.groups[kind][i];
          return row.name === ref.name && row.variant === ref.variant && row.planned === ref.planned
            && row.results.length === template.models.length
            && row.results.every(model => model.length === template.platforms.length
              && model.every(cell => { validateCell(kind, ref.planned, cell); return true; }));
        })));
  } catch {
    return [];
  }
}

export function setupSnapshots(template, previous, select, t) {
  const picker = byId("snapshots"), refresh = byId("refresh-board");
  const saved = cachedSnapshots(template);
  const timeline = [...saved, template];
  if (previous) timeline.push(previous);
  let selected = timeline[0], notice = null, downloadUrl;

  function labels() {
    picker.replaceChildren(...timeline.map((item, index) => {
      const date = dateLabel(item.capturedAt) + " (UTC+8)";
      return new Option(index ? date : t("最新 · ", "Latest · ") + date, item.capturedAt);
    }));
    picker.value = selected.capturedAt;
    byId("board-status").textContent = notice ? t(...notice) : "";
  }

  function show(item, message) {
    selected = item;
    notice = message;
    const time = document.querySelector(".stamp time");
    time.dateTime = item.capturedAt;
    time.textContent = dateLabel(item.capturedAt);
    if (downloadUrl) URL.revokeObjectURL(downloadUrl);
    downloadUrl = URL.createObjectURL(new Blob([JSON.stringify(item)], { type: "application/json" }));
    const link = byId("download-snapshot");
    link.href = downloadUrl;
    link.download = "GAWorld-" + item.capturedAt.slice(0, 19).replaceAll(":", "-") + ".json";
    labels();
    select(item);
  }

  picker.addEventListener("change", () => show(timeline[picker.selectedIndex], picker.selectedIndex
    ? ["正在查看历史分数。", "Viewing historical scores."] : null));
  refresh.addEventListener("click", async () => {
    refresh.disabled = picker.disabled = true;
    notice = ["正在同步公开榜单…", "Fetching public results…"];
    labels();
    try {
      const response = await fetch(template.source, {
        cache: "no-store", credentials: "omit", referrerPolicy: "no-referrer", signal: AbortSignal.timeout(30000),
      });
      check(response.ok);
      const next = projectSnapshot(await response.json(), template);
      check(Date.parse(next.capturedAt) >= Date.parse(timeline[0].capturedAt));
      if (JSON.stringify(next.groups) === JSON.stringify(timeline[0].groups)) {
        show(timeline[0], ["已核对最新榜单，分数和样本数没有变化。", "Checked the live board. Scores and counts are unchanged."]);
      } else {
        saved.unshift(next);
        timeline.unshift(next);
        if (saved.length > 8) {
          saved.pop();
          timeline.splice(8, 1);
        }
        let message = ["已更新榜单。此浏览器保留最近 8 次有变化的快照。", "Updated. This browser keeps the last 8 changed snapshots."];
        try {
          localStorage.setItem(historyKey, JSON.stringify({ base: template.capturedAt, items: saved }));
        } catch {
          message = ["榜单已更新，浏览器未能保存这次快照。", "Updated, but this browser could not save the snapshot."];
        }
        show(next, message);
      }
    } catch {
      notice = ["无法同步公开榜单，已保留当前快照。", "Could not update the board. The selected snapshot is still available."];
      labels();
    } finally {
      refresh.disabled = picker.disabled = false;
    }
  });
  show(selected, null);
  document.querySelector(".stamp").hidden = false;
  return labels;
}
