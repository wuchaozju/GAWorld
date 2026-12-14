"""Keep a study or batch review together with the evidence it actually used.

Callers hold their local mutation lock for the short read/commit step only.
The expensive model calls always run outside that lock.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gaworld.research.batches import digest


def _write(path: Path, text: str) -> None:
    temp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        temp.write_text(text, encoding="utf-8")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


@dataclass(frozen=True)
class ReviewFiles:
    source: Path
    evidence_hash: str

    @classmethod
    def study(cls, record: Any) -> ReviewFiles:
        from gaworld.research.study import study_dir

        evidence = [record.id, record.attempt, record.protocol, record.evaluation, record.interpretation]
        return cls(study_dir(record.id) / "study.json", digest(evidence))

    @classmethod
    def batch(cls, record: dict[str, Any]) -> ReviewFiles:
        from gaworld.research.batches import directory

        keys = ("id", "protocol", "matrix", "cells", "inputs", "model_fingerprints", "models")
        return cls(directory(record["id"]) / "batch.json", digest({k: record.get(k) for k in keys}))

    def check_current(self, current: ReviewFiles) -> None:
        if self != current:
            raise ValueError("研究结果已变化，请根据最新数据重新生成评审和论文")

    def save(self, audit: dict[str, Any], paper: dict[str, Any] | None = None) -> None:
        directory = self.source.parent
        audit["evidence_hash"] = self.evidence_hash
        audit_json = json.dumps(audit, ensure_ascii=False, indent=2)
        _write(directory / "audit.md", str(audit.get("markdown") or ""))
        _write(directory / "audit.json", audit_json)
        if paper is not None:
            text = str(paper["markdown"])
            metadata = {k: paper[k] for k in ("sections", "verdict", "warnings")}
            metadata.update(
                evidence_hash=self.evidence_hash,
                audit_hash=digest(json.loads(audit_json)),
                markdown_hash=digest(text),
            )
            _write(directory / "manuscript.json", json.dumps(metadata, ensure_ascii=False, indent=2))
            _write(directory / "manuscript.md", text)

    def _validate(self, metadata: dict[str, Any], path: Path) -> None:
        # Legacy files lack fingerprints. A newer source may be a reset or retry.
        if "evidence_hash" not in metadata:
            if path.stat().st_mtime_ns >= self.source.stat().st_mtime_ns:
                return
        elif metadata["evidence_hash"] == self.evidence_hash:
            return
        raise LookupError("当前研究结果还没有对应的评审或论文，请重新生成")

    def audit(self) -> dict[str, Any]:
        path = self.source.with_name("audit.json")
        if not path.is_file():
            raise LookupError("还没有审计结果，请先运行审计")
        result = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(result, dict):
            raise ValueError("缺少有效的评审结论，请重新生成论文")
        self._validate(result, path)
        return result

    def _paper(self) -> tuple[str, dict[str, Any]]:
        path = self.source.with_name("manuscript.md")
        if not path.is_file():
            raise LookupError("还没有论文，请先生成论文")
        info = path.with_suffix(".json")
        metadata = json.loads(info.read_text(encoding="utf-8")) if info.is_file() else {}
        self._validate(metadata, path)
        text = path.read_text(encoding="utf-8")
        if "evidence_hash" in metadata and metadata.get("markdown_hash") != digest(text):
            raise ValueError("论文内容与保存的版本不一致，请重新生成论文")
        return text, metadata

    def manuscript(self) -> dict[str, Any]:
        """A current draft stays readable if its review is missing or has changed."""
        text, metadata = self._paper()
        verdict = metadata.get("verdict")
        blocked = ""
        try:
            audit = self.audit()
            # Older drafts had no separate metadata. Never replace a saved
            # draft's verdict with one from a later review.
            verdict = verdict or audit.get("verdict")
            self._check_submission(metadata, audit)
        except (LookupError, ValueError) as exc:
            blocked = str(exc)
        return {
            self.source.stem + "_id": self.source.parent.name,
            "markdown": text,
            "warnings": metadata.get("warnings") or {},
            "verdict": verdict or "",
            "submission_ready": not blocked,
            "submission_blocked_reason": blocked,
        }

    @staticmethod
    def _check_submission(metadata: dict[str, Any], audit: dict[str, Any]) -> None:
        verdict = audit.get("verdict")
        if verdict == "not_publishable":
            raise ValueError("评审判定为不建议发表，不能导出投稿稿；请先处理评审提出的问题")
        if verdict not in ("publishable", "publishable_with_minor", "major_revision"):
            raise ValueError("缺少有效的评审结论，请重新生成论文")
        if ("evidence_hash" in audit or "evidence_hash" in metadata) and metadata.get("audit_hash") != digest(
            audit
        ):
            raise ValueError("论文与当前评审版本不一致，请重新生成论文后导出")

    def submission(self) -> dict[str, Any]:
        text, metadata = self._paper()
        audit = self.audit()
        self._check_submission(metadata, audit)
        if audit["verdict"] == "major_revision":
            text = "> **本稿的评审判定为「需大修」。** 这是未经修订的初稿，请勿直接投稿。\n\n" + text
        return {"filename": f"{self.source.parent.name}-submission.md", "markdown": text}
