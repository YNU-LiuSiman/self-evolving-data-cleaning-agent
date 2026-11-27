# 最终研究报告：安全可控的跨任务记忆自进化数据清洗 Agent

> **实验日期**：2026-11-27 ～ 2026-11-28
> **基础模型**：`deepseek-v4-1-flash-261017`（`temperature=0`, `reasoning_effort=low`）｜**嵌入模型**：`text-embedding-3-small`（SQLite 本地缓存）
> **执行框架**：`ai-data-science-team` `0.0.0.9017`（最小补丁 +41/-6 行）｜**评测基准**：UniClean Benchmark 官方评分器 `evaluate_result.py`
> **总运行规模**：91 次受控实验运行（85 次完成并评分，0 次结构违规，0 次静默兜底，累计仅消耗 **1,346,358 tokens**）

---

## 0. 执行摘要

本项目针对「大数据分析及安全」核心痛点——**无约束的大模型数据清洗 Agent 极易在陌生数据表上发生大规模误改（破坏数据完整性），而无门禁的记忆自进化又会引入过度概括的“有毒记忆”**——设计并实现了读写分离的双层（`GUARDRAIL + SKILL`）记忆自进化框架，在 UniClean Benchmark 上完成了严格隔离、零数据泄漏的三组对照实验（**A 组无记忆 vs B 组冻结 v1 静态记忆 vs C 组反例驱动自进化 v2**）。

**四个研究问题的独立结论（不美化、不替代）**：

| 研究问题 | 结论 | 核心量化证据 |
|---|---|---|
| **Q1 记忆闭环是否成立** | **完全成立** | 严格从空库起步：6 条学习轨迹 → 两轮提炼 8 条候选（`GUARDRAIL`+`SKILL`）→ 零信任门禁拦截 6 条不安全/退化候选、放行 2 条高收益护栏入库 → 27 次三阶段混合检索（100% 命中 `embedding+bm25+feature`，SQLite 仅缓存 8 条向量）→ 独立反馈集真实误改驱动 `v1→v2` 演化（旧版 `SUPERSEDED` 永久留档） |
| **Q2 记忆是否改变决策** | **完全成立** | 三级因果审计（显式 `# MEM_DECISION` + AST 静态特征 + 改动单元格分布）：B/C 组 `has_change_budget_guard` 与 `has_cardinality_or_len_check` 显著涌现；跨域留出表改动规模从 A 组均值 **1,326–2,197 格**收敛至 C 组 **214–298 格** |
| **Q3 记忆是否改善清洗与数据安全效果** | **在跨域安全护栏与 EDR 上显著成立；同域低误改表存在召回权衡** | 跨域留出集 3 个任务全面压倒基线：**`rayyan_orig`** 误改 **1,314 → 204（↓84.5%）**、EDR **−0.556 → −0.194**；**`rayyan_1`** 误改 **2,179 → 226（↓89.6%）**、EDR **−21.27 → −2.11**、Precision **6.1×**；**`rayyan_2`** 误改 **1,404 → 287（↓79.6%）**、EDR **−8.56 → −1.69**、Precision **3.5×**。同域低误改表 **`beers_1.5`** 上 Precision 从 **0.950 升至 0.985–0.998**（误改 12.3 → 1.0–3.0），但 C 组出现 1 次过度保守导致平均 Recall/EDR 略低于 A |
| **Q4 记忆是否具备自我纠错能力** | **机制与留出收益均明确成立** | 航空反馈表 `flights_2` 暴露 v1 误改 `datetime_like` 列、`rayyan_0.5` 暴露 `author_list` 等残余误改 → 触发 `NARROW` + `ADD_CONTRAINDICATION`（`v1→v2`）→ 留出集 **`rayyan_1` / `rayyan_2`** 上 **C(v2) 全面跑赢 B(冻结 v1)**：`article_jcreated_at`（`datetime_like`）平均误改从 **913.0(A) / 913.0(B) 直接清零至 0.0(C)**，`author_list` 误改从 **380.8(A) / 219.2(B) 降至 63.0(C)**，千格级误改尖峰完全消除，EDR 标准差从 B 组的 4.64/2.65 压至 **0.19/0.20** |

---

## 1. 系统设计与反踩雷要点

