# Synthetic 示例

全部记录、工具和结论均为 **synthetic**，仅测试控制器，不是正式案例、真实论文或平台效果。无需网络，Python 3 标准库即可。

从 Skill 目录运行：

```bash
python3 examples/run_synthetic.py
```

流程：init 尽早写 partial → Agent 定制示例 plan 通过 validate → 两个成功事件 → 一次 synthetic 429 → 指数退避后重试成功 → 规范化缓存复用 → 约束查询无新增 → 删除 checkpoint 后由 JSONL 重放 → finalize success。另构造 SQ 成环和动作缺依赖，要求 validate 以 2 退出，并验证早期 partial 仍存在；临时目录自动清理。

输出固定写到提交目录 `outputs/final/synthetic-example/`，包括最终 result、报告、真实本次指标、事件账本、artifact/hash 和负例校验。可用 `--negative-root` 指定负例临时父目录。示例中的 `RUNTIME` 仅由 runner 在当次执行时替换为真实 UTC 时间或 artifact SHA-256；手写事件不直接冒充已发生调用。
