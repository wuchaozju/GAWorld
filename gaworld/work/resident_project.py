"""Role-grounded file edits for a resident's assigned project."""

from __future__ import annotations

import json
import re
from pathlib import PurePosixPath

from gaworld.llm.parsing import first_json_object
from gaworld.work import project_methods

MAX_BYTES = 96 * 1024
MAX_FILES = 64
MAX_ATTEMPTS = 3
_COMPONENT = re.compile(r"[\w. -]{1,100}")
_DEVICE = re.compile(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?", re.I)


def _path(name):
    if not isinstance(name, str) or len(name) > 240:
        raise ValueError("项目路径无效 / Invalid project path")
    parts = name.split("/")
    if any(
        not _COMPONENT.fullmatch(p) or p.startswith(".") or p.endswith((" ", ".")) or _DEVICE.fullmatch(p)
        for p in parts
    ):
        raise ValueError(f"无效文件名 / Invalid filename: {name[:240]}")
    return PurePosixPath(name)


def validate_files(entries):
    if not isinstance(entries, dict) or len(entries) > MAX_FILES:
        raise ValueError("最多 64 个文本文件 / Up to 64 text files per bundle")
    paths = set()
    directories = set()
    size = 0
    for name, content in entries.items():
        path = _path(name)
        if not isinstance(content, str) or "\x00" in content:
            raise ValueError("需要 UTF-8 文本 / Expected text files")
        size += len(content.encode())
        if size > MAX_BYTES:
            raise ValueError("每组文件最多 96 KiB / Bundle exceeds 96 KiB")
        key = name.casefold()
        parents = {p.as_posix().casefold() for p in path.parents}
        if key in paths or key in directories or paths & parents:
            raise ValueError(f"文件路径冲突 / Conflicting paths: {name}")
        paths.add(key)
        directories.update(parents)
    return dict(entries)


def spec(body):
    brief = body.get("brief")
    if not isinstance(brief, str) or not brief.strip() or len(brief) > 6000:
        raise ValueError("请填写 1–6000 字的任务 / Enter a brief of 1–6000 characters")
    tests = validate_files(body.get("tests"))
    if not any(PurePosixPath(p).match("test_*.py") for p in tests):
        raise ValueError("请提供 unittest 验收文件 test_*.py / Supply a unittest suite")
    return {
        "brief": brief.strip(),
        "files": validate_files(body.get("files", {})),
        "tests": tests,
        "max_attempts": MAX_ATTEMPTS,
    }


def role(detail, *, procedures=()):
    memory = (detail.get("memory") or {}).get("long_term") or []
    card = detail.get("agent_card") or {}
    growth = (detail.get("growth") or {}).get("items") or []
    practice_fields = ("name", "kind", "level", "total_minutes", "last_practiced_day")
    evidence = {
        "身份": detail["identity"],
        "档案": (detail.get("profile_text") or "")[:4000],
        "技能": card.get("skills") or [],
        "兴趣": card.get("interests") or [],
        "私有技能的实际操作步骤": [f"{s.name}：{s.body[:900]}" for s in procedures[:8]],
        "成长记录（水平、累计实练时间）": [
            {key: item[key] for key in practice_fields if key in item}
            for item in growth[:16]
            if isinstance(item, dict)
        ],
        "记忆": memory[-12:],
    }
    return "\n".join(
        f"{key}: {json.dumps(value, ensure_ascii=False)[:4000]}" for key, value in evidence.items()
    )


def _edit(files, raw):
    reply = first_json_object(raw)
    updates = reply.get("files")
    deletes = reply.get("delete", [])
    if not isinstance(deletes, list) or len(deletes) > MAX_FILES:
        raise ValueError("delete must be a list of project paths")
    next_files = dict(files)
    for name in deletes:
        _path(name)
        if name not in files:
            raise ValueError(f"Unknown project file: {name}")
        del next_files[name]
    next_files.update(validate_files(updates))
    return validate_files(next_files)


def execute(task, resident, model, check, progress):
    files = task["files"].copy()
    attempts = []
    status = "failed"
    error = ""
    methods = None
    for number in range(1, task["max_attempts"] + 1):
        previous = files
        plan = None
        try:
            try:
                if methods is None:
                    methods = project_methods.repertoire(resident, model)
                plan = project_methods.formulate(
                    methods, task, files, attempts[-1] if attempts else None, model
                )
                raw = project_methods.transcribe(plan, files, model)
                files = _edit(files, raw)
            except ValueError as exc:
                outcome = {"passed": False, "log": str(exc), "exit_code": None}
            else:
                outcome = check(files, task["tests"])
        except Exception as exc:
            error = str(exc)[:2000]
            status = "error"
            outcome = {"passed": False, "log": error, "exit_code": None}
        changed = sorted(k for k in previous.keys() | files.keys() if previous.get(k) != files.get(k))
        attempt = {
            "number": number,
            "approach": plan["draft"][:400] if plan else "",
            "method_plan": plan,
            "changed_files": changed,
            **outcome,
        }
        attempts.append(attempt)
        progress(attempt)
        if outcome["passed"]:
            status = "passed"
            break
        if status == "error":
            break
    return {"status": status, "files": files, "attempts": attempts, "message": error}
