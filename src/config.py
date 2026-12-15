"""Project configuration loaded from environment variables and .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_ollama import ChatOllama, OllamaEmbeddings

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=False)


def _bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().casefold() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc


def _float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc


@dataclass(frozen=True)
class Settings:
    root: Path
    ollama_base_url: str
    ollama_model: str
    ollama_embed_model: str
    ollama_num_ctx: int
    ollama_temperature: float
    ollama_think: bool
    top_k: int
    fetch_k: int
    min_relevance: float
    chroma_collection: str
    langfuse_enabled: bool
    langfuse_public_key: str
    langfuse_secret_key: str
    langfuse_host: str
    trace_dir: Path
    log_level: str
    app_env: str = "local"

    @property
    def data_dir(self) -> Path:
        return self.root / "data"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw" / "pdf"

    @property
    def chroma_dir(self) -> Path:
        return self.data_dir / "chroma"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def chunks_path(self) -> Path:
        return self.processed_dir / "chunks.jsonl"

    @property
    def manifest_path(self) -> Path:
        return self.data_dir / "source_manifest.json"

    @property
    def corpus_config_path(self) -> Path:
        return self.root / "config" / "corpus.yaml"

    @property
    def scope_config_path(self) -> Path:
        return self.root / "config" / "scope.yaml"

    @property
    def langfuse_ready(self) -> bool:
        return bool(
            self.langfuse_enabled
            and self.langfuse_public_key.strip()
            and self.langfuse_secret_key.strip()
        )

    @property
    def prompt_version(self) -> str:
        from src.prompts import PROMPT_VERSION

        return PROMPT_VERSION

    def ensure_dirs(self) -> None:
        for path in (
            self.chroma_dir,
            self.processed_dir,
            self.trace_dir,
            self.root / "logs",
        ):
            path.mkdir(parents=True, exist_ok=True)

    @classmethod
    def load(cls) -> Settings:
        return cls(
            root=ROOT,
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
            ollama_model=os.getenv("OLLAMA_MODEL", "qwen3:4b-instruct"),
            ollama_embed_model=os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text"),
            ollama_num_ctx=_int("OLLAMA_NUM_CTX", 8192),
            ollama_temperature=_float("OLLAMA_TEMPERATURE", 0.1),
            ollama_think=_bool("OLLAMA_THINK", False),
            top_k=_int("TOP_K", 5),
            fetch_k=_int("FETCH_K", 12),
            min_relevance=_float("MIN_RELEVANCE", 0.32),
            chroma_collection=os.getenv("CHROMA_COLLECTION", "campus_policy_v1"),
            langfuse_enabled=_bool("LANGFUSE_ENABLED", False),
            langfuse_public_key=os.getenv("LANGFUSE_PUBLIC_KEY", ""),
            langfuse_secret_key=os.getenv("LANGFUSE_SECRET_KEY", ""),
            langfuse_host=(
                os.getenv("LANGFUSE_BASE_URL")
                or os.getenv("LANGFUSE_HOST")
                or "https://cloud.langfuse.com"
            ),
            trace_dir=Path(os.getenv("TRACE_DIR", "logs/traces")),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            app_env=os.getenv("APP_ENV", "local").strip() or "local",
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings.load()
    if not settings.trace_dir.is_absolute():
        settings = Settings(
            **{
                **settings.__dict__,
                "trace_dir": settings.root / settings.trace_dir,
            }
        )
    settings.ensure_dirs()
    return settings


def build_llm(settings: Settings | None = None) -> ChatOllama:
    """Build the local Ollama chat model used by the RAG graph."""
    settings = settings or get_settings()
    return ChatOllama(
        model=settings.ollama_model,
        base_url=settings.ollama_base_url,
        temperature=settings.ollama_temperature,
        num_ctx=settings.ollama_num_ctx,
        num_predict=2000,
        reasoning=settings.ollama_think,
        stop=["\n\nQUESTION:", "\n<|im_end|>"],
    )


@lru_cache(maxsize=4)
def _cached_embeddings(model: str, base_url: str) -> OllamaEmbeddings:
    return OllamaEmbeddings(model=model, base_url=base_url)


def build_embeddings(settings: Settings | None = None) -> OllamaEmbeddings:
    """Build the shared Ollama embeddings model for ingestion and retrieval."""
    settings = settings or get_settings()
    return _cached_embeddings(settings.ollama_embed_model, settings.ollama_base_url)


def langfuse_callback_handler(
    session_id: str,
    tags: list[str],
    *,
    settings: Settings | None = None,
) -> Any | None:
    """Return the shared Langfuse LangChain ``CallbackHandler``.

    Langfuse v5 attaches ``session_id`` and ``tags`` through propagated trace
    attributes (``QueryTrace`` enters that context before invoking the graph),
    not through the handler constructor. The factory returns ``None`` when
    Langfuse is not configured so local-only runs keep working unchanged.
    """
    settings = settings or get_settings()
    if not settings.langfuse_ready:
        return None

    # Lazy import keeps Langfuse optional at module import time.
    from langfuse.langchain import CallbackHandler

    return CallbackHandler(public_key=settings.langfuse_public_key)
