## 好任务

任务聚焦讨论正文中的句法/语篇防御，而不是建立证据账本。扫描只提出候选，Agent 必须逐项回查材料并作 retain/rewrite/delete；真实科学限定与准确原稿允许完整保留。该边界直接对应“全称后否认、hedge 叠用、无据推测、重复退让”与“数据、比较、阴性结果、非随机限制、后续建议、锁定文本”的冲突处置。

## 好作品

已提供中文 SKILL 指令、仅标准库的 scan/finalize 程序、实际加载的外部规则、人工判断指南、运行格式说明及明确标注 synthetic 的英文最小例。scan 保留段落、句子和全局 offsets；finalize 验证逐候选覆盖、before/after、source+quote、锁定文本、数值、受保护科学句和完整正文，并生成完整修订正文、证据、逐候选报告与句级 diff。对完整阅读中发现但规则未命中的片段，`additional_changes` 提供唯一定位、候选排斥和同等证据校验的补充通道，避免把正则召回率误当作编辑范围上限。示例脚本显式接收 WORK/OUTPUT，不写回 bundle，也不含机器绝对路径。

## 好效果

已实际完成以下验证：

- Python AST、三份 JSON 语法以及主命令、scan、finalize 的 `--help` 均成功。
- `run_synthetic.sh` 在指定 `_inbox/44dab433-defensive-syntax-audit/` 下真实运行：识别 2 个候选（universal-then-denial 与 hedge stacking），finalize exit 0、`status=success`，两条证据 quote 均回查成功；目检确认非随机设计、阴性结果、`12% vs 15%; P = 0.42` 和未来建议原样保留。
- 全部候选 retain 且填写 `no_change_reason` 的无改动路径 exit 0，`cmp` 确认输出与原稿逐字节一致。
- 漏掉 C0002 decision 的失败例 exit 2，仍输出完整原稿、`status=partial` 和指向 C0002 的非空 uncertainties。
- 将 `always` 设为锁定文本后尝试改写 C0001 的失败例 exit 2，检出修改区间触及锁定文本及锁定文本缺失，安全正文回退为完整原稿。
- 更新规则后重跑英文合成例仍识别 2 个候选并成功交付；另运行中文合成边界探针，否认在前的“不意味着……所有”被定位为 1 个送审候选，而非随机设计、“差异无统计学意义”和后续研究建议均只标为保护内容，未被列为删除候选。
- 增加补充改动通道后，原英文合成例回归通过；另一个合成探针在 2 个候选之外删除规则未命中的空泛谨慎句，finalize exit 0，`evidence` 含 `additional_change_id=A0001`，报告展示对应 before/after 和句级 diff，保护内容保持不变。故意把补充区间改为与 C0002 重叠后，finalize exit 2，明确拒绝绕过候选审计并输出 partial。

未把上述合成测试表述为官方 Harness 或真实科研案例测试。首次正式提交（attempt 172656）平台总分为 78.42；该分数只作为版本记录，不被表述为本地合成测试效果或改进版预期分数。
