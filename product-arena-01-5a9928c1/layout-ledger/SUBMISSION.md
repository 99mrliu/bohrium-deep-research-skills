# SUBMISSION · layout-ledger

## 好任务：解决什么真实问题

科研 PDF 长文翻译经常在分页、双栏、图注、公式和参考文献之间发生漏块、重块或错位。仅看一篇流畅中文稿，很难证明标题、页末残句、下一页首块、表格标题和引用都被逐段处理，更难回到原文复核。

本作品聚焦一个明确边界：**先建立 PDF 版面来源与坐标证据台账，再检查翻译覆盖是否完整**。它不追求用摘要冒充全文，也不把跨页启发式当成事实。每个源块都有页、bbox、推断栏、原始块序、source SHA-256 和 locator；译文只能写独立 sheet，双语稿由未改写台账派生。这样人工可以按坐标找到具体漏译或篡改位置。

## 好作品：方案、流程、输入输出与适用条件

### 方案

- `extract_layout.py`：Python 标准库解析 `pdftotext -bbox-layout` XHTML；PDF 输入调用已安装的 pdftotext，临时 XHTML 只写指定 work。输出来源台账、初始翻译 sheet 和 intake 诊断；`translation_sheet.json` 是标准 JSON 数组，不是改后缀的逐行 JSON 文本。
- 来源台账以页/原始块/源文哈希建立身份，显式保存几何栏与阅读次序，区别于预设固定语义段号。
- intake 提供跨页/跨栏接续候选、低文本页、精确重复块和人工接管位置；候选不自动合并，重复不自动删除。
- `audit_coverage.py`：读取标准 JSON 数组，检查缺失、重复、未知单元、乱序、必填字段、source/provenance 篡改、状态矛盾、空译文和译法依据；另有数字、引用和公式编号启发式预警。旧版 JSON Lines 输入仅作为迁移兼容保留，交付不生成该格式。
- 格式版本 `1.1`：将 `1.0` 的逐行 sheet 改为 `translation_sheet.json` 标准数组；示例负例也全部写 `.json` 数组，成功运行后移除空 work 目录。
- 无论 complete、partial 或 invalid，都尽量生成可检查的 `bilingual.md`、`translation_zh.md` 和 `coverage_report.json`。缺译显示 unit/page/bbox 占位，不用无关文字补齐。

### 使用

正式运行时，Agent 按提交包根目录的 `SKILL.md` 读取 `/input/case.json` 与实际 `task.md`，从当前案例取得真实 case_id 和完整 output_contract，提前在 `/app/output/result.json` 写 partial，中间文件放 `/app/work`。最终 result 动态深复制合同全部字段，包括未知扩展字段，而不是套用固定白名单。

核心命令：

```bash
python3 scripts/extract_layout.py \
  --input INPUT.pdf --outdir WORK/ledger --work WORK/pdftotext

python3 scripts/audit_coverage.py \
  --ledger WORK/ledger/layout_units.json \
  --sheet WORK/ledger/translation_sheet.json --outdir OUTPUT
```

翻译者只修改 sheet 数组元素的 `translation/status/rationale/notes`，并始终保存完整标准 JSON 数组。标题、图注、表题表头、公式及编号、文内引用和参考文献均须逐块覆盖；公式原样保留时也需说明依据。无文字层、复杂版面、位图公式/表格、乱码和参考文献不可读均有明确人工接管路径。

依赖为 Python 3 标准库；PDF 模式另需镜像已安装的 Poppler pdftotext。直接 XHTML 模式不需要外部包。完整字段、状态和退出码见 `references/format.md`，算法和限制见 `references/method.md`。

### 交付

- `SKILL.md`：合法 YAML frontmatter、正式运行合同、900 秒/64 请求预算、完整翻译规则和异常处理。
- `scripts/`：两个 stdlib-only 可执行流程脚本。
- `references/`：格式与方法文档。
- `examples/synthetic/`：完全合成的两页双栏文本 XHTML、译文映射、示例 case、可执行验证器及真实生成的全部输出。

## 好效果：仅报告合成示例实测

执行命令：

```bash
cd /app/submission
python3 -B examples/synthetic/run_example.py
```

本地实际运行通过，最终终端摘要为：

```text
{"synthetic_example": "PASS", "units": 14, "coverage": "complete", "negative_tests": {"missing_entry": "partial", "duplicate_entry": "invalid", "out_of_order": "invalid", "source_tampering": "invalid"}}
```

实测范围仅限完全合成的两页双栏 XHTML：

- 2 页均被推断为双栏，共 14 个非空来源单元；完整示例有效翻译 14/14，`coverage_ratio=1.0`，完整性错误 0。
- 检出 1 个跨页接续候选，保持 `auto_merged=false`；检出 1 个由合成重复页眉形成的重复组。
- 标题、图注、公式、表题、表头、参考文献等预期 kind 均存在并进入译文。
- 验证所有单元必填字段和 source/document SHA-256，覆盖报告记录的 ledger/sheet 文件哈希与实测一致，翻译与审计前后 ledger 文件哈希不变。
- 缺少 1 个数组项的负例为 partial，覆盖率 13/14（报告中为 0.928571）；重复项、逆序和修改 source 的负例均为 invalid，四个负例临时 sheet 全是 `.json` 标准数组。
- 最终 `result.json` 使用 case 中的合成 case_id，保留示例 output_contract 的全部键及额外 `contract_extension` 对象；运行开始时确已写 early partial，result/intake 中 sheet 路径均为 `translation_sheet.json`。
- output 的 8 个真实产物均以严格 UTF-8 解码通过，不含任何逐行 JSON sheet 文件；成功后 `examples/synthetic/work/` 不存在。

逐项机器检查结果保存在 `examples/synthetic/output/example_checks.json`，实际产物可继续人工查看。上述数字只证明合成 fixture 上的结构行为，不是正式案例质量、科学内容正确性、效率提升或平台得分。未进行基础 Agent 对照，未声称任何平台增益；复杂 PDF 视觉顺序和翻译语义仍需渲染与领域人工复核。
