from collections import Counter

import pytest

from gaworld.human_behavior.time_use import compare_time_use, markdown


def day(person, weekday, **minutes):
    return {"person": person, "weekday": weekday, "minutes": Counter(minutes)}


def test_week_mix_and_age_group_denominators():
    agents = {"agent:a": {"age_years": 59}, "agent:b": {"age_years": 60}}
    profiles = {"profile:a": {"legacy_snapshot": {"gender": "女"}}}
    days = [
        day("a", 1, work_or_study=420),
        day("b", 1),
        day("a", 6, work_or_study=140),
        day("b", 6, commute=20),
    ]
    report = compare_time_use(days, agents, profiles, True)
    rows = {(r["group"], r["activity"]): r for r in report["rows"]}
    work = rows["全体", "有酬劳动"]
    assert work["simulated"] == pytest.approx(
        {"participation_pct": 50, "participant_minutes": 340, "all_minutes": 170}
    )
    assert work["difference"]["all_minutes"] == pytest.approx(-37)
    assert rows["全体", "交通出行"]["simulated"]["participation_pct"] == pytest.approx(100 / 7)
    assert rows["60岁及以上", "有酬劳动"]["simulated"]["participant_minutes"] is None
    assert rows["18–59岁", "有酬劳动"]["reference"]["all_minutes"] is None
    assert rows["18–59岁", "陪伴照料家人"]["difference"]["all_minutes"] is None
    assert rows["女性", "有酬劳动"]["residents"] == 1
    assert rows["男性", "有酬劳动"]["basis"] == "empty_group"
    assert "缺少样本" in markdown(report)


def test_single_day_has_observed_values_and_no_weekly_gaps_or_unpaid_work():
    result = compare_time_use(
        [day("a", 0, work_or_study=60, care=30)], {"agent:a": {"age_years": 42}}, {}, False
    )
    work, _, care = result["rows"][:3]
    assert work["simulated"] == {"participation_pct": 0, "participant_minutes": None, "all_minutes": 0}
    assert care["basis"] == "observed_days_only" and care["simulated"]["participant_minutes"] == 30
    assert all(value is None for r in result["rows"] for value in r["difference"].values())
