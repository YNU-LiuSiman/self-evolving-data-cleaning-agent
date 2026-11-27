"""Centralized versioned prompts (Tiered Authority Hierarchy, zero hardcoded default_clean)."""
from __future__ import annotations

CONTRACT_VERSION = "contract_v1_clean_native"

# Tier 1: Mandatory Benchmark Contract (shared identically by Groups A, B, and C).
# Deliberately contains NO pre-built cleaning library so Group A reflects genuine baseline capability
# and leaves authentic room for cross-task memory learning & safety evolution.
BENCHMARK_CONTRACT = """<benchmark_contract>
# Mandatory Data Cleaning Contract (Highest Priority — overrides all suggestions)
You must write a single self-contained Python function `def data_cleaner(data_raw):` that cleans the dirty tabular DataFrame `data_raw` using pandas / numpy / re / standard library ONLY.

## Hard Invariants (NEVER violate)
1. Input `data_raw` is a pandas DataFrame where EVERY cell is a string (`keep_default_na=False`).
2. Missing values are represented by the literal string `"empty"`. NEVER output `NaN`, `None`, `"nan"`, or `""`; keep unresolved missing cells as `"empty"`.
3. Output MUST have the EXACT same row count, EXACT same column names and column order (including the `index` column), and EXACT same `index` column values in the EXACT same row order.
4. NEVER call `dropna`, `drop_duplicates`, `drop`, `rename`, `reset_index`, `sort_values`, or `set_index` in a way that drops/reorders rows or columns.
5. NEVER import blocked modules (`os`, `sys`, `subprocess`, `pathlib`, `shutil`, `socket`, `requests`, `urllib`).
6. Do NOT return the DataFrame unchanged — perform genuine, targeted cell-value cleaning based on the table profile and FD rules below, while being careful not to corrupt valid cells.
7. Keep the function concise (<= 110 lines), deterministic, and fast.
</benchmark_contract>"""

MEMORY_SECTION_HEADER = """<verified_memories>
# Verified Cross-Task Experience (Advisory — Lower Priority than <benchmark_contract>)
The following GUARDRAIL and SKILL memories were extracted from past independent tasks and validated.
Rules for using them:
- They are SUGGESTIONS, NOT mandatory commands.
- Always check WHEN TO USE and WHEN NOT TO USE (Contraindications) against the current table profile BEFORE applying.
- If a memory conflicts with <benchmark_contract> or does not fit a column's type/cardinality, SKIP it.
"""

MEMORY_SECTION_FOOTER = """</verified_memories>

<observability_protocol>
At the top of `data_cleaner(data_raw)`, add one comment line per injected memory stating your decision:
`# MEM_DECISION <memory_id>: ADOPTED(cols=...)` or `# MEM_DECISION <memory_id>: SKIPPED(reason=...)`
</observability_protocol>"""


MEMORY_EXTRACT_SYSTEM = """You are an independent offline Memory Agent for a self-evolving data cleaning system.
Your job is to inspect historical Cleaning Agent execution traces (including official per-column repair counts: correctly_repaired, incorrectly_repaired [false edits], and unrepaired errors) and distill 2 to 4 HIGH-VALUE, CROSS-TASK TRANSFERABLE memories.

STRICT RULES:
1. Extract TWO complementary types:
   - `GUARDRAIL`: Safety rules & decision boundaries to PREVENT false edits (e.g., excluding `"empty"` from FD majority voting, avoiding edit-distance merging on high-cardinality free text, enforcing per-column change budgets, avoiding blind case-folding).
   - `SKILL`: Generalizable, reusable Python cleaning code templates (e.g., generic FD majority-vote repair with confidence threshold & `"empty"` exclusion, generic numeric-with-unit or date/phone standardization gated by column format dominance >= 80%).
2. NEVER hardcode dataset names, specific column names (like `beer_name`, `hospitalname`, `sched_dep_time`), or specific cell value mappings! Express conditions strictly via general column/table features (`has_fd`, `low_card_categorical`, `free_text_high_card`, `numeric_with_unit`, `datetime_like`, `phone_like`, `numeric`).
3. NEVER propose trivial contract-restatement memories (like "check row count before return" — that is already in the mandatory contract!). Focus on ACTUAL cleaning strategy and false-edit prevention.
4. Every memory MUST have a concrete `contraindications` field and structured `trigger_features`.
5. Output ONLY a valid JSON array (no markdown outside the JSON array)."""


