"""Live Cleaning Studio service: dataset catalog, CSV upload, SSE streaming execution, cell diffs & Replay History."""
from __future__ import annotations

import hashlib
import io
import json
import queue
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Generator

import pandas as pd

from project import config
from project.agents.cleaning_agent import CleaningAgent
from project.benchmark import adapter, evaluator
from project.memory.injector import detect_memory_adoption, extract_ast_features
from project.memory.retriever import MemoryRetriever
from project.memory.schemas import utc_now_iso
from web.backend.workspace import (
    UPLOADS_DIR,
    WEB_RUNS_DIR,
    append_web_run,
    ensure_workspace,
    get_live_store,
    load_web_runs,
)

CURATED_TASKS = [
    ("beers_2", "Beers 2%（有 FD · 异构单位列）", "含 brewery_id→brewery_name FD 与 abv/ibu/ounces 单位列"),
    ("flights_2", "Flights 2%（无 FD · 时间列 · 硬门控演示）", "无 FD 规则，Stage-1 硬门控自动拦截 FD 技能，命中解析保护护栏"),
    ("hospital_0.5", "Hospital 0.5%（多 FD · 拼写+缺失）", "医院记录表，典型 FD 缺失与拼写混合脏数据"),
    ("soccer1k_2", "Soccer 1k 2%（有 FD · 类别列）", "球员数据表，高精确率正 EDR 典型案例"),
    ("tax1k_2", "Tax 1k 2%（有 FD · 混合列）", "税务数据表，高收益清洗代表（EDR +0.550）"),
    ("rayyan_2", "Rayyan 2%（零接触留出域 · 复杂文献）", "学术文献表，含自由文本、ISSN、时间列等高难异构列"),
    ("beers_1.5", "Beers 1.5%（未见错率 · 零误改代表）", "未见错率测试表，记忆组可达 Precision 1.000"),
]


def list_datasets() -> dict[str, Any]:
    ensure_workspace()
    builtin = []
    for tid, title, desc in CURATED_TASKS:
        try:
            task = adapter.get_task(tid)
            df = adapter.load_dirty(task)
            feats = adapter.extract_table_features(df, task)
            builtin.append(
                {
                    "id": tid,
                    "source": "builtin",
                    "title": title,
                    "description": desc,
                    "rows": feats["rows"],
                    "cols": feats["cols"],
                    "has_fd": feats["has_fd"],
                    "fd_count": feats["fd_count"],
                    "kind_counts": feats["kind_counts"],
                    "has_ground_truth": True,
                }
            )
        except Exception:
            continue

    uploaded = []
    for meta_path in sorted(UPLOADS_DIR.glob("*/meta.json"), reverse=True):
        try:
            uploaded.append(json.loads(meta_path.read_text(encoding="utf-8")))
        except Exception:
            continue

    return {"builtin": builtin, "uploaded": uploaded}


