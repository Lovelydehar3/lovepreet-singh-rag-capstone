# Failure case write-up

This document records the real failures observed during development and how
each was fixed. All numbers come from the JSON/Markdown artifacts in
`eval/results/` (baseline, fixcheck, fixcheck2, fixcheck3, final).

## Summary table

| Case | Baseline | After fix | Root cause | Fix |
| --- | --- | --- | --- | --- |
| `summer1_adddrop` | FAIL (0/1) | PASS (1/1) | Metadata filter dropped the `academic_calendar` document for Summer Session I add/drop questions | Calendar cues in filters + score-margin fallback in retriever |
| `entrance_retake` | PASS (baseline) | FAIL (0/1) after prompt edits | Draft answer had paragraphs without `[S#]` citations; deterministic verification refused | Repair prompt rewritten to output only the corrected answer |
| `entrance_retake` (after repair prompt fix) | FAIL (0/1) | PASS (1/1) | Same as above | `/no_think` appended to all prompts, `num_predict=2000` on the repair path |

Final full evaluation: **15/15 (100%)** - 11/11 in-scope, 11/11 exact
citation matches, 4/4 out-of-syllabus refusals.

## Case 1: summer1_adddrop (baseline failure)

Question: "What is the last day to add or drop a course in Summer Session I 2025?"

Baseline result: FAIL (0/1).

- Pipeline refused an in-scope question.
- Missing exact citation `academic_calendar.pdf` p2
  (`Summer Sessions 2025 > Session I`); got: none.
- Missing required fact: `may 29`.

Baseline record details:

- `filter_stage: category`, `filter_relaxed: false`.
- Filter decision: categories `["enrollment"]` only, rationale
  "category keywords: enrollment" (confidence 0.57).
- Retrieval top score: **0.6726** (top evidence chunk: `enrollment_process.pdf`
  p3, "Schedule Changes: Add/Drop, Withdrawal, and Modification Procedures
  > 1. Add/Drop Period").
- The filtered set therefore excluded `academic_calendar.pdf`, whose p2
  "Summer Sessions 2025 > Session I" section is the only place the Summer
  Session I add/drop deadline is stated.

Root cause: the deterministic metadata filters did not recognize summer
session wording ("Summer Sessions 2025", "Session I", "Session II", add/drop
deadline cues). The question contains "add or drop", which matched the
`enrollment` category, so the calendar document was filtered out even though
the answer lives in the academic calendar.

Fixes applied:

1. `src/rag/filters.py` - added calendar cues (summer session names,
   session I/II, add/drop deadline wording) so questions about Summer
   Session I 2025 also match the `academic_calendar` document.
2. `src/rag/retriever.py` - added a score-margin fallback
   (`FILTER_SCORE_MARGIN = 0.03`): if the best filtered top score is more
   than the margin below the best unfiltered top score, retrieval is
   re-run without the metadata filters (filter stage becomes
   `relaxed`).

After the fix (fixcheck run, single case):

- Filter decision: categories `["academic_calendar", "enrollment"]`.
- Retrieval top score: **0.7591** (top evidence chunk: `academic_calendar.pdf`
  p2, `Summer Sessions 2025 > Session I`).
- Exact citation matched: `academic_calendar.pdf` p2
  (`Summer Sessions 2025 > Session I`).
- Required fact `may 29` present; case PASS (1/1).

Score movement: top score went from 0.6726 (baseline, wrong filtered set)
to 0.7591 (after the filter fix).

## Case 2: entrance_retake (citation verification failure)

Question: "How many retakes are allowed for an entrance exam?"

Facts required: one of "one exam retake", "one retake", "single retake".
Expected citation: `entrance_exam_guidelines.pdf` p3
(`Scoring and Results`).

Baseline result: PASS (top score 0.712) - the answer was correct and cited.

Then, after prompt-hardening changes (appending `/no_think` to all prompt
templates and rewriting the repair prompt), a single-case check (fixcheck2)
reported FAIL (0/1):

- The draft answer had several paragraphs without any `[S#]`
  citation.
- The deterministic verifier refused the answer after one repair attempt
  (paragraphs 1, 3, 10, 12, 15, 16, 18, 21, 23, 25, 26, 28, 29, 30, 31, 32,
  34, 36, 37, 39, 41, 43 had no `[S#]`).
- Missing exact citation `entrance_exam_guidelines.pdf` p3
  (`Scoring and Results`); got: none.
- None of the required facts appeared.

Root cause: the first-pass draft answer omitted per-paragraph citations, and
the repair prompt (written earlier) allowed meta-commentary ("The answer is
correct...") in addition to the corrected answer, so the re-verified answer
still failed.

Fix: rewrote the repair system/user prompts to output only the corrected
answer (no meta-commentary), appended `/no_think` to every prompt template,
and raised `num_predict` to 2000 on the repair path in the LangGraph nodes.

After the fix (fixcheck3, single case): PASS (1/1) - top score 0.712,
exact citation matched, required facts present.

## Final evaluation

The full 15-case evaluation (11 in-scope + 4 out-of-syllabus) passes:
15/15 overall, 11/11 in-scope, 11/11 exact citation matches,
4/4 refusals.
