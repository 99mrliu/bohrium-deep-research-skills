# 独立恢复说明

本包是运行时生成的 `handoff.zip`。恢复不需要原 Skill、网络或第三方库，只需要 Python 3 标准库。

## 安全校验与解压

在校验前不要直接解压。将下列脚本保存为 `restore_check.py`，与 ZIP 放在同一目录；把 `handoff.zip` 替换为实际包名后运行 `python3 restore_check.py`。脚本拒绝绝对路径、`..`、反斜杠和重复成员，逐个读取成员以触发 CRC 检查，并对 `archive_contents.json` 列出的每个负载重算解压后 SHA-256。`archive_contents.json` 自身不列出自身哈希；有包外同名文件时还会逐字节比较，防止只信任包内自描述。

```python
import hashlib, json, pathlib, sys, zipfile
package = pathlib.Path("handoff.zip")
with zipfile.ZipFile(package) as z:
    names = z.namelist()
    assert len(names) == len(set(names)), "duplicate members"
    for name in names:
        p = pathlib.PurePosixPath(name)
        assert name and not name.startswith("/") and "\\" not in name
        assert ":" not in p.parts[0], "unsafe drive/ADS prefix"
        assert all(x not in ("", ".", "..") for x in p.parts)
    envelope = json.loads(z.read("archive_contents.json"))
    outside = package.parent / "archive_contents.json"
    if outside.exists():
        assert outside.read_bytes() == z.read("archive_contents.json")
    for item in envelope["members"]:
        h, size = hashlib.sha256(), 0
        with z.open(item["path"]) as f:  # EOF triggers CRC without loading a large member
            for block in iter(lambda: f.read(1024 * 1024), b""):
                h.update(block)
                size += len(block)
        assert h.hexdigest() == item["sha256"], item["path"]
        assert size == item["size"], item["path"]
    expected = {x["path"] for x in envelope["members"]} | {"archive_contents.json"}
    assert set(names) == expected, "unlisted or missing member"
    z.extractall(package.parent / "restored")
print("CRC, paths, sizes and payload SHA-256 verified")
```

`manifest.jsonl` 另将每个 `source_path` 映射到 `archive_path`，记录源 SHA-256、大小、mtime、权限、别名及有原文 locator 的版本关系。包内 `metadata_ledger.jsonl` 保留每条元数据断言，`relations.json` 汇总别名与显式版本图，`search_index.jsonl` 提供文本行定位，`issues.json` 和 `transaction_plan.json` 保留交接所需的失败恢复与计划上下文；当次 committed/already 动作在包外 `operations.jsonl`，避免把轮次动作写入要求字节收敛的包。恢复后可对照这些文件再次核验 `restored/archive/`。

## 可迁移边界

- ZIP 使用安全相对路径；源路径是证据键，归档路径可能对反斜杠、控制字符和 `%` 作确定性的百分号编码，映射以清单为准。
- ZIP 条目的时间规范化为 1980-01-01，权限规范化为 `0600`，以保证重跑包字节收敛；原始 mtime 和权限只保存在清单，恢复不会自动还原它们。macOS 的 NFD/NFC、大小写折叠及 Windows 保留名仍可能要求人工检查。
- 恢复的是已提交文件及说明，不证明源设备此后未变化，不执行云上传、异地副本、加密、保留期限或长期保存策略。
- 若结果为 `partial`，必须先读 `issues.json` 与 `failures_and_recovery`；缺源、冲突或包校验失败不能被恢复步骤“修复”为完成。
