"""Admission and receipt queries bound to the active world and one run attempt."""

from . import service
from .contracts import HBEError
from .mobile_compute import DB_NAME, VERSION, Desk, close_attempt


def _agents(value, count):
    valid = {f"a{index:04}" for index in range(count)}
    if (
        not isinstance(value, list)
        or not 1 <= len(value) <= min(128, count)
        or not all(isinstance(a, str) and a in valid for a in value)
        or len(set(value)) != len(value)
    ):
        raise HBEError("CONFIG_INVALID", "请选择本次运行中的居民（最多 128 位）")
    return value


def validate_options(options, config):
    if (
        not isinstance(options, dict)
        or set(options) != {"mode", "agents"}
        or options["mode"] not in ("trusted", "shadow")
    ):
        raise HBEError("CONFIG_INVALID", "请选择双算对照或受信设备模式")
    if config["llm"]["provider"] != "none" or any(
        config[key]["enabled"] for key in ("needs", "decision", "learning", "norms", "subsidy", "social")
    ):
        raise HBEError("CONFIG_INVALID", "手机计算仅适用于基础合成居民日常规则")
    _agents(options["agents"], config["simulation"]["agents"])
    if config["simulation"]["agents"] > 128:
        raise HBEError("CONFIG_INVALID", "手机实验每次最多 128 位合成居民")


def handle(action, payload):
    job_id = payload.get("id")
    if action in ("invite", "revoke", "devices"):
        service.require_write()
        path, job = service.owned_job(job_id)
    else:
        path = service.location(job_id)
        if not (path / DB_NAME).is_file():
            raise HBEError("NOT_FOUND", "未找到本世界的手机计算运行")
        job = service.read_json(path / "job.json")
    if job["world_id"] != service.world_id() or not job.get("mobile_mode"):
        raise HBEError("NOT_FOUND", "未找到本世界的手机计算运行")
    with Desk(path) as desk:
        if action == "revoke":
            device = payload.get("device")
            if not isinstance(device, str):
                raise HBEError("CONFIG_INVALID", "device ID required")
            desk.revoke(device)
            return {"revoked": True}
        if action == "devices":
            return {
                "devices": [
                    dict(row)
                    for row in desk.db.execute("SELECT id,expires,invite_until FROM devices ORDER BY rowid")
                ]
            }
        if action == "invite":
            if service.job_status(path, job)["status"] not in ("starting", "running", "queued"):
                raise HBEError("RUN_BUSY", "本次仿真已结束")
            return desk.invite(_agents(payload.get("agents"), job["config"]["simulation"]["agents"]))
        if action == "exchange":
            grant = desk.exchange(payload.get("code"), payload.get("retry_key"))
            if service.job_status(path, job)["status"] not in ("starting", "running", "queued"):
                desk.revoke(grant["device"])
                raise HBEError("RUN_BUSY", "本次仿真已结束")
            return grant
        token = payload.get("token")
        device = desk.device(token)
        if action == "leave":
            desk.revoke(device["id"])
            return {"revoked": True}
        if action == "release":
            desk.release(token)
            return {"released": True}
        if action not in ("claim", "resume", "results"):
            raise HBEError("NOT_FOUND", "unknown mobile operation")
        phase = service.job_status(path, job)["status"]
        active = phase in ("running", "queued", "starting")
        if not active:
            close_attempt(path, desk)
        if action == "results":
            return {"statuses": desk.submit(token, payload.get("answers"))}
        info = desk.stats(token) | {"status": phase, "world_id": job["world_id"], "version": VERSION}
        if not active:
            info["report_available"] = (path / "result/mobile_compute.json").is_file()
        if action == "claim":
            if payload.get("version") != VERSION:
                raise HBEError("CONFIG_INVALID", "请刷新页面以加载当前版本的计算规则")
            info["tasks"] = desk.claim(token) if active else []
        else:
            ids = payload.get("tasks", [])
            if not isinstance(ids, list) or len(ids) > 32:
                raise HBEError("CONFIG_INVALID", "invalid receipt request")
            receipts = {}
            for item in ids:
                if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                    raise HBEError("CONFIG_INVALID", "invalid receipt handle")
                row = desk.db.execute(
                    "SELECT state FROM tasks WHERE id=? AND revision=? AND lease=? AND device=?",
                    (
                        item["id"],
                        item.get("revision") if isinstance(item.get("revision"), str) else "",
                        item.get("lease")
                        if type(item.get("lease")) is int and 0 < item["lease"] <= 2**53
                        else 0,
                        device["id"],
                    ),
                ).fetchone()
                receipts[item["id"]] = row["state"] if row else "expired"
            info["receipts"] = receipts
        return info
