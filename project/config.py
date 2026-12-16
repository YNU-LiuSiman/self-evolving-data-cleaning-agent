"""Central configuration: paths, LLM/Embedding clients, sandbox & 5-domain zero-leakage splits."""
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
# Mild exploration temperature used ONLY during Learning stage (Validation/Feedback/Test stay strictly at 0.0)
LEARN_TEMPERATURE = float(os.environ.get("MEMAGENT_LEARN_TEMPERATURE", "0.4"))
REASONING_EFFORT = os.environ.get("MEMAGENT_REASONING_EFFORT", "low")
CODE_MAX_TOKENS = int(os.environ.get("MEMAGENT_CODE_MAX_TOKENS", "16384"))
MEMORY_MAX_TOKENS = int(os.environ.get("MEMAGENT_MEMORY_MAX_TOKENS", "12000"))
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

# ---- Experiment Protocol Splits (100% Zero Rayyan Contact Before Final Test!) ----
# Learning: 5 diverse real domains (hospital, flights, beers, tax1k, soccer1k)
LEARNING_TASKS = ["hospital_orig", "flights_orig", "beers_orig", "tax1k_0.5", "soccer1k_0.5"]
# Validation: Independent rates on the 5 learning domains for CEGAR verification
VALIDATION_TASKS = ["hospital_0.5", "flights_0.5", "beers_0.5", "tax1k_1", "soccer1k_1"]
# Update Feedback: Higher error rates on non-rayyan domains ONLY (ZERO rayyan exposure during evolution!)
FEEDBACK_TASKS = ["beers_2", "flights_2", "tax1k_2", "soccer1k_2"]
# Final Test R1 & R2: 100% unseen cross-domain (rayyan) + unseen in-domain rate (beers_1.5)
TEST_TASKS_R1 = ["rayyan_orig", "beers_1.5"]
TEST_TASKS_R2 = ["rayyan_1", "rayyan_2"]

DEFAULT_REPS = int(os.environ.get("MEMAGENT_REPS", "3"))


RUNTIME_API_KEY_OVERRIDE: str | None = None


def get_api_key() -> str:
    if RUNTIME_API_KEY_OVERRIDE:
        return RUNTIME_API_KEY_OVERRIDE.strip()
    key = os.environ.get("OPENAI_NEXT_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if key:
        return key.strip()
    if SECRETS_KEY_FILE.exists():
        return SECRETS_KEY_FILE.read_text(encoding="utf-8").strip()
    raise RuntimeError(
        "API key not found. Set OPENAI_NEXT_API_KEY or place the raw key in .secrets/openai-next.key"
    )


def make_llm(
    max_tokens: int | None = None,
    reasoning_effort: str | None = None,
    temperature: float | None = None,
    streaming: bool = False,
    model_name: str | None = None,
) -> Any:
    """Create a configured ChatOpenAI instance preserving reasoning_content streams."""
    from langchain_openai import ChatOpenAI

    class _ReasoningChatOpenAI(ChatOpenAI):
        """Preserve provider delta.reasoning_content / delta.reasoning on streamed chunks."""

        def _convert_chunk_to_generation_chunk(
            self,
            chunk: dict,
            default_chunk_class: type,
            base_generation_info: dict | None,
        ) -> Any:
            gen = super()._convert_chunk_to_generation_chunk(chunk, default_chunk_class, base_generation_info)
            if gen is not None and isinstance(chunk, dict):
                choices = chunk.get("choices") or (chunk.get("chunk") or {}).get("choices") or []
                if choices and isinstance(choices[0], dict):
                    delta = choices[0].get("delta") or {}
                    rc = delta.get("reasoning_content") or delta.get("reasoning")
                    if rc:
                        gen.message.additional_kwargs["reasoning_content"] = rc
            return gen

    eff = REASONING_EFFORT if reasoning_effort is None else reasoning_effort
    temp = TEMPERATURE if temperature is None else float(temperature)
    extra: dict[str, Any] = {}
    # Only send OpenAI reasoning_effort when explicitly requested or using default openai-next endpoint,
    # since some third-party OpenAI-compatible gateways (e.g. NVIDIA NIM / Ollama) reject or stall on it.
    if (reasoning_effort is not None or "openai-next.com" in BASE_URL) and eff and eff.lower() not in ("default", "none", "unset"):
        extra["reasoning_effort"] = eff
    if streaming:
        extra["stream_usage"] = True

    return _ReasoningChatOpenAI(
        model=(model_name or MODEL).strip(),
        api_key=get_api_key(),
        base_url=BASE_URL,
        temperature=temp,
        max_tokens=max_tokens or CODE_MAX_TOKENS,
        timeout=REQUEST_TIMEOUT,
        max_retries=3,
        streaming=streaming,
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
