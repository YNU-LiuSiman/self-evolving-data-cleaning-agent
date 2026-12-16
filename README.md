# Self-Evolving Cross-Task Memory Data Cleaning Agent

> **大数据分析及安全研究项目**：基于 **Contrastive Pair Mining（对比成败挖掘）+ CEGAR（验证反馈自主精炼）+ 三阶段混合检索 + 四层权威隔离注入**，构建**零人工领域提示、安全可控、可审计可演化**的跨任务记忆自进化数据清洗 Agent，并在 **UniClean Benchmark** 官方评分体系下完成严格受控实验。

---

## 核心机制与双版本实验亮点

本项目严格从**空记忆库**起步、不预置任何人工 `default_clean` 清洗黑盒、不静默兜底，经历了两轮完整受控实验（均保留在 Git 历史与报告中供对照分析）：

- **v2 主实验（本分支最新：93 次受控运行，0 结构违规，累计 140.5 万 tokens）—— 100% 零人工领域提示 + 100% 零 `rayyan` 接触盲测**：
  - **纯机制自主成长**：仅凭 5 领域（`hospital`, `flights`, `beers`, `tax1k`, `soccer1k`）探索轨迹的 Best vs. Worst 对比与 CEGAR 验证反馈，**未给任何策略方向提示**，自主生长出 **4 条 `ACTIVE` 正式记忆（3 `GUARDRAIL` + 1 `SKILL`：`FD分组众数仅补缺失`）**，验证集平均带来 **ΔEDR +2.07 ~ +4.53、减少误改 373 ~ 779 格**；
  - **CEGAR 自主纠偏实证**：`mem_9162be1bf4`（相似拼写归并 `SKILL`）经 CEGAR 看验证集逐列诊断自我修订（`v1 → v2`）后，从 **ΔEDR = −3.04 / 额外误改 +266** 自我修正至 **ΔEDR = −0.03 / +28**（`flights_0.5` 误改 2,239 → 66）；
  - **三阶段检索硬门控实证**：无 FD 规则的 `flights_2` 自动硬过滤 `requires_fd=True` 的 FD 技能并召回解析保护护栏，打出 **Precision = 0.830（仅 8 误改，EDR = +0.070）**；高错率 `tax1k_2` / `soccer1k_2` 分别取得 **EDR = +0.550 (P=0.905)** 与 **EDR = +0.323 (P=0.974, FP=3)**；`beers_1.5` B 组达到 **Precision = 1.000（0 误改）**；
  - **100% 零 `rayyan` 接触盲测演化（`test2`）**：零 `rayyan` 反馈触发精准差异化演化（2 改 2 保）后，在未见 `rayyan_2` 上 **Group C (v2) EDR −5.26 全面跑赢 A (−7.60) 与 B 冻结 v1 (−9.29)**，平均误改下降 **31%–43%**，按列将 `journal_title` 误改从 35.5 清零至 **0.2（↓99%）**、`journal_issn` 从 102.8 降至 **38.5（↓63%）**。
- **v1 消融实验（归档于 git commit `9e71a54`，91 次运行）—— 引入目标域轻量在线反馈（`rayyan_0.5`）**：
  - 在 `rayyan_1` / `rayyan_2` 上进一步将平均误改压降 **89.6% / 79.6%**（时间列 `article_jcreated_at` 误改从 A/B 的 **913.0 直接清零至 C 组的 0.0**，标准差 0.19），与 v2 共同揭示了“**通用零接触跨域迁移 + 目标域在线反馈闭环**”的互补价值。

---

## 系统架构与实验结果图表

![系统架构图](docs/figures/system_architecture.png)

> **系统架构图**：英文顶会版 [SVG](docs/figures/system_architecture.svg) / [PNG](docs/figures/system_architecture.png) ｜ 中文学术版 [SVG](docs/figures/system_architecture_zh.svg) / [PNG](docs/figures/system_architecture_zh.png)

| 实验图表（一键复现：`python project/experiments/plot_results.py`） | 展示内容 |
| :--- | :--- |
| **图 2 · 受控对比全景**（[SVG](docs/figures/fig2_controlled_comparison.svg) / [PNG](docs/figures/fig2_controlled_comparison.png)） | 多领域高错率 Precision / 正 EDR 与 100% 零 `rayyan` 接触留出集 A/B/C 误改对比 |
| **图 3 · 门禁校验与 CEGAR 纠偏**（[SVG](docs/figures/fig3_memory_validation_cegar.svg) / [PNG](docs/figures/fig3_memory_validation_cegar.png)） | 4 条 `ACTIVE` 记忆验证净增益（ΔEDR +2.07~+4.53）与 `mem_9162be1bf4` CEGAR 坏例收敛 97.1% |
| **图 4 · 目标域分列压降与双范式消融**（[SVG](docs/figures/fig4_rayyan_per_column_ablation.svg) / [PNG](docs/figures/fig4_rayyan_per_column_ablation.png)） | `rayyan` 非时间列误改下降 63%–99% 及 v1（在线反馈）vs v2（零接触）互补边界 |
| **图 5 · 硬门控路由与因果采纳审计**（[SVG](docs/figures/fig5_retrieval_adoption_audit.svg) / [PNG](docs/figures/fig5_retrieval_adoption_audit.png)） | Stage-1 特征硬门控跨领域路由矩阵与 56 次注入三级（声明→AST）采纳核验 |

