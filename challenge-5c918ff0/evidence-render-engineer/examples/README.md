# 合成示例（不是官方案例答案）

以下两个 `run/` 都由 `scripts/evidence_render.py` 对随包合成输入真实执行生成；`run/input` 是输入，`run/work` 是中间状态，`run/output` 是最终产物。所有题名、DOI/ID、作者、查询和科学主题均为合成占位，不对应正式案例，不应用作检索答案或领域事实。

## 1. 三源 merged + annotations：complete

从 skill 根目录执行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/evidence_render.py \
  --input examples/synthetic/run/input/case.json \
  --work examples/synthetic/run/work \
  --output examples/synthetic/run/output
```

实际退出码：**0**。实际结果：`status=complete`，3 张卡片，include=1、exclude=1、pending=1；有 2 个 pending 理由 warning，无 error。E002 的 exclude 由 input 独立 annotations 应用（没有更高优先级 work/explicit annotations）。`case.active_materials` 显式选择 `merged.json`，避免状态文件串联。merged 输入使卡片接受上游 identity，但 renderer 未重新去重。Crossref、Europe PMC、publisher 三个 source 的 raw locators 均通过解析。

主输入含合成 `reference_graph`、`query_ledger`、`incremental`、两轮 `iterations`、quality/import states，记录级 references/citation/ranking/screening history 等进入 allowlist extensions。真实生成的 `process_ledger.json`、HTML 和 Markdown 均呈现这些过程数据及 raw locators；process ledger 同时纳入 render manifest、QC manifest 和 result artifact hashes。

该示例还使用 `contract_map` 把 `card_file` 映射到 `artifact:evidence_cards.json`。`run_status` 使用内置 status alias，`process_ledger`/`process_ledger_name` 使用公开过程 aliases。coverage.svg 中数字由上述卡片真实计算。HTML 是无远程依赖的静态文档，使用 Chrome 兼容的原生 JavaScript、CSS 与 `<article>/<section>` 结构；无 JS 时仍可读。已用本机 Google Chrome headless 实际加载生成页并核对 E001 与 process-ledger DOM，退出 0。

## 2. Candidate 缺失 provenance：partial

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/evidence_render.py \
  --input examples/missing-provenance/run/input/case.json \
  --work examples/missing-provenance/run/work \
  --output examples/missing-provenance/run/output
```

实际退出码：**2**（预期 negative path，不是测试失控）。实际结果：`status=partial`，2 张未合并 occurrence；E002 缺全部 source/query/raw locator，触发 `missing_provenance` error 和 `contract_field_partial`，进入 review queue。由于没有 merged identity，另有 `merged_identity_absent` warning，未执行去重。

HTML/Markdown 明示 MISSING；QC manifest 的 missing-provenance check 为 fail。产物被保留，不能将该路径描述为 complete。

## 自测

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_evidence_render.py
```

实际运行：27 tests，全部通过。测试覆盖 raw Crossref 相同 DOI 不去重、Europe PMC/publisher raw 适配、response wrapper、稳定 ID 重排/前插及 annotation fingerprint、防 merged 文件名误判、source-locator 联合校验、query scope/conflict、active material 选择、过程 ledger/hash、公开 aliases、mapping-source partial、annotation 优先级、Markdown/HTML 转义、locator 逃逸和非法 contract 的退出 3 等边界。测试不访问网络，不读取或生成官方案例答案。
