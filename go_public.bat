@echo off
title TravelOps AI - Public link
cd /d "%~dp0"
echo.
echo   TravelOps AI - starting with a worldwide HTTPS link
echo.
docker info >nul 2>&1
if errorlevel 1 (
  echo   Docker Desktop is not running. Start it, wait for the whale icon to settle, then run this again.
  pause
  exit /b 1
)
if not exist .env copy .env.example .env >nul
echo   Clearing any older TravelOps containers (your data is kept)...
for /f %%c in ('docker ps -aq --filter "name=travelops-"') do docker rm -f %%c >nul 2>&1
docker compose --profile public up -d --build
if errorlevel 1 (
  echo.
  echo   *** docker compose failed - take a screenshot of the output above ***
  pause
  exit /b 1
)
echo.
echo   Waiting for the backend...
:wait
timeout /t 4 /nobreak >nul
curl -s -f http://localhost:8000/health >nul 2>&1
if errorlevel 1 goto wait
echo   Waiting for the public link...
set /a tries=0
:url
set /a tries+=1
timeout /t 3 /nobreak >nul
powershell -NoProfile -Command "$m = docker logs travelops-tunnel 2>&1 | Select-String -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' | Select-Object -Last 1; if ($m) { $m.Matches[0].Value | Out-File -Encoding ascii PUBLIC_URL.txt; exit 0 } else { exit 1 }"
if errorlevel 1 (
  if %tries% LSS 40 goto url
  echo   Could not get a public link. Check your internet connection and run this again.
  pause
  exit /b 1
)
set /p PUBURL=<PUBLIC_URL.txt
echo.
echo   ==============================================================
echo     TravelOps AI is LIVE worldwide:
echo.
echo       %PUBURL%
echo.
echo     Login details are in LOGIN.txt
echo     Keep this PC on and Docker running for the link to work.
echo     The link changes every time you run this file.
echo   ==============================================================
start "" %PUBURL%
pause
