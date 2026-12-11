"""HTTP client for the simulator's embedding and answer routes.

Bounded retries honour Retry-After; 400 and 401 are never retried. Responses are
validated strictly before anything is stored or used.
"""

import json
import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from .settings import Settings

EMBED_MODEL = "harbour-embed-1"
ANSWER_MODEL = "harbour-answer-1"
DIMENSIONS = 512
MAX_BATCH = 32
MAX_INPUT_CHARS = 4000
RETRY_AFTER_MARGIN = 0.05
DEFAULT_BACKOFF = 0.2

logger = logging.getLogger(__name__)


class ModelError(Exception):
    """Base class; `reason` is a fixed, log-safe string."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class ModelAuthError(ModelError):
    """The provider rejected our key (401). Never retried."""


class ModelRequestError(ModelError):
    """The provider rejected the request (400). Never retried unchanged."""


class ModelUnavailable(ModelError):
    """Retries or time budget exhausted on transient failures."""


class InvalidModelOutput(ModelError):
    """A 200 reply whose shape is invalid."""


@dataclass(frozen=True)
class RetryPolicy:
    """Attempts and wall-clock budget for one logical model call."""

    attempts: int
    budget_seconds: float
    attempt_timeout: float


INGEST_POLICY = RetryPolicy(attempts=4, budget_seconds=30.0, attempt_timeout=5.0)
QUERY_POLICY = RetryPolicy(attempts=2, budget_seconds=3.0, attempt_timeout=2.5)
ANSWER_POLICY = RetryPolicy(attempts=2, budget_seconds=5.0, attempt_timeout=4.0)


def _reject_constant(value: str) -> Any:
    raise ValueError("non-finite JSON constant")


def _decode(content: bytes) -> Any:
    return json.loads(content.decode("utf-8"), parse_constant=_reject_constant)


def _retry_after(response: httpx.Response) -> float:
    value = response.headers.get("retry-after", "")
    if value.isascii() and value.isdigit():
        return float(int(value))
    return 1.0


def parse_embeddings(body: Any, count: int) -> list[list[float]]:
    """Validate an embeddings reply and return vectors in input order."""
    if not isinstance(body, dict) or body.get("model") != EMBED_MODEL:
        raise InvalidModelOutput("embedding_model_mismatch")
    dimensions = body.get("dimensions")
    if type(dimensions) is not int or dimensions != DIMENSIONS:
        raise InvalidModelOutput("embedding_dimensions_invalid")
    data = body.get("data")
    if not isinstance(data, list) or len(data) != count:
        raise InvalidModelOutput("embedding_count_mismatch")
    vectors: list[list[float] | None] = [None] * count
    for item in data:
        if not isinstance(item, dict):
            raise InvalidModelOutput("embedding_item_invalid")
        index = item.get("index")
        if type(index) is not int or not 0 <= index < count or vectors[index] is not None:
            raise InvalidModelOutput("embedding_index_invalid")
        embedding = item.get("embedding")
        if not isinstance(embedding, list) or len(embedding) != DIMENSIONS:
            raise InvalidModelOutput("embedding_vector_invalid")
        vector: list[float] = []
        for value in embedding:
            if type(value) not in (int, float) or not math.isfinite(value):
                raise InvalidModelOutput("embedding_vector_invalid")
            vector.append(float(value))
        vectors[index] = vector
    return [vector for vector in vectors if vector is not None]


def parse_completion(body: Any) -> str:
    """Validate a chat completion envelope and return the assistant content string."""
    if not isinstance(body, dict):
        raise InvalidModelOutput("completion_invalid")
    choices = body.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        raise InvalidModelOutput("completion_choices_invalid")
    choice = choices[0]
    if choice.get("finish_reason") != "stop":
        raise InvalidModelOutput("completion_not_finished")
    message = choice.get("message")
    if not isinstance(message, dict) or message.get("role") != "assistant":
        raise InvalidModelOutput("completion_message_invalid")
    content = message.get("content")
    if not isinstance(content, str):
        raise InvalidModelOutput("completion_content_invalid")
    return content


class ModelClient:
    """Thin synchronous client; one instance may be shared across threads."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._embedding_url = settings.embedding_url
        self._answer_url = settings.answer_url
        self._headers = {
            "Authorization": f"Bearer {settings.embed_api_key.get_secret_value()}",
        }
        self._client = httpx.Client(trust_env=False, transport=transport, follow_redirects=False)
        self._sleep = sleep
        self._clock = clock

    def close(self) -> None:
        self._client.close()

    def embed(self, inputs: list[str], policy: RetryPolicy) -> list[list[float]]:
        """Embed 1-32 non-empty strings; returns vectors in input order."""
        if not 1 <= len(inputs) <= MAX_BATCH:
            raise ModelRequestError("embedding_batch_size")
        if any(not text or len(text) > MAX_INPUT_CHARS for text in inputs):
            raise ModelRequestError("embedding_input_size")
        payload = {"model": EMBED_MODEL, "input": inputs}
        return self._call(
            self._embedding_url, payload, policy, lambda body: parse_embeddings(body, len(inputs))
        )

    def complete(self, system: str, user: str, policy: RetryPolicy) -> str:
        """Run one chat completion; returns the validated assistant content string.

        Invalid 200 replies are not retried: the bad-output fault persists.
        """
        payload = {
            "model": ANSWER_MODEL,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        return self._call(self._answer_url, payload, policy, parse_completion, retry_invalid=False)

    def _call[T](
        self,
        url: str,
        payload: dict[str, Any],
        policy: RetryPolicy,
        parse: Callable[[Any], T],
        retry_invalid: bool = True,
    ) -> T:
        deadline = self._clock() + policy.budget_seconds
        reason = "budget_exhausted"
        for attempt in range(1, policy.attempts + 1):
            remaining = deadline - self._clock()
            if remaining <= 0:
                break
            wait = DEFAULT_BACKOFF
            try:
                response = self._client.post(
                    url,
                    json=payload,
                    headers=self._headers,
                    timeout=min(policy.attempt_timeout, remaining),
                )
            except httpx.TimeoutException:
                reason = "timeout"
            except httpx.HTTPError:
                reason = "transport_error"
            else:
                status = response.status_code
                if status == 401:
                    raise ModelAuthError("provider_unauthorized")
                if status == 400:
                    raise ModelRequestError("provider_rejected_request")
                if status == 200:
                    try:
                        return parse(_decode(response.content))
                    except InvalidModelOutput as error:
                        if not retry_invalid:
                            raise
                        reason = error.reason
                    except ValueError, UnicodeError, RecursionError:
                        if not retry_invalid:
                            raise InvalidModelOutput("response_not_json") from None
                        reason = "response_not_json"
                elif status in (429, 503):
                    reason = f"provider_{status}"
                    wait = _retry_after(response) + RETRY_AFTER_MARGIN
                else:
                    reason = f"provider_{status}"
            logger.info("model_attempt_failed", extra={"count": attempt, "reason": reason})
            if attempt == policy.attempts or self._clock() + wait >= deadline:
                break
            self._sleep(wait)
        raise ModelUnavailable(reason)
