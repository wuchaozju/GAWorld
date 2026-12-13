"""Reconstruct one archived branch in a disposable, offline interview process.

The resident builder may write a location cache and seed a SQLite index. Both
must point at the copy *before* importing the simulator. The only private
channel back to the scheduler is the child's captured pipe.
"""

from __future__ import annotations

import contextlib
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

from gaworld.interview.schema import Answer, Question, Respondent

_CONTACT = re.compile(r"[\w.+-]+@[\w.-]+\.\w+|(?<!\d)(?:1[3-9]\d{9}|\d{17}[\dX])(?!\d)")
_SECRET = re.compile(
    r"(?i)\b(?:sk-[a-z0-9_-]{12,}|gh[pousr]_[a-z0-9]{20,}|bearer\s+[^\s]+)|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY|(?:api[_-]?key|password|access[_-]?token)\s*[:=]\s*\S+"
)
_ACTION = re.compile(r"(?:^|[；;\n])\s*((?:[01]\d|2[0-3]):[0-5]\d)\s+([^；;\n]+? -> [^；;\n]+?) \(salience=")


def digest(value: bytes | str) -> str:
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


def mask(text: str, names: dict[str, str]) -> str:
    for name, alias in names.items():
        text = text.replace(name, alias)
    return _SECRET.sub("【已移除】", _CONTACT.sub("【联系方式已移除】", text))


def actions(memory: list[Any], names: dict[str, str]) -> list[dict[str, Any]]:
    """Only timed activity/action pairs in day-end summaries, never plans or inferred trips."""
    rows = []
    for record in memory:
        match = re.match(r"^\[Day (\d+) Consolidation\]\s*", str(record))
        if not match:
            continue
        for time, text in _ACTION.findall(record[match.end() :]):
            rows.append(
                {
                    "day": int(match[1]),
                    "time": time,
                    "text": mask(text, names),
                    "source_record_sha256": digest(record),
                }
            )
    return sorted(rows, key=lambda row: (row["day"], row["time"]))


def _history(
    root: Path, city: str, ids: list[int], previous: str
) -> dict[int, list[tuple[Question, Answer]]]:
    result: dict[int, list[tuple[Question, Answer]]] = {i: [] for i in ids}
    source = root / "post_fork_interview_spec.json"
    if not previous and not source.exists():
        return result
    spec = json.loads(source.read_bytes())
    if spec["city"] != city:
        raise ValueError("branch city differs from the requested city")
    if not previous:
        return result
    question = Question.from_dict(spec["questions"][0])
    if question.id != previous or question.kind != "choice" or question.multi:
        raise ValueError("previous_choice must be the first archived single-choice question")
    archive = json.loads((root / "post_fork_interview_answers.json").read_bytes())
    if archive["city"] != city:
        raise ValueError("archived answer city mismatch")
    for transcript in archive["transcripts"]:
        person = Respondent.from_dict(transcript["respondent"])
        if (
            person.kind != "agent"
            or person.city != city
            or transcript["respondent"].get("uid", person.uid) != person.uid
        ):
            raise ValueError("invalid archived respondent")
        resident = int(person.ref)
        if resident not in result:
            continue
        answer = transcript["answers"][0]
        choice = answer.get("choice")
        if (
            result[resident]
            or answer.get("question_id") != previous
            or any(answer.get(k) for k in ("unparsed", "degraded", "error"))
            or not isinstance(choice, list)
            or len(choice) != 1
            or choice[0] not in question.options
        ):
            raise ValueError("invalid or duplicate archived choice")
        # No prior free text, explanation or subsequent question enters the interview.
        result[resident].append((question, Answer(question_id=previous, choice=choice)))
    if not all(result.values()):
        raise ValueError("missing archived choice")
    return result