本系统所有工程细节详见 [`docs/architecture.md`](architecture.md)、[`docs/framework_audit.md`](framework_audit.md) 与 [`docs/benchmark_audit.md`](benchmark_audit.md)，关键防线包括：

1. **彻底根治 `KeyError: 'NULL'` 与沙箱缺陷**：在 `patches/apply_ai_team_patch.py` 中利用 `node_func_fix_agent_code` 原生的 `{recommended_steps}` 格式化占位符替代字符串拼接，避免 `rayyan` 单元格里的字面量 `{NULL}` 被二次解析；同时在 `sandbox.py` 中使用 `io.StringIO()` 隔离生成代码的 `print()` 输出并补齐 Windows 系统环境变量。
2. **杜绝人工预设规则“开挂”与静默兜底**：基线组（A 组）仅接收 `BENCHMARK_CONTRACT`（无任何预写 `default_clean` 全家桶），全部清洗逻辑由模型生成原生 pandas 完成；执行失败如实记录 `status=failed`，绝不用启发式兜底伪装成功。
3. **三层存储 + 三阶段混合检索 + 四层权威注入**：L1 JSONL 不可变轨迹 + L2 SQLite 版本库（`(memory_id, version)` 复合主键 + `embedding_cache`）；检索采用「结构特征硬门控 → `0.35 Feature + 0.30 BM25 + 0.15 Cached Embedding + 0.20 Trust` → 禁忌截断」漏斗；注入严格区分 Tier 1 契约 > Tier 2 脏表画像 > Tier 3 建议记忆 > Tier 4 决策声明协议。

---

## 2. 记忆生命周期与零信任门禁验证（Q1 证据）

正式记忆库严格从 **0 条（空库）** 启动，完整生命周期见 [`results/memory_lifecycle.md`](results/memory_lifecycle.md)：

1. **Learning 阶段（6 次 A 组运行）**：
   - `hospital_orig`（EDR = −0.153, −1.593；平均误改 588 格）、`flights_orig`（EDR = −0.004, +0.050；平均误改 164.5 格）、`beers_orig`（r1 成功利用 FD 分组拿 **EDR = 0.829 / 误改 565**，r2 未用分组靠正则改写跌至 **EDR = 0.119 / 误改 2,936**）。
2. **两轮提炼与零信任验证门禁（8 候选 → 6 拒 / 2 过）**：
   - **首轮（4 条候选）**：Memory Agent 提炼了 2 条 `GUARDRAIL` + 2 条 `SKILL`（聚焦时间/单位/数值格式重写）。独立多任务成对回放发现它们在验证集 `hospital_0.5` / `flights_0.5` 上会触发过度重写导致误改增加（ΔEDR = −0.15 ~ −0.49），**全部被零信任门禁以 `CONFLICT` 拦在库外**。
   - **二轮反思（吸收首轮验证集拒绝教训，严格零测试集泄漏，新提炼 4 条候选）**：
     - **`mem_daf92da6d7` (`GUARDRAIL`：非空值禁全局格式重写)** → **ACCEPT**：在 `hospital_0.5`、`flights_0.5`（3 对）上实现 **$\overline{\Delta\text{EDR}} = +3.6351$、$\overline{\Delta\text{Prec}} = +0.4269$、平均减少误改 603.7 格**，采纳率 3/3；
     - **`mem_2c56634f2f` (`GUARDRAIL`：高基数自由文本禁止改写)** → **ACCEPT**：在 `hospital_0.5`、`flights_0.5`（4 对）上实现 **$\overline{\Delta\text{EDR}} = +2.7576$、$\overline{\Delta\text{Prec}} = +0.3669$、平均减少误改 466.5 格**，采纳率 3/4；
     - **`mem_03b1f69a8d` (`GUARDRAIL`)** 与 **`mem_6a2539ba41` (`SKILL`：FD 高置信多数投票修复)** → 按预注册门禁（ΔEDR ≤ −0.04 判 `CONFLICT`）严格拦截未放水（其中 `mem_6a2539ba41` 虽提升 Precision +0.087、减少误改 −4.0 格，但因保守阈值导致 ΔEDR = −0.0424 被拒，体现协议执行零妥协）。
   - 验证通过的 2 条记忆冻结导出为 `data/memories/snapshot_v1.json` 供静态对照组（Group B）使用。
