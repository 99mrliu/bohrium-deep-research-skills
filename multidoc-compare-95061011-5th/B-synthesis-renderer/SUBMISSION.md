# SUBMISSION — synthesis-renderer

## 好任务

多论文比较中，语义抽取完成并不等于结果便于复核：宽表难以逐格查看引文，冲突与未报告项容易淹没在长文里，HTML 若依赖 CDN 或 JavaScript 又会削弱离线归档与无障碍阅读。本作品聚焦这一下游问题：把 Agent 阅读实际 PDF/工单后填写的语义记录，渲染为可移动、可筛选、证据可展开且能人工接管的比较工作区。

边界是渲染与结构/来源校验，不是 PDF 来源抽取，也不是 estimand 分层或操作门禁。脚本不归一化科学数值、不自动池化、不编造定量结论；不同污染物、条件和未报告状态保持可见。

## 好作品

- 入口：提交根目录的 `SKILL.md`。写明 `/input` 实际 case、task、workorder 与论文，`/app/work/synthesis.json` 的 Agent 填写责任，`/app/output` 交付位置、命令、partial 和异常返回码。
- 核心：`scripts/render_synthesis.py`，仅 Python 3 标准库。校验全部声明论文、七字段、逐格 `source_document_id + paragraph_id + quote + locator`、每对论文六维可比性和五类结论关系。
- 输出：离线单文件 `comparison.html`，以及 `comparison-matrix.md`、`review-queue.md`、`evidence-index.json`、`result.json`。HTML 内嵌 CSS/少量 JS，无 CDN；无 JS 时筛选控件隐藏而全部记录保留，119 个原生 details 可展开；含搜索、全量/冲突/待复核筛选、矩阵、六维卡片、关系卡、来源和复核队列。
- 合同：保留实际 case_id 和原 output_contract 顶层键，动态映射状态、来源、产物、可比性与冲突。未知键按模板类型留空，加入 uncertainty/复核队列并降级 partial。
- 文档：`semantic-schema.json`、`renderer.md`、`review.md` 分别提供机器可读 schema、字段/合同/安全说明和人工复核步骤。
- 最小示例：三篇明确标记 SYNTHETIC 的 Markdown 论文、case/task/workorder、Agent `synthesis.json`、`run_example.py` 与真实生成的五个输出。示例不是正式案例答案。

正式运行：

```bash
python3 /skills/weekly-skill/scripts/render_synthesis.py \
  --case /input/case.json \
  --workorder /input/comparison-workorder.json \
  --synthesis /app/work/synthesis.json \
  --output-dir /app/output
```

本地从提交根目录重跑：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/run_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p 'test_*.py' -v
```

## 好效果

以下仅为实际本地证据，不是平台分数或基础 Agent 对照结论：

1. `run_example.py` 返回码 0，检查三篇合成原文中的 72 条 citation/paragraph 后生成全部五个文件；示例 `result.json` 为 `success`，含 3 个声明来源、3 对六维比较、1 条冲突和 3 个开放复核项。
2. 单元测试共 12 项，最终结果 `Ran 12 tests ... OK`。覆盖：合法示例与合同键集、错来源、非法关系、HTML 注入在 HTML/Markdown 中被转义、全部 noncomparable 仍 success、未知合同字段留空并 partial、漏声明论文、损坏 JSON 非零且写 partial、内部异常返回 3 仍保留实际合同、JSON Schema 与别名映射、缺失工单声明时禁止从语义记录反推来源，以及示例引文与段落逐条回查。
3. 使用本机 Google Chrome headless 对 1440px 桌面与 500px 窄屏首屏生成临时截图并目检；检查了矩阵、状态、导航和搜索/筛选布局。截图仅用于检查，未放入 bundle。另以静态断言确认无预置 js class、无 JS 时筛选控件默认隐藏、119 个 details 和冲突/末条证据均在原始 HTML 中。
4. 文件约束审计通过：提交树（含既有 `.layout` 与本说明）少于 50 文件，全部 UTF-8 文本，无符号链接、二进制、图片或 `__pycache__`，单文件小于 500 KB，总量远小于 2 MB；未安装依赖，未执行 GitHub 或平台提交。

未进行组织方固定案例、基础 Agent 公平对照、真实论文准确率或效率提升测量，因此不宣称这些效果。结构与 ID 校验也不能代替对实际 PDF 引文和科学判断的人工抽查。
