# fluorescence-panel-final-r2

荧光显微组图的确定性脚本 Skill。完整规范见 `SKILL.md`，提交说明见 `SUBMISSION.md`。

R2 的核心修复是遵守 OME `TiffData` 的 `IFD=0` 默认值，避免合法分块元数据把不同通道映射到同一张 TIFF 页；同时扫描全部页的 OME 描述、校验页尺寸与页号唯一性，并保留平台包装器提供的真实 `case_id`/`output_contract`。

```bash
python -X utf8 make_figure.py INPUT_DIR OUTPUT_DIR
python -X utf8 scripts/audit_figure.py INPUT_DIR OUTPUT_DIR
python -X utf8 scripts/self_check.py WORK_DIR
```

运行环境需要 Python 3、`numpy`、`matplotlib` 和 `Pillow`。不使用 `tifffile`、`scikit-image`、网络或生图模型。
