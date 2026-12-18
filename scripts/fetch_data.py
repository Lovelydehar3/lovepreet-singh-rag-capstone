"""Download the selected Cendara University PDFs and build a verifiable manifest.

This is a one-time, pinned data acquisition script. It is not a live scraper:
the source URLs, page counts, and SHA-256 hashes are recorded in
data/source_manifest.json and verified on demand.

Usage (from the project root):
    python scripts/fetch_data.py
    python scripts/fetch_data.py --force
    python scripts/fetch_data.py --verify
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

import pymupdf
import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "corpus.yaml"
RAW_DIR = ROOT / "data" / "raw" / "pdf"
MANIFEST_PATH = ROOT / "data" / "source_manifest.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url: str, destination: Path) -> None:
    request = Request(url, headers={"User-Agent": "campus-policy-rag-capstone/1.0"})
    with urlopen(request, timeout=90) as response:  # noqa: S310 - pinned HTTPS URL
        if response.status != 200:
            raise RuntimeError(f"Download failed with HTTP {response.status}: {url}")
        destination.write_bytes(response.read())


def build_manifest(config: dict, force: bool, verify_only: bool) -> dict:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    base_url = config["raw_base_url"].rstrip("/")
    documents = []

    for doc in config["documents"]:
        local_path = RAW_DIR / doc["filename"]
        source_url = f"{base_url}/{quote(doc['source_filename'])}"

        if verify_only:
            if not local_path.exists():
                raise FileNotFoundError(
                    f"Missing {local_path}. Run: python scripts/fetch_data.py"
                )
        elif force or not local_path.exists():
            print(f"Downloading {doc['filename']} ...")
            download(source_url, local_path)
        else:
            print(f"Using existing {doc['filename']}")

        with pymupdf.open(local_path) as pdf:
            actual_pages = pdf.page_count
        expected_pages = int(doc.get("page_count", 0))
        if expected_pages and actual_pages != expected_pages:
            raise ValueError(
                f"{doc['filename']}: expected {expected_pages} pages, found {actual_pages}. "
                "Refusing to record a manifest with an unverified page count."
            )

        documents.append(
            {
                "doc_id": doc["doc_id"],
                "title": doc["title"],
                "filename": doc["filename"],
                "source_filename": doc["source_filename"],
                "source_url": source_url,
                "source_repo": config["source_repo"],
                "source_folder": config["source_folder"],
                "license": config["source_license"],
                "category": doc["category"],
                "description": doc.get("description", ""),
                "page_count": actual_pages,
                "sha256": sha256_file(local_path),
                "bytes": local_path.stat().st_size,
                "skip_sections": doc.get("skip_sections", []),
                "category_rules": doc.get("category_rules", []),
                "section_hints": doc.get("section_hints", []),
            }
        )
        print(f"  {doc['filename']}: {actual_pages} pages, {documents[-1]['sha256'][:12]}...")

    manifest = {
        "manifest_version": 1,
        "generated_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "dataset": "RAG-Multi-Corpus / Cendara University (synthetic)",
        "dataset_disclosure": (
            "Cendara University is a fictional institution in a public synthetic "
            "dataset. These documents are for an academic RAG demonstration and "
            "do not represent official policy of any real institution."
        ),
        "academic_year": config["academic_year"],
        "source_repo": config["source_repo"],
        "source_license": config["source_license"],
        "source_license_url": config["source_license_url"],
        "document_count": len(documents),
        "total_pages": sum(d["page_count"] for d in documents),
        "documents": documents,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Re-download all PDFs")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Do not download; rebuild the manifest from local files and verify page counts",
    )
    args = parser.parse_args()

    config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    manifest = build_manifest(config, force=args.force, verify_only=args.verify)

    print("\nManifest written to:", MANIFEST_PATH)
    print(
        f"Corpus: {manifest['document_count']} documents, "
        f"{manifest['total_pages']} pages, "
        f"{sum(d['bytes'] for d in manifest['documents']) / 1024:.1f} KiB"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
