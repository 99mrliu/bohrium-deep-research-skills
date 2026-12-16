# 合成示例（非官方案例）

这里的文本、case_id、管理说明和问题全部为最小合成数据，不是原论文、Zotero、出版商记录、正式案例或预测答案。

```sh
OUT_DIR=/app/output/example WORK_DIR=/app/work/example sh examples/run_example.sh
```

本地运行也可省略环境变量；默认写入 `examples/out/` 和 `examples/work/`（不要把这两个运行目录放入提交包）。脚本依次执行 inventory → 提前写 partial result → plan → apply → verify → deliver → result → contract，并解析全部 JSON/JSONL。交付目录为 `OUT_DIR/repaired_library`。它不会清空目录，也不会删除任何文件；重复运行利用覆盖保护及幂等重放保留首轮变更证据。

包含：仅按 SHA-256 识别的两个重复文本、明确管理说明给出的 `v2 supersedes v1`、可执行 JSON alias 指针和只读备份恢复、索引重建、被拒绝的 `merge_by_title`、无证据问题。最终状态应为 `partial`，而不是把不支持操作或科学问题伪装成完成。

边界测试：

```sh
TEST_TMPDIR=/app/work python3 examples/tests/test_boundary.py
```
