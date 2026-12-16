export interface PlanetItem {
  id: string;
  kind: 'public_api' | 'benchmark' | 'uploaded';
  constellation: 'finance' | 'earth' | 'science' | 'culture' | 'benchmark';
  constellation_label: string;
  title: string;
  subtitle: string;
  provider: string;
  url?: string;
  chart_type: 'kline' | 'finance_bar' | 'timeseries' | 'geo_bubble' | 'trend_scatter' | 'radar_media' | 'benchmark_bar';
  accent: 'amber' | 'sky' | 'indigo' | 'violet' | 'emerald' | 'rose';
  orbit: { ring: number; angle: number };
  raw_traps: string[];
  shared_memory_tags: string[];
}

export interface ConstellationMeta {
  id: string;
  label: string;
  accent: string;
  desc: string;
}

export interface RawHealthAudit {
  health_score: number;
  total_cells: number;
  missing_cells: number;
  html_cells: number;
  unix_ts_cells: number;
  trailing_zero_cells: number;
  mixed_unit_cells: number;
  issues: Array<{ code: string; label: string; count: number; severity: string }>;
}

export interface PlanetFetchResponse {
  planet: PlanetItem;
  fetch_status: 'LIVE' | 'SNAPSHOT' | 'BENCHMARK' | 'UPLOADED';
  fetched_at: string;
  latency_ms: number;
  columns: string[];
  rows: Array<Record<string, string>>;
  total_rows: number;
  table_features: TableFeatures;
  health: RawHealthAudit;
}

export interface TableFeatures {
  task_id: string;
  dataset: string;
  rows: number;
  cols: number;
  has_fd: boolean;
  fd_count: number;
  error_types: string[];
  col_kinds: Record<string, string>;
  present_col_kinds: string[];
  kind_counts: Record<string, number>;
  missing_col_count: number;
  special_missing_tokens: string[];
  query_text: string;
}

export interface RetrievalPayload {
  mode: string;
  pool_size: number;
  selected: Array<{
    memory_id: string;
    version: number;
    memory_type: 'GUARDRAIL' | 'SKILL' | 'PREFERENCE';
    title: string;
    confidence: number;
    trigger_features?: Record<string, unknown>;
  }>;
  candidates_scored: Array<{
    memory_id: string;
    version: number;
    type: string;
    title: string;
    total: number;
    feature: number;
    bm25: number;
    semantic: number;
    trust: number;
  }>;
  filtered_out: Array<{
    memory_id: string;
    version: number;
    title?: string;
    type?: string;
    reason: string;
  }>;
}

export interface CellDiff {
  row_idx: number;
  row_key: string;
  col: string;
  old: string;
  new: string;
}

export interface RunSnapshot {
  run_id: string;
  source: string;
  ts: string;
  task_id: string;
  dataset: string;
  group: string;
  status: string;
  elapsed_s: number;
  tokens?: { total_tokens?: number; prompt_tokens?: number; completion_tokens?: number };
  model?: string;
  table_features: TableFeatures;
  fd_rules?: string;
  retrieval: RetrievalPayload;
  reasoning_text?: string;
  code_passes?: Array<{ pass: number; code: string }>;
  code: string;
  ast_features?: { ops?: Record<string, boolean>; imports?: string[] };
  memory_adoption?: Record<
    string,
    {
      version?: number;
      type?: string;
      declared?: string;
      declared_detail?: string;
      code_signals?: string[];
      adopted?: boolean;
    }
  >;
  invariants?: {
    rows_in: number;
    rows_out: number;
    cols_equal: boolean;
    index_equal: boolean;
    structure_ok: boolean;
  };
  error?: string | null;
  diff: {
    total_changed: number;
    by_column: Record<string, number>;
    cell_diffs: CellDiff[];
    changed_row_indices: number[];
  };
  protected_cols?: Array<{ col: string; kind: string }>;
  metrics?: {
    edr?: number;
    accuracy?: number;
    recall?: number;
    f1_score?: number;
  } | null;
  column_diagnostics?: {
    total_tp?: number;
    total_fp?: number;
    total_should_repair?: number;
    columns?: Record<string, { correctly_repaired: number; incorrectly_repaired: number; unrepaired: number }>;
  } | null;
  rows_before_preview: Array<Record<string, string>>;
  rows_after_preview: Array<Record<string, string>>;
  columns: string[];
  cleaned_csv_path?: string | null;
}

export interface HistorySummary {
  run_id: string;
  source: string;
  ts: string;
  task_id: string;
  group: string;
  status: string;
  changed_cells: number;
  edr: number | null;
  precision: number | null;
  false_edits: number | null;
  memories: string[];
  elapsed_s: number;
  model?: string;
}

export interface MemoryItem {
  memory_id: string;
  version: number;
  parent_version: number | null;
  memory_type: 'GUARDRAIL' | 'SKILL' | 'PREFERENCE';
  status: 'ACTIVE' | 'CANDIDATE' | 'SUPERSEDED' | 'RETIRED' | 'REJECTED';
  title: string;
  trigger_features: Record<string, unknown>;
  condition: string;
  contraindications: string;
  recommended_action: string;
  code_template: string;
  max_change_ratio_hint: number;
  evidence: string;
  source_run_ids: string[];
  validation_evidence: Record<string, unknown>;
  confidence: number;
  retrieved_count: number;
  adopted_count: number;
  helped_count: number;
  harmed_count: number;
  created_at: string;
  updated_at: string;
  checksum?: string;
  trust_meta?: {
    tier: string;
    label: string;
    color: string;
    verified: boolean;
  };
  versions?: MemoryItem[];
  events?: Array<{ id: number; ts: string; version: number; event: string; detail: string }>;
  validations?: Array<{
    id: number;
    ts: string;
    version: number;
    decision: string;
    delta_edr: number | null;
    delta_precision: number | null;
    delta_false_edits: number | null;
    note: string;
  }>;
}

export interface SecurityAlertPayload {
  ts: string;
  scenario_id?: string;
  category?: string;
  severity: string;
  intercepted?: boolean;
  title: string;
  gate: string;
  reason?: string;
  memory_id?: string;
  claimed_confidence?: number;
  enforced_confidence?: number;
  verdict?: string;
  injected_cell?: string;
  code?: string;
  code_excerpt?: string;
  ast_violations?: Array<{ line: number; rule: string; detail: string }>;
  sandbox_blocked?: boolean;
  sandbox_stderr?: string[];
  invariant_check?: Record<string, unknown>;
  stages?: Array<{ gate: string; passed: boolean; status: string; detail: string }>;
  gate3?: {
    mode?: string;
    source_real_log?: string;
    decision?: string;
    delta_edr?: number;
    delta_precision?: number;
    delta_false_edits?: number;
    flights_0_5_explosion_fp?: number;
    note?: string;
    victim_columns?: Array<{ col_kind: string; extra_fp: number }>;
  };
  impact?: Record<string, unknown>;
}
