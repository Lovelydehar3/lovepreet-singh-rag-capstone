"""Trace recording with a local JSON fallback and optional Langfuse export.

Every query produces a complete local JSON trace under logs/traces/. When
Langfuse keys are configured, the same query is also exported through the
Langfuse v5 SDK (``start_as_current_observation`` + ``propagate_attributes``
+ ``CallbackHandler``), capturing nested guardrail, filter, retriever,
embedding, generation, and citation-verifier observations plus trace scores.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from src.config import Settings, get_settings
from src.schemas import RAGResult

logger = logging.getLogger(__name__)


class _NoOpObservation:
    """Fallback observation object used when Langfuse tracing is inactive."""

    def update(self, **_kwargs: Any) -> _NoOpObservation:
        return self

    def score_trace(self, **_kwargs: Any) -> None:
        return None


@lru_cache(maxsize=4)
def _cached_langfuse_client(
    public_key: str,
    secret_key: str,
    base_url: str,
    environment: str,
    release: str,
) -> Any:
    from langfuse import Langfuse

    return Langfuse(
        public_key=public_key,
        secret_key=secret_key,
        base_url=base_url,
        environment=environment,
        release=release,
    )


def get_langfuse_client(settings: Settings | None = None) -> Any | None:
    """Return a cached Langfuse v5 client when credentials are configured."""
    settings = settings or get_settings()
    if not settings.langfuse_ready:
        return None
    return _cached_langfuse_client(
        settings.langfuse_public_key,
        settings.langfuse_secret_key,
        settings.langfuse_host,
        settings.app_env,
        f"campus-policy-rag-{settings.prompt_version}",
    )


@contextmanager
def langfuse_observation(
    as_type: str,
    name: str,
    *,
    settings: Settings | None = None,
    input: Any = None,
    metadata: dict[str, Any] | None = None,
    model: str | None = None,
) -> Iterator[Any]:
    """Open a nested Langfuse observation when tracing is active in the current context."""
    settings = settings or get_settings()
    if not getattr(settings, "langfuse_ready", False):
        yield _NoOpObservation()
        return

    try:
        from opentelemetry import trace as otel_trace

        if not otel_trace.get_current_span().get_span_context().is_valid:
            yield _NoOpObservation()
            return

        from langfuse import get_client

        client = get_client(public_key=settings.langfuse_public_key)
        kwargs: dict[str, Any] = {
            "as_type": as_type,
            "name": name,
            "input": input,
            "metadata": metadata,
        }
        if model:
            kwargs["model"] = model
        cm = client.start_as_current_observation(**kwargs)
    except Exception as exc:  # pragma: no cover - telemetry best effort
        logger.debug("Skipping Langfuse observation '%s': %s", name, exc)
        yield _NoOpObservation()
        return

    obs = cm.__enter__()
    try:
        yield obs
    finally:
        try:
            cm.__exit__(None, None, None)
        except Exception as exc:  # pragma: no cover - telemetry best effort
            logger.debug("Failed closing Langfuse observation '%s': %s", name, exc)


class QueryTrace:
    """One query trace: local JSON always, Langfuse when configured."""

    def __init__(
        self,
        question: str,
        *,
        session_id: str,
        tags: list[str],
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.question = question
        self.session_id = session_id
        self.tags = tags
        self.trace_id = uuid.uuid4().hex
        self.started_at = datetime.now(UTC)
        self.langfuse_client = None
        self.langfuse_handler = None
        self._span_cm = None
        self._propagate_cm = None
        self._root = None
        self.langfuse_enabled = False
        self.langfuse_error = ""
        self.trace_url = ""
        self.trace_path: Path | None = None

    # ------------------------------------------------------------------ context
    def __enter__(self) -> QueryTrace:
        if not self.settings.langfuse_ready:
            return self
        try:
            from langfuse import propagate_attributes
            from langfuse.langchain import CallbackHandler
            from opentelemetry import trace as otel_trace

            self.langfuse_client = get_langfuse_client(self.settings)
            if self.langfuse_client is None:
                return self

            nested_in_trace = (
                otel_trace.get_current_span().get_span_context().is_valid
            )
            self._span_cm = self.langfuse_client.start_as_current_observation(
                name="campus-policy-query",
                as_type="span",
                input=self.question,
                metadata={
                    "session_id": self.session_id,
                    "tags": self.tags,
                    "model": self.settings.ollama_model,
                    "prompt_version": self.settings.prompt_version,
                },
            )
            self._root = self._span_cm.__enter__()
            if getattr(self._root, "trace_id", None):
                self.trace_id = str(self._root.trace_id)

            propagate_kwargs: dict[str, Any] = {
                "session_id": self.session_id,
                "tags": self.tags,
                "environment": self.settings.app_env,
                "version": self.settings.prompt_version,
            }
            if not nested_in_trace:
                propagate_kwargs["trace_name"] = "campus-policy-query"

            self._propagate_cm = propagate_attributes(**propagate_kwargs)
            self._propagate_cm.__enter__()

            self.langfuse_handler = CallbackHandler(
                public_key=self.settings.langfuse_public_key
            )
            self.langfuse_enabled = True
        except Exception as exc:  # pragma: no cover - depends on external service
            logger.warning(
                "Langfuse initialization failed; using local trace only: %s", exc
            )
            self.langfuse_error = str(exc)
            self._close_langfuse()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self._close_langfuse()

    def _close_langfuse(self) -> None:
        try:
            if self._propagate_cm is not None:
                self._propagate_cm.__exit__(None, None, None)
        except Exception as exc:  # pragma: no cover
            logger.warning("Langfuse attribute propagation close failed: %s", exc)
        finally:
            self._propagate_cm = None

        try:
            if self._span_cm is not None:
                self._span_cm.__exit__(None, None, None)
        except Exception as exc:  # pragma: no cover
            logger.warning("Langfuse span close failed: %s", exc)
        finally:
            self._span_cm = None
            self._root = None

        try:
            if self.langfuse_client is not None:
                self.langfuse_client.flush()
        except Exception as exc:  # pragma: no cover
            logger.warning("Langfuse flush failed: %s", exc)

    @property
    def callbacks(self) -> list[Any]:
        return [self.langfuse_handler] if self.langfuse_handler is not None else []

    def _score_trace(self, result: RAGResult) -> None:
        if self._root is None:
            return
        self._root.score_trace(
            name="refusal",
            value=1.0 if result.refusal else 0.0,
            data_type="NUMERIC",
            comment=result.refusal_reason[:200] if result.refusal_reason else None,
        )
        self._root.score_trace(
            name="repair_attempts",
            value=float(result.repair_attempts),
            data_type="NUMERIC",
        )
        if result.evidence or result.retrieval_top_score > 0:
            self._root.score_trace(
                name="retrieval_top_score",
                value=round(float(result.retrieval_top_score), 4),
                data_type="NUMERIC",
            )
        if not result.scope_blocked and (
            result.verification.cited_ids or result.verification.issues or not result.refusal
        ):
            self._root.score_trace(
                name="citation_verified",
                value=1.0 if result.verification.passed else 0.0,
                data_type="NUMERIC",
            )

    # -------------------------------------------------------------------- result
    def finish(self, result: RAGResult) -> RAGResult:
        result.trace_id = self.trace_id
        result.trace_path = str(self._local_path())
        if self.langfuse_enabled and self.langfuse_client is not None:
            try:
                if self._root is not None:
                    self._root.update(
                        output=result.answer,
                        metadata={
                            "session_id": self.session_id,
                            "tags": self.tags,
                            "refusal": result.refusal,
                            "refusal_reason": result.refusal_reason,
                            "scope_blocked": result.scope_blocked,
                            "citations": [
                                {
                                    "source_id": citation.source_id,
                                    "filename": citation.filename,
                                    "page": citation.page,
                                    "section": citation.section_path,
                                }
                                for citation in result.citations
                            ],
                            "filters": result.filters.model_dump(mode="json"),
                            "filter_stage": result.filter_stage,
                            "filter_relaxed": result.filter_relaxed,
                            "retrieval_latency_ms": result.timings.retrieval_ms,
                            "retrieval_top_score": result.retrieval_top_score,
                            "retrieval_attempts": result.retrieval_attempts,
                            "retrieval_rescued": result.retrieval_rescued,
                            "top_k_chunks": [
                                {
                                    "source_id": chunk.source_id,
                                    "filename": chunk.filename,
                                    "page": chunk.page,
                                    "section": chunk.section_path,
                                    "score": chunk.score,
                                }
                                for chunk in result.evidence
                            ],
                            "token_usage": result.token_usage.model_dump(),
                            "timings_ms": result.timings.model_dump(),
                            "verification": result.verification.model_dump(mode="json"),
                            "repair_attempts": result.repair_attempts,
                            "prompt_version": result.prompt_version,
                        },
                    )
                    self._score_trace(result)
            except Exception as exc:  # pragma: no cover
                logger.warning("Langfuse result export failed: %s", exc)
                self.langfuse_error = str(exc)

            try:
                self.trace_url = (
                    self.langfuse_client.get_trace_url(trace_id=self.trace_id) or ""
                )
                result.langfuse_trace_url = self.trace_url
            except Exception as exc:  # pragma: no cover
                logger.debug("Langfuse trace URL lookup failed: %s", exc)

        self._write_local(result)
        return result

    def _local_path(self) -> Path:
        return self.settings.trace_dir / f"trace_{self.trace_id}.json"

    def _write_local(self, result: RAGResult) -> None:
        payload = {
            "trace_id": self.trace_id,
            "session_id": self.session_id,
            "tags": self.tags,
            "created_at_utc": self.started_at.isoformat(timespec="seconds"),
            "app": {
                "model": self.settings.ollama_model,
                "embedding_model": self.settings.ollama_embed_model,
                "prompt_version": result.prompt_version,
            },
            "langfuse": {
                "enabled": self.langfuse_enabled,
                "trace_url": self.trace_url,
                "error": self.langfuse_error,
            },
            "result": result.to_dict(),
        }
        path = self._local_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        self.trace_path = path


def latest_trace_files(settings: Settings | None = None, limit: int = 10) -> list[Path]:
    settings = settings or get_settings()
    files = sorted(
        settings.trace_dir.glob("trace_*.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    return files[:limit]
