# Final report

This report separates the work completed in this environment from the
manual Windows steps that must be performed by the user.

## Completed work (this environment)

All implementation, tests, evaluation artifacts, and documentation are
done. Summary:

- **Repo scaffold**: `pyproject.toml`, `.env.example`, `.gitignore`
  (venv, caches, `data/processed/`, `data/chroma/` excluded).
- **Core modules** under `src/` and `src/rag/`:
  config (`src/config.py`), schemas, prompts, usage, corpus access,
  PDF parser (PyMuPDF), ingestion (chunks + persistent ChromaDB),
  deterministic metadata filters (`src/rag/filters.py`), retriever with
  stage ladder and score-margin fallback (`src/rag/retriever.py`,
  `FILTER_SCORE_MARGIN = 0.03`), scope guard (`src/rag/scope.py`),
  deterministic citation verification (`src/rag/citations.py`),
  LangGraph pipeline (`src/rag/graph.py`), engine facade
  (`src/engine.py`), observability (Langfuse `CallbackHandler` +
  local JSON trace fallback).
- **Ingestion**: 9 PDFs, 54 pages, 181 page-bounded chunks; Chroma index
  and `data/processed/chunks.jsonl` built; `data/source_manifest.json`
  generated.
- **Prompt hardening**: `/no_think` appended to all prompt templates;
  repair prompt rewritten to output only the corrected answer (no
  meta-commentary); `num_predict=2000` on the repair path.
- **Filter fixes** (documented in `eval/failure_case.md`):
  calendar cues for summer sessions / Session I / II / add-drop deadlines,
  and the score-margin fallback that relaxed filters when they lost
  retrieval quality.
- **Citation verifier**: rejects unknown `[S#]`, missing citations,
  paragraphs without citations, unsupported page/section/document
  mentions; allows one repair pass.
- **Tests**: 44 tests across `tests/` (text, parser, filters, scope,
  citations, retriever, engine, eval, observability) - all passing.
  `ruff check .` passes clean.
- **Evaluation artifacts** in `eval/results/`: baseline (14/15),
  fixcheck (1/1), fixcheck2 (0/1), fixcheck3 (1/1),
  final: **15/15 (100%)** - 11/11 in-scope, 11/11 exact citation matches,
  4/4 out-of-syllabus refusals.
- **Langfuse dataset + prompt sync**:
  - `eval/dataset.json` created (15 cases, mirrors `eval/cases.yaml`);
    `eval/run_eval.py` now defaults to `dataset.json`, loads JSON or YAML,
    and pushes dataset items plus NUMERIC scores
    (`<case>.overall_pass`, `<case>.citation_exact`,
    `<case>.refusal_correct`, `<case>.facts_correct`) to the Langfuse
    dataset `campus-policy-rag-eval`.
  - `data/sample_queries.json` added.
  - `scripts/sync_langfuse_prompts.py` created and run: prompts
    `campus-policy-filter`, `campus-policy-answer`, and
    `campus-policy-repair` (label `production`) are live in Langfuse
    Prompt Management.
  - `.env` updated with Langfuse keys (`LANGFUSE_ENABLED=true`,
    public/secret key, `LANGFUSE_BASE_URL`/`LANGFUSE_HOST`).
  - Exported trace JSON copied to `docs/langfuse_traces/`.
- **Docs written**: `README.md`, `docs/architecture.md`,
  `docs/data_sources.md`, `docs/demo.md` (10-minute demo), `eval/failure_case.md`,
  `.gitignore`.
- **Streamlit app** (`src/app.py`, with a root-level `app.py` launcher
  for backward compatibility) fixed: replaced the unsupported example
  ("application fee for international students") with a corpus-backed
  example; temp probe scripts removed; `src/app.py` got a `sys.path`
  bootstrap so `streamlit run src/app.py` works from any directory.
- **Coding model**: DeepSeek V4.1 Flash Free (`deepseek-v4.1-flash-free`)
  was used only for development assistance (code/test debugging); the
  application runtime uses the local Ollama `qwen3:4b` model only.

## Manual Windows steps (user must perform)

These steps require Windows-specific actions on the machine:

1. Install Python 3.11–3.13 and create the project virtualenv
   (`python -m venv .venv`; `.venv\Scripts\python.exe -m pip install -e .[dev]`).
2. Install Ollama (`D:\Ollama\ollama.exe`) and download the models:
   `ollama pull qwen3:4b`
   `ollama pull nomic-embed-text`
3. Start the Ollama server with the model directory set, e.g.
   `OLLAMA_MODELS=D:\Ollama\models D:\Ollama\ollama.exe serve`.
4. Copy `.env.example` to `.env` and add your Langfuse keys
   (public/secret key, `LANGFUSE_BASE_URL=https://cloud.langfuse.com`).
   Without them, the pipeline falls back to local JSON traces.
5. Rebuild the index if the PDFs are not already in
   `data/raw/pdf/`: `python -m src.rag.ingest --reset`.
6. Run the Streamlit app: `streamlit run src/app.py`.
7. (Optional) Add Langfuse keys to `.env` to produce cloud traces;
   without them, local JSON traces in `logs/traces/` are written.
8. (Optional) Record the 10-minute demo video and upload it.
9. (Optional) Push to GitHub: no remote was configured in this
   environment (no `gh` CLI / authentication available).

## Environment notes

- The local Ollama server had to be restarted during development because
  it died from CUDA out-of-memory errors. Restart it as in step 3 above.
- Refusal reasons that mention "Failed to connect to Ollama" during the
  first final run were caused by that outage; the clean re-run (with the
  server up) shows scope-based refusals.
