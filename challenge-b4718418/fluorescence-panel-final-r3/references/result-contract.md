# `result.json` 契约装配

根入口始终写入 `case_id`。优先级为包装器提供的 `case_id`/`caseId`，否则使用输入目录名；不会虚构平台案例编号。`figure.json`、`case.json`、`input.json` 与 `output_contract.json` 可提供 `output_contract`，也接受 `result_contract` 别名。

## 支持的声明形式

- 字段列表：`["case_id", "status", "figure_svg"]`；
- 字段映射：`{"figure_svg": "string", "figure_png": "string"}`；
- 带 `fields`、`outputs` 或 `required_fields` 的包装对象；
- JSON Schema 风格的 `properties`、`required`、`type`、`enum` 与 `additionalProperties`。

每个声明字段都会成为 `result.json` 的顶层字段。`figure_svg`、`figure_pdf`、`figure_png`、`figure_info_json`、`render_manifest_json` 分别映射到对应相对路径；`artifacts` 为路径映射，`outputs`/`files` 按声明类型输出数组或映射。状态、样品数、通道数、消息和错误列表也有明确映射。`additionalProperties=false` 时删除未声明的附加键，但保留统一要求的 `case_id`。

## 完成状态

无包装器契约时保留独立运行兼容状态 `status="success"`。存在契约时，所有已知必填字段均填充后使用 `complete`；未知必填字段以符合声明类型的空值保留，状态改为 `partial`，布尔 `success`/`complete` 字段同步为 `false`。状态的 `enum` 会用于选择合法取值。不得为了获得 `complete` 而猜测未知字段。

严格契约与真实公开 TIFF 的联合回归见包外 `outputs/failure-reproduction/red_test.py`；包内 `scripts/self_check.py` 另覆盖严格键集合、字段映射和未知必填字段的诚实 `partial`。
