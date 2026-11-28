# Memory Lifecycle & Audit Trail

Stats: `{'total_lineages': 6, 'total_versions': 10, 'active': 4, 'candidate': 1, 'rejected': 1, 'retired': 0, 'by_type_active': {'GUARDRAIL': 3, 'SKILL': 1}}`

## All Memory Versions

| memory_id | v | type | status | conf | retr | adopt | title | condition | contraindications |
|---|---|---|---|---|---|---|---|---|---|
| `mem_63e99b1f56` | v1 | GUARDRAIL | ACTIVE | 0.90 | 13 | 13 | 异构列禁破坏性抽取 | When cleaning heterogeneous value/unit or free-text columns and the proposed act | Do not apply this guard when a column is already known to be a single canonical  |
| `mem_9162be1bf4` | v1 | SKILL | SUPERSEDED | 0.25 | 0 | 0 | 保守相似拼写归并 | When a low/medium-cardinality text column contains rare spelling variants of a m | Do not apply to free_text_high_card, identifiers, numeric/unit/datetime/phone co |
| `mem_9162be1bf4` | v2 | SKILL | CANDIDATE | 0.45 | 0 | 0 | 保守相似拼写归并（稀有变体→强主导规范值） | Apply ONLY as an additive merge on top of the existing cleaning: in a low/medium | Do NOT apply to free_text_high_card, identifiers, numeric/unit/datetime/phone co |
| `mem_aa1784cabf` | v1 | SKILL | SUPERSEDED | 0.90 | 21 | 14 | FD分组众数仅补缺失 | When a table exposes FD-like key groups and a target column contains explicit mi | Do not use on free_text_high_card, continuous numeric, numeric_with_unit, or dat |
| `mem_aa1784cabf` | v2 | SKILL | ACTIVE | 0.85 | 21 | 14 | FD分组众数仅补缺失 | When a table exposes a strictly-validated FD-like key group and a LOW-cardinalit | Do not apply to medium_card_text or otherwise higher-cardinality targets: within |
| `mem_c9ce7aef76` | v1 | GUARDRAIL | SUPERSEDED | 0.90 | 15 | 9 | 类别别名仅映射已知值 | When standardizing categorical or short-text columns through case folding, spell | Do not apply to free-text/high-cardinality text or identifiers; do not use a glo |
| `mem_c9ce7aef76` | v2 | GUARDRAIL | ACTIVE | 0.85 | 9 | 4 | 类别别名仅映射已知值 | When standardizing categorical or short-text columns through case folding, spell | Do not apply to free-text/high-cardinality text or identifiers; do not use a glo |
| `mem_d842d77239` | v1 | GUARDRAIL | SUPERSEDED | 0.25 | 0 | 0 | 时间列保形不重排 | When cleaning datetime_like columns without an explicit target canonical schema, | Do not apply when the task explicitly requires a single documented datetime outp |
| `mem_d842d77239` | v2 | GUARDRAIL | REJECTED | 0.25 | 0 | 0 | 时间列只做无害规范化（可解析+幂等才改） | When repairing datetime_like columns whose values appear in more than one textua | Do not rewrite a value when it fails to parse unambiguously, when parsing would  |
| `mem_ef7467c8b3` | v1 | GUARDRAIL | ACTIVE | 0.90 | 1 | 1 | 解析失败保留原值 | When standardizing a typed/format column by regex extraction, casting, or patter | Do not apply when the original cell is an explicit missing sentinel, when the wh |

## Validation Logs

