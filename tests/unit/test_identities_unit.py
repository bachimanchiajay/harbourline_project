import pytest

from harbourline_search.identities import (
    bearer_token,
    is_allowed,
    load_identities,
    valid_document_groups,
)


@pytest.mark.parametrize(
    ("header", "token"),
    [
        ("Bearer ops-token", "ops-token"),
        ("bearer ops-token", "ops-token"),
        ("BEARER ops-token", "ops-token"),
        ("Bearer   ops-token", "ops-token"),
        (None, None),
        ("", None),
        ("Basic ops-token", None),
        ("Bearer", None),
        ("Bearer a b", None),
        ("ops-token", None),
    ],
)
def test_bearer_scheme_is_case_insensitive_and_strict(header: str | None, token: str | None):
    assert bearer_token(header) == token


def test_fixture_identities_load_and_unknown_tokens_have_no_groups() -> None:
    identities = load_identities()
    assert identities.groups_for("Bearer finance-token") == frozenset({"finance"})
    assert identities.groups_for("Bearer guest-token-TOKEN_CANARY_7f3") == frozenset()
    assert identities.groups_for("Bearer unknown") is None
    # Tokens are exact: case or whitespace variants are not the same token.
    assert identities.groups_for("Bearer FINANCE-TOKEN") is None


@pytest.mark.parametrize(
    ("groups", "valid"),
    [
        (["public"], True),
        (["finance", "risk"], True),
        ([], False),
        ("public", False),
        (["unknown"], False),
        (["public", "unknown"], False),
        ([None], False),
        (None, False),
    ],
)
def test_document_groups_must_be_non_empty_known_names(groups: object, valid: bool) -> None:
    known = load_identities().groups
    assert (valid_document_groups(groups, known) is not None) is valid


def test_access_rule_public_or_intersection() -> None:
    assert is_allowed(["public"], frozenset())
    assert is_allowed(["finance"], frozenset({"finance"}))
    assert is_allowed(["finance", "risk"], frozenset({"risk"}))
    assert not is_allowed(["finance"], frozenset())
    assert not is_allowed(["finance"], frozenset({"risk", "operations"}))
