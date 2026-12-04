# 好任务

本 Skill 面向“已有科研 SVG 系列图的指定素材复用与风格统一”，尤其适合设备、容器、流程节点等对象已有明确素材映射，且文字、方向、节点和连线不得改变的情形。典型输入是 `case.json`、`task.md`、两张或更多 SVG、样式配置，以及可选的素材映射和参考图；预期产出是可编辑 SVG、按需生成的 PNG、可复用素材—阶段映射与样式配置、放置/变更台账、审计报告和动态字段完整的 `result.json`。

它解决的上游问题不是“怎样换一套颜色”，而是“怎样证明换风格时没有换错对象、改掉科学内容或漏掉指定素材”。每个原始文件、文字、节点、边和素材都在生成前冻结，生成后再以实际 SVG 字节和位置台账核对。这使新增或替换图稿可以继续沿用同一映射，而不必重新猜测对象身份。

不处理：从论文中提取科学结论、补造实验数据、根据外观猜测含糊拓扑、把栅格图包装成伪矢量、无依据替换素材，或在模型/渲染/视觉检查未发生时声称已经完成。拓扑有歧义而输入又没有提供足够信息时，应报告限制，而不是编造。

# 好作品

入口 `SKILL.md` 规定真实案例必须执行参考图驱动的图像编辑、独立可编辑 SVG 重建、PNG 检查和非零失败审计。`references/contract-and-ledger.md` 定义代理注释、模型指令包、台账和视觉复核格式。

脚本分工如下：

- `freeze.py`：在编辑前记录源文件 SHA-256、viewBox、尺寸、原始有序文字、ID/元素计数和动态输出字段；拓扑与方向只接受显式代理注释，不冒充解析器发现的视觉事实。
- `packets.py`：逐图生成包含当前源图、全部指定素材、可用风格参考、精确文字/拓扑/数量/哈希和编辑提示的指令包。它本身不调用模型。
- `result.py`：从真实 `output_contract` 初始化并更新结果，支持字典、字符串列表、`field`/`name`/`key` 描述列表、常见嵌套和 JSON-Schema-like 形式；`case_id` 始终逐值复制。
- `render.py`：使用现有 cairoSVG、rsvg-convert、Inkscape 或 macOS `sips`，不安装依赖。
- `audit.py`：分别报告机器检查和视觉检查；核对精确有序文字、节点/边 ID 与数量、有向端点、方向及轴向坐标、指定素材数量、嵌入字节 SHA-256、SVG—台账一致性、动态结果字段及路径。
- `demo.py`：仅对明确标记的合成 fixture 做确定性矢量构建，支持缺失素材和受保护文字变更两类故障注入；真实案例不能使用此模式。
- `self_test.py`、`validate_bundle.py`：检查动态合同解析和提交包文件约束。

真实运行时，先编写 `/app/work/agent_annotations.json`，再执行：

```bash
python3 /skills/weekly-skill/scripts/freeze.py --case /input/case.json --task /input/task.md --annotations /app/work/agent_annotations.json --output /app/work/frozen_contract.json
python3 /skills/weekly-skill/scripts/packets.py --contract /app/work/frozen_contract.json --output-dir /app/work/instruction_packets
```

随后按每个 packet 调用图像编辑工具，保存真实 proposal，重建 SVG，并填写 `placement_ledger.json`。用 `result.py template` 建立 `/app/output/result.json`，渲染并逐张查看 PNG，记录视觉复核，最后执行 `audit.py`。任何文字、拓扑、数量或素材哈希错误都进入修复循环；只有严格审计通过才能把状态设为 `complete`。

本地可重复命令：

```bash
bash skill/scripts/run_example.sh /absolute/path/to/outputs/final
PYTHONDONTWRITEBYTECODE=1 python3 skill/scripts/self_test.py
python3 skill/scripts/validate_bundle.py --root skill
```

本地 runner 的初次审计明确为 `partial`，因为尚未视觉检查；查看 PNG 后提供 `visual_review.json` 并不带 `--allow-visual-pending` 重跑，才可通过。

# 好效果

只验证了本包新建的 `SYNTHETIC-ASSET-GUARD-001`，没有使用或虚构私有案例，也没有模型调用或基准分数。该例有两张原始源图、三个不同 SVG 素材、风格与映射配置；alpha 为 3 节点/2 边，beta 为 4 节点/3 边，合计 7 个指定素材实例。

实际执行 `run_example.sh` 后生成了两张可编辑统一 SVG 和两张 PNG。环境里的 cairoSVG 因缺少原生 cairo 库首次渲染失败，随后加入并实际使用已有 macOS `sips` 后端成功渲染。代理用 `read_image` 查看了实际的 1600×562 alpha 和 1600×441 beta 预览：标签完整清晰，试管/培养箱/读板机数量与左右顺序符合注释，无裁切，两图面板、字体、配色和连线样式一致。将这一真实检查写入 `visual_review.json` 后，严格审计结果为 `overall_status=passed`、`machine_status=passed`、`visual_inspection.status=passed`，49 项检查、0 失败；结果文件含逐值 `case_id` 和全部 7 个动态合同字段。证据保存在项目 `outputs/final/audit_report.json`，不在 Skill 包中。

还实际运行了两个故障用例，均按预期以退出码 1 拒绝：

1. `demo.py --defect missing_asset` 删除 alpha 的读板机实例；审计报告 `required_asset_exact_counts` 失败，期望与实际数量被完整记录。
2. `demo.py --defect protected_text` 把 `Sample` 改为 `Specimen`；审计同时报告 `protected_text_exact_ordered` 和 `required_text_present` 失败。

故障报告保存在允许的 `_inbox/c6011c12-asset-contract-guard/failure-missing_asset/` 和 `failure-protected_text/`。动态合同回归测试覆盖 6 种形式及合同同时声明 `case_id` 的情形。最终文件数量、UTF-8、大小、符号链接、禁用二进制和 frontmatter 检查由 `validate_bundle.py` 实际执行。

限制：本地效果是确定性、无模型的软件验证 fixture，不证明生图模型能保持科学语义；没有运行官方 DeepSeek Harness，也没有测试未公开的实际 case 文件。机器审计不能证明视觉身份或科学等价，因此仍强制人工/代理查看 PNG。轴向以外的方向主要依赖视觉复核；文字顺序检查对合法重排也采取保守失败。渲染依赖运行环境已有后端，无后端时只保留 SVG 并明确报告 PNG 未完成。
