# SUBMISSION

## 好任务

多库结果拼接后，最难复核的不是“列表够不够长”，而是“两条观察是否真是同一作品、字段究竟来自哪个原始响应、没有字段是否意味着字段为假”。DOI/PMID 冲突、preprint 与 journal version、同名异文、日期语义混用、citation count 快照差异都会让无声合并制造虚假确定性。

本作品选择上游来源真实性与身份/字段证据图这一明确问题：固定本地原始字节，保留 query/request context 和逐字段 provenance，把可自动合并、只能展示、必须人工裁决三类情况分开。它不做实时检索或查询规划，不把输入快照外推为全球覆盖。

## 好作品

入口是 `scripts/source_trust_audit.py`，仅依赖 Python 3 标准库：

```bash
python3 scripts/source_trust_audit.py --input /input --work /app/work --output /app/output
```

支持 Crossref、EuropePMC 和 publisher citation-meta HTML，以及标准化 observations；支持原始响应、`wrapper.response`、JSON 和 JSONL。清单可声明来源、query、request 和 snapshot 时间。运行先写 partial 契约，再逐阶段 ingest、identity resolution、merge、incremental import 和 contract resolution。

核心产物包括 candidates、records、有向 reference graph、coverage/source-only、conflicts/review_queue、query ledger、evidence observations、可读报告和 import_state。每条字段 alternatives 都保留 raw values 与 origin；原始文件有 SHA-256，JSON 记录有可解析 RFC 6901 pointer。reference assertions 保留 raw value 和 pointer，仅按明确标识符链接已知 record，未知 target 保持 unresolved，不推断真实引用状态。矛盾 DOI/PMID 不自动合并，逐作者姓名变体比较后仍需 complete-link 防传递链，版本疑义进入人工队列。日期不混语义，引用计数不跨源求和/取最大，撤稿未知不写成 false。

增量状态以规范化内容的 SHA-256 判定 added/changed/unchanged，并保存 observation/identifier aliases，使同一观察补 DOI 能继承 record ID 且报 changed；历史 records/sources 缺席只报告 not observed，不推断删除。原始 output_contract 的未知字段可经 Agent 显式 map 到实际产物，否则保持 unresolved 并 partial；field/select 缺 key 不会写 null 冒充 complete。input root 内路径和 artifact 引用相对保存。退出码为 0/2/3，分别表示 complete、honest partial 和无法写契约。

## 好效果

本提交不虚构 benchmark 分数，也不声称优于平台基础 Agent；正式对照和得分应由组织方在固定案例上产生。

可独立复核的运行证据在 `examples/`：合成输入包含三种 adapter、一个三源精确合并、一个单来源记录、一个 preprint/journal 版本疑义和一个 DOI 冲突。实际运行得到 8 条 observations、6 条 records、5 个身份候选对和 2 个开放 review 项，因此按设计为 partial（退出码 2），而不是为了“完成”强行合并。相同输入再次运行，6 条记录和 3 个来源全部 unchanged；连续相同运行的输出可做字节级比较。另有可恢复 malformed input 示例，损坏文件被明确记录，同时有效 observation 仍生成记录并返回 2。

这些例子证明流程执行与失败降级，不是科学文献真实性、数据库覆盖率或正式案例效果的替代证据。
