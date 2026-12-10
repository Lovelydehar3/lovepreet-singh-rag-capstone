# Evaluation run: subset

- Started: 2026-12-10T08:29:53+00:00
- Model: `qwen3:4b`
- Prompt: `campus-policy-rag-v1.0.0`
- Duration: 59.6s
- Overall: **2/2** (100.0%)
- In-scope passed: 1/1
- Exact citation match: 1/1
- Facts present: 1/1
- Refusals correct: 1/1
- Latency: mean 29809 ms, median 29809 ms, max 33595 ms
- Tokens: 2527 total, 1264 mean/case

| Case | Kind | Result | Citation | Facts | Refusal | Time (s) | Top score |
| --- | --- | --- | --- | --- | --- | --- | --- |
| gpa_minimum | in-scope | PASS | yes | yes | yes | 26.0 | 0.846 |
| oos_refund | refusal | PASS | yes | yes | yes | 33.6 | 0.710 |
