# 示例来源与最小运行

- `requirements_A.json`：真实公开示例 A，来自题面数据集 `paper2arm-task-challenge-aa714625-3216da71@2` 的 `要求_示例A.json`；85 mm、600 dpi、RGB、LZW TIFF。
- `requirements_B.json`：真实公开示例 B，来自同一数据集的 `要求_示例B.json`；89 mm、300 dpi、嵌入字体 PDF。公开作图脚本为数据集内 `fig_example.py`，为避免在纯文本 Skill 包中重复存放，随工作区 `inputs/public/` 提供。
- `fig_hazards.py`、`requirements_C.json`：明确标记的 **synthetic** 合成对抗示例，不是公开案例；包含 alpha、细线、低分辨率热图、数学公式与多子图。该 EPS 示例应诚实返回退出码 2，因为原位图有效 DPI 不足。

在 Skill 根目录运行最小合成示例：

```bash
PYTHONDONTWRITEBYTECODE=1 python -X utf8 export_artwork.py \
  examples/requirements_C.json examples/fig_hazards.py /tmp/artwork-example
```

成功或诚实部分失败均生成目标图（导出成功时）、`preflight.json` 和 `result.json`。上述命令使用 `/tmp/artwork-example` 作为调用者指定的示例输出目录；正式评测可替换为任意目标输出目录。
