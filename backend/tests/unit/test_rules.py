"""Unit tests for the reconciliation rule registry.

The five buckets must be mutually exclusive and additive. That property comes
from a single ordered registry: every consumer (generator, oracle, compiler,
analyst, report) must agree on bucket names, priority and sign semantics.
"""

from __future__ import annotations

import pytest

from app.domain.rules import (
    BUCKET_DUPLICATE,
    BUCKET_FEE,
    BUCKET_REFUND,
    BUCKET_ROUNDING,
    BUCKET_TIMING,
    RULE_VERSION,
    bucket_order,
    ordered_rules,
    rule_by_bucket,
)


def test_registry_has_exactly_five_buckets() -> None:
    assert bucket_order() == (
        BUCKET_TIMING,
        BUCKET_DUPLICATE,
        BUCKET_REFUND,
        BUCKET_FEE,
        BUCKET_ROUNDING,
    )


def test_bucket_order_matches_documented_priority() -> None:
    rules = ordered_rules()
    assert [rule.priority for rule in rules] == [1, 2, 3, 4, 5]
    assert [rule.bucket for rule in rules] == list(bucket_order())


def test_bucket_names_are_stable() -> None:
    assert {BUCKET_TIMING, BUCKET_DUPLICATE, BUCKET_REFUND, BUCKET_FEE, BUCKET_ROUNDING} == {
        "timing",
        "duplicate",
        "refund",
        "fee",
        "rounding",
    }


def test_every_rule_is_versioned_and_explained() -> None:
    for rule in ordered_rules():
        assert rule.version == RULE_VERSION
        assert rule.definition.strip()
        assert rule.owner.strip()
        assert rule.active is True


def test_sign_rules_document_expected_direction() -> None:
    rules = rule_by_bucket()
    for bucket in (BUCKET_TIMING, BUCKET_DUPLICATE, BUCKET_REFUND, BUCKET_FEE):
        assert rules[bucket].sign_rule == "negative"
    assert rules[BUCKET_ROUNDING].sign_rule == "signed"


def test_rule_ids_are_unique() -> None:
    ids = [rule.id for rule in ordered_rules()]
    assert len(ids) == len(set(ids))


def test_unknown_bucket_lookup_fails_loudly() -> None:
    with pytest.raises(KeyError):
        rule_by_bucket()["mystery"]


def test_bucket_order_is_a_tuple_of_strings() -> None:
    order = bucket_order()
    assert isinstance(order, tuple)
    assert all(isinstance(item, str) for item in order)
