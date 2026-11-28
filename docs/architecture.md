# 系统架构设计（v2）：零人工提示 + CEGAR 验证精炼的跨任务记忆自进化数据清洗 Agent

> 本架构针对「大数据分析及安全」场景设计，完整覆盖答辩核心维度：**总体双闭环与读写分离、三层异构存储、三阶段混合检索漏斗、四层权威隔离上下文注入、无人工提示的对比反思（Contrastive Pair Mining）与验证驱动自主精炼（CEGAR）**。

---

## 1. 总体双闭环架构（含 CEGAR 自主精炼）

参考认知架构 **CoALA**、**ExpeL**（Contrastive Reflection）、**Voyager / AWM**（Skill Memory）与形式化验证思想 **CEGAR（Counterexample-Guided Abstraction Refinement）**，系统彻底解耦“执行者”与“记忆治理者”：

```mermaid
flowchart TB
    subgraph Online["在线执行闭环（独立沙箱，temperature=0）"]
        Task["脏表 + Benchmark 契约"] --> Profiler["只读脏表特征画像器<br/>(零真值泄漏)"]
        Profiler --> Retriever["Memory Retriever<br/>三阶段混合检索漏斗"]
        Store[("L2 SQLite 版本记忆库<br/>GUARDRAIL + SKILL + Embedding 缓存")] --> Retriever
        Retriever --> Injector["Memory Injector<br/>四层权威隔离"]
        Task --> Injector
        Injector --> Cleaner["Cleaning Agent<br/>(ai-data-science-team 最小补丁)"]
        Cleaner --> Sandbox["受控子进程沙箱<br/>(stdout 隔离 + 禁用危险模块)"]
        Sandbox --> Eval["UniClean 官方评分器<br/>evaluate_result.py + 列级 TP/FP"]
        Sandbox --> Trace["L1 Trace Collector (JSONL)"]
        Eval --> Trace
        Retriever --> Trace
    end

    subgraph Offline["离线自进化治理闭环（零人工领域提示）"]
        Trace --> Contrast["Contrastive Pair Miner<br/>自动配对同表 Best vs Worst<br/>(代码 + AST 差异 + 列类 TP/FP 差异)"]
        Contrast --> MemAgent["独立 Memory Agent<br/>按客观维度(VAD/MV, FI/T)无提示归纳"]
        MemAgent --> Validator["零信任 Memory Validator<br/>静态 AST 合规 + 特征匹配成对回放"]
        Validator -- "ACCEPT" --> Updater["Append-only Memory Updater<br/>版本演进 / 冻结快照 / 撤回"]
        Validator -- "CONFLICT / REJECT<br/>(附验证集列类诊断)" --> CEGAR["CEGAR 自主精炼<br/>REFINE (v1→v2 重验) / ABANDON"]
        CEGAR --> Validator
        Updater --> Store
    end
```

---

## 2. 记忆表示与三层异构存储

| 存储层 | 认知对应 | 技术实现 | 核心内容 | 选型依据 |
|---|---|---|---|---|
| **L1 审计轨迹层** | 情景记忆 (Episodic) | `JSONL` (`data/traces/*.jsonl`) | Prompt Hash、表特征、检索明细、生成代码、AST 特征、三级采纳证据、官方指标、列级 TP/FP/TN、Token/耗时 | 追加写不可篡改，满足安全审计溯源 |
| **L2 正式记忆库** | 语义 & 程序性记忆 | `SQLite` (`data/memories/memory.sqlite`) | `memories`（`(memory_id, version)` 复合主键）、`memory_events`、`validation_logs`、`retrieval_logs`、`embedding_cache` | $10^1\text{–}10^3$ 规模下支持 ACID 事务、SQL 硬门控、append-only 版本状态机（`CANDIDATE / ACTIVE / SUPERSEDED / REJECTED / RETIRED`）与 Group B 静态快照隔离 |
| **L3 语义索引层** | 稠密向量缓存 | SQLite `embedding_cache` + 内存 BM25 | `text-embedding-3-small` 向量按文本 SHA256 持久化缓存 | 每条文本只算一次向量，离线自动降级为字符 3-gram 余弦相似度 |

### 双类型结构化载体（`GUARDRAIL` + `SKILL`）
- **`GUARDRAIL`（安全护栏）**：约束高危误改操作、保护数据完整性；
- **`SKILL`（程序性微技能）**：自主抽象的通用 Python 清洗代码原语（≤35 行，经静态 AST 审计禁止硬编码任何数据集列名、禁止 `.dropna()/.drop_duplicates()/.rename()`）。

---

## 3. 零人工提示的自主提炼与 CEGAR 验证精炼机制

为杜绝“人工写提示词推着 Memory Agent 写规则”以及“有门禁却只判死刑不给改错机会”的缺陷，v2 引入两项纯机制设计：

1. **探索性学习 + 自动成败对照挖掘（Contrastive Pair Mining）**：
   - 仅在 Learning 探索阶段开启轻度多样性采样（`temperature=0.4`，5 领域 × 3 次；验证与测试阶段严格锁定 `temperature=0.0`）；
   - 程序自动配对每张学习表的 **Best Run（最高 EDR）与 Worst Run（最低 EDR）**，提取两者 **AST 算子布尔差** 与 **脱敏列类（仅 `col_kind`，隐藏原始列名）的 TP/FP 差异** 喂给 Memory Agent；
   - 按 UniClean 官方客观质量维度分两批提炼（`VAD/MV` 与 `FI/T`），注入已有 `ACTIVE` 标题去重互补，**Prompt 中不含任何人工清洗策略提示**。
2. **CEGAR 验证反馈自主精炼闭环**：
   - 候选未通过独立验证时，Validator 自动生成不含真值的 **Base vs. Candidate 列类 TP/FP 诊断** 交还 Memory Agent；
   - Memory Agent 自主诊断根因，选择 `REFINE`（生成 `v2` 重验，旧版留档）或 `ABANDON`；
   - 严格只在 Validation Set 上执行，严禁接触任何 Test Set 数据。

---

## 4. 三阶段混合检索漏斗与四层权威隔离注入

- **Stage 1 结构硬门控**：剔除非 `ACTIVE` 记忆，拦截 `requires_fd=True`（当表无 FD 时）及 `target_col_kinds` 完全缺失的记忆；
- **Stage 2 四信号混合打分**：
  $$\text{Score}(m, q) = 0.35 \cdot \text{FeatureOverlap} + 0.30 \cdot \text{BM25} + 0.15 \cdot \text{CachedEmbedding} + 0.20 \cdot \text{TrustScore}$$
- **Stage 3 禁忌与预算截断**：`top_k ≤ 4`、`max_chars ≤ 3600`（`GUARDRAIL` 优先保底），全量记录至 `retrieval_logs`。
- **四层权威注入**：Tier 1 `<benchmark_contract>`（最高优先级，强制遵守）> Tier 2 `<dirty_table_profile>`（只读精简画像）> Tier 3 `<verified_memories>`（只读建议，附 `WHEN TO USE / WHEN NOT TO USE`）> Tier 4 `<observability_protocol>`（`# MEM_DECISION` 声明 + AST 静态分析 + 单元格改动 diff 三级采纳审计）。
