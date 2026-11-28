ARG NODE_IMAGE=node:20-slim
ARG PYTHON_IMAGE=python:3.13-slim

FROM ${NODE_IMAGE} AS frontend

WORKDIR /ui

# Dependencies first: a source-only edit reuses the npm layer.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src ./src
RUN npm run build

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

# Built inside the image by the node stage: a clean clone has no frontend/dist.
COPY --from=frontend --chown=tally:tally /ui/dist ./frontend/dist

USER tally

EXPOSE 8000

CMD ["python", "-m", "app.api.server"]