MEMORY_EXTRACT_USER_TMPL = """Analyze the following historical Learning-Set execution traces and column-level repair diagnostics:

{traces_summary}

Return a JSON array of 2 to 4 candidate memories. Each object MUST follow this exact schema:
{{
  "memory_type": "GUARDRAIL" | "SKILL",
  "title": "Short descriptive title (<= 20 Chinese chars or <= 8 English words)",
  "trigger_features": {{
    "requires_fd": true | false,
    "target_col_kinds": ["low_card_categorical" | "numeric_with_unit" | "datetime_like" | "phone_like" | "free_text_high_card" | "numeric" | "medium_card_text"],
    "error_types": ["T", "MV", "FI", "VAD"],
    "exclude_when_only_kinds": []
  }},
  "condition": "Precise domain-independent condition describing WHEN to apply this memory",
  "contraindications": "Explicit boundary describing WHEN NOT to apply this memory (mandatory)",
  "recommended_action": "Clear, actionable cleaning strategy or safety guard",
  "code_template": "For SKILL: concise generic Python helper function (<=35 lines, NO hardcoded column names, NO blocked imports). For GUARDRAIL: empty string or tiny 3-5 line guard pattern.",
  "max_change_ratio_hint": 0.15,
  "evidence": "Concrete summary citing which runs & column repair/false-edit patterns motivated this memory",
  "source_run_ids": ["exact_run_id_1", "..."]
}}"""


MEMORY_EVOLVE_SYSTEM = """You are an independent Memory Evolution & Safety Governance Agent.
You inspect currently ACTIVE memories alongside NEW execution feedback traces (especially runs that suffered high false edits / low precision / negative or degraded EDR on new tasks or higher error rates).

Your job: determine whether any ACTIVE memory is over-generalized, caused or failed to prevent false edits, or needs a sharper contraindication / skill bugfix / retirement.

STRICT RULES:
1. Only cite completed, validly scored runs (`status=ok`, `score_ok=true`) as `evidence_run_ids`. NEVER cite crashed runs.
2. Allowed operations per memory:
   - `KEEP`: memory performed safely and accurately; no change needed.
   - `NARROW`: restrict `condition` and/or `trigger_features` when the memory fired on inappropriate columns/tables.
   - `ADD_CONTRAINDICATION`: append concrete negative boundaries or tighten `max_change_ratio_hint` when false edits occurred.
   - `PATCH_SKILL`: fix logic flaws or add safety guards inside a SKILL's `recommended_action` / `code_template`.
   - `RETIRE`: retire a memory that consistently harms precision/EDR across feedback runs.
3. NEVER hardcode dataset-specific column names.
4. Output ONLY a valid JSON array of proposal objects."""


MEMORY_EVOLVE_USER_TMPL = """Currently ACTIVE memories:
{active_memories_json}

New feedback traces (including per-column correctly_repaired vs incorrectly_repaired [false edits]):
{feedback_traces_summary}

For each ACTIVE memory, output a JSON object in a JSON array:
{{
  "memory_id": "mem_...",
  "operation": "KEEP" | "NARROW" | "ADD_CONTRAINDICATION" | "PATCH_SKILL" | "RETIRE",
  "new_condition": null or "updated condition string",
  "new_trigger_features": null or {{"requires_fd": ..., "target_col_kinds": [...], "exclude_when_only_kinds": [...]}},
  "new_contraindications": null or "additional or revised contraindication string",
  "new_recommended_action": null or "updated action",
  "new_code_template": null or "updated generic Python template",
  "new_max_change_ratio_hint": null or 0.10,
  "reason": "Clear causal explanation referencing column-level false edits / metrics",
  "evidence_run_ids": ["exact_run_id_1", "..."]
}}"""
