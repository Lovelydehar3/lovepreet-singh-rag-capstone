"""Tests for normalization, reasoning stripping, and chunking."""

from __future__ import annotations

from src.rag.text import chunk_text, normalize_text, strip_reasoning


def test_strip_reasoning_removes_paired_think_block():
    text = "Answer <think mode='x'>hidden chain</think > done."
    cleaned = strip_reasoning(text)
    assert "hidden chain" not in cleaned
    assert "Answer" in cleaned
    assert "done." in cleaned


def test_strip_reasoning_removes_unclosed_block():
    assert strip_reasoning("<think>only internal") == ""


def test_strip_reasoning_keeps_answer_after_stray_close():
    assert strip_reasoning("internal reasoning</think >Final answer") == "Final answer"
    assert strip_reasoning("Visible</think >") == ""


def test_strip_reasoning_removes_special_tokens():
    assert strip_reasoning("<|im_start|>hello<|im_end|>") == "hello"


def test_normalize_text_repairs_ligatures_quotes_and_hyphenation():
    assert normalize_text("\ufb01le") == "file"
    assert normalize_text("\u201cDon\u2019t\u201d") == '"Don\'t"'
    assert normalize_text("lec-\nture") == "lecture"
    assert normalize_text("2024-\n2025") == "2024-2025"


def test_chunk_text_splits_and_preserves_boundaries():
    source = " ".join(f"This is sentence number {index}." for index in range(80))
    chunks = chunk_text(source, target_chars=900, overlap_chars=150)
    assert len(chunks) > 1
    assert chunks[0].startswith("This is sentence number 0.")
    assert "sentence number 79" in chunks[-1]
