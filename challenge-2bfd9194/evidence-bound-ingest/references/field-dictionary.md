# 字段字典与证据等级

本资源描述 `evidence-bound-ingest` 的最小语义。所有路径默认相对输入根目录；产物路径默认相对输出根目录。行号从 1 开始，NFC 指 Unicode Normalization Form C。

## 1. Catalog：路径与内容身份

| 字段 | 含义 |
|---|---|
| `source_path` | 输入根目录下的原始相对路径；每个路径都有独立记录 |
| `path_nfc` / `basename_nfc` | 全路径/文件名的 Unicode NFC 匹配键，不替代原路径 |
| `entry_type` | `file`、`symlink`、`other`；只有常规文件可入库 |
| `size` | 盘点时字节数 |
| `mtime` / `mtime_utc` | 原始 mtime 数值及 UTC 表示；不是版本事实 |
| `mode` / `readable` | 盘点时权限位与可读性观察；不代表永久权限 |
| `sha256` / `content_id` | 流式计算的内容身份；读取失败时为 null 并列 issue |
| `library_path` | 内容寻址正本的输出相对路径 |
| `alias_of` | 同 SHA-256 正本的 `source_path`；别名仍保留自身 catalog 行 |
| `copy_status` | `copied`、`already_present_verified`、`exact_alias` 或失败/跳过状态 |

`exact_alias` 只断言字节内容相同，不断言科研对象、作者、许可或版本相同。

## 2. Metadata ledger：逐字段断言

| 字段 | 含义 |
|---|---|
| `target_path` | 通过显式路径或唯一文件名匹配的材料路径 |
| `target_content_id` | 挂接时目标材料的 SHA-256 |
| `original_field` | 来源表/JSON 中的原字段名，不改写成猜测的标准字段 |
| `field_key_nfc` | 原字段名的 NFC 形式 |
| `value` | 原始字符串、数值、数组或对象；未获授权不做类型推断 |
| `reason` | 值为 null 的原因，例如来源显式空值 |
| `source_path` | 断言所在的 CSV/TSV/JSON 路径 |
| `locator` | 可复核的单元格或 JSON Pointer |
| `match_basis` | `explicit_relative_path` 或 `unique_basename` |
| `matched_reference` | 来源中实际用于匹配的引用 |

定位格式：

- CSV/TSV：`#row=2&column=project`。表头为 row 1，首个数据记录为 row 2；按解析后的记录计数，不按多行单元格的物理行计数。
- JSON：`#/records/0/project`，使用 `~0`、`~1` 转义；根对象字段可为 `#/project`。
- 文本：`#line=3`，用于行政语句、QA 与检索证据。

同一 `target_path + 规范化字段名` 出现多个非空竞争值时，全部保留并生成 `unresolved_metadata_conflict`。没有“多数票”“最新文件优先”或“看起来更可信”的自动裁决。

## 3. Relations：三类不可混用的关系

| 集合 | 断言 | 必需证据 |
|---|---|---|
| `exact_aliases` | 两个源路径内容相同 | 相同 SHA-256 |
| `confirmed_versions` | 新路径按行政声明替代旧路径 | 显式语句的 `source_path`、`locator`、原文及两端唯一匹配 |
| `version_candidates` | 文件名与 mtime 提示的可能顺序 | 规范化键、mtime 排序；必须 `confirmed=false` |

`confirmed_versions[].status=confirmed` 仅表示“行政语句存在且可定位”，不表示签章已验真。候选关系的 `match_basis=normalized_filename_and_mtime_only`，不可提升为事实，除非另有显式证据。

## 4. Search index：检索边界

- `indexed=true`：必须含 `path`、正整数 `line`、`locator`、`text`；`text` 与来源该行一致。
- `indexed=false`：必须含 `reason`；`line` 为 null。
- 检索命中：`path`、`line`、`locator`、`snippet`。snippet 是显示上下文，不是另一份事实来源。
- PDF 等未支持格式标为未索引，不声称全文无命中。

## 5. Result、issue 与 audit

| 字段 | 含义 |
|---|---|
| `case_id` | 从 case.json 读取的输入标识 |
| 原合同各字段 | 直接位于 result 顶层；产物路径或人工/Agent 提供的有证据值 |
| `contract_fields` | 字段名到合同路径、值来源、产物路径的映射；保留字请求也在此留痕 |
| `status` | `complete`、`partial` 或初始化/致命失败时 `blocked` |
| `sources` | 控制文件及材料路径、内容身份、库路径 |
| `uncertainties` | 待人工补充、冲突、未知及必要行动 |
| `change_records` | 实际复制/复用/别名操作与 agent_updates 变更 |
| `failures_and_recovery` | 开放错误的来源、定位及恢复方式 |
| `issues[]` | 稳定顺序的 `issue_id`、类型、严重度、来源、定位、恢复与解决状态 |
| `audit.checks[]` | 独立验证器对哈希、库覆盖、定位、关系、索引和合同的检查 |

## 6. 证据等级（用于阅读，不用于投票）

| 等级 | 名称 | 可以断言 | 不可以断言 |
|---|---|---|---|
| E4 | 内容核验 | SHA-256 相同/库对象复核一致 | 语义等价、科研结论真实 |
| E3 | 显式行政声明 | 指定位置的替代/作废声明可支持版本边 | 声明者权限、签章真伪 |
| E2 | 伴随元数据直录 | 某伴随表/JSON 在某字段写了某值 | 该值必然权威、冲突已解决 |
| E1 | 文件名/mtime 启发式 | 生成待审查候选 | 已证实版本链、作者或项目 |
| E0 | 无证据/未知 | `value=null` 并给 reason、列入不确定性 | 把未知写成空字符串、0、否或 complete |

高等级不覆盖其他来源的冲突值；等级描述证据性质，不是多数决评分。
