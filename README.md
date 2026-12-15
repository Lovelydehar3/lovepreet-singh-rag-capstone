# Campus Policy & Exam Rules Q&A

**Track:** Standalone RAG (`Metadata-Filtered RAG + Citation Verifier` in LangGraph)  
**Default Local LLM:** `qwen3:4b-instruct` (`num_ctx=8192`) + `nomic-embed-text` embeddings via Ollama

This is my capstone project for answering campus policy, academic calendar, financial aid, and course catalog questions from nine Cendara University PDFs. Every answer is grounded strictly in retrieved evidence, validated by a deterministic citation verifier, guarded against out-of-syllabus queries, and instrumented with local JSON traces plus optional Langfuse Cloud observability.

Cendara University is a fictional institution in a synthetic public dataset (`udayallu/RAG-Multi-Corpus`, MIT License). Only the nine PDF files are used as ground truth; conflicting upstream CSV/Markdown files are deliberately excluded (see [`docs/data_sources.md`](docs/data_sources.md)).

## Track & Topic (Submission Declaration)

- **Track:** RAG (standalone)
- **Topic:** Campus Policy & Exam Rules Q&A
- **Orchestration pattern:** Metadata-Filtered RAG + Citation Verifier (LangGraph)
- **Ollama models:** `qwen3:4b-instruct` (`num_ctx=8192`; `qwen3:4b` also supported, ~9x slower) + `nomic-embed-text` embeddings
- **Demo video (10 min):** Pending recording — follow [`docs/demo.md`](docs/demo.md) and replace this line with the Google Drive link (set to *"Anyone with the link"*)

## One-Command Run

Windows (PowerShell):

```powershell
ollama pull qwen3:4b-instruct; ollama pull nomic-embed-text; python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -e ".[dev]"; copy .env.example .env; .\.venv\Scripts\python.exe -m src.rag.ingest --reset; .\.venv\Scripts\python.exe -m streamlit run src/app.py
```

Linux/macOS:

```bash
ollama pull qwen3:4b-instruct && ollama pull nomic-embed-text && python -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]" && cp .env.example .env && python -m src.rag.ingest --reset && streamlit run src/app.py
```

> **Note:** Ollama must be running (`ollama serve`) before ingestion or querying. To enable Langfuse tracing, set `LANGFUSE_ENABLED=true` and add your Langfuse keys in `.env`.

## Langfuse Trace & Evaluation Summary

| Item | Result | Where |
| --- | --- | --- |
| Core evaluation dataset | 15 cases (11 in-scope, 4 out-of-syllabus) | [`eval/dataset.json`](eval/dataset.json) |
| Final local evaluation (`qwen3:4b-instruct`) | 15/15 (100%) | [`eval/results/final.md`](eval/results/final.md) |
| Exact section/page citation match | 11/11 | [`eval/results/final.json`](eval/results/final.json) |
| Out-of-syllabus refusal | 4/4 | [`eval/results/final.json`](eval/results/final.json) |
| Langfuse Dataset run (`campus-policy-rag-eval`) | 15/15 (100%) | [`eval/langfuse_run.py`](eval/langfuse_run.py) / [`eval/results/langfuse_final.md`](eval/results/langfuse_final.md) |
| Exported Langfuse trace JSONs | 4 traces (`0a463e...`, `6d9ce8...`, `75fbec...`, `df1fed...`) | [`docs/langfuse_traces/`](docs/langfuse_traces/) |
| Failure-to-fix post-mortem | 2 documented cases (`summer1_adddrop`, `entrance_retake`) | [`eval/failure_case.md`](eval/failure_case.md) |

## Author

Lovepreet Singh — B.Tech CSE, GNDEC Ludhiana 2023–2027 (Sabudh Foundation Batch 17)

- GitHub: <https://github.com/Lovelydehar3>
- LinkedIn: <https://www.linkedin.com/in/lovepreet-singh-6200c8287>

## Stack

- Python `>= 3.11, < 3.14`
- LangChain, LangGraph, `langchain-ollama`, ChromaDB (persistent)
- Streamlit (demo UI), Langfuse (observability, Prompt Management, and Dataset evaluation — optional)
- Ollama runtime: local `qwen3:4b-instruct` and `nomic-embed-text` embeddings (no paid LLM API at runtime)
- PyMuPDF for PDF parsing; `pytest` + `ruff` for testing and linting

Runtime configuration is loaded from `.env` (see [`.env.example`](.env.example)).

## Pipeline

LangGraph flow (`src/rag/graph.py`):

```text
scope -> extract -> retrieve -> generate -> verify -> [repair] -> finalize
```

Key design properties (detailed in [`docs/architecture.md`](docs/architecture.md)):

