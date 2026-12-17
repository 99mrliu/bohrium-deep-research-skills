# 限制与恢复

- 本方向是下游证据浏览和检索验收，不做物理文件修复、OCR、手写识别、双栏重排、页码/坐标校正或长期归档治理。PDF 即使经 `pdftotext` 成功也只有文本层；不能据此声称视觉批注已提取。
- 默认 `--pdf-mode skip`。显式 pdftotext 的不可用、超时、非零退出、非 UTF-8 输出都进入 failures/limits；有其他文档时继续 honest partial，无文档时非零并保留 early result。
- 仅直接支持 UTF-8 Markdown/TXT/CSV/JSON/JSONL/HTML。其他扩展、过大文件、不可读文件和 symlink 被记录而非静默忽略。Office 二进制不在本 bundle 的抽取承诺内。
- HTML 只取可见文本，标签属性和脚本不进入证据；Markdown 保留字面标记。JSON/CSV 的展开定位用于检索，不等同原始视觉定位。标准化会折叠换行，因此 snippet 的字符范围必须用 path+hash+field 回查，不冒充原页坐标。
- exact-byte duplicate 不等于语义重复；文件名版本推断可能出错，重要版本关系须用 relations.json 显式声明。屏蔽是浏览策略，不是删除或真值裁决。
- 词项相关分数不是科学结论或概率。停用词、CJK bigram 和同义词可能误召回；浏览器与 Python 的复杂 Unicode 小写规则略有差异。Agent 必须读 snippet，无关命中仍 unanswered。
- `score_explanation` 只是确定性的排序算术展开，不是答案置信度。finalize 的哈希、locator 与 snippet ID 校验保证报告证据和已认证 documents 一致，不重新进行源格式抽取，也不能识别“真实 snippet 被错误概括”的语义问题。
- 零命中不证明材料不存在该内容；应检查字段、版本开关、提取失败和 tried forms。无问题发现时也会保留限制，不能声称完成逐题覆盖。
- 检索可完全离线；可选 pdftotext 是唯一外部可执行依赖。未实现浏览器持久化数据库或跨会话轨迹，导出查询轨迹由用户主动完成。
- 示例只覆盖本地合成文本，不能外推官方案例得分、真实科研正确率或基础 Agent 对照增益。