| ts | memory_id | v | decision | ΔEDR | ΔPrec | ΔFalseEdits | note |
|---|---|---|---|---|---|---|---|
| 2026-11-28T02:07:14Z | `mem_aa1784cabf` | v1 | **ACCEPT** | 3.7355 | 0.4800 | -718.5 | tasks=['hospital_0.5', 'beers_0.5'] pairs=2 mean_ΔEDR=+3.7355 mean_ΔPrec=+0.4800 mean_ΔFalseEdits=-718.5 adopted=2/2 |
| 2026-11-28T02:08:49Z | `mem_63e99b1f56` | v1 | **ACCEPT** | 4.5342 | 0.4360 | -778.5 | tasks=['hospital_0.5', 'beers_0.5'] pairs=4 mean_ΔEDR=+4.5342 mean_ΔPrec=+0.4360 mean_ΔFalseEdits=-778.5 adopted=3/4 |
| 2026-11-28T02:10:04Z | `mem_d842d77239` | v1 | **CONFLICT** | 0.1098 | -0.1863 | -38.0 | tasks=['flights_0.5'] pairs=2 mean_ΔEDR=+0.1098 mean_ΔPrec=-0.1863 mean_ΔFalseEdits=-38.0 adopted=2/2 |
| 2026-11-28T02:10:19Z | `mem_d842d77239` | v2 | **REJECT** | N/A | N/A | N/A | evidence_failed: referenced non-existent runs: ['validation_B_flights_0.5_r1_val_cand_mem_d842d77239_v1_20261128_100931_6ff93a', 'validation_B_flights_0.5_r2_val_cand_mem_d842d77239_v1_20261128_100931_4c1567'] |
| 2026-11-28T02:12:21Z | `mem_ef7467c8b3` | v1 | **ACCEPT** | 2.0705 | 0.2772 | -372.8 | tasks=['hospital_0.5', 'flights_0.5'] pairs=4 mean_ΔEDR=+2.0705 mean_ΔPrec=+0.2772 mean_ΔFalseEdits=-372.8 adopted=4/4 |
| 2026-11-28T02:14:02Z | `mem_c9ce7aef76` | v1 | **ACCEPT** | 4.4901 | 0.3015 | -753.5 | tasks=['hospital_0.5', 'flights_0.5'] pairs=4 mean_ΔEDR=+4.4901 mean_ΔPrec=+0.3015 mean_ΔFalseEdits=-753.5 adopted=3/4 |
| 2026-11-28T02:16:39Z | `mem_9162be1bf4` | v1 | **CONFLICT** | -3.0410 | 0.0251 | 265.7 | tasks=['hospital_0.5', 'flights_0.5'] pairs=3 mean_ΔEDR=-3.0410 mean_ΔPrec=+0.0251 mean_ΔFalseEdits=+265.7 adopted=2/3 |
| 2026-11-28T02:17:09Z | `mem_9162be1bf4` | v2 | **REJECT** | N/A | N/A | N/A | evidence_failed: referenced non-existent runs: ['validation_B_hospital_0.5_r2_val_cand_mem_9162be1bf4_v1_20261128_101403_3dfbbf', 'validation_B_flights_0.5_r1_val_cand_mem_9162be1bf4_v1_20261128_101403_78eff7', 'validation_B_flights_0.5_r2_val_cand_mem_9162be1bf4_v1_20261128_101403_270040'] |
| 2026-11-28T02:19:41Z | `mem_d842d77239` | v2 | **CONFLICT** | -0.2538 | 0.0627 | 14.5 | tasks=['flights_0.5'] pairs=2 mean_ΔEDR=-0.2538 mean_ΔPrec=+0.0627 mean_ΔFalseEdits=+14.5 adopted=2/2 |
| 2026-11-28T02:22:04Z | `mem_9162be1bf4` | v2 | **NEED_MORE_EVIDENCE** | -0.0327 | -0.0292 | 28.5 | tasks=['hospital_0.5', 'flights_0.5'] pairs=4 mean_ΔEDR=-0.0327 mean_ΔPrec=-0.0292 mean_ΔFalseEdits=+28.5 adopted=1/4 |

## Evolution & Status Events

