# 合成示例：真实构建与收敛

本目录全部内容均为**合成示例**，不是正式案例、真实论文、真实参考文献或平台评分结果。`refs.bib` 中条目明确为不存在的测试记录，只用于验证引用流程。

## 运行

```bash
cd examples
python3 ../scripts/tex_build.py \
  --project input --main main.tex --case input/case.json \
  --work work --output output --engine auto
```

若本机 Tectonic 已安装但未加入 `PATH`，追加：

```bash
--tectonic-bin /absolute/path/to/tectonic
```

脚本真实执行两轮构建，检查辅助文件哈希收敛，并生成 `main.tex`、`project/`、`build.log`、`build_stdout.txt`、`build_stderr.txt`、`environment.json`、`build_report.md/json` 和 `result.json`。成功运行时还会生成 `main.pdf`。

## 目检与文本包限制

本地运行后用 PDF 阅读器或 `pdftoppm` 检查：公式显示 $y=2x+1$；表格数值为 `(1,3)`、`(2,5)`；交叉引用为编号而非 `??`；参考文献明确标为合成记录。PDF 是运行时产物，因平台规定 Skill 资源只收 UTF-8 文本，随包示例在检查后不保存 PDF；这不表示示例未编译。

`output/preview_inspection.md` 记录实际本地检查环境和观察，不是自动评分。重新运行会再次生成 PDF，使用者可自行复核。

## 负例自测

在临时副本的 `main.tex` 中加入 `\UndefinedSyntheticMacro`，重跑应返回 `3`，报告含 `undefined-control-sequence`、日志行与修复建议，且 `result.json` 为 `partial`。删除 `\label{eq:synthetic}` 可测试未解析引用路径。不要修改随包原始示例执行负例。
