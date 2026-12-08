# 最小运行示例（合成示例，非平台真实案例）

以下输入与输出全部由 `scripts/make_synthetic_case.py` 生成，是**合成演示**：
候选图由脚本模拟生图模型的两种典型失败（保护区污染、底图用错），用于端到端
验证审计闭环，不代表平台隐藏测试案例，也不代表任何真实生图模型的指标。

## 运行

```bash
bash examples/run_example.sh /tmp/demo_run
```

脚本按 SKILL.md 工作流依次执行 0–5 步；真实案例中唯一的差别是把
`--emit-candidates` 换成对平台生图模型的调用，其余命令逐字相同。

## 合成案例内容

- 底图 480×360：红色圆 A、绿色圆 B、蓝色圆 C、黄色矩形 TANK、三条箭头。
- 第 1 轮（底图 v0）：把 A 红改紫。模拟候选：改了 A，同时把 B 调暗、全图加噪。
- 第 2 轮（底图 v1）：把 TANK 黄改橙。模拟候选：**从 v0 生成**（丢失第 1 轮
  紫色 A）。

## 预期审计结果（实测值，本机运行，v1.1）

| 轮 | raw protection | raw effect | raw inheritance | 处置 | 登记 |
|---:|---|---|---|---|---|
| 1 | FAIL（区外 48179 px 变动：噪声+B 变暗） | PASS（区内 12451 px） | PASS（无前轮） | 羽化回贴修复（feather=3） | v1 |
| 2 | FAIL（区内紫色 A 被还原） | PASS（区内 9114 px） | FAIL（round1 区域漂移 12451 px） | 以 v1 为底羽化回贴修复 | v2 |

其他实测检查：从 case.json 文本重新形式化的掩码与参考掩码逐字节一致；
`--overlay` 叠加图目检区域正确；两轮修复稿 `outside.changed=0`（max_delta=0，
即区外逐位等于底图）；底图版本由账本 `--base-version` 解析，另做负例测试——
把 v1 版本号与不匹配的底图文件组合，脚本以 exit 2 拒绝执行。
diff 热图：红=保护区改动（候选的违规处），绿=目标区改动。

## 产物清单（RUN 目录）

```
input/           case.json + base_figure.png（合成）
work/            ledger.json、mask_r*.png、cand_r*.png、audit_r*.json、
                 diff_r*.png、edited_r*.png、comparison_r*.png
output/          edited_image.png、comparison_r1/2.png、overlay_r1/2.png、
                 audit_r1/2.json、change_log.md、
                 result.json（status=complete，缺键为 null）
```

## 与真实案例的差异

- 候选图来源：合成=脚本模拟；真实=平台生图模型（每轮 ≤2 次调用）。
- 区域说明：合成=已知坐标；真实=从案例文本形式化，需按 case-contract.md 核对
  `target_fraction`。
- 容差：合成底图为无损 PNG，`t=2`；真实底图若来自 JPG，先转换并把 `t` 提到
  8–16 并记录。
