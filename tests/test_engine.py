"""Tests for engine-level refusal formatting."""

from __future__ import annotations

from src.engine import format_refusal


def test_format_refusal_default_message():
    message = format_refusal("")
    assert "can't answer" in message
    assert "indexed Cendara University documents" in message


def test_format_refusal_prefixes_reason():
    message = format_refusal("No passage was relevant enough.")
    assert message.startswith("I can't answer")
    assert "No passage was relevant enough." in message


def test_format_refusal_preserves_model_wording():
    original = "I can't answer this from the provided evidence."
    assert format_refusal(original) == original
