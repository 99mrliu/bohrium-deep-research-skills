# 图像编辑与复审协议

## 首轮编辑提示模板

优先用 `scripts/compile_edit_prompt.py` 从已校验计划自动生成完整提示。以下模板用于理解编译规则和必要的后续局部修复；不要把示例节点带入正式任务。

```text
Edit the supplied scientific relation diagram. Treat the attached original as the
visual reference, not as the authority for connectivity. Produce a finished,
immediately usable [portrait/landscape] image with [size or aspect ratio].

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
2. **拓扑**：逐边从 source 节点边界沿线追踪至 target；记录实际尾端、头端、marker 和遮挡情况。
3. **集合闭合**：节点审计 id 集与边审计 id 集必须分别与计划完全一致，防止漏审和新增。
4. **几何**：检查节点互相覆盖、边穿第三节点、箭头被裁切、交叉误接、文字出界和画布方向。
5. **范围**：检查锁定区域是否发生非必要变化；有明显漂移时回退或局部修复。

## 时间与调用预算

- 首次完整候选应在总预算前半段生成，随后立即保存可诚实交付的结果。
- 至多三轮编辑；每轮只根据实际审计失败项决策。
- 最后一轮优先修复影响拓扑的错误，其次修复科学标签，最后处理纯装饰问题。
- 不把多生成几张未审计图片当作改进。可审计的一张完整图优于多个无法核对候选。
