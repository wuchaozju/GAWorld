"""District totals and a bounded resident page, all from one checkpoint."""

from dataclasses import asdict

import numpy as np

from .population import DISTRICTS, Population

PAGE_SIZE = 20


def district_counts(pop: Population) -> list[dict]:
    c = pop.columns
    home = c["home"]
    affected = c["affected"] > 0
    totals = np.bincount(home, minlength=DISTRICTS)
    people = np.bincount(home[affected], minlength=DISTRICTS)
    exposures = np.bincount(home, weights=c["affected"], minlength=DISTRICTS).astype(np.int64)
    missed = np.zeros(DISTRICTS, dtype=np.int64)
    for row in pop.days:
        missed += row["missed_by_home"]
    return [
        {
            "id": i + 1,
            "population": int(totals[i]),
            "people": int(people[i]),
            "exposures": int(exposures[i]),
            "missed": int(missed[i]),
            "diverted": int(exposures[i] - missed[i]),
        }
        for i in range(DISTRICTS)
    ]


def district_view(
    pop: Population,
    district: int | None,
    offset: int,
    resident: int | None,
    *,
    include_unaffected: bool = False,
) -> dict:
    districts = district_counts(pop)
    c = pop.columns
    home = c["home"]
    affected = c["affected"] > 0
    person = pop.resident(resident) if resident is not None else None
    if person:
        if not include_unaffected and not person["affected_days"]:
            raise ValueError("这位居民没有停运经历。")
        district = person["home_district"]
    district = district or max(districts, key=lambda d: d["people"])["id"]
    indices = np.flatnonzero(affected & (home == district - 1))
    if include_unaffected:
        indices = np.concatenate((indices, np.flatnonzero(~affected & (home == district - 1))))
    if resident is not None:
        offset = int(np.flatnonzero(indices == resident - 1)[0]) // PAGE_SIZE * PAGE_SIZE
    members = []
    for i in indices[offset : offset + PAGE_SIZE]:
        members.append(
            {"number": int(i) + 1, "days": int(c["affected"][i]), "missed": bool(c["last_missed"][i])}
        )
    history = [r for r in pop.interviews if person and r["foreground"]["id"] == person["id"]]
    return {
        "day": pop.day,
        "config": asdict(pop.scenario),
        "districts": districts,
        "district": district,
        "offset": offset,
        "page_size": PAGE_SIZE,
        "member_count": len(indices),
        "residents": members,
        "resident": person,
        "history": history,
        "followup": pop.followups.get(str(resident), []),
        "interviewed": list(dict.fromkeys(r["foreground"]["id"] for r in reversed(pop.interviews))),
    }
