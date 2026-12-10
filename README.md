# Campus Policy & Exam Rules Q&A

Track: Standalone RAG (Metadata-Filtered RAG + deterministic citation
verification) — orchestration pattern: LangGraph; LLM: `qwen3:4b`.

Metadata-filtered RAG over the nine Cendara University PDFs, with a
LangGraph pipeline, deterministic citation verification, scope/refusal
guards, a Streamlit demo UI, evaluation artifacts, and Langfuse tracing
(optional, enabled with keys in `.env`).

Cendara University is a fictional institution in a synthetic public dataset
(`udayallu/RAG-Multi-Corpus`, MIT License). Only the PDF files are used as
ground truth; conflicting upstream CSV/Markdown facts are deliberately not
used.

## Author

Lovepreet Singh — B.Tech CSE, GNDEC Ludhiana 2023–2027 (Sabudh Foundation
Batch 17)

- GitHub: <https://github.com/Lovelydehar3>
- LinkedIn: <https://www.linkedin.com/in/lovepreet-singh-6200c8287>

## Stack

- Python >= 3.11, < 3.14
- LangChain, LangGraph, langchain-ollama, ChromaDB (persistent)
- Streamlit (demo UI), Langfuse (observability + evaluation datasets, optional)
- Ollama runtime: local `qwen3:4b` (coding/agent model) and `nomic-embed-text`
  (embeddings). Never a paid API at runtime.
- PyMuPDF for PDF parsing, pytest + ruff for development.

Runtime configuration comes from `.env` (see `.env.example`).

## Pipeline

LangGraph flow: `scope` → `extract` (metadata filters) → `retrieve`
(filtered Chroma search, top-k, score-margin fallback) → `generate`
(local Ollama LLM, evidence-grounded prompt) → `verify`
(deterministic citation check) → optional `repair` → `finalize`.

Properties:

- Questions are answered only from retrieved evidence.
- Every answer must carry verifiable citations in the format
  `[S#] filename, p. N, Section > ...`, built from chunk metadata.
- The verifier rejects unknown `[S#]`, wrong page/section/document
  mentions, and answers that misattribute facts; one repair attempt is
  allowed before the pipeline refuses.
- Out-of-syllabus questions (other institutions/domains, coding requests,
  refund questions whose refund policy lives in a non-indexed handbook) are
  refused deterministically via `config/scope.yaml`.

## Setup (Windows)

1. Install Python 3.11–3.13 and Ollama (`D:\Ollama\ollama.exe` in this
   environment). Pull the models first:
   `ollama pull qwen3:4b`
   `ollama pull nomic-embed-text`
   Models are stored in `D:\Ollama\models`; start the server with the model
   directory set: `OLLAMA_MODELS=D:\Ollama\models D:\Ollama\ollama.exe serve`
2. Clone/copy this repo, then:
   `python -m venv .venv`
   `.venv\Scripts\python.exe -m pip install -e ".[dev]"`
3. Copy `.env.example` to `.env` and adjust if needed (add Langfuse keys
   to enable cloud tracing).
4. Ingest the corpus (PDFs are already in `data/raw/pdf`):
   `python -m src.rag.ingest --reset`
5. Ask a question:
   `python -m src.cli "What is the minimum GPA for undergraduate students at Cendara University?"`
   or start the UI: `streamlit run src/app.py`
6. Run tests: `.venv\Scripts\pytest.exe`
7. Run the evaluation: `python -m eval.run_eval --label final`

## Commands

| Command | Purpose |
| --- | --- |
| `python -m src.rag.ingest --reset` | Rebuild chunks + Chroma index from the 9 PDFs |
| `python -m src.cli "<question>"` | One-shot query (CLI) |
| `streamlit run src/app.py` | Streamlit demo UI with examples and inspectable citations |
| `python -m eval.run_eval --label final` | Run the 15-case evaluation, write JSON + Markdown |
| `pytest` | Unit tests (41 tests) |
| `ruff check .` | Lint (clean) |
| `python scripts/sync_langfuse_prompts.py` | Sync prompt templates to Langfuse Prompt Management |

## Repository layout

```
app.py                 Backward-compatible launcher (runs src/app.py)
src/app.py             Streamlit UI
config/                corpus.yaml (documents, hints, categories), scope.yaml (blocklist)
data/raw/pdf/          9 source PDFs (inputs, not gitignored)
data/sample_queries.json   Sample queries with expected behavior
data/source_manifest.json
data/processed/        chunks.jsonl, ingest stats (rebuilt, gitignored)
data/chroma/           persistent ChromaDB (rebuilt, gitignored)
eval/                  dataset.json (15 ground-truth cases), cases.yaml (legacy), run_eval.py, results/
logs/traces/           local JSON trace fallbacks
scripts/               fetch_data.py, sync_langfuse_prompts.py
src/                   config, schemas, prompts, engine, graph, filters, retriever,
                       citations, scope, ingest, observability, usage
tests/                 pytest suite
docs/langfuse_traces/  Exported Langfuse trace JSON
```

## Evaluation

Artifacts in `eval/results/`: `baseline.*`, `fixcheck.*`, `fixcheck2.*`,
`fixcheck3.*`, `final.*`.

Final run: **15/15 (100%)** - 11/11 in-scope, 11/11 exact citation matches,
11/11 fact checks, 4/4 out-of-syllabus refusals.

Failure details: [`eval/failure_case.md`](eval/failure_case.md).

The evaluation dataset is `eval/dataset.json` (also mirrored from
`eval/cases.yaml`). When Langfuse keys are set, `eval/run_eval.py`
pushes the dataset (items + numeric scores: `overall_pass`,
`citation_exact`, `refusal_correct`, `facts_correct`) to the Langfuse
dataset `campus-policy-rag-eval`.

## Observability

- Langfuse: set `LANGFUSE_ENABLED=true` and add keys (free Hobby project);
  a Langfuse session ID is used for every query, plus tags
  (e.g. `campus-policy-rag`, `streamlit`).
- Local fallback: every query writes a JSON trace to `logs/traces/`
  (session id, tags, retrieval latency, top-k evidence, token usage).
- Exported Langfuse traces: [`docs/langfuse_traces/`](docs/langfuse_traces/).
- UI shows timing breakdown, retrieval inspector (filters, filter ladder,
  top-k chunks), verification result, and citation cards.

## Documentation

- [`docs/architecture.md`](docs/architecture.md)
- [`docs/data_sources.md`](docs/data_sources.md)
- [`docs/demo.md`](docs/demo.md) (10-minute demo script; the demo video is
  to be recorded by the user)
- [`docs/final_report.md`](docs/final_report.md) (completed vs manual Windows steps)

## License

MIT (see `LICENSE`).
