# 合成示例：双用途交付与用途澄清

本示例完全为自备合成材料，不是固定案例 C01–C03，不是真实论文，也不代表正式评测分数。

## 运行

从 Skill 根目录执行：

```bash
bash examples/synthetic/run.sh
```

只需要 Python 3 与 Bash，不联网、不安装依赖。脚本真实执行两个独立回合：

- `T01`：当前请求同时要求 A 忠实核对稿和 B 投稿清稿。两个 charter 项使用同一原稿哈希，但动作分别设置；B 不是从 A 派生。
- `T02`：历史只确定对象 P02，无法唯一确定本次一段文本的用途。输出仅为澄清问题，`status` 为 `partial`，不生成猜测稿。

产物写入 `examples/synthetic/generated/T01/` 与 `T02/`，各含工作 packet、实际 charter、`charter_audit.json` 和 `result.json`。`dual-charter.json` 中的 `FILL_FROM_PACKET` 由运行脚本用当次真实 SHA-256 替换，避免预写哈希造成假证据。

## 验收观察

T01 应有两个独立输出且 `status=complete`；T02 应只有一个澄清问题且 `status=partial`。脚本通过仅表示动作、来源和范围的结构约束通过，不宣称机器证明了译文语义等值。
