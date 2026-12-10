# 10-minute demo script

A scripted walkthrough for demonstrating the capstone. Timings are
approximate; total ~10 minutes.

## 0:00 - 0:30 (30s) - Intro

- Say: "This system answers Cendara University policy questions from nine
  indexed PDFs, with metadata filtering, deterministic citation
  verification, and scope refusals."
- Open `README.md` / `docs/architecture.md` briefly.

## 0:30 - 3:00 (2:30) - Setup and ingestion

- Show `.env.example` -> `.env`, then:
  `python -m src.rag.ingest --reset`
- Show `data/processed/ingest_stats.json` and the Chroma index location
  (`data/chroma/`). Mention: 9 PDFs, 54 pages, 181 chunks.

## 3:00 - 5:30 (2:30) - Streamlit UI demo

Start the app: `streamlit run src/app.py`.

1. (0:30) Ask the example "What is the minimum GPA for undergraduate
   students?" - show the answer and the citation card
   (`student_handbook.pdf`, p. 2, "Academic Policies > Academic Standards").
2. (0:30) Ask "What is the annual cost of the Student Health Insurance
   Plan for international students?" - citation
   (`international_student_guide.pdf`, p. 5, "5. Health, Wellness, and
   Safety > Health Insurance").
3. (0:30) Ask the refund trap
   "What is the tuition refund policy if a student drops a course after
   the add/drop period?" - the system refuses because the refund policy
   is not in the index.
4. (0:30) Show the "Retrieval inspector" expander: filter stage, filter
   ladder (stage -> top score), top-k chunks table, and verifier result.

## 5:30 - 7:00 (1:30) - CLI + evaluation

- CLI one-shot:
  `python -m src.cli "How many retakes are allowed for an entrance exam?"`
- Run the evaluation:
  `python -m eval.run_eval --label final`
- Show `eval/results/final.md`: 15/15 pass (11/11 in-scope citations,
  4/4 refusals).

## 7:00 - 8:30 (1:30) - Failure story

- Open `eval/failure_case.md`: summer1_adddrop baseline failure (top score
  0.6726 -> 0.7591 after calendar cues + score-margin relaxation) and the
  entrance_retake repair-prompt fix.

## 8:30 - 10:00 (1:30) - Observability and closing

- Mention Langfuse (optional, keys in `.env`) and the local JSON traces in
  `logs/traces/`.
- Show the trace files / Langfuse session id grouping.
- State scope constraints: only the nine PDFs; Cendara University is
  fictional/synthetic; no paid APIs; the coding model (DeepSeek) was used
  only for development assistance, never at runtime.

Total: ~10 minutes.
