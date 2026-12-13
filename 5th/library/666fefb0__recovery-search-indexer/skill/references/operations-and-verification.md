# Operations, retrieval, and verification

## File and recovery boundaries

Input, work, and output must be separate; equality and nesting among any of them are rejected. Generated paths reject absolute paths, `..`, and resolved escapes. Recovery copies and all final artifacts are materialized only beneath `--output`; intermediate extracted text is beneath `--work`. Existing known output filenames can be replaced, but inputs are never altered and duplicates are never deleted.

Every ordinary document gets a recovery operation and recovered SHA-256 check. Extract/index and deterministic-search operations record completed, skipped, error, or unanswered status. Catalog renders are operations too. `result.json` is written before library processing so later failures still leave an honest error/partial artifact.

## Extraction

- UTF-8 text and common structured/source text: direct decoding.
- HTML: stdlib HTML parser with script/style excluded.
- DOCX: paragraph text from `word/document.xml` using `zipfile` and XML parsing.
- PPTX: slide text in numeric slide order using `zipfile` and XML parsing.
- PDF: optional `pdftotext -layout`; form-feed boundaries support one-based page locators.

Other binaries and unavailable/failed extraction remain visible in the catalog but are not indexed. Empty extracted text is skipped. Unsupported extraction makes the delivery partial; operational errors and verification failures return nonzero.

## Index and deterministic ranking

The searchable unit is each recovered document's actual extracted text. Metadata includes canonical/source names and all aliases. Unicode-cased alphanumeric query terms are deduplicated; a small English stopword set is removed. For each document:

- coverage is matched query terms divided by all query terms;
- coverage contributes up to 20 points;
- exact text term frequency contributes up to 10;
- an exact normalized query phrase adds 8;
- an alias of at least three characters occurring in the query adds 15;
- each metadata-only matched term adds 2.

Scores tie-break by descending coverage, nonduplicate/canonical copies, explicitly current copies, and ascending document ID. At most five passages are returned. Snippets are exact, unnormalized source substrings with zero-based half-open character locators and one-based line/page locators. Alias-only candidates can provide navigation but cannot create an answer: an extractive answer requires query-term or phrase coverage in source text. Up to three cited passages at the best retrieved coverage compose the answer, preferring nonduplicate copies and suppressing identical answer snippets. No grounded passage means `answer: null` and an uncertainty.

Coverage measures lexical matching only. It is not a semantic correctness, credibility, or version-truth score.

## Classification, naming, duplicates, and versions

Curated category/name/version fields take precedence. Otherwise category comes from conservative filename keywords and extension; version comes from a filename such as `handbook_v2.txt`. Exact duplicate groups use SHA-256. `duplicate_of` points to a deterministic preferred/source-sorted group member, while all copies remain recoverable and searchable. No semantic near-duplicate claim is made.

Version output records declared, detected, and selected versions, basis, optional current flag, and administrative note count. Its scope explicitly states descriptive library handling rather than upstream evidence/version adjudication.

## Catalog and internal verification

`index.html` contains inline CSS/JavaScript only and links to recovered files, extracted text, other indexes, and `result.json`. JSON preserves inspectable nested metadata/status; CSV flattens key fields; Markdown provides a compact linked table. Links are relative and URL resolution must stay under output.

Before success is reported, the toolkit verifies:

1. every inventoried input has an accounted status;
2. every recovered hash matches its input hash;
3. every HTML/Markdown/catalog document link resolves to a file beneath output;
4. every returned snippet equals the source slice at its locator and occurs in extracted text;
5. every answer citation corresponds to a returned passage;
6. every declared output-contract key exists.

`verification.ok` can be true while `status` is `partial`: structural integrity and task completeness are different. Partial reasons include skipped extraction, extraction errors, unanswered questions, and unresolved custom fields.

## Manual acceptance inspection

Read `result.json`, `catalog.json`, and `index.html` after a run. Check the original case ID, document/question counts, `operations`, `skipped`, `uncertainties`, and `verification`. Open several recovered/text links from the HTML. Compare at least one returned snippet and locator with the linked text. Confirm custom contract values are meaningful, not merely present. Test a bad curated source or override snippet and require a nonzero exit plus `status: "error"` in the early/final result.
