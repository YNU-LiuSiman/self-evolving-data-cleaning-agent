"""L1 Immutable JSONL Trace Collector & LangChain Token Usage Callback."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler

from project import config

_WRITE_LOCK = threading.Lock()


class TokenCounter:
    def __init__(self) -> None:
        self.llm_calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.total_tokens = 0
        self.truncated_responses = 0

    def record(self, prompt_t: int = 0, comp_t: int = 0, total_t: int = 0, finish_reason: str = "") -> None:
        self.llm_calls += 1
        self.prompt_tokens += int(prompt_t or 0)
        self.completion_tokens += int(comp_t or 0)
        self.total_tokens += int(total_t or (prompt_t + comp_t))
        if finish_reason == "length":
            self.truncated_responses += 1

    def as_dict(self) -> dict[str, int]:
        return {
            "llm_calls": self.llm_calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "truncated_responses": self.truncated_responses,
        }


class _TokenCallback(BaseCallbackHandler):
    def __init__(self, counter: TokenCounter) -> None:
        self.counter = counter

    def on_llm_end(self, response: Any, **kwargs: Any) -> None:
        prompt_t = comp_t = total_t = 0
        finish_reason = ""
        try:
            if getattr(response, "llm_output", None):
                tu = response.llm_output.get("token_usage") or response.llm_output.get("usage") or {}
                prompt_t = tu.get("prompt_tokens", 0)
                comp_t = tu.get("completion_tokens", 0)
                total_t = tu.get("total_tokens", 0)
            if getattr(response, "generations", None):
                for gen_list in response.generations:
                    for gen in gen_list:
                        info = getattr(gen, "generation_info", None) or {}
                        if info.get("finish_reason"):
                            finish_reason = str(info["finish_reason"])
                        msg = getattr(gen, "message", None)
                        um = getattr(msg, "usage_metadata", None) if msg else None
                        if isinstance(um, dict) and not total_t:
                            prompt_t = um.get("input_tokens", 0)
                            comp_t = um.get("output_tokens", 0)
                            total_t = um.get("total_tokens", prompt_t + comp_t)
        except Exception:
            pass
        self.counter.record(prompt_t, comp_t, total_t, finish_reason)


def build_token_callback(counter: TokenCounter) -> BaseCallbackHandler:
    return _TokenCallback(counter)


def append_trace(experiment: str, record: dict[str, Any], traces_dir: Path | None = None) -> Path:
    tdir = Path(traces_dir) if traces_dir else config.TRACES_DIR
    tdir.mkdir(parents=True, exist_ok=True)
    path = tdir / f"{experiment}.jsonl"
    line = json.dumps(record, ensure_ascii=False, default=str)
    with _WRITE_LOCK:
        with path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    return path


def load_traces(experiment: str, traces_dir: Path | None = None) -> list[dict[str, Any]]:
    tdir = Path(traces_dir) if traces_dir else config.TRACES_DIR
    path = tdir / f"{experiment}.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def load_all_traces(traces_dir: Path | None = None) -> list[dict[str, Any]]:
    tdir = Path(traces_dir) if traces_dir else config.TRACES_DIR
    if not tdir.exists():
        return []
    out: list[dict[str, Any]] = []
    for p in sorted(tdir.glob("*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out
