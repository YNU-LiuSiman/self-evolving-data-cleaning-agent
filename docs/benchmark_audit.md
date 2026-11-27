# Benchmark 审计报告：UniClean Benchmark

> 审计对象：`external/Uniclean-bench-Result`（commit `9ee360d`，对应论文 *UniClean: A Unified and Adaptive Data Cleaning Framework*, Ding et al., PVLDB 2025 / ICDE 2025 Demo）。
> 审计方式：直接阅读源码 `evaluate_result.py`、`datasets_and_rules/` 目录结构与规则文件。

---

## 1. Benchmark 定位与核心特点

**重要澄清**：UniClean 本身是**规则/约束与工作流优化型数据清洗系统**，并非 LLM Agent 方法；其公开仓库 `Uniclean-bench-Result` 提供了标准脏数据、干净真值、函数依赖（FD）/拒绝约束（DC）规则、基线对比结果以及**官方统一评测脚本 `evaluate_result.py`**。本项目严格将 `evaluate_result.py` 作为唯一权威评分器。

---

## 2. 数据集与错误类型

仓库包含 6 个真实场景数据集（原版脏表 `original_datasets/` + 8 档人工混合错误率 `artificial_error_datasets/`：`0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2`）：

| 数据集 | 原始目录 | 人工注入目录 | 规模 | 主要错误类型 | FD 规则 |
|---|---|---|---|---|---|
| Hospital | `1_hospital` | `1_hospitals` | 1,000 行 × 20 列 | 拼写错误(T)、缺失值(MV)、格式不一致(FI)、违反属性依赖(VAD) | 有 (`fd_rule.txt`) |
| Flights | `2_flights` | `2_flights` | 2,376 行 × 7 列 | MV、FI、VAD（航班时间与实体键关联） | 空/无显式 FD |
| Beers | `3_beers` | `3_beers` | 2,410 行 × 11 列 | MV、FI（单位后缀如 `12.0 oz`）、VAD、T | 有 (`fd_rule.txt`) |
| Rayyan | `4_rayyan` | `4_rayyan` | 1,000 行 × 12 列 | T、MV、FI、VAD（含自由文本列与 `{NULL}` 等字面量） | 有 (`fd_rule.txt`) |
| Tax | `5_tax` | `5_tax` | 200,000 行（另含 1k/10k 子集） | T、MV、FI、VAD | 有 |
| Soccer | `6_soccer` | `6_soccer` | 200,000 行（另含 1k/10k 子集） | T、MV、FI、VAD | 有 |

> **关键数据格式细节**：
> 1. 所有带索引版本表（`dirty_index.csv`、`clean_index.csv`）首列为 `index`，评分时按 `index` 对齐；
> 2. 缺失值以字面量字符串 `"empty"` 表示，读入时必须使用 `pd.read_csv(..., dtype=str, keep_default_na=False)`，防止 pandas 将 `"NA"`/`"NULL"`/`"empty"` 错误转换为 `NaN`；
> 3. `4_rayyan` 中真实单元格包含 `{NULL}`、`{"Author"}` 等花括号字面量，极易触发未转义 Prompt 模板渲染异常（已在框架补丁中根治）。

---

## 3. 官方评分源码机制（`evaluate_result.py`）

1. **预处理副作用（高危踩坑点）**：`main()` 第 456 行执行 `format_empty_data(args.cleaned_path, args.cleaned_path)`，会**原地覆写**传入的 `--cleaned_path` 文件！因此我们的 `project/benchmark/evaluator.py` 每次评分前必须先复制一份 `cleaned_for_eval.csv`，严禁覆写原始清洗产物 `raw_cleaned.csv`。
2. **值标准化**：`normalize_value()` 将 `12.0` 归一为 `"12"` 后按单元格字符串精确比对。
3. **核心指标**：
   - **Repair Accuracy (Precision)** $= \frac{\text{TP}}{\text{TP} + \text{FP}}$，其中 TP 为修对的脏格，FP 为**误改原本正确格或修错格**；
   - **Repair Recall** $= \frac{\text{TP}}{\text{Total Dirty Cells}}$；
   - **F1 Score** $= \frac{2PR}{P + R + 10^{-10}}$；
   - **Error Drop Rate (EDR，主指标)** $= \frac{D(\text{dirty}, \text{clean}) - D(\text{cleaned}, \text{clean})}{D(\text{dirty}, \text{clean})}$。**EDR 同时奖励正确修复并严厉惩罚误改**（大范围误改会导致 EDR 为负）；
   - **Record-based EDR (R-EDR)** 与 **Hybrid Distance**（辅指标）。
4. **结构不变式盲区**：`evaluate_result.py` 使用 `common_indices = clean.index.intersection(cleaned.index).intersection(dirty.index)` 按交集评测——这意味着如果 Agent 删掉脏行，官方脚本仍可能算出虚高分数！因此本项目在 `project/benchmark/adapter.py` 中额外强制检查 `check_invariants()`（行数、列名、列序、`index` 值全等），任何结构违规运行均单列且不得计入正向收益。
5. **官方列级诊断输出**：`{task_name}_evaluation.txt` 按列输出 `Correctly repaired data (TP)`、`Incorrectly repaired data (FP)`、`Data that should be repaired (TN)`，不含任何真值单元格内容，可在 Learning/Feedback 阶段合法用于列级误改归因（Final Test 阶段严禁进入任何 Agent 上下文）。

---

## 4. 任务划分与防泄漏协议

为兼顾**同域泛化**与**严格跨域迁移**，采用四集严格隔离划分：

| 集合 | 任务 ID | 允许访问阶段 |
|---|---|---|
| **Learning Set** | `hospital_orig`, `flights_orig`, `beers_orig` | 仅 Group A 运行，产出初始轨迹与列级诊断供 Memory Agent 提炼候选 |
| **Validation Set** | `hospital_0.5`, `flights_0.5`, `beers_0.5` | 独立成对回放验证候选记忆（按脏表特征匹配任务） |
| **Update Feedback Set** | `beers_2`, `flights_2`, `rayyan_0.5` | Group C 运行暴露高错误率/跨领域误改反例，驱动版本化演化 |
| **Final Test Set（留出）** | **R1**: `rayyan_orig`, `beers_1.5`<br>**R2**: `rayyan_1`, `rayyan_2` | 最终评测前对所有 Agent 和记忆流程完全不可见；三组同条件公平对比 |
