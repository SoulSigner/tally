"""Typed application errors with stable public codes.

API handlers map these to JSON; domain code raises them instead of returning
generic exceptions. `public_message` is safe to return to the browser: no SQL,
no stack traces, no PII.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class TallyError(Exception):
    code: str = "TALLY_ERROR"
    http_status: int = 500
    retryable: bool = False
    public_message: str = "Unexpected error"

    def __init__(
        self,
        message: str | None = None,
        *,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        self.public_message = message or self.public_message
        self.details = dict(details or {})
        super().__init__(self.public_message)

    def to_public(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.public_message, "details": self.details}


class AuthError(TallyError):
    code = "AUTH_REQUIRED"
    http_status = 401
    public_message = "Authentication required"


class EmailAlreadyRegistered(TallyError):
    code = "EMAIL_ALREADY_REGISTERED"
    http_status = 409
    public_message = "该邮箱已注册"


class RateLimited(TallyError):
    code = "RATE_LIMITED"
    http_status = 429
    public_message = "Too many requests; retry later"

    def __init__(self, message: str | None = None, *, retry_after_seconds: int = 1) -> None:
        super().__init__(message)
        self.retry_after_seconds = max(1, int(retry_after_seconds))


class ForbiddenError(TallyError):
    code = "FORBIDDEN"
    http_status = 403
    public_message = "You are not allowed to perform this action"


class IdempotencyConflict(TallyError):
    code = "IDEMPOTENCY_CONFLICT"
    http_status = 409
    public_message = "The idempotency key was already used with a different request"


class RunNotFound(TallyError):
    code = "RUN_NOT_FOUND"
    http_status = 404
    public_message = "Analysis run not found"


class TenantMismatch(TallyError):
    code = "TENANT_MISMATCH"
    http_status = 403
    public_message = "The run belongs to another tenant"


class ReportNotReady(TallyError):
    code = "REPORT_NOT_READY"
    http_status = 409
    public_message = "The report is not available until the run completes verification"


class EvidenceNotFound(TallyError):
    code = "EVIDENCE_NOT_FOUND"
    http_status = 404
    public_message = "Query evidence not found"


class CompileError(TallyError):
    code = "COMPILE_ERROR"
    http_status = 422
    public_message = "The query specification could not be compiled"


class UnsupportedPeriod(TallyError):
    code = "UNSUPPORTED_PERIOD"
    http_status = 422
    public_message = "Only the target period 2026-10 is supported"


class ClarificationNeeded(TallyError):
    code = "NEEDS_CLARIFICATION"
    http_status = 200
    public_message = "The question needs clarification before reconciliation"


class LLMUnavailable(TallyError):
    code = "LLM_UNAVAILABLE"
    http_status = 200
    retryable = True
    public_message = "The language model did not return a usable answer"


class QueryBlocked(TallyError):
    code = "QUERY_BLOCKED"
    http_status = 200
    public_message = "Query rejected by policy"


class CostBudgetExceeded(TallyError):
    code = "COST_BUDGET_EXCEEDED"
    http_status = 200
    public_message = "Query cost exceeds the per-run budget"


class QueryTimeout(TallyError):
    code = "QUERY_TIMEOUT"
    http_status = 200
    public_message = "Query exceeded the statement timeout"


class RowLimitExceeded(TallyError):
    code = "ROW_LIMIT_EXCEEDED"
    http_status = 200
    public_message = "Query returned more rows than allowed"


class QueryExecutionError(TallyError):
    code = "QUERY_EXECUTION_ERROR"
    http_status = 500
    public_message = "Query execution failed"


class VerificationFailed(TallyError):
    code = "VERIFICATION_FAILED"
    http_status = 200
    public_message = "Independent verification did not pass"
