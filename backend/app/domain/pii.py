"""PII output scanner: the last gate before a report or claim is published.

The database hides PII columns and the AST Guard blocks PII queries, but a
language model can still echo an email, mobile number or id card number into the
report Markdown. Anything that matches is rejected (not masked) because a
rejected report is recoverable while a leaked value is not.

The scanner never logs or returns the raw value: only the kind and a masked
sample leave this module.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from re import Pattern

EMAIL_RE: Pattern[str] = re.compile(
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"
)
# A standalone mobile/id is bounded by non-alphanumerics. `\d` alone is not
# enough: snapshot hashes and other machine identifiers embed digit runs that
# would otherwise be rejected as PII. CJK text still matches because it is not
# in [0-9A-Za-z_].
CN_MOBILE_RE: Pattern[str] = re.compile(
    r"(?<![0-9A-Za-z_])1[3-9]\d{9}(?![0-9A-Za-z_])"
)
CN_ID_CARD_RE: Pattern[str] = re.compile(
    r"(?<![0-9A-Za-z_])\d{17}[\dXx](?![0-9A-Za-z_])"
)

PII_PATTERNS: tuple[tuple[str, Pattern[str]], ...] = (
    ("email", EMAIL_RE),
    ("cn_mobile", CN_MOBILE_RE),
    ("cn_id_card", CN_ID_CARD_RE),
)


@dataclass(frozen=True, slots=True)
class PIIMatch:
    kind: str
    start: int
    end: int
    masked: str


def _mask(value: str) -> str:
    """Fixed-width sample: one leading and one trailing character only."""
    if len(value) <= 2:
        return "***"
    return f"{value[0]}***{value[-1]}"


def scan_pii(text: str) -> list[PIIMatch]:
    """Return every PII match in `text`, ordered by position."""
    matches: list[PIIMatch] = []
    for kind, pattern in PII_PATTERNS:
        for found in pattern.finditer(text):
            matches.append(
                PIIMatch(
                    kind=kind,
                    start=found.start(),
                    end=found.end(),
                    masked=_mask(found.group(0)),
                )
            )
    matches.sort(key=lambda match: match.start)
    return matches


def contains_pii(text: str) -> bool:
    return scan_pii(text) != []


def pii_kinds(text: str) -> list[str]:
    """Distinct kinds in first-seen order; safe to put in an error message."""
    kinds: list[str] = []
    for match in scan_pii(text):
        if match.kind not in kinds:
            kinds.append(match.kind)
    return kinds


def mask_pii(text: str) -> str:
    """Replace every PII value in `text` with its masked sample."""
    masked = text
    for match in reversed(scan_pii(text)):
        masked = f"{masked[: match.start]}{match.masked}{masked[match.end :]}"
    return masked
