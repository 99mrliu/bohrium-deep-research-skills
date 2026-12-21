# SUBMISSION — source-grounded-slides

## 好任务

学术汇报的常见失真不是“没找到论文”，而是改写时丢掉了限制解释的条件：单中心试点被说成普遍有效，`may` 被改成 `proves`，观察到的相关性被写成机制，数字或 Figure 编号从另一段错配过来。普通页级引用无法定位是哪一句、哪个数字、哪项限定词发生了漂移。

本作品选择一个可独立核验的问题：**把科学论断及其作用域作为生成演示稿前的编译单元**。Agent 先建立原子论断台账，再组织页序；标题、正文和事实性备注只能引用台账 statement。压缩、翻译和换受众都回到台账修改，并通过保守、确定性的机器门禁。这直接服务于真实组会、答辩和评审汇报中的数字核对、范围保留、限制闭包与多轮复核。

## 好作品

核心交付是完整可运行的 `source-grounded-slides` Skill，而非纯说明：

- `scripts/claim_compiler.py`：官方环境两步入口 `prepare → Agent 填台账 → finish`；无网络、无自动安装。
- `scripts/ledger_lib.py`：9 类检查，包括本页 NFKC+空白归一化连续逐字 quote、论断自身数字 token、Figure/Table 引用、页级 claim_id、非结构页证据、研究问题/方法/结果/限制闭包、required qualifiers/scope terms、disposition；visual 绑定、ref/evidence 匹配与 PDF 页内 rect 校验并入 `figure_table_refs`，未新增检查名称。
- `scripts/deck_lib.py`：从真实 PPTX 模板的 master/layout/theme 生成可编辑文本、claim-locked 讲稿备注和页级来源页脚；按 Agent 指定的真实 PDF 连续 rect 以 PyMuPDF 240 DPI 渲染到 `work/visuals`，插入等比居中且无二次裁切的 picture shape，并在 build/audit/evidence_map 记录 crop、PDF/PNG hash 和实际插入框；动态发现 LibreOffice/pdftoppm，真实导出 PDF 与逐页 PNG。
- `references/`：完整台账 schema、证据规则与机器边界；机器一致性检查明确不冒充科学真值或视觉认证。
- `examples/`：5 页合成台账和可复跑生成器，第 4 页含 1 个 C05/Figure 1/source PDF p.2 忠实源区域；运行时自行生成合成论文 PDF 与真实模板，不携带正式案例答案或二进制。

官方路径为 `/input`、`/app/work`、`/app/output`、`/skills/weekly-skill`。`prepare` 读取真实 case/task/材料并立即写合法 partial；`result.json` 保留真实 case_id、所有 output_contract 根字段及 status/sources/uncertainty/change_log，未知字段保持类型正确空值并列入不确定性。`finish` 门禁失败返回非零且不生成成功 deck。

支持 `exclude` 和 `unverified`；后者必须给原因，在页面/备注可见标记 `[UNVERIFIED]` 并强制 partial。Office 不可用或导出失败时保留 PPTX、记录具体错误并 partial，不伪造 PDF/PNG。版本历史记录台账与 PPTX SHA-256。

## 好效果

以下均为**本地合成自检实测**，不是官方固定案例、官方 baseline、评分或临床证据。最终通过的运行为 `visual-run-02`，环境为 Python 3.12.14、LibreOffice 26.2.5.2、PyMuPDF 2.1、python-pptx 1.0.2。

实测命令：

```bash
python3 skill/scripts/self_test.py --root <新的运行目录>
```

结果来自该次运行写出的 `test_metrics.json`：

- prepare→填台账→finish→PDF/PNG 全链路 `status=success`，总耗时 **4.453 秒**（含两个反例和朴素对照生成，不是平台耗时）。
- **5 页 PPTX = 5 页 PDF = 5 张 PNG**，源合成论文为 **3 页 PDF**；**9 条原子论断、9 条证据锚点**；**9/9 类机器检查通过**。
- PPTX 重新打开检查到 **50 个总 shapes**，其中 **29 个可编辑文本形状、1 个实际 picture shape**；**1 个 source visual**。4 个非结构页全部有讲稿备注和页级证据，标题页为结构页。
- 第 4 页 visual 为 `C05 / Figure 1 / synthetic_paper.pdf p.2 / rect_pt=[60,505,365,650]`；240 DPI crop 为 **1017×484 px**，PNG SHA-256 为 `7cbbed5f893dc258441fe9695c4c3dd0c4e1433bddc1c4a52b6dec75153d2120`，实际插入框为 **x=489.600, y=201.057, width=403.200, height=191.887 pt**。重新打开 PPTX 后嵌入图片 hash 与 PNG 一致，四个二次 crop offset 全为 0。
- 所有 9 条 statement 均在重新打开的 PPTX 可编辑文本中逐字找到；自检同时断言实际 picture shape、visual 证据映射、PDF/PNG 页数。
- 反例 1：删除 C07 的 `preliminary` / `may not generalize`，`qualifiers_scope` 检出，返回码 **3**，未生成 deck。
- 反例 2：把 C04 的 `-4.2` 改为 `-5.0`，`numbers` 检出其不在该 claim 自己的 quote 集，返回码 **3**，未生成 deck。
- Agent 使用 `read_image` 目检最终 5 张 PNG 和 `work/visuals/V01.png`。第 4 页完整包含两根柱、两个数值标签和原图注；长标题、正文、图片、来源 caption、页脚未见重叠。其余较密集的第 2、3、5 页及标题页未见文字裁切、重叠或来源页脚缺失。

同时真实执行了一个小型“无 Skill/朴素摘段”生成器，产出 5 页 PPTX，仅粘贴抽取段、不调用台账或门禁。可观察对照为：编译器 **4/4 非结构页有页级证据、4 页有讲稿备注、9 条 claims、1 个 source visual/picture shape**；朴素摘段为 **0/4、0 页、0 条、0 个**。两者均可编辑（文本形状分别 **29 与 10**）。这只证明本次合成实现的追溯/备注/源图产物差异，**不证明科学质量增益或官方相对比较**。

限制：未运行组织方 3 个固定案例，没有官方分数；PDF 扫描页需 OCR/人工转写；最小构建器不自动选择或补全 crop，Agent 必须目检真实 PDF 并指定 rect，只支持忠实源区域、不从位图取数或重绘；显式限定词之外的语义遗漏仍需 Agent/人工审查；长文本和特殊母版仍需逐页渲染目检。
