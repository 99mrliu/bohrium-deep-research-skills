# Submission: Template + render regression slides

## 好任务

学术 PPT 常在交付后才暴露文字溢出、字体替换、母版变化、PDF 丢字和换机版式差异。该 Skill 聚焦下游渲染工程：在真实模板占位符内测量文本，并从实际 Office 导出件验证版面，而不是以 PPTX 保存成功或预览文件存在替代检查。

## 好作品

`prepare` 读取真实契约并记录模板 layout、占位符点坐标、主题字体、母版/主题哈希和渲染器版本。Agent 从论文填写 `layout_plan.json` 后，`fit_layout.py` 用实际字体文件测量换行，低于 16 pt 仍溢出则拒绝构建。构建器保留原生 layout、可编辑文本与 notes，并用第二个 object 占位符等比放置源图。

`render_audit.py` 用两个隔离 LibreOffice profile 独立导出同一 PPTX，检查页数、PDF 文字存活、文本越界、空白/密度、实际字体、主题/母版身份和可编辑性，并计算每页重复渲染的 RGB RMS 与变化像素比例。自动检查后 Agent 必须查看真实 PNG、填写逐页 visual_review，再执行 finalize。无渲染器时不生成伪 Office PDF，结果保持 partial。

## 好效果

本地**合成最小示例**真实生成了 5 页 PPTX、两份独立 LibreOffice PDF 和逐页 PNG。自动审计六项全通过：页数一致、文字存活、几何边界、重复渲染、模板身份和可编辑性。五页重复渲染的 RGB RMS 均为 0，变化像素比例均为 0；原模板主题与母版 XML 哈希未变化。每页均重新读取到可编辑文本和非空 notes。

主代理目检了联系表和含图双栏页，逐页 visual_review 全部通过，finalize 后合成示例状态为 complete。另一个负例使用不可断行的超长文本，`fit_layout.py` 按预期以 `body_overflow` 非零退出，证明不会通过无限缩字掩盖溢出。未声称平台正式案例上的对比分数；质量与效率增益由官方白板对照确定。
