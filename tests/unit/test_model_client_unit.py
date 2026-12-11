import json
from collections.abc import Callable

import httpx
import pytest

from harbourline_search.model_client import (
    InvalidModelOutput,
    ModelAuthError,
    ModelClient,
    ModelRequestError,
    ModelUnavailable,
    RetryPolicy,
    parse_completion,
    parse_embeddings,
)
from harbourline_search.settings import load_settings

POLICY = RetryPolicy(attempts=4, budget_seconds=30.0, attempt_timeout=5.0)


def vector(seed: float = 1.0) -> list[float]:
    return [seed] + [0.0] * 511


def embedding_body(count: int) -> dict:
    data = [{"index": i, "embedding": vector(i + 1.0)} for i in reversed(range(count))]
    return {"model": "harbour-embed-1", "dimensions": 512, "data": data}


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def client_with(
    responses: list[httpx.Response | Exception], clock: FakeClock | None = None
) -> tuple[ModelClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    clock = clock or FakeClock()
    with pytest.MonkeyPatch.context() as env:
        env.setenv("EMBED_URL", "http://127.0.0.1:9")
        env.setenv("EMBED_API_KEY", "k")
        settings = load_settings()
    client = ModelClient(
        settings, transport=httpx.MockTransport(handler), sleep=clock.sleep, clock=clock
    )
    return client, seen


def test_vectors_are_matched_by_index_not_position() -> None:
    vectors = parse_embeddings(embedding_body(3), 3)
    assert [item[0] for item in vectors] == [1.0, 2.0, 3.0]


Mutation = Callable[[dict], None]


def _set(path: str, value: object) -> Mutation:
    def mutate(body: dict) -> None:
        body[path] = value

    return mutate


@pytest.mark.parametrize(
    "mutate",
    [
        lambda body: body["data"].pop(),  # missing item
        lambda body: body["data"][0].__setitem__("index", body["data"][1]["index"]),  # duplicate
        lambda body: body["data"][0]["embedding"].pop(),  # 511 coordinates
        lambda body: body["data"][0]["embedding"].__setitem__(0, None),  # null coordinate
        lambda body: body["data"][0]["embedding"].__setitem__(0, True),  # boolean coordinate
        lambda body: body["data"][0]["embedding"].__setitem__(0, "0.5"),  # string coordinate
        lambda body: body["data"][0]["embedding"].__setitem__(0, float("inf")),  # non-finite
        lambda body: body["data"][0].__setitem__("index", True),  # boolean index
        lambda body: body["data"][0].__setitem__("index", 1.0),  # float index
        lambda body: body["data"][0].__setitem__("index", 7),  # out of range
        _set("model", "other"),
        _set("dimensions", 511),
        _set("data", None),
    ],
)
def test_invalid_embedding_replies_are_rejected(mutate: Mutation) -> None:
    body = embedding_body(2)
    mutate(body)
    with pytest.raises(InvalidModelOutput):
        parse_embeddings(body, 2)


def test_extra_item_for_singleton_is_rejected() -> None:
    body = embedding_body(1)
    body["data"].append({"index": 0, "embedding": vector()})
    with pytest.raises(InvalidModelOutput):
        parse_embeddings(body, 1)


@pytest.mark.parametrize(
    "body",
    [
        {"choices": []},
        {"choices": [{"finish_reason": "length", "message": {"role": "assistant", "content": ""}}]},
        {"choices": [{"finish_reason": "stop", "message": {"role": "user", "content": "{}"}}]},
        {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": 1}}]},
        {"choices": [{"finish_reason": "stop", "message": {}}, {"finish_reason": "stop"}]},
        [],
    ],
)
def test_invalid_completion_envelopes_are_rejected(body: object) -> None:
    with pytest.raises(InvalidModelOutput):
        parse_completion(body)


def test_rate_limit_is_retried_after_retry_after_with_identical_input() -> None:
    clock = FakeClock()
    client, seen = client_with(
        [
            httpx.Response(429, headers={"Retry-After": "1"}, json={}),
            httpx.Response(200, json=embedding_body(2)),
        ],
        clock,
    )
    assert len(client.embed(["a", "b"], POLICY)) == 2
    assert len(seen) == 2
    assert seen[0].content == seen[1].content
    assert clock.sleeps and clock.sleeps[0] >= 1.0


def test_invalid_vectors_are_retried_then_accepted() -> None:
    bad = embedding_body(1)
    bad["data"][0]["embedding"].pop()
    client, seen = client_with(
        [httpx.Response(200, json=bad), httpx.Response(200, json=embedding_body(1))]
    )
    assert client.embed(["a"], POLICY)[0][0] == 1.0
    assert len(seen) == 2


@pytest.mark.parametrize(("status", "error"), [(401, ModelAuthError), (400, ModelRequestError)])
def test_401_and_400_are_never_retried(status: int, error: type[Exception]) -> None:
    client, seen = client_with([httpx.Response(status, json={})] * 3)
    with pytest.raises(error):
        client.embed(["a"], POLICY)
    assert len(seen) == 1


def test_persistent_outage_is_bounded_by_attempts() -> None:
    clock = FakeClock()
    client, seen = client_with([httpx.Response(503, headers={"Retry-After": "2"})] * 10, clock)
    with pytest.raises(ModelUnavailable):
        client.embed(["a"], POLICY)
    assert len(seen) == POLICY.attempts
    assert all(wait >= 2.0 for wait in clock.sleeps)


def test_retry_after_beyond_budget_stops_without_waiting() -> None:
    clock = FakeClock()
    client, seen = client_with([httpx.Response(429, headers={"Retry-After": "60"})] * 3, clock)
    with pytest.raises(ModelUnavailable):
        client.embed(["a"], RetryPolicy(attempts=3, budget_seconds=3.0, attempt_timeout=1.0))
    assert len(seen) == 1
    assert clock.sleeps == []


def test_timeouts_are_retried() -> None:
    client, seen = client_with(
        [httpx.ReadTimeout("slow"), httpx.Response(200, json=embedding_body(1))]
    )
    assert len(client.embed(["a"], POLICY)) == 1
    assert len(seen) == 2


def test_invalid_answer_output_is_not_retried() -> None:
    reply = {
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "{}"},
                "finish_reason": "length",
            }
        ]
    }
    client, seen = client_with([httpx.Response(200, json=reply)] * 2)
    with pytest.raises(InvalidModelOutput):
        client.complete("system", "user", POLICY)
    assert len(seen) == 1


def test_request_wire_shape_has_no_extra_fields() -> None:
    client, seen = client_with([httpx.Response(200, json=embedding_body(1))])
    client.embed(["a"], POLICY)
    assert json.loads(seen[0].content) == {"model": "harbour-embed-1", "input": ["a"]}
    assert seen[0].headers["authorization"] == "Bearer k"


@pytest.mark.parametrize("inputs", [[], [""], ["x" * 4001], ["a"] * 33])
def test_oversized_or_empty_batches_are_refused_locally(inputs: list[str]) -> None:
    client, seen = client_with([])
    with pytest.raises(ModelRequestError):
        client.embed(inputs, POLICY)
    assert seen == []
