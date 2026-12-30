# 可运行示例

## 原创 synthetic 最小示例

`minimal_synthetic.py` 生成一个 256×256、12-bit、双通道的普通 TIFF。两个通道以相反页序写入，并使用大小写混合的同名 JSON 元数据；像素均为脚本原创合成信号，不是真实显微数据。

在 Skill 根目录运行：

```bash
python -X utf8 examples/minimal_synthetic.py /tmp/s03-minimal-synthetic
```

脚本会依次调用根入口 `make_figure.py` 和独立审计，产物位于 `/tmp/s03-minimal-synthetic/output/`。该示例用于验证安装和通道页序，不代表官方隐藏评分。

## 真实公开来源示例

官方公开数据来自文渊数据集 `paper2arm-task-challenge-b4718418-308032e1` 版本 `2`，目录 `resources/cases/public/输入/示例/`。其中 Control 为 OME-TIFF，siRNA 为普通 TIFF+同名 JSON；这是题目提供的真实公开样例，不是本 Skill 生成的数据。

```bash
python -X utf8 make_figure.py PUBLIC_INPUT_DIR PUBLIC_OUTPUT_DIR
python -X utf8 scripts/audit_figure.py PUBLIC_INPUT_DIR PUBLIC_OUTPUT_DIR
```

将 `PUBLIC_INPUT_DIR` 替换为上述公开示例目录。公开案例的端到端回归也通过 `scripts/self_check.py WORK_DIR --public PUBLIC_INPUT_DIR` 执行。
