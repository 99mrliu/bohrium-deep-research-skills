# 合成最小示例

此例仅演示接口与质量门禁。论文、数字、模板和结论均为**合成示例**，不是正式测试案例，也不代表真实科研发现。

```bash
bash examples/minimal/run_example.sh /tmp/evidence-slide-demo
```

脚本在指定目录（推荐空目录）创建 `input/`、`work/`、`output/`，生成合成 PDF/PPTX 模板，然后执行：

1. `prepare`：索引原句并写出 partial；
2. `fill_plan.py`：模拟 Agent 按证据 ID 填计划；
3. `finish`：门禁、构建 PPTX、PDF/PNG 与证据映射；
4. 故障测试：把 `12.5%` 改成 `50%`，确认门禁非零退出并报告 `ungrounded_number`。

结果页把图注证据同时加入页级 `evidence_ids`；`evidence_map.json.storyboard` 由现有计划字段派生，不需要额外填写。

回归套件可从 Skill 根目录运行：

```bash
python3 -m unittest discover -s tests -v
```

若本机无 LibreOffice，PDF/PNG 是从页面计划直接绘制的检查图；`result.json` 会诚实保持 `partial`，且 `render_record.json` 标明未验证 Office 导出。若存在 `soffice`，则使用真实 PPTX 导出。
