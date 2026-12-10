"""Corpus metadata loading and lookup helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from src.config import Settings, get_settings
from src.rag.text import normalize_heading


@dataclass(frozen=True)
class SectionEntry:
    doc_id: str
    doc_title: str
    section_path: str
    section_leaf: str
    category: str


@dataclass(frozen=True)
class CorpusStats:
    documents: int
    pages: int
    chunks: int
    sections: int


def load_manifest(settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    if not settings.manifest_path.exists():
        raise FileNotFoundError(
            f"Missing {settings.manifest_path}. Run: python scripts/fetch_data.py"
        )
    return json.loads(settings.manifest_path.read_text(encoding="utf-8"))


def load_corpus_config(settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    return yaml.safe_load(settings.corpus_config_path.read_text(encoding="utf-8"))


def get_documents(settings: Settings | None = None) -> list[dict[str, Any]]:
    return list(load_manifest(settings)["documents"])


def get_document(doc_id: str, settings: Settings | None = None) -> dict[str, Any]:
    for doc in get_documents(settings):
        if doc["doc_id"] == doc_id:
            return doc
    raise KeyError(f"Unknown document: {doc_id}")


def allowed_categories(settings: Settings | None = None) -> list[str]:
    config = load_corpus_config(settings)
    values: list[str] = []
    for doc in config["documents"]:
        for category in [doc["category"], *[r["category"] for r in doc.get("category_rules", [])]]:
            if category not in values:
                values.append(category)
    return sorted(values)


def allowed_doc_ids(settings: Settings | None = None) -> list[str]:
    return sorted(doc["doc_id"] for doc in get_documents(settings))


def assign_category(doc: dict[str, Any], section_path: str) -> str:
    normalized = section_path.casefold()
    for rule in doc.get("category_rules", []):
        if rule["match"].casefold() in normalized:
            return rule["category"]
    return doc["category"]


@lru_cache(maxsize=8)
def section_catalog(settings: Settings | None = None) -> tuple[SectionEntry, ...]:
    settings = settings or get_settings()
    entries: dict[tuple[str, str], SectionEntry] = {}

    if settings.chunks_path.exists():
        with settings.chunks_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                key = (row["doc_id"], row["section_path"])
                entries[key] = SectionEntry(
                    doc_id=row["doc_id"],
                    doc_title=row["doc_title"],
                    section_path=row["section_path"],
                    section_leaf=row["section_leaf"],
                    category=row["category"],
                )
    else:
        for doc in get_documents(settings):
            for hint in doc.get("section_hints", []):
                path = hint
                entries[(doc["doc_id"], path)] = SectionEntry(
                    doc_id=doc["doc_id"],
                    doc_title=doc["title"],
                    section_path=path,
                    section_leaf=hint,
                    category=assign_category(doc, path),
                )

    return tuple(
        sorted(entries.values(), key=lambda e: (e.doc_id, e.section_path.casefold()))
    )


def clear_corpus_cache() -> None:
    section_catalog.cache_clear()


def corpus_stats(settings: Settings | None = None) -> CorpusStats:
    settings = settings or get_settings()
    manifest = load_manifest(settings)
    chunk_count = 0
    section_keys: set[tuple[str, str]] = set()
    if settings.chunks_path.exists():
        with settings.chunks_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                chunk_count += 1
                section_keys.add((row["doc_id"], row["section_path"]))
    return CorpusStats(
        documents=manifest["document_count"],
        pages=manifest["total_pages"],
        chunks=chunk_count,
        sections=len(section_keys),
    )


def find_sections_for_text(text: str, limit: int = 8) -> list[SectionEntry]:
    needle = normalize_heading(text)
    matches = [
        entry
        for entry in section_catalog()
        if needle and needle in normalize_heading(entry.section_path)
    ]
    return matches[:limit]


def document_path(doc_id: str, settings: Settings | None = None) -> Path:
    settings = settings or get_settings()
    doc = get_document(doc_id, settings)
    return settings.raw_dir / doc["filename"]
