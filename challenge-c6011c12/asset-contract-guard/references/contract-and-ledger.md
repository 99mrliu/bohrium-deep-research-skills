# Contract, packet, ledger, and audit formats

## Agent annotations are semantic input

`freeze.py` inventories machine-readable SVG facts, but it does not decide scientific meaning. The agent supplies:

```json
{
  "execution_mode": "model",
  "style_path": "style.json",
  "asset_map_path": "assets_map.json",
  "style_reference_images": ["optional_style.png"],
  "assets": [{"asset_id": "tube", "path": "tube.svg", "role": "user-specified role"}],
  "figures": [{
    "figure_id": "figure_a",
    "path": "source_a.svg",
    "output_svg": "figure_a_unified.svg",
    "output_png": "figure_a_unified.png",
    "protected_topology": {
      "orientation": "left_to_right",
      "basis": "Agent inspection of source and task annotation",
      "nodes": [{"node_id": "n1"}, {"node_id": "n2"}],
      "edges": [{"edge_id": "e1", "source": "n1", "target": "n2"}]
    },
    "required_text": ["Optional exact subset; defaults to all source text"],
    "asset_use": [{"asset_id": "tube", "count": 1, "stage": "sample"}]
  }]
}
```

Paths resolve relative to the annotation file. Supported orientation values include `left_to_right`, `right_to_left`, `top_to_bottom`, `bottom_to_top`, and other explicit labels. The four axial forms receive deterministic node-center ordering checks; all forms still require visual inspection. Node dictionaries may retain extra annotations such as the demo's `asset_id`.

Do not use `execution_mode: deterministic_fixture` for a real delivery. `audit.py` accepts that mode only when the ledger explicitly says it is synthetic and model-free.

## Model instruction packets

Each packet contains:

- current source and exact required asset reference paths, plus style-reference images;
- exact ordered protected text and agent-frozen topology;
- asset IDs, exact counts, source paths, roles/stages, and SHA-256;
- raw reusable style and asset-map configurations;
- editable SVG reconstruction rules and output filenames.

The agent must actually invoke image editing with these references. Packet generation itself never contacts a model. If references exceed the tool's per-call limit, sequential edits must cover all references and retain the current proposal. Record each actual call honestly.

## Placement/change ledger

```json
{
  "schema_version": "placement-change-ledger/v1",
  "case_id": "verbatim case id",
  "synthetic_fixture": false,
  "model": {"status": "completed", "calls": [{"operation": "edit", "references": ["..."]}]},
  "figures": [{
    "figure_id": "figure_a",
    "svg": "figure_a_unified.svg",
    "png": "figure_a_unified.png",
    "proposal": "proposals/figure_a.png",
    "assets": [{"asset_id": "tube", "instance": "figure_a:n1:tube", "sha256": "actual embedded-byte hash"}],
    "changes": [{"kind": "typography", "detail": "Font changed; protected strings unchanged"}]
  }]
}
```

Proposal paths resolve relative to the output directory; a path into `/app/work` may be absolute. Model records are self-reported provenance, not cryptographic or visual proof. The ledger's asset ID/hash multiset must equal the delivered SVG's actual embedded instances.

## Visual review

```json
{
  "inspector": "agent using read_image on rendered PNGs",
  "figures": [{
    "figure_id": "figure_a",
    "preview": "figure_a_unified.png",
    "status": "passed",
    "notes": "Inspected asset identity/counts, text, left-to-right flow, endpoints, clipping and shared style"
  }]
}
```

Use `failed` when appropriate. `passed` requires notes and an existing preview. Do not write visual review from SVG markup alone.

## Machine checks and their boundary

The audit separately reports `machine_status` and `visual_inspection.status`:

- SVG parsing and nonempty PNG existence;
- exact ordered source `<text>` strings and required text;
- protected node IDs/count, edge IDs/count and directed endpoints;
- root orientation and supported axial node-center ordering;
- required asset ID counts, decoded original-byte SHA-256, and declared instance hashes;
- actual SVG asset/hash multiset versus ledger;
- model completion/proposal evidence for real model mode;
- verbatim `case_id`, every dynamic output-contract field, nonempty values, and referenced path existence.

These checks do **not** prove scientific equivalence, visual similarity, correct icon appearance, or aesthetic quality. Strict exit 0 requires machine and visual passes. `--allow-visual-pending` returns 0 only for a machine-passed report explicitly marked `partial`; use it for local iteration, never to label delivery complete. Exit 1 denotes failed checks; exit 2 denotes partial visual status or an audit setup error.

## Dynamic output-contract parsing

The parser accepts common forms:

- dictionary mapping: `{"figures": {"type": "array"}, "status": "string"}`;
- list of strings: `["figures", "style_config"]`;
- list of descriptor dictionaries using `field`, `name`, or `key`;
- wrappers including `output_contract`, `fields`, `outputs`, `result_fields`, and nested common forms;
- JSON-Schema-like `properties` plus a `required` list.

Unknown descriptor metadata is retained. Duplicate names are merged and requiredness is conservative. `result.py template` always inserts verbatim `case_id` and every parsed field. If no contract can be extracted, freezing fails rather than inventing a delivery schema.
