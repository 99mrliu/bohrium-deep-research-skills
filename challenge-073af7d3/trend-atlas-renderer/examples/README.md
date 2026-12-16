# 合成示例

这里的所有记录、计数、代表作、空白、连接和结论均为 **SYNTHETIC 虚构内容**，不引用、影射或替代真实文献。

## 一键运行

从任意 cwd：

```bash
bash /path/to/skill/examples/run_example.sh
```

在 Skill 根目录也可：

```bash
bash examples/run_example.sh
```

只需 Bash、Python 3 标准库和常规 `diff`。脚本会：

1. 用 `synthetic_case/{case.json,atlas.json}` 重新生成 `example_output/` 的七个文本产物；
2. 在临时目录重复渲染并逐文件比较，验证与 cwd、输出目录无关的确定性；
3. 检查 output_contract 键集合、SHA256、CSV 证据行、HTML 可访问表格、内联 SVG 和零外部依赖；
4. 注入带 HTML/SVG 特殊字符的虚构标题，确认原始 `<script>` 等标签不会进入产物；
5. 分别试运行 `stacked` 和 `line` 模式；
6. 临时删除一个合同映射，确认原键保留、结果降为 `partial` 且留下警告；
7. 运行 `synthetic_bad_case/`，要求退出码为 2，并确认同时报告 `COUNT_NOT_CONSERVED` 和 `BROKEN_RECORD_REF`，结果为 `blocked`；
8. 模拟输入文件不存在，要求退出码为 2，且仍生成 `render_errors.json` 与 `status=blocked` 的 `result.json`。

脚本任一步不符合预期都会非零退出。临时文件在退出时清理；bundle 不保存 PNG 或其他二进制。

## 手工运行

在 Skill 根目录：

```bash
python3 scripts/render_atlas.py \
  --case examples/synthetic_case/case.json \
  --atlas examples/synthetic_case/atlas.json \
  --output examples/example_output
```

坏例应当失败：

```bash
python3 scripts/render_atlas.py \
  --case examples/synthetic_bad_case/case.json \
  --atlas examples/synthetic_bad_case/atlas.json \
  --output /tmp/trend-atlas-bad-output
printf '%s\n' "$?"  # 预期 2
```

## 好例覆盖

- 研究问题、材料范围、年份口径、未外部检索声明及纳排规则；
- 两个虚构主题、三个虚构阶段、2019–2024 年 12 个年度—主题单元；
- 九条虚构证据、六张分阶段代表作卡片、两个有界空白；
- 五条仅来自输入的 transitions，其中包含未决跨主题连接；
- grouped bars 与图下精确数表，逐年及总计守恒；
- 事实/推断/未决标识、逐项及全局不确定性；
- 自包含 HTML、两个 SVG、CSV、manifest、review 和动态合同 result。

## 目检

bundle 内只保存文本产物。正式运行时用平台浏览器或渲染工具从 HTML/SVG 生成 PNG 到 `/app/output`，检查字体、裁切、箭头、图数和链接。不要向本目录提交预览 PNG。
