# 计划、版本链与交付契约（mask-local-renderer）

## 1. plan.json（Agent 按案例编写）

```json
{
  "schema": "local-render/plan/v1",
  "case_id": "…",
  "rounds": [
    {"round": 1, "base": "v0", "op": "recolor",
     "label": "一句话修改摘要",
     "params": {"region": {"include": [{"type": "rect", "x": 0.35, "y": 0.35,
                                        "w": 0.29, "h": 0.43, "feather": 2}]},
                "target_rgb": [46, 150, 120]}}
  ]
}
```

- `base`：`v0` / `rN` / `head` / `round:N` / 内容 id。案例指定底图版本时逐字照用；
  未指定时用 `head`（最近确认版本）。
- 每轮只表达一个修改要求；多轮按案例顺序连续执行。
- 修改要求含糊时，在 plan 里取最近似区域，并在 build_delivery 的
  `--uncertainty` 中声明近似性。

## 2. 版本库（store/）

```
store/
  versions/<sha256 前16位>.png   # 不可变，内容即身份
  chain.json                     # 版本链
```

chain.json 条目：`{version: "rN", id, sha256, file, parent, parent_version,
round, op, params, note}`。规则：

- `init` 把底图登记为 v0；`commit` 只在自校验通过后追加。
- `verify` 逐文件重算 sha256、检查父链，输出 `problems`；非空即停止交付。
- 回到旧版本再改 = 以旧 id 为 base 提交新条目，天然分支，历史不被覆盖。
- 渲染出的图若在库外被手改，`verify` 立即发现（内容哈希不匹配）。

## 3. 逐轮报告（work/reports/round_N.json）

```json
{"round": 2, "op": "material", "base_version": "r1", "new_version": "r2",
 "protection": {"outside_changed": 0, "inside_changed": 2400,
                "coverage_pixels": 2400},
 "region_bbox": [330, 240, 449, 259], "label": "…"}
```

`outside_changed` 是对**写盘后重新读回的文件**逐字节比较的结果，必须为 0；
`inside_changed` 为 0 通常意味着区域或颜色参数没匹配上对象。

## 4. result.json 与 change_log.md

`build_delivery.py` 保证：
- `case_id`、`status`、`rounds`（版本链摘要）、`artifacts`、`uncertainty`
  始终存在；
- output_contract 的每个字段逐键写入；未提供的字段写 null 并列入
  `missing_fields`，状态封顶 partial；
- `change_log.md` 含版本链表（version/parent/op/content id/note）与限制说明。

## 5. 交付目录建议

```
/app/output/
  edited_image.png        # head 版本最终稿（或按契约命名的各轮稿）
  base_image.png          # 底图副本，便于评审对照
  round_1.png …           # 每轮底图/结果对照图
  round_1.json …          # 每轮读回证明与指标
  change_log.md
  result.json
```
