# Source and evidence audit

Case: `synthetic-evidence-integrity-001`  
Validation: **passed**  
Errors: **0**

## Declared sources

| source_document_id | source_path | SHA256 | Extraction | Paragraphs |
|---|---|---|---|---:|
| SYN-PAPER-A | papers/paper-a.md | `21f3792dd16fab2c9c2e6fe8b2eaf294293443c7946f09fb6b10aa9e7c65a4a5` | extracted | 8 |
| SYN-PAPER-B | papers/paper-b.md | `757baf281e3a3523a588f79b7f8aefd47893ace7cb63fdb0d9d12ab3fcbbe886` | extracted | 8 |
| SYN-PAPER-C | papers/paper-c.md | `0991610d82dfaee305606f7353c15f0c6e222e0dcf49274144bb8de3d59fad44` | extracted | 8 |

## Preparation diagnostics

- `errors`: []
- `unbound_files`: []
- `missing_declared_files`: []
- `unsupported_files`: []

## Validation findings

- No validation errors. Every required reported value has a continuous quote in its declared source paragraph.

## Handoff boundary

The official DeepSeek Harness Agent, not these scripts, performs semantic reading and writes the semantic ledger. Failures above identify the exact ledger path to repair. A partial result is emitted even when validation fails.
