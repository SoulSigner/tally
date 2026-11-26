"""Unit tests for the drilldown verification check and dimension labels."""

from __future__ import annotations

from app.domain.channels import dimension_for, dimension_label
from app.domain.verifier import ExpectedSnapshot, Verifier


def rows(amounts: dict[str, int]) -> list[dict[str, object]]:
    return [
        {"dimension_value": key, "gross_bookings_cents": value}
        for key, value in amounts.items()
    ]


def snapshot(amounts: dict[str, int], dimension: str | None) -> ExpectedSnapshot:
    return ExpectedSnapshot(
        gross_bookings_cents=sum(amounts.values()),
        recognized_revenue_cents=0,
        channel_amounts=tuple(amounts.items()),
        drilldown_dimension=dimension,
    )


def test_dimension_is_inferred_from_the_value_prefix() -> None:
    assert dimension_for("ch-tmall") == "channel"
    assert dimension_for("r-east") == "region"
    assert dimension_for("cat-digital") == "category"
    assert dimension_for("unknown") == "channel"


def test_region_labels_are_human_readable() -> None:
    assert dimension_label("region", "r-east") == "华东"
    assert dimension_label("channel", "ch-jd") == "京东自营"
    assert dimension_label("region", "unknown") == "unknown"


def test_a_region_breakdown_is_verified_against_region_rows() -> None:
    published = {"r-east": 100, "r-south": 50}

    checks = Verifier()._channel_checks(  # noqa: SLF001 - unit-level check
        rows({"r-east": 100, "r-south": 50}),
        snapshot(published, "region"),
        dimension="region",
    )

    assert checks[0].name == "region_breakdown"
    assert checks[0].status == "PASSED"


def test_a_mismatched_region_breakdown_fails() -> None:
    published = {"r-east": 100, "r-south": 50}

    checks = Verifier()._channel_checks(  # noqa: SLF001 - unit-level check
        rows({"r-east": 100, "r-south": 60}),
        snapshot(published, "region"),
        dimension="region",
    )

    assert checks[0].status == "FAILED"
    assert "region" in (checks[0].detail or "")


def test_a_dimension_without_independent_sql_is_skipped() -> None:
    published = {"cat-digital": 100}

    checks = Verifier()._channel_checks(  # noqa: SLF001 - unit-level check
        rows({"cat-digital": 100}), snapshot(published, "category"), dimension="category"
    )

    assert checks == []
