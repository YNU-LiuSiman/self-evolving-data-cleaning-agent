"""Append-Only Versioned Memory Updater with Anti-Crash Filtering & Compliance Checking."""
from __future__ import annotations

from typing import Any

from project.memory.schemas import Memory
from project.memory.store import MemoryStore
from project.memory.validator import check_compliance


class MemoryUpdater:
    """Applies counterexample-driven proposals (NARROW / ADD_CONTRAINDICATION / PATCH_SKILL / RETIRE / KEEP)."""

    ALLOWED_OPS = {"KEEP", "NARROW", "ADD_CONTRAINDICATION", "PATCH_SKILL", "RETIRE"}

    def __init__(self, store: MemoryStore):
        self.store = store

    def apply(
        self,
        proposals: list[dict[str, Any]],
        traces_by_id: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for prop in proposals:
            mid = str(prop.get("memory_id") or "").strip()
            op = str(prop.get("operation") or "KEEP").upper().strip()
            reason = str(prop.get("reason") or "").strip()
            ev_ids = [str(x) for x in (prop.get("evidence_run_ids") or [])]

            cur = self.store.get(mid)
            if cur is None or cur.status != "ACTIVE":
                results.append({"memory_id": mid, "operation": op, "result": "skipped_not_active"})
                continue
            if op not in self.ALLOWED_OPS:
                results.append({"memory_id": mid, "operation": op, "result": "skipped_invalid_op"})
                continue
            if op == "KEEP":
                results.append({"memory_id": mid, "operation": "KEEP", "result": "kept", "version": cur.version})
                continue

            # Strict safety gate: reject updates triggered by crashed/framework-error runs
            valid_ev = [
                r for r in ev_ids
                if r in traces_by_id
                and traces_by_id[r].get("status") == "ok"
                and traces_by_id[r].get("score_ok") is True
            ]
            if not valid_ev:
                results.append({
                    "memory_id": mid,
                    "operation": op,
                    "result": "rejected_invalid_counterexample_runs",
                    "detail": "evidence runs must be completed ok & scored runs (never framework crashes)",
                })
                continue

            if op == "RETIRE":
                self.store.set_status(
                    mid,
                    "RETIRED",
                    version=cur.version,
                    note=f"RETIRED: {reason}",
                    evidence_run_ids=valid_ev,
                )
                results.append({"memory_id": mid, "operation": "RETIRE", "result": "retired", "version": cur.version})
                continue

            updates: dict[str, Any] = {}
            if op == "NARROW":
                if prop.get("new_condition"):
                    updates["condition"] = str(prop["new_condition"]).strip()
                if prop.get("new_trigger_features") and isinstance(prop["new_trigger_features"], dict):
                    merged_tf = dict(cur.trigger_features or {})
                    merged_tf.update(prop["new_trigger_features"])
                    updates["trigger_features"] = merged_tf
                if prop.get("new_contraindications"):
                    updates["contraindications"] = str(prop["new_contraindications"]).strip()
            elif op == "ADD_CONTRAINDICATION":
                add_c = str(prop.get("new_contraindications") or "").strip()
                if add_c:
                    updates["contraindications"] = (cur.contraindications.rstrip(";； ") + "; " + add_c).strip("; ")
                if prop.get("new_max_change_ratio_hint") is not None:
                    try:
                        updates["max_change_ratio_hint"] = max(0.02, min(0.5, float(prop["new_max_change_ratio_hint"])))
                    except Exception:
                        pass
            elif op == "PATCH_SKILL":
                if prop.get("new_recommended_action"):
                    updates["recommended_action"] = str(prop["new_recommended_action"]).strip()
                if prop.get("new_code_template") is not None:
                    updates["code_template"] = str(prop["new_code_template"]).strip()
                if prop.get("new_contraindications"):
                    updates["contraindications"] = str(prop["new_contraindications"]).strip()

            if not updates:
                results.append({"memory_id": mid, "operation": op, "result": "skipped_no_changes"})
                continue

            # Pre-check compliance on candidate revised version before writing
            trial_data = cur.to_dict()
            trial_data.update(updates)
            trial_mem = Memory.from_dict(trial_data)
            ok, why = check_compliance(trial_mem)
            if not ok:
                results.append({
                    "memory_id": mid,
                    "operation": op,
                    "result": "rejected_compliance",
                    "detail": why,
                })
                continue

            # Slightly temper confidence until validated on next round
            updates["confidence"] = max(0.45, round(cur.confidence - 0.05, 2))
            new_mem = self.store.add_new_version(
                cur,
                updates,
                event=op,
                reason=reason,
                evidence_run_ids=valid_ev,
                new_status="ACTIVE",
            )
            results.append({
                "memory_id": mid,
                "operation": op,
                "result": "applied",
                "old_version": cur.version,
                "new_version": new_mem.version,
            })
        return results
