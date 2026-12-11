"""Fixture identities: known groups, token-to-group mapping and bearer parsing."""

import json
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
IDENTITIES_PATH = PROJECT_ROOT / "identities.json"


@dataclass(frozen=True)
class Identities:
    """Known group names and the groups granted to each fixture token."""

    groups: frozenset[str]
    tokens: dict[str, frozenset[str]]

    def groups_for(self, authorization: str | None) -> frozenset[str] | None:
        """Return the caller's groups for an Authorization header, or None if not known."""
        token = bearer_token(authorization)
        if token is None:
            return None
        return self.tokens.get(token)


def bearer_token(authorization: str | None) -> str | None:
    """Extract the token from `Bearer <token>`; the scheme is case-insensitive."""
    if not authorization:
        return None
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1]


def load_identities(path: Path = IDENTITIES_PATH) -> Identities:
    """Load and validate identities.json; raises ValueError on an unusable file."""
    data = json.loads(path.read_text(encoding="utf-8"))
    groups = data.get("groups") if isinstance(data, dict) else None
    tokens = data.get("tokens") if isinstance(data, dict) else None
    if not isinstance(groups, list) or not all(isinstance(item, str) for item in groups):
        raise ValueError("identities_groups_invalid")
    if not isinstance(tokens, dict):
        raise ValueError("identities_tokens_invalid")
    known = frozenset(groups)
    mapping: dict[str, frozenset[str]] = {}
    for token, granted in tokens.items():
        if not isinstance(granted, list) or not all(item in known for item in granted):
            raise ValueError("identities_tokens_invalid")
        mapping[token] = frozenset(granted)
    return Identities(groups=known, tokens=mapping)


def valid_document_groups(groups: object, known: frozenset[str]) -> list[str] | None:
    """Return the groups if they are a non-empty list of known names, else None."""
    if not isinstance(groups, list) or not groups:
        return None
    if not all(isinstance(group, str) and group in known for group in groups):
        return None
    return list(groups)


def is_allowed(document_groups: frozenset[str] | list[str], caller: frozenset[str]) -> bool:
    """A document is visible if it is public or shares a group with the caller."""
    return "public" in document_groups or bool(caller.intersection(document_groups))
