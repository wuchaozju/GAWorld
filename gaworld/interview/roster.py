"""Who is available to interview, across every city on disk.

The shared pool comes from city *bundles*. In a personal world, the interview
picker substitutes that world's own copy for its active city, matching the
interview child process. A city bundle is self-contained (``data/cities/<slug>/agents.csv`` +
``profiles.md``) and only one city is config-selected at a time, so building
the roster through the simulator's globals would show the residents of
exactly one city and make "跨城市" impossible by construction.

That has a consequence worth naming: this module reads the CSV and the
Markdown directly, with tolerant regexes, and never calls ``build_agent``.
It is a *catalogue*, not a simulation — it must not need a map, a memory
store, or a vector DB to tell you that 绍兴柯桥 has 80 residents. The real
agent, with its memory, is built later inside the per-city child process that
actually asks the questions.

Only the attributes that survive on disk can be breakdown axes. Notably
``industry`` cannot: it lives on the in-memory ``Person`` during synthesis and
is never written to the CSV or the profile, so offering it as an axis here
would silently bucket everyone into ``industry=none``. The axes below are the
ones that are really there.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

from gaworld.group.cohort import MIN_COHORT_SIZE, partition_cohorts
from gaworld.interview.schema import Respondent
from gaworld.logging_setup import get_logger
from gaworld.population.education import education_attributes
from gaworld.population.income import profile_monthly_income
from gaworld.population.schema import STATE_VAR_KEYS

if TYPE_CHECKING:
    from gaworld.city.bundle import CityBundle

_LOG = get_logger("gaworld.interview.roster")

PROJECT_ROOT = Path(__file__).resolve().parents[2]

#: Cohort axes offered by the panel — every one of them derivable from the
#: state CSV alone. See the module docstring on why ``industry`` is absent.
AVAILABLE_COHORT_AXES: tuple[str, ...] = ("age_band", "hukou", "gender", "district")

#: Default partition for a group interview. Age drives life stage, hukou
#: drives entitlement and belonging — the two axes a city survey most often
#: wants to cut by, and coarse enough to keep cohort counts (and therefore
#: cost) low.
DEFAULT_COHORT_AXES: tuple[str, ...] = ("age_band", "hukou")

#: The unnamed default world — the repo's own Hangzhou population, used when
#: no city bundle is selected. Its slug is the empty string throughout, which
#: is also what ``dashboard_config.json`` holds when no city is chosen.
DEFAULT_CITY_LABEL = "默认世界"

_PROFILE_SPLIT_RE = re.compile(r"^##\s*Profile\s*(\d+)\s*[｜|]\s*(.+)$", re.MULTILINE)
_JOB_RE = re.compile(r"\*\*职业与工作节奏\*\*：(.+)")


def _bundle(slug: str) -> CityBundle | None:
    from gaworld.city.bundle import CityNotFoundError, resolve_city

    try:
        return resolve_city(slug)
    except (CityNotFoundError, OSError, ValueError):
        return None


def _default_paths() -> tuple[Path, Path]:
    """CSV and profile paths for the default world, straight from config.

    Read at call time: the dashboard tests repoint these, and a module-level
    capture would grab the real ``data/`` before the patch landed.
    """
    from gaworld.settings import CONFIG

    csv_path = str(CONFIG.get("csv_path") or "data/hangzhou_agents_state_init.csv")
    md_path = str(CONFIG.get("md_path") or "data/hangzhou_profiles_with_names.md")
    return _abs(csv_path), _abs(md_path)


def _abs(path: str | Path) -> Path:
    candidate = Path(path)
    return candidate if candidate.is_absolute() else PROJECT_ROOT / candidate


def city_paths(slug: str) -> tuple[Path, Path]:
    """``(agents.csv, profiles.md)`` for ``slug``; ``""`` = default world."""
    if not str(slug or "").strip():
        return _default_paths()
    bundle = _bundle(slug)
    if bundle is None:
        raise ValueError(f"找不到城市 {slug!r}")
    return bundle.state_csv_path, bundle.profiles_md_path


def _jobs_by_id(md_path: Path) -> dict[int, str]:
    """Occupation text per agent id, or ``{}`` when the file is unusable.

    Free text, not a taxonomy — shown to the user so they can tell two
    residents apart in the picker, never used as a breakdown axis.
    """
    return _profiles_and_jobs(md_path)[1]


def _profiles_and_jobs(md_path: Path) -> tuple[dict[int, str], dict[int, str]]:
    """Extract jobs and full profile blocks in the same pass over the Markdown."""
    try:
        text = md_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}, {}
    profiles: dict[int, str] = {}
    jobs: dict[int, str] = {}
    matches = list(_PROFILE_SPLIT_RE.finditer(text))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        agent_id = int(match[1])
        profiles[agent_id] = text[match.start() : end]
        job = _JOB_RE.search(text, match.end(), end)
        if job:
            jobs[agent_id] = job.group(1).strip()[:60]
    return profiles, jobs


def profile_block(slug: str, agent_id: int) -> str:
    """One resident's profile Markdown, read straight from *slug*'s bundle.

    Lives here rather than in the city panel because this module already owns
    the knowledge of how a city's population files are laid out — the CSV, the
    Markdown, and the fact that ``""`` means the default world rather than a
    bundle. A second parser elsewhere would be a second thing to keep in step
    with the profile format.

    Returns ``""`` when the file or the block is missing: a resident with no
    profile is a real state (the CSV row can exist alone), and the caller
    renders that as "no profile" rather than failing the whole read.
    """
    _csv_path, md_path = city_paths(slug)
    return _profile_from_path(md_path, agent_id)


def _profile_from_path(md_path: Path, agent_id: int) -> str:
    try:
        text = md_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    matches = list(_PROFILE_SPLIT_RE.finditer(text))
    for index, match in enumerate(matches):
        if int(match.group(1)) != int(agent_id):
            continue
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        return text[match.start() : end].strip() + "\n"
    return ""


def load_population(slug: str) -> list[dict[str, Any]]:
    """Agent-shaped dicts for one city, read straight from its bundle.

    The shape matches what :func:`gaworld.group.cohort.partition_cohorts`
    expects (``id``, the axis attributes, and a ``state`` mapping), so the
    same rows serve both the individual picker and the cohort partition.
    """
    csv_path, md_path = city_paths(slug)
    return _population_from_paths(csv_path, md_path)


def _recruitment_paths(slug: str) -> tuple[Path, Path] | None:
    from gaworld.worlds import paths as world_paths

    # A specific other city remains a bundle browse. The default/current-city
    # picker in a user's world must see its edited seed, including additions.
    if world_paths.current_world() and (not slug or slug == world_paths.effective_config().get("city", "")):
        return Path(world_paths.state_csv_path()), Path(world_paths.profile_path())
    return None


def recruitment_population(slug: str) -> list[dict[str, Any]]:
    paths = _recruitment_paths(slug)
    return _population_from_paths(*paths) if paths else load_population(slug)


def recruitment_profile(slug: str, agent_id: int) -> str:
    paths = _recruitment_paths(slug)
    return _profile_from_path(paths[1], agent_id) if paths else profile_block(slug, agent_id)


def economic_population(slug: str) -> list[dict[str, Any]]:
    """A world-aware recruitment roster including the seed's economic attributes."""
    paths = _recruitment_paths(slug) or city_paths(slug)
    return _population_from_paths(*paths, include_economy=True)


