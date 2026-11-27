# Memory Lifecycle & Audit Trail

Stats: `{'total_lineages': 8, 'total_versions': 10, 'active': 2, 'candidate': 0, 'rejected': 6, 'retired': 0, 'by_type_active': {'GUARDRAIL': 2, 'SKILL': 0}}`

## All Memory Versions

| memory_id | v | type | status | conf | retr | adopt | title | condition | contraindications |
|---|---|---|---|---|---|---|---|---|---|
| `mem_03b1f69a8d` | v1 | GUARDRAIL | REJECTED | 0.25 | 0 | 0 | 时间列仅补缺失不重排 | 目标列为datetime_like，且列中已有较高比例值可被至少一种常见格式解析；清洗计划涉及AM/PM转换、补前导零、统一分隔符或整体重排版时触发本保护。 | 仅当值不可解析且确定目标格式唯一时，可把不可解析值置为缺失或按明确规则修复；若全列解析失败率高或任务明确要求统一时间表示，才可局部重排，但仍需改动预算。 |
| `mem_0e99b82731` | v1 | SKILL | REJECTED | 0.25 | 0 | 0 | 时间列：幂等规范化+双格式置信门控 | 列为 datetime_like 且主导粒度是时刻（HH:MM[:SS]，含或不含 AM/PM）。先用严格文法统计两种候选格式（24h、12h+AM/PM）的覆 | 若同一列同时存在日期与时间、或存在区间（'9:00-17:00'）、含时区/非数字标记，应放弃解析；若 24h 与 12h 格式覆盖率接近（都 < 0.8），禁 |
| `mem_13c04251c6` | v1 | GUARDRAIL | REJECTED | 0.25 | 0 | 0 | 已合规值勿重写，编辑限于违规单元 | 当对某列做批量格式标准化（补单位、加%、去非数字字符、改大小写/标题化）且该列中已存在大量本身可解析/合法的值时，这些值不应被改动；只有不满足该列主导格式或不满 | 若该列 >=80% 的单元都不满足任何有效格式（真正的系统性格式混乱，如全部缺失分隔符、全部带不可解析单位），则允许整列重写；若列是 all_missing 或 |
| `mem_2020780f42` | v1 | GUARDRAIL | REJECTED | 0.25 | 0 | 0 | 标识型数值列禁止数字抽提重写 | 列元数据为 numeric，但取值呈标识符语义（长度固定/有前导零/有分隔符结构，如电话、邮编、机构编号、账号），且整列取值基本互不相同或呈高基数时。 | 仅当列中存在明确可枚举的度量值且存在可计算的数值范围（如金额、计数）时，才可做数值规范化；若无法确认语义，即使检测到少量脏字符也只做 strip/空白修复，不得 |
| `mem_2c56634f2f` | v1 | GUARDRAIL | SUPERSEDED | 0.90 | 21 | 21 | 高基数自由文本禁止改写 | 目标列被识别为free_text_high_card或高基数medium_card_text，且没有可靠FD/字典约束可判定唯一正确写法时，不得对该列非空内容做 | 低基数类别列在FD高置信多数投票下可修复；若列只是缺失令牌归一化（如空串转'empty'）可执行；若存在明确且经校验的编码字典，可仅映射非法码值而非自由文本。 |
| `mem_2c56634f2f` | v2 | GUARDRAIL | ACTIVE | 0.85 | 21 | 21 | 高基数自由文本禁止改写 | 目标列被识别为 free_text_high_card 或 medium_card_text 时，仅允许写入缺失标记(统一 token)或去除首尾空白；任何对非 | 低基数类别列在 has_fd=True 且经校验多数投票下可修复；若列只是缺失令牌归一化（如空串转 'empty'）且该列空值占比≤50% 可执行；若存在明确且 |
| `mem_6a2539ba41` | v1 | SKILL | REJECTED | 0.25 | 0 | 0 | FD高置信多数投票修复 | 表存在函数依赖（has_fd=True），且待修列可由一组确定键列分组；组内非空样本数>=3，且候选值占比>=0.75时，才用组内多数值修复该组的空值或少数异常 | 无FD或确定键基数过高/含大量缺失；目标列为free_text_high_card、datetime_like或标识型数值列；组内样本过少、多数占比不足0.75 |
| `mem_ccae746e86` | v1 | SKILL | REJECTED | 0.25 | 0 | 0 | 数值带单位列：格式主导度门控规范化 | 列被识别为 numeric_with_unit（取值形如 '<num><可选单位>'）。先用正则统计可解析率与带单位率：仅当可解析率 >= 0.8（格式主导）时 | 若取值含区间/范围符号（如 '1-2'、'5~8'）、含多组数字、或以区间文本为主，则禁止抽取单一数字；若可解析率 < 0.8（格式杂乱、自由文本混入）应放弃整 |
| `mem_daf92da6d7` | v1 | GUARDRAIL | SUPERSEDED | 0.90 | 21 | 19 | 非空值禁全局格式重写 | 任何清洗计划提出对目标列中所有非空值统一做正则抽取、大小写转换、单位补全、去分隔符或时间重排版时，必须触发本保护；尤其当列内已有大量合规值时。 | 仅当绝大多数非空值均不满足最低合规模式、且清洗目标明确为修复空值/解析失败值时可局部执行；若列是free_text_high_card或标识型数值列，即使格式看 |
| `mem_daf92da6d7` | v2 | GUARDRAIL | ACTIVE | 0.85 | 21 | 19 | 非空值禁全局格式重写 | 任何清洗计划提出对目标列中所有非空值统一做正则抽取、大小写转换、单位补全、去分隔符或时间重排版时，必须触发本保护；尤其当列内已有大量合规值时。 | 仅当绝大多数非空值均不满足最低合规模式、且清洗目标明确为修复空值/解析失败值时可局部执行；若列是free_text_high_card或标识型数值列，即使格式看 |

