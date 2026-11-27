# Self-Evolving Cross-Task Memory Data Cleaning Agent

> **大数据分析及安全课程研究项目**：构建具备**读写分离、零信任验证门禁、三阶段混合检索与反例驱动自我纠错能力**的跨任务记忆自进化数据清洗 Agent，并在 **UniClean Benchmark** 上通过严格隔离的三组对照实验验证其数据完整性保护与跨领域迁移能力。

---

## 核心亮点与研究发现

无约束的大模型数据清洗 Agent 在面对陌生表结构时极易发生大范围误改（破坏数据完整性），而未经验证的自进化记忆又会引入“有毒经验”。本项目基于 `ai-data-science-team` 与 `UniClean Benchmark` 官方评测器 `evaluate_result.py`，严格从**空记忆库**起步，不预置人工清洗全家桶，在 **91 次真实受控运行**（0 次结构违规、0 次静默兜底、总计仅 134.6 万 tokens）中验证了完整自进化闭环：

### 留出跨域测试集（`rayyan_1` & `rayyan_2`，完全未见领域）三组核心对照

| 留出任务 | 实验组 | 记忆状态 | 均值 EDR ± 标准差 | Precision | **平均误改格数 (FP)** | 相对 A 组误改降幅 |
|---|---|---|---|---|---|---|
| **`rayyan_1`** | Group A (Baseline) | 无记忆 | −21.27 ± 6.40 | 0.0089 | 2,179.0 | — |
| **`rayyan_1`** | Group B (Static) | 冻结 v1 快照 | −5.67 ± 4.64 | 0.0355 | 588.3 | ↓ 73.0% |
| **`rayyan_1`** | **Group C (Self-Evolving)** | **反例演化 v2** | **−2.11 ± 0.19** | **0.0545 (6.1×)** | **225.7** | **↓ 89.6%**（较 B 再降 61.6%） |
| **`rayyan_2`** | Group A (Baseline) | 无记忆 | −8.56 ± 0.98 | 0.0103 | 1,403.7 | — |
| **`rayyan_2`** | Group B (Static) | 冻结 v1 快照 | −3.79 ± 2.65 | 0.0218 | 632.0 | ↓ 55.0% |
| **`rayyan_2`** | **Group C (Self-Evolving)** | **反例演化 v2** | **−1.69 ± 0.20** | **0.0364 (3.5×)** | **286.7** | **↓ 79.6%**（较 B 再降 54.6%） |

> **最直观的跨域纠错证据**：在航空反馈表 `flights_2` 上暴露的 `datetime_like` 列误改反例触发了 `mem_daf92da6d7` 从 `v1 → v2` 的演化；在完全未见的医学文献留出表 `rayyan_1`/`rayyan_2` 上，时间列 `article_jcreated_at` 的平均误改数从 **A 组 913.0 格 / B 组（冻结 v1）913.0 格** 直接清零至 **C 组（演化 v2）0.0 格**，并彻底消除了 B 组偶发的千格级误改尖峰。

---

## 系统架构概览

```mermaid
flowchart LR
    A[脏表 + Benchmark 契约] --> B[只读特征画像器]
    B --> C[三阶段混合检索器<br/>Feature Hard Gate + BM25 + Cached Embedding]
    D[(L2 SQLite 版本记忆库<br/>GUARDRAIL + SKILL)] --> C
    C --> E[四层权威隔离注入器]
    E --> F[Cleaning Agent<br/>受控子进程沙箱]
    F --> G[UniClean 官方评分器<br/>+ 列级 TP/FP 诊断]
    F --> H[(L1 JSONL 审计轨迹)]
    G --> H
    H --> I[独立 Memory Agent<br/>候选提炼 / 反例演化]
    I --> J[零信任 Validator<br/>合规+防硬编码+成对回放]
    J -- ACCEPT --> K[Append-only Updater<br/>NARROW / CONTRAINDICATION / RETIRE]
    K --> D
```

- **存储形式**：L1 `JSONL` 不可变运行轨迹 + L2 `SQLite` 版本化记忆库（含 `memories`、`memory_events`、`validation_logs`、`retrieval_logs`、`embedding_cache` 五张表，旧版本置 `SUPERSEDED` 永不删除，B 组采用冻结 `snapshot_v1.json` 隔离）。
- **检索方式**：Stage 1 结构化表特征硬门控（拦截无 FD 表召回 FD 规则及已撤回记忆）→ Stage 2 四信号混合打分（FeatureOverlap + BM25 + `text-embedding-3-small` 缓存稠密向量[离线自动降级字符 3-gram] + TrustScore）→ Stage 3 禁忌校验与 Top-K / Token 截断。
- **上下文注入**：Tier 1 不可违背契约 > Tier 2 精简只读画像 > Tier 3 建议型验证记忆卡片 > Tier 4 显式 `# MEM_DECISION` 声明协议；配合 AST 静态分析与单元格改动分布，构成**三级因果采纳证据链**。

