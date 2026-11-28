"""Independent Offline Memory Agent:
1. Contrastive Pair Mining (Best vs. Worst run per task, ZERO human domain hints).
2. Multi-Aspect Induction with deduplication against existing active memories.
3. CEGAR (Counterexample-Guided Abstraction Refinement) from Validation-Set diagnostics.
4. Counterexample-driven post-deployment Evolution proposals.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import Any

from project import config
from project.agents import prompts
from project.memory.schemas import Memory, ValidationResult


def _extract_json_array(text: str) -> list[dict[str, Any]]:
    raw = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(\[.*\])\s*```", raw, re.S)
    if m:
        raw = m.group(1)
    else:
        s = raw.find("[")
        e = raw.rfind("]")
        if s != -1 and e != -1 and e > s:
            raw = raw[s : e + 1]
    parsed = json.loads(raw)
    if not isinstance(parsed, list):
        raise ValueError("Expected JSON list from MemoryAgent")
    return [x for x in parsed if isinstance(x, dict)]


def _extract_json_object(text: str) -> dict[str, Any]:
    raw = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", raw, re.S)
    if m:
        raw = m.group(1)
    else:
        s = raw.find("{")
        e = raw.rfind("}")
        if s != -1 and e != -1 and e > s:
            raw = raw[s : e + 1]
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object from MemoryAgent")
    return parsed


def _col_diag_lines(rec: dict[str, Any], limit: int = 6) -> list[str]:
    diag = rec.get("column_diagnostics") or {}
    cols_diag = diag.get("columns") or {}
    col_kinds = (rec.get("table_features") or {}).get("col_kinds") or {}
    lines = []
    for col, st in sorted(
        cols_diag.items(),
        key=lambda kv: (kv[1].get("incorrectly_repaired", 0) + kv[1].get("correctly_repaired", 0)),
        reverse=True,
    )[:limit]:
        kind = col_kinds.get(col, "unknown")
        # Deliberately omit raw column name in contrastive summary to encourage domain-independent abstraction!
        lines.append(
            f"      - col_kind={kind}: TP={st.get('correctly_repaired',0)} "
            f"FP(false_edit)={st.get('incorrectly_repaired',0)} unrepaired={st.get('unrepaired',0)}"
        )
    return lines


def build_contrastive_pairs(traces: list[dict[str, Any]]) -> str:
    """Automatically pair Best vs. Worst scored runs on each learning task (ExpeL-style Contrastive Mining)."""
    valid = [t for t in traces if t.get("status") == "ok" and t.get("score_ok") and t.get("metrics")]
    by_task: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in valid:
        by_task[t["task_id"]].append(t)

    blocks: list[str] = []
    for tid in sorted(by_task.keys()):
        runs = sorted(by_task[tid], key=lambda r: (r["metrics"].get("edr") if r["metrics"].get("edr") is not None else -999.0))
        worst = runs[0]
        best = runs[-1]
        tf = best.get("table_features") or {}
        b_ops = (best.get("ast_features") or {}).get("ops") or {}
        w_ops = (worst.get("ast_features") or {}).get("ops") or {}
        op_diffs = [
            f"{k}: best={b_ops.get(k)} vs worst={w_ops.get(k)}"
            for k in sorted(set(b_ops.keys()) | set(w_ops.keys()))
            if b_ops.get(k) != w_ops.get(k)
        ]

        bm, wm = best["metrics"], worst["metrics"]
        bd, wd = best.get("column_diagnostics") or {}, worst.get("column_diagnostics") or {}

        block = [
            f"### Task: {tid} | has_fd={tf.get('has_fd')} | kinds={tf.get('kind_counts')} | total_runs={len(runs)}",
            f"AST Operator Differences (Best vs Worst): {op_diffs or ['same boolean ops']}",
            f"  [BEST RUN] {best['run_id']}: EDR={bm.get('edr')} Prec={bm.get('accuracy')} Rec={bm.get('recall')} TP={bd.get('total_tp')} FP={bd.get('total_fp')} changed={best.get('changed_cells')}",
            "    Column-kind outcomes (Best):",
            *(_col_diag_lines(best) or ["      (none)"]),
            f"    Code (Best):\n```python\n{(best.get('code') or '')[:2200]}\n```",
        ]
        if worst["run_id"] != best["run_id"]:
            block += [
                f"  [WORST RUN] {worst['run_id']}: EDR={wm.get('edr')} Prec={wm.get('accuracy')} Rec={wm.get('recall')} TP={wd.get('total_tp')} FP={wd.get('total_fp')} changed={worst.get('changed_cells')}",
                "    Column-kind outcomes (Worst):",
                *(_col_diag_lines(worst) or ["      (none)"]),
                f"    Code (Worst):\n```python\n{(worst.get('code') or '')[:2200]}\n```",
            ]
        blocks.append("\n".join(block))
    return "\n\n========================================\n\n".join(blocks)


def _format_trace_for_evolution(rec: dict[str, Any]) -> str:
    m = rec.get("metrics") or {}
    diag = rec.get("column_diagnostics") or {}
    cols_diag = diag.get("columns") or {}
    col_kinds = (rec.get("table_features") or {}).get("col_kinds") or {}
    col_lines = []
    for col, st in sorted(
        cols_diag.items(),
        key=lambda kv: (kv[1].get("incorrectly_repaired", 0), kv[1].get("unrepaired", 0)),
        reverse=True,
    )[:8]:
        kind = col_kinds.get(col, "unknown")
        col_lines.append(
            f"    - col_kind={kind}: TP={st.get('correctly_repaired',0)} "
            f"FP(false_edit)={st.get('incorrectly_repaired',0)} unrepaired={st.get('unrepaired',0)}"
        )

    return "\n".join([
        f"RUN_ID: {rec.get('run_id')} | task={rec.get('task_id')} | group={rec.get('group')} | status={rec.get('status')}",
        f"  table_features: has_fd={(rec.get('table_features') or {}).get('has_fd')} kinds={(rec.get('table_features') or {}).get('kind_counts')}",
        f"  metrics: EDR={m.get('edr')} Precision={m.get('accuracy')} Recall={m.get('recall')} F1={m.get('f1_score')}",
        f"  totals: changed_cells={rec.get('changed_cells')} TP={diag.get('total_tp')} FP(false_edits)={diag.get('total_fp')} should_repair={diag.get('total_should_repair')}",
        f"  injected_memories: {rec.get('memory_ids')} adoption={rec.get('memory_adoption')}",
        "  column_kind_diagnostics (top 8 by false_edits/unrepaired):",
        "\n".join(col_lines) if col_lines else "    (none)",
        f"  code_excerpt:\n```python\n{(rec.get('code') or '')[:1500]}\n```",
    ])


class MemoryAgent:
    """Zero-domain-hint offline Memory Agent supporting Contrastive Induction, CEGAR Refinement & Evolution."""

    def __init__(self) -> None:
        self.llm = config.make_llm(max_tokens=config.MEMORY_MAX_TOKENS, reasoning_effort="low", temperature=0.0)

    def _invoke_json_array(self, system_prompt: str, user_msg: str, retries: int = 2) -> list[dict[str, Any]]:
        last_err: Exception | None = None
        for attempt in range(retries + 1):
            extra = "" if attempt == 0 else "\n\nIMPORTANT: Your previous response had invalid/truncated JSON. Return a strictly valid, compact JSON array only."
            resp = self.llm.invoke([
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_msg + extra},
            ])
            text = resp.content if isinstance(resp.content, str) else str(resp.content)
            try:
                return _extract_json_array(text)
            except Exception as exc:
                last_err = exc
        raise last_err  # type: ignore

    def _invoke_json_object(self, system_prompt: str, user_msg: str, retries: int = 2) -> dict[str, Any]:
        last_err: Exception | None = None
        for attempt in range(retries + 1):
            extra = "" if attempt == 0 else "\n\nIMPORTANT: Your previous response had invalid/truncated JSON. Return a strictly valid, compact JSON object only."
            resp = self.llm.invoke([
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_msg + extra},
            ])
            text = resp.content if isinstance(resp.content, str) else str(resp.content)
            try:
                return _extract_json_object(text)
            except Exception as exc:
                last_err = exc
        raise last_err  # type: ignore

    def extract_by_aspect(
        self,
        traces: list[dict[str, Any]],
        *,
        aspect_name: str,
        aspect_desc: str,
        existing_memories: list[Memory] | None = None,
    ) -> list[Memory]:
        valid_traces = [t for t in traces if t.get("status") == "ok" and t.get("score_ok")]
        if not valid_traces:
            return []
        contrastive = build_contrastive_pairs(valid_traces)
        existing_str = (
            "\n".join(f"- [{m.memory_type}] {m.title}: {m.condition[:100]}" for m in (existing_memories or []))
            or "(none — memory store is currently empty)"
        )
        user_msg = prompts.MEMORY_EXTRACT_USER_TMPL.format(
            aspect_name=aspect_name,
            aspect_desc=aspect_desc,
            existing_memories=existing_str,
            contrastive_summary=contrastive,
        )
        items = self._invoke_json_array(prompts.MEMORY_EXTRACT_SYSTEM, user_msg)

        valid_run_ids = {t["run_id"] for t in valid_traces}
        candidates: list[Memory] = []
        for item in items[:3]:
            src_ids = [r for r in (item.get("source_run_ids") or []) if r in valid_run_ids]
            if not src_ids:
                src_ids = [valid_traces[0]["run_id"]]
            mtype = str(item.get("memory_type") or "GUARDRAIL").upper().strip()
            if mtype not in ("GUARDRAIL", "SKILL"):
                mtype = "GUARDRAIL"
            candidates.append(
                Memory(
                    memory_type=mtype,
                    status="CANDIDATE",
                    title=str(item.get("title") or "").strip()[:80],
                    trigger_features=item.get("trigger_features") if isinstance(item.get("trigger_features"), dict) else {},
                    condition=str(item.get("condition") or "").strip(),
                    contraindications=str(item.get("contraindications") or "").strip(),
                    recommended_action=str(item.get("recommended_action") or "").strip(),
                    code_template=str(item.get("code_template") or "").strip(),
                    max_change_ratio_hint=float(item.get("max_change_ratio_hint") or 0.15),
                    evidence=str(item.get("evidence") or "").strip(),
                    source_run_ids=src_ids,
                    confidence=0.5,
                )
            )
        return candidates

    def refine_from_validation(
        self,
        mem: Memory,
        vres: ValidationResult,
    ) -> tuple[str, str, Memory | None]:
        """CEGAR Autonomous Refinement: diagnose validation failure & either REFINE or ABANDON."""
        cand_json = json.dumps(
            {
                "memory_id": mem.memory_id,
                "version": mem.version,
                "memory_type": mem.memory_type,
                "title": mem.title,
                "trigger_features": mem.trigger_features,
                "condition": mem.condition,
                "contraindications": mem.contraindications,
                "recommended_action": mem.recommended_action,
                "code_template": mem.code_template,
                "max_change_ratio_hint": mem.max_change_ratio_hint,
                "evidence": mem.evidence,
            },
            ensure_ascii=False,
            indent=2,
        )
        diag_json = json.dumps(vres.pair_diagnostics, ensure_ascii=False, indent=2) if vres.pair_diagnostics else "(static compliance failure — no replay run)"
        user_msg = prompts.MEMORY_REFINE_USER_TMPL.format(
            candidate_json=cand_json,
            decision=vres.decision,
            note=vres.note,
            pair_diagnostics=diag_json[:6000],
        )
        obj = self._invoke_json_object(prompts.MEMORY_REFINE_SYSTEM, user_msg)
        action = str(obj.get("action") or "ABANDON").upper().strip()
        diagnosis = str(obj.get("diagnosis") or "").strip()
        ref = obj.get("refined_memory")
        if action != "REFINE" or not isinstance(ref, dict):
            return "ABANDON", diagnosis, None

        mtype = str(ref.get("memory_type") or mem.memory_type).upper().strip()
        if mtype not in ("GUARDRAIL", "SKILL"):
            mtype = mem.memory_type
        refined = Memory(
            memory_id=mem.memory_id,
            version=mem.version + 1,
            parent_version=mem.version,
            memory_type=mtype,
            status="CANDIDATE",
            title=str(ref.get("title") or mem.title).strip()[:80],
            trigger_features=ref.get("trigger_features") if isinstance(ref.get("trigger_features"), dict) else mem.trigger_features,
            condition=str(ref.get("condition") or mem.condition).strip(),
            contraindications=str(ref.get("contraindications") or mem.contraindications).strip(),
            recommended_action=str(ref.get("recommended_action") or mem.recommended_action).strip(),
            code_template=str(ref.get("code_template") if ref.get("code_template") is not None else mem.code_template).strip(),
            max_change_ratio_hint=float(ref.get("max_change_ratio_hint") or mem.max_change_ratio_hint),
            evidence=str(ref.get("evidence") or mem.evidence).strip(),
            source_run_ids=list(mem.source_run_ids),
            confidence=0.5,
        )
        return "REFINE", diagnosis, refined

    def propose_updates(
        self,
        active_memories: list[Memory],
        feedback_traces: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if not active_memories:
            return []
        valid_fb = [t for t in feedback_traces if t.get("status") == "ok" and t.get("score_ok")]
        if not valid_fb:
            return []

        active_json = json.dumps(
            [
                {
                    "memory_id": m.memory_id,
                    "version": m.version,
                    "memory_type": m.memory_type,
                    "title": m.title,
                    "trigger_features": m.trigger_features,
                    "condition": m.condition,
                    "contraindications": m.contraindications,
                    "recommended_action": m.recommended_action,
                    "code_template": m.code_template,
                    "max_change_ratio_hint": m.max_change_ratio_hint,
                    "validation_evidence": m.validation_evidence,
                }
                for m in active_memories
            ],
            ensure_ascii=False,
            indent=2,
        )
        fb_summary = "\n\n---\n\n".join(_format_trace_for_evolution(t) for t in valid_fb[:12])
        user_msg = prompts.MEMORY_EVOLVE_USER_TMPL.format(
            active_memories_json=active_json,
            feedback_traces_summary=fb_summary,
        )
        return self._invoke_json_array(prompts.MEMORY_EVOLVE_SYSTEM, user_msg)
