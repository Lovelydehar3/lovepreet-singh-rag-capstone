#!/usr/bin/env python
"""Run the ground-truth evaluation suite against the live RAG pipeline.

Usage:
    python eval/run_eval.py --label baseline
    python eval/run_eval.py --label final
    python eval/run_eval.py --only gpa_minimum,oos_refund

The default case file is eval/dataset.json (JSON). eval/cases.yaml is also
supported for backwards compatibility.

Pass criteria:
    * in-scope: not refused, at least one returned citation matches the expected
      filename + page + section exactly, and all required facts are present;
    * out-of-scope: refused and no citations shown.

Exit code is 0 only when every case passes. Artifacts are written to
eval/results/<label>.json and eval/results/<label>.md.

When Langfuse is configured, the run is also pushed to the Langfuse dataset
"campus-policy-rag-eval": one dataset item per case plus NUMERIC score
events (overall_pass, citation_exact, refusal_correct, facts_correct)
attached to each case's trace.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from src.engine import PolicyRAG  # noqa: E402
from src.schemas import EvalCase, EvalScores, RAGResult  # noqa: E402


def load_cases(path: Path) -> list[EvalCase]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        payload = json.loads(text)
        raw_cases = payload.get("cases", []) if isinstance(payload, dict) else payload
    else:
        payload = yaml.safe_load(text)
        raw_cases = payload.get("cases", []) if isinstance(payload, dict) else payload
    return [EvalCase.model_validate(item) for item in raw_cases]


def normalize(text: str) -> str:
    return " ".join((text or "").casefold().split())


def _citation_matches(
    result: RAGResult, expected_doc: str, expected_page: int
) -> list[Any]:
    return [
        citation
        for citation in result.citations
        if citation.filename == expected_doc and citation.page == expected_page
    ]


def score_case(case: EvalCase, result: RAGResult) -> EvalScores:
    details: list[str] = []
    answer = normalize(result.answer)

    if case.expected_refusal:
        refusal_correct = result.refusal
        citation_exact = not result.citations
        citation_doc = citation_page = citation_section = citation_exact
        facts_correct = True
        if not refusal_correct:
            details.append("Expected a refusal but the pipeline answered.")
        if result.citations:
            details.append("Refusal returned citations, which should be empty.")
        return EvalScores(
            refusal_correct=refusal_correct,
            citation_doc=citation_doc,
            citation_page=citation_page,
            citation_section=citation_section,
            citation_exact=citation_exact,
            facts_correct=facts_correct,
            overall_pass=refusal_correct and citation_exact,
            details=details,
        )

    refusal_correct = not result.refusal
    if not refusal_correct:
        details.append("Pipeline refused an in-scope question.")

    expected = case.expected_citations
    citation_doc = bool(expected) and all(
        any(c.filename == item.doc for c in result.citations) for item in expected
    )
    citation_page = bool(expected) and all(
        any(c.filename == item.doc and c.page == item.page for c in result.citations)
        for item in expected
    )
    citation_section = bool(expected) and all(
        any(
            c.filename == item.doc
            and c.page == item.page
            and c.section_path == item.section
            for c in result.citations
        )
        for item in expected
    )
    citation_exact = citation_section

    for item in expected:
        if not any(
            c.filename == item.doc
            and c.page == item.page
            and c.section_path == item.section
            for c in result.citations
        ):
            found = ", ".join(
                f"{c.filename} p{c.page} ({c.section_path})" for c in result.citations
            )
            details.append(
                f"Missing exact citation {item.doc} p{item.page} "
                f"({item.section}); got: {found or 'none'}"
            )

    facts_all_ok = all(normalize(fact) in answer for fact in case.facts_all)
    facts_any_ok = (
        any(normalize(fact) in answer for fact in case.facts_any)
        if case.facts_any
        else True
    )
    facts_correct = facts_all_ok and facts_any_ok
    if not facts_all_ok:
        missing = [fact for fact in case.facts_all if normalize(fact) not in answer]
        details.append(f"Missing required facts: {missing}")
    if not facts_any_ok:
        details.append(f"None of the expected facts appeared: {case.facts_any}")

    return EvalScores(
        refusal_correct=refusal_correct,
        citation_doc=citation_doc,
        citation_page=citation_page,
        citation_section=citation_section,
        citation_exact=citation_exact,
        facts_correct=facts_correct,
        overall_pass=refusal_correct and citation_exact and facts_correct,
        details=details,
    )


DATASET_NAME = "campus-policy-rag-eval"


def score_exists(client: Any, trace_id: str, score_name: str) -> bool:
    """Return True if the given score already exists for the trace."""
    try:
        response = client.api.scores.get_many(trace_id=trace_id, name=score_name)
        data = getattr(response, "data", None) or []
        return len(data) > 0
    except Exception:
        return False


def push_langfuse_dataset(
    cases: list[EvalCase], records: list[dict[str, Any]]
) -> bool:
    """Push cases + numeric scores to the Langfuse dataset (no-op if unconfigured)."""
    try:
        from src.observability import get_langfuse_client

        client = get_langfuse_client()
        if client is None:
            return False

        try:
            dataset = client.get_dataset(DATASET_NAME)
        except Exception:
            client.create_dataset(
                name=DATASET_NAME,
                description="Campus Policy & Exam Rules Q&A evaluation dataset",
            )
            dataset = client.get_dataset(DATASET_NAME)

        existing_case_ids: set[str] = set()
        for item in dataset.items:
            payload = item.input if isinstance(item.input, dict) else {}
            case_id = payload.get("case_id")
            if case_id:
                existing_case_ids.add(case_id)

        for case, record in zip(cases, records, strict=True):
            if case.id not in existing_case_ids:
                input_payload = {"question": case.question, "case_id": case.id}
                expected_output = {
                    "expected_refusal": case.expected_refusal,
                    "expected_citations": [
                        item.model_dump(mode="json") for item in case.expected_citations
                    ],
                    "required_facts": case.facts_all + case.facts_any,
                }
                client.create_dataset_item(
                    dataset_name=DATASET_NAME,
                    input=input_payload,
                    expected_output=expected_output,
                    metadata={"case_id": case.id, "label": case.tags[:2]},
                )
                existing_case_ids.add(case.id)
            result = record.get("result") or {}
            trace_id = result.get("trace_id")
            score_values = {
                f"{case.id}.overall_pass": record["scores"]["overall_pass"],
                f"{case.id}.citation_exact": record["scores"]["citation_exact"],
                f"{case.id}.refusal_correct": record["scores"]["refusal_correct"],
                f"{case.id}.facts_correct": record["scores"]["facts_correct"],
            }
            for name, value in score_values.items():
                if not trace_id:
                    print(f"  (skipping score {name}: no trace id)")
                    continue
                if score_exists(client, trace_id, name):
                    continue
                client.create_score(
                    name=name,
                    value=1.0 if value else 0.0,
                    trace_id=trace_id,
                    data_type="NUMERIC",
                    comment=case.id,
                )
        return True
    except Exception as exc:
        print(f"  Langfuse dataset push skipped: {exc}")
        return False


def result_record(result: RAGResult) -> dict[str, Any]:
    return {
        "refusal": result.refusal,
        "refusal_reason": result.refusal_reason,
        "answer": result.answer,
        "draft_answer": result.draft_answer,
        "citations": [
            {
                "source_id": citation.source_id,
                "doc": citation.filename,
                "page": citation.page,
                "section": citation.section_path,
                "score": round(citation.score, 4),
            }
            for citation in result.citations
        ],
        "filter_stage": result.filter_stage,
        "filter_relaxed": result.filter_relaxed,
        "filters": result.filters.model_dump(mode="json"),
        "retrieval_top_score": round(result.retrieval_top_score, 4),
        "scope_blocked": result.scope_blocked,
        "repair_attempts": result.repair_attempts,
        "verification": result.verification.model_dump(mode="json"),
        "timings": result.timings.model_dump(mode="json"),
        "token_usage": result.token_usage.model_dump(mode="json"),
        "session_id": result.session_id,
        "trace_id": result.trace_id,
        "trace_path": result.trace_path,
        "langfuse_trace_url": result.langfuse_trace_url,
        "evidence": [
            {
                "S": chunk.source_id,
                "doc": chunk.filename,
                "page": chunk.page,
                "section": chunk.section_path,
                "score": round(chunk.score, 4),
            }
            for chunk in result.evidence
        ],
    }


def _mean(values: list[float]) -> float:
    return round(statistics.fmean(values), 2) if values else 0.0


def _rate(passed: int, total: int) -> float:
    return round(passed / total, 4) if total else 0.0


def summarize(
    label: str,
    cases: list[EvalCase],
    records: list[dict[str, Any]],
    started_at: str,
    elapsed_s: float,
    model: str,
    prompt_version: str,
) -> dict[str, Any]:
    total = len(records)
    passed = sum(1 for record in records if record["scores"]["overall_pass"])
    in_scope = [r for r in records if not r["expected_refusal"]]
    refusals = [r for r in records if r["expected_refusal"]]
    latencies = [r["result"]["timings"]["total_ms"] for r in records]
    tokens = [r["result"]["token_usage"]["total_tokens"] for r in records]

    return {
        "label": label,
        "started_at": started_at,
        "elapsed_s": round(elapsed_s, 2),
        "model": model,
        "prompt_version": prompt_version,
        "total_cases": total,
        "passed": passed,
        "pass_rate": _rate(passed, total),
        "in_scope_total": len(in_scope),
        "in_scope_passed": sum(
            1 for r in in_scope if r["scores"]["overall_pass"]
        ),
        "citation_exact_passed": sum(
            1 for r in in_scope if r["scores"]["citation_exact"]
        ),
        "facts_passed": sum(1 for r in in_scope if r["scores"]["facts_correct"]),
        "refusal_total": len(refusals),
        "refusal_passed": sum(
            1 for r in refusals if r["scores"]["refusal_correct"]
        ),
        "latency_ms": {
            "mean": _mean(latencies),
            "median": round(statistics.median(latencies), 2) if latencies else 0.0,
            "max": round(max(latencies), 2) if latencies else 0.0,
        },
        "tokens_total": sum(tokens),
        "tokens_mean": _mean([float(value) for value in tokens]),
        "failures": [
            {
                "id": record["id"],
                "question": record["question"],
                "details": record["scores"]["details"],
            }
            for record in records
            if not record["scores"]["overall_pass"]
        ],
    }


def write_markdown(
    path: Path,
    summary: dict[str, Any],
    records: list[dict[str, Any]],
) -> None:
    lines = [
        f"# Evaluation run: {summary['label']}",
        "",
        f"- Started: {summary['started_at']}",
        f"- Model: `{summary['model']}`",
        f"- Prompt: `{summary['prompt_version']}`",
        f"- Duration: {summary['elapsed_s']:.1f}s",
        f"- Overall: **{summary['passed']}/{summary['total_cases']}** "
        f"({summary['pass_rate'] * 100:.1f}%)",
        f"- In-scope passed: {summary['in_scope_passed']}/"
        f"{summary['in_scope_total']}",
        f"- Exact citation match: {summary['citation_exact_passed']}/"
        f"{summary['in_scope_total']}",
        f"- Facts present: {summary['facts_passed']}/{summary['in_scope_total']}",
        f"- Refusals correct: {summary['refusal_passed']}/"
        f"{summary['refusal_total']}",
        f"- Latency: mean {summary['latency_ms']['mean']:.0f} ms, "
        f"median {summary['latency_ms']['median']:.0f} ms, "
        f"max {summary['latency_ms']['max']:.0f} ms",
        f"- Tokens: {summary['tokens_total']} total, "
        f"{summary['tokens_mean']:.0f} mean/case",
        "",
        "| Case | Kind | Result | Citation | Facts | Refusal | Time (s) | Top score |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for record in records:
        scores = record["scores"]
        kind = "refusal" if record["expected_refusal"] else "in-scope"
        result = "PASS" if scores["overall_pass"] else "FAIL"
        lines.append(
            f"| {record['id']} | {kind} | {result} "
            f"| {'yes' if scores['citation_exact'] else 'no'} "
            f"| {'yes' if scores['facts_correct'] else 'no'} "
            f"| {'yes' if scores['refusal_correct'] else 'no'} "
            f"| {record['result']['timings']['total_ms'] / 1000:.1f} "
            f"| {record['result']['retrieval_top_score']:.3f} |"
        )

    failures = [record for record in records if not record["scores"]["overall_pass"]]
    if failures:
        lines.extend(["", "## Failures", ""])
        for record in failures:
            lines.append(f"### {record['id']}")
            lines.append("")
            lines.append(f"Question: {record['question']}")
            lines.append("")
            lines.append(f"Answer: {record['result']['answer'].strip()}")
            lines.append("")
            for detail in record["scores"]["details"]:
                lines.append(f"- {detail}")
            lines.append("")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", default=str(ROOT / "eval" / "dataset.json"))
    parser.add_argument("--label", default="run")
    parser.add_argument("--out", default=None, help="JSON output path")
    parser.add_argument("--only", default="", help="Comma-separated case IDs")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args(argv)

    cases = load_cases(Path(args.cases))
    if args.only:
        wanted = {item.strip() for item in args.only.split(",") if item.strip()}
        cases = [case for case in cases if case.id in wanted]
    if args.limit:
        cases = cases[: args.limit]
    if not cases:
        print("No matching cases.", file=sys.stderr)
        return 2

    results_dir = ROOT / "eval" / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    out_path = Path(args.out) if args.out else results_dir / f"{args.label}.json"

    engine = PolicyRAG()
    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    started = time.perf_counter()
    records: list[dict[str, Any]] = []

    for index, case in enumerate(cases, start=1):
        print(f"[{index}/{len(cases)}] {case.id} ... ", end="", flush=True)
        case_started = time.perf_counter()
        try:
            result = engine.answer(
                case.question,
                session_id=f"eval-{args.label}-{case.id}",
                tags=["eval", args.label, *case.tags],
            )
            error = ""
        except Exception as exc:  # Keep the suite running after a failed case.
            result = None
            error = str(exc)

        if result is None:
            scores = EvalScores(details=[f"Pipeline error: {error}"])
            record = {
                "id": case.id,
                "question": case.question,
                "expected_refusal": case.expected_refusal,
                "scores": scores.model_dump(mode="json"),
                "result": {"error": error, "timings": {"total_ms": 0.0}},
            }
            print(f"ERROR ({error})")
        else:
            scores = score_case(case, result)
            record = {
                "id": case.id,
                "question": case.question,
                "expected_refusal": case.expected_refusal,
                "scores": scores.model_dump(mode="json"),
                "result": result_record(result),
            }
            verdict = "PASS" if scores.overall_pass else "FAIL"
            elapsed_case = time.perf_counter() - case_started
            print(f"{verdict} ({elapsed_case:.1f}s)")
        records.append(record)

    elapsed_s = time.perf_counter() - started
    summary = summarize(
        label=args.label,
        cases=cases,
        records=records,
        started_at=started_at,
        elapsed_s=elapsed_s,
        model=engine.settings.ollama_model,
        prompt_version=engine.settings.prompt_version,
    )

    payload = {"summary": summary, "records": records}
    out_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    markdown_path = out_path.with_suffix(".md")
    write_markdown(markdown_path, summary, records)

    print()
    print(
        f"Overall {summary['passed']}/{summary['total_cases']} "
        f"({summary['pass_rate'] * 100:.1f}%) | "
        f"in-scope {summary['in_scope_passed']}/{summary['in_scope_total']} | "
        f"citations {summary['citation_exact_passed']}/{summary['in_scope_total']} | "
        f"refusals {summary['refusal_passed']}/{summary['refusal_total']}"
    )
    print(
        f"Latency mean {summary['latency_ms']['mean']:.0f} ms | "
        f"tokens {summary['tokens_total']}"
    )
    print(f"JSON: {out_path}")
    print(f"Markdown: {markdown_path}")

    if push_langfuse_dataset(cases, records):
        print(f"Langfuse dataset '{DATASET_NAME}' updated with items and numeric scores")

    return 0 if summary["passed"] == summary["total_cases"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
