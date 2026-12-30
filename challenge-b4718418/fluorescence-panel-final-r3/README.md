# fluorescence-panel-final-r3

荧光显微组图的确定性脚本 Skill。完整规范见 `SKILL.md`，提交说明见 `SUBMISSION.md`。

R3 保留 R2 的 OME `TiffData` 页映射与真实公开样例主流程，修复 `result.json` 契约装配：始终记录 `case_id`，将 `output_contract` 声明字段写入顶层，支持严格键集合；未知必填字段不会被猜测，而是标记 `partial`。

```bash
python -X utf8 make_figure.py INPUT_DIR OUTPUT_DIR
python -X utf8 scripts/audit_figure.py INPUT_DIR OUTPUT_DIR
python -X utf8 scripts/self_check.py WORK_DIR --public PUBLIC_INPUT_DIR
python -X utf8 examples/minimal_synthetic.py WORK_DIR
```

运行环境需要 Python 3、`numpy`、`matplotlib` 和 `Pillow`。不使用 `tifffile`、`scikit-image`、网络或生图模型。`examples/` 中的最小像素为原创 synthetic；真实公开样例的数据集标识和运行方法见 `examples/README.md`。
