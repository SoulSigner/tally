"""Frontend dependency contracts that security or routing behavior depends on."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PACKAGE_JSON = ROOT / "frontend" / "package.json"


def package() -> dict[str, object]:
    return json.loads(PACKAGE_JSON.read_text(encoding="utf-8"))


def test_react_router_dom_is_on_the_security_fixed_major() -> None:
    version = str(package()["dependencies"]["react-router-dom"])  # type: ignore[index]
    match = re.match(r"[\^~]?(\d+)\.", version)

    assert match is not None
    assert int(match.group(1)) >= 7, (
        "react-router-dom 6.x has two moderate advisories; v7.18.7 is the fixed major"
    )
