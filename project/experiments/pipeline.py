"""End-to-end experiment pipeline CLI: learn -> extract -> test1 -> evolve -> test2 -> status."""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from project import config
from project.agents.memory_agent import MemoryAgent
from project.experiments.runner import SNAPSHOT_V1_PATH, ExperimentRunner
from project.memory.store import MemoryStore
from project.memory.updater import MemoryUpdater
from project.memory.validator import MemoryValidator
from project.trace.trace_collector import load_all_traces, load_traces


def _fmt_rec(rec: dict[str, Any]) -> str:
    m = rec.get("metrics") or {}
    diag = rec.get("column_diagnostics") or {}
    tok = (rec.get("tokens") or {}).get("total_tokens", 0)
    return (
        f"[{rec.get('experiment')}] grp={rec.get('group')} task={rec.get('task_id')} r={rec.get('rep')} "
        f"status={rec.get('status')} struct={((rec.get('invariants') or {}).get('structure_ok'))} "
        f"EDR={m.get('edr')} P={m.get('accuracy')} R={m.get('recall')} "
        f"FP={diag.get('total_fp')} chg={rec.get('changed_cells')} "
        f"mem={rec.get('memory_ids')} tok={tok} t={rec.get('elapsed_s')}s "
        f"err={(rec.get('error') or '')[:80]}"
    )


def _run_jobs(experiment: str, jobs: list[dict[str, Any]], parallel: int) -> list[dict[str, Any]]:
    runner = ExperimentRunner(experiment)
    results: list[dict[str, Any]] = []
    if parallel <= 1:
        for job in jobs:
            rec = runner.run_one(**job)
            print(_fmt_rec(rec), flush=True)
            results.append(rec)
        return results

    with ThreadPoolExecutor(max_workers=parallel) as ex:
        futs = [ex.submit(runner.run_one, **job) for job in jobs]
        for fut in as_completed(futs):
            rec = fut.result()
            print(_fmt_rec(rec), flush=True)
            results.append(rec)
    return results


def stage_learn(parallel: int = 3, reps: int = 2) -> None:
    jobs = [
        {"task_id": tid, "group": "A", "rep": r, "tag": "learn"}
        for tid in config.LEARNING_TASKS
        for r in range(1, reps + 1)
    ]
    print(f"[learn] starting {len(jobs)} runs across {config.LEARNING_TASKS} (reps={reps})...", flush=True)
    _run_jobs("learn", jobs, parallel)


def stage_extract(val_reps: int = 2, val_max_tasks: int = 2) -> None:
    store = MemoryStore()
    learn_traces = load_traces("learn")
    traces_by_id = {t["run_id"]: t for t in learn_traces}
    print(f"[extract] loaded {len(learn_traces)} learn traces", flush=True)

    # Pass any prior validation rejections (from Validation Set ONLY) for iterative reflection
    prior_rej = [
        {
            "memory_id": m.memory_id,
            "memory_type": m.memory_type,
            "title": m.title,
            "trigger_features": m.trigger_features,
            "note": (m.validation_evidence or {}).get("note", ""),
        }
        for m in store.latest()
        if m.status == "REJECTED"
    ]
    if prior_rej:
        print(f"[extract] feeding {len(prior_rej)} prior validation rejections for round-2 reflection", flush=True)

    candidates = MemoryAgent().extract_candidates(learn_traces, prior_rejections=prior_rej or None)
    print(f"[extract] MemoryAgent proposed {len(candidates)} candidates", flush=True)
    for c in candidates:
        store.insert_memory(c, event="EXTRACTED", detail=f"{c.memory_type}: {c.title}")
        print(f"  + {c.memory_id} [{c.memory_type}] {c.title} | tf={c.trigger_features}", flush=True)

    val_runner = ExperimentRunner("validation", store=store)

    def _replay(task_id: str, group: str, rep: int = 1, tag: str = "val", memory_override=None):
        rec = val_runner.run_one(
            task_id, group=group, rep=rep, tag=tag, memory_override=memory_override
        )
        print("  " + _fmt_rec(rec), flush=True)
        return rec

    validator = MemoryValidator(
        _replay,
        config.VALIDATION_TASKS,
        reps_per_task=val_reps,
        max_tasks=val_max_tasks,
    )

    for c in candidates:
        print(f"[validate] validating {c.memory_id} ({c.title})...", flush=True)
        vres = validator.validate(c, traces_by_id)
        store.log_validation(vres)
        ev_dict = {
            "task_ids": vres.task_ids,
            "delta_edr": vres.delta_edr,
            "delta_precision": vres.delta_precision,
            "delta_false_edits": vres.delta_false_edits,
            "note": vres.note,
        }
        if vres.decision == "ACCEPT":
            conf = min(0.90, max(0.60, 0.70 + (vres.delta_edr or 0.0)))
            store.set_status(
                c.memory_id,
                "ACTIVE",
                version=c.version,
                note=vres.note,
                evidence_run_ids=vres.cand_run_ids,
                validation_evidence=ev_dict,
                confidence=round(conf, 2),
            )
        elif vres.decision in ("REJECT", "CONFLICT"):
            store.set_status(
                c.memory_id,
                "REJECTED",
                version=c.version,
                note=vres.note,
                evidence_run_ids=vres.cand_run_ids,
                validation_evidence=ev_dict,
                confidence=0.25,
            )
        else:
            store.set_status(
                c.memory_id,
                "CANDIDATE",
                version=c.version,
                note=vres.note,
                evidence_run_ids=vres.cand_run_ids,
                validation_evidence=ev_dict,
                confidence=0.45,
            )
        print(f"[validate] -> {c.memory_id} {vres.decision} :: {vres.note}", flush=True)

    snap = store.export_active_snapshot(SNAPSHOT_V1_PATH)
    print(f"[extract] exported snapshot_v1 ({len(snap)} ACTIVE memories) -> {SNAPSHOT_V1_PATH}", flush=True)