- **Deterministic scope guard (`src/rag/scope.py`):** blocks questions referencing external institutions (e.g., Harvard, Stanford, GNDEC, IIT) or unrelated domains using [`config/scope.yaml`](config/scope.yaml) before retrieval runs.
- **Metadata-first filtering (`src/rag/filters.py`):** maps questions to document IDs, categories, and section names using deterministic keyword rules first, with a structured JSON LLM fallback when needed.
- **Safe retrieval relaxation (`src/rag/retriever.py`):** queries ChromaDB (`TOP_K=5`, `FETCH_K=12`, `MIN_RELEVANCE=0.32`) across filtered stages and falls back using `FILTER_SCORE_MARGIN=0.03` so overly narrow filters do not drop relevant chunks.
- **Evidence-grounded generation & repair (`src/prompts.py`):** answers strictly from retrieved chunks using `[S#]` markers; display citations (`[S#] filename, p. N, Section > ...`) are built from verified chunk metadata rather than model-generated page/section numbers.
- **Deterministic citation verification (`src/rag/citations.py`):** rejects unknown `[S#]` markers, uncited paragraphs, and mismatched page/section/document mentions, allowing at most one repair pass before refusing.
- **In-domain traps:** questions whose answers reside in unindexed documents (such as post-add/drop tuition refunds) pass the scope guard, fail retrieval/grounding checks, and are refused rather than hallucinated.

## Demo UI & Screenshots

The Streamlit interface ([`src/app.py`](src/app.py)) displays corpus statistics (9 PDFs, 54 pages, 180 page-bounded chunks), runtime configuration, clickable example prompts, expandable source cards, latency/token diagnostics, trace links, and a Retrieval Inspector.

### Main Q&A Interface & Corpus Sidebar

![Main Streamlit UI showing corpus stats, runtime config, example prompts, and GPA answer](docs/screenshots/streamlit-ui-overview.png)

### Verified Citation Card, Trace Links & Retrieval Inspector

![Verified citation card for student_handbook.pdf with token diagnostics, local and Langfuse trace links, and retrieval inspector](docs/screenshots/citation-card-and-trace-links.png)

### Course Catalog & Student Handbook Queries

![Course prerequisite query for CS290 answered with verified citation](docs/screenshots/course-prerequisite-query.png)

![Student handbook lookup for Vice President for Student Affairs](docs/screenshots/handbook-leadership-query.png)

### Deterministic Out-of-Scope Refusal

![Out-of-scope refusal when asked about Harvard University tuition](docs/screenshots/out-of-scope-refusal.png)

## Setup (Windows)

1. Install Python 3.11–3.13 and Ollama (`D:\Ollama\ollama.exe` in my local setup). Pull the required models:
   ```powershell
   ollama pull qwen3:4b-instruct
   ollama pull nomic-embed-text
   ```
   If your models live in a custom directory (such as `D:\Ollama\models`), start Ollama in PowerShell with:
   ```powershell
   $env:OLLAMA_MODELS = "D:\Ollama\models"
   D:\Ollama\ollama.exe serve
   ```
2. Clone the repository, create a virtual environment, and install dependencies:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
   ```
3. Copy `.env.example` to `.env` and update values if needed (set `LANGFUSE_ENABLED=true` plus your `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` to send traces to Langfuse Cloud):
   ```powershell
   copy .env.example .env
   ```
4. Build the persistent ChromaDB index from the nine PDFs:
   ```powershell
   .\.venv\Scripts\python.exe -m src.rag.ingest --reset
   ```
5. Run a query from the CLI or start the Streamlit UI:
   ```powershell
   .\.venv\Scripts\python.exe -m src.cli "What is the minimum GPA for undergraduate students at Cendara University?"
   .\.venv\Scripts\python.exe -m streamlit run src/app.py
   ```
6. Run the unit test suite and evaluation:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest
   .\.venv\Scripts\python.exe -m eval.run_eval --label final
   ```

## Commands

| Command | Purpose |
| --- | --- |
| `python -m src.rag.ingest --reset` | Rebuild chunks and Chroma index from the 9 PDFs (180 chunks) |
| `python -m src.cli "<question>"` | One-shot query from the CLI |
| `python -m streamlit run src/app.py` | Start the Streamlit demo UI (`http://localhost:8501`) |
| `python -m eval.run_eval --label final` | Run the 15-case local evaluation and write JSON + Markdown |
| `python -m eval.langfuse_run --label final` | Run the 15-case evaluation via Langfuse `campus-policy-rag-eval` |
| `python -m eval.run_extended` | Run extended battery and holdout question sets |
| `python -m pytest` | Run the unit test suite (59 tests) |
| `python -m ruff check .` | Run linter checks |
| `python scripts/fetch_data.py --verify` | Verify local PDFs against SHA-256 hashes in `data/source_manifest.json` |
| `python scripts/sync_langfuse_prompts.py` | Sync prompt templates to Langfuse Prompt Management |

*(On Windows without activating the virtual environment, prefix `python` with `.\.venv\Scripts\python.exe`.)*

## Repository Layout

