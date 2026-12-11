from pathlib import Path

from harbourline_search.chunking import MAX_CHUNK_CHARS, chunk_text
from harbourline_search.manifest import load_manifest
from harbourline_search.text import prepare_text

ROOT = Path(__file__).resolve().parents[2]


def _prepared_corpus():
    for item in load_manifest(ROOT / "data/round1"):
        try:
            yield item.row.doc_id, prepare_text(item.content or b"")
        except ValueError:
            continue


def test_chunks_cover_every_line_and_respect_the_limit() -> None:
    for doc_id, prepared in _prepared_corpus():
        chunks = chunk_text(prepared)
        assert chunks, doc_id
        # Chunks are exact slices; joined with the line separators they rebuild the text.
        assert "\n".join(chunk.text for chunk in chunks) == prepared.text, doc_id
        for chunk in chunks:
            assert prepared.text[chunk.start : chunk.end] == chunk.text
            assert 0 < len(chunk.text) <= MAX_CHUNK_CHARS


def test_chunking_is_deterministic_with_sequential_ids() -> None:
    for _, prepared in _prepared_corpus():
        first, second = chunk_text(prepared), chunk_text(prepared)
        assert first == second
        assert [chunk.chunk_id for chunk in first] == [f"c{n}" for n in range(1, len(first) + 1)]


def test_chunks_never_span_headings_and_carry_section_labels() -> None:
    prepared = prepare_text(b"Intro line\n# Alpha\nA text.\n# Beta\nB text.")
    chunks = chunk_text(prepared)
    assert [(chunk.text, chunk.section) for chunk in chunks] == [
        ("Intro line", ""),
        ("Alpha\nA text.", "Alpha"),
        ("Beta\nB text.", "Beta"),
    ]


def test_long_lines_split_at_spaces_and_continuations_embed_with_section() -> None:
    words = " ".join(f"word{n}" for n in range(300))
    prepared = prepare_text(f"# Long\n{words}".encode())
    chunks = chunk_text(prepared)
    assert len(chunks) > 2
    assert all(len(chunk.text) <= MAX_CHUNK_CHARS for chunk in chunks)
    assert all(not chunk.text.startswith(" ") for chunk in chunks)
    # Consecutive chunks are separated by exactly one space or newline: nothing is lost.
    assert chunks[0].start == 0 and chunks[-1].end == len(prepared.text)
    for left, right in zip(chunks, chunks[1:], strict=False):
        assert prepared.text[left.end : right.start] in {" ", "\n"}
    assert chunks[1].embedding_text.startswith("Long\n")
    assert chunks[0].embedding_text == chunks[0].text


def test_unbroken_text_is_hard_split() -> None:
    prepared = prepare_text(b"x" * 1200)
    assert [len(chunk.text) for chunk in chunk_text(prepared)] == [500, 500, 200]


def test_buried_reconciliation_rule_gets_its_own_chunk() -> None:
    prepared = dict(_prepared_corpus())["long-reconciliation"]
    matches = [chunk for chunk in chunk_text(prepared) if "suspense account" in chunk.text]
    assert len(matches) == 1
    assert matches[0].section == "Unmatched ledger entries"
