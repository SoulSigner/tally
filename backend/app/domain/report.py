"""Report Writer: verified claims -> Markdown report, with deterministic fallback.

The LLM may phrase the report, but every number it writes must already exist in
the verified claim whitelist. Unknown numbers or raw HTML reject the report.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.core.errors import LLMUnavailable, VerificationFailed
from app.domain.analyst import DifferenceBridge, format_cents
from app.domain.numbers import NumberWhitelist
from app.llm.base import LLMProvider, LLMUsage
from app.llm.mock import MockLLMProvider
from app.llm.prompt_loader import load_prompt

RAW_HTML_RE = re.compile(r"<\s*(script|iframe|object|embed|style|link|meta)\b", re.IGNORECASE)


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True, slots=True)
class ReportOutcome:
    markdown: str
    used_fallback: bool = False
    llm_error: str | None = None
    llm_error_kind: str | None = None
    llm_error_status: int | None = None
    llm_error_attempts: int | None = None
    usage: LLMUsage | None = None
    attempts: int = 1
    rejected_numbers: tuple[str, ...] = ()


def render_report_markdown(
    *,
    period: str,
    bridge: DifferenceBridge,
    rule_version: str,
    snapshot_id: str | None,
) -> str:
    lines = [
        f"# {period} 收入对账报告",
        "",
        f"- 订单系统成交额：{format_cents(bridge.gross_bookings_cents)}",
        f"- 财务确认收入：{format_cents(bridge.recognized_revenue_cents)}",
        f"- 总差额：{format_cents(bridge.difference_cents)}",
        f"- 规则版本：{rule_version}",
        f"- 快照：{snapshot_id}",
        "",
        "## 差异桥",
        "",
        "| 差异类型 | 金额 | 记录数 | 占差额 | 责任方 |",
        "|---|---:|---:|---:|---|",
    ]
    for row in bridge.rows:
        lines.append(
            f"| {row.label} | {format_cents(row.amount_cents)} | {row.count} "
            f"| {row.share_text} | {row.owner} |"
        )
    lines.extend(
        [
            "",
            "## 结论",
            "",
            f"五类差异合计 {format_cents(bridge.bucket_total_cents)}，"
            f"与总差额一致，残差为 {bridge.residual_cents} 分。",
            "",
            "> 本报告数字全部来自已验证的查询证据；五类差异按规则优先级顺序计算，互斥且可加和。",
        ]
    )
    return "\n".join(lines)


class ReportWriter:
    def __init__(self, provider: LLMProvider | None = None, *, max_attempts: int = 2) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self.provider = provider or MockLLMProvider()
        self.max_attempts = max_attempts

    def write(
        self,
        *,
        period: str,
        question: str,
        bridge: DifferenceBridge,
        claims: list[dict[str, Any]],
        verification: dict[str, Any] | None,
        rule_version: str,
        snapshot_id: str | None,
    ) -> ReportOutcome:
        fallback = render_report_markdown(
            period=period,
            bridge=bridge,
            rule_version=rule_version,
            snapshot_id=snapshot_id,
        )
        whitelist = NumberWhitelist.from_bridge(
            bridge, period=period, rule_version=rule_version
        )
        claims_block = "\n".join(
            f"- {claim['claim_key']}: {claim['text']}" for claim in claims
        )
        user_prompt = (
            f"PERIOD: {period}\nQUESTION: {question}\n"
            f"RULE_VERSION: {rule_version}\nSNAPSHOT: {snapshot_id}\n"
            f"VERIFICATION: {(verification or {}).get('status', 'UNKNOWN')}\n"
            f"CLAIMS:\n{claims_block}\n"
        )
        system_prompt = load_prompt("report")
        rejected: tuple[str, ...] = ()
        empty_retry = False
        for attempt in range(1, self.max_attempts + 1):
            prompt = user_prompt
            if empty_retry:
                # A blank answer is usually transient; retry once with an
                # explicit instruction instead of falling back immediately.
                prompt += (
                    "\n\n上一次输出为空。请重新输出完整报告，"
                    "并只使用 CLAIMS 中出现的数字。\n"
                )
                empty_retry = False
            if rejected:
                # Rejecting the whole run over one stray number is worse than
                # one bounded retry: tell the model exactly what it invented.
                prompt += (
                    "\n\n上一次输出包含未通过白名单校验的数字："
                    + "、".join(rejected)
                    + "。请只使用 CLAIMS 中出现的数字重写，不要新增任何数字。\n"
                )
            try:
                result = self.provider.generate_text(
                    system=system_prompt, user=prompt, purpose="report"
                )
            except LLMUnavailable as exc:
                return ReportOutcome(
                    markdown=fallback,
                    used_fallback=True,
                    llm_error=exc.code,
                    llm_error_kind=str(exc.details.get("kind") or "unavailable"),
                    llm_error_status=_optional_int(exc.details.get("status")),
                    llm_error_attempts=_optional_int(exc.details.get("attempts")),
                    attempts=attempt,
                    rejected_numbers=rejected,
                )

            markdown = result.text.strip()
            if not markdown:
                if attempt < self.max_attempts:
                    empty_retry = True
                    continue
                return ReportOutcome(
                    markdown=fallback,
                    used_fallback=True,
                    llm_error="LLM_UNAVAILABLE",
                    llm_error_kind="empty_answer",
                    llm_error_attempts=attempt,
                    attempts=attempt,
                    rejected_numbers=rejected,
                )
            if RAW_HTML_RE.search(markdown):
                # An explicit injection attempt is not a formatting slip.
                raise VerificationFailed("report contains raw HTML")
            unknown = whitelist.unknown(markdown)
            if unknown:
                rejected = tuple(unknown[:5])
                continue
            if not self._cites_control_totals(markdown, bridge):
                return ReportOutcome(
                    markdown=fallback,
                    used_fallback=True,
                    llm_error_kind="missing_control_totals",
                    attempts=attempt,
                    rejected_numbers=rejected,
                )
            return ReportOutcome(
                markdown=markdown,
                usage=result.usage,
                attempts=attempt,
                rejected_numbers=rejected,
            )
        return ReportOutcome(
            markdown=fallback,
            used_fallback=True,
            llm_error="LLM_UNAVAILABLE" if not rejected else None,
            llm_error_kind="invalid_numbers" if rejected else "invalid_response",
            attempts=self.max_attempts,
            rejected_numbers=rejected,
        )

    @staticmethod
    def _cites_control_totals(markdown: str, bridge: DifferenceBridge) -> bool:
        return (
            format_cents(bridge.gross_bookings_cents) in markdown
            and format_cents(bridge.difference_cents) in markdown
        )
