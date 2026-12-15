# Architecture

This document describes the design of the Campus Policy & Exam Rules Q&A
capstone: modules, pipeline flow, filtering strategy, citation
verification, and observability.

## Design goals

1. **Metadata-first filtering** - questions are turned into deterministic
   metadata filters (document ids, categories, sections) before retrieval.
2. **Evidence-grounded answers** - the LLM only sees retrieved chunks plus
   the question; it may not invent facts or citations.
3. **Deterministic verification** - every answer must pass a citation
   verifier before it is shown; unsupported claims cause refusal or a
   single repair pass.
4. **Deterministic refusal for out-of-syllabus questions** - the scope guard
   blocks other institutions/domains before retrieval.
5. **Inspectable results** - every query records filters, filter ladder,
   top-k evidence, timings, token usage, and verification details.

## Pipeline (LangGraph)

Nodes, in order:

```
scope -> extract -> retrieve -> generate -> verify -> [repair] -> finalize
```

`src/rag/graph.py` builds the graph with LangGraph. Entry points:

- `scope_node` - runs the deterministic scope guard (`src/rag/scope.py`).
  Blocked questions are refused before any retrieval.
- `extract_node` - runs the filter extractor (`src/rag/filters.py`). First
  deterministic rules are tried; if nothing matches, the local 4B model
  proposes a filter as JSON (validated against the catalog).
- `retrieve_node` - embeds the question with `nomic-embed-text` (Ollama)
  and queries persistent Chroma. Stage ladder: strictest metadata filter,
  then looser stages, then unfiltered. A stage is accepted only if its top
  similarity is at least `MIN_RELEVANCE` (default 0.32) and, for filtered
  stages, within `FILTER_SCORE_MARGIN` (0.03) of the unfiltered top score.
  The query embedding is computed once and reused across stages.
- `generate_node` - runs the evidence-grounded answer prompt (with the
  `/no_think` suffix to suppress thinking tokens) using the shared
  `build_llm()` (`num_predict=2000`, `num_ctx=8192`). Filter LLM fallback uses
  a smaller `num_predict=220` budget.
- `verify_node` - deterministic citation verification
  (`src/rag/citations.py`).
- `repair_node` - at most one repair attempt: the repair prompt asks the
  model to output only the corrected answer, with correct `[S#]`
  citations. The repaired answer is re-verified.
- `finalize_node` - assembles the `RAGResult`, computes timings, records
  trace/usage, and decides the final answer/refusal.

`src/engine.py` (`PolicyRAG.answer`) wires the graph and observabilities.

## Modules

| Module | Responsibility |
| --- | --- |
| `src/config.py` | Settings from env/`.env`; paths, models, limits. |
| `src/schemas.py` | Pydantic models: `RAGResult`, `RAGState`, chunks, citations, filter decisions, verification results. |
| `src/prompts.py` | Prompt templates (scope, filter, answer, repair); all end with `/no_think`. `PROMPT_VERSION = "campus-policy-rag-v1.0.0"`. |
| `src/rag/corpus.py` | Corpus config access: document registry, category rules, section catalog. |
| `src/rag/pdf_parser.py` | PyMuPDF-based parsing: page/section structure, `section_hints`, chunking (target 900 chars, overlap 150). |
| `src/rag/ingest.py` | Builds chunks.jsonl + persistent Chroma collection from the manifest; CLI `python -m src.rag.ingest --reset`. |
| `src/rag/filters.py` | Deterministic filter extraction (category/doc/section keyword rules), with an LLM JSON fallback. |
| `src/rag/retriever.py` | Chroma query, stage ladder, `FILTER_SCORE_MARGIN` relaxation, top-k selection. |
| `src/rag/citations.py` | Citation parsing (`[S#]`) and deterministic verification. |
| `src/rag/scope.py` | Scope guard using `config/scope.yaml` (blocked entities/patterns). |
| `src/rag/text.py` | Text normalization, heading normalization, reasoning-token stripping. |
| `src/engine.py` | `PolicyRAG` facade: runs the graph, timing/usage bookkeeping, result assembly. |
| `src/observability.py` | Langfuse callback handler (`CallbackHandler`) plus local JSON trace writer; session id + tags. |
| `src/usage.py` | Token usage extraction from LangChain messages. |
| `src/app.py` | Streamlit UI: ask a question, example buttons, citation cards, retrieval inspector, diagnostics. |
| `eval/run_eval.py` | Evaluation harness: 15 ground-truth cases, gates (refusal, citation exact match, facts), JSON/Markdown output. |
| `eval/langfuse_run.py` | Langfuse Dataset experiment runner pushing item/run scores to `campus-policy-rag-eval`. |

