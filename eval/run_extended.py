#!/usr/bin/env python
"""Run an extended question battery through the local RAG engine.

Usage:
    python -m eval.run_extended --questions eval/extended/battery_questions.txt --label battery

Each input line is ``ID|question``. Results are written to
``eval/extended/<label>_results.json`` and ``<label>_results.md``.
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

from src.config import get_settings  # noqa: E402
from src.engine import PolicyRAG  # noqa: E402
from src.prompts import PROMPT_VERSION  # noqa: E402


def load_questions(path: Path) -> list[tuple[str, str]]:
    """Read ``ID|question`` lines and keep their order."""
    questions: list[tuple[str, str]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or "|" not in line:
            continue
        question_id, text = line.split("|", 1)
        questions.append((question_id.strip(), text.strip()))
    return questions


def citation_labels(result: Any) -> list[str]:
    """Short citation labels for console and Markdown output."""
    labels: list[str] = []
    for citation in result.citations:
        label = f"{citation.filename} p.{citation.page}"
        if label not in labels:
            labels.append(label)
    return labels


def one_line(text: str, limit: int = 0) -> str:
    text = " ".join((text or "").split())
    if limit and len(text) > limit:
        return text[:limit]
    return text


def write_markdown(path: Path, payload: dict[str, Any]) -> None:
    summary = payload["summary"]
    lines = [
        f"# Extended run: {payload['label']}",
        "",
        f"- Started: {payload['started_at']}",
        f"- Model: `{payload['model']}`",
        f"- Prompt: `{payload['prompt_version']}`",
        f"- Questions: {payload['questions']}",
        f"- Refused: {summary['refused']}",
        f"- Verified: {summary['verified']}",
        f"- Latency: mean {summary['latency_s']['mean']:.2f}s, "
        f"median {summary['latency_s']['median']:.2f}s, "
        f"max {summary['latency_s']['max']:.2f}s",
        f"- Tokens: {summary['tokens_total']}",
        "",
        "| ID | Refused | Verified | Citations | Latency (s) | Trace ID | Question | Answer |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for record in payload["records"]:
        refused = "n/a" if record["refused"] is None else ("yes" if record["refused"] else "no")
        verified = (
            "n/a" if record["verified"] is None else ("yes" if record["verified"] else "no")
        )
        citations = ", ".join(record["citations"]) or "-"
        cells = [
            record["id"],
            refused,
            verified,
            citations,
            f"{record['latency_s']:.2f}",
            record["trace_id"] or "-",
            record["question"],
            record["answer"],
        ]
        escaped = [str(value).replace("|", "\\|").replace("\n", "<br>") for value in cells]
        lines.append("| " + " | ".join(escaped) + " |")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", required=True)
    parser.add_argument("--label", required=True)
    args = parser.parse_args(argv)

    questions = load_questions(Path(args.questions))
    if not questions:
        print("No questions found.", file=sys.stderr)
        return 2

    settings = get_settings()
    engine = PolicyRAG(settings)
    out_dir = ROOT / "eval" / "extended"
    out_dir.mkdir(parents=True, exist_ok=True)

    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    started = time.perf_counter()
    records: list[dict[str, Any]] = []

    for index, (question_id, question) in enumerate(questions, start=1):
        print(f"[{index}/{len(questions)}] {question_id} ... ", end="", flush=True)
        case_started = time.perf_counter()
        try:
            result = engine.answer(
                question,
                session_id=f"{args.label}-{question_id}",
                tags=["extended", args.label],
            )
            record = {
                "id": question_id,
                "question": question,
                "answer": result.answer,
                "refused": result.refusal,
                "citations": citation_labels(result),
                "verified": result.verification.passed,
                "latency_s": round(result.timings.total_ms / 1000, 3),
                "trace_id": result.trace_id,
                "tokens": result.token_usage.total_tokens,
                "session_id": result.session_id,
                "error": "",
            }
        except Exception as exc:  # Keep the battery running after one failure.
            record = {
                "id": question_id,
                "question": question,
                "answer": f"ERROR: {exc}",
                "refused": None,
                "citations": [],
                "verified": None,
                "latency_s": round(time.perf_counter() - case_started, 3),
                "trace_id": "",
                "tokens": 0,
                "session_id": f"{args.label}-{question_id}",
                "error": str(exc),
            }

        records.append(record)
        refused = "?" if record["refused"] is None else ("y" if record["refused"] else "n")
        verified = "?" if record["verified"] is None else ("y" if record["verified"] else "n")
        cites = ", ".join(record["citations"]) or "-"
        print(
            f"refused={refused} verified={verified} cites={cites} "
            f"| {one_line(record['answer'], 90)} | {record['latency_s']:.2f}s"
        )

    elapsed_s = time.perf_counter() - started
    measured = [record["latency_s"] for record in records if not record["error"]]
    summary = {
        "refused": sum(1 for record in records if record["refused"] is True),
        "verified": sum(1 for record in records if record["verified"] is True),
        "errors": sum(1 for record in records if record["error"]),
        "latency_s": {
            "mean": round(statistics.fmean(measured), 3) if measured else 0.0,
            "median": round(statistics.median(measured), 3) if measured else 0.0,
            "max": round(max(measured), 3) if measured else 0.0,
        },
        "tokens_total": sum(record["tokens"] for record in records),
    }
    payload = {
        "label": args.label,
        "model": settings.ollama_model,
        "prompt_version": PROMPT_VERSION,
        "started_at": started_at,
        "elapsed_s": round(elapsed_s, 2),
        "questions": len(records),
        "records": records,
        "summary": summary,
    }

    json_path = out_dir / f"{args.label}_results.json"
    md_path = out_dir / f"{args.label}_results.md"
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    write_markdown(md_path, payload)

    print()
    print(
        f"Questions {len(records)} | refused {summary['refused']} | "
        f"verified {summary['verified']} | errors {summary['errors']}"
    )
    print(
        f"Latency mean {summary['latency_s']['mean']:.2f}s | "
        f"median {summary['latency_s']['median']:.2f}s | "
        f"max {summary['latency_s']['max']:.2f}s"
    )
    print(f"Tokens {summary['tokens_total']} | elapsed {elapsed_s:.1f}s")
    print(f"JSON: {json_path}")
    print(f"Markdown: {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
