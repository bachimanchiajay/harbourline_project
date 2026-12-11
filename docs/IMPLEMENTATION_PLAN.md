# Implementation plan

Each step ends with tests + `check` and its own commit.

1. **Identities and auth** — `identities.py`; auth dependency on `/search` and
   `/answer`; 401 before any retrieval. Tests: missing/unknown/malformed header,
   case-insensitive scheme, no model call on 401.
2. **Model client** — embeddings + chat with strict validation, bounded retries,
   Retry-After handling, no retry on 400/401. Tests against the simulator fixture
   with fault flags (rate_limit, slow, bad_response, outage, wrong key).
3. **Chunking + store** — deterministic chunks covering prepared text; atomic
   index publish and validated load. Tests: coverage, determinism, atomic replace,
   corrupt file.
4. **Ingest command** — pipeline, skip reasons, exit codes 0/1/2, previous index
   preserved on failure. Tests: real round1 ingest via simulator; wrong key → 2
   with no calls after 401 and store untouched; outage → 1 and store untouched.
5. **Search** — access filter before top-k, doc_type narrowing, ranking, ties,
   snippets, 503 on query embedding failure. Tests: denied docs never returned,
   duplicate content keeps separate permissions, determinism.
6. **Answer** — context budget, mapping, output validation, reasons. Tests:
   restricted text never reaches the model (simulator watch), each bad-output
   variant rejected, outage → model_unavailable, no-evidence path.
7. **Evaluation** — run supplied `evaluate` for all six scenarios; save outputs.
8. **Quality** — Ruff/basedpyright via `check`; security review of logs/errors.
9. **Docs + decisions note** — test report, evaluation report, API doc, run
   guide, decision note, `submission/decisions.md`.

Risks: simulator transient faults depend on array identity (keep batches
deterministic); the 10 s per-request ceiling bounds query + chat retries; the
6,000-char context limit makes `long-reconciliation` dependent on chunking.
