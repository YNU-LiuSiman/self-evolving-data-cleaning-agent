# 系统架构设计：安全可控的跨任务记忆自进化数据清洗 Agent

> 本架构针对「大数据分析及安全」场景设计，核心回答五个工程与答辩问题：**总体双闭环架构、三层存储形式、三阶段混合检索、四层权威隔离上下文注入、零信任验证与反例驱动演化**。

---

## 1. 总体双闭环与读写分离架构

参考 **CoALA**、**Reflexion**、**ExpeL** 与 **Voyager / AWM**，系统采用**执行者与记忆治理者彻底解耦（最小权限原则）**的设计：

```mermaid
flowchart TB
    subgraph Online["在线执行闭环（独立沙箱）"]
        Task["脏表 + Benchmark 契约"] --> Profiler["只读脏表特征画像器<br/>(零真值泄漏)"]
        Profiler --> Retriever["Memory Retriever<br/>三阶段混合漏斗"]
        Store[("L2 SQLite 正式记忆库<br/>版本化 + Embedding 缓存")] --> Retriever
        Retriever --> Injector["Memory Injector<br/>四层权威隔离"]
        Task --> Injector
        Injector --> Cleaner["Cleaning Agent<br/>(ai-data-science-team)"]
        Cleaner --> Sandbox["子进程受控沙箱"]
        Sandbox --> Eval["UniClean 官方评分器<br/>+ 按列 TP/FP/TN 诊断"]
        Sandbox --> Trace["L1 Trace Collector (JSONL)"]
        Eval --> Trace
        Retriever --> Trace
    end

    subgraph Offline["离线自进化治理闭环（零信任门禁）"]
        Trace --> MemAgent["独立 Memory Agent<br/>(提炼 GUARDRAIL & SKILL / 演化提案)"]
        MemAgent --> Validator["Memory Validator<br/>合规+防硬编码+特征匹配成对回放"]
        Validator -- "ACCEPT" --> Updater["Memory Updater<br/>Append-only 版本演化 / RETIRE"]
        Validator -- "REJECT / CONFLICT" --> Audit[("验证与事件审计表")]
        Updater --> Store
        Updater --> Audit
    end
```

### 核心安全设计原则
1. **读写分离**：`CleaningAgent` 仅拥有对正式记忆库的只读权限，防止单次局部过拟合直接污染长期记忆。
2. **空库起步，禁止人工清洗全家桶**：正式记忆库初始完全为空；基线组（A 组）仅获得 Benchmark 契约，不预置人工打包的 `default_clean` 黑盒，确保实验真实测量“Agent 自主学习与演化”的边际价值。
3. **无静默兜底**：沙箱执行或代码生成失败如实记入失败率，绝不用启发式规则伪装 `status=ok`，更严禁将框架异常作为反例喂给记忆演化模块。

---

## 2. 记忆表示与三层异构存储

### 2.1 三层存储分工

| 层级 | 认知对应 | 实现技术 | 存储内容 | 选型依据与取舍 |
|---|---|---|---|---|
| **L1 审计轨迹层** | 情景记忆 (Episodic) | **JSONL** (`data/traces/*.jsonl`) | Prompt Hash、表特征、检索明细、生成代码、AST 特征、三级采纳证据、官方指标、列级 TP/FP/TN、Token/耗时 | 追加写不可篡改，满足安全审计溯源与离线批量分析 |
| **L2 正式记忆库** | 语义 & 程序性记忆 | **SQLite** (`data/memories/memory.sqlite`) | `memories`（`(memory_id, version)` 复合主键）、`memory_events`、`validation_logs`、`retrieval_logs`、`embedding_cache` | 规模在 $10^1\text{–}10^3$ 条，SQLite 零部署、ACID 事务、支持**结构化 SQL 硬过滤**、**append-only 版本管理**与**静态快照（B 组冻结 v1）**；规避了纯向量库难以强制执行状态机和禁忌过滤的缺陷 |
| **L3 语义向量缓存** | 稠密语义索引 | **SQLite `embedding_cache` + 内存 BM25** | OpenAI `text-embedding-3-small` 向量按文本 SHA256 持久化缓存 | 每条记忆文本仅调用 1 次 Embedding API，零重复开销；离线单测或网络异常时自动无缝降级为字符 3-gram 余弦相似度 |

### 2.2 双类型记忆载体（`GUARDRAIL` + `SKILL`）