## Chunking and citations

- Chunks are page-bounded; each chunk records doc id, filename, page,
  section path (e.g. `Summer Sessions 2025 > Session I`), category,
  score, and text.
- Citation markers `[S#]` refer to chunk source ids (S1, S2, ...).
- The displayed citation format is assembled from chunk metadata:
  `[S#] filename, p. N, Section > ...`.
- The LLM is instructed to write only `[S#]` markers; page numbers,
  document names, and section names shown to the user are taken from the
  cited chunk metadata, never from the model.

## Verification rules (`verify_answer`)

A non-refusal answer passes only if:

1. Every `[S#]` marker is a known retrieved chunk id.
2. At least one citation exists.
3. Every paragraph (separated by blank lines) contains at least one
   `[S#]` citation.
4. Any page number mentioned in the answer belongs to a cited chunk.
5. Any section name mentioned in the answer belongs to a cited chunk.
6. Any document name mentioned in the answer belongs to a cited chunk.

A refusal-shaped answer (model says it cannot answer) passes with no
citations required. After one failed verification, the repair node gets
one chance; if it still fails, the case is refused.

## Refusal / scope rules

`config/scope.yaml` blocks questions mentioning other institutions
(GNDEC, IIT, NIT, MIT, universities, etc.) or unrelated domains
(weather, cricket score, fifa, world cup, stock price, bitcoin,
cryptocurrency, medical diagnosis, write code, python program, javascript,
movie recommendation, recipe, capital of, prime minister, president of).

In-domain traps (e.g. "tuition refund policy if a student drops a course
after the add/drop period") are not scope-blocked, but must be refused
because the refund policy lives in a handbook that is not indexed; the
scope guard alone does not catch them - retrieval produces no supporting
evidence and the pipeline refuses.

## Retrieval details

- Embedding model: `nomic-embed-text` via Ollama (`OllamaEmbeddings`).
- Persistent ChromaDB client; collection `campus_policy_v1`.
- `TOP_K=5` (result chunks kept), `FETCH_K=12` (candidates fetched per
  stage), `MIN_RELEVANCE=0.32`, `FILTER_SCORE_MARGIN=0.03`.
- Scores are converted from cosine distances (score = 1 - distance,
  clamped to [0, 1]).
- Filter stages (strictest to broadest): doc+category (or doc only),
  category only, then unfiltered. The first stage whose top score meets
  `MIN_RELEVANCE` and, when filtered, is within the margin of the
  unfiltered top score is used.

## Observability

- Langfuse (optional): `CallbackHandler` with a session id and tags; the
  UI passes `tags=["streamlit", "campus-policy-rag"]` and a session id.
- Local JSON fallback: `logs/traces/trace_<id>.json` with session id,
  tags, retrieval latency, top-k evidence, token usage, timings.
- `RAGResult` includes timings (filter, retrieval, generation, verification,
  total), token usage, repair attempts, filter stage/relaxation, and the
  verifier result.

## Evaluation

`eval/dataset.json` defines 15 cases: 11 in-scope (exact citation match and
required facts) and 4 out-of-syllabus (must refuse). `eval/hard_cases.json`
adds 3 conflicting-source and multi-criterion cases. `eval/run_eval.py`
writes JSON + Markdown per label in `eval/results/`, and
`eval/langfuse_run.py` runs the suite against the Langfuse dataset
`campus-policy-rag-eval`. See
[`eval/failure_case.md`](../eval/failure_case.md) for the failure write-up.
