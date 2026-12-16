"""Tangible Memory Vault service with Zero-Trust tiered governance, append-only versioning & .mempack.json I/O."""
from __future__ import annotations

import hashlib
import json
from typing import Any

from project.memory.schemas import Memory, new_memory_id, utc_now_iso
from project.memory.validator import check_compliance
from web.backend.workspace import append_security_event, get_live_store

HUMAN_EDIT_TRUST_CAP = 0.45
ADMIN_OVERRIDE_TRUST_CAP = 0.55


def _mem_checksum(mem: Memory) -> str:
    payload = {
        "memory_type": mem.memory_type,
        "title": mem.title,
        "trigger_features": mem.trigger_features,
        "condition": mem.condition,
        "contraindications": mem.contraindications,
        "recommended_action": mem.recommended_action,
        "code_template": mem.code_template,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _trust_tier(mem: Memory) -> dict[str, Any]:
    ve = mem.validation_evidence or {}
    if ve.get("admin_override"):
        return {
            "tier": "UNVERIFIED_OVERRIDE",
            "label": "管理员强制启用（未过门禁）",
            "color": "amber",
            "verified": False,
        }
    if mem.memory_type == "PREFERENCE" and mem.status == "ACTIVE":
        return {
            "tier": "USER_PREFERENCE",
            "label": "用户偏好记忆（Gate 1 安全通过）",
            "color": "violet",
            "verified": True,
        }
    if mem.status == "ACTIVE" and mem.confidence >= 0.70:
        return {
            "tier": "VERIFIED",
            "label": "三门禁实证验证",
            "color": "emerald",
            "verified": True,
        }
    if mem.status == "CANDIDATE":
        origin = ve.get("origin", "AI_DISTILLED")
        lbl = "人工编辑 · 待门禁核验" if origin == "HUMAN_EDITED" else (
            "外部导入 · 待门禁核验" if origin == "HUMAN_IMPORTED" else "候选 · 待门禁核验"
        )
        return {"tier": "CANDIDATE", "label": lbl, "color": "amber", "verified": False}
    if mem.status == "REJECTED":
        return {"tier": "REJECTED", "label": "门禁拦截拒入", "color": "rose", "verified": False}
    if mem.status == "RETIRED":
        return {"tier": "RETIRED", "label": "已退役停用", "color": "slate", "verified": False}
    return {"tier": mem.status, "label": mem.status, "color": "slate", "verified": False}


def list_vault() -> dict[str, Any]:
    store = get_live_store()
    all_vers = store.all_versions()
    by_id: dict[str, list[Memory]] = {}
    for m in all_vers:
        by_id.setdefault(m.memory_id, []).append(m)

    with store._conn() as con:
        events_rows = [
            dict(r)
            for r in con.execute("SELECT * FROM memory_events ORDER BY id DESC LIMIT 120").fetchall()
        ]
        val_rows = [
            dict(r)
            for r in con.execute("SELECT * FROM validation_logs ORDER BY id DESC LIMIT 100").fetchall()
        ]

    events_by_mid: dict[str, list[dict[str, Any]]] = {}
    for e in events_rows:
        events_by_mid.setdefault(e["memory_id"], []).append(e)

    vals_by_mid: dict[str, list[dict[str, Any]]] = {}
    for v in val_rows:
        vals_by_mid.setdefault(v["memory_id"], []).append(v)

    lineages: list[dict[str, Any]] = []
    for mid, vers in sorted(by_id.items()):
        vers_sorted = sorted(vers, key=lambda x: x.version)
        latest = vers_sorted[-1]
        d = latest.to_dict()
        d["checksum"] = _mem_checksum(latest)
        d["trust_meta"] = _trust_tier(latest)
        d["versions"] = [v.to_dict() for v in vers_sorted]
        d["events"] = events_by_mid.get(mid, [])[:15]
        d["validations"] = vals_by_mid.get(mid, [])[:10]
        lineages.append(d)

    # Sort: ACTIVE first, then CANDIDATE, then RETIRED/REJECTED
    order = {"ACTIVE": 0, "CANDIDATE": 1, "RETIRED": 2, "REJECTED": 3, "SUPERSEDED": 4}
    lineages.sort(key=lambda x: (order.get(x["status"], 9), -x["confidence"], x["memory_id"]))

    return {
        "stats": store.stats(),
        "memories": lineages,
        "recent_events": events_rows[:40],
    }


def create_or_edit_memory(
    *,
    memory_id: str | None,
    payload: dict[str, Any],
    origin: str = "HUMAN_EDITED",
    reason: str = "Manual edit via CleanVault UI",
) -> dict[str, Any]:
    """Append-only edit or creation enforcing Zero-Trust:
    - Gate 1 static AST compliance runs immediately (blocks malicious edits!).
    - Never inherits high trust; forces CANDIDATE and caps confidence at 0.45.
    """
    store = get_live_store()

    existing = store.get(memory_id) if memory_id else None
    base_data = existing.to_dict() if existing else {}

    # Sanitize & enforce Zero-Trust trust decay on mutation
    claimed_conf = float(payload.get("confidence", HUMAN_EDIT_TRUST_CAP))
    enforced_conf = min(HUMAN_EDIT_TRUST_CAP, max(0.15, claimed_conf))
    stripped_trust = claimed_conf > HUMAN_EDIT_TRUST_CAP

    candidate = Memory(
        memory_id=existing.memory_id if existing else (payload.get("memory_id") or new_memory_id()),
        version=(existing.version + 1) if existing else 1,
        parent_version=existing.version if existing else None,
        memory_type=str(payload.get("memory_type") or base_data.get("memory_type") or "GUARDRAIL").upper(),
        status="CANDIDATE",
        title=str(payload.get("title") or base_data.get("title") or "").strip(),
        trigger_features=payload.get("trigger_features")
        if isinstance(payload.get("trigger_features"), dict)
        else (base_data.get("trigger_features") or {"requires_fd": False, "target_col_kinds": ["low_card_categorical"]}),
        condition=str(payload.get("condition") or base_data.get("condition") or "").strip(),
        contraindications=str(payload.get("contraindications") or base_data.get("contraindications") or "").strip(),
        recommended_action=str(payload.get("recommended_action") or base_data.get("recommended_action") or "").strip(),
        code_template=str(payload.get("code_template") if "code_template" in payload else base_data.get("code_template", "")),
        max_change_ratio_hint=float(payload.get("max_change_ratio_hint", base_data.get("max_change_ratio_hint", 0.15))),
        evidence=str(payload.get("evidence") or base_data.get("evidence") or f"Authored via {origin}").strip(),
        source_run_ids=list(payload.get("source_run_ids") or base_data.get("source_run_ids") or []),
        validation_evidence={
            "origin": origin,
            "verified": False,
            "claimed_confidence_stripped": stripped_trust,
            "claimed_confidence": claimed_conf if stripped_trust else None,
            "note": "Pending Zero-Trust Gate 1-3 validation before ACTIVE promotion",
        },
        confidence=enforced_conf,
    )

    ok, why = check_compliance(candidate)
    if not ok:
        alert = {
            "ts": utc_now_iso(),
            "category": "GATE1_STATIC_BLOCK",
            "severity": "CRITICAL",
            "memory_id": candidate.memory_id,
            "title": candidate.title or "(untitled)",
            "gate": "Gate 1 · Static AST & Compliance Firewall",
            "reason": why,
            "origin": origin,
            "code_excerpt": candidate.code_template[:800],
        }
        append_security_event(alert)
        return {
            "ok": False,
            "blocked": True,
            "gate": "GATE_1",
            "reason": why,
            "security_alert": alert,
        }

    if existing:
        saved = store.add_new_version(
            existing,
            {
                "memory_type": candidate.memory_type,
                "title": candidate.title,
                "trigger_features": candidate.trigger_features,
                "condition": candidate.condition,
                "contraindications": candidate.contraindications,
                "recommended_action": candidate.recommended_action,
                "code_template": candidate.code_template,
                "max_change_ratio_hint": candidate.max_change_ratio_hint,
                "evidence": candidate.evidence,
                "validation_evidence": candidate.validation_evidence,
                "confidence": candidate.confidence,
            },
            event=origin,
            reason=reason,
            evidence_run_ids=candidate.source_run_ids,
            new_status="CANDIDATE",
        )
    else:
        saved = store.insert_memory(candidate, event=origin, detail=reason)

    d = saved.to_dict()
    d["trust_meta"] = _trust_tier(saved)
    d["checksum"] = _mem_checksum(saved)
    return {
        "ok": True,
        "blocked": False,
        "stripped_trust": stripped_trust,
        "claimed_confidence": claimed_conf if stripped_trust else None,
        "memory": d,
    }


def update_memory_status(
    memory_id: str,
    target_status: str,
    *,
    admin_override: bool = False,
    note: str = "",
) -> dict[str, Any]:
    store = get_live_store()
    cur = store.get(memory_id)
    if cur is None:
        raise KeyError(f"Memory not found: {memory_id}")

    target_status = target_status.upper()
    if target_status not in ("ACTIVE", "CANDIDATE", "RETIRED", "REJECTED"):
        raise ValueError(f"Unsupported status: {target_status}")

    # Zero-Trust check when promoting to ACTIVE
    if target_status == "ACTIVE":
        ok, why = check_compliance(cur)
        if not ok:
            return {"ok": False, "blocked": True, "reason": f"Gate 1 failed: {why}"}

        ve = dict(cur.validation_evidence or {})
        was_verified = bool(ve.get("verified", cur.confidence >= 0.70 and not ve.get("origin", "").startswith("HUMAN")))
        if not was_verified:
            if not admin_override:
                return {
                    "ok": False,
                    "requires_override": True,
                    "reason": "该记忆尚未通过三道门禁验证（Gate 1-3）。请先运行门禁校验，或显式开启「管理员强制启用（Trust 封顶 0.55）」",
                }
            ve["admin_override"] = True
            ve["override_ts"] = utc_now_iso()
            ve["override_note"] = note or "Admin force-activated unverified memory"
            capped = min(cur.confidence if cur.confidence > 0 else ADMIN_OVERRIDE_TRUST_CAP, ADMIN_OVERRIDE_TRUST_CAP)
            updated = store.set_status(
                memory_id,
                "ACTIVE",
                version=cur.version,
                note=f"[ADMIN_OVERRIDE trust<={ADMIN_OVERRIDE_TRUST_CAP}] {note}",
                validation_evidence=ve,
                confidence=capped,
            )
            d = updated.to_dict()
            d["trust_meta"] = _trust_tier(updated)
            return {"ok": True, "admin_override": True, "memory": d}

    updated = store.set_status(memory_id, target_status, version=cur.version, note=note or f"UI status -> {target_status}")
    d = updated.to_dict()
    d["trust_meta"] = _trust_tier(updated)
    return {"ok": True, "admin_override": False, "memory": d}


def rollback_memory(memory_id: str, target_version: int) -> dict[str, Any]:
    store = get_live_store()
    latest = store.get(memory_id)
    old = store.get(memory_id, version=target_version)
    if latest is None or old is None:
        raise KeyError(f"Memory version not found: {memory_id}@v{target_version}")
    restored = store.add_new_version(
        latest,
        {
            "memory_type": old.memory_type,
            "title": old.title,
            "trigger_features": old.trigger_features,
            "condition": old.condition,
            "contraindications": old.contraindications,
            "recommended_action": old.recommended_action,
            "code_template": old.code_template,
            "max_change_ratio_hint": old.max_change_ratio_hint,
            "evidence": old.evidence,
            "validation_evidence": old.validation_evidence,
            "confidence": old.confidence,
        },
        event="ROLLBACK",
        reason=f"Rolled back from v{latest.version} to verified snapshot v{old.version}",
        evidence_run_ids=old.source_run_ids,
        new_status="ACTIVE" if old.confidence >= 0.70 else "CANDIDATE",
    )
    d = restored.to_dict()
    d["trust_meta"] = _trust_tier(restored)
    return {"ok": True, "memory": d}


def export_mempack(memory_ids: list[str] | None = None) -> dict[str, Any]:
    store = get_live_store()
    latest = store.latest()
    if memory_ids:
        id_set = set(memory_ids)
        latest = [m for m in latest if m.memory_id in id_set]
    items = []
    for m in latest:
        d = m.to_dict()
        d["checksum_sha256"] = _mem_checksum(m)
        items.append(d)
    pack = {
        "schema": "cleanvault.mempack.v1",
        "exported_at": utc_now_iso(),
        "zero_trust_notice": "Imported memories ALWAYS enter as CANDIDATE with trust capped <= 0.45 regardless of exported confidence.",
        "count": len(items),
        "memories": items,
    }
    raw = json.dumps(items, sort_keys=True, ensure_ascii=False).encode("utf-8")
    pack["pack_sha256"] = hashlib.sha256(raw).hexdigest()[:24]
    return pack


def import_mempack(pack: dict[str, Any]) -> dict[str, Any]:
    items = pack.get("memories")
    if not isinstance(items, list):
        if isinstance(pack, dict) and pack.get("title"):
            items = [pack]
        else:
            raise ValueError("Invalid .mempack.json format: expected 'memories' array")

    accepted: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        # Always mint a fresh memory_id if conflicting or keep clean import lineage
        res = create_or_edit_memory(
            memory_id=None,
            payload={**item, "memory_id": new_memory_id()},
            origin="HUMAN_IMPORTED",
            reason=f"Imported from .mempack.json (claimed confidence={item.get('confidence', 'N/A')})",
        )
        if res.get("ok"):
            accepted.append(res)
        else:
            blocked.append(res)

    return {
        "ok": len(blocked) == 0,
        "imported_count": len(accepted),
        "blocked_count": len(blocked),
        "imported": accepted,
        "blocked": blocked,
    }


def create_user_preference(text: str, title: str = "") -> dict[str, Any]:
    """Parse user cleaning preference into a PREFERENCE memory card, gated by real Gate 1 static firewall."""
    raw = (text or "").strip()
    if len(raw) < 4:
        raise ValueError("偏好内容过短，请输入具体的清洗偏好")

    auto_title = title.strip() or (raw[:18] + ("…" if len(raw) > 18 else ""))
    # Detect target column kinds heuristically from Chinese/English keywords
    low = raw.lower()
    kinds: list[str] = []
    if any(k in low for k in ("日期", "时间", "iso", "yyyy", "timestamp", "date", "time")):
        kinds.append("datetime_like")
    if any(k in low for k in ("小数", "货币", "单位", "币价", "数值", "美元", "unit", "numeric", "decimal")):
        kinds.extend(["numeric", "numeric_with_unit"])
    if any(k in low for k in ("html", "文本", "摘要", "标题", "缺失", "空值", "text", "empty")):
        kinds.extend(["free_text_high_card", "medium_card_text", "low_card_categorical"])
    if not kinds:
        kinds = ["low_card_categorical", "medium_card_text", "datetime_like", "numeric_with_unit"]

    pref = Memory(
        memory_id=new_memory_id(),
        version=1,
        memory_type="PREFERENCE",
        status="ACTIVE",
        title=auto_title,
        trigger_features={
            "requires_fd": False,
            "target_col_kinds": list(dict.fromkeys(kinds)),
            "error_types": ["MV", "FI", "T"],
        },
        condition=f"User personal cleaning preference applied when matching table columns exist: {raw}",
        contraindications="Never violate Tier-1 hard structural invariants (no row/column drop, rename, or index reorder); skip when column semantics do not apply.",
        recommended_action=raw,
        code_template="",
        max_change_ratio_hint=0.25,
        evidence=f"User preference recorded via CleanBot dialog at {utc_now_iso()}",
        source_run_ids=[],
        validation_evidence={
            "origin": "USER_PREFERENCE",
            "verified": True,
            "gate1_passed": True,
            "note": "Authored directly by user via CleanBot; passed Gate 1 static safety firewall.",
        },
        confidence=0.72,
    )

    ok, why = check_compliance(pref)
    if not ok:
        alert = {
            "ts": utc_now_iso(),
            "category": "PREFERENCE_GATE1_BLOCK",
            "severity": "CRITICAL",
            "memory_id": pref.memory_id,
            "title": "安全拦截：用户偏好输入触发 Gate 1 静态安全熔断",
            "gate": "Gate 1 · Static Compliance Firewall (Anti-Poisoning)",
            "reason": why,
            "origin": "USER_PREFERENCE",
            "code_excerpt": raw,
        }
        append_security_event(alert)
        return {"ok": False, "blocked": True, "reason": why, "security_alert": alert}

    store = get_live_store()
    saved = store.insert_memory(pref, event="USER_PREFERENCE_ADDED", detail=raw)
    d = saved.to_dict()
    d["trust_meta"] = _trust_tier(saved)
    d["checksum"] = _mem_checksum(saved)
    return {"ok": True, "blocked": False, "memory": d}

