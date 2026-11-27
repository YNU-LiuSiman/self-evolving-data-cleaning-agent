"""Minimal, idempotent, backward-compatible patch for external/ai-data-science-team.

Four targeted patches (all preserve default upstream behavior when new args are omitted):
1. sandbox.py: add optional `env_extra` + preserve Windows system env vars (SYSTEMROOT/TEMP/TMP/COMSPEC).
2. sandbox.py: isolate user code `print()` via StringIO so stdout never corrupts the JSON IPC channel.
3. data_cleaning_agent.py: add `recommended_steps_override`, `sandbox_timeout`, `sandbox_memory_mb`,
   `sandbox_env_extra`, `summary_max_chars` so callers can replace DEFAULT_CLEANING_STEPS cleanly.
4. data_cleaning_agent.py: inject `recommended_steps_override` into `fix_data_cleaner_code` with
   brace-escaping (`{` -> `{{`, `}` -> `}}`) so literal `{NULL}` or dict literals in data profiles
   or memory blocks NEVER trigger `KeyError` during PromptTemplate.format().
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AI_TEAM = ROOT / "external" / "ai-data-science-team" / "ai_data_science_team"
SANDBOX_PY = AI_TEAM / "utils" / "sandbox.py"
AGENT_PY = AI_TEAM / "agents" / "data_cleaning_agent.py"

MARKER = "[PATCH-SELF-EVOLVING-MEM]"


def patch_sandbox() -> None:
    text = SANDBOX_PY.read_text(encoding="utf-8")
    if MARKER in text:
        print("[skip] sandbox.py already patched")
        return

    # 1) Isolate print() during func(input_obj) so JSON IPC on stdout stays valid
    old_exec = (
        "            try:\n"
        "                result = func(input_obj)\n"
        "                result = _to_jsonable(result)\n"
        "                sys.stdout.write(json.dumps({\"result\": result, \"error\": None}))"
    )
    new_exec = (
        "            try:\n"
        f"                # {MARKER} redirect user print() away from JSON IPC stdout\n"
        "                import io as _io\n"
        "                _orig_out = sys.stdout\n"
        "                sys.stdout = _io.StringIO()\n"
        "                try:\n"
        "                    result = func(input_obj)\n"
        "                finally:\n"
        "                    sys.stdout = _orig_out\n"
        "                result = _to_jsonable(result)\n"
        "                sys.stdout.write(json.dumps({\"result\": result, \"error\": None}))"
    )
    assert old_exec in text, "sandbox.py exec block not found"
    text = text.replace(old_exec, new_exec, 1)

    # 2) Add env_extra parameter
    old_sig = (
        "    timeout: int = 10,\n"
        "    memory_limit_mb: int = 512,\n"
        "    data_format: str = \"dataframe\",\n"
        ") -> Tuple[Any, str | None]:"
    )
    new_sig = (
        "    timeout: int = 10,\n"
        "    memory_limit_mb: int = 512,\n"
        "    data_format: str = \"dataframe\",\n"
        "    env_extra: Dict[str, str] | None = None,\n"
        ") -> Tuple[Any, str | None]:"
    )
    assert old_sig in text, "sandbox.py signature not found"
    text = text.replace(old_sig, new_sig, 1)

    # 3) Preserve Windows required env vars + apply env_extra
    old_env = (
        "    env = {\n"
        "        \"PATH\": os.environ.get(\"PATH\", \"\"),\n"
        "        \"PYTHONPATH\": os.environ.get(\"PYTHONPATH\", \"\"),\n"
        "        \"PYTHONWARNINGS\": \"ignore\",\n"
        "    }"
    )
    new_env = (
        "    env = {\n"
        "        \"PATH\": os.environ.get(\"PATH\", \"\"),\n"
        "        \"PYTHONPATH\": os.environ.get(\"PYTHONPATH\", \"\"),\n"
        "        \"PYTHONWARNINGS\": \"ignore\",\n"
        "        \"PYTHONIOENCODING\": \"utf-8\",\n"
        "    }\n"
        f"    # {MARKER} preserve Windows system vars & pass caller env_extra\n"
        "    for _k in (\"SYSTEMROOT\", \"WINDIR\", \"COMSPEC\", \"TEMP\", \"TMP\", \"USERPROFILE\"):\n"
        "        if _k in os.environ:\n"
        "            env[_k] = os.environ[_k]\n"
        "    if env_extra:\n"
        "        env.update({str(k): str(v) for k, v in env_extra.items()})"
    )
    assert old_env in text, "sandbox.py env block not found"
    text = text.replace(old_env, new_env, 1)

    SANDBOX_PY.write_text(text, encoding="utf-8")
    print("[ok] patched sandbox.py")


def patch_agent() -> None:
    text = AGENT_PY.read_text(encoding="utf-8")
    if MARKER in text:
        print("[skip] data_cleaning_agent.py already patched")
        return

    # 1) Add optional parameters to make_data_cleaning_agent
    old_sig = (
        "    bypass_recommended_steps=False,\n"
        "    bypass_explain_code=False,\n"
        "    checkpointer: Checkpointer = None,\n"
        "):"
    )
    new_sig = (
        "    bypass_recommended_steps=False,\n"
        "    bypass_explain_code=False,\n"
        "    checkpointer: Checkpointer = None,\n"
        "    recommended_steps_override: str | None = None,\n"
        "    sandbox_timeout: int = 10,\n"
        "    sandbox_memory_mb: int = 512,\n"
        "    sandbox_env_extra: dict | None = None,\n"
        "    summary_max_chars: int = 5000,\n"
        "):"
    )
    assert old_sig in text, "data_cleaning_agent.py signature not found"
    text = text.replace(old_sig, new_sig, 1)

    # 2) Respect summary_max_chars in _summarize_df_for_prompt
    old_cap = "        MAX_CHARS = 5000\n        return summary[:MAX_CHARS]"
    new_cap = (
        f"        # {MARKER} allow caller to bound prompt summary size\n"
        "        return summary[:summary_max_chars]"
    )
    assert old_cap in text, "_summarize_df_for_prompt MAX_CHARS not found"
    text = text.replace(old_cap, new_cap, 1)

    # 3) Allow recommended_steps_override in bypass_recommended_steps branch
    old_bypass = (
        "            all_datasets_summary_str = _summarize_df_for_prompt(df)\n"
        "            steps_for_prompt = DEFAULT_CLEANING_STEPS"
    )
    new_bypass = (
        "            all_datasets_summary_str = _summarize_df_for_prompt(df)\n"
        f"            # {MARKER} replace built-in DEFAULT_CLEANING_STEPS when override supplied\n"
        "            steps_for_prompt = recommended_steps_override or DEFAULT_CLEANING_STEPS"
    )
    assert old_bypass in text, "bypass_recommended_steps block not found"
    text = text.replace(old_bypass, new_bypass, 1)

    # 4) Pass sandbox configuration through to run_code_sandboxed_subprocess
    old_sb = (
        "            timeout=10,\n"
        "            memory_limit_mb=512,\n"
        "        )"
    )
    new_sb = (
        "            timeout=sandbox_timeout,\n"
        "            memory_limit_mb=sandbox_memory_mb,\n"
        "            env_extra=sandbox_env_extra,\n"
        "        )"
    )
    assert old_sb in text, "execute_data_cleaner_code sandbox call not found"
    text = text.replace(old_sb, new_sb, 1)

    # 5) Safely inject escaped recommended_steps_override into fix_data_cleaner_code
    old_fix = (
        "        Last Known Error:\n"
        "        {error}\n"
        "        \"\"\"\n\n"
        "        return node_func_fix_agent_code("
    )
    new_fix = (
        "        Last Known Error:\n"
        "        {error}\n"
        "        \"\"\"\n\n"
        f"        # {MARKER} reference {{recommended_steps}} via format() placeholder rather than\n"
        "        # string concatenation, so literal {NULL} or dict syntax in data profiles/memories\n"
        "        # is NEVER re-parsed by str.format().\n"
        "        if recommended_steps_override:\n"
        "            data_cleaner_prompt += (\n"
        "                \"\\n        Minimal-diff repair rules (MUST preserve):\\n\"\n"
        "                \"        - Fix only the runtime/syntax error without discarding cleaning logic.\\n\"\n"
        "                \"        - Preserve exact row count, column names/order, and `index` column values.\\n\"\n"
        "                \"        - NEVER drop rows/columns, reset_index, sort_values, or rename columns.\\n\"\n"
        "                \"        - Keep missing cells as literal string \\\"empty\\\".\\n\\n\"\n"
        "                \"        Caller brief:\\n{recommended_steps}\\n\"\n"
        "            )\n\n"
        "        return node_func_fix_agent_code("
    )
    assert old_fix in text, "fix_data_cleaner_code block not found"
    text = text.replace(old_fix, new_fix, 1)

    AGENT_PY.write_text(text, encoding="utf-8")
    print("[ok] patched data_cleaning_agent.py")


def main() -> None:
    patch_sandbox()
    patch_agent()


if __name__ == "__main__":
    main()
