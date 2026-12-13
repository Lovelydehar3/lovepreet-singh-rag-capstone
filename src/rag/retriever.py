"""Persistent Chroma retrieval with metadata filters and safe relaxation."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from functools import lru_cache

import chromadb
from chromadb.config import Settings as ChromaSettings
from langchain_ollama import OllamaEmbeddings

from src.config import Settings, get_settings
from src.observability import langfuse_observation
from src.schemas import FilterDecision, RetrievedChunk


class IndexNotFound(RuntimeError):
    """Raised when the persistent Chroma collection has not been built."""


@dataclass
class RetrievalAttempt:
    stage: str
    where: dict | None
    result_count: int
    top_score: float
    latency_ms: float


@dataclass
class RetrievalOutcome:
    chunks: list[RetrievedChunk] = field(default_factory=list)
    stage: str = "unfiltered"
    relaxed: bool = False
    top_score: float = 0.0
    satisfied: bool = False
    attempts: list[RetrievalAttempt] = field(default_factory=list)
    rescued: list[dict] = field(default_factory=list)
    latency_ms: float = 0.0


@lru_cache(maxsize=4)
def get_chroma_client(path: str) -> chromadb.ClientAPI:
    return chromadb.PersistentClient(
        path=path,
        settings=ChromaSettings(anonymized_telemetry=False, allow_reset=True),
    )


@lru_cache(maxsize=4)
def get_embeddings(
    model: str, base_url: str
) -> OllamaEmbeddings:
    return OllamaEmbeddings(model=model, base_url=base_url)


def get_collection(
    settings: Settings | None = None,
    *,
    create: bool = False,
) -> chromadb.Collection:
    settings = settings or get_settings()
    client = get_chroma_client(str(settings.chroma_dir))
    try:
        collection = client.get_collection(settings.chroma_collection)
    except Exception as exc:
        if not create:
            raise IndexNotFound(
                f"Chroma collection '{settings.chroma_collection}' not found. "
                "Run: python -m src.rag.ingest --reset"
            ) from exc
        try:
            collection = client.create_collection(
                name=settings.chroma_collection,
                metadata={"hnsw:space": "cosine"},
            )
        except TypeError:
            collection = client.create_collection(name=settings.chroma_collection)
    if not create and collection.count() == 0:
        raise IndexNotFound(
            f"Chroma collection '{settings.chroma_collection}' is empty. "
            "Run: python -m src.rag.ingest --reset"
        )
    return collection


def _stage_label(doc_ids: list[str], categories: list[str], sections: list[str]) -> str:
    parts = []
    if doc_ids:
        parts.append("doc")
    if categories:
        parts.append("category")
    if sections:
        parts.append("section")
    return "+".join(parts) if parts else "unfiltered"


def _build_where(
    doc_ids: list[str], categories: list[str], sections: list[str]
) -> dict | None:
    clauses: list[dict] = []
    if doc_ids:
        clauses.append({"doc_id": {"$in": doc_ids}})
    if categories:
        clauses.append({"category": {"$in": categories}})
    if sections:
        clauses.append({"section_leaf": {"$in": sections}})
    if not clauses:
        return None
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


def filter_stages(filters: FilterDecision) -> list[tuple[str, dict | None]]:
    """Return metadata-filter stages from strictest to broadest."""
    base = _build_where(filters.doc_ids, filters.categories, [])
    full = _build_where(
        filters.doc_ids,
        filters.categories,
        filters.sections if filters.strict_sections else [],
    )
    stages: list[tuple[str, dict | None]] = []
    if full and full != base:
        stages.append(
            (
                _stage_label(
                    filters.doc_ids,
                    filters.categories,
                    filters.sections if filters.strict_sections else [],
                ),
                full,
            )
        )
    if base:
        stages.append((_stage_label(filters.doc_ids, filters.categories, []), base))
    stages.append(("unfiltered", None))
    # Remove duplicates while preserving order.
    seen = set()
    unique = []
    for label, where in stages:
        key = repr(where)
        if key not in seen:
            seen.add(key)
            unique.append((label, where))
    return unique


FILTER_SCORE_MARGIN = 0.03
"""How much retrieval quality a metadata filter may lose before we bypass it.