def stage_test(stage_name: str, tasks: list[str], parallel: int = 4, reps: int | None = None) -> None:
    n_reps = reps or config.DEFAULT_REPS
    jobs = [
        {"task_id": tid, "group": grp, "rep": r, "tag": stage_name}
        for tid in tasks
        for r in range(1, n_reps + 1)
        for grp in ("A", "B", "C")
    ]
    print(f"[{stage_name}] starting {len(jobs)} runs across {tasks} (A/B/C x {n_reps})...", flush=True)
    _run_jobs(stage_name, jobs, parallel)


def stage_evolve(parallel: int = 3, reps: int = 1) -> None:
    store = MemoryStore()
    active = store.latest(status="ACTIVE")
    if not active:
        print("[evolve] No ACTIVE memories to evolve.", flush=True)
        return

    jobs = [
        {"task_id": tid, "group": "C", "rep": r, "tag": "evolve_fb"}
        for tid in config.FEEDBACK_TASKS
        for r in range(1, reps + 1)
    ]
    print(f"[evolve] collecting {len(jobs)} feedback runs on {config.FEEDBACK_TASKS}...", flush=True)
    fb_recs = _run_jobs("evolve", jobs, parallel)

    all_traces = load_all_traces()
    by_id = {t["run_id"]: t for t in all_traces}
    # Use evolve feedback runs (and any completed non-test1? Strictly ONLY evolve feedback traces — zero test leakage!)
    proposals = MemoryAgent().propose_updates(active, fb_recs)
    print(f"[evolve] MemoryAgent proposals ({len(proposals)}):", flush=True)
    print(json.dumps(proposals, ensure_ascii=False, indent=2), flush=True)

    applied = MemoryUpdater(store).apply(proposals, by_id)
    print("[evolve] applied:", json.dumps(applied, ensure_ascii=False, indent=2), flush=True)

    evo_log_path = config.MEMORIES_DIR / "evolution_log.json"
    evo_log_path.write_text(
        json.dumps({"proposals": proposals, "applied": applied, "stats": store.stats()}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[evolve] saved evolution log -> {evo_log_path}", flush=True)


def stage_status() -> None:
    store = MemoryStore()
    print("Memory Store Stats:", store.stats())
    for m in store.latest():
        print(
            f"  {m.memory_id} v{m.version} [{m.status:10s}] [{m.memory_type:9s}] "
            f"conf={m.confidence:.2f} retr={m.retrieved_count} adopt={m.adopted_count} :: {m.title}"
        )


def main() -> None:
    ap = argparse.ArgumentParser(description="Self-Evolving Data Cleaning Agent Pipeline")
    ap.add_argument("stage", choices=["learn", "extract", "test1", "evolve", "test2", "status"])
    ap.add_argument("--parallel", type=int, default=3)
    ap.add_argument("--reps", type=int, default=None)
    ap.add_argument("--val-reps", type=int, default=2)
    ap.add_argument("--val-max-tasks", type=int, default=2)
    args = ap.parse_args()

    if args.stage == "learn":
        stage_learn(parallel=args.parallel, reps=args.reps or 2)
    elif args.stage == "extract":
        stage_extract(val_reps=args.val_reps, val_max_tasks=args.val_max_tasks)
    elif args.stage == "test1":
        stage_test("test1", config.TEST_TASKS_R1, parallel=args.parallel, reps=args.reps)
    elif args.stage == "evolve":
        stage_evolve(parallel=args.parallel, reps=args.reps or 1)
    elif args.stage == "test2":
        stage_test("test2", config.TEST_TASKS_R2, parallel=args.parallel, reps=args.reps)
    elif args.stage == "status":
        stage_status()


if __name__ == "__main__":
    main()
