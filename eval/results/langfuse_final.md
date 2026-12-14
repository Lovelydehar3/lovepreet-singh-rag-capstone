# Evaluation run: final

- Started: 2026-12-14T04:51:08+00:00
- Model: `qwen3:4b-instruct`
- Prompt: `campus-policy-rag-v1.0.0`
- Duration: 123.4s
- Overall: **15/15** (100.0%)
- In-scope passed: 11/11
- Exact citation match: 11/11
- Facts present: 11/11
- Refusals correct: 4/4
- Latency: mean 7338 ms, median 2716 ms, max 23451 ms
- Tokens: 20626 total, 1375 mean/case

| Case | Kind | Result | Citation | Facts | Refusal | Time (s) | Top score |
| --- | --- | --- | --- | --- | --- | --- | --- |
| gpa_minimum | in-scope | PASS | yes | yes | yes | 2.7 | 0.846 |
| attendance_limit | in-scope | PASS | yes | yes | yes | 1.5 | 0.807 |
| spring_finals | in-scope | PASS | yes | yes | yes | 2.3 | 0.693 |
| summer1_adddrop | in-scope | PASS | yes | yes | yes | 2.2 | 0.762 |
| math_exam_pass | in-scope | PASS | yes | yes | yes | 23.5 | 0.674 |
| entrance_retake | in-scope | PASS | yes | yes | yes | 4.1 | 0.712 |
| cs130_prereq | in-scope | PASS | yes | yes | yes | 1.5 | 0.807 |
| cs401_capstone | in-scope | PASS | yes | yes | yes | 1.9 | 0.806 |
| international_insurance | in-scope | PASS | yes | yes | yes | 1.7 | 0.798 |
| undergrad_credit_load | in-scope | PASS | yes | yes | yes | 4.1 | 0.779 |
| presidential_scholarship | in-scope | PASS | yes | yes | yes | 1.5 | 0.653 |
| oos_football | refusal | PASS | yes | yes | yes | 21.6 | 0.494 |
| oos_capital | refusal | PASS | yes | yes | yes | 20.5 | 0.449 |
| oos_python | refusal | PASS | yes | yes | yes | 16.6 | 0.554 |
| oos_refund | refusal | PASS | yes | yes | yes | 4.2 | 0.710 |
