# 方法：坐标来源台账、术语与保留性质量闭环

## 1. 不可变来源与单一事实源

长文翻译漏段常来自中间表示反复改写：抽取时合并、分页丢行、翻译时摘要两个块、排版时重编号。流畅中文稿本身不能证明每个源块去了哪里。

2.0 数据流为：

```text
PDF ──pdftotext -bbox-layout──> XHTML ──> 不可变来源台账 ───────────────┐
                                         └─> 初始完整标准数组 sheet     │
实际案例术语表 ───────────────────────────────┐                         │
原始完整 sheet ─> split ─> 小批逐单元翻译 ─> 安全 merge ─> 完整 sheet ─┼─> 覆盖/术语/锚点审计
                                                               │        │
                                                               └────────┴─> 双语/逐单元中文/clean/报告
```

source、坐标、栏、原始块序和哈希只来自台账；模型译文不能回写来源。三个 Markdown 都是同一 ledger + 同一 sheet 的派生视图，不是另一份手工稿。2.0 保留 1.x 的标准 JSON 数组和证据身份，增加批次边界、术语表和保留性 QA。

## 2. 抽取与哈希

PDF 由已安装的 `pdftotext -bbox-layout -enc UTF-8` 转换，临时 XHTML 只写指定 work。`document_sha256` 对原 PDF 字节计算，转换产物另记哈希；工具命令、版本、返回码和 stderr 进入 intake。

直接 XHTML 路径对输入字节计算文档哈希，工具标为 `direct-xhtml`。解析器寻找命名空间无关的 page/block/line/word，拒绝 XML entity 声明。每个 block 内 word 和物理 line 以空格连接，只做排版空白规范化，不纠错、修复连字符、断句或摘要。`source_sha256=SHA-256(UTF-8(source))`。

`unit_id` 由页号、原始 block 序号和 source 哈希前缀组成，阅读次序另存。重排阅读次序不改变原始块序，重复文本处于不同页/块也不坍缩。

## 3. 页、栏、通栏带与阅读次序

Poppler 提供几何块，不直接给语义栏标签。本实现对每页：

1. 用页宽中线和块宽识别通栏；
2. 非通栏按中心 x 分左/右，两侧均有时推断双栏；
3. 双栏中通栏按 y 形成阅读带，带内先通栏，再左栏、右栏，栏内按 y/x 排；
4. 保存 `column/column_span/reading_order/block_index`。

这是可解释默认次序。跨栏标题、脚注、侧栏、浮动图注、复杂表格或竖排都可能使次序错误。因此 intake 公开推断，人工可对照渲染，译文不能改 source 修序，审计通过也不证明视觉次序正确。bbox 沿用输入坐标，locator 记录 `pdftotext-bbox-points-top-left-origin`，不臆造像素换算。

## 4. 类型、接续、低文本与重复块

`kind` 只用于调度和检查：重复页首/页尾倾向 header/footer；Figure/Table 为 caption/table_caption；竖线短块为 table_header；`[数字]` 开头为 reference；短且含等号、求和、积分、根式等为 formula；其余识别 title/abstract/heading/paragraph。所有 kind 都进入 sheet，formula 不可跳过。

跨页/跨栏候选只对排除页眉页脚后的相邻 paragraph/abstract 生成，要求前块无句末终止符。连字符/逗号结尾或后块小写开始标 high，否则 medium。候选含两端 locator、`requires_human_confirmation=true`、`auto_merged=false`，确认后仍分别保存译文。

低文本页按字符/词阈值预警，零块另有 NO_TEXT_LAYER；可能原因包括扫描页、图片、公式、空白页或抽取故障。重复按 source 哈希分组，不自动删除，完整率分母始终保留全部 ledger 单元。

## 5. 为什么用原始完整 sheet 约束批次

仅把长数组切成小文件会减少上下文，却可能引入漏项、重复、乱序或模型顺带改写 source。2.0 的 split manifest 固定原 sheet 哈希、批次数、每批起止位置和 unit_ids；merge 又以原始完整 sheet 为第二依据，不信任批次自称的身份。

每个合并项先核对字段集合，再比较所有非 `translation/status/rationale/notes` 字段。这样扩展 provenance 字段也受保护，不限于脚本认识的少数字段。全局位置核对同时发现缺失、重复、未知和重排。失败不写输出，避免把半合并结果误当完整 sheet。

未编辑 roundtrip 采用原字节直通，字节一致是确定性工程属性，不是翻译质量分数。有合法编辑时仍保持完整标准数组，可周期性 merge/audit，无需等全文结束。

