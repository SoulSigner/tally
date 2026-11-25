"""Integration tests for the independent oracle and `eval/golden.json`."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from app.scripts.build_golden import GOLDEN_PATH, build_golden, write_golden
from app.seed.targets import (
    TARGET_DUPLICATE_CENTS,
    TARGET_FEE_CENTS,
    TARGET_GROSS_BOOKINGS_CENTS,
    TARGET_RECOGNIZED_REVENUE_CENTS,
    TARGET_REFUND_CENTS,
    TARGET_ROUNDING_CENTS,
    TARGET_TIMING_CENTS,
)

pytestmark = pytest.mark.integration

BACKEND_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = BACKEND_ROOT / "app"


def test_oracle_reproduces_the_documented_demo_totals(seeded_database: None) -> None:
    golden = build_golden()
    acme = golden["tenants"]["acme-retail"]
    assert acme["gross_bookings_cents"] == TARGET_GROSS_BOOKINGS_CENTS
    assert acme["recognized_revenue_cents"] == TARGET_RECOGNIZED_REVENUE_CENTS
    assert acme["difference_cents"] == -37_200_000
    assert acme["residual_cents"] == 0


@pytest.mark.parametrize(
    ("bucket", "amount_cents"),
    [
        ("timing", TARGET_TIMING_CENTS),
        ("duplicate", TARGET_DUPLICATE_CENTS),
        ("refund", TARGET_REFUND_CENTS),
        ("fee", TARGET_FEE_CENTS),
        ("rounding", TARGET_ROUNDING_CENTS),
    ],
)
def test_oracle_buckets_match_the_generator_targets(
    seeded_database: None, bucket: str, amount_cents: int
) -> None:
    golden = build_golden()
    buckets = {row["bucket"]: row for row in golden["tenants"]["acme-retail"]["buckets"]}
    assert buckets[bucket]["amount_cents"] == amount_cents


def test_oracle_bridge_is_additive_for_every_tenant(seeded_database: None) -> None:
    golden = build_golden()
    for tenant_id, payload in golden["tenants"].items():
        bucket_total = sum(row["amount_cents"] for row in payload["buckets"])
        assert bucket_total == payload["bucket_total_cents"], tenant_id
        assert payload["residual_cents"] == 0, tenant_id
        assert (
            payload["gross_bookings_cents"] + payload["bucket_total_cents"]
            == payload["recognized_revenue_cents"]
        ), tenant_id


def test_golden_metadata_names_rule_and_data_version(seeded_database: None) -> None:
    golden = build_golden()
    assert golden["period"] == "2026-10"
    assert golden["currency"] == "CNY"
    assert golden["rule_version"] == "v1.3"
    assert golden["data_version"].startswith("seed-")
    assert set(golden["tenants"]) == {"acme-retail", "globex-demo"}


def test_committed_golden_file_is_current(seeded_database: None) -> None:
    assert GOLDEN_PATH.exists(), "eval/golden.json is missing; run `python -m app.scripts.build_golden`"
    on_disk = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    assert on_disk == build_golden()


def test_golden_writer_round_trips_json(seeded_database: None, tmp_path: Path) -> None:
    golden = build_golden()
    path = write_golden(golden, tmp_path / "golden.json")
    assert json.loads(path.read_text(encoding="utf-8")) == golden


def test_oracle_does_not_import_agent_code() -> None:
    source = (APP_ROOT / "scripts" / "build_golden.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    forbidden_prefixes = (
        "app.domain",
        "app.seed",
        "app.graph",
        "app.services",
        "app.api",
        "app.workers",
        "app.llm",
    )
    assert not [name for name in imported if name.startswith(forbidden_prefixes)]


def test_runtime_code_never_reads_the_golden_answers() -> None:
    """Only oracle/evaluation tooling may mention the answer file; runtime never does."""
    evaluation_scripts = {"build_golden.py", "run_eval.py"}
    offenders: list[str] = []
    for path in APP_ROOT.rglob("*.py"):
        if path.name in evaluation_scripts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and "golden.json" in node.value.lower()
            ):
                offenders.append(f"{path.relative_to(BACKEND_ROOT)}:{node.lineno}")
            if isinstance(node, ast.ImportFrom) and node.module == "app.scripts.build_golden":
                offenders.append(f"{path.relative_to(BACKEND_ROOT)}:{node.lineno}")
            if isinstance(node, ast.Import) and any(
                alias.name == "app.scripts.build_golden" for alias in node.names
            ):
                offenders.append(f"{path.relative_to(BACKEND_ROOT)}:{node.lineno}")
    assert offenders == []
