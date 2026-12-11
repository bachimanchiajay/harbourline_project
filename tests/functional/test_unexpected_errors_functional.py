from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from harbourline_search.app import Services, build_services, create_app
from harbourline_search.identities import load_identities
from harbourline_search.search import SearchIndex
from harbourline_search.settings import load_settings


class ExplodingSearcher:
    """Stands in for the searcher and fails with a message containing request text."""

    index = SearchIndex([])

    def search(self, query: str, *args: object) -> list:
        raise RuntimeError(f"boom {query}")


class NullClient:
    def close(self) -> None:
        pass


def test_unexpected_exception_is_a_safe_500() -> None:
    services = Services(load_identities(), ExplodingSearcher(), NullClient())  # pyright: ignore[reportArgumentType]
    with TestClient(create_app(services_factory=lambda: services)) as client:
        response = client.post(
            "/search",
            json={"query": "QUERY_CANARY_7f3"},
            headers={"Authorization": "Bearer ops-token"},
        )
    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "internal", "message": "Internal error.", "retryable": False}
    }
    assert "QUERY_CANARY_7f3" not in response.text


def test_missing_index_serves_empty_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "never-ingested"))
    monkeypatch.setenv("EMBED_URL", "http://127.0.0.1:9")
    settings = load_settings()
    services = build_services(settings)
    assert services.searcher.index.chunks == []
    services.client.close()
