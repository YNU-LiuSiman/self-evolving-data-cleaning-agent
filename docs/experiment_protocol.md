# 实验协议（v2：零人工提示 + 100% 零 Rayyan 接触跨域协议）

> 本协议在 v1（git commit `9e71a54`）基础上升级为**5 领域零 `rayyan` 接触**的严格盲测设定，消除任何关于“人工方向提示”或“演化接触目标域”的争议。

---

## 1. 四个独立研究问题（互不替代）

| 编号 | 研究问题 | 核心可观测证据 |
|---|---|---|
| **Q1** | 记忆闭环与零提示自主提炼是否成立？ | 空库起步 → 5 领域对比挖掘 → 零提示归纳 → CEGAR 自主精炼与门禁筛选 → SQLite 版本库 → 三阶段检索 → 反例演化全链路留痕 |
| **Q2** | 记忆是否真正改变了 Agent 决策？ | 检索硬门控差异化召回日志 + `# MEM_DECISION` + AST 特征差异 + 改动单元格/列级分布差异 |
| **Q3** | 记忆是否改善了清洗效果与数据安全性？ | UniClean 官方 `evaluate_result.py` 指标：**EDR（主）**、Precision、Recall、F1、**误改格数（FP）**、结构合规率 |
| **Q4** | 零目标域接触下的自我纠错是否有效？ | 非 `rayyan` 反馈集真实反例 → 版本演化（`v1→v2` / `KEEP`）→ 100% 盲测留出集上 C(v2) vs B(冻结 v1) 对比 |

---

## 2. 100% 零 `rayyan` 接触的五阶段任务划分

| 阶段 | 任务列表 | 实验组 | 温度 | 重复 | 隔离边界 |
|---|---|---|---|---|---|
| **`learn`** | `hospital_orig`, `flights_orig`, `beers_orig`, `tax1k_0.5`, `soccer1k_0.5` | A | `0.4`（仅探索） | 3 | 5 个真实领域探索成败对照，**零 `rayyan`** |
| **`extract` (+ CEGAR)** | `hospital_0.5`, `flights_0.5`, `beers_0.5`, `tax1k_1`, `soccer1k_1` | A vs A+m | `0.0` | 2/匹配任务 | 独立验证与 CEGAR 自主精炼，**零 `rayyan`**；导出 `snapshot_v1.json` |
| **`test1`** | `rayyan_orig`（**零接触跨域**）, `beers_1.5`（同域未见错误率） | A / B / C | `0.0` | 3 | 第一轮三组对照（B/C 起点同为 v1） |
| **`evolve`** | `beers_2`, `flights_2`, `tax1k_2`, `soccer1k_2` | C | `0.0` | 1 | **严格零 `rayyan` 接触**的高错率反馈，驱动差异化演化（`NARROW` / `ADD_CONTRAINDICATION` / `KEEP`） |
| **`test2`** | `rayyan_1`, `rayyan_2`（**100% 零接触跨域盲测**） | A / B / C | `0.0` | 3 | 终局对照：A（无记忆）vs B（冻结 v1）vs C（演化 v2） |

---

## 3. 固定受控变量与预注册门禁

- **模型**：`deepseek-v4-1-flash-261017`（`reasoning_effort=low`, `CODE_MAX_TOKENS=10000`, `MEMORY_MAX_TOKENS=12000`）；嵌入模型 `text-embedding-3-small`（SQLite 缓存）；
- **验证门禁（严格预注册）**：
  - `ACCEPT`：$\overline{\Delta\text{EDR}} \ge -0.005$ 且 $\overline{\Delta\text{Prec}} \ge -0.015$ 且 $\overline{\Delta\text{FP}} \le +25$ 且（存在 AST 级采纳证据或 $\overline{\Delta\text{EDR}} \ge +0.02$）；
  - `CONFLICT`：$\overline{\Delta\text{EDR}} \le -0.04$ 或 $\overline{\Delta\text{Prec}} \le -0.05$ 或 $\overline{\Delta\text{FP}} \ge +80$；
  - `REJECT`：静态 AST 合规/防硬编码/证据校验未通过；
  - 其余保持 `CANDIDATE`（`NEED_MORE_EVIDENCE`）。
- **无静默兜底**：失败运行均不以启发式替代，如实计入成功率。
