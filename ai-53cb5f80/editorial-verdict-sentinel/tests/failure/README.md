# 故意失败夹具

这是 **SYNTHETIC FAILURE FIXTURE，非 P01，不用于估计分数**，与 `examples/result.json` 隔离。

`missing_protection.json` 从完整手工裁决复制后故意制造两处问题：

1. SYN-001 为 `应保留`，但 `deletion_loss` 被留空，无法完成删除损失反证。
2. SYN-006 为 `应修改`，但整个 `must_preserve` 字段被删除，缺少不可损失信息。

在 `skill/` 目录运行：

```bash
set +e
python3 -B scripts/verdict_audit.py audit \
  --input examples/normalized_case.json \
  --judgments tests/failure/missing_protection.json \
  --output tests/failure/audit.json
rc=$?
set -e
test "$rc" -eq 1
python3 -B - <<'PY'
import json
from pathlib import Path
report = json.loads(Path('tests/failure/audit.json').read_text(encoding='utf-8'))
actual = {(item['candidate_id'], item['code']) for item in report['checks']}
expected = {('SYN-001', 'E_REQUIRED_EMPTY'), ('SYN-006', 'E_MISSING_FIELD')}
assert report['summary']['error_count'] == 2
assert actual == expected, actual
print('PASS: failure fixture returned 1 and detected exactly two protection errors')
PY
```

本次实际结果：退出码 1；`audit.json` 状态为 `fail`，覆盖仍完整，但恰有 2 个错误：

- `SYN-001 / E_REQUIRED_EMPTY / deletion_loss`；
- `SYN-006 / E_MISSING_FIELD / must_preserve`。

上述 Python 断言已执行并通过。该夹具只证明 lint 能发现缺字段/缺保护，不证明它能识别语义上错误但字段齐全的裁决。
