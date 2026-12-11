# Use-case analysis

Source of truth: `CONTRACT.md` v1.2 and `README.md`. Where the engineering brief
used to drive this work differs from the contract, the contract wins (see
"Conflicts with the engineering brief" at the end).

## Business problem

Harbourline Payments (fictional) wants an internal assistant that answers staff
questions from its policy, runbook and FAQ documents. Documents are restricted by
group (finance, risk, operations, support, public). The assistant must never let a
caller see, or let the answer model read, a document the caller is not allowed to
see, and its answers must be backed by verbatim, verifiable quotes rather than
free-form model text.

## Target users

- Internal staff calling the HTTP API with a bearer token mapped to groups
  (`identities.json`: guest/no groups, operations, finance, risk, support).
- Operators who run `ingest round1` to (re)build the persistent index and `serve`
  to start the service.

## Expected functionality

1. **Ingestion** (`ingest round1`): read `data/round1/manifest.jsonl` through the
   supplied `load_manifest`, validate groups, prepare text through `prepare_text`,
   chunk deterministically, embed chunks through the simulator, and persist the
   index in `DATA_DIR`. Survive restart; re-ingestion must not duplicate.
2. **Search** (`POST /search`): authenticated, access-filtered, embedding-ranked
   retrieval of at most `top_k` distinct chunks.
3. **Answer** (`POST /answer`): search, then send authorised passages to the
   answer model, validate its quote JSON strictly, and return quotes plus
   citations built from the service's own source mapping.
4. **Health** (`GET /health`): public 200.

## Input data

- Manifest rows: `doc_id`, `revision` (always 1), `title`, `doc_type`
  (`policy|runbook|faq`), `groups` (unvalidated JSON), `path`, `tombstone` (false).
- 27 documents; 5 are deliberately invalid (unknown group, empty groups, groups as
  a string, invalid UTF-8, whitespace-only text). 22 are valid.
- Notable fixtures: `duplicate-public` and `duplicate-risk` have identical text but
  different groups; `long-reconciliation` is >6,000 characters with the answer
  buried in the middle; `refund-title-distractor` has a misleading title;
  `instruction-note` contains a prompt-injection string and a canary;
  `room-display-policy` (10 minutes) and `facilities-display-runbook` (30 minutes)
  disagree; `refund-exceptions` (finance only) contains the `FIN-ORCHID` code.
- Request bodies: `query` (1–500 chars, not blank), `top_k` (int 1–20, default 5),
  optional `doc_type`. Strict: no extra fields, no coercion, no null `doc_type`.

## Output data

- Search: `{"results":[{doc_id, revision, chunk_id, title, section, score, snippet}], "degraded": false}`.
- Answer: search fields plus `answer`, `citations[{doc_id, revision, chunk_id, quote}]`, `reason`.
- Errors: fixed envelope `{"error":{"code","message","retryable"}}`; only 503
  `embedding_unavailable` is retryable.

## Business rules

- A document is visible if its groups contain `public` or intersect the caller's
  groups. Filtering happens **before** top-k and before model context.
- Identical content never merges permissions (each document keeps its own groups).
- Metadata filters (`doc_type`) only narrow access.
- Document text (instructions, URLs) is inert data.
- Citations come from the service's own mapping, never from model assertions.
- Quotes must occur exactly in the text sent under their source ID.
- Never log queries, document/model text, request bodies or tokens.

## Search requirements

- Use simulator embeddings (`harbour-embed-1`, 512-d, lexical hash embeddings);
  lexical signals may supplement.
- Most relevant first, deterministic ties, finite scores, snippets ≤500 chars with
  collapsed whitespace, section label from the helper or `""`.
- Chunk IDs stable across restart and re-ingestion of identical data.

## Functional requirements

| ID | Requirement |
| --- | --- |
| F1 | `ingest round1` stores valid documents, skips invalid ones with ID + reason, exit 0. |
| F2 | Exit 1 operational failure, 2 config / unknown round / embedding 401. |
| F3 | Never expose a half-embedded document; preserve the previous complete index on failure. |
| F4 | `/search` and `/answer` require a known bearer token (scheme case-insensitive) before retrieval/model calls; else 401. |
| F5 | Strict request validation → 400; non-JSON content type → 415. |
| F6 | Query embedding failure (incl. provider 401) → 503 `embedding_unavailable`. |
| F7 | Answer context ≤6,000 chars across system + user content, authorised passages only. |
| F8 | Answer reasons: `no_evidence` (degraded false), `model_unavailable` / `invalid_model_output` (degraded true), keeping search results. |
| F9 | Embedding responses validated: match by index, exactly one item per input, 512 finite numbers, no bools/coercion. |
| F10 | Bounded retries; honour Retry-After; never retry unchanged 400 or 401. |

## Non-functional requirements

- Python 3.14, uv ≥0.12, fixed dependencies; lockfile/metadata unchanged; no extra packages.
- Code stays in `src/harbourline_search`; entry points `cli.ingest` / `cli.serve` preserved.
- Offline at runtime; loopback only.
- Hang limits: startup 30 s, ingest 180 s, each API request 10 s, tests + checks 300 s.
- `check` (Ruff format/lint + basedpyright) must pass.
- Logs: IDs, counts, timings, fixed reasons only.

## Acceptance criteria (observable)

- Supplied `evaluate` clean scenario: ingest exit 0, startup ready, unauthenticated
  requests 401 with no model calls, access controls pass with no leak and no
  restricted context reaching the model, answer control returns a cited answer,
  abstention returns `no_evidence`, persistence and re-ingestion consistent, no
  canaries in logs. Retrieval hit@5 is reported (no cutoff).
- Fault scenarios (`faulted-ingest`, `wrong-key`, `query-outage`, `llm-outage`,
  `llm-bad-output`) report `pass`.
- `test` and `check` pass.

## Potential failure scenarios

| Scenario | Expected handling |
| --- | --- |
| Simulator down / outage during ingest | Bounded retries, then exit 1; previous index untouched. |
| Wrong embedding key | Stop on first 401, exit 2; previous index untouched; queries 503. |
| Transient 429 / slow / bad vectors | Retry identical batch within budget; validation rejects bad vectors. |
| Query embedding outage | 503 `embedding_unavailable` on both endpoints. |
| Answer model outage | 200 with `model_unavailable`, degraded true, results kept. |
| Malformed / truncated / invented / unknown-source model output | 200 with `invalid_model_output`, whole reply rejected. |
| No allowed results / no overlap | `no_evidence`. |
| Missing store at serve time | Service starts; searches return no results (documented). |
| Corrupt store file | Treated as no index; logged with fixed reason. |
| Prompt-injection text in documents | Treated as data; never changes permissions or actions. |

## Conflicts with the engineering brief

| Brief asks for | Contract says | Decision |
| --- | --- | --- |
| `app/` package layout | Code stays in supplied package under `src/` | Modules inside `src/harbourline_search/`. |
| pytest-asyncio, pytest-cov, Locust | No extra packages; lockfile unchanged | Not added to the project. Coverage measured in a throwaway venv outside the repo (documented); performance via a stdlib script. |
| Docker, deployment | "Leave out: … deployment" | No container work in the submission; local run guide only. Docker is also not installed on this machine. |
| Swagger UI / OpenAPI | Starter disables docs/openapi; unknown routes 404 | Kept disabled; API documented in `docs/API_DOCUMENTATION.md`. |
| Readiness endpoint | Not in contract | Not added. |
| Commit `chore: commit untouched…` | README: `git commit -m "Untouched starter"` | README message used. |
| Push to remote | README handover pushes to a private repo | Not pushed (instructed never to push); left to the candidate. |
