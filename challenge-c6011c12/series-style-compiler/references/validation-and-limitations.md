# Validation and limitations

## What `compile` and `verify` actually check

For every panel, the compiler records and/or rechecks:

- exact scientific text/title/description strings and their SHA-256;
- original non-generated element count and tag order;
- protected non-style attributes, including all geometric coordinates/transforms;
- canvas width, height, and viewBox orientation;
- frozen style hash on every root and embedded token CSS;
- exact role property values and stable semantic classes;
- resolved local `use`/symbol references and registered asset targets;
- source/output SHA-256 values and approved-output hash integrity.

`verify` additionally compares the current `style_tokens.json` and `style.css` to a fresh deterministic compilation of the style source. Any output-hash mismatch fails before other checks. To diagnose deliberate token drift in a test, one may update the stored hash in a disposable copy; production runs must never update an audit to make altered output pass.

A passing audit does not prove visual quality, correct scientific interpretation, accurate source data, or faithful model reconstruction. Inspect SVG/PNG visually and compare required object/node counts with the task independently.

## Incremental regression

The meaningful regression assertion is not merely “the command ran.” It is:

1. unchanged source + same panel ID/output + same frozen style -> prior approved SVG bytes are reused;
2. approved SVG hash still equals its original audit;
3. new/replacement sources compile against the identical `style_sha256`;
4. prior approved files are never written;
5. all resulting SVGs pass content and style verification;
6. new/replacement previews are actually rendered and inspected.

If the style changes, reuse is disabled. Compile all panels to a new output and retain the approved baseline unchanged. Do not claim frozen-style inheritance when style hashes differ.

## PNG rendering

`render_png.py` uses only already available local executables/modules. Auto priority is `rsvg-convert`, Inkscape, Chrome/Chromium, macOS `sips`, then CairoSVG. `CHROME_BIN` can identify a Chrome executable. Chrome uses an isolated temporary profile inside the preview output directory and removes it afterward.

The script validates PNG magic and IHDR dimensions and records pixel dimensions, byte count, backend, scale, and errors. It never creates a placeholder image. `--backend none --allow-missing` is a deterministic way to test unavailable-renderer behavior. `--allow-missing` permits a partial report with exit 0; otherwise incomplete rendering exits 3.

CairoSVG may be importable while its native `libcairo` is absent; this is reported as a real error. macOS `sips` has weaker SVG feature support than Chrome/vector-native tools (notably markers in some environments). QuickLook thumbnails are not used because their square thumbnail canvas can differ from the figure canvas. Always inspect previews rather than treating successful file creation as visual equivalence.

## Image-model boundary

Deterministic role compilation does not understand or faithfully restyle arbitrary raster artwork. Use `generate_image`/image editing with the source and required assets as `reference_images` for non-deterministic object reconstruction. Model output must be inspected, and raster output must not be represented as editable vector artwork. Faithful manual SVG reconstruction is required if full vector editability is mandatory. If that cannot be achieved, preserve the original content and disclose partial visual normalization.

Generated artwork re-enters the same role/token/asset/audit pipeline. The compiler cannot compare model-generated replacement semantics to the original automatically; that comparison remains an agent responsibility.

## Dynamic `output_contract`

`finalize_result.py` recognizes:

- `{"fields": [{"name": "svg_outputs", "type": "array", "artifacts": true}]}`;
- `{"fields": {"svg_outputs": {"type": "array"}}}`;
- `{"properties": {...}, "required": ["svg_outputs"]}`;
- `{"required": ["svg_outputs"], "optional": ["notes"]}`;
- a direct field map such as `{"svg_outputs": {"type": "array"}}`;
- a list of names, named descriptors, or single-entry maps.

Types: `any`, `array`/`list`, `object`/`dict`, `string`/`str`, `number`, `integer`, `boolean`/`bool`, and `null`. Fields marked `artifacts: true` or `format: path/filepath/file` have every string in nested strings/lists/objects checked as a real nonempty file under `--output-root`. Required empty values/collections fail unless `allow_empty` is true.

Every discovered field is emitted even when missing; missing required fields become `null` and produce `status: partial` plus explicit errors. Missing optional fields produce warnings. `case_id` is copied as the original JSON value. `--allow-missing` never converts partial to complete; it only allows a best-effort runtime to finish after writing the honest result.

The generic finalizer cannot infer semantics for unknown custom field types or prove that a nonempty file is visually correct. Supply actual values and use the compiler/render audits for those checks.
