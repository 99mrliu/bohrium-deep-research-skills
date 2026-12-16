# Adapter 与输入文档

## 命令

```bash
python3 scripts/source_trust_audit.py \
  --input /input --work /app/work --output /app/output \
  [--contract-map /input/contract-map.json] \
  [--source crossref::/optional/extra.json]
```

`--input` 可以是目录或 case.json。没有清单时自动发现输入目录下的 `.json`、`.jsonl`、`.html`、`.htm`，并排除 case、task、contract 和 sidecar context。显式清单更适合正式审计，因为自动发现不能恢复未提供的查询语义。

## sources.json

```json
{
  "sources": [
    {
      "source_id": "crossref_run_a",
      "adapter": "crossref",
      "path": "snapshots/crossref.json",
      "snapshot_at": "2026-01-01T00:00:00Z",
      "query": {"text": "actual organizer query"},
      "request": {"endpoint_offline": "works", "params": {"rows": 20}}
    }
  ]
}
```

也接受 `sources.jsonl`（每行一个 source spec）、`source_manifest.json`，或 case.json 中的 `source_snapshots` / `snapshots`。路径相对于清单目录，必须是字符串；单个坏 spec 或非法路径类型只生成 `invalid_source_spec`，不会阻断其他来源。`adapter` 可为 `crossref`、`europepmc`、`publisher`、`observations`。可选 sidecar 是完整文件路径后附 `.context.json`，例如 `a.json.context.json`。

输出的 `source_path` 对 input root 内文件默认保存相对路径，`path_scope=relative_to_input_root`；运行确需 root 外文件时保存明确外部路径并标 `path_scope=external_to_input_root`。`result.json` 的 artifact 引用均为输出目录相对文件名。

所有 query/request 字段原样保存，不声称重新发出这些请求。清单中的 `type`/`format` 也可作为 adapter，但应避免与文献类型混淆。

## Crossref

接受原始 work-list、单个 work、`message.items`、`message`、根 `items`，以及包一层或多层 `response` 的 wrapper。`response` 可以是对象或 JSON 文本。

提取 DOI/PMID/PMCID、title、author、container-title、publisher、volume/issue/page/article-number、type、language、abstract、URL、ISSN/subject、各日期、is-referenced-by-count、update-to/relation 和 `work.reference`。每条 reference 保留 raw object 与精确 JSON Pointer；只提取明确 DOI/PMID/PMCID 作为 target 链接依据。只有包含 retraction/withdrawal 语义的 update-to 才形成撤稿断言；普通更新不当作撤稿。

## EuropePMC

接受 `resultList.result`、根 `result`、单条 EuropePMC-shaped result、list 和 wrapper.response。提取 PMID/PMCID/DOI、title、authorList/authorString、journalInfo、pubType、日期、citedByCount、isRetracted 和 `referenceList.reference` / `referenceList.references`。venue 的 `title`、`medlineAbbreviation` 或根 `journalTitle` fallback 各自使用实际存在的 key 生成 pointer。

`source=PPR` 或显式 preprint pubType 形成 preprint version hint；journalInfo 形成 journal hint。二者同时出现时标为 ambiguous，而不是任选其一。缺少 isRetracted 时保持 unknown。

## Publisher

HTML 使用标准库 HTMLParser 读取 `citation_*`、常用 `DC.*` 和 `prism.*` meta，支持重复 citation_author、DOI/PMID/PMCID、题名、期刊、卷期页、日期、摘要、URL 和 `citation_reference`。HTML meta locator 明确不是 JSON Pointer；`property=` 生成的 locator 使用 `@property=...`，不会误写为 `@name=...`。

Publisher 也可以是标准化 observations JSON/JSONL：manifest 仍声明 `adapter=publisher`，用于保留上游类别。

## 标准化 observations

最小形式：

```json
{
  "observations": [
    {
      "observation_id": "local-id",
      "identifiers": {"doi": "10.9999/example", "pmid": "90000000"},
      "fields": {
        "title": "Example title",
        "authors": ["Ada Example"],
        "publication_type": "journal-article"
      },
      "dates": {"published_online": "2025-03-01", "publication_year": "2025"},
      "citation_counts": [3],
      "version": "journal"
    }
  ]
}
```

`fields` 也可使用完整证据对象：

```json
{
  "title": [
    {
      "raw_value": "Original display",
      "normalized_value": "Normalized display",
      "origin": {"declared_upstream_field": "optional retained declaration"}
    }
  ]
}
```

程序会重新固定当前文件的 path/hash/query/request；外部声明的 origin 作为 `declared_origin` 保留，不替代当前原始文件定位。简化字段可放在根对象；`year` 会生成 publication_year 日期语义。`retraction_status=unknown` 不会生成 false 断言。

## JSONL 和错误恢复

JSONL 的 record pointer 以物理行号对应的零基索引为前缀，例如普通对象响应为 `/0/response/message/items/2`。若 `wrapper.response` 是 JSON 字符串，record/field pointer 改为以解析后的 response 根为基准，例如 `/message/items/2`；原始 wrapper 位置另存 `wrapper_pointer`（单文件为 `/response`，JSONL 可含行前缀）。根单 record pointer 是符合 RFC 6901 的空字符串。空行忽略；坏行报告具体行号。record list 中的非对象项生成 `malformed_source_record` 和 partial，同来源其他对象继续处理。完全未知的 JSON 不会被当成空数据库结果，而是 `unknown_source` / `adapter_failure` 并使状态 partial。

输入只按 UTF-8/UTF-8 BOM 或带 BOM 的 UTF-16 解码。其他编码或非法字节会显式报 unreadable，不以替换字符静默继续。
