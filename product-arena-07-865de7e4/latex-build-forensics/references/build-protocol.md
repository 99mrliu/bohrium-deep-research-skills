# 构建、诊断与复现协议

## 1. 构建状态机

脚本把输入工程复制到 `/app/work/project`，辅助文件写入 `/app/work/build`。`project`、`work`、`output` 任意两者存在相等或祖先/后代重叠都会在写入前拒绝；每次运行重建构建目录，旧 PDF、日志或源目录中的同名文件不计入本轮证据。优先调用 `latexmk`；没有时调用 Tectonic。指定 `pdflatex`、`xelatex` 或 `lualatex` 时使用 latexmk 对应引擎。每轮记录完整参数、返回码、耗时、标准输出/错误和辅助文件哈希。

完成需同时满足：最后引擎返回码为 0、PDF 实际存在、至少相邻两轮成功且状态文件哈希一致、没有解析到的未定义引用或文献。状态文件包括 `.aux`、`.bbl`、`.toc`、`.lof`、`.lot`、`.out`、`.bcf`、`.run.xml`。不要求 PDF 哈希一致，因为部分引擎写入时间戳或随机标识。

Tectonic 和 latexmk 内部可能自行执行多遍；脚本外层仍重复调用，以检查在相同输入上再次构建是否稳定。外层最多 4 轮（可配置 1–8），默认两轮相同即停止，避免无意义消耗预算。

## 2. 根因分类

| 类别 | 典型日志证据 | 首要动作 |
|---|---|---|
| `missing-file` | File ... not found | 核对相对路径、大小写、类/宏包/模板配套文件 |
| `undefined-control-sequence` | Undefined control sequence | 定位命令定义、宏包和加载顺序 |
| `math-mode` | Missing $ inserted、环境不配对 | 检查报告行附近的数学定界符、上下标与环境 |
| `environment` | Environment undefined、begin/end 不匹配 | 检查环境名称、配对及定义来源 |
| `font` | Font not found/not loadable | 核实引擎、字体文件和字体声明，不静默替换符号 |
| `bibliography` | Citation undefined、空参考文献 | 检查 cite key、.bib 与 bibliography 工具，再重跑 |
| `unresolved-cross-reference` | 成功运行后仍有 undefined reference/citation | 修复标签或键，不硬编码编号 |
| `compiler-unavailable` | 未找到引擎 | 如实 partial，使用题目声明的镜像工具 |

分类器结合 file:line 错误、传统 `!` 错误和 `l.<n>` 上下文。报告保留首个独立错误及 `cascade_count`，Agent 修复后重跑，而非只根据首条终端文本猜测。正则解析不覆盖所有引擎与宏包，必须打开完整 `build.log` 复核。

## 3. 复现记录

`environment.json` 包含操作系统、Python、实际引擎路径与版本、输入文本资源 SHA-256、文档类和宏包版本。`build_report.json` 包含每轮实际命令和状态哈希比较。`result.json` 的 `sources` 指向可编辑输入文件及哈希，`change_records` 记录构建轮次；Agent 对源码的修复必须追加具体文件、行号、原因和来源。

可复现不意味着跨发行版字节相同。模板、宏包、字体和引擎差异可能改变排版；必须遵守案例指定版本。不要自行设置日期或替换用户指定的构建变量。若需 `SOURCE_DATE_EPOCH`，应由任务或调用者显式设置并记录。

## 4. 预览与纯文本提交

评测运行时允许保留 PDF/PNG 作为独立产物；参赛 Skill 资源包禁止二进制。因此示例在本地真实生成 PDF 并目检后，只随包保留 `.tex`、日志和文本报告。示例文档中的检查记录描述本次合成运行，不能外推为正式案例结果或评分。

## 5. 契约与降级

脚本兼容 `output_contract` 为对象或字段列表，先建立全部字段并填 `PENDING`，再填充常见字段。非标准字段由 Agent 按任务补齐，不能删除。编译失败、工具缺失或未收敛时输出仍为可读取 JSON，状态为 `partial`；错误详情在 `diagnoses` 和 `uncertainty`，不把异常吞成空对象。

脚本不会自动修改 LaTeX。Agent 是最小修复的执行者，脚本负责可重复运行与证据保存。这种分工避免“为了编译通过而删除公式/引用/模板内容”。
