# Deep validation record (synthetic only)

## Baseline provenance

- Restored from attempt **174952**, score **69.00**, candidate `layout-native-slides`.
- The other local candidate maps to attempt **174955**, score **64**, and was not used as the implementation baseline.
- Public baseline commit: `e2d23811c38ca2f21b3d421b83b2407e42839c6e`.
- Deep GitHub directory is planned for `ppt-6ad93034/layout-native-slides-deep`; this validation run did not push GitHub.

## Failure reproductions

`python3 scripts/deep_self_test.py --root <new-dir>` initially produced **5 failures / 6 tests** on the 69 baseline:

1. create retained a template sentinel slide;
2. rich-text replacement collapsed three runs into one;
3. runtime workorder did not select adapt mode or the real starting deck;
4. numeric drift from 37 to 99 was published because quote existence was the only source check;
5. `fill_placeholder` was unsupported.

After the deep changes, the same suite is **6/6 pass**. The cross-slide shape-key rejection test also remains passing. The suite was then expanded with a workorder slide-count gate; final result is **7/7 pass**.

## Full regression

`bash examples/run_example.sh <new-dir>` passes edit, create, stale-guard and rollback flows.

| Metric | Observed |
|---|---:|
| Edit slides | 5 |
| Target pages | 2, 3, 4, 5 |
| Untargeted max changed-pixel ratio | 0.0 |
| Targeted max changed-pixel ratio | 0.005554167534180026 |
| Stale batch published | no |
| Stale attempt changed formal PPTX binary | no |
| Rollback normalized fingerprint match | true |
| Rollback PDF/PNG pages | 5 |
| Create PPTX/PDF/PNG pages | 2 |
| Create image aspect ratio | 2:1 |
| Create image crop offsets | all 0 |
| Template master/layout/theme parts | byte-unchanged |
| Workorder slide-count mismatch | rejected before publication |

## Determinism

Two clean full-regression runs were compared. All nine checks passed:

- edit diff metrics equal;
- edit after-deck fingerprint equal;
- edit template fingerprint equal;
- edit diff PNG hashes equal;
- create diff metrics equal;
- create after-deck fingerprint equal;
- create template fingerprint equal;
- create diff PNG hashes equal;
- top-level test metrics equal.

PPTX/PDF binary hashes are intentionally not required to match because ZIP/PDF metadata can contain timestamps.

## Visual inspection

Opened rendered PNGs for the edit control page, text target, geometry target, red diff, both create pages, placeholder-filled page and rich-text page. No visible clipping, accidental full-page reflow, image stretching or template sentinel remained. LibreOffice embedded Carlito in the PDF; desktop PowerPoint font parity is not claimed.

## Boundary

These are synthetic engineering validations, not official fixed-case results, official scores, scientific-quality certification or a measured improvement over the base Agent.
