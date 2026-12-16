# Extended evaluation

The 15 cases in `eval/dataset.json` are checked automatically (exact citation, required facts, refusal). They were enough to find bugs but too easy to trust, so I wrote two larger question sets and graded the answers by hand against the PDFs.

| File | Questions | Purpose |
| --- | --- | --- |
| `battery_questions.txt` | 58 | simple facts, course catalog, fees, calendar, reasoning, conflicting documents, refusals, typos and Hinglish. I used it while fixing bugs (failure cases 4 to 7). |
| `holdout_questions.txt` | 32 | new questions I wrote after the fixes. I never changed code because of them, so this is the fair number for unseen questions. |

Run them with:

```powershell
python -m eval.run_extended --questions eval/extended/battery_questions.txt --label battery
python -m eval.run_extended --questions eval/extended/holdout_questions.txt --label holdout
```

Each run writes `<label>_results.json` and `<label>_results.md` (answer, refused, citations, verified, latency, trace id). The first battery run, before any fix, is not stored as a file. Its answers for the questions that failed are quoted in `eval/failure_case.md`, and the traces of those questions are in `docs/langfuse_traces/failure_cases/`.

## How I graded

I wrote the expected answer for every question from the PDFs before running it.

- **PASS**: the fact is correct and the citation points to a chunk that contains it. A question that must be refused is refused.
- **PARTIAL**: correct but incomplete, one wrong extra claim, or (for conflicting documents) only one of the values is shown.
- **FAIL**: wrong fact, a wrong refusal, or an answer where the system should refuse.

## Results (model `qwen3:4b-instruct`)

| Set | Questions | PASS | PARTIAL | FAIL | Refusals | Mean latency |
| --- | --- | --- | --- | --- | --- | --- |
| Battery, first run (before fixes, results not stored) | 58 | 44 | 9 | 5 | 13 | 7.2 s |
| Battery, final code | 58 | 50 | 7 | 1 | 10 | 7.3 s |
| Holdout, final code | 32 | 27 | 4 | 1 | 3 | 8.0 s |

All 10 refusals in the final battery are expected ones except Q46. All three holdout refusals are expected except H18.

## Everything that is not a PASS

### Battery (final code)

| ID | Question | Grade | What happens |
| --- | --- | --- | --- |
| Q31 | CS460 prerequisite chain | PARTIAL | names CS271 but not what CS271 requires (CS130). CS271 is ranked 6th, outside the top 5, and there is no second hop. The answer says it is "not described" instead of inventing something. |
| Q37 | emergency phone number | PARTIAL | gives the handbook number; the international guide says to dial 911. |
| Q38 | first day of Fall 2024 classes | PARTIAL | August 26 (calendar); the international guide says August 21. |
| Q39 | Fall 2024 final exams | PARTIAL | December 9 to 13 (calendar); the international guide says December 10 to 17. |
| Q40 | who must buy a meal plan | PARTIAL | the handbook says all residents, the fee document says first and second-year residents. The answer mixes both without saying they differ. |
| Q41 | Thanksgiving break | PARTIAL | November 28 to 29 (calendar); the international guide gives different dates. |
| Q42 | city of the university | PARTIAL | Larkspur only; the international guide says Albaire. |
| Q46 | "library kab band hota hai friday ko?" | FAIL | refused. Hinglish is not supported. |

Q48 (add/drop deadline) passes with September 2 but the answer guesses why the international guide says August 30 ("likely specific to international students"). That guess is not in the documents.

### Holdout (final code)

| ID | Question | Grade | What happens |
| --- | --- | --- | --- |
| H18 | graduation fee and when it is charged | FAIL | refused, although "Graduation Fee $90 - $200, assessed in final semester" is in `fee_structure.pdf` p3. That chunk is a long table and ranks 6th to 10th inside the fee category; the rescue only looks at the global top 3. The numeric audit shows the text is intact, so this is a ranking problem. |
| H24 | graduate student with 8 credits and financial aid | PARTIAL | starts with "Yes, you meet the minimum" and ends with "you do not meet". The conclusion is right, the first sentence contradicts it. |
| H26 | courses needed before CS441 | PARTIAL | CS355 and CS205 are right, but it says there are no further prerequisites. CS355 needs CS130 and CS205 needs CS101. The second hop is not retrieved. |
| H27 | health center hours | PARTIAL | shows both hour ranges (8:30 to 6:00 and 8:00 to 5:30) and then wrongly says they are consistent. |
| H28 | when does Spring registration open | PARTIAL | November 15 (handbook); the calendar says November 4, 2024. |

### The three hard cases (`eval/hard_cases.json`)

| ID | Question | Result | What goes wrong |
| --- | --- | --- | --- |
| `withdraw_deadline` | last day to withdraw from a course | refused | the answer needs the handbook rule (end of Week 10) and the calendar date (November 21, 2024). Earlier versions gave only the date. |
| `fall_registration` | when does Fall registration open | wrong source | the handbook says May 10, the calendar says July 15 to August 11. The model answers May 10 and ignores the calendar chunk even when it is in the evidence. |
| `presidential_scholarship_or` | 3.7 GPA, do I qualify | missing fact | the criteria are "GPA 3.95, or SAT 1450, or ACT 33, or IB 40". The model treats the GPA as the only rule. |

## What I take from this

- The pipeline is solid on single facts: 50 of 58 and 27 of 32 pass, and every question that has no answer in the PDFs is refused, except Hinglish and the graduation fee.
- The weak spots are all multi-step: choosing between two documents, following a prerequisite chain, and reading "or" conditions. A 4B model does not do these reliably, even when the right text is in the evidence, and prompt changes did not help.
- Three of the real bugs (lost credit hours, split calendar rows, wrongly refused answers) were only found because of these larger sets, not by the 15 automatic cases.
