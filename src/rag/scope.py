"""Deterministic scope guard for out-of-syllabus questions."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

from src.config import Settings, get_settings
from src.schemas import ScopeDecision

SCOPE_MESSAGE = (
    "I can only answer questions grounded in the Cendara University policy "
    "corpus (academic policies, exams, calendar, enrollment, fees, financial "
    "aid, programs, and international student guidance). I do not have a "
    "source for this question, so I will not invent an answer."
)

GREETING_PATTERN = re.compile(
    r"^\s*(hi|hello|hey|good (morning|afternoon|evening)|namaste)\b",
    re.IGNORECASE,
)


@lru_cache(maxsize=4)
def _load_scope_file(path: str) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}


def load_scope_config(settings: Settings | None = None) -> dict:
    """Load and cache scope configuration for the given settings path."""
    settings = settings or get_settings()
    return _load_scope_file(str(settings.scope_config_path))


def check_scope(question: str, settings: Settings | None = None) -> ScopeDecision:
    settings = settings or get_settings()
    config = load_scope_config(settings)
    text = question.strip()
    if not text:
        return ScopeDecision(blocked=True, reason="Empty question.", kind="none")

    for entity in config.get("blocked_entities", []):
        if re.search(rf"\b{re.escape(entity)}\b", text, re.IGNORECASE):
            return ScopeDecision(
                blocked=True,
                reason=(
                    f"The question refers to {entity}, but the indexed corpus only "
                    "contains Cendara University documents. A policy answer about a "
                    "different institution would be unsupported."
                ),
                matched=entity,
                kind="entity",
            )

    for pattern in config.get("blocked_patterns", []):
        if re.search(rf"\b{re.escape(pattern)}\b", text, re.IGNORECASE):
            return ScopeDecision(
                blocked=True,
                reason=(
                    f"The question is outside the academic-policy corpus "
                    f"(matched: {pattern}). No indexed document supports an answer."
                ),
                matched=pattern,
                kind="pattern",
            )

    return ScopeDecision(blocked=False)


def is_greeting(question: str) -> bool:
    return bool(GREETING_PATTERN.search(question.strip()))
