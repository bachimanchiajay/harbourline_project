import json

import pytest

from harbourline_search.answer import (
    CONTEXT_CHARS,
    SYSTEM_PROMPT,
    Source,
    _user_content,
    parse_quotes,
    select_sources,
)
from harbourline_search.model_client import InvalidModelOutput
from harbourline_search.search import Hit, IndexedChunk


def hit(doc_id: str, text: str, score: float = 0.5, ordinal: int = 1) -> Hit:
    chunk = IndexedChunk(
        doc_id=doc_id,
        revision=1,
        title=doc_id,
        doc_type="faq",
        groups=frozenset({"public"}),
        chunk_id=f"c{ordinal}",
        ordinal=ordinal,
        section="",
        text=text,
        vector=(1.0,),
    )
    return Hit(chunk=chunk, score=score)


def context_length(question: str, sources: list[Source]) -> int:
    pairs = [(source.source_id, source.text) for source in sources]
    return len(SYSTEM_PROMPT) + len(_user_content(question, pairs))


def test_context_fits_budget_with_many_long_unicode_passages() -> None:
    question = "q" * 500
    text = ('Ünïcødé "quoted" line.\n' * 30)[:500]
    hits = [hit(f"d{n}", text, ordinal=n) for n in range(20)]
    sources = select_sources(question, hits)
    assert sources
    assert context_length(question, sources) <= CONTEXT_CHARS
    assert [source.source_id for source in sources] == [f"s{n}" for n in range(1, len(sources) + 1)]
    # Every text sent is a slice of its chunk, so quotes still map to real chunk text.
    assert all(source.text in source.hit.chunk.text for source in sources)


def test_heading_lines_are_not_offered_as_evidence() -> None:
    heading = IndexedChunk(
        doc_id="refunds",
        revision=1,
        title="Refunds",
        doc_type="policy",
        groups=frozenset({"public"}),
        chunk_id="c1",
        ordinal=1,
        section="Refund window",
        text="Refund window\nRefund requests expire after 30 calendar days.",
        vector=(1.0,),
    )
    only_heading = IndexedChunk(**{**heading.__dict__, "chunk_id": "c2", "text": "Refund window"})
    sources = select_sources("refund window", [Hit(heading, 0.5), Hit(only_heading, 0.4)])
    assert [source.text for source in sources] == ["Refund requests expire after 30 calendar days."]


def test_non_positive_scores_are_not_sent_as_evidence() -> None:
    assert select_sources("q", [hit("a", "text", score=0.0), hit("b", "text", score=-0.1)]) == []


SOURCES = [
    Source(
        "s1",
        hit("refunds", "Refund requests expire after 30 calendar days."),
        "Refund requests expire after 30 calendar days.",
    ),
    Source(
        "s2",
        hit("settlement", "Settlement completes in two days."),
        "Settlement completes in two days.",
    ),
]


def reply(*quotes: dict) -> str:
    return json.dumps({"quotes": list(quotes)})


def test_valid_quotes_map_to_our_sources() -> None:
    accepted = parse_quotes(
        reply({"source_id": "s1", "quote": "Refund requests expire after 30 calendar days."}),
        SOURCES,
    )
    assert [(source.hit.chunk.doc_id, quote) for source, quote in accepted] == [
        ("refunds", "Refund requests expire after 30 calendar days.")
    ]


def test_empty_quotes_are_valid_abstention() -> None:
    assert parse_quotes(reply(), SOURCES) == []


@pytest.mark.parametrize(
    "content",
    [
        "{MODEL_OUTPUT_CANARY malformed JSON",
        reply({"source_id": "unknown-source", "quote": "MODEL_OUTPUT_CANARY"}),
        reply({"source_id": "s1", "quote": "MODEL_OUTPUT_CANARY: invented quote."}),
        # A real sentence attributed to the wrong source is rejected.
        reply({"source_id": "s2", "quote": "Refund requests expire after 30 calendar days."}),
        reply({"source_id": "s1", "quote": ""}),
        reply({"source_id": "s1", "quote": "   "}),
        reply({"source_id": "s1", "quote": "R" * 501}),
        reply(*[{"source_id": "s1", "quote": "Refund"}] * 4),
        reply({"source_id": "s1", "quote": "Refund", "extra": 1}),
        reply({"source_id": 1, "quote": "Refund"}),
        json.dumps({"quotes": [], "answer": "free text"}),
        json.dumps({"quotes": "Refund"}),
        json.dumps(["Refund"]),
        '{"quotes": [NaN]}',
    ],
)
def test_invalid_model_output_rejects_the_whole_reply(content: str) -> None:
    with pytest.raises(InvalidModelOutput):
        parse_quotes(content, SOURCES)


def test_one_bad_quote_rejects_otherwise_valid_quotes() -> None:
    content = reply(
        {"source_id": "s1", "quote": "Refund requests expire after 30 calendar days."},
        {"source_id": "s2", "quote": "invented"},
    )
    with pytest.raises(InvalidModelOutput):
        parse_quotes(content, SOURCES)
