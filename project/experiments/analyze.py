"""Analyze JSONL traces and SQLite memory store into reproducible CSV & Markdown tables."""
from __future__ import annotations

import csv
import statistics as st
from collections import defaultdict
from pathlib import Path
from typing import Any

from project import config
from project.memory.store import MemoryStore
from project.trace.trace_collector import load_all_traces


def _mean_sd(vals: list[float]) -> tuple[float | None, float | None]:
    clean = [v for v in vals if v is not None]
    if not clean:
        return None, None
    return st.mean(clean), (st.pstdev(clean) if len(clean) > 1 else 0.0)


def _fmt(v: float | None, digits: int = 4) -> str:
    return "N/A" if v is None else f"{v:.{digits}f}"


def run_analysis(out_dir: Path | None = None) -> dict[str, Path]:
    odir = Path(out_dir) if out_dir else config.ANALYSIS_DIR
    odir.mkdir(parents=True, exist_ok=True)

    traces = load_all_traces()
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for rec in traces:
        grouped[(rec.get("experiment", ""), rec.get("task_id", ""), rec.get("group", ""))].append(rec)

    csv_rows: list[dict[str, Any]] = []
    md_lines = [
        "# Experiment Results Summary",
        "",
        f"Total traced runs: **{len(traces)}** | "
        f"Completed & scored: **{sum(1 for r in traces if r.get('status') == 'ok' and r.get('score_ok'))}** | "
        f"Structure violations: **{sum(1 for r in traces if r.get('invariants') and not r['invariants'].get('structure_ok'))}** | "
        f"Total tokens: **{sum((r.get('tokens') or {}).get('total_tokens', 0) for r in traces):,}**",
        "",
    ]

    exps = sorted({k[0] for k in grouped.keys()})
    for exp in exps:
        md_lines.append(f"## {exp}")
        md_lines.append("")
        md_lines.append(
            "| task | group | ok/total | EDR mean ± sd [raw] | Precision | Recall | F1 | False Edits (mean) | Changed Cells | Struct OK | Avg Tokens | Avg Time(s) |"
        )
        md_lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|")

        for (e, task, grp), recs in sorted(grouped.items()):
            if e != exp:
                continue
            ok_recs = [r for r in recs if r.get("status") == "ok" and r.get("score_ok")]
            edrs = [r["metrics"].get("edr") for r in ok_recs if r.get("metrics") and r["metrics"].get("edr") is not None]
            precs = [r["metrics"].get("accuracy") for r in ok_recs if r.get("metrics") and r["metrics"].get("accuracy") is not None]
            recalls = [r["metrics"].get("recall") for r in ok_recs if r.get("metrics") and r["metrics"].get("recall") is not None]
            f1s = [r["metrics"].get("f1_score") for r in ok_recs if r.get("metrics") and r["metrics"].get("f1_score") is not None]
            fps = [(r.get("column_diagnostics") or {}).get("total_fp", 0) for r in ok_recs]
            chgs = [r.get("changed_cells", 0) for r in ok_recs]
            toks = [(r.get("tokens") or {}).get("total_tokens", 0) for r in recs]
            secs = [r.get("elapsed_s", 0.0) for r in recs]
            struct_ok = sum(1 for r in ok_recs if (r.get("invariants") or {}).get("structure_ok"))

            edr_m, edr_s = _mean_sd(edrs)
            p_m, _ = _mean_sd(precs)
            r_m, _ = _mean_sd(recalls)
            f1_m, _ = _mean_sd(f1s)
            fp_m, _ = _mean_sd([float(x) for x in fps])
            chg_m, _ = _mean_sd([float(x) for x in chgs])
            tok_m, _ = _mean_sd([float(x) for x in toks])
            sec_m, _ = _mean_sd(secs)

            raw_str = ",".join(f"{x:.3f}" for x in edrs)
            md_lines.append(
                f"| {task} | {grp} | {len(ok_recs)}/{len(recs)} | "
                f"{_fmt(edr_m)} ± {_fmt(edr_s)} [{raw_str}] | {_fmt(p_m)} | {_fmt(r_m)} | {_fmt(f1_m)} | "
                f"{_fmt(fp_m, 1)} | {_fmt(chg_m, 1)} | {struct_ok}/{len(ok_recs)} | "
                f"{_fmt(tok_m, 0)} | {_fmt(sec_m, 1)} |"
            )
            csv_rows.append({
                "experiment": exp,
                "task": task,
                "group": grp,
                "ok": len(ok_recs),
                "total": len(recs),
                "edr_mean": edr_m,
                "edr_sd": edr_s,
                "edr_raw": raw_str,
                "precision_mean": p_m,
                "recall_mean": r_m,
                "f1_mean": f1_m,
                "false_edits_mean": fp_m,
                "changed_cells_mean": chg_m,
                "struct_ok": struct_ok,
                "avg_tokens": tok_m,
                "avg_elapsed_s": sec_m,
            })
        md_lines.append("")

    summary_md = odir / "summary.md"
    summary_md.write_text("\n".join(md_lines), encoding="utf-8")

    summary_csv = odir / "summary.csv"
    if csv_rows:
        with summary_csv.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()))
            writer.writeheader()
            writer.writerows(csv_rows)

    # Memory Lifecycle Report
    store = MemoryStore()
    mem_lines = [
        "# Memory Lifecycle & Audit Trail",
        "",
        f"Stats: `{store.stats()}`",
        "",
        "## All Memory Versions",
        "",
        "| memory_id | v | type | status | conf | retr | adopt | title | condition | contraindications |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for m in store.all_versions():
        mem_lines.append(
            f"| `{m.memory_id}` | v{m.version} | {m.memory_type} | {m.status} | {m.confidence:.2f} | "
            f"{m.retrieved_count} | {m.adopted_count} | {m.title} | "
            f"{m.condition[:80].replace('|', '/')} | {m.contraindications[:80].replace('|', '/')} |"
        )
    mem_lines += ["", "## Validation Logs", "", "| ts | memory_id | v | decision | ΔEDR | ΔPrec | ΔFalseEdits | note |", "|---|---|---|---|---|---|---|---|"]
    for v in store.validations():
        mem_lines.append(
            f"| {v['ts']} | `{v['memory_id']}` | v{v['version']} | **{v['decision']}** | "
            f"{_fmt(v['delta_edr'])} | {_fmt(v['delta_precision'])} | {_fmt(v['delta_false_edits'], 1)} | "
            f"{str(v['note']).replace('|', '/')} |"
        )
    mem_lines += ["", "## Evolution & Status Events", "", "| ts | memory_id | v | event | detail |", "|---|---|---|---|---|"]
    for ev in store.events():
        mem_lines.append(
            f"| {ev['ts']} | `{ev['memory_id']}` | v{ev['version']} | {ev['event']} | "
            f"{str(ev['detail'])[:120].replace('|', '/')} |"
        )

    mem_md = odir / "memory_lifecycle.md"
    mem_md.write_text("\n".join(mem_lines), encoding="utf-8")

    # Adoption & Behavioral Audit
    adopt_lines = [
        "# Q2 Behavioral Adoption Audit (Retrieval -> Declaration -> AST -> Changed Cells)",
        "",
        "| exp | task | group | rep | code_hash | retrieval_mode | memories | adoption_summary | changed_cells | false_edits | EDR |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in traces:
        if r.get("experiment") not in ("test1", "test2", "evolve"):
            continue
        rmode = (r.get("retrieval") or {}).get("mode", "none")
        ad = r.get("memory_adoption") or {}
        ad_str = "; ".join(
            f"{mid}:{info.get('declared')}/{'OK' if info.get('adopted') else 'NO'}({','.join(info.get('code_signals') or [])})"
            for mid, info in ad.items()
        ) or "none"
        edr = (r.get("metrics") or {}).get("edr")
        fp = (r.get("column_diagnostics") or {}).get("total_fp")
        adopt_lines.append(
            f"| {r.get('experiment')} | {r.get('task_id')} | {r.get('group')} | {r.get('rep')} | "
            f"`{r.get('code_hash')}` | {rmode} | {','.join(r.get('memory_ids') or []) or 'none'} | "
            f"{ad_str.replace('|', '/')} | {r.get('changed_cells')} | {fp} | {_fmt(edr)} |"
        )
    adopt_md = odir / "adoption_audit.md"
    adopt_md.write_text("\n".join(adopt_lines), encoding="utf-8")

    print(f"Analysis saved to: {odir}")
    return {"summary_md": summary_md, "summary_csv": summary_csv, "memory_lifecycle": mem_md, "adoption_audit": adopt_md}


if __name__ == "__main__":
    run_analysis()