def _last_step(path: Path, ids: list[int]) -> int:
    """Reject incomplete final snapshots before the ordinary latest-value reader can backfill them."""
    metrics: set[str] = set()
    last = -1
    seen: set[tuple[int, str]] = set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            resident, step = int(row["agent_id"]), int(row["step"])
            if step > last:
                last, seen = step, set()
            if resident not in ids:
                continue
            key = (resident, row["metric"])
            metrics.add(row["metric"])
            if not math.isfinite(float(row["value"])) or (step == last and key in seen):
                raise ValueError("invalid or duplicate state value")
            if step == last:
                seen.add(key)
    required = {"emotion", "stress", "econ_security", "city_identity"}
    if last < 0 or not required <= metrics or len(seen) != len(ids) * len(metrics):
        raise ValueError("missing resident or incomplete final state")
    return last


def _prompts(
    persona: str, history: list[tuple[Question, Answer]], questions: list[Question]
) -> tuple[str, dict[str, str]]:
    from gaworld.interview.prompt import build_turn_prompt

    turn = 1 + len(history)
    marker = "{Q" + str(turn) + "}"

    def build(question: Question) -> str:
        return build_turn_prompt(
            persona=persona, context="", question=question, history=history, turn_no=turn, total=turn
        )

    masked = build(replace(questions[0], text=marker))
    prompts = {q.id: build(q) for q in questions}
    if masked.count(marker) != 1 or any(
        q.text in masked or prompts[q.id] != masked.replace(marker, q.text) for q in questions
    ):
        raise ValueError("question leaked into the context or non-question text changed")
    return digest(masked), prompts


