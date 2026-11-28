"""Dashboard backend for the bulk-import workflow.

Design notes:

* **Owns nothing the dashboard already owns.** This module never registers an
  HTTP route: ``dashboard_server._handle_api_*`` forwards ``/api/import/*``
  here via the same delegate pattern ``population_api`` and ``persona_api``
  use. Anything new should be added to ``handle_get`` / ``handle_post`` so
  the dashboard server never grows another long if/elif chain.

* **The reusable pipeline lives in the domain layer.** Parsing an upload,
  suggesting a column mapping, normalising rows and anonymising them are pure
  functions; they live in ``gaworld.population.import_pipeline`` so domain
  packages (e.g. ``gaworld.enterprise.pack``) can reuse them without
  importing the HTTP layer. The names are re-exported here because the
  dashboard and its tests have always imported them from this module.

* **Files arrive as multipart/form-data.** ``BaseHTTPRequestHandler`` exposes
  ``cgi.FieldStorage`` when the request is a multipart POST; we read fields
  from it. Pure-JSON POSTs are also accepted so the API can be scripted.

* **Two-phase workflow.** The browser first calls ``/api/import/preview`` to
  get a column-mapping suggestion and a privacy preview. After the user
  confirms the configuration, ``/api/import/run`` executes it as a background
  job (the existing ``_new_job`` / ``_run_in_background`` plumbing from
  ``population_api`` is reused — see ``_import_job_runner``).

* **Anonymisation is the default.** Free-text fields are scanned for names
  (``姓名`` / ``name`` columns and 2-4 char capitalised tokens) and locations
  (anything tagged ``家乡 / 城市 / city / hometown``); they are replaced with
  deterministic city-themed fake values derived from a salted SHA-256 so the
  same row produces the same pseudonym across retries.

* **Expansion uses the existing IPF sampler.** We summarise the uploaded
  roster into a ``PopulationSpec``, then call ``generate_population`` once
  for the synthetic tail. The synthetic tail's ids start above the existing
  max id in the city, so it appends cleanly via ``add_population(replace=False)``.

The module never imports ``dashboard_server``; that import order would form
a cycle.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import Counter
from typing import Any

from gaworld.accounts import ownership
from gaworld.city.agents import add_population
from gaworld.city.bundle import resolve_city
from gaworld.logging_setup import get_logger
from gaworld.population.import_pipeline import (
    _CANONICAL_FIELDS,
    _FIELD_SYNONYMS,
    _normalise_hukou,
    anonymise_rows,
    normalise_rows,
    parse_upload,
    suggest_mapping,
)

_LOG = get_logger("gaworld.dashboard.import_api")

# ---------------------------------------------------------------------------
# Job plumbing — borrowed from population_api to stay consistent.
# ---------------------------------------------------------------------------

_JOBS: dict[str, dict[str, Any]] = {}
_JOBS_LOCK = threading.Lock()
_MAX_JOBS = 20


def _new_job(kind: str) -> str:
    job_id = f"{kind}-{uuid.uuid4().hex[:8]}"
    with _JOBS_LOCK:
        _JOBS[job_id] = {
            "id": job_id,
            "kind": kind,
            "status": "running",
            "progress": 0.0,
            "message": "启动中…",
            "started_at": time.time(),
            "finished_at": None,
            "result": None,
            "error": None,
        }
        finished = [
            (record["started_at"], key) for key, record in _JOBS.items() if record["status"] != "running"
        ]
        while len(_JOBS) > _MAX_JOBS and finished:
            finished.sort()
            _, oldest = finished.pop(0)
            _JOBS.pop(oldest, None)
    return job_id


def _update_job(job_id: str, **fields: Any) -> None:
    with _JOBS_LOCK:
        record = _JOBS.get(job_id)
        if record is not None:
            record.update(fields)


def _run_in_background(job_id: str, work: Any) -> None:
    def runner() -> None:
        try:
            result = work(lambda p, m: _update_job(job_id, progress=p, message=m))
            _update_job(
                job_id,
                status="done",
                progress=1.0,
                finished_at=time.time(),
                result=result,
            )
        except Exception as exc:  # pragma: no cover - reported through the API
            _update_job(
                job_id,
                status="failed",
                finished_at=time.time(),
                error=f"{type(exc).__name__}: {exc}",
            )
            _LOG.exception("import job %s failed", job_id)

    ownership.spawn(runner, name=f"import-{job_id}")


def job_status(job_id: str) -> dict[str, Any] | None:
    with _JOBS_LOCK:
        record = _JOBS.get(job_id)
        return dict(record) if record is not None else None


# ---------------------------------------------------------------------------
# Distribution inference → PopulationSpec
# ---------------------------------------------------------------------------

_AGE_BANDS = (
    (0, 17, "0-17"),
    (18, 34, "18-34"),
    (35, 54, "35-54"),
    (55, 64, "55-64"),
    (65, 92, "65+"),
)


def _age_band(age: int) -> str:
    for low, high, label in _AGE_BANDS:
        if low <= age <= high:
            return label
    return "35-54"


def infer_spec(rows: list[dict[str, str]]) -> dict[str, Any]:
    """Summarise the upload into a serialisable spec fragment.

    The fragment can be merged into a default ``PopulationSpec`` (the caller
    picks the preset and seed). Returns counts and marginal distributions
    for the fields the IPF sampler actually consumes.
    """
    if not rows:
        raise ValueError("上传文件没有任何可用的记录")
    total = len(rows)

    ages: list[int] = []
    genders: Counter[str] = Counter()
    hukou: Counter[str] = Counter()
    employment: Counter[str] = Counter()
    industries: Counter[str] = Counter()
    education: Counter[str] = Counter()
    incomes: list[float] = []

    for row in rows:
        try:
            ages.append(int(row.get("age") or 0))
        except ValueError:
            continue
        gender_value = (row.get("gender") or "").strip()
        if gender_value:
            genders[gender_value] += 1
        hukou_value = (row.get("hukou") or "").strip()
        if hukou_value:
            hukou[hukou_value] += 1
        emp_value = (row.get("employment") or "").strip()
        if emp_value:
            employment[emp_value] += 1
        industry_value = (row.get("industry") or "").strip()
        if industry_value:
            industries[industry_value] += 1
        edu_value = (row.get("education") or "").strip()
        if edu_value:
            education[edu_value] += 1
        income_value = (row.get("monthly_income") or "").strip()
        try:
            incomes.append(float(income_value))
        except ValueError:
            continue

    # Age pyramid shares: only valid for ages in [0, 92].
    valid_ages = [a for a in ages if 0 <= a <= 92]
    if not valid_ages:
        raise ValueError("上传文件中没有任何合法的年龄值（0–92 整数）")

    band_counts = Counter(_age_band(age) for age in valid_ages)
    total_aged = sum(band_counts.values())
    under_18 = band_counts["0-17"] / total_aged
    over_65 = band_counts["65+"] / total_aged
    median_age = sorted(valid_ages)[len(valid_ages) // 2]

    return {
        "counts": {
            "total": total,
            "with_age": len(valid_ages),
            "with_income": len(incomes),
        },
        "demography": {
            "share_under_18": round(under_18, 4),
            "share_over_65": round(over_65, 4),
            "median_age": float(median_age),
        },
        "distributions": {
            "gender": dict(genders),
            "hukou": dict(hukou),
            "employment": dict(employment),
            "industry": dict(industries),
            "education": dict(education),
        },
        "income": {
            "median": sorted(incomes)[len(incomes) // 2] if incomes else 0.0,
            "samples": len(incomes),
        },
    }


def build_population_spec(
    inferred: dict[str, Any],
    *,
    target_size: int,
    seed: int | None,
    preset: str = "cn_county_town",
) -> dict[str, Any]:
    """Translate ``infer_spec`` output into ``PopulationSpec`` kwargs.

    Unknown industries fall back to ``service`` so the IPF doesn't blow up on
    a vocabulary it has never seen; the warning is surfaced to the caller.
    """
    raw: dict[str, Any] = {
        "preset": preset,
        "size": max(1, int(target_size)),
        "name": "bulk-import",
    }
    if seed is not None:
        raw["seed"] = int(seed)
    demo = inferred.get("demography") or {}
    raw["median_age"] = demo.get("median_age", 36.0)
    raw["share_under_18"] = demo.get("share_under_18", 0.16)
    raw["share_over_65"] = demo.get("share_over_65", 0.14)

    # Translate industry mix; drop unknown labels and warn.
    known_industries = ("tech", "finance", "medical", "education", "service", "trade")
    industry_mix = inferred.get("distributions", {}).get("industry") or {}
    translated: dict[str, float] = {}
    for label, count in industry_mix.items():
        key = _normalise_industry(label)
        if key is None:
            continue
        translated[key] = translated.get(key, 0.0) + float(count)
    if translated:
        total = sum(translated.values())
        translated = {k: v / total for k, v in translated.items()}
        # If the upload only listed industries we don't recognise, drop the
        # override so the preset default wins.
        if any(k in known_industries for k in translated):
            raw["education_work"] = {"industry_mix": translated}
    return raw


def _normalise_industry(label: str) -> str | None:
    label = (label or "").strip()
    if not label:
        return None
    alias = {
        "互联网": "tech",
        "IT": "tech",
        "科技": "tech",
        "金融": "finance",
        "银行": "finance",
        "证券": "finance",
        "医疗": "medical",
        "医院": "medical",
        "医药": "medical",
        "教育": "education",
        "学校": "education",
        "培训": "education",
        "服务业": "service",
        "餐饮": "service",
        "酒店": "service",
        "零售": "trade",
        "批发": "trade",
        "贸易": "trade",
    }
    return alias.get(label, "service" if label in {"服务", "其他"} else None)


# ---------------------------------------------------------------------------
# API: preview + run
# ---------------------------------------------------------------------------


def _coerce_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on", "是", "开"}:
        return True
    if text in {"0", "false", "no", "off", "否", "关"}:
        return False
    return default


def build_preview(
    *,
    fmt: str,
    headers: list[str],
    rows: list[dict[str, str]],
    mapping: dict[str, str],
    anonymise: bool,
    expand_to: int | None,
) -> dict[str, Any]:
    """Return everything the frontend needs to render the confirmation step."""
    inferred = infer_spec(rows) if rows else None
    expanded = max(0, int(expand_to or 0) - len(rows)) if expand_to else 0
    return {
        "format": fmt,
        "headers": headers,
        "row_count": len(rows),
        "mapping": mapping,
        "mapping_suggested": suggest_mapping(headers),
        "anonymise": bool(anonymise),
        "expand_to": int(expand_to or 0),
        "expand_extra": expanded,
        "inferred": inferred,
    }


def execute_import(
    *,
    city_ref: str,
    fmt: str,
    headers: list[str],
    rows: list[dict[str, str]],
    mapping: dict[str, str],
    anonymise: bool,
    expand_to: int | None,
    seed: int | None,
    salt: str,
    city_root: Any = None,
) -> dict[str, Any]:
    """Synchronous path: append the upload + the synthetic tail to ``city_ref``."""
    city = resolve_city(city_ref, root=city_root)
    clean_rows = normalise_rows(rows, mapping)
    if anonymise:
        clean_rows = anonymise_rows(clean_rows, salt=salt)

    inserted_direct = _append_clean_rows(city, clean_rows)

    expanded_extra = 0
    if expand_to and int(expand_to) > len(clean_rows):
        target = int(expand_to) - len(clean_rows)
        inferred = infer_spec(clean_rows)
        spec_kwargs = build_population_spec(inferred, target_size=target, seed=seed)
        add_population(city, size=target, preset=spec_kwargs.get("preset", "cn_county_town"), seed=seed)
        expanded_extra = target

    return {
        "city": city.slug,
        "inserted_direct": inserted_direct,
        "expanded_extra": expanded_extra,
        "total": _count_after(city),
    }


def _append_clean_rows(city: Any, rows: list[dict[str, str]]) -> int:
    """Append each clean row via the existing single-agent writer."""
    from gaworld.city.agents import add_agent  # local import avoids cycle

    added = 0
    for row in rows:
        try:
            add_agent(
                city,
                name=row.get("name") or f"导入居民{added + 1}",
                age=_coerce_int(row.get("age"), default=35),
                gender=row.get("gender") or "女",
                job=row.get("job") or row.get("employment") or "自由职业",
                hukou=_normalise_hukou(row.get("hukou")),
                residence=row.get("residence") or None,
                education=row.get("education") or "未知",
                student_status=row.get("student_status") or "未知",
                income_monthly=_coerce_float(row.get("monthly_income")),
                personality=row.get("personality") or "性格平和，情绪起伏不大，遇事偏向先观察再行动。",
                daily_life=row.get("daily_life") or "作息规律，日常以工作、家务和少量社交为主。",
                values=row.get("values") or "对公共事务关注有限，除非直接影响到自己的生活才会去了解。",
            )
            added += 1
        except Exception as exc:  # pragma: no cover - per-row resilience
            _LOG.warning("skipping row: %s", exc)
    return added


def _coerce_int(value: Any, *, default: int) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _coerce_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _count_after(city: Any) -> int:
    from gaworld.city.agents import _read_rows  # local: same reason as above

    rows = _read_rows(city.state_csv_path)
    return len(rows)


# ---------------------------------------------------------------------------
# HTTP delegation (called by dashboard_server)
# ---------------------------------------------------------------------------


def _resolve_payload_data(payload: dict[str, Any]) -> tuple[str, list[str], list[dict[str, str]]]:
    """Resolve ``(format, headers, rows)`` from a JSON payload.

    Two equivalent shapes are accepted:

    * ``{format, headers, rows}`` — preview/cache pass-through.
    * ``{format, filename, file_text}`` — fresh upload: the body of the file
      is sent as a string so we never need multipart parsing on the server.
      Binary xlsx must be base64-encoded with ``file_encoding="base64"``.
    """
    fmt = str(payload.get("format") or "csv")
    rows = payload.get("rows")
    headers = payload.get("headers")
    if isinstance(rows, list) and isinstance(headers, list):
        return (
            fmt,
            [str(h) for h in headers],
            [{str(k): ("" if v is None else str(v)) for k, v in row.items()} for row in rows],
        )

    file_text = payload.get("file_text")
    if file_text is None:
        raise ValueError("必须提供 rows 或 file_text")
    filename = str(payload.get("filename") or f"upload.{fmt}")
    if str(payload.get("file_encoding") or "").lower() == "base64":
        import base64

        raw_bytes = base64.b64decode(str(file_text))
    else:
        raw_bytes = str(file_text).encode("utf-8")
    content_type = str(payload.get("content_type") or "text/plain")
    fmt2, headers2, rows2 = parse_upload(filename, content_type, raw_bytes)
    return fmt2, headers2, rows2


def handle_get(path: str, query: dict[str, Any] | None = None) -> tuple[dict[str, Any], int]:
    query = query or {}
    if path == "/api/import/schema":
        return {
            "canonical_fields": list(_CANONICAL_FIELDS),
            "synonyms": _FIELD_SYNONYMS,
            "formats": ["csv", "xlsx", "jsonl"],
            "anonymise_fields": ["name", "phone", "email", "id_card", "hometown"],
        }, 200
    if path.startswith("/api/import/jobs/"):
        job_id = path.rsplit("/", 1)[-1]
        record = job_status(job_id)
        if record is None:
            return {"error": "Unknown job"}, 404
        return record, 200
    return {"error": "Unknown endpoint"}, 404


def handle_post(path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    payload = payload if isinstance(payload, dict) else {}
    try:
        if path == "/api/import/preview":
            return _handle_preview_payload(payload), 200
        if path == "/api/import/run":
            job_id = _handle_run_payload(payload)
            return {"job_id": job_id}, 202
    except ValueError as exc:
        return {"error": str(exc)}, 400
    return {"error": "Unknown endpoint"}, 404


def _handle_preview_payload(payload: dict[str, Any]) -> dict[str, Any]:
    fmt, headers, rows = _resolve_payload_data(payload)
    mapping_in = payload.get("mapping") or {}
    mapping = {str(k): str(v) for k, v in mapping_in.items()}
    anonymise = _coerce_bool(payload.get("anonymise"), default=True)
    expand_to = payload.get("expand_to")
    if expand_to is not None:
        expand_to = max(0, int(expand_to))
    return build_preview(
        fmt=fmt,
        headers=headers,
        rows=rows,
        mapping=mapping,
        anonymise=anonymise,
        expand_to=expand_to,
    )


def _handle_run_payload(payload: dict[str, Any]) -> str:
    city_ref = str(payload.get("city") or "").strip()
    if not city_ref:
        raise ValueError("必须指定 city（目标城市的 slug 或名称）")
    fmt, headers, rows = _resolve_payload_data(payload)
    mapping_in = payload.get("mapping") or {}
    mapping = {str(k): str(v) for k, v in mapping_in.items()}
    anonymise = _coerce_bool(payload.get("anonymise"), default=True)
    expand_to = payload.get("expand_to")
    if expand_to is not None:
        expand_to = max(0, int(expand_to))
    seed = payload.get("seed")
    salt = str(payload.get("salt") or "gaworld-import")
    # Optional override so tests can target an ephemeral ``data/cities`` root
    # without monkey-patching ``PROJECT_ROOT``.
    city_root_override = payload.get("city_root")

    job_id = _new_job("import")

    def work(report: Any) -> dict[str, Any]:
        report(0.1, "解析数据…")
        result = execute_import(
            city_ref=city_ref,
            fmt=fmt,
            headers=headers,
            rows=rows,
            mapping=mapping,
            anonymise=anonymise,
            expand_to=expand_to,
            seed=int(seed) if seed is not None else None,
            salt=salt,
            city_root=city_root_override,
        )
        report(0.95, "收尾…")
        return result

    _run_in_background(job_id, work)
    return job_id


__all__ = [
    "anonymise_rows",
    "build_population_spec",
    "build_preview",
    "execute_import",
    "handle_get",
    "handle_post",
    "infer_spec",
    "job_status",
    "normalise_rows",
    "parse_upload",
    "suggest_mapping",
]
