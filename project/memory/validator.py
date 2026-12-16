"""Zero-Trust Memory Validator:
Gate 1: Static compliance + anti-leakage/hardcoding audit (zero cost).
Gate 2: L1 trace evidence provenance check (zero cost).
Gate 3: Feature-matched multi-task paired replay (A vs A+m) with false-edit safety gate.
"""
from __future__ import annotations

import ast
import re
from typing import Any, Callable

from project.benchmark import adapter
from project.memory.injector import detect_memory_adoption, extract_ast_features
from project.memory.schemas import Memory, ValidationResult

FORBIDDEN_ACTION_PATTERNS = [
    (r"删除?(掉)?(行|记录|row)", "proposes dropping rows, violating row-count invariant"),
    (r"drop(_|\s)?(rows?|duplicates?|na)", "proposes dropna/drop_duplicates, violating row-count invariant"),
    (r"删除?(掉)?(列|字段|column)", "proposes dropping columns"),
    (r"drop(_|\s)?columns?", "proposes dropping columns"),
    (r"重命名|rename\s*\(", "proposes renaming columns"),
    (r"reset_index|sort_values", "proposes altering row order or index"),
    (r"fillna\(\s*0\s*\)|填(充|成)\s*0|填成\s*unknown|填成\s*未知", "proposes constant-value imputation risking mass false edits"),
    (r"(整列|whole column|all columns).{0,8}(大写|小写|upper|lower)", "proposes blind whole-column case folding"),
]

# Dataset-specific column names forbidden inside cross-task transferable memories
DATASET_SPECIFIC_COLS = [
    "providernumber", "hospitalname", "measurecode", "condition", "hospitalowner",
    "beer_name", "brewery_name", "brewery_id", "ounces", "ibu", "abv",
    "sched_dep_time", "act_dep_time", "sched_arr_time", "act_arr_time",
    "article_title", "journal_title", "journal_issn", "author_list", "article_jvolumn",
    "maritalstatus", "haschild", "singleexemp", "marriedexemp", "childexemp", "areacode",
    "birthyear", "birthplace", "stadium", "manager",
]


def check_compliance(mem: Memory) -> tuple[bool, str]:
    """Audit title, condition, action & optional SKILL code_template (never penalize contraindications)."""
    if mem.memory_type not in ("GUARDRAIL", "SKILL", "PREFERENCE"):
        return False, f"invalid memory_type: {mem.memory_type}"
    if len((mem.condition or "").strip()) < 10:
        return False, "condition too short/missing"
    if len((mem.contraindications or "").strip()) < 8:
        return False, "contraindications missing (over-generalization risk)"
    if len((mem.evidence or "").strip()) < 5:
        return False, "evidence summary missing"
    if not isinstance(mem.trigger_features, dict) or not mem.trigger_features:
        return False, "structured trigger_features missing"

    # Scan ONLY prescriptive natural-language fields (not contraindications, and check code_template via AST below)
    action_blob = " ".join([mem.title, mem.recommended_action]).lower()
    for pat, why in FORBIDDEN_ACTION_PATTERNS:
        if re.search(pat, action_blob):
            return False, why

    # Anti-hardcoding check on code_template
    code_low = (mem.code_template or "").lower()
    for col in DATASET_SPECIFIC_COLS:
        if col == "condition":  # generic English word
            continue
        if re.search(rf"['\"]{re.escape(col)}['\"]", code_low):
            return False, f"code_template hardcodes dataset-specific column '{col}'"

    # Validate syntax, banned imports & banned row/col destructive calls via AST for SKILL code_template
    if mem.memory_type == "SKILL" and mem.code_template.strip():
        try:
            tree = ast.parse(mem.code_template)
        except SyntaxError as exc:
            return False, f"SKILL code_template has SyntaxError: {exc}"
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                mod = (node.module if isinstance(node, ast.ImportFrom) else node.names[0].name) or ""
                base = mod.split(".")[0]
                if base in {"os", "sys", "subprocess", "socket", "requests", "urllib", "pathlib", "shutil"}:
                    return False, f"SKILL code_template imports blocked module '{base}'"
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in ("dropna", "drop_duplicates", "rename"):
                    return False, f"SKILL code_template calls forbidden method '.{node.func.attr}()'"

    return True, ""


def check_evidence(mem: Memory, traces_by_id: dict[str, dict[str, Any]]) -> tuple[bool, str]:
    if not mem.source_run_ids:
        return False, "source_run_ids is empty"
    missing = [r for r in mem.source_run_ids if r not in traces_by_id]
    if missing:
        return False, f"referenced non-existent runs: {missing}"
    ok_runs = [r for r in mem.source_run_ids if traces_by_id[r].get("status") == "ok"]
    if not ok_runs:
        return False, "all referenced source runs failed"
    return True, ""


