# Paired social simulation experiments in GAWorld
> **Type** Supplementary material | **Status** Available | **Updated** 2026-12-13 | [GAWorld documentation](https://github.com/wuchaozju/GAWorld/blob/ea8036223590ab9bcb681d1e6853ad48e880a89d/docs/README.en.md)

## Building the paper

`main.tex` contains the English manuscript, references and Figure 1. The vector graphics for Figures 2 and 3 are in `figures/`. The manuscript uses XeLaTeX, TikZ and TeX Gyre fonts. We used TeX Live 2026. Run XeLaTeX twice from this directory to resolve cross-references.

```sh
xelatex -halt-on-error main.tex
xelatex -halt-on-error main.tex
```

The manuscript lists no authors or affiliations. All reported outcomes come from simulations. The files contain no data from human participants, raw conversations or credentials.

## Data provenance and scope

We used GAWorld commit `ea8036223590ab9bcb681d1e6853ad48e880a89d` and verified the calculations with Python 3.12.9 and SQLite 3.45.3. Run Python with assertions enabled. The `-O` flag disables the checks in these scripts.

**Shared tool cabinet.** We replayed the local archive dated 10 December 2026 at `output/research/creativity-20261210/paired/`. We read `protocol.json`, `methods.json` and the `call-*.json` files for the main experiment. For each model call, we checked the input against the archive and used the saved response. We reconstructed the experience shared across conditions with `gaworld.work.project_methods.repertoire` and each experimental run with `gaworld.creativity.experiment.cell`. We then compared each run with its `result.json` and checked the three workflow summaries against `summary.json`.

The main analysis covers profiles 02, 03, 04, 25, 31 and 32 under three conditions each. Each profile required one call to extract prior experience and six calls per condition across two rounds. We checked 114 input–response pairs in total. We excluded two runs that swapped prior experiences between profiles, a city demonstration and pilot trials. The subscription backend did not record the exact model identifier. This package supports rescoring from the parsed procedures. It omits the original conversations and cannot reproduce the original model responses from scratch.

**Wage arrears.** The program in Section S3 generated a separate dataset. The GAWorld dashboard offers two preset comparisons between pairs of worlds. We called `gaworld.legal.wage_relief.run` directly to include the combination of directory-only access and priority for accepted claims. Each condition ran in its own temporary directory. We saved the resident outcomes before deleting the temporary ledgers. An earlier six-seed experiment informed the research question. Its observations are excluded from the present analysis.

The platform reads debts in database row order and updates transactions by replacing rows in `gaworld/organizations/store.py`. When priority applies, `gaworld/organizations/service.py` processes accepted claims first and preserves the current ledger order within each group. The independent in-memory calculation reproduces the observed ordering by moving partially paid balances to the back. Turning off this step leaves those balances in their original positions.

**Interpretation.** This exploratory study examines simulation methods. We designed the exhaustive search, borrower permutations and independent ledger analysis after reviewing the earlier experiments. The world is the unit of replication in each of the four wage conditions. The Monte Carlo standard error across seeds measures simulation variability and does not quantify uncertainty about any real population.

## Data dictionary

All files are UTF-8 CSVs. Row counts exclude headers. A blank date indicates that the event had not occurred by the end of day 14. Monetary amounts in the CSVs are in cents, with 100 cents per simulated yuan.

| File | Rows | Contents and use |
| --- | ---: | --- |
| `data/cabinet.csv` | 36 | Two rounds per profile and workflow, recording the procedure, adoption decision and times (Table 1). |
| `data/space.csv` | 192 | All valid procedure encodings. `public` is the public trial time. `total` sums only the two held-out times (Figure 2A). |
| `data/permutations.csv` | 432 | Scores for 18 fixed procedures under each of 24 borrower permutations applied to both held-out scenarios (Figure 2B). |
| `data/wages.csv` | 24,576 | Resident records for 256 seeds, four platform worlds per seed and 24 residents per world (Tables 2–4). |
| `data/worlds.csv` | 2,048 | Each ordering rule has 1,024 rows. Moving balances to the back reproduces the platform results. Retaining their positions gives the independent alternative calculation (Figure 3). |

### Tool cabinet

- The `arm` values `baseline`, `prompt` and `creativity` denote the standard, extra-prompt and two-candidate workflows, respectively.
- `layout` specifies the record system. The `borrow`, `handoff` and `give_back` fields specify what to record at checkout, transfer and return. When `invalid=1`, the row shows the executable procedure retained after a failed submission.
- `before` and `trial` give the incumbent and trial times in simulated seconds. `keep` records whether the trial procedure was adopted.
- On the second-round row, `final_transfer` and `final_rush` give the final times in the two held-out scenarios. The `calls`, `input_chars` and `output_chars` fields sum both rounds. Character counts use Python string lengths. They do not measure model tokens.
- The four positions of `permutation` identify the replacements for borrowers 甲, 乙, 丙 and 丁, in that order. The order in which households are queried stays fixed.

### Wage arrears

- `link` indicates whether a direct link supplements the directory. `first` indicates priority for accepted claims. A two-digit condition code gives `link` first and `first` second.
- `move=1` means “move to back” and `move=0` means “retain position” for the unpaid portion of a partially settled debt.
- `willing` records willingness to file, fixed before the simulation. The random value `priority` orders only those who file on the same day.
- `due_cents`, `original_cents` and `recovered_cents` give wages due, arrears after any initial payment and cumulative payments towards those arrears, respectively.
- `read_day` is the day the resident reads the notice. `available_after` is the subsequent delay until the resident is available to file. `directory_search_days` is the extra delay for locating the filing page through the directory.
- In `wages.csv`, `submitted`, `accepted`, `first_credit` and `fully_paid` give the days of filing, acceptance, first payment towards arrears and full settlement, respectively.

### World summaries

In `worlds.csv`, `submitted`, `accepted`, `credited` and `full` count residents who filed, had a claim accepted, received any payment towards arrears or received full settlement. The `day3`, `day7` and `day12` columns count those who had received at least one payment towards arrears by each date. The `wait_days_sum` field sums days spent waiting for the first such payment across all 24 residents.

To obtain the paired difference in equation (2), match worlds by seed and ordering rule, subtract `wait_days_sum` in condition 10 from its value in condition 11 and divide by 24. Compute the mean and Monte Carlo standard error across seed-level differences.

## Reproducing the results

Run the commands from this directory in the same shell session. The first block extracts three Python programs from this README into a temporary directory and leaves the supplied CSVs unchanged. The independent ledger calculation needs only the Python standard library. Rescoring the cabinet procedures and regenerating the platform worlds require the specified GAWorld commit and a Python environment with the project dependencies installed. If the package is outside the repository, set `GAWORLD_REPO` to the root of your local GAWorld Git checkout.

### 1. Recalculate the wage outcomes and compare the world summaries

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

### 2. Rescore the tool cabinet procedures

Extract the core package from the specified commit and compare the two regenerated files with the supplied data. This step requires no model calls.

```sh
repo="${GAWORLD_REPO:-$(git rev-parse --show-toplevel)}"
rev=ea8036223590ab9bcb681d1e6853ad48e880a89d
git -C "$repo" archive "$rev" gaworld | tar -xf - -C "$work_dir"
(cd "$work_dir" && GAWORLD_IGNORE_LOCAL_CONFIG=1 python cabinet_audit.py)
cmp "$work_dir/space.csv" "$paper_dir/data/space.csv"
cmp "$work_dir/permutations.csv" "$paper_dir/data/permutations.csv"
```

### 3. Regenerate the 1,024 rule-based worlds

This optional step writes new records only in the temporary directory. We verified all three sets of commands locally. Each `cmp` command is silent when its two files are byte-for-byte identical.

```sh
(cd "$work_dir" && GAWORLD_IGNORE_LOCAL_CONFIG=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python wage_run.py)
cmp "$work_dir/wages.csv" "$paper_dir/data/wages.csv"
```

## S1. Independent ledger calculation and sensitivity analysis

The `estimate` function returns the mean across seeds, the Monte Carlo standard error and the numbers of negative, zero and positive differences, in that order. Each condition summary lists the counts of filings, acceptances, residents receiving any payment towards arrears and residents paid in full, followed by mean waiting time, total payments and three cumulative counts of residents receiving payments. The overall mean waiting time is the mean of the world-level averages.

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

## S2. Exhaustive procedure search and held-out borrower permutations

The program reconstructs the decision after each public trial and then fixes the final procedures. The first permutation is the original assignment. Each permutation applies to both the transfer and simultaneous-return scenarios while preserving the household search order.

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

## S3. Generating all four wage conditions

The program uses seeds 1000 through 1255 and generic identifiers in place of names. Within each seed, it checks that the four worlds share the same exogenous draws. It also checks that payments plus the outstanding balance equal the initial debt for every resident and that total payments match the funds released in each world.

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
