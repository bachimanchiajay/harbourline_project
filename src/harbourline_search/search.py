"""Access-filtered, embedding-ranked retrieval over the in-memory index."""

import math
from dataclasses import dataclass

from .identities import is_allowed
from .model_client import QUERY_POLICY, ModelClient, ModelError
from .models import DocType, SearchResult
from .store import StoredIndex

SNIPPET_CHARS = 500


class EmbeddingUnavailable(Exception):
    """The query could not be embedded; maps to 503 embedding_unavailable."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class IndexedChunk:
    doc_id: str
    revision: int
    title: str
    doc_type: DocType
    groups: frozenset[str]
    chunk_id: str
    ordinal: int
    section: str
    text: str
    vector: tuple[float, ...]


@dataclass(frozen=True)
class Hit:
    chunk: IndexedChunk
    score: float

    def to_result(self) -> SearchResult:
        return SearchResult(
            doc_id=self.chunk.doc_id,
            revision=self.chunk.revision,
            chunk_id=self.chunk.chunk_id,
            title=self.chunk.title,
            section=self.chunk.section,
            score=self.score,
            snippet=snippet(self.chunk.text),
        )


def snippet(text: str) -> str:
    """Plain excerpt: whitespace collapsed, at most SNIPPET_CHARS characters."""
    return " ".join(text.split())[:SNIPPET_CHARS]


def _normalise(vector: list[float]) -> tuple[float, ...]:
    norm = math.sqrt(sum(value * value for value in vector))
    if not math.isfinite(norm) or norm == 0:
        return tuple(0.0 for _ in vector)
    return tuple(value / norm for value in vector)


class SearchIndex:
    """Immutable list of chunks loaded once at startup."""

    def __init__(self, chunks: list[IndexedChunk]):
        self.chunks = chunks

    @classmethod
    def from_stored(cls, stored: StoredIndex | None) -> SearchIndex:
        if stored is None:
            return cls([])
        return cls(
            [
                IndexedChunk(
                    doc_id=document.doc_id,
                    revision=document.revision,
                    title=document.title,
                    doc_type=document.doc_type,
                    groups=frozenset(document.groups),
                    chunk_id=chunk.chunk_id,
                    ordinal=chunk.ordinal,
                    section=chunk.section,
                    text=chunk.text,
                    vector=tuple(chunk.vector),
                )
                for document in stored.documents
                for chunk in document.chunks
            ]
        )

    def visible(
        self, caller_groups: frozenset[str], doc_type: DocType | None
    ) -> list[IndexedChunk]:
        """Chunks the caller may see, narrowed by doc_type. Runs before any ranking."""
        return [
            chunk
            for chunk in self.chunks
            if is_allowed(chunk.groups, caller_groups)
            and (doc_type is None or chunk.doc_type == doc_type)
        ]


class Searcher:
    """Embeds the query and ranks only chunks the caller is allowed to see."""

    def __init__(self, index: SearchIndex, client: ModelClient):
        self.index = index
        self.client = client

    def search(
        self, query: str, top_k: int, caller_groups: frozenset[str], doc_type: DocType | None
    ) -> list[Hit]:
        candidates = self.index.visible(caller_groups, doc_type)
        try:
            query_vector = _normalise(self.client.embed([query], QUERY_POLICY)[0])
        except ModelError as error:
            raise EmbeddingUnavailable(error.reason) from None
        scored = [
            Hit(chunk=chunk, score=_score(query_vector, chunk.vector)) for chunk in candidates
        ]
        scored.sort(key=lambda hit: (-hit.score, hit.chunk.doc_id, hit.chunk.ordinal))
        return scored[:top_k]


def _score(query: tuple[float, ...], chunk: tuple[float, ...]) -> float:
    value = round(sum(a * b for a, b in zip(query, chunk, strict=True)), 6)
    return value + 0.0 if math.isfinite(value) else 0.0
