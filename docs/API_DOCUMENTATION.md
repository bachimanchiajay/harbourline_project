# API documentation

Base URL: `http://127.0.0.1:$PORT` (default 8080, loopback only). The starter
disables Swagger UI, ReDoc and `/openapi.json`; they return 404 and this file is the
reference. Every example response below was captured from the running service on
2026-12-11 (round1 ingested, simulator on 8090).

## Endpoints

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | none | Liveness. Needs no simulator or data. |
| POST | `/search` | bearer | Access-filtered ranked chunks. |
| POST | `/answer` | bearer | Search, then quote-backed answer with citations. |

There is no readiness endpoint (not in the contract). A missing or unusable index
is logged at startup (`index_unavailable`) and served as an empty index.

### Request body (both POST endpoints)

`Content-Type: application/json` (charset parameter allowed).

| Field | Type | Rules |
| --- | --- | --- |
| `query` | string | 1–500 Unicode code points, not only whitespace. |
| `top_k` | integer | 1–20, default 5. No coercion (`5.0`, `"5"`, `true` are rejected). |
| `doc_type` | string | Optional: `policy`, `runbook`, `faq`. Omit rather than send `null`. |

Any other field → 400.

### Authentication

`Authorization: Bearer <token>`; scheme case-insensitive, token exact, exactly one
header. Tokens and groups are fixtures in `identities.json`. Checked before any
retrieval or model call.

### `/search` response

```json
{"results":[{"doc_id":"refunds","revision":1,"chunk_id":"c1","title":"Refund requests","section":"Refund window","score":0.48795,"snippet":"Refund window Refund requests expire after 30 calendar days from capture. A refund must reference the original payment."},{"doc_id":"duplicate-public","revision":1,"chunk_id":"c1","title":"Duplicate payment FAQ","section":"Duplicate payments","score":0.0,"snippet":"Duplicate payments A duplicate payment is reversed within two working days. Keep the original payment reference in the reversal record."}],"degraded":false}
```

At most `top_k` distinct chunks the caller may see, highest cosine score first,
ties by `doc_id` then chunk order. Scores are finite and rounded to 6 decimals.

### `/answer` response

Answered (`top_k: 2`, guest token):

```json
{"results":[...same as search...],"degraded":false,"answer":"Refund requests expire after 30 calendar days from capture.\nA refund must reference the original payment.","citations":[{"doc_id":"refunds","revision":1,"chunk_id":"c1","quote":"Refund requests expire after 30 calendar days from capture."},{"doc_id":"refunds","revision":1,"chunk_id":"c1","quote":"A refund must reference the original payment."}],"reason":null}
```

Abstentions keep the authorised results:

| Situation | HTTP | `answer` | `citations` | `reason` | `degraded` |
| --- | --- | --- | --- | --- | --- |
| No positively scored context, or model returned no quotes | 200 | null | `[]` | `no_evidence` | false |
| Answer model 503 / timeout / transport error / 400 | 200 | null | `[]` | `model_unavailable` | true |
| Malformed JSON, unknown source, invented quote, truncated, bad shape | 200 | null | `[]` | `invalid_model_output` | true |

Captured `invalid_model_output` example (simulator `llm_bad_output`):

```json
{"results":[{"doc_id":"refunds","revision":1,"chunk_id":"c1","title":"Refund requests","section":"Refund window","score":0.48795,"snippet":"Refund window Refund requests expire after 30 calendar days from capture. A refund must reference the original payment."}],"degraded":true,"answer":null,"citations":[],"reason":"invalid_model_output"}
```

## Errors

Fixed envelope; request data is never echoed.

| HTTP | `code` | When | Captured body |
| --- | --- | --- | --- |
| 400 | `invalid_request` | Body fails validation or is malformed JSON | `{"error":{"code":"invalid_request","message":"Invalid request.","retryable":false}}` |
| 401 | `unauthorized` | Missing/unknown/malformed bearer | `{"error":{"code":"unauthorized","message":"Unauthorized.","retryable":false}}` |
| 404 | `not_found` | Unknown path (incl. `/docs`) | `{"error":{"code":"not_found","message":"Not found.","retryable":false}}` |
| 405 | `method_not_allowed` | e.g. `GET /search` | — |
| 415 | `unsupported_media_type` | POST without `application/json` | `{"error":{"code":"unsupported_media_type","message":"Unsupported media type.","retryable":false}}` |
| 500 | `internal` | Unexpected exception | tested in `test_unexpected_errors_functional.py` |
| 503 | `embedding_unavailable` | Query embedding failed (outage, provider 401, timeouts) | `{"error":{"code":"embedding_unavailable","message":"Embedding unavailable.","retryable":true}}` |

Only 503 is retryable.

## Examples

```sh
curl -sS http://127.0.0.1:8080/health
curl -sS http://127.0.0.1:8080/search -H 'Content-Type: application/json' -H 'Authorization: Bearer guest-token-TOKEN_CANARY_7f3' -d '{"query":"When do refund requests expire?","top_k":5}'
curl -sS http://127.0.0.1:8080/answer -H 'Content-Type: application/json' -H 'Authorization: Bearer finance-token' -d '{"query":"Where do unmatched ledger entries go?","top_k":5,"doc_type":"runbook"}'
```
