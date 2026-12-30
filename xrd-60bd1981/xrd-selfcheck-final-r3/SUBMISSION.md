# 好任务

本 Skill 面向“约定双面板 XRD 图稿的数据锁定自查与最小修复”。典型输入是包含 `data.json`、`figure.svg`、`figure.png` 和 SVG 转换工具的图稿包；根入口输出修复后的 `figure.svg`、300 dpi `figure.png` 和逐项 `issues.json`，平台代理另按当次 `output_contract` 交付 `result.json`。该任务需要同时保证科学数据、矢量元素、位图导出和修复记录一致，不能用重新绘制相似图替代最小修复。

不处理任意科研图、未知物相鉴定、晶体结构分析、Rietveld 精修、从图片恢复实验数据，也不在缺少模板 ID 或坐标校准时猜测。超出声明模板时明确失败，优于生成不可信结果。

# 好作品

入口 `SKILL.md` 规定先冻结输入、再校准坐标、逐元素对照数据、导出复核，最后完成统一结果交付。平台要求的根目录 `fix_figure.py` 可直接运行，不依赖 AI 在运行时写脚本；`xrd_core.py` 承担确定性修复逻辑。曲线 path 的 `d` 字符串与全部 SVG ID/顺序是后置断言的不变量；样品名、图例、峰标、卡片和刻度只按 `data.json` 修正；卡片竖线只改错误线；颜色只在多个独立出现具有唯一众数时统一，平票不猜。

根入口保持题面规定的三产物契约：

```bash
python -X utf8 fix_figure.py <图稿包目录> <输出目录>
```

平台测试代理在目检后读取 `/input/case.json`，运行 `scripts/result_contract.py`：

```bash
python -X utf8 /skills/weekly-skill/scripts/result_contract.py /input/case.json \
  --artifacts-dir <修复输出目录> --output-dir /app/output
```

该辅助入口支持 JSON-Schema `properties/required`、输出列表和直接文件名映射，把真实 SVG、PNG、issues 复制到声明的安全相对路径，写入真实 `case_id` 和全部可发现契约字段。缺少必需产物、未知必需映射或显式检查失败时返回非零状态，并将结果标为 `partial`、记录原因；不伪造文件或成功状态。严格 schema 下不加入未声明字段，`..` 路径逃逸会被拒绝。

`examples/generate_case.py` 是 synthetic 最小图稿生成器；`examples/result_case.json` 是 synthetic 契约包装器，可与公开图稿或合成图稿组合运行。两类测试分别覆盖修复主流程和统一交付。

# 好效果

第三轮重新下载并核验公开数据集 `paper2arm-task-xrd-60bd1981-07f9732e@2`，manifest SHA-256 为 `caa7946fc031c10604229a26cd1dd5e4afa6dcf0342052dac50350f0a4ca94ee`。先在新基线副本上运行交付失败复现：4 个有效测试因契约辅助入口不存在、未生成 `result.json` 而失败；随后实现辅助入口，同一组 5 项测试全部通过。真实公开包的无工具副本还复现了旧 Pillow 回退与独立渲染不一致，归一化平均像素差为 0.012291；新增回归的差异为 0.030015。将该分支改为优先 PyMuPDF 后，真实公开无工具案例的差异降为 0.0。修复与交付回归合计 18/18 通过。

真实公开样例经新根入口运行，精确报告 `card-3`、`figure.png`、`panel-a`、`panel-b`、`plabel-3-2` 五项；输出 981×1525、约 300 dpi，SVG、PNG 和 issues 与已核验的第二轮主流程输出逐字节一致。修复后公开包再次运行为 `issues=[]`，SVG/PNG 字节不变。使用明确标记的 synthetic 契约包装器生成的 `result.json` 含 `case_id`、三类产物路径、状态、布尔完成标志和错误列表。另实测删除 PNG 后，结果保留真实 case_id 与全部字段、状态为 `partial`，且不生成伪造 PNG；嵌套声明路径和路径逃逸也有回归。

已实际查看真实公开样例的最终 PNG：双面板、峰标、图例、化学式下标与 PDF 卡片号正常，52.0 已修正为 51.0，未见非预期裁切或重叠。上述结果不是隐藏案例成绩。

限制：未访问 8 个隐藏案例；颜色多数一致无法恢复被一起篡改的真色；复杂任意文本重叠几何未完整实现，当前覆盖数据绑定位置、峰标压线、字号和下标，并保留人工目检要求。契约适配器不会猜测未知必需字段，遇到此类字段或缺失产物时只提供诚实的 `partial`。
