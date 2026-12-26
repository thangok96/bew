@echo off
chcp 65001 >nul
title Piano Mien Bac - Local Web Server
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Khong tim thay moi truong Python tai E:\web\.venv
    pause
    exit /b 1
)

echo ============================================================
echo   PIANO MIEN BAC - STOREFRONT & CMS ADMIN SERVER
echo   Website: http://localhost:3000/
echo   Admin:   http://localhost:3000/admin
echo   Nhan Ctrl+C de dung server.
echo ============================================================
echo.

start "" "http://localhost:3000"
".venv\Scripts\python.exe" server.py
