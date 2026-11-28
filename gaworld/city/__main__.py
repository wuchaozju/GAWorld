"""CLI: ``python -m gaworld.city``.

Examples::

    # create a city from a place name (geocode + real OSM map when reachable)
    python -m gaworld.city create "绍兴柯桥"

    # no network / fictional place: build everything procedurally
    python -m gaworld.city create "Willow Hollow" --offline --scale tiny

    # a city that does not exist: an LLM designs it from a description or a sketch
    python -m gaworld.city create "翡翠屿" --description "热带火山岛，靠渔业和潜水旅游为生，北边是火山"
    python -m gaworld.city create "翡翠屿" --image ~/sketches/island.png

    # fill it with people, then add one named resident
    python -m gaworld.city add-agents 绍兴柯桥 --size 200 --preset cn_county_town
    python -m gaworld.city add-agent 绍兴柯桥 --name 林素 --age 34 --job "社区医生"

    # move agent 31 out of the default corpus and into the new city
    python -m gaworld.city migrate 绍兴柯桥 --agent-id 31

    # inspect, then point the simulator at it
    python -m gaworld.city list
    python -m gaworld.city use 绍兴柯桥
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path

from gaworld.city.agents import AgentError, add_agent, add_population, migrate_agent
from gaworld.city.bundle import CityNotFoundError, delete_city, list_cities, resolve_city
from gaworld.city.create import (
    CityCreationError,
    build_knowledge,
    create_city,
    default_search,
    place_from_manifest,
)
from gaworld.city.geocode import SCALE_BBOX_HALF_DEG
from gaworld.city.knowledge import CityProfile
from gaworld.city.locale import build_locale, load_locale
from gaworld.city.news import DEFAULT_TTL_HOURS
from gaworld.city.news import load as news_load
from gaworld.city.news import refresh as news_refresh
from gaworld.population.schema import PRESETS

DEFAULT_SOURCE_CSV = "data/hangzhou_agents_state_init.csv"
DEFAULT_SOURCE_MD = "data/hangzhou_profiles_with_names.md"
DASHBOARD_CONFIG = Path(__file__).resolve().parents[2] / "dashboard_config.json"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m gaworld.city",
        description="Create cities from place names and populate them with agents.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create", help="Create a city bundle from a place name")
    create.add_argument("name", help="Place name, e.g. '绍兴柯桥' or 'Kyoto'")
    create.add_argument("--slug", help="Directory name to use (defaults to a slug of the place name)")
    create.add_argument("--scale", choices=sorted(SCALE_BBOX_HALF_DEG), help="Override the inferred size")
    create.add_argument("--offline", action="store_true", help="Skip geocoding and OSM; build procedurally")
    create.add_argument(
        "--description",
        help="Invent the city from this description instead of looking the name up",
    )
    create.add_argument(
        "--image",
        help="Invent the city from a topology sketch (path to a PNG/JPEG); needs a vision model",
    )
    create.add_argument("--force", action="store_true", help="Overwrite an existing city with this slug")
    create.add_argument("--seed", type=int, help="Seed for the procedural layout")
    create.add_argument("--size", type=int, help="Also generate this many residents")
    create.add_argument(
        "--preset",
        choices=sorted(PRESETS),
        help="Population preset; omit to follow the city's researched locale",
    )

    listing = sub.add_parser("list", help="List every city bundle")
    listing.add_argument("--json", action="store_true", help="Emit JSON instead of a table")

    show = sub.add_parser("show", help="Show one city's manifest")
    show.add_argument("city")

    population = sub.add_parser("add-agents", help="Bulk-synthesise residents into a city")
    population.add_argument("city")
    population.add_argument("--size", type=int, default=100)
    population.add_argument(
        "--preset",
        choices=sorted(PRESETS),
        help="Population preset; omit to follow the city's researched locale",
    )
    population.add_argument("--seed", type=int)
    population.add_argument("--replace", action="store_true", help="Replace rather than append")

    one = sub.add_parser("add-agent", help="Append a single agent to a city")
    one.add_argument("city")
    one.add_argument("--name", required=True)
    one.add_argument("--age", type=int, required=True)
    one.add_argument("--gender", default="女")
    one.add_argument("--job", default="自由职业")
    one.add_argument("--hukou", default="本地")
    one.add_argument("--education", default="未知")
    one.add_argument("--student-status", default="未知")
    one.add_argument("--income", type=float, default=0.0)
    one.add_argument("--residence", help="Defaults to a random district of this city")

    move = sub.add_parser("migrate", help="Move an existing agent into a city")
    move.add_argument("city")
    move.add_argument("--agent-id", type=int, required=True)
    move.add_argument("--from-csv", default=DEFAULT_SOURCE_CSV)
    move.add_argument("--from-md", default=DEFAULT_SOURCE_MD)
    move.add_argument("--from-city", help="Source city slug; overrides --from-csv/--from-md")
    move.add_argument("--keep-residence", action="store_true", help="Do not re-home onto this city")

    know = sub.add_parser("knowledge", help="Show or rebuild a city's knowledge base")
    know.add_argument("city")
    know.add_argument("--rebuild", action="store_true", help="Research the city again")
    know.add_argument("--offline", action="store_true", help="Rebuild from map statistics only")

    loc = sub.add_parser("locale", help="Show or rebuild how a city's residents are named")
    loc.add_argument("city")
    loc.add_argument("--rebuild", action="store_true", help="Research the locale again")

    reg = sub.add_parser("region", help="Show or rebuild a city's regional dossier")
    reg.add_argument("city")
    reg.add_argument("--rebuild", action="store_true", help="Research the region again")
    reg.add_argument("--offline", action="store_true", help="Clear the dossier without researching")

    cul = sub.add_parser("culture", help="Show or rebuild a city's culture dossier")
    cul.add_argument("city")
    cul.add_argument("--rebuild", action="store_true", help="Research the culture again")
    cul.add_argument("--offline", action="store_true", help="Clear the dossier without researching")

    news_cmd = sub.add_parser("news", help="Show or refresh a city's local news")
    news_cmd.add_argument("city")
    news_cmd.add_argument("--refresh", action="store_true", help="Fetch now if the cache is stale")
    news_cmd.add_argument("--force", action="store_true", help="Fetch even if the cache is fresh")
    news_cmd.add_argument("--ttl-hours", type=float, default=DEFAULT_TTL_HOURS)

    use = sub.add_parser("use", help="Point dashboard_config.json at a city")
    use.add_argument("city")
    use.add_argument("--clear", action="store_true", help="Unset the city instead")

    remove = sub.add_parser("delete", help="Delete a city bundle")
    remove.add_argument("city")
    remove.add_argument("--yes", action="store_true", help="Required: confirms the deletion")

    return parser


#: Sketch extension → the media type a provider expects. Anything else is
#: rejected rather than guessed: a mislabelled part fails at the API boundary
#: with a message about the request, not about the file.
_SKETCH_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


def _load_sketch(path: str | None) -> list[dict[str, str]] | None:
    if not path:
        return None
    source = Path(path)
    media_type = _SKETCH_TYPES.get(source.suffix.lower())
    if media_type is None:
        raise CityCreationError(
            f"unsupported sketch format {source.suffix!r}; use one of " + ", ".join(sorted(_SKETCH_TYPES))
        )
    return [{"media_type": media_type, "data": base64.b64encode(source.read_bytes()).decode("ascii")}]


def _cmd_create(args: argparse.Namespace) -> int:
    city = create_city(
        args.name,
        slug=args.slug,
        scale=args.scale,
        offline=args.offline,
        force=args.force,
        seed=args.seed,
        description=args.description or "",
        images=_load_sketch(args.image),
    )
    print(f"✓ created {city.slug} at {city.directory}")
    print(f"  map: {city.map_mode}  scale: {city.manifest.get('scale')}")
    place = city.manifest.get("place") or {}
    print(f"  place: {place.get('display_name')} ({place.get('source')})")
    if args.size:
        result = add_population(city, size=args.size, preset=args.preset, seed=args.seed)
        print(f"  population: {result['total']} residents (seed={result['seed']})")
        if result["added"] != result["requested"]:
            print(f"  note: asked for {result['requested']}; the sampler's range is 20–5000")
    else:
        print(f"  next: python -m gaworld.city add-agents {city.slug} --size 200")
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    bundles = list_cities()
    if args.json:
        print(json.dumps([b.summary() for b in bundles], ensure_ascii=False, indent=2))
        return 0
    if not bundles:
        print('no cities yet — create one with: python -m gaworld.city create "<place name>"')
        return 0
    print(f"{'SLUG':<24} {'SCALE':<8} {'MAP':<8} {'AGENTS':>6}  NAME")
    for bundle in bundles:
        print(
            f"{bundle.slug:<24} {bundle.manifest.get('scale', '')!s:<8} "
            f"{bundle.map_mode:<8} {bundle.population_count:>6}  {bundle.display_name}"
        )
    return 0


def _cmd_show(args: argparse.Namespace) -> int:
    print(json.dumps(resolve_city(args.city).manifest, ensure_ascii=False, indent=2))
    return 0


def _cmd_add_agents(args: argparse.Namespace) -> int:
    city = resolve_city(args.city)
    result = add_population(city, size=args.size, preset=args.preset, seed=args.seed, replace=args.replace)
    print(f"✓ {result['added']} residents added to {city.slug} (total {result['total']})")
    if result["added"] != result["requested"]:
        print(f"  note: asked for {result['requested']}; the sampler's range is 20–5000")
    warnings = [f for f in result["findings"] if f.get("level") in {"warn", "warning"}]
    for finding in warnings[:5]:
        print(f"  ! {finding.get('code')}: {finding.get('message')}")
    return 0


def _cmd_add_agent(args: argparse.Namespace) -> int:
    city = resolve_city(args.city)
    result = add_agent(
        city,
        name=args.name,
        age=args.age,
        gender=args.gender,
        job=args.job,
        hukou=args.hukou,
        education=args.education,
        student_status=args.student_status,
        income_monthly=args.income,
        residence=args.residence,
    )
    print(f"✓ {result['name']} is agent #{result['id']} in {city.slug}, living at {result['residence']}")
    print(f"  {result['total']} agents total")
    return 0


def _cmd_migrate(args: argparse.Namespace) -> int:
    city = resolve_city(args.city)
    if args.from_city:
        source = resolve_city(args.from_city)
        source_csv, source_md = source.state_csv_path, source.profiles_md_path
    else:
        source_csv, source_md = Path(args.from_csv), Path(args.from_md)
    result = migrate_agent(
        city,
        args.agent_id,
        source_csv=source_csv,
        source_md=source_md,
        rehome=not args.keep_residence,
    )
    print(f"✓ agent {result['source_id']} ({result['name']}) → #{result['id']} in {city.slug}")
    print(f"  {result['total']} agents total")
    return 0


def _cmd_knowledge(args: argparse.Namespace) -> int:
    city = resolve_city(args.city)
    if args.rebuild:
        place = place_from_manifest(city)
        profile = build_knowledge(city, place, offline=args.offline)
        city.knowledge_path.write_text(
            json.dumps(profile.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        city.record("knowledge", source=profile.source, industries=[i.name for i in profile.top_industries()])
        city.save()
        print(f"✓ rebuilt ({profile.source})")
    else:
        profile = CityProfile.from_dict(
            json.loads(city.knowledge_path.read_text(encoding="utf-8"))
            if city.knowledge_path.exists()
            else {}
        )
    if profile.is_empty:
        print(f"{city.slug}: no knowledge yet — run with --rebuild")
        return 0
    print(f"{city.display_name}  [{profile.source}]")
    if profile.summary:
        print(f"  {profile.summary}")
    for industry in sorted(profile.industries, key=lambda i: -i.weight):
        arrow = {"growing": "↑", "declining": "↓", "stable": "·"}[industry.trend]
        print(f"  {arrow} {industry.name:<10} {industry.weight:>5.0%}  {industry.note}")
    if profile.priorities:
        print("  发展重点: " + "、".join(profile.priorities))
    if profile.labor_demand:
        print("  本地紧缺: " + "、".join(profile.labor_demand))
    conditions = profile.industry_conditions()
    if conditions:
        print("  收入系数: " + "  ".join(f"{k}={v}" for k, v in sorted(conditions.items())))
    for source in profile.sources[:5]:
        print(f"  · {source.get('title', '')} {source.get('url', '')}")
    return 0


def _cmd_locale(args: argparse.Namespace) -> int:
    city = resolve_city(args.city)
    if args.rebuild:
        locale = build_locale(city, place_from_manifest(city))
        city.save()
    else:
        locale = load_locale(city)
    print(f"{city.display_name}  [{locale.code} · {locale.label} · {locale.source}]")
    # A CJK surname pool reads as a run of characters; a western one needs
    # separators or "SmithJohnsonWilliams" comes out.
    separator = "" if locale.given_mode == "compose" else ", "
    print("  姓氏  " + separator.join(locale.surnames[:12]))
    print("  户籍  " + " / ".join(locale.residency))
    print("  居住  " + " / ".join(locale.residence_suffixes[:6]))
    if locale.suggested_overrides:
        print("  人口  " + json.dumps(locale.suggested_overrides, ensure_ascii=False))
    if locale.source == "builtin":
        print("  （尚未调研，用的是内地默认值 — 加 --rebuild 重新研究）")
    return 0


def _cmd_region(args: argparse.Namespace) -> int:
    from gaworld.city.create import place_from_manifest, refresh_environment
    from gaworld.city.region import build_region, load_region

    city = resolve_city(args.city)
    if args.rebuild:
        region = build_region(city, place_from_manifest(city), offline=args.offline)
        # The weather events and the event generator's context are derived
        # from the dossier, so they have to be rewritten with it.
        refresh_environment(city, region=region)
        city.save()
    else:
        region = load_region(city)
    if region.is_empty:
        print(f"{city.slug}: 还没有地区档案 — 用 --rebuild 调研一次")
        return 0
    print(f"{region.label or city.display_name}  [{region.source}]")
    if region.summary:
        print(f"  {region.summary}")
    for label, value in (
        ("地形", region.terrain),
        ("水系", region.water),
        ("气候", region.climate),
        ("方言", region.dialect),
        ("生计", region.livelihood),
    ):
        if value:
            print(f"  {label}: {value}")
    for label, items in (
        ("灾害", region.hazards),
        ("节律", region.seasons),
        ("民风", region.culture),
        ("饮食", region.diet),
        ("出行", region.commuting),
        ("节庆", region.festivals),
        ("公共服务", region.services),
    ):
        if items:
            print(f"  {label}: " + "、".join(items))
    if region.habits:
        print("  日常: " + "；".join(region.habits))
    if region.work_habits:
        print("  上工: " + "；".join(region.work_habits))
    if region.suggested_overrides:
        print("  人口建议: " + json.dumps(region.suggested_overrides, ensure_ascii=False))
    for source in region.sources[:5]:
        print(f"  · {source.get('title', '')} {source.get('url', '')}")
    return 0


def _cmd_culture(args: argparse.Namespace) -> int:
    from gaworld.city.create import place_from_manifest, refresh_environment
    from gaworld.city.culture import build_culture, culture_language, load_culture

    city = resolve_city(args.city)
    if args.rebuild:
        place = place_from_manifest(city)
        culture = build_culture(city, place, offline=args.offline)
        # The cultural holidays and the event generator's context are derived
        # from the dossier, so they have to be rewritten with it.
        refresh_environment(city, culture=culture)
        city.save()
        print(f"（用 {culture_language(place)} 检索）")
    else:
        culture = load_culture(city)
    if culture.is_empty:
        print(f"{city.slug}: 还没有文化档案 — 用 --rebuild 调研一次")
        return 0
    print(f"{culture.label or city.display_name}  [{culture.source}]")
    if culture.summary:
        print(f"  {culture.summary}")
    for label, items in (
        ("家庭", culture.family_structure),
        ("信仰", culture.religion),
        ("礼数", culture.etiquette),
        ("职场", culture.work_culture),
        ("公共规矩", culture.public_norms),
        ("性别与代际", culture.gender_generation),
        ("时间与金钱", culture.time_money),
        ("族群与语言", culture.ethnicity),
        ("本地认同", culture.identity),
        ("节庆", culture.holidays),
    ):
        if items:
            print(f"  {label}: " + "、".join(items))
    if culture.rituals:
        print("  日常仪式: " + "；".join(culture.rituals))
    if culture.suggested_overrides:
        print("  家庭结构建议: " + json.dumps(culture.suggested_overrides, ensure_ascii=False))
    for source in culture.sources[:5]:
        print(f"  · {source.get('title', '')} {source.get('url', '')}")
    return 0


def _cmd_news(args: argparse.Namespace) -> int:
    city = resolve_city(args.city)
    if args.refresh or args.force:
        cache = news_refresh(
            city.news_path,
            city.name,
            search_fn=default_search,
            ttl_hours=args.ttl_hours,
            force=args.force,
        )
    else:
        cache = news_load(city.news_path)
    print(f"{city.display_name}: {len(cache.items)} 条，最后抓取 {cache.last_fetch or '从未'}")
    for item in cache.items[-10:]:
        print(f"  · {item.title}")
    return 0


def _cmd_use(args: argparse.Namespace) -> int:
    config: dict = {}
    if DASHBOARD_CONFIG.exists():
        config = json.loads(DASHBOARD_CONFIG.read_text(encoding="utf-8"))
    if args.clear:
        config.pop("city", None)
        message = "cleared; the simulator will use the default world"
    else:
        bundle = resolve_city(args.city)
        config["city"] = bundle.slug
        message = f"set to {bundle.slug} ({bundle.display_name})"
    DASHBOARD_CONFIG.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"✓ {DASHBOARD_CONFIG.name}: city {message}")
    return 0


def _cmd_delete(args: argparse.Namespace) -> int:
    if not args.yes:
        print("refusing to delete without --yes", file=sys.stderr)
        return 2
    print(f"✓ removed {delete_city(args.city)}")
    return 0


_COMMANDS = {
    "create": _cmd_create,
    "list": _cmd_list,
    "show": _cmd_show,
    "add-agents": _cmd_add_agents,
    "add-agent": _cmd_add_agent,
    "migrate": _cmd_migrate,
    "knowledge": _cmd_knowledge,
    "locale": _cmd_locale,
    "region": _cmd_region,
    "culture": _cmd_culture,
    "news": _cmd_news,
    "use": _cmd_use,
    "delete": _cmd_delete,
}


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        return _COMMANDS[args.command](args)
    except (CityCreationError, CityNotFoundError, AgentError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
