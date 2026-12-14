# Evaluation run: hard_known

- Started: 2026-12-14T04:53:19+00:00
- Model: `qwen3:4b-instruct`
- Prompt: `campus-policy-rag-v1.0.0`
- Duration: 19.0s
- Overall: **0/3** (0.0%)
- In-scope passed: 0/3
- Exact citation match: 1/3
- Facts present: 0/3
- Refusals correct: 0/0
- Latency: mean 5308 ms, median 5132 ms, max 9756 ms
- Tokens: 3821 total, 1274 mean/case

| Case | Kind | Result | Citation | Facts | Refusal | Time (s) | Top score |
| --- | --- | --- | --- | --- | --- | --- | --- |
| withdraw_deadline | in-scope | FAIL | no | no | no | 9.8 | 0.730 |
| fall_registration | in-scope | FAIL | no | no | yes | 1.0 | 0.616 |
| presidential_scholarship_or | in-scope | FAIL | yes | no | yes | 5.1 | 0.665 |

## Failures

### withdraw_deadline

Question: What is the last day to withdraw from a course?

Answer: I can't answer this from the indexed Cendara University documents.

The last day to withdraw from a course is the end of Week 10 of the semester [S1]. Specific dates for this deadline are listed in the academic calendar, but the exact date is not provided in the evidence [S3].

- Pipeline refused an in-scope question.
- Missing exact citation student_handbook.pdf p3 (Academic Policies > Course Registration and Withdrawal); got: none
- Missing exact citation academic_calendar.pdf p1 (Fall Semester 2024); got: none
- Missing required facts: ['november 21, 2024']

### fall_registration

Question: When does Fall registration open?

Answer: Fall registration opens on May 10 [S1].

- Missing exact citation academic_calendar.pdf p1 (Fall Semester 2024); got: student_handbook.pdf p3 (Academic Policies > Course Registration and Withdrawal)
- Missing required facts: ['july 15']
- None of the expected facts appeared: ['conflict', 'disagree']

### presidential_scholarship_or

Question: I have a 3.7 GPA, do I qualify for the Presidential Scholarship?

Answer: A GPA of 3.7 does not meet the eligibility requirement for the Presidential Scholarship, which requires a GPA of at least 3.95 [S1]. The Presidential Scholarship is awarded to incoming first-year undergraduates who are in the top 5% of applicants, with specific academic criteria including a GPA of 3.95 or higher [S1]. Therefore, a 3.7 GPA does not qualify for this scholarship [S1].

- Missing required facts: ['1450']

