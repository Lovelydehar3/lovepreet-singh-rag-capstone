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


def _retriever(
    filtered: list[dict],
    unfiltered: list[dict],
    *,
    top_k: int = 3,
    min_relevance: float = 0.3,
) -> Retriever:
    instance = Retriever.__new__(Retriever)
    instance.settings = SimpleNamespace(
        top_k=top_k, fetch_k=max(5, top_k + 2), min_relevance=min_relevance
    )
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


def test_global_rank_one_answer_is_rescued_from_filtered_stage():
    filters = FilterDecision(
        categories=["academic_policies"],
        sections=["Academic Standards"],
        method="rules",
    )
    filtered = [
        _row("handbook-a", 2, "Academic Policies > Academic Standards", 0.6069),
        _row("handbook-b", 2, "Academic Policies > Grading System", 0.55),
        _row("handbook-c", 3, "Academic Policies > Integrity", 0.50),
        _row("handbook-d", 2, "Academic Policies > Attendance", 0.45),
        _row("handbook-e", 2, "Academic Policies > Conduct", 0.40),
    ]
    answer = _row("financial-aid", 2, "2. Scholarships > Academic Standards", 0.6228)
    retriever = _retriever(
        filtered=filtered,
        unfiltered=[answer, *filtered],
        top_k=5,
    )
    outcome = retriever.retrieve("Graduate Dean's Award?", filters)

    assert outcome.stage == "category"
    assert len(outcome.chunks) == 5
    rescued = {chunk.chunk_id: chunk.score for chunk in outcome.chunks}
    assert rescued["financial-aid"] == 0.6228
    assert outcome.rescued == [{"chunk_id": "financial-aid", "score": 0.6228}]
    assert "handbook-e" not in rescued


def test_global_rank_three_answer_is_rescued_from_filtered_stage():
    filters = FilterDecision(categories=["contacts"], method="llm")
    filtered = [
        _row("contacts-1", 6, "Important Contacts", 0.5842),
        _row("contacts-2", 7, "Important Contacts", 0.5389),
    ]
    answer = _row("welcome-message", 1, "Welcome Message", 0.5804)
    retriever = _retriever(
        filtered=filtered,
        unfiltered=[
            filtered[0],
            _row("international-orgs", 5, "Student Organizations", 0.5819),
            answer,
            _row("other", 5, "Campus Safety", 0.55),
        ],
        top_k=5,
    )
    outcome = retriever.retrieve("Who is the Vice President?", filters)

    assert outcome.stage == "category"
    ids = [chunk.chunk_id for chunk in outcome.chunks]
    assert "welcome-message" in ids
    assert len(outcome.chunks) == 4
    assert {item["chunk_id"] for item in outcome.rescued} == {
        "international-orgs",
        "welcome-message",
    }


def test_rescue_is_noop_when_global_top_three_are_already_selected():
    filters = FilterDecision(categories=["enrollment"], method="rules")
    filtered = [
        _row("a", 1, "Calendar", 0.75),
        _row("b", 2, "Calendar", 0.70),
        _row("c", 3, "Calendar", 0.65),
        _row("d", 4, "Calendar", 0.60),
        _row("e", 5, "Calendar", 0.55),
    ]
    retriever = _retriever(filtered=filtered, unfiltered=filtered, top_k=5)
    outcome = retriever.retrieve("question", filters)

    assert [chunk.chunk_id for chunk in outcome.chunks] == [
        "a",
        "b",
        "c",
        "d",
        "e",
    ]
    assert [chunk.score for chunk in outcome.chunks] == [0.75, 0.70, 0.65, 0.60, 0.55]
    assert outcome.rescued == []


def test_rescue_is_noop_when_global_candidates_are_below_filtered_minimum():
    filters = FilterDecision(categories=["enrollment"], method="rules")
    filtered = [
        _row("a", 1, "Calendar", 0.75),
        _row("b", 2, "Calendar", 0.72),
        _row("c", 3, "Calendar", 0.70),
        _row("d", 4, "Calendar", 0.68),
        _row("e", 5, "Calendar", 0.66),
    ]
    retriever = _retriever(
        filtered=filtered,
        unfiltered=[
            filtered[0],
            _row("low-1", 2, "Calendar", 0.50),
            _row("low-2", 3, "Calendar", 0.45),
        ],
        top_k=5,
    )
    outcome = retriever.retrieve("question", filters)

    assert [chunk.chunk_id for chunk in outcome.chunks] == [
        "a",
        "b",
        "c",
        "d",
        "e",
    ]
    assert [chunk.score for chunk in outcome.chunks] == [0.75, 0.72, 0.70, 0.68, 0.66]
    assert outcome.rescued == []
