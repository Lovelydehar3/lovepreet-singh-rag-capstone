"""High-level query engine used by the CLI, Streamlit app, and evaluation."""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass
from functools import lru_cache

from src.config import Settings, get_settings
from src.observability import QueryTrace
from src.prompts import PROMPT_VERSION
from src.rag.filters import FilterExtractor
from src.rag.graph import RAGState, build_graph, build_llm, initial_state
from src.rag.retriever import Retriever
from src.schemas import (
    Citation,
    FilterDecision,
    RAGResult,
    RetrievedChunk,
    Timings,
    TokenUsage,
    VerificationResult,
)

logger = logging.getLogger(__name__)


def format_refusal(reason: str) -> str:
    reason = (reason or "").strip()
    if reason.casefold().startswith(("i can't answer", "i cannot answer")):
        return reason
    if not reason:
        return (
            "I can't answer this from the indexed Cendara University documents. "
            "No sufficiently supported answer was found."
        )
    return (
        "I can't answer this from the indexed Cendara University documents.\n\n"
        f"{reason}"
    )


@dataclass
class Components:
    settings: Settings
    extractor: FilterExtractor
    retriever: Retriever
    llm: object
    graph: object


def build_components(settings: Settings | None = None) -> Components:
    settings = settings or get_settings()
    extractor = FilterExtractor(settings)
    retriever = Retriever(settings)
    llm = build_llm(settings)
    graph = build_graph(extractor=extractor, retriever=retriever, llm=llm, settings=settings)
    return Components(
        settings=settings, extractor=extractor, retriever=retriever, llm=llm, graph=graph
    )


@lru_cache(maxsize=1)
def get_components() -> Components:
    return build_components()


class PolicyRAG:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.components = build_components(self.settings)

    def answer(
        self,
        question: str,
        *,
        session_id: str | None = None,
        tags: list[str] | None = None,
    ) -> RAGResult:
        question = (question or "").strip()
        session_id = session_id or f"session-{uuid.uuid4().hex[:12]}"
        tags = tags or ["campus-policy-rag"]

        started = time.perf_counter()
        trace = QueryTrace(
            question, session_id=session_id, tags=tags, settings=self.settings
        )
        with trace:
            state: RAGState = initial_state(question, session_id, tags)
            config = {
                "run_name": "campus-policy-rag-graph",
                "callbacks": trace.callbacks,
                "metadata": {
                    "langfuse_session_id": session_id,
                    "langfuse_tags": tags,
                },
            }
            try:
                final = self.components.graph.invoke(state, config=config)
            except Exception as exc:
                logger.exception("RAG graph failed")
                final = {
                    **state,
                    "refusal": True,
                    "refusal_reason": f"The query pipeline failed: {exc}",
                }
            total_ms = round((time.perf_counter() - started) * 1000, 2)
            result = self._to_result(
                question, session_id, final, total_ms=total_ms
            )
            return trace.finish(result)

    def _to_result(
        self,
        question: str,
        session_id: str,
        state: dict,
        *,
        total_ms: float,
    ) -> RAGResult:
        filters: FilterDecision = state.get("filters") or FilterDecision()
        chunks: list[RetrievedChunk] = state.get("chunks") or []
        verification: VerificationResult = (
            state.get("verification") or VerificationResult()
        )
        citations: list[Citation] = state.get("citations") or []
        refusal = bool(state.get("refusal"))
        reason = str(state.get("refusal_reason") or "")
        draft = str(state.get("answer") or "")

        answer = format_refusal(reason) if refusal else draft
        if refusal:
            citations = []

        filter_usage = state.get("filter_usage") or TokenUsage()
        generation_usage = state.get("generation_usage") or TokenUsage()
        usage = filter_usage.merge(generation_usage)

        timings = Timings(
            filter_ms=round(float(state.get("filter_ms") or 0.0), 2),
            retrieval_ms=round(float(state.get("retrieval_ms") or 0.0), 2),
            generation_ms=round(float(state.get("generation_ms") or 0.0), 2),
            verification_ms=round(float(state.get("verification_ms") or 0.0), 2),
            total_ms=total_ms,
        )

        return RAGResult(
            question=question,
            answer=answer,
            draft_answer=draft,
            refusal=refusal,
            refusal_reason=reason,
            citations=citations,
            evidence=chunks,
            filters=filters,
            filter_stage=str(state.get("filter_stage") or "none"),
            filter_relaxed=bool(state.get("filter_relaxed")),
            retrieval_top_score=float(state.get("retrieval_top_score") or 0.0),
            retrieval_attempts=list(state.get("filter_attempts") or []),
            retrieval_rescued=list(state.get("retrieval_rescued") or []),
            scope_blocked=bool(state.get("scope_blocked")),
            scope_reason=str(state.get("scope_reason") or ""),
            verification=verification,
            token_usage=usage,
            timings=timings,
            session_id=session_id,
            model=self.settings.ollama_model,
            prompt_version=PROMPT_VERSION,
            repair_attempts=int(state.get("repair_attempts") or 0),
        )
