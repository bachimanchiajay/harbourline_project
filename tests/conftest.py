from collections.abc import Iterator

import pytest

from sim.testing import SimulatorFixture, running_simulator


@pytest.fixture
def simulator() -> Iterator[SimulatorFixture]:
    with running_simulator() as fixture:
        yield fixture


# --- Fixtures for the implemented service (added after the starter) ---------

from pathlib import Path  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from harbourline_search.app import build_services, create_app  # noqa: E402
from harbourline_search.ingest import run_ingest  # noqa: E402
from harbourline_search.model_client import ModelClient  # noqa: E402
from harbourline_search.settings import Settings, load_settings  # noqa: E402


def no_sleep(seconds: float) -> None:
    """Retry waits are asserted through recorded calls instead of real time."""


def make_settings(
    monkeypatch: pytest.MonkeyPatch, url: str, data_dir: Path, key: str = "test-embed-key"
) -> Settings:
    monkeypatch.setenv("EMBED_URL", url)
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("EMBED_API_KEY", key)
    return load_settings()


@pytest.fixture(scope="module")
def shared_simulator() -> Iterator[SimulatorFixture]:
    """One simulator per module; its `slow` fault does not really sleep."""
    with running_simulator(sleeper=no_sleep) as fixture:
        yield fixture


@pytest.fixture(scope="module")
def ingested_store(
    shared_simulator: SimulatorFixture, tmp_path_factory: pytest.TempPathFactory
) -> Path:
    """A store produced by the real ingest pipeline against the simulator."""
    data_dir = tmp_path_factory.mktemp("store")
    with pytest.MonkeyPatch.context() as monkeypatch:
        settings = make_settings(monkeypatch, shared_simulator.url, data_dir)
        client = ModelClient(settings, sleep=no_sleep)
        try:
            assert run_ingest(settings, "round1", client) == 0
        finally:
            client.close()
    return data_dir


@pytest.fixture
def api(
    shared_simulator: SimulatorFixture, ingested_store: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    """The real app over the ingested store; simulator flags are cleared afterwards."""
    settings = make_settings(monkeypatch, shared_simulator.url, ingested_store)
    shared_simulator.flags()
    shared_simulator.reset()
    with TestClient(create_app(settings, lambda: build_services(settings))) as client:
        yield client
    shared_simulator.flags()
    shared_simulator.control("/sim/watch", {"markers": []})


@pytest.fixture
def ingest_into(monkeypatch: pytest.MonkeyPatch):
    """Run the real ingest pipeline: `ingest_into(url, data_dir, key=...) -> exit code`."""

    def run(url: str, data_dir: Path, key: str = "test-embed-key") -> int:
        settings = make_settings(monkeypatch, url, data_dir, key)
        client = ModelClient(settings, sleep=no_sleep)
        try:
            return run_ingest(settings, "round1", client)
        finally:
            client.close()

    return run
