#!/usr/bin/env bash
# Run the complete synthetic example and executable positive/negative checks.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/operations-risk-example.XXXXXX")"
PREVIEW_DIR="${OPERATIONS_RISK_PREVIEW_DIR:-${TMPDIR:-/tmp}/operations-risk-preview-$$}"
mkdir -p "$PREVIEW_DIR"
cleanup() { rm -rf "$TMP_ROOT"; }
trap cleanup EXIT
OUT="$TMP_ROOT/output"
WORK="$TMP_ROOT/work"
mkdir -p "$OUT" "$WORK"
cd "$SKILL_DIR"

python3 scripts/bootstrap.py \
  --case examples/case.json --task examples/task.md --materials examples/materials \
  --work "$WORK" --output "$OUT" --spec-out "$WORK/schedule_spec.json"

python3 - "$OUT" "$WORK" <<'PY'
import json, pathlib, sys
out, work = map(pathlib.Path, sys.argv[1:])
result = json.loads((out/'result.json').read_text(encoding='utf-8'))
assert result['status'] == 'partial'
assert result['case_id'] == 'SYNTH-OPS-001'
assert result['candidate_assessment']['audited_plan_count'] == 3
assert result['custom_unmapped_field']['status'] == 'partial'
assert (work/'schedule_spec.json').is_file()
template = json.loads((work/'schedule_spec.json').read_text(encoding='utf-8'))
assert template['planning']['budget_cap'] == '200.00' and template['planning']['deadline_days'] == '1'
assert set(template['selected_parameters']) == {'temperature_C', 'matrix', 'replicates'}
resource_refs = {r['id']: r['provenance']['source_ref'] for r in template['resources']}
assert resource_refs == {
    'EQ-PREP': '$.resource_contract.equipment[0]',
    'EQ-READ': '$.resource_contract.equipment[1]',
    'MAT-SYNTHETIC-KIT': '$.resource_contract.reagents[0]',
    'OP-A': '$.resource_contract.resources[0]',
    'OP-B': '$.resource_contract.resources[1]',
}
materials = json.loads((work/'material_sources.json').read_text(encoding='utf-8'))
assert len(materials) == 1 and materials[0]['status'] == 'text_read'
assert 'SYNTHETIC MATERIAL' in materials[0]['text_preview']
bad = next(p for p in result['candidate_assessment']['plans'] if p['plan_id'] == 'CAND-C-DELIBERATELY-INVALID')
assert bad['audit_status'] == 'fail' and bad['failed_check_count'] == 6, bad['failed_check_count']
print('bootstrap assertions: PASS (early partial, 3 candidates, deliberate audit failures)')
PY

