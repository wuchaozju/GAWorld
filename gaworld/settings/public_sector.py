"""Public sector defaults: which government runs the city, and its policies."""

from __future__ import annotations

from typing import Any


def _policies(**overrides: Any) -> dict[str, Any]:
    # Neutral values: a lever left here changes nothing about the economy.
    policies: dict[str, Any] = {
        "income_tax_exemption": None,
        "income_tax_rate_scale": 1.0,
        "social_insurance_rate_scale": 1.0,
        "medical_reimbursement": None,
        "min_hourly_wage": None,
        "unemployment_benefit_daily": 0.0,
        "pension_daily": 0.0,
        "basic_income_daily": 0.0,
    }
    policies.update(overrides)
    return policies


def public_sector_settings() -> dict[str, Any]:
    return {
        # Public sector: the government in office and the policies it runs.
        # Off by default; while off nothing here touches a run.
        "public_sector": {
            "enabled": False,
            # Key into `governments` below.
            "government": "baseline",
            # Each resident's first perception of the day carries a one-line
            # brief of the government and the policies that touch them.
            "announce": True,
            # Changes of government during a run: [{"day": 30, "government":
            # "welfare", "note": "换届"}]. Applied at that day's start.
            "schedule": [],
            # Which optional subsystems are assembled. Each one is a separate
            # plugin package; the core does not know they exist.
            "modules": {"opinion": False, "elections": False, "services": False},
            "options": {
                # What the government does when it runs out of money:
                # "debt" borrows and pays interest, "austerity" brakes the
                # adjustable spending, "freeze" stops new decrees.
                "deficit_policy": "debt",
                # The warning line: debt over annualized revenue.
                "deficit_limit": 0.30,
                # Running the programs costs what running them costs.
                "admin_cost_rate": 0.02,
                # How far a policy moves toward its target each day.
                "execution_rate": 0.25,
                # How many days pass before a policy starts moving.
                "execution_delay_days": 1,
                # Where the residents' attitude comes from: "llm" asks the
                # model (and falls back to the deterministic conclusion when
                # it is unavailable), "deterministic" skips the model
                # altogether — cheaper, and exactly reproducible.
                "opinion_source": "llm",
                # How an election happens: "off" never, "scheduled" when the
                # term is up, "event" only when the intervention asks for one.
                "elections_mode": "off",
            },
            "governments": {
                "baseline": {
                    "name": "现行体制",
                    "description": "沿用经济系统里的税率、社保和最低时薪，不额外发放任何补贴。",
                    "policies": _policies(),
                },
                "welfare": {
                    "name": "福利型政府",
                    "description": "高税收、高福利：提高起征点和报销比例，给失业者和老人按天发钱，钱来自更高的税和社保。",
                    "policies": _policies(
                        income_tax_exemption=6000.0,
                        income_tax_rate_scale=1.3,
                        social_insurance_rate_scale=1.2,
                        medical_reimbursement=[0.70, 0.95],
                        min_hourly_wage=12.0,
                        unemployment_benefit_daily=80.0,
                        pension_daily=120.0,
                    ),
                    # What this government promises on the stump. Winning an
                    # election turns these into commitments it is held to.
                    "promises": [
                        {
                            "lever": "pension_daily",
                            "floor": 120.0,
                            "eligible": "age>=60",
                            "note": "不削减老年人养老金",
                        },
                    ],
                },
                "minimal": {
                    "name": "小政府",
                    "description": "低税负、少干预：税和社保都减，医保报销少，不设失业救济和养老金，市场自己解决。",
                    "policies": _policies(
                        income_tax_exemption=5000.0,
                        income_tax_rate_scale=0.6,
                        social_insurance_rate_scale=0.6,
                        medical_reimbursement=[0.20, 0.50],
                        min_hourly_wage=5.0,
                    ),
                },
                "developmental": {
                    "name": "发展型政府",
                    "description": "稳就业、保底线：税负不变，最低时薪上调，失业有救济、老人有基本养老金。",
                    "policies": _policies(
                        min_hourly_wage=10.0,
                        unemployment_benefit_daily=40.0,
                        pension_daily=60.0,
                    ),
                    "promises": [
                        {
                            "lever": "min_hourly_wage",
                            "floor": 10.0,
                            "eligible": "all",
                            "note": "最低时薪不低于 10 元",
                        },
                    ],
                },
                "austerity": {
                    "name": "紧缩型政府",
                    "description": "财政吃紧：加税、提社保缴费，压低报销比例，救济和养老金只保最低水平。",
                    "policies": _policies(
                        income_tax_exemption=4000.0,
                        income_tax_rate_scale=1.15,
                        social_insurance_rate_scale=1.1,
                        medical_reimbursement=[0.40, 0.70],
                        unemployment_benefit_daily=20.0,
                        pension_daily=50.0,
                    ),
                },
                "basic_income": {
                    "name": "基本收入试点",
                    "description": "每位居民每天无条件领一笔基本收入，用更高的所得税来付。",
                    "policies": _policies(
                        income_tax_rate_scale=1.4,
                        basic_income_daily=50.0,
                    ),
                    "promises": [
                        {
                            "lever": "basic_income_daily",
                            "floor": 50.0,
                            "eligible": "all",
                            "note": "基本收入试点不撤销",
                        },
                    ],
                },
            },
        },
    }
