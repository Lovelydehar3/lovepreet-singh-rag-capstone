#!/usr/bin/env python
"""Run the Langfuse Dataset experiment over ``campus-policy-rag-eval``.

Usage:
    python -m eval.langfuse_run --label final
    python -m eval.langfuse_run --label smoke --only gpa_minimum
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from langfuse import Evaluation  # noqa: E402

from eval.run_eval import (  # noqa: E402
    DATASET_NAME,
    load_cases,
    result_record,
    score_case,
    summarize,
    write_markdown,
)
from src.config import get_settings  # noqa: E402
from src.engine import PolicyRAG  # noqa: E402
from src.observability import get_langfuse_client  # noqa: E402
from src.schemas import EvalCase, EvalScores, RAGResult  # noqa: E402


def _ensure_dataset_items(client: Any, cases: list[EvalCase]) -> Any:
    try:
        dataset = client.get_dataset(DATASET_NAME)
    except Exception:
        client.create_dataset(
            name=DATASET_NAME,
            description="Campus Policy & Exam Rules Q&A evaluation dataset",
        )
        dataset = client.get_dataset(DATASET_NAME)

    existing_ids: set[str] = set()
    for item in dataset.items:
        payload = item.input if isinstance(item.input, dict) else {}
        if payload.get("case_id"):
            existing_ids.add(str(payload["case_id"]))

    added = False
    for case in cases:
        if case.id in existing_ids:
            continue
        client.create_dataset_item(
            dataset_name=DATASET_NAME,
            input={"question": case.question, "case_id": case.id},
            expected_output={
                "expected_refusal": case.expected_refusal,
                "expected_citations": [
                    c.model_dump(mode="json") for c in case.expected_citations
                ],
                "required_facts": case.facts_all + case.facts_any,
            },
            metadata={"case_id": case.id, "label": case.tags[:2]},
        )
        added = True

    if added:
        client.flush()
        dataset = client.get_dataset(DATASET_NAME)
    return dataset


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", default=str(ROOT / "eval" / "dataset.json"))
    parser.add_argument("--label", default="final")
    parser.add_argument("--only", default="", help="Comma-separated case IDs")
    parser.add_argument("--run-name", default=None, help="Explicit Langfuse run name")
    args = parser.parse_args(argv)

    settings = get_settings()
    if not settings.langfuse_ready:
        print(
            "Langfuse is not configured. Set LANGFUSE_ENABLED=true, "
            "LANGFUSE_PUBLIC_KEY, and LANGFUSE_SECRET_KEY in .env.",
            file=sys.stderr,
        )
        return 2

    client = get_langfuse_client(settings)
    if client is None:
        print("Failed to initialize Langfuse client.", file=sys.stderr)
        return 2

    cases = load_cases(Path(args.cases))
    case_by_id = {case.id: case for case in cases}
    wanted = {item.strip() for item in args.only.split(",") if item.strip()}
    if wanted:
        cases = [case for case in cases if case.id in wanted]
        if not cases:
            print("No matching cases.", file=sys.stderr)
            return 2

    dataset = _ensure_dataset_items(client, list(case_by_id.values()))
    items = [
        item
        for item in dataset.items
        if isinstance(item.input, dict) and item.input.get("case_id") in {c.id for c in cases}
    ]
    # Preserve the deterministic ordering from dataset.json.
    order = {case.id: idx for idx, case in enumerate(cases)}
    items.sort(key=lambda item: order.get(str(item.input.get("case_id", "")), 9999))

    engine = PolicyRAG(settings)
    run_stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    run_name = args.run_name or f"{args.label}-{run_stamp}"
    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    started = time.perf_counter()

    results_by_case: dict[str, tuple[RAGResult | None, EvalScores, str]] = {}

    def run_task(*, item: Any, **_kwargs: Any) -> dict[str, Any]:
        payload = item.input if isinstance(item.input, dict) else {}
        case_id = str(payload.get("case_id", ""))
        question = str(payload.get("question", ""))
        case = case_by_id[case_id]
        idx = order.get(case_id, 0) + 1
        print(f"[{idx}/{len(items)}] {case_id} ... ", end="", flush=True)
        case_started = time.perf_counter()
        try:
            result = engine.answer(
                question,
                session_id=f"dataset-{run_name}-{case_id}",
                tags=["eval", "langfuse-dataset", args.label, *case.tags],
            )
            scores = score_case(case, result)
            verdict = "PASS" if scores.overall_pass else "FAIL"
            print(f"{verdict} ({time.perf_counter() - case_started:.1f}s)")
            results_by_case[case_id] = (result, scores, "")
            return {
                "answer": result.answer,
                "refusal": result.refusal,
                "citations": [
                    {
                        "source_id": c.source_id,
                        "doc": c.filename,
                        "page": c.page,
                        "section": c.section_path,
                    }
                    for c in result.citations
                ],
                "top_score": round(result.retrieval_top_score, 4),
            }
        except Exception as exc:
            scores = EvalScores(details=[f"Pipeline error: {exc}"])
            print(f"ERROR ({exc})")
            results_by_case[case_id] = (None, scores, str(exc))
            return {"error": str(exc), "refusal": True, "citations": []}

    def _scores_for(input_data: Any) -> tuple[EvalCase | None, EvalScores]:
        case_id = (
            str(input_data.get("case_id", ""))
            if isinstance(input_data, dict)
            else ""
        )
        case = case_by_id.get(case_id)
        entry = results_by_case.get(case_id)
        return case, (entry[1] if entry else EvalScores())

    def eval_overall(*, input: Any, **_kwargs: Any) -> Evaluation:
        case, scores = _scores_for(input)
        return Evaluation(
            name="overall_pass",
            value=1.0 if scores.overall_pass else 0.0,
            comment="; ".join(scores.details)[:200] if scores.details else (case.id if case else None),
        )

    def eval_citation(*, input: Any, **_kwargs: Any) -> Evaluation:
        _, scores = _scores_for(input)
        return Evaluation(
            name="citation_exact",
            value=1.0 if scores.citation_exact else 0.0,
        )

    def eval_facts(*, input: Any, **_kwargs: Any) -> Evaluation:
        _, scores = _scores_for(input)
        return Evaluation(
            name="facts_correct",
            value=1.0 if scores.facts_correct else 0.0,
        )

    def eval_refusal(*, input: Any, **_kwargs: Any) -> Evaluation:
        _, scores = _scores_for(input)
        return Evaluation(
            name="refusal_correct",
            value=1.0 if scores.refusal_correct else 0.0,
        )

    def run_pass_rate(*, item_results: list[Any], **_kwargs: Any) -> Evaluation:
        vals = [
            ev.value
            for item_res in item_results
            for ev in item_res.evaluations
            if ev.name == "overall_pass" and isinstance(ev.value, (int, float))
        ]
        rate = (sum(vals) / len(vals)) if vals else 0.0
        return Evaluation(
            name="overall_pass_rate",
            value=round(rate, 4),
            comment=f"{int(sum(vals))}/{len(vals)} cases passed",
        )

    experiment_result = client.run_experiment(
        name=f"campus-policy-rag-{args.label}",
        run_name=run_name,
        description=(
            f"Metadata-filtered RAG evaluation ({len(items)} cases) on "
            f"{settings.ollama_model} ({settings.prompt_version})"
        ),
        data=items,
        task=run_task,
        evaluators=[eval_overall, eval_citation, eval_facts, eval_refusal],
        run_evaluators=[run_pass_rate],
        max_concurrency=1,
        metadata={
            "model": settings.ollama_model,
            "embed_model": settings.ollama_embed_model,
            "prompt_version": settings.prompt_version,
            "label": args.label,
        },
        _dataset_version=dataset.version,
    )
    client.flush()

    elapsed_s = time.perf_counter() - started
    records: list[dict[str, Any]] = []
    for case in cases:
        result, scores, error = results_by_case.get(
            case.id, (None, EvalScores(details=["Missing result"]), "Missing result")
        )
        records.append(
            {
                "id": case.id,
                "question": case.question,
                "expected_refusal": case.expected_refusal,
                "scores": scores.model_dump(mode="json"),
                "result": (
                    result_record(result)
                    if result is not None
                    else {"error": error, "timings": {"total_ms": 0.0}, "token_usage": {"total_tokens": 0}, "retrieval_top_score": 0.0}
                ),
            }
        )

    summary = summarize(
        label=args.label,
        cases=cases,
        records=records,
        started_at=started_at,
        elapsed_s=elapsed_s,
        model=settings.ollama_model,
        prompt_version=settings.prompt_version,
    )
    results_dir = ROOT / "eval" / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    out_path = results_dir / f"langfuse_{args.label}.json"
    out_path.write_text(
        json.dumps({"summary": summary, "records": records}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    md_path = out_path.with_suffix(".md")
    write_markdown(md_path, summary, records)

    print()
    print(
        "| Case | Kind | Result | Citation | Facts | Refusal | Time (s) | Top score |"
    )
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for record in records:
        sc = record["scores"]
        kind = "refusal" if record["expected_refusal"] else "in-scope"
        verdict = "PASS" if sc["overall_pass"] else "FAIL"
        print(
            f"| {record['id']} | {kind} | {verdict} "
            f"| {'yes' if sc['citation_exact'] else 'no'} "
            f"| {'yes' if sc['facts_correct'] else 'no'} "
            f"| {'yes' if sc['refusal_correct'] else 'no'} "
            f"| {record['result']['timings']['total_ms'] / 1000:.1f} "
            f"| {record['result']['retrieval_top_score']:.3f} |"
        )
    print()
    print(
        f"Overall: {summary['passed']}/{summary['total_cases']} "
        f"({summary['pass_rate'] * 100:.1f}%)"
    )
    if getattr(experiment_result, "experiment_url", None):
        print(f"Langfuse Run URL: {experiment_result.experiment_url}")
    print(f"JSON: {out_path}")
    print(f"Markdown: {md_path}")
    return 0 if summary["passed"] == summary["total_cases"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
