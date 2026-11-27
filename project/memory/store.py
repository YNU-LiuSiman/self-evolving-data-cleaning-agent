"""L2 SQLite Versioned Memory Store with Embedding Cache, Audit Events & Snapshot Isolation."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from project import config
from project.memory.schemas import Memory, ValidationResult, utc_now_iso

DEFAULT_DB_PATH = config.MEMORIES_DIR / "memory.sqlite"


class MemoryStore:
    """Append-only versioned SQLite store for formal memories & audit logs."""

    def __init__(self, db_path: Path | str | None = None):
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _conn(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path), timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL;")
        return con

    def _init_schema(self) -> None:
        with self._conn() as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    memory_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    parent_version INTEGER,
                    memory_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    title TEXT NOT NULL,
                    trigger_features TEXT NOT NULL,
                    condition TEXT NOT NULL,
                    contraindications TEXT NOT NULL,
                    recommended_action TEXT NOT NULL,
                    code_template TEXT NOT NULL,
                    max_change_ratio_hint REAL NOT NULL,
                    evidence TEXT NOT NULL,
                    source_run_ids TEXT NOT NULL,
                    validation_evidence TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    retrieved_count INTEGER NOT NULL DEFAULT 0,
                    adopted_count INTEGER NOT NULL DEFAULT 0,
                    helped_count INTEGER NOT NULL DEFAULT 0,
                    harmed_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (memory_id, version)
                );

                CREATE TABLE IF NOT EXISTS memory_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    memory_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    event TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    evidence_run_ids TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS validation_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    memory_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    decision TEXT NOT NULL,
                    note TEXT NOT NULL,
                    task_ids TEXT NOT NULL,
                    base_run_ids TEXT NOT NULL,
                    cand_run_ids TEXT NOT NULL,
                    delta_edr REAL,
                    delta_precision REAL,
                    delta_false_edits REAL,
                    application_evidence TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS retrieval_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    selected_ids TEXT NOT NULL,
                    candidates_scored TEXT NOT NULL,
                    filtered_out TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS embedding_cache (
                    text_hash TEXT NOT NULL,
                    model TEXT NOT NULL,
                    vector_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (text_hash, model)
                );
                """
            )

    def _row_to_memory(self, row: sqlite3.Row) -> Memory:
        return Memory(
            memory_id=row["memory_id"],
            version=int(row["version"]),
            parent_version=row["parent_version"],
            memory_type=row["memory_type"],
            status=row["status"],
            title=row["title"],
            trigger_features=json.loads(row["trigger_features"]),
            condition=row["condition"],
            contraindications=row["contraindications"],
            recommended_action=row["recommended_action"],
            code_template=row["code_template"],
            max_change_ratio_hint=float(row["max_change_ratio_hint"]),
            evidence=row["evidence"],
            source_run_ids=json.loads(row["source_run_ids"]),
            validation_evidence=json.loads(row["validation_evidence"]),
            confidence=float(row["confidence"]),
            retrieved_count=int(row["retrieved_count"]),
            adopted_count=int(row["adopted_count"]),
            helped_count=int(row["helped_count"]),
            harmed_count=int(row["harmed_count"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def insert_memory(self, mem: Memory, event: str = "CREATED", detail: str = "") -> Memory:
        now = utc_now_iso()
        mem.created_at = mem.created_at or now
        mem.updated_at = now
        with self._conn() as con:
            con.execute(
                """
                INSERT INTO memories (
                    memory_id, version, parent_version, memory_type, status, title,
                    trigger_features, condition, contraindications, recommended_action,
                    code_template, max_change_ratio_hint, evidence, source_run_ids,
                    validation_evidence, confidence, retrieved_count, adopted_count,
                    helped_count, harmed_count, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mem.memory_id,
                    mem.version,
                    mem.parent_version,
                    mem.memory_type,
                    mem.status,
                    mem.title,
                    json.dumps(mem.trigger_features, ensure_ascii=False),
                    mem.condition,
                    mem.contraindications,
                    mem.recommended_action,
                    mem.code_template,
                    mem.max_change_ratio_hint,
                    mem.evidence,
                    json.dumps(mem.source_run_ids, ensure_ascii=False),
                    json.dumps(mem.validation_evidence, ensure_ascii=False),
                    mem.confidence,
                    mem.retrieved_count,
                    mem.adopted_count,
                    mem.helped_count,
                    mem.harmed_count,
                    mem.created_at,
                    mem.updated_at,
                ),
            )
            con.execute(
                """
                INSERT INTO memory_events (ts, memory_id, version, event, detail, evidence_run_ids)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (now, mem.memory_id, mem.version, event, detail or mem.title, json.dumps(mem.source_run_ids)),
            )
        return mem

    def add_new_version(
        self,
        old_mem: Memory,
        updates: dict[str, Any],
        *,
        event: str,
        reason: str,
        evidence_run_ids: list[str],
        new_status: str = "ACTIVE",
    ) -> Memory:
        """Append-only version evolution: mark old version SUPERSEDED, insert version+1."""
        now = utc_now_iso()
        data = old_mem.to_dict()
        data.update(updates)
        data["version"] = old_mem.version + 1
        data["parent_version"] = old_mem.version
        data["status"] = new_status
        data["created_at"] = now
        data["updated_at"] = now
        merged_sources = list(dict.fromkeys(list(old_mem.source_run_ids) + list(evidence_run_ids)))
        data["source_run_ids"] = merged_sources
        new_mem = Memory.from_dict(data)

        with self._conn() as con:
            con.execute(
                "UPDATE memories SET status = 'SUPERSEDED', updated_at = ? WHERE memory_id = ? AND version = ?",
                (now, old_mem.memory_id, old_mem.version),
            )
            con.execute(
                """
                INSERT INTO memories (
                    memory_id, version, parent_version, memory_type, status, title,
                    trigger_features, condition, contraindications, recommended_action,
                    code_template, max_change_ratio_hint, evidence, source_run_ids,
                    validation_evidence, confidence, retrieved_count, adopted_count,
                    helped_count, harmed_count, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_mem.memory_id,
                    new_mem.version,
                    new_mem.parent_version,
                    new_mem.memory_type,
                    new_mem.status,
                    new_mem.title,
                    json.dumps(new_mem.trigger_features, ensure_ascii=False),
                    new_mem.condition,
                    new_mem.contraindications,
                    new_mem.recommended_action,
                    new_mem.code_template,
                    new_mem.max_change_ratio_hint,
                    new_mem.evidence,
                    json.dumps(new_mem.source_run_ids, ensure_ascii=False),
                    json.dumps(new_mem.validation_evidence, ensure_ascii=False),
                    new_mem.confidence,
                    new_mem.retrieved_count,
                    new_mem.adopted_count,
                    new_mem.helped_count,
                    new_mem.harmed_count,
                    new_mem.created_at,
                    new_mem.updated_at,
                ),
            )
            con.execute(
                """
                INSERT INTO memory_events (ts, memory_id, version, event, detail, evidence_run_ids)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (now, new_mem.memory_id, new_mem.version, event, reason, json.dumps(evidence_run_ids)),
            )
        return new_mem

    def set_status(
        self,
        memory_id: str,
        status: str,
        *,
        version: int | None = None,
        note: str = "",
        evidence_run_ids: list[str] | None = None,
        validation_evidence: dict[str, Any] | None = None,
        confidence: float | None = None,
    ) -> Memory:
        now = utc_now_iso()
        cur = self.get(memory_id, version=version)
        if cur is None:
            raise KeyError(f"Memory not found: {memory_id}@{version}")
        with self._conn() as con:
            if validation_evidence is not None and confidence is not None:
                con.execute(
                    "UPDATE memories SET status=?, validation_evidence=?, confidence=?, updated_at=? WHERE memory_id=? AND version=?",
                    (status, json.dumps(validation_evidence, ensure_ascii=False), confidence, now, cur.memory_id, cur.version),
                )
            elif validation_evidence is not None:
                con.execute(
                    "UPDATE memories SET status=?, validation_evidence=?, updated_at=? WHERE memory_id=? AND version=?",
                    (status, json.dumps(validation_evidence, ensure_ascii=False), now, cur.memory_id, cur.version),
                )
            elif confidence is not None:
                con.execute(
                    "UPDATE memories SET status=?, confidence=?, updated_at=? WHERE memory_id=? AND version=?",
                    (status, confidence, now, cur.memory_id, cur.version),
                )
            else:
                con.execute(
                    "UPDATE memories SET status=?, updated_at=? WHERE memory_id=? AND version=?",
                    (status, now, cur.memory_id, cur.version),
                )
            con.execute(
                "INSERT INTO memory_events (ts, memory_id, version, event, detail, evidence_run_ids) VALUES (?, ?, ?, ?, ?, ?)",
                (now, cur.memory_id, cur.version, f"STATUS->{status}", note, json.dumps(evidence_run_ids or [])),
            )
        return self.get(cur.memory_id, version=cur.version)  # type: ignore

    def record_usage(self, memory_id: str, version: int, *, retrieved: int = 0, adopted: int = 0, helped: int = 0, harmed: int = 0) -> None:
        with self._conn() as con:
            con.execute(
                """
                UPDATE memories
                SET retrieved_count = retrieved_count + ?,
                    adopted_count = adopted_count + ?,
                    helped_count = helped_count + ?,
                    harmed_count = harmed_count + ?,
                    updated_at = ?
                WHERE memory_id = ? AND version = ?
                """,
                (retrieved, adopted, helped, harmed, utc_now_iso(), memory_id, version),
            )

    def get(self, memory_id: str, version: int | None = None) -> Memory | None:
        with self._conn() as con:
            if version is not None:
                row = con.execute(
                    "SELECT * FROM memories WHERE memory_id = ? AND version = ?",
                    (memory_id, version),
                ).fetchone()
            else:
                row = con.execute(
                    "SELECT * FROM memories WHERE memory_id = ? ORDER BY version DESC LIMIT 1",
                    (memory_id,),
                ).fetchone()
        return self._row_to_memory(row) if row else None

    def latest(self, status: str | None = None) -> list[Memory]:
        """Return the latest version of every memory lineage, optionally filtered by status."""
        with self._conn() as con:
            rows = con.execute(
                """
                SELECT m.* FROM memories m
                INNER JOIN (
                    SELECT memory_id, MAX(version) AS max_v FROM memories GROUP BY memory_id
                ) g ON m.memory_id = g.memory_id AND m.version = g.max_v
                ORDER BY m.created_at ASC, m.memory_id ASC
                """
            ).fetchall()
        mems = [self._row_to_memory(r) for r in rows]
        if status is not None:
            mems = [m for m in mems if m.status == status]
        return mems

    def all_versions(self) -> list[Memory]:
        with self._conn() as con:
            rows = con.execute("SELECT * FROM memories ORDER BY memory_id ASC, version ASC").fetchall()
        return [self._row_to_memory(r) for r in rows]

    def log_validation(self, res: ValidationResult) -> None:
        with self._conn() as con:
            con.execute(
                """
                INSERT INTO validation_logs (
                    ts, memory_id, version, decision, note, task_ids,
                    base_run_ids, cand_run_ids, delta_edr, delta_precision,
                    delta_false_edits, application_evidence
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    res.ts,
                    res.memory_id,
                    res.version,
                    res.decision,
                    res.note,
                    json.dumps(res.task_ids),
                    json.dumps(res.base_run_ids),
                    json.dumps(res.cand_run_ids),
                    res.delta_edr,
                    res.delta_precision,
                    res.delta_false_edits,
                    res.application_evidence,
                ),
            )

    def log_retrieval(self, log_dict: dict[str, Any]) -> None:
        with self._conn() as con:
            con.execute(
                """
                INSERT INTO retrieval_logs (ts, run_id, task_id, mode, selected_ids, candidates_scored, filtered_out)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    log_dict["ts"],
                    log_dict["run_id"],
                    log_dict["task_id"],
                    log_dict["mode"],
                    json.dumps(log_dict["selected_ids"]),
                    json.dumps(log_dict["candidates_scored"], ensure_ascii=False),
                    json.dumps(log_dict["filtered_out"], ensure_ascii=False),
                ),
            )

    # ---- Embedding SQLite Cache ----
    def get_cached_embedding(self, text_hash: str, model: str) -> list[float] | None:
        with self._conn() as con:
            row = con.execute(
                "SELECT vector_json FROM embedding_cache WHERE text_hash = ? AND model = ?",
                (text_hash, model),
            ).fetchone()
        return json.loads(row["vector_json"]) if row else None

    def put_cached_embedding(self, text_hash: str, model: str, vector: list[float]) -> None:
        with self._conn() as con:
            con.execute(
                "INSERT OR REPLACE INTO embedding_cache (text_hash, model, vector_json, created_at) VALUES (?, ?, ?, ?)",
                (text_hash, model, json.dumps(vector), utc_now_iso()),
            )

    # ---- Snapshots for Static Memory Group B ----
    def export_active_snapshot(self, path: Path) -> list[Memory]:
        active = self.latest(status="ACTIVE")
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps([m.to_dict() for m in active], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return active

    @staticmethod
    def load_snapshot(path: Path) -> list[Memory]:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return [Memory.from_dict(item) for item in data]

    def events(self) -> list[dict[str, Any]]:
        with self._conn() as con:
            rows = con.execute("SELECT * FROM memory_events ORDER BY id ASC").fetchall()
        return [dict(r) for r in rows]

    def validations(self) -> list[dict[str, Any]]:
        with self._conn() as con:
            rows = con.execute("SELECT * FROM validation_logs ORDER BY id ASC").fetchall()
        return [dict(r) for r in rows]

    def retrievals(self) -> list[dict[str, Any]]:
        with self._conn() as con:
            rows = con.execute("SELECT * FROM retrieval_logs ORDER BY id ASC").fetchall()
        return [dict(r) for r in rows]

    def stats(self) -> dict[str, Any]:
        lat = self.latest()
        vers = self.all_versions()
        by_status: dict[str, int] = {}
        for m in lat:
            by_status[m.status] = by_status.get(m.status, 0) + 1
        return {
            "total_lineages": len(lat),
            "total_versions": len(vers),
            "active": by_status.get("ACTIVE", 0),
            "candidate": by_status.get("CANDIDATE", 0),
            "rejected": by_status.get("REJECTED", 0),
            "retired": by_status.get("RETIRED", 0),
            "by_type_active": {
                "GUARDRAIL": sum(1 for m in lat if m.status == "ACTIVE" and m.memory_type == "GUARDRAIL"),
                "SKILL": sum(1 for m in lat if m.status == "ACTIVE" and m.memory_type == "SKILL"),
            },
        }
