"""CLI: worker healthcheck for Docker Compose."""

from __future__ import annotations

from app.workers.health import main

if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
