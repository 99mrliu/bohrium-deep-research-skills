# 发布运行手册

## 独立调用

在 bundle 根目录：

```bash
python3 scripts/release_compiler.py --input inputs/c02-input.json --plan inputs/c02-release-plan.json --output-dir outputs/c02
```

平台调用将三个位置替换为 `/input/input.json`、`/app/work/release-plan.json`、`/app/output`。`--logical-output` 默认 `/app/output`，因此本地 result 中路径仍可直接对应平台契约。

## 事务过程

1. 全部 JSON 在内存中校验，失败不会先写半张术语表。
2. 成功时在输出父目录创建 `.release-staging-*`，写入 input、修订 plan、六类业务数据、report、result 和 manifest。
3. 核对暂存文件集合，再将已有输出改名为 `.release-backup-*`，把 staging 原子改名到输出位置。
4. 换入异常会恢复备份；成功后删除备份。业务门禁失败且已有 manifest 时，直接保留旧发布。

这是单目录、同文件系统事务，不是跨目录或多机分布式事务。

## 已执行回归

```bash
python3 scripts/run_cases.py
```

套件实际执行 C01/C02/C03，并检查：C01 pending 与合并、C02 七条术语和 DOI 去重、六条真实引文逐字复核、C03 八条术语与 3/3 覆盖、字段 diff、动态 output_contract、manifest 哈希、确定性重跑、原始 Agent 计划失败、失败目录无术语产物、失败重入不覆盖旧版、注入换入故障后回滚、无事务残留。

预期输出：`{"overall": "PASS", "total": 16, "passed": 16, "failed": 0}`。详细命令、退出码与证据见 `outputs/final/run-log.jsonl` 和 `outputs/final/summary.md`。

## 有意义失败案例

```bash
python3 scripts/release_compiler.py --input inputs/c03-input.json --plan inputs/c03-agent-output.json --output-dir outputs/failure
```

预期退出码 2。原始 Agent 输出把新增术语 ID 写成 `NHST`，并漏掉 CR-003 覆盖；report 同时显示两项错误，result 为 blocked，目录只有 report/result。修订版 `inputs/c03-release-plan.json` 改为 `STAT-0008`，补齐 CR-003，最终通过。

## 交付约束检查

```bash
python3 scripts/validate_bundle.py
```

检查纯文本 UTF-8、文件数不超过 50、单文件不超过 500KB、总量不超过 2MB、无符号链接/缓存/禁用目录、根文档和 frontmatter、Python 导入、最终 evidence 可重算、测试 summary 为真实 16/16。
