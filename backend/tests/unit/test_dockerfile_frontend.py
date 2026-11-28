"""Contract tests for the multi-stage Docker build.

A clean clone does not contain `frontend/dist` (it is gitignored), so the image
must build the SPA inside the Docker build itself instead of copying a local
artifact. These assertions fail if the runtime stage goes back to that trap.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def read_dockerfile() -> str:
    return (ROOT / "Dockerfile").read_text(encoding="utf-8")


def test_the_frontend_is_built_inside_a_node_stage() -> None:
    dockerfile = read_dockerfile()

    assert "FROM ${NODE_IMAGE} AS frontend" in dockerfile
    assert "npm ci" in dockerfile
    assert "npm run build" in dockerfile


def test_the_runtime_stage_copies_the_built_assets_from_the_node_stage() -> None:
    dockerfile = read_dockerfile()
    runtime = dockerfile.split("FROM ${PYTHON_IMAGE}")[1]

    assert "COPY --from=frontend" in runtime
    assert "./frontend/dist" in runtime
    # Copying a local dist/ from the build context is exactly what broke a clean
    # clone; the only allowed source is the node stage.
    assert "COPY --chown=tally:tally frontend/dist" not in runtime


def test_the_python_image_arg_is_global_before_the_first_from() -> None:
    dockerfile = read_dockerfile()

    python_arg = dockerfile.index("ARG PYTHON_IMAGE=")
    first_from = dockerfile.index("FROM ")

    assert python_arg < first_from, "ARG before FROM must be global, otherwise ${PYTHON_IMAGE} is blank"


def test_the_docker_context_does_not_exclude_the_frontend_sources() -> None:
    ignored = {
        line.strip()
        for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }

    assert "frontend/src" not in ignored
    assert "frontend/node_modules" in ignored
