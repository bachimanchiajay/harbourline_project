# Code quality and security review

Performed 2026-12-11 on the implementation commits.

## Tools run

| Tool | Command | Result |
| --- | --- | --- |
| Ruff format + lint (PEP 8 subset, pyflakes, isort, pyupgrade, bugbear) | `uv run check` | 0 issues |
| basedpyright (standard mode, `src` + `tests`) | `uv run check` | 0 errors, 0 warnings |
| pip-audit 2.10.1 (throwaway venv) | `pip-audit -r <uv export --frozen> --no-deps` | 2 advisories, see below |

## Findings and status

| Area | Check | Status |
| --- | --- | --- |
| Access control | Filter before ranking, top-k and model context; duplicate content keeps its own groups; doc_type only narrows | Tested (functional + mutation check) |
| Authentication | One known bearer token before retrieval/model calls; 401 has no model calls | Tested |
| Input validation | Strict Pydantic models (no coercion, no extra fields), 415 on non-JSON | Tested |
| Model output | Whole reply rejected on any defect; citations from our mapping only; raw model text never returned | Tested |
| Error responses | Fixed envelopes, no request echo; unexpected exceptions → 500 with no detail | Tested |
| Logging | Only event names, IDs, counts, durations and fixed reasons; the 500 path logs the exception class name, not message/traceback | Tested (canaries) + reviewed every log call |
| Secrets | API key is `SecretStr`, sent only in the Authorization header; fixture tokens are public by design; no `.env` read | Reviewed |
| Injection | No shell/SQL/eval; document instructions and URLs never executed or fetched; model output parsed as data | Reviewed |
| Network | Service binds 127.0.0.1; model client `trust_env=False`, no redirects, per-attempt timeouts | Reviewed |
| Storage | Atomic replace with fsync; index validated on load; corrupt index served as empty and logged | Tested |
| Debug config | Swagger/OpenAPI off, Uvicorn access logs off, no reload/debug flags | Reviewed |

## Dependency advisories (pip-audit)

| Package | Version | Advisory | Exposure here |
| --- | --- | --- | --- |
| certifi | 2026.7.22 | PYSEC-2026-4320 (distrusted eMudhra intermediates in CA bundle; fixed 2026.10.18) | Transitive. The service only talks HTTP over loopback; no TLS verification occurs. |
| opentelemetry-api | 1.45.1 | CVE-2026-126360 (ReDoS in `traceparent` parsing; fixed 1.45.2) | Transitive via qdrant-client, which this solution does not import. |

The contract forbids changing the lockfile, so both stay; they should be bumped
in any real deployment.

## Remaining risks and limitations

1. **Request body size is not capped.** Uvicorn accepts arbitrarily large bodies;
   validation rejects them only after they are read. Acceptable on loopback; a
   real deployment needs a proxy or middleware limit.
2. **Token comparison is a dict lookup**, not constant-time. Fixture tokens make
   this moot; real authentication is out of scope per the contract.
3. **No rate limiting** on the service.
4. **Prompt injection**: the extractive simulator cannot follow instructions, so
   tests prove only that document text cannot alter permissions, citations or
   actions. Quotes from public injected text are returned verbatim as quotes.
5. **Index is read once at startup**; re-ingesting while the service runs is not
   picked up (the README requires stopping the service).
6. **Single-file JSON index** loads fully into memory; fine for 44 chunks, not for
   large corpora.
