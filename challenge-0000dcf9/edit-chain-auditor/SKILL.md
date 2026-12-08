---
name: edit-chain-auditor
description: 科研插图局部修改与连续多轮修改的版本链治理与像素级验收。当任务给出一张底图（科研示意图、机制图、流程图等）并要求只改指定对象的颜色/材质/形状或替换素材、保护其余区域、且多轮修改必须基于指定底图版本并继承前轮结果时使用。核心方法：把每轮修改组织为"指定底图版本 → 目标/保护掩码 → 生图模型局部编辑 → 像素审计（保护区零改动、目标区确有改动、前轮内容零漂移）→ 保护区回贴修复 → 登记新版本"的闭环，用纯标准库脚本量化验收，而不是凭目测判断。版本账本以 sha256 锁定每一版底图，杜绝用错底图、丢失前轮修改。不适用：从零生成整张插图（无局部修改约束）、成组文字与语言版本排版（G04 类任务）、需要凭空补画原图不存在的真实实验细节的场景。
---

# edit-chain-auditor：局部修改的版本链与像素验收

## 解决什么问题

局部修改的三类典型失败：生图模型改了目标也"顺手"改了保护区；多轮修改时选错
底图（用了原始图而不是上一轮的确认稿）；前轮已确认的修改在新一轮被悄悄冲掉。
本 Skill 不寄希望于模型自觉，而是把每一轮变成**可量化验收的工程闭环**：

```
指定底图版本 vN（sha256 锁定）
   │  目标掩码 + 保护范围（Agent 从案例文本形式化）
   ▼
生图模型局部编辑 → 候选图 cand
   ▼  audit_round.py
像素审计：保护区改动 = 0？目标区确有改动？前轮区域漂移 = 0？
   │  不过 → 保护区回贴修复（cand 只取目标区，其余逐位回贴 vN）
   ▼
确认稿 vN+1 登记入账本 → 下一轮以 vN+1 为底
```

## 运行环境契约（平台固定案例）

1. 输入在 `/input/`：`case.json`（含 `case_id`、`output_contract`、底图与各轮
   修改要求）、`task.md`、底图与可选替换素材。**先读真实文件**，不要凭文件名猜内容。
2. 中间产物放 `/app/work/`（账本、掩码、候选图、审计报告），最终交付放
   `/app/output/`（确认稿、对照图、修改记录、result.json）。
3. `/app/output/result.json` 必须含 `case_id` 与 `output_contract` 声明的**全部
   字段**；做不到的字段写 `null` 并降级为 `partial`，禁止编造。
4. 预算约 64 次模型请求 / 900 秒：每轮至多 2 次生图调用（首次 + 必要时一次
   重试），审计与修复全部交给脚本，不要用模型反复"看图猜"。
5. 脚本只依赖 Python3 标准库（PNG 解码器自带）。底图若是 JPG/WebP 或隔行 PNG，
   先用环境内可用工具（ImageMagick / Pillow / sips 等）转为非隔行 PNG 并记录；
   无法转换时按"异常处理"降级，不得谎报审计通过。

## 工作流（严格按序，每轮都走完整闭环）

### 步骤 0：建目录、盘点输入、锁定底图 v0

```bash
mkdir -p /app/work /app/output
python3 /skills/weekly-skill/scripts/case_intake.py --input /input --work /app/work
# 多图时必须显式指定底图：--base /input/<底图.png>
```

得到 `intake_report.json`（各文件 sha256、尺寸）、`ledger.json`（v0 已登记）、
`output_contract.json`（result.json 必填字段清单）、`edit_plan.json` 骨架。

### 步骤 1：把案例文本形式化为逐轮计划与掩码

按 `references/case-contract.md` 填写 `/app/work/edit_plan.json`：每轮的
`base_version`（默认取账本 head，案例指定版本时必须用指定版本）、`target`、
`edit_instruction`（尽量保留案例原文）、`target_regions`、`protect_regions`。
然后用脚本生成掩码，**先看掩码统计再决定是否需要调整区域**：

```bash
python3 /skills/weekly-skill/scripts/make_masks.py \
  --base /input/base.png --spec /app/work/round1_regions.json \
  --out /app/work/mask_r1.png
# 输出 target_pixels / target_fraction / bbox，面积明显不对就回改区域说明
```

区域可用矩形/椭圆/多边形/颜色取样，像素或相对坐标；`exclude` 列表用于挖出
目标区内的保护孤岛。目标区紧贴对象边缘（余量 ≤5%），掩码越大，候选图里被保留
的"模型自由发挥"就越多。

每次生成掩码时附 `--overlay /app/work/overlay_r<N>.png`：输出"目标区淡红着色 +
红色轮廓"叠加图。**生成前先目检叠加图**确认区域罩住的是正确对象、保护孤岛已
扣除，再调用生图模型；叠加图随最终产物一并交付，供评审核对区域声明。

### 步骤 2：调用生图模型做局部编辑（每轮 ≤2 次）

以**当前账本指定版本的文件**为底图，把底图与（如工具支持）掩码一并交给图像
编辑/生成工具。提示词模板见 `references/audit-criteria.md` 附录，要点：

- 明确"只改 <target> 的 <属性>：<edit_instruction>"；
- 明确保护清单："其余所有对象、文字、箭头、背景、画布尺寸与布局保持逐像素不变"；
- 多轮时把"前轮已确认的修改必须原样保留"写进提示词；
- 有替换素材时把素材作为参考图一并提供，并指明放置位置与缩放范围。

