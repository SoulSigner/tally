"""Analyst: turn verified aggregate evidence into the difference bridge + claims.

The bridge is ordered by rule priority and is additive: every bucket has a
signed amount, a record count, an owner and a share of the total difference.
Claims carry the query id and evidence hash they were derived from.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.domain.rules import BUCKET_LABELS, bucket_order, rule_by_bucket


def format_cents(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    absolute = abs(cents)
    return f"{sign}¥{absolute // 100:,}.{absolute % 100:02d}"


def format_share(share_basis_points: int | None) -> str:
    if share_basis_points is None:
        return "-"
    return f"{Decimal(share_basis_points) / 100:.1f}%"


@dataclass(frozen=True, slots=True)
class BridgeRow:
    bucket: str
    label: str
    amount_cents: int
    count: int
    owner: str
    share_basis_points: int | None

    @property
    def share_text(self) -> str:
        return format_share(self.share_basis_points)


@dataclass(frozen=True, slots=True)
class DifferenceBridge:
    gross_bookings_cents: int
    recognized_revenue_cents: int
    difference_cents: int
    rows: tuple[BridgeRow, ...]
    bucket_total_cents: int
    residual_cents: int

    @property
    def largest(self) -> BridgeRow | None:
        nonzero = [row for row in self.rows if row.amount_cents != 0]
        if not nonzero:
            return None
        return max(nonzero, key=lambda row: abs(row.amount_cents))


@dataclass(frozen=True, slots=True)
class AnalystResult:
    bridge: DifferenceBridge
    claims: tuple[dict[str, Any], ...]
    control_totals: dict[str, int]


class Analyst:
    def __init__(self) -> None:
        self._rules = rule_by_bucket()

    def build(
        self,
        *,
        control_row: dict[str, Any],
        bridge_row: dict[str, Any],
        control_evidence_hash: str,
        bridge_evidence_hash: str,
    ) -> AnalystResult:
        gross = int(control_row["gross_bookings_cents"])
        recognized = int(control_row["recognized_revenue_cents"])
        difference = recognized - gross

        rows: list[BridgeRow] = []
        for bucket in bucket_order():
            amount = int(bridge_row[f"{bucket}_cents"])
            count = int(bridge_row[f"{bucket}_count"])
            share = (
                int(round(Decimal(amount) * 10000 / Decimal(difference)))
                if difference != 0
                else None
            )
            rows.append(
                BridgeRow(
                    bucket=bucket,
                    label=BUCKET_LABELS[bucket],
                    amount_cents=amount,
                    count=count,
                    owner=self._rules[bucket].owner,
                    share_basis_points=share,
                )
            )
        bucket_total = sum(row.amount_cents for row in rows)
        residual = difference - bucket_total

        claims: list[dict[str, Any]] = [
            {
                "claim_key": "C0",
                "text": (
                    f"2026-10 订单系统成交额 {format_cents(gross)}，"
                    f"财务确认收入 {format_cents(recognized)}，"
                    f"总差额 {format_cents(difference)}。"
                ),
                "value_cents": difference,
                "unit": "cents",
                "bucket": None,
                "query_id": "control_totals",
                "evidence_hash": control_evidence_hash,
                "verified": False,
            }
        ]
        for index, row in enumerate(rows, start=1):
            claims.append(
                {
                    "claim_key": f"C{index}",
                    "text": (
                        f"{row.label}（{row.owner}）为 {format_cents(row.amount_cents)}，"
                        f"涉及 {row.count} 条记录，占差额 {row.share_text}。"
                    ),
                    "value_cents": row.amount_cents,
                    "unit": "cents",
                    "bucket": row.bucket,
                    "query_id": "bridge",
                    "evidence_hash": bridge_evidence_hash,
                    "verified": False,
                }
            )
        largest = max(
            (row for row in rows if row.amount_cents != 0),
            key=lambda row: abs(row.amount_cents),
            default=None,
        )
        if largest is not None:
            claims.append(
                {
                    "claim_key": f"C{len(claims)}",
                    "text": (
                        f"最大差异来自{largest.label}，金额 {format_cents(largest.amount_cents)}，"
                        f"占差额 {largest.share_text}。"
                    ),
                    "value_cents": largest.amount_cents,
                    "unit": "cents",
                    "bucket": largest.bucket,
                    "query_id": "bridge",
                    "evidence_hash": bridge_evidence_hash,
                    "verified": False,
                }
            )

        bridge = DifferenceBridge(
            gross_bookings_cents=gross,
            recognized_revenue_cents=recognized,
            difference_cents=difference,
            rows=tuple(rows),
            bucket_total_cents=bucket_total,
            residual_cents=residual,
        )
        return AnalystResult(
            bridge=bridge,
            claims=tuple(claims),
            control_totals={
                "gross_bookings_cents": gross,
                "recognized_revenue_cents": recognized,
                "difference_cents": difference,
            },
        )
