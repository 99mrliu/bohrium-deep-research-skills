# 好任务

科研资料修复的真正风险不是“少建一个索引”，而是恢复文件时覆盖新材料、把同标题文件误当重复、把不同版本批注串在一起，或失败后无法回到原状态。本作品聚焦“来源—版本—变更”的可审计链路：真实输入始终只读，所有修复在 work mirror 显式执行，版本关系必须落到管理说明的原文行号，变更前后都有 SHA-256/diff，冲突和无证据问题保持可见。这直接服务于批注跨版本归并前所需的可靠文件基础，而不冒充论文语义理解。

# 好作品

Bundle 提供 `SKILL.md`、一个 Python 3 stdlib 主脚本、四份稳定规范和明确标注“合成示例／非官方案例”的可运行输入。流程为 inventory → 提前写 honest partial result → plan → apply → verify → deliver → dynamic result/contract。

- 输入发现记录文件、目录、权限、可读性和 SHA-256；只有相同内容 hash 才构成重复。
- 管理说明由 Agent 保守转为 JSON plan；脚本回读版本/alias 证据的行号和逐字 quote，未知操作不执行。
- copy/restore/move/alias/write_text/json_patch/rebuild_index/version_link 均有路径逃逸与覆盖防护；apply 只作用于 work mirror。
- 输出含前后 hash、文本 unified diff、change_records JSONL、冲突 issues、精确覆盖备份及 rollback manifest。
- verify 独立确认源文件集/hash/mode/readability 不变；通过后才复制到 output/repaired_library。
- result 从当前 case.json 动态保留 case_id 和 output_contract 全字段；未知字段为空并列名，无证据问题不生成答案。

使用入口、完整命令、plan schema、result contract 和异常恢复分别见 SKILL.md 与 references/。无需第三方依赖、网络、账号或 API Key。

# 好效果

仅报告本地**合成示例**的实际运行，不声称官方案例成绩或基础 Agent 对比增益：

- 首轮完整执行成功盘点 8 个输入文件（含 case/task 控制文件），识别 1 组 SHA-256 重复。
- 4 个受支持操作进入 validated plan；恢复、alias 和索引共产生 3 个实际文件变更，1 条明确 `supersedes` 关系带来源行号与源 hash。
- 不支持的 `merge_by_title` 被拒绝并保留 issue；无证据科学问题保持 `answer: null`，所以最终诚实状态为 `partial`。
- verification 为 pass，源 hash、权限、可读性和文件集不变；动态 contract 检查 pass，case_id 与 10 个声明字段齐全；全部 JSON/JSONL 可解析。
- 相同目录第二次运行时 apply 为 0 changed 的幂等重放；首轮审计报告及最终输出保持字节一致。
- 4 个 stdlib 边界测试通过：路径逃逸拒绝、hash 前置冲突、JSON patch 幂等重放、覆盖后 rollback 精确恢复原字节且源不变。

上述数字只对应 examples/ 的合成数据及本地运行证据，不是固定官方案例、白皮书或评分预测。
