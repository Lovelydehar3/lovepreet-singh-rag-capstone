"""Text normalization and chunking helpers shared by ingestion and retrieval."""

from __future__ import annotations

import re

LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\u00ad": "",
}

QUOTE_MAP = {
    "\u2018": "'",
    "\u2019": "'",
    "\u201a": "'",
    "\u201b": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u201e": '"',
    "\u2013": "-",
    "\u2014": "-",
    "\u2212": "-",
    "\u2026": "...",
    "\u00a0": " ",
    "\u2009": " ",
    "\u202f": " ",
}


THINK_BLOCK_RE = re.compile(r"<think\b[^>]*>.*?</think\s*>", re.IGNORECASE | re.DOTALL)
THINK_OPEN_RE = re.compile(r"<think\b[^>]*>.*$", re.IGNORECASE | re.DOTALL)
SPECIAL_TOKEN_RE = re.compile(r"<\|[^|>]+\|>")


def strip_reasoning(text: str) -> str:
    """Remove Qwen-style thinking blocks and chat special tokens."""
    text = THINK_BLOCK_RE.sub("", text or "")
    text = THINK_OPEN_RE.sub("", text)
    # Qwen sometimes emits only a closing tag when thinking is disabled.
    closes = list(re.finditer(r"</think\s*>", text, re.IGNORECASE))
    if closes:
        text = text[closes[-1].end() :]
    text = SPECIAL_TOKEN_RE.sub("", text)
    return text.strip()


def normalize_text(text: str) -> str:
    """Normalize PDF text without changing policy facts."""
    text = text or ""
    for source, target in {**LIGATURES, **QUOTE_MAP}.items():
        text = text.replace(source, target)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # De-hyphenate words split across visual lines: "lec-\nture" -> "lecture".
    text = re.sub(r"(?<=[A-Za-z])-\s*\n\s*(?=[a-z])", "", text)
    # Join numeric ranges broken across lines: "2024-\n2025" -> "2024-2025".
    text = re.sub(r"(?<=\d)-\s+(\d)", r"-\1", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def normalize_heading(text: str) -> str:
    """Canonical form used to match reviewed section hints."""
    value = normalize_text(text)
    value = re.sub(r"\s+", " ", value)
    value = value.strip(" .:;")
    return value.casefold()


def join_lines(lines: list[str]) -> str:
    """Join visual lines, repairing end-of-line hyphenation."""
    if not lines:
        return ""
    result = lines[0].strip()
    for line in lines[1:]:
        line = line.strip()
        if not line:
            continue
        if result.endswith("-") and line[:1].islower():
            result = result[:-1] + line
        elif result.endswith("-") and line[:1].isdigit():
            result = result[:-1] + line
        else:
            result = f"{result} {line}"
    return result


def split_sentences(text: str) -> list[str]:
    """Lightweight sentence splitter; good enough for chunk boundaries."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", text)
    return [part.strip() for part in parts if part.strip()]


def chunk_text(text: str, target_chars: int = 900, overlap_chars: int = 150) -> list[str]:
    """Split text into page-local, sentence-aware chunks with character overlap."""
    text = normalize_text(text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    if len(text) <= target_chars:
        return [text]

    chunks: list[str] = []
    start = 0
    length = len(text)
    while start < length:
        hard_end = min(start + target_chars, length)
        if hard_end >= length:
            end = length
        else:
            window = text[start:hard_end]
            sentence_ends = [m.end() for m in re.finditer(r"[.!?]\s+", window)]
            if sentence_ends and sentence_ends[-1] > target_chars * 0.55:
                end = start + sentence_ends[-1]
            else:
                space = text.rfind(" ", start + int(target_chars * 0.6), hard_end)
                end = space if space > start else hard_end
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= length:
            break
        start = max(end - overlap_chars, start + 1)
        next_space = text.find(" ", start)
        if next_space != -1 and next_space < start + 40:
            start = next_space + 1
    return chunks


def truncate(text: str, limit: int = 320) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "..."


def compact(value: str) -> str:
    """Normalize text for deterministic answer/fact comparisons."""
    value = normalize_text(value).casefold()
    value = value.replace("-", "-").replace("–", "-")
    value = re.sub(r"\s*-\s*", "-", value)
    value = re.sub(r"\s+", " ", value)
    value = re.sub(r"[^a-z0-9%.,;:/\- ]+", "", value)
    return value.strip()
