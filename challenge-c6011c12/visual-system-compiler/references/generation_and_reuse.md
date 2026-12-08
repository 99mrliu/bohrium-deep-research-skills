# Model-asset generation and reuse

## When to call the image model

Call `generate_image` only for assets that the case asks to add, replace, or visually reconstruct and that do not already have a usable canonical representation. Do not regenerate a supplied object merely to demonstrate a model call. When no new asset is needed, document that no generation was necessary and reuse the supplied assets.

The final series is still assembled by the deterministic compiler. This division prevents the image model from silently changing unrelated text, node counts or layout.

## Reference stack

1. The actual `/app/output/style_board.png` built from frozen tokens.
2. The previously accepted asset of the same role, if this is a variant or replacement.
3. The case-supplied scientific object reference, if different from the style reference.
4. At most two additional case-mandated material references.

Use `detail=fine` for Chinese text, dense surface detail, or small marks that must remain exact. Most isolated icon drafts use standard detail; after a defect is identified, a fine edit should point to the accepted image and style board.

## Prompt template

```text
Create ONE isolated [exact object role from case] for reuse across a scientific figure series.
Match the attached frozen style board: [font/style if relevant], outline [HEX and width],
view [front/side/other explicit view], flat/sectional treatment [explicit], background [HEX].
Use the attached scientific reference for the object's geometry and required features:
[feature list quoted from case]. Draw no additional objects, labels, arrows, scenery or logos.
There must be exactly one [object]. Return a square asset with the complete object visible
and a small even margin, not a finished figure or a contact sheet.
```

If the asset legitimately contains text (for example a display value), quote it exactly and separately verify the glyph at full resolution. Prefer keeping scientific labels in the SVG scene rather than baking them into raster assets.

## Acceptance and reuse

Open every returned asset. Reject scientifically wrong geometry, ambiguous parts, clipping, extra objects and deviation from the frozen palette. Record accepted path, SHA-256, prompt and references in `/app/work/asset_generation_log.jsonl`. Then declare one component id and reuse it on every stage.

Avoid generating a full series independently and hoping their assets match. Avoid tracing or erasing a generated image just to make its defects less visible. If two attempts do not yield an acceptable asset, retain a correct supplied original or use a scientifically appropriate SVG component; otherwise report `partial`.

## Replacements and style evolution

A replacement with the same scientific role should normally retain the component id so downstream references do not fork. Record old/new hashes and an explicit reason in the resolved manifest. A genuinely different role receives a new id and is added to the library without altering existing components.

For a deliberate global style change, update the token or canonical component and recompile the entire series. Do not mix manually restyled figures with compiler output. If a source figure contains unsupported complex content, preserve it as an immutable supplied raster component and disclose that only its placement—not its internal vector geometry—is editable.
