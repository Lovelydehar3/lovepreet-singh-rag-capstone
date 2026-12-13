"""LangGraph orchestration for the policy RAG pipeline.

Flow:
    scope guard
      -> metadata filter extraction
      -> filtered retrieval (with safe relaxation)
      -> grounded generation
      -> deterministic citation verification
      -> one repair attempt if verification fails
      -> finalize (answer with verified citations, or refusal)

The graph only orchestrates. All citations shown to the user come from chunk
metadata, never from model-written page or section numbers.
"""

import logging
import time
from dataclasses import asdict
from typing import Any, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_ollama import ChatOllama
from langgraph.graph import END, START, StateGraph

from src.config import Settings, get_settings
from src.observability import langfuse_observation
from src.prompts import build_answer_prompt, build_repair_prompt
from src.rag.citations import (
    citations_for_answer,
    is_refusal,
    refusal_reason,
    verification_issues_text,
    verify_answer,
)
from src.rag.filters import FilterExtractor
from src.rag.retriever import Retriever
from src.rag.scope import check_scope
from src.rag.text import strip_reasoning
from src.schemas import (
    Citation,
    FilterDecision,
    RetrievedChunk,
    TokenUsage,
    VerificationResult,
)
from src.usage import usage_from_message

logger = logging.getLogger(__name__)


class RAGState(TypedDict, total=False):
    question: str
    session_id: str
    tags: list[str]

    scope_blocked: bool
    scope_reason: str

    filters: FilterDecision
    filter_stage: str
    filter_relaxed: bool
    filter_attempts: list[dict[str, Any]]
    filter_ms: float
    filter_usage: TokenUsage

    chunks: list[RetrievedChunk]
    retrieval_top_score: float
    retrieval_rescued: list[dict[str, Any]]
    retrieval_ms: float

    answer: str
    refusal: bool
    refusal_reason: str
    error: str

    verification: VerificationResult
    citations: list[Citation]
    verification_ms: float
    repair_attempts: int

    generation_usage: TokenUsage
    generation_ms: float


def _message_text(message: Any) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
        content = "\n".join(parts)
    return strip_reasoning(str(content)).strip()


def _refusal_message(reason: str) -> str:
    return (
        "I can't answer this from the indexed Cendara University documents. "
        f"{reason.strip()}"
    ).strip()


def _invoke(
    llm: ChatOllama,
    system: str,
    user: str,
    config: RunnableConfig | None,
) -> Any:
    return llm.invoke(
        [SystemMessage(content=system), HumanMessage(content=user)],
        config=config or {},
    )