---

## 仓库目录结构

```text
├── project/
│   ├── config.py                  # 全局路径、模型与实验常量配置
│   ├── benchmark/
│   │   ├── adapter.py             # UniClean 任务注册、只读特征画像器、结构不变式检查
│   │   └── evaluator.py           # 官方 evaluate_result.py 封装（副本评分 + 列级 TP/FP/TN 解析）
│   ├── memory/
│   │   ├── schemas.py             # GUARDRAIL / SKILL 双层记忆与审计数据结构
│   │   ├── store.py               # L2 SQLite 版本库、快照隔离与 Embedding 缓存
│   │   ├── retriever.py           # 三阶段混合检索漏斗
│   │   ├── injector.py            # 四层权威隔离注入器 + AST 三级采纳检测
│   │   ├── validator.py           # 零信任静态合规/防硬编码审计 + 特征匹配成对回放
│   │   └── updater.py             # Append-only 版本演化与防崩溃反例过滤
│   ├── trace/
│   │   └── trace_collector.py     # L1 JSONL 轨迹落盘与 Token 统计回调
│   ├── agents/
│   │   ├── prompts.py             # 四层契约、提炼与演化 Prompt 模板
│   │   ├── cleaning_agent.py      # 封装最小补丁版 DataCleaningAgent（无静默兜底）
│   │   └── memory_agent.py        # 独立离线记忆提炼与演化提案 Agent
│   ├── experiments/
│   │   ├── runner.py              # 单次隔离运行执行器
│   │   ├── pipeline.py            # learn / extract / test1 / evolve / test2 / status 流水线
│   │   └── analyze.py             # 自动生成汇总表、记忆生命周期表与 Q2 行为审计表
│   └── tests/
│       └── test_system.py         # 7 项离线单元测试（含 {NULL} 防回归与沙箱 print 隔离）
├── patches/
│   └── apply_ai_team_patch.py     # 对 ai-data-science-team 的幂等最小补丁（+41/-6 行）
├── scripts/
│   └── setup_upstream.py          # 一键拉取上游仓库并打补丁（避免将 3.5GB 原始数据塞入 Git）
├── data/
│   ├── memories/                  # 真实实验产出的 SQLite 记忆库、snapshot_v1.json、evolution_log.json
│   └── traces/                    # 91 次受控实验的完整 JSONL 运行轨迹
├── docs/
│   ├── benchmark_audit.md         # UniClean Benchmark 源码与评分口径审计
│   ├── framework_audit.md         # ai-data-science-team 源码审计与 5 处冲突根治
│   ├── research_review.md         # Agent Memory 与表格清洗技术调研
│   ├── architecture.md            # 系统架构、存储、检索与上下文注入详解
│   ├── experiment_protocol.md     # 预注册实验协议与门禁阈值
│   ├── final_report.md            # 最终研究报告（独立回答 Q1–Q4 + 局限分析）
│   └── results/                   # 汇总 CSV/Markdown、记忆生命周期与 Q2 采纳审计表
└── requirements.txt
```

---

## 快速复现指南

### 1. 环境与上游准备
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   |   Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

# 一键拉取 ai-data-science-team 与 Uniclean-bench-Result 并应用最小补丁
python scripts/setup_upstream.py
pip install -e ./external/ai-data-science-team --no-deps
```

### 2. 配置 API Key（安全约定）
复制 `.env.example` 为 `.env`（或把原始 key 放入 `.secrets/openai-next.key`，均已加入 `.gitignore` 严禁入库）：
```bash
export OPENAI_NEXT_API_KEY="sk-..."
export OPENAI_NEXT_BASE_URL="https://api.openai-next.com/v1"
```

### 3. 运行离线单元测试（零 API 消耗）
```bash
pytest project/tests -v
```

### 4. 运行完整对照实验与分析
```bash
python -m project.experiments.pipeline learn --parallel 3 --reps 2
python -m project.experiments.pipeline extract --val-reps 2 --val-max-tasks 2
python -m project.experiments.pipeline test1 --parallel 4 --reps 3
python -m project.experiments.pipeline evolve --parallel 3 --reps 1
python -m project.experiments.pipeline test2 --parallel 4 --reps 3
python -m project.experiments.analyze
```

---

## 文档导航

- [Benchmark 审计报告](docs/benchmark_audit.md)
- [框架审计与最小补丁说明](docs/framework_audit.md)
- [技术调研报告](docs/research_review.md)
- [系统架构设计（存储/检索/注入/演化）](docs/architecture.md)
- [预注册实验协议](docs/experiment_protocol.md)
- [**最终研究报告（Q1–Q4 完整回答）**](docs/final_report.md)
- 实验结果产物：[汇总表](docs/results/summary.md) ｜ [记忆生命周期](docs/results/memory_lifecycle.md) ｜ [Q2 采纳审计](docs/results/adoption_audit.md)
