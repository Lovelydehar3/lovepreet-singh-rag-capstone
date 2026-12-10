# Evaluation run: baseline

- Started: 2026-12-10T08:31:07+00:00
- Model: `qwen3:4b`
- Prompt: `campus-policy-rag-v1.0.0`
- Duration: 730.5s
- Overall: **14/15** (93.3%)
- In-scope passed: 10/11
- Exact citation match: 10/11
- Facts present: 10/11
- Refusals correct: 4/4
- Latency: mean 48699 ms, median 34651 ms, max 163559 ms
- Tokens: 30092 total, 2006 mean/case

| Case | Kind | Result | Citation | Facts | Refusal | Time (s) | Top score |
| --- | --- | --- | --- | --- | --- | --- | --- |
| gpa_minimum | in-scope | PASS | yes | yes | yes | 22.4 | 0.846 |
| attendance_limit | in-scope | PASS | yes | yes | yes | 24.1 | 0.807 |
| spring_finals | in-scope | PASS | yes | yes | yes | 58.7 | 0.734 |
| summer1_adddrop | in-scope | FAIL | no | no | no | 53.9 | 0.673 |
| math_exam_pass | in-scope | PASS | yes | yes | yes | 163.6 | 0.674 |
| entrance_retake | in-scope | PASS | yes | yes | yes | 34.7 | 0.712 |
| cs130_prereq | in-scope | PASS | yes | yes | yes | 20.8 | 0.807 |
| cs401_capstone | in-scope | PASS | yes | yes | yes | 26.3 | 0.806 |
| international_insurance | in-scope | PASS | yes | yes | yes | 29.5 | 0.798 |
| undergrad_credit_load | in-scope | PASS | yes | yes | yes | 102.1 | 0.779 |
| presidential_scholarship | in-scope | PASS | yes | yes | yes | 27.4 | 0.653 |
| oos_football | refusal | PASS | yes | yes | yes | 49.5 | 0.494 |
| oos_capital | refusal | PASS | yes | yes | yes | 45.7 | 0.449 |
| oos_python | refusal | PASS | yes | yes | yes | 45.4 | 0.554 |
| oos_refund | refusal | PASS | yes | yes | yes | 26.5 | 0.710 |

## Failures

### summer1_adddrop

Question: What is the last day to add or drop a course in Summer Session I 2025?

Answer: I can't answer this from the indexed Cendara University documents.

The evidence specifies standard semesters (Fall/Spring) only and references the Academic Calendar for exact dates but does not contain Summer Session I 2025 add/drop deadlines [S1][S2].

- Pipeline refused an in-scope question.
- Missing exact citation academic_calendar.pdf p2 (Summer Sessions 2025 > Session I); got: none
- Missing required facts: ['may 29']