## Validation Logs

| ts | memory_id | v | decision | ΔEDR | ΔPrec | ΔFalseEdits | note |
|---|---|---|---|---|---|---|---|
| 2026-11-27T12:35:02Z | `mem_13c04251c6` | v1 | **CONFLICT** | -0.1484 | -0.0124 | 15.3 | tasks=['hospital_0.5', 'flights_0.5'] pairs=3 mean_ΔEDR=-0.1484 mean_ΔPrec=-0.0124 mean_ΔFalseEdits=+15.3 adopted=3/3 |
| 2026-11-27T12:37:35Z | `mem_2020780f42` | v1 | **CONFLICT** | -0.2101 | -0.1760 | 38.8 | tasks=['hospital_0.5', 'beers_0.5'] pairs=4 mean_ΔEDR=-0.2101 mean_ΔPrec=-0.1760 mean_ΔFalseEdits=+38.8 adopted=4/4 |
| 2026-11-27T15:36:59Z | `mem_ccae746e86` | v1 | **CONFLICT** | -0.4943 | -0.2866 | 173.0 | tasks=['hospital_0.5'] pairs=1 mean_ΔEDR=-0.4943 mean_ΔPrec=-0.2866 mean_ΔFalseEdits=+173.0 adopted=1/1 |
| 2026-11-27T15:38:25Z | `mem_0e99b82731` | v1 | **CONFLICT** | -0.1932 | 0.0299 | -11.0 | tasks=['flights_0.5'] pairs=2 mean_ΔEDR=-0.1932 mean_ΔPrec=+0.0299 mean_ΔFalseEdits=-11.0 adopted=2/2 |
| 2026-11-27T15:41:04Z | `mem_6a2539ba41` | v1 | **REJECT** | N/A | N/A | N/A | compliance_failed: proposes dropna/drop_duplicates, violating row-count invariant |
| 2026-11-27T15:43:33Z | `mem_daf92da6d7` | v1 | **ACCEPT** | 3.6351 | 0.4269 | -603.7 | tasks=['hospital_0.5', 'flights_0.5'] pairs=3 mean_ΔEDR=+3.6351 mean_ΔPrec=+0.4269 mean_ΔFalseEdits=-603.7 adopted=3/3 |
| 2026-11-27T15:45:27Z | `mem_2c56634f2f` | v1 | **ACCEPT** | 2.7576 | 0.3669 | -466.5 | tasks=['hospital_0.5', 'flights_0.5'] pairs=4 mean_ΔEDR=+2.7576 mean_ΔPrec=+0.3669 mean_ΔFalseEdits=-466.5 adopted=3/4 |
| 2026-11-27T15:46:06Z | `mem_03b1f69a8d` | v1 | **CONFLICT** | -0.4167 | -0.2583 | 124.0 | tasks=['flights_0.5'] pairs=1 mean_ΔEDR=-0.4167 mean_ΔPrec=-0.2583 mean_ΔFalseEdits=+124.0 adopted=0/1 |
| 2026-11-27T15:51:12Z | `mem_6a2539ba41` | v1 | **CONFLICT** | -0.0424 | 0.0868 | -4.0 | tasks=['hospital_0.5', 'beers_0.5'] pairs=3 mean_ΔEDR=-0.0424 mean_ΔPrec=+0.0868 mean_ΔFalseEdits=-4.0 adopted=3/3 |

## Evolution & Status Events

