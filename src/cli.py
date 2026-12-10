"""Command-line interface for one-shot policy questions."""

from __future__ import annotations

import argparse
import json
import sys

from src.engine import PolicyRAG
from src.schemas import RAGResult


def _print_result(result: RAGResult, show_evidence: bool) -> None:
    print("=" * 78)
    if result.refusal:
        print("REFUSAL")
    print(result.answer.strip())
    print()

    if result.citations:
        print("Citations")
        for citation in result.citations:
            print(
                f"  [{citation.source_id}] {citation.filename}, p. {citation.page}, "
                f"{citation.section_path}"
            )
        print()

    print(
        "Metadata: "
        f"top_score={result.retrieval_top_score:.3f} "
        f"filters={result.filter_stage} "
        f"relaxed={result.filter_relaxed} "
        f"repairs={result.repair_attempts} "
        f"tokens={result.token_usage.total_tokens} "
        f"total_ms={result.timings.total_ms:.0f}"
    )
    print(f"Session: {result.session_id}")
    print(f"Trace:   {result.trace_path}")
    if result.langfuse_trace_url:
        print(f"Langfuse: {result.langfuse_trace_url}")

    if show_evidence:
        print()
        print("Retrieved evidence")
        for chunk in result.evidence:
            print(
                f"  [{chunk.source_id}] score={chunk.score:.3f} "
                f"{chunk.filename} p.{chunk.page} | {chunk.section_path}"
            )
            print(f"      {chunk.text[:300].replace(chr(10), ' ')}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="campus-policy-rag",
        description="Ask a question against the indexed Cendara University PDFs.",
    )
    parser.add_argument("question", help="Question to answer from the corpus")
    parser.add_argument("--session-id", default=None, help="Langfuse session ID")
    parser.add_argument(
        "--tags", default="", help="Comma-separated trace tags (default: campus-policy-rag)"
    )
    parser.add_argument(
        "--show-evidence", action="store_true", help="Print retrieved chunks"
    )
    parser.add_argument("--json", action="store_true", help="Print full JSON result")
    args = parser.parse_args(argv)

    tags = [tag.strip() for tag in args.tags.split(",") if tag.strip()]
    engine = PolicyRAG()
    try:
        result = engine.answer(
            args.question, session_id=args.session_id, tags=tags or None
        )
    except Exception as exc:
        print(f"Query failed: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
    else:
        _print_result(result, args.show_evidence)
    return 0 if not result.refusal else 1


if __name__ == "__main__":
    raise SystemExit(main())
