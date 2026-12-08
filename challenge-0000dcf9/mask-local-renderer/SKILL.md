---
name: mask-local-renderer
description: 科研插图局部修改的确定性渲染引擎与内容寻址版本链。当任务要求在已有科研示意图/装置图/机制图上做局部颜色、材质、形状或素材替换，且保护其余区域、连续多轮修改须基于指定底图版本并保留前轮结果时使用。核心方法：不用生图模型重绘整张图，而是把修改编译成区域掩码 + 确定性光栅算子（recolor/material/shape/asset），由纯标准库渲染器逐像素执行——掩码外像素构造性逐位不变，每轮写盘后读回自校验；超出确定性表达能力的语义修改走 fill 算子，把生图模型输出仅作为区域内容来源合成回底图。所有版本以 sha256 内容寻址入库，底图解析、父链完整性、result.json 契约字段均由脚本强制。不适用：整图从零生成、成组文字与语言版本排版（G04）、需要补画原图不存在的真实实验细节。
---

# mask-local-renderer：确定性局部渲染 + 内容寻址版本链

## 解决什么问题

用生图模型做局部修改，等于把整张图——包括明确不许动的区域——交给一个随机
过程。本 Skill 把修改下沉为**确定性光栅算子**：颜色迁移、材质程序化生成、
参数化形状重绘、替换素材双线性合成。修改在指定区域掩码内逐像素计算，掩码外
**逐位不变是构造出来的**，不是审计出来的。版本库按内容哈希寻址，选错底图、
文件被篡改都会显式报错。生图模型只在语义超纲时通过 `fill` 算子提供区域内容。

```
案例逐轮要求 → plan.json（region + op + params + base 版本）
     ▼  render_case.py
解析底图版本 → 应用算子（掩码内）→ 读回自校验（掩码外 = 0 改动）
     ▼
内容寻址入库 rN → 对照图 → 下一轮以 rN 为底
```

## 运行环境契约（平台固定案例）

1. 输入 `/input/`：`case.json`（`case_id`、`output_contract`、底图与逐轮修改要求）、
   `task.md`、底图与可选替换素材。先读真实文件再动手。
2. 中间产物 `/app/work/`（store/、rounds/、reports/、comparisons/），交付
   `/app/output/`。result.json 含 `case_id` 与 output_contract **全部字段**；
   缺字段写 null 并降级 partial，禁止编造。
3. 脚本仅依赖 Python3 标准库。输入若是 JPG/WebP/隔行 PNG，先用环境可用工具转为
   非隔行 PNG 并在 uncertainty 记录；素材必须是可解码 PNG。
4. 预算约 64 次模型请求 / 900 秒：确定性路径**不消耗生图调用**，模型请求只花在
   读题、区域形式化和必要的 fill 生成上。

## 工作流

### 步骤 0：建目录、读题、版本库初始化

```bash
mkdir -p /app/work /app/output
python3 /skills/weekly-skill/scripts/version_store.py init \
  --store /app/work/store --base /input/<底图.png> --case /input/case.json
```

### 步骤 1：把逐轮修改要求编译成 plan.json

按 `references/edit-operators.md` 为每轮选择算子与参数：区域（rect/ellipse/
polygon/color，fraction 或 pixel 单位，可 feather 羽化、exclude 挖保护孤岛）、
目标颜色/材质/形状/素材、底图版本（案例指定版本必须照用，否则用 head）。
判断顺序：能用确定性算子就不用生图；素材替换直接用 `asset`；只有"把此装置
换成另一台真实设备的照片"这类语义内容才用 `fill`（先调生图模型产出局部内容，
保存为 PNG，作为 `from` 输入）。

### 步骤 2：逐轮渲染（自动自校验 + 入库 + 对照图）

```bash
python3 /skills/weekly-skill/scripts/render_case.py \
  --store /app/work/store --plan /app/work/plan.json --work /app/work
python3 /skills/weekly-skill/scripts/version_store.py verify --store /app/work/store
```

每轮输出：rounds/round_N.png、reports/round_N.json（含 `outside_changed=0` 的
读回证明、inside_changed、bbox）、comparisons/round_N.png（底图/本轮结果对照）。
某轮自校验失败会立即停止且不入库，已确认轮次不受影响。

### 步骤 3：交付

```bash
# 取 head 版本作为最终稿（或按案例要求的轮次稿）
python3 /skills/weekly-skill/scripts/version_store.py resolve --store /app/work/store --ref head
cp <head 文件> /app/output/edited_image.png
cp /app/work/comparisons/*.png /app/work/reports/*.json /app/output/
python3 /skills/weekly-skill/scripts/build_delivery.py \
  --store /app/work/store --output /app/output --case /input/case.json \
  --assignments /app/work/result_fields.json --status complete \
  --uncertainty "如实填写限制，例如底图由 JPG 转换"
```

`result_fields.json` 由 Agent 按 output_contract 逐键填写；`change_log.md` 由版本
链自动生成。

## 异常处理

| 情况 | 处置 |
|-|-|
| 底图/素材不可解码 | 先转码；失败则记 partial 并说明，不谎报渲染成功 |
| 区域掩码为空 | 报 empty region；回改区域参数，禁止放空交付 |
| 颜色迁移后目标区无变化 | 检查 from_rgb/tolerance 是否匹配对象实际颜色（可用 color 区域先取样统计） |
| 需要语义级新内容 | 用 fill：生图模型只提供区域内容，合成由渲染器完成，保护不变 |
| 案例要求回到旧版本再改 | plan 中 base 写该版本 id/version，store 支持分支，不覆盖历史 |
| 自校验 outside_changed ≠ 0 | 渲染器 bug 或画布错位：停止交付，修复后重跑 |
| 预算耗尽 | 已入库版本与报告先交付，未完成轮次记 partial |

## 资源清单

- `scripts/rasterkit.py`：PNG 编解码、羽化掩码几何、混合、HSL、双线性缩放、
  种子噪声（纯标准库）。
- `scripts/local_edit.py`：recolor/material/shape/asset/fill 算子与单轮自校验。
- `scripts/version_store.py`：内容寻址版本库 init/resolve/commit/verify。
- `scripts/render_case.py`：逐轮执行计划、对照图、读回证明、入库。
- `scripts/build_delivery.py`：result.json（契约逐键、诚实 partial）+ change_log.md。
- `references/edit-operators.md`：算子语义、参数表、区域规范、fill 提示词约定。
- `references/delivery-contract.md`：plan/chain/result.json 字段与交付目录。
- `examples/run_example.sh` + `examples/minimal_example.md`：**合成示例**（4 轮确定性
  渲染，不调用生图模型）。

## 边界

本 Skill 管"局部修改精确落实、保护区逐位不变、版本链可追溯"，不判断科学内容
正确性；recolor 保留明暗结构但不做光照重估，材质为程序化近似；语义级新内容依赖
fill 的外部模型质量。版本：v1.0（2026-12）。
