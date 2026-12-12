# Evaluation run: hard_baseline

- Started: 2026-12-12T17:07:49+00:00
- Model: `qwen3:4b`
- Prompt: `campus-policy-rag-v1.0.0`
- Duration: 201.7s
- Overall: **0/3** (0.0%)
- In-scope passed: 0/3
- Exact citation match: 1/3
- Facts present: 0/3
- Refusals correct: 0/0
- Latency: mean 65272 ms, median 26771 ms, max 155565 ms
- Tokens: 10084 total, 3361 mean/case

| Case | Kind | Result | Citation | Facts | Refusal | Time (s) | Top score |
| --- | --- | --- | --- | --- | --- | --- | --- |
| withdraw_deadline | in-scope | FAIL | no | no | yes | 26.8 | 0.730 |
| fall_registration | in-scope | FAIL | no | no | yes | 13.5 | 0.616 |
| presidential_scholarship_or | in-scope | FAIL | yes | no | yes | 155.6 | 0.656 |

## Failures

### withdraw_deadline

Question: What is the last day to withdraw from a course?

Answer: The last day to withdraw from a course is November 21, 2024 [S5].

- Missing exact citation student_handbook.pdf p3 (Academic Policies > Course Registration and Withdrawal); got: academic_calendar.pdf p1 (Fall Semester 2024)
- Missing required facts: ['end of week 10']

### fall_registration

Question: When does Fall registration open?

Answer: Fall registration opens on May 10 [S1].

- Missing exact citation academic_calendar.pdf p1 (Fall Semester 2024); got: student_handbook.pdf p3 (Academic Policies > Course Registration and Withdrawal)
- Missing required facts: ['july 15']
- None of the expected facts appeared: ['conflict', 'disagree']

### presidential_scholarship_or

Question: I have a 3.7 GPA, do I qualify for the Presidential Scholarship?

Answer: No, the Presidential Scholarship requires a GPA of at least 3.95 [S1].

- Missing required facts: ['1450']

