"""ASGI entry point: JSON logging plus uvicorn without its default log config.

`uvicorn --log-config` would overwrite the root handlers, so the container runs
this module instead of the `uvicorn` CLI: the JSON formatter stays installed and
both access and application logs end up as one JSON object per line.
"""

from __future__ import annotations

import os

import uvicorn

from app.core.logging import configure_logging


def main() -> int:
    configure_logging(level=os.environ.get("LOG_LEVEL", "INFO"))
    uvicorn.run(
        "app.main:app",
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8000")),
        log_config=None,
    )
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
