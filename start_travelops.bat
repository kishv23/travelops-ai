@echo off
title TravelOps AI
cd /d "%~dp0"
echo.
echo   ==============================================
echo     TravelOps AI  -  starting all services
echo   ==============================================
echo.
where docker >/dev/null 2>&1
if errorlevel 1 (
  echo   Docker is not installed or not on PATH. Install Docker Desktop first.
  pause
  exit /b 1
)
docker info >/dev/null 2>&1
if errorlevel 1 (
  echo   Docker Desktop is not running. Start it, wait for the whale icon to settle, then run this again.
  pause
  exit /b 1
)
if not exist .env copy .env.example .env >nul
echo   Clearing any older TravelOps containers (your data is kept)...
for /f %%c in ('docker ps -aq --filter "name=travelops-"') do docker rm -f %%c >nul 2>&1
echo   Building and starting containers (first run: 5-10 minutes)...
docker compose up -d --build
if errorlevel 1 (
  echo.
  echo   *** docker compose failed - see the output above ***
  pause
  exit /b 1
)
echo.
echo   Waiting for the backend to become healthy...
:wait
timeout /t 4 /nobreak >nul
curl -s -f http://localhost:8000/health >/dev/null 2>&1
if errorlevel 1 goto wait
echo.
echo   ==============================================
echo     TravelOps AI is UP
echo   ==============================================
echo     Product UI : http://localhost:3000
echo     API docs   : http://localhost:8000/docs
echo     Grafana    : http://localhost:3001  (admin / admin)
echo.
docker compose ps
start "" http://localhost:3000
echo.
echo   The app is open in your browser. You can close this window.
pause
