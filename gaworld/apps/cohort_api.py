"""Dashboard backend for 按群体生成 — Agent Studio's "describe a group, get a
batch of residents" panel.

A *delegate* module in the ``persona_api`` / ``population_api`` sense: the
dashboard gains one line in :mod:`gaworld.apps.routes` rather than another
branch in its handler.

The panel is three steps and they are deliberately separated:

1. **research** — search the open web for the group's characteristics and
   distil them into a labelled distribution. This writes only into the world's
   ``cohorts/<id>/`` archive.
2. **review** — the operator sees every dimension next to its basis
   (``evidence`` / ``model_estimate`` / ``missing``), its evidence line and its
   source URLs, and edits what the sources got wrong or never covered.
3. **generate** — sample residents from that distribution and append them to
   the running world.

Nothing reaches a resident before a human has seen the distribution. That is
the same rule the 真人蒸馏 panel follows, and for the same reason: a
distribution that was invented is indistinguishable from one that was
researched once it is written into a seed file.

Generation is a **job** (creating 200 residents rewrites the state CSV 200
times) and so is research (six live searches, six page fetches, two model
calls). Both report real progress; neither falls back silently.
"""

from __future__ import annotations

import json
import threading
import time
import traceback
import uuid
from collections import Counter
from typing import Any

from gaworld.accounts import ownership
from gaworld.apps import population_scope, residents, world_paths
from gaworld.cohort import distill as distill_mod
from gaworld.cohort import research as research_mod
from gaworld.cohort import store as store_mod
from gaworld.cohort.sample import sample_cohort
from gaworld.cohort.schema import DIMENSIONS, FALLBACK_SHARES, CohortProfile
from gaworld.logging_setup import get_logger

_LOG = get_logger("gaworld.dashboard.cohort")

#: job id → record. One table per delegate, matching ``persona_api``.
_JOBS: dict[str, dict[str, Any]] = {}
_JOBS_LOCK = threading.Lock()
_MAX_JOBS = 10

#: One research run at a time: two concurrent runs would double the outbound
#: request rate against the same handful of search hosts, which is exactly what
#: ``io.http_guard`` exists to prevent. Generation is not locked — it writes
#: through ``residents``' own seed lock.
_RESEARCH_LOCK = threading.Lock()

#: Same ceiling rationale as ``persona_api.DISTILL_MAX_TOKENS``: a reasoning
#: model charges its thinking block against the same budget, so the ceiling is
#: a property of these prompts, not of the deployment.
DISTILL_MAX_TOKENS = 16384

#: The panel's own limit. The sampler allows more; a member's batch stays here.
MAX_BATCH = 200
PREVIEW_MAX = 10


# ---------------------------------------------------------------------------
# Paths, ownership
# ---------------------------------------------------------------------------


def _base() -> str | None:
    """Where this world's cohort archive lives (``<world>/cohorts`` or ``output/cohorts``)."""
    return world_paths.run_root()


def _mine(cohort_id: str) -> bool:
    return ownership.visible(store_mod.read_owner(cohort_id, _base()))


# ---------------------------------------------------------------------------
# Job plumbing — the persona_api pattern
# ---------------------------------------------------------------------------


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
            **ownership.stamp(),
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
                message="完成",
                result=result,
                finished_at=time.time(),
            )
        except Exception as exc:
            _LOG.exception("cohort job %s failed", job_id)
            _update_job(
                job_id,
                status="error",
                message=str(exc),
                error={"type": type(exc).__name__, "detail": traceback.format_exc(limit=5)},
                finished_at=time.time(),
            )

    ownership.spawn(runner, name=f"cohort-{job_id}")


def job_status(job_id: str) -> dict[str, Any] | None:
    with _JOBS_LOCK:
        record = _JOBS.get(job_id)
        if not record or not ownership.visible(record):
            return None
        # NaN/Infinity would make JSON.parse drop the whole response.
        return json.loads(json.dumps(record, ensure_ascii=False), parse_constant=lambda _: None)


# ---------------------------------------------------------------------------
# Wiring: search, fetch, model
# ---------------------------------------------------------------------------


def _llm_fn(provider: str | None = None):
    from gaworld.llm.providers import call_llm

    def call(prompt: str) -> str:
        return (
            call_llm(
                prompt,
                task="cohort_distill",
                provider=provider or None,
                max_tokens=DISTILL_MAX_TOKENS,
            )
            or ""
        )

    return call


def _news_config() -> dict[str, Any]:
    from gaworld.apps import dashboard_server as ds

    return (ds.CONFIG.get("news", {}) or {}) if isinstance(getattr(ds, "CONFIG", None), dict) else {}


def _keywords(description: str, group: str, region: str, explicit: Any) -> list[str]:
    """Terms a genuine source about this group must contain.

    Only the group's own short label gates relevance — an explicit
    ``keywords``, or a ``group`` / ``region`` the operator typed. A free-form
    sentence is never turned into a gate: nobody writes
    "杭州的外卖员，25-35岁" in a report, so a gate built from it would reject
    every real source and the run would end in "no usable material". With no
    gate, a search engine answering with platform landing pages is caught by
    the distill prompt's ``off_topic`` check instead.
    """
    if isinstance(explicit, list) and explicit:
        return [str(item).strip()[:24] for item in explicit[:4] if str(item).strip()]
    out: list[str] = []
    for candidate in (group, region):
        text = str(candidate or "").strip()
        if 2 <= len(text) <= 12 and text not in out:
            out.append(text)
    return out[:4]


