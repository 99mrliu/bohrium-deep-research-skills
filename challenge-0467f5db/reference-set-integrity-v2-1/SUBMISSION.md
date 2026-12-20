# Reference Set Integrity v2.1 提交说明

## 好任务

科研检索不能只用返回记录数证明覆盖充分。本作品针对给定已知相关参考集，冻结可追溯分母，逐参考、逐查询核对命中，解释残余遗漏，并用真实本地补检响应计算唯一新增严格命中。它防止以查询结果反填分母、把未命中当作不相关、把冲突候选当作严格命中，以及把计划或失败响应当作已完成补检。

适用范围是参考集完整性、身份去重与冲突、覆盖复算、漏检归因和本地定向补检。作品不执行未提供的远程检索，不代替全文阅读或系统综述正式纳排，也不推断远程数据库的实际收录状态。

## 好作品

运行时读取 `/input/case.json`、`/input/task.md` 及实际材料，在 `/app/work` 保存来源清单和必要 sidecar，在 `/app/output` 生成 `result.json`、覆盖报告、冻结参考账、分母清单、身份决策、命中矩阵和补检登记。`result.json` 保留 `case_id`、原始 `output_contract`、全部可识别合同字段、逐字段映射报告、来源、不确定性和变更记录；无法可靠映射的字段保持 `null` 并标记 `partial`。

首选调用：

```bash
python3 /skills/weekly-skill/scripts/freeze_reference_set.py \
  --input /input --work /app/work --output /app/output
python3 /skills/weekly-skill/scripts/self_check.py
```

脚本只依赖 Python 3 标准库，不联网。退出码为 `0=complete`、`2=partial`、`3=致命输出错误`。Canonical sidecar 可为 PDF 或私有结构提供显式角色、原始文件 SHA-256、页码或 JSON 定位和原文摘录；缺证据时不得补造记录。

v2.1 保持 v2 的参考集治理方向，修复以下可复现问题：保留 Crossref 数组标题并参与冲突判定；区分 pending 定义、真实响应与 HTTP 4xx/5xx 失败；纳入 retained reference graph 的嵌套参考；将 `strict_coverage` 投影为最终数值覆盖率；让 delta=1 主证据始终指向实际分配该增量的首个补检 run。

随包 `examples/input/` 和自检输入均为合成示例，非正式案例结果。独立使用步骤、异常规则、输入结构和证据口径见 `SKILL.md`、`references/identity_policy.md` 与 `examples/EXAMPLE.md`。

## 好效果

本提交不把文字自述或合成数据当作平台正式效果。可核验证据来自真实执行的主示例与扩展合成回归：主示例冻结 7 条原始参考为 6 个 eligible unique works，strict before 为 `3/6=0.5`，本地补检后 strict after 为 `4/6=0.6666666666666666`，唯一 delta 为 1，两个残余分别保留 candidate-only 与空响应闭环证据。

修复前，新增回归实际复现了 Crossref 冲突标题被误判 strict、重复补检主证据与 per-run delta 不一致等错误。修复后，同一组合成输入分别得到 candidate-only/partial 和首个 delta run 的一致证据；pending 与 HTTP 404 保持 open，嵌套参考进入分母，数值合同字段输出数值。最终自检结果、退出码、示例产物和确定性复跑哈希是本地验证依据，不预测或声称平台评分提升。
