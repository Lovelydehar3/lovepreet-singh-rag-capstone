# Architecture

This document describes how the Campus Policy & Exam Rules Q&A system is built: ingestion, the question pipeline, citation checking and observability.

## Design goals

1. **Metadata first.** The question is turned into document, category and section filters before the vector search.
2. **Grounded answers.** The model sees only the retrieved chunks and the question.
3. **Deterministic checks.** Every answer passes a citation verifier before it is shown. If it fails once, one repair attempt is allowed, then the system refuses.
4. **Deterministic refusal** for other institutions, unrelated topics and prompt injection, before any retrieval.
5. **Inspectable results.** Each query records filters, the filter stage, the top-k chunks, rescued chunks, timings, token usage and the verification result.

## Ingestion (`python -m src.rag.ingest --reset`)

1. `src/rag/pdf_parser.py` reads the nine PDFs with PyMuPDF and builds pages, section paths (for example `Summer Sessions 2025 > Session I`) and chunks (target 900 characters, overlap 150). Each chunk keeps document id, file name, page, section path and category.
2. Fixes that matter for answers: tables with a `Date | Event` header (academic calendar) are rewritten as `Event: Date` lines and an entry is never split between chunks; the unreadable `U+FFFF` glyph in `financial_aid.pdf` is replaced by `>=`; the page-footer cleanup removes only a standalone page-number line, never a value such as `Credit Hours: 3`.
3. `src/rag/ingest.py` embeds the chunks with `nomic-embed-text` (Ollama) and stores them in a persistent Chroma collection (`campus_policy_v1`), plus `data/processed/chunks.jsonl`. At the moment this gives 54 pages and 180 chunks.

## Question pipeline (LangGraph, `src/rag/graph.py`)

```
scope -> extract -> retrieve -> generate -> verify -> [repair] -> finalize
```

- **scope** (`src/rag/scope.py`, `config/scope.yaml`): blocks other institutions, unrelated domains and injection phrases such as "ignore all previous instructions" or "system prompt". A blocked question returns in milliseconds.
- **extract** (`src/rag/filters.py`): keyword rules choose document, category and section filters. If no rule matches, the local model proposes a JSON filter that is validated against the catalog.
- **retrieve** (`src/rag/retriever.py`): embeds the question once and queries Chroma through a ladder of stages (document and category, category only, no filter). A filtered stage is accepted only if its best score is at least `MIN_RELEVANCE` (0.32) and within `FILTER_SCORE_MARGIN` (0.03) of the best unfiltered score. After a stage is chosen, the global rescue takes the unfiltered top 3 and adds every chunk that scores above `MIN_RELEVANCE` and above the weakest selected chunk, so the final evidence is still `TOP_K` = 5 chunks (`FETCH_K` = 12 candidates per stage). Rescued chunks are recorded in the trace.
- **generate**: the answer prompt tells the model to use only the numbered evidence and to write `[S#]` markers. Thinking tokens are suppressed with `/no_think`.
- **verify** (`src/rag/citations.py`): see below.
- **repair**: one attempt, the prompt asks for only the corrected answer with correct `[S#]` markers. The result is verified again.
- **finalize**: builds the result, the citation cards and the timings, or the refusal text with the reason.

`src/config.py` builds the Ollama chat model (`num_ctx=8192`), the embeddings and the shared Langfuse `CallbackHandler`. `src/engine.py` (`PolicyRAG.answer`) runs the graph and does the bookkeeping for the UI, the CLI and the evaluation scripts.

## Citations

- The model writes only `[S1]`, `[S2]`, and so on.
- The text shown to the reader (`[S1] file.pdf, p. 3, Section > Subsection`) is built from the chunk metadata, never from the model output.

### Verification rules (`verify_answer`)

A normal answer passes only if:

1. every `[S#]` is a retrieved chunk id,
2. there is at least one citation,
3. every paragraph has at least one `[S#]`,
4. every page number in the answer belongs to a cited chunk,
5. every document name in the answer belongs to a cited chunk,
6. every section name in the answer appears in the section metadata or in the text of a cited chunk.

An answer that says it cannot answer is accepted without citations. After one failed verification the repair step runs once, and then the question is refused with the reason.

The verifier checks that citations are valid. It does not check that every fact in a sentence is true, so a cited sentence can still contain a wrong detail.

## Prompts

`src/prompts.py` holds the filter, answer and repair prompts. `PROMPT_VERSION` is `campus-policy-rag-v1.0.0`. `scripts/sync_langfuse_prompts.py` creates a new Langfuse version when the text changes and labels it `production`, so Prompt Management always matches the code.

## Observability

- `src/observability.py` creates the Langfuse `CallbackHandler` with a `session_id` and tags. The UI uses tags such as `streamlit` and `campus-policy-rag`, evaluation runs use the run label.
- Each trace has the scope check, the filter decision, a retriever span with the top-k chunks and scores, the generation, the verification, token counts and latency per step, and the rescued chunks.
- A JSON copy of every trace is written to `logs/traces/` (ignored by git).

## Evaluation

- `eval/dataset.json` has 15 cases (11 in-scope, 4 refusals). `eval/run_eval.py` scores them and writes `eval/results/<label>.json` and `.md`. `eval/langfuse_run.py` runs them as a Langfuse Dataset run with the same scores.
- `eval/hard_cases.json` keeps three cases that fail on 4B models.
- `eval/run_extended.py` runs the question sets in `eval/extended/` (58 and 32 questions, hand graded).
- `tests/` has 59 unit tests that need no model (parser, filters, retriever with fixed scores, verifier, scope guard, evaluation harness, traces).
