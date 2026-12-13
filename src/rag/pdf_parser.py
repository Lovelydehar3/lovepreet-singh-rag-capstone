"""Heading-aware, page-bounded PDF parsing for exact citations.

Every emitted chunk belongs to exactly one PDF page and one hierarchical
section path. That invariant is what makes the citation verifier deterministic:
a citation is not generated free-form by the LLM; it is assembled from the
metadata of the retrieved evidence.

The parser uses font size for top-level headings and a reviewed list of exact
section hints for 10 pt subsection headings. Hints are validated against the
extracted text, so a typo in config/corpus.yaml is reported instead of silently
inventing a section.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf

from src.config import Settings, get_settings
from src.rag.corpus import assign_category, load_corpus_config, load_manifest
from src.rag.text import (
    chunk_text,
    join_lines,
    normalize_heading,
    normalize_text,
    truncate,
)
from src.schemas import Chunk

logger = logging.getLogger(__name__)

_ENTRY_WRAP = "\x00"
_MONTH_RE = re.compile(
    r"\b(?:January|February|March|April|May|June|July|August|September|"
    r"October|November|December)\b",
    re.IGNORECASE,
)
_YEAR_END_RE = re.compile(r"\b(?:19|20)\d{2}\s*$")
_YEAR_ONLY_RE = re.compile(r"^(?:19|20)\d{2}$")


@dataclass
class PageSection:
    page: int
    section_stack: list[str]
    text: str


@dataclass
class ParseStats:
    doc_id: str
    pages: int
    chunks: int
    sections: int
    missing_hints: list[str]


def _clean_extracted_text(text: str) -> str:
    """Repair the missing-glyph code point used for ``>=`` in the PDFs."""
    return (text or "").replace("\uffff", "≥")


def _block_text(block: dict[str, Any]) -> tuple[str, float]:
    lines = []
    max_size = 0.0
    for line in block.get("lines", []):
        spans = line.get("spans", [])
        line_text = _clean_extracted_text(
            "".join(span.get("text", "") for span in spans)
        ).strip()
        if line_text:
            lines.append(line_text)
        for span in spans:
            max_size = max(max_size, float(span.get("size", 0.0)))
    if not lines:
        return "", max_size

    short_lines = sum(1 for line in lines if len(line) <= 32)
    if len(lines) >= 3 and short_lines >= max(2, int(len(lines) * 0.6)):
        # Table-like block: preserve cell boundaries for readable evidence.
        text = " | ".join(lines)
    else:
        text = join_lines(lines)
    return normalize_text(_clean_extracted_text(text)), max_size


def _cell_lines(cell: str | None) -> list[str]:
    return [
        line.strip()
        for line in _clean_extracted_text(cell or "").splitlines()
        if line.strip()
    ]


def _date_complete(text: str) -> bool:
    value = text.strip()
    return bool(
        _MONTH_RE.search(value)
        and _YEAR_END_RE.search(value)
        and not value.endswith((",", "-", "–", "—"))
    )


def _event_incomplete(text: str) -> bool:
    return text.count("(") > text.count(")")


def _is_event_continuation(text: str) -> bool:
    value = text.strip()
    return bool(value) and (value[0] in "([{" or value[0].islower())


def _row_text(row: tuple[str | None, ...]) -> str:
    lines: list[str] = []
    for cell in row:
        lines.extend(_cell_lines(cell))
    return " | ".join(lines)


def _table_text(rows: list[tuple[str | None, ...]]) -> str:
    return "\n".join(text for row in rows if (text := _row_text(row)))


def _is_date_event_table(rows: list[tuple[str | None, ...]]) -> bool:
    if not rows or len(rows[0]) < 2:
        return False
    header = [
        normalize_heading(_clean_extracted_text(cell or "")) for cell in rows[0][:2]
    ]
    return header == ["date", "event"]


def _pair_table_rows(
    rows: list[tuple[str | None, ...]], page_number: int
) -> list[str] | None:
    """Pair Date/Event cells into ``Event: Date`` entries.

    Continuation lines are merged across rows before pairing. If any row cannot
    be paired exactly, that row is emitted as its original text and a warning is
    logged; if a continuation is left dangling, the whole table falls back.
    """
    if not _is_date_event_table(rows):
        return None

    dates_by_row: dict[int, list[str]] = {}
    events_by_row: dict[int, list[str]] = {}
    raw_rows: dict[int, str] = {}
    pending_date = ""
    pending_date_row: int | None = None
    pending_event = ""
    pending_event_row: int | None = None
    last_event_row: int | None = None

    for row_index, row in enumerate(rows[1:], start=1):
        raw_rows[row_index] = _row_text(row)
        date_lines = _cell_lines(row[0] if len(row) > 0 else "")
        event_lines = _cell_lines(row[1] if len(row) > 1 else "")

        for line in date_lines:
            if pending_date:
                pending_date = f"{pending_date} {line}".strip()
                if _date_complete(pending_date):
                    dates_by_row.setdefault(pending_date_row, []).append(pending_date)
                    pending_date = ""
                    pending_date_row = None
                continue
            if _YEAR_ONLY_RE.fullmatch(line):
                logger.warning(
                    "Date/Event table on page %d has an orphan year %r",
                    page_number,
                    line,
                )
                return None
            if _date_complete(line):
                dates_by_row.setdefault(row_index, []).append(line)
            else:
                pending_date = line
                pending_date_row = row_index

        for line in event_lines:
            if pending_event:
                pending_event = f"{pending_event} {line}".strip()
                if not _event_incomplete(pending_event):
                    events_by_row.setdefault(pending_event_row, []).append(pending_event)
                    last_event_row = pending_event_row
                    pending_event = ""
                    pending_event_row = None
                continue
            if _is_event_continuation(line) and last_event_row is not None:
                events = events_by_row[last_event_row]
                events[-1] = f"{events[-1]} {line}".strip()
                continue
            if _event_incomplete(line):
                pending_event = line
                pending_event_row = row_index
            else:
                events_by_row.setdefault(row_index, []).append(line)
                last_event_row = row_index

    if pending_date or pending_event:
        logger.warning(
            "Date/Event table on page %d has an unpaired continuation "
            "(date=%r, event=%r); using the original table text",
            page_number,
            pending_date,
            pending_event,
        )
        return None

    entries: list[str] = []
    for row_index in sorted(set(dates_by_row) | set(events_by_row)):
        dates = dates_by_row.get(row_index, [])
        events = events_by_row.get(row_index, [])
        if len(dates) != len(events):
            logger.warning(
                "Date/Event table on page %d row %d cannot pair %d dates with "
                "%d events; using the original row text",
                page_number,
                row_index,
                len(dates),
                len(events),
            )
            fallback = raw_rows.get(row_index, "")
            if fallback:
                entries.append(fallback)
            continue
        entries.extend(
            f"{event}: {date}" for date, event in zip(dates, events, strict=True)
        )
    return entries or None


@dataclass
class DateEventTable:
    bbox: tuple[float, float, float, float]
    entries: list[str]


def _table_for_block(
    block_bbox: tuple[float, float, float, float], tables: list[DateEventTable]
) -> int | None:
    ax0, ay0, ax1, ay1 = block_bbox
    for index, table in enumerate(tables):
        bx0, by0, bx1, by1 = table.bbox
        if ax0 < bx1 and ax1 > bx0 and ay0 < by1 and ay1 > by0:
            return index
    return None


def _date_event_tables(page: pymupdf.Page, page_number: int) -> list[DateEventTable]:
    """Return paired Date/Event tables; other tables are left untouched."""
    tables: list[DateEventTable] = []
    for table in page.find_tables().tables:
        rows = table.extract()
        if not _is_date_event_table(rows):
            continue
        entries = _pair_table_rows(rows, page_number)
        if entries is None:
            fallback = _table_text(rows)
            if not fallback:
                continue
            logger.warning(
                "Date/Event table on page %d could not be paired exactly; "
                "using its original text",
                page_number,
            )
            entries = [fallback]
        tables.append(
            DateEventTable(
                bbox=tuple(float(value) for value in table.bbox),
                entries=entries,
            )
        )
    return tables


def _wrap_entries(entries: list[str]) -> str:
    return "".join(f"{_ENTRY_WRAP}{entry}{_ENTRY_WRAP}" for entry in entries)


def _pack_units(units: list[str], target_chars: int) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for raw_unit in units:
        unit = raw_unit.strip()
        if not unit:
            continue
        added = len(unit) + (2 if current else 0)
        if current and current_len + added > target_chars:
            chunks.append("\n\n".join(current))
            current = [unit]
            current_len = len(unit)
        else:
            current.append(unit)
            current_len += added
    if current:
        chunks.append("\n\n".join(current))
    return chunks


def _chunk_section_text(
    text: str, target_chars: int = 900, overlap_chars: int = 150
) -> list[str]:
    """Chunk prose normally while keeping wrapped table entries atomic."""
    if _ENTRY_WRAP not in text:
        return chunk_text(text, target_chars=target_chars, overlap_chars=overlap_chars)

    units: list[str] = []
    for index, part in enumerate(text.split(_ENTRY_WRAP)):
        part = part.strip()
        if not part:
            continue
        if index % 2:
            units.append(part)
        else:
            units.extend(
                chunk_text(part, target_chars=target_chars, overlap_chars=overlap_chars)
            )
    return _pack_units(units, target_chars)



def _strip_trailing_page_number(text: str, page: int) -> str:
    """Remove a footer page number only when it is a standalone last line.

    The old cleanup used ``\\s+<page>$``, which also matched inline values
    such as ``Credit Hours: 3`` when the course happened to be on page 3.
    """
    lines = text.rstrip().splitlines()
    if lines and lines[-1].strip() == str(page):
        lines = lines[:-1]
    return "\n".join(lines).strip()


def _is_footer(text: str, y0: float, page_height: float) -> bool:
    if y0 < page_height * 0.9:
        return False
    return bool(re.fullmatch(r"\d{1,3}", text.strip()))


def _detect_heading(
    text: str,
    max_size: float,
    *,
    page_index: int,
    is_first_block: bool,
    in_toc: bool,
    hints: set[str],
) -> int:
    norm = normalize_heading(text)
    if not norm or len(text) > 130 or len(text.split()) > 20:
        return 0

    # The document title block on page 1 is not a section.
    if page_index == 0 and is_first_block and max_size >= 13.0:
        return 0

    if in_toc:
        # Inside a table of contents, only a larger heading ends TOC mode.
        return 1 if max_size >= 11.5 else 0

    if max_size >= 13.5:
        return 1
    if max_size >= 11.5:
        return 1
    if norm in hints:
        return 2
    if re.match(r"^\d+(?:\.\d+)*\.?\s+[A-Z]", text) and len(text) <= 90:
        return 2
    if re.match(r"^[A-Z]{2,4}\d{3}:", text) and len(text) <= 100:
        return 2
    return 0


def _push_heading(stack: list[tuple[int, str]], level: int, text: str) -> None:
    while stack and stack[-1][0] >= level:
        stack.pop()
    if not stack and level > 1:
        # A subsection without a parent is still a valid section path.
        stack.append((1, text))
        return
    stack.append((level, text))


def parse_pdf(doc: dict[str, Any], settings: Settings | None = None) -> tuple[list[Chunk], ParseStats]:
    settings = settings or get_settings()
    pdf_path = settings.raw_dir / doc["filename"]
    if not pdf_path.exists():
        raise FileNotFoundError(f"Missing PDF: {pdf_path}")

    hints = {normalize_heading(hint) for hint in doc.get("section_hints", [])}
    skip_sections = {normalize_heading(item) for item in doc.get("skip_sections", [])}
    fallback_section = doc["title"]

    page_sections: list[PageSection] = []
    raw_texts: list[str] = []
    stack: list[tuple[int, str]] = [(1, fallback_section)]
    in_toc = False

    with pymupdf.open(pdf_path) as pdf:
        if doc.get("page_count") and pdf.page_count != int(doc["page_count"]):
            raise ValueError(
                f"{doc['filename']}: manifest says {doc['page_count']} pages, PDF has {pdf.page_count}"
            )

        for page_index, page in enumerate(pdf):
            blocks = [
                block
                for block in page.get_text("dict").get("blocks", [])
                if block.get("type") == 0
            ]
            page_height = float(page.rect.height)
            tables = _date_event_tables(page, page_index + 1)
            used_tables: set[int] = set()
            buffer: list[str] = []

            def flush(page_number: int, section_stack: list[tuple[int, str]]) -> None:
                nonlocal buffer
                text = normalize_text("\n\n".join(buffer)).strip()
                if text:
                    page_sections.append(
                        PageSection(
                            page=page_number,
                            section_stack=[label for _, label in section_stack],
                            text=text,
                        )
                    )
                buffer = []

            for block_index, block in enumerate(blocks):
                text, max_size = _block_text(block)
                if not text:
                    continue
                raw_texts.append(text)

                y0 = float(block.get("bbox", (0, 0, 0, 0))[1])
                if _is_footer(text, y0, page_height):
                    continue

                table_index = _table_for_block(
                    tuple(block.get("bbox", (0, 0, 0, 0))), tables
                )
                if table_index is not None:
                    if table_index not in used_tables:
                        used_tables.add(table_index)
                        buffer.append(_wrap_entries(tables[table_index].entries))
                    continue

                level = _detect_heading(
                    text,
                    max_size,
                    page_index=page_index,
                    is_first_block=block_index == 0,
                    in_toc=in_toc,
                    hints=hints,
                )
                if level:
                    flush(page_index + 1, stack)
                    norm = normalize_heading(text)
                    if norm in {"table of contents", "contents"}:
                        in_toc = True
                    elif in_toc and level >= 1:
                        in_toc = False
                    if level == 1:
                        stack = [(1, text)]
                    else:
                        _push_heading(stack, level, text)
                    continue

                buffer.append(text)

            flush(page_index + 1, stack)

    chunks: list[Chunk] = []
    seen_text: set[str] = set()
    section_keys: set[str] = set()
    global_index = 0

    for section in page_sections:
        path = " > ".join(section.section_stack).strip() or fallback_section
        leaf = section.section_stack[-1] if section.section_stack else fallback_section
        norm_path = normalize_heading(path)
        if any(
            skip == normalize_heading(leaf) or skip in norm_path
            for skip in skip_sections
            if skip
        ):
            continue

        text = normalize_text(section.text)
        # A footer page number occasionally gets attached to the last body
        # block. Only remove it when it is a standalone trailing line, never
        # when it is an inline value such as "Credit Hours: 3".
        text = _strip_trailing_page_number(text, section.page)
        if len(text) < 35:
            continue
        if path == doc["title"] and len(text) < 80:
            # Title-only page-1 block, not policy evidence.
            continue

        section_keys.add(path)
        category = assign_category(doc, path)
        for piece in _chunk_section_text(text, target_chars=900, overlap_chars=150):
            dedupe_key = normalize_heading(piece)
            if not dedupe_key or dedupe_key in seen_text:
                continue
            seen_text.add(dedupe_key)
            embed_text = f"{doc['title']} | {path} | page {section.page}\n{piece}"
            chunks.append(
                Chunk(
                    chunk_id=f"{doc['doc_id']}-{global_index:04d}",
                    doc_id=doc["doc_id"],
                    doc_title=doc["title"],
                    filename=doc["filename"],
                    category=category,
                    page=section.page,
                    section_path=path,
                    section_leaf=leaf,
                    parent_section=(
                        section.section_stack[-2]
                        if len(section.section_stack) >= 2
                        else ""
                    ),
                    text=piece,
                    embed_text=embed_text,
                    chunk_index=global_index,
                    source_url=doc["source_url"],
                    sha256=doc["sha256"],
                    academic_year=doc.get("academic_year", "2024-2025"),
                    char_count=len(piece),
                )
            )
            global_index += 1

    all_text = normalize_heading(" ".join(raw_texts))
    missing_hints = [
        hint for hint in doc.get("section_hints", []) if normalize_heading(hint) not in all_text
    ]

    stats = ParseStats(
        doc_id=doc["doc_id"],
        pages=int(doc.get("page_count", 0)),
        chunks=len(chunks),
        sections=len(section_keys),
        missing_hints=missing_hints,
    )
    return chunks, stats


def parse_corpus(settings: Settings | None = None) -> tuple[list[Chunk], list[ParseStats]]:
    settings = settings or get_settings()
    manifest = load_manifest(settings)
    config_docs = {
        doc["doc_id"]: doc for doc in load_corpus_config(settings)["documents"]
    }
    all_chunks: list[Chunk] = []
    stats: list[ParseStats] = []
    for manifest_doc in manifest["documents"]:
        overrides = config_docs.get(manifest_doc["doc_id"], {})
        doc = {
            **manifest_doc,
            **{
                key: overrides[key]
                for key in ("category_rules", "section_hints", "skip_sections")
                if key in overrides
            },
            "academic_year": manifest.get("academic_year", "2024-2025"),
        }
        chunks, doc_stats = parse_pdf(doc, settings)
        all_chunks.extend(chunks)
        stats.append(doc_stats)
    return all_chunks, stats


def write_chunks_jsonl(chunks: list[Chunk], settings: Settings | None = None) -> Path:
    settings = settings or get_settings()
    settings.processed_dir.mkdir(parents=True, exist_ok=True)
    with settings.chunks_path.open("w", encoding="utf-8") as fh:
        for chunk in chunks:
            fh.write(json.dumps(chunk.model_dump(mode="json"), ensure_ascii=False) + "\n")
    return settings.chunks_path


def load_chunks_jsonl(settings: Settings | None = None) -> list[Chunk]:
    settings = settings or get_settings()
    if not settings.chunks_path.exists():
        raise FileNotFoundError(
            f"Missing {settings.chunks_path}. Run: python -m src.rag.ingest --reset"
        )
    chunks: list[Chunk] = []
    with settings.chunks_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                chunks.append(Chunk.model_validate(json.loads(line)))
    return chunks


def parser_summary(stats: list[ParseStats]) -> str:
    lines = []
    for item in stats:
        missing = (
            f" | MISSING HINTS: {item.missing_hints}" if item.missing_hints else ""
        )
        lines.append(
            f"{item.doc_id:32s} pages={item.pages:2d} chunks={item.chunks:3d} "
            f"sections={item.sections:2d}{missing}"
        )
    return "\n".join(lines)


def chunk_preview(chunk: Chunk) -> str:
    return (
        f"[{chunk.chunk_id}] {chunk.filename} p.{chunk.page} | {chunk.section_path} "
        f"| {chunk.category}\n{truncate(chunk.text, 280)}"
    )