def _population_rows(csv_path: Path) -> Iterator[tuple[int, dict[str, Any]]]:
    """Count and materialize exactly the same residents, even in hand-edited files."""
    if not csv_path.exists():
        return
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                agent_id = int(str(row.get("id") or "").strip())
            except (TypeError, ValueError):
                continue
            yield agent_id, row


def _population_from_paths(
    csv_path: Path, md_path: Path, *, include_economy: bool = False
) -> list[dict[str, Any]]:
    if not csv_path.exists():
        return []
    profiles, jobs = _profiles_and_jobs(md_path)
    people: list[dict[str, Any]] = []
    for agent_id, row in _population_rows(csv_path):
        state = {}
        for key in STATE_VAR_KEYS:
            try:
                state[key] = float(row.get(key, 0.5))
            except (TypeError, ValueError):
                state[key] = 0.5
        try:
            age = int(float(row.get("age") or 0))
        except (TypeError, ValueError):
            age = 0
        economic = {}
        if include_economy:
            income = (row.get("monthly_income") or "").strip()
            economic = {
                "employment": (row.get("employment") or "").strip(),
                "monthly_income": income if income else profile_monthly_income(profiles.get(agent_id, "")),
            }
        people.append(
            {
                "id": agent_id,
                "name": str(row.get("name") or f"#{agent_id}").strip(),
                "gender": str(row.get("gender") or "未知").strip(),
                "age": age,
                "hukou": str(row.get("hukou") or "未知").strip(),
                "residence": str(row.get("residence") or "").strip(),
                "job": str(row.get("job") or jobs.get(agent_id, "")),
                **education_attributes(row, profiles.get(agent_id, "")),
                **economic,
                "state": state,
            }
        )
    return people


