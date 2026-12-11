@echo off
title ORBIT - Personal Cinema AI OS
echo Starting ORBIT Backend (port 8000)...
start "ORBIT Backend" cmd /k "cd /d %~dp0backend && .\.venv\Scripts\python.exe run_backend.py --host 0.0.0.0 --reload --port 8000"
echo Starting ORBIT Frontend (port 3000)...
start "ORBIT Frontend" cmd /k "cd /d %~dp0frontend && npm run dev"
timeout /t 4 >nul
start http://localhost:3000
echo ORBIT is running!