| ts | memory_id | v | event | detail |
|---|---|---|---|---|
| 2026-11-27T12:31:16Z | `mem_13c04251c6` | v1 | EXTRACTED | GUARDRAIL: 已合规值勿重写，编辑限于违规单元 |
| 2026-11-27T12:31:16Z | `mem_2020780f42` | v1 | EXTRACTED | GUARDRAIL: 标识型数值列禁止数字抽提重写 |
| 2026-11-27T12:31:16Z | `mem_ccae746e86` | v1 | EXTRACTED | SKILL: 数值带单位列：格式主导度门控规范化 |
| 2026-11-27T12:31:16Z | `mem_0e99b82731` | v1 | EXTRACTED | SKILL: 时间列：幂等规范化+双格式置信门控 |
| 2026-11-27T12:35:02Z | `mem_13c04251c6` | v1 | STATUS->REJECTED | tasks=['hospital_0.5', 'flights_0.5'] pairs=3 mean_ΔEDR=-0.1484 mean_ΔPrec=-0.0124 mean_ΔFalseEdits=+15.3 adopted=3/3 |
| 2026-11-27T12:37:35Z | `mem_2020780f42` | v1 | STATUS->REJECTED | tasks=['hospital_0.5', 'beers_0.5'] pairs=4 mean_ΔEDR=-0.2101 mean_ΔPrec=-0.1760 mean_ΔFalseEdits=+38.8 adopted=4/4 |
| 2026-11-27T15:36:59Z | `mem_ccae746e86` | v1 | STATUS->REJECTED | tasks=['hospital_0.5'] pairs=1 mean_ΔEDR=-0.4943 mean_ΔPrec=-0.2866 mean_ΔFalseEdits=+173.0 adopted=1/1 |
| 2026-11-27T15:38:25Z | `mem_0e99b82731` | v1 | STATUS->REJECTED | tasks=['flights_0.5'] pairs=2 mean_ΔEDR=-0.1932 mean_ΔPrec=+0.0299 mean_ΔFalseEdits=-11.0 adopted=2/2 |
| 2026-11-27T15:41:04Z | `mem_6a2539ba41` | v1 | EXTRACTED | SKILL: FD高置信多数投票修复 |
| 2026-11-27T15:41:04Z | `mem_daf92da6d7` | v1 | EXTRACTED | GUARDRAIL: 非空值禁全局格式重写 |
| 2026-11-27T15:41:04Z | `mem_2c56634f2f` | v1 | EXTRACTED | GUARDRAIL: 高基数自由文本禁止改写 |
| 2026-11-27T15:41:04Z | `mem_03b1f69a8d` | v1 | EXTRACTED | GUARDRAIL: 时间列仅补缺失不重排 |
| 2026-11-27T15:41:04Z | `mem_6a2539ba41` | v1 | STATUS->REJECTED | compliance_failed: proposes dropna/drop_duplicates, violating row-count invariant |
| 2026-11-27T15:43:33Z | `mem_daf92da6d7` | v1 | STATUS->ACTIVE | tasks=['hospital_0.5', 'flights_0.5'] pairs=3 mean_ΔEDR=+3.6351 mean_ΔPrec=+0.4269 mean_ΔFalseEdits=-603.7 adopted=3/3 |
| 2026-11-27T15:45:27Z | `mem_2c56634f2f` | v1 | STATUS->ACTIVE | tasks=['hospital_0.5', 'flights_0.5'] pairs=4 mean_ΔEDR=+2.7576 mean_ΔPrec=+0.3669 mean_ΔFalseEdits=-466.5 adopted=3/4 |
| 2026-11-27T15:46:06Z | `mem_03b1f69a8d` | v1 | STATUS->REJECTED | tasks=['flights_0.5'] pairs=1 mean_ΔEDR=-0.4167 mean_ΔPrec=-0.2583 mean_ΔFalseEdits=+124.0 adopted=0/1 |
| 2026-11-27T15:51:12Z | `mem_6a2539ba41` | v1 | STATUS->REJECTED | tasks=['hospital_0.5', 'beers_0.5'] pairs=3 mean_ΔEDR=-0.0424 mean_ΔPrec=+0.0868 mean_ΔFalseEdits=-4.0 adopted=3/3 |
| 2026-11-27T16:00:42Z | `mem_2c56634f2f` | v2 | NARROW | 在 flights_2 上该 guardrail 被声明为 ADOPTED，但仍对 medium_card_text 列 src 造成 TP=0 / FP=2295 的整列改写（整轮 FP=2328，EDR=-4.00，Precision= |
| 2026-11-27T16:00:42Z | `mem_daf92da6d7` | v2 | ADD_CONTRAINDICATION | rayyan_0.5 上该 guardrail 被判定 SKIPPED（理由为“没有全局格式重写”），但同一运行里低基数类别列 article_language FP=121、数值列 article_jissue FP=50 与 artic |