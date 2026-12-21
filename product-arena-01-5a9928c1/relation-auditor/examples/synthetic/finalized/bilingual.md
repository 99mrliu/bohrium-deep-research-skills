# Bilingual translation with evidence

## synthetic-001

- Locator: `{"page": 1, "paragraph": 2}`
- Status: revised
- Rationale: Agent restored the exclusive restriction while preserving every hard anchor.

**Source**

The calibrated flux was 12.5% (range 8–16 mV), and only the treated group showed a significant increase [3].

**Target**

校准通量为 12.5%（范围 8–16 mV），且仅处理组显著增加 [3]。

## synthetic-002

- Locator: `{"caption": true, "figure": "Figure 2", "page": 2}`
- Status: revised
- Rationale: Agent restored Figure 2, the negative main clause, and the non-superiority comparison from the source.

**Source**

Figure 2: Although treatment B reduced the dose to 10 mg, it did not improve survival compared with treatment A.

**Target**

图 2：尽管处理 B 将剂量降至 10 mg，但与处理 A 相比，它并未提高存活率。

## synthetic-003

- Locator: `{"equation": "E = mc^2", "page": 2}`
- Status: revised
- Rationale: Agent restored the exact formula exponent and DOI URL from the source.

**Source**

Equation $E = mc^2$ was evaluated at 25 °C; see https://doi.org/10.1000/xyz123 and DOI 10.1234/abcd.5.

**Target**

在 25 °C 下评估了公式 $E = mc^2$；参见 https://doi.org/10.1000/xyz123 和 DOI 10.1234/abcd.5。

## synthetic-004

- Locator: `{"page": 3, "paragraph": 1}`
- Status: revised
- Rationale: Agent restored the threshold condition, pronoun antecedent, modality, negative cause, and citation range.

**Source**

If the signal exceeds 2.0 nM, it may indicate activation because inhibitor X is absent [4–6].

**Target**

如果信号超过 2.0 nM，它可能表明发生活化，因为抑制剂 X 不存在 [4–6]。

## synthetic-005

- Locator: `{"caption": true, "page": 3, "table": "Table 1"}`
- Status: revised
- Rationale: Agent restored 42 °C and applied the required glossary target 校准通量.

**Source**

Table 1 lists the calibrated flux at 37 °C and 42 °C.

**Target**

表 1 列出了 37 °C 和 42 °C 下的校准通量。
