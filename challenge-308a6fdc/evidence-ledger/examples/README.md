# 合成示例，非正式案例结果

本目录全部内容都是**合成示例，非正式案例结果**，不是平台固定案例、白板、预测答案或正式测评输出。示例只覆盖 direct 转写、derived 相对变化复算、保守相关措辞和样本量冲突。

## 文件

- `materials/observations.txt`：合成原始记录，行号供 quote 锚定。
- `manuscript.md`：带 `[C-*]` 稳定论断标记的可编辑合成稿。
- `claims.json`：Agent 应编写的论断台账，含 3 条 claim 与 1 个开放 conflict。
- `case.json`：合成 output_contract。
- `result_fields.json`：合成真实字段值；相对 artifact 路径按下方运行目录解析。

## 成功路径

从 bundle 根目录（含 `SKILL.md`）执行；`examples/output/` 是明确标注的合成示例运行输出，不是正式案例答案：

```bash
mkdir -p examples/output
cp examples/manuscript.md examples/output/manuscript.md
cp examples/claims.json examples/output/claims.json
cp examples/result_fields.json examples/output/result_fields.json
python3 -B scripts/audit_evidence.py \
  --case examples/case.json \
  --claims examples/output/claims.json \
  --manuscript examples/output/manuscript.md \
  --fields examples/output/result_fields.json \
  --materials-root examples \
  --out-dir examples/output \
  --artifact-field manuscript_path \
  --artifact-field evidence_ledger_path \
  --strict
```

预期摘要（仅为合成预期）：进程退出 0；`audit.json.status = "pass"`；`result.json.status = "complete"`；`partial = false`；3/3 claims 机械通过，errors=0，warnings=0，missing_result_fields=0。`uncertainty` 中仍有 1 个开放的样本量 conflict，这不因机械通过而消失。输出目录包含实际 `manuscript.md`、`claims.json`、`result_fields.json`，并生成 `audit.md`、`audit.json`、`result.json`。

## 失败路径（临时副本，自动清理）

仍从 bundle 根目录执行。以下仅修改临时 ledger 的派生式，把乘数从 100 改为 1000；不修改合成原件：

```bash
python3 - <<'PY'
import json
from pathlib import Path
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory(prefix="failure-", dir=".") as temp:
    temp_path = Path(temp)
    ledger = json.loads(Path("examples/claims.json").read_text(encoding="utf-8"))
    ledger["claims"][1]["derivation"]["expression"] = "(after - before) / before * 1000"
    bad_ledger = temp_path / "claims.json"
    bad_ledger.write_text(json.dumps(ledger, ensure_ascii=False), encoding="utf-8")
    completed = subprocess.run([
        sys.executable, "scripts/audit_evidence.py",
        "--case", "examples/case.json",
        "--claims", str(bad_ledger),
        "--manuscript", "examples/output/manuscript.md",
        "--fields", "examples/output/result_fields.json",
        "--materials-root", "examples",
        "--out-dir", str(temp_path),
        "--artifact-field", "manuscript_path",
        "--artifact-field", "evidence_ledger_path", "--strict"
    ], check=False)
    audit = json.loads((temp_path / "audit.json").read_text(encoding="utf-8"))
    codes = {issue["code"] for issue in audit["issues"]}
    assert completed.returncode == 2, completed.returncode
    assert "DERIVED_MISMATCH" in codes, codes
    assert audit["partial"] is True
    result = json.loads((temp_path / "result.json").read_text(encoding="utf-8"))
    assert result["_audit"]["status"] == "fail"
    print("synthetic failure path: expected exit 2 and DERIVED_MISMATCH confirmed")
PY
```

失败仍写出审计和 result，临时目录退出后删除。该负向测试只证明指定算术冲突能被发现，不覆盖所有异常或语义错配。
