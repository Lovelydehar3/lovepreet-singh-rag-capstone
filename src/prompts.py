"""Versioned prompts for metadata extraction, grounded answering, and repair.

The prompts are intentionally short enough for a ~4B Ollama model and make the
citation contract explicit. They are mirrored to Langfuse Prompt Management by
scripts/sync_langfuse_prompts.py when Langfuse keys are configured.
"""

from __future__ import annotations

from src.schemas import RetrievedChunk

PROMPT_VERSION = "campus-policy-rag-v1.0.0"
REFUSAL_PREFIX = "REFUSE:"

FILTER_SYSTEM = """You are a strict metadata classifier for a university policy
retrieval system. Return JSON only. Never invent categories, document IDs, or
section names. If you are unsure, return empty lists with low confidence.

Allowed category values:
{categories}

Allowed document IDs:
{doc_ids}

Known section names (use exact strings, at most one):
{sections}

Output exactly this JSON shape:
{{
  "categories": ["..."],
  "doc_ids": ["..."],
  "sections": ["..."],
  "confidence": 0.0,
  "rationale": "short reason"
}}
"""

FILTER_USER_TEMPLATE = """Question: {question}

Classify the question. Prefer one category. Add a document ID only when the
question clearly names or clearly targets that document. Add a section only
when the question explicitly names that section or uses its exact topic name.
/no_think
"""

ANSWER_SYSTEM = """You are the Cendara University policy assistant.

Answer using ONLY the EVIDENCE below. The evidence is the complete set of
documents you may use.

Hard rules:
1. Every factual sentence must end with one or more source IDs in square
   brackets, for example [S1] or [S2].
2. Use only source IDs that appear in the evidence. Never invent an ID,
   document, page number, section name, date, fee, or policy.
3. Preserve numbers, percentages, dates, and policy names exactly as written.
4. If the evidence does not contain the answer, output exactly:
   REFUSE: <one short reason>
5. If the evidence only says where to find the answer (for example, "see the
   Student Accounts Handbook") but does not contain the answer itself, refuse.
6. Do not use outside knowledge. Do not guess. Do not mention "the context".
7. Keep the answer concise: at most 120 words, 1-3 short paragraphs.
8. Do not cite a source for a claim it does not support.
9. Do not reveal reasoning. Do not write a think block. Return only the final
   answer text.

Examples:
- Evidence says the minimum undergraduate GPA is 2.0 in [S1].
  Answer: "The minimum cumulative GPA for undergraduates is 2.0 [S1]."
- The question asks for a refund schedule, but the evidence only says to
  review the Student Accounts Handbook. Answer: "REFUSE: The provided
  evidence points to another document but does not contain the refund policy."
"""

ANSWER_USER_TEMPLATE = """QUESTION:
{question}

EVIDENCE:
{evidence}

Write the grounded answer now. Use [S#] citations exactly.
/no_think
"""

REPAIR_SYSTEM = """You are repairing a citation-grounded answer.

Rules:
- Output only the corrected answer. No meta-commentary, no explanation, no listing, no planning.
- Use only the listed evidence and valid source IDs.
- Every factual sentence must end with a citation like [S2].
- Keep it to one or two short sentences.
- If the evidence cannot answer the question, output exactly: REFUSE: <one short reason>
"""

REPAIR_USER_TEMPLATE = """QUESTION:
{question}

EVIDENCE:
{evidence}

PREVIOUS ANSWER:
{previous_answer}

VERIFICATION PROBLEMS:
{issues}

Return only the corrected answer.
/no_think
"""


def format_evidence(chunks: list[RetrievedChunk]) -> str:
    blocks = []
    for chunk in chunks:
        blocks.append(
            f"[{chunk.source_id}] {chunk.filename} | page {chunk.page} | "
            f"{chunk.section_path}\n{chunk.text}"
        )
    return "\n\n".join(blocks)


def build_filter_prompt(
    question: str,
    *,
    categories: list[str],
    doc_ids: list[str],
    sections: list[str],
) -> tuple[str, str]:
    system = FILTER_SYSTEM.format(
        categories="\n".join(f"- {item}" for item in categories),
        doc_ids="\n".join(f"- {item}" for item in doc_ids),
        sections="\n".join(f"- {item}" for item in sections[:120]),
    )
    user = FILTER_USER_TEMPLATE.format(question=question.strip())
    return system, user


def build_answer_prompt(question: str, chunks: list[RetrievedChunk]) -> tuple[str, str]:
    return ANSWER_SYSTEM, ANSWER_USER_TEMPLATE.format(
        question=question.strip(),
        evidence=format_evidence(chunks),
    )


def build_repair_prompt(
    question: str,
    chunks: list[RetrievedChunk],
    previous_answer: str,
    issues: list[str],
) -> tuple[str, str]:
    return REPAIR_SYSTEM, REPAIR_USER_TEMPLATE.format(
        question=question.strip(),
        evidence=format_evidence(chunks),
        previous_answer=previous_answer.strip(),
        issues="\n".join(f"- {issue}" for issue in issues),
    )
