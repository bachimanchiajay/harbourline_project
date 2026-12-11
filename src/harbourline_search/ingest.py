"""Ingestion pipeline: validate, prepare, chunk, embed, then publish all-or-nothing.

Publish policy: the new index is built completely in memory and replaces the
previous one atomically only when every valid document is fully embedded. Any
model or storage failure leaves the previous complete index untouched.
"""

import json
import logging
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from .chunking import Chunk, chunk_text
from .identities import PROJECT_ROOT, load_identities, valid_document_groups
from .manifest import ManifestRow, load_manifest
from .model_client import (
    INGEST_POLICY,
    ModelAuthError,
    ModelClient,
    ModelError,
    RetryPolicy,
)
from .settings import Settings
from .store import StoredChunk, StoredDocument, StoredIndex, StoreError, publish
from .text import prepare_text

EMBED_BATCH_SIZE = 16
INGEST_BUDGET_SECONDS = 150.0

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_CONFIG = 2

logger = logging.getLogger(__name__)


@dataclass
class PendingDocument:
    row: ManifestRow
    groups: list[str]
    chunks: list[Chunk]
    vectors: list[list[float]] = field(default_factory=list)


@dataclass
class Collected:
    documents: list[PendingDocument]
    skipped: list[tuple[str, str]]


def round_directory(round_name: str) -> Path:
    return PROJECT_ROOT / "data" / round_name


def collect(round_dir: Path, known_groups: frozenset[str]) -> Collected:
    """Read the manifest and prepare valid documents; invalid ones are skipped with a reason."""
    documents: list[PendingDocument] = []
    skipped: list[tuple[str, str]] = []
    for record in load_manifest(round_dir):
        row = record.row
        if row.tombstone:
            skipped.append((row.doc_id, "tombstone"))
            continue
        groups = valid_document_groups(row.groups, known_groups)
        if groups is None:
            skipped.append((row.doc_id, "invalid_groups"))
            continue
        try:
            prepared = prepare_text(record.content or b"")
        except ValueError as error:
            reason = str(error)
            skipped.append((row.doc_id, reason if reason else "unusable_text"))
            continue
        documents.append(PendingDocument(row=row, groups=groups, chunks=chunk_text(prepared)))
    return Collected(documents=documents, skipped=skipped)


def embed_documents(
    documents: list[PendingDocument],
    client: ModelClient,
    budget_seconds: float = INGEST_BUDGET_SECONDS,
    policy: RetryPolicy = INGEST_POLICY,
) -> None:
    """Embed every chunk in deterministic batches; raises ModelError on failure."""
    items = [(document, chunk) for document in documents for chunk in document.chunks]
    deadline = time.monotonic() + budget_seconds
    for start in range(0, len(items), EMBED_BATCH_SIZE):
        batch = items[start : start + EMBED_BATCH_SIZE]
        remaining = deadline - time.monotonic()
        batch_policy = RetryPolicy(
            attempts=policy.attempts,
            budget_seconds=min(policy.budget_seconds, max(remaining, 0.0)),
            attempt_timeout=policy.attempt_timeout,
        )
        vectors = client.embed([chunk.embedding_text for _, chunk in batch], batch_policy)
        for (document, _), vector in zip(batch, vectors, strict=True):
            document.vectors.append(vector)


def build_index(round_name: str, documents: list[PendingDocument]) -> StoredIndex:
    return StoredIndex(
        format=1,
        round=round_name,
        documents=[
            StoredDocument(
                doc_id=document.row.doc_id,
                revision=document.row.revision,
                title=document.row.title,
                doc_type=document.row.doc_type,
                groups=document.groups,
                chunks=[
                    StoredChunk(
                        chunk_id=chunk.chunk_id,
                        ordinal=chunk.ordinal,
                        section=chunk.section,
                        text=chunk.text,
                        vector=vector,
                    )
                    for chunk, vector in zip(document.chunks, document.vectors, strict=True)
                ],
            )
            for document in documents
        ],
    )


def _report(status: str, **fields: object) -> None:
    print(json.dumps({"status": status, **fields}, ensure_ascii=True), file=sys.stdout)


def run_ingest(settings: Settings, round_name: str, client: ModelClient | None = None) -> int:
    """Ingest a round into DATA_DIR and return the process exit code."""
    started = time.monotonic()
    try:
        identities = load_identities()
        collected = collect(round_directory(round_name), identities.groups)
    except OSError, ValueError, ValidationError:
        logger.error("ingest_input_failed", extra={"reason": "manifest_or_identities_unusable"})
        _report("failed", reason="manifest_or_identities_unusable")
        return EXIT_FAILURE
    for doc_id, reason in collected.skipped:
        logger.warning("document_skipped", extra={"doc_id": doc_id, "reason": reason})
    own_client = client is None
    model = client or ModelClient(settings)
    try:
        embed_documents(collected.documents, model)
    except ModelAuthError as error:
        logger.error("ingest_embedding_failed", extra={"reason": error.reason})
        _report("failed", reason=error.reason)
        return EXIT_CONFIG
    except ModelError as error:
        logger.error("ingest_embedding_failed", extra={"reason": error.reason})
        _report("failed", reason=error.reason)
        return EXIT_FAILURE
    finally:
        if own_client:
            model.close()
    index = build_index(round_name, collected.documents)
    try:
        publish(settings.data_dir, index)
    except StoreError as error:
        logger.error("ingest_publish_failed", extra={"reason": error.reason})
        _report("failed", reason=error.reason)
        return EXIT_FAILURE
    chunk_count = sum(len(document.chunks) for document in collected.documents)
    duration_ms = round((time.monotonic() - started) * 1000)
    logger.info(
        "ingest_complete",
        extra={"count": len(collected.documents), "duration_ms": duration_ms},
    )
    _report(
        "ok",
        documents=len(collected.documents),
        chunks=chunk_count,
        skipped=[{"doc_id": doc_id, "reason": reason} for doc_id, reason in collected.skipped],
        duration_ms=duration_ms,
    )
    return EXIT_OK