---

## 仓库目录结构

```text
├── project/
│   ├── config.py                  # 5 领域零 rayyan 接触划分、探索/评测温度隔离与模型配置
│   ├── benchmark/
│   │   ├── adapter.py             # UniClean 6 领域适配器（含 tax1k/soccer1k）、只读特征画像与结构不变式
│   │   └── evaluator.py           # 官方 evaluate_result.py 封装（副本评分 + 按列 TP/FP/TN 诊断）
│   ├── memory/
│   │   ├── schemas.py             # GUARDRAIL / SKILL 双层记忆与 CEGAR 诊断结构
│   │   ├── store.py               # L2 SQLite 版本库、快照隔离与 Embedding 缓存
│   │   ├── retriever.py           # 三阶段混合检索漏斗（Feature Gate + BM25 + Embedding/n-gram + Trust）
│   │   ├── injector.py            # 四层权威隔离注入器 + AST 三级采纳检测
│   │   ├── validator.py           # 零信任 AST 防硬编码审计 + 共享基线成对回放 + CEGAR 诊断输出
│   │   └── updater.py             # Append-only 版本演化与防崩溃反例过滤
│   ├── trace/
│   │   └── trace_collector.py     # L1 JSONL 不可变轨迹落盘与 Token 统计
│   ├── agents/
│   │   ├── prompts.py             # 四层契约、零领域提示对比提炼与 CEGAR 精炼 Prompt
│   │   ├── cleaning_agent.py      # 封装最小补丁版 DataCleaningAgent（无静默兜底）
│   │   └── memory_agent.py        # Contrastive Pair Mining + 分维提炼 + CEGAR 精炼 + 演化提案
│   ├── experiments/
│   │   ├── runner.py              # 单次隔离运行执行器
│   │   ├── pipeline.py            # learn / extract(+CEGAR) / test1 / evolve / test2 / status
│   │   ├── analyze.py             # 自动生成 summary / memory_lifecycle / adoption_audit
│   │   └── plot_results.py        # 基于真实日志自动生成 4 张 NeurIPS x VLDB 风格实验组图（SVG + PNG）
│   └── tests/
│       └── test_system.py         # 8 项离线单元测试（含 {NULL} 防回归、沙箱隔离、Contrastive 校验）
├── patches/
│   └── apply_ai_team_patch.py     # 对 ai-data-science-team 的幂等最小补丁（+41/-6 行）
├── scripts/
│   └── setup_upstream.py          # 一键拉取上游仓库并打补丁
├── data/
│   ├── memories/                  # 真实实验产出的 SQLite 记忆库、snapshot_v1.json、evolution_log.json
│   └── traces/                    # 93 次受控实验的完整 JSONL 轨迹
└── docs/
    ├── benchmark_audit.md         # UniClean Benchmark 审计
    ├── framework_audit.md         # ai-data-science-team 审计与 5 处冲突根治
    ├── research_review.md         # Agent Memory 与表格清洗技术调研
    ├── architecture.md            # v2 系统架构设计（含 CEGAR 与三阶段检索）
    ├── experiment_protocol.md     # v2 零人工提示、零 rayyan 接触实验协议
    ├── final_report.md            # v2 最终研究报告（含 Q1–Q4 独立回答与 v1/v2 消融对照）
    └── results/                   # summary.md / summary.csv / memory_lifecycle.md / adoption_audit.md
```

---

## 快速复现指南

```bash
# 1. 环境与上游仓库准备
python -m venv .venv
pip install -r requirements.txt
python scripts/setup_upstream.py
pip install -e ./external/ai-data-science-team --no-deps

# 2. 配置 NVIDIA NIM API Key（写入 .secrets/nvidia.key 或环境变量 NVIDIA_API_KEY，严禁入库）
# 3. 运行 8 项离线单元测试（零 API 消耗）
pytest project/tests -v

# 4. 完整复现 v2 零提示 CEGAR 五阶段实验
python -m project.experiments.pipeline learn --parallel 5 --reps 3
python -m project.experiments.pipeline extract --val-reps 2 --val-max-tasks 2 --cegar-rounds 1
python -m project.experiments.pipeline test1 --parallel 4 --reps 3
python -m project.experiments.pipeline evolve --parallel 4 --reps 1
python -m project.experiments.pipeline test2 --parallel 4 --reps 3
python -m project.experiments.analyze
```
