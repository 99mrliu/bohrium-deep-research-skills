## 好任务

任务聚焦讨论正文中的句法/语篇防御，而不是建立证据账本。扫描只提出候选，Agent 必须逐项回查材料并作 retain/rewrite/delete；真实科学限定与准确原稿允许完整保留。该边界直接对应“全称后否认、hedge 叠用、无据推测、重复退让”与“数据、比较、阴性结果、非随机限制、后续建议、锁定文本”的冲突处置。

## 好作品

已提供中文 SKILL 指令、仅标准库的 scan/finalize 程序、实际加载的外部规则、人工判断指南、运行格式说明及两个明确标注 synthetic 的英文/中文例。scan 保留段落、句子和全局 offsets；finalize 验证逐候选覆盖、before/after、source+quote、锁定文本、数值、受保护科学句和完整正文。`additional_changes` 处理完整阅读发现但规则未命中的冗余防御：唯一命中可直接定位，重复文本用 1-based occurrence 逐项处置；候选排斥、非 draft 证据、越界检查和原稿 offsets 防止绕过审计。科学保护覆盖非随机、阴性、比较方向、因果边界、研究范围及后续建议。诊断报告同时给出逐候选依据、补充改动、覆盖全文的逐段映射与句级 diff，未修改段落附 sha256。两个示例脚本均显式接收 WORK/OUTPUT，不写回 bundle，也不含机器绝对路径。

## 好效果

已实际完成以下验证：

- Python AST、包内全部 JSON 语法、两个 shell 示例的语法以及主命令、scan、finalize 的 `--help` 均成功。
- `run_synthetic.sh` 在指定 `_inbox/44dab433-defensive-syntax-audit/` 下真实运行：识别 2 个候选（universal-then-denial 与 hedge stacking），finalize exit 0、`status=success`，两条证据 quote 均回查成功；目检确认非随机设计、阴性结果、`12% vs 15%; P = 0.42` 和未来建议原样保留。
- 全部候选 retain 且填写 `no_change_reason` 的无改动路径 exit 0，`cmp` 确认输出与原稿逐字节一致。
- 漏掉 C0002 decision 的失败例 exit 2，仍输出完整原稿、`status=partial` 和指向 C0002 的非空 uncertainties。
- 将 `always` 设为锁定文本后尝试改写 C0001 的失败例 exit 2，检出修改区间触及锁定文本及锁定文本缺失，安全正文回退为完整原稿。
- 更新规则后重跑英文合成例仍识别 2 个候选并成功交付；另运行中文合成边界探针，否认在前的“不意味着……所有”被定位为 1 个送审候选，而非随机设计、“差异无统计学意义”和后续研究建议均只标为保护内容，未被列为删除候选。
- 增加补充改动通道后，原英文合成例回归通过；另一个合成探针在 2 个候选之外删除规则未命中的空泛谨慎句，finalize exit 0，`evidence` 含 `additional_change_id=A0001`，报告展示对应 before/after 和句级 diff，保护内容保持不变。故意把补充区间改为与 C0002 重叠后，finalize exit 2，明确拒绝绕过候选审计并输出 partial。
- 本轮先用多段落中文合成稿复现重复文本失败：两处“这一结果仍需审慎看待。”在未指定位置时均 exit 2并回退原稿。加入 occurrence 后，同一稿以 occurrence=1/2 分别删除两处，另删除 1 个未命中空泛退让句；finalize exit 0，4 个段落完整保留，首段数据、非随机因果边界、末段阴性结果和建议逐字不变。该例已作为 `run_additional_synthetic.sh` 入库并再次实际运行成功，完整 `revised_text` 交叉检查通过。
- 本轮实际执行 7 个预期失败探针：重复文本未指定 occurrence、occurrence 越界、draft 自引用、修改锁定比较对象、改变效应值、删除非随机因果边界、在数值不变时反转阴性结果，均 exit 2、输出具体 partial 不确定性，并以 `cmp` 确认回退正文与原稿逐字节一致。扩展规则后重新 scan，比较句“较常规管理组高”也被列为保护句。原英文例回归、全部 retain 的无改动路径均 exit 0；无改动正文与原稿逐字节一致。目检诊断报告确认逐段映射列出首末保留段及其 sha256，句级 diff 与实际改动一致。

未把上述合成测试表述为官方 Harness 或真实科研案例测试。首次正式提交（attempt 172656）平台总分为 78.42；v2（attempt 172741）出现 evaluation_error，截至本稿写定时为 pending_review，没有最终分数。这些记录不被表述为本地合成测试效果或本版预期分数。
