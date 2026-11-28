"""UniClean Benchmark adapter: task registry, I/O, read-only profiling, feature extraction & invariants."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from project import config

MISSING = "empty"
INDEX_COL = "index"

DATASETS_ROOT = config.BENCH_DIR / "datasets_and_rules"
ORIG_ROOT = DATASETS_ROOT / "original_datasets"
ART_ROOT = DATASETS_ROOT / "artificial_error_datasets"

# Maps logical dataset key -> (original_subdir, artificial_subdir, artificial_file_prefix, error_types)
DATASET_META: dict[str, tuple[str, str, str, list[str]]] = {
    "hospital": ("1_hospital", "1_hospitals", "hospitals", ["T", "MV", "FI", "VAD"]),
    "flights": ("2_flights", "2_flights", "flights", ["MV", "FI", "VAD"]),
    "beers": ("3_beers", "3_beers", "beers", ["MV", "FI", "VAD", "T"]),
    "rayyan": ("4_rayyan", "4_rayyan", "rayyan", ["T", "MV", "FI", "VAD"]),
    "tax1k": ("5_tax", "5_tax/subset_tax_1k", "tax", ["T", "MV", "FI", "VAD"]),
    "soccer1k": ("6_soccer", "6_soccer/subset_directly_extract_soccer_1k", "soccer", ["T", "MV", "FI", "VAD"]),
}

VALID_RATES = ["0.25", "0.5", "0.75", "1", "1.25", "1.5", "1.75", "2"]


@dataclass(frozen=True)
class Task:
    task_id: str
    dataset: str
    variant: str  # "orig" or rate like "0.5", "1", "1.5", "2"
    dirty_path: Path
    clean_path: Path
    fd_rule_path: Path | None
    error_types: list[str]


def get_task(task_id: str) -> Task:
    """Resolve a logical task_id like 'hospital_orig', 'beers_1.5', 'tax1k_0.5', 'soccer1k_1', 'rayyan_1'."""
    parts = task_id.split("_", 1)
    if len(parts) != 2 or parts[0] not in DATASET_META:
        raise ValueError(f"Unknown task_id: {task_id}")
    ds, variant = parts
    orig_sub, art_sub, art_prefix, err_types = DATASET_META[ds]
    fd_path = ORIG_ROOT / orig_sub / "fd_rule.txt"
    fd_rule_path = fd_path if fd_path.exists() else None

    if variant == "orig":
        dirty_path = ORIG_ROOT / orig_sub / "dirty_index.csv"
        clean_path = ORIG_ROOT / orig_sub / "clean_index.csv"
    else:
        if variant not in VALID_RATES:
            raise ValueError(f"Invalid error rate '{variant}' in task_id '{task_id}'")
        art_dir = ART_ROOT / art_sub
        dirty_path = art_dir / f"dirty_mixed_{variant}" / f"dirty_{art_prefix}_mix_{variant}.csv"
        if ds == "tax1k":
            clean_path = art_dir / "subset_tax_1k_clean_index.csv"
        elif ds == "soccer1k":
            clean_path = art_dir / "subset_directly_extract_soccer_1k_clean_index.csv"
        else:
            clean_path = art_dir / "clean_index.csv"

    if not dirty_path.exists():
        raise FileNotFoundError(f"Dirty CSV missing: {dirty_path}")
    if not clean_path.exists():
        raise FileNotFoundError(f"Clean CSV missing: {clean_path}")

    return Task(
        task_id=task_id,
        dataset=ds,
        variant=variant,
        dirty_path=dirty_path,
        clean_path=clean_path,
        fd_rule_path=fd_rule_path,
        error_types=list(err_types),
    )


def load_csv_raw(path: Path) -> pd.DataFrame:
    """Load CSV keeping all cells as literal strings without converting 'empty'/'NA'/'NULL' to NaN."""
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def load_dirty(task: Task) -> pd.DataFrame:
    return load_csv_raw(task.dirty_path)


def load_clean(task: Task) -> pd.DataFrame:
    return load_csv_raw(task.clean_path)


def read_fd_rules(task: Task, max_lines: int = 30) -> str:
    if task.fd_rule_path is None or not task.fd_rule_path.exists():
        return ""
    lines = [
        ln.strip()
        for ln in task.fd_rule_path.read_text(encoding="utf-8", errors="replace").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    return "\n".join(lines[:max_lines])


def write_cleaned(df: pd.DataFrame, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    out = df.copy()
    for col in out.columns:
        out[col] = out[col].map(lambda v: MISSING if (v is None or pd.isna(v) or str(v) == "") else str(v))
    out.to_csv(path, index=False)
    return path


def _classify_column(col: str, vals: pd.Series) -> str:
    """Classify column kind strictly from dirty values (zero ground-truth access)."""
    if vals.empty:
        return "all_missing"
    n = len(vals)
    uniq = int(vals.nunique())
    uniq_ratio = uniq / max(n, 1)
    avg_len = float(vals.str.len().mean())

    num_ratio = float(vals.str.fullmatch(r"\s*-?\d+(\.\d+)?\s*").mean())
    if num_ratio >= 0.8:
        return "numeric"

    unit_ratio = float(vals.str.fullmatch(r"\s*-?\d+(\.\d+)?\s*[a-zA-Z.%°/]+(\.)?\s*").mean())
    if unit_ratio >= 0.35 or (num_ratio >= 0.5 and unit_ratio >= 0.05):
        return "numeric_with_unit"

    date_time_ratio = float(
        vals.str.contains(
            r"(?:\d{1,2}:\d{2}|\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})",
            regex=True,
        ).mean()
    )
    if date_time_ratio >= 0.6:
        return "datetime_like"

    if "phone" in col.lower() or "tel" in col.lower():
        return "phone_like"

    if uniq <= 35 and avg_len <= 35:
        return "low_card_categorical"

    if avg_len > 30 or uniq_ratio > 0.5:
        return "free_text_high_card"

    return "medium_card_text"


def extract_table_features(df: pd.DataFrame, task: Task) -> dict[str, Any]:
    """Extract structured read-only features from dirty table for Stage-1 hard-gate retrieval."""
    fd_text = read_fd_rules(task)
    fd_lines = [ln for ln in fd_text.splitlines() if ln.strip()]
    col_kinds: dict[str, str] = {}
    kind_counts: dict[str, int] = {}
    special_missing_found: set[str] = set()
    missing_cols: list[str] = []

    special_pat = re.compile(r"^(?:null|n/a|na|none|-1|\{null\}|nan|unknown)$", re.I)

    for col in df.columns:
        if col == INDEX_COL:
            continue
        s = df[col].astype(str)
        miss_n = int((s == MISSING).sum())
        if miss_n > 0:
            missing_cols.append(col)
        vals = s[s != MISSING]
        kind = _classify_column(col, vals)
        col_kinds[col] = kind
        kind_counts[kind] = kind_counts.get(kind, 0) + 1
        # Check for alternate/non-standard missing tokens present in data
        for tok in vals.value_counts().head(15).index:
            if special_pat.match(str(tok).strip()):
                special_missing_found.add(str(tok).strip())

    # Build a rich feature query text for BM25 + Embedding matching
    query_terms = [
        f"rows={len(df)}",
        f"cols={df.shape[1]}",
        f"has_fd={'yes' if fd_lines else 'no'}",
        "error_types=" + " ".join(task.error_types),
        "col_kinds=" + " ".join(sorted(kind_counts.keys())),
    ]
    if missing_cols:
        query_terms.append("has_missing_values empty")
    if special_missing_found:
        query_terms.append("special_missing_tokens " + " ".join(sorted(special_missing_found)))
    if "free_text_high_card" in kind_counts:
        query_terms.append("high_cardinality free_text avoid_over_editing")
    if "numeric_with_unit" in kind_counts:
        query_terms.append("numeric_with_unit unit_suffix format_inconsistency")
    if "datetime_like" in kind_counts:
        query_terms.append("datetime time_string format_standardization")
    if "low_card_categorical" in kind_counts:
        query_terms.append("low_cardinality categorical typo_spelling")

    return {
        "task_id": task.task_id,
        "dataset": task.dataset,
        "rows": int(len(df)),
        "cols": int(df.shape[1]),
        "has_fd": bool(fd_lines),
        "fd_count": len(fd_lines),
        "error_types": list(task.error_types),
        "col_kinds": col_kinds,
        "present_col_kinds": sorted(kind_counts.keys()),
        "kind_counts": kind_counts,
        "missing_col_count": len(missing_cols),
        "special_missing_tokens": sorted(special_missing_found),
        "query_text": " ; ".join(query_terms),
    }


def profile_for_prompt(df: pd.DataFrame, task: Task, max_chars: int = 3400) -> str:
    """Compact read-only profile of dirty table (zero ground-truth leakage, token-efficient)."""
    feats = extract_table_features(df, task)
    fd_text = read_fd_rules(task, max_lines=25)
    lines = [
        f"Task: {task.task_id} | rows={len(df)} | cols={df.shape[1]} | declared_error_types={','.join(task.error_types)}",
        f"Detected column kinds: {feats['kind_counts']}",
    ]
    if feats["special_missing_tokens"]:
        lines.append(f"Observed non-standard null-like literals in data: {feats['special_missing_tokens']}")
    lines.append("Columns:")
    for col in df.columns[:24]:
        s = df[col].astype(str)
        miss = int((s == MISSING).sum())
        vals = s[s != MISSING]
        uniq = int(vals.nunique())
        avg_len = round(float(vals.str.len().mean()), 1) if not vals.empty else 0.0
        kind = feats["col_kinds"].get(col, "index")
        top3 = " | ".join(f"{str(k)[:28]}x{v}" for k, v in vals.value_counts().head(3).items())
        lines.append(
            f"- {col} [{kind}]: miss={miss}/{len(df)} uniq={uniq} avg_len={avg_len} top3=[{top3}]"
        )
    if fd_text:
        lines.append("Functional Dependency (FD) Rules:")
        lines.append(fd_text)
    else:
        lines.append("Functional Dependency (FD) Rules: (none provided)")
    return "\n".join(lines)[:max_chars]


def check_invariants(df_in: pd.DataFrame, df_out: pd.DataFrame) -> dict[str, Any]:
    """Verify strict UniClean structural invariants (no row/col drop, exact index preservation)."""
    cols_in = list(df_in.columns)
    cols_out = list(df_out.columns)
    cols_equal = cols_in == cols_out
    rows_in, rows_out = int(len(df_in)), int(len(df_out))
    index_equal = False
    if INDEX_COL in cols_in and INDEX_COL in cols_out and rows_in == rows_out:
        index_equal = bool((df_in[INDEX_COL].astype(str).values == df_out[INDEX_COL].astype(str).values).all())
    structure_ok = bool(cols_equal and rows_in == rows_out and index_equal)
    return {
        "rows_in": rows_in,
        "rows_out": rows_out,
        "row_delta": rows_out - rows_in,
        "cols_equal": cols_equal,
        "cols_missing": [c for c in cols_in if c not in cols_out],
        "cols_added": [c for c in cols_out if c not in cols_in],
        "index_equal": index_equal,
        "structure_ok": structure_ok,
    }


def diff_cells(df_dirty: pd.DataFrame, df_cleaned: pd.DataFrame) -> dict[str, Any]:
    """Compute cell-level change counts and per-column change distribution."""
    if list(df_dirty.columns) != list(df_cleaned.columns) or len(df_dirty) != len(df_cleaned):
        return {"total_changed": -1, "by_column": {}}
    by_col: dict[str, int] = {}
    total = 0
    for col in df_dirty.columns:
        if col == INDEX_COL:
            continue
        a = df_dirty[col].astype(str).values
        b = df_cleaned[col].astype(str).values
        cnt = int((a != b).sum())
        if cnt > 0:
            by_col[col] = cnt
            total += cnt
    return {"total_changed": total, "by_column": by_col}
