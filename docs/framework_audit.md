# 框架审计报告：ai-data-science-team (`DataCleaningAgent`)

> 审计对象：`external/ai-data-science-team`（commit `4ffeb7f`，版本号 `0.0.0.9017`）。
> 核心源码：`ai_data_science_team/agents/data_cleaning_agent.py`、`ai_data_science_team/utils/sandbox.py`、`ai_data_science_team/templates/agent_templates.py`。

---

## 1. 原生执行流程与与 Benchmark 的冲突点

`make_data_cleaning_agent()` 基于 LangGraph 构建了固定状态机：
`recommend_cleaning_steps` → `create_data_cleaner_code` → `execute_data_cleaner_code`（子进程沙箱）→ 失败则循环 `fix_data_cleaner_code`（至多 `max_retries` 次）→ `report_agent_outputs`。

逐行审计源码后，发现 **5 处与 UniClean Benchmark 及跨平台实验直接冲突的默认行为**：

| # | 位置 | 原生行为 | 对本实验的危害 |
|---|---|---|---|
| 1 | `data_cleaning_agent.py:462-472, 613` | 即使设置 `bypass_recommended_steps=True`，仍硬编码注入 `DEFAULT_CLEANING_STEPS`（删缺失 >40% 列、均值/众数填补、删重复行、删缺失行、3×IQR 去极值） | **最高危口径污染**：直接破坏 UniClean 行数/列数/`index` 不变式，使对比失真 |
| 2 | `data_cleaning_agent.py:725-726` | 沙箱写死 `timeout=10` 秒、`memory_limit_mb=512` | 稍复杂的 pandas 分组清洗会超时，导致轨迹被超时失败主导 |
| 3 | `data_cleaning_agent.py:790-815` | `fix_data_cleaner_code` 的默认修复模板不携带调用方契约；若直接用字符串拼接追加带数据的契约，数据中的 `{NULL}` 会触发 `str.format()` 的 **`KeyError: 'NULL'`** | 历史上曾导致 `rayyan` 任务 100% 崩溃，且无法保留契约约束 |
| 4 | `sandbox.py:242-244` | 沙箱把 `_SAFE_BUILTINS["print"]` 开放给生成代码，但主进程通过解析子进程 `stdout` 的 JSON 接收结果 | 生成代码中一旦出现 `print(...)`，直接破坏 JSON IPC 协议报 `Sandbox returned non-JSON output` |
| 5 | `sandbox.py:304-308` | 子进程 `env` 仅传 `PATH`/`PYTHONPATH`/`PYTHONWARNINGS` | Windows 下缺少 `SYSTEMROOT`/`TEMP`/`TMP`/`PYTHONIOENCODING`，且 Linux 下缺少 BLAS 线程限制易触碰内存上限 |

---

## 2. 最小化向后兼容补丁方案（`patches/apply_ai_team_patch.py`）

遵循“最小修改、保留原有默认行为、可一键复现”原则，仅改动 2 个文件（共 +41 / -6 行），所有新增参数均带原默认值：

1. **`sandbox.py`**：
   - 在执行 `func(input_obj)` 期间使用 `io.StringIO()` 隔离 `sys.stdout`，防止用户代码 `print()` 污染 JSON 返回信道；
   - 新增可选参数 `env_extra: Dict[str, str] | None = None`，并自动透传 Windows 必需系统变量与 `PYTHONIOENCODING=utf-8`。
2. **`data_cleaning_agent.py`**：
   - `make_data_cleaning_agent` 新增可选参数：`recommended_steps_override`、`sandbox_timeout`、`sandbox_memory_mb`、`sandbox_env_extra`、`summary_max_chars`；
   - 在 `bypass_recommended_steps=True` 分支中，若提供 `recommended_steps_override`，则完全替代 `DEFAULT_CLEANING_STEPS`；
   - 在 `fix_data_cleaner_code` 中，利用 `node_func_fix_agent_code` 原生支持的 `{recommended_steps}` 占位符（`agent_templates.py:770`）安全注入调用方契约——`str.format()` **不会对占位符替换后的值做二次解析**，从根源免疫 `{NULL}` 或字典花括号引发的 `KeyError`；
   - 允许通过 `summary_max_chars` 压紧原生表摘要长度（设为 `1200` 字符，配合我们精简的 Tier 2 脏表画像），将单次 `prompt_tokens` 从 18 万压低至 ~3 千。

---

## 3. 回归验证

`project/tests/test_system.py` 中的专项单元测试已验证：
- `test_sandbox_print_isolation_and_windows_env`：含非法 JSON `print()` 的清洗函数在 Windows 沙箱正常执行返回正确 DataFrame；
- `test_fix_prompt_template_immune_to_literal_null_braces`：含 `{NULL}` 与字典字面量的 Brief 传入修复模板零报错；
- 真实模型冒烟测试 `rayyan_1`：触发 `FIX AGENT CODE` 后零 `KeyError` 顺利执行完成，`structure_ok=True`。
