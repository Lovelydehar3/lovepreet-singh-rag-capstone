"""Typed data structures shared by the RAG graph, UI, tests, and evaluation."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class FilterDecision(BaseModel):
    categories: list[str] = Field(default_factory=list)
    doc_ids: list[str] = Field(default_factory=list)
    sections: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    method: Literal["rules", "llm", "none"] = "none"
    rationale: str = ""
    strict_sections: bool = False

    @field_validator("categories", "doc_ids", "sections", mode="before")
    @classmethod
    def _clean_list(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            value = [value]
        seen: list[str] = []
        for item in value:
            item = str(item).strip()
            if item and item not in seen:
                seen.append(item)
        return seen

    @field_validator("confidence", mode="before")
    @classmethod
    def _clamp_confidence(cls, value: Any) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, min(1.0, number))

    @property
    def is_empty(self) -> bool:
        return not (self.categories or self.doc_ids or self.sections)


class ScopeDecision(BaseModel):
    blocked: bool = False
    reason: str = ""
    matched: str = ""
    kind: Literal["entity", "pattern", "none"] = "none"


class Chunk(BaseModel):
    chunk_id: str
    doc_id: str
    doc_title: str
    filename: str
    category: str
    page: int
    section_path: str
    section_leaf: str
    parent_section: str
    text: str
    embed_text: str
    chunk_index: int
    source_url: str
    sha256: str
    academic_year: str
    char_count: int

    def to_chroma_metadata(self) -> dict[str, str | int | float | bool]:
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "doc_title": self.doc_title,
            "filename": self.filename,
            "category": self.category,
            "page": self.page,
            "section_path": self.section_path,
            "section_leaf": self.section_leaf,
            "parent_section": self.parent_section,
            "chunk_index": self.chunk_index,
            "source_url": self.source_url,
            "sha256": self.sha256,
            "academic_year": self.academic_year,
            "char_count": self.char_count,
        }


class RetrievedChunk(BaseModel):
    source_id: str
    chunk_id: str
    doc_id: str
    doc_title: str
    filename: str
    category: str
    page: int
    section_path: str
    section_leaf: str
    text: str
    score: float
    distance: float
    source_url: str

    def to_citation(self) -> Citation:
        return Citation(
            source_id=self.source_id,
            doc_id=self.doc_id,
            doc_title=self.doc_title,
            filename=self.filename,
            category=self.category,
            page=self.page,
            section_path=self.section_path,
            section_leaf=self.section_leaf,
            snippet=self.text,
            score=self.score,
            source_url=self.source_url,
        )


class Citation(BaseModel):
    source_id: str
    doc_id: str
    doc_title: str
    filename: str
    category: str
    page: int
    section_path: str
    section_leaf: str
    snippet: str
    score: float
    source_url: str


class VerificationResult(BaseModel):
    passed: bool = False
    valid_ids: list[str] = Field(default_factory=list)
    invalid_ids: list[str] = Field(default_factory=list)
    cited_ids: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    page_mentions: list[int] = Field(default_factory=list)
    section_mentions: list[str] = Field(default_factory=list)
    document_mentions: list[str] = Field(default_factory=list)


class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def add(self, prompt: int = 0, completion: int = 0, total: int = 0) -> TokenUsage:
        prompt = max(0, int(prompt or 0))
        completion = max(0, int(completion or 0))
        total = max(0, int(total or 0)) or (prompt + completion)
        return TokenUsage(
            prompt_tokens=self.prompt_tokens + prompt,
            completion_tokens=self.completion_tokens + completion,
            total_tokens=self.total_tokens + total,
        )

    def merge(self, other: TokenUsage) -> TokenUsage:
        return TokenUsage(
            prompt_tokens=self.prompt_tokens + other.prompt_tokens,
            completion_tokens=self.completion_tokens + other.completion_tokens,
            total_tokens=self.total_tokens + other.total_tokens,
        )


class Timings(BaseModel):
    filter_ms: float = 0.0
    retrieval_ms: float = 0.0
    generation_ms: float = 0.0
    verification_ms: float = 0.0
    total_ms: float = 0.0


class RAGResult(BaseModel):
    question: str
    answer: str
    draft_answer: str = ""
    refusal: bool = False
    refusal_reason: str = ""
    citations: list[Citation] = Field(default_factory=list)
    evidence: list[RetrievedChunk] = Field(default_factory=list)
    filters: FilterDecision = Field(default_factory=FilterDecision)
    filter_stage: str = "none"
    filter_relaxed: bool = False
    retrieval_top_score: float = 0.0
    retrieval_attempts: list[dict[str, Any]] = Field(default_factory=list)
    retrieval_rescued: list[dict[str, Any]] = Field(default_factory=list)
    scope_blocked: bool = False
    scope_reason: str = ""
    verification: VerificationResult = Field(default_factory=VerificationResult)
    token_usage: TokenUsage = Field(default_factory=TokenUsage)
    timings: Timings = Field(default_factory=Timings)
    session_id: str = ""
    trace_id: str = ""
    trace_path: str = ""
    langfuse_trace_url: str = ""
    model: str = ""
    prompt_version: str = ""
    repair_attempts: int = 0

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class EvalCitation(BaseModel):
    doc: str
    page: int
    section: str


class EvalCase(BaseModel):
    id: str
    question: str
    expected_refusal: bool = False
    expected_citations: list[EvalCitation] = Field(default_factory=list)
    facts_all: list[str] = Field(default_factory=list)
    facts_any: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    notes: str = ""


class EvalScores(BaseModel):
    refusal_correct: bool = False
    citation_doc: bool = False
    citation_page: bool = False
    citation_section: bool = False
    citation_exact: bool = False
    facts_correct: bool = False
    overall_pass: bool = False
    details: list[str] = Field(default_factory=list)
