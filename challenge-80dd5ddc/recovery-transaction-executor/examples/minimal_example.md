# 最小合成示例

> 仅演示接口和事务行为；不是组织方正式案例、白板或预备答案。

## 运行

```bash
bash /skills/weekly-skill/examples/run_example.sh /app/work/recovery-transaction-demo-NEW
```

参数必须是**尚不存在的显式 demo root**。脚本不选择默认目录、不联网；若目录已存在会拒绝，以免覆盖旧证据。本地开发时也可把 `SKILL_DIR` 换成本 bundle 路径后直接运行 `examples/run_example.sh`。

## 合成场景

`make_fixture.py` 创建：

- `/input/archive/quantum_review_alias.txt` 与 `/input/current/quantum_review_alias.txt`，二者字节相同；
- 一个待恢复 library，含 stale `index.json`、待迁移管理说明和待删临时文件；
- 计划：mkdir papers → copy 归档相同别名 → write_text 重建索引 → move 管理说明 → delete 临时文件；
- 一个小型 cited answer，定位到恢复文件 SHA-256 和第 2 段，并明确 synthetic uncertainty；
- 一个位于 output/mismatch 的独立重要文件及故意错误 expected hash 的计划。

## 实际执行顺序与断言

1. bootstrap 立即写 partial result，含 case_id 和全部合同字段。
2. 计算 library 树哈希，运行 preflight，再算树哈希并断言相同。
3. apply + verify；检查每个 postcondition。
4. 原命令幂等 reapply；`check_example.py` 断言只有 noop/already_applied，且原始活动备份记录仍保留。
5. rollback；断言索引旧内容、删除文件和 move 源恢复，新建文件/目录消失，回滚 verification passed，整树哈希等于初始值。
6. 再 apply + verify + finalize；断言合同字段非 null、真实 apply/rollback 历史存在、引用和 uncertainty 保留、最终 complete。
7. mismatch preflight 和 apply 都必须退出 3；断言重要文件哈希不变，已修复 library 树也未受影响。

成功末尾输出：

```text
PASS assert-reapply
PASS assert-rollback
PASS assert-final
PASS assert-mismatch
PASS complete lifecycle; synthetic artifacts: DEMO_ROOT
```

## 可检查产物

demo root 下的 `work/` 保存各命令 stdout；`output/transaction-journal.json` 保存完整 attempts 和最新验证；`output/backups/` 保存按 apply attempt 分隔的 before 文件；`output/result.json` 是最终合成结果；`output/mismatch-journal.json` 证明受控失败。示例夹具和断言均只用标准库。
