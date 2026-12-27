#!/bin/sh
# Run only against a dedicated, explicit demo root. All fixture data is SYNTHETIC.
set -eu

if [ "$#" -ne 1 ]; then
    echo "usage: sh run_example.sh DEMO_ROOT" >&2
    exit 2
fi
ROOT=$1
SKILL_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)

python3 "$SKILL_DIR/examples/make_fixture.py" --root "$ROOT"
python3 "$SKILL_DIR/scripts/evidence_audit.py" bootstrap \
    --case "$ROOT/input/case.json" \
    --output "$ROOT/output/result.json" \
    --reason "SYNTHETIC early partial before indexing"
python3 "$SKILL_DIR/scripts/native_index.py" \
    --input "$ROOT/input" \
    --output "$ROOT/work/native_index.json"
python3 "$SKILL_DIR/scripts/evidence_search.py" \
    --index "$ROOT/work/native_index.json" \
    --query "release-B" \
    --limit 10 \
    --output "$ROOT/work/search.json"
python3 "$SKILL_DIR/scripts/evidence_search.py" \
    --index "$ROOT/work/native_index.json" \
    --query "zxqvnoexisting80dd5ddc" \
    --output "$ROOT/work/search_empty.json"
python3 "$SKILL_DIR/scripts/evidence_search.py" \
    --index "$ROOT/work/native_index.json" \
    --query "administrative_note" \
    --output "$ROOT/work/search_field.json"
python3 "$SKILL_DIR/scripts/evidence_search.py" \
    --index "$ROOT/work/native_index.json" \
    --query "当前版本" \
    --output "$ROOT/work/search_cjk.json"
python3 "$SKILL_DIR/scripts/evidence_search.py" \
    --index "$ROOT/work/native_index.json" \
    --query "active release" --match all --exclude-path old-copy.txt \
    --output "$ROOT/work/search_all.json"
python3 "$SKILL_DIR/examples/make_answers.py" \
    --index "$ROOT/work/native_index.json" \
    --output "$ROOT/work/draft_valid.json" \
    --invalid-output "$ROOT/work/draft_invalid.json" \
    --gap-output "$ROOT/work/draft_no_evidence.json" \
    --conflict-output "$ROOT/work/draft_conflict.json" \
    --conflict-invalid-output "$ROOT/work/draft_conflict_invalid.json"
python3 "$SKILL_DIR/scripts/evidence_audit.py" audit \
    --index "$ROOT/work/native_index.json" \
    --draft "$ROOT/work/draft_valid.json" \
    --report "$ROOT/work/audit_valid.json"
python3 "$SKILL_DIR/scripts/evidence_audit.py" finalize \
    --index "$ROOT/work/native_index.json" \
    --draft "$ROOT/work/draft_valid.json" \
    --output "$ROOT/output/result.json" \
    --audit-report "$ROOT/work/audit_final.json"
python3 "$SKILL_DIR/scripts/evidence_audit.py" audit \
    --index "$ROOT/work/native_index.json" \
    --draft "$ROOT/work/draft_no_evidence.json" \
    --report "$ROOT/work/audit_no_evidence.json"
python3 "$SKILL_DIR/scripts/evidence_audit.py" finalize \
    --index "$ROOT/work/native_index.json" \
    --draft "$ROOT/work/draft_no_evidence.json" \
    --output "$ROOT/output/no_evidence_result.json" \
    --audit-report "$ROOT/work/audit_no_evidence_final.json"
python3 "$SKILL_DIR/scripts/evidence_audit.py" audit \
    --index "$ROOT/work/native_index.json" \
    --draft "$ROOT/work/draft_conflict.json" \
    --report "$ROOT/work/audit_conflict.json"
python3 "$SKILL_DIR/scripts/evidence_audit.py" finalize \
    --index "$ROOT/work/native_index.json" \
    --draft "$ROOT/work/draft_conflict.json" \
    --output "$ROOT/output/conflict_result.json" \
    --audit-report "$ROOT/work/audit_conflict_final.json"

set +e
python3 "$SKILL_DIR/scripts/evidence_audit.py" audit \
    --index "$ROOT/work/native_index.json" \
    --draft "$ROOT/work/draft_invalid.json" \
    --report "$ROOT/work/audit_invalid.json"
INVALID_AUDIT_EXIT=$?
python3 "$SKILL_DIR/scripts/evidence_audit.py" finalize \
    --index "$ROOT/work/native_index.json" \
    --draft "$ROOT/work/draft_invalid.json" \
    --output "$ROOT/output/invalid_result.json" \
    --audit-report "$ROOT/work/audit_invalid_final.json"
INVALID_FINAL_EXIT=$?
python3 "$SKILL_DIR/scripts/evidence_audit.py" audit \
    --index "$ROOT/work/native_index.json" \
    --draft "$ROOT/work/draft_conflict_invalid.json" \
    --report "$ROOT/work/audit_conflict_invalid.json"
INVALID_CONFLICT_EXIT=$?
set -e
if [ "$INVALID_AUDIT_EXIT" -ne 1 ] || [ "$INVALID_FINAL_EXIT" -ne 1 ] || [ "$INVALID_CONFLICT_EXIT" -ne 1 ]; then
    echo "invalid-citation/conflict tests failed: expected three exit 1 results, got $INVALID_AUDIT_EXIT/$INVALID_FINAL_EXIT/$INVALID_CONFLICT_EXIT" >&2
    exit 1
fi
python3 "$SKILL_DIR/examples/check_example.py" --root "$ROOT"
printf '%s\n' "SYNTHETIC example passed. Valid result: $ROOT/output/result.json" \
    "Invalid citation was retained for inspection: $ROOT/output/invalid_result.json"