def _demographics(person: dict[str, Any], slug: str) -> dict[str, str]:
    from gaworld.group.cohort import COHORT_AXES

    return {
        "city": slug or "default",
        "age_band": str(COHORT_AXES["age_band"](person)),
        "gender": person.get("gender") or "未知",
        "hukou": person.get("hukou") or "未知",
        "district": str(COHORT_AXES["district"](person)),
    }


def agent_respondents(slug: str, agent_ids: list[int] | None = None) -> list[Respondent]:
    """Individual residents of ``slug``, optionally filtered to ``agent_ids``."""
    wanted = {int(i) for i in agent_ids} if agent_ids else None
    respondents: list[Respondent] = []
    for person in load_population(slug):
        if wanted is not None and person["id"] not in wanted:
            continue
        demographics = _demographics(person, slug)
        # City-qualified, because populations are generated from the same name
        # pool: a cross-city survey routinely picks two 闫然s, and a transcript
        # that lists both as "闫然（35岁·男）" is unreadable.
        label = f"{person['name']}（{person['age']}岁·{person['gender']}）"
        if slug:
            label = f"{slug}·{label}"
        respondents.append(
            Respondent(
                kind="agent",
                city=slug,
                ref=str(person["id"]),
                label=label,
                demographics=demographics,
                size=1,
            )
        )
    return respondents


def cohort_respondents(
    slug: str,
    *,
    axes: list[str] | None = None,
    cohort_ids: list[str] | None = None,
) -> list[Respondent]:
    """Group agents for ``slug``: one respondent per cohort of its population.

    The returned respondents carry their member ids, which is what lets the
    child process rebuild the exact group the user picked without repeating
    (and possibly disagreeing with) this partition.
    """
    return _cohorts_from_people(slug, load_population(slug), axes, cohort_ids)


def _cohorts_from_people(
    slug: str, people: list[dict[str, Any]], axes: list[str] | None, cohort_ids: list[str] | None = None
) -> list[Respondent]:
    if not people:
        return []
    chosen = tuple(axes) if axes else DEFAULT_COHORT_AXES
    unknown = [axis for axis in chosen if axis not in AVAILABLE_COHORT_AXES]
    if unknown:
        raise ValueError(f"不支持的群体划分维度：{unknown}；可用：{list(AVAILABLE_COHORT_AXES)}")
    cohorts = partition_cohorts(people, axes=chosen, min_size=MIN_COHORT_SIZE)
    wanted = set(cohort_ids or [])
    respondents: list[Respondent] = []
    for cohort in cohorts:
        if wanted and cohort.id not in wanted:
            continue
        demographics = {"city": slug or "default"}
        for axis, value in zip(cohort.axes, cohort.key, strict=True):
            demographics[axis] = str(value)
        respondents.append(
            Respondent(
                kind="cohort",
                city=slug,
                ref=cohort.id,
                label=cohort.label(),
                demographics=demographics,
                size=cohort.size,
                members=list(cohort.members),
            )
        )
    return respondents


