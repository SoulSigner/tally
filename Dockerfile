ARG PYTHON_IMAGE=python:3.13-slim
FROM ${PYTHON_IMAGE}

ARG PIP_INDEX_URL=https://pypi.org/simple
ARG UV_VERSION=0.13.7

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/backend \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_INDEX_URL=${PIP_INDEX_URL} \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH=/app/.venv/bin:$PATH

WORKDIR /app

RUN pip install --index-url "${PIP_INDEX_URL}" "uv==${UV_VERSION}" \
    && useradd --create-home --shell /usr/sbin/nologin tally

# Dependency layer: only the project metadata and the lockfile change here, so a
# source-only edit reuses the installed environment (see docs/03 §25.15).
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-install-project

# Application layer: source changes only invalidate this and the next step.
COPY --chown=tally:tally backend/app ./backend/app
COPY --chown=tally:tally alembic ./alembic
COPY --chown=tally:tally alembic.ini ./
COPY --chown=tally:tally eval ./eval
RUN uv sync --frozen

# Frontend assets are copied last so UI-only rebuilds are the cheapest.
COPY --chown=tally:tally frontend/dist ./frontend/dist

USER tally

EXPOSE 8000

CMD ["python", "-m", "app.api.server"]
