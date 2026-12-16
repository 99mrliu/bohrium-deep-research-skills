# 异常、恢复与回滚

## 默认行为

- input 只读；inventory 前后及 verify 独立比较文件集、SHA-256、mode、readable。
- apply 必须显式调用，并要求 `plan` 生成的 `plan_sha256`。input、work 必须互不包含；报告输出不得写入 input。
- mirror 已存在时不重置、不覆盖用户改动。源 hash 变化、目标冲突、补丁 expected 不符均保留现场并报告。
- 文本变更保留 unified diff；所有变更保留 before/after SHA-256。非 UTF-8 内容仅做 hash diff，不尝试转码。
- 支持的操作逐项执行；不支持项在 plan 阶段剔除，运行冲突标为 conflict。其它无冲突操作可以继续，因此结果可能是 partial，恢复清单仍可用。

## 恢复清单

`recovery_manifest.json` 的 entries 已按逆向执行顺序排列：

- 新建文件：rollback 不直接删除，而是移入 `WORK/rollback_quarantine/`。
- move：确认当前 hash 后移回原路径；原路径已存在则冲突。
- 覆盖：apply 先把原字节写到 `WORK/recovery_backups/<before-hash>/<op-id>`；rollback 校验当前/备份 hash，隔离当前文件，再恢复精确原字节。
- 全部 quarantine、backup 都限于 work；不会恢复或写入 input。

显式执行：

```sh
python3 scripts/audit_library.py rollback \
  --work /app/work \
  --manifest /app/output/recovery_manifest.json \
  --output /app/output/rollback_report.json
```

rollback 本身有覆盖保护，不保证能撤销 Agent 在 apply 之后做出的其它手工改动；hash 不符会冲突而非覆盖。最干净的恢复方式是在**确认 work 为一次性目录后**由运行者另建空 work，从不变 input 重跑 inventory → plan → apply → verify → deliver。工具不会自动清空目录。

## 常见异常

| 异常 | 处置 |
|---|---|
| 无权限/读取失败 | 记录 path/mode/readable/error；跳过不可读内容，交付 partial。 |
| symlink/特殊文件 | 不跟随、不镜像；记录 issue。 |
| 路径逃逸 | plan 拒绝该操作；边界测试确认不在根外创建文件。 |
| 重复文件 | 仅 hash 分组；不自动删除或合并批注。 |
| 版本冲突 | 保留双方原文行号/hash；不猜测优先版本。 |
| 目标覆盖冲突 | 不覆盖；重新核对 expected hash 或另选 target。 |
| 无证据问题/未知 contract 字段 | answer=null / 空值 + unpopulated 列表；不补造。 |
| verify 失败 | 不 deliver；保留报告、现场和恢复清单。 |
| 重复运行 | 内容相同为 no-op；同 plan 的完全 no-op 重放保留首轮报告与变更证据。 |
