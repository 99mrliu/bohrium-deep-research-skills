# 最小 SYNTHETIC 示例

## 目的

本示例只验证接口和证据坐标，不是正式科研案例、正式答案或测评结果。所有生成的数据都带 `SYNTHETIC` 标记；DOCX/XLSX 是运行时由 ZIP/XML 生成的真实最小 OOXML 文件，不随 Skill 提交二进制文件。

## 一条命令

在 Skill 根目录执行，并显式给出一个专用演示根：

```bash
sh examples/run_example.sh /tmp/format-native-evidence-demo
```

在平台安装路径下也可执行：

```bash
sh /skills/weekly-skill/examples/run_example.sh /app/work/format-native-evidence-synthetic
```

不要把演示根设为 `/input` 或正式 `/app/output`。非空目录若没有 `.format-native-evidence-synthetic-demo` 安全标记，脚本会拒绝覆盖；有标记的专用演示根可被安全重建。

## 实际执行内容

1. `make_fixture.py` 生成根 `case.json`/`task.md`，以及 materials 下的：
   - Markdown 与 TXT；
   - CSV；
   - JSON 与 JSONL；
   - DOCX 正文段落及表格单元格；
    - XLSX 工作表及单元格；
    - 一个含相反版本说法的历史 TXT 副本；
   - 一个 `.bin` 不支持类型，用于检查 inventory 跳过状态。
2. bootstrap 提前写出 `output/result.json`。
3. native_index 建立索引；根 case/task 不进入材料 evidence units。
4. evidence_search 执行普通命中、无命中、JSON 字段名、中文 bigram，以及 `--match all` + `--exclude-path` 召回。
5. `make_answers.py` 从**实际索引**选择 evidence ID、原文和 locator，生成带 claim 回链与根元数据引用的有效草稿、一个把 `release-B` 错改为 `release-Z` 的无效草稿、一个结构化 `no_evidence` 草稿、一个保留双方引用的未解决冲突草稿，以及一个冲突侧引用越界的无效草稿。
6. 有效草稿必须 audit pass、finalize complete；缺证草稿必须保留 `evidence_gap.missing/searched` 和空 citations，也可 audit pass、finalize complete；未解决冲突必须保留双方来源和 uncertainty。
7. 无效引文必须 audit fail、finalize partial；无效冲突必须 audit fail；shell 检查预期退出码，不把预期失败当成示例自身失败。
8. `check_example.py` 读取真实 JSON 并断言坐标、字段、状态、缺证计数和错误码。

## 生成物

```text
DEMO_ROOT/
  input/                       SYNTHETIC 输入
  work/native_index.json       原生证据索引
  work/search.json             有命中结果
   work/search_empty.json       status=empty 且 results=[]
   work/search_field.json       JSON 字段名召回
   work/search_cjk.json         中文 bigram 召回
   work/search_all.json         全词项匹配与排除路径
  work/draft_valid.json        有效接口示例
  work/draft_invalid.json      故意错误引文
   work/draft_no_evidence.json  合规缺证回答
   work/draft_conflict.json     双方引用的未解决冲突
   work/draft_conflict_invalid.json  冲突侧引用越界
  work/audit_valid.json        pass
  work/audit_invalid.json      fail / quote_mismatch
  work/audit_no_evidence.json  pass / abstained_answers=1
  output/result.json           complete
   output/no_evidence_result.json  complete，citations=[]
   output/conflict_result.json   complete，conflict_report 保留双方
  output/invalid_result.json   partial
```

有效输出中的 Markdown 引用带行范围与标题上下文，DOCX 引用带表格/行/列；`claim_source_links` 将每条论断连回 quote、字符跨度、路径、哈希与 locator；`coverage_report` 公开逐文件、目录和逐 answer 覆盖及 `question_coverage`，`question_coverage_report` 单列显式问题状态。无效输出在 `finalization_issues` 中含 `citation_audit_failed`。所有结果的语义蕴含字段都明确为未检查。

## 单独调用

若只想查看索引：

```bash
python3 examples/make_fixture.py --root /tmp/format-native-evidence-demo
python3 scripts/native_index.py \
  --input /tmp/format-native-evidence-demo/input \
  --output /tmp/format-native-evidence-demo/work/native_index.json
```

若本机没有 `pdftotext`，此最小示例不受影响，因为示例不伪造 PDF 成功结果。PDF 的 `tool_unavailable`、`no_text` 和 `tool_error` 行为见原生定位文档。

完整回归（含中文 bigram 排序、每路径限额、目录 inventory、逐题覆盖、answer/claim 必填、冲突专属原因、真实文本 PDF、TSV、重复、损坏文件、权限、陈旧恢复和确定性）：

```bash
python3 scripts/selfcheck.py --root /tmp/format-native-evidence-selfcheck
```