def build_graph(
    *,
    extractor: FilterExtractor,
    retriever: Retriever,
    llm: ChatOllama,
    settings: Settings | None = None,
):
    settings = settings or get_settings()

    def scope_node(state: RAGState) -> dict[str, Any]:
        with langfuse_observation(
            "guardrail",
            "scope-guard",
            settings=settings,
            input=state["question"],
        ) as obs:
            decision = check_scope(state["question"], settings)
            obs.update(
                output={
                    "blocked": decision.blocked,
                    "kind": decision.kind,
                    "matched": decision.matched,
                    "reason": decision.reason,
                }
            )
        if decision.blocked:
            return {
                "scope_blocked": True,
                "scope_reason": decision.reason,
                "refusal": True,
                "refusal_reason": decision.reason,
            }
        return {"scope_blocked": False, "scope_reason": "", "refusal": False}

    def extract_node(state: RAGState) -> dict[str, Any]:
        started = time.perf_counter()
        with langfuse_observation(
            "chain",
            "metadata-filter-extraction",
            settings=settings,
            input=state["question"],
        ) as obs:
            try:
                extraction = extractor.extract(state["question"])
            except Exception as exc:  # Ollama may be down; rules still work.
                logger.warning("LLM filter extraction failed, using rules only: %s", exc)
                extraction = FilterExtractor(
                    settings, use_llm=False
                ).extract(state["question"])
            filter_ms = round((time.perf_counter() - started) * 1000, 2)
            obs.update(
                output=extraction.decision.model_dump(mode="json"),
                metadata={
                    "filter_ms": filter_ms,
                    "token_usage": extraction.token_usage.model_dump(),
                },
            )
        return {
            "filters": extraction.decision,
            "filter_usage": extraction.token_usage,
            "filter_ms": filter_ms,
        }

    def retrieve_node(state: RAGState) -> dict[str, Any]:
        filters = state.get("filters") or FilterDecision()
        try:
            outcome = retriever.retrieve(state["question"], filters)
        except Exception as exc:
            logger.exception("Retrieval failed")
            return {
                "chunks": [],
                "retrieval_top_score": 0.0,
                "retrieval_rescued": [],
                "retrieval_ms": 0.0,
                "filter_attempts": [],
                "refusal": True,
                "refusal_reason": f"Retrieval failed: {exc}",
            }

        attempts = [asdict(attempt) for attempt in outcome.attempts]
        enough_evidence = bool(outcome.chunks) and (
            outcome.top_score >= settings.min_relevance
        )
        update: dict[str, Any] = {
            "chunks": outcome.chunks,
            "filter_stage": outcome.stage,
            "filter_relaxed": outcome.relaxed,
            "filter_attempts": attempts,
            "retrieval_top_score": round(outcome.top_score, 4),
            "retrieval_rescued": outcome.rescued,
            "retrieval_ms": round(outcome.latency_ms, 2),
        }
        if not enough_evidence:
            update.update(
                {
                    "refusal": True,
                    "refusal_reason": (
                        "No indexed passage was relevant enough to answer this "
                        f"question (best similarity {outcome.top_score:.2f}; "
                        f"required {settings.min_relevance:.2f})."
                    ),
                }
            )
        return update

    def generate_node(
        state: RAGState, config: RunnableConfig | None = None
    ) -> dict[str, Any]:
        chunks = state.get("chunks") or []
        system, user = build_answer_prompt(state["question"], chunks)
        started = time.perf_counter()
        try:
            response = _invoke(llm, system, user, config)
        except Exception as exc:
            logger.exception("Answer generation failed")
            return {
                "refusal": True,
                "refusal_reason": (
                    "The local language model call failed. Is Ollama running? "
                    f"({exc})"
                ),
                "generation_ms": round((time.perf_counter() - started) * 1000, 2),
            }
        answer = _message_text(response)
        usage = usage_from_message(response)
        update: dict[str, Any] = {
            "answer": answer,
            "generation_usage": usage,
            "generation_ms": round((time.perf_counter() - started) * 1000, 2),
        }
        if not answer:
            update.update(
                {
                    "refusal": True,
                    "refusal_reason": "The local model returned an empty answer.",
                }
            )
        elif is_refusal(answer):
            update.update(
                {
                    "refusal": True,
                    "refusal_reason": refusal_reason(answer),
                }
            )
        return update

    def verify_node(state: RAGState) -> dict[str, Any]:
        started = time.perf_counter()
        answer = state.get("answer", "")
        chunks = state.get("chunks") or []
        with langfuse_observation(
            "evaluator",
            "citation-verifier",
            settings=settings,
            input={
                "answer": answer,
                "evidence_ids": [chunk.source_id for chunk in chunks],
            },
        ) as obs:
            verification = verify_answer(answer, chunks)
            verification_ms = round((time.perf_counter() - started) * 1000, 2)
            obs.update(
                output=verification.model_dump(mode="json"),
                metadata={"verification_ms": verification_ms},
            )
        update: dict[str, Any] = {
            "verification": verification,
            "verification_ms": verification_ms,
        }
        if verification.passed:
            update["citations"] = citations_for_answer(answer, chunks)
        return update

    def repair_node(
        state: RAGState, config: RunnableConfig | None = None
    ) -> dict[str, Any]:
        issues = verification_issues_text(state.get("verification") or VerificationResult())
        chunks = state.get("chunks") or []
        system, user = build_repair_prompt(
            state["question"],
            chunks,
            state.get("answer", ""),
            issues,
        )
        started = time.perf_counter()
        try:
            response = _invoke(llm, system, user, config)
        except Exception as exc:
            logger.exception("Repair generation failed")
            return {
                "repair_attempts": state.get("repair_attempts", 0) + 1,
                "generation_ms": round(
                    state.get("generation_ms", 0.0)
                    + (time.perf_counter() - started) * 1000,
                    2,
                ),
                "refusal": True,
                "refusal_reason": f"The repair model call failed: {exc}",
            }

        answer = _message_text(response)
        usage = usage_from_message(response)
        current = state.get("generation_usage") or TokenUsage()
        update: dict[str, Any] = {
            "answer": answer,
            "repair_attempts": state.get("repair_attempts", 0) + 1,
            "generation_usage": current.merge(usage),
            "generation_ms": round(
                state.get("generation_ms", 0.0)
                + (time.perf_counter() - started) * 1000,
                2,
            ),
        }
        if not answer or is_refusal(answer):
            update.update(
                {
                    "refusal": True,
                    "refusal_reason": (
                        refusal_reason(answer)
                        if answer
                        else "The repair attempt returned an empty answer."
                    ),
                }
            )
        return update

    def finalize_node(state: RAGState) -> dict[str, Any]:
        verification = state.get("verification") or VerificationResult()
        if state.get("refusal"):
            return {"citations": []}
        if not verification.passed:
            issues = verification_issues_text(verification)
            return {
                "refusal": True,
                "refusal_reason": (
                    "The draft answer did not pass deterministic citation "
                    "verification after one repair attempt. "
                    + (" ".join(issues) if issues else "")
                ).strip(),
                "citations": [],
            }
        if not state.get("citations"):
            return {
                "refusal": True,
                "refusal_reason": "The answer contained no valid source citations.",
                "citations": [],
            }
        return {}

    def after_scope(state: RAGState) -> str:
        return "finalize" if state.get("refusal") else "extract"

    def after_retrieve(state: RAGState) -> str:
        return "finalize" if state.get("refusal") else "generate"

    def after_generate(state: RAGState) -> str:
        return "finalize" if state.get("refusal") else "verify"

    def after_verify(state: RAGState) -> str:
        verification = state.get("verification") or VerificationResult()
        if verification.passed:
            return "finalize"
        if state.get("repair_attempts", 0) < 1:
            return "repair"
        return "finalize"

    builder = StateGraph(RAGState)
    builder.add_node("scope", scope_node)
    builder.add_node("extract", extract_node)
    builder.add_node("retrieve", retrieve_node)
    builder.add_node("generate", generate_node)
    builder.add_node("verify", verify_node)
    builder.add_node("repair", repair_node)
    builder.add_node("finalize", finalize_node)

    builder.add_edge(START, "scope")
    builder.add_conditional_edges("scope", after_scope, {"finalize": "finalize", "extract": "extract"})
    builder.add_edge("extract", "retrieve")
    builder.add_conditional_edges(
        "retrieve", after_retrieve, {"finalize": "finalize", "generate": "generate"}
    )
    builder.add_conditional_edges(
        "generate", after_generate, {"finalize": "finalize", "verify": "verify"}
    )
    builder.add_conditional_edges(
        "verify", after_verify, {"finalize": "finalize", "repair": "repair"}
    )
    builder.add_edge("repair", "verify")
    builder.add_edge("finalize", END)

    return builder.compile()


def build_llm(settings: Settings | None = None) -> ChatOllama:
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


def initial_state(question: str, session_id: str, tags: list[str]) -> RAGState:
    return {
        "question": question,
        "session_id": session_id,
        "tags": tags,
        "filters": FilterDecision(),
        "chunks": [],
        "citations": [],
        "repair_attempts": 0,
        "filter_attempts": [],
        "retrieval_rescued": [],
        "refusal": False,
        "refusal_reason": "",
        "answer": "",
        "generation_ms": 0.0,
        "filter_ms": 0.0,
        "retrieval_ms": 0.0,
        "verification_ms": 0.0,
        "filter_usage": TokenUsage(),
        "generation_usage": TokenUsage(),
    }
