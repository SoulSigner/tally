"""Contract test for the CI image-build job.

The Dockerfile builds the SPA in a node stage; only a clean-checkout
`docker build` proves the runtime image does not depend on a local
`frontend/dist`. This test pins that job in `.github/workflows/ci.yml`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"


def workflow() -> dict[str, Any]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_ci_builds_the_image_from_clean_source() -> None:
    docker = workflow()["jobs"].get("docker")

    assert docker is not None, "CI needs a docker job; otherwise the multi-stage build is untested"
    assert docker["runs-on"] == "ubuntu-latest"
    assert any(step.get("uses") == "actions/checkout@v7" for step in docker["steps"])
    commands = "\n".join(str(step.get("run", "")) for step in docker["steps"])
    assert "docker compose config --quiet" in commands
    assert "docker build -t tally-api:test ." in commands


def test_ci_actions_use_the_node24_majors() -> None:
    action_uses = [
        step.get("uses", "")
        for job in workflow()["jobs"].values()
        for step in job.get("steps", [])
    ]

    assert "actions/checkout@v7" in action_uses
    assert "actions/setup-node@v7" in action_uses
    assert "actions/setup-python@v7" in action_uses
    assert not any(
        item.endswith(("@v4", "@v5")) for item in action_uses if "actions/" in item
    )


def test_ci_runs_dependency_audits() -> None:
    jobs = workflow()["jobs"]
    backend_commands = "\n".join(
        str(step.get("run", "")) for step in jobs["backend"]["steps"]
    )
    frontend_commands = "\n".join(
        str(step.get("run", "")) for step in jobs["frontend"]["steps"]
    )

    assert "python -m pip_audit" in backend_commands
    assert "npm audit --omit=dev --audit-level=high" in frontend_commands


def test_ci_enforces_the_frontend_bundle_budget() -> None:
    frontend = workflow()["jobs"]["frontend"]
    commands = "\n".join(str(step.get("run", "")) for step in frontend["steps"])

    assert "npm run check:bundle" in commands


def test_ci_verifies_the_spa_is_inside_the_runtime_image() -> None:
    docker = workflow()["jobs"]["docker"]
    commands = "\n".join(str(step.get("run", "")) for step in docker["steps"])

    assert "docker run --rm tally-api:test test -f /app/frontend/dist/index.html" in commands
