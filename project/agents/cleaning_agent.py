"""Cleaning Agent: wraps patched ai-data-science-team DataCleaningAgent with 4-tier injection.

Strictly NO silent fallback to hardcoded heuristics: failures are recorded transparently.
"""
from __future__ import annotations

import hashlib
import json
import time
import traceback
from pathlib import Path
from typing import Any

import pandas as pd

from project import config
from project.agents import prompts
from project.benchmark import adapter
from project.memory.injector import (
    detect_memory_adoption,
    extract_ast_features,
    format_memory_block,
)
from project.memory.schemas import Memory
from project.trace.trace_collector import TokenCounter, build_token_callback


class CleaningAgent:
    agent_version = "cleaning_agent_v2_native"

    def __init__(self, max_retries: int = 2):
        self.max_retries = max_retries

    def build_brief(self, data_profile: str, memories: list[Memory] | None = None) -> str:
        """Assemble Tier 1 (Contract) + Tier 2 (Dirty Profile) + Tier 3/4 (Verified Memories)."""
        parts = [
            prompts.BENCHMARK_CONTRACT,
            f"<dirty_table_profile>\n{data_profile}\n</dirty_table_profile>",
        ]
        if memories:
            mem_block = format_memory_block(memories)
            parts.append(f"{prompts.MEMORY_SECTION_HEADER}\n{mem_block}\n{prompts.MEMORY_SECTION_FOOTER}")
        return "\n\n".join(parts)

    def run(
        self,
        task: adapter.Task,
        df: pd.DataFrame,
        *,
        group: str,
        run_id: str,
        run_dir: Path,
        memories: list[Memory] | None = None,
        data_profile: str | None = None,
        temperature: float | None = None,
        streaming: bool = False,
        extra_callbacks: list[Any] | None = None,
        model_name: str | None = None,
    ) -> dict[str, Any]:
        from ai_data_science_team.agents.data_cleaning_agent import make_data_cleaning_agent

        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        mems = list(memories or [])
        profile = data_profile if data_profile is not None else adapter.profile_for_prompt(df, task)
        brief = self.build_brief(profile, mems)
        prompt_hash = hashlib.sha256(brief.encode("utf-8")).hexdigest()[:12]
        eff_temp = config.TEMPERATURE if temperature is None else float(temperature)
        eff_model = (model_name or config.MODEL).strip()

        counter = TokenCounter()
        cb = build_token_callback(counter)
        callbacks = [cb, *(extra_callbacks or [])]

        # Keep summary_max_chars tight (1200) since Tier 2 already gives a rich read-only profile;
        # this cuts prompt_tokens by ~75% compared to upstream defaults.
        agent = make_data_cleaning_agent(
            config.make_llm(max_tokens=config.CODE_MAX_TOKENS, temperature=eff_temp, streaming=streaming, model_name=eff_model),
            log=False,
            bypass_recommended_steps=True,
            bypass_explain_code=True,
            recommended_steps_override=brief,
            sandbox_timeout=config.SANDBOX_TIMEOUT,
            sandbox_memory_mb=config.SANDBOX_MEMORY_MB,
            sandbox_env_extra=config.SANDBOX_ENV,
            summary_max_chars=1200,
        )

        record: dict[str, Any] = {
            "run_id": run_id,
            "task_id": task.task_id,
            "dataset": task.dataset,
            "variant": task.variant,
            "group": group,
            "agent_version": self.agent_version,
            "model": eff_model,
            "reasoning_effort": config.REASONING_EFFORT,
            "temperature": eff_temp,
            "prompt_version": prompts.CONTRACT_VERSION,
            "prompt_hash": prompt_hash,
            "prompt_chars": len(brief),
            "memory_ids": [f"{m.memory_id}@v{m.version}" for m in mems],
            "artifacts": {},
        }

        t0 = time.time()
        error = None
        code = ""
        cleaned: pd.DataFrame | None = None
        summary = ""
        tb_text = ""

        try:
            res = agent.invoke(
                {
                    "user_instructions": "Clean the dirty table strictly following <benchmark_contract>.",
                    "data_raw": df.to_dict(),
                    "max_retries": self.max_retries,
                    "retry_count": 0,
                },
                config={"callbacks": callbacks},
            )
            error = res.get("data_cleaner_error")
            code = res.get("data_cleaner_function") or ""
            raw_out = res.get("data_cleaned")
            cleaned = pd.DataFrame(raw_out) if raw_out else None
            summary = res.get("data_cleaning_summary") or ""
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            tb_text = traceback.format_exc()[-2000:]

        elapsed = round(time.time() - t0, 2)
        ast_feats = extract_ast_features(code)
        adoption = detect_memory_adoption(mems, code, ast_feats)

        record.update({
            "elapsed_s": elapsed,
            "error": error,
            "traceback": tb_text,
            "code": code,
            "code_hash": hashlib.sha256(code.encode("utf-8")).hexdigest()[:12],
            "ast_features": ast_feats,
            "memory_adoption": adoption,
            "cleaning_summary": summary,
            "tokens": counter.as_dict(),
        })

        if code:
            code_path = run_dir / "generated_code.py"
            code_path.write_text(code, encoding="utf-8")
            record["artifacts"]["code"] = str(code_path)

        if cleaned is not None and len(cleaned) > 0:
            inv = adapter.check_invariants(df, cleaned)
            diff = adapter.diff_cells(df, cleaned)
            raw_csv = run_dir / "raw_cleaned.csv"
            adapter.write_cleaned(cleaned, raw_csv)
            record.update({
                "invariants": inv,
                "changed_cells": diff["total_changed"],
                "changed_by_column": diff["by_column"],
                "artifacts": {**record["artifacts"], "cleaned_csv": str(raw_csv)},
                "status": "ok",
            })
        else:
            record.update({
                "invariants": None,
                "changed_cells": 0,
                "changed_by_column": {},
                "status": "failed",
            })

        (run_dir / "trace_partial.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        return record
