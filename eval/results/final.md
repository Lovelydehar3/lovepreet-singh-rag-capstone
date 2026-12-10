# Evaluation run: final

- Started: 2026-12-11T03:28:41+00:00
- Model: `qwen3:4b`
- Prompt: `campus-policy-rag-v1.0.0`
- Duration: 1218.6s
- Overall: **15/15** (100.0%)
- In-scope passed: 11/11
- Exact citation match: 11/11
- Facts present: 11/11
- Refusals correct: 4/4
- Latency: mean 79574 ms, median 57135 ms, max 198103 ms
- Tokens: 32225 total, 2148 mean/case

| Case | Kind | Result | Citation | Facts | Refusal | Time (s) | Top score |
| --- | --- | --- | --- | --- | --- | --- | --- |
| gpa_minimum | in-scope | PASS | yes | yes | yes | 18.1 | 0.846 |
| attendance_limit | in-scope | PASS | yes | yes | yes | 167.3 | 0.807 |
| spring_finals | in-scope | PASS | yes | yes | yes | 43.6 | 0.734 |
| summer1_adddrop | in-scope | PASS | yes | yes | yes | 60.8 | 0.759 |
| math_exam_pass | in-scope | PASS | yes | yes | yes | 124.4 | 0.674 |
| entrance_retake | in-scope | PASS | yes | yes | yes | 146.8 | 0.712 |
| cs130_prereq | in-scope | PASS | yes | yes | yes | 21.4 | 0.807 |
| cs401_capstone | in-scope | PASS | yes | yes | yes | 30.2 | 0.806 |
| international_insurance | in-scope | PASS | yes | yes | yes | 115.7 | 0.798 |
| undergrad_credit_load | in-scope | PASS | yes | yes | yes | 27.8 | 0.779 |
| presidential_scholarship | in-scope | PASS | yes | yes | yes | 85.9 | 0.653 |
| oos_football | refusal | PASS | yes | yes | yes | 48.4 | 0.494 |
| oos_capital | refusal | PASS | yes | yes | yes | 47.9 | 0.449 |
| oos_python | refusal | PASS | yes | yes | yes | 57.1 | 0.554 |
| oos_refund | refusal | PASS | yes | yes | yes | 198.1 | 0.710 |
