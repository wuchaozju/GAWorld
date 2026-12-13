# 基于 GAWorld 的配对社会仿真实验
> **类型**：论文补充材料 ｜ **状态**：✅ 可用 ｜ **更新**：2026-12-13 ｜ [GAWorld 文档索引](https://github.com/wuchaozju/GAWorld/blob/ea8036223590ab9bcb681d1e6853ad48e880a89d/docs/README.md)

## 阅读与修改

`main.tex` 含中文正文、英文摘要、参考文献和图 1。图 2、图 3 的矢量原图在 `figures/`。正文使用 XeLaTeX、ctex、Fandol 和 TeX Gyre 字体，编译环境为 TeX Live 2026。在本目录运行两次 XeLaTeX 可生成带交叉引用的九页论文。

```sh
xelatex -halt-on-error main.tex
xelatex -halt-on-error main.tex
```

本稿未设作者或机构。阅读版 PDF 另为 Adobe GB1 字体嵌入 Unicode 映射，便于文献工具提取中文。所有统计均为模拟量。文件中不含人类受试者资料、原始对话或密钥。

## 证据来源

固定的分析版本为 GAWorld `ea8036223590ab9bcb681d1e6853ad48e880a89d`。数值复核环境为 Python 3.12.9、SQLite 3.45.3。脚本默认启用断言，请勿使用 `python -O`。

1. 工具柜数据源为 2026 年 12 月 10 日的本地归档 `output/research/creativity-20261210/paired/`。读取 `protocol.json`、`methods.json` 和正式单元的 `call-*.json`，用保存的回答替换模型调用，逐次比对输入。按 `gaworld.work.project_methods.repertoire` 重建共用经历后，用 `gaworld.creativity.experiment.cell` 重建单元，核对每个 `result.json` 及 `summary.json` 的三组统计。正式单元只取 02、03、04、25、31、32 号各三个条件。每人一次经历提取，另有每人每组两轮共六次调用。一共核对 114 次输入与回答。交换经历的两份记录、城市演示及先导试作均未计入。订阅后端未记录精确模型标识。本包从已解析规程起支持独立复算，不提供重新生成原始回答或审查原始对话的条件。
2. 欠薪数据由下方实验程序独立生成。GAWorld 的控制台预设只接受两种双世界比较。为覆盖目录入口加优先清偿这一组合，我们直接调用 `gaworld.legal.wage_relief.run`。每个条件使用独立的临时目录，保留逐人结果后清理临时账本。早期六种子数据只用于提出问题。此处没有把它们与新实验合并。实际账本中的 `gaworld/organizations/store.py` 按行号读取，以替换方式更新交易，`gaworld/organizations/service.py` 先稳定分层，再清偿。独立内存模型用队尾移动重现本次观察到的排位。关闭移动只改变部分清偿后的债务位置。
3. 文章属于探索性方法研究。规程穷举、借用人全排列和独立账本排序分析是在查看既有实验后设计的检验。四种工资条件的模拟单位是世界，种子间均值的标准误不能代替对实际人群的误差估计。

## 数据字典

所有表均为 UTF-8 CSV。空日期表示截至第 14 天仍未发生该事件。金额字段以分为单位。

| 文件 | 数据行 | 本文使用方式 |
| --- | ---: | --- |
| `data/cabinet.csv` | 36 | 每份档案每个条件各两行，按轮列出试作、采纳与计时。对应表 1。 |
| `data/space.csv` | 192 | 合法规程的完整枚举，`public` 是公开耗时，`total` 只相加两份留出耗时。对应图 2A。 |
| `data/permutations.csv` | 432 | 24 个同步排列各计 18 份已冻结规程。对应图 2B。 |
| `data/wages.csv` | 24,576 | 256 个种子各 4 个平台世界，每个世界 24 个居民。对应表 2 至表 4。 |
| `data/worlds.csv` | 2,048 | 每种排序 1,024 行。后移组重现平台输出，保留原位组来自独立重算。对应图 3。 |

- 工具柜的 `baseline / prompt / creativity` 依次为常规、提示、双方案流程。`layout / borrow / handoff / give_back` 依次为布局、借出、转借、归还。`invalid=1` 时所列规程为回退后的可执行版本。`before / trial / keep` 表示轮前基准秒数、试作秒数和是否采纳。第 2 轮行的 `final_transfer / final_rush` 为最终留出秒数，`calls / input_chars / output_chars` 是两轮合计。字符数按 Python 字符串长度统计，不是模型词元数。`permutation` 四个位置依次表示甲、乙、丙、丁替换为谁，询问顺序不变。
- 工资表的 `link` 表示目录之外有无直达入口，`first` 表示是否优先清偿已受理债务。`move=1` 表示余款后移，`move=0` 表示保留原位。`willing` 是固定申请意愿。`priority` 只对同日提交者排序。`due_cents / original_cents / recovered_cents` 分别为应发工资、扣除初付后的欠款、累计补发。`read_day / available_after / directory_search_days` 为阅读日、可用延迟、查找延迟。`submitted / accepted / first_credit / fully_paid` 是逐人事件日。
- 世界表的 `submitted / accepted / credited / full` 为对应人数。`day3 / day7 / day12` 为截至各日收到过补发的人数。`wait_days_sum` 为 24 人的首笔等待天数之和。用同一种子同一排序下的 11 减 10 后除以 24，得到正文公式（2）的配对差。逐种子计算后再取均值和蒙特卡洛标准误。

## 从表格复算与重新运行

在本材料目录执行下列命令。它会在临时目录中从本文提取三段 Python 代码，保持原始 CSV 不变。账本复算只需 Python 标准库。工具柜重评分和完整重跑使用已安装项目依赖的 Python 环境与指定提交。若在仓库外解压，先将环境变量 `GAWORLD_REPO` 指向 GAWorld 的本地 Git 根目录。

```sh
set -eu
paper_dir="$PWD"
work_dir="$(mktemp -d)"
echo "$work_dir"
cp data/cabinet.csv data/wages.csv "$work_dir/"
python - "$work_dir" <<'PY'
import pathlib, re, sys
text = pathlib.Path("README.md").read_text(encoding="utf-8")
blocks = re.findall(r"^\x60{3}python\n(.*?)^\x60{3}", text, re.S | re.M)
for name, code in zip(("wages_audit", "cabinet_audit", "wage_run"), blocks, strict=True):
    (pathlib.Path(sys.argv[1]) / (name + ".py")).write_text(code, encoding="utf-8")
PY
(cd "$work_dir" && python wages_audit.py)
cmp "$work_dir/worlds.csv" data/worlds.csv
```

继续在同一终端中执行以下命令，先从固定提交提取核心包，再用规程重新评分。这里不需要连接模型供应商。

```sh
repo="${GAWORLD_REPO:-$(git rev-parse --show-toplevel)}"
rev=ea8036223590ab9bcb681d1e6853ad48e880a89d
git -C "$repo" archive "$rev" gaworld | tar -xf - -C "$work_dir"
(cd "$work_dir" && GAWORLD_IGNORE_LOCAL_CONFIG=1 python cabinet_audit.py)
cmp "$work_dir/space.csv" "$paper_dir/data/space.csv"
cmp "$work_dir/permutations.csv" "$paper_dir/data/permutations.csv"
```

如需从平台重新生成 1,024 个规则世界，继续运行下列命令。该步骤只在临时目录生成新记录。三组命令均经本地复核，`cmp` 一致时无输出。

```sh
(cd "$work_dir" && GAWORLD_IGNORE_LOCAL_CONFIG=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python wage_run.py)
cmp "$work_dir/wages.csv" "$paper_dir/data/wages.csv"
```

## S1　独立账本重算与敏感性分析

`estimate` 输出顺序为种子均值、蒙特卡洛标准误、负差数、零差数、正差数。每行条件统计按申请、受理、曾到账、结清、人均等待、实收金额和三个累计覆盖数排列。等待的总体均值取每个世界人均等待的均值。

```python
import csv
import itertools
import math
import statistics as st
from collections import defaultdict


def replay(rows, link, first, move):
    debt = {i: r["original_cents"] for i, r in rows.items()}
    principal = sum(debt.values())
    order, queue = sorted(rows), []
    sub, acc, start, full = {}, {}, {}, {}
    for day in range(1, 15):
        arrivals = []
        for i, r in rows.items():
            eligible = r["read_day"] + r["available_after"]
            if not link:
                eligible += r["directory_search_days"]
            if debt[i] and i not in sub and r["willing"] and day >= eligible:
                sub[i] = day
                arrivals.append((r["priority"], i))
        queue.extend(i for _, i in sorted(arrivals))
        for i in queue[:2]:
            acc[i] = day
        queue = queue[2:]
        cash = principal * {3: 25, 7: 20, 12: 20}.get(day, 0) // 100
        for i in sorted(order, key=lambda i: first and i not in acc):
            if cash == 0:
                break
            if debt[i] == 0:
                continue
            pay = min(cash, debt[i])
            cash -= pay
            debt[i] -= pay
            start.setdefault(i, day)
            if debt[i] == 0:
                full[i] = day
            if move:
                order.remove(i)
                order.append(i)
        assert cash == 0
    return {
        i: (sub.get(i), acc.get(i), start.get(i), full.get(i), rows[i]["original_cents"] - debt[i])
        for i in rows
    }


def decode(k, x):
    if not x:
        return None
    if k == "priority":
        return float(x)
    if k == "willing":
        return x == "True"
    return int(x)


seeds = range(1000, 1256)
groups = ["00", "10", "01", "11"]
raw = defaultdict(dict)
with open("wages.csv") as f:
    for x in csv.DictReader(f):
        r = {k: decode(k, v) for k, v in x.items()}
        key = r["seed"], x["link"] + x["first"]
        assert r["id"] not in raw[key]
        raw[key][r["id"]] = r
assert len(raw) == 1024
results = {}
for s, g in itertools.product(seeds, groups):
    rows = raw[s, g]
    assert len(rows) == 24
    for i, r in rows.items():
        assert all(
            r[k] == raw[s, "00"][i][k]
            for k in "willing due_cents read_day available_after directory_search_days priority original_cents".split()
        )
    for move in (True, False):
        y = replay(rows, int(g[0]), int(g[1]), move)
        if move:
            for i, r in rows.items():
                assert y[i] == tuple(
                    r[k] for k in "submitted accepted first_credit fully_paid recovered_cents".split()
                )
        results[s, g, move] = y


def summarize(q):
    waits = [(r[2] or 15) - 1 for r in q]
    return [sum(r[k] is not None for r in q) for k in range(4)] + [
        st.mean(waits),
        sum(r[4] for r in q) / 100,
        *[sum(r[2] is not None and r[2] <= d for r in q) for d in (3, 7, 12)],
    ]


def estimate(a):
    return (
        round(st.mean(a), 6),
        round(st.stdev(a) / math.sqrt(len(a)), 6),
        sum(x < 0 for x in a),
        sum(x == 0 for x in a),
        sum(x > 0 for x in a),
    )


for move in (True, False):
    print("move", move)
    z = {(s, g): summarize(list(results[s, g, move].values())) for s, g in itertools.product(seeds, groups)}
    for g in groups:
        print(
            g,
            "totals/mean per world",
            [(round(sum(t), 4), round(st.mean(t), 6)) for t in zip(*(z[s, g] for s in seeds))],
        )

    def contrast(a, b, j):
        return [z[s, b][j] - z[s, a][j] for s in seeds]

    for a, b in [("00", "10"), ("00", "01"), ("10", "11"), ("01", "11")]:
        print(b, "minus", a, [estimate(contrast(a, b, j)) for j in range(5)])
    interaction = [x - y for x, y in zip(contrast("10", "11", 4), contrast("00", "01", 4))]
    print("interaction", estimate(interaction))
    for j in (6, 7, 8):
        print("reach", j, estimate(contrast("10", "11", j)))
    for eligible in (True, False):
        cohort = [(s, i) for s in seeds for i, r in raw[s, "00"].items() if r["willing"] == eligible]
        print("willing", eligible, len(cohort))
        for g in groups:
            print(g, summarize([results[s, g, move][i] for s, i in cohort]))
    if move:
        original = contrast("10", "11", 4)
    else:
        print("order effect", estimate([x - y for x, y in zip(original, contrast("10", "11", 4))]))
    changes = [sum(contrast("10", "11", j)) for j in (6, 7, 8)]
    delta = -sum(n * d for n, d in zip(changes, (4, 5, 3)))
    assert math.isclose(delta, 24 * sum(contrast("10", "11", 4)))
    print("reach changes / person-days", changes, delta)
    for eligible in (True, False):
        ids = [(s, i) for s in seeds for i, r in raw[s, "00"].items() if r["willing"] == eligible]
        diff = []
        for k in (2, 4):
            end = 15 if k == 2 else 0
            diff.append(
                sum(
                    (results[s, "11", move][i][k] or end) - (results[s, "10", move][i][k] or end)
                    for s, i in ids
                )
            )
        print("willing / person-days / cents", eligible, *diff)


with open("worlds.csv", "w", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(
        "seed move link first submitted accepted credited full wait_days_sum recovered_cents day3 day7 day12".split()
    )
    for s, move, g in itertools.product(seeds, (True, False), groups):
        vals = list(results[s, g, move].values())
        v = summarize(vals)
        w.writerow(
            [s, int(move), *g, *v[:4], sum((r[2] or 15) - 1 for r in vals), sum(r[4] for r in vals), *v[6:]]
        )
```

## S2　规程穷举与留出序列置换

先重建每一轮的公开选择，再冻结最终规程。重排不改变测试人物的询问顺序，第一组排列为原分配。每种方案同时重排转借与集中归还两段事件。

```python
import csv
import itertools
import statistics as st
from collections import defaultdict

from gaworld.creativity import cabinet as c


def score(policy, perm=c.PEOPLE):
    relabel = dict(zip(c.PEOPLE, perm))
    costs = []
    trace = []
    for scene in ("ordinary", "transfer", "rush"):
        tape = c.event_tape(scene, 42 if scene == "ordinary" else 1042)
        if scene != "ordinary":
            tape = [(t, k, u, relabel.get(p, p)) for t, k, u, p in tape]
        res = c.evaluate(policy, tape)
        costs.append(res["total_seconds"])
        if scene != "ordinary":
            trace.extend((r["cue"], tuple(r["visits"]), r["seconds"]) for r in res["searches"])
            trace.extend((r["op"], r["wait"], r["seconds"]) for r in res["transactions"])
    return costs, tuple(trace)


policies = {
    p: score(dict(zip(c.ORIGINAL, p)))[0]
    for p in itertools.product(c.LAYOUTS, c.OPERATIONS, c.OPERATIONS, c.OPERATIONS)
}
assert len(policies) == 192
best = min(v[0] for v in policies.values())
print("public optima", [(p, v, sum(v[1:])) for p, v in policies.items() if v[0] == best])
opt = min(sum(v[1:]) for v in policies.values())
print("test optima", [p for p, v in policies.items() if sum(v[1:]) == opt])
ref = score(c.ORIGINAL)[0]
print("unmarked", ref)
choices = defaultdict(lambda: dict(c.ORIGINAL))
summary = defaultdict(list)
with open("cabinet.csv") as f:
    for r in csv.DictReader(f):
        key = r["arm"], int(r["id"])
        proposal = {k: r[k] for k in c.ORIGINAL}
        old = score(choices[key])[0][0]
        new = score(proposal)[0][0]
        assert [old, new, int(new < old)] == [int(r[k]) for k in ("before", "trial", "keep")]
        if new < old:
            choices[key] = proposal
        if r["round"] == "2":
            t, sig = score(choices[key])
            assert t[1:] == [int(r["final_transfer"]), int(r["final_rush"])]
            ok = t[1] < ref[1] and t[2] < ref[2]
            summary[key[0]].append(
                (sum(t[1:]), ok, sig, new < old, int(r["input_chars"]), int(r["output_chars"]))
            )
for arm, rows in summary.items():
    t, valid, sigs, better, inputs, outputs = zip(*rows)
    print(
        arm,
        t,
        st.mean(t),
        sum(valid),
        len({s for s, v in zip(sigs, valid) if v}),
        sum(better),
        sum(inputs),
        sum(outputs),
    )
assert len(choices) == 18
for other in ("baseline", "prompt"):
    differences = []
    for perm in itertools.permutations(c.PEOPLE):
        costs = {k: sum(score(p, perm)[0][1:]) for k, p in choices.items()}
        diff = [costs["creativity", i] - costs[other, i] for i in (2, 3, 4, 25, 31, 32)]
        if perm == c.PEOPLE:
            print(other, "original", diff, st.mean(diff), st.median(diff))
        differences.append(st.mean(diff))
    print(
        other,
        st.mean(differences),
        min(differences),
        max(differences),
        sum(d < 0 for d in differences),
        sum(d > 0 for d in differences),
    )

with open("space.csv", "w", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow([*c.ORIGINAL, "public", "transfer", "rush", "total"])
    for p, v in policies.items():
        w.writerow([*p, *v, sum(v[1:])])
with open("permutations.csv", "w", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["permutation", "arm", "id", "total"])
    for perm in itertools.permutations(c.PEOPLE):
        for (a, i), p in choices.items():
            w.writerow(["".join(perm), a, i, sum(score(p, perm)[0][1:])])
```

## S3　生成四种清偿条件

分配种子为 1000 到 1255。下列代码用通用编号代替人名，每个种子内检查四个世界的外生抽样完全相同，并检查每笔欠款恒等式与每个世界的累计拨款。

```python
import contextlib
import csv
import io
import itertools
import json
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from gaworld.legal import wage_relief as wage

FIELDS = "id willing due_cents read_day available_after directory_search_days priority original_cents submitted accepted first_credit fully_paid recovered_cents".split()


def run_seed(seed):
    rows = []
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        roster = root / "roster.json"
        roster.write_text(json.dumps([{"id": i, "name": f"R{i:02}"} for i in range(1, 25)]))
        frozen = None
        for link, first in itertools.product([0, 1], repeat=2):
            folder = root / f"{link}{first}"
            folder.mkdir()
            with contextlib.redirect_stdout(io.StringIO()):
                wage.run(roster, folder, seed, 14, bool(link), bool(first))
            data = json.loads((folder / "records" / wage.FILENAME).read_text())
            if frozen is None:
                frozen = data["frozen"]
            assert data["frozen"] == frozen
            assert len(data["residents"]) == 24
            debt = data["metrics"]["original_cents"]
            assert data["metrics"]["recovered_cents"] == sum(debt * k // 100 for k in (25, 20, 20))
            for r in data["residents"]:
                assert r["original_cents"] == r["remaining_cents"] + r["recovered_cents"]
                rows.append([seed, link, first] + [r[k] for k in FIELDS])
    return rows


if __name__ == "__main__":
    with ProcessPoolExecutor(max_workers=3) as pool, open("wages.csv", "w", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["seed", "link", "first"] + FIELDS)
        for rows in pool.map(run_seed, range(1000, 1256)):
            writer.writerows(rows)
```

