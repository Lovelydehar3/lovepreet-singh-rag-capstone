"""Tests for deterministic citation verification and citation formatting."""

from __future__ import annotations

from src.rag.citations import (
    citations_for_answer,
    is_refusal,
    parse_citation_ids,
    parse_page_mentions,
    verification_issues_text,
    verify_answer,
)


def test_valid_citation_passes(chunk_factory):
    chunks = [chunk_factory()]
    result = verify_answer("The minimum GPA is 2.0 [S1].", chunks)
    assert result.passed
    assert result.cited_ids == ["S1"]
    assert result.invalid_ids == []


def test_unknown_source_id_fails(chunk_factory):
    result = verify_answer("The minimum GPA is 2.0 [S9].", [chunk_factory()])
    assert not result.passed
    assert result.invalid_ids == ["S9"]


def test_missing_citation_fails(chunk_factory):
    result = verify_answer("The minimum GPA is 2.0.", [chunk_factory()])
    assert not result.passed
    assert any("No [S#] citation" in issue for issue in result.issues)


def test_hallucinated_page_mention_fails(chunk_factory):
    result = verify_answer("The minimum GPA is 2.0 on page 5 [S1].", [chunk_factory()])
    assert not result.passed
    assert 5 in result.page_mentions
    assert any("Page numbers" in issue for issue in result.issues)


def test_section_mention_must_be_in_cited_evidence(chunk_factory):
    attendance = chunk_factory(
        section_path="Academic Policies > Attendance Policy",
        section_leaf="Attendance Policy",
    )
    grading = chunk_factory("S2", section_path="Academic Policies > Grading System", section_leaf="Grading System")
    result = verify_answer(
        "The Grading System requires a 2.0 GPA [S1].", [attendance, grading]
    )
    assert not result.passed
    assert any("Section names" in issue for issue in result.issues)


def test_section_mention_in_cited_text_passes(chunk_factory):
    cited = chunk_factory(
        section_path=(
            "Undergraduate Program - B.Sc. in Computer Science > Electives by Track"
        ),
        section_leaf="Electives by Track",
        text=(
            "Cybersecurity • CS460: Ethical Hacking and Penetration Testing • "
            "CS466: Network Security and Forensics"
        ),
    )
    uncited = chunk_factory(
        "S2",
        section_path=(
            "Undergraduate Program - B.Sc. in Computer Science > "
            "CS460: Ethical Hacking and Penetration Testing"
        ),
        section_leaf="CS460: Ethical Hacking and Penetration Testing",
    )
    result = verify_answer(
        "The Cybersecurity track includes CS460: Ethical Hacking and "
        "Penetration Testing [S1].",
        [cited, uncited],
    )
    assert result.passed, result.issues


def test_office_name_in_cited_text_passes(chunk_factory):
    cited = chunk_factory(
        section_path="Safety & Security",
        section_leaf="Safety & Security",
        text=(
            "• Campus Safety Office: Located in Willows Student Center (open 24/7) "
            "• Emergency Contacts: (473) 555-0111"
        ),
    )
    uncited = chunk_factory(
        "S2",
        doc_id="international_student_guide",
        filename="international_student_guide.pdf",
        page=6,
        section_path="5. Health, Wellness, and Safety > Campus Safety",
        section_leaf="Campus Safety",
    )
    result = verify_answer(
        "The emergency number is (473) 555-0111 [S1]. "
        "It is listed for the Campus Safety Office [S1].",
        [cited, uncited],
    )
    assert result.passed, result.issues


def test_document_mention_must_match_cited_source(chunk_factory):
    result = verify_answer(
        "According to the Academic Calendar, finals are in May [S1].",
        [chunk_factory()],
    )
    assert not result.passed
    assert any("Documents named" in issue for issue in result.issues)


def test_every_paragraph_needs_a_citation(chunk_factory):
    answer = "The minimum GPA is 2.0 [S1].\n\nAttendance is also required."
    result = verify_answer(answer, [chunk_factory()])
    assert not result.passed
    assert any("Paragraph 2" in issue for issue in result.issues)


def test_model_refusal_passes_verification():
    result = verify_answer("REFUSE: The evidence does not contain a refund schedule.", [])
    assert result.passed
    assert is_refusal("REFUSE: no evidence")
    assert verification_issues_text(result) == []


def test_parse_citation_ids_handles_groups_and_dedupes():
    assert parse_citation_ids("See [S1, S2] and [S3] plus [S1].") == ["S1", "S2", "S3"]


def test_parse_page_mentions_expands_ranges():
    assert parse_page_mentions("See pages 2-3 and p. 5.") == [2, 3, 5]


def test_citations_for_answer_uses_chunk_metadata(chunk_factory):
    first = chunk_factory("S1", page=2)
    second = chunk_factory(
        "S2",
        doc_id="academic_calendar",
        filename="academic_calendar.pdf",
        page=1,
        section_path="Fall Semester 2024",
        section_leaf="Fall Semester 2024",
    )
    citations = citations_for_answer("Finals are in December [S2].", [first, second])
    assert len(citations) == 1
    assert citations[0].filename == "academic_calendar.pdf"
    assert citations[0].page == 1
    assert citations[0].section_path == "Fall Semester 2024"
