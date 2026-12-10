"""Streamlit demo UI for the Campus Policy & Exam Rules Q&A capstone."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from src.config import get_settings  # noqa: E402
from src.engine import PolicyRAG  # noqa: E402
from src.prompts import PROMPT_VERSION  # noqa: E402
from src.rag.corpus import CorpusStats, corpus_stats  # noqa: E402
from src.schemas import RAGResult  # noqa: E402

st.set_page_config(
    page_title="Campus Policy Q&A",
    page_icon=":books:",
    layout="wide",
    initial_sidebar_state="expanded",
)

CSS = """
<style>
  .block-container { max-width: 1100px; padding-top: 2rem; }
  h1, h2, h3 { letter-spacing: -0.02em; }
  .cp-kicker {
    text-transform: uppercase; letter-spacing: .14em; font-size: .72rem;
    color: #6b7280; font-weight: 700; margin-bottom: .35rem;
  }
  .cp-sub { color: #4b5563; margin-top: -.6rem; }
  .cp-answer { font-size: 1.04rem; line-height: 1.65; }
  .cp-meta { color: #6b7280; font-size: .82rem; }
  .cp-card-title { font-weight: 700; margin-bottom: .15rem; }
  .cp-card-path { color: #4b5563; font-size: .85rem; }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


@st.cache_resource(show_spinner="Loading the local policy index...")
def load_engine() -> PolicyRAG:
    return PolicyRAG()


@st.cache_data(show_spinner=False)
def load_corpus_stats() -> CorpusStats | None:
    try:
        return corpus_stats(get_settings())
    except (FileNotFoundError, OSError, ValueError):
        return None


def _session_id() -> str:
    if "session_id" not in st.session_state:
        st.session_state.session_id = f"ui-{uuid.uuid4().hex[:12]}"
    return st.session_state.session_id


def _citation_cards(result: RAGResult) -> None:
    if not result.citations:
        return
    st.markdown("#### Sources")
    for citation in result.citations:
        with st.container(border=True):
            st.markdown(
                f"<div class='cp-card-title'>[{citation.source_id}] "
                f"{citation.filename}</div>"
                f"<div class='cp-card-path'>Page {citation.page} &middot; "
                f"{citation.section_path}</div>",
                unsafe_allow_html=True,
            )
            with st.expander("Inspect supporting passage"):
                st.write(citation.snippet)
                st.caption(
                    f"Similarity {citation.score:.3f} | doc_id={citation.doc_id} | "
                    f"category={citation.category}"
                )
                if citation.source_url:
                    st.caption(f"Source: {citation.source_url}")


def _inspector(result: RAGResult) -> None:
    with st.expander("Retrieval inspector"):
        st.markdown(
            f"**Filter stage:** `{result.filter_stage}` &nbsp; "
            f"**Relaxed:** `{result.filter_relaxed}` &nbsp; "
            f"**Top similarity:** `{result.retrieval_top_score:.3f}`"
        )
        st.json(result.filters.model_dump(mode="json"))
        if result.retrieval_attempts:
            st.markdown("**Filter ladder**")
            st.json(result.retrieval_attempts)
        if result.evidence:
            rows = [
                {
                    "S#": chunk.source_id,
                    "document": chunk.filename,
                    "page": chunk.page,
                    "section": chunk.section_path,
                    "score": round(chunk.score, 4),
                    "chars": len(chunk.text),
                }
                for chunk in result.evidence
            ]
            st.dataframe(rows, width="stretch", hide_index=True)
        with st.expander("Verifier result"):
            st.json(result.verification.model_dump(mode="json"))


def _diagnostics(result: RAGResult) -> None:
    st.markdown(
        f"<div class='cp-meta'>Model <code>{result.model}</code> &middot; "
        f"prompt <code>{result.prompt_version}</code> &middot; "
        f"{result.token_usage.total_tokens} tokens &middot; "
        f"{result.timings.total_ms / 1000:.1f}s total "
        f"(retrieval {result.timings.retrieval_ms / 1000:.2f}s, "
        f"generation {result.timings.generation_ms / 1000:.1f}s) &middot; "
        f"repairs {result.repair_attempts} &middot; "
        f"session <code>{result.session_id}</code></div>",
        unsafe_allow_html=True,
    )
    if result.trace_path:
        st.caption(f"Local trace: {result.trace_path}")
    if result.langfuse_trace_url:
        st.caption(f"Langfuse trace: {result.langfuse_trace_url}")


settings = get_settings()

st.markdown("<div class='cp-kicker'>Cendara University &middot; Evidence-grounded</div>", unsafe_allow_html=True)
st.title("Campus Policy & Exam Rules Q&A")
st.markdown(
    "<p class='cp-sub'>Answers come only from nine indexed university PDFs. "
    "Every citation is checked against document, page, and section metadata "
    "before it is shown.</p>",
    unsafe_allow_html=True,
)

with st.sidebar:
    st.header("Corpus")
    stats = load_corpus_stats()
    if stats is not None:
        st.markdown(
            f"- {stats.documents} PDFs\n"
            f"- {stats.pages} pages\n"
            f"- {stats.chunks} page-bounded chunks\n"
            "- Fictional Cendara University corpus"
        )
    else:
        st.markdown(
            "- Corpus stats unavailable (run ingestion first)\n"
            "- Fictional Cendara University corpus"
        )
    st.divider()
    st.header("Runtime")
    st.markdown(
        f"- LLM: `{settings.ollama_model}`\n"
        f"- Embeddings: `{settings.ollama_embed_model}`\n"
        f"- Min relevance: `{settings.min_relevance}`\n"
        f"- Prompt: `{PROMPT_VERSION}`"
    )
    st.divider()
    st.header("Session")
    st.code(_session_id(), language=None)
    st.caption("Use the same session ID in Langfuse to group traces.")
    if not settings.langfuse_ready:
        st.info("Langfuse keys are not set. Local JSON traces are still written.")

examples = [
    "What is the minimum GPA for undergraduate students?",
    "When are the Fall 2024 final exams?",
    "What attendance percentage is required in the Student Handbook?",
    "What is the annual cost of the Student Health Insurance Plan for international students?",
    "Can I get a refund after dropping a course?",
]

st.markdown("#### Ask a policy question")
with st.form("ask_form", clear_on_submit=False):
    question = st.text_area(
        "Question",
        placeholder="Example: What is the minimum GPA for undergraduate students?",
        height=90,
        label_visibility="collapsed",
    )
    col_a, col_b = st.columns([1, 5])
    submitted = col_a.form_submit_button("Ask", type="primary")
    col_b.caption("Answers are limited to the indexed Cendara PDFs.")

st.markdown("**Try an example**")
example_cols = st.columns(len(examples))
for index, (column, example) in enumerate(zip(example_cols, examples, strict=True)):
    if column.button(f"Example {index + 1}", width="stretch"):
        st.session_state.pending_question = example
        st.rerun()

if st.session_state.get("pending_question"):
    question = st.session_state.pop("pending_question")
    submitted = True

if submitted and not question.strip():
    st.warning("Enter a question first.")
    submitted = False

if submitted:
    engine = load_engine()
    with st.spinner("Checking scope, retrieving evidence, and verifying citations..."):
        try:
            result = engine.answer(
                question.strip(),
                session_id=_session_id(),
                tags=["streamlit", "campus-policy-rag"],
            )
        except Exception as exc:
            st.error(
                "The query failed. Confirm that Ollama is running and the "
                f"Chroma index exists. Details: {exc}"
            )
            st.stop()

    if result.refusal:
        st.warning("Not answerable from the indexed documents")
        st.write(result.answer)
        if result.refusal_reason:
            with st.expander("Why the pipeline refused"):
                st.write(result.refusal_reason)
    else:
        st.markdown("#### Answer")
        st.markdown(
            f"<div class='cp-answer'>{result.answer}</div>",
            unsafe_allow_html=True,
        )
        _citation_cards(result)

    _diagnostics(result)
    _inspector(result)
else:
    st.info("Ask a question or choose an example to run the full pipeline.")
