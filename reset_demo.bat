@echo off
cd /d "%~dp0"
echo This deletes all TravelOps AI data (bookings, disruptions, runs) and rebuilds a fresh demo world.
choice /M "Continue"
if errorlevel 2 exit /b 0
docker compose down -v
docker compose up -d --build
echo Fresh demo is starting - open http://localhost:3000 in a minute.
pause
