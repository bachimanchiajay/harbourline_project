# Baseline (untouched starter)

Recorded 2026-12-11 on the untouched starter commit.

## Archive

- `harbourline-v1.2.zip` SHA-256: `1af88b5d881f4d91576ceba074dbef90dc2e1443cb3d8c4810bef492eff33080`
  — matches the expected value. A fresh extraction was compared with the working
  tree using `diff -r` (excluding `.DS_Store`): identical.

## Environment

| Item | Value |
| --- | --- |
| OS | macOS 27.0.1, arm64 |
| System Python | 3.14.2 (not used by the project) |
| Project Python | CPython 3.14.10, installed by `uv --no-config python install 3.14` |
| uv | 0.13.14 (installed from PyPI into a separate venv because uv was not on the machine) |
| git | 2.54.0 |
| Docker | not installed |

Key locked packages (from `uv pip list`): fastapi 0.143.0, uvicorn 0.54.0,
pydantic 2.14.0, pydantic-settings 2.15.0, httpx 0.28.1, qdrant-client 1.19.1,
starlette 1.8.0, pytest 9.1.1, ruff 0.17.0, basedpyright 1.40.2.
`pytest-cov`, `pytest-asyncio` and `coverage` are **not** in the lock.

## Environment issues found

1. **uv missing.** Installed `uv` from PyPI into `~/.local/share/uv-bootstrap`
   (outside the repository). Lockfile and metadata unchanged.
2. **Editable install not importable.** After `uv sync --frozen`, both `test` and
   `check` failed with `ModuleNotFoundError: No module named 'harbourline_search'`.
   Cause: the editable `.pth` file in `.venv/lib/python3.14/site-packages` had the
   macOS `hidden` file flag, and Python 3.14 skips hidden `.pth` files. Fix (local
   environment only): `chflags nohidden .venv/lib/python3.14/site-packages/*.pth`.
   This must be repeated after any re-sync on this machine.
3. **CRLF fixtures.** `git add` warned that `room-display-policy.txt`,
   `facilities-display-runbook.txt` and `submission/decisions.md` have CRLF line
   endings that the supplied `.gitattributes` (`eol=lf`) normalises in the index.
   `prepare_text` handles both, so behaviour is unaffected.

## Baseline results (after fixing issue 2)

| Command | Result |
| --- | --- |
| `uv --no-config run --frozen --no-sync test -q` | `12 passed in 1.27s` |
| `uv --no-config run --frozen --no-sync check` | `18 files already formatted`, `All checks passed!`, basedpyright `0 errors, 0 warnings, 0 notes` |
| `ingest round1` | prints `not implemented`, exit 3 |
| `GET /health` | 200 `{"status":"ok"}` |
| `POST /search` valid | 501 `not_implemented` |
| `POST /search` with `top_k: 5.0` | 400 `invalid_request` |
| `POST /search` `text/plain` | 415 `unsupported_media_type` |
| `evaluate` (clean) | `hit@5: 0/8; controls: 0/4`; summary `fail` with reasons `initial_ingest_failed`, `control_failed`, `authentication_check_failed`, `persistence_or_rerun_failed` |

Existing tests cover: health, manifest/question fixture invariants (27 docs, 5
invalid, duplicate text), text-helper behaviour, and the simulator wire/fault
examples. No tests yet for ingestion, search, answer or auth.
