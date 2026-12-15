# 10-minute demo script

A scripted walkthrough for recording my capstone demo video, aligned with the assignment deliverables. Timings are approximate (total ~10 minutes).

## 0:00 - 1:00 (1:00) - Problem statement & track overview

- Introduce the track and topic: Standalone RAG — **Campus Policy & Exam Rules Q&A** (`Metadata-Filtered RAG + Citation Verifier` in LangGraph).
- Explain the core problem: university handbooks and calendars contain exact numeric rules, deadlines, and prerequisites where hallucinated pages or ungrounded answers are unacceptable.
- State the dataset disclosure: nine Cendara University PDFs (54 pages) from `udayallu/RAG-Multi-Corpus` (MIT License). Cendara University is a fictional synthetic corpus; conflicting upstream CSV/Markdown files are excluded.

## 1:00 - 3:00 (2:00) - Repository walkthrough & clean ingestion

- Walk through `README.md`, `.env.example` (local Ollama `qwen3:4b-instruct` with `num_ctx=8192`, `nomic-embed-text`, optional Langfuse), `config/corpus.yaml`, and `config/scope.yaml`.
- Run clean ingestion:
  `.\.venv\Scripts\python.exe -m src.rag.ingest --reset`
- Show `data/processed/ingest_stats.json` and `data/chroma/`: 9 PDFs, 54 pages, 180 page-bounded chunks.

## 3:00 - 5:30 (2:30) - Live Streamlit UI run

Start the UI: `.\.venv\Scripts\python.exe -m streamlit run src/app.py`.

1. Ask *"What is the minimum GPA for undergraduate students?"* — show the grounded answer (`2.0 [S1]`) and the verified citation card (`student_handbook.pdf`, Page 2, `Academic Policies > Academic Standards`).
2. Ask *"What are the prerequisites and credit hours for CS290?"* — show cross-document filtering into the Computer Science catalog.
3. Ask *"What is the tuition fee at Harvard University?"* (or the refund trap *"Can I get a refund after dropping a course?"*) — demonstrate deterministic refusal when the institution or policy is outside the nine indexed PDFs.
4. Expand **Retrieval inspector** to show the filter stage, filter ladder, top-k similarity table, and deterministic verifier output.

## 5:30 - 7:30 (2:00) - Evaluation & failure-to-fix post-mortem

- Run a quick CLI check:
  `.\.venv\Scripts\python.exe -m src.cli "How many retakes are allowed for an entrance exam?"`
- Show `eval/results/final.md` and `eval/results/langfuse_final.md`: **15/15 (100%)** — 11/11 in-scope exact citation matches and fact checks, 4/4 out-of-syllabus refusals.
- Walk through [`eval/failure_case.md`](../eval/failure_case.md):
  1. `summer1_adddrop` baseline failure (metadata filter excluded `academic_calendar.pdf`; score rose from `0.6726` to `0.7591` after adding calendar cues and `FILTER_SCORE_MARGIN = 0.03` fallback).
  2. `entrance_retake` citation verification failure (fixed by tightening the repair prompt, appending `/no_think`, and setting `num_predict=2000`).
- Mention the honest limit in `eval/results/hard_known.md` (0/3 on conflicting-source hard cases).

## 7:30 - 10:00 (2:30) - Langfuse trace walkthrough & wrap-up

- Open the `Langfuse trace` link shown beneath a UI query (or `https://cloud.langfuse.com`) and walk through the trace tree (`campus-policy-query` -> `scope-guard`, `metadata-filter-extraction`, `ollama-query-embedding`, `chroma-policy-retrieval`, `ChatOllama`, `citation-verifier`), `session_id` grouping, tags, latency, and trace scores (`refusal`, `repair_attempts`, `retrieval_top_score`, `citation_verified`).
- Show the Langfuse dataset `campus-policy-rag-eval` and exported JSON traces in [`docs/langfuse_traces/`](langfuse_traces/).
- Mention token tracking (`prompt_tokens`, `completion_tokens`, `total_tokens` in UI, local JSON traces in `logs/traces/`, and Langfuse span metadata) and note that local Ollama inference has \$0 API cost.
