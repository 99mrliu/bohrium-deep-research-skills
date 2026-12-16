# 合成示例运行命令

所有输入、号码、文献和输出均为**合成示例**，不对应真实专利或论文，也不是平台正式案例。只依赖 Python 3 标准库。在技能目录执行：

```bash
python3 -B scripts/audit_case.py init \
  --case examples/synthetic/case.json --input-root examples/synthetic \
  --work examples/synthetic/work --output examples/synthetic/output
python3 -B scripts/audit_case.py finalize \
  --case examples/synthetic/case.json --input-root examples/synthetic \
  --work examples/synthetic/work --output examples/synthetic/output
python3 -B scripts/patent_number.py --self-test
```

预期第二条命令返回 0 并输出 `status=ok`。`work/audit_record.json` 是实际填写的合成工作记录，`output/result.json` 是脚本实际生成的示意输出。核验重点：三条候选均有筛选理由；引文字符区间可回到 `materials/corpus.txt`；P1/P2 仅构成观察链接；法律状态为 `unknown`；权利要求只描述公开版本文本。

号码自检也使用合成字符串，只验证格式与保守角色判断，不验证任何真实注册记录。