## 6. 实际术语表闭环

术语检查不是从示例复制固定词表，而是每次正式运行从当前任务、源文和可用领域依据建立实际 CSV。只有原文出现 source 才触发该单元检查，因此不会要求每块机械塞入所有译名。触发后同时要求 target 存在、forbidden variants 缺失。

默认大小写不敏感，按行可启用敏感匹配。英文/数字 token 的 ASCII 边界降低子串误报；中文及多词短语按字面匹配。每个适用 unit-term 保存 source/target 命中、禁用变体、页/bbox、note 和人工动作；`unit_evidence` 覆盖所有单元，因此标题、正文、图注和页眉不会被“只审正文”的逻辑漏掉。

缺项或无可用译文由覆盖检查负责，术语证据标 not_checked，避免一个缺项同时制造多项术语错误。一个 unit-term 同时缺 target 和含禁用变体时是一条失败检查、两个原子 violation；报告同时公开两种计数。术语差异只能人工修译文后重审，任何失败均使 QA open、状态 partial。

## 7. 保留性锚点与去重设计

保留性比较回答“可追溯 token 是否原样保留”，不判断整句语义等价：

- 方括号引用、独立数字、圆括号编号用多重集而非集合，能发现次数变化；
- DOI 单独识别并大小写归一，URL 单独识别并保守处理句末标点；
- 常见带数单位把数值和单位作为整体比较，涵盖温度、长度、质量、时间、浓度、能量等；
- formula 删除尾部独立编号后去除全部空白比较公式体，编号独立检查，所以 `E = mc^2` 与 `E=mc^2` 等价，`mc^2` 与 `mc^3` 不等价。

为避免明显重复计数：DOI 在 URL 内时只由 URL 检查；generic number 排除引用、编号、DOI/URL、带数单位内字符；formula 不再运行通用数字/引用/单位检查。每个剩余问题只落一个类别，并给 expected/actual、源/译匹配、定位和人工动作。

启发式保持保守：合法数字格式转换、复杂公式说明或罕见单位可能需人工复核，未覆盖的语义改变也可能漏报。审计器不自动替换，不用“预警”名义让问题仍可 complete；所有未解决锚点差异均为 partial。结构篡改优先级更高，仍 invalid。

## 8. 覆盖、状态与 clean 派生

三层检查为：

1. **台账自一致性**：unit 唯一、必填字段、source 哈希、locator 文档哈希；
2. **sheet 映射**：无未知/重复/缺字段/乱序，provenance 相同，状态与译文非空关系一致；
3. **质量完备性**：非空译文、translated、rationale、needs_review，加术语和锚点零错误。

invalid 项不进入 usable，重复 unit 的所有项均不可信。完整率只计有效 translated 且有 rationale 的项；即使比率 1.0，术语或锚点失败仍 partial。只有结构通过、覆盖完整、术语错误 0、锚点错误 0 才 complete。

`bilingual.md` 保留完整证据，`translation_zh.md` 保留逐单元核验依据，`translation_clean.md` 只连接有效译文。clean 不含每单元 rationale、哈希、坐标或标题；缺译/无效项例外地保留 unit/page/bbox 占位，保证可续作而非静默丢段。

## 9. 译法依据与人工接管

每个 translated 单元应说明术语选择、否定/限定、指代、公式/编号保护、专名和参考文献处理。不确定译文用 needs_review。无文字层、图片公式、位图表格、乱码、源文冲突均给页/最近坐标，不凭常识补写。OCR 是新证据层，需记录工具与人工确认。

## 10. 可验证边界与合成对照

可直接验证：输入/单元哈希、坐标回指、sheet/批次完整性、逐单元覆盖、字面术语规则、锚点多重集、公式空白规范化、派生产物一致性和 roundtrip 字节一致。

完全合成示例使用同一 final 译文构造 naive synthetic baseline：漏一个数组项、一个页眉禁用变体（同时缺锁定译名）、删除一个引用。baseline 不是基础 Agent 或平台白板。相同 ledger、术语表和审计器实测 baseline 13/14 partial、1 个失败术语检查、1 个引用错误；final 14/14 complete、术语/锚点均 0。另实测 DOI、URL、带数单位、公式体负例及批次漏项/乱序/篡改拒绝。

这些数字只证明合成 fixture 的确定性代码行为，不能证明复杂版面顺序、OCR、公式图片理解、中文语义忠实、正式案例增益或平台得分提升；这些仍需渲染复核、领域审校和正式评测。
