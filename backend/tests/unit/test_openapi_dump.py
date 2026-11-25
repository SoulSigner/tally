"""Unit test: the OpenAPI dump is the input for frontend type generation."""

from __future__ import annotations

import json
from pathlib import Path

from app.scripts.dump_openapi import main


def test_dump_openapi_writes_paths_and_schemas(tmp_path: Path) -> None:
    target = tmp_path / "openapi.json"

    assert main(["--out", str(target)]) == 0

    payload = json.loads(target.read_text(encoding="utf-8"))
    assert "/api/v1/analyses" in payload["paths"]
    assert "/api/v1/analyses/{run_id}" in payload["paths"]
    assert "RunDetailResponse" in payload["components"]["schemas"]
    assert "DrilldownPayload" in payload["components"]["schemas"]