- **`GUARDRAIL`（安全护栏与决策边界）**：约束高风险操作以保护数据完整性（例如：高基数自由文本列禁止近似编辑距离归并、FD 投票必须排除 `"empty"` 占位符、单列改动比例上限熔断）。
- **`SKILL`（程序性微技能）**：Memory Agent 从成功轨迹中抽象出的**通用 Python 清洗代码原语**（经静态扫描严格禁止硬编码特定数据集的列名或常量值）+ 适用前置特征 + 禁忌说明。

---

## 3. 三阶段混合检索漏斗（`project/memory/retriever.py`）

为防止普通 RAG 的“跨表误召回引发大规模误改”，采用三阶段过滤排序：

1. **Stage 1：结构化特征硬门控（Hard Gate）**
   - 从脏表提取只读特征：`has_fd`、各列类型分布（`numeric`、`numeric_with_unit`、`datetime_like`、`phone_like`、`low_card_categorical`、`free_text_high_card`）、非标准缺失字面量；
   - 强制剔除非 `ACTIVE` 记忆（如 `RETIRED`/`REJECTED`/`SUPERSEDED`）以及前置特征不匹配的记忆（如无 FD 规则的表直接拦截 `requires_fd=True` 的记忆）。
2. **Stage 2：四信号混合排序（Hybrid Scoring）**
   $$\text{Score}(m, q) = 0.35 \cdot \text{FeatureOverlap}(m, q) + 0.30 \cdot \text{BM25}(m, q) + 0.15 \cdot \text{SemanticSim}(m, q) + 0.20 \cdot \text{TrustScore}(m)$$
   - `SemanticSim` 优先使用缓存的 `text-embedding-3-small` 稠密向量余弦相似度，离线/异常时自动回退至字符 3-gram 余弦相似度；
   - `TrustScore` 综合验证置信度与历史正负反馈，对曾引发误改的记忆施加衰减惩罚。
3. **Stage 3：禁忌校验 + 预算截断 + 审计留痕**
   - 硬限制 `top_k ≤ 4` 且总注入字符 `≤ 3600`（约 ≤ 1200 tokens），优先保留最高分 `GUARDRAIL` 守卫数据安全；
   - 所有候选得分、入选与淘汰原因全量落盘 `retrieval_logs`。

---

## 4. 四层权威隔离上下文注入与三级采纳验证（`project/memory/injector.py`）

1. **四层权威隔离**：
   - **Tier 1 `<benchmark_contract>`**（最高优先级，强制遵守，所有实验组一致）
   - **Tier 2 `<dirty_table_profile>`**（只读脏表画像与 FD 规则，严格截断在 3400 字符内）
   - **Tier 3 `<verified_memories>`**（仅 B/C 组注入，显式声明为“建议而非强制规则”，附带 `WHEN TO USE` / `WHEN NOT TO USE` / 改动预算提示 / 历史证据）
   - **Tier 4 `<observability_protocol>`**（要求在生成函数顶部声明 `# MEM_DECISION <id>: ADOPTED(...) / SKIPPED(...)`）
2. **三级因果采纳检测（拒绝“写注释就算用过”）**：
   - Level 1：代码顶部显式决策声明（`ADOPTED` / `SKIPPED`）；
   - Level 2：**AST 静态特征扫描**（检测 `groupby`、`"empty"` 过滤、改动比例预算守卫、基数/长度检查、正则/日期解析或 SKILL 辅助函数复用）；
   - Level 3：同任务 A 组 vs B/C 组的**实际修改单元格集合与列级误改分布对比**。

---

## 5. 零信任验证门禁与反例驱动演化

- **Memory Validator（`project/memory/validator.py`）**：
  1. 静态合规 + 防硬编码扫描（拒绝删行/删列/硬编码数据集列名/缺失禁忌/危险 import）；
  2. 证据溯源校验（`source_run_ids` 必须存在且包含成功运行）；
  3. **特征匹配的独立多任务成对回放**（遍历匹配验证任务，`A vs A+m` 多轮成对回放），设置预注册三指标门禁：**ΔEDR**、**ΔPrecision**、**误改增幅（ΔFalseEdits）安全上限**与**真实采纳证据**。
- **Memory Updater（`project/memory/updater.py`）**：
  - 严格拒绝框架崩溃轨迹作为反例，只接受完整评分（`status=ok` 且 `score_ok=True`）的真实误改/退化轨迹；
  - 支持 `NARROW`、`ADD_CONTRAINDICATION`、`PATCH_SKILL`、`RETIRE` 四种演化操作，所有旧版本置为 `SUPERSEDED` 永久留档供审计回滚。
