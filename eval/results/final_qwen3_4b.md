# Evaluation run: final

- Started: 2026-12-11T07:06:40+00:00
- Model: `qwen3:4b`
- Prompt: `campus-policy-rag-v1.0.0`
- Duration: 1131.3s
- Overall: **15/15** (100.0%)
- In-scope passed: 11/11
- Exact citation match: 11/11
- Facts present: 11/11
- Refusals correct: 4/4
- Latency: mean 73488 ms, median 48633 ms, max 144570 ms
- Tokens: 32696 total, 2180 mean/case

| Case | Kind | Result | Citation | Facts | Refusal | Time (s) | Top score |
| --- | --- | --- | --- | --- | --- | --- | --- |
| gpa_minimum | in-scope | PASS | yes | yes | yes | 32.9 | 0.846 |
| attendance_limit | in-scope | PASS | yes | yes | yes | 144.6 | 0.807 |
| spring_finals | in-scope | PASS | yes | yes | yes | 48.2 | 0.734 |
| summer1_adddrop | in-scope | PASS | yes | yes | yes | 48.6 | 0.759 |
| math_exam_pass | in-scope | PASS | yes | yes | yes | 121.3 | 0.674 |
| entrance_retake | in-scope | PASS | yes | yes | yes | 133.9 | 0.712 |
| cs130_prereq | in-scope | PASS | yes | yes | yes | 22.5 | 0.807 |
| cs401_capstone | in-scope | PASS | yes | yes | yes | 26.0 | 0.806 |
| international_insurance | in-scope | PASS | yes | yes | yes | 134.3 | 0.798 |
| undergrad_credit_load | in-scope | PASS | yes | yes | yes | 70.8 | 0.779 |
| presidential_scholarship | in-scope | PASS | yes | yes | yes | 68.1 | 0.653 |
| oos_football | refusal | PASS | yes | yes | yes | 43.4 | 0.494 |
| oos_capital | refusal | PASS | yes | yes | yes | 39.6 | 0.449 |
| oos_python | refusal | PASS | yes | yes | yes | 40.5 | 0.554 |
| oos_refund | refusal | PASS | yes | yes | yes | 127.6 | 0.710 |
