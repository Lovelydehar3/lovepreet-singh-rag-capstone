"""Token-usage extraction helpers for ChatOllama responses."""

from __future__ import annotations

from typing import Any

from src.schemas import TokenUsage


def usage_from_message(message: Any) -> TokenUsage:
    usage = getattr(message, "usage_metadata", None) or {}
    prompt = int(usage.get("input_tokens") or 0)
    completion = int(usage.get("output_tokens") or 0)
    total = int(usage.get("total_tokens") or 0)

    metadata = getattr(message, "response_metadata", None) or {}
    prompt = prompt or int(metadata.get("prompt_eval_count") or 0)
    completion = completion or int(metadata.get("eval_count") or 0)
    total = total or (prompt + completion)
    return TokenUsage(
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=total,
    )


def merge_usage(*usages: TokenUsage) -> TokenUsage:
    result = TokenUsage()
    for usage in usages:
        result = result.merge(usage)
    return result
