"""Centralized versioned prompts (Tiered Authority, ZERO domain hints for MemoryAgent, CEGAR Refinement)."""
from __future__ import annotations

CONTRACT_VERSION = "contract_v1_clean_native"

# Tier 1: Mandatory Benchmark Contract (shared identically by Groups A, B, and C).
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
The following GUARDRAIL and SKILL memories were extracted from past independent tasks and verified by an independent validator.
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


# ---- Zero-Domain-Hint Contrastive Extraction Prompts ----
# Deliberately tells MemoryAgent ONLY the objective evaluation & compliance rules (how the validator scores),
# with ZERO hints about which domain algorithms or heuristics to invent.
MEMORY_EXTRACT_SYSTEM = """You are an independent offline Memory Agent for a self-evolving data cleaning system.
You will be given CONTRASTIVE PAIRS (Best vs. Worst runs on the same historical learning tables), including their full code, AST operator differences, and official per-column repair counts (correctly_repaired TP, incorrectly_repaired FP [false edits], and unrepaired errors).

Your objective: inductively discover 2 to 3 HIGH-VALUE, CROSS-TASK TRANSFERABLE memories focused on the requested quality dimension.

OBJECTIVE VALIDATOR RULES (your candidates will be tested against an independent validation set):
1. Compliance Gate:
   - `memory_type` must be `"GUARDRAIL"` (safety boundary / false-edit prevention) or `"SKILL"` (reusable generic Python cleaning helper function <= 35 lines).
   - NEVER suggest dropping rows/columns, renaming columns, reordering rows, or importing blocked modules (`os`/`sys`/`subprocess`/`pathlib`/`socket`/`requests`).
   - NEVER hardcode ANY dataset name, specific business column name, or concrete cell-value dictionary. Express applicability strictly via generic table/column metadata (`has_fd`, `low_card_categorical`, `medium_card_text`, `free_text_high_card`, `numeric`, `numeric_with_unit`, `datetime_like`, `phone_like`).
   - NEVER write trivial contract-restatement memories (like "check row count before returning").
   - Every memory MUST provide concrete `trigger_features` and explicit `contraindications`.
2. Independent Replay Gate:
   - Each candidate will be paired against a no-memory baseline on matched unseen validation tables.
   - To be ACCEPTED, a candidate must avoid degrading EDR (`mean_ΔEDR >= -0.005`), avoid degrading Precision (`mean_ΔPrecision >= -0.015`), avoid increasing false edits (`mean_ΔFalseEdits <= +25`), and produce verifiable code adoption.
3. Deduplication:
   - Do NOT repeat or duplicate any already-existing active memories listed in the prompt.

Output ONLY a valid JSON array (no markdown text outside the JSON array)."""


MEMORY_EXTRACT_USER_TMPL = """Focus quality aspect for this extraction pass: **{aspect_name}** ({aspect_desc})

Already existing memories (DO NOT duplicate these):
{existing_memories}

Contrastive Learning Pairs (Best vs. Worst runs on the same tasks):
{contrastive_summary}

Induce 2 to 3 distinct, transferable candidate memories (include at least one SKILL if the contrastive evidence supports a concrete reusable cleaning pattern, and at least one GUARDRAIL if the evidence exposes a recurring false-edit pattern).
Each JSON object MUST follow this schema:
{{
  "memory_type": "GUARDRAIL" | "SKILL",
  "title": "Short descriptive title (<= 20 Chinese chars)",
  "trigger_features": {{
    "requires_fd": true | false,
    "target_col_kinds": ["low_card_categorical" | "medium_card_text" | "free_text_high_card" | "numeric" | "numeric_with_unit" | "datetime_like" | "phone_like"],
    "error_types": ["T", "MV", "FI", "VAD"],
    "exclude_when_only_kinds": []
  }},
  "condition": "Precise domain-independent condition describing WHEN to apply",
  "contraindications": "Explicit boundary describing WHEN NOT to apply (mandatory)",
  "recommended_action": "Clear, actionable cleaning strategy or safety guard",
  "code_template": "For SKILL: clean generic Python helper function (<= 35 lines, NO hardcoded column names, NO .dropna()/.drop_duplicates()/.rename(), NO blocked imports). For GUARDRAIL: empty string or concise 3-8 line guard snippet.",
  "max_change_ratio_hint": 0.15,
  "evidence": "Specific causal contrast citing Best vs. Worst run_ids and column TP/FP differences",
  "source_run_ids": ["exact_run_id_1", "..."]
}}"""


# ---- CEGAR: Validation-Guided Autonomous Self-Refinement Prompts ----
MEMORY_REFINE_SYSTEM = """You are the Memory Agent performing Counterexample-Guided Abstraction Refinement (CEGAR).
A candidate memory you proposed FAILED the independent Memory Validator gate (either static compliance or paired replay on the Validation Set).

You are given:
1. The candidate memory JSON;
2. The exact Validator decision and failure diagnostics (including Base vs. Candidate per-column TP, FP [false edits], and unrepaired counts on the validation tasks, plus the code generated when your memory was injected).

Your job: diagnose WHY the candidate failed validation and decide ONE of two actions:
- `"REFINE"`: Produce a concrete, improved version of the memory that directly fixes the observed failure mode (e.g., fix compliance violation, narrow `trigger_features`/`condition`, adjust overly-strict or overly-loose thresholds/budgets, add missing contraindication, or fix a bug in `code_template`).
- `"ABANDON"`: If the underlying hypothesis is fundamentally harmful or non-transferable, honestly abandon it.

RULES:
- NEVER hardcode dataset/column names.
- Output ONLY a single valid JSON object."""


MEMORY_REFINE_USER_TMPL = """Failed candidate memory:
{candidate_json}

Validator outcome:
- Decision: {decision}
- Summary: {note}

Validation-Set Base vs. Candidate Diagnostics:
{pair_diagnostics}

Return a single JSON object:
{{
  "action": "REFINE" | "ABANDON",
  "diagnosis": "Concrete root-cause explanation of why validation failed",
  "refined_memory": null or {{
    "memory_type": "GUARDRAIL" | "SKILL",
    "title": "...",
    "trigger_features": {{...}},
    "condition": "...",
    "contraindications": "...",
    "recommended_action": "...",
    "code_template": "...",
    "max_change_ratio_hint": 0.15,
    "evidence": "..."
  }}
}}"""


# ---- Feedback Evolution Prompts ----
MEMORY_EVOLVE_SYSTEM = """You are an independent Memory Evolution & Safety Governance Agent.
You inspect currently ACTIVE memories alongside NEW execution feedback traces (from completed, validly scored runs on new higher-error tasks).

Determine whether any ACTIVE memory is over-generalized, failed to prevent false edits, or needs a sharper contraindication / skill fix / retirement.

STRICT RULES:
1. Only cite completed, validly scored runs (`status=ok`, `score_ok=true`) as `evidence_run_ids`. NEVER cite crashed runs.
2. Allowed operations per memory: `KEEP`, `NARROW`, `ADD_CONTRAINDICATION`, `PATCH_SKILL`, `RETIRE`.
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