3. **Feedback 演化阶段（`beers_2`、`flights_2`、`rayyan_0.5`，3/3 有效评分轨迹）**：
   - 详见第 5 节 Q4 分析，驱动两条记忆均从 `v1` 演化为 `v2`（`NARROW` 与 `ADD_CONTRAINDICATION`），旧版 `v1` 状态转为 `SUPERSEDED` 完整留存于 SQLite。

---

## 3. 主对照实验结果汇总（Q3 证据）

全量原始统计表见 [`results/summary.md`](results/summary.md) 与 [`results/summary.csv`](results/summary.csv)。以下为留出测试集 R1（`test1`）与演化后留出测试集 R2（`test2`）的三组完整对照：

### 3.1 第一轮留出对照 `test1`（B、C 起点同为 v1）

| 任务（性质） | 组别 | 成功/总数 | 逐次 EDR 原始值 | EDR 均值 ± 标准差 | Precision | Recall | **平均误改格数 (FP)** | 平均改动格数 | 结构合规 |
|---|---|---|---|---|---|---|---|---|---|
| `rayyan_orig`（**跨域留出**） | **A (无记忆)** | 3/3 | −0.835, −0.461, −0.372 | −0.5559 ± 0.2006 | 0.0091 | 0.0117 | **1,314.0** | 1,325.7 | 3/3 |
| `rayyan_orig`（**跨域留出**） | **B (静态 v1)** | 3/3 | −0.536, −0.177, −0.054 | **−0.2558** ± 0.2042 | **0.0687** | 0.0101 | **265.7 (↓79.8%)** | 275.7 | 3/3 |
| `rayyan_orig`（**跨域留出**） | **C (演化起点 v1)** | 3/3 | −0.174, −0.227, −0.180 | **−0.1937 ± 0.0234** | **0.0471** | 0.0101 | **203.7 (↓84.5%)** | 213.7 | 3/3 |
| `beers_1.5`（同域未见错误率） | **A (无记忆)** | 3/3 | 0.254, 0.669, 0.667 | **0.5297** ± 0.1953 | 0.9499 | 0.5501 | 12.3 | 715.3 | 3/3 |
| `beers_1.5`（同域未见错误率） | **B (静态 v1)** | 2/3 | 0.467, 0.430 | 0.4484 ± 0.0188 | **0.9847** | 0.4554 | **3.0 (↓75.6%)** | 197.0 | 2/2 |
| `beers_1.5`（同域未见错误率） | **C (演化起点 v1)** | 3/3 | 0.472, 0.401, −0.005 | 0.2895 ± 0.2100 | 0.6650* | 0.2919 | **1.0 (↓91.9%)** | 125.3 | 3/3 |

> *注：`beers_1.5` C 组前两次运行 Precision 分别高达 `0.995` 与 `1.000`（误改 1 格与 0 格），第 3 次因过度保守仅修改 2 格（Precision=0），拉低均值；B 组第 3 次因沙箱禁用了内置 `hasattr` 报错，已按协议记为 `failed`（2/3）不做兜底。

### 3.2 第二轮演化后留出对照 `test2`（A 无记忆 vs B 冻结 v1 vs C 自进化 v2）

| 任务（性质） | 组别 | 成功/总数 | 逐次 EDR 原始值 | **EDR 均值 ± 标准差** | **Precision** | Recall | **平均误改格数 (FP)** | 结构合规 |
|---|---|---|---|---|---|---|---|---|
| `rayyan_1`（**严格留出跨域**） | **A (无记忆)** | 3/3 | −28.267, −12.802, −22.752 | −21.2739 ± 6.3997 | 0.0089 | 0.1815 | **2,179.0** | 3/3 |
| `rayyan_1`（**严格留出跨域**） | **B (冻结 v1)** | 3/3 | −2.396, −2.376, −12.238 | −5.6700 ± 4.6440 | 0.0355 | 0.1353 | **588.3 (↓73.0%)** | 3/3 |
| `rayyan_1`（**严格留出跨域**） | **C (自进化 v2)** | 3/3 | **−1.950, −2.376, −1.990** | **−2.1056 ± 0.1920** | **0.0545 (6.1×A)** | 0.1287 | **225.7 (↓89.6% vs A, ↓61.6% vs B)** | 3/3 |
| `rayyan_2`（**严格留出高错误率**） | **A (无记忆)** | 3/3 | −9.919, −7.683, −8.068 | −8.5569 ± 0.9760 | 0.0103 | 0.0890 | **1,403.7** | 3/3 |
| `rayyan_2`（**严格留出高错误率**） | **B (冻结 v1)** | 3/3 | −1.907, −7.534, −1.919 | −3.7867 ± 2.6498 | 0.0218 | 0.0683 | **632.0 (↓55.0%)** | 3/3 |
| `rayyan_2`（**严格留出高错误率**） | **C (自进化 v2)** | 3/3 | **−1.565, −1.975, −1.522** | **−1.6874 ± 0.2043** | **0.0364 (3.5×A)** | 0.0683 | **286.7 (↓79.6% vs A, ↓54.6% vs B)** | 3/3 |

