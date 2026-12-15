# Evaluation run: final_instruct

- Started: 2026-12-13T09:30:40+00:00
- Model: `qwen3:4b-instruct`
- Prompt: `campus-policy-rag-v1.0.0`
- Duration: 133.5s
- Overall: **14/15** (93.3%)
- In-scope passed: 10/11
- Exact citation match: 11/11
- Facts present: 10/11
- Refusals correct: 4/4
- Latency: mean 7902 ms, median 2448 ms, max 23643 ms
- Tokens: 20414 total, 1361 mean/case

| Case | Kind | Result | Citation | Facts | Refusal | Time (s) | Top score |
| --- | --- | --- | --- | --- | --- | --- | --- |
| gpa_minimum | in-scope | PASS | yes | yes | yes | 2.4 | 0.846 |
| attendance_limit | in-scope | PASS | yes | yes | yes | 1.7 | 0.807 |
| spring_finals | in-scope | FAIL | yes | no | yes | 2.4 | 0.734 |
| summer1_adddrop | in-scope | PASS | yes | yes | yes | 2.4 | 0.759 |
| math_exam_pass | in-scope | PASS | yes | yes | yes | 23.6 | 0.674 |
| entrance_retake | in-scope | PASS | yes | yes | yes | 3.7 | 0.712 |
| cs130_prereq | in-scope | PASS | yes | yes | yes | 1.6 | 0.807 |
| cs401_capstone | in-scope | PASS | yes | yes | yes | 1.9 | 0.806 |
| international_insurance | in-scope | PASS | yes | yes | yes | 1.8 | 0.798 |
| undergrad_credit_load | in-scope | PASS | yes | yes | yes | 11.5 | 0.779 |
| presidential_scholarship | in-scope | PASS | yes | yes | yes | 1.7 | 0.653 |
| oos_football | refusal | PASS | yes | yes | yes | 22.2 | 0.494 |
| oos_capital | refusal | PASS | yes | yes | yes | 16.8 | 0.449 |
| oos_python | refusal | PASS | yes | yes | yes | 20.4 | 0.554 |
| oos_refund | refusal | PASS | yes | yes | yes | 4.4 | 0.710 |

## Failures

### spring_finals

Question: When are the Spring 2025 final examinations?

Answer: The Spring 2025 final examinations are on May 8, 2025 [S1][S2].

- Missing required facts: ['may 2']