| ts | memory_id | v | event | detail |
|---|---|---|---|---|
| 2026-11-28T02:03:14Z | `mem_aa1784cabf` | v1 | EXTRACTED | [Dependency & Missing-Value Repair (VAD / MV)] SKILL: FD分组众数仅补缺失 |
| 2026-11-28T02:07:14Z | `mem_aa1784cabf` | v1 | STATUS->ACTIVE | tasks=['hospital_0.5', 'beers_0.5'] pairs=2 mean_ΔEDR=+3.7355 mean_ΔPrec=+0.4800 mean_ΔFalseEdits=-718.5 adopted=2/2 |
| 2026-11-28T02:07:14Z | `mem_63e99b1f56` | v1 | EXTRACTED | [Dependency & Missing-Value Repair (VAD / MV)] GUARDRAIL: 异构列禁破坏性抽取 |
| 2026-11-28T02:08:49Z | `mem_63e99b1f56` | v1 | STATUS->ACTIVE | tasks=['hospital_0.5', 'beers_0.5'] pairs=4 mean_ΔEDR=+4.5342 mean_ΔPrec=+0.4360 mean_ΔFalseEdits=-778.5 adopted=3/4 |
| 2026-11-28T02:08:49Z | `mem_d842d77239` | v1 | EXTRACTED | [Dependency & Missing-Value Repair (VAD / MV)] GUARDRAIL: 时间列保形不重排 |
| 2026-11-28T02:10:04Z | `mem_d842d77239` | v1 | STATUS->REJECTED | tasks=['flights_0.5'] pairs=2 mean_ΔEDR=+0.1098 mean_ΔPrec=-0.1863 mean_ΔFalseEdits=-38.0 adopted=2/2 |
| 2026-11-28T02:10:19Z | `mem_d842d77239` | v2 | CEGAR_REFINED | The guardrail is directionally right about the failure it was derived from (the 'worst' original run rewrote time string |
| 2026-11-28T02:10:19Z | `mem_d842d77239` | v2 | STATUS->REJECTED | evidence_failed: referenced non-existent runs: ['validation_B_flights_0.5_r1_val_cand_mem_d842d77239_v1_20261128_100931_ |
| 2026-11-28T02:10:52Z | `mem_ef7467c8b3` | v1 | EXTRACTED | [Format Standardization & Text Safety (FI / T)] GUARDRAIL: 解析失败保留原值 |
| 2026-11-28T02:12:21Z | `mem_ef7467c8b3` | v1 | STATUS->ACTIVE | tasks=['hospital_0.5', 'flights_0.5'] pairs=4 mean_ΔEDR=+2.0705 mean_ΔPrec=+0.2772 mean_ΔFalseEdits=-372.8 adopted=4/4 |
| 2026-11-28T02:12:21Z | `mem_c9ce7aef76` | v1 | EXTRACTED | [Format Standardization & Text Safety (FI / T)] GUARDRAIL: 类别别名仅映射已知值 |
| 2026-11-28T02:14:02Z | `mem_c9ce7aef76` | v1 | STATUS->ACTIVE | tasks=['hospital_0.5', 'flights_0.5'] pairs=4 mean_ΔEDR=+4.4901 mean_ΔPrec=+0.3015 mean_ΔFalseEdits=-753.5 adopted=3/4 |
| 2026-11-28T02:14:02Z | `mem_9162be1bf4` | v1 | EXTRACTED | [Format Standardization & Text Safety (FI / T)] SKILL: 保守相似拼写归并 |
| 2026-11-28T02:16:39Z | `mem_9162be1bf4` | v1 | STATUS->REJECTED | tasks=['hospital_0.5', 'flights_0.5'] pairs=3 mean_ΔEDR=-3.0410 mean_ΔPrec=+0.0251 mean_ΔFalseEdits=+265.7 adopted=2/3 |
| 2026-11-28T02:17:09Z | `mem_9162be1bf4` | v2 | CEGAR_REFINED | The core hypothesis (conservative similarity merge of rare spelling variants) is NOT fundamentally harmful: on hospital_ |
| 2026-11-28T02:17:09Z | `mem_9162be1bf4` | v2 | STATUS->REJECTED | evidence_failed: referenced non-existent runs: ['validation_B_hospital_0.5_r2_val_cand_mem_9162be1bf4_v1_20261128_101403 |
| 2026-11-28T02:19:41Z | `mem_d842d77239` | v2 | STATUS->REJECTED | tasks=['flights_0.5'] pairs=2 mean_ΔEDR=-0.2538 mean_ΔPrec=+0.0627 mean_ΔFalseEdits=+14.5 adopted=2/2 |
| 2026-11-28T02:22:04Z | `mem_9162be1bf4` | v2 | STATUS->CANDIDATE | tasks=['hospital_0.5', 'flights_0.5'] pairs=4 mean_ΔEDR=-0.0327 mean_ΔPrec=-0.0292 mean_ΔFalseEdits=+28.5 adopted=1/4 |
| 2026-11-28T02:30:14Z | `mem_aa1784cabf` | v2 | NARROW | Adopted skill produced low per-column precision on medium-cardinality text: beers_2 had one medium_card_text column with |
| 2026-11-28T02:30:14Z | `mem_c9ce7aef76` | v2 | ADD_CONTRAINDICATION | Alias-map guard performed excellently on flights_2 (Precision=0.83, FP=8 across datetime/category cols) and soccer1k_2 ( |