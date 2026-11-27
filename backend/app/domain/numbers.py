"""Numeric whitelist for written reports.

The Report Writer may only mention numbers that are already covered by verified
claims (amounts, counts) or that are derived deterministically from them
(percentages, period, rule version). Unknown numbers reject the report.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation

from app.domain.analyst import DifferenceBridge

# NFKC first (full-width digits/percent), then a token that may carry a sign,
# a currency mark, thousands separators, a decimal part, an exponent, a Chinese
# magnitude suffix and a percent sign. The boundaries are non-alphanumeric so a
# number glued to Chinese text is still found, while digit runs inside hashes
# and identifiers are not.
NUMBER_RE = re.compile(
    r"(?<![0-9A-Za-z_.])"
    r"[-+]?[¥￥]?\d[\d,]*"
    r"(?:\.\d+)?"
    r"(?:[eE][-+]?\d+)?"
    r"(?:\s*[十百千万亿]{1,2})?"
    r"%?(?![0-9A-Za-z_])"
)

UNIT_FACTORS: dict[str, Decimal] = {
    "十": Decimal(10),
    "百": Decimal(100),
    "千": Decimal(1_000),
    "万": Decimal(10_000),
    "亿": Decimal(100_000_000),
}


def extract_number_tokens(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", text)
    # Trailing punctuation is a formatting artefact (e.g. "…-¥5, …" in a table);
    # strip it so it does not look like part of the number.
    return [
        match.group(0).rstrip(" ,.;:，。；：") for match in NUMBER_RE.finditer(normalized)
    ]


def normalize_number(token: str) -> Decimal:
    cleaned = unicodedata.normalize("NFKC", token).strip()
    cleaned = (
        cleaned.replace("¥", "")
        .replace("￥", "")
        .replace("%", "")
        .replace(",", "")
        .replace("元", "")
    )
    cleaned = "".join(cleaned.split())
    multiplier = Decimal(1)
    while cleaned and cleaned[-1] in UNIT_FACTORS:
        multiplier *= UNIT_FACTORS[cleaned[-1]]
        cleaned = cleaned[:-1]
    if cleaned in ("", "+", "-"):
        raise InvalidOperation(token)
    return Decimal(cleaned) * multiplier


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
