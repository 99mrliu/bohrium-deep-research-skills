# 合成最小示例（非正式案例）

文件：

- `make_fixtures.py` 用 python-pptx、PyMuPDF、Pillow 现场生成 5 页 starting PPTX、真实 template、5 页文本层 paper PDF 和一张明确标为 synthetic 的 PNG；create 分支不生成 starting deck。
- `make_operations.py` 从 inspect 输出复制真实 base、shape key 和 expected-before，生成带 `grounding` 的显式事务。它是示例作者，不是通用内容生成器。
- `run_example.sh` 串起完整流程并保留运行期二进制供目检。
- `../scripts/deep_self_test.py` 是额外失败复现与深度回归，覆盖模板示例页隔离、模板 part 字节保留、富文本 run、来源数字门禁、workorder、跨页身份和占位符。

```bash
bash run_example.sh /tmp/layout-native-deep-test
python3 ../scripts/deep_self_test.py --root /tmp/layout-native-deep-regression
# 可指定持久目录；为避免误删，目录必须不存在，已有目录会被拒绝。
```

Edit 分支只改第 2 页全文、第 3 页子串、第 4 页几何和第 5 页备注，第 1 页是未目标控制。apply 后构造一个使用最新 base 的反例：首个操作有效，第二个操作保留过期 `expected_before`；命令必须在第二个 guard 非零失败，且首个操作也不能发布，`presentation.pptx` 二进制 hash 不变。随后 rollback 到 `v001_before`，断言规范化指纹一致并重新导出 PDF/PNG。Create 分支从 template 添加两页、文本、真实 PNG 和 notes，检查 PDF/PNG 页数、预期文本、模板 part 和图片等比适配。

断言和实测指标写入测试根目录 `test_metrics.json`；apply 后、rollback 前的 diff 保存为 `edit_applied_diff.json` / `create_applied_diff.json`，避免把回退后的 unavailable diff 误当成原事务证据。需要 LibreOffice；无 `pdftoppm` 时可测试 PyMuPDF fallback。示例指标只证明此合成夹具的事务行为，不是官方 baseline、正式案例结果或得分。
