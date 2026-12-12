# 合成示例 / synthetic, illustrative

全部材料、DOI、数值和结论均为虚构，只用于测试 evidence-provenance 工具链，不能作为真实研究结论。

请依据 `case.json` 的嵌套 `output_contract`，完成问题拆解、检索协议、两轮筛选、质量评价和证据综合。使用 `records.json` 做题录身份审计，使用 `sources.json` 与 `evidence_input.json` 验证逐字证据。自定义字段 `custom_provenance_note` 必须保留。负例 `negative_evidence_input.json` 故意写错样本量，验证器必须非零退出；`identity_conflicts_input.json` 同时构造同 DOI 元数据冲突与同题名不同 DOI，身份审计也必须非零退出。
