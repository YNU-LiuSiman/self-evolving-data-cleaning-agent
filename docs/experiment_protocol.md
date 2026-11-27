# 实验协议（预注册）

> 本协议在正式对照实验前锁定全部变量、阈值与研究问题判定标准，杜绝“看结果改口径”。

---

## 1. 四个独立研究问题（互不替代）

| 编号 | 研究问题 | 核心可观测证据 | 判定口径 |
|---|---|---|---|
| **Q1** | 记忆闭环是否真正实现？ | L1 轨迹 → 候选提炼 → 独立验证日志 → SQLite 版本库 → 三阶段检索日志 → 反例演化事件 | 六段链路全部真实落盘且 ID 全程可追溯即“成立” |
| **Q2** | 记忆是否真正改变了 Agent 决策？ | 检索日志 + 显式 `# MEM_DECISION` + AST 静态特征差异 + 改动单元格/列集合差异 | B/C 组不仅命中代码注释，还在 AST 特征或实际改动集合上与 A 组产生一致差异 |
| **Q3** | 记忆是否改善了清洗效果与数据安全性？ | 官方 `evaluate_result.py` 指标：**EDR（主）**、Precision、Recall、F1、**误改单元格数（False Edits）**、结构保持率 | 在相同留出任务上，记忆组在保持 100% 结构合规前提下，均值 EDR 提升且/或误改数显著下降 |
| **Q4** | 记忆是否具备自我纠错能力？ | 真实误改反例（非崩溃）→ 版本演化（`v1→v2` 或 `RETIRE`）→ 独立留出集上 C 组（演化后）vs B 组（冻结 v1）行为与指标差异 | 演化由真实反例驱动、旧版本留存，且在留出集上观察到行为收敛或误改下降/EDR 改善 |

---

## 2. 实验组设计与变量控制

| 组别 | 记忆状态 | 说明 |
|---|---|---|
| **Group A (Baseline)** | 无记忆 | 仅输入 Tier 1 契约 + Tier 2 脏表画像；无 `default_clean` 黑盒 |
| **Group B (Static Memory)** | 冻结 v1 快照 (`snapshot_v1.json`) | 启用验证通过的初始记忆库，后续反馈阶段**不更新** |
| **Group C (Self-Evolving)** | 动态演进 SQLite 库 | 起点同 v1；经 Feedback 集反例驱动演化后，在 R2 留出集使用最新版本 |

**固定受控变量**：
- 基础模型：`deepseek-v4-1-flash-261017`（`https://api.openai-next.com/v1`）
- 嵌入模型：`text-embedding-3-small`（SQLite 缓存，离线自动降级字符 3-gram）
- 温度：`temperature = 0`；`reasoning_effort = "low"`；`CODE_MAX_TOKENS = 10000`
- 契约版本：`contract_v1_clean_native`（三组完全一致，每条 trace 记录 `prompt_hash`）
- 沙箱参数：`timeout = 90s`、`memory_limit = 4096MB`、单线程 BLAS、stdout 隔离
- 评分器：UniClean 官方 `evaluate_result.py`（只读副本评分，不改口径）

---

## 3. 任务划分与执行矩阵

| 阶段 | 任务集合 | 实验组 | 重复次数 | 目的 |
|---|---|---|---|---|
| `learn` | `hospital_orig`, `flights_orig`, `beers_orig` | A | 2 | 产生真实基线清洗轨迹与列级误改诊断 |
| `extract` | `hospital_0.5`, `flights_0.5`, `beers_0.5` | A vs A+m | 2/匹配任务 | 提炼 `GUARDRAIL`/`SKILL` 候选并独立成对验证，导出 `snapshot_v1.json` |
| `test1` | `rayyan_orig`（跨域）, `beers_1.5`（同域未见错误率） | A / B / C | 3 | 第一轮三组对照（检验初始验证记忆效果） |
| `evolve` | `beers_2`, `flights_2`, `rayyan_0.5` | C | 1 | 收集高错误率/跨域真实误改反例，驱动 Memory Agent 提案与 Updater 版本演化 |
| `test2` | `rayyan_1`, `rayyan_2`（严格留出跨域） | A / B / C | 3 | 第二轮留出复测：对比 A（无记忆）vs B（冻结 v1）vs C（演化后 v2+） |

---

## 4. 预注册验证门禁阈值

- **ACCEPT**：$\overline{\Delta \text{EDR}} \ge -0.005$ 且 $\overline{\Delta \text{Precision}} \ge -0.015$ 且 $\overline{\Delta \text{FalseEdits}} \le +25$，且（存在 AST 级采纳证据 或 $\overline{\Delta \text{EDR}} \ge +0.02$）
- **CONFLICT**：$\overline{\Delta \text{EDR}} \le -0.04$ 或 $\overline{\Delta \text{Precision}} \le -0.05$ 或 $\overline{\Delta \text{FalseEdits}} \ge +80$
- **REJECT**：静态合规/防硬编码/证据溯源未通过
- **NEED_MORE_EVIDENCE**：其余边界情况（保持 `CANDIDATE`，不入正式库）

---

## 5. 失败与异常统计规范

- 任何执行失败（`status=failed`）或评分失败（`score_ok=false`）**绝不使用启发式规则兜底掩盖**；
- 报告中单列成功率（`ok/total`）、结构合规率（`struct_ok/ok`）、逐次原始 EDR 值、均值、标准差与平均误改单元格数。
