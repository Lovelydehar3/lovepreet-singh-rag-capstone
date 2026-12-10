"""Shared fixtures for deterministic tests (no Ollama or Chroma required)."""

from __future__ import annotations

import pytest

from src.schemas import RetrievedChunk


def _make_chunk(
    source_id: str = "S1",
    *,
    doc_id: str = "student_handbook",
    filename: str = "student_handbook.pdf",
    page: int = 2,
    section_path: str = "Academic Policies > Academic Standards",
    section_leaf: str = "Academic Standards",
    text: str = "The minimum cumulative GPA for undergraduates is 2.0.",
    score: float = 0.8,
) -> RetrievedChunk:
    return RetrievedChunk(
        source_id=source_id,
        chunk_id=f"{doc_id}-test-{source_id}",
        doc_id=doc_id,
        doc_title=f"Cendara University {doc_id}",
        filename=filename,
        category="academic_policies",
        page=page,
        section_path=section_path,
        section_leaf=section_leaf,
        text=text,
        score=score,
        distance=round(1 - score, 4),
        source_url="https://example.invalid/source.pdf",
    )


@pytest.fixture
def chunk_factory():
    return _make_chunk
