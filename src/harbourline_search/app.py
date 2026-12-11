import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from .answer import answer as build_answer
from .identities import Identities, load_identities
from .model_client import ModelClient
from .models import ErrorCode, ErrorDetail, ErrorEnvelope, SearchRequest, SearchResponse
from .search import EmbeddingUnavailable, Hit, Searcher, SearchIndex
from .settings import Settings, load_settings
from .store import StoreError, load

ERRORS: dict[int, tuple[ErrorCode, str]] = {
    400: ("invalid_request", "Invalid request."),
    401: ("unauthorized", "Unauthorized."),
    404: ("not_found", "Not found."),
    405: ("method_not_allowed", "Method not allowed."),
    415: ("unsupported_media_type", "Unsupported media type."),
    500: ("internal", "Internal error."),
    501: ("not_implemented", "Not implemented."),
    503: ("embedding_unavailable", "Embedding unavailable."),
}

logger = logging.getLogger(__name__)


def error_response(status: int) -> JSONResponse:
    status = status if status in ERRORS else 500
    code, message = ERRORS[status]
    body = ErrorEnvelope(error=ErrorDetail(code=code, message=message, retryable=status == 503))
    return JSONResponse(status_code=status, content=body.model_dump())


def install_error_handlers(app: FastAPI) -> None:
    @app.middleware("http")
    async def safe_boundary(request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method == "POST" and request.url.path in {"/search", "/answer"}:
            media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if media_type != "application/json":
                return error_response(415)
        try:
            return await call_next(request)
        except Exception as error:
            logger.error("request_failed", extra={"reason": type(error).__name__})
            return error_response(500)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
        return error_response(400)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException) -> JSONResponse:
        return error_response(error.status_code)


@dataclass
class Services:
    """Everything a request needs; built once per process (or injected by tests)."""

    identities: Identities
    searcher: Searcher
    client: ModelClient


def build_services(settings: Settings) -> Services:
    """Load identities and the published index; a missing or unusable index serves nothing."""
    try:
        stored = load(settings.data_dir)
    except StoreError as error:
        logger.error("index_unavailable", extra={"reason": error.reason})
        stored = None
    index = SearchIndex.from_stored(stored)
    logger.info("index_loaded", extra={"count": len(index.chunks)})
    client = ModelClient(settings)
    return Services(load_identities(), Searcher(index, client), client)


def get_services(request: Request) -> Services:
    return request.app.state.services


ServicesDep = Annotated[Services, Depends(get_services)]


def caller_groups(request: Request, services: ServicesDep) -> frozenset[str]:
    """Authenticate before any retrieval or model call; one known bearer token required."""
    headers = request.headers.getlist("authorization")
    groups = services.identities.groups_for(headers[0]) if len(headers) == 1 else None
    if groups is None:
        raise HTTPException(401)
    return groups


Caller = Annotated[frozenset[str], Depends(caller_groups)]


def create_app(
    settings: Settings | None = None,
    services_factory: Callable[[], Services] | None = None,
) -> FastAPI:
    """Create the app. Services are built at startup so import never touches the store."""

    def default_factory() -> Services:
        return build_services(settings or load_settings())

    factory = services_factory or default_factory

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        services = factory()
        app.state.services = services
        try:
            yield
        finally:
            services.client.close()

    app = FastAPI(
        docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False, lifespan=lifespan
    )
    install_error_handlers(app)

    def run_search(body: SearchRequest, groups: frozenset[str], services: Services) -> list[Hit]:
        started = time.monotonic()
        try:
            hits = services.searcher.search(body.query, body.top_k, groups, body.doc_type)
        except EmbeddingUnavailable as error:
            logger.warning("query_embedding_unavailable", extra={"reason": error.reason})
            raise HTTPException(503) from None
        duration_ms = round((time.monotonic() - started) * 1000)
        logger.info("search_complete", extra={"count": len(hits), "duration_ms": duration_ms})
        return hits

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/search")
    def search(groups: Caller, body: SearchRequest, services: ServicesDep) -> JSONResponse:
        hits = run_search(body, groups, services)
        response = SearchResponse(results=[hit.to_result() for hit in hits], degraded=False)
        return JSONResponse(content=response.model_dump())

    @app.post("/answer")
    def answer(groups: Caller, body: SearchRequest, services: ServicesDep) -> JSONResponse:
        hits = run_search(body, groups, services)
        response = build_answer(body.query, hits, services.client)
        logger.info(
            "answer_complete",
            extra={"count": len(response.citations), "reason": response.reason or "answered"},
        )
        return JSONResponse(content=response.model_dump())

    return app