```text
lovepreet-singh-rag-capstone/
├── README.md                 Problem statement, setup, screenshots, architecture, evaluation
├── .env.example              Template for Ollama, retrieval, and Langfuse settings
├── .gitignore                Excludes .venv, .env, caches, rebuilt DB/chunks, logs, PDF brief, and archives
├── LICENSE                   MIT license
├── pyproject.toml            Package metadata, dependencies, and console scripts
├── config/                   corpus.yaml (documents, hints, categories), scope.yaml (blocklist)
├── data/raw/pdf/             9 source PDFs (54 pages, tracked in Git)
├── data/sample_queries.json  Sample queries with expected behavior
├── data/source_manifest.json Pinned URLs, page counts, and SHA-256 hashes
├── data/processed/           chunks.jsonl and ingest_stats.json (rebuilt, gitignored)
├── data/chroma/              Persistent ChromaDB index (rebuilt, gitignored)
├── docs/
│   ├── architecture.md       System design, LangGraph flow, verification rules, retrieval details
│   ├── data_sources.md       Corpus provenance, disclosures, and model notes
│   ├── demo.md               10-minute demo walkthrough script
│   ├── langfuse_traces/      Exported Langfuse trace JSON files
│   └── screenshots/          Streamlit UI and citation/refusal screenshots
├── eval/
│   ├── dataset.json          15 ground-truth evaluation cases (11 in-scope, 4 refusal)
│   ├── hard_cases.json       3 hard conflicting-source / multi-criterion cases
│   ├── run_eval.py           Local evaluation runner writing JSON + Markdown reports
│   ├── langfuse_run.py       Langfuse Dataset experiment runner
│   ├── run_extended.py       Extended battery and holdout runner
│   ├── failure_case.md       Failure-to-fix write-up for summer1_adddrop and entrance_retake
│   ├── results/              Evaluation JSON and Markdown artifacts
│   └── extended/             Extended battery and holdout questions and results
├── scripts/                  fetch_data.py, sync_langfuse_prompts.py
├── src/app.py                Streamlit UI
├── src/config.py             Settings, build_llm (num_ctx=8192), build_embeddings, Langfuse CallbackHandler
├── src/prompts.py            Versioned filter, answer, and repair prompts
├── src/rag/ingest.py         PDF chunking and Chroma index build
├── src/rag/retriever.py      Metadata-filtered retrieval step
├── src/rag/graph.py          LangGraph orchestration calling scope, extract, retrieve, generate, verify, repair
├── src/rag/                  filters, scope, citations, corpus, text, pdf_parser
├── src/                      schemas, engine, observability, usage, cli
└── tests/                    pytest suite (59 unit tests)
```

## Evaluation

Artifacts in `eval/results/`: `baseline.*`, `final.*`, `final_qwen3_4b.*`, `final_instruct*.*`, `langfuse_final.*`, plus hard-case runs (`hard_baseline.*`, `hard_known.*`) and extended runs in `eval/extended/`.

- **Core evaluation (`qwen3:4b-instruct`, [`eval/results/final.md`](eval/results/final.md)):** **15/15 (100%)** — 11/11 in-scope, 11/11 exact citation matches, 11/11 fact checks, 4/4 out-of-syllabus refusals.
- **Langfuse Dataset run (`campus-policy-rag-eval`, [`eval/results/langfuse_final.md`](eval/results/langfuse_final.md)):** **15/15 (100%)**, logging `overall_pass`, `citation_exact`, `facts_correct`, and `refusal_correct` scores.
- **Known limits:** the 15 core cases were used during tuning; the 3-case hard set of conflicting-source and multi-criterion questions ([`eval/results/hard_known.md`](eval/results/hard_known.md)) still scores 0/3, and the deterministic verifier checks citation validity rather than full semantic faithfulness.

Failure details: [`eval/failure_case.md`](eval/failure_case.md).

## Observability & Token Tracking

- **Langfuse Cloud (optional):** when `LANGFUSE_ENABLED=true` and keys are set in `.env`, every query creates a `campus-policy-query` trace with `session_id`, tags (`campus-policy-rag`, `streamlit`, eval tags), nested observations (`scope-guard`, `metadata-filter-extraction`, `ollama-query-embedding`, `chroma-policy-retrieval`, `ChatOllama`, `citation-verifier`), and numeric trace scores (`refusal`, `repair_attempts`, `retrieval_top_score`, `citation_verified`).
- **Local JSON fallback:** every query writes a complete JSON trace to `logs/traces/` (`session_id`, tags, retrieval latency, top-k evidence, verification details, and `token_usage`).
- **Token counts vs. cost:** `src/usage.py` extracts `prompt_tokens`, `completion_tokens`, and `total_tokens` from `ChatOllama` responses into `RAGResult.token_usage` (shown in the UI diagnostics, CLI output, local traces, `eval/results/*.json`, and Langfuse root span metadata). Because inference runs locally on Ollama, actual API cost is \$0; Langfuse `GENERATION` spans do not automatically populate native `usage_details` or dollar `cost_details`.
- **Exported Langfuse traces:** [`docs/langfuse_traces/`](docs/langfuse_traces/) contains 4 exported trace JSON files. *(Langfuse web dashboard screenshots have not yet been added to `docs/langfuse_traces/`.)*

## Documentation

- [`docs/architecture.md`](docs/architecture.md)
- [`docs/data_sources.md`](docs/data_sources.md)
- [`docs/demo.md`](docs/demo.md) (10-minute demo script)

## License

MIT (see [`LICENSE`](LICENSE)).
