"""Tests for Langfuse v5 tracing, nested observation types, and local fallback."""

from __future__ import annotations

import json
from dataclasses import replace

import httpx
from langchain_core.messages import AIMessage
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from src.config import get_settings
from src.engine import PolicyRAG
from src.rag.filters import FilterExtractor
from src.rag.graph import build_graph
from src.rag.retriever import RetrievalAttempt, RetrievalOutcome
from src.schemas import FilterDecision, RetrievedChunk


class _FakeRetriever:
    def __init__(self, chunk: RetrievedChunk, settings) -> None:
        self.chunk = chunk
        self.settings = settings

    def retrieve(self, question: str, filters: FilterDecision) -> RetrievalOutcome:
        from src.observability import langfuse_observation

        with langfuse_observation(
            "retriever",
            "chroma-policy-retrieval",
            settings=self.settings,
            input=question,
        ) as obs:
            with langfuse_observation(
                "embedding",
                "ollama-query-embedding",
                settings=self.settings,
                model=self.settings.ollama_embed_model,
                input=question,
            ) as emb_obs:
                emb_obs.update(output={"dimensions": 768})

            outcome = RetrievalOutcome(
                chunks=[self.chunk],
                stage="category",
                relaxed=False,
                top_score=self.chunk.score,
                satisfied=True,
                attempts=[
                    RetrievalAttempt(
                        stage="category",
                        where={"category": {"$in": ["academic_policies"]}},
                        result_count=1,
                        top_score=self.chunk.score,
                        latency_ms=3.2,
                    )
                ],
                rescued=[{"chunk_id": self.chunk.chunk_id, "score": self.chunk.score}],
                latency_ms=5.0,
            )
            obs.update(
                output=[
                    {
                        "source_id": self.chunk.source_id,
                        "chunk_id": self.chunk.chunk_id,
                        "filename": self.chunk.filename,
                        "page": self.chunk.page,
                        "section_path": self.chunk.section_path,
                        "score": self.chunk.score,
                    }
                ],
                metadata={"stage": outcome.stage, "top_score": outcome.top_score},
            )
            return outcome


class _FakeLLM:
    def invoke(self, _messages, config=None):  # noqa: ARG002
        return AIMessage(
            content="The minimum cumulative GPA for undergraduate students is 2.0 [S1].",
            usage_metadata={"input_tokens": 120, "output_tokens": 18, "total_tokens": 138},
        )


def test_local_json_trace_written_when_langfuse_disabled(tmp_path, chunk_factory):
    settings = replace(
        get_settings(),
        trace_dir=tmp_path / "traces",
        langfuse_enabled=False,
        langfuse_public_key="",
        langfuse_secret_key="",
    )
    engine = PolicyRAG.__new__(PolicyRAG)
    engine.settings = settings
    chunk = chunk_factory(score=0.74)
    extractor = FilterExtractor(settings, use_llm=False)
    retriever = _FakeRetriever(chunk, settings)
    llm = _FakeLLM()
    engine.components = type(
        "C",
        (),
        {
            "settings": settings,
            "extractor": extractor,
            "retriever": retriever,
            "llm": llm,
            "graph": build_graph(
                extractor=extractor, retriever=retriever, llm=llm, settings=settings
            ),
        },
    )()

    result = engine.answer(
        "What is the minimum GPA for undergraduate students?",
        session_id="test-session-local",
        tags=["unit-test"],
    )
    assert not result.refusal
    assert result.trace_path
    payload = json.loads(open(result.trace_path, encoding="utf-8").read())
    assert payload["langfuse"]["enabled"] is False
    assert payload["session_id"] == "test-session-local"
    assert payload["result"]["retrieval_rescued"] == [
        {"chunk_id": chunk.chunk_id, "score": chunk.score}
    ]


