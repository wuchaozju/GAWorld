"""Hand-constructed gate examples independent of the executing policy."""

from __future__ import annotations


def examples() -> dict:
    agents = {
        f"a{i}": {
            "occupation": "home" if i % 5 == 0 else "worker",
            "care_obligation": i % 3 == 0,
            "wake_s": 21600 + i * 137,
            "home_id": f"home{i // 2}",
        }
        for i in range(10)
    }
    simulation = {"horizon_s": 7 * 86400, "days": 7, "disruption": False}

    def day_rows(aid: str, agent: dict, day: int, synchronize: bool) -> list[dict]:
        rows: list[dict] = []
        cursor = 0

        def block(activity: str, end: int) -> None:
            nonlocal cursor
            if end > cursor:
                rows.append(
                    {
                        "agent_id": aid,
                        "activity": activity,
                        "start_s": day * 86400 + cursor,
                        "end_s": day * 86400 + end,
                    }
                )
            cursor = end

        def free(end: int) -> None:
            while cursor < end:
                block("leisure" if len(rows) % 2 else "housework", min(end, cursor + 2700))

        wake = 21600 if synchronize else agent["wake_s"]
        block("sleep", wake)
        block("personal_care", wake + 1800)
        block("meal", wake + 3600)
        working = agent["occupation"] == "worker" and day < 5
        if working:
            free(30600)
            block("commute", 31500)
            block("work_or_study", 43200)
        else:
            free(43200)
        block("meal", 45000)
        if working:
            block("work_or_study", 61200)
            block("commute", 62100)
        free(64800)
        if agent["care_obligation"]:
            block("care", 66600)
        else:
            free(66600)
        block("meal", 68400)
        free(79200)
        block("sleep", 86400)
        return rows

    def construct(*, synchronize: bool = False) -> list[dict]:
        return [
            row
            for aid, agent in agents.items()
            for day in range(7)
            for row in day_rows(aid, agent, day, synchronize)
        ]

    positive = construct()

    def replace(activity: str) -> list[dict]:
        rows = []
        for row in positive:
            if row["activity"] != activity:
                rows.append(row)
                continue
            cursor = row["start_s"]
            while cursor < row["end_s"]:
                end = min(cursor + 2700, row["end_s"])
                rows.append(row | {"activity": "leisure", "start_s": cursor, "end_s": end})
                cursor = end
        return rows

    return {
        name: (agents, episodes, simulation)
        for name, episodes in {
            "positive": positive,
            "all_wait": [row | {"activity": "wait"} for row in positive],
            "synchronized": construct(synchronize=True),
            "missed_work": replace("work_or_study"),
            "missed_care": replace("care"),
        }.items()
    }
