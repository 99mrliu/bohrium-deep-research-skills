# 图像编辑与复审协议

## 首轮编辑提示模板

将方括号替换为当前案例的真实内容；不要把示例节点带入正式任务。

```text
Edit the supplied scientific relation diagram. Treat the attached original as the
visual reference, not as the authority for connectivity. Produce a finished,
immediately usable [portrait/landscape] image with [exact pixels or aspect ratio].
Keep the scientific content inside that target canvas with a safe margin on every side.
If the tool appends a signature band outside the target canvas, do not place any title,
node, label, line, or arrowhead in that appended region.

Preserve exactly these node labels and their visual identities:
[ordered node id = exact label; fixed/movable; approximate original location]

Replace the connectivity with exactly these authoritative relations:
[edge id: SOURCE exact label -> TARGET exact label; marker/kind; exact edge label]
There must be one visible connection for every listed relation and no additional
scientific relation. Arrowheads belong at TARGET, never at SOURCE.

Allowed changes: [scope]. Locked content and style: [locks]. Correct only the listed
faulty arrows and move nodes only as needed for the target layout. Keep every title,
legend, label and non-target visual element. Do not add scientific names, decorative
captions, extra arrows, watermarks or explanatory text.

Use clear orthogonal or gently curved routes. Keep shafts outside unrelated nodes,
separate crossing lines from true junctions, keep arrowheads fully visible, retain
generous margins, and keep all text horizontal and legible at final display size.
```

工具支持多张参考图时，第一张放原图，后续才放局部放大图。不要向工具提供与权威清单冲突的“修正后”文字示例。

## 后续局部修复模板

```text
Edit the CURRENT candidate, not the original topology. Change only these audited
failures: [edge/label id, observed location, exact required correction]. Keep every
other pixel region and all already-correct labels, nodes, arrows and dimensions as
stable as the editor permits. Re-read the exact target labels before rendering.
The full authoritative edge set remains: [compact complete edge list].
Return the complete image, not a crop and not an annotation overlay.
```

即使只修一条边，也重复完整边清单作为不可变约束；编辑后仍需全量审计。

## 审计顺序

1. **文字**：逐个节点对照计划，检查拼写、大小写、上下标、希腊字母、边标签、标题和图例。
2. **拓扑**：逐边从 source 节点边界沿线追踪至 target；记录实际尾端、头端、marker、完整归一化路径和遮挡情况。
3. **集合闭合**：节点审计 id 集与边审计 id 集必须分别与计划完全一致，防止漏审和新增。
4. **几何**：记录实际 `image_size` 和每个节点的最终归一化 `bbox`；检查节点互相覆盖、边穿第三节点、箭头被裁切、交叉误接、文字出界、画布方向及精确尺寸。
5. **工具附加带**：区分科学目标画布与工具在底部追加的署名带。只有确认带内没有科学内容时才记录其像素高度并调用画布脚本；不确定时不得裁切。
6. **范围**：检查锁定区域是否发生非必要变化；有明显漂移时回退或局部修复。
7. **字节绑定**：所有节点和边复审完成后，运行 `seal_visual_audit.py --confirm-visual-reaudit`。定稿器会核对审计中的 SHA256 与最终图片字节，拒绝用同尺寸旧图片的审计冒充当前结果。

画布处理后必须重新执行上述全部步骤。坐标变换只免除手工重算，不免除像素复审。
若最终图片被复制、转码或重新保存，必须对复制后的文件重新封存审计；文件字节变化后旧 SHA256 不再有效。

## 时间与调用预算

- 首次完整候选应在总预算前半段生成，随后立即保存可诚实交付的结果。
- 至多三轮编辑；每轮只根据实际审计失败项决策。
- 最后一轮优先修复影响拓扑的错误，其次修复科学标签，最后处理比例、附加带和可编辑交付。
- 不把多生成几张未审计图片当作改进。可审计的一张完整图优于多个无法核对候选。
- 可编辑 SVG 由最终审计几何自动生成，不消耗额外生图调用；原始图片仍作为复杂装饰和视觉样式的参考保留。
