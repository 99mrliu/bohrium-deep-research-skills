# 最小运行示例（合成示例，非平台真实案例）

以下全部为**合成演示**：装置示意图与阀门素材由 `scripts/synth_case.py` 生成，
4 轮修改全部走确定性渲染（不调用任何生图模型），用于验证渲染器、自校验与版本
链的真实行为，不代表平台隐藏测试案例。

## 运行

```bash
bash examples/run_example.sh /tmp/demo_run
```

## 合成案例内容（520×400 实验装置示意图）

| 轮 | 算子 | 修改 | 实测（本机） |
|---:|---|---|---|
| 1 | recolor | 釜体钢蓝 → 青绿（from_rgb 限定釜体色，保留明暗） | inside 22461 px，outside 0 |
| 2 | material | 出口管平涂 → 金属拉丝（metal, strength 0.7） | inside 2400 px，outside 0 |
| 3 | asset | 入口标记替换为阀门素材（透明 PNG 合成） | inside 1547 px，outside 0 |
| 4 | shape | 叶轮重绘强调样式（深灰填充 + 描边） | inside 1508 px，outside 0 |

每轮 `outside_changed=0` 来自对写盘文件逐字节读回比较；`version_store.py
verify` 对 5 个版本文件重算 sha256 并检查父链，`problems: []`。

## 产物清单（RUN 目录）

```
input/            合成底图、素材、case.json、plan.json
work/store/       versions/<sha256>.png × 5 + chain.json
work/rounds/      round_1..4.png + params_r*.json
work/reports/     round_1..4.json（读回证明）
work/comparisons/ round_1..4.png（底图/结果对照）
output/           edited_image.png、base_image.png、对照图、报告、
                  change_log.md、result.json（status=complete）
```

## 与真实案例的差异

- 真实案例的逐轮要求与区域需从 case.json/task.md 形式化；合成案例区域已知。
- 需要语义级新内容（如"把此装置换成另一台真实设备"）时走 fill 算子调用平台
  生图模型；合成示例不含此路径，fill 的保护语义与 asset 相同（同一合成函数）。
- 底图为 JPG/WebP/隔行 PNG 时需先转码并记录；合成底图即为标准 PNG。
