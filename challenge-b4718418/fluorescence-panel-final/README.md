# fluorescence-panel-final

荧光显微组图的确定性脚本 Skill。完整规范见 `SKILL.md`，提交说明见 `SUBMISSION.md`。

```bash
python -X utf8 make_figure.py INPUT_DIR OUTPUT_DIR
python -X utf8 scripts/audit_figure.py INPUT_DIR OUTPUT_DIR
python -X utf8 scripts/self_check.py WORK_DIR
```

运行环境需要 Python 3、`numpy`、`matplotlib` 和 `Pillow`。不使用 `tifffile`、`scikit-image`、网络或生图模型。
