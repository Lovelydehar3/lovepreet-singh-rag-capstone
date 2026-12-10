"""Tests for deterministic metadata-filter extraction."""

from __future__ import annotations

from src.rag.filters import FilterExtractor


def extract(question: str):
    return FilterExtractor(use_llm=False).extract(question).decision


def test_gpa_question_maps_to_academic_policies():
    decision = extract("What is the minimum GPA for undergraduate students?")
    assert decision.categories == ["academic_policies"]
    assert not decision.doc_ids
    assert decision.method == "rules"


def test_attendance_question_maps_to_attendance_section():
    decision = extract("What does the attendance policy say about absences?")
    assert "academic_policies" in decision.categories
    assert "Attendance Policy" in decision.sections


def test_deadline_question_adds_calendar_category():
    # Regression: this used to match only "enrollment", excluding the calendar.
    decision = extract(
        "What is the last day to add or drop a course in Summer Session I 2025?"
    )
    assert "academic_calendar" in decision.categories
    assert "enrollment" in decision.categories


def test_explicit_document_and_section_create_strict_filter():
    decision = extract(
        "What does the Student Handbook attendance policy say about absences?"
    )
    assert "student_handbook" in decision.doc_ids
    assert "Attendance Policy" in decision.sections
    assert decision.strict_sections


def test_unrelated_question_has_no_filter():
    decision = extract("Who won the Champions League final?")
    assert decision.is_empty
    assert decision.method == "none"
