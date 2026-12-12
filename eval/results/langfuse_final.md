# Evaluation run: final

- Started: 2026-12-12T11:18:45+00:00
- Model: `qwen3:4b`
- Prompt: `campus-policy-rag-v1.0.0`
- Duration: 1897.0s
- Overall: **15/15** (100.0%)
- In-scope passed: 11/11
- Exact citation match: 11/11
- Facts present: 11/11
- Refusals correct: 4/4
- Latency: mean 124906 ms, median 122083 ms, max 423127 ms
- Tokens: 37248 total, 2483 mean/case

| Case | Kind | Result | Citation | Facts | Refusal | Time (s) | Top score |
| --- | --- | --- | --- | --- | --- | --- | --- |
| gpa_minimum | in-scope | PASS | yes | yes | yes | 163.7 | 0.846 |
| attendance_limit | in-scope | PASS | yes | yes | yes | 206.5 | 0.807 |
| spring_finals | in-scope | PASS | yes | yes | yes | 423.1 | 0.734 |
| summer1_adddrop | in-scope | PASS | yes | yes | yes | 74.1 | 0.759 |
| math_exam_pass | in-scope | PASS | yes | yes | yes | 125.7 | 0.674 |
| entrance_retake | in-scope | PASS | yes | yes | yes | 149.5 | 0.712 |
| cs130_prereq | in-scope | PASS | yes | yes | yes | 177.0 | 0.807 |
| cs401_capstone | in-scope | PASS | yes | yes | yes | 27.5 | 0.806 |
| international_insurance | in-scope | PASS | yes | yes | yes | 148.5 | 0.798 |
| undergrad_credit_load | in-scope | PASS | yes | yes | yes | 22.0 | 0.779 |
| presidential_scholarship | in-scope | PASS | yes | yes | yes | 109.3 | 0.653 |
| oos_football | refusal | PASS | yes | yes | yes | 48.1 | 0.494 |
| oos_capital | refusal | PASS | yes | yes | yes | 40.8 | 0.449 |
| oos_python | refusal | PASS | yes | yes | yes | 35.8 | 0.554 |
| oos_refund | refusal | PASS | yes | yes | yes | 122.1 | 0.710 |