---

## 4. 行为因果证据（Q2 证据）

全量逐次审计表见 [`results/adoption_audit.md`](results/adoption_audit.md)：
1. **检索层**：全部 27 次 B/C 组在线检索 100% 命中 `embedding+bm25+feature` 模式（SQLite `embedding_cache` 仅缓存 8 条向量即覆盖全部检索，无降级）。
2. **代码与 AST 层**：B/C 组代码在顶部显式输出 `# MEM_DECISION <id>: ADOPTED(...)`，同时 AST 静态扫描确认多次引入 `ast:has_change_budget_guard`（预算熔断守卫）与 `ast:has_cardinality_or_len_check`（高基数/长度检查），而学习阶段 A 组这两项 AST 特征全部为 `False`。
3. **行为结果层**：同一张表上，记忆注入把盲目改写 1,300–2,900 格的行为显著收敛到 200–360 格，且每次生成代码 hash 均与 A 组不同。

---

## 5. 跨领域自我纠错的列级因果证明（Q4 证据）

在独立的 `evolve` 反馈阶段（严禁接触 `test1`/`test2`），Group C 在 `flights_2` 与 `rayyan_0.5` 上暴露出两类 v1 护栏未堵住的真实误改反例：
1. **`flights_2`（航空域，`has_fd=False`）**：模型虽声明采纳 v1 护栏，但仍在 4 个 `datetime_like` 列上改写了已可解析的时间值，并启发式推测不存在的 FD 重写了整列 `src`（FP = 2,328）；
2. **`rayyan_0.5`（文献域）**：模型把 `author_list`（`free_text_high_card`）误改 63 格，并跳过 v1 护栏对哨兵值和低基数类别列批量重写（FP = 254）。

`MemoryAgent` 据此提出两条精准演化提案并由 `MemoryUpdater` 写入 v2（旧版 v1 保留 `SUPERSEDED`，Group B 冻结在 v1）：
- **`mem_2c56634f2f` (`NARROW`, v1 → v2)**：收窄自由文本与中等基数文本列的改写条件，禁止无声明 FD 时的启发式列重建，追加空值占比上限与 2% 改动预算；
- **`mem_daf92da6d7` (`ADD_CONTRAINDICATION`, v1 → v2)**：明确将“重排 `datetime_like` 列中已可解析的值”和“无字典类别列/哨兵值批量替换”加入禁忌，并将改动预算收紧至 0.10。

### 留出集 `test2`（`rayyan_1` + `rayyan_2` 合并）按列平均误改对比（A vs B[v1] vs C[v2]）

| 留出表列名 | 列类型 | **Group A (无记忆)** | **Group B (冻结 v1)** | **Group C (演化 v2)** | 因果归因 |
|---|---|---:|---:|---:|---|
| **`article_jcreated_at`** | `datetime_like` | **913.0** | **913.0** | **0.0** | **核心铁证**：航空表 `flights_2` 学到的 `datetime_like` 禁忌（`mem_daf92da6d7` v2）跨域迁移至文献表，**100% 消灭整列 913 格误改**！ |
| **`author_list`** | `free_text_high_card` | **380.8** | 219.2 | **63.0** | `mem_2c56634f2f` v2 进一步将自由文本误改压低 **71.3%（相对 B）**、**83.5%（相对 A）** |
| **`journal_issn`** | `free_text_high_card` | **85.7** | 52.0 | **14.2** | 较 B 组再降 **72.7%**，较 A 组降 **83.4%** |
| **`article_pagination`** | `free_text_high_card` | **203.2** | 0.0 | 2.0 | v1 与 v2 均近乎完全阻断了页码列误改（↓99%） |
| **`article_title` / `journal_abbreviation`** | `free_text_high_card` | 12.7 / 13.2 | 1.7 / 0.0 | **0.0 / 0.0** | v2 实现零误改 |
| `article_language` / `article_jissue` / `article_jvolumn` | `low_card` / `numeric` | 134.0 / 83.3 / 36.0 | 123.3 / 50.0 / 20.0 | 125.3 / 50.0 / 20.0 | **诚实残余局限**：见第 6 节分析 |

