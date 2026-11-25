"""Verify the append-only audit hash chain.

Walks `platform.audit_events` in id order and recomputes every `entry_hash`.
Exit code 0 means the whole chain links; 1 names the first row that does not.

    $env:PYTHONPATH="backend"
    python -m app.scripts.verify_audit_chain
"""

from __future__ import annotations

from app.services.audit import AuditService


def main() -> int:
    result = AuditService().verify_chain()
    if result.ok:
        print(f"audit chain OK: {result.checked} entries verified")
        return 0
    print(f"audit chain BROKEN at id={result.broken_at}: {result.reason}")
    return 1


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
