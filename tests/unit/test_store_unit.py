from pathlib import Path

import pytest

from harbourline_search.store import (
    StoredChunk,
    StoredDocument,
    StoredIndex,
    StoreError,
    index_path,
    load,
    publish,
)


def sample_index(text: str = "Refund requests expire.") -> StoredIndex:
    chunk = StoredChunk(
        chunk_id="c1", ordinal=1, section="Refunds", text=text, vector=[3.0, 4.0] + [0.0] * 510
    )
    document = StoredDocument(
        doc_id="refunds",
        revision=1,
        title="Refunds",
        doc_type="policy",
        groups=["public"],
        chunks=[chunk],
    )
    return StoredIndex(format=1, round="round1", documents=[document])


def test_publish_then_load_round_trips_and_leaves_no_temporary_files(tmp_path: Path) -> None:
    publish(tmp_path, sample_index())
    loaded = load(tmp_path)
    assert loaded is not None
    assert loaded.documents[0].chunks[0].text == "Refund requests expire."
    assert loaded.documents[0].chunks[0].vector[:2] == pytest.approx([0.6, 0.8])
    assert sorted(path.name for path in tmp_path.iterdir()) == ["index.json"]


def test_republish_replaces_rather_than_appends(tmp_path: Path) -> None:
    publish(tmp_path, sample_index("first"))
    publish(tmp_path, sample_index("second"))
    loaded = load(tmp_path)
    assert loaded is not None
    assert [chunk.text for doc in loaded.documents for chunk in doc.chunks] == ["second"]


def test_missing_store_is_empty_not_an_error(tmp_path: Path) -> None:
    assert load(tmp_path / "absent") is None


@pytest.mark.parametrize(
    "content",
    ["{not json", '{"format":1,"round":"round1"}', '{"format":2,"round":"r","documents":[]}'],
)
def test_corrupt_or_unknown_store_is_refused(tmp_path: Path, content: str) -> None:
    index_path(tmp_path).write_text(content, encoding="utf-8")
    with pytest.raises(StoreError):
        load(tmp_path)


def test_zero_vectors_are_refused() -> None:
    with pytest.raises(ValueError):
        StoredChunk(chunk_id="c1", ordinal=1, section="", text="t", vector=[0.0] * 512)