def _prepare(request: dict[str, Any]) -> dict[str, Any]:
    from gaworld.interview.local import CityInterviewer
    from gaworld.memory.store import MEMORY_DIR, VECTOR_DB_PATH
    from gaworld.settings import CONFIG

    memory_dir = Path.cwd() / "memory"
    city_dir = Path.cwd() / "bundle"
    if (
        Path(MEMORY_DIR) != memory_dir
        or Path(VECTOR_DB_PATH) != memory_dir / "vector_db.sqlite"
        or any(Path(CONFIG[k]).resolve().parent != city_dir for k in ("csv_path", "md_path", "map_path"))
    ):
        raise ValueError("unsafe reconstruction paths")
    ids = request["residents"]
    root = Path(request["root"])
    history = _history(root, request["city"], ids, request["previous_choice"])
    questions = [Question(**q) for q in request["questions"]]
    with (city_dir / "agents.csv").open(encoding="utf-8-sig", newline="") as stream:
        people = list(csv.DictReader(stream))
    roster = [int(p["id"]) for p in people]
    if len(set(roster)) != len(roster) or not set(ids) <= set(roster):
        raise ValueError("missing or duplicate city resident")
    profiles = (city_dir / "profiles.md").read_text(encoding="utf-8")
    headings = re.findall(r"^## Profile (\d+)｜(.+)$", profiles, re.M)
    expected = {i: [p["name"] for p in people if int(p["id"]) == i] for i in ids}
    if any([name for key, name in headings if int(key) == i] != expected[i] for i in ids):
        raise ValueError("city roster and profile names disagree")
    names = {p["name"]: f"居民{p['id']}号" for p in people if p.get("name")}
    state_file = Path.cwd() / "state.csv"
    step = _last_step(state_file, ids)
    interviewer = CityInterviewer(final_state_csv=str(state_file), require_recall=True)
    contexts = []
    for resident in ids:
        memory_bytes = (memory_dir / f"agent_{resident}.json").read_bytes()
        memory = json.loads(memory_bytes)
        goals = memory_dir / f"agent_{resident}_goals.json"
        if (
            not isinstance(memory, list)
            or not memory
            or (goals.exists() and not isinstance(json.loads(goals.read_bytes()), dict))
        ):
            raise ValueError("invalid resident memory or goals")
        prior = history[resident]
        respondent = Respondent(
            kind="agent", city=request["city"], ref=str(resident), label=f"居民{resident}号"
        )
        # Refuse to silently edit the wording, which is the study variable.
        study_text = [q.text for q in questions]
        for q, answer in prior:
            study_text.extend([q.text, *answer.choice])
        if any(mask(t, names) != t for t in study_text):
            raise ValueError("de-identify question and prior-choice text before interviewing")
        # Retrieval is anchored to the first wording, regardless of presentation order.
        persona = mask(interviewer.persona(respondent, [q for q, _ in prior] + questions[:1]), names)
        context_hash, prompts = _prompts(persona, prior, questions)
        state = interviewer.final_states()[resident]
        contexts.append(
            {
                "resident": resident,
                "step": step,
                "state_sha256": digest(
                    json.dumps(state, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                ),
                "memory_sha256": digest(memory_bytes),
                "goals_sha256": digest(goals.read_bytes()) if goals.exists() else "",
                "context_sha256": context_hash,
                "prior_choice": prior[0][1].choice[0] if prior else "",
                "actions": actions(memory, names),
                "prompts": prompts,
            }
        )
    return {"contexts": contexts, "names": names}


def freeze_branch(root: Path, bundle: Path, request: dict[str, Any]) -> dict[str, Any]:
    """Branch-specific paths are process globals. Isolate them from all source and output files."""
    from gaworld.city.bundle import CityBundle

    with tempfile.TemporaryDirectory(prefix="gaworld-interview-") as temp:
        scratch = Path(temp).resolve()
        city = scratch / "bundle"
        city.mkdir()
        source = CityBundle(directory=bundle)
        for path in (
            source.manifest_path,
            source.virtual_map_path,
            source.profiles_md_path,
            source.state_csv_path,
        ):
            shutil.copyfile(path, city / path.name)
        for path in (
            source.real_map_path,
            source.environment_path,
            source.knowledge_path,
            source.region_path,
            source.culture_path,
        ):
            if path.is_file():
                shutil.copyfile(path, city / path.name)
        memory = scratch / "memory"
        memory.mkdir()
        for resident in request["residents"]:
            for suffix in ("", "_goals", "_locations"):
                path = root / "memory" / f"agent_{resident}{suffix}.json"
                if not suffix or path.exists():
                    shutil.copyfile(path, memory / path.name)
        state = root / "state" / "agent_state_history.csv"
        # The regular reader expects a BOM-free file.
        (scratch / "state.csv").write_text(state.read_text(encoding="utf-8-sig"), encoding="utf-8")
        config = {
            "city": str(city),
            "stateful": True,
            "memory_dir": str(memory),
            "vector_db_path": str(memory / "vector_db.sqlite"),
            "vector_db_embedding_provider": "hash",
            "news": {"enabled": False},
            "city_news": {"enabled": False},
            "external_rag": {"enabled": False, "bootstrap": {"enabled": False}},
        }
        child = subprocess.run(
            [sys.executable, "-B", "-m", "gaworld.interview.variant_source"],
            cwd=scratch,
            env={
                "PATH": os.defpath,
                "HOME": str(scratch),
                "TMPDIR": str(scratch),
                "PYTHONPATH": str(Path(__file__).resolve().parents[2]),
                "PYTHONUTF8": "1",
                "PYTHONHASHSEED": "0",
                "GAWORLD_IGNORE_LOCAL_CONFIG": "1",
                "GAWORLD_LOG_FILE": "",
                "GAWORLD_CONFIG_OVERRIDES": json.dumps(config),
            },
            input=json.dumps(dict(request, root=str(root))),
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        if child.returncode:
            raise ValueError(
                f"cannot reconstruct branch {root.name}: check city, resident IDs, state, memory and previous_choice"
            )
        return json.loads(child.stdout)


def _offline(event: str, _args: Any) -> None:
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise RuntimeError("network access during offline reconstruction")


if __name__ == "__main__":
    sys.addaudithook(_offline)
    with contextlib.redirect_stdout(io.StringIO()):
        prepared = _prepare(json.load(sys.stdin))
    json.dump(prepared, sys.stdout, ensure_ascii=False)
