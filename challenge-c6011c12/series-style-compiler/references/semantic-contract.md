# Semantic SVG contract

## Purpose

The compiler is a downstream presentation compiler, not a scientific-layout engine. It consumes a working SVG whose visible leaves have stable functional roles. Annotation is an agent task because scientific meaning cannot safely be inferred from an arbitrary fill color or path shape.

## Role annotation

Use `data-role="role-name"` on every visible leaf:

- `rect`, `circle`, `ellipse`, `line`, `polyline`, `polygon`, `path`;
- `text` (nested `tspan` inherits and has stale presentation overrides removed);
- `use` and `image`.

A class named `role-name` is accepted when `data-role` is absent. Compilation emits `class="ssc role-name"` and explicit `data-role`. Role names match `[a-z][a-z0-9-]*` and must exist in `style.roles`.

A `g` or `symbol` may carry a role inherited by descendant leaves. Prefer explicit leaf roles when siblings have different functions. Definition contents are skipped except `symbol`; old `marker`, `clipPath`, `mask`, and `pattern` definitions are retained rather than destructively rewritten. `foreignObject` fails explicitly. Original `<style>` blocks are superseded and removed.

Example before annotation:

```svg
<rect x="20" y="40" width="100" height="50" fill="red"/>
<text x="30" y="70" font-family="Comic Sans MS">Control</text>
```

After annotation, with no geometry/text change:

```svg
<rect data-role="node" x="20" y="40" width="100" height="50" fill="red"/>
<text data-role="label" x="30" y="70" font-family="Comic Sans MS">Control</text>
```

Compilation removes the old presentation values and applies the resolved role. The `x`, `y`, `width`, `height`, and `Control` string remain protected.

## Protected content

For each original non-generated element, the verifier compares tag order and every attribute except deliberate presentation mutations. The mutable set is:

- `class`, `style`, `data-role`, and the inherited-role bookkeeping attribute;
- fill/stroke/font/opacity/color/marker properties managed by the style compiler;
- `href` and `xlink:href` only on a `<use data-asset="...">` resolved by an asset binding;
- generated series/style hashes on the root.

This is stronger than comparing only `d` or `points`: an accidental `id`, `x`, `y`, `viewBox`, `transform`, `data-*`, or other non-style attribute change fails. Text/title/description strings are compared exactly. Canvas `width`, `height`, and `viewBox` are compared separately as orientation evidence. Generated style, marker, and symbol subtrees carry `data-ssc-generated="series-style-compiler"` and are excluded from original-node counts.

The check does **not** establish that a source figure is scientifically correct. It establishes that compilation did not alter its supplied scientific content.

## SVG symbols and namespaces

The parser uses the standard SVG and XLink namespaces and emits both namespace declarations when needed. Every `<use>` must resolve to a local ID. Internal `#symbol-id` references are checked for dangling targets. External `file.svg#icon` references must first be registered as asset bindings; the compiler does not fetch URLs.

For a mapped asset, the target must be exactly one `<use>` with the binding's ID and matching `data-asset`. The target's geometry is unchanged; its local `href` and `xlink:href` point to the generated symbol. Asset-internal IDs and `url(#...)`/local-href references are prefixed to prevent collisions.

## Hard failures

Compilation exits 2 for, among other things:

- unknown or missing semantic roles on visible leaves;
- malformed JSON/XML, unsupported role properties, token cycles, or unknown tokens;
- any protected text, geometry, orientation, or node-count change;
- a duplicate/ambiguous/missing asset target, wrong asset identity, or disallowed stage;
- dangling or unregistered external `<use>` references;
- an unsafe output path or a requested output directory equal to the approved directory.

Fix inputs rather than weakening the check. If a role's scientific mapping is genuinely unknown, leave that panel uncompiled and report partial instead of guessing.
