"""Snapshot identity is deterministic, not tied to the run creation time."""

from __future__ import annotations

from app.services.runs import RunService


def test_snapshot_id_is_deterministic_and_scoped() -> None:
    base = {
        "tenant_id": "acme-retail",
        "data_version": "seed-2026-10",
        "rule_version": "v1.3",
        "period": "2026-10",
    }

    first = RunService._snapshot_id(**base)
    second = RunService._snapshot_id(**base)

    assert first == second
    assert first != RunService._snapshot_id(**{**base, "period": "2026-11"})
    assert first != RunService._snapshot_id(**{**base, "tenant_id": "globex-demo"})
    assert first != RunService._snapshot_id(**{**base, "data_version": "seed-2026-11"})
    assert first != RunService._snapshot_id(**{**base, "rule_version": "v1.4"})
