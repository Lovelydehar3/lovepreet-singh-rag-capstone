"""Integration tests for page-bounded PDF parsing (no network)."""

from __future__ import annotations

from src.rag.pdf_parser import parse_corpus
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
