"""Write the FastAPI OpenAPI document for frontend type generation.

    $env:PYTHONPATH="backend"
    python -m app.scripts.dump_openapi --out frontend/openapi.json
    cd frontend; npm run types:openapi

The generated `src/api/generated.ts` is a reference for the hand-written
`src/api/types.ts` (the UI keeps hand-written types, but drift is now visible).
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from app.main import app

DEFAULT_OUTPUT = "frontend/openapi.json"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dump the OpenAPI schema as JSON")
    parser.add_argument("--out", default=DEFAULT_OUTPUT, help="output path")
    args = parser.parse_args(list(argv) if argv is not None else None)

    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = app.openapi()
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {target} ({len(payload.get('paths', {}))} paths)")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
