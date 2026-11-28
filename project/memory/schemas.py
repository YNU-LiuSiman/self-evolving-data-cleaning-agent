"""Data schemas for dual-layer (GUARDRAIL + SKILL) versioned memory system."""
from __future__ import annotations

import hashlib
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any


def utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def new_memory_id() -> str:
    return f"mem_{uuid.uuid4().hex[:10]}"


def text_sha256(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


@dataclass
class Memory:
    memory_id: str = field(default_factory=new_memory_id)
    version: int = 1
    parent_version: int | None = None
    memory_type: str = "GUARDRAIL"  # "GUARDRAIL" | "SKILL"
    status: str = "CANDIDATE"  # "CANDIDATE" | "ACTIVE" | "SUPERSEDED" | "RETIRED" | "REJECTED"
    title: str = ""
    trigger_features: dict[str, Any] = field(default_factory=dict)
    condition: str = ""
    contraindications: str = ""
    recommended_action: str = ""
    code_template: str = ""  # Optional reusable Python snippet for SKILL type (zero dataset hardcoding)
    max_change_ratio_hint: float = 0.15
    evidence: str = ""
    source_run_ids: list[str] = field(default_factory=list)
    validation_evidence: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.5
    retrieved_count: int = 0
    adopted_count: int = 0
    helped_count: int = 0
    harmed_count: int = 0
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def searchable_text(self) -> str:
        tf = self.trigger_features or {}
        parts = [
            self.title,
            self.memory_type,
            self.condition,
            self.recommended_action,
            self.contraindications,
            " ".join(tf.get("error_types", [])),
            " ".join(tf.get("target_col_kinds", [])),
            "requires_fd" if tf.get("requires_fd") else "",
        ]
        return " | ".join(p for p in parts if p)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Memory":
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in d.items() if k in valid})


@dataclass
class ValidationResult:
    memory_id: str
    version: int
    decision: str  # "ACCEPT" | "REJECT" | "NEED_MORE_EVIDENCE" | "CONFLICT"
    note: str
    task_ids: list[str] = field(default_factory=list)
    base_run_ids: list[str] = field(default_factory=list)
    cand_run_ids: list[str] = field(default_factory=list)
    delta_edr: float | None = None
    delta_precision: float | None = None
    delta_false_edits: float | None = None
    application_evidence: str = ""
    pair_diagnostics: list[dict[str, Any]] = field(default_factory=list)
    ts: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RetrievalResult:
    task_id: str
    run_id: str
    mode: str  # "embedding+bm25+feature" | "ngram+bm25+feature"
    selected: list[Memory]
    candidates_scored: list[dict[str, Any]]
    filtered_out: list[dict[str, Any]]
    ts: str = field(default_factory=utc_now_iso)

    def to_log_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "run_id": self.run_id,
            "mode": self.mode,
            "selected_ids": [f"{m.memory_id}@v{m.version}" for m in self.selected],
            "candidates_scored": self.candidates_scored,
            "filtered_out": self.filtered_out,
            "ts": self.ts,
        }
