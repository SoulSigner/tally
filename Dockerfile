ARG PYTHON_IMAGE=python:3.13-slim
FROM ${PYTHON_IMAGE}

ARG PIP_INDEX_URL=https://pypi.org/simple

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/backend \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY backend/app ./backend/app
COPY alembic ./alembic
COPY alembic.ini ./
COPY eval ./eval

RUN pip install --index-url "${PIP_INDEX_URL}" . \
    && useradd --create-home --shell /usr/sbin/nologin tally \
    && chown -R tally:tally /app

# Frontend assets are copied after the dependency layer so UI-only rebuilds are
# fast and do not reinstall Python packages.
COPY frontend/dist ./frontend/dist
USER tally

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
