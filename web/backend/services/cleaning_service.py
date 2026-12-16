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
from web.backend.security_guard import check_and_consume_llm_quota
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


def _build_live_stream_callback(event_q: queue.Queue[tuple[str, Any]], model_name: str | None = None):
    """LangChain/LangGraph callback forwarding real reasoning tokens, per-pass code tokens & node phases via SSE."""
    from langchain_core.callbacks import BaseCallbackHandler
    eff_model = (model_name or config.MODEL).strip()

    class _LiveStreamCallback(BaseCallbackHandler):
        def __init__(self) -> None:
            self.llm_start_t = 0.0
            self.first_token_t = 0.0
            self.token_count = 0
            self.reason_tokens = 0
            self.code_tokens = 0
            self.in_think_tag = False
            self._r_buf: list[str] = []
            self._c_buf: list[str] = []
            self._last_flush = time.time()
            self._seen_nodes: set[str] = set()
            self._llm_calls = 0
            self.reasoning_chunks: list[str] = []
            self.pass_code_chunks: dict[int, list[str]] = {}

        def get_reasoning_text(self) -> str:
            return "".join(self.reasoning_chunks)

        def get_code_passes(self) -> list[dict[str, Any]]:
            return [{"pass": p, "code": "".join(ch).strip()} for p, ch in sorted(self.pass_code_chunks.items())]

        def _flush(self, force: bool = False) -> None:
            now = time.time()
            if not force and (now - self._last_flush) < 0.04 and len(self._r_buf) < 8 and len(self._c_buf) < 8:
                return
            if self._r_buf:
                txt = "".join(self._r_buf)
                self.reasoning_chunks.append(txt)
                event_q.put(("reasoning_chunk", {"chunk": txt, "pass": max(1, self._llm_calls)}))
                self._r_buf.clear()
            if self._c_buf:
                txt = "".join(self._c_buf)
                pno = max(1, self._llm_calls)
                self.pass_code_chunks.setdefault(pno, []).append(txt)
                event_q.put(("code_chunk", {"chunk": txt, "pass": pno}))
                self._c_buf.clear()
            self._last_flush = now

        def on_chain_start(self, serialized: dict[str, Any], inputs: dict[str, Any], **kwargs: Any) -> None:
            meta = kwargs.get("metadata") or {}
            node = meta.get("langgraph_node") or ""
            if not node or (node in self._seen_nodes and node != "fix_data_cleaner_code"):
                return
            self._seen_nodes.add(node)
            labels = {
                "recommend_cleaning_steps": "正在分析表结构并规划清洗步骤",
                "create_data_cleaner_code": "正在调用 LLM 合成隔离沙箱清洗脚本",
                "execute_data_cleaner_code": "正在隔离式子进程沙箱中执行生成脚本",
                "fix_data_cleaner_code": "沙箱校验发现异常，正在调用 LLM 自动修复脚本",
                "explain_data_cleaner_code": "正在生成清洗结果说明",
            }
            desc = labels.get(node, f"执行节点 {node}")
            event_q.put(("status", {"stage": node, "message": desc}))
            event_q.put(("terminal", {"line": f"[{utc_now_iso()}] GRAPH ▶ {node}: {desc}", "level": "info"}))
            if node == "execute_data_cleaner_code":
                event_q.put(("thinking", {"step": 99, "text": "脚本生成完毕，已送入隔离式子进程沙箱执行并核验结构不变量..."}))

        def on_llm_start(self, serialized: dict[str, Any], prompts: list[str], **kwargs: Any) -> None:
            self._flush(force=True)
            self._llm_calls += 1
            self.pass_code_chunks.setdefault(self._llm_calls, [])
            event_q.put(("code_pass", {"pass": self._llm_calls}))
            if self._llm_calls > 1:
                event_q.put(("reasoning_chunk", {"chunk": f"\n\n---\n### 第 {self._llm_calls} 次推演（沙箱异常自动修复）\n\n", "pass": self._llm_calls}))
            self.llm_start_t = time.time()
            self.first_token_t = 0.0
            self.token_count = 0
            self.reason_tokens = 0
            self.code_tokens = 0
            self.in_think_tag = False
            event_q.put((
                "terminal",
                {
                    "line": f"[{utc_now_iso()}] STREAM_REQ pass=#{self._llm_calls} → {config.BASE_URL} (model={eff_model})",
                    "level": "info",
                },
            ))

        def on_llm_new_token(self, token: str | list[Any], *, chunk: Any = None, **kwargs: Any) -> None:
            # 1. Extract dedicated reasoning_content (NVIDIA NIM / DeepSeek / OpenRouter / FreeLLMAPI)
            r_text = ""
            if chunk is not None:
                msg = getattr(chunk, "message", None)
                if msg is not None:
                    add_kw = getattr(msg, "additional_kwargs", None) or {}
                    r_text = str(add_kw.get("reasoning_content") or add_kw.get("reasoning") or "")

            c_text = ""
            if isinstance(token, str):
                c_text = token
            elif isinstance(token, list):
                for part in token:
                    if isinstance(part, dict):
                        if part.get("type") in ("reasoning", "thinking"):
                            r_text += str(part.get("thinking") or part.get("text") or "")
                        else:
                            c_text += str(part.get("text") or "")
                    elif isinstance(part, str):
                        c_text += part

            # 2. Split inline <think>...</think> tags if embedded directly in content tokens
            if c_text:
                if "<think>" in c_text:
                    before, rest = c_text.split("<think>", 1)
                    c_text = before
                    self.in_think_tag = True
                    r_text += rest
                if "</think>" in c_text and self.in_think_tag:
                    think_part, after = c_text.split("</think>", 1)
                    r_text += think_part
                    c_text = after
                    self.in_think_tag = False
                elif "</think>" in r_text:
                    think_part, after = r_text.split("</think>", 1)
                    r_text = think_part
                    c_text = after + c_text
                    self.in_think_tag = False
                elif self.in_think_tag:
                    r_text += c_text
                    c_text = ""

            if not r_text and not c_text:
                return

            now = time.time()
            if self.first_token_t == 0.0:
                self.first_token_t = now
                ttft = now - (self.llm_start_t or now)
                event_q.put((
                    "terminal",
                    {
                        "line": f"[{utc_now_iso()}] STREAM_FIRST_TOKEN TTFT={ttft:.2f}s — 实时输出开始",
                        "level": "success",
                    },
                ))

            self.token_count += 1
            if r_text:
                self.reason_tokens += 1
                self._r_buf.append(r_text)
            if c_text:
                self.code_tokens += 1
                self._c_buf.append(c_text)

            self._flush(force=("\n" in r_text or "\n" in c_text))

            if self.token_count % 80 == 0:
                dt = max(0.1, now - self.first_token_t)
                tps = self.token_count / dt
                event_q.put((
                    "terminal",
                    {
                        "line": f"[{utc_now_iso()}] STREAM +{self.token_count} chunks (think={self.reason_tokens}, code={self.code_tokens}, {tps:.1f} tok/s)",
                        "level": "muted",
                    },
                ))

        def on_llm_end(self, response: Any, **kwargs: Any) -> None:
            self._flush(force=True)
            dt = max(0.01, time.time() - (self.llm_start_t or time.time()))
            event_q.put((
                "terminal",
                {
                    "line": f"[{utc_now_iso()}] STREAM_DONE total_chunks={self.token_count} (think={self.reason_tokens}, code={self.code_tokens}) elapsed={dt:.2f}s",
                    "level": "success" if self.code_tokens > 0 else "warn",
                },
            ))
            if self.reason_tokens > 0 and self.code_tokens == 0:
                event_q.put((
                    "terminal",
                    {
                        "line": f"[{utc_now_iso()}] WARN 模型本次仅输出了思维链 ({self.reason_tokens} chunks) 未生成正文代码；建议重跑或切换至编程直出模型 (如 deepseek-v3.2 / qwen3-coder)。",
                        "level": "warn",
                    },
                ))

        def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
            self._flush(force=True)
            event_q.put((
                "terminal",
                {"line": f"[{utc_now_iso()}] LLM_ERROR {type(error).__name__}: {error}", "level": "error"},
            ))

    return _LiveStreamCallback()


