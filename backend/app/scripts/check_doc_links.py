"""Markdown link checker for the repository docs.

Only local links/images are resolved; http(s), mailto and pure anchors are
ignored. Fenced code blocks and inline code are stripped first so examples do
not produce false failures.
"""

from __future__ import annotations

import argparse
import re
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PATHS = [ROOT / "README.md", ROOT / "agent.md", ROOT / "docs"]

FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
SKIP_PREFIXES = ("http://", "https://", "mailto:", "tel:", "data:", "//", "#")


def _targets(text: str) -> list[str]:
    stripped = FENCE_RE.sub("", text)
    stripped = INLINE_CODE_RE.sub("", stripped)
    targets: list[str] = []
    for match in LINK_RE.finditer(stripped):
        target = match.group(1).strip().strip("<>")
        if target:
            targets.append(target)
    return targets


def check_links(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    failures: list[str] = []
    for target in _targets(text):
        if target.startswith(SKIP_PREFIXES):
            continue
        local = target.split("#", 1)[0]
        if not local:
            continue
        if local.startswith("/"):
            continue
        resolved = (path.parent / unquote(local)).resolve()
        if not resolved.exists():
            failures.append(f"{path.name}: {target} -> {resolved} does not exist")
    return failures


def check_docs(paths: Sequence[Path]) -> list[str]:
    failures: list[str] = []
    for path in paths:
        if path.is_dir():
            for child in sorted(path.rglob("*.md")):
                failures.extend(check_links(child))
        elif path.suffix == ".md":
            failures.extend(check_links(path))
    return failures


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check local Markdown links in docs")
    parser.add_argument("--path", action="append", type=Path, default=None)
    args = parser.parse_args(list(argv) if argv is not None else None)
    paths = args.path or DEFAULT_PATHS
    failures = check_docs(paths)
    if failures:
        print(f"doc links: FAIL ({len(failures)})")
        for item in failures:
            print(f"- {item}")
        return 1
    print(f"doc links: PASS ({len(paths)} path(s) checked)")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
