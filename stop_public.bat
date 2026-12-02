@echo off
cd /d "%~dp0"
docker compose --profile public stop tunnel
echo Public link turned off. The app still runs locally at http://localhost:3000
pause
