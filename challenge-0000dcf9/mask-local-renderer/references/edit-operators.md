# 确定性算子参考（mask-local-renderer）

## 1. 区域规范（所有算子共用）

```json
{"include": [<region>, ...], "exclude": [<region>, ...], "units": "fraction"}
```

- `units`：`fraction`（0–1 相对画布，默认）或 `pixel`；可在单个 region 上覆盖。
- region 类型：
  - `{"type":"rect","x":…,"y":…,"w":…,"h":…,"feather":2}`
  - `{"type":"ellipse","cx":…,"cy":…,"rx":…,"ry":…,"feather":2}`
  - `{"type":"polygon","points":[[x,y],…],"feather":2}`
  - `{"type":"color","rgb":[r,g,b],"tolerance":40,"soft":10}`（软阈值颜色选取）
  - `{"type":"all"}`
- `feather`：边缘羽化像素数，掩码覆盖率从 1 渐变到 0；保护区外不受影响的
  保证不变（羽化只在区域内/边缘生效）。
- `exclude` 在并集之后扣除，用于目标区内的保护孤岛。
- 区域应紧贴对象；`render_case.py` 报告 `coverage_fraction`，局部对象通常为
  画布的 1%–30%，异常先改区域再渲染。

## 2. 算子

### recolor — 颜色迁移（保留明暗与纹理）

| 参数 | 含义 | 默认 |
|---|---|---|
| `target_rgb` | 目标颜色 `[r,g,b]`，取其色相与（可选）饱和度 | 必填 |
| `from_rgb` | 仅作用于接近此颜色的像素（软选择） | 无 |
| `tolerance` / `soft` | from_rgb 的容差与过渡带宽 | 40 / tol*0.25 |
| `keep_luminance` | 保留原像素明度 L（保留阴影、渐变、纹理） | true |
| `saturation` | `target`（用目标饱和度）/ `keep` / `value` | target |
| `saturation_value` | saturation=value 时的饱和度 | — |

适用：改对象填充色、改曲线/标记颜色。明度保留意味着原有高光与描边不丢。

### material — 程序化材质

| 参数 | 含义 |
|---|---|
| `material` | `metal`（纵向明暗梯度+高光带）/ `matte`（降饱和、压对比）/ `grain`（种子噪声颗粒）/ `hatch`（斜向剖面线） |
| `strength` | 0–1 强度，默认 0.5 |
| `seed` | grain 的确定性随机种子，默认 7 |
| `period` / `angle` | hatch 线距（px）与角度，默认 8 / 45° |

材质是**视觉近似**，保持原色相与几何；写"换成真实金属照片"时用 asset/fill。

### shape — 参数化形状重绘

| 参数 | 含义 |
|---|---|
| `region` | 形状的几何边界（rect/ellipse/polygon 即形状本身） |
| `fill_rgb` | 填充色 |
| `stroke_rgb` / `stroke` | 描边色与宽度（描边在掩码边缘内侧） |

适用：把某标记改成实心圆/方块/菱形，或统一重绘某对象。

### asset — 替换素材合成

| 参数 | 含义 |
|---|---|
| `asset` | 替换素材 PNG 路径（支持透明通道） |
| `scale` | 预缩放系数，默认 1 |
| `offset` | `[dx,dy]` 区域 bbox 内偏移，默认 [0,0] |

素材按 bbox 等比 contain 双线性缩放，逐像素 alpha 合成；透明处保留原图。

### fill — 外部内容填充（生图模型的唯一入口）

| 参数 | 含义 |
|---|---|
| `from` | 外部图像 PNG 路径（通常为平台生图模型的局部内容输出） |
| `region` | 合成范围；模型内容只在这里生效 |

约定：先用生图工具产出内容（提示词只需描述目标区域的新内容，可附底图作
参考），保存 PNG 后交给 fill；画布尺寸不一致时自动双线性对齐并在报告中体现。
保护区由渲染器保证，与模型行为无关。

## 3. 算子选择速查

| 案例要求 | 算子 |
|---|---|
| 把 X 的颜色改成 Y | recolor（from_rgb 限定对象色） |
| 把 X 改成金属/磨砂/颗粒/剖面线 | material |
| 把标记改成圆点/方块/菱形 | shape |
| 用给定素材替换 X | asset |
| 把 X 换成另一种真实物体/补画复杂结构 | fill（生图提供区域内容） |
