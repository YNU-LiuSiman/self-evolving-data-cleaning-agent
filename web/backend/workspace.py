"""Sandboxed web workspace manager: clones v2 baseline SQLite so live demos never corrupt archives."""
from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from pathlib import Path
from typing import Any

from project import config
from project.memory.store import MemoryStore

ROOT = config.ROOT
BASELINE_DB = config.MEMORIES_DIR / "memory.sqlite"
WEB_DATA_DIR = ROOT / "data" / "web"
LIVE_DB = WEB_DATA_DIR / "memory_live.sqlite"
WEB_RUNS_PATH = WEB_DATA_DIR / "web_runs.jsonl"
WEB_RUNS_DIR = WEB_DATA_DIR / "runs"
UPLOADS_DIR = WEB_DATA_DIR / "uploads"
SECURITY_LOG_PATH = WEB_DATA_DIR / "security_events.jsonl"

_LOCK = threading.Lock()


def ensure_workspace() -> None:
    WEB_DATA_DIR.mkdir(parents=True, exist_ok=True)
    WEB_RUNS_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        if not LIVE_DB.exists():
            _clone_baseline_db()


def _clone_baseline_db() -> None:
    for suffix in ("", "-wal", "-shm"):
        p = Path(f"{LIVE_DB}{suffix}")
        if p.exists():
            p.unlink()
    if BASELINE_DB.exists():
        # Use SQLite online backup API to get a clean consistent copy even if WAL exists
        src = sqlite3.connect(str(BASELINE_DB))
        dst = sqlite3.connect(str(LIVE_DB))
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
    else:
        MemoryStore(LIVE_DB)


def reset_to_baseline() -> dict[str, Any]:
    """Reset memory_live.sqlite back to the pristine v2 experiment archive."""
    WEB_DATA_DIR.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        _clone_baseline_db()
    store = get_live_store()
    return {
        "reset": True,
        "db_path": str(LIVE_DB),
        "stats": store.stats(),
    }


def get_live_store() -> MemoryStore:
    ensure_workspace()
    return MemoryStore(LIVE_DB)


def append_web_run(record: dict[str, Any]) -> None:
    ensure_workspace()
    with _LOCK:
        with open(WEB_RUNS_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def load_web_runs() -> list[dict[str, Any]]:
    if not WEB_RUNS_PATH.exists():
        return []
    rows: list[dict[str, Any]] = []
    with open(WEB_RUNS_PATH, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return rows


def append_security_event(event: dict[str, Any]) -> None:
    ensure_workspace()
    with _LOCK:
        with open(SECURITY_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")


def load_security_events(limit: int = 50) -> list[dict[str, Any]]:
    if not SECURITY_LOG_PATH.exists():
        return []
    rows: list[dict[str, Any]] = []
    with open(SECURITY_LOG_PATH, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return list(reversed(rows[-limit:]))


def load_all_known_traces_by_id() -> dict[str, dict[str, Any]]:
    """Combine L1 benchmark traces and live web runs for Gate 2 provenance lookup."""
    by_id: dict[str, dict[str, Any]] = {}
    traces_dir = config.TRACES_DIR
    if traces_dir.exists():
        for p in sorted(traces_dir.glob("*.jsonl")):
            with open(p, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        try:
                            rec = json.loads(line)
                            rid = rec.get("run_id")
                            if rid:
                                by_id[rid] = rec
                        except json.JSONDecodeError:
                            continue
    for rec in load_web_runs():
        rid = rec.get("run_id")
        if rid:
            by_id[rid] = rec
    return by_id
