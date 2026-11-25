# Five-minute Tally demo: build the console, start the local stack, seed data.
# Usage: .\scripts\demo.ps1            (uses the existing local image)
#        .\scripts\demo.ps1 -Build     (rebuild frontend + containers)

param([switch]$Build)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if ($Build) {
    Push-Location frontend
    npm run build
    Pop-Location
    docker compose build
}

docker compose up -d db
docker compose --profile seed run --rm seed
docker compose up -d api worker

Write-Host ""
Write-Host "Tally is starting at http://127.0.0.1:8000"
Write-Host "Accounts (local synthetic data only):"
Write-Host "  analyst@acme.test / tally-demo-2026   (acme-retail, analyst)"
Write-Host "  admin@acme.test   / tally-demo-2026   (acme-retail, admin)"
Write-Host "  analyst@globex.test / tally-demo-2026 (globex-demo, isolation)"
Write-Host ""
Write-Host "Demo question:"
Write-Host "  2026 年 10 月，财务确认收入为 8,420,000，订单系统成交额为 8,792,000，差额 372,000。请定位差异来源，生成对账报告，并说明哪些差异需要业务处理。"