# Bind the authored example to the real bootstrap source identities in this run.
python3 - "$WORK/schedule_spec.json" "$TMP_ROOT/runbook.json" <<'PY'
import json, pathlib, sys
template = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'))
spec = json.loads(pathlib.Path('examples/runbook.json').read_text(encoding='utf-8'))
spec['sources'] = template['sources']
pathlib.Path(sys.argv[2]).write_text(json.dumps(spec, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
PY

python3 scripts/compile_runbook.py \
  --case examples/case.json --task examples/task.md --spec "$TMP_ROOT/runbook.json" \
  --work "$WORK" --output "$OUT"

python3 - "$OUT" <<'PY'
import json, pathlib, struct, sys
from decimal import Decimal
out = pathlib.Path(sys.argv[1])
schedule = json.loads((out/'schedule.json').read_text(encoding='utf-8'))
result = json.loads((out/'result.json').read_text(encoding='utf-8'))
case = json.loads((pathlib.Path('examples')/'case.json').read_text(encoding='utf-8'))
assert result['status'] == 'complete', result['status']
assert result['case_id'] == 'SYNTH-OPS-001'
for field in case['output_contract']['required_fields']:
    assert field in result, field
assert result['custom_unmapped_field'] == {
    'status': 'partial', 'value': None,
    'reason': "No source-grounded mapping is available for organizer-required field 'custom_unmapped_field'."
}
base = schedule['baseline']
scenario = schedule['scenarios'][0]
expected_base = {
 'PREP-CONTROL': ('0','60'), 'PREP-TREATED': ('60','120'),
 'CONDITION-CONTROL': ('60','90'), 'CONDITION-TREATED': ('120','150'),
 'READ-CONTROL': ('120','210'), 'READ-TREATED': ('300','390'),
 'QC-PREP': ('120','180'), 'ANALYZE': ('390','435'), 'REPORT': ('450','480')
}
expected_down = dict(expected_base)
expected_down.update({'READ-CONTROL': ('300','390'), 'READ-TREATED': ('390','480'),
                      'ANALYZE': ('480','525'), 'REPORT': ('540','570')})
for sched, expected in ((base, expected_base), (scenario, expected_down)):
    actual = {r['task_id']:(r['start_minute'],r['end_minute']) for r in sched['tasks']}
    assert actual == expected, (sched['scenario_id'], actual)
    assert sched['total_incremental_cost'] == '176.00'
    assert sched['total_incremental_cost_exact'] == '176'
    assert all('incremental_cost_exact' in row for row in sched['tasks'])
    assert not sched['unscheduled_tasks']
    assert not sched['errors'], sched['errors']
    for resource in {rid for row in sched['tasks'] for rid in row['resource_ids']}:
        rows = sorted((r for r in sched['tasks'] if resource in r['resource_ids']), key=lambda r: Decimal(r['start_minute']))
        for left, right in zip(rows, rows[1:]):
            assert Decimal(right['start_minute']) >= Decimal(left['end_minute']), (sched['scenario_id'], resource, left, right)
assert base['makespan_minutes'] == '480'
assert scenario['makespan_minutes'] == '570'
assert schedule['comparisons'][0]['makespan_delta_minutes'] == '90'
assert schedule['comparisons'][0]['cost_delta'] == '0.00'
assert base['deadline_minutes'] == '1440' and base['deadline_exceeded'] is False
assert base['dependency_critical_path']['task_ids'] == ['PREP-CONTROL','CONDITION-CONTROL','READ-CONTROL','ANALYZE','REPORT']
assert base['dependency_critical_path']['duration_minutes'] == '270'
assert 'approximation' in base['schedule_chain']['label']
assert (out/'comparison.svg').stat().st_size > 1000
assert (out/'comparison.svg').read_text(encoding='utf-8').count('class="dep handoff"') == 2
png = (out/'comparison.png').read_bytes()
assert png.startswith(b'\x89PNG\r\n\x1a\n') and len(png) > 1000
width, height = struct.unpack('>II', png[16:24])
assert width == 1800 and height > 500
validation = json.loads((out/'validation.json').read_text(encoding='utf-8'))
assert validation['status'] == 'complete' and not validation['scientific_errors'] and not validation['schedule_errors']
quality = json.loads((out/'quality_report.json').read_text(encoding='utf-8'))
assert quality['status'] == 'pass'
assert quality['parameter_decisions']['decision_count'] == 3
assert quality['executability']['task_count'] == 9
assert quality['evidence']['claim_count'] == 23 and quality['evidence']['claims_with_evidence'] == 23
optimization = json.loads((out/'optimization_report.json').read_text(encoding='utf-8'))
assert optimization['constraint_headroom'] == {
    'deadline_slack_minutes':'960', 'budget_headroom_exact':'24',
    'deadline_source':'strictest authored/contract deadline applied by scheduler',
    'budget_source':'strictest authored/contract budget applied by scheduler'}
assert len(optimization['bottlenecks']) == 4 and len(optimization['probes']) == 3
assert all(probe['hypothetical'] for probe in optimization['probes'])
inventory = json.loads((out/'schedule.json').read_text(encoding='utf-8'))['baseline']['inventory_audit']
assert inventory['items'][0]['status'] == 'reorder' and inventory['items'][0]['projected_remaining'] == '0'
for field in ('quality_report','parameter_decisions','evidence','inventory','optimization_report','execution_checklist'):
    assert field in result and result[field] not in (None, [], {}), field
print('compile assertions: PASS (exact 480/570 min, 176.00 cost, +90 min, no overlaps, dynamic fields, SVG/PNG)')
print('deep quality assertions: PASS (3 decisions, 9 executable tasks, 23 backlinks, inventory reorder, 3 hypothetical probes)')
print(f'PNG preview: {width}x{height}')
PY

# Exercise the other disruption form: fixed release delay, not duration inflation.
python3 - <<'PY'
import json, pathlib, sys
sys.path.insert(0, 'scripts')
from scheduler import run_schedule
spec = json.loads(pathlib.Path('examples/runbook.json').read_text(encoding='utf-8'))
delayed = run_schedule(spec, {'id':'fixed_delay_test','resource_unavailable':[],
                             'task_delays':[{'task_id':'PREP-CONTROL','delay_minutes':'20'}]},
                       'fixed_delay_test')
row = next(r for r in delayed['tasks'] if r['task_id'] == 'PREP-CONTROL')
assert (row['start_minute'], row['end_minute'], row['duration_minutes']) == ('20', '80', '60')
assert delayed['total_incremental_cost_exact'] == '176'
print('fixed-delay what-if: PASS (release +20, duration unchanged)')

def task(tid, minutes, mode):
    return {'id':tid, 'dependencies':[], 'duration_minutes':minutes, 'time_mode':mode,
            'incremental_cost':'0', 'parameters':{}, 'records':['synthetic_log'],
            'handoff_minutes':'0', 'handoff':{}}
calendar_spec = {'case_id':'SYNTH-OPS-001', 'planning':{'availability_windows':[[0,10],[20,40]]},
                 'resources':[], 'tasks':[task('ELAPSED','15','elapsed'), task('WORKING','15','working')]}
calendar = run_schedule(calendar_spec)
calendar_rows = {r['task_id']:(r['start_minute'],r['end_minute']) for r in calendar['tasks']}
assert calendar_rows == {'ELAPSED':('0','15'), 'WORKING':('20','35')}
print('calendar semantics: PASS (elapsed crosses global gap; working waits for next window)')
constraint_spec = {'case_id':'SYNTH-OPS-001', 'planning':{'deadline_days':'0.01','budget_cap':'0.5'},
                   'resources':[], 'tasks':[task('ONE','15','working')]}
constraint_spec['tasks'][0]['incremental_cost'] = '1'
constraint = run_schedule(constraint_spec)
assert constraint['deadline_minutes'] == '14.4' and constraint['status'] == 'partial'
assert {e['code'] for e in constraint['errors']} == {'DEADLINE_EXCEEDED','BUDGET_EXCEEDED'}
print('constraint status: PASS (14.4-minute deadline and exact budget violation => partial)')
PY

# Canonical-shape, exact-arithmetic and authored-parameter regressions.
python3 - <<'PY'
import copy, json, pathlib, sys
from decimal import Decimal
sys.path.insert(0, 'scripts')
from common import audit_candidates, dec, dstr, exact_product, exact_sum
from compile_runbook import validate_authored_parameters
from scheduler import run_schedule, validate_schedule_rows
case = json.loads(pathlib.Path('examples/case.json').read_text(encoding='utf-8'))
probe = copy.deepcopy(case)
probe['candidate_plans'][0]['parameters']['temperature_C'] = '22'
probe['candidate_plans'][0]['parameters']['matrix'] = 'unlisted_matrix'
audit = audit_candidates(probe)['plans'][0]
assert audit['plan_id'] == 'CAND-A' and audit['version'] == 'CAND-A'
failed = {c['check_id'] for c in audit['checks'] if c['status'] == 'fail'}
assert {'domain:temperature_C:step', 'domain:matrix:enum'} <= failed, failed
probe = copy.deepcopy(case)
probe['candidate_plans'][0].update({
    'cost_items': [{'unit_price':'201', 'quantity':'1', 'subtotal':'201'}],
    'total_cost':'201', 'est_days':'2'})
failed = {c['check_id'] for c in audit_candidates(probe)['plans'][0]['checks'] if c['status'] == 'fail'}
assert {'cost:budget', 'calendar:est_days'} <= failed, failed
probe = copy.deepcopy(case)
probe['candidate_plans'][0]['cost_items'] = [None, {'unit_price':'1', 'quantity':'1'}]
checks = audit_candidates(probe)['plans'][0]['checks']
assert any(c['check_id'] == 'cost:0:object' and c['status'] == 'fail' for c in checks)
assert any(c['check_id'] == 'cost:1:arithmetic' and c['status'] == 'fail' for c in checks)
left = Decimal('123456789012345678901')
right = Decimal('987654321098765432109')
assert exact_product(left, right) == Decimal(int(left) * int(right))
large = Decimal('10000000000000000000000000000')
assert dstr(exact_sum([large, Decimal('1')])) == '10000000000000000000000000001'
print('canonical candidate audit: PASS (version, range.step, enum.values, budget/deadline, malformed items)')
print('exact arithmetic: PASS (>40-digit product and sum without context rounding)')
spec = json.loads(pathlib.Path('examples/runbook.json').read_text(encoding='utf-8'))
bad_spec = copy.deepcopy(spec)
bad_spec['selected_parameters']['temperature_C'] = '22'
bad_spec['tasks'][0]['parameters']['matrix'] = 'unlisted_matrix'
codes = {e['code'] for e in validate_authored_parameters(bad_spec, case)}
assert {'PARAMETER_OFF_GRID', 'PARAMETER_ENUM_INVALID'} <= codes, codes
limited = run_schedule(spec, contract_limits={'deadline_days':'0.1', 'budget_cap':'100'})
codes = {e['code'] for e in limited['errors']}
assert {'CONTRACT_DEADLINE_RELAXED', 'CONTRACT_BUDGET_RELAXED', 'DEADLINE_EXCEEDED', 'BUDGET_EXCEEDED'} <= codes, codes
assert limited['deadline_minutes'] == '144' and limited['budget_cap_exact'] == '100'
print('authored parameters and contract caps: PASS (off-grid/enum rejected; stricter contract applied)')
base = Decimal('10000000000000000000000000000')
big_spec = {'planning':{'budget_cap':str(base + 1)}, 'resources':[], 'tasks':[{
    'id':'BIG', 'dependencies':[], 'duration_minutes':'1', 'incremental_cost':str(base),
    'parameters':{}, 'records':['synthetic'], 'handoff_minutes':'0', 'handoff':{}}]}
big_schedule = run_schedule(big_spec)
assert big_schedule['total_incremental_cost_exact'] == str(base)
assert not any(e['code'] == 'BUDGET_EXCEEDED' for e in big_schedule['errors'])
scheduled = {
    'A': {'start':Decimal('0'), 'end':Decimal('100'), 'resource_ids':['R']},
    'B': {'start':Decimal('10'), 'end':Decimal('20'), 'resource_ids':['R']},
    'C': {'start':Decimal('30'), 'end':Decimal('40'), 'resource_ids':['R']},
}
by_id = {key:{'dependencies':[]} for key in scheduled}
overlaps = validate_schedule_rows(scheduled, by_id, {key:Decimal(0) for key in scheduled})
assert len(overlaps) == 2, overlaps
print('large-cost scheduling and nonadjacent overlap validation: PASS')
PY

cp "$OUT/comparison.png" "$PREVIEW_DIR/comparison.png"

# Keep only UTF-8 text/JSON/SVG artifacts in the shipped example output.
EXAMPLE_OUT="$SKILL_DIR/examples/output"
mkdir -p "$EXAMPLE_OUT"
for name in plan.json runbook.md schedule.json booking_sheet.md validation.json comparison.svg result.json candidate_assessment.json quality_report.json parameter_decisions.json evidence_ledger.json optimization_report.json optimization.md execution_checklist.md; do
  cp "$OUT/$name" "$EXAMPLE_OUT/$name"
done
rm -f "$EXAMPLE_OUT/comparison.png"

# Negative tests must block and retain unscheduled tasks rather than dropping them.
for test_name in unknown_dependency cycle no_feasible_slot unknown_resource; do
  NEG_WORK="$TMP_ROOT/$test_name-work"
  NEG_OUT="$TMP_ROOT/$test_name-out"
  NEG_SPEC="$TMP_ROOT/$test_name.json"
  mkdir -p "$NEG_WORK" "$NEG_OUT"
  TEST_NAME="$test_name" SPEC_OUT="$NEG_SPEC" BASE_SPEC="$TMP_ROOT/runbook.json" python3 - <<'PY'
import json, os, pathlib
spec = json.loads(pathlib.Path(os.environ['BASE_SPEC']).read_text(encoding='utf-8'))
name = os.environ['TEST_NAME']
if name == 'unknown_dependency':
    task = dict(spec['tasks'][-1])
    task['id'] = 'BAD-UNKNOWN'
    task['dependencies'] = ['DOES-NOT-EXIST']
    spec['tasks'].append(task)
elif name == 'cycle':
    spec['tasks'][0]['dependencies'] = ['REPORT']
elif name == 'no_feasible_slot':
    reader = next(r for r in spec['resources'] if r['id'] == 'EQ-READ')
    reader['availability_windows'] = [[0, 30]]
    reader['booking_slots'] = [[0, 30]]
    reader['provenance']['origin'] = 'proposed'
elif name == 'unknown_resource':
    spec['tasks'][-1]['operator_id'] = 'OP-MISSING'
pathlib.Path(os.environ['SPEC_OUT']).write_text(json.dumps(spec, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
PY
  set +e
  python3 scripts/compile_runbook.py --case examples/case.json --task examples/task.md \
    --spec "$NEG_SPEC" --work "$WORK" --output "$NEG_OUT" >"$TMP_ROOT/$test_name.log"
  rc=$?
  set -e
  if [ "$rc" -ne 2 ]; then
    echo "negative test $test_name returned $rc, expected 2" >&2
    exit 1
  fi
  TEST_NAME="$test_name" NEG_OUT="$NEG_OUT" python3 - <<'PY'
import json, os, pathlib
out = pathlib.Path(os.environ['NEG_OUT'])
name = os.environ['TEST_NAME']
result = json.loads((out/'result.json').read_text(encoding='utf-8'))
schedule = json.loads((out/'schedule.json').read_text(encoding='utf-8'))
assert result['status'] == 'blocked'
codes = {e['code'] for e in json.loads((out/'validation.json').read_text(encoding='utf-8'))['schedule_errors']}
expected = {'unknown_dependency':'UNKNOWN_DEPENDENCY', 'cycle':'CYCLE_DETECTED', 'no_feasible_slot':'NO_FEASIBLE_SLOT', 'unknown_resource':'UNKNOWN_RESOURCE'}[name]
assert expected in codes, (name, codes)
assert schedule['baseline']['unscheduled_tasks']
assert (out/'comparison.svg').is_file() and (out/'comparison.png').is_file()
print(f'negative {name}: PASS (exit 2, {expected}, unscheduled retained)')
PY
done

# Reusing an output directory must neither reuse a stale audit nor hide changed source bytes.
STALE_DIR="$TMP_ROOT/stale-case"
mkdir -p "$STALE_DIR/materials" "$STALE_DIR/work" "$STALE_DIR/output"
cp examples/case.json "$STALE_DIR/case.json"
cp examples/task.md "$STALE_DIR/task.md"
cp examples/materials/synthetic_notes.txt "$STALE_DIR/materials/synthetic_notes.txt"
python3 scripts/bootstrap.py --case "$STALE_DIR/case.json" --task "$STALE_DIR/task.md" \
  --materials "$STALE_DIR/materials" --work "$STALE_DIR/work" --output "$STALE_DIR/output" >/dev/null
python3 - "$STALE_DIR" <<'PY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
template = json.loads((root/'work/schedule_spec.json').read_text(encoding='utf-8'))
spec = json.loads(pathlib.Path('examples/runbook.json').read_text(encoding='utf-8'))
spec['sources'] = template['sources']
for evidence in spec.get('evidence', []):
    source = str(evidence.get('source_path', ''))
    if source.endswith('case.json'):
        evidence['source_path'] = str(root/'case.json')
    elif source.endswith('task.md'):
        evidence['source_path'] = str(root/'task.md')
    elif source.endswith('synthetic_notes.txt'):
        evidence['source_path'] = str(root/'materials/synthetic_notes.txt')
(root/'runbook.json').write_text(json.dumps(spec, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
PY
python3 scripts/compile_runbook.py --case "$STALE_DIR/case.json" --task "$STALE_DIR/task.md" \
  --spec "$STALE_DIR/runbook.json" --work "$STALE_DIR/work" --output "$STALE_DIR/output" >/dev/null
python3 - "$STALE_DIR/case.json" <<'PY'
import json, pathlib, sys
path = pathlib.Path(sys.argv[1])
case = json.loads(path.read_text(encoding='utf-8'))
case['candidate_plans'][0]['total_cost'] = '169'
path.write_text(json.dumps(case, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
PY
set +e
python3 scripts/compile_runbook.py --case "$STALE_DIR/case.json" --task "$STALE_DIR/task.md" \
  --spec "$STALE_DIR/runbook.json" --work "$STALE_DIR/work" --output "$STALE_DIR/output" >/dev/null
stale_rc=$?
set -e
python3 - "$STALE_DIR/output" "$stale_rc" <<'PY'
import json, pathlib, sys
out = pathlib.Path(sys.argv[1])
assert int(sys.argv[2]) == 2
result = json.loads((out/'result.json').read_text(encoding='utf-8'))
validation = json.loads((out/'validation.json').read_text(encoding='utf-8'))
first = result['candidate_assessment']['plans'][0]
assert any(c['check_id'] == 'cost:total' and c['status'] == 'fail' and c['observed'] == '169' for c in first['checks'])
codes = {e['code'] for e in validation['scientific_errors']}
assert 'SOURCE_HASH_MISMATCH' in codes and 'SOURCE_CURRENT_BYTES_CHANGED' in codes, codes
assert result['status'] == 'blocked'
print('stale audit/source mutation: PASS (cost recomputed as 169 mismatch; changed bytes blocked)')
PY

# Missing input still writes an honest blocked checkpoint rather than only a traceback.
MISSING_OUT="$TMP_ROOT/missing-output"
set +e
python3 scripts/bootstrap.py --case "$TMP_ROOT/does-not-exist.json" --task examples/task.md \
  --materials examples/materials --work "$TMP_ROOT/missing-work" --output "$MISSING_OUT" >/dev/null
missing_rc=$?
set -e
python3 - "$MISSING_OUT" "$missing_rc" <<'PY'
import json, pathlib, sys
out = pathlib.Path(sys.argv[1])
assert int(sys.argv[2]) == 2
result = json.loads((out/'result.json').read_text(encoding='utf-8'))
assert result['status'] == 'blocked' and result['failure']['stage'] == 'bootstrap'
assert 'output_contract_limitation' in result
print('missing input: PASS (exit 2 and blocked result.json persisted)')
PY

printf 'ALL EXAMPLE TESTS PASSED\nPNG retained outside bundle: %s\n' "$PREVIEW_DIR/comparison.png"
