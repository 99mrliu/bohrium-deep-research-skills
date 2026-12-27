# 合成最小示例（非正式案例）

文件：

- `make_fixtures.py` 用 python-pptx、PyMuPDF、Pillow 现场生成 5 页 starting PPTX、真实 template、5 页文本层 paper PDF 和一张明确标为 synthetic 的 PNG；create 分支不生成 starting deck。
- `make_operations.py` 从 inspect 输出复制真实 base、shape key 和 expected-before，生成显式事务。它是示例作者，不是通用内容生成器。
- `run_example.sh` 串起完整流程并保留运行期二进制供目检。

```bash
bash run_example.sh /tmp/layout-native-test
# 可指定持久目录；为避免误删，目录必须不存在，已有目录会被拒绝。
```

Edit 分支只改第 2 页全文、第 3 页子串、第 4 页几何和第 5 页备注，第 1 页是未目标控制。apply 后构造一个使用最新 base 的反例：首个操作有效，第二个操作保留过期 `expected_before`；命令必须在第二个 guard 非零失败，且首个操作也不能发布，`presentation.pptx` 二进制 hash 不变。随后 rollback 到 `v001_before` 并断言规范化指纹一致。Create 分支从 template 添加两页、文本、真实 PNG 和 notes，检查 PDF 页数/预期文本，并断言图片在原声明框内等比适配、二次裁切为 0。

断言和实测指标写入测试根目录 `test_metrics.json`。需要 LibreOffice；无 `pdftoppm` 时可测试 PyMuPDF fallback。示例指标只证明此合成夹具的事务行为，不是官方 baseline、正式案例结果或得分。

`tests/regression.py` 另外覆盖模板 part 指纹与真实 layout placeholder 继承、富文本 run 保留、来源数字漂移拒绝、PPTX 字节确定性及夹具依赖。可用 `SLIDE_TEST_ROOT=/path/to/new-directory python3 tests/regression.py` 保留合成回归产物。