def _city_populations(
    selected: set[str] | None,
    *,
    interview: bool = False,
) -> Iterator[tuple[dict[str, Any], list[dict[str, Any]] | None]]:
    """Read one city at a time. Unselected cities need only a valid row count."""
    from gaworld.city.bundle import list_cities
    from gaworld.worlds import paths

    bundles = list_cities()
    seed = _recruitment_paths("") if interview else None
    bound = str(paths.effective_config().get("city") or "") if seed else ""
    # The child treats both slugs as the same world. List it only once, keeping
    # the requested slug when a caller explicitly asks for the bound city.
    alias = bound if selected and bound in selected and "" not in selected else ""
    world_city = next((b.display_name for b in bundles if b.slug == bound), bound)
    sources = [(alias, world_city or DEFAULT_CITY_LABEL, *(seed or _default_paths()))]
    sources.extend(
        (b.slug, b.display_name, b.state_csv_path, b.profiles_md_path) for b in bundles if b.slug != bound
    )
    for slug, name, csv_path, md_path in sources:
        try:
            if selected is None or slug in selected:
                people = _population_from_paths(csv_path, md_path)
                count = len(people)
            else:
                people = None
                count = sum(1 for _ in _population_rows(csv_path))
        except (OSError, ValueError) as exc:
            if slug == alias:
                raise
            _LOG.warning("roster: skipping city %s (%s)", slug, exc)
            continue
        entry = {"slug": slug, "name": name, "count": count}
        if world_city and slug == alias:
            entry["world_city"] = world_city
        yield entry, people


def city_catalogue() -> list[dict[str, Any]]:
    """Every interviewable city, with its population size.

    The default world comes first and always exists; bundles follow in slug
    order. A bundle with no population is listed with ``count: 0`` rather
    than hidden, so a user who just created a city can see why it has nobody
    to interview.
    """
    return [entry for entry, _ in _city_populations(set())]


def _picker_agent(person: dict[str, Any], slug: str) -> dict[str, Any]:
    demographics = _demographics(person, slug)
    return {
        "ref": str(person["id"]),
        "name": person["name"],
        "age": person["age"],
        "gender": person["gender"],
        "hukou": person["hukou"],
        "job": person["job"],
        "district": demographics["district"],
        "age_band": demographics["age_band"],
    }


def roster(cities: list[str] | None = None, *, axes: list[str] | None = None) -> dict[str, Any]:
    """The picker payload: individuals and cohorts for the named cities.

    ``cities`` defaults to every city on disk. Individuals are returned as
    plain rows (not respondents) because the panel needs a few extra display
    fields — job text, age — that a respondent does not carry.
    """
    chosen_axes = list(axes or DEFAULT_COHORT_AXES)
    catalogue = []
    groups = {}
    for entry, people in _city_populations(set(cities) if cities else None, interview=True):
        catalogue.append(entry)
        if people is None:
            continue
        slug = entry["slug"]
        cohorts = _cohorts_from_people(slug, people, chosen_axes)
        groups[slug] = {
            "slug": slug,
            "name": entry["name"],
            **({"world_city": entry["world_city"]} if "world_city" in entry else {}),
            "agents": [_picker_agent(person, slug) for person in people],
            "cohorts": [respondent.to_dict() for respondent in cohorts],
        }
    return {
        "cities": catalogue,
        "axes": list(AVAILABLE_COHORT_AXES),
        "selected_axes": chosen_axes,
        "groups": [groups[slug] for slug in cities if slug in groups] if cities else list(groups.values()),
    }


__all__ = [
    "AVAILABLE_COHORT_AXES",
    "DEFAULT_CITY_LABEL",
    "DEFAULT_COHORT_AXES",
    "agent_respondents",
    "city_catalogue",
    "city_paths",
    "cohort_respondents",
    "load_population",
    "roster",
]