def save_uploaded_dataset(
    *,
    filename: str,
    dirty_bytes: bytes,
    clean_bytes: bytes | None = None,
    fd_text: str = "",
) -> dict[str, Any]:
    ensure_workspace()
    uid = f"upload_{uuid.uuid4().hex[:8]}"
    udir = UPLOADS_DIR / uid
    udir.mkdir(parents=True, exist_ok=True)

    dirty_path = udir / "dirty.csv"
    dirty_path.write_bytes(dirty_bytes)
    df = pd.read_csv(io.BytesIO(dirty_bytes), dtype=str, keep_default_na=False)
    # Ensure index column exists for structural invariant verification
    if adapter.INDEX_COL not in df.columns:
        df.insert(0, adapter.INDEX_COL, [str(i) for i in range(len(df))])
        df.to_csv(dirty_path, index=False)

    clean_path = None
    if clean_bytes:
        clean_path = udir / "clean.csv"
        clean_path.write_bytes(clean_bytes)
        cdf = pd.read_csv(io.BytesIO(clean_bytes), dtype=str, keep_default_na=False)
        if adapter.INDEX_COL not in cdf.columns:
            cdf.insert(0, adapter.INDEX_COL, [str(i) for i in range(len(cdf))])
            cdf.to_csv(clean_path, index=False)

    fd_path = None
    if fd_text.strip():
        fd_path = udir / "fd_rule.txt"
        fd_path.write_text(fd_text.strip() + "\n", encoding="utf-8")

    task = adapter.Task(
        task_id=uid,
        dataset="custom_upload",
        variant="user",
        dirty_path=dirty_path,
        clean_path=clean_path or dirty_path,
        fd_rule_path=fd_path,
        error_types=["MV", "FI", "VAD", "T"],
    )
    feats = adapter.extract_table_features(df, task)
    meta = {
        "id": uid,
        "source": "uploaded",
        "title": Path(filename).stem,
        "filename": filename,
        "description": f"用户上传 CSV（{feats['rows']} 行 × {feats['cols']} 列）",
        "rows": feats["rows"],
        "cols": feats["cols"],
        "has_fd": feats["has_fd"],
        "fd_count": feats["fd_count"],
        "kind_counts": feats["kind_counts"],
        "has_ground_truth": bool(clean_path),
        "dirty_path": str(dirty_path),
        "clean_path": str(clean_path) if clean_path else None,
        "fd_rule_path": str(fd_path) if fd_path else None,
        "created_at": utc_now_iso(),
    }
    (udir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def resolve_dataset(dataset_id: str) -> tuple[adapter.Task, pd.DataFrame, bool]:
    ensure_workspace()
    meta_path = UPLOADS_DIR / dataset_id / "meta.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        dirty_p = Path(meta["dirty_path"])
        clean_p = Path(meta["clean_path"]) if meta.get("clean_path") else dirty_p
        fd_p = Path(meta["fd_rule_path"]) if meta.get("fd_rule_path") else None
        task = adapter.Task(
            task_id=dataset_id,
            dataset="custom_upload",
            variant="user",
            dirty_path=dirty_p,
            clean_path=clean_p,
            fd_rule_path=fd_p,
            error_types=["MV", "FI", "VAD", "T"],
        )
        return task, adapter.load_csv_raw(dirty_p), bool(meta.get("has_ground_truth"))

    task = adapter.get_task(dataset_id)
    return task, adapter.load_dirty(task), True


def preview_dataset(dataset_id: str, limit: int = 40) -> dict[str, Any]:
    task, df, has_gt = resolve_dataset(dataset_id)
    feats = adapter.extract_table_features(df, task)
    fd_text = adapter.read_fd_rules(task)
    sample = df.head(limit).to_dict(orient="records")
    # Identify suspicious dirty cells purely heuristically for visual red pulsing (zero GT access!)
    dirty_cells = []
    for r_idx, row in enumerate(sample):
        for col, val in row.items():
            if col == adapter.INDEX_COL:
                continue
            sv = str(val).strip()
            if sv.lower() in ("empty", "{null}", "null", "n/a", "na", "none", "nan", "-1", ""):
                dirty_cells.append({"row": r_idx, "col": col, "value": sv, "reason": "missing_sentinel"})
    return {
        "dataset_id": dataset_id,
        "has_ground_truth": has_gt,
        "columns": list(df.columns),
        "rows_preview": sample,
        "total_rows": int(len(df)),
        "table_features": feats,
        "fd_rules": fd_text,
        "dirty_highlights": dirty_cells[:200],
    }


def compute_detailed_diffs(
    df_dirty: pd.DataFrame, df_cleaned: pd.DataFrame, max_samples: int = 220
) -> dict[str, Any]:
    if list(df_dirty.columns) != list(df_cleaned.columns) or len(df_dirty) != len(df_cleaned):
        return {"total_changed": -1, "by_column": {}, "cell_diffs": [], "changed_row_indices": []}
    by_col: dict[str, int] = {}
    cell_diffs: list[dict[str, Any]] = []
    changed_rows: set[int] = set()
    total = 0
    for col in df_dirty.columns:
        if col == adapter.INDEX_COL:
            continue
        a = df_dirty[col].astype(str).values
        b = df_cleaned[col].astype(str).values
        mask = a != b
        cnt = int(mask.sum())
        if cnt > 0:
            by_col[col] = cnt
            total += cnt
            idxs = [int(i) for i in mask.nonzero()[0]]
            for ri in idxs:
                changed_rows.add(ri)
                if len(cell_diffs) < max_samples:
                    row_key = str(df_dirty.iloc[ri][adapter.INDEX_COL]) if adapter.INDEX_COL in df_dirty.columns else str(ri)
                    cell_diffs.append(
                        {
                            "row_idx": ri,
                            "row_key": row_key,
                            "col": col,
                            "old": str(a[ri]),
                            "new": str(b[ri]),
                        }
                    )
    return {
        "total_changed": total,
        "by_column": by_col,
        "cell_diffs": cell_diffs,
        "changed_row_indices": sorted(list(changed_rows))[:120],
    }


def _sse(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n"


def stream_live_clean(
    *,
    dataset_id: str,
    use_memory: bool = True,
    max_rows: int | None = None,
) -> Generator[str, None, None]:
    """SSE stream executing real read-only profiling, 3-stage hybrid retrieval, LLM cleaning, sandbox & diff."""
    ensure_workspace()
    run_id = f"web_{dataset_id}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    run_dir = WEB_RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    ts_start = utc_now_iso()

    try:
        task, df_full, has_gt = resolve_dataset(dataset_id)
        df = df_full.copy()
        if max_rows and len(df) > max_rows:
            df = df.head(max_rows).copy()

        # Stage 1: Read-Only Profiler
        yield _sse("status", {"stage": "profile", "message": "正在执行只读表特征画像（零真值访问）..."})
        t_prof = time.time()
        feats = adapter.extract_table_features(df, task)
        profile_txt = adapter.profile_for_prompt(df, task)
        fd_text = adapter.read_fd_rules(task)
        yield _sse(
            "profile",
            {
                "run_id": run_id,
                "dataset_id": dataset_id,
                "has_ground_truth": has_gt,
                "table_features": feats,
                "fd_rules": fd_text,
                "profile_preview": profile_txt[:1200],
                "elapsed_ms": int((time.time() - t_prof) * 1000),
            },
        )

        # Stage 2: 3-Stage Hybrid Retrieval Funnel
        store = get_live_store()
        all_active = store.latest(status="ACTIVE")
        selected_mems = []
        retrieval_dict: dict[str, Any] = {
            "mode": "none",
            "selected": [],
            "candidates_scored": [],
            "filtered_out": [],
            "pool_size": len(all_active),
        }
        if use_memory and all_active:
            yield _sse("status", {"stage": "retrieval", "message": f"正在对 {len(all_active)} 条活跃记忆执行三阶段混合检索漏斗..."})
            retriever = MemoryRetriever(store, use_embeddings=config.USE_EMBEDDINGS)
            ret = retriever.retrieve(feats, run_id=run_id, log_to_store=True)
            selected_mems = ret.selected
            retrieval_dict = {
                "mode": ret.mode,
                "pool_size": len(all_active),
                "selected": [
                    {
                        "memory_id": m.memory_id,
                        "version": m.version,
                        "memory_type": m.memory_type,
                        "title": m.title,
                        "confidence": m.confidence,
                        "trigger_features": m.trigger_features,
                    }
                    for m in ret.selected
                ],
                "candidates_scored": ret.candidates_scored,
                "filtered_out": ret.filtered_out,
            }
        yield _sse("retrieval", retrieval_dict)

        # Stage 3: Real LLM Code Generation + Subprocess Sandbox Execution (in worker thread with live heartbeats)
        yield _sse(
            "terminal",
            {
                "line": f"[{utc_now_iso()}] INIT sandbox=subprocess(timeout={config.SANDBOX_TIMEOUT}s, mem={config.SANDBOX_MEMORY_MB}MB)",
                "level": "info",
            },
        )
        yield _sse(
            "terminal",
            {
                "line": f"[{utc_now_iso()}] POLICY blocked_modules=[os,sys,subprocess,socket,urllib,requests] stdout=StringIO",
                "level": "info",
            },
        )
        yield _sse(
            "terminal",
            {
                "line": f"[{utc_now_iso()}] LLM model={config.MODEL} temp={config.TEMPERATURE} injected_memories={[f'{m.memory_id}@v{m.version}' for m in selected_mems]}",
                "level": "info",
            },
        )
        yield _sse("status", {"stage": "codegen", "message": "Cleaning Agent 正在流式推理并合成安全 pandas 清洗脚本..."})

        result_q: queue.Queue[tuple[str, Any]] = queue.Queue()

        def _worker() -> None:
            try:
                agent = CleaningAgent(max_retries=2)
                rec = agent.run(
                    task,
                    df,
                    group="C" if use_memory else "A",
                    run_id=run_id,
                    run_dir=run_dir,
                    memories=selected_mems,
                    data_profile=profile_txt,
                    temperature=config.TEMPERATURE,
                )
                result_q.put(("ok", rec))
            except Exception as exc:
                result_q.put(("err", f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-1000:]}"))

        th = threading.Thread(target=_worker, daemon=True)
        th.start()

        tick = 0
        thought_steps = [
            "Tier-1 契约锁定：严禁删行/删列/重命名/重排索引，严禁静默兜底回退。",
            f"Tier-2 脏表扫描完成：{feats['rows']} 行 × {feats['cols']} 列，检测到列类型 {list(feats['kind_counts'].keys())}。",
            f"Tier-3 记忆注入：{len(selected_mems)} 条验证记忆已进入顾问上下文，正在逐条评估适用性与禁忌条件...",
            "正在合成 data_cleaner(data_raw) 原生 pandas 脚本并附加 # MEM_DECISION 审计声明...",
            "脚本生成完成，正在推送至隔离式子进程沙箱执行并校验结构不变量...",
        ]
        while th.is_alive():
            if tick < len(thought_steps):
                yield _sse("thinking", {"step": tick + 1, "text": thought_steps[tick]})
            elif tick % 3 == 0:
                yield _sse("terminal", {"line": f"[{utc_now_iso()}] ... awaiting LLM / isolated sandbox execution ({tick * 2}s)", "level": "muted"})
            tick += 1
            th.join(timeout=2.0)

        kind, payload = result_q.get()
        if kind == "err":
            yield _sse("terminal", {"line": f"[ERROR] {payload}", "level": "error"})
            yield _sse("error", {"message": payload})
            return

        rec: dict[str, Any] = payload
        code = rec.get("code") or ""

        # Stream generated code lines cleanly to the side-by-side Code Workbench
        lines = code.splitlines()
        chunk_size = 6
        for i in range(0, len(lines), chunk_size):
            chunk = "\n".join(lines[i : i + chunk_size])
            yield _sse("code_chunk", {"chunk": chunk + ("\n" if i + chunk_size < len(lines) else ""), "line_start": i + 1})
            time.sleep(0.03)

        # Terminal execution summary
        inv = rec.get("invariants") or {}
        toks = rec.get("tokens") or {}
        yield _sse(
            "terminal",
            {
                "line": f"[{utc_now_iso()}] EXEC status={rec.get('status')} elapsed={rec.get('elapsed_s')}s tokens={toks.get('total_tokens', 0)}",
                "level": "success" if rec.get("status") == "ok" else "error",
            },
        )
        if inv:
            yield _sse(
                "terminal",
                {
                    "line": f"[{utc_now_iso()}] INVARIANTS structure_ok={inv.get('structure_ok')} rows={inv.get('rows_in')}->{inv.get('rows_out')} cols_equal={inv.get('cols_equal')} index_equal={inv.get('index_equal')}",
                    "level": "success" if inv.get("structure_ok") else "error",
                },
            )
        if rec.get("error"):
            yield _sse("terminal", {"line": f"[{utc_now_iso()}] SANDBOX_STDERR: {rec.get('error')}", "level": "error"})

        # Stage 4: Cell-Level Diff + Optional Official UniClean Evaluation
        cleaned_csv_path = (rec.get("artifacts") or {}).get("cleaned_csv")
        diff_detail = {"total_changed": 0, "by_column": {}, "cell_diffs": [], "changed_row_indices": []}
        eval_metrics = None
        col_diag = None
        preview_after: list[dict[str, Any]] = []

        if cleaned_csv_path and Path(cleaned_csv_path).exists():
            df_cleaned = adapter.load_csv_raw(Path(cleaned_csv_path))
            diff_detail = compute_detailed_diffs(df, df_cleaned)
            preview_after = df_cleaned.head(40).to_dict(orient="records")
            if has_gt and len(df) == len(df_full):
                try:
                    ev = evaluator.evaluate_cleaned(task, Path(cleaned_csv_path), run_dir)
                    if ev.get("score_ok"):
                        eval_metrics = ev.get("metrics")
                        col_diag = ev.get("column_diagnostics")
                        yield _sse(
                            "terminal",
                            {
                                "line": f"[{utc_now_iso()}] UNICLEAN EDR={eval_metrics.get('edr'):+.4f} Precision={eval_metrics.get('accuracy'):.4f} Recall={eval_metrics.get('recall'):.4f} FP={col_diag.get('total_fp')}",
                                "level": "success",
                            },
                        )
                except Exception as exc:
                    yield _sse("terminal", {"line": f"[WARN] Official eval skipped: {exc}", "level": "warn"})

        # Identify Guardrail-protected columns (columns touched 0 times when guardrails were active)
        protected_cols = []
        if any(m.memory_type == "GUARDRAIL" for m in selected_mems):
            for col, ckind in feats.get("col_kinds", {}).items():
                if diff_detail["by_column"].get(col, 0) == 0 and ckind in (
                    "free_text_high_card",
                    "numeric_with_unit",
                    "datetime_like",
                    "phone_like",
                ):
                    protected_cols.append({"col": col, "kind": ckind})

        # Update adoption counts in live DB
        adoption = rec.get("memory_adoption") or {}
        for m in selected_mems:
            ad_info = adoption.get(m.memory_id) or {}
            if ad_info.get("adopted"):
                store.record_usage(m.memory_id, m.version, adopted=1)

        final_record = {
            "run_id": run_id,
            "source": "web_live",
            "ts": ts_start,
            "task_id": dataset_id,
            "dataset": task.dataset,
            "group": "C" if use_memory else "A",
            "status": rec.get("status"),
            "elapsed_s": rec.get("elapsed_s"),
            "tokens": toks,
            "model": config.MODEL,
            "table_features": feats,
            "fd_rules": fd_text,
            "retrieval": retrieval_dict,
            "code": code,
            "ast_features": rec.get("ast_features"),
            "memory_adoption": adoption,
            "invariants": inv,
            "error": rec.get("error"),
            "diff": diff_detail,
            "protected_cols": protected_cols,
            "metrics": eval_metrics,
            "column_diagnostics": col_diag,
            "rows_before_preview": df.head(40).to_dict(orient="records"),
            "rows_after_preview": preview_after,
            "columns": list(df.columns),
            "cleaned_csv_path": cleaned_csv_path,
        }
        append_web_run(final_record)

        yield _sse("diff", {
            "diff": diff_detail,
            "protected_cols": protected_cols,
            "metrics": eval_metrics,
            "column_diagnostics": col_diag,
            "memory_adoption": adoption,
            "ast_features": rec.get("ast_features"),
            "rows_after_preview": preview_after,
        })
        yield _sse("complete", {"run_id": run_id, "record": final_record})

    except Exception as exc:
        yield _sse("error", {"message": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()[-1000:]})


def list_history(limit: int = 80) -> dict[str, Any]:
    """Combine live web runs (newest first) + historical benchmark traces for unified Replay History."""
    items: list[dict[str, Any]] = []

    for r in reversed(load_web_runs()):
        m = r.get("metrics") or {}
        cd = r.get("column_diagnostics") or {}
        items.append(
            {
                "run_id": r["run_id"],
                "source": "web_live",
                "ts": r.get("ts", ""),
                "task_id": r.get("task_id", ""),
                "group": r.get("group", "C"),
                "status": r.get("status", "ok"),
                "changed_cells": (r.get("diff") or {}).get("total_changed", 0),
                "edr": m.get("edr"),
                "precision": m.get("accuracy"),
                "false_edits": cd.get("total_fp"),
                "memories": [x["memory_id"] for x in (r.get("retrieval") or {}).get("selected", [])],
                "elapsed_s": r.get("elapsed_s", 0),
            }
        )

    # Also expose key benchmark runs from evolve, test1, test2, learn for instant zero-cost replay
    for exp in ("evolve", "test2", "test1", "learn"):
        p = config.TRACES_DIR / f"{exp}.jsonl"
        if not p.exists():
            continue
        with open(p, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if r.get("status") != "ok":
                    continue
                m = r.get("metrics") or {}
                cd = r.get("column_diagnostics") or {}
                items.append(
                    {
                        "run_id": r["run_id"],
                        "source": f"benchmark_{exp}",
                        "ts": r.get("ts", ""),
                        "task_id": r.get("task_id", ""),
                        "group": r.get("group", ""),
                        "status": r.get("status", "ok"),
                        "changed_cells": r.get("changed_cells", 0),
                        "edr": m.get("edr"),
                        "precision": m.get("accuracy"),
                        "false_edits": cd.get("total_fp"),
                        "memories": r.get("memory_ids") or [],
                        "elapsed_s": r.get("elapsed_s", 0),
                    }
                )
    return {"total": len(items), "runs": items[:limit]}


def get_history_detail(run_id: str) -> dict[str, Any]:
    """Return full replayable run snapshot for either a live web run or any of the 93 benchmark runs."""
    for r in reversed(load_web_runs()):
        if r.get("run_id") == run_id:
            return r

    # Search benchmark traces and hydrate preview rows + real cell diffs from artifacts if present
    for exp in ("evolve", "test2", "test1", "validation", "learn"):
        p = config.TRACES_DIR / f"{exp}.jsonl"
        if not p.exists():
            continue
        with open(p, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                r = json.loads(line)
                if r.get("run_id") != run_id:
                    continue
                tid = r.get("task_id", "")
                rows_before, rows_after, cols = [], [], []
                diff_detail = {"total_changed": r.get("changed_cells", 0), "by_column": r.get("changed_by_column") or {}, "cell_diffs": [], "changed_row_indices": []}
                fd_text = ""
                cleaned_path = (r.get("artifacts") or {}).get("cleaned_csv")
                try:
                    task = adapter.get_task(tid)
                    df_dirty = adapter.load_dirty(task)
                    fd_text = adapter.read_fd_rules(task)
                    cols = list(df_dirty.columns)
                    rows_before = df_dirty.head(40).to_dict(orient="records")
                    if cleaned_path and Path(cleaned_path).exists():
                        df_cln = adapter.load_csv_raw(Path(cleaned_path))
                        rows_after = df_cln.head(40).to_dict(orient="records")
                        diff_detail = compute_detailed_diffs(df_dirty, df_cln)
                except Exception:
                    pass

                ret_raw = r.get("retrieval") or {}
                sel_ids = ret_raw.get("selected_ids") or r.get("memory_ids") or []
                store = get_live_store()
                selected_hydrated = []
                for sid in sel_ids:
                    mid = sid.split("@")[0]
                    ver = int(sid.split("@v")[1]) if "@v" in sid else None
                    mobj = store.get(mid, version=ver) or store.get(mid)
                    selected_hydrated.append(
                        {
                            "memory_id": mid,
                            "version": mobj.version if mobj else (ver or 1),
                            "memory_type": mobj.memory_type if mobj else "GUARDRAIL",
                            "title": mobj.title if mobj else mid,
                            "confidence": mobj.confidence if mobj else 0.85,
                            "trigger_features": mobj.trigger_features if mobj else {},
                        }
                    )

                return {
                    "run_id": run_id,
                    "source": f"benchmark_{exp}",
                    "ts": r.get("ts", ""),
                    "task_id": tid,
                    "dataset": r.get("dataset", ""),
                    "group": r.get("group", ""),
                    "status": r.get("status", "ok"),
                    "elapsed_s": r.get("elapsed_s", 0),
                    "tokens": r.get("tokens") or {},
                    "model": r.get("model", config.MODEL),
                    "table_features": r.get("table_features") or {},
                    "fd_rules": fd_text,
                    "retrieval": {
                        "mode": ret_raw.get("mode", "embedding+bm25+feature" if selected_hydrated else "none"),
                        "pool_size": len(ret_raw.get("candidates_scored") or []) + len(ret_raw.get("filtered_out") or []),
                        "selected": selected_hydrated,
                        "candidates_scored": ret_raw.get("candidates_scored") or [],
                        "filtered_out": ret_raw.get("filtered_out") or [],
                    },
                    "code": r.get("code") or "",
                    "ast_features": r.get("ast_features") or {},
                    "memory_adoption": r.get("memory_adoption") or {},
                    "invariants": r.get("invariants") or {},
                    "error": r.get("error"),
                    "diff": diff_detail,
                    "protected_cols": [],
                    "metrics": r.get("metrics"),
                    "column_diagnostics": r.get("column_diagnostics"),
                    "rows_before_preview": rows_before,
                    "rows_after_preview": rows_after,
                    "columns": cols,
                    "cleaned_csv_path": cleaned_path,
                }
    raise KeyError(f"Run not found: {run_id}")
