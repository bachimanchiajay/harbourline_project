# Decisions

<!-- DRAFT prepared with Claude Code. Vardhan: edit into your own words, fill the
session file/turn once the export exists, and correct the time figures. -->

- **The decision I'd most like to be asked about:** filtering access *before*
  ranking and publishing the index all-or-nothing. `SearchIndex.visible` reduces
  the index to chunks whose groups include `public` or intersect the caller's
  groups. Only then is the query embedded and scored, so top-k, scores and the
  answer model's context never see a forbidden chunk. Duplicate text
  (`duplicate-public` / `duplicate-risk`) stays two documents with their own
  groups. Ingest builds the whole index in memory and publishes it with one
  fsynced `os.replace`. Any embedding failure (outage → exit 1, 401 → exit 2 after
  a single call) leaves the previous index byte-identical. The cost is that one
  failed batch discards documents that did embed. When allowed documents disagree
  (room displays 10 vs 30 minutes), `/answer` cites both rather than picking one,
  because every revision is 1 and nothing says which source is authoritative.

- **One AI output I didn't trust, how I checked it, and where:** the answer
  pipeline passed all 187 tests and the evaluator's cited-answer control. A live
  `curl` of `/answer` for "When do refund requests expire?" still returned three
  citations, one of which was the heading "Refund window": a valid exact quote,
  but useless as an answer. Tests only checked that quotes were exact and mapped
  to results, not that they were sentences. The fix sends chunk text without its
  heading line (still a substring of the chunk). It adds a unit test and reruns
  all evaluator scenarios (commit `84e7e29`). Separately, I didn't trust that the
  access tests would catch a leak, so I disabled the filter: 9 functional tests
  failed. Session file / turn: `submission/ai-session-history/session-01.txt`,
  turn: _fill in after export_.

- **Gaps and time spent:** no Docker or deployment, because the contract excludes
  it. Embeddings are lexical, so paraphrase retrieval is luck. The extractive
  model can add an irrelevant third quote. There is no request-size limit or rate
  limit. Tests need `PYTHONPATH=src:.` on this Mac because iCloud keeps hiding the
  editable `.pth`. Setup took about 5 minutes (installing uv and diagnosing the
  hidden `.pth`). Active task time was about 30 minutes of AI-driven work from
  18:21 to 18:51 IST, plus my review and handover time: _fill in_.
