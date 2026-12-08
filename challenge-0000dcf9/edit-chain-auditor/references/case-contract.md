# 输入契约与中间文件规范（edit-chain-auditor）

## 1. 平台输入（只读）

| 文件 | 内容 | 用法 |
|---|---|---|
| `/input/case.json` | `case_id`、`output_contract`、底图与逐轮修改要求（字段名以实际案例为准） | `case_intake.py` 读取并提取契约 |
| `/input/task.md` | 自然语言任务书 | Agent 精读，逐轮拆出：底图版本、改哪里、怎么改、保护范围 |
| `/input/<图片>` | 底图（PNG/JPG 等） | 哈希登记为 v0；非 PNG 先转换 |
| `/input/<素材>` | 可选替换素材 | 作为生图参考图，登记 sha256 |

输入中的每一轮修改都必须能落到四个要素：**base_version、target、
edit_instruction、protect**。案例没写 base_version 时取账本 head（最近确认版）。

## 2. edit_plan.json（Agent 填写）

```json
{
  "schema": "edit-chain/plan/v1",
  "case_id": "…",
  "canvas": {"width": 480, "height": 360},
  "rounds": [
    {
      "round": 1,
      "base_version": "v0",
      "target": "对象在案例中的称呼",
      "edit_instruction": "颜色/材质/形状/素材替换的具体要求，保留案例原文",
      "protect": ["保护对象清单，来自案例"],
      "target_regions": {"include": ["<region>"], "exclude": []},
      "protect_regions": {"include": []},
      "replacement_asset": null
    }
  ]
}
```

## 3. 区域说明（make_masks.py 的 --spec）

```json
{
  "units": "pixel",
  "include": [
    {"type": "ellipse", "cx": 120, "cy": 150, "rx": 63, "ry": 63},
    {"type": "rect", "x": 0.31, "y": 0.64, "w": 0.20, "h": 0.28, "units": "fraction"},
    {"type": "polygon", "points": [[10, 20], [80, 20], [45, 70]]},
    {"type": "color", "rgb": [211, 62, 62], "tolerance": 30}
  ],
  "exclude": [{"type": "rect", "x": 100, "y": 100, "w": 20, "h": 20}]
}
```

- `units` 可在顶层或单个 region 上声明：`pixel` 或 `fraction`（0–1 相对画布）。
- `include` 求并集 = 目标区；`exclude` 后减 = 目标区内的保护孤岛。
- `color` 区域在 `--base` 图上按 RGB 欧氏距离 ≤ tolerance 选取，适合"改这种颜色
  的对象"；颜色取样跨对象命中时改用几何区域 + exclude。
- 目标区紧贴对象边缘，余量 ≤5%；余量越大，候选图的自由发挥保留得越多。
- 生成掩码后检查 `target_fraction`：一个局部对象通常占画布 1%–30%；占比异常
  （≈0 或 >50%）先回改区域说明，不要带病进入生成。

## 4. ledger.json（版本账本，脚本维护，Agent 不手改）

```json
{
  "schema": "edit-chain/ledger/v1",
  "case_id": "…",
  "versions": [
    {"id": "v0", "file": "/abs/base.png", "sha256": "…", "parent": null,
     "round": 0, "status": "confirmed", "note": "base image as delivered"},
    {"id": "v1", "file": "/app/work/edited_r1.png", "sha256": "…",
     "parent": "v0", "round": 1, "status": "confirmed", "note": "…"}
  ],
  "head": "v1",
  "audits": [{"round": 1, "report": "/app/work/audit_r1.json",
              "raw_candidate_pass": false, "repair_used": true}]
}
```

规则：
- 每轮 `--base` 必须是账本中已确认版本的文件；案例指定底图版本时以案例为准。
- 候选图只有通过审计才以 `--new-version` 登记；`head` 随之推进。
- 案例要求"回到某版再改"时，新版本的 `parent` 指向该旧版本即可，账本天然是
  一棵版本树，不需要覆盖旧文件。

## 5. result_fields.json 与 result.json

`result_fields.json` 由 Agent 按 `output_contract.json.required_fields` 逐键
填写，值引用 `/app/output/` 内的相对路径或结构化内容。`finalize_result.py`
保证：
- `case_id`、`status`、`artifacts`、`versions`、`uncertainty` 始终存在；
- 契约字段逐一写入；未覆盖字段写 `null` 并进 `missing_fields`，状态降级
  `partial`；
- `change_log.md` 同步生成（版本链 + 逐轮审计 + 限制）。

## 6. 交付目录建议

```
/app/output/
  edited_image.png          # 最终确认稿（或按契约命名的各轮确认稿）
  comparison_r1.png …       # 三面板对照图
  audit_r1.json …           # 量化审计报告
  change_log.md             # 修改记录（版本链 + 验收 + 限制）
  result.json
```
