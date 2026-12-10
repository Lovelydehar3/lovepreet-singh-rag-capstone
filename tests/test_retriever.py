"""Tests for filter-stage planning and score-aware relaxation."""

from __future__ import annotations

from types import SimpleNamespace

from src.rag.retriever import Retriever, filter_stages
from src.schemas import FilterDecision


def _row(chunk_id: str, page: int, section: str, score: float) -> dict:
    return {
        "chunk_id": chunk_id,
        "document": f"text for {chunk_id}",
        "metadata": {
            "chunk_id": chunk_id,
            "doc_id": "enrollment_process",
            "doc_title": "Cendara University Enrollment Procedures",
            "filename": "enrollment_process.pdf",
            "category": "enrollment",
            "page": page,
            "section_path": section,
            "section_leaf": section.split(" > ")[-1],
            "source_url": "https://example.invalid/source.pdf",
        },
        "distance": round(1 - score, 4),
        "score": score,
    }


def _retriever(filtered: list[dict], unfiltered: list[dict]) -> Retriever:
    instance = Retriever.__new__(Retriever)
    instance.settings = SimpleNamespace(top_k=3, fetch_k=5, min_relevance=0.3)
    instance.collection = None

    class _Embeddings:
        def embed_query(self, _question: str) -> list[float]:
            return [0.0]

    instance.embeddings = _Embeddings()

    def fake_query(_embedding, where, _n_results):
        return unfiltered if where is None else filtered

    instance._query = fake_query
    return instance


def test_filter_stages_strict_to_broad():
    filters = FilterDecision(
        doc_ids=["student_handbook"],
        categories=["academic_policies"],
        sections=["Academic Standards"],
        strict_sections=True,
    )
    labels = [label for label, _ in filter_stages(filters)]
    assert labels == ["doc+category+section", "doc+category", "unfiltered"]


def test_soft_sections_do_not_create_a_stage():
    filters = FilterDecision(
        doc_ids=["student_handbook"],
        categories=["academic_policies"],
        sections=["Academic Standards"],
        strict_sections=False,
    )
    labels = [label for label, _ in filter_stages(filters)]
    assert labels == ["doc+category", "unfiltered"]


def test_filter_is_kept_when_competitive():
    filters = FilterDecision(categories=["enrollment"], method="rules")
    retriever = _retriever(
        filtered=[_row("a", 3, "Add/Drop Period", 0.75)],
        unfiltered=[_row("b", 2, "Calendar", 0.73)],
    )
    outcome = retriever.retrieve("question", filters)
    assert outcome.stage == "category"
    assert outcome.satisfied
    assert not outcome.relaxed
    assert outcome.chunks[0].chunk_id == "a"


def test_filter_is_bypassed_when_much_worse_than_unfiltered():
    filters = FilterDecision(categories=["enrollment"], method="rules")
    retriever = _retriever(
        filtered=[_row("a", 3, "Add/Drop Period", 0.60)],
        unfiltered=[_row("b", 2, "Summer Session I", 0.76)],
    )
    outcome = retriever.retrieve("question", filters)
    assert outcome.stage == "unfiltered"
    assert outcome.satisfied
    assert outcome.relaxed
    assert outcome.chunks[0].chunk_id == "b"


def test_low_scores_are_not_satisfied():
    filters = FilterDecision(categories=["enrollment"], method="rules")
    retriever = _retriever(
        filtered=[_row("a", 3, "Add/Drop Period", 0.20)],
        unfiltered=[_row("b", 2, "Calendar", 0.25)],
    )
    outcome = retriever.retrieve("question", filters)
    assert not outcome.satisfied
    assert outcome.top_score == 0.25