def _modal_residence() -> str:
    """Where existing residents live — the fallback for a cohort with no housing evidence."""
    try:
        _fieldnames, rows = residents.read_state_rows()
    except (OSError, ValueError):
        return "杭州"
    counts = Counter(str(row.get("residence") or "").strip() for row in rows if row.get("residence"))
    return counts.most_common(1)[0][0] if counts else "杭州"


def _schema_meta() -> dict[str, Any]:
    return {
        "dimensions": {
            key: {"kind": kind, "vocabulary": list(vocab)} for key, (kind, vocab) in DIMENSIONS.items()
        },
        "fallbacks": {key: dict(shares) for key, shares in FALLBACK_SHARES.items()},
        "max_batch": MAX_BATCH,
        "preview_max": PREVIEW_MAX,
    }


# ---------------------------------------------------------------------------
# Research
# ---------------------------------------------------------------------------


def _research_now(
    description: str, group: str, region: str, provider: str | None, keywords: list[str], progress: Any
) -> dict[str, Any]:
    from gaworld.persona import research as persona_research

    with _RESEARCH_LOCK:
        dossier = research_mod.research(
            description,
            group=group,
            region=region,
            search_fn=persona_research.default_search_fn(_news_config()),
            fetch_fn=persona_research.default_fetch_fn(),
            keywords=keywords or None,
            progress=lambda f, m: progress(0.05 + 0.5 * f, m),
        )
        profile = distill_mod.distill(
            dossier,
            description=description,
            group=group,
            region=region,
            llm_fn=_llm_fn(provider),
            progress=lambda f, m: progress(0.55 + 0.4 * f, m),
        )
        profile.id = store_mod.new_id(profile.group or group or description, description)
        store_mod.save(profile, dossier, _base())
        store_mod.write_owner(profile.id, ownership.stamp(), _base())
    progress(0.99, "已归档")
    return {"cohort": profile.to_dict(), "id": profile.id, "schema": _schema_meta()}


def start_research(payload: dict[str, Any]) -> dict[str, Any]:
    payload = payload if isinstance(payload, dict) else {}
    population_scope.require_write()
    description = str(payload.get("description") or "").strip()
    if not description:
        raise ValueError("请填写群体描述，例如「杭州的外卖员」或「18-22 岁的在校大学生」")
    group = str(payload.get("group") or "").strip()[:60]
    region = str(payload.get("region") or "").strip()[:60]
    provider = str(payload.get("provider") or "").strip() or None
    keywords = _keywords(description, group, region, payload.get("keywords"))
    job_id = _new_job("cohort-research")
    _run_in_background(
        job_id, lambda progress: _research_now(description, group, region, provider, keywords, progress)
    )
    return {"job_id": job_id, "description": description, "keywords": keywords}


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------


def cohorts() -> dict[str, Any]:
    return {
        "cohorts": [row for row in store_mod.list_cohorts(_base()) if _mine(row["id"])],
        "schema": _schema_meta(),
    }


def detail(cohort_id: str) -> dict[str, Any] | None:
    profile = store_mod.load(cohort_id, _base())
    if profile is None or not _mine(cohort_id):
        return None
    return {
        "cohort": profile.to_dict(),
        "id": cohort_id,
        "generations": store_mod.generations(cohort_id, _base()),
        "schema": _schema_meta(),
    }


# ---------------------------------------------------------------------------
# Edits, preview, generation
# ---------------------------------------------------------------------------


def _load_for_edit(cohort_id: str, overrides: Any) -> CohortProfile:
    profile = store_mod.load(cohort_id, _base())
    if profile is None or not _mine(cohort_id):
        raise ValueError(f"找不到群体 {cohort_id!r}")
    if overrides:
        profile = profile.apply_overrides(overrides)
        profile.id = cohort_id
    return profile


def save_distribution(payload: dict[str, Any]) -> dict[str, Any]:
    """Persist the operator's edits without generating anybody."""
    payload = payload if isinstance(payload, dict) else {}
    population_scope.require_write()
    cohort_id = str(payload.get("cohort_id") or "").strip()
    profile = _load_for_edit(cohort_id, payload.get("distribution"))
    store_mod.save(profile, None, _base())
    return {"cohort": profile.to_dict(), "id": cohort_id}


def _sample_for(payload: dict[str, Any], *, limit: int) -> tuple[CohortProfile, Any]:
    cohort_id = str(payload.get("cohort_id") or "").strip()
    if not cohort_id:
        raise ValueError("缺少群体标识")
    try:
        size = int(payload.get("size") or 20)
    except (TypeError, ValueError):
        size = 20
    size = max(1, min(size, limit))
    try:
        seed = int(payload.get("seed") or 42)
    except (TypeError, ValueError):
        seed = 42
    profile = _load_for_edit(cohort_id, payload.get("distribution"))
    sampled = sample_cohort(profile, size, seed=seed, fallback_residence=_modal_residence())
    return profile, sampled


