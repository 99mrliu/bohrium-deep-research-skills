# Artifact contract

All Skill resources are UTF-8 text. Runtime JSON/TSV/Markdown are UTF-8; PNGs remain under `--work`.

## `result.json`

Created early and replaced after extraction. `case_id` is unchanged. Every original `output_contract` field is present with a type-shaped placeholder. `status=partial` means extraction may be ready but the scientific task is unanswered. `_ocr_evidence_ledger` separates pipeline state from task completion. The agent must answer the actual case, set `task_adaptation_required=false` and a case-specific `result_scope`, then finalize.

Supported contract shapes: field-to-schema object, object with `fields`, or list of strings/objects with `name`. Non-nullable types reject `null` at finalization.

## `pages/doc-NNN/page-NNNN.txt`

Selected page text. Healthy pages use native Poppler text. OCR pages use primary raw line text. Failed OCR with native text is explicitly labeled `pdftotext_fallback`.

## `pages/doc-NNN/page-NNNN.json` and `.tsv`

Written for every attempted OCR page. JSON includes image dimensions, PSM, native state/text, render DPI, lines/tokens, and `dual_pass`. Each line contains:

- `text`, `bbox`, `bbox_normalized`, mean word `confidence`;
- `tokens` with text, boxes, confidence, `contains_digit`, and optional suggestions;
- `consensus_score`, `consensus_peer_text`, `consensus_status`, `review_reasons`.

`bbox` is `[left, top, width, height]` in rendered pixels from the top left. Normalized boxes use the same order relative to image width/height. TSV retains normalized line/token rows with the header:

```text
level	page	block	paragraph	line	word	left	top	width	height	confidence	text
```

## `blocks.jsonl`

One object per native page block or OCR line. IDs are stable within a run. OCR blocks include page, pixel bbox, backend, confidence, consensus, peer text, review reasons, dual-pass PSMs, and rendered-image path. Native blocks have null geometry/confidence because this workflow does not invent them.

## `ocr_text.md`

Page-labelled transcript combining native, raw OCR, and labeled fallback text. `[No readable text recovered.]` is a status marker, not source text.

## `review_queue.json`

Stable `review_id` values for missing input, document/render/OCR failures, empty OCR, low confidence, dual-pass disagreement, and numeric uncertainty. Each item identifies the block/page and exact PNG when available.

## `review_resolutions.json`

Agent-written `resolutions` array. Every queued ID must appear exactly once. Each entry requires `action` (`accept`/`correct`/`unreadable`), a nonempty `note`, and `image_sha256` matching the current PNG. The finalizer rejects missing, duplicate, unknown, or stale receipts.

## `audit.json`

Configuration, Python/platform metadata, tool paths, source hashes, native metrics/routing, OCR attempts, consensus summaries, warnings, and document errors.

## `manifest.json` and `delivery_audit.json`

The manifest lists output sizes and SHA-256 hashes, excluding itself and the delivery audit. The delivery audit records structural validation and unresolved review count. Neither proves semantic correctness. Rendered PNGs are intentionally not copied into output or the Skill.
