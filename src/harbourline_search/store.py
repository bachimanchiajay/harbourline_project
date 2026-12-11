"""Persistent index: one JSON file in DATA_DIR, published by atomic replace."""

import json
import math
import os
from pathlib import Path
from typing import Annotated

from pydantic import Field, ValidationError, field_validator

from .models import DocType, StrictModel

INDEX_FILE = "index.json"
FORMAT_VERSION = 1


class StoredChunk(StrictModel):
    chunk_id: str
    ordinal: int
    section: str
    text: str
    vector: Annotated[list[float], Field(min_length=512, max_length=512)]

    @field_validator("vector")
    @classmethod
    def normalise(cls, value: list[float]) -> list[float]:
        norm = math.sqrt(sum(item * item for item in value))
        if not math.isfinite(norm) or norm == 0:
            raise ValueError("vector must have a finite non-zero norm")
        return [item / norm for item in value]


class StoredDocument(StrictModel):
    doc_id: str
    revision: int
    title: str
    doc_type: DocType
    groups: Annotated[list[str], Field(min_length=1)]
    chunks: list[StoredChunk]


class StoredIndex(StrictModel):
    format: int
    round: str
    documents: list[StoredDocument]


class StoreError(Exception):
    """The index could not be read or written; `reason` is log-safe."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def index_path(data_dir: Path) -> Path:
    return data_dir / INDEX_FILE


def publish(data_dir: Path, index: StoredIndex) -> None:
    """Write the complete index to a temporary file, fsync it, then atomically replace."""
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        target = index_path(data_dir)
        temporary = data_dir / f".{INDEX_FILE}.{os.getpid()}.tmp"
        payload = json.dumps(index.model_dump(), ensure_ascii=False, separators=(",", ":"))
        with temporary.open("w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
        if os.name != "nt":
            directory = os.open(data_dir, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    except OSError:
        raise StoreError("store_write_failed") from None


def load(data_dir: Path) -> StoredIndex | None:
    """Return the published index, or None if nothing has been published yet."""
    path = index_path(data_dir)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError, UnicodeError:
        raise StoreError("store_read_failed") from None
    try:
        index = StoredIndex.model_validate_json(raw)
    except ValidationError:
        raise StoreError("store_invalid") from None
    if index.format != FORMAT_VERSION:
        raise StoreError("store_format_unsupported")
    return index
