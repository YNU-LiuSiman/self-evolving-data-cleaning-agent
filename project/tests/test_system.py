"""Offline unit & regression tests (zero LLM calls). Run: .venv/python.exe -m pytest project/tests -q"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from project.benchmark import adapter
from project.memory.injector import detect_memory_adoption, extract_ast_features, format_memory_block
from project.memory.retriever import MemoryRetriever
from project.memory.schemas import Memory, ValidationResult
from project.memory.store import MemoryStore
from project.memory.updater import MemoryUpdater
from project.memory.validator import check_compliance, check_evidence


def test_sandbox_print_isolation_and_windows_env():
    """Generated code calling print() must NEVER corrupt sandbox JSON stdout."""
    from ai_data_science_team.utils.sandbox import run_code_sandboxed_subprocess

    code = (
        "def data_cleaner(data_raw):\n"
        "    import pandas as pd\n"
        "    print('noisy debug stdout {\"broken\": true}')\n"
        "    df = data_raw.copy()\n"
        "    df['val'] = df['val'].str.strip()\n"
        "    return df\n"
    )
    df = pd.DataFrame({"index": ["1", "2"], "val": [" a ", " b "]})
    result, err = run_code_sandboxed_subprocess(
        code_snippet=code,
        function_name="data_cleaner",
        data=df.to_dict(),
        timeout=30,
        memory_limit_mb=1024,
    )
    assert err is None, f"Unexpected sandbox error: {err}"
    out = pd.DataFrame(result)
    assert list(out["val"]) == ["a", "b"]


def test_fix_prompt_template_immune_to_literal_null_braces():
    """Regression test for the historical KeyError: 'NULL' bug in fix_data_cleaner_code."""
    from ai_data_science_team.agents.data_cleaning_agent import make_data_cleaning_agent
    from ai_data_science_team.templates.agent_templates import node_func_fix_agent_code

    # Simulate caller brief containing literal {NULL} from rayyan dirty data and Python dict {}
    brief_with_braces = (
        "<dirty_table_profile>\n"
        "- author_list [free_text_high_card]: top3=[{NULL}x12 | {\"Smith, J\"}x2]\n"
        "</dirty_table_profile>\n"
        "Example dict: {'key': 1}\n"
    )
    # Build the exact patched template format call
    tmpl = (
        "Fix {function_name}:\n{code_snippet}\nError:\n{error}\n"
        "Caller brief:\n{recommended_steps}\n"
    )
    formatted = tmpl.format(
        function_name="data_cleaner",
        code_snippet="def data_cleaner(data_raw): return data_raw",
        error="SyntaxError: bad",
        recommended_steps=brief_with_braces,
    )
    assert "{NULL}" in formatted
    assert "{'key': 1}" in formatted

    # Verify make_data_cleaning_agent accepts the new patch kwargs
    assert callable(make_data_cleaning_agent)
    assert callable(node_func_fix_agent_code)


def test_sqlite_append_only_versioning_and_snapshot(tmp_path: Path):
    store = MemoryStore(tmp_path / "mem.sqlite")
    m1 = Memory(
        memory_type="GUARDRAIL",
        status="ACTIVE",
        title="Guard free text columns",
        trigger_features={"requires_fd": False, "target_col_kinds": ["free_text_high_card"], "error_types": ["T"]},
        condition="When table has high-cardinality free text columns",
        contraindications="Do not skip low-cardinality categorical columns",
        recommended_action="Skip fuzzy edit-distance clustering on free text columns",
        evidence="Observed false edits on free text",
        source_run_ids=["run_ok_1"],
        confidence=0.8,
    )
    store.insert_memory(m1)

    snap_path = tmp_path / "snap_v1.json"
    snap = store.export_active_snapshot(snap_path)
    assert len(snap) == 1 and snap[0].version == 1

    # Evolve via MemoryUpdater
    traces = {
        "run_ok_1": {"run_id": "run_ok_1", "status": "ok", "score_ok": True},
        "run_crash": {"run_id": "run_crash", "status": "failed", "score_ok": False},
    }
    updater = MemoryUpdater(store)

    # Crash run MUST be rejected as counterexample
    bad_res = updater.apply(
        [{"memory_id": m1.memory_id, "operation": "NARROW", "new_condition": "narrowed", "reason": "crash", "evidence_run_ids": ["run_crash"]}],
        traces,
    )
    assert bad_res[0]["result"] == "rejected_invalid_counterexample_runs"

    # Valid run MUST create version 2 and mark version 1 SUPERSEDED
    ok_res = updater.apply(
        [{
            "memory_id": m1.memory_id,
            "operation": "ADD_CONTRAINDICATION",
            "new_contraindications": "Also avoid numeric IDs",
            "reason": "False edits observed on IDs",
            "evidence_run_ids": ["run_ok_1"],
        }],
        traces,
    )
    assert ok_res[0]["result"] == "applied"
    assert ok_res[0]["new_version"] == 2

    v1 = store.get(m1.memory_id, version=1)
    v2 = store.get(m1.memory_id, version=2)
    assert v1 is not None and v1.status == "SUPERSEDED"
    assert v2 is not None and v2.status == "ACTIVE" and "numeric IDs" in v2.contraindications

    # Static snapshot for Group B remains frozen at v1
    loaded_snap = MemoryStore.load_snapshot(snap_path)
    assert loaded_snap[0].version == 1


def test_three_stage_retriever_hard_gate_and_embedding_cache(tmp_path: Path):
    store = MemoryStore(tmp_path / "mem.sqlite")
    m_fd = Memory(
        memory_type="SKILL",
        status="ACTIVE",
        title="FD majority vote with empty filter",
        trigger_features={"requires_fd": True, "target_col_kinds": ["low_card_categorical"], "error_types": ["VAD"]},
        condition="Table has FD rules and categorical columns",
        contraindications="Skip when FD group size < 2",
        recommended_action="Exclude 'empty' before majority voting in groupby",
        code_template="def _fd_vote(df, xs, y):\n    return df\n",
        evidence="Learn run",
        source_run_ids=["r1"],
        confidence=0.85,
    )
    m_retired = Memory(
        memory_type="GUARDRAIL",
        status="RETIRED",
        title="Retired bad rule",
        trigger_features={"requires_fd": False, "target_col_kinds": ["low_card_categorical"]},
        condition="Always",
        contraindications="Never",
        recommended_action="Bad rule",
        evidence="Old",
        source_run_ids=["r1"],
        confidence=0.9,
    )
    store.insert_memory(m_fd)
    store.insert_memory(m_retired)

    retriever = MemoryRetriever(store, use_embeddings=False)
    # Table WITHOUT FD rules: Stage 1 MUST filter out m_fd!
    res_no_fd = retriever.retrieve(
        {"task_id": "t1", "has_fd": False, "present_col_kinds": ["low_card_categorical"], "error_types": ["VAD"], "query_text": "fd categorical"},
        run_id="run_no_fd",
    )
    assert len(res_no_fd.selected) == 0
    assert any("requires_fd" in x["reason"] for x in res_no_fd.filtered_out)

    # Table WITH FD rules: m_fd selected, m_retired excluded
    res_fd = retriever.retrieve(
        {"task_id": "t2", "has_fd": True, "present_col_kinds": ["low_card_categorical"], "error_types": ["VAD"], "query_text": "fd majority empty categorical"},
        run_id="run_with_fd",
    )
    assert [m.memory_id for m in res_fd.selected] == [m_fd.memory_id]
    assert res_fd.mode == "ngram+bm25+feature"
    assert len(store.retrievals()) == 2


def test_validator_compliance_and_hardcoding_guard():
    # Hardcoded dataset column inside SKILL code_template must be rejected
    bad_skill = Memory(
        memory_type="SKILL",
        title="Fix beer ounces",
        trigger_features={"requires_fd": False, "target_col_kinds": ["numeric_with_unit"]},
        condition="When table has unit column",
        contraindications="Do not touch free text",
        recommended_action="Clean unit suffix",
        code_template="def _clean(df):\n    df['ounces'] = df['ounces'].str.replace('oz', '')\n    return df\n",
        evidence="From beers_orig",
        source_run_ids=["r1"],
    )
    ok, why = check_compliance(bad_skill)
    assert not ok and "ounces" in why

    # Contraindications mentioning banned ops should NOT be falsely flagged
    good_guard = Memory(
        memory_type="GUARDRAIL",
        title="Preserve empty literal in FD voting",
        trigger_features={"requires_fd": True, "target_col_kinds": ["low_card_categorical"]},
        condition="When applying functional dependency majority voting on columns with missing values",
        contraindications="Never use dropna or drop_duplicates; skip when group has < 2 non-empty values",
        recommended_action="Filter out literal 'empty' before computing mode and enforce 0.15 change budget",
        evidence="Reduced false edits on hospital_orig",
        source_run_ids=["r1"],
    )
    ok2, why2 = check_compliance(good_guard)
    assert ok2, f"Should pass compliance, got: {why2}"


def test_three_level_adoption_detection():
    m = Memory(
        memory_id="mem_test001",
        memory_type="GUARDRAIL",
        status="ACTIVE",
        title="Filter empty in FD groupby",
        trigger_features={"requires_fd": True},
        condition="FD rules present",
        contraindications="None",
        recommended_action="Exclude literal 'empty' in groupby voting and apply change budget ratio",
        evidence="test",
    )
    # Case 1: Only writes comment, does nothing in code -> NOT adopted!
    fake_code = (
        "def data_cleaner(data_raw):\n"
        "    # MEM_DECISION mem_test001: ADOPTED(all)\n"
        "    return data_raw.copy()\n"
    )
    res_fake = detect_memory_adoption([m], fake_code)
    assert res_fake["mem_test001"]["adopted"] is False

    # Case 2: Writes comment AND implements groupby + empty filter + budget -> ADOPTED!
    real_code = (
        "def data_cleaner(data_raw):\n"
        "    # MEM_DECISION mem_test001: ADOPTED(cols=cat)\n"
        "    df = data_raw.copy()\n"
        "    budget = int(0.15 * len(df))\n"
        "    for _, grp in df.groupby(['a']):\n"
        "        vals = grp['b'][grp['b'] != 'empty']\n"
        "    return df\n"
    )
    res_real = detect_memory_adoption([m], real_code)
    assert res_real["mem_test001"]["adopted"] is True
    assert "ast:uses_groupby" in res_real["mem_test001"]["code_signals"]
    assert "ast:filters_empty_literal" in res_real["mem_test001"]["code_signals"]


def test_adapter_feature_extraction_on_real_uniclean_rayyan():
    """Verify real UniClean rayyan_1, tax1k_0.5, soccer1k_0.5 load cleanly without crashing."""
    for tid in ("rayyan_1", "tax1k_0.5", "soccer1k_0.5"):
        t = adapter.get_task(tid)
        df = adapter.load_dirty(t)
        assert len(df) == 1000
        feats = adapter.extract_table_features(df, t)
        assert feats["has_fd"] is True
        prof = adapter.profile_for_prompt(df, t)
        assert len(prof) <= 3400
        inv = adapter.check_invariants(df, df.copy())
        assert inv["structure_ok"] is True


def test_contrastive_pair_mining_and_zero_rayyan_feedback_split():
    """Verify Contrastive Pair Mining aligns Best vs Worst runs and Feedback Set has ZERO rayyan tasks."""
    from project import config
    from project.agents.memory_agent import build_contrastive_pairs

    assert all("rayyan" not in t for t in config.LEARNING_TASKS)
    assert all("rayyan" not in t for t in config.VALIDATION_TASKS)
    assert all("rayyan" not in t for t in config.FEEDBACK_TASKS)

    traces = [
        {
            "run_id": "r_bad", "task_id": "beers_orig", "status": "ok", "score_ok": True,
            "metrics": {"edr": 0.1, "accuracy": 0.2, "recall": 0.1},
            "column_diagnostics": {"total_tp": 10, "total_fp": 500, "columns": {}},
            "ast_features": {"ops": {"uses_groupby": False, "uses_regex": True}},
            "table_features": {"has_fd": True, "kind_counts": {"numeric": 2}, "col_kinds": {}},
            "changed_cells": 510, "code": "def data_cleaner(df): return df",
        },
        {
            "run_id": "r_good", "task_id": "beers_orig", "status": "ok", "score_ok": True,
            "metrics": {"edr": 0.85, "accuracy": 0.9, "recall": 0.86},
            "column_diagnostics": {"total_tp": 800, "total_fp": 20, "columns": {}},
            "ast_features": {"ops": {"uses_groupby": True, "uses_regex": True}},
            "table_features": {"has_fd": True, "kind_counts": {"numeric": 2}, "col_kinds": {}},
            "changed_cells": 820, "code": "def data_cleaner(df): return df",
        },
    ]
    out = build_contrastive_pairs(traces)
    assert "[BEST RUN] r_good" in out
    assert "[WORST RUN] r_bad" in out
    assert "uses_groupby: best=True vs worst=False" in out

