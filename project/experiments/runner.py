"""Single-run isolated executor: load dirty -> extract features -> retrieve -> clean -> official score -> trace."""
from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Any

from project import config
from project.agents.cleaning_agent import CleaningAgent
from project.benchmark import adapter, evaluator
from project.memory.retriever import MemoryRetriever
from project.memory.schemas import Memory
from project.memory.store import MemoryStore
from project.trace.trace_collector import append_trace

SNAPSHOT_V1_PATH = config.MEMORIES_DIR / "snapshot_v1.json"


class ExperimentRunner:
    def __init__(
        self,
        experiment: str,
        *,
        store: MemoryStore | None = None,
        use_embeddings: bool | None = None,
    ):
        self.experiment = experiment
        self.store = store or MemoryStore()
        self.retriever = MemoryRetriever(self.store, use_embeddings=use_embeddings)
        self.cleaner = CleaningAgent()

    def _resolve_memory_pool(self, group: str, memory_override: list[Memory] | None) -> list[Memory] | None:
        if memory_override is not None:
            return list(memory_override)
        if group == "A":
            return []
        if group == "B":
            if SNAPSHOT_V1_PATH.exists():
                return MemoryStore.load_snapshot(SNAPSHOT_V1_PATH)
            return self.store.latest(status="ACTIVE")
        if group == "C":
            return self.store.latest(status="ACTIVE")
        return []

    def run_one(
        self,
        task_id: str,
        *,
        group: str = "A",
        rep: int = 1,
        tag: str = "run",
        memory_override: list[Memory] | None = None,
        use_memory: bool | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        ts_tag = time.strftime("%Y%m%d_%H%M%S", time.localtime())
        run_id = f"{self.experiment}_{group}_{task_id}_r{rep}_{tag}_{ts_tag}_{uuid.uuid4().hex[:6]}"
        run_dir = config.RUNS_DIR / self.experiment / group / task_id / f"r{rep}" / f"{tag}_{run_id[-6:]}"
        run_dir.mkdir(parents=True, exist_ok=True)

        task = adapter.get_task(task_id)
        df = adapter.load_dirty(task)
        table_features = adapter.extract_table_features(df, task)
        data_profile = adapter.profile_for_prompt(df, task)

        with_mem = (group in ("B", "C") or memory_override is not None) if use_memory is None else use_memory
        selected_mems: list[Memory] = []
        retrieval_log: dict[str, Any] | None = None

        if with_mem:
            if memory_override is not None:
                # Validation replay: force-inject candidate memory directly without store gate
                selected_mems = list(memory_override)
                retrieval_log = {
                    "task_id": task_id,
                    "run_id": run_id,
                    "mode": "forced_validation_override",
                    "selected_ids": [f"{m.memory_id}@v{m.version}" for m in selected_mems],
                    "candidates_scored": [],
                    "filtered_out": [],
                }
            else:
                pool = self._resolve_memory_pool(group, None)
                ret = self.retriever.retrieve(
                    table_features,
                    run_id=run_id,
                    pool=pool,
                    log_to_store=True,
                )
                selected_mems = ret.selected
                retrieval_log = ret.to_log_dict()

        rec = self.cleaner.run(
            task,
            df,
            group=group,
            run_id=run_id,
            run_dir=run_dir,
            memories=selected_mems,
            data_profile=data_profile,
            temperature=temperature,
        )
        rec["experiment"] = self.experiment
        rec["rep"] = rep
        rec["tag"] = tag
        rec["table_features"] = table_features
        rec["retrieval"] = retrieval_log

        # Official UniClean Evaluation
        if rec["status"] == "ok" and rec["artifacts"].get("cleaned_csv"):
            eval_res = evaluator.evaluate(
                task,
                Path(rec["artifacts"]["cleaned_csv"]),
                run_dir / "scored",
                elapsed_s=rec.get("elapsed_s", 0.0),
            )
            rec["score_ok"] = eval_res["score_ok"]
            rec["score_error"] = eval_res["error"]
            rec["metrics"] = eval_res["metrics"]
            rec["column_diagnostics"] = eval_res["column_diagnostics"]
        else:
            rec["score_ok"] = False
            rec["score_error"] = rec.get("error") or "cleaning failed"
            rec["metrics"] = None
            rec["column_diagnostics"] = None

        # Update adopted counts in store for real non-override runs
        if with_mem and memory_override is None and rec.get("memory_adoption"):
            for m in selected_mems:
                if rec["memory_adoption"].get(m.memory_id, {}).get("adopted"):
                    self.store.record_usage(m.memory_id, m.version, adopted=1)

        append_trace(self.experiment, rec)
        return rec
