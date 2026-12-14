"""Run the offline, paired Suzhou voucher backtest from a pre-issue protocol."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np

from gaworld.background import population


def draws(n: int, days: int, seed: int, annual: float, spec: dict) -> tuple:
    pop = population.Population.create(population.Scenario(size=n, seed=seed))
    household = pop.columns["household"]
    rng = np.random.default_rng(seed)
    propensity = np.exp(
        rng.normal(0, spec["household_dispersion"], int(household.max()) + 1)[household]
        + rng.normal(0, spec["resident_dispersion"], n)
    )
    scale = spec["daily_dispersion"]
    shocks = rng.lognormal(-(scale**2) / 2, scale, (days, n))
    planned = np.rint(annual * 100 / 365 * propensity / propensity.mean() * shocks).astype(np.int64)
    return planned, rng.random((days, n)), rng.random(n), household


def paired(sample: tuple, spec: dict, p: float, active_days: int, first_fraction: float, mpc: float) -> tuple:
    planned, opportunity, wallet, _ = sample
    balance = np.full(wallet.size, spec["face_cents"], dtype=np.int64)
    activated = wallet < spec["reference"]["claims"] / spec["reference"]["awards"]
    days, n = planned.shape
    lag = spec["shift_lag_days"]
    shifts = np.zeros((days + lag, n), dtype=np.int64)
    paid_back = np.zeros(n, dtype=np.int64)
    due = np.zeros(n, dtype=np.int64)
    treated = np.zeros(n, dtype=np.int64)
    daily = []
    beta = spec["shift_fraction"]
    for day, spending in enumerate(planned):
        due += shifts[day]
        repayment = np.minimum(spending, due)
        due -= repayment
        paid_back += repayment
        baseline_purchase = spending - repayment
        hazard = 1 - (1 - p) ** (first_fraction if day == 0 else 1)
        eligible = (day < active_days) & activated & (opportunity[day] < hazard)
        # Base, induced, and brought-forward portions finance a voucher-eligible basket.
        available = np.floor(baseline_purchase / (1 - mpc - beta)).astype(np.int64)
        redeemed = np.where(eligible, np.minimum(balance, available), 0)
        balance -= redeemed
        induced = np.rint(mpc * redeemed).astype(np.int64)
        brought = np.rint(beta * redeemed).astype(np.int64)
        shifts[day + lag] = brought
        purchase = baseline_purchase + induced + brought
        # Rounding two components separately can move the basket by one cent.
        purchase = np.maximum(purchase, redeemed)
        treated += purchase
        daily.append(
            [int(a.sum()) for a in (spending, purchase, redeemed, purchase - redeemed, brought, repayment)]
        )
    return np.array(daily), planned.sum(axis=0), treated, spec["face_cents"] - balance


def run(spec: dict, out: Path) -> dict:
    ref = spec["reference"]
    n, seed = spec["sample"], spec["seed"]
    ref_sample = draws(n, ref["valid_days"], spec["reference_seed"], ref["annual_spend_yuan"], spec)
    target = ref["redeemed_yuan"] / (ref["awards"] * ref["face_yuan"])
    low, high = 0.0, 1.0
    for _ in range(24):
        p = (low + high) / 2
        spent = paired(
            ref_sample, spec, p, ref["valid_days"], ref["first_day_fraction"], spec["new_spend_fraction"]
        )[3]
        if spent.mean() / spec["face_cents"] < target:
            low = p
        else:
            high = p
    p = (low + high) / 2
    fit = paired(
        ref_sample, spec, p, ref["valid_days"], ref["first_day_fraction"], spec["new_spend_fraction"]
    )[3]
    sample = draws(n, spec["calendar_days"], seed, spec["local_annual_spend_yuan"], spec)
    weight = spec["awards"] / n
    estimates = []
    for mpc in (0.10, spec["new_spend_fraction"], 0.40):
        for factor in (0.65, 1.0, 1.35):
            stats, baseline, treatment, redeemed = paired(
                sample, spec, 1 - (1 - p) ** factor, spec["valid_days"], spec["first_day_fraction"], mpc
            )
            assert np.all((redeemed >= 0) & (redeemed <= spec["face_cents"]))
            assert stats[:, 2].sum() == redeemed.sum()
            assert baseline.sum() == stats[:, 0].sum() and treatment.sum() == stats[:, 1].sum()
            assert np.array_equal(stats[:, 1], stats[:, 2] + stats[:, 3])
            assert not stats[spec["valid_days"] :, 2].any()
            row = {
                "mpc": mpc,
                "opportunity_scale": factor,
                "amount_rate": redeemed.mean() / spec["face_cents"],
                "subsidy_yuan": redeemed.sum() * weight / 100,
                "net_30d_yuan": (treatment - baseline).sum() * weight / 100,
                "control_yuan": baseline.sum() * weight / 100,
                "policy_yuan": treatment.sum() * weight / 100,
            }
            estimates.append(row)
            if mpc == spec["new_spend_fraction"] and factor == 1.0:
                central = row
                np.savez_compressed(
                    out / "pairs.npz",
                    resident_id=np.arange(1, n + 1),
                    household_id=sample[3] + 1,
                    control_cents=baseline,
                    policy_cents=treatment,
                    voucher_cents=redeemed,
                )
                with (out / "daily.csv").open("x") as f:
                    writer = csv.writer(f)
                    writer.writerow(
                        (
                            "date",
                            "control_yuan",
                            "policy_yuan",
                            "subsidy_yuan",
                            "out_of_pocket_yuan",
                            "brought_forward_yuan",
                            "repaid_yuan",
                        )
                    )
                    for day, values in enumerate(stats):
                        writer.writerow(
                            [
                                date.fromisoformat(spec["start"]) + timedelta(days=day),
                                *(values * weight / 100),
                            ]
                        )
    return {
        "point": central,
        "sensitivity": estimates,
        "weight": weight,
        "reference_target": target,
        "reference_fit": fit.mean() / spec["face_cents"],
        "fitted_probability": p,
        "simple_transfer_rate": target,
        "simple_transfer_subsidy_yuan": target * spec["awards"] * spec["face_cents"] / 100,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("protocol", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(args.protocol, args.output / "protocol.json")
    shutil.copyfile(__file__, args.output / "runner.py")
    shutil.copyfile(population.__file__, args.output / "population.py")
    result = run(json.loads(args.protocol.read_text()), args.output)
    result["numpy"] = np.__version__
    (args.output / "prediction.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(args.output.iterdir())}
    lock = {"frozen_utc": datetime.now(UTC).isoformat(), "sha256": files}
    (args.output / "lock.json").write_text(json.dumps(lock, indent=2) + "\n")
    print(
        json.dumps(
            {
                "point": result["point"],
                "lock_sha256": hashlib.sha256((args.output / "lock.json").read_bytes()).hexdigest(),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
