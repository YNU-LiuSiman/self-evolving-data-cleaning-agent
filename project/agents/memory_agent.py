"""Independent Offline Memory Agent: distills GUARDRAIL + SKILL memories & proposes evolutions."""
from __future__ import annotations

import json
import re
from typing import Any

from project import config
from project.agents import prompts
from project.memory.schemas import Memory


def _extract_json_array(text: str) -> list[dict[str, Any]]:
    raw = (text or "").strip()
    # Strip markdown code fences if present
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


def _format_trace_for_memory_agent(rec: dict[str, Any]) -> str:
    """Compact, leakage-free summary of a trace including per-column TP/FP/unrepaired counts."""
    m = rec.get("metrics") or {}
    diag = rec.get("column_diagnostics") or {}
    cols_diag = diag.get("columns") or {}
    # Highlight top problematic columns (high false edits or high unrepaired)
    col_lines = []
    for col, stats in sorted(
        cols_diag.items(),
        key=lambda kv: (kv[1].get("incorrectly_repaired", 0), kv[1].get("unrepaired", 0)),
        reverse=True,
    )[:8]:
        kind = (rec.get("table_features") or {}).get("col_kinds", {}).get(col, "unknown")
        col_lines.append(
            f"    - col_kind={kind} (col={col}): TP={stats.get('correctly_repaired',0)} "
            f"FP(false_edit)={stats.get('incorrectly_repaired',0)} unrepaired={stats.get('unrepaired',0)}"
        )

    code_excerpt = (rec.get("code") or "")[:1400]
    parts = [
        f"RUN_ID: {rec.get('run_id')} | task={rec.get('task_id')} | group={rec.get('group')} | status={rec.get('status')}",
        f"  table_features: has_fd={(rec.get('table_features') or {}).get('has_fd')} kinds={(rec.get('table_features') or {}).get('kind_counts')}",
        f"  metrics: EDR={m.get('edr')} Precision={m.get('accuracy')} Recall={m.get('recall')} F1={m.get('f1_score')}",
        f"  totals: changed_cells={rec.get('changed_cells')} TP={diag.get('total_tp')} FP(false_edits)={diag.get('total_fp')} should_repair={diag.get('total_should_repair')}",
        f"  invariants: structure_ok={(rec.get('invariants') or {}).get('structure_ok')} error={(rec.get('error') or '')[:180]}",
        f"  injected_memories: {rec.get('memory_ids')} adoption={rec.get('memory_adoption')}",
        "  column_diagnostics (top 8 by false_edits/unrepaired):",
        "\n".join(col_lines) if col_lines else "    (none)",
        f"  code_excerpt:\n```python\n{code_excerpt}\n```",
    ]
    return "\n".join(parts)


class MemoryAgent:
    """Context-isolated offline agent for candidate extraction and counterexample evolution."""

    def __init__(self) -> None:
        self.llm = config.make_llm(max_tokens=config.MEMORY_MAX_TOKENS, reasoning_effort="low")

    def extract_candidates(
        self,
        traces: list[dict[str, Any]],
        prior_rejections: list[dict[str, Any]] | None = None,
    ) -> list[Memory]:
        valid_traces = [t for t in traces if t.get("status") == "ok" and t.get("score_ok")]
        if not valid_traces:
            return []
        summary = "\n\n---\n\n".join(_format_trace_for_memory_agent(t) for t in valid_traces[:12])
        if prior_rejections:
            rej_lines = [
                f"- REJECTED [{r.get('memory_type')}] {r.get('title')} | tf={r.get('trigger_features')} | val_note={r.get('note')}"
                for r in prior_rejections
            ]
            summary += (
                "\n\n=== PREVIOUS ROUND REJECTED CANDIDATES (LEARN FROM THESE FAILURES — DO NOT REPEAT!) ===\n"
                + "\n".join(rej_lines)
                + "\n\nKey takeaway: Broad regex/format-rewriting memories caused mass false edits on validation tasks. "
                "Instead, prioritize (1) HIGH-PRECISION Functional Dependency (FD) majority-vote & missing-fill SKILLs "
                "(requires_fd=True, filter out 'empty', high majority threshold >=0.75, only edit minority/empty cells), "
                "(2) STRICT anti-false-edit GUARDRAILs (forbid blind global regex/case/unit rewrites, forbid editing high-cardinality free text, "
                "require conservative per-column change budgets)."
            )
        user_msg = prompts.MEMORY_EXTRACT_USER_TMPL.format(traces_summary=summary)
        resp = self.llm.invoke([
            {"role": "system", "content": prompts.MEMORY_EXTRACT_SYSTEM},
            {"role": "user", "content": user_msg},
        ])
        text = resp.content if isinstance(resp.content, str) else str(resp.content)
        items = _extract_json_array(text)

        valid_run_ids = {t["run_id"] for t in valid_traces}
        candidates: list[Memory] = []
        for item in items[:4]:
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

    def propose_updates(
        self,
        active_memories: list[Memory],
        feedback_traces: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if not active_memories:
            return []
        # Strictly filter to validly completed & scored traces (NEVER feed framework crashes!)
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
        fb_summary = "\n\n---\n\n".join(_format_trace_for_memory_agent(t) for t in valid_fb[:12])
        user_msg = prompts.MEMORY_EVOLVE_USER_TMPL.format(
            active_memories_json=active_json,
            feedback_traces_summary=fb_summary,
        )
        resp = self.llm.invoke([
            {"role": "system", "content": prompts.MEMORY_EVOLVE_SYSTEM},
            {"role": "user", "content": user_msg},
        ])
        text = resp.content if isinstance(resp.content, str) else str(resp.content)
        return _extract_json_array(text)