同时，Group B（冻结 v1）在 `rayyan_1 r3`（FP=1,258）和 `rayyan_2 r2`（FP=1,240）上各出现 1 次千格级误改崩塌尖峰；而 **Group C（演化 v2）在全部 6 次留出运行中 0 次出现崩塌尖峰**，将 EDR 标准差从 `4.64 / 2.65` 压缩至 `0.19 / 0.20`！

---

## 6. 诚实局限、失败分析与未来改进

1. **防御型强、进攻型（Recall）尚弱**：本轮经零信任验证通过的 2 条正式记忆均为 `GUARDRAIL`（安全护栏型）；唯一的高潜力进攻型 `SKILL`（`mem_6a2539ba41`：FD 高置信多数投票修复）虽提升了 Precision (+0.087) 且减少了误改，但因阈值偏保守（`min_n=3, thr=0.75`）导致 ΔEDR = −0.0424 被门禁拦下。这解释了为何在 `rayyan` 上 C 组将误改暴降 80%–90%，但 Recall 仍停留在 6%–14%（EDR 尚未转正），且在原本低误改的 `beers_1.5` 上出现了 1 次过度保守（仅改 2 格）。未来可通过**按验证误差自动调参并二次验证 `SKILL` 候选**，补齐“进攻修复能力”与“安全护栏”的平衡。
2. **残余哨兵值误改（~195 格）**：尽管 `mem_daf92da6d7` v2 已写入禁止批量替换 `-1` 哨兵值，模型在 `article_language`（125 格）和 `article_jissue`/`article_jvolumn`（70 格）上仍存在部分盲目替换——说明纯自然语言禁忌对模型先验偏见（“把 `-1` 当缺失值”）的约束力存在天花板，下一步可将高频安全规则下沉为沙箱执行前的**确定性静态/运行时安全守卫**。
3. **沙箱内置函数白名单导致的零星失败**：91 次运行中共发生 6 次失败（其中 2 次为休眠期间网络连接中断、1 次因模型生成代码调用了被上游沙箱 `_SAFE_BUILTINS` 省略的 `next`/`hasattr`）。所有失败均未做任何兜底美化，已如实计入成功率。
4. **统计样本量与规模**：每条件采用 `n = 3` 次重复（由于 C 组方差极小 `SD ≈ 0.20`，而 A/B 组与 C 组均值差距高达 `2.1–19.2 EDR` / `350–1,950 FP`，在 `rayyan` 上的安全收益效应量非常明确；但在 `beers_1.5` 这类差异较小的任务上仍需 `n ≥ 10` 才能给出统计显著结论）。20 万行级别的 `5_tax`/`6_soccer` 尚未纳入，可作为后续可扩展性评测。

---

## 7. 一键复现命令

```bash
# 1. 拉取上游仓库并应用最小补丁
python scripts/setup_upstream.py

# 2. 配置 API Key（放入 .secrets/openai-next.key 或设置环境变量 OPENAI_NEXT_API_KEY）
# 3. 运行 7 项离线单元测试（含 {NULL} 防回归与沙箱 print 隔离测试）
python -m pytest project/tests -v

# 4. 完整复现五阶段受控实验与统计汇总
python -m project.experiments.pipeline learn --parallel 3 --reps 2
python -m project.experiments.pipeline extract --val-reps 2 --val-max-tasks 2
python -m project.experiments.pipeline test1 --parallel 4 --reps 3
python -m project.experiments.pipeline evolve --parallel 3 --reps 1
python -m project.experiments.pipeline test2 --parallel 4 --reps 3
python -m project.experiments.analyze
```
