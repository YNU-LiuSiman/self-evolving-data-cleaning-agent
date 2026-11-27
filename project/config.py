"""Central configuration: paths, LLM/Embedding clients, sandbox & experiment constants."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL = ROOT / "external"
BENCH_DIR = EXTERNAL / "Uniclean-bench-Result"
AI_TEAM_DIR = EXTERNAL / "ai-data-science-team"
DATA_DIR = ROOT / "data"
TRACES_DIR = DATA_DIR / "traces"
MEMORIES_DIR = DATA_DIR / "memories"
RUNS_DIR = DATA_DIR / "runs"
ANALYSIS_DIR = DATA_DIR / "analysis"
DOCS_DIR = ROOT / "docs"
SECRETS_KEY_FILE = ROOT / ".secrets" / "openai-next.key"

# ---- API & Model Settings ----
BASE_URL = os.environ.get("OPENAI_NEXT_BASE_URL", "https://api.openai-next.com/v1")
MODEL = os.environ.get("MEMAGENT_MODEL", "deepseek-v4-1-flash-261017")
EMBED_MODEL = os.environ.get("MEMAGENT_EMBED_MODEL", "text-embedding-3-small")
TEMPERATURE = float(os.environ.get("MEMAGENT_TEMPERATURE", "0"))
REASONING_EFFORT = os.environ.get("MEMAGENT_REASONING_EFFORT", "low")
CODE_MAX_TOKENS = int(os.environ.get("MEMAGENT_CODE_MAX_TOKENS", "10000"))
MEMORY_MAX_TOKENS = int(os.environ.get("MEMAGENT_MEMORY_MAX_TOKENS", "6000"))
REQUEST_TIMEOUT = int(os.environ.get("MEMAGENT_REQUEST_TIMEOUT", "180"))
USE_EMBEDDINGS = os.environ.get("MEMAGENT_USE_EMBEDDINGS", "1") != "0"

# ---- Sandbox Settings ----
SANDBOX_TIMEOUT = int(os.environ.get("MEMAGENT_SANDBOX_TIMEOUT", "90"))
SANDBOX_MEMORY_MB = int(os.environ.get("MEMAGENT_SANDBOX_MEMORY_MB", "4096"))
SANDBOX_ENV = {
    "OPENBLAS_NUM_THREADS": "1",
    "OMP_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "NUMEXPR_NUM_THREADS": "1",
}

# ---- Experiment Protocol Splits (Strict Zero-Leakage Separation) ----
# Learning: A-group runs produce raw traces + column-level diagnostics for MemoryAgent
LEARNING_TASKS = ["hospital_orig", "flights_orig", "beers_orig"]
# Validation: Independent tasks for paired candidate replay (feature-matched)
VALIDATION_TASKS = ["hospital_0.5", "flights_0.5", "beers_0.5"]
# Update Feedback: High-error / cross-schema feedback to surface over-generalization & trigger evolution
FEEDBACK_TASKS = ["beers_2", "flights_2", "rayyan_0.5"]
# Final Test (Strictly held-out until final evaluation): Cross-domain (rayyan) + In-domain unseen rate (beers_1.5)
TEST_TASKS_R1 = ["rayyan_orig", "beers_1.5"]
TEST_TASKS_R2 = ["rayyan_1", "rayyan_2"]

DEFAULT_REPS = int(os.environ.get("MEMAGENT_REPS", "3"))


def get_api_key() -> str:
    key = os.environ.get("OPENAI_NEXT_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if key:
        return key.strip()
    if SECRETS_KEY_FILE.exists():
        return SECRETS_KEY_FILE.read_text(encoding="utf-8").strip()
    raise RuntimeError(
        "API key not found. Set OPENAI_NEXT_API_KEY or place the raw key in .secrets/openai-next.key"
    )


def make_llm(max_tokens: int | None = None, reasoning_effort: str | None = None) -> Any:
    """Create a configured ChatOpenAI instance for OpenAI-Next."""
    from langchain_openai import ChatOpenAI

    eff = REASONING_EFFORT if reasoning_effort is None else reasoning_effort
    extra: dict[str, Any] = {}
    if eff and eff.lower() not in ("default", "none", "unset"):
        extra["reasoning_effort"] = eff

    return ChatOpenAI(
        model=MODEL,
        api_key=get_api_key(),
        base_url=BASE_URL,
        temperature=TEMPERATURE,
        max_tokens=max_tokens or CODE_MAX_TOKENS,
        timeout=REQUEST_TIMEOUT,
        max_retries=3,
        **extra,
    )


def make_openai_client() -> Any:
    from openai import OpenAI

    return OpenAI(
        api_key=get_api_key(),
        base_url=BASE_URL,
        timeout=REQUEST_TIMEOUT,
        max_retries=3,
    )
