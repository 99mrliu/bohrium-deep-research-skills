# 本地验证记录

全部案例均为合成示例，非平台正式案例或评分。最终目录：`5th/writing/865de7e4__final-r2`。

## 先复现失败，再修复

首轮基线 9 项回归全部通过，但新增复现测试后出现 5 个真实失败：

1. 工程 `.bib` 中不存在的正文引用键未被拦截。
2. schema、返回码和 PDF 字段形似完整、但没有产物哈希绑定的回执被接受为 `complete`。
3. 目录模式静默删除 `.tex` 源文件未被拦截。
4. 未声明的 `\documentclass` 变化未被拦截。
5. 未声明的表格列规格/列宽变化未被拦截。

随后补入文献键闭包、文档类/宏包/表格布局/题注/文献条目/文件变化保护，以及 receipt v2 产物哈希绑定。修复后这些测试全部通过。

## 最终结果

| 检查 | 实际结果 |
|---|---|
| 回归 | `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`：20/20 通过 |
| 单文件端到端 | Tectonic 0.17.0 两轮返回 0、辅助文件收敛、PDF 生成；2 项授权变化通过；`result.status=complete` |
| 模板迁移端到端 | 本地类/文献夹具运行时物化；两轮收敛；模板类/标题/作者预检通过；8 项授权变化通过；0 未授权、0 断引、0 重复标签、0 缺失文献键；`result.status=complete` |
| 回执完整性 | schema v2、源码树哈希、两轮成功、收敛、预检、PDF/引用闭包、报告一致性和 10 项产物哈希全部验证 |
| 回执负例 | 伪造、缺失、篡改产物均不得 `complete` |
| 输出契约 | 未知字段保持 `PENDING` 并强制 partial；supplement 可补全；`completion_blockers` 非空强制 partial |
| 失败构建 | 未定义命令例返回 3、无 PDF、状态 partial；根因定位 `main.tex:3`，保留上下文与级联计数 |
| PDF/图像目检 | 实际读取两份首页 PNG：公式、编号、三线表、列宽、0.43/0.50、0.42/0.50、标题/作者/摘要、参考文献 [1] 正常；无 `??`、裁切、重叠或缺字 |
| 确定性 | 两次独立语义运行的记录、报告、result、main.tex、source_diff.txt、文件清单和审查清单逐字节一致 |
| 可移植性 | Python 3 标准库；编译器/渲染器为显式外部运行时工具；不依赖个人文件或网络 |

## 资源约束

最终 Skill 树为 45 个 UTF-8 文本文件，无符号链接、NUL/二进制、凭据字面量或不支持扩展名；单文件与总大小均低于限制。随包 `.bib`/`.cls` 夹具使用 `.bib.txt`/`.cls.txt`，由 `materialize.py` 在运行时生成可编译文件；差异文件使用 `source_diff.txt`。`outputs/final` 与 `skill/` 逐字节一致。

CLI dry-run 已生成官方 ARM bundle；zip 中 `outputs/` 与 `results/` 的 45 个文件均与最终源树逐字节一致，`native_trace/trace.jsonl` 与根目录 trace 逐字节一致。PDF/PNG 仅保留在 `_inbox/865de7e4-latex-semantic-final-r2/` 供目检，不进入提交树。

## 边界

未开展基础 Agent 对照，未测量正式案例提升，未执行正式提交、`--send` 或 GitHub 推送。结构审计不证明自由文本语义、科学真实性或自定义复杂环境被完整解析；编译成功也不证明科学内容正确。
