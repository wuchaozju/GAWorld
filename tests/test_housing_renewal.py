from collections import Counter

import pytest

from gaworld.apps.research_api import handle_post


def run(**payload):
    result, status = handle_post("/api/research/policy/housing-renewal", payload)
    assert status == 200, result
    return result


def test_paired_renewal_and_first_month_accounts():
    report = run()
    assert [report[a]["moved"] for a in ("control", "candidate")] == [3, 0]
    for arm in ("control", "candidate"):
        branch = report[arm]
        residents = {p["id"]: p for p in branch["residents"]}
        assert Counter(r["home"] for r in branch["households"]) == branch["occupied"]
        assert all(n <= branch["capacity"][home] for home, n in branch["occupied"].items())
        for row in branch["households"]:
            assert all(residents[aid]["locations"]["home"] == row["home"] for aid in row["members"])
            assert row["rent_paid"] + row["subsidy"] == row["rent"]
            assert row["after_move"] == row["income"] - row["rent_paid"] - row["moving_cost"]
            assert row["closing_cash"] == row["opening_cash"] + row["after_move"]
            assert row["moving_cost"] == (650 if row["moved"] else 0)
        assert sum(r["subsidy"] for r in branch["households"]) == branch["subsidies_paid"]
    control = {row["household"]: row for row in report["control"]["households"]}
    assert control["H04"]["options"][1]["blocked"] == "moving_cash"
    assert control["H03"]["commute_minutes"] > report["candidate"]["households"][2]["commute_minutes"]


def test_same_order_and_null_effect_without_subsidy():
    flat = run(seed=33, subsidy=0)
    assert flat["control"] == flat["candidate"]
    assert flat["control"] == run(seed=33, subsidy=700)["control"]
    no_rooms = run(vacancies=0)
    assert all(no_rooms[arm]["moved"] == 0 for arm in ("control", "candidate"))
    assert run(subsidy=10000)["candidate"]["subsidies_paid"] == 5 * 3200


@pytest.mark.parametrize("payload", [{"seed": True}, {"vacancies": -1}, {"vacancies": 9}, {"subsidy": 2.5}])
def test_invalid_experiment_settings(payload):
    result, code = handle_post("/api/research/policy/housing-renewal", payload)
    assert code == 400 and result["error"]