def preview(payload: dict[str, Any]) -> dict[str, Any]:
    """Who *would* be created — same seed, same sampler, nothing written."""
    _profile, sampled = _sample_for(payload, limit=PREVIEW_MAX)
    return {
        "summary": sampled.summary(),
        "residents": [
            {"index": item["index"], "notes": item["notes"], **item["payload"]} for item in sampled.residents
        ],
    }


def _generate_now(payload: dict[str, Any], progress: Any) -> dict[str, Any]:
    from gaworld.apps import persona_generate_api

    population_scope.require_write()
    profile, sampled = _sample_for(payload, limit=MAX_BATCH)
    provider = str(payload.get("provider") or "").strip() or None
    enrich = bool(payload.get("enrich"))

    created: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    total = max(1, len(sampled.residents))
    for position, item in enumerate(sampled.residents):
        progress(0.02 + 0.7 * (position / total), f"正在创建居民 {position + 1}/{total}…")
        try:
            result = residents.create_agent(item["payload"])
        except Exception as exc:  # one bad row must not lose the batch
            failed.append({"index": item["index"], "error": f"{type(exc).__name__}: {exc}"})
            continue
        created.append(
            {
                "id": result["id"],
                "name": result["name"],
                "index": item["index"],
                "notes": item["notes"],
            }
        )

    enriched: list[dict[str, Any]] = []
    enrich_failed: list[dict[str, Any]] = []
    if enrich and created:
        for position, row in enumerate(created):
            progress(
                0.74 + 0.22 * (position / len(created)), f"正在用模型撰写叙事 {position + 1}/{len(created)}…"
            )
            ok, bad = persona_generate_api.enrich_one(row["id"], provider)
            (enriched if ok else enrich_failed).append(ok or bad)

    ids = [row["id"] for row in created]
    profile.agent_ids = sorted({*profile.agent_ids, *ids})
    store_mod.save(profile, None, _base())
    record = {
        "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "size": sampled.size,
        "seed": sampled.seed,
        "agent_ids": ids,
        "failed": len(failed),
        "enriched": len(enriched),
        "fallbacks": sampled.fallbacks,
        "repaired": sampled.repaired,
        **ownership.stamp(),
    }
    store_mod.record_generation(profile.id, record, _base())

    progress(0.99, "汇总中…")
    return {
        "id": profile.id,
        "created": created,
        "failed": failed,
        "enriched": [row.get("id") for row in enriched if isinstance(row, dict)],
        "enrich_failed": enrich_failed,
        "summary": sampled.summary(),
        "agent_ids": ids,
    }


def start_generate(payload: dict[str, Any]) -> dict[str, Any]:
    payload = payload if isinstance(payload, dict) else {}
    population_scope.require_write()
    if not str(payload.get("cohort_id") or "").strip():
        raise ValueError("缺少群体标识")
    job_id = _new_job("cohort-generate")
    _run_in_background(job_id, lambda progress: _generate_now(payload, progress))
    return {"job_id": job_id, "status": "running"}


def delete(payload: dict[str, Any]) -> dict[str, Any]:
    cohort_id = str((payload or {}).get("cohort_id") or "").strip()
    if not cohort_id or not _mine(cohort_id):
        return {"deleted": False, "id": cohort_id}
    return {"deleted": store_mod.delete(cohort_id, _base()), "id": cohort_id}


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------


def handle_get(path: str, query: dict[str, Any] | None = None) -> tuple[dict[str, Any], int]:
    try:
        if path == "/api/cohort/list":
            return cohorts(), 200
        if path.startswith("/api/cohort/jobs/"):
            record = job_status(path.rsplit("/", 1)[-1])
            if record is None:
                return {"error": "Unknown job"}, 404
            return record, 200
        if path.startswith("/api/cohort/detail/"):
            found = detail(path.split("/", 4)[4])
            if found is None:
                return {"error": "Unknown cohort"}, 404
            return found, 200
    except (FileNotFoundError, ValueError) as exc:
        return {"error": str(exc)}, 400
    return {"error": "Unknown endpoint"}, 404


def handle_post(path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    payload = payload if isinstance(payload, dict) else {}
    try:
        if path == "/api/cohort/research":
            return start_research(payload), 202
        if path == "/api/cohort/preview":
            return preview(payload), 200
        if path == "/api/cohort/generate":
            return start_generate(payload), 202
        if path == "/api/cohort/save":
            return save_distribution(payload), 200
        if path == "/api/cohort/delete":
            return delete(payload), 200
    except (FileNotFoundError, ValueError, PermissionError) as exc:
        return {"error": str(exc)}, 400
    return {"error": "Unknown endpoint"}, 404


__all__ = [
    "MAX_BATCH",
    "cohorts",
    "delete",
    "detail",
    "handle_get",
    "handle_post",
    "job_status",
    "preview",
    "save_distribution",
    "start_generate",
    "start_research",
]
