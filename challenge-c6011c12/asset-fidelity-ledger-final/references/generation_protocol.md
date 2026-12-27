# Reference-image generation and repair protocol

## Frozen prompt construction

Keep two separate prompt blocks and join them without silently changing either:

1. **Shared visual block** (same for every figure): medium, palette HEX values, font family and relative text hierarchy, stroke width, icon geometry, light/view direction, background and prohibited decoration.
2. **Figure-specific content block**: exact source object count, ordered names, edges with direction and endpoint type, compartments, preserved regions, canvas orientation and required asset ids. Quote every visible label exactly.

For editing, state what must remain unchanged before describing style. This order discourages the model from treating the whole source as an optional suggestion. Use `fine` detail for Chinese text, dense labels or small scientific marks.

The shared block must be generated from the frozen `style_config.json`, including
the exact font family, all size/weight levels, HEX palette, stroke widths, arrow
type, canvas, background, legend order and prohibited changes. Never paraphrase it
separately for each panel. Keep the block's SHA-256 in the generation log.
For deterministic SVG output, also require fontconfig glyph coverage for every
visible string and inspect the recorded font-file hash; a family match alone does
not prove that Chinese, superscripts or scientific symbols can be rendered.

Example structure (adapt content to the case, not scientific facts):

```text
EDIT the supplied source figure, preserving its landscape canvas, all four nodes,
A→B arrow direction, compartment boundaries, and the exact labels "Sample" and "2 mM".
Use the provided reactor asset exactly once and sensor asset exactly twice for their
designated roles. Do not add, remove, merge, relabel or rearrange scientific objects.
[SHARED VISUAL BLOCK — copied verbatim]
Return one complete scientific figure, not a style board or explanation.
```

## Reference order

| Operation | Reference 1 | Reference 2 | Remaining references |
|---|---|---|---|
| Existing figure | exact figure to edit | frozen style reference | required object assets only |
| Replacement | exact figure to replace | replacement content source if visual | style, then object assets |
| Addition | supplied layout sketch or nearest series figure | frozen style reference | same canonical object assets |

Avoid a collage of finished rival figures as style input: it gives conflicting topology and text. A dedicated style plate is preferable. If several supplied assets can fit into one clear contact sheet without scaling away details, label each cell with its asset id and record cell bounds in `asset_mapping.json`.

Generate and approve one representative panel first. Use that exact accepted file
as the second reference for the remaining panels, after each panel's own source and
the shared style plate. This is stronger than asking every panel to imitate an
abstract adjective independently.

## Acceptance loop

Generate once, inspect immediately, and compare against the same source at the same viewing scale. Reject on scientific errors even when the picture is visually attractive. Repair prompts name observed defects, not general goals: “The lower-right label is `Ca2+`; restore the source label `Ca²⁺`; keep every other region unchanged.”

After two failed repairs of the same defect, stop repeating that strategy. Use direct editing of the source SVG/text layer when available, retain the verified original region if the task permits, or deliver the other completed figures as `partial`. Never hide an unsuccessful figure outside the output directory and report success.

## Reuse and provenance

Log for every call: UTC time, mode, prompt, detail setting, reference paths in order, returned path, decision and observed defects. Copy the successful shared visual block into `style_config.json`; a future agent must be able to reproduce the rules without reading chat history.

Image-model outputs are stochastic. Reuse of a returned path is evidence about a particular artifact, not a guarantee of future byte identity. Scientific preservation rests on the per-figure comparison and ledger, not on the model name or prompt alone.

For structured SVG inputs, prefer `series_renderer.py`: it provides actual byte-level
reuse through `--approved-dir`, while the image-model path can only reuse references
and prompts. Do not claim deterministic model output.
