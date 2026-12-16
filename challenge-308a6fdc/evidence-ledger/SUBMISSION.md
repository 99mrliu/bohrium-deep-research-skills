# SUBMISSION — evidence-ledger

## 好任务

科研写作中，数字“看起来对”、引文“就在附近”并不等于论断得到支撑。尤其容易失守的是：直接转写时改了数值或单位，派生指标用了错误输入/公式，观察或相关证据被写成因果结论，材料冲突在成稿时消失，以及结果合同缺字段却被默认补齐。

本作品聚焦一个可独立复核的环节：为每条关键论断建立语义范围与来源映射，复算派生值，审计论断强度，并把冲突、缺口和合同缺项保留到最终结构化结果。它解决写作后的证据对齐问题，不试图替代完整论文系统或领域评审。

## 好作品

- `SKILL.md` 给出触发与近邻不触发、/input 到 /app/work 再到 /app/output 的工作流、900 秒/64 请求预算、honest partial 和原 output_contract 保全规则。
- `scripts/audit_evidence.py` 仅依赖 Python 3 标准库。它读取真实 manuscript、Agent 编写的 claims JSON、原材料、case 和 result fields JSON，生成 `audit.md`、`audit.json`、`result.json`。
- 机械检查包括：逐字 quote 必须落在声明的 1-based 行区间；正文 claim id 或 exact_text 必须满足出现次数；direct 数值/单位及容差；derived 的 AST 白名单和 Decimal 独立复算；观察/相关证据的因果强措辞警告；conflict/gap 汇总到 uncertainty。
- 派生表达式没有 eval/exec，输入也各有原文锚点。strict 出错退出 2，同时保留审计与 result；无法正常读取/运行退出 3。合同缺项写 `PENDING`，不伪造完成。
- `references/` 明确 schema、写作规则和限制：quote 命中不证明语义蕴含，数值一致不证明公式或研究设计正确，语义仍由 Agent/人工判断。
- `examples/` 是明确标注的合成输入；`examples/output/` 保存真实运行生成的合成示例输出，不是正式案例答案。

## 好效果

仅报告 2026-12-16 在本机完成的合成软件测试，不声称平台分数、固定案例表现或相对基础 Agent 的提升：

1. **成功路径**：从 bundle 根目录实际运行 strict 命令，退出 0；3/3 claims 通过，errors=0、warnings=0、missing_result_fields=0，机械审计 `status=pass`，最终 `result.json.status=complete`、`partial=false`。样本量 n=12/n=11 的合成冲突仍保留在 uncertainty，没有被“通过”吞掉。产物见该目录的 manuscript.md、claims.json、result_fields.json、audit.md、audit.json 和 result.json。
2. **派生错误失败路径**：在自动清理的临时副本中把公式乘数由 100 改为 1000，实际得到预期退出 2，发现 `DERIVED_MISMATCH`，`status=fail`、`partial=true`，三份审计输出仍生成；临时文件随后删除。
3. **补充安全检查**：在临时副本中使用函数调用表达式，AST 白名单拒绝并返回 strict 错误；观察证据因果措辞产生 CAUSAL_OVERSTATEMENT、partial 和退出 2。另将 C-DIRECT 的 18.0 mg/L 删除但保留其他论断中的同值，审计仍正确定位 MANUSCRIPT_NUMERIC_NOT_FOUND，证明检查限定在当前 claim 而非整稿。缺字段路径也按设计写入 PENDING/partial。

### 已知局限

当前只直接读取 UTF-8 文本，不做 PDF/OCR/Office 提取；因果词检查可能误报和漏报；不做单位量纲分析、统计设计或文献真实性验证；语义蕴含没有被机械证明。本地负向测试是构造输入，不是正式案例评测。