A narrow metadata filter can look confident yet exclude the one chunk that
actually answers the question. After scoring every stage, we only accept a
filtered stage when its top similarity is within this margin of the unfiltered
top similarity. Otherwise the unfiltered candidates win and the outcome is
marked as relaxed. This is deterministic and cheap: the query embedding is
reused for every stage.
"""


def _row_chunk_id(row: dict) -> str:
    metadata = row.get("metadata") or {}
    return str(metadata.get("chunk_id") or row.get("chunk_id", ""))


def _select_with_rescue(
    selected_rows: list[dict],
    unfiltered_rows: list[dict],
    *,
    top_k: int,
    min_relevance: float,
) -> tuple[list[dict], list[dict]]:
    """Add strong global candidates that the metadata filter excluded.

    The rescue is intentionally narrow: only the global top-3 are considered,
    they must beat both the relevance floor and the weakest currently selected
    row, and duplicates are ignored. Rescued rows replace the lowest-ranked
    filtered rows when the combined list exceeds ``top_k``.
    """
    if not selected_rows:
        return [], []

    floor = min(row["score"] for row in selected_rows)
    selected_ids = {_row_chunk_id(row) for row in selected_rows}
    rescued: list[dict] = []
    for row in sorted(
        unfiltered_rows, key=lambda item: item["score"], reverse=True
    )[:3]:
        chunk_id = _row_chunk_id(row)
        if chunk_id in selected_ids:
            continue
        if row["score"] <= min_relevance or row["score"] <= floor:
            continue
        rescued.append(row)
        selected_ids.add(chunk_id)

    if not rescued:
        return selected_rows, []

    overflow = len(selected_rows) + len(rescued) - top_k
    kept_filtered = selected_rows
    if overflow > 0:
        kept_filtered = sorted(
            selected_rows, key=lambda row: row["score"]
        )[overflow:]
    combined = sorted(
        kept_filtered + rescued, key=lambda row: row["score"], reverse=True
    )
    return combined[:top_k], rescued


class Retriever:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.collection = get_collection(self.settings)
        self.embeddings = get_embeddings(
            self.settings.ollama_embed_model, self.settings.ollama_base_url
        )

    def _query(
        self,
        query_embedding: list[float],
        where: dict | None,
        n_results: int,
    ) -> list[dict]:
        count = self.collection.count()
        if count == 0:
            return []
        kwargs = {
            "query_embeddings": [query_embedding],
            "n_results": max(1, min(n_results, count)),
            "include": ["documents", "metadatas", "distances"],
        }
        if where:
            kwargs["where"] = where
        result = self.collection.query(**kwargs)
        ids = (result.get("ids") or [[]])[0]
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        rows: list[dict] = []
        for chunk_id, document, metadata, distance in zip(
            ids, documents, metadatas, distances, strict=False
        ):
            if not document or not metadata:
                continue
            score = max(0.0, min(1.0, 1.0 - float(distance)))
            rows.append(
                {
                    "chunk_id": chunk_id,
                    "document": document,
                    "metadata": metadata,
                    "distance": float(distance),
                    "score": score,
                }
            )
        return rows

    def _embed_query(self, question: str) -> list[float]:
        with langfuse_observation(
            "embedding",
            "ollama-query-embedding",
            settings=self.settings,
            model=getattr(self.settings, "ollama_embed_model", None),
            input=question,
            metadata={"base_url": getattr(self.settings, "ollama_base_url", "")},
        ) as obs:
            vector = self.embeddings.embed_query(question)
            obs.update(output={"dimensions": len(vector)})
            return vector

    def retrieve(
        self,
        question: str,
        filters: FilterDecision,
        *,
        top_k: int | None = None,
        fetch_k: int | None = None,
        min_relevance: float | None = None,
    ) -> RetrievalOutcome:
        top_k = top_k or self.settings.top_k
        fetch_k = fetch_k or max(self.settings.fetch_k, top_k)
        min_relevance = (
            self.settings.min_relevance if min_relevance is None else min_relevance
        )
        with langfuse_observation(
            "retriever",
            "chroma-policy-retrieval",
            settings=self.settings,
            input=question,
            metadata={
                "collection": getattr(self.settings, "chroma_collection", ""),
                "top_k": top_k,
                "fetch_k": fetch_k,
                "min_relevance": min_relevance,
                "filters": filters.model_dump(mode="json"),
            },
        ) as obs:
            started = time.perf_counter()
            query_embedding = self._embed_query(question)

            outcome = RetrievalOutcome()
            stages = filter_stages(filters)
            evaluations: list[tuple[str, dict | None, list[dict], float]] = []

            for stage, where in stages:
                stage_started = time.perf_counter()
                rows = self._query(query_embedding, where, fetch_k)
                stage_latency = (time.perf_counter() - stage_started) * 1000
                top_score = max((row["score"] for row in rows), default=0.0)
                evaluations.append((stage, where, rows, top_score))
                outcome.attempts.append(
                    RetrievalAttempt(
                        stage=stage,
                        where=where,
                        result_count=len(rows),
                        top_score=round(top_score, 4),
                        latency_ms=round(stage_latency, 2),
                    )
                )

            unfiltered_top = next(
                (top for stage, _, _, top in evaluations if stage == "unfiltered"), 0.0
            )

            chosen: tuple[str, dict | None, list[dict], float] | None = None
            for evaluation in evaluations:
                stage, _, rows, top_score = evaluation
                if not rows or top_score < min_relevance:
                    continue
                if stage != "unfiltered" and unfiltered_top - top_score > FILTER_SCORE_MARGIN:
                    continue
                chosen = evaluation
                break

            if chosen is not None:
                stage, _, rows, top_score = chosen
                selected_rows = rows[:top_k]
                rescued_ids: set[str] = set()
                if stage != "unfiltered":
                    unfiltered_rows = next(
                        (
                            candidate_rows
                            for label, _, candidate_rows, _ in evaluations
                            if label == "unfiltered"
                        ),
                        [],
                    )
                    selected_rows, rescued = _select_with_rescue(
                        selected_rows,
                        unfiltered_rows,
                        top_k=top_k,
                        min_relevance=min_relevance,
                    )
                    rescued_ids = {_row_chunk_id(row) for row in rescued}
                outcome.chunks = self._to_chunks(
                    selected_rows, filters, no_boost_ids=rescued_ids
                )
                outcome.stage = stage
                outcome.relaxed = stage != stages[0][0]
                outcome.top_score = top_score
                outcome.satisfied = True
                outcome.rescued = [
                    {"chunk_id": chunk.chunk_id, "score": chunk.score}
                    for chunk in outcome.chunks
                    if chunk.chunk_id in rescued_ids
                ]
            else:
                best = max(evaluations, key=lambda item: item[3], default=None)
                if best is not None:
                    stage, _, rows, top_score = best
                    outcome.chunks = self._to_chunks(rows[:top_k], filters)
                    outcome.stage = stage
                    outcome.relaxed = stage != stages[0][0]
                    outcome.top_score = max(0.0, top_score)
                    outcome.satisfied = False

            outcome.latency_ms = (time.perf_counter() - started) * 1000
            obs.update(
                output=[
                    {
                        "source_id": chunk.source_id,
                        "chunk_id": chunk.chunk_id,
                        "filename": chunk.filename,
                        "page": chunk.page,
                        "section_path": chunk.section_path,
                        "score": chunk.score,
                    }
                    for chunk in outcome.chunks
                ],
                metadata={
                    "stage": outcome.stage,
                    "relaxed": outcome.relaxed,
                    "satisfied": outcome.satisfied,
                    "top_score": round(outcome.top_score, 4),
                    "latency_ms": round(outcome.latency_ms, 2),
                    "attempts": [asdict(attempt) for attempt in outcome.attempts],
                    "rescued": outcome.rescued,
                },
            )
            return outcome

    def _to_chunks(
        self,
        rows: list[dict],
        filters: FilterDecision,
        *,
        no_boost_ids: set[str] | None = None,
    ) -> list[RetrievedChunk]:
        if not rows:
            return []
        no_boost_ids = no_boost_ids or set()
        if filters.sections and not filters.strict_sections:
            wanted = {section.casefold() for section in filters.sections}
            for row in rows:
                if _row_chunk_id(row) in no_boost_ids:
                    continue
                if str(row["metadata"].get("section_leaf", "")).casefold() in wanted:
                    row["score"] = min(1.0, row["score"] + 0.04)
        rows = sorted(rows, key=lambda row: row["score"], reverse=True)
        chunks: list[RetrievedChunk] = []
        for rank, row in enumerate(rows, start=1):
            metadata = row["metadata"]
            chunks.append(
                RetrievedChunk(
                    source_id=f"S{rank}",
                    chunk_id=str(metadata.get("chunk_id", row["chunk_id"])),
                    doc_id=str(metadata.get("doc_id", "")),
                    doc_title=str(metadata.get("doc_title", "")),
                    filename=str(metadata.get("filename", "")),
                    category=str(metadata.get("category", "")),
                    page=int(metadata.get("page", 0)),
                    section_path=str(metadata.get("section_path", "")),
                    section_leaf=str(metadata.get("section_leaf", "")),
                    text=str(row["document"]),
                    score=round(float(row["score"]), 4),
                    distance=round(float(row["distance"]), 4),
                    source_url=str(metadata.get("source_url", "")),
                )
            )
        return chunks


def collection_count(settings: Settings | None = None) -> int:
    try:
        return get_collection(settings).count()
    except IndexNotFound:
        return 0
