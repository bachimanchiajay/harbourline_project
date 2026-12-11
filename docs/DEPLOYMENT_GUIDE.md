# Run and deployment guide

## Scope

The contract says to leave out deployment, and the review runner executes the
code directly (offline, fixed Linux environment, importing `src/harbourline_search`).
So this submission ships **no Dockerfile, compose file or cloud configuration**,
and nothing was deployed anywhere. Docker is also not installed on the development
machine, so no image could have been built or verified. This guide covers the
supported local run, verified on 2026-12-11 (macOS arm64).

## Configuration

Environment variables only (no `.env` is read, so no `.env.example` is provided):

| Variable | Default | Notes |
| --- | --- | --- |
| `PORT` | `8080` | Service port on 127.0.0.1. |
| `DATA_DIR` | `.store` | Index location (`index.json`). Git-ignored. |
| `SIM_PORT` | `8090` | Used to build the default `EMBED_URL`. |
| `EMBED_URL` | `http://127.0.0.1:$SIM_PORT` | No credentials, query or fragment. |
| `EMBED_API_KEY` | `test-embed-key` | Fixture key; never logged. |

Invalid values print `Invalid setting: <NAME>.` (never the value) and exit 2.

## Install

```sh
uv --version
uv --no-config python install 3.14
uv --no-config sync --frozen
```

## Run (three steps, as in the README)

Terminal 1, simulator:

```sh
uv --no-config run --frozen --no-sync sim
```

Terminal 2, ingest with the service stopped, then serve:

```sh
uv --no-config run --frozen --no-sync ingest round1
uv --no-config run --frozen --no-sync serve
```

Observed ingest output (stdout, exit 0):

```json
{"status": "ok", "documents": 22, "chunks": 44, "skipped": [{"doc_id": "invalid-unknown-group", "reason": "invalid_groups"}, {"doc_id": "invalid-empty-groups", "reason": "invalid_groups"}, {"doc_id": "invalid-group-type", "reason": "invalid_groups"}, {"doc_id": "invalid-encoding", "reason": "invalid_encoding"}, {"doc_id": "invalid-empty", "reason": "empty_content"}], "duration_ms": 202}
```

Ingest exit codes: 0 success (skips allowed), 1 operational failure (manifest,
storage, embedding outage after retries) with the previous index untouched,
2 invalid configuration, unknown round or embedding 401.

## Verification performed

| Check | Result |
| --- | --- |
| Service starts | `index_loaded` count 44, "Application startup complete" in ~1.5 s |
| `GET /health` | `{"status":"ok"}` |
| `/search`, `/answer` with guest token | 200, refunds first, cited answer (see API doc) |
| No token | 401 `unauthorized` |
| `top_k: 5.0` | 400 `invalid_request` |
| `text/plain` | 415 |
| `/docs` | 404 |
| Simulator `outage` | `/search` 503 `embedding_unavailable` |
| Simulator `llm_outage` | `/answer` 200 `model_unavailable`, degraded |
| Simulator `llm_bad_output` | `/answer` 200 `invalid_model_output`, degraded |
| Logs | JSON lines on stderr with event, ids, counts, durations, reasons only |
| Shutdown | SIGINT (Ctrl-C) → "Application shutdown complete", exit 0; simulator exit 0 |

## Re-ingestion

Stop the service (Ctrl-C), run `ingest round1`, start `serve` again. The index is
replaced atomically only after a complete successful build; the service reads it
once at startup.

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| `ModuleNotFoundError: harbourline_search` from `uv run test`/`check` on macOS | Python 3.14 skips `.pth` files with the macOS `hidden` flag. In an iCloud-synced folder (e.g. Desktop) the flag keeps coming back. Move the repo outside iCloud, or run with `PYTHONPATH=src:.`. |
| Every search 503 | Simulator not running, wrong `EMBED_URL`, or wrong `EMBED_API_KEY` (provider 401). |
| Searches return `[]` | No index in `DATA_DIR` (ingest not run, or run with a different `DATA_DIR`); the startup log shows `index_loaded` count 0 or `index_unavailable`. |
| Ingest exit 2 | Check the variable named in the message, the round name, or the embedding key. |
| Ingest exit 1 | Simulator outage or storage error; the previous index is still in place. |
| Port in use | Set `PORT` / `SIM_PORT` (and `EMBED_URL` if not default). |
