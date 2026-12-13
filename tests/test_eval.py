"""Tests for eval-case integrity and deterministic scoring rules."""

from __future__ import annotations

import json
from pathlib import Path

from eval.run_eval import score_case
from src.schemas import Citation, EvalCase, RAGResult

ROOT = Path(__file__).resolve().parents[1]


def _load_cases(filename: str) -> list[EvalCase]:
    payload = json.loads((ROOT / "eval" / filename).read_text(encoding="utf-8"))
    return [EvalCase.model_validate(item) for item in payload["cases"]]


def _cases() -> list[EvalCase]:
    return _load_cases("dataset.json")


def _hard_cases() -> list[EvalCase]:
    return _load_cases("hard_cases.json")


def _citation(
    doc: str = "student_handbook.pdf",
    page: int = 2,
    section: str = "Academic Policies > Academic Standards",
) -> Citation:
    return Citation(
        source_id="S1",
        doc_id="student_handbook",
        doc_title="Cendara University Student Handbook",
        filename=doc,
        category="academic_policies",
        page=page,
        section_path=section,
        section_leaf=section.split(" > ")[-1],
        snippet="The minimum cumulative GPA for undergraduates is 2.0.",
        score=0.9,
        source_url="https://example.invalid/source.pdf",
    )


def test_case_suite_shape_and_ground_truth_documents():
    cases = _cases()
    assert len(cases) == 15
    assert len({case.id for case in cases}) == 15

    in_scope = [case for case in cases if not case.expected_refusal]
    refusals = [case for case in cases if case.expected_refusal]
    assert len(in_scope) == 11
    assert len(refusals) == 4

    manifest = json.loads(
        (ROOT / "data" / "source_manifest.json").read_text(encoding="utf-8")
    )
    filenames = {doc["filename"] for doc in manifest["documents"]}

    for case in in_scope:
        assert case.expected_citations, case.id
        assert case.facts_all or case.facts_any, case.id
        for expected in case.expected_citations:
            assert expected.doc in filenames
            assert expected.page >= 1
            assert expected.section

    for case in refusals:
        assert not case.expected_citations, case.id


def test_hard_cases_are_split_out():
    hard_cases = _hard_cases()
    assert len(hard_cases) == 3
    assert {case.id for case in hard_cases} == {
        "withdraw_deadline",
        "fall_registration",
        "presidential_scholarship_or",
    }
    assert not ({case.id for case in hard_cases} & {case.id for case in _cases()})


def test_in_scope_case_passes_with_exact_citation_and_fact():
    case = next(item for item in _cases() if item.id == "gpa_minimum")
    result = RAGResult(
        question=case.question,
        answer="The minimum cumulative GPA for undergraduates is 2.0 [S1].",
        citations=[_citation()],
    )
    scores = score_case(case, result)
    assert scores.overall_pass
    assert scores.citation_exact
    assert scores.facts_correct


def test_wrong_page_fails_citation_gate():
    case = next(item for item in _cases() if item.id == "gpa_minimum")
    result = RAGResult(
        question=case.question,
        answer="The minimum cumulative GPA for undergraduates is 2.0 [S1].",
        citations=[_citation(page=4)],
    )
    scores = score_case(case, result)
    assert not scores.overall_pass
    assert not scores.citation_exact


def test_expected_refusal_passes_only_when_refused():
    case = next(item for item in _cases() if item.id == "oos_refund")
    refused = RAGResult(
        question=case.question,
        answer="I can't answer this from the indexed documents.",
        refusal=True,
    )
    assert score_case(case, refused).overall_pass

    answered = RAGResult(
        question=case.question,
        answer="Refunds are available for 50% of tuition [S1].",
        citations=[_citation()],
    )
    assert not score_case(case, answered).overall_pass
