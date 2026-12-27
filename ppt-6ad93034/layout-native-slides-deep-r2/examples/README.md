# 合成最小示例（非正式案例）

文件：

- `make_fixtures.py` 用 python-pptx、PyMuPDF、Pillow 现场生成 5 页 starting PPTX、真实 template、5 页文本层 paper PDF 和一张明确标为 synthetic 的 PNG；create 分支不生成 starting deck。不依赖 ReportLab。
- `make_operations.py` 从 inspect 输出复制真实 base、shape key 和 expected-before，生成显式事务。它是示例作者，不是通用内容生成器。
- `run_example.sh` 串起完整流程并保留运行期二进制供目检。

```bash
bash run_example.sh /tmp/layout-native-test
# 可指定持久目录；为避免误删，目录必须不存在，已有目录会被拒绝。
```

Edit 分支只改第 2 页全文、第 3 页子串、第 4 页几何和第 5 页备注，第 1 页是未目标控制。apply 后构造一个使用最新 base 的反例：首个操作有效，第二个操作保留过期 `expected_before`；命令必须在第二个 guard 非零失败，且首个操作也不能发布，`presentation.pptx` 二进制 hash 不变。随后 rollback 到 `v001_before` 并断言规范化指纹一致。Create 分支从 template 添加两页、文本、真实 PNG 和 notes，检查 PDF 页数/预期文本，并断言图片在原声明框内等比适配、二次裁切为 0。

断言和实测指标写入测试根目录 `test_metrics.json`。需要 LibreOffice；无 `pdftoppm` 时可测试 PyMuPDF fallback。示例指标只证明此合成夹具的事务行为，不是官方 baseline、正式案例结果或得分。

## deep-r2 高置信回归

```bash
python3 tests/regression.py
# 或设置 SLIDE_TEST_ROOT 保留独立的运行产物供目检
```

恢复 69 分基线后先运行该脚本，首批 7 项中 4 项失败、1 项因缺少模板指纹接口报错：母版/主题篡改不可见、富文本 3 run 被压成 1 run、24→99 数字漂移被接受、两次相同事务的 PPTX 字节不同。修正后首批 7/7 通过；跨页 shape key 拒绝和坏 quote 原子性在基线原本已通过。后续又增加循环替换原子反例，最终 8/8 通过。脚本只生成 synthetic 运行期材料，不作为预制答案提交。