保存候选图为 `/app/work/cand_r<N>.png`。**候选图不是交付物，必须过审计。**

### 步骤 3：像素审计 + 保护区回贴修复 + 登记新版本

```bash
python3 /skills/weekly-skill/scripts/audit_round.py \
  --candidate /app/work/cand_r1.png --mask /app/work/mask_r1.png \
  --ledger /app/work/ledger.json --base-version v0 \
  --report /app/work/audit_r1.json --heatmap /app/work/diff_r1.png \
  --repair /app/work/edited_r1.png --feather 3 \
  --inherit round1=/app/work/mask_r1.png \
  --new-version v1 --round 1
```

底图由账本按 `--base-version` 自动解析，**不需要手工找文件**；若同时传 `--base`，
脚本会比对文件 sha256 与账本记录，不一致直接拒绝（exit 2）——用错底图在工具层
就被拦住。

审计判据与阈值含义见 `references/audit-criteria.md`：

- **保护区**：目标区外改动像素数必须为 0（容差 `--tolerance 2`）；
- **目标区**：确有改动（≥ `--min-inside-pixels`），为 0 说明编辑未生效；
- **继承**：第 2 轮起用 `--inherit` 挂前轮掩码，漂移像素逐轮归因。

`--repair` 输出"目标区取候选、其余逐位回贴底图"的修复稿：保护区与继承**构造性
通过**。`--feather N`（建议 2–4 px）把融合渐变带放在**目标区内侧**：边缘向底图
渐变、深处取候选，消除硬切边，区外像素依然逐位不变。修复后目标区内容明显不符合
要求时，才回到步骤 2 重试一次；仍不行就如实记 `partial`，不要硬交付。审计通过才
登记新版本；未过审计的候选永远不进账本。

### 步骤 4：对照图与交付

每轮生成三面板对照（底图 / 确认稿 / 原始候选 diff 热图，红=保护区改动、
绿=目标区改动）：

```bash
python3 /skills/weekly-skill/scripts/make_comparison.py \
  --panels <底图> /app/work/edited_r1.png /app/work/diff_r1.png \
  --labels "BASE V0" "ROUND 1" "RAW DIFF R1" --out /app/work/comparison_r1.png
```

把最终确认稿（及案例要求的各轮稿）、对照图、区域叠加图、审计报告复制到
`/app/output/`。

### 步骤 5：写 result.json 与修改记录

```bash
python3 /skills/weekly-skill/scripts/finalize_result.py \
  --work /app/work --output /app/output \
  --assignments /app/work/result_fields.json --status complete \
  --uncertainty "例如：底图原为 JPG，已转 PNG；差异仅限有损压缩噪声。"
```

`result_fields.json` 由 Agent 按 `output_contract` 逐键填写（如
`{"edited_image": "edited_image.png", ...}`）。缺键自动写 `null` 并降级
`partial`；`change_log.md` 由账本自动生成，含版本链、逐轮审计结果与限制说明。

## 异常处理

| 情况 | 处置 |
|-|-|
| 底图无法解码（格式/隔行/位深） | 先转换；不行则只做视觉对照并在 result.json 记 `partial`，说明审计未执行 |
| 候选画布尺寸变了 | 审计直接 fail；用缩放工具对齐到底图尺寸后重审，或重新生成 |
| 底图 sha256 与账本记录不符 | 脚本拒绝执行（exit 2）：核对 base_version，禁止绕过校验 |
| 原始候选保护区有污染 | 常规现象：`--repair` 回贴后复审，污染面积记入审计报告 |
| 第 N 轮候选丢失前轮修改 | `--inherit` 检出；以正确底图版本修复/重做，禁止交付该候选 |
| 目标区改动为 0 | 编辑未生效：改提示词重试一次；仍 0 则记 `partial` |
| 区域说明无法确定（描述含糊） | 用颜色取样/多边形逼近并在 `uncertainty` 写明掩码是近似 |
| 预算耗尽 | 已确认版本+审计报告先交付，未完成轮次记 `partial` |

## 资源清单

- `scripts/case_intake.py`：输入盘点、sha256 登记、v0 入账、契约字段提取。
- `scripts/make_masks.py`：区域说明 → 目标掩码 + 目检叠加图（含颜色取样、exclude 孤岛）。
- `scripts/audit_round.py`：像素审计 + 羽化回贴修复 + 底图版本哈希校验 + 版本登记（验收核心）。
- `scripts/make_comparison.py`：底图/确认稿/diff 热图三面板对照图。
- `scripts/finalize_result.py`：result.json（契约逐键、诚实 partial）+ change_log.md。
- `scripts/png_lite.py`：纯标准库 PNG 解码/编码/小字体绘制（被上述脚本复用）。
- `references/case-contract.md`：edit_plan、区域说明、账本与 result.json 契约。
- `references/audit-criteria.md`：验收判据、阈值、修复语义、生图提示词模板。
- `examples/run_example.sh` + `examples/minimal_example.md`：**合成示例**端到端演示
  （候选图由 `scripts/make_synthetic_case.py` 模拟，非真实生图模型输出）。

## 边界

本 Skill 管"改得对不对、保护住没有、版本连上没有"，不管科学内容本身是否正确；
审计只保证目标区外逐像素不变，目标区内的视觉质量仍需一次人工/模型目检确认。
版本：v1.1（2026-12）——新增目检叠加图、羽化回贴修复与底图版本哈希校验。
