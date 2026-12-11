# Decision note

## 1. Problem

Staff need answers from Harbourline's policies, runbooks and FAQs, but documents
are group-restricted. A leak (a forbidden document in results, citations or the
model's context) fails the exercise outright, and answers must be provably backed
by document text, never free model prose.

## 2. Solution in one paragraph

`ingest round1` validates groups, prepares text with the supplied helper, splits it
into section-bounded chunks of ≤500 characters, embeds them in deterministic
batches through the simulator, and atomically publishes one JSON index. `serve`
loads that index into memory. Each request authenticates first, then reduces the
index to chunks the caller may see, then embeds the query and ranks by cosine.
`/answer` sends only those already-authorised top chunks (heading lines removed,
≤6,000 characters total) to the answer model and accepts its reply only if every
quote is an exact substring of the text sent under a known source ID. Citations
are built from our own source-ID map.

## 3. Architecture

Synchronous FastAPI app plus CLI, all in `src/harbourline_search`: `identities`
(auth and access rule), `chunking`, `model_client` (retries + response
validation), `store` (atomic index), `ingest`, `search`, `answer`, `app`. See
`docs/TECHNICAL_DESIGN.md` for the diagram and request flow.

## 4. Technology choices and why

- **FastAPI + Pydantic (supplied):** strict models give 400s without coercion for free.
- **Sync endpoints + httpx.Client:** every request is two short blocking calls to a
  local model; async would add complexity without throughput the review needs
  (measured 460 req/s on `/search` at concurrency 8).
- **JSON file + linear scan, not Qdrant:** 44 chunks × 512 dims. A scan is
  sub-millisecond, trivially deterministic, and the whole publish story is one
  `os.replace`. Qdrant would add a second store to keep consistent for no gain.

## 5. Search approach

Simulator embeddings only (they are lexical hash vectors already, so adding BM25
would mostly double-count the same signal). Ties break on `doc_id`, then chunk
order. Titles are **not** embedded: the fixture includes a title-only distractor,
and headings already appear in chunk text. Long sections split at line, then word
boundaries, so the buried reconciliation rule gets its own chunk.

## 6. Decisions I'd defend in review

- **Filter before rank.** Access is applied to the candidate list before any
  scoring, so top-k, scores and model context can never see a forbidden chunk.
  There is no post-filter to get wrong.
- **All-or-nothing publish.** A half-embedded document can never be visible, and a
  failed run (outage, 401) leaves the previous complete index byte-identical.
  Trade-off: one bad batch discards the whole run rather than publishing the
  documents that did finish.
- **Reject the whole model reply** on any bad quote, rather than keeping the valid
  ones. A partially wrong reply is evidence the output is unreliable.
- **Disagreeing documents:** cite both, don't adjudicate. All revisions are 1, so
  there is no trustworthy basis for picking a winner. The caller sees both quotes
  with their document IDs.
- **Retries:** ingest 4 attempts per batch within 30 s, and a 150 s overall
  budget. Queries: 2 attempts within 3 s. Answers: 2 attempts within 5 s. That
  keeps the worst `/answer` under the 10 s ceiling. Retry-After is honoured or the
  call stops. 400 and 401 are never retried, and ingest stops at the first 401.

## 7. Alternatives considered

| Alternative | Why not |
| --- | --- |
| Qdrant local mode | Extra moving part; publish atomicity harder; no benefit at this size. |
| Fixed-size overlapping windows | Splits headings from their text; overlap duplicates hits in top-k. |
| Title/section prefix on every chunk | Title prefixes reward the distractor; section is used only for continuation chunks. |
| Publish completed documents on partial failure | Allowed by the contract, but mixes old and new snapshots; harder to reason about. |
| Keep valid quotes from a partly invalid reply | Contract says reject the whole invalid reply. |

## 8. Performance

Measured on one laptop over loopback: `/search` p95 3.8 ms sequential and 20.8 ms
at concurrency 8. `/answer` p95 4.9 ms and 28.1 ms. Ingest takes about 1.4 s.
The time is dominated by the local simulator, not ranking.

## 9. Security

Auth precedes everything, errors never echo input, and logs carry only IDs,
counts, timings and fixed reasons (the evaluator log canaries are clean). Model
output is parsed as data. Details and remaining risks: `docs/SECURITY_REVIEW.md`.

## 10. Known limitations

- Lexical embeddings: paraphrases work only by accidental word overlap (D01).
- The extractive model quotes any sentence sharing one word, so answers can carry
  an irrelevant third quote (D05). Quotes prove provenance, not relevance.
- No request body cap or rate limiting. Index read once at startup.

## 11. Future improvements

Minimum overlap or score threshold for quotes. Expose `doc_type` in results so
callers can weigh policy against runbook. Per-document publish with a manifest
version if the corpus grows. Real authentication. Body-size limit.
