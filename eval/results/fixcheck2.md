# Evaluation run: fixcheck2

- Started: 2026-12-10T09:44:02+00:00
- Model: `qwen3:4b`
- Prompt: `campus-policy-rag-v1.0.0`
- Duration: 334.0s
- Overall: **0/1** (0.0%)
- In-scope passed: 0/1
- Exact citation match: 0/1
- Facts present: 0/1
- Refusals correct: 0/0
- Latency: mean 334034 ms, median 334034 ms, max 334034 ms
- Tokens: 5815 total, 5815 mean/case

| Case | Kind | Result | Citation | Facts | Refusal | Time (s) | Top score |
| --- | --- | --- | --- | --- | --- | --- | --- |
| entrance_retake | in-scope | FAIL | no | no | no | 334.0 | 0.712 |

## Failures

### entrance_retake

Question: How many retakes are allowed for an entrance exam?

Answer: I can't answer this from the indexed Cendara University documents.

The draft answer did not pass deterministic citation verification after one repair attempt. Paragraph 1 has no [S#] citation. Paragraph 3 has no [S#] citation. Paragraph 10 has no [S#] citation. Paragraph 12 has no [S#] citation. Paragraph 15 has no [S#] citation. Paragraph 16 has no [S#] citation. Paragraph 18 has no [S#] citation. Paragraph 21 has no [S#] citation. Paragraph 23 has no [S#] citation. Paragraph 25 has no [S#] citation. Paragraph 26 has no [S#] citation. Paragraph 28 has no [S#] citation. Paragraph 29 has no [S#] citation. Paragraph 30 has no [S#] citation. Paragraph 31 has no [S#] citation. Paragraph 32 has no [S#] citation. Paragraph 34 has no [S#] citation. Paragraph 36 has no [S#] citation. Paragraph 37 has no [S#] citation. Paragraph 39 has no [S#] citation. Paragraph 41 has no [S#] citation. Paragraph 43 has no [S#] citation.

- Pipeline refused an in-scope question.
- Missing exact citation entrance_exam_guidelines.pdf p3 (Scoring and Results); got: none
- None of the expected facts appeared: ['one exam retake', 'one retake', 'single retake']

