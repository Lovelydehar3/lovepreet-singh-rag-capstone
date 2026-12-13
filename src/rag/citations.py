"""Deterministic citation parsing and validation.

The LLM is allowed to write only [S#] markers. Page numbers, document names,
and section names shown to the user come from the retrieved chunk metadata.
This module rejects unknown markers, missing citations, hallucinated page
mentions, and section mentions that are not present in the cited evidence.
"""

from __future__ import annotations

import re

from src.rag.text import normalize_heading
from src.schemas import Citation, RetrievedChunk, VerificationResult

CITATION_BRACKET_RE = re.compile(r"\[([^\]]+)\]")
SOURCE_ID_RE = re.compile(r"\bS(\d+)\b", re.IGNORECASE)
PAGE_RE = re.compile(
    r"\b(?:page|pages|p\.)\s*(\d{1,3})(?:\s*[-\u2013]\s*(\d{1,3}))?",
    re.IGNORECASE,
)


def is_refusal(answer: str) -> bool:
    text = (answer or "").strip()
    if text.upper().startswith("REFUSE:"):
        return True
    lowered = text.casefold()
    refusal_markers = (
        "i cannot answer",
        "i can't answer",
        "not enough information",
        "do not contain enough",
        "does not contain enough",
        "no information in the provided",
        "not provided in the evidence",
    )
    return any(marker in lowered for marker in refusal_markers)


def refusal_reason(answer: str) -> str:
    text = (answer or "").strip()
    match = re.match(r"REFUSE:\s*(.+)", text, re.IGNORECASE | re.DOTALL)
    if match:
        return match.group(1).strip()
    return text[:300]


def parse_citation_ids(text: str) -> list[str]:
    """Extract S# IDs from any bracket group, preserving first-seen order."""
    found: list[str] = []
    for group in CITATION_BRACKET_RE.findall(text or ""):
        for number in SOURCE_ID_RE.findall(group):
            source_id = f"S{int(number)}"
            if source_id not in found:
                found.append(source_id)
    return found


def parse_page_mentions(text: str) -> list[int]:
    pages: list[int] = []
    for first, second in PAGE_RE.findall(text or ""):
        start = int(first)
        end = int(second) if second else start
        if end < start:
            start, end = end, start
        if end - start > 10:
            pages.append(start)
            continue
        for page in range(start, end + 1):
            if page not in pages:
                pages.append(page)
    return pages


DOCUMENT_ALIASES: dict[str, list[str]] = {
    "student_handbook": ["student handbook"],
    "academic_calendar": ["academic calendar"],
    "entrance_exam_guidelines": [
        "entrance exam guidelines",
        "entrance exam information",
        "entrance examination guidelines",
    ],
    "enrollment_process": ["enrollment procedures", "enrollment process"],
    "fee_structure": ["fee structure"],
    "financial_aid": ["financial aid guide"],
    "program_catalog": ["program catalog", "academic programs summary"],
    "cs_catalog": ["computer science catalog", "department of computer science"],
    "international_student_guide": ["international student guide"],
}


def _section_variants(chunk: RetrievedChunk) -> set[str]:
    values = {chunk.section_leaf, chunk.section_path}
    return {normalize_heading(value) for value in values if value}


def parse_section_mentions(answer: str, chunks: list[RetrievedChunk]) -> list[str]:
    normalized_answer = normalize_heading(answer)
    mentions: list[str] = []
    for chunk in chunks:
        for value in _section_variants(chunk):
            if len(value) < 8:
                continue
            if value in normalized_answer and value not in mentions:
                mentions.append(value)
    return mentions


def parse_document_mentions(answer: str) -> list[str]:
    normalized_answer = normalize_heading(answer)
    mentions: list[str] = []
    for doc_id, aliases in DOCUMENT_ALIASES.items():
        if any(
            normalize_heading(alias) in normalized_answer for alias in aliases
        ):
            mentions.append(doc_id)
    return mentions


def verify_answer(
    answer: str,
    chunks: list[RetrievedChunk],
) -> VerificationResult:
    result = VerificationResult()
    text = (answer or "").strip()
    if not text:
        result.issues.append("The answer is empty.")
        return result

    if is_refusal(text):
        result.passed = True
        result.issues.append("Model returned a refusal; no citations are required.")
        return result

    valid_ids = {chunk.source_id for chunk in chunks}
    cited_ids = parse_citation_ids(text)
    result.cited_ids = cited_ids
    result.valid_ids = [source_id for source_id in cited_ids if source_id in valid_ids]
    result.invalid_ids = [source_id for source_id in cited_ids if source_id not in valid_ids]

    if not cited_ids:
        result.issues.append("No [S#] citation markers were found.")
    if result.invalid_ids:
        result.issues.append(
            "Unknown citation IDs: " + ", ".join(result.invalid_ids)
        )

    cited_chunks = [chunk for chunk in chunks if chunk.source_id in result.valid_ids]
    if cited_ids and not cited_chunks:
        result.issues.append("None of the cited IDs refer to retrieved evidence.")

    # Every paragraph must carry at least one citation.
    paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    for index, paragraph in enumerate(paragraphs, start=1):
        if not parse_citation_ids(paragraph):
            result.issues.append(f"Paragraph {index} has no [S#] citation.")

    if cited_chunks:
        cited_pages = {chunk.page for chunk in cited_chunks}
        page_mentions = parse_page_mentions(text)
        result.page_mentions = page_mentions
        unsupported_pages = [page for page in page_mentions if page not in cited_pages]
        if unsupported_pages:
            result.issues.append(
                "Page numbers mentioned in the answer are not in the cited evidence: "
                + ", ".join(str(page) for page in unsupported_pages)
            )

        section_mentions = parse_section_mentions(text, chunks)
        result.section_mentions = section_mentions
        all_cited_sections = set()
        for chunk in cited_chunks:
            all_cited_sections.update(_section_variants(chunk))
        # A section-like phrase can legitimately appear in the body of a cited
        # chunk even when another retrieved chunk uses it as its section name.
        cited_text = normalize_heading(" ".join(chunk.text for chunk in cited_chunks))
        unsupported_sections = [
            section
            for section in section_mentions
            if section not in all_cited_sections and section not in cited_text
        ]
        if unsupported_sections:
            result.issues.append(
                "Section names mentioned in the answer are not in the cited evidence: "
                + ", ".join(unsupported_sections)
            )

        document_mentions = parse_document_mentions(text)
        result.document_mentions = document_mentions
        cited_doc_ids = {chunk.doc_id for chunk in cited_chunks}
        unsupported_docs = [
            doc_id for doc_id in document_mentions if doc_id not in cited_doc_ids
        ]
        if unsupported_docs:
            result.issues.append(
                "Documents named in the answer are not the cited source(s): "
                + ", ".join(unsupported_docs)
            )

    result.passed = not result.issues or (
        len(result.issues) == 1 and result.issues[0].startswith("Model returned a refusal")
    )
    return result


def citations_for_answer(
    answer: str, chunks: list[RetrievedChunk]
) -> list[Citation]:
    cited_ids = parse_citation_ids(answer)
    if not cited_ids:
        return []
    citations: list[Citation] = []
    for chunk in chunks:
        if chunk.source_id in cited_ids:
            citations.append(chunk.to_citation())
    return citations


def verification_issues_text(result: VerificationResult) -> list[str]:
    return [issue for issue in result.issues if not issue.startswith("Model returned a refusal")]
