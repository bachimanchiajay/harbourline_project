# Final report

## Project overview

Harbourline Search is an internal assistant backend for a fictional payments
company. It provides persistent ingestion of 27 policy, runbook and FAQ documents,
access-controlled semantic search (simulator embeddings), and quote-backed answers
whose citations come from the service's own mapping, never from the model.

## Architecture

FastAPI service and CLI inside `src/harbourline_search` (supplied entry points
preserved). Request lifecycle: media-type check (415) → bearer auth (401) → strict
body validation (400) → visible-chunk filter → query embedding (503 on failure) →
cosine rank → top-k → (answer) context ≤6,000 chars → answer model → strict quote
validation → response. Details: `docs/TECHNICAL_DESIGN.md`.

## Implementation

| Module | Delivered |
| --- | --- |
| `identities.py` | Fixture tokens/groups, case-insensitive bearer parsing, access rule, document-group validation |
| `chunking.py` | Section-bounded ≤500-char chunks, full coverage, stable `c<n>` IDs |
| `model_client.py` | Embeddings and chat with bounded retries, Retry-After, no retry on 400/401, strict reply validation |
| `store.py` | JSON index, fsync + atomic replace, validated load |
| `ingest.py` | Skips with reasons, exit codes 0/1/2, all-or-nothing publish |
| `search.py` | Filter-before-rank, deterministic ties, snippets |
| `answer.py` | Context budget, heading-free evidence, whole-reply rejection, trusted citations |
| `app.py` / `cli.py` | Routes, auth dependency, safe 500, startup index load |

## API

`GET /health`, `POST /search`, `POST /answer`. See `docs/API_DOCUMENTATION.md`.

## Testing results (actual)

`188 passed in 14.19s`, 0 failed, 0 skipped (12 starter, 87 unit, 10 integration,
79 functional). `check`: Ruff and basedpyright clean. Line coverage 84 %
(coverage.py, throwaway venv). Four injected defects were each caught. Details:
`docs/TEST_REPORT.md`, `reports/test-results.txt`, `reports/coverage-report.txt`.

## Evaluation (actual)

Supplied evaluator: all six scenarios report `pass`. Clean: hit@5 8/8, controls
4/4, no restricted model context, no log canaries. Outputs: `submission/evaluation*.json`.
Extended evaluation: 40/40 scenarios pass. Authored-label retrieval MRR@5 0.9722,
nDCG@5 0.9795, P@1 0.9444. Details: `docs/EVALUATION_REPORT.md`, `reports/evaluation-*`.

## Performance (actual, one laptop, loopback)

`/search` p50 3.13 ms, p95 3.75 ms sequential; p95 20.75 ms at 8 concurrent
(462 req/s). `/answer` p95 4.85 ms sequential; 28.13 ms at 8 concurrent (347
req/s). Ingest 1.43 s; RSS about 89 MB. Source: `reports/performance-results.txt`.

## Deployment

Local run per README (sim → ingest → serve) verified live, including fault flags
and SIGINT shutdown (exit 0). No Docker or cloud deployment: the contract
excludes deployment and Docker is not installed. See `docs/DEPLOYMENT_GUIDE.md`.

## Git history

| SHA | Description |
| --- | --- |
| `8cb5168` | Untouched starter |
| `16c4ab9` | docs: discovery, design, plan and baseline |
| `3d89791` | feat: ingestion with validated embeddings and atomic index publish |
| `76ea694` | feat: access-controlled search and quote-backed answers |
| `5d31f35` | test: unit, integration and functional coverage of contract boundaries |
| `0358d15` | test: safe-500 and empty-store cases, benchmark, test/coverage/perf reports |
| `0211b51` | eval: supplied evaluator outputs for all scenarios and extended scenario evaluation |
| `492cb34` | fix: do not offer heading lines to the answer model as evidence |
| `a990417` | eval: regenerate evaluator outputs, reports and benchmark after heading fix |
| `5c98790` | docs: API reference, run guide with live verification, security review |
| `78b3cf5` | docs: decision note and draft submission decisions |
| `452d75e` | docs: final report and quality gate |
| `c5a1ab1` | docs: add PROMPT.md, finalise decisions note, remove personal names |

Nothing has been pushed to any remote.

## Final quality gate

| Item | Status | Evidence |
| --- | --- | --- |
| Original starter committed first | ✓ | `8cb5168`; zip SHA-256 verified, tree identical to fresh unzip |
| Commit history preserved, no squash | ✓ | `git log` |
| Supplied lock/metadata/inputs unchanged | ✓ | `git diff 8cb5168 -- uv.lock pyproject.toml data identities.json questions.json sim evaluation` is empty |
| CONTRACT requirements implemented | ✓ | Evaluator all scenarios pass; tests |
| App starts; endpoints work | ✓ | Live run in deployment guide |
| Swagger | n/a | Disabled by the starter; kept disabled (404) |
| Unit / integration / functional / edge / regression tests | ✓ | 188 passed |
| Evaluation executed and committed | ✓ | `submission/evaluation*.json`, `reports/evaluation-*` |
| Coverage generated | ✓ | 84 % |
| Performance recorded | ✓ | `reports/performance-results.txt` |
| Docker image built / container verified | ✗ | Out of contract scope; Docker not installed |
| Documentation and decision note | ✓ | `docs/`, `submission/decisions.md` |
| Prompts used recorded | ✓ | `PROMPT.md` (repository root) |
| No secrets committed | ✓ | Only public fixture tokens/keys; tracked files scanned for local usernames/emails |
| AI conversation export included | ✗ **Outstanding** | Must be exported by the candidate at the end of the session (`/export submission/ai-session-history/session-01.txt`); exporting mid-session would omit the final turns |
| No uncommitted changes | ✓ | `git status` clean at commit |

## Known limitations

Lexical embeddings (paraphrase is luck). The extractive model can add an
irrelevant quote. There is no body-size limit or rate limiting. The index is read
once at startup. Transitive dependency advisories (certifi, opentelemetry-api)
cannot be bumped under the frozen lock. Local tests need `PYTHONPATH=src:.` while
the repo lives in an iCloud-synced folder.

## Time spent

Timestamps from this session (IST): started 18:21; setup (installing uv, diagnosing
the hidden `.pth`) took about 5 minutes; the untouched-starter commit was at 18:23;
the last commit at about 18:52. AI-driven active work was therefore about 30
minutes. The candidate's own review, decisions-note editing and export time is not
included and should be added by the candidate.