def _iter_live_clean_events(
    *,
    dataset_id: str,
    use_memory: bool = True,
    max_rows: int | None = None,
    stop_event: threading.Event | None = None,
    model_name: str | None = None,
) -> Generator[tuple[str, dict[str, Any]], None, None]:
    """Core event generator executing real profiling, 3-stage retrieval, LLM cleaning, sandbox & diff."""
    ensure_workspace()
    eff_model = (model_name or config.MODEL).strip()
    run_id = f"web_{dataset_id}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    run_dir = WEB_RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    ts_start = utc_now_iso()

    def _ev(name: str, data: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        return (name, data)

    try:
        task, df_full, has_gt = resolve_dataset(dataset_id)
        df = df_full.copy()
        if max_rows and len(df) > max_rows:
            df = df.head(max_rows).copy()

        # Stage 1: Read-Only Profiler
        yield _ev("status", {"stage": "profile", "message": "正在执行只读表特征画像（零真值访问）..."})
        t_prof = time.time()
        feats = adapter.extract_table_features(df, task)
        profile_txt = adapter.profile_for_prompt(df, task)
        fd_text = adapter.read_fd_rules(task)
        yield _ev(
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
            yield _ev("status", {"stage": "retrieval", "message": f"正在对 {len(all_active)} 条活跃记忆执行三阶段混合检索漏斗..."})
            retriever = MemoryRetriever(store, use_embeddings=config.USE_EMBEDDINGS)
            ret = retriever.retrieve(feats, run_id=run_id, log_to_store=True)
            selected_mems = ret.selected
            active_map = {(m.memory_id, m.version): m for m in all_active}
            hydrated_filtered = []
            for f_item in ret.filtered_out:
                mobj = active_map.get((f_item.get("memory_id"), f_item.get("version")))
                hydrated_filtered.append({
                    **f_item,
                    "title": mobj.title if mobj else f_item.get("memory_id"),
                    "type": mobj.memory_type if mobj else "MEMORY",
                })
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
                "filtered_out": hydrated_filtered,
            }
        yield _ev("retrieval", retrieval_dict)

        # Stage 3: Real LLM Code Generation + Subprocess Sandbox Execution
        yield _ev(
            "terminal",
            {
                "line": f"[{utc_now_iso()}] INIT sandbox=subprocess(timeout={config.SANDBOX_TIMEOUT}s, mem={config.SANDBOX_MEMORY_MB}MB)",
                "level": "info",
            },
        )
        yield _ev(
            "terminal",
            {
                "line": f"[{utc_now_iso()}] POLICY blocked_modules=[os,sys,subprocess,socket,urllib,requests] stdout=StringIO",
                "level": "info",
            },
        )
        yield _ev(
            "terminal",
            {
                "line": f"[{utc_now_iso()}] LLM model={eff_model} temp={config.TEMPERATURE} injected_memories={[f'{m.memory_id}@v{m.version}' for m in selected_mems]}",
                "level": "info",
            },
        )
        yield _ev("status", {"stage": "codegen", "message": "Cleaning Agent 正在流式推理并合成安全 pandas 清洗脚本..."})

        event_q: queue.Queue[tuple[str, Any]] = queue.Queue()
        stream_cb = _build_live_stream_callback(event_q, model_name=eff_model)

        yield _ev("thinking", {"step": 1, "text": f"Tier-1 契约锁定 + Tier-2 画像完成：{feats['rows']} 行 × {feats['cols']} 列，列类型 {list(feats['kind_counts'].keys())}。"})
        yield _ev("thinking", {"step": 2, "text": f"Tier-3 记忆注入：{len(selected_mems)} 条验证记忆已进入上下文，正在实时流式请求 {eff_model}..."})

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
                    streaming=True,
                    extra_callbacks=[stream_cb],
                    model_name=eff_model,
                )
                event_q.put(("__done__", ("ok", rec)))
            except Exception as exc:
                event_q.put(("__done__", ("err", f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-1000:]}")))

        th = threading.Thread(target=_worker, daemon=True)
        th.start()

        t_stream_start = time.time()
        saved_to_history = False

        def _persist_partial_or_final(status_val: str, err_msg: str | None = None) -> dict[str, Any]:
            nonlocal saved_to_history
            stream_cb._flush(force=True)
            passes = stream_cb.get_code_passes()
            fallback_code = passes[-1]["code"] if passes else ""
            rec_obj = {
                "run_id": run_id,
                "source": "web_live",
                "ts": ts_start,
                "task_id": dataset_id,
                "dataset": task.dataset,
                "group": "C" if use_memory else "A",
                "status": status_val,
                "elapsed_s": round(time.time() - t_stream_start, 2),
                "tokens": {},
                "model": eff_model,
                "table_features": feats,
                "fd_rules": fd_text,
                "retrieval": retrieval_dict,
                "reasoning_text": stream_cb.get_reasoning_text(),
                "code_passes": passes,
                "code": fallback_code,
                "ast_features": {},
                "memory_adoption": {},
                "invariants": {},
                "error": err_msg,
                "diff": {"total_changed": 0, "by_column": {}, "cell_diffs": [], "changed_row_indices": []},
                "protected_cols": [],
                "metrics": None,
                "column_diagnostics": None,
                "rows_before_preview": df.head(40).to_dict(orient="records"),
                "rows_after_preview": [],
                "columns": list(df.columns),
                "cleaned_csv_path": None,
            }
            if not saved_to_history:
                saved_to_history = True
                append_web_run(rec_obj)
            return rec_obj

        kind, payload = "err", "Worker terminated unexpectedly"
        idle_s = 0
        while True:
            if stop_event is not None and stop_event.is_set():
                stopped_rec = _persist_partial_or_final("stopped", "用户手动停止运行")
                yield _ev("terminal", {"line": f"[{utc_now_iso()}] [STOPPED] 用户手动停止运行，已保存至重放历史 ({run_id})", "level": "warn"})
                yield _ev("stopped", {"run_id": run_id, "record": stopped_rec})
                return
            try:
                ev_name, ev_data = event_q.get(timeout=0.5)
                idle_s = 0
                if ev_name == "__done__":
                    kind, payload = ev_data
                    break
                yield _ev(ev_name, ev_data)
            except queue.Empty:
                if not th.is_alive():
                    while not event_q.empty():
                        ev_name, ev_data = event_q.get_nowait()
                        if ev_name == "__done__":
                            kind, payload = ev_data
                        else:
                            yield _ev(ev_name, ev_data)
                    break
                idle_s += 0.5
                if int(idle_s * 2) % 20 == 0 and idle_s >= 10:
                    yield _ev(
                        "terminal",
                        {
                            "line": f"[{utc_now_iso()}] ... waiting for upstream response / sandbox ({int(idle_s)}s quiet)",
                            "level": "muted",
                        },
                    )

        th.join(timeout=2.0)
        if stop_event is not None and stop_event.is_set():
            stopped_rec = _persist_partial_or_final("stopped", "用户手动停止运行")
            yield _ev("stopped", {"run_id": run_id, "record": stopped_rec})
            return
        if kind == "err":
            _persist_partial_or_final("error", str(payload))
            yield _ev("terminal", {"line": f"[ERROR] {payload}", "level": "error"})
            yield _ev("error", {"message": payload})
            return

        rec: dict[str, Any] = payload
        code = rec.get("code") or ""
        passes = stream_cb.get_code_passes()
        if code:
            if passes:
                passes[-1]["code"] = code
            else:
                passes = [{"pass": 1, "code": code}]
            yield _ev("code_replace", {"code": code, "pass": passes[-1]["pass"]})

        inv = rec.get("invariants") or {}
        toks = rec.get("tokens") or {}
        yield _ev(
            "terminal",
            {
                "line": f"[{utc_now_iso()}] EXEC status={rec.get('status')} elapsed={rec.get('elapsed_s')}s tokens={toks.get('total_tokens', 0)}",
                "level": "success" if rec.get("status") == "ok" else "error",
            },
        )
        if inv:
            yield _ev(
                "terminal",
                {
                    "line": f"[{utc_now_iso()}] INVARIANTS structure_ok={inv.get('structure_ok')} rows={inv.get('rows_in')}->{inv.get('rows_out')} cols_equal={inv.get('cols_equal')} index_equal={inv.get('index_equal')}",
                    "level": "success" if inv.get("structure_ok") else "error",
                },
            )
        if rec.get("error"):
            yield _ev("terminal", {"line": f"[{utc_now_iso()}] SANDBOX_STDERR: {rec.get('error')}", "level": "error"})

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
                        yield _ev(
                            "terminal",
                            {
                                "line": f"[{utc_now_iso()}] UNICLEAN EDR={eval_metrics.get('edr'):+.4f} Precision={eval_metrics.get('accuracy'):.4f} Recall={eval_metrics.get('recall'):.4f} FP={col_diag.get('total_fp')}",
                                "level": "success",
                            },
                        )
                except Exception as exc:
                    yield _ev("terminal", {"line": f"[WARN] Official eval skipped: {exc}", "level": "warn"})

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
            "model": eff_model,
            "table_features": feats,
            "fd_rules": fd_text,
            "retrieval": retrieval_dict,
            "reasoning_text": stream_cb.get_reasoning_text(),
            "code_passes": passes,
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
        saved_to_history = True

        yield _ev("diff", {
            "diff": diff_detail,
            "protected_cols": protected_cols,
            "metrics": eval_metrics,
            "column_diagnostics": col_diag,
            "memory_adoption": adoption,
            "ast_features": rec.get("ast_features"),
            "rows_after_preview": preview_after,
        })
        yield _ev("complete", {"run_id": run_id, "record": final_record})

    except Exception as exc:
        yield _ev("error", {"message": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()[-1000:]})


class _LiveCleanJob:
    """Detached background cleaning job: survives tab switches, history browsing & reconnects."""

    def __init__(self, job_id: str, dataset_id: str, use_memory: bool, max_rows: int | None, model_name: str | None = None) -> None:
        self.job_id = job_id
        self.dataset_id = dataset_id
        self.use_memory = use_memory
        self.max_rows = max_rows
        self.model = (model_name or config.MODEL).strip()
        self.started_at = utc_now_iso()
        self.t0 = time.time()
        self.status = "running"
        self.finished = False
        self.stop_event = threading.Event()
        self.cond = threading.Condition()
        self.events: list[tuple[str, dict[str, Any]]] = []

    def emit(self, name: str, data: dict[str, Any]) -> None:
        with self.cond:
            self.events.append((name, data))
            if name == "complete":
                self.status = str((data.get("record") or {}).get("status") or "ok")
                self.finished = True
            elif name == "stopped":
                self.status = "stopped"
                self.finished = True
            elif name == "error":
                self.status = "error"
                self.finished = True
            self.cond.notify_all()

    def summary(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "dataset_id": self.dataset_id,
            "use_memory": self.use_memory,
            "model": self.model,
            "status": self.status,
            "finished": self.finished,
            "started_at": self.started_at,
            "elapsed_s": round(time.time() - self.t0, 1),
            "event_count": len(self.events),
        }


_JOBS_LOCK = threading.Lock()
_JOBS: dict[str, _LiveCleanJob] = {}


def active_clean_job_count() -> int:
    with _JOBS_LOCK:
        return sum(1 for j in _JOBS.values() if not j.finished)


def start_clean_job(
    *,
    dataset_id: str,
    use_memory: bool = True,
    max_rows: int | None = None,
    model_name: str | None = None,
) -> dict[str, Any]:
    with _JOBS_LOCK:
        active_cnt = sum(1 for j in _JOBS.values() if not j.finished)
    check_and_consume_llm_quota(active_clean_jobs=active_cnt)

    job_id = f"job_{dataset_id}_{uuid.uuid4().hex[:8]}"
    job = _LiveCleanJob(job_id, dataset_id, use_memory, max_rows, model_name=model_name)
    with _JOBS_LOCK:
        # Keep only the 20 most recent finished jobs to bound memory
        if len(_JOBS) > 20:
            done_ids = [jid for jid, j in _JOBS.items() if j.finished]
            for jid in done_ids[:-15]:
                _JOBS.pop(jid, None)
        _JOBS[job_id] = job

    def _runner() -> None:
        try:
            for ev_name, ev_data in _iter_live_clean_events(
                dataset_id=dataset_id,
                use_memory=use_memory,
                max_rows=max_rows,
                stop_event=job.stop_event,
                model_name=job.model,
            ):
                job.emit(ev_name, ev_data)
        except Exception as exc:
            job.emit("error", {"message": f"{type(exc).__name__}: {exc}"})
        finally:
            with job.cond:
                if not job.finished:
                    job.finished = True
                    if job.stop_event.is_set():
                        job.status = "stopped"
                    elif job.status == "running":
                        job.status = "error"
                job.cond.notify_all()

    threading.Thread(target=_runner, daemon=True).start()
    return job.summary()


def stop_clean_job(job_id: str) -> dict[str, Any]:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    if not job:
        raise KeyError(f"Job not found: {job_id}")
    job.stop_event.set()
    return job.summary()


def list_clean_jobs() -> dict[str, Any]:
    with _JOBS_LOCK:
        items = [j.summary() for j in reversed(list(_JOBS.values()))]
    return {"jobs": items}


def subscribe_clean_job(job_id: str, cursor: int = 0) -> Generator[str, None, None]:
    """Stream events for a detached background job from `cursor`; disconnecting never stops the job."""
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    if not job:
        yield _sse("error", {"message": f"后台任务 {job_id} 不存在或已过期"})
        return

    idx = max(0, cursor)
    yield _sse("job_attached", {"job_id": job.job_id, "dataset_id": job.dataset_id, "status": job.status})
    while True:
        batch: list[tuple[str, dict[str, Any]]] = []
        done_now = False
        with job.cond:
            if idx < len(job.events):
                batch = job.events[idx:]
                idx = len(job.events)
            elif job.finished:
                done_now = True
            else:
                job.cond.wait(timeout=1.0)
                if idx < len(job.events):
                    batch = job.events[idx:]
                    idx = len(job.events)
                elif job.finished:
                    done_now = True

        for ev_name, ev_data in batch:
            yield _sse(ev_name, ev_data)
        if done_now or (batch and batch[-1][0] in ("complete", "stopped", "error")):
            break


def stream_live_clean(
    *,
    dataset_id: str,
    use_memory: bool = True,
    max_rows: int | None = None,
    job_id: str | None = None,
    cursor: int = 0,
    model_name: str | None = None,
) -> Generator[str, None, None]:
    """Attach to an existing background job_id or start a new detached job and stream its SSE events."""
    if not job_id:
        info = start_clean_job(dataset_id=dataset_id, use_memory=use_memory, max_rows=max_rows, model_name=model_name)
        job_id = info["job_id"]
    yield from subscribe_clean_job(job_id, cursor=cursor)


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
                "model": r.get("model", config.MODEL),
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
