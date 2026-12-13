"""Sync the prompt templates in src/prompts.py to Langfuse Prompt Management.

Creates (or skips if they already exist) three chat prompts. When content
changes, a new version is created:

- ``campus-policy-filter``      (metadata filter extraction)
- ``campus-policy-answer``      (grounded answer generation)
- ``campus-policy-repair``      (citation repair)

Prompt variables are converted to Langfuse's double-brace syntax
(``{question}`` -> ``{{question}}``). No-op when Langfuse keys are not set.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.prompts import (  # noqa: E402
    ANSWER_SYSTEM,
    ANSWER_USER_TEMPLATE,
    FILTER_SYSTEM,
    FILTER_USER_TEMPLATE,
    REPAIR_SYSTEM,
    REPAIR_USER_TEMPLATE,
)


def _langfuse_safe(template: str) -> str:
    """Convert a Python .format() template to a Langfuse prompt template."""
    # Undo the doubled braces used as .format() escapes ({{ -> {).
    template = template.replace("{{", "{").replace("}}", "}")
    # Convert {var} placeholders to Langfuse's {{var}} syntax.
    return re.sub(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", r"{{\1}}", template)


def _chat_prompt(system: str, user: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": _langfuse_safe(system)},
        {"role": "user", "content": _langfuse_safe(user)},
    ]


def _prompt_signature(messages: list[dict]) -> list[tuple[str, str]]:
    return [(message.get("role"), message.get("content")) for message in messages]


PROMPTS: list[tuple[str, list[dict[str, str]]]] = [
    ("campus-policy-filter", _chat_prompt(FILTER_SYSTEM, FILTER_USER_TEMPLATE)),
    ("campus-policy-answer", _chat_prompt(ANSWER_SYSTEM, ANSWER_USER_TEMPLATE)),
    ("campus-policy-repair", _chat_prompt(REPAIR_SYSTEM, REPAIR_USER_TEMPLATE)),
]


def get_client():
    from src.config import get_settings

    settings = get_settings()
    if not settings.langfuse_ready:
        return None
    from langfuse import get_client as lf_get_client

    return lf_get_client()


def main() -> int:
    client = get_client()
    if client is None:
        print("Langfuse keys not configured; skipping prompt sync.")
        return 0

    for name, messages in PROMPTS:
        try:
            try:
                existing = client.get_prompt(name=name, type="chat", label="production")
            except Exception:
                existing = None
            if existing is not None and _prompt_signature(
                existing.prompt
            ) == _prompt_signature(messages):
                print(f"prompt '{name}' already exists; skipping")
                continue
            # Content differs (or the prompt is new): create_prompt makes a
            # new version of the prompt.
            client.create_prompt(
                name=name,
                prompt=messages,
                labels=["production"],
                type="chat",
            )
            print(f"created prompt '{name}' (new version)")
        except Exception as exc:
            print(f"failed to sync prompt '{name}': {exc}")
            continue
    try:
        client.flush()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
