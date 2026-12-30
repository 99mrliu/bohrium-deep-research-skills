# 本地验证记录

全部案例均为 **synthetic**，不是平台正式案例、真实科研结论或正式评分。工作版本：`5th/writing/865de7e4__latex-semantic-guard-r3`。

## 基线与修改范围

- 平台查询确认 attempt 185861 的最终成绩为 59.6667；本地 `final-submit.zip` SHA-256 为 `f57490374269fb830277e29a0cd01af6e2ba673a39b06af64e1df76cc98df450`，与提交回执一致。本轮保留其 intent→最小修改→结构审计→真实编译→回执验证主流程。
- r2 仅作为模板迁移、引用闭包、产物哈希和输出契约增强的代码来源，不作为得分基线。平台未提供可用的分项评分日志，因此未据此推断扣分项。
- 原高分实现的 9 项回归全部通过。吸收增强后，新增适配测试先复现 6 个失败：多文献列表无法解析、仅有 `.bbl` 被误判缺依赖、无扩展名图片无法解析、多键 `\cref` 被当成一个标签、括号式 BibTeX 条目未进入键集合、嵌套 `PENDING` 未列入待补字段；另一个用例复现审查清单误写 `source_diff.patch`。
- 修复后运行完整模板例又复现一个回归：新增/删除记录的合法 `null` 端点被误报为待填。最终判定仅把顶层 `null` 和任意层级的精确 `PENDING` 视为未完成，保留变更记录的 `before:null`/`after:null` 语义。

## 最终结果

| 检查 | 当次实际结果 |
|---|---|
| 完整回归 | `PATH=/opt/homebrew/Cellar/tectonic/0.17.0_1/bin:$PATH PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`：28/28 通过，无跳过 |
| 单文件端到端 | Tectonic 0.17.0 两轮返回 0、辅助文件收敛、PDF/PNG 生成；2 项授权变化通过；未授权变化、断引、重复标签、缺文献键和未发生声明均为 0；`result.status=complete` |
| 模板迁移端到端 | 本地类与文献夹具物化后两轮收敛；模板类/标题/作者预检通过；8 项授权变化通过；各类结构错误均为 0；`result.status=complete` |
| 回执完整性 | schema v2、源码树哈希、两轮成功、末轮收敛、预检、PDF/引用闭包、报告一致性及全部已列产物哈希均通过验证 |
| 回执负例 | 伪造、缺失、schema v1 未绑定回执和篡改产物均不得产生 `complete` |
| 输出契约 | 未知字段与嵌套 `PENDING` 强制 `partial`；supplement 可补全；`completion_blockers` 非空强制 `partial`；合法变更端点 `null` 不误报 |
| 失败构建 | synthetic 未定义命令真实返回 3、无 PDF、状态 `partial`；根因定位 `failure.tex:3`，保留源码上下文 |
| PDF/PNG 目检 | 实际读取两张首页 PNG：公式、编号、三线表、列宽、0.43/0.50、0.42/0.50、标题/作者/摘要和参考文献 [1] 正常；无 `??`、裁切、重叠或缺字 |
| 结果字段 | 两份随包结果均保留原 `case_id` 与全部 `output_contract` 字段，`output_contract_pending=[]`、`completion_blockers=[]` |
| 确定性 | 两次独立语义运行的记录、报告、result、main.tex、source_diff.txt、文件清单和审查清单逐字节一致 |

## 资源约束

最终 Skill 树为 48 个 UTF-8 文本文件，无符号链接、NUL/二进制、凭据标记、缓存目录或不支持扩展名；单文件与总大小均低于 500KB/2MB 限制。随包 `.bib`/`.cls` 夹具使用 `.bib.txt`/`.cls.txt`，由 `materialize.py` 在新的工作目录生成可编译文件；差异文件统一为 `source_diff.txt`。PDF/PNG 在 `_inbox/865de7e4-latex-semantic-guard-r3/` 完成当次目检，提交前随临时目录清理，不进入提交树。

## 边界

未开展新的基础 Agent 对照，未测量正式案例提升。结构审计不证明自由文本语义、科学真实性或自定义复杂环境被完整解析；编译成功也不证明科学内容正确。自定义宏生成的依赖、复杂嵌套表格与字体差异仍需人工复核。
