"""Build the persistent Chroma index from the Cendara PDF corpus."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime

from src.config import get_settings
from src.rag.pdf_parser import (
    load_chunks_jsonl,
    parse_corpus,
    parser_summary,
    write_chunks_jsonl,
)
from src.rag.retriever import get_chroma_client, get_collection, get_embeddings


def build_index(*, reset: bool = False, skip_parse: bool = False) -> dict:
    settings = get_settings()
    settings.ensure_dirs()

    if skip_parse:
        chunks = load_chunks_jsonl(settings)
        stats = None
        print(f"Loaded {len(chunks)} chunks from {settings.chunks_path}")
    else:
        started = time.perf_counter()
        chunks, stats = parse_corpus(settings)
        write_chunks_jsonl(chunks, settings)
        print(parser_summary(stats))
        print(
            f"Parsed {len(chunks)} page-bounded chunks in "
            f"{time.perf_counter() - started:.1f}s"
        )
        missing = [hint for item in stats for hint in item.missing_hints]
        if missing:
            print("\nWARNING: section hints not found in extracted text:")
            for hint in missing:
                print("  -", hint)

    if not chunks:
        raise RuntimeError("No chunks were produced. Check the PDFs and corpus manifest.")

    client = get_chroma_client(str(settings.chroma_dir))
    if reset:
        try:
            client.delete_collection(settings.chroma_collection)
            print(f"Deleted existing collection: {settings.chroma_collection}")
        except Exception:
            pass

    try:
        collection = client.get_or_create_collection(
            name=settings.chroma_collection,
            metadata={"hnsw:space": "cosine"},
        )
    except Exception as exc:
        raise RuntimeError(
            f"Could not create Chroma collection: {exc}. "
            "If the collection exists with a different distance metric, rerun with --reset."
        ) from exc

    embeddings = get_embeddings(
        settings.ollama_embed_model, settings.ollama_base_url
    )
    batch_size = 32
    started = time.perf_counter()
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        texts = [chunk.embed_text for chunk in batch]
        try:
            vectors = embeddings.embed_documents(texts)
        except Exception as exc:
            raise RuntimeError(
                "Embedding failed. Is Ollama running and is "
                f"'{settings.ollama_embed_model}' pulled?\n"
                "Try: ollama serve\n"
                f"Then: ollama pull {settings.ollama_embed_model}\n"
                f"Original error: {exc}"
            ) from exc
        collection.upsert(
            ids=[chunk.chunk_id for chunk in batch],
            embeddings=vectors,
            documents=[chunk.text for chunk in batch],
            metadatas=[chunk.to_chroma_metadata() for chunk in batch],
        )
        done = min(start + batch_size, len(chunks))
        print(f"Indexed {done}/{len(chunks)} chunks")

    elapsed = time.perf_counter() - started
    count = collection.count()
    summary = {
        "built_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "collection": settings.chroma_collection,
        "documents": 9,
        "pages": 54,
        "chunks": len(chunks),
        "indexed_count": count,
        "embedding_model": settings.ollama_embed_model,
        "embedding_seconds": round(elapsed, 2),
        "parser": (
            [
                {
                    "doc_id": item.doc_id,
                    "pages": item.pages,
                    "chunks": item.chunks,
                    "sections": item.sections,
                    "missing_hints": item.missing_hints,
                }
                for item in stats
            ]
            if stats
            else []
        ),
    }
    stats_path = settings.processed_dir / "ingest_stats.json"
    stats_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"\nChroma collection: {settings.chroma_collection}")
    print(f"Indexed chunks: {count}")
    print(f"Index stats: {stats_path}")
    return summary


def show_stats() -> None:
    settings = get_settings()
    try:
        collection = get_collection(settings)
    except Exception as exc:
        print(str(exc))
        return
    print(f"Collection: {settings.chroma_collection}")
    print(f"Chunks: {collection.count()}")
    sample = collection.peek(limit=3)
    for chunk_id, document, metadata in zip(
        sample.get("ids", []),
        sample.get("documents", []),
        sample.get("metadatas", []),
        strict=False,
    ):
        print(
            f"- {chunk_id} | {metadata.get('filename')} p.{metadata.get('page')} | "
            f"{metadata.get('section_path')}\n  {str(document)[:180]}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", action="store_true", help="Delete and rebuild the collection")
    parser.add_argument("--skip-parse", action="store_true", help="Reuse data/processed/chunks.jsonl")
    parser.add_argument("--stats", action="store_true", help="Show collection statistics")
    args = parser.parse_args()

    if args.stats:
        show_stats()
        return 0

    try:
        build_index(reset=args.reset, skip_parse=args.skip_parse)
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
