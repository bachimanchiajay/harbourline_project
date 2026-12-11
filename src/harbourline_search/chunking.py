"""Deterministic, section-aware chunking of prepared text.

Chunks are exact slices of the prepared text. Together they cover every line;
only the newline separators between chunks are not part of any chunk. A chunk
never spans a heading and never exceeds MAX_CHUNK_CHARS, so the whole chunk fits
in a 500-character snippet.
"""

from dataclasses import dataclass

from .text import PreparedText

MAX_CHUNK_CHARS = 500


@dataclass(frozen=True)
class Chunk:
    """A slice `text[start:end]` of a document's prepared text."""

    ordinal: int
    start: int
    end: int
    text: str
    section: str

    @property
    def chunk_id(self) -> str:
        return f"c{self.ordinal}"

    @property
    def embedding_text(self) -> str:
        """Text sent for embedding: continuation chunks are prefixed with their section."""
        if self.section and not self.text.startswith(self.section):
            return f"{self.section}\n{self.text}"
        return self.text


def _pieces(line: str, start: int, limit: int) -> list[tuple[int, int]]:
    """Split one line into (start, end) spans of at most `limit` chars, at spaces if possible."""
    spans: list[tuple[int, int]] = []
    position = 0
    while len(line) - position > limit:
        cut = line.rfind(" ", position + 1, position + limit + 1)
        if cut <= position:
            cut = position + limit
        spans.append((start + position, start + cut))
        position = cut + 1 if line[cut : cut + 1] == " " else cut
    spans.append((start + position, start + len(line)))
    return spans


def chunk_text(prepared: PreparedText, limit: int = MAX_CHUNK_CHARS) -> list[Chunk]:
    """Split prepared text into deterministic chunks bounded by headings and `limit`."""
    text = prepared.text
    heading_offsets = {offset for offset, _ in prepared.headings}
    spans: list[tuple[int, int]] = []
    current: tuple[int, int] | None = None
    offset = 0
    for line in text.split("\n"):
        line_start, line_end = offset, offset + len(line)
        offset = line_end + 1
        for piece_start, piece_end in _pieces(line, line_start, limit):
            starts_section = piece_start in heading_offsets
            if current is not None and (starts_section or piece_end - current[0] > limit):
                spans.append(current)
                current = None
            current = (piece_start, piece_end) if current is None else (current[0], piece_end)
    if current is not None:
        spans.append(current)
    return [
        Chunk(
            ordinal=ordinal,
            start=start,
            end=end,
            text=text[start:end],
            section=prepared.section_at(start),
        )
        for ordinal, (start, end) in enumerate(spans, start=1)
        if text[start:end].strip()
    ]
