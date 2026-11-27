"""Official UniClean evaluator wrapper: invokes evaluate_result.py without altering scoring semantics."""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from project import config
from project.benchmark.adapter import Task

EVAL_SCRIPT = config.BENCH_DIR / "evaluate_result.py"


def _parse_float(val: str) -> float | None:
    try:
        v = float(val.strip())
        return None if math.isnan(v) or math.isinf(v) else v
    except Exception:
        return None


def _parse_column_diagnostics(eval_txt_path: Path) -> dict[str, Any]:
    """Parse per-column TP (correctly repaired), FP (incorrectly repaired), TN (should be repaired)
    from official `{task_name}_evaluation.txt`. Contains ZERO ground-truth cell values."""
    if not eval_txt_path.exists():
        return {"total_tp": 0, "total_fp": 0, "total_should_repair": 0, "columns": {}}
    pat = re.compile(
        r"Attribute:\s*(.+?)\s+Correctly repaired data:\s*(\d+)\s+"
        r"Incorrectly repaired data:\s*(\d+)\s+Data that should be repaired:\s*(\d+)"
    )
    cols: dict[str, dict[str, int]] = {}
    tot_tp = tot_fp = tot_tn = 0
    for line in eval_txt_path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = pat.search(line)
        if not m:
            continue
        attr = m.group(1).strip()
        tp, fp, tn = int(m.group(2)), int(m.group(3)), int(m.group(4))
        tot_tp += tp
        tot_fp += fp
        tot_tn += tn
        if tp or fp or tn:
            cols[attr] = {
                "correctly_repaired": tp,
                "incorrectly_repaired": fp,
                "should_be_repaired": tn,
                "unrepaired": max(tn - tp, 0),
            }
    return {
        "total_tp": tot_tp,
        "total_fp": tot_fp,
        "total_should_repair": tot_tn,
        "columns": cols,
    }


def evaluate(task: Task, cleaned_csv: Path, out_dir: Path, elapsed_s: float = 0.0) -> dict[str, Any]:
    """Run official evaluate_result.py on a copy of cleaned_csv (since upstream mutates cleaned_path)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # Upstream evaluate_result.py overwrites --cleaned_path via format_empty_data; protect original file.
    scored_copy = out_dir / "cleaned_for_eval.csv"
    shutil.copy2(cleaned_csv, scored_copy)

    cmd = [
        sys.executable,
        str(EVAL_SCRIPT),
        "--dirty_path", str(task.dirty_path),
        "--clean_path", str(task.clean_path),
        "--cleaned_path", str(scored_copy),
        "--output_path", str(out_dir),
        "--task_name", task.task_id,
        "--elapsed_time", f"{max(elapsed_s, 0.01):.3f}",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        return {
            "score_ok": False,
            "error": (proc.stderr or proc.stdout or f"exit {proc.returncode}")[-800:],
            "metrics": None,
            "column_diagnostics": None,
        }

    stra_dir = out_dir / task.task_id
    total_txt = stra_dir / f"{task.task_id}_total_evaluation.txt"
    detail_txt = stra_dir / f"{task.task_id}_evaluation.txt"
    metrics: dict[str, float | None] = {}
    if total_txt.exists():
        for line in total_txt.read_text(encoding="utf-8", errors="replace").splitlines():
            if ":" in line:
                k, _, v = line.partition(":")
                k = k.strip()
                if k in ("accuracy", "recall", "f1_score", "edr", "hybrid_distance", "r_edr"):
                    metrics[k] = _parse_float(v)

    col_diag = _parse_column_diagnostics(detail_txt)
    result = {
        "score_ok": bool(metrics and "edr" in metrics),
        "error": "" if metrics else "metrics not parsed",
        "metrics": metrics,
        "column_diagnostics": col_diag,
    }
    (out_dir / "metrics.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return result
