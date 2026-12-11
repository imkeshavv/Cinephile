# Start ORBIT — Personal Cinema AI OS (Windows 11)
$ErrorActionPreference = "Stop"

Write-Host "Starting ORBIT Backend (FastAPI on http://127.0.0.1:8000)..." -ForegroundColor Cyan
$backend = Start-Process -FilePath "$PSScriptRoot\backend\.venv\Scripts\python.exe" `
    -ArgumentList "run_backend.py", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory "$PSScriptRoot\backend" `
    -PassThru

Write-Host "Starting ORBIT Frontend (Next.js on http://127.0.0.1:3000)..." -ForegroundColor Cyan
$frontend = Start-Process -FilePath "npm.cmd" `
    -ArgumentList "run", "dev" `
    -WorkingDirectory "$PSScriptRoot\frontend" `
    -PassThru

Write-Host ""
Write-Host "ORBIT is launching!" -ForegroundColor Green
Write-Host "  Frontend: http://127.0.0.1:3000"
Write-Host "  Backend:  http://127.0.0.1:8000/docs"
Write-Host "Press Enter to stop both servers..." -ForegroundColor Yellow
Read-Host | Out-Null

Stop-Process -Id $backend.Id -Force -ErrorAction SilentlyContinue
Stop-Process -Id $frontend.Id -Force -ErrorAction SilentlyContinue
Write-Host "ORBIT stopped cleanly." -ForegroundColor Cyan
