# 数据语义、单位与行级谱系规则

## 1. 事实顺序

1. 实际文件字节、`case.json` 的 `data_files`/`constraints`、数据字典和 `task.md` 的明确字段，是分析依据。
2. 文件名或领域标签（包括 Concrete、Iris、Wine）只帮助定位，不证明字段含义、单位、分组或答案。
3. 主表只选一个。其他表用于字段和跨源一致性审计，绝不因为内容相似就拼接或堆叠。`analysis_plan.table_id` 明确本次统计总体。
4. 原始输入只读。每个输入先复制到 `source_snapshots/`，复制前后分别计算 SHA-256；原始路径、快照相对路径、文件大小、解析状态、表结构和 SQLite 查询写入 `source_manifest.json`。

## 2. CSV/TSV/TXT 与 SQLite

- 文本依次尝试 UTF-8 BOM、UTF-8、GB18030、UTF-16、Latin-1；记录实际成功编码。分隔符优先按 TSV 后缀，再用受限候选 `,  TAB  ;  |` 检测。所有单元格先按文本读取，避免把 `NA` 或前导零提前吞掉。
- 不再无条件把首行当表头。先按首行与后续行的数值/类别兼容性判断，并在证据不足时保守保留表头行为；无表头的首行必须作为数据保留。五列 Iris（前四列数值、`Iris-*` 类标）和十四列全数值 Wine 均按实际结构检测，不能吞掉首行。
- 无表头补名顺序：① 数据字典字段数与实际列数一致时，按 case 数据字典声明顺序；② 字典缺失或不足时，只有列数及全表数值/类别结构校验通过，才可采用 UCI Iris、Wine 或 Concrete 的标准位置字段名；③ 其他有数值证据的无表头表只给 `column_1` 等中性位置名。Concrete 九列模式使用 `age_days` 与 `compressive_strength_mpa`。这些规则只补字段名，绝不填数据、单位或预制统计结果，也不证明数据确来自 UCI。
- 每个文本表的 manifest 元数据记录 `header_detected`、检测方法和 `schema_assignment`。凡 `header_detected=False`，`result.json.uncertainty` 同步记录相同赋值、来源定位和“语义仍需确认”的限制；checker 从快照按该规则独立重建原始行哈希。
- SQLite 使用 URI `mode=ro` 和 `PRAGMA query_only=ON`。只从 `sqlite_master` 枚举用户表/视图，使用 `PRAGMA table_info` 读字段，然后对经过双引号转义的内省标识符执行 `SELECT *`。不执行任务文本中的任意 SQL，不写数据库。
- 每个源均保留字段列表、行数和解析元数据。跨源报告共有字段、行数、同位置文本差异、按缺失规则处理后的数值均值及投影是否一致。一致不等于同一来源，不一致也不会被自动覆盖。

## 3. 字段角色与单位

角色优先级：明确 `constraints`/分析参数 → 数据字典 `role` → `task.md` 中字段名附近的分组/结局语义 → 保守的低基数和唯一数值字段推断。任务字段匹配除完整字段名外，还识别下划线展开短语和有意义的独立分段；例如 `age_days` 可匹配 Age，`compressive_strength_mpa` 可匹配 Strength，但 `days`、`mpa` 等单位/通用片段不单独作为角色依据。最后一种保守推断必须在 `uncertainty` 标记，不能声称知道实验设计。主键只采用明确约束、数据字典或 SQLite `PRAGMA table_info` 声明的主键；未给键时明确写“未猜测键重复”。

单位只接受：

- 数据字典的 `unit`/`units`/`measurement_unit`；
- 字段名末尾显式括号单位；
- 白名单识别的显式单位后缀，例如 `response_mg`。

单位缺失、`unknown` 或含糊时记为 `null`，在报告写“未说明”。**不根据字段含义猜单位，不进行任何单位换算。** 不将 μg 当 mg，也不擅自把百分数除以 100。CI 和均值沿用原数值口径；单位未知时仍给数值，但不能补造物理量单位。

## 4. 缺失、重复与异常

- 默认缺失 token：空串、NA、N/A、NaN/nan、null/NULL、None、句点；`constraints.missing_tokens` 可追加精确 token。`-999` 只有被明确配置时才视为缺失。
- token 比较忽略首尾空白和大小写；原 token 和出现次数写入 `cleaning.missing`。数值转换失败的非空文本也置缺失并单列 `numeric_coercion_failed`。
- 不零填、不整行删除。每个变量用自己的有效 `n`；每次检验只排除该检验的分组/结局缺失，并在 `analysis_plan` 给出排除数。
- **完全重复**依据所有原始字段的规范化行哈希；同组所有成员标记 `exact_duplicate`。**键重复**只对指定键判断，标记 `key_duplicate`。键有缺失的行不进入键重复分组，因为“都不知道 ID”不是同一实体证据。两者分别计数；键重复可能是合法随访，不能等同完全重复。
- 本版本采取保守的 `mark_only` 清洗口径：即使有重复，也保留行并在统计解释中提醒独立性。若用户要求其他删除政策，本 Skill 不静默执行，需人工明确并修改规则后重跑。
- IQR 使用线性插值 Q1/Q3 和 1.5×IQR 围栏。越界仅标记 `iqr_outlier_flag`，不删除、不缩尾；围栏、源行号和计数均可复核。

## 5. cleaned 与 ledger 的对应

`cleaned.csv` 包含原始字段及以下谱系列：

- `_lineage_row_id = source_id::table:row:N`，其中 N 是不含表头的 1 起始源行；
- `_source_id`、`_source_table`、`_source_row`；
- `_raw_row_hash`：原始字段字典的 SHA-256；
- `_quality_flags`：该行所有动作的分号连接；
- `_cleaned_row_hash`：清洗后整行（不含此哈希字段自身）的 SHA-256。

`change_ledger.csv` 每行是一“源行 × 动作”，不是每单元格一条，因此同一源行可同时有缺失、完全重复、键重复和 IQR 标记。`before`/`after` 为 canonical JSON 文本；另存原始/清洗行哈希。未改变的行不必有 ledger 事件，但一定在 cleaned 中。

哈希序列化统一为：UTF-8、JSON 对象键排序、无多余分隔空白、非有限浮点转 `null`；cleaned 哈希排除 `_cleaned_row_hash` 自身。`lineage_check.py` 独立实现该算法，不导入 pipeline。行数和事件统计由真实文件生成。

## 6. 口径一致性

描述统计、检验、效应量、CI 和图均读取同一个 `cleaned` 内存表；cleaned 文件由该表写出。没有“清洗报告一套、统计另用原始表”的旁路。重复和 IQR 行保留时，均值和检验也包括它们；这不是推荐它们为独立重复测量，而是无删除政策下的透明选择。若需敏感性分析，应另建明确版本，不能覆盖本谱系。
