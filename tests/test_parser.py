"""Integration tests for page-bounded PDF parsing (no network)."""

from __future__ import annotations

import re

from src.rag.pdf_parser import _strip_trailing_page_number, parse_corpus
from src.schemas import Chunk


def test_parse_corpus_keeps_page_and_section_metadata():
    chunks, stats = parse_corpus()
    assert len(stats) == 9
    assert sum(item.pages for item in stats) == 54
    assert len(chunks) >= 150
    assert all(not item.missing_hints for item in stats)

    for chunk in chunks:
        assert isinstance(chunk, Chunk)
        assert chunk.page >= 1
        assert chunk.section_path
        assert chunk.section_leaf
        assert f"page {chunk.page}" in chunk.embed_text

    handbook = [
        chunk
        for chunk in chunks
        if chunk.doc_id == "student_handbook"
        and chunk.page == 2
        and chunk.section_leaf == "Academic Standards"
    ]
    assert handbook
    assert any("2.0" in chunk.text for chunk in handbook)


def test_parser_deduplicates_repeated_text():
    chunks, _ = parse_corpus()
    texts = [chunk.text for chunk in chunks]
    assert len(texts) == len(set(texts))


def test_footer_cleanup_strips_only_standalone_page_number():
    assert _strip_trailing_page_number("Body text.\n\n3", 3) == "Body text."
    assert _strip_trailing_page_number("Body text.\n\n4", 3) == "Body text.\n\n4"
    assert (
        _strip_trailing_page_number("• Credit Hours: 3", 3)
        == "• Credit Hours: 3"
    )
    assert (
        _strip_trailing_page_number("• Credit Hours: 4\n\n1", 1)
        == "• Credit Hours: 4"
    )


def test_course_entries_keep_credit_hours():
    chunks, _ = parse_corpus()
    expected = {
        "CS250: Introduction to Software Engineering": "3",
        "CS271: Principles of Cybersecurity": "3",
        "CS290: Database Systems": "3",
        "CS330: Operating Systems": "4",
    }
    for section_leaf, credit_hours in expected.items():
        matching = [
            chunk
            for chunk in chunks
            if chunk.doc_id == "cs_catalog" and chunk.section_leaf == section_leaf
        ]
        assert matching, section_leaf
        assert any(
            f"Credit Hours: {credit_hours}" in chunk.text for chunk in matching
        ), section_leaf


def test_calendar_entries_are_paired_with_their_dates():
    chunks, _ = parse_corpus()
    calendar = [chunk for chunk in chunks if chunk.doc_id == "academic_calendar"]
    text = "\n".join(chunk.text for chunk in calendar)

    expected = [
        "Final Examinations: May 2 - 7, 2025",
        "Spring Semester Ends / Residence Halls Close (12:00 PM): May 8, 2025",
        "Online Course Registration: July 15 - August 11, 2024",
        "Last Day to Withdraw from a Course: November 21, 2024",
        "Last Day to Withdraw from a Course: April 17, 2025",
    ]
    for entry in expected:
        assert entry in text

    allowed_finals = re.compile(
        r"Final Examinations: (?:December 9 - 13, 2024|May 2 - 7, 2025)"
    )
    for chunk in calendar:
        first_line = chunk.text.splitlines()[0].strip()
        if first_line.startswith("Final Examinations"):
            assert allowed_finals.fullmatch(first_line)
        assert "| Final Examinations |" not in chunk.text


def test_financial_aid_repairs_missing_greater_equal_glyph():
    chunks, _ = parse_corpus()
    financial_aid = [chunk for chunk in chunks if chunk.doc_id == "financial_aid"]
    assert any("GPA ≥" in chunk.text for chunk in financial_aid)
    assert all("\uffff" not in chunk.text for chunk in chunks)
