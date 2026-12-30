# 好任务

本 Skill 面向细胞生物学与显微成像中的多样品、多通道荧光组图任务。适用对象是 1–4 个样品、每个样品 1–4 个多页 16 位灰度 TIFF 通道，元数据来自 OME-XML 或同名 JSON；典型输入是 `figure.json`、TIFF 与物理像素尺寸，期望产出 `figure.svg`、`figure.pdf`、300 dpi `figure.png`、精确结构的 `figure_info.json`、含案例身份与契约字段的 `result.json` 和可审计的 `render_manifest.json`。任务价值在于把通道对应、跨样品亮度可比性、伪彩合成、物理比例尺和输出契约变成一次运行即可复现的流程，避免手工拼图造成错通道、不同对比度、错误比例尺、拉伸和记录缺字段。

不处理 RGB/多通道同页 TIFF、Z/T 多维堆叠、非等比 X/Y 像素、需要裁剪/旋转/翻转的输入，也不执行细胞计数、分割、定量或病理诊断。不会用生图模型重绘显微结构。

# 好作品

`SKILL.md` 规定平台 Agent 只负责输入核对、固定入口执行、独立审计和成品目检，不临场编写图像脚本。根目录 `make_figure.py` 保留题面强制的位置参数入口，依次完成：OME/侧文件元数据解析与单位换算；按通道名和 OME `TiffData` 映射实际 TIFF 页；按发射波长升序建立列；跨样品合并像素并计算每个通道统一的线性显示范围；灰度与规定波段伪彩相加；按每个样品自己的物理像素尺寸选择 1/2/5×10^n 比例尺；等比例全视野排版；导出全部图稿与记录。

R2 已修复 OME `TiffData` 省略 `IFD` 时默认取 0 的页映射，并扫描所有 TIFF 页的 OME 描述、校验显式页号唯一和 `SizeX/SizeY`。R3 不改变这些成像规则，针对实际复现的输出契约缺口补全 `result.json`：始终写入真实 `case_id`；支持字段列表、字段映射和 JSON Schema 风格的 `output_contract`/`result_contract`；把声明字段写入顶层并映射 5 类产物路径与 `artifacts`；严格 `additionalProperties=false` 时删除契约外键；未知必填字段保留空值并标记 `partial`，布尔完成字段同步为 `false`，不猜测内容。详细规则见 `references/result-contract.md`。

`scripts/audit_figure.py` 独立重读源 TIFF，不信任渲染器自述：逐像素比对 SVG 内嵌灰度和 Merge，核验显示范围、元数据记录、`case_id`、`gid`、活文字、字号、宽高比、嵌入分辨率、比例尺占比与物理长度误差、PNG dpi。`scripts/self_check.py` 生成原创合成回归，覆盖 OME 页乱序、默认 IFD、侧文件显式页号与键大小写、单位与缺省值、1/2/4 通道、1/2/4 样品、非方形图、长标题换行、确定性、非法输入拒绝、严格契约、诚实 `partial` 和记录篡改拒绝。`examples/minimal_synthetic.py` 是可直接运行的原创 synthetic 最小示例；真实公开样例来源见 `examples/README.md`。

# 好效果

先写独立失败复现 `outputs/failure-reproduction/red_test.py`，使用官方公开 Control/siRNA TIFF 像素，仅新增合成包装器 `case.json`。R2 渲染返回 0 且图稿齐全，但严格契约要求的 `figure_svg`、`figure_pdf`、`figure_png`、`figure_info_json`、`render_manifest_json`、`artifacts` 均未写入顶层，状态不符合声明枚举，复现 gate 退出码 1。R3 对同一真实公开输入的 gate 退出码 0，全部字段、严格键集合和 `status="complete"` 检查通过。

最终完整回归 14/14 通过：公开真实示例 75/75 项检查，四样品四通道混合案例 156/156，单通道 31/31，双通道窄栏长标题 62/62，OME 默认 IFD 案例 40/40，侧文件显式页号案例 40/40，合计 404/404；另通过确定性、重复页号拒绝、缺元数据拒绝、通道冲突拒绝、真实案例上下文保留、严格输出契约、未知必填字段诚实 `partial` 和篡改记录拒绝。两轮完整回归的 73 个输出文件（含图稿、JSON 记录和审计报告）SHA256 全部一致。独立最小 synthetic 示例另行通过 40/40 项检查。各真实/合成案例单次渲染约 0.4–1.5 秒，低于 120 秒限制。

已实际打开最终公开案例的 PNG、SVG 栅格化预览和 PDF 预览，并目检四样品四通道、单通道、双通道长标题、OME 默认 IFD、侧文件显式页号和最小 synthetic 成品：样品顺序、通道名与列序、Merge 加色、逐样品比例尺、非方形图比例和标题换行均符合预期。仍可能失败的情况包括元数据与 TIFF 实际页语义冲突、非标准多维 OME、需要裁剪的版式和极端名称导致文字超出画布；这些情况应诚实失败或人工修正。以上均为本地公开材料与原创合成结果，不是官方隐藏评分。
