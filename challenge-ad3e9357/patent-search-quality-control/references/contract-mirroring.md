# 输出契约递归镜像

## 输入形式

支持两种 UTF-8 JSON 契约：

- JSON Schema 风格对象：`type`、`properties`、`items`、`required`、`additionalProperties`、`enum`、`const`、`default` 和本地 `$ref`；
- 简单模板对象：键表示必须保留的字段，值用于推断类型。

无论 `required` 是否列出，`properties` 中声明的字段都会镜像。根结果强制保留 `case_id`。当根契约是 `additionalProperties: false` 的严格对象时，仅 `case_id` 可作为未声明的强制信封字段。

## 投影规则

1. 用实际运行记录按字段名填充契约；安全别名仅用于常见同义字段，如 `run_status → status`、`search_results → candidates`。
2. 对象逐属性递归，数组逐元素按 `items` 递归；自由对象和无 `items` 数组保留实际值。
3. 严格对象裁掉未声明附加字段；非严格对象保留标准质量审计字段。
4. 实际值类型不符时不强行字符串化或 truthy 转换，而是使用类型安全缺省并记录字段路径。
5. 最终再次验证字段存在性、类型、`required`、`enum`、`const`、数组元素和严格附加字段限制。

## 类型安全缺省不是完成

| 声明类型 | 缺省值 |
|---|---|
| object | `{}` |
| array | `[]` |
| string | `""` |
| integer / number | `0` |
| boolean | `false` |
| null | `null` |

- 无实际值且无契约 `default`：缺省路径进入 `missing_fields`，G8 失败，最终至多为 `partial`。
- 使用契约声明的 `default`：路径进入 `defaulted_fields`，仍须说明，不能无声冒充实填值。
- 实际输入显式给出的空数组、空字符串、`false`、`0` 或 `null` 是记录值；其是否足以完成由相应质量门判断。
- `const` 和 `enum` 缺省只用于维持骨架类型；缺少实际值时仍记录缺失。

## 原子保存与校验边界

每个检查点先写同目录临时文件，再替换目标，避免中途留下半截 JSON。序列化禁止 NaN 和 Infinity。最终结构有效不等于语义完整：类型完全正确的空字段仍会出现在 `missing_fields` 并导致 `partial`。

本工具只实现上述通用子集，不声称是完整 JSON Schema 验证器；远程 `$ref`、条件组合、格式语义和业务规则不由脚本推断，未知或复杂语义应由上层明确记录。
