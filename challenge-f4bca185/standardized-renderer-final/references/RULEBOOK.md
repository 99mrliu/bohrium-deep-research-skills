# 规则优先级与维护

本规则库只处理**已经结构化的抽取记录**，不含任何正式案例答案，也不把字面转换提升为科学冲突裁决。

## 执行顺序与冲突边界

按以下阶段执行；原始对象从不就地编辑：

1. **F：字段映射**。`field_rules.priority` 数值小者优先；同优先级按原始字段名字典序选择，保证确定性。多个别名映射到同一路径但值不同，仍保留全部原值，选择只用于标准化视图，并生成 `FIELD_ALIAS_CONFLICT`，不得视为科学裁决。
2. **M：缺失识别**。字符串 trim + casefold 后精确匹配 `missing_tokens`。`0` 不是 missing。缺值为 null，不填零、不插补。
3. **P：属性归一**。属性名经 Unicode NFKC、trim、casefold、空白折叠以及 `_`/`-` 归一后匹配。未知属性保留显示原文，不假设目标单位或允许范围。
4. **N：数字/区间解析**。支持十进制、合法千分位、科学计数、带符号数，以及 `-`、`–`、`—`、`to`、`..`、`~` 和括号逗号区间。负号与区间连字符由完整正则区分。两个端点分别保留，绝不计算中点。
5. **U：显式单位转换**。单位可来自值后缀或 unit 字段；两者冲突则阻断转换。仅已知属性、已知且维度一致的单位进入目标单位。转换统一为 `canonical = raw * scale + offset`，使用 Decimal、默认 12 位小数和 `ROUND_HALF_UP`。`value_exact` 等字段保存量化后的精确十进制文本，数值字段保存对应 JSON number。
6. **A：异常**。倒序区间不交换端点；允许范围在目标单位下检查，越界值保留并标记，不静默截断。
7. **D：上下文安全候选**。先计算 core/context/exact key，再标精确重复候选和 same-core-different-context。只标记，不删除、不聚合、不覆盖。
8. **G：事务式渲染与 gates**。先写 partial，再从同一最终行/结果对象生成数据、Markdown 和 JSON；所有 gates 通过且没有输入/契约错误才是 success。

## rules.json 结构

- `field_rules`：`id`、`priority`、`canonical`、`aliases`。
- `property_rules`：另含 `target_unit`、可选 `decimal_places` 与目标单位下的 `valid_min` / `valid_max`。
- `unit_rules`：`id`、`dimension`、`canonical`、`aliases`、精确十进制 `scale` / `offset`、人可读且可复算的 `formula`。摄氏度使用 `scale=1, offset=273.15`；百分数使用 `scale=0.01, offset=0`。
- `missing_tokens`：只放有明确缺失语义的 token。
- `duplicate_rules.core_fields`：标准化后来源、实体、属性和值/单位。
- `duplicate_rules.context_fields`：来源、实体、属性、条件文本、温度、压力、方法和来源定位。完整 context 相同才可成为精确重复候选。

## 如何维护

1. 新规则使用稳定、唯一、可引用的 ID；已有 ID 的语义不要静默改变。变更公式时同步修改版本和测试。
2. 新 alias 在同一规范化命名空间内不得指向两条规则；加载器发现歧义会非零失败，而不是猜一个。
3. 新属性的 `target_unit` 必须能匹配单位规则的 canonical，且维度一致；范围必须已换算到目标单位。
4. 新单位只用有限精度的精确十进制 scale/offset。仿射换算不能写成只乘比例；复合单位需要显式新增 alias，不依赖临时字符串猜测。
5. 新增 missing token 前确认它不会吞掉真实测量值。`unknown` 被视作未报告并进入复核，而不是事实值。
6. 重复键采取保守维护：增加 context 字段通常减少候选；删除 context 字段可能错并不同实验，必须用反例验证。任何情况下都不自动合并。
7. 至少用以下回归夹具验证：字段别名、仿射温度、比例、区间、缺值、未知单位、精确重复、same-core-different-context、CSV/制表符 TXT、重复 JSON 键、重复表格列、未知契约字段和损坏 artifact。检查全部 gates、退出码及重跑字节一致性。

## 已知边界

- context 中的温度/压力文本作为上下文原样参与 key；不会像主测量值那样自动换算，因此可能少报语义重复，但不会为追求召回而跨条件合并。
- 默认属性/单位表只是可维护的最小通用集合，不覆盖所有学科、复合单位、误差棒、限定符（约数、上下限）或复杂表格结构；不识别时保留并复核。
- 标准化重复候选不等于重复实验结论；同义属性归一不证明测量科学等价。
- `result.json` 不记录自身 hash；其余六个 artifact 均在 `result.json` 记录 SHA-256，四个核心数据 artifact 还在 gate 内固定 hash，避免自引用。