def test_langfuse_trace_hierarchy_attributes_and_scores(tmp_path, monkeypatch, chunk_factory):
    from langfuse import Langfuse

    exporter = InMemorySpanExporter()
    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(exporter))

    recorded_scores: list[dict] = []

    def _mock_transport(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/api/public/projects"):
            return httpx.Response(
                200, json={"data": [{"id": "proj-1", "name": "test"}]}
            )
        if request.url.path.endswith("/api/public/scores"):
            payload = json.loads(request.content.decode("utf-8"))
            if isinstance(payload, list):
                recorded_scores.extend(payload)
            else:
                recorded_scores.append(payload)
            return httpx.Response(200, json={"id": "score-1"})
        if request.url.path.endswith("/api/public/ingestion"):
            body = json.loads(request.content.decode("utf-8"))
            for item in body.get("batch", []):
                if item.get("type") == "score-create":
                    recorded_scores.append(item["body"])
        return httpx.Response(200, json={"successes": [], "errors": []})

    http_client = httpx.Client(transport=httpx.MockTransport(_mock_transport))
    fake_client = Langfuse(
        public_key="pk-lf-unit-test",
        secret_key="sk-lf-unit-test",
        base_url="https://cloud.langfuse.com",
        environment="test",
        release="campus-policy-rag-test",
        tracer_provider=tracer_provider,
        span_exporter=exporter,
        httpx_client=http_client,
    )

    monkeypatch.setattr(
        "src.observability.get_langfuse_client", lambda _settings=None: fake_client
    )

    settings = replace(
        get_settings(),
        trace_dir=tmp_path / "traces",
        langfuse_enabled=True,
        langfuse_public_key="pk-lf-unit-test",
        langfuse_secret_key="sk-lf-unit-test",
        app_env="test",
    )

    engine = PolicyRAG.__new__(PolicyRAG)
    engine.settings = settings
    chunk = chunk_factory(score=0.74)
    extractor = FilterExtractor(settings, use_llm=False)
    retriever = _FakeRetriever(chunk, settings)
    llm = _FakeLLM()
    engine.components = type(
        "C",
        (),
        {
            "settings": settings,
            "extractor": extractor,
            "retriever": retriever,
            "llm": llm,
            "graph": build_graph(
                extractor=extractor, retriever=retriever, llm=llm, settings=settings
            ),
        },
    )()

    result = engine.answer(
        "What is the minimum GPA for undergraduate students?",
        session_id="test-session-lf",
        tags=["campus-policy-rag", "test"],
    )

    assert not result.refusal
    assert result.verification.passed
    spans = exporter.get_finished_spans()
    by_name = {span.name: span for span in spans}

    # Root observation must be a true root with clean input/output and propagated attributes.
    assert "campus-policy-query" in by_name
    root = by_name["campus-policy-query"]
    assert root.parent is None
    root_attrs = dict(root.attributes)
    assert root_attrs["session.id"] == "test-session-lf"
    assert tuple(root_attrs["langfuse.trace.tags"]) == ("campus-policy-rag", "test")
    assert root_attrs["langfuse.trace.name"] == "campus-policy-query"
    assert root_attrs["langfuse.environment"] == "test"
    assert root_attrs["langfuse.observation.input"] == (
        "What is the minimum GPA for undergraduate students?"
    )
    assert (
        root_attrs["langfuse.observation.output"]
        == "The minimum cumulative GPA for undergraduate students is 2.0 [S1]."
    )

    # All semantic observation types must appear nested under the trace.
    expected_types = {
        "scope-guard": "guardrail",
        "metadata-filter-extraction": "chain",
        "chroma-policy-retrieval": "retriever",
        "ollama-query-embedding": "embedding",
        "citation-verifier": "evaluator",
    }
    for obs_name, obs_type in expected_types.items():
        assert obs_name in by_name, f"Missing observation {obs_name}"
        attrs = dict(by_name[obs_name].attributes)
        assert attrs["langfuse.observation.type"] == obs_type
        assert attrs["session.id"] == "test-session-lf"
        assert by_name[obs_name].context.trace_id == root.context.trace_id

    # Verify retriever/embedding nesting and trace scores logged inside open root span.
    assert (
        by_name["ollama-query-embedding"].parent.span_id
        == by_name["chroma-policy-retrieval"].context.span_id
    )
    score_names = {score["name"]: score["value"] for score in recorded_scores}
    assert score_names["refusal"] == 0.0
    assert score_names["repair_attempts"] == 0.0
    assert score_names["retrieval_top_score"] == 0.74
    assert score_names["citation_verified"] == 1.0
