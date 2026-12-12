# 完全自足合成示例

`input/` 有两篇虚构短文本（含真实 form-feed 页分隔）、合成 case 和任务；`prefilled/` 是示例证据、claims、冲突、筛选、空白、前瞻协议及答案。它们只验证软件链，不是正式案例、真实论文或科研结论，不需要网络。

在提交根目录运行：

```bash
python3 skill/examples/run_synthetic.py --output-dir outputs/final/synthetic-example
```

脚本用临时目录复制输入，真实调用 `scripts/bootstrap.py`，复制预填 work 文件，再真实调用 `scripts/audit.py`。它检查 success、原 case_id/contract、4 条引文、1 项冲突、2 类空白和四项输出。临时输入与 work 在结束后清理，指定输出目录保留 `result.json`、`audit.json`、`synthesis.md`、`evidence_matrix.csv`。

负向自测可复制示例到独立临时目录，把任一 quote 改成一个原文不存在的字，再运行相同两条脚本；预期 audit 退出码为 2，同时保留 status=partial 和具体 quote 错误。不要把负向试验产物放入交付目录。
