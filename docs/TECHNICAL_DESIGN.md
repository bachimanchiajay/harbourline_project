# Technical design

Scope follows `CONTRACT.md`: a small, synchronous FastAPI service plus an ingest
command, inside the supplied `src/harbourline_search` package, using only the
locked dependencies.

## Components

| Module | Responsibility |
| --- | --- |
| `settings.py` (supplied) | Environment-only settings; exit 2 on invalid values. |
| `manifest.py`, `text.py` (supplied) | Manifest loading, decoding, markup flattening, section labels. |
| `models.py` (supplied) | Strict request/response/error models. |
| `identities.py` | Load `identities.json`; known groups; token → groups; bearer header parsing. |
| `chunking.py` | Deterministic section-aware chunking of prepared text. |
| `model_client.py` | HTTP client for the two simulator routes: bounded retries, Retry-After, strict response validation. |
| `store.py` | Index file format, atomic publish, validated load. |
| `ingest.py` | Ingestion pipeline: validate → prepare → chunk → embed → publish. Exit-code mapping. |
| `search.py` | Access filter, doc_type filter, cosine ranking, deterministic ties, snippets. |
| `answer.py` | Context selection under 6,000 chars, source-ID mapping, model-output validation, citations. |
| `app.py` | Routes, auth dependency, error handlers (supplied), wiring. |
| `cli.py` | `ingest` / `serve` entry points (preserved). |

```mermaid
flowchart LR
    subgraph Ingest["ingest round1 (service stopped)"]
        M[load_manifest] --> V[validate groups]
        V --> P[prepare_text]
        P --> C[chunking]
        C --> E[model_client.embed<br/>batched, retried, validated]
        E --> S[(DATA_DIR/index.json<br/>atomic replace)]
    end
    subgraph Serve["serve"]
        R[Client] -->|POST /search, /answer| A[FastAPI app]
        A --> MW[media-type middleware<br/>415]
        MW --> AU[auth dependency<br/>401]
        AU --> RV[strict Pydantic body<br/>400]
        RV --> SE[search: allowed chunks only<br/>→ query embedding → rank → top_k]
        S -.loaded at startup.-> SE
        SE -->|/answer| AN[answer: context ≤6000 chars<br/>→ chat model → validate quotes]
        SE --> OUT[SearchResponse]
        AN --> OUT2[AnswerResponse]
    end
    E <-->|/v1/embeddings| SIM[(Model simulator)]
    SE <-->|/v1/embeddings| SIM
    AN <-->|/v1/chat/completions| SIM
```

## Request flow (actual)

1. Client → Uvicorn (127.0.0.1:`PORT`) → FastAPI.
2. Middleware rejects non-`application/json` POSTs to `/search` and `/answer` (415);
   any uncaught exception becomes a 500 `internal` envelope.
3. Auth dependency parses `Authorization: <bearer, case-insensitive> <token>`, looks
   the token up in `identities.json`; unknown/missing → 401. No retrieval or model
   call happens before this succeeds.
4. Strict body validation (`SearchRequest`) → 400 on any violation.
5. Search: select chunks the caller may see (`public` or group intersection), then
   apply `doc_type`; embed the query (503 `embedding_unavailable` on failure);
   cosine-score; sort by `(-score, doc_id, chunk ordinal)`; take `top_k`.
6. Answer (only `/answer`): if no results → `no_evidence` without a model call.
   Otherwise map results to call-local IDs `s1..sn`, fit passages into the
   6,000-character budget, call the chat model, validate the reply strictly, build
   citations from the local mapping.
7. Serialise through the strict response models.

## Data structures and algorithms

- **Index**: one JSON file `DATA_DIR/index.json` containing a format version, and
  per chunk: `doc_id`, `revision`, `title`, `doc_type`, `groups`, `chunk_id`,
  `ordinal`, `section`, `text`, `vector` (512 floats). Loaded once at startup into
  memory. The corpus is ~22 documents / tens of chunks, so a linear cosine scan
  (O(n·512) per query, well under a millisecond) is simpler and more correct than
  an ANN index. Qdrant is available but adds a moving part without benefit at this
  size.
- **Publish policy**: all-or-nothing. A new index is built completely in memory; it
  is written to a temporary file in `DATA_DIR`, fsynced, and `os.replace`d over
  `index.json`. Any embedding failure aborts before the replace, so the previous
  complete index is preserved and no half-embedded document is ever visible.
- **Chunking**: split prepared text into heading sections (using `section_at`),
  then split long sections on line boundaries into windows of at most ~800
  characters (hard-split very long lines). Each chunk keeps its start offset, so
  coverage of the prepared text is complete and deterministic. Chunk ID is
  `c<ordinal>` within the document, stable for identical data and chunking.
  No title prefix: titles are deliberately misleading in the fixture
  (`refund-title-distractor`), and the heading line is already in the chunk text.
- **Ranking**: cosine similarity between the query vector and chunk vectors (the
  simulator returns L2-normalised vectors, so this is a dot product). Scores are
  rounded to 6 decimals for stable output; ties broken by `doc_id` then ordinal.
- **Duplicates**: `duplicate-public` and `duplicate-risk` are separate documents
  with their own groups; nothing is merged by content.

## Model boundary

- Embeddings: batches of ≤16 chunks (each ≤4,000 chars), deterministic batch
  composition so a retry sends the identical array. Response validated: model,
  dimensions, exactly one item per input, integer (non-bool) unique indexes in
  range, 512 finite floats/ints (non-bool) per vector.
- Retries: retry 429/503/timeouts/transport errors/invalid responses; honour
  Retry-After and stop if it would exceed the remaining budget; never retry 400 or
  401. Ingest per-batch: up to 4 attempts. Query path: up to 2 attempts within a
  ~4 s budget, then 503.
- Chat: one system + one user message; user content is compact JSON
  `{"question", "sources":[{"id","text"}]}` (code-point length measured on the
  exact strings sent). Output must be one choice, `finish_reason == "stop"`,
  assistant content that parses as exactly `{"quotes":[...]}` with ≤3 items, each
  exactly `{source_id, quote}`, non-empty quote ≤500 chars, `source_id` known, and
  quote a substring of the text sent under that ID. Anything else → the whole reply
  is rejected (`invalid_model_output`). 503/timeout/transport → `model_unavailable`.

## Disagreement policy

When allowed documents disagree (e.g. room displays sleep after 10 vs 30
minutes), `/answer` does not adjudicate: it returns every validated quote with its
own citation, so the caller sees both sources and their doc types. Picking a
winner would need authority metadata the manifest does not provide (all revisions
are 1). Search results already expose `doc_id` and the caller can inspect
`doc_type` via the title/doc filter.

## Error handling

Supplied envelope and handlers are reused unchanged in shape: 400, 401, 404, 405,
415, 500, 503. `EmbeddingUnavailable` raised in the search path maps to 503.
Model and storage errors are logged with fixed reasons only.

## Logging

JSON lines via the supplied formatter with extra fields `doc_id`, `count`,
`duration_ms`, `reason`. Never queries, text, bodies, tokens or model output.

## Configuration

Only the supplied environment variables (`PORT`, `DATA_DIR`, `SIM_PORT`,
`EMBED_URL`, `EMBED_API_KEY`). Paths to `identities.json` and `data/` are resolved
relative to the package location (repository root), not the working directory.
