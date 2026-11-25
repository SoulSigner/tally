# Tally local development bootstrap.
# Starts PostgreSQL, applies migrations, loads deterministic seed data and
# rebuilds the independent oracle. Run from the repository root.

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

docker compose up -d db
$env:PYTHONPATH = "backend"

Write-Host "Applying migrations..."
.\.venv\Scripts\python.exe -m alembic upgrade head

Write-Host "Seeding deterministic synthetic data..."
.\.venv\Scripts\python.exe -m app.scripts.seed --reset

Write-Host "Building independent oracle (eval/golden.json)..."
.\.venv\Scripts\python.exe -m app.scripts.build_golden

Write-Host ""
Write-Host "Next steps:"
Write-Host "  API:      uvicorn app.main:app --port 8000"
Write-Host "  Worker:   python -m app.workers.analysis_worker"
Write-Host "  Frontend: cd frontend; npm run dev"