def match_validation_tasks(mem: Memory, candidate_task_ids: list[str]) -> list[str]:
    """Select validation tasks whose read-only dirty table features match mem.trigger_features."""
    tf = mem.trigger_features or {}
    req_fd = tf.get("requires_fd")
    target_kinds = set(tf.get("target_col_kinds") or [])
    matched: list[str] = []
    for tid in candidate_task_ids:
        task = adapter.get_task(tid)
        df = adapter.load_dirty(task)
        feats = adapter.extract_table_features(df, task)
        if req_fd is True and not feats["has_fd"]:
            continue
        present = set(feats["present_col_kinds"])
        if target_kinds and present and not (target_kinds & present):
            continue
        matched.append(tid)
    return matched


class MemoryValidator:
    """Pre-registered validation thresholds (with explicit false-edit safety gate)."""

    THRESHOLDS = {
        "accept_min_delta_edr": -0.005,
        "accept_min_delta_precision": -0.015,
        "max_extra_false_edits": 25.0,
        "conflict_delta_edr": -0.04,
        "conflict_delta_precision": -0.05,
        "conflict_extra_false_edits": 80.0,
    }

    def __init__(
        self,
        replay_fn: Callable[..., dict[str, Any]],
        validation_task_ids: list[str],
        *,
        reps_per_task: int = 2,
        max_tasks: int = 2,
        shared_baselines: dict[tuple[str, int], dict[str, Any]] | None = None,
    ):
        self.replay_fn = replay_fn
        self.validation_task_ids = list(validation_task_ids)
        self.reps_per_task = reps_per_task
        self.max_tasks = max_tasks
        self.shared_baselines = shared_baselines if shared_baselines is not None else {}

    def validate(self, mem: Memory, traces_by_id: dict[str, dict[str, Any]]) -> ValidationResult:
        ok, why = check_compliance(mem)
        if not ok:
            return ValidationResult(mem.memory_id, mem.version, "REJECT", f"compliance_failed: {why}")

        ok, why = check_evidence(mem, traces_by_id)
        if not ok:
            return ValidationResult(mem.memory_id, mem.version, "REJECT", f"evidence_failed: {why}")

        matched_tasks = match_validation_tasks(mem, self.validation_task_ids)[: self.max_tasks]
        if not matched_tasks:
            return ValidationResult(
                mem.memory_id,
                mem.version,
                "NEED_MORE_EVIDENCE",
                "no feature-matched validation tasks available",
            )

        base_ids: list[str] = []
        cand_ids: list[str] = []
        d_edrs: list[float] = []
        d_precs: list[float] = []
        d_fps: list[float] = []
        adopted_hits = 0
        evidence_notes: list[str] = []
        pair_diags: list[dict[str, Any]] = []

        from concurrent.futures import ThreadPoolExecutor

        pair_specs = [(tid, rep) for tid in matched_tasks for rep in range(1, self.reps_per_task + 1)]

        # Ensure shared Group A baseline exists once per (task_id, rep) for fair low-variance comparison
        missing_base = [spec for spec in pair_specs if spec not in self.shared_baselines]
        if missing_base:
            def _run_base(spec: tuple[str, int]):
                tid, rep = spec
                return spec, self.replay_fn(tid, group="A", rep=rep, tag="val_base_shared")

            with ThreadPoolExecutor(max_workers=min(4, len(missing_base))) as ex:
                for spec, brec in ex.map(_run_base, missing_base):
                    self.shared_baselines[spec] = brec

        def _run_cand(spec: tuple[str, int]):
            tid, rep = spec
            base = self.shared_baselines[spec]
            cand = self.replay_fn(
                tid,
                group="B",
                rep=rep,
                tag=f"val_cand_{mem.memory_id}_v{mem.version}",
                memory_override=[mem],
            )
            return tid, rep, base, cand

        with ThreadPoolExecutor(max_workers=min(4, len(pair_specs))) as ex:
            pair_results = list(ex.map(_run_cand, pair_specs))

        for tid, rep, base, cand in pair_results:
            if not (base.get("score_ok") and cand.get("score_ok")):
                pair_diags.append({
                    "task_id": tid, "rep": rep, "status": "failed_or_unscored",
                    "cand_error": (cand.get("error") or "")[:300],
                })
                continue
            if not (base.get("invariants", {}).get("structure_ok") and cand.get("invariants", {}).get("structure_ok")):
                pair_diags.append({
                    "task_id": tid, "rep": rep, "status": "invariant_violated",
                    "cand_invariants": cand.get("invariants"),
                })
                continue

            base_ids.append(base["run_id"])
            cand_ids.append(cand["run_id"])
            bm, cm = base["metrics"], cand["metrics"]
            d_edr = (cm.get("edr") or 0.0) - (bm.get("edr") or 0.0)
            bp = bm.get("accuracy")
            cp = cm.get("accuracy")
            if bp is not None and cp is not None:
                d_precs.append(cp - bp)
            d_edrs.append(d_edr)

            b_diag = base.get("column_diagnostics") or {}
            c_diag = cand.get("column_diagnostics") or {}
            bfp = b_diag.get("total_fp", 0)
            cfp = c_diag.get("total_fp", 0)
            d_fps.append(float(cfp - bfp))

            adopt = detect_memory_adoption([mem], cand.get("code") or "", extract_ast_features(cand.get("code") or ""))
            info = adopt.get(mem.memory_id, {})
            if info.get("adopted"):
                adopted_hits += 1
                evidence_notes.append(f"{tid}#r{rep}:{info.get('declared')}+{info.get('code_signals')}")
            else:
                evidence_notes.append(f"{tid}#r{rep}:not_adopted({info.get('declared')})")

            # Build leakage-free per-column Base vs Cand diagnostic for CEGAR self-refinement
            col_kinds = (cand.get("table_features") or {}).get("col_kinds") or {}
            b_cols = b_diag.get("columns") or {}
            c_cols = c_diag.get("columns") or {}
            col_diffs = []
            for cname in sorted(set(b_cols.keys()) | set(c_cols.keys())):
                bc = b_cols.get(cname) or {}
                cc = c_cols.get(cname) or {}
                dfp = cc.get("incorrectly_repaired", 0) - bc.get("incorrectly_repaired", 0)
                dtp = cc.get("correctly_repaired", 0) - bc.get("correctly_repaired", 0)
                if dfp != 0 or dtp != 0:
                    col_diffs.append({
                        "col_kind": col_kinds.get(cname, "unknown"),
                        "base_tp": bc.get("correctly_repaired", 0),
                        "cand_tp": cc.get("correctly_repaired", 0),
                        "base_fp": bc.get("incorrectly_repaired", 0),
                        "cand_fp": cc.get("incorrectly_repaired", 0),
                        "cand_unrepaired": cc.get("unrepaired", 0),
                    })
            col_diffs.sort(key=lambda x: abs(x["cand_fp"] - x["base_fp"]) + abs(x["cand_tp"] - x["base_tp"]), reverse=True)
            pair_diags.append({
                "task_id": tid,
                "rep": rep,
                "has_fd": (cand.get("table_features") or {}).get("has_fd"),
                "base_edr": bm.get("edr"), "cand_edr": cm.get("edr"), "delta_edr": round(d_edr, 4),
                "base_prec": bp, "cand_prec": cp,
                "base_fp": bfp, "cand_fp": cfp, "delta_fp": cfp - bfp,
                "adoption": info,
                "top_col_kind_diffs": col_diffs[:6],
                "cand_code_excerpt": (cand.get("code") or "")[:1200],
            })

        if not d_edrs:
            return ValidationResult(
                mem.memory_id,
                mem.version,
                "NEED_MORE_EVIDENCE",
                "all validation replays failed or violated invariants",
                task_ids=matched_tasks,
                pair_diagnostics=pair_diags,
            )

        mean_d_edr = sum(d_edrs) / len(d_edrs)
        mean_d_prec = (sum(d_precs) / len(d_precs)) if d_precs else 0.0
        mean_d_fp = sum(d_fps) / len(d_fps)
        app_str = "; ".join(evidence_notes)
        summary = (
            f"tasks={matched_tasks} pairs={len(d_edrs)} mean_ΔEDR={mean_d_edr:+.4f} "
            f"mean_ΔPrec={mean_d_prec:+.4f} mean_ΔFalseEdits={mean_d_fp:+.1f} adopted={adopted_hits}/{len(d_edrs)}"
        )

        # Conflict check (negative impact or mass false edits)
        if (
            mean_d_edr <= self.THRESHOLDS["conflict_delta_edr"]
            or mean_d_prec <= self.THRESHOLDS["conflict_delta_precision"]
            or mean_d_fp >= self.THRESHOLDS["conflict_extra_false_edits"]
        ):
            return ValidationResult(
                mem.memory_id, mem.version, "CONFLICT", summary,
                task_ids=matched_tasks, base_run_ids=base_ids, cand_run_ids=cand_ids,
                delta_edr=mean_d_edr, delta_precision=mean_d_prec, delta_false_edits=mean_d_fp,
                application_evidence=app_str, pair_diagnostics=pair_diags,
            )

        # Accept check: non-regression + safe false-edit bound + (adopted OR clear measurable gain)
        if (
            mean_d_edr >= self.THRESHOLDS["accept_min_delta_edr"]
            and mean_d_prec >= self.THRESHOLDS["accept_min_delta_precision"]
            and mean_d_fp <= self.THRESHOLDS["max_extra_false_edits"]
            and (adopted_hits > 0 or mean_d_edr >= 0.02)
        ):
            return ValidationResult(
                mem.memory_id, mem.version, "ACCEPT", summary,
                task_ids=matched_tasks, base_run_ids=base_ids, cand_run_ids=cand_ids,
                delta_edr=mean_d_edr, delta_precision=mean_d_prec, delta_false_edits=mean_d_fp,
                application_evidence=app_str, pair_diagnostics=pair_diags,
            )

        return ValidationResult(
            mem.memory_id, mem.version, "NEED_MORE_EVIDENCE", summary,
            task_ids=matched_tasks, base_run_ids=base_ids, cand_run_ids=cand_ids,
            delta_edr=mean_d_edr, delta_precision=mean_d_prec, delta_false_edits=mean_d_fp,
            application_evidence=app_str, pair_diagnostics=pair_diags,
        )
