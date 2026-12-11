# Test report

All numbers come from commands run on 2026-12-11 (macOS arm64, Python 3.14.10).
Raw outputs: `reports/test-results.txt`, `reports/coverage-report.txt`,
`reports/performance-results.txt`.

## Strategy

The contract asks for tests of important outcomes and failure boundaries, not a
high test count. Each group below targets a claim that would matter if it were
wrong. Tests use the real simulator (`sim.testing.running_simulator`) wherever a
model is involved; only retry/timing rules use `httpx.MockTransport` with a fake
clock so Retry-After behaviour is checked without real sleeps.

| Category | Location | Count | What it establishes |
| --- | --- | --- | --- |
| Starter (regression) | `tests/test_*.py` | 12 | Supplied fixtures, text helper, simulator wires and health still behave as shipped. |
| Unit | `tests/unit/` | 87 | Bearer parsing, group validation, access rule; chunk coverage/determinism/limits; every embedding-reply defect (missing, duplicate, 511-d, null, bool, string, non-finite, bad index); completion envelope checks; retry rules (Retry-After honoured, 400/401 never retried, budget stops waits, timeouts retried, bad answers not retried); context budget ≤6,000 chars; heading lines not offered as evidence; every bad-quote variant rejects the whole reply; store round-trip, replace-not-append, corrupt store refused. |
| Integration | `tests/integration/` | 10 | Real ingest against the simulator: 22 stored, 5 skipped with exact reasons; re-ingest byte-identical; wrong key → exit 2 after exactly one call and previous index untouched; outage → exit 1, previous index untouched, nothing published on first-run failure; transient faults (rate_limit, slow, bad_response) retried to an index identical to a clean run; CLI config errors exit 2 without echoing values. |
| Functional / API / edge | `tests/functional/` | 79 | Full HTTP path through TestClient: 401 variants with zero model calls, auth before body validation, 16 invalid bodies × 2 endpoints → 400 without echo, 415/404/405, boundaries (500-char query, top_k 1 and 20), charset allowed; result shape, ordering, determinism, distinctness; doc_type narrows only; every token × probe × endpoint never exposes a forbidden document; restricted text never reaches the model for a denied caller (simulator watch) with a positive control; identical content keeps separate permissions; injection text grants nothing; cited answers map to results; long document found under context limit; conflicting documents both cited; abstention; each bad-output variant; answer-model outage; query outage 503 on both endpoints; logs free of canaries; unexpected exception → safe 500; missing store serves empty results. |
| Performance | `tests/performance/benchmark.py` | script | Latency/throughput against real processes (kept out of the pytest run to respect the 300 s budget). |

Pytest-asyncio was not used: the service is synchronous and the contract forbids
adding packages.

## Results

```
PYTHONPATH=src:. uv --no-config run --frozen --no-sync test -v --durations=10
188 passed in 14.05s     (0 failed, 0 skipped)

uv --no-config run --frozen --no-sync check
37 files already formatted / All checks passed! / 0 errors, 0 warnings, 0 notes
```

`PYTHONPATH=src:.` is a local workaround only: on this machine the project sits in
an iCloud-synced Desktop folder, and macOS keeps re-applying the `hidden` flag to
files in `.venv`, so Python 3.14 skips the editable-install `.pth` file. The review
runner imports `src/` directly and is unaffected (see `docs/BASELINE.md`).

## Do the tests catch real defects? (mutation checks)

Each defect was injected temporarily, the suite run, then reverted with `git checkout`.

| Injected defect | Result |
| --- | --- |
| Access filter disabled in `SearchIndex.visible` | 9 functional tests failed |
| Quote substring check disabled | 4 tests failed |
| 401 treated as retryable | 2 tests failed |
| Empty index published on embedding failure (breaks all-or-nothing) | 2 integration tests failed |

## Coverage

Measured with coverage.py 7.18.0 from a throwaway virtualenv outside the repo
(pytest-cov is not in the lock and may not be added). Line coverage: **84 % total**.
Core modules: answer 98 %, search 98 %, app 97 %, chunking 100 %, store 93 %,
model_client 92 %, identities 93 %, ingest 89 %. `cli.py` (0 %) is exercised only in
subprocesses (exit-code tests and the evaluator), and `logging.py`/`tooling.py` are
supplied helpers run outside the measured process.

## Performance (measured)

Single run, loopback, client + service + simulator on one 8-core arm64 Mac;
300 requests per row after a 20-request warm-up; top_k 5.

| Endpoint | Concurrency | Mean ms | P50 | P95 | P99 | Throughput req/s |
| --- | --- | --- | --- | --- | --- | --- |
| /search | 1 | 3.22 | 3.13 | 3.75 | 4.21 | 309.6 |
| /search | 8 | 17.13 | 17.26 | 20.75 | 23.97 | 462.3 |
| /answer | 1 | 4.29 | 4.18 | 4.85 | 5.86 | 232.5 |
| /answer | 8 | 22.90 | 22.86 | 28.13 | 30.69 | 346.5 |

All 1,200 measured requests returned 200.
Ingest (22 documents, 44 chunks) took 1.43 s wall including interpreter start;
startup to first healthy response 1.47 s; service RSS 88.3 MB after startup, 89.0 MB after load. These figures
are dominated by the local simulator and loopback HTTP, not by ranking (a linear
scan over 44 × 512 floats). They say nothing about a real embedding provider.

## Known limitations

- Fault timings with real waits (Retry-After 2 s outage paths) are exercised with
  real sleeps in three functional tests (~2 s each).
- With our batching (3 embedding batches) the supplied `faulted-ingest` run injected
  one each of rate_limit, slow and bad_response; all were retried to exit 0. In the
  pytest suite the simulator's `slow` delay uses a no-op sleeper, so the real 1 s
  delay against our 5 s attempt timeout is exercised only by the evaluator run.
- Prompt-injection resistance cannot be proven with an extractive fake model; the
  tests prove only that document text cannot change permissions or citations.
