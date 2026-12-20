#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
SCRIPTS="$ROOT/../../scripts"
run_turn() {
  local spec="$1"
  local template="$2"
  local name="$3"
  local work="$ROOT/generated/$name/work"
  local output="$ROOT/generated/$name/output"
  mkdir -p "$work" "$output"
  python3 "$SCRIPTS/intake_turn.py" --spec "$ROOT/$spec" --work "$work" --output "$output"
  python3 - "$work/turn_packet.json" "$ROOT/$template" "$work/charter.json" <<'PY'
import json
import sys
packet = json.load(open(sys.argv[1], encoding="utf-8"))
charter = json.load(open(sys.argv[2], encoding="utf-8"))
for item in charter["items"]:
    if item.get("source_sha256") == "FILL_FROM_PACKET":
        key = item["source_key"]
        source = next(s for s in packet["sources"] if s["key"] == key)
        item["source_sha256"] = source["sha256"]
with open(sys.argv[3], "w", encoding="utf-8") as handle:
    json.dump(charter, handle, ensure_ascii=False, indent=2)
    handle.write("\n")
PY
  python3 "$SCRIPTS/check_charter.py" --packet "$work/turn_packet.json" --charter "$work/charter.json" --output "$output"
}
run_turn dual-turn.json dual-charter.json T01
run_turn ambiguous-turn.json clarification-charter.json T02
printf 'Synthetic example completed: %s\n' "$ROOT/generated"
