$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$pythonExe = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $pythonExe)) {
    Write-Error "Khong tim thay moi truong Python tai $pythonExe"
    exit 1
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  PIANO MIỀN BẮC - STOREFRONT & CMS ADMIN SERVER" -ForegroundColor Green
Write-Host "  Website: http://localhost:3000/" -ForegroundColor Yellow
Write-Host "  Admin:   http://localhost:3000/admin" -ForegroundColor Yellow
Write-Host "  Nhấn Ctrl+C để dừng server." -ForegroundColor Gray
Write-Host "============================================================" -ForegroundColor Cyan

Start-Process "http://localhost:3000"
& $pythonExe (Join-Path $PSScriptRoot "server.py")
