"""Tiered Authority Context Injector & 3-Level Causal Adoption Detector."""
from __future__ import annotations

import ast
import re
from typing import Any

from project.memory.schemas import Memory


def format_memory_block(memories: list[Memory]) -> str:
    """Format retrieved GUARDRAIL & SKILL memories as structured advisory cards (Tier 3)."""
    if not memories:
        return ""
    blocks: list[str] = []
    for i, m in enumerate(memories, 1):
        ev = m.validation_evidence or {}
        ev_str = (
            f"validated_tasks={ev.get('task_ids', [])}, "
            f"delta_edr={ev.get('delta_edr')}, delta_precision={ev.get('delta_precision')}, "
            f"delta_false_edits={ev.get('delta_false_edits')}"
            if ev
            else m.evidence[:180]
        )
        card = [
            f"### Memory #{i} [{m.memory_id} | v{m.version} | {m.memory_type} | conf={m.confidence:.2f}]",
            f"- Title: {m.title}",
            f"- WHEN TO USE (Condition): {m.condition}",
            f"- WHEN NOT TO USE (Contraindications — MUST check before applying): {m.contraindications}",
            f"- Recommended Action: {m.recommended_action}",
            f"- Suggested Max Per-Column Change Budget: {m.max_change_ratio_hint:.0%}",
            f"- Historical Evidence: {ev_str}",
        ]
        if m.memory_type == "SKILL" and m.code_template.strip():
            card.append("- Reusable Skill Template (adapt safely to current table columns, verify preconditions first):")
            card.append("```python")
            card.append(m.code_template.strip()[:1200])
            card.append("```")
        blocks.append("\n".join(card))
    return "\n\n".join(blocks)


def extract_ast_features(code: str) -> dict[str, Any]:
    """Static AST analysis of generated Python cleaning function (for Q2 behavioral evidence)."""
    if not code:
        return {"valid_syntax": False, "loc": 0, "functions": [], "calls": [], "ops": {}}
    loc = len([ln for ln in code.splitlines() if ln.strip() and not ln.strip().startswith("#")])
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return {"valid_syntax": False, "syntax_error": str(exc), "loc": loc, "functions": [], "calls": [], "ops": {}}

    funcs: list[str] = []
    calls: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            funcs.append(node.name)
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                calls.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                calls.add(node.func.attr)

    low = code.lower()
    ops = {
        "uses_groupby": "groupby" in calls,
        "uses_value_counts": "value_counts" in calls,
        "uses_regex": any(k in calls for k in ("sub", "match", "fullmatch", "search", "replace")),
        "uses_datetime": "to_datetime" in calls or "strptime" in calls,
        "filters_empty_literal": bool(re.search(r"(!=|==)\s*['\"]empty['\"]", low)),
        "has_change_budget_guard": bool(re.search(r"(budget|max_change|change_ratio|0\.15|0\.20|0\.10)", low)),
        "has_cardinality_or_len_check": bool(re.search(r"(nunique|avg_len|str\.len|unique_ratio)", low)),
        "has_structure_invariant_guard": bool(re.search(r"(orig_cols|orig_len|orig_index|original_columns)", low)),
        "has_banned_row_col_op": any(k in calls for k in ("dropna", "drop_duplicates", "reset_index", "rename")),
    }
    return {
        "valid_syntax": True,
        "loc": loc,
        "functions": funcs,
        "calls": sorted(calls)[:40],
        "ops": ops,
    }


def detect_memory_adoption(memories: list[Memory], code: str, ast_feats: dict[str, Any] | None = None) -> dict[str, Any]:
    """3-level adoption check (Declaration + Code/AST Signal) — never relies solely on comments."""
    if not memories:
        return {}
    if not code:
        return {m.memory_id: {"declared": "NONE", "code_signal": False, "adopted": False, "detail": "empty code"} for m in memories}

    af = ast_feats or extract_ast_features(code)
    ops = af.get("ops") or {}
    low = code.lower()
    out: dict[str, Any] = {}

    for m in memories:
        # Level 1: explicit structured declaration `# MEM_DECISION mem_xxx: ADOPTED(...) / SKIPPED(...)`
        dec = "UNDECLARED"
        dec_detail = ""
        dm = re.search(rf"MEM_DECISION\s+{re.escape(m.memory_id)}\s*:\s*(ADOPTED|SKIPPED)(.*)", code, re.I)
        if dm:
            dec = dm.group(1).upper()
            dec_detail = dm.group(2).strip()[:120]
        elif re.search(re.escape(m.memory_id), code, re.I):
            dec = "MENTIONED"

        # Level 2: concrete code / AST behavioral signal matching memory content
        signals: list[str] = []
        action_blob = (m.title + " " + m.recommended_action + " " + m.code_template).lower()
        if any(k in action_blob for k in ("empty", "缺失")) and ops.get("filters_empty_literal"):
            signals.append("ast:filters_empty_literal")
        if any(k in action_blob for k in ("groupby", "fd", "依赖", "多数")) and ops.get("uses_groupby"):
            signals.append("ast:uses_groupby")
        if any(k in action_blob for k in ("budget", "预算", "比例", "ratio", "熔断")) and ops.get("has_change_budget_guard"):
            signals.append("ast:has_change_budget_guard")
        if any(k in action_blob for k in ("基数", "cardinality", "自由文本", "free_text", "nunique", "avg_len")) and ops.get("has_cardinality_or_len_check"):
            signals.append("ast:has_cardinality_or_len_check")
        if any(k in action_blob for k in ("regex", "日期", "date", "unit", "单位", "format", "格式")) and (ops.get("uses_regex") or ops.get("uses_datetime")):
            signals.append("ast:format_or_regex")
        if m.memory_type == "SKILL" and m.code_template:
            # Check if helper function name from template appears in generated code
            for fn in re.findall(r"def\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*\(", m.code_template):
                if fn != "data_cleaner" and fn in low:
                    signals.append(f"skill_fn:{fn}")

        # Adopted only when NOT explicitly SKIPPED and supported by code signal (or explicit ADOPTED + valid code)
        if dec == "SKIPPED":
            adopted = False
        else:
            adopted = bool(signals) and (dec in ("ADOPTED", "MENTIONED", "UNDECLARED"))

        out[m.memory_id] = {
            "version": m.version,
            "type": m.memory_type,
            "declared": dec,
            "declared_detail": dec_detail,
            "code_signals": signals,
            "adopted": adopted,
        }
    return out
