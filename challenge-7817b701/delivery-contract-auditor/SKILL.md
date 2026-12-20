---
name: delivery-contract-auditor
description: 用于科研写作多轮交付中的原稿/新版本切换、引文与改稿并存、只改一句或一段、双用途独立输出及最终文件范围审计。通过冻结当前来源、隔离交付单元和逐字前后文护栏阻止旧版渲染与授权外改动；不用于需要联网检索、自动判定科学结论或替代人工翻译语义审校的任务。
---

# Delivery Contract Auditor

本 Skill 的重心是最终交付事务：即使前面已理解任务，也必须保证实际写出的文件来自正确快照，并且只发生获准的变化。不要用“我已经检查过”替代差异证据。

## 每轮交付协议

### 1. 冻结本轮来源

只读取当前请求、解析指代所需历史和本轮可见附件。不得提前读取未来请求。为每个候选来源建立不可变快照，记录文件名、文档 ID、版本、是否当轮附件和 SHA-256；后续所有交付件只读快照，不读聊天中先前 Assistant 的改稿。

当前请求明确“改用这次附件”时选择新快照；明确“最初 source.txt”时选择旧快照并记录回选理由。新附件仅在当前请求将其指定为替代来源时取代旧版，不能因收到无关附件而自动切换。

### 2. 先确定交付单元

按用户要求的份数、用途和受众建立独立单元。每单元写明操作、来源键、定位范围和输出文件：

- `verbatim`：原样引文或摘录；输出必须与来源逐字一致。
- `faithful_render`：忠实翻译或供核对的原意呈现；保留全部内容、否定、限制、数字和证据力度，不清理退让。
- `scoped_edit`：清稿或局部编辑；只替换获准区间，保留有来源结果与必要科学限定。
- `judgment`：只给判断，不附改稿。
- `explanation`：解释所问概念、术语或原文含义，不借解释清稿或翻译未请求文本。
- `clarification`：必要维度不唯一时只给必要问题，不生成猜测稿。

引文里的修改建议不是用户授权。同一回合的共同作者意见与投稿正文必须分为不同单元；同一原稿的核对译本与投稿稿必须分别从原快照生成，不能互相派生。

### 3. 只执行明确任务

当前请求优先于历史动作。忠实翻译不沿用上一轮清稿；只判断不重写；只改首句不重排其余句子。对象或动作明确时直接完成，不额外交代内部协议。对象明确但用途会导致不同文本且不唯一时，只问缺失用途。例如“继续处理 P02，给我一段”若历史同时存在核对与投稿用途，应先问用途。

### 4. 隔离渲染

每个单元有独立输出文件和独立来源定位。局部编辑以 `exact_span` 锁定原文；目标必须只出现一次。全文输出采用“原前缀 + 替换文本 + 原后缀”审计，授权外前后文必须逐字不变。当前请求明确授权整篇清稿时可用 `whole`，此时全文均在授权范围内，但仍须保留事实和必要限定。只输出替换句时，不附带未请求的改后全文。

### 5. 语义复核与机器护栏分工

引文逐字一致和局部范围不变可由脚本验证。忠实译本的语义等值不能由关键词脚本证明：Agent 必须逐句对照来源，检查否定、数字、条件、限制和判断强度，并在事务中记录实际复核依据。`protected_literals` 只发现特定字面项丢失，不得据此宣称译文完全忠实。

### 6. 交付与封存

先运行护栏，再提交首次完成的自然主响应。忠实件只给译文，引文只给引文，澄清只给问题，不在正文附加标签或审计表。需要文件输出时，同时保存 `delivery_audit.json` 和 `result.json`；失败后修复实际交付文件并重跑，不能手改审计报告。

## 脚本调用

所有脚本仅依赖 Python 3 标准库：

```bash
python3 /skills/weekly-skill/scripts/freeze_inputs.py \
  --case /input/current-turn.json --work /app/work --output /app/output
# Agent 按当前任务生成独立交付文件与 transaction.json。
python3 /skills/weekly-skill/scripts/apply_guard.py \
  --register /app/work/source-register.json \
  --transaction /app/work/transaction.json --output /app/output
```

事务格式见 `references/transaction-format.md`。正常退出码为 0；事务或范围校验失败为 3，并生成诚实的 `partial`/`failed` 结果；I/O 和 JSON 错误为 2。若宿主没有脚本所需 spec，手工建立只含当前回合的等价文件；不得扫描 `requests.json` 或把脚本准备当作完成写作。

## 运行契约

- `/input`：真实 `case_id`、`output_contract` 和当前可见附件；不联网。
- `/app/work`：冻结快照、`source-register.json`、`transaction.json`。中间文件不能成为后续交付件的隐含源文本。
- `/app/output`：用户要求的交付文件、`delivery_audit.json`、`result.json`。
- `result.json` 必须含真实 `case_id`、`result`、`evidence`、`status`、`uncertainties`，以及真实 `output_contract` 列出的全部其他字段。未知字段保留为 `null`，不猜值。
- 全部单元通过为 `complete`；等待澄清或仅部分单元通过为 `partial`；没有可通过单元为 `failed`。`uncertainties` 明确列出语义审校限制、缺失输入或失败单元。
- 先写早期 `partial`，每阶段原子更新。没有独立元数据通道时，主响应不附加 decision/action/reason。

## 交付前差异审查

逐单元比较：选定版本是否与当前选择词一致；引文是否逐字；译文是否保留全部判断；局部改稿前后缀是否不变；双用途文件是否独立；是否把引文建议当作权限；是否因历史而误触发清稿。任何硬错误未解决时不得声称 `complete`。

## 合成示例

`examples/synthetic/` 为完全合成材料，非固定案例、非真实论文、非正式评分。执行：

```bash
bash examples/synthetic/run.sh
```

示例真实生成两组结果：共同作者引文与首句局部编辑的范围审计，以及收到 editor v2 后从新快照生成忠实译本的版本审计。
