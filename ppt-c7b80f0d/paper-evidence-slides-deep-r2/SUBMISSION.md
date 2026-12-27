# Submission: Evidence-compiled slides

## 好任务

论文转学术 PPT 的高风险环节是把正确论文内容转成无法复核的页面：数值脱离实验条件、图表与图注错配、他人结果被写成本文结论。该 Skill 聚焦“主张—原句—页码—图表裁切”的显式血缘，使评审能从每页 deck 回到实际来源，同时交付可编辑演示、讲稿备注和真实渲染件。

## 好作品

运行时先执行 `scripts/run_case.py prepare`，读取 `/input/case.json`、`task.md` 和实际材料，写出证据索引、计划骨架与合法 partial。Agent 根据原论文编辑 `/app/work/deck_plan.json`；`evidence_gate.py` 检查证据 ID、逐字数值、图表坐标、页数、备注、轻量叙事顺序和 edit 页映射；`finish` 在真实模板中构建 PPTX，导出 PDF/PNG，写 `evidence_map.json`、`render_record.json`、`change_log.json` 和完整 `result.json`。`evidence_map.json.storyboard` 从现有主线、角色和证据 ID 派生，不增加 Agent 必填字段。

关键资源包括页面计划 schema、证据强度与人工抽查协议、PDF/DOCX/文本索引器、证据门禁、模板构建器和 Office 导出器。所有路径均相对于加载后的 Skill 目录；无个人文件、预制正式答案或网络安装依赖。扫描件、无模板、缺渲染器与页数冲突均有明确降级规则。

## 好效果

本包包含可运行的**合成最小示例**，不冒充平台正式案例。实际本地执行结果：从现场生成的合成 PDF/PPTX 模板建立 10 条证据记录，生成 5 页 PPTX；LibreOffice 真实导出 5 页 PDF 和 5 张 PNG，页数一致。重新读取 PPTX 可见 15 个可编辑文本形状和 5 组非空 notes。结果页保留源图坐标轴、图号、来源页与证据 ID，主代理已目检联系表和结果页。

12 项聚焦回归覆盖数值漂移、未知证据、方法先于结果、结论收束、图注进入页级引用、edit 页映射、派生 storyboard、可编辑文本/备注/来源，以及旧 PDF 不得被误验收。相同输入重复 `finish` 后，PPTX 的 60 个解压成员、证据映射、计划、修改记录、5 张 PNG 像素和 PDF 逐页文本全部一致。

负例将结果页的 `12.5%` 改为 `50%`，门禁按预期非零退出，并报告 `s03 / bullets[0].text / ungrounded_number`。这验证了数值防漂移检查确实执行。未宣称相对基础 Agent 的正式增益；该增益由平台三案例对照评测决定。
