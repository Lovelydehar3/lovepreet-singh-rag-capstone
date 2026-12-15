"""Tests for Ollama model setup and the shared Langfuse handler factory."""

from __future__ import annotations

from dataclasses import replace

from src.config import (
    Settings,
    build_embeddings,
    build_llm,
    get_settings,
    langfuse_callback_handler,
)


def test_build_llm_uses_default_num_ctx(monkeypatch):
    monkeypatch.delenv("OLLAMA_NUM_CTX", raising=False)
    settings = Settings.load()
    assert settings.ollama_num_ctx == 8192

    llm = build_llm(settings)

    assert llm.num_ctx == 8192


def test_build_embeddings_uses_settings_model():
    settings = replace(
        get_settings(),
        ollama_embed_model="test-embed-model",
        ollama_base_url="http://127.0.0.1:11434",
    )

    embeddings = build_embeddings(settings)

    assert embeddings.model == "test-embed-model"
    assert embeddings.base_url == "http://127.0.0.1:11434"


def test_langfuse_callback_handler_noop_without_configuration():
    settings = replace(
        get_settings(),
        langfuse_enabled=False,
        langfuse_public_key="",
        langfuse_secret_key="",
    )

    assert langfuse_callback_handler("test-session", ["test-tag"], settings=settings) is None
