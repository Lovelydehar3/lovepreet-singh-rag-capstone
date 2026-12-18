# Data sources

This project uses only the PDF files as ground truth. The upstream project
is <https://github.com/udayallu/RAG-Multi-Corpus> (MIT License), dataset
folder `datasets/Cendara University/pdf`.

## Corpus

Nine PDFs, 54 pages total:

| Document | Pages | Category |
| --- | --- | --- |
| Cendara University Student Handbook | 7 | academic_policies |
| Cendara University Academic Calendar 2024-2025 | 3 | academic_calendar |
| Cendara University Entrance Exam Information | 5 | examinations |
| Cendara University Enrollment Procedures | 5 | enrollment |
| Cendara University Undergraduate and Graduate Fee Structure | 4 | fees |
| Cendara University Financial Aid Guide | 7 | financial_aid |
| Cendara University Academic Programs Summary | 6 | programs |
| Department of Computer Science Catalog 2024-2025 | 9 | programs |
| Cendara University International Student Guide | 8 | international |

Sources are recorded in `data/source_manifest.json` (document count, page
counts, sha256, source URLs).

## Disclosures

- Cendara University is a **fictional institution** in a synthetic public
  dataset. The documents are for an academic RAG demonstration and are not
  official policy of any real institution.
- Upstream CSV/Markdown files for the same dataset contain facts that
  conflict with the PDFs. They are deliberately **not** used as ground
  truth; the PDFs carry real PDF page numbers and headings.
- The parser validates every `section_hints` entry against extracted PDF
  text and warns when a hint is missing.

## Rebuild inputs

- `data/raw/pdf/*.pdf` (9 PDFs)
- `data/source_manifest.json`
- `config/corpus.yaml` (document registry, category rules, section hints)

`data/processed/` (chunks.jsonl, ingest stats) and `data/chroma/` (persistent
ChromaDB) are build outputs and are gitignored; regenerate them with

```
python -m src.rag.ingest --reset
```

## Runtime models (Ollama, local)

- Completion: `qwen3:4b-instruct` (default in `.env.example` and `src/config.py`; `qwen3:4b` also supported; never a paid API)
- Embeddings: `nomic-embed-text`
- Context size: 8192 (`OLLAMA_NUM_CTX`)

## Langfuse (optional)

When `LANGFUSE_ENABLED=true` and keys are present, traces are also sent to
Langfuse (free Hobby plan). Local JSON traces are always written to
`logs/traces/`.
