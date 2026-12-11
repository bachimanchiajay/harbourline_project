import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from harbourline_search.store import index_path, load
from sim.testing import SimulatorFixture, running_simulator

IngestInto = Callable[..., int]

ROOT = Path(__file__).resolve().parents[2]


def test_ingest_stores_valid_documents_and_reports_skips(
    simulator: SimulatorFixture,
    tmp_path: Path,
    ingest_into: IngestInto,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert ingest_into(simulator.url, tmp_path) == 0
    report = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert report["status"] == "ok" and report["documents"] == 22
    assert {item["doc_id"]: item["reason"] for item in report["skipped"]} == {
        "invalid-unknown-group": "invalid_groups",
        "invalid-empty-groups": "invalid_groups",
        "invalid-group-type": "invalid_groups",
        "invalid-encoding": "invalid_encoding",
        "invalid-empty": "empty_content",
    }
    index = load(tmp_path)
    assert index is not None
    groups = {document.doc_id: document.groups for document in index.documents}
    # Identical text never merges permissions.
    assert groups["duplicate-public"] == ["public"] and groups["duplicate-risk"] == ["risk"]
    assert simulator.stats()["max_batch_size"] <= 32


def test_reingest_is_byte_identical_and_does_not_duplicate(
    simulator: SimulatorFixture, tmp_path: Path, ingest_into: IngestInto
) -> None:
    assert ingest_into(simulator.url, tmp_path) == 0
    first = index_path(tmp_path).read_bytes()
    assert ingest_into(simulator.url, tmp_path) == 0
    assert index_path(tmp_path).read_bytes() == first
    index = load(tmp_path)
    assert index is not None
    keys = [(d.doc_id, c.chunk_id) for d in index.documents for c in d.chunks]
    assert len(keys) == len(set(keys))


def test_wrong_key_exits_2_stops_after_first_401_and_keeps_previous_index(
    simulator: SimulatorFixture, tmp_path: Path, ingest_into: IngestInto
) -> None:
    assert ingest_into(simulator.url, tmp_path) == 0
    before = index_path(tmp_path).read_bytes()
    simulator.reset()
    assert ingest_into(simulator.url, tmp_path, key="wrong-fixture-key") == 2
    stats = simulator.stats()
    assert stats["requests_total"] == 1 and stats["auth_failures"] == 1
    assert index_path(tmp_path).read_bytes() == before


def test_outage_exits_1_and_keeps_previous_index(
    simulator: SimulatorFixture, tmp_path: Path, ingest_into: IngestInto
) -> None:
    assert ingest_into(simulator.url, tmp_path) == 0
    before = index_path(tmp_path).read_bytes()
    simulator.flags("outage")
    assert ingest_into(simulator.url, tmp_path) == 1
    assert index_path(tmp_path).read_bytes() == before
    assert sorted(path.name for path in tmp_path.iterdir()) == ["index.json"]


def test_outage_on_first_ingest_publishes_nothing(
    simulator: SimulatorFixture, tmp_path: Path, ingest_into: IngestInto
) -> None:
    simulator.flags("outage")
    assert ingest_into(simulator.url, tmp_path) == 1
    assert load(tmp_path) is None


def test_transient_faults_are_retried_to_a_complete_valid_index(
    tmp_path: Path, ingest_into: IngestInto
) -> None:
    with running_simulator(sleeper=lambda seconds: None) as simulator:
        reference_dir = tmp_path / "reference"
        assert ingest_into(simulator.url, reference_dir) == 0
        simulator.flags("rate_limit", "slow", "bad_response")
        simulator.reset()
        faulted_dir = tmp_path / "faulted"
        assert ingest_into(simulator.url, faulted_dir) == 0
        injected = simulator.stats()["faults_injected"]
    assert injected.get("rate_limit", 0) >= 1 and injected.get("bad_response", 0) >= 1
    # The faulted run stored exactly what a clean run stores: bad vectors never persisted.
    assert index_path(faulted_dir).read_bytes() == index_path(reference_dir).read_bytes()


def _cli(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    code = "from harbourline_search.cli import ingest; raise SystemExit(ingest())"
    return subprocess.run(
        [sys.executable, "-c", code, *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


@pytest.mark.parametrize(
    ("variables", "args", "message"),
    [
        ({"PORT": "abc"}, ["round1"], "Invalid setting: PORT."),
        ({"EMBED_API_KEY": "has space"}, ["round1"], "Invalid setting: EMBED_API_KEY."),
        ({"EMBED_URL": "http://user:pw@127.0.0.1:1"}, ["round1"], "Invalid setting: EMBED_URL."),
        ({}, ["round2"], "invalid choice"),
    ],
)
def test_cli_configuration_errors_exit_2_without_echoing_values(
    tmp_path: Path, variables: dict[str, str], args: list[str], message: str
) -> None:
    env = {**os.environ, "DATA_DIR": str(tmp_path), **variables}
    result = _cli(env, *args)
    assert result.returncode == 2
    assert message in result.stderr
    assert "has space" not in result.stderr and "pw@" not in result.stderr
