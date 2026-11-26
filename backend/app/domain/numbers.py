"""Numeric whitelist for written reports.

The Report Writer may only mention numbers that are already covered by verified
claims (amounts, counts) or that are derived deterministically from them
(percentages, period, rule version). Unknown numbers reject the report.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation

from app.domain.analyst import DifferenceBridge

NUMBER_RE = re.compile(r"(?<![\w.])[-+]?[¥￥]?\d[\d,]*(?:\.\d+)?%?(?![\w])")


def extract_number_tokens(text: str) -> list[str]:
    # Trailing punctuation is a formatting artefact (e.g. "…-¥5, …" in a table);
    # strip it before normalization so it does not look like a number.
    return [match.group(0).rstrip(" ,.;:，。；：") for match in NUMBER_RE.finditer(text)]


def normalize_number(token: str) -> Decimal:
    cleaned = token.strip().replace("¥", "").replace("￥", "").replace("%", "")
    cleaned = cleaned.replace(",", "")
    if cleaned in ("", "+", "-"):
        raise InvalidOperation(token)
    return Decimal(cleaned)


class NumberWhitelist:
    def __init__(self, allowed: Iterable[Decimal | int | str]) -> None:
        self.allowed = {self._coerce(value) for value in allowed}

    @staticmethod
    def _coerce(value: Decimal | int | str) -> Decimal:
        if isinstance(value, Decimal):
            return value
        if isinstance(value, int):
            return Decimal(value)
        return normalize_number(str(value))

    @classmethod
    def from_bridge(
        cls,
        bridge: DifferenceBridge,
        *,
        period: str,
        rule_version: str,
    ) -> NumberWhitelist:
        values: list[Decimal] = [
            Decimal(bridge.gross_bookings_cents) / 100,
            Decimal(bridge.recognized_revenue_cents) / 100,
            Decimal(bridge.difference_cents) / 100,
            Decimal(bridge.bucket_total_cents) / 100,
            Decimal(bridge.residual_cents) / 100,
        ]
        # Prose often expresses a verified amount as a magnitude ("少 372,000 元"),
        # so the absolute value of every verified amount is allowed as well.
        values.extend([abs(value) for value in values])
        for row in bridge.rows:
            amount = Decimal(row.amount_cents) / 100
            values.append(amount)
            values.append(abs(amount))
            values.append(Decimal(row.count))
            if row.share_basis_points is not None:
                values.append(Decimal(row.share_basis_points) / 100)
                values.append(Decimal(row.share_text.rstrip("%")))
        # "五类差异" is a deterministic count derived from the verified rows.
        values.append(Decimal(len(bridge.rows)))
        for chunk in re.split(r"[-_]", period):
            if chunk.isdigit():
                values.append(Decimal(chunk))
        version_numbers = re.findall(r"\d+(?:\.\d+)?", rule_version)
        values.extend(Decimal(number) for number in version_numbers)
        return cls(values)

    def unknown(self, text: str) -> list[str]:
        unknown: list[str] = []
        for token in extract_number_tokens(text):
            try:
                value = normalize_number(token)
            except InvalidOperation:
                unknown.append(token)
                continue
            if self._is_stylistic(value):
                continue
            if value not in self.allowed:
                unknown.append(token)
        return unknown

    @staticmethod
    def _is_stylistic(value: Decimal) -> bool:
        """Small integers are formatting (ordered lists, "五类" written as 5)."""
        return value == value.to_integral_value() and abs(value) <= Decimal(10)

    def allows_all(self, text: str) -> bool:
        return not self.unknown(text)
